# SPDX-License-Identifier: MIT
"""DD16's readings, outcome table and held-out draw on small synthetic inputs
(research/dd16-real.md sections 3 and 7)."""

import importlib.util
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def _dd16():
    spec = importlib.util.spec_from_file_location(
        "dd16", ROOT / "tools" / "oracles" / "dd16" / "dd16.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_pair_reading():
    dd16 = _dd16()
    b = [1.0, 1.0, 9.0]
    assert dd16.pair_reading([1.04, 0.96, 0], b)["reading"] == "parity"
    assert dd16.pair_reading([0.94, 1.0, 0], b)["reading"] == "better"
    assert dd16.pair_reading([1.06, 1.0, 0], b)["reading"] == "worse"
    assert dd16.pair_reading([1.06, 0.94, 0], b)["reading"] == "mixed"
    assert dd16.pair_reading([0.90, 0.90, 50], b)["reading"] == "better"  # d3 not read


def test_di_and_outcome():
    dd16 = _dd16()
    assert dd16.di_reading([0.8, 0.9], [1.0, 1.0])["reading"] == "DD helps"
    assert dd16.di_reading([1.0, 0.95], [1.0, 1.0])["reading"] == "null"
    assert dd16.di_reading([1.1, 1.0], [1.0, 1.0])["reading"] == "DD worse"
    p = {"reading": "parity"}
    assert dd16.outcome(p, True) == "At oracle level"
    assert dd16.outcome({"reading": "better"}, True) == "At oracle level"
    assert dd16.outcome({"reading": "worse"}, True) == "Below the oracle"
    assert dd16.outcome({"reading": "mixed"}, True) == "Mixed"
    assert dd16.outcome(p, False) == "Oracle does not converge"
    assert dd16.outcome(p, True, setup_failed=True) == "Setup"


def test_heldout_draw():
    dd16 = _dd16()
    nant = 61
    a1, a2 = np.triu_indices(nant, 1)
    a1, a2 = np.tile(a1, 3), np.tile(a2, 3)
    bad = np.zeros(a1.size, bool)
    bad[:145] = True  # the first 145 pairs, in every repeat below
    bad = bad | np.isin(np.arange(a1.size) % 1830, np.arange(145))
    pairs = dd16.heldout_pairs(a1, a2, bad)
    assert pairs.shape == (168, 2)
    again = dd16.heldout_pairs(a1, a2, bad)
    np.testing.assert_array_equal(pairs, again)
    rows = dd16.rows_of(a1, a2, pairs)
    assert int(rows.sum()) == 3 * 168 and not (rows & bad).any()
