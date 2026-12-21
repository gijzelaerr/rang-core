# SPDX-License-Identifier: MIT
"""E2 (the pre-registered "E2-B amended" arm, research/e2-acceptance.md 6.7):
`calibrate.average_freq`, CASA's frequency pre-averaging of G-type solves
(G, F, Gpol). Off, every solve and the stage hash are as before; on, a G
solve equals a NumPy reference (the prepared rows averaged over channels,
then the unchanged solver on one channel), chunked or not, alone and after
`average_time`; K and B ignore it; Gpol equals the post hoc emulation of
research/e2-average-time.md 4.2 (the kernel's input averaged first)."""

from pathlib import Path

import numpy as np
import pytest
from snel import (
    cal_chain,
    cal_delay,
    cal_gain,
    cal_pol,
    core_config,
    core_ms,
    core_ms_write,
)
from test_e2_average_time import budget, cal_ms, np_average, pol_ms, prepared, unit  # noqa: F401

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def np_freq(data, model, weights, flag):
    """The reference: per row and correlation the weighted means over the
    unflagged channels; a cell without weight flagged."""
    w = np.where(flag, 0.0, np.broadcast_to(np.asarray(weights, float), data.shape))
    sw = w.sum(1, keepdims=True)
    ok = sw > 0
    d = np.where(ok, (w * data).sum(1, keepdims=True) / np.where(ok, sw, 1), 0)
    m = np.where(ok, (w * model).sum(1, keepdims=True) / np.where(ok, sw, 1), 0)
    return d.astype(np.complex64), m.astype(np.complex64), sw.astype(np.float32), ~ok


def test_frequency_averaged_is_the_weighted_mean():
    rng = np.random.default_rng(7)
    shape = (5, 6, 4)
    data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    weights = rng.uniform(0.5, 2.0, shape).astype(np.float32)
    flag = rng.random(shape) < 0.3
    flag[2, :, 1] = True  # one cell with no unflagged channel
    got = cal_gain.frequency_averaged(data, model, weights, flag)
    want = np_freq(data, model, weights, flag)
    assert got[0].shape == (5, 1, 4)
    for g, w in zip(got, want):
        assert np.allclose(g, w, rtol=1e-6, atol=1e-7)
    assert got[3][2, 0, 1] and got[1][2, 0, 1] == 0


