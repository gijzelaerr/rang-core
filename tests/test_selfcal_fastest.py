# SPDX-License-Identifier: MIT
"""`rang.cal_chunks.replayed_kept` (research/selfcal-fastest.md): a chunked
`delay_and_offset` solve that keeps the earlier chunks' traced states,
solves the last chunk once with their counts in its stop test and finishes
the earlier chunks from their states, equals `replayed` and the one call,
bit for bit, with fewer kernel iterations."""

from types import SimpleNamespace

import numpy as np
import pytest
from rang import cal_chunks, cal_delay
from test_cal_delay import run, simulate

KEYS = ("delays", "offsets", "flags", "err", "kernel_flags", "gain_flags", "gains")


def _noisy(seed=3):
    s = simulate(nant=7, ntime=5, nchan=96, scale=0.5, noise=0.8, seed=seed)
    rng = np.random.default_rng(seed)
    s["flag"][rng.random(s["flag"].shape[:2]) < 0.1] = True
    s["flag_row"][(s["tb"] == 3) & ((s["a1"] == 5) | (s["a2"] == 5))] = True
    return s


def _chunked(s, kw, per_chunk, kept=True):
    """`s` in chunks of `per_chunk` intervals, as `cal_delay._solve_field`
    solves them; returns (concatenated arrays, replay, calls per mode)."""
    ntime = int(s["tb"].max()) + 1
    chunks = [
        SimpleNamespace(
            pos=np.flatnonzero((s["tb"] >= t) & (s["tb"] < t + per_chunk)),
            t0=t,
            t1=min(t + per_chunk, ntime),
        )
        for t in range(0, ntime, per_chunk)
    ]
    calls = []

    def solve_chunk(chunk, max_iterations, stop_fraction, trace, keep=None):
        part = {k: (v[chunk.pos] if isinstance(v, np.ndarray) and len(v) == len(s["tb"]) else v)
                for k, v in s.items()}  # fmt: skip
        part["tb"] = part["tb"] - chunk.t0
        calls.append(
            (trace, keep if keep is None or isinstance(keep, str) else keep[0])
        )
        opts = dict(kw, max_iterations=max_iterations, stop_fraction=stop_fraction)
        if keep is not None:
            opts["keep"] = keep
        return run(part, trace=trace, return_gains=True, **opts)

    replay_kw = {
        "max_iterations": kw["max_iterations"],
        "stop_fraction": kw["stop_fraction"],
    }
    if kept:
        results, replay = cal_chunks.replayed_kept(
            chunks, solve_chunk, **replay_kw,
            state_bytes=lambda c: cal_delay.state_bytes(
                kw["max_iterations"], c.t1 - c.t0, 1, len(s["freq"]), s["nant"]
            ),
        )  # fmt: skip
    else:
        results, replay = cal_chunks.replayed(chunks, solve_chunk, **replay_kw)
    cat = {k: np.concatenate([getattr(r, k) for r in results]) for k in KEYS}
    return cat, replay, calls


@pytest.mark.parametrize("stop", [0.5, 0.9, 0.99, 1.0])
@pytest.mark.parametrize("casa_rules", [False, True])
@pytest.mark.parametrize("per_chunk", [1, 2])
def test_replayed_kept_is_the_one_call_bit_for_bit(stop, casa_rules, per_chunk):
    s = _noisy()
    kw = {"refant": 0, "kind": "delay_and_offset", "casa_rules": casa_rules,
          "initial_estimate": casa_rules, "max_iterations": 40,
          "stop_criterion": 1e-6, "stop_fraction": stop}  # fmt: skip
    one = run(s, return_gains=True, **kw)
    if stop < 1.0:
        assert one.iterations < kw["max_iterations"]  # a stop inside the run
    old, old_replay, _ = _chunked(s, kw, per_chunk, kept=False)
    new, replay, calls = _chunked(s, kw, per_chunk)
    assert replay == old_replay == (one.iterations, one.converged_fraction)
    for k in KEYS:
        assert np.array_equal(new[k], getattr(one, k)), k
        assert np.array_equal(new[k], old[k]), k
    n = len(range(0, 5, per_chunk))
    # the earlier chunks traced and kept, the last solved once, the earlier
    # finished from their states: no chunk iterated twice
    assert calls == [(True, "record")] * (n - 1) + [(False, "prior")] + [
        (False, "resume")
    ] * (n - 1)


def test_replayed_kept_falls_back_above_the_state_cap(monkeypatch):
    s = _noisy()
    kw = {"refant": 0, "kind": "delay_and_offset", "max_iterations": 40,
          "stop_criterion": 1e-6, "stop_fraction": 0.9}  # fmt: skip
    one = run(s, return_gains=True, **kw)
    monkeypatch.setattr(cal_chunks, "KEPT_STATE_BYTES", 0)
    cat, replay, calls = _chunked(s, kw, 2)
    assert replay == (one.iterations, one.converged_fraction)
    assert all(keep is None for _, keep in calls)
    for k in KEYS:
        assert np.array_equal(cat[k], getattr(one, k)), k


def test_keep_is_refused_where_it_does_not_apply():
    s = simulate(nant=4, ntime=2, nchan=16)
    with pytest.raises(ValueError, match="keep applies"):
        run(s, kind="delay", keep="record", trace=True)
    with pytest.raises(ValueError, match="keep applies"):
        run(s, kind="delay_and_offset", zero_start=True, keep="record", trace=True)
    with pytest.raises(ValueError, match="'record' with trace"):
        run(s, kind="delay_and_offset", keep="record")


@pytest.mark.parametrize("input_column", ["DATA", "MODEL_TRUE"])
def test_apply_to_a_new_column_is_the_initialised_columns_apply(tmp_path, input_column):
    """research/selfcal-fastest.md: an output column added by the apply is
    no longer filled with DATA first; rows outside the solution get DATA,
    the solution's rows the corrected data, as before. Chunks of 7 rows
    give chunks with none, some and all of their rows in the solution."""
    from rang import cal_selfcal, core_ms, core_ms_write
    from rang import core_writeback as wb

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    from test_c5_selfcal import make_ms

    out = {}
    for arm in ("old", "new"):
        ms, _, row_block = make_ms(tmp_path / f"{arm}.ms", "pa", noise=0.05)
        rows = np.flatnonzero(np.isin(row_block, (1, 2)))
        sol = cal_selfcal.solve(
            ms, {"name": "S", "type": "Sa", "solint": 3}, rows=rows, field_id=0,
            input_column="DATA", model_column="MODEL_TRUE", weight_column="WEIGHT",
        )  # fmt: skip
        with wb.WriteBack(ms, stage="test") as w:
            if arm == "old":  # the column as the apply used to make it
                w.ensure_column("CORRECTED_DATA", init="data")
            cal_selfcal.apply(
                w, sol, input_column=input_column, output_column="CORRECTED_DATA",
                chunk_rows=7,
            )  # fmt: skip
        with core_ms.open_table(ms) as t:
            out[arm] = [t.getcol(n) for n in ("CORRECTED_DATA", "FLAG", "DATA")]
        assert wb.read_journal(ms)["initialising"] == []
    for a, b in zip(out["old"], out["new"], strict=True):
        assert np.array_equal(a, b)
    outside = ~np.isin(np.arange(len(out["new"][0])), rows)
    assert np.array_equal(out["new"][0][outside], out["new"][2][outside])
