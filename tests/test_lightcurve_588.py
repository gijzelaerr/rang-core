# SPDX-License-Identifier: MIT
"""Issue #588: `snel.lightcurve` validates `candidate_sigma`, `images`,
`size`, `scale_arcsec`, `interval_steps`, and `channels_out` upfront before
reading visibilities, and `_field_id` follows CASA MSSelection for one
field token: a digit string is an ID first and a name only when no row has
that ID, a quoted string is a name only; `bool` and ambiguous duplicate
field names are refused."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write
from snel import lightcurve as lc

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_for_588", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


@pytest.fixture(scope="module")
def sample_ms(tmp_path_factory):
    path = tmp_path_factory.mktemp("lc588") / "lc.ms"
    ms = w1.make_ms(path, 12, 8, ncorr=4, flag="tiled", nant=3)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(3)
        ta.putcol("NAME", ["m000", "m001", "m002"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        # 2 fields: row 0 named "CAL", row 1 named "1934" (digit name != row index)
        tf.addrows(2)
        tf.putcol("NAME", ["CAL", "1934"])
        tf.putcol("PHASE_DIR", np.zeros((2, 1, 2), np.float64))
    with core_ms_write.open_table(ms, readonly=False) as tm:
        tm.putcol("ANTENNA1", np.tile([0, 0, 1], 4).astype(np.int32))
        tm.putcol("ANTENNA2", np.tile([1, 2, 2], 4).astype(np.int32))
        tm.putcol("TIME", np.repeat(5.0e9 + 8.0 * np.arange(4), 3))
    return ms


def test_candidate_sigma_without_images_refuses_before_reading_ms(
    sample_ms, monkeypatch
):
    opened = []
    real_open = lc.core_ms.open_table

    def fail_on_open(path, *args, **kwargs):
        opened.append(str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(lc.core_ms, "open_table", fail_on_open)
    with pytest.raises(lc.LightcurveError, match="candidates need the snapshots"):
        lc.light_curves(
            sample_ms,
            [("p0", 0.0, 0.0)],
            model_column=None,
            images=False,
            candidate_sigma=5.0,
        )
    assert opened == []


@pytest.mark.parametrize("bad_sigma", [0.0, -3.5, float("nan"), float("inf"), True])
def test_invalid_candidate_sigma_is_refused_upfront(sample_ms, bad_sigma):
    with pytest.raises(lc.LightcurveError, match="candidate_sigma"):
        lc.light_curves(
            sample_ms,
            [("p0", 0.0, 0.0)],
            model_column=None,
            images=True,
            candidate_sigma=bad_sigma,
        )


@pytest.mark.parametrize(
    ("kw", "pattern"),
    [
        ({"size": 0}, "size"),
        ({"size": -16}, "size"),
        ({"size": True}, "size"),
        ({"scale_arcsec": 0.0}, "scale_arcsec"),
        ({"scale_arcsec": -1.0}, "scale_arcsec"),
        ({"scale_arcsec": float("nan")}, "scale_arcsec"),
        ({"scale_arcsec": True}, "scale_arcsec"),
        ({"interval_steps": True}, "interval"),
    ],
)
def test_invalid_size_scale_or_steps_refused_upfront(sample_ms, kw, pattern):
    with pytest.raises(lc.LightcurveError, match=pattern):
        lc.light_curves(sample_ms, [("p0", 0.0, 0.0)], model_column=None, **kw)


def test_field_id_digit_falls_back_to_name_and_rejects_bool(sample_ms):
    assert lc._field_id(sample_ms, "1934") == (1, "1934")
    assert lc._field_id(sample_ms, "0") == (0, "CAL")
    assert lc._field_id(sample_ms, 1) == (1, "1934")
    for flag in (True, False):
        with pytest.raises(lc.LightcurveError, match="field"):
            lc._field_id(sample_ms, flag)


def test_field_id_digit_is_id_first_and_quotes_force_name(tmp_path):
    # CASA MSSelection: '1' is FIELD_ID 1 even though row 0 is named "1";
    # '"1"' selects the field named 1 (CASA 6.7.6.14 probe in 938f828e).
    ms = w1.make_ms(tmp_path / "ids.ms", 6, 4, ncorr=4, flag="tiled", nant=3)
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(3)
        tf.putcol("NAME", ["1", "CAL", "7"])
        tf.putcol("PHASE_DIR", np.zeros((3, 1, 2), np.float64))
    assert lc._field_id(ms, "1") == (1, "CAL")
    assert lc._field_id(ms, '"1"') == (0, "1")
    assert lc._field_id(ms, "7") == (2, "7")
    assert lc._field_id(ms, " CAL ") == (1, "CAL")
    with pytest.raises(lc.LightcurveError, match="neither a field id"):
        lc._field_id(ms, "9")
    with pytest.raises(lc.LightcurveError, match="not in the MS"):
        lc._field_id(ms, '"CAL2"')


def test_field_id_refuses_duplicate_field_name(tmp_path):
    ms = w1.make_ms(tmp_path / "dup.ms", 6, 4, ncorr=4, flag="tiled", nant=3)
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(2)
        tf.putcol("NAME", ["TARGET", "TARGET"])
        tf.putcol("PHASE_DIR", np.zeros((2, 1, 2), np.float64))
    with pytest.raises(lc.LightcurveError, match="multiple"):
        lc._field_id(ms, "TARGET")


@pytest.mark.parametrize(
    ("freqs", "channels_out"),
    [
        (np.array([], dtype=np.float64), 2),
        (np.linspace(1e9, 2e9, 8), True),
        (np.linspace(1e9, 2e9, 8), 2.5),
    ],
)
def test_channel_groups_rejects_empty_band_bool_and_non_integer(freqs, channels_out):
    with pytest.raises(lc.LightcurveError):
        lc.channel_groups(freqs, channels_out)
