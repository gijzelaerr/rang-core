# SPDX-License-Identifier: MIT
"""#399 follow-on (research/flag-then-average-399.md): `average` makes
`rang-core run` flag the MS at its own resolution, average it, and run the
later stages on the average, as the three-command recipe does by hand."""

import json
import shutil

import numpy as np
import pytest
from rang import core_cli, core_config, core_ms, core_ms_write, core_pipeline

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

COLUMNS = ("FLAG", "DATA", "WEIGHT_SPECTRUM", "CORRECTED_DATA")


def _w2():
    import test_w2_commands

    return test_w2_commands


def _columns(ms):
    with core_ms.open_table(str(ms)) as t:
        return {c: t.getcol(c) for c in COLUMNS}


def _run(*argv):
    return core_cli.dispatch(["--no-receipt", *map(str, argv)])


@pytest.fixture
def two(tmp_path):
    """The same MS twice, and a configuration with and without `average`."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    ms_a = _w2().make_ms(a / "w2.ms")
    ms_b = b / "w2.ms"
    shutil.copytree(ms_a, ms_b)
    stages = "run:\n  stages: [flag, calibrate, apply]\n"
    with_avg = _w2().write_config(a, stages + "average: {chanbin: 2}\n")
    without = _w2().write_config(b, stages)
    return ms_a, ms_b, with_avg, without


def test_run_equals_the_recipe_by_hand(two, capsys):
    ms_a, ms_b, with_avg, without = two
    _run("run", with_avg, ms_a)
    out = ms_a.with_name("w2-avg2.ms")
    assert out.is_dir() and (out / core_pipeline.AVERAGE_RECORD).is_file()
    native = json.loads((ms_a.with_name("w2.ms.rang-run") / "state.json").read_text())
    assert list(native["stages"]) == ["flag"]
    averaged = json.loads(
        (out.with_name("w2-avg2.ms.rang-run") / "state.json").read_text()
    )
    assert sorted(averaged["stages"]) == ["apply", "calibrate"]

    # The recipe: flag, split, then the later stages on the split.
    _run("flag", without, ms_b)
    from rang import split

    split.split(ms_b, ms_b.with_name("w2-avg2.ms"), chanbin=2)
    _run("calibrate", without, ms_b.with_name("w2-avg2.ms"))
    _run("apply", without, ms_b.with_name("w2-avg2.ms"))
    got, want = _columns(out), _columns(ms_b.with_name("w2-avg2.ms"))
    for name in COLUMNS:
        assert np.array_equal(got[name], want[name], equal_nan=True), name
    with core_ms.open_table(str(ms_a)) as ta, core_ms.open_table(str(ms_b)) as tb:
        assert np.array_equal(ta.getcol("FLAG"), tb.getcol("FLAG"))

    # A second run skips every stage and reuses the average.
    capsys.readouterr()
    _run("run", with_avg, ms_a)
    err = capsys.readouterr().err
    assert "is up to date, reused" in err
    assert err.count("skipped") == 3


def test_a_foreign_or_stale_average_is_refused(two, capsys):
    ms_a, _, with_avg, _ = two
    out = ms_a.with_name("w2-avg2.ms")
    out.mkdir()
    with pytest.raises(SystemExit) as exc:
        _run("run", with_avg, ms_a)
    assert exc.value.code == 2
    assert "not written by rang-core run's average step" in capsys.readouterr().err
    shutil.rmtree(out)
    _run("run", with_avg, ms_a)
    # The MS changes outside rang-core: refused, then --force average.
    with core_ms_write.open_table(ms_a, readonly=False) as t:
        flag = t.getcol("FLAG")
        flag[0] = True
        t.putcol("FLAG", flag)
    with pytest.raises(SystemExit):
        _run("run", with_avg, ms_a)
    assert "averaged from other input" in capsys.readouterr().err
    capsys.readouterr()
    _run("run", with_avg, ms_a, "--force", "average")
    err = capsys.readouterr().err
    assert "w2-avg2.ms.rang-run kept as w2-avg2.ms.rang-run.replaced-" in err
    assert "calibrate: running\n" in err and "apply: running\n" in err
    assert _columns(out)["FLAG"][0].all()


def test_flag_rerun_by_rang_rewrites_the_average(two, capsys):
    ms_a, _, with_avg, _ = two
    _run("run", with_avg, ms_a)
    capsys.readouterr()
    _run("run", with_avg, ms_a, "--force", "flag")
    err = capsys.readouterr().err
    assert "writing it again" in err and "apply: running\n" in err


def test_average_is_off_by_default_and_checked():
    config, errors = core_config.resolve({"version": 1})
    assert not errors and not core_pipeline.average_on(config)
    assert config["average"] == {"chanbin": 1, "timebin": 0.0, "out": None}
    for bad, key in (
        ({"chanbin": 0}, "average.chanbin"),
        ({"timebin": -1.0}, "average.timebin"),
    ):
        with pytest.raises(core_config.ConfigError) as exc:
            core_config.validate({"version": 1, "average": bad}, ["flag"])
        assert key in str(exc.value)


def test_from_caracal_maps_a_transform_before_flag_to_average():
    from rang import caracal_config

    caracal = {
        "schema_version": "1.1.0",
        "obsconf": {"fcal": ["J1939-6342"], "gcal": ["J1939-6342"], "target": ["T"]},
        "transform": {
            "enable": True,
            "field": "calibrators",
            "split_field": {"enable": True, "chan_avg": 8, "time_avg": "16s"},
        },
        "flag": {"enable": True, "flag_rfi": {"enable": True, "flagger": "tricolour"}},
        "transform__2": {
            "enable": True,
            "split_field": {"enable": True, "chan_avg": 4},
        },
    }
    converted = caracal_config.convert(caracal)
    assert converted.config["average"] == {"chanbin": 8, "timebin": 16.0}
    assert any("averages before CARACal flags" in n for n in converted.notes)
    unmapped = dict(converted.unmapped)
    assert "transform.split_field.chan_avg" not in unmapped
    assert any(p.startswith("transform__2") for p in unmapped)
    caracal["transform"]["split_field"] = {
        "enable": True,
        "chan_avg": 1,
        "time_avg": "",
    }
    assert "average" not in caracal_config.convert(caracal).config


def test_config_check_warns_when_nothing_follows_flag(tmp_path):
    config = _w2().write_config(
        tmp_path, "run: {stages: [flag]}\naverage: {chanbin: 4}\n"
    )
    _, _, warnings = core_pipeline.check_config(config)
    assert any("no stage after flag" in w for w in warnings)
