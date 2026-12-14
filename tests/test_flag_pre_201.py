"""Issue #201: `flag.pre`, flagdata calls run in the flag stage before the
strategy, through its write-back session and flag version; byte-identical to
running the same `rang-core flagdata` commands then `rang-core flag`."""

import json
import shutil

import numpy as np
import pytest
from rang.formats import flagversions
from test_w2_commands import cli, column, make_ms, pytestmark, write_config  # noqa: F401

STEPS = [
    ("mode=manual", "antenna=m000&m001", "spw=0:0~3"),
    ("mode=quack", "quackinterval=8", "quackincrement=True"),
    ("mode=clip", "clipminmax=[0,2.5]"),
    ("mode=shadow",),
    ("mode=elevation", "lowerlimit=15"),
]
PRE = (
    "  pre:\n"
    "    - {mode: manual, antenna: 'm000&m001', spw: '0:0~3'}\n"
    "    - {mode: quack, quackinterval: 8, quackincrement: true}\n"
    "    - {mode: clip, clipminmax: [0, 2.5]}\n"
    "    - {mode: shadow}\n"
    "    - {mode: elevation, lowerlimit: 15}\n"
)


def _with_pre(tmp_path, pre):
    path = write_config(tmp_path, name="pre.yaml")
    text = path.read_text(encoding="utf-8").replace(
        "flag: {strategy: strategy.yaml}", "flag:\n  strategy: strategy.yaml\n" + pre
    )
    path.write_text(text, encoding="utf-8")
    return path


def test_flag_pre_equals_flagdata_then_flag(tmp_path, capsys):
    one = make_ms(tmp_path / "one.ms")
    two = tmp_path / "two.ms"
    shutil.copytree(one, two)
    for step in STEPS:
        cli("flagdata", one, *step, "flagbackup=False")
    capsys.readouterr()
    cli("--no-receipt", "flag", write_config(tmp_path), one)
    assert not np.array_equal(column(one, "FLAG"), column(two, "FLAG"))
    cli("--no-receipt", "flag", _with_pre(tmp_path, PRE), two)
    assert np.array_equal(column(one, "FLAG"), column(two, "FLAG"))
    assert np.array_equal(column(one, "FLAG_ROW"), column(two, "FLAG_ROW"))
    # one flag version for the whole stage, its rang_original the flags before pre
    names = [n for n, _ in flagversions.versions(two)]
    assert names[0] == "rang_original" and len(names) == 2
    summary = json.loads(
        (two.with_name("two.ms.rang-run") / "flag" / "summary.json").read_text(
            encoding="utf-8"
        )
    )
    assert [p["mode"] for p in summary["pre"]] == [
        "manual",
        "quack",
        "clip",
        "shadow",
        "elevation",
    ]
    assert summary["pre"][0]["flagged_after"] > summary["pre"][0]["flagged_before"]


@pytest.mark.parametrize(
    ("pre", "want"),
    [
        ("  pre: [{mode: summary}]\n", "flag.pre[0] (mode summary)"),
        ("  pre: [{mode: manual, antena: m000}]\n", "unknown keyword antena"),
        ("  pre: [{mode: manual, field: NOPE}]\n", "flag.pre[0] (mode manual)"),
        ("  pre: [{mode: quack, flagbackup: true}]\n", "flagbackup"),
    ],
)
def test_a_bad_pre_call_is_refused_before_anything_is_written(
    tmp_path, capsys, pre, want
):
    ms = make_ms(tmp_path / "x.ms")
    before = column(ms, "FLAG")
    with pytest.raises(SystemExit) as exc:
        cli("--no-receipt", "flag", _with_pre(tmp_path, pre), ms)
    assert exc.value.code == 2
    assert want in capsys.readouterr().err
    assert np.array_equal(column(ms, "FLAG"), before)
    assert flagversions.versions(ms) == []


def test_pre_must_be_a_list_of_calls():
    from rang import core_config

    _, errors = core_config.resolve({"version": 1, "flag": {"pre": [{"x": 1}]}})
    assert any(p == "flag.pre" for p, _ in errors)
