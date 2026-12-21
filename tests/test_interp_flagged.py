# SPDX-License-Identifier: MIT
"""Issue #446 (research/interp-flagged.md): snelkat's apply against CASA 6.7.6.14
applycal with flagged calibration solutions, read from the archived score.

The live run needs the `rang-o-casa:6.7.6.14` image in WSL docker and is
`research/results/interp-flagged/` (`run.sh`, `oracle.py`); CI has no CASA,
so this test pins the measured outcome: every arm within C4b's class C, FLAG
exact, and `linearvalid` recovering every antenna but the one with no
unflagged solution on the pre-apply path.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "research/results/interp-flagged"
ARMS = ("G-linear", "G-nearest", "B-linear", "B-nearest", "GB-linear")


def test_every_arm_equals_casa_flags_included():
    score = json.loads((ARCHIVE / "score.json").read_text())
    assert set(score) == set(ARMS)
    for arm in ARMS:
        s = score[arm]
        assert s["pass"], arm
        assert s["class_c_failing"] == 0, arm
        assert s["flag_differ"] == 0, arm
        assert s["flag_row_equal"], arm
        assert s["flagged_fraction_snel"] == s["flagged_fraction_casa"], arm


def test_casa_flags_next_to_a_flagged_solution():
    """CASA's own result: an antenna with a flagged solution loses more than
    the cells of its dead neighbour (antenna 5) under linear and nearest;
    antenna 2 (first and last interval flagged) loses the most."""
    score = json.loads((ARCHIVE / "score.json").read_text())
    for arm in ("G-linear", "G-nearest"):
        per = {
            int(a): v[1]
            for a, v in score[arm]["flagged_fraction_per_antenna_snel_casa"].items()
        }
        assert per[5] == 1.0
        assert max(per[a] for a in range(5)) == per[2]
        assert all(per[a] > per[0] for a in (1, 2, 3, 4))


def test_linearvalid_preapply_solves_every_antenna_with_a_solution():
    pre = json.loads((ARCHIVE / "preapply.json").read_text())
    assert pre["linearvalid"] == {str(a): "5/5" for a in range(5)} | {"5": "0/5"}
    assert pre["linear"]["2"] == "0/5"
