# SPDX-License-Identifier: MIT
"""calinterp-edge, report only (research/calinterp-edge.md section 4.3): why
Tricolour flags 96-97 % of the 8x-averaged calibrator scans of the ESO 137-006
showcase. Rebuilds one calibrator scan in memory exactly as `build-avg` wrote
it (8 channels averaged; the MS itself was deleted), takes the received flags
from the showcase's flag version `rang_flag_20261205T102332Z`, adds the
`meerkat_l` known-RFI channels, and runs `core_flag.flag_rows` with the
strategy's steps recorded, for the scaled strategy (`firstpass-avg8.yaml`)
and CARACal's original widths.

    python tc_steps.py SCAN OUT.json      # SCAN 9 or 11
"""

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np

from rang import core_flag, core_ms, meerkat

REPO = Path("C:/Users/gijsm/Github/rang")
SHOW = Path("D:/rang/outputs/20261205-eso137-showcase/lband")
GROUP = {
    9: ("D:/rang/data/e2-a/ESO137/ms1_primary.zarr:MAIN_4", 0),
    11: ("D:/rang/data/e2-a/ESO137/ms1_primary.zarr:MAIN_5", 98332 + 850950),
}
K = 8


def _e2():
    spec = importlib.util.spec_from_file_location(
        "e2_convert", REPO / "research/results/e2-acceptance-scripts/e2_convert.py"
    )
    e2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e2)
    return e2


def averaged(g, nchan_raw, block=4000):
    """DATA as build-avg wrote it (weighted mean of unflagged cells; the cross
    hands' zero weights as 1)."""
    nch = nchan_raw // K
    out = np.empty((g.nrow, nch, 4), np.complex64)
    for s in range(0, g.nrow, block):
        n = min(block, g.nrow - s)
        d = g.cube("DATA", s, n, 0, nchan_raw)
        w = g.cube("WEIGHT_SPECTRUM", s, n, 0, nchan_raw).astype(np.float64)
        f = g.cube("FLAG", s, n, 0, nchan_raw)
        bad = f | ~np.isfinite(d)
        weq = np.where(w > 0, w, 1.0)
        weq = np.where(bad, 0.0, weq)[:, : nch * K].reshape(n, nch, K, 4)
        d = np.where(bad, 0, d)[:, : nch * K].reshape(n, nch, K, 4)
        teq = weq.sum(axis=2)
        flag = teq <= 0
        out[s : s + n] = ((d * weq).sum(axis=2) / np.where(flag, 1.0, teq)).astype(
            np.complex64
        )
    return out


def main(scan, out):
    scan = int(scan)
    e2 = _e2()
    spec, row0 = GROUP[scan]
    g = e2.Group(spec)
    store = g.store
    spw = e2.table_dict(store, "SPECTRAL_WINDOW")
    ant = e2.table_dict(store, "ANTENNA")
    pol = e2.table_dict(store, "POLARIZATION")
    fr = np.asarray(spw["CHAN_FREQ"], np.float64)[0]
    wd = np.asarray(spw["CHAN_WIDTH"], np.float64)[0]
    nraw = len(fr)
    freq = fr[: nraw // K * K].reshape(-1, K).mean(axis=1)
    width = wd[: nraw // K * K].reshape(-1, K).sum(axis=1)
    t0 = time.perf_counter()
    data = averaged(g, nraw)
    t_avg = time.perf_counter() - t0
    with core_ms.open_table(
        SHOW / "eso137-lband.ms.flagversions/flags.rang_flag_20261205T102332Z"
    ) as t:
        received = np.asarray(t.getcol("FLAG", row0, g.nrow))
    a1 = np.asarray(g.rowcol("ANTENNA1"))
    a2 = np.asarray(g.rowcol("ANTENNA2"))
    tm = np.asarray(g.rowcol("TIME"))
    uvw = np.asarray(g.rowcol("UVW"))
    uv = np.hypot(uvw[:, 0], uvw[:, 1])
    allm, shortm = meerkat.known_rfi_l("MeerKAT", freq, width)
    known = received.copy()
    known[:, allm, :] = True
    known[np.ix_(uv < meerkat.KNOWN_RFI_L_SHORT_M, shortm, np.arange(4))] = True
    cross = a1 != a2
    res = {
        "scan": scan,
        "rows": int(g.nrow),
        "nchan": int(len(freq)),
        "average_seconds": round(t_avg, 1),
        "cross_flagged": {
            "received": float(received[cross].mean()),
            "received_plus_known_rfi": float(known[cross].mean()),
        },
        "known_rfi_channels": {"all": int(allm.sum()), "short": int(shortm.sum())},
        "strategies": {},
    }
    corr = np.asarray(pol["CORR_TYPE"])[0]
    for name in (
        "firstpass-avg8.yaml",
        "mk_rfi_flagging_calibrator_fields_firstpass.yaml",
    ):
        strat = core_flag.parse_strategy((SHOW / name).read_text(encoding="utf-8"))
        t0 = time.perf_counter()
        r = core_flag.flag_rows(
            data,
            known.copy(),
            a1,
            a2,
            tm,
            np.asarray(ant["POSITION"], np.float64),
            freq,
            width,
            corr,
            strat,
            want_intensity=False,
            want_stages=True,
        )
        stages = {k: round(float(v.mean()), 4) for k, v in r["stages"].items()}
        fl = r["flags"][cross, :, 0]
        per_time = [round(float(fl[tm[cross] == x].mean()), 3) for x in np.unique(tm)]
        per_chan = fl.mean(axis=0)
        res["strategies"][name] = {
            "seconds": round(time.perf_counter() - t0, 1),
            "final": float(fl.mean()),
            "stages": stages,
            "per_time": per_time,
            "channels_fully_flagged": int((per_chan >= 0.999).sum()),
            "channels_over_90pct": int((per_chan >= 0.9).sum()),
        }
        print(name, res["strategies"][name]["final"], stages, flush=True)
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res["cross_flagged"]), res["known_rfi_channels"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
