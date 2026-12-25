# SPDX-License-Identifier: MIT
"""tools/dev_bench.py: the configurations written for the dev fixtures."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

TOOL = Path(__file__).resolve().parents[1] / "tools" / "dev_bench.py"
if not TOOL.exists():
    pytest.skip("tools/ is not in this tree", allow_module_level=True)
_spec = importlib.util.spec_from_file_location("dev_bench", TOOL)
dev_bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dev_bench)

# The parts of UHF run D's uhf-dev.yaml that `configure` touches.
D_YAML = """\
flag: {strategy: s.yaml}
calibrate: {model: {source: lsm}}
apply:
  targets:
    - field: [gcal, target]
      tables: [K, F, B, Df]
      gainfield: [p, s, p, ""]
      interp: [linear, linear, linear, nearest]
    - field: [fcal]
      tables: [K, G, B]
      interp: [linear, linear, linear]
image: {size: [6144, 6144], scale: 3asec, average_channels: 4, channels_out: 8}
selfcal: {rounds: 2, terms: [{type: Sp, solint: 120}, {type: Sa, solint: 120}]}
run: {stages: [flag]}
"""
STRATEGY = """\
strategies:
    -
        name: background_static_mask
        task: apply_static_mask
        kwargs:
            accumulation_mode: "or"
            uvrange: "0~700"
    -
        name: flag_autos
        task: flag_autos
"""


@pytest.fixture
def d_cfg(tmp_path):
    d = tmp_path / "cfg"
    d.mkdir()
    (d / "uhf-dev.yaml").write_text(D_YAML)
    (d / "s.yaml").write_text(STRATEGY)
    return d


def configured(name, d_cfg, out):
    out.mkdir()
    path, _ = dev_bench.configure(name, d_cfg, out)
    return yaml.safe_load(path.read_text())


def test_dev_smoke_configuration_is_frozen(d_cfg, tmp_path):
    """Archived dev-smoke hashes depend on this configuration: a change here
    needs a new name, not a new digest."""
    cfg = configured("dev-smoke", d_cfg, tmp_path / "o")
    assert Path(cfg["flag"].pop("strategy")) == d_cfg / "s.yaml"
    text = yaml.safe_dump(cfg, sort_keys=False)
    assert (
        hashlib.sha256(text.encode()).hexdigest()
        == "1a9f281d33c2ea87d02cb7bfdf1a59f78892b83ae6f004305d9e23faf3644fbe"
    )
    assert [p.name for p in (tmp_path / "o").iterdir()] == ["dev-smoke.yaml"]


def test_dev_smoke_sky_differs_in_the_mask_and_f_only(d_cfg, tmp_path):
    smoke = configured("dev-smoke", d_cfg, tmp_path / "a")
    sky = configured("dev-smoke-sky", d_cfg, tmp_path / "b")
    strategy = Path(sky["flag"].pop("strategy"))
    smoke["flag"].pop("strategy")
    assert strategy.read_bytes().decode() == STRATEGY.replace(
        '            uvrange: "0~700"\n', ""
    )
    assert (d_cfg / "s.yaml").read_text() == STRATEGY
    target = sky["apply"]["targets"][0]
    assert target == yaml.safe_load(D_YAML)["apply"]["targets"][0]
    assert smoke["apply"]["targets"][0]["tables"] == ["K", "B", "Df"]
    sky["apply"] = smoke["apply"]
    assert sky == smoke
    assert dev_bench.CONFIGS["dev-smoke-sky"]["fixture"] == "dev-smoke"


def test_dev_smoke_sd_differs_in_the_selfcal_term_only(d_cfg, tmp_path):
    """Issue #492: dev-smoke with one Sd round. `average_time` must be false
    (the config check refuses it with an Sd term) and `solver_flags` stays
    at its default, where `auto` runs the mad_flags pass for Sd terms."""
    smoke = configured("dev-smoke", d_cfg, tmp_path / "a")
    sd = configured("dev-smoke-sd", d_cfg, tmp_path / "b")
    selfcal = sd.pop("selfcal")
    assert selfcal == {
        "rounds": 1,
        "terms": [{"type": "Sd", "solint": 120}],
        "average_time": False,
    }
    assert smoke.pop("selfcal")["terms"] == [{"type": "Sp", "solint": 120}]
    assert sd == smoke
    assert dev_bench.CONFIGS["dev-smoke-sd"]["fixture"] == "dev-smoke"
    assert [p.name for p in (tmp_path / "b").iterdir()] == ["dev-smoke-sd.yaml"]


def test_dev_smoke_sd_passes_the_config_check_where_average_time_refuses(
    d_cfg, tmp_path
):
    """The override the configuration exists for: D's `average_time: true`
    with an Sd term is a refusal, the configuration's `false` is not."""
    core_config = pytest.importorskip("snel.core_config")
    sd = configured("dev-smoke-sd", d_cfg, tmp_path / "o")["selfcal"]
    for average_time, refused in ((False, False), (True, True)):
        cfg, errors = core_config.resolve(
            {"version": 1, "selfcal": {**sd, "average_time": average_time}}
        )
        assert not errors
        paths = [r.path for r in core_config.refusals(cfg, ["selfcal"])]
        assert ("selfcal.average_time" in paths) is refused
        assert core_config.selfcal_solver_flags(cfg["selfcal"])["mode"] == "quartical"


