# SPDX-License-Identifier: MIT
"""Issue #428 (research/phase-lsq-428.md, rule frozen at ed3f508f):
`calibrate.phase_least_squares`. The CASA phase-only datum with weight |X|
instead of |X|^2 makes snelkat's phase kernel minimise the weighted
least-squares cost; on the frozen cut its phases are within 1e-3 deg of a
coordinate-descent minimum of that cost at every noise level."""

import numpy as np
import pytest
from snel import cal_chain, cal_gain, core_config, core_ms_write
from test_e2_average_time import cal_ms  # noqa: F401

NANT, NT, NCHAN, SEED = 7, 30, 8, 428


def _problem(noise):
    rng = np.random.default_rng(SEED)
    phases = rng.uniform(-np.pi, np.pi, NANT)
    phases[0] = 0.0
    g = np.exp(1j * phases)
    pairs = [(p, q) for p in range(NANT) for q in range(p + 1, NANT)]
    a1 = np.repeat([p for p, _ in pairs], NT)
    a2 = np.repeat([q for _, q in pairs], NT)
    nrow = len(a1)
    amp = rng.uniform(0.5, 1.5, len(pairs))  # per-baseline model amplitude
    model = np.zeros((nrow, NCHAN, 4), np.complex128)
    model[..., 0] = model[..., 3] = np.repeat(amp, NT)[:, None]
    sigma = np.repeat(rng.uniform(1.0, 2.0, len(pairs)), NT)  # weights vary 4x
    data = g[a1, None, None] * model * np.conj(g[a2, None, None])
    n = rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape)
    data = data + noise * sigma[:, None, None] * n / np.sqrt(2)
    data[..., 1:3] = 0
    w = np.broadcast_to((1 / sigma**2)[:, None, None], data.shape).astype(np.float64)
    return data, model, w, a1, a2


def _datum(data, model, w, power):
    """Model-divided and frequency-averaged (Y = X/W, weight W), then
    `phase_only` with `power`."""
    x = (w * data * np.conj(model)).sum(axis=1, keepdims=True)
    big_w = (w * np.abs(model) ** 2).sum(axis=1, keepdims=True)
    # The cross hands have no model; as `model_divided`, they stay unflagged
    # (a flagged cross hand drops the cell) and the phase kernel ignores them.
    y = (x / np.where(big_w == 0, 1, big_w)).astype(np.complex64)
    flag = np.zeros(y.shape, bool)
    d, m, wt = cal_gain.phase_only(
        y, np.ones_like(y), big_w.astype(np.float32), flag, power=power
    )
    return d, m, wt, flag


def _solve(d, m, wt, flag, a1, a2):
    sol = cal_gain.solve(
        d, m, wt, flag, np.zeros(len(a1), bool), a1, a2, np.zeros(len(a1), int),
        nant=NANT, calmode="p", refant=0, casa_rules=False,
        max_iterations=200, stop_criterion=1e-12, stop_fraction=1.0,
    )  # fmt: skip
    gains = np.asarray(sol.gains)[0, 0, :, 0]
    return np.angle(gains * np.conj(gains[0]))


def _lsq_reference(data, model, w, a1, a2):
    """The weighted least-squares minimum over unit-amplitude gains, by
    coordinate descent: sum w |V - g_p M conj(g_q)|^2 depends on the data
    through X_pq = sum w V conj(M), and each antenna's best phase given the
    others is the argument of sum_q X_pq g_q (and conj for q < p)."""
    x = (w * data * np.conj(model)).sum(axis=1)[:, 0]
    big = np.zeros((NANT, NANT), complex)
    np.add.at(big, (a1, a2), x)
    big = big + np.conj(big.T)
    g = np.ones(NANT, complex)
    for _ in range(100000):
        before = g.copy()
        for p in range(NANT):
            s = big[p] @ g
            g[p] = s / abs(s)
        if np.max(np.abs(np.angle(g * np.conj(before)))) < 1e-12:
            break
    return np.angle(g * np.conj(g[0]))