def _freq_case(rng, shape):
    data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
    weights = rng.uniform(0.0, 2.0, shape).astype(np.float32)
    flag = rng.random(shape) < 0.3
    nrow = shape[0]
    if not nrow:
        return data, model, weights, flag
    flag[nrow // 2] = True  # a row with no unflagged cell
    weights[nrow // 3] = 0  # a row without weight
    weights[rng.random(shape) < 0.05] = 0
    # Non-finite values, under a flag and not: a flagged cell's weight is 0,
    # but 0 x NaN is NaN in the weighted sum, as in the whole-array path.
    bad = rng.random(shape) < 0.02
    data[bad] = np.nan
    data[rng.random(shape) < 0.01] = np.inf
    model[rng.random(shape) < 0.01] = np.nan
    flag[bad & (rng.random(shape) < 0.7)] = True
    weights[0, 0, 0] = np.nan
    weights[-1, -1, -1] = np.inf
    return data, model, weights, flag


@pytest.mark.parametrize(
    "shape",
    [(37, 1024, 4), (5, 4096, 4), (23, 1023, 4), (64, 17, 4), (9, 129, 2),
     (11, 257, 1), (1, 1024, 4), (40, 1, 4), (0, 16, 4)],
)  # fmt: skip
def test_frequency_averaged_in_row_blocks_is_the_whole_array_bit_for_bit(
    shape, monkeypatch
):
    """Issue #513: `frequency_averaged` takes its rows in blocks; the bytes
    are those of the whole array at once (`_frequency_averaged`, main's
    function), at band widths where NumPy's summation order could differ
    from the 16-channel test MS, with flagged rows, zero weights and
    non-finite cells, broadcast inputs, and any block size."""
    rng = np.random.default_rng(513 + shape[1])
    data, model, weights, flag = _freq_case(rng, shape)
    cases = [(data, model, weights, flag)]
    if shape[0]:
        cases += [
            (data, model[:1, :1], weights[:, :1], flag[:, :, :1]),  # broadcast views
            (data, model, np.float32(1.0), flag[:1]),
            (data[:, ::-1], model[::-1], weights, flag),  # not contiguous
            (data.astype(np.complex128), model, weights.astype(np.float64), flag),
        ]
    for case in cases:
        want = cal_gain._frequency_averaged(*case)
        for cells in (1, 3 * shape[1] * shape[2], 1 << 14, 1 << 16, 1 << 40):
            monkeypatch.setattr(cal_gain, "FREQUENCY_AVERAGE_CELLS", cells)
            got = cal_gain.frequency_averaged(*case)
            for g, w in zip(got, want, strict=True):
                assert g.dtype == w.dtype and g.shape == w.shape, cells
                assert g.tobytes() == w.tobytes(), cells


def test_chunked_average_freq_averages_each_chunk_once(cal_ms, pol_ms, monkeypatch):  # noqa: F811
    """Issue #513: on two chunks or more (a replayed solve), pass 2 takes
    back pass 1's frequency-averaged arrays instead of the loaded ones and
    averaging them again, and the averaging runs in row blocks: the G and
    Gpol tables (with CASA's phase weights too) equal main's path, byte for
    byte, with one averaging per chunk instead of two and one channel in
    the scratch files."""
    from snel import cal_chunks

    k = cal_delay.gaincal(pol_ms, field_id=0, refant=0, model=unit(pol_ms, 0),
                          weight_column="WEIGHT")  # fmt: skip
    calls, kept, planned = [], [], []
    block = cal_gain.frequency_averaged
    plan = cal_chunks.plan

    def counted(*args):
        calls.append(np.shape(args[0]))
        return block(*args)

    def counted_plan(*args, **kw):
        out = plan(*args, **kw)
        planned.append(len(out[0]))
        return out

    class Watched(cal_chunks.PassCache):
        def put(self, key, arrays):
            kept.append(np.shape(arrays["data"]))
            super().put(key, arrays)

    class Reloading(cal_chunks.PassCache):
        """Main's path: pass 2 gets the arrays as loaded (here by loading
        them again) and averages them once more."""

        def put(self, key, arrays):
            pass

    monkeypatch.setattr(cal_chunks, "plan", counted_plan)

    def solves():
        calls.clear()
        planned.clear()
        out = {}
        g = {"field_id": 0, "solint": "int", "refant": 0, "minblperant": 2,
             "gaintable": [k[0]], "model": unit(cal_ms, 0), "weight_column": "WEIGHT",
             "average_freq": True, "budget": budget(1600)}  # fmt: skip
        out["G"] = cal_gain.gaincal(cal_ms, **g)[0]
        out["Gp"] = cal_gain.gaincal(cal_ms, **dict(g, calmode="p"))[0]
        gk = {"field_id": 1, "gaintable": [k[0]], "weight_column": "WEIGHT",
              "refant": 0, "minblperant": 2, "solint": "int", "minsnr": 0.0,
              "model": unit(pol_ms, 1, (1.0, 0.05, 0.08, 0.0)),
              "average_freq": True, "budget": budget(1600)}  # fmt: skip
        out["Gpol"] = cal_pol.gpol(pol_ms, **gk)[0]
        out["Gpol-casa"] = cal_pol.gpol(pol_ms, casa_phase_weights=True, **gk)[0]
        tables = {
            name: {
                key: np.asarray(t.main[key]).tobytes()
                for key in ("CPARAM", "FLAG", "PARAMERR", "SNR", "TIME")
            }
            for name, t in out.items()
        }
        return tables, list(calls), list(planned)

    # Small blocks, so that every chunk is averaged in several of them.
    monkeypatch.setattr(cal_gain, "FREQUENCY_AVERAGE_CELLS", 16 * 4 * 7)
    monkeypatch.setattr(cal_gain, "frequency_averaged", counted)
    monkeypatch.setattr(cal_chunks, "PassCache", Watched)
    new, new_calls, chunks = solves()
    assert len(chunks) == 4 and min(chunks) >= 2
    assert len(new_calls) == sum(chunks)
    assert max(n for n, _, _ in new_calls) > 7  # more rows than one block
    assert kept and all(shape[1] == 1 for shape in kept)
    with monkeypatch.context() as m:

        def whole(*args):
            calls.append(np.shape(args[0]))
            return cal_gain._frequency_averaged(*args)

        m.setattr(cal_gain, "frequency_averaged", whole)
        m.setattr(cal_chunks, "PassCache", Reloading)
        old, old_calls, old_chunks = solves()
    assert old_chunks == chunks and len(old_calls) == 2 * sum(chunks)
    assert new == old
    assert not list(Path(cal_ms).parent.glob(".snel-pass-*"))
    assert not list(Path(pol_ms).parent.glob(".snel-pass-*"))


def test_off_is_the_plain_solve_and_the_hash_stays(cal_ms):  # noqa: F811
    kw = {"field_id": 0, "solint": "int", "refant": 0, "minblperant": 2,
          "model": unit(cal_ms, 0), "weight_column": "WEIGHT"}  # fmt: skip
    a = cal_gain.gaincal(cal_ms, **kw)[0]
    b = cal_gain.gaincal(cal_ms, average_freq=False, **kw)[0]
    assert cal_chain._sha(a) == cal_chain._sha(b)
    raw = {"version": 1, "fields": {"fcal": ["CAL"]},
           "calibrate": {"primary": {"terms": [{"type": "G", "name": "G"}]}}}  # fmt: skip
    config, errors = core_config.resolve(raw)
    assert not errors and config["calibrate"]["average_freq"] is False
    before = core_config.stage_hash(config, "calibrate")
    gone = dict(config, calibrate={k: v for k, v in config["calibrate"].items()
                                   if k != "average_freq"})  # fmt: skip
    assert core_config.stage_hash(gone, "calibrate") == before
    on = dict(config, calibrate=dict(config["calibrate"], average_freq=True))
    assert core_config.stage_hash(on, "calibrate") != before


@pytest.mark.parametrize("solint", ["inf", "int", 30.0])
@pytest.mark.parametrize("average_time", [False, True])
def test_g_equals_the_numpy_reference(cal_ms, solint, average_time):  # noqa: F811
    model = unit(cal_ms, 0)
    k = cal_delay.gaincal(
        cal_ms, field_id=0, refant=0, model=model, weight_column="WEIGHT"
    )
    fld, arr, _ = prepared(cal_ms, 0, "G", model=model, weight_column="WEIGHT",
                           gaintable=[k[0]], uvrange=">200")  # fmt: skip
    m = fld.meta
    tb, keys = cal_gain.solint_bins(m["TIME"], m["SCAN_NUMBER"], m["FIELD_ID"], solint)
    if average_time:
        ref, tb2, a1, a2, fr = np_average(tb, m["ANTENNA1"], m["ANTENNA2"],
                                          fld.flag_row | fld.auto, arr["data"],
                                          arr["model"], arr["weights"], arr["flag"])  # fmt: skip
        d, mo, w, f = np_freq(ref["data"], ref["model"], ref["weights"], ref["flag"])
    else:
        tb2, a1, a2 = tb, m["ANTENNA1"], m["ANTENNA2"]
        fr = fld.flag_row | fld.auto
        used = arr["flag"] | fr[:, None, None]
        d, mo, w, f = np_freq(arr["data"], arr["model"], arr["weights"], used)
    with core_ms.open_table(cal_ms / "ANTENNA") as t:
        positions = t.getcol("POSITION")
    want = cal_gain.solve(d, mo, w, f, fr, a1, a2, tb2, nant=4, refant=0,
                          minblperant=2, positions=positions)  # fmt: skip
    kw = {"field_id": 0, "solint": solint, "refant": 0, "minblperant": 2,
          "gaintable": [k[0]], "model": model, "weight_column": "WEIGHT",
          "uvrange": ">200", "average_time": average_time}  # fmt: skip
    # Unaveraged, a solint-inf interval holds 7,680 cells and is solved whole.
    for b in (None, budget(1600 if average_time else 8000)):
        _, got, info = cal_gain.gaincal(cal_ms, average_freq=True, budget=b, **kw)
        assert np.array_equal(got.flags, want.flags)
        ok = ~want.flags
        assert np.allclose(got.gains[ok], want.gains[ok], rtol=0, atol=2e-6)
        assert len(info["intervals"]) == len(keys)


def test_k_and_b_ignore_the_key_in_the_chain(cal_ms, tmp_path):  # noqa: F811
    terms = []
    for kind, name, extra in (("K", "K", {}), ("G", "G", {"calmode": "ap"}),
                              ("B", "B", {"fillgaps": 0})):  # fmt: skip
        terms.append({
            "type": kind, "name": name, "fields": [0], "solint": "inf", "combine": "",
            "refant": 0, "refantmode": "flex", "minsnr": 3.0, "minblperant": 2,
            "uvrange": "", "preapply": [t["name"] for t in terms],
            "interp": [], "max_iterations": 50, "stop_criterion": 1e-7,
            "stop_fraction": 0.99, "model": "unit", **extra,
        })  # fmt: skip
    out = {}
    for on in (False, True):
        res = cal_chain.run(cal_ms, terms, out_dir=tmp_path / f"t{on}", model_column="MODEL_DATA",
                            weight_column="WEIGHT", average_freq=on)  # fmt: skip
        out[on] = {
            n: cal_chain._sha(res["tables"][n]["table"]) for n in ("K", "G", "B")
        }
    assert out[False]["K"] == out[True]["K"]
    assert out[False]["G"] != out[True]["G"]  # B is solved after G, so it may move


def test_gpol_equals_the_kernel_emulation(pol_ms, monkeypatch):  # noqa: F811
    """The key equals research/e2-average-time.md 4.2's emulation (the
    kernel's input averaged over channels), with and without time averaging
    and chunking; the model is rotated by P before either average."""
    k = cal_delay.gaincal(pol_ms, field_id=0, refant=0, model=unit(pol_ms, 0),
                          weight_column="WEIGHT")  # fmt: skip
    gk = {"field_id": 1, "gaintable": [k[0]], "weight_column": "WEIGHT", "refant": 0,
          "minblperant": 2, "solint": "inf", "minsnr": 0.0,
          "model": unit(pol_ms, 1, (1.0, 0.05, 0.08, 0.0))}  # fmt: skip
    # minsnr 0: averaged over time and channels, the 4-antenna fixture leaves
    # 12 samples per interval for 8 parameters, so CASA's reduced-chi2 SNR
    # (snel.cal_gain, core/src/cal/diag.rs) falls below 3; the test is the
    # kernel's input, not the threshold.
    original = cal_gain._kernel

    def emulated(data, model, weights, flag, *args, **kw):
        d, m, w, f = cal_gain.frequency_averaged(data, model, weights, flag)
        return original(d, m, w, f, *args, **dict(kw, freq_bin=None))

    for extra in (
        {},
        {"average_time": True},
        {"average_time": True, "budget": budget(1600)},
    ):
        got = cal_pol.gpol(pol_ms, average_freq=True, **gk, **extra)[1]
        monkeypatch.setattr(cal_gain, "_kernel", emulated)
        want = cal_pol.gpol(pol_ms, **gk, **extra)[1]
        monkeypatch.setattr(cal_gain, "_kernel", original)
        assert np.array_equal(got.flags, want.flags)
        assert np.array_equal(got.gains, want.gains)
        plain = cal_pol.gpol(pol_ms, **gk, **extra)[1]
        assert not np.array_equal(plain.gains, got.gains)


def test_the_e2b_configuration_takes_the_key():
    raw = core_config.load(
        Path(__file__).resolve().parents[1]
        / "research"
        / "results"
        / "e2-acceptance-scripts"
        / "e2b.yaml"
    )
    raw["calibrate"]["average_freq"] = True
    core_config.validate(raw, ["calibrate"])
