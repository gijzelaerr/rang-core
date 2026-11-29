# SPDX-License-Identifier: MIT
"""`rang-core run` with calibrate and apply on an MSv4 store
(research/msv4-apply.md), on the synthetic store of test_msv4_calibrate.
The gate (against the MSv2 stage on converted MSs) is the note's harness;
these tests check the wiring: the corrected group is added with the base
values and read back, the corrected values equal the apply kernel on the
store's rows, processes and chunks change no bit, only the stated files
change, flag versions restore and a forced rerun repeats the bytes.
Everything skips without the `[msv4]` extra."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import test_msv4_calibrate as cal_tests
from rang import msv4

pytestmark = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """test_msv4_calibrate's synthetic store."""
    return cal_tests.store.__wrapped__(tmp_path_factory)


CONFIG = """\
version: 1
{data}run: {{stages: [calibrate, apply]}}
calibrate:
  primary:
    field: [all]
    terms:
      - {{type: complex, name: TA, solint: int, freqint: 4, max_iterations: 30}}
      - {{type: complex, name: TB, solint: inf, freqint: 2, max_iterations: 60}}
apply:
  targets: [{{field: [all], tables: [TA, TB]}}]
{apply}"""


def _files(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


def _cli(*argv):
    from rang import core_cli

    return core_cli.dispatch(["--no-pin-threads", *[str(a) for a in argv]])


def _run(store, work, data="", apply="", force=()):
    work.mkdir(exist_ok=True)
    s = work / "s.ps.zarr"
    if not s.exists():
        shutil.copytree(store, s)
    config = work / "c.yaml"
    config.write_text(CONFIG.format(data=data, apply=apply), encoding="utf-8")
    _cli("run", config, s, *[a for f in force for a in ("--force", f)])
    return s


def _corrected(s):
    source = msv4.StoreSource(s)
    rows = np.arange(source.nrows)
    return (
        source.getcol_rows("CORRECTED_DATA", rows),
        source.getcol_rows("FLAG", rows),
    )


def test_apply_adds_the_group_and_writes_only_what_it_says(store, tmp_path):
    before = _files(store)
    s = _run(store, tmp_path / "a")
    after = _files(s)
    changed = {k for k in after if before.get(k) != after[k]}
    for k in changed:
        top = k.split("/")
        assert (
            k == "zarr.json"
            or (len(top) == 2 and top[1] == "zarr.json")
            or top[1] in ("VISIBILITY_CORRECTED", "FLAG")
        ), k
    assert set(before) <= set(after)
    ps = msv4.open_processing_set(s)
    for name in ps.names:
        part = ps.partition(name, "corrected")
        assert part.weight_variable == "WEIGHT"
    data, flag = _corrected(s)
    base = msv4.StoreSource(store)
    rows = np.arange(base.nrows)
    assert not np.array_equal(data, base.getcol_rows("DATA", rows))
    assert (flag | base.getcol_rows("FLAG", rows)).sum() == flag.sum()
    versions = Path(str(s) + ".flagversions")
    text = (versions / "FLAG_VERSION_LIST").read_text(encoding="utf-8")
    assert "rang_original" in text and "rang_apply_" in text
    journal = json.loads((versions / "rang-writeback.json").read_text(encoding="utf-8"))
    assert journal["state"] == "closed" and journal["written"] == ["FLAG"]
    from rang import msv4_flags

    msv4_flags.restore_flags(s, "rang_original")
    restored = _files(s)
    assert all(restored[k] == before[k] for k in before if "/FLAG/" in k)


def test_apply_equals_the_kernel_on_the_store_rows(store, tmp_path):
    """TA then TB applied with `cal_apply.apply_jones` to the store's rows."""
    from rang import cal_apply, core_config, core_pipeline
    from rang.formats import quartical_store

    s = _run(store, tmp_path / "k")
    got, got_flag = _corrected(s)
    config = core_config.validate_file(
        tmp_path / "k" / "c.yaml", ["calibrate", "apply"]
    )
    info = msv4.calibrate_info(store, config)
    base = msv4.StoreSource(store)
    rows = np.arange(base.nrows)
    data = base.getcol_rows("DATA", rows)
    flag = base.getcol_rows("FLAG", rows)
    a1, a2 = info["rows"]["ANTENNA1"], info["rows"]["ANTENNA2"]
    summary = json.loads(
        (Path(str(s) + ".rang-run") / "calibrate" / "summary.json").read_text("utf-8")
    )
    for table in summary["tables"]:
        for p in quartical_store.read_term(table["store"], table["name"]):
            fid = info["fields"].index(p.attrs["FIELD_NAME"])
            sel = np.flatnonzero(
                (info["rows"]["FIELD_ID"] == fid)
                & (info["rows"]["SCAN_NUMBER"] == p.attrs["SCAN_NUMBER"])
            )
            order = sel[np.argsort(info["rows"]["TIME"][sel], kind="stable")]
            tb, fb, _, _ = core_pipeline.solution_grid(
                info["rows"]["TIME"][order], 8, info["chan_freq"],
                table["solint"], table["freqint"],
            )  # fmt: skip
            gains = p.gains_2x2()[:, :, :, 0]
            valid = (np.asarray(p["gain_flags"])[:, :, :, 0] == 0) & np.isfinite(
                gains
            ).all(axis=(-1, -2))
            out, oflag = cal_apply.apply_jones(
                data[order], flag[order], a1[order], a2[order], gains, valid, tb, fb
            )
            data[order], flag[order] = out, oflag
    assert got.tobytes() == data.tobytes()
    assert got_flag.tobytes() == flag.tobytes()


def test_processes_chunks_and_a_forced_rerun_change_no_bit(store, tmp_path):
    one = _corrected(_run(store, tmp_path / "one"))
    pool = _corrected(
        _run(store, tmp_path / "pool", "data: {processes: 2, threads: 2}\n")
    )
    chunks = _corrected(_run(store, tmp_path / "chunks", "data: {chunk_rows: 7}\n"))
    again = _corrected(_run(store, tmp_path / "one", force=("apply",)))
    for other in (pool, chunks, again):
        assert one[0].tobytes() == other[0].tobytes()
        assert one[1].tobytes() == other[1].tobytes()


@pytest.mark.parametrize(
    "apply, message",
    [
        ("  column: MODEL_DATA\n", "CORRECTED_DATA"),
        ("  parang: true\n", "parang"),
        ("  reweight: {mode: residual}\n", "reweight"),
    ],
)
def test_refused_before_anything_is_written(store, tmp_path, capsys, apply, message):
    work = tmp_path / "r"
    work.mkdir()
    s = work / "s.ps.zarr"
    shutil.copytree(store, s)
    before = _files(s)
    config = work / "c.yaml"
    config.write_text(CONFIG.format(data="", apply=apply), encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _cli("run", config, s)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err
    assert _files(s) == before