@pytest.mark.parametrize("noise", [0.0, 0.3, 1.0])
def test_least_squares_phases_equal_the_reference(noise):
    data, model, w, a1, a2 = _problem(noise)
    ref = _lsq_reference(data, model, w, a1, a2)
    lsq = _solve(*_datum(data, model, w, power=1), a1, a2)
    gap = np.degrees(np.abs(np.angle(np.exp(1j * (lsq - ref)))))
    assert gap.max() < 1e-3, gap  # the frozen rule
    # Recorded, no rule: the CASA datum and the default (QuartiCal's
    # objective on every channel).
    casa = _solve(*_datum(data, model, w, power=2), a1, a2)
    flag = np.zeros(data.shape, bool)
    quartical = _solve(
        data.astype(np.complex64), model.astype(np.complex64),
        w.astype(np.float32), flag, a1, a2,
    )  # fmt: skip
    print(
        f"noise {noise}: least squares {gap.max():.2e} deg, CASA datum "
        f"{_deg(casa, ref):.2e} deg, default {_deg(quartical, ref):.2e} deg"
    )


def _deg(a, b):
    return float(np.degrees(np.abs(np.angle(np.exp(1j * (a - b))))).max())


def test_the_key_needs_average_freq_and_excludes_the_casa_datum():
    raw = {"version": 1, "fields": {"fcal": ["A"]},
           "calibrate": {"primary": {"terms": [{"type": "G", "name": "G"}]}}}  # fmt: skip
    config, errors = core_config.resolve(raw)
    assert not errors and config["calibrate"]["phase_least_squares"] is False
    before = core_config.stage_hash(config, "calibrate")
    gone = dict(config, calibrate={k: v for k, v in config["calibrate"].items()
                                   if k != "phase_least_squares"})  # fmt: skip
    assert core_config.stage_hash(gone, "calibrate") == before
    for extra, ok in (
        ({"phase_least_squares": True}, False),
        ({"phase_least_squares": True, "average_freq": True}, True),
        ({"phase_least_squares": True, "average_freq": True,
          "casa_phase_weights": True}, False),
    ):  # fmt: skip
        cal = dict(raw["calibrate"], **extra)
        bad = dict(raw, calibrate=cal)
        if ok:
            core_config.validate(bad, ["calibrate"])
        else:
            with pytest.raises(core_config.ConfigError, match="phase_least_squares"):
                core_config.validate(bad, ["calibrate"])


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_the_chain_passes_the_key_to_calmode_p_only(cal_ms, tmp_path):  # noqa: F811
    ms = cal_ms
    terms = []
    for kind, name, extra in (("K", "K", {}), ("G", "G", {"calmode": "ap"}),
                              ("G", "Gp", {"calmode": "p"})):  # fmt: skip
        terms.append({
            "type": kind, "name": name, "fields": [0], "solint": "inf", "combine": "",
            "refant": 0, "refantmode": "flex", "minsnr": 3.0, "minblperant": 2,
            "uvrange": "", "preapply": [t["name"] for t in terms if t["name"] != "Gp"],
            "interp": [], "max_iterations": 50, "stop_criterion": 1e-7,
            "stop_fraction": 0.99, "model": "unit", **extra,
        })  # fmt: skip
    out = {}
    for arm in ("off", "casa", "lsq"):
        res = cal_chain.run(
            ms, terms, out_dir=tmp_path / arm, model_column="MODEL_DATA",
            weight_column="WEIGHT", average_freq=True,
            casa_phase_weights=arm == "casa", phase_least_squares=arm == "lsq",
        )  # fmt: skip
        out[arm] = {
            n: cal_chain._sha(res["tables"][n]["table"]) for n in ("K", "G", "Gp")
        }
    for n in ("K", "G"):
        assert out["off"][n] == out["casa"][n] == out["lsq"][n]
    assert len({out[a]["Gp"] for a in out}) == 3
    with pytest.raises(ValueError, match="phase_least_squares needs average_freq"):
        cal_chain.run(ms, terms, out_dir=tmp_path / "x", model_column="MODEL_DATA",
                      weight_column="WEIGHT", phase_least_squares=True)  # fmt: skip
