# SPDX-License-Identifier: MIT
"""cal-avg-flag helpers (research/cal-avg-flag.md): load one scan of the
task's copy of UHF gate run D's calibrator scans, average it in frequency as
`examples/eso137_showcase.py build-avg` does (mean of unflagged cells; D runs
with uniform weights), run rang's Tricolour port on it, and score flags.
"""

import json
import os
from pathlib import Path

import numpy as np
from casacore.tables import table, taql
from rang import core_flag

ROOT = Path("/home/gijs/rang-data/outputs/20261205-cal-avg-flag")
# Data set: D (UHF, D's strategy) by default; CALFLAG_SET=e2n for E2-N (L band,
# E2-N's strategy, CARACal's calibrator first pass).
SETS = {
    "d": (
        ROOT / "cal-native.ms",
        Path("/home/gijs/rang-data/outputs/uhf-gate-20261126/D/cfg/firstpass_UHF.yaml"),
    ),
    "e2n": (
        ROOT / "e2n-native.ms",
        Path(__file__).resolve().parents[1]
        / "e2-acceptance-scripts/mk_rfi_flagging_calibrator_fields_firstpass.yaml",
    ),
}
SETS["eso"] = (None, SETS["e2n"][1])
SET = os.environ.get("CALFLAG_SET", "d")
MS, STRATEGY = SETS[SET]
# CALFLAG_STRATEGY=e2n: the L-band calibrator strategy on any set
if os.environ.get("CALFLAG_STRATEGY"):
    STRATEGY = SETS[os.environ["CALFLAG_STRATEGY"]][1]


def load_scan(scan, ms=MS, with_flag_d=True):
    t = table(str(ms), ack=False)
    sel = taql(f"select from $t where SCAN_NUMBER == {int(scan)}")
    out = {
        "scan": int(scan),
        "data": sel.getcol("DATA").astype(np.complex64),
        "flag": sel.getcol("FLAG"),
        "a1": sel.getcol("ANTENNA1"),
        "a2": sel.getcol("ANTENNA2"),
        "time": sel.getcol("TIME"),
        "uvw": sel.getcol("UVW"),
        "field": int(sel.getcol("FIELD_ID")[0]),
    }
    if with_flag_d:
        out["flag_d"] = sel.getcol("FLAG_D")
    sel.close()
    with table(str(ms) + "/ANTENNA", ack=False) as a:
        out["pos"] = a.getcol("POSITION")
    with table(str(ms) + "/SPECTRAL_WINDOW", ack=False) as s:
        out["freq"] = s.getcol("CHAN_FREQ")[0]
        out["width"] = s.getcol("CHAN_WIDTH")[0]
    with table(str(ms) + "/POLARIZATION", ack=False) as p:
        out["corr"] = p.getcol("CORR_TYPE")[0]
    t.close()
    if os.environ.get("CALFLAG_KNOWN"):
        # meerkat_l known RFI OR-ed into the input flags, as the showcase did
        from rang import meerkat

        allm, shortm = meerkat.known_rfi_l("MeerKAT", out["freq"], out["width"])
        f = out["flag"]
        f[:, allm, :] = True
        uv = np.hypot(out["uvw"][:, 0], out["uvw"][:, 1])
        f[np.ix_(uv < meerkat.KNOWN_RFI_L_SHORT_M, shortm, np.arange(f.shape[2]))] = (
            True
        )
    return out


def average(scan, k):
    """Mean of unflagged cells over `k` channels; flagged where none is."""
    if k == 1:
        return scan
    d, f = scan["data"], scan["flag"]
    nrow, nchan, ncorr = d.shape
    nch = nchan // k
    out = dict(scan)
    good = ~f[:, : nch * k] & np.isfinite(d[:, : nch * k])
    num = np.where(good, d[:, : nch * k], 0).reshape(nrow, nch, k, ncorr).sum(axis=2)
    cnt = good.reshape(nrow, nch, k, ncorr).sum(axis=2)
    out["data"] = (num / np.maximum(cnt, 1)).astype(np.complex64)
    out["flag"] = cnt == 0
    out["freq"] = scan["freq"][: nch * k].reshape(nch, k).mean(axis=1)
    out["width"] = scan["width"][: nch * k].reshape(nch, k).sum(axis=1)
    if "flag_d" in scan:
        # the native flag stage's flags, averaged the same way (flagged where
        # every native cell is): for reference only
        out["flag_d"] = (
            scan["flag_d"][:, : nch * k].reshape(nrow, nch, k, ncorr).all(axis=2)
        )
    return out


