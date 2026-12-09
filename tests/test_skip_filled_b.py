# SPDX-License-Identifier: MIT
"""Issue #92: Xf and Df flagged in the channels where a pre-applied B is
interpolated, not solved (`skip_filled_b`, off by default)."""

import numpy as np
import pytest
from rang import cal_bandpass, cal_chain, cal_pol, core_config
from rang.formats import caltable


def table(flags, kind="B"):
    flags = np.asarray(flags, bool)
    main = {
        "FLAG": [f for f in flags],
        "CPARAM": [np.ones(f.shape, np.complex64) for f in flags],
    }
    return caltable.CalTable(f"{kind} Jones", main, {}, {}, [])


def test_filled_channels_are_bridged_or_filled_ones():
    # rows (slot, antenna) x 6 channels x 2 receptors
    f = np.zeros((3, 6, 2), bool)
    f[0, 2, 0] = True  # bridged on one receptor of one antenna
    f[1, :, 1] = True  # a receptor flagged everywhere: not interpolated
    f[2, 5, :] = True  # an end channel: nearest, so interpolated too
    got = cal_bandpass.filled_channels(table(f))
    assert np.flatnonzero(got).tolist() == [2, 5]
    filled = np.zeros(6, bool)
    filled[3] = True
    got = cal_bandpass.filled_channels(table(f), filled)
    assert np.flatnonzero(got).tolist() == [2, 3, 5]


def test_flag_channels_keeps_values_and_counts():
    t = table(np.zeros((2, 4, 1), bool), "Xf")
    out, newly = cal_pol.flag_channels(t, np.array([0, 1, 0, 1], bool))
    assert newly == 4
    assert out.flags[:, [1, 3]].all() and not out.flags[:, [0, 2]].any()
    assert np.array_equal(out.params, t.params)
    with pytest.raises(ValueError, match="3 channels"):
        cal_pol.flag_channels(t, np.zeros(3, bool))


def test_skip_filled_b_off_is_the_table_as_given():
    xf = table(np.zeros((2, 4, 1), bool), "Xf")
    term = {"type": "Xf", "name": "Xf", "preapply": ["B"]}
    b = np.zeros((2, 4, 2), bool)
    b[0, 1, 0] = True
    tables = {"B": {"table": table(b), "type": "B"}}
    step = {}
    assert cal_chain._skip_filled_b(xf, term, tables, {}, step) is xf
    assert step == {}
    term["skip_filled_b"] = True
    out = cal_chain._skip_filled_b(
        xf, term, tables, {"B": np.eye(4, dtype=bool)[3]}, step
    )
    assert step["skip_filled_b"] == {
        "b_tables": ["B"], "channels": [1, 3], "newly_flagged": 4,
    }  # fmt: skip
    assert out.flags[:, [1, 3]].all() and not out.flags[:, [0, 2]].any()


def test_the_key_is_absent_unless_given():
    assert "skip_filled_b" in core_config.ABSENT_TERM_KEYS
    assert "skip_filled_b" in core_config.ALLOWED_TERM_KEYS["Xf"]
    assert "skip_filled_b" in core_config.ALLOWED_TERM_KEYS["Df"]
    assert "skip_filled_b" not in core_config.ALLOWED_TERM_KEYS["KCROSS"]
