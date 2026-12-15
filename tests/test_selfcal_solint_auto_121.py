# SPDX-License-Identifier: MIT
"""`solint: auto` on Sp and Sa (issue #121, research/selfcal-solint-auto-121.md): the interval is
the smallest power of two whose predicted antenna SNR reaches the target, recorded in the
solution's settings; the configuration takes it on Sp and Sa only."""

import numpy as np
import pytest
from rang import cal_selfcal
from test_c5_selfcal import FLUX, NANT, NCHAN, NINT, _resolved, make_ms


@pytest.mark.parametrize(
    ("term", "noise"),
    [
        ({"type": "Sp"}, 3.0),
        ({"type": "Sa"}, 3.0),
        ({"type": "Sa", "auto_snr": 1e6}, 3.0),
    ],
)
def test_auto_picks_the_predicted_interval(tmp_path, term, noise):
    ms, _, row_block = make_ms(tmp_path / "x.ms", "pa", noise=noise)
    rows = np.arange(len(row_block))
    sol = cal_selfcal.solve(
        ms, {"name": "S", "solint": "auto", **term}, rows=rows, field_id=0,
        input_column="DATA", model_column="MODEL_TRUE", weight_column="WEIGHT",
        gain_clip=(0.5, 2.0),
    )  # fmt: skip
    rec = sol.settings["solint_auto"]
    # Unit weights: p = (NANT - 1) NCHAN FLUX^2 per hand and integration, the antenna's
    # baselines counted once in each hand's own correlation (XX for X, YY for Y).
    p = (NANT - 1) * NCHAN * FLUX**2
    assert rec["p"] == pytest.approx(p)
    target = term.get("auto_snr", cal_selfcal.AUTO_SNR[term["type"]])
    n = 1
    while np.sqrt(n * p) < target and n < NINT // 2:
        n *= 2
    want = "inf" if n >= NINT // 2 or np.sqrt(n * p) < target else n
    assert rec["solint"] == want and sol.settings["solint"] == want
    assert rec["auto_snr"] == target and rec["longest_scan_integrations"] == NINT // 2


def test_fixed_intervals_are_as_before(tmp_path):
    ms, _, row_block = make_ms(tmp_path / "x.ms", "pa")
    sol = cal_selfcal.solve(
        ms, {"name": "S", "type": "Sp", "solint": 3}, rows=np.arange(len(row_block)),
        field_id=0, input_column="DATA", model_column="MODEL_TRUE", weight_column="WEIGHT",
    )  # fmt: skip
    assert "solint_auto" not in sol.settings and sol.settings["solint"] == 3


def test_configuration_takes_auto_on_sp_and_sa_only():
    _, errors = _resolved(
        """\
        version: 1
        selfcal:
          rounds: 2
          terms: [{type: Sp, solint: auto}, {type: Sa, solint: auto, auto_snr: 12}]
        """
    )
    assert errors == []
    for terms, path in (
        ("[{type: Sd, solint: auto}]", "selfcal.terms[0].solint"),
        ("[{type: Sp, solint: auto, auto_snr: 0}]", "selfcal.terms[0].auto_snr"),
        ("[{type: Sp, freqint: auto}]", "selfcal.terms[0].freqint"),
        ("[{type: Sd, auto_snr: 3}]", "selfcal.terms[0].auto_snr"),
    ):
        _, errors = _resolved(f"version: 1\nselfcal: {{rounds: 1, terms: {terms}}}\n")
        assert path in [p for p, _ in errors], (terms, errors)
    _, errors = _resolved(
        "version: 1\ncalibrate:\n  primary:\n    terms: [{type: G, solint: auto}]\n"
    )
    assert any(p.endswith("solint") for p, _ in errors), errors