def strategy(path=STRATEGY, edit=None):
    steps = core_flag.parse_strategy(Path(path).read_text(encoding="utf-8"))
    if edit:
        steps = edit(steps)
    return steps


def tricolour(scan, steps, data=None, flags=None):
    r = core_flag.flag_rows(
        scan["data"] if data is None else data,
        (scan["flag"] if flags is None else flags).copy(),
        scan["a1"],
        scan["a2"],
        scan["time"],
        scan["pos"],
        scan["freq"],
        scan["width"],
        scan["corr"],
        steps,
        want_intensity=False,
        want_stages=True,
    )
    return r


def cross(scan):
    return scan["a1"] != scan["a2"]


def fraction(flags, scan):
    return float(flags[cross(scan), :, 0].mean())


def stage_fractions(r):
    return {k: round(float(v.mean()), 4) for k, v in r["stages"].items()}


def survival(flags, scan, solint=60.0, uvmin=150.0, minbl=4):
    """Per solint interval and antenna, baselines with uv > uvmin holding at
    least one unflagged parallel-hand cell (research/calinterp-edge.md 4.2);
    antennas below `minbl` in some / every interval."""
    a1, a2, tm = scan["a1"], scan["a2"], scan["time"]
    uv = np.hypot(scan["uvw"][:, 0], scan["uvw"][:, 1])
    ok_row = (a1 != a2) & (uv > uvmin) & (~flags[:, :, [0, 3]]).any(axis=(1, 2))
    t0 = tm.min()
    interval = ((tm - t0) // solint).astype(int)
    nint = interval.max() + 1
    nant = int(max(a1.max(), a2.max())) + 1
    present = np.zeros(nant, bool)
    present[a1] = True
    present[a2] = True
    count = np.zeros((nint, nant), int)
    # unique baselines per interval
    key = (interval * nant + a1) * nant + a2
    ukey = np.unique(key[ok_row])
    iv = ukey // (nant * nant)
    p = (ukey // nant) % nant
    q = ukey % nant
    np.add.at(count, (iv, p), 1)
    np.add.at(count, (iv, q), 1)
    fail = (count < minbl) & present[None, :]
    return {
        "intervals": int(nint),
        "antennas": int(present.sum()),
        "fail_any_interval": int(fail.any(axis=0).sum()),
        "fail_every_interval": int(fail.all(axis=0).sum()),
        "failed_antenna_intervals": int(fail.sum()),
        "per_interval": fail.sum(axis=1).tolist(),
    }


def cube_index(scan):
    """Baseline and time indices of each row, for dense (bl, time) cubes."""
    a1, a2 = scan["a1"], scan["a2"]
    nant = int(max(a1.max(), a2.max())) + 1
    key = a1.astype(np.int64) * nant + a2
    ubl, bl = np.unique(key, return_inverse=True)
    ut, ti = np.unique(scan["time"], return_inverse=True)
    return bl, ti, len(ubl), len(ut)


def dump(obj, path):
    Path(path).write_text(json.dumps(obj, indent=1))


def _running_nanmedian(x, w):
    """Centred running median over the last axis of float32 `x`, NaN ignored,
    window `w` (odd), edges padded with NaN."""
    h = w // 2
    pad = np.pad(x, [(0, 0)] * (x.ndim - 1) + [(h, h)], constant_values=np.nan)
    win = np.lib.stride_tricks.sliding_window_view(pad, w, axis=-1)
    out = np.empty_like(x)
    # chunk over the first axis to bound memory
    step = max(1, int(2e8 // max(1, win[0].size)))
    for s in range(0, x.shape[0], step):
        out[s : s + step] = np.nanmedian(win[s : s + step], axis=-1)
    return out


def smooth_model(scan, width_hz):
    """Per baseline and correlation, the rank-1 model a(t) S(f): S the
    time-median spectrum smoothed by a running median of `width_hz`, a(t) the
    median over channels of V / S. Returns the model in row layout (complex64,
    NaN where it cannot be formed)."""
    d, f = scan["data"], scan["flag"]
    bl, ti, nbl, nt = cube_index(scan)
    _nrow, nchan, ncorr = d.shape
    w = round(width_hz / float(np.median(np.abs(scan["width"]))))
    w = max(1, w | 1)
    model = np.full(d.shape, np.nan + 0j, np.complex64)
    with np.errstate(all="ignore"), _quiet():
        for c in range(ncorr):
            v = np.full((nbl, nt, nchan), np.nan + 0j, np.complex64)
            good = ~f[:, :, c] & np.isfinite(d[:, :, c])
            v[bl, ti] = np.where(good, d[:, :, c], np.nan)
            s = np.empty((nbl, nchan), np.complex64)
            s.real = _running_nanmedian(np.nanmedian(v.real, axis=1), w)
            s.imag = _running_nanmedian(np.nanmedian(v.imag, axis=1), w)
            ratio = v / s[:, None, :]
            a = np.empty((nbl, nt), np.complex64)
            a.real = np.nanmedian(ratio.real, axis=2)
            a.imag = np.nanmedian(ratio.imag, axis=2)
            del ratio, v
            model[:, :, c] = a[bl, ti][:, None] * s[bl]
    return model, w


class _quiet:
    def __enter__(self):
        import warnings

        self._w = warnings.catch_warnings()
        self._w.__enter__()
        warnings.simplefilter("ignore", RuntimeWarning)

    def __exit__(self, *exc):
        self._w.__exit__(*exc)


def subtract_model(scan, width_hz):
    """DATA minus the smooth model where the model exists and the cell is not
    an exact zero (flagged averaged cells stay zero)."""
    model, w = smooth_model(scan, width_hz)
    d = scan["data"]
    keep = np.isfinite(model) & (d != 0)
    return np.where(keep, d - model, d).astype(np.complex64), w


# -- ESO 137-006 (E2-A's ms1_primary, MeerKAT L band, raw phases) ------------------

ESO = ROOT / "eso137/ms1_primary.zarr"
ESO_GROUP = {9: "MAIN_4", 11: "MAIN_5"}
L_STRATEGY = SETS["e2n"][1]


def _e2():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "e2_convert",
        Path(__file__).resolve().parents[1] / "e2-acceptance-scripts/e2_convert.py",
    )
    e2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e2)
    return e2


def load_eso(scan, k, known_rfi=True, block=4000, keep_weights=False):
    """One ESO137 calibrator scan as the showcase's `build-avg` wrote it
    (calinterp-edge's tc_steps.py: weighted mean of unflagged cells over `k`
    channels, the cross hands' zero weights as 1, flagged where no cell
    contributes), plus `meerkat_l` known RFI as the showcase's flag stage
    added it. `k` = 1: the native 4,096 channels with the archive's FLAG."""
    from rang import meerkat

    e2 = _e2()
    g = e2.Group(f"{ESO}:{ESO_GROUP[int(scan)]}")
    spw = e2.table_dict(g.store, "SPECTRAL_WINDOW")
    ant = e2.table_dict(g.store, "ANTENNA")
    pol = e2.table_dict(g.store, "POLARIZATION")
    fr = np.asarray(spw["CHAN_FREQ"], np.float64)[0]
    wd = np.asarray(spw["CHAN_WIDTH"], np.float64)[0]
    nraw = len(fr)
    nch = nraw // k
    data = np.empty((g.nrow, nch, 4), np.complex64)
    flag = np.empty((g.nrow, nch, 4), bool)
    weights = np.empty((g.nrow, nch, 4), np.float32) if keep_weights else None
    for s in range(0, g.nrow, block):
        n = min(block, g.nrow - s)
        d = g.cube("DATA", s, n, 0, nraw)
        f = g.cube("FLAG", s, n, 0, nraw)
        bad = f | ~np.isfinite(d)
        w = g.cube("WEIGHT_SPECTRUM", s, n, 0, nraw).astype(np.float64)
        if k == 1:
            data[s : s + n] = d
            flag[s : s + n] = bad
            if keep_weights:
                weights[s : s + n] = np.where(w > 0, w, 1.0)
            continue
        weq = np.where(w > 0, w, 1.0)
        weq = np.where(bad, 0.0, weq)[:, : nch * k].reshape(n, nch, k, 4)
        dd = np.where(bad, 0, d)[:, : nch * k].reshape(n, nch, k, 4)
        teq = weq.sum(axis=2)
        empty = teq <= 0
        data[s : s + n] = ((dd * weq).sum(axis=2) / np.where(empty, 1.0, teq)).astype(
            np.complex64
        )
        flag[s : s + n] = empty
    freq = fr[: nch * k].reshape(-1, k).mean(axis=1)
    width = wd[: nch * k].reshape(-1, k).sum(axis=1)
    a1 = np.asarray(g.rowcol("ANTENNA1"))
    a2 = np.asarray(g.rowcol("ANTENNA2"))
    uvw = np.asarray(g.rowcol("UVW"))
    out = {
        "scan": int(scan),
        "field": 0,
        "data": data,
        "a1": a1,
        "a2": a2,
        "time": np.asarray(g.rowcol("TIME")),
        "uvw": uvw,
        "pos": np.asarray(ant["POSITION"], np.float64),
        "freq": freq,
        "width": width,
        "corr": np.asarray(pol["CORR_TYPE"])[0],
    }
    cross = a1 != a2
    out["received_cross"] = float(flag[cross].mean())
    out["received"] = flag.copy()
    if weights is not None:
        out["weq"] = weights
    if known_rfi:
        allm, shortm = meerkat.known_rfi_l("MeerKAT", freq, width)
        flag[:, allm, :] = True
        uv = np.hypot(uvw[:, 0], uvw[:, 1])
        flag[np.ix_(uv < meerkat.KNOWN_RFI_L_SHORT_M, shortm, np.arange(4))] = True
    out["flag"] = flag
    return out


def known_rfi(scan, flag):
    """OR `meerkat_l` known RFI (at the scan's own channels) into `flag`."""
    from rang import meerkat

    allm, shortm = meerkat.known_rfi_l("MeerKAT", scan["freq"], scan["width"])
    flag[:, allm, :] = True
    uv = np.hypot(scan["uvw"][:, 0], scan["uvw"][:, 1])
    flag[np.ix_(uv < meerkat.KNOWN_RFI_L_SHORT_M, shortm, np.arange(flag.shape[2]))] = (
        True
    )
    return flag


def average_w(scan, k, data=None, known=False):
    """`build-avg`'s average (tc_steps.py `averaged`): weighted mean of the
    cells not in `scan["received"]` (or `flag`), weights `scan["weq"]` (unit
    if absent), flagged where no cell contributes; then `meerkat_l` known RFI
    at the averaged channels when `known`."""
    d = scan["data"] if data is None else data
    f = scan.get("received", scan["flag"])
    nrow, nchan, ncorr = d.shape
    nch = nchan // k
    out = {
        kk: v
        for kk, v in scan.items()
        if kk not in ("data", "flag", "received", "weq", "flag_d")
    }
    odata = np.empty((nrow, nch, ncorr), np.complex64)
    oflag = np.empty((nrow, nch, ncorr), bool)
    block = 4000
    for s in range(0, nrow, block):
        n = min(block, nrow - s)
        dd = d[s : s + n, : nch * k]
        bad = f[s : s + n, : nch * k] | ~np.isfinite(dd)
        w = (
            scan["weq"][s : s + n, : nch * k].astype(np.float64)
            if "weq" in scan
            else np.ones(dd.shape)
        )
        weq = np.where(bad, 0.0, w).reshape(n, nch, k, ncorr)
        dd = np.where(bad, 0, dd).reshape(n, nch, k, ncorr)
        teq = weq.sum(axis=2)
        empty = teq <= 0
        odata[s : s + n] = ((dd * weq).sum(axis=2) / np.where(empty, 1.0, teq)).astype(
            np.complex64
        )
        oflag[s : s + n] = empty
    out["freq"] = scan["freq"][: nch * k].reshape(nch, k).mean(axis=1)
    out["width"] = scan["width"][: nch * k].reshape(nch, k).sum(axis=1)
    out["data"] = odata
    out["received"] = oflag.copy()
    out["flag"] = known_rfi(out, oflag) if known else oflag
    return out


def expand(flags_avg, k, nchan):
    """Averaged-channel flags on the native channel grid."""
    out = np.repeat(flags_avg, k, axis=1)
    if out.shape[1] < nchan:
        pad = np.ones((out.shape[0], nchan - out.shape[1], out.shape[2]), bool)
        out = np.concatenate([out, pad], axis=1)
    return out