def test_dev_smoke_sky_sd_is_sky_with_the_sd_round(d_cfg, tmp_path):
    """Issue #520: dev-smoke-sky (the mask on every baseline, F applied, so
    the target holds its field and the Sd solve converges) with
    dev-smoke-sd's selfcal settings, and nothing else of either changed."""
    sky = configured("dev-smoke-sky", d_cfg, tmp_path / "a")
    sd = configured("dev-smoke-sd", d_cfg, tmp_path / "b")
    sky_sd = configured("dev-smoke-sky-sd", d_cfg, tmp_path / "c")
    assert sky_sd["selfcal"] == sd["selfcal"]
    assert sky_sd["selfcal"]["terms"] == [{"type": "Sd", "solint": 120}]
    assert sky_sd["selfcal"]["average_time"] is False
    assert "solver_flags" not in sky_sd["selfcal"]
    # its own copy of the strategy without the mask's uvrange, as sky's
    strategy = Path(sky_sd["flag"].pop("strategy"))
    assert strategy == tmp_path / "c" / "dev-smoke-sky-sd-strategy.yaml"
    assert strategy.read_bytes() == Path(sky["flag"].pop("strategy")).read_bytes()
    assert "uvrange" not in strategy.read_text()
    # F stays in the target's chain, where dev-smoke-sd drops it
    assert sky_sd["apply"] == sky["apply"] == yaml.safe_load(D_YAML)["apply"]
    assert sd["apply"]["targets"][0]["tables"] == ["K", "B", "Df"]
    sky_sd.pop("selfcal")
    sky.pop("selfcal")
    assert sky_sd == sky
    spec = dev_bench.CONFIGS["dev-smoke-sky-sd"]
    assert spec["fixture"] == "dev-smoke"
    assert spec["stages"] == dev_bench.CONFIGS["dev-smoke-sky"]["stages"]
    assert sorted(p.name for p in (tmp_path / "c").iterdir()) == [
        "dev-smoke-sky-sd-strategy.yaml",
        "dev-smoke-sky-sd.yaml",
    ]


def test_dev_smoke_sky_sd_passes_the_config_check(d_cfg, tmp_path):
    core_config = pytest.importorskip("snel.core_config")
    selfcal = configured("dev-smoke-sky-sd", d_cfg, tmp_path / "o")["selfcal"]
    cfg, errors = core_config.resolve({"version": 1, "selfcal": selfcal})
    assert not errors
    paths = [r.path for r in core_config.refusals(cfg, ["selfcal"])]
    assert "selfcal.average_time" not in paths
    assert core_config.selfcal_solver_flags(cfg["selfcal"])["mode"] == "quartical"


def test_the_sky_configurations_are_frozen(d_cfg, tmp_path):
    """Archived hashes of the named configurations depend on their
    settings: the sky pair differ from dev-smoke and dev-smoke-sd in the
    strategy and the apply chain only."""
    for plain, sky in (
        ("dev-smoke", "dev-smoke-sky"),
        ("dev-smoke-sd", "dev-smoke-sky-sd"),
    ):
        a = configured(plain, d_cfg, tmp_path / plain)
        b = configured(sky, d_cfg, tmp_path / sky)
        for cfg in (a, b):
            cfg["flag"].pop("strategy")
            cfg.pop("apply")
        assert a == b


def test_mask_all_baselines_refuses_another_strategy(tmp_path):
    for text in ("strategies:\n", STRATEGY + STRATEGY):
        (tmp_path / "s.yaml").write_text(text)
        with pytest.raises(ValueError, match="uvrange"):
            dev_bench.mask_all_baselines(tmp_path / "s.yaml", tmp_path / "o.yaml")


def test_memory_estimate_is_hashed_without_measured_memory(tmp_path):
    """gemclean's `memory_estimate` holds the resident memory at the check and
    what is made from it; two runs differing only there hash the same, and
    `bytes` outside the estimate still counts."""

    def report(resident, top=7):
        return {
            "bytes": top,
            "memory_estimate": {
                "limit_gib": 8,
                "bytes": 3e9 + resident,
                "gib": (3e9 + resident) / 2**30,
                "margin": 1.15,
                "phases": [{"phase": "psf 2n", "bytes": 2e9 + resident}],
                "inputs": {
                    "n": 512,
                    "kept_cells": [10],
                    "resident": resident,
                    "resident_peak": resident + 1,
                    "cache_hold": resident // 2,
                    "channels_at_once": 1 + resident % 2,
                    "threads": 8,
                },
            },
        }

    paths = []
    for i, r in enumerate((report(1000), report(2001), report(1000, top=8))):
        paths.append(tmp_path / f"r{i}.json")
        paths[-1].write_text(json.dumps(r))
    a, b, c = (dev_bench.file_hash(p) for p in paths)
    assert a == b
    assert a != c
    kept = dev_bench._stable(report(1000))["memory_estimate"]
    assert kept["inputs"] == {"n": 512, "kept_cells": [10], "threads": 8}
    assert kept["phases"] == [{"phase": "psf 2n"}]


