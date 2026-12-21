# SPDX-License-Identifier: MIT
"""Steps L1 and L2 (#196): `flag.line_safe`, line-safe flagging in the
flag stage, against the L-0 rules of research/l1-line-gate.md: the
protected channels keep their flags from before the strategy and are
extended by CASA's growfreq rule; Galactic HI is flagged on calibrators
only; the default changes nothing and leaves every stage hash."""

import copy
import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_config, core_ms, core_ms_write, line_flag

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_w2_commands", ROOT / "tests" / "test_w2_commands.py"
)
w2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w2)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _config(**flag):
    raw = {
        "schema": "snel-config",
        "version": 1,
        "flag": {"strategy": "s.yaml", **flag},
    }
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def test_default_is_off_and_leaves_every_stage_hash():
    base = _config()
    assert base["flag"]["line_safe"] == {
        "protect": [],
        "growfreq": 50.0,
        "galactic_hi": "none",
    }
    without = copy.deepcopy(base)
    del without["flag"]["line_safe"]
    for stage in core_config.STAGES:
        assert core_config.stage_hash(base, stage) == core_config.stage_hash(
            without, stage
        )
    on = _config(line_safe={"protect": ["5~8"]})
    assert core_config.stage_hash(on, "flag") != core_config.stage_hash(base, "flag")
    assert core_config.stage_hash(on, "calibrate") == core_config.stage_hash(
        base, "calibrate"
    )
    hi = _config(line_safe={"galactic_hi": "calibrators"})
    assert core_config.stage_hash(hi, "flag") != core_config.stage_hash(base, "flag")


def test_protect_and_extend_by_hand():
    rng = np.random.default_rng(3)
    before = rng.random((5, 10, 2)) < 0.1
    flag = before | (rng.random((5, 10, 2)) < 0.3)
    protect = np.zeros(10, bool)
    protect[3:5] = True
    out, counts = line_flag.protect_and_extend(flag, before, protect, 50.0)
    free = ~protect
    for r in range(5):
        for c in range(2):
            np.testing.assert_array_equal(out[r, free, c], flag[r, free, c])
            if flag[r, free, c].mean() > 0.5:
                assert out[r, protect, c].all()
            else:
                np.testing.assert_array_equal(out[r, protect, c], before[r, protect, c])
    assert counts["restored"] == int((flag[:, protect] != before[:, protect]).sum())
    # Exactly growfreq per cent does not extend (CASA: more than).
    flag = np.zeros((1, 10, 1), bool)
    flag[0, [0, 1, 2, 5], 0] = True  # 4 of the 8 unprotected = 50 %
    out, counts = line_flag.protect_and_extend(flag, flag, protect, 50.0)
    assert not out[0, protect, 0].any() and counts["extended"] == 0
    out, counts = line_flag.protect_and_extend(flag, flag, protect, 49.0)
    assert out[0, protect, 0].all() and counts["extended"] == 2
    # Nothing protected: unchanged.
    out, counts = line_flag.protect_and_extend(
        flag, before[:1, :, :1], np.zeros(10, bool), 0
    )
    np.testing.assert_array_equal(out, flag)


def test_overlap_and_ranges():
    freq = 1419.0e6 + 0.2e6 * np.arange(16)
    hi = line_flag.overlap_channels(freq, np.full(16, 0.2e6), *line_flag.GALACTIC_HI_HZ)
    # Channel 3 (1419.6, edge 1419.7) misses; 4 (1419.8) to 11 (1421.2) and
    # 12 (1421.4, lower edge 1421.3) overlap.
    assert np.flatnonzero(hi).tolist() == list(range(4, 13))
    mask = line_flag.protected_channels(["2~3", "1421.0~1421.1MHz"], freq)
    assert np.flatnonzero(mask).tolist() == [2, 3, 10]
    with pytest.raises(ValueError):
        line_flag.protected_channels(["nonsense"], freq)


def _retune(ms):
    """Move W2's MS to 1419.0-1422.0 MHz (0.2 MHz channels)."""
    freq = 1419.0e6 + 0.2e6 * np.arange(w2.NCHAN)
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        t.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            t.putcell(col, 0, np.full(w2.NCHAN, 0.2e6))
    return freq


@needs_writer
def test_flag_stage_protects_extends_and_flags_hi_on_calibrators(tmp_path):
    ms = w2.make_ms(tmp_path / "x.ms")
    freq = _retune(ms)
    before = w2.column(ms, "FLAG")
    with core_ms.open_table(ms) as t:
        field = t.getcol("FIELD_ID")
    # L1: the HI channels flagged on the calibrator (CAL, field 0) first.
    hi = line_flag.overlap_channels(
        freq, np.full(len(freq), 0.2e6), *line_flag.GALACTIC_HI_HZ
    )
    pre = before.copy()
    pre[np.ix_(field == 0, hi)] = True
    ref_ms = tmp_path / "ref.ms"
    shutil.copytree(ms, ref_ms)
    with core_ms_write.open_table(ref_ms, readonly=False) as t:
        t.putcol("FLAG", pre)
    strategy = w2.expected_flags(ref_ms, w2.STRATEGY)
    protect = np.zeros(w2.NCHAN, bool)
    protect[5:9] = True
    want, _ = line_flag.protect_and_extend(strategy, pre, protect, 30.0)
    config = w2.write_config(tmp_path)
    text = config.read_text(encoding="utf-8").replace(
        "flag: {strategy: strategy.yaml}",
        "flag:\n  strategy: strategy.yaml\n  line_safe:\n"
        "    protect: ['1420.0~1420.6MHz']\n    growfreq: 30\n"
        "    galactic_hi: calibrators",
    )
    config.write_text(text, encoding="utf-8")
    w2.cli("flag", config, ms)
    summary = json.loads(
        (tmp_path / "x.ms.snel-run" / "flag" / "summary.json").read_text(
            encoding="utf-8"
        )
    )
    got = w2.column(ms, "FLAG")
    np.testing.assert_array_equal(got, want)
    # The target's HI channels outside the protected ones are the strategy's.
    rec = summary["line_safe"]
    assert rec["protected_channels"] == 4 and rec["growfreq"] == 30.0
    assert rec["galactic_hi"]["field_ids"] == [0]
    assert rec["galactic_hi"]["channels"] == int(hi.sum())
    assert rec["galactic_hi"]["added"] == int(pre.sum() - before.sum())
    assert rec["restored"] > 0 or rec["extended"] > 0


@needs_writer
def test_ranges_outside_the_band_are_refused(tmp_path, capsys):
    ms = w2.make_ms(tmp_path / "x.ms")
    _retune(ms)
    config = w2.write_config(tmp_path)
    text = config.read_text(encoding="utf-8").replace(
        "flag: {strategy: strategy.yaml}",
        "flag:\n  strategy: strategy.yaml\n  line_safe: {protect: ['2000~2001MHz']}",
    )
    config.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit):
        w2.cli("flag", config, ms)
    assert "the ranges select no channel" in capsys.readouterr().err
