# SPDX-License-Identifier: MIT
"""Issue #96: `refant: auto-quality`, a reference antenna chosen by the
calibrators' data (snel.cal_refant_quality)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from snel import cal_refant, cal_refant_quality, core_config, core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w2_for_rq", ROOT / "tests/test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w2)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def test_bands_of_five_per_cent_below_the_best():
    band = cal_refant_quality._band
    assert [band(v, 1.0) for v in (1.0, 0.96, 0.95, 0.94, 0.5)] == [0, 0, 1, 1, 10]


def test_the_value_parses_and_is_recognised():
    raw = core_config.loads("version: 1\ncalibrate: {refant: auto-quality}\n")
    config, errors = core_config.resolve(raw)
    assert not errors and config["calibrate"]["refant"] == ["auto-quality"]
    assert cal_refant.is_quality(config["calibrate"]["refant"])
    assert not cal_refant.is_auto(config["calibrate"]["refant"])
    assert cal_refant.is_chosen(["auto"]) and cal_refant.is_chosen(["auto-quality"])


def _flag_antenna(ms, ant, fraction):
    """Flag `fraction` of antenna `ant`'s calibrator rows (field 0)."""
    with core_ms_write.open_table(ms, readonly=False) as t:
        a1, a2, fid = t.getcol("ANTENNA1"), t.getcol("ANTENNA2"), t.getcol("FIELD_ID")
        flag = t.getcol("FLAG")
        rows = np.flatnonzero(((a1 == ant) | (a2 == ant)) & (fid == 0))
        flag[rows[: int(len(rows) * fraction)]] = True
        t.putcol("FLAG", flag)


@needs_writer
def test_a_flagged_antenna_is_not_chosen(tmp_path):
    ms = w2.make_ms(tmp_path / "x.ms")
    _flag_antenna(ms, 0, 0.9)
    config, _ = core_config.resolve(
        core_config.loads("version: 1\nfields: {fcal: [CAL], target: [TGT]}\n")
    )
    names, record = cal_refant.quality_choice(config, ms)
    assert len(names) == 3 and "m000" not in names
    assert record["mode"] == "auto-quality" and record["fields"] == [0]
    assert record["names"] == names
    ranking = {r["name"]: r for r in record["ranking"]}
    assert ranking["m000"]["unflagged"] < min(
        r["unflagged"] for n, r in ranking.items() if n != "m000"
    )
    assert [r["name"] for r in record["ranking"]][:3] == names
    # deterministic
    assert cal_refant.quality_choice(config, ms) == (names, record)


@needs_writer
def test_calibrate_records_the_ranking_and_uses_the_names(tmp_path):
    ms = w2.make_ms(tmp_path / "x.ms")
    _flag_antenna(ms, 0, 0.9)
    (tmp_path / "strategy.yaml").write_text(w2.STRATEGY, encoding="utf-8")
    config = tmp_path / "config.yaml"
    config.write_text(
        "version: 1\n"
        "fields: {fcal: [CAL], target: [TGT]}\n"
        "flag: {strategy: strategy.yaml}\n"
        "calibrate:\n"
        "  refant: auto-quality\n"
        "  primary:\n"
        "    terms: [{type: K, solint: inf}]\n"
        "run: {stages: [flag, calibrate]}\n",
        encoding="utf-8",
    )
    w2.cli("run", config, ms)
    summary = json.loads(
        (ms.with_name(ms.name + ".snel-run") / "calibrate" / "summary.json").read_text(
            "utf-8"
        )
    )
    record = summary["refant_auto"]
    assert record["mode"] == "auto-quality" and "m000" not in record["names"]
    # the K table is referenced to the first chosen antenna
    from snel import core_ms

    first = int(record["names"][0][1:])
    with core_ms.open_table(
        ms.with_name(ms.name + ".snel-run") / "calibrate" / "K"
    ) as t:
        fparam, ant = t.getcol("FPARAM"), t.getcol("ANTENNA1")
    assert np.all(fparam[ant == first] == 0) and np.any(fparam[ant != first] != 0)


@needs_writer
def test_no_calibrator_field_is_a_problem(tmp_path):
    ms = w2.make_ms(tmp_path / "x.ms")
    config, _ = core_config.resolve(
        core_config.loads(
            "version: 1\nfields: {target: [TGT]}\ncalibrate: {refant: auto-quality}\n"
        )
    )
    got = cal_refant.problems(config, ms)
    assert got and "no calibrator field" in got[0]