def test_flag_versions_are_hashed_without_the_save_time(tmp_path):
    """Issue #457: `<ms>.flagversions` is hashed per stage; two runs that
    differ only in the time in a version's name (in the path, table.dat, the
    version list and the journal) or in the journal's pid, host and times
    hash the same, and a flag bit or another name still counts."""

    def run(root, stamp, pid, flag=b"\x00", name="apply"):
        ms = root / "x.ms"
        top = root / "x.ms.flagversions"
        version = top / f"flags.snel_{name}_{stamp}"
        version.mkdir(parents=True)
        (version / "table.dat").write_bytes(
            b"desc snel_" + name.encode() + b"_" + stamp.encode()
        )
        (version / "table.f0_TSM1").write_bytes(flag * 16)
        (version / "table.lock").write_bytes(stamp.encode())
        (top / "FLAG_VERSION_LIST").write_text(
            f"snel_original : x\nrang_{name}_{stamp} : y\n"
        )
        journal = {
            "state": "closed",
            "ms": str(ms),
            "flag_backup": f"snel_{name}_{stamp}",
            "pid": pid,
            "host": f"h{pid}",
            "started": stamp,
            "finished": stamp,
        }
        (top / "snel-writeback.json").write_text(json.dumps(journal))
        return dev_bench.flagversion_hashes(ms, str(root))

    a = run(tmp_path / "a", "20261210T161609Z", 1)
    b = run(tmp_path / "b", "20261210T162450Z", 2)
    assert a == b
    assert "flags.snel_apply_<time>/table.dat" in a
    assert "flags.snel_apply_<time>/table.lock" not in a
    assert run(tmp_path / "c", "20261210T162450Z", 2, flag=b"\x01") != a
    assert run(tmp_path / "d", "20261210T162450Z", 2, name="flag") != a
    assert dev_bench.flagversion_hashes(tmp_path / "none.ms") == {}


def test_host_load(monkeypatch):
    load = (0.8, 1.0, 1.2)
    monkeypatch.setattr(dev_bench.os, "getloadavg", lambda: load, raising=False)
    assert dev_bench.host_load() == load
    monkeypatch.delattr(dev_bench.os, "getloadavg")
    assert dev_bench.host_load() is None


def test_pressure_totals_and_io_note(tmp_path):
    """Issue #494: a PSI file's totals in seconds; a stage whose I/O wait
    passes 2 s and 10 % of its wall gets a note, and compare_times shows
    wall, CPU and wait of both runs."""
    psi = tmp_path / "io.pressure"
    psi.write_text(
        "some avg10=0.00 avg60=0.00 avg300=0.02 total=2500000\n"
        "full avg10=0.00 avg60=0.00 avg300=0.02 total=1000000\n"
    )
    assert dev_bench._pressure(str(psi)) == {"some": 2.5, "full": 1.0}
    assert dev_bench._pressure(str(tmp_path / "absent")) is None
    assert dev_bench._pressure(None) is None

    quiet = {
        "seconds": 21.2,
        "cpu_seconds": 60.0,
        "io": {"cgroup_io_some_seconds": 1.5},
    }
    slow = {
        "seconds": 36.4,
        "cpu_seconds": 60.3,
        "io": {"cgroup_io_some_seconds": 15.0},
    }
    sampled = {"seconds": 36.4, "io": {"d_state_seconds": 14.0}}
    assert dev_bench.io_note("apply", quiet) is None
    assert "waited 15.0 s of its 36.4 s" in dev_bench.io_note("apply", slow)
    assert "waited 14.0 s" in dev_bench.io_note("apply", sampled)
    assert dev_bench.io_note("apply", {"seconds": 5.0, "io": {}}) is None

    lines = dev_bench.compare_times(
        {"stages": {"apply": slow}}, {"stages": {"apply": quiet, "flag": quiet}}
    )
    assert lines == [
        "apply: wall 21.2 -> 36.4 s, CPU 60.0 -> 60.3 s, I/O wait 1.5 -> 15.0 s"
    ]


def test_run_stage_records_cpu_and_io(tmp_path):
    """run_stage runs `<snelkat> <stage> CONFIG MS --run-dir RUN` and adds
    the CPU seconds and an `io` record (Linux figures, or empty)."""
    import sys

    script = tmp_path / "stage.py"
    script.write_text(
        "import sys, pathlib\n"
        "pathlib.Path(sys.argv[-1]).mkdir()\n"
        "(pathlib.Path(sys.argv[-1]) / 'out.bin').write_bytes(b'x' * 1000)\n"
    )
    run = tmp_path / "run"
    rec = dev_bench.run_stage(
        sys.executable, str(script), "c.yaml", "x.ms", run, tmp_path / "s.log", None
    )
    assert rec["rc"] == 0 and (run / "out.bin").exists()
    assert set(rec) >= {"seconds", "cpu_seconds", "io"}
    if sys.platform == "linux":
        assert rec["io"]["write_gb"] >= 0 and rec["io"]["dirty_gb_at_start"] >= 0
