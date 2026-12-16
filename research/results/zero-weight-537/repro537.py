# SPDX-License-Identifier: MIT
"""Issue #537: zero-weight, unflagged cross hands (SIGMA 0 after split) and
a G solve with a pre-applied K table and time pre-averaging. One synthetic
MS; arms run by CASA 6.7.6 (`casa` in the CASA venv) and rang (`rang`).

    python repro537.py make RUN/z.ms            # rang venv
    python repro537.py casa RUN/z.ms RUN/casa.json   # CASA venv
    python repro537.py rang RUN/z.ms RUN/rang.json   # rang venv
    python repro537.py compare RUN/z.ms RUN         # rang venv, after casa
                                                    # and casa-avg.npy (below)
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

NANT, NDUMP, NCHAN, DUMP = 7, 12, 16, 10.0
F0, WIDTH = 1.3e9, 1.0e6
DEC, RA = math.radians(-30.0), 1.0
CENTRE = np.array([5109224.29, 2006790.35, -3239100.86])
SOLINT = "60s"


def make(path):
    from rang import core_ms_write as tables

    rng = np.random.default_rng(537)
    a1, a2 = np.triu_indices(NANT, 1)
    pairs = len(a1)
    nrow = pairs * NDUMP
    ant1, ant2 = np.tile(a1, NDUMP), np.tile(a2, NDUMP)
    enu = rng.uniform(-500, 500, (NANT, 3)) * [1, 1, 0.01]
    uvw = np.concatenate(
        [enu[a2] - enu[a1] for _ in range(NDUMP)]
    )  # snapshot geometry is enough here
    times = 5.06e9 + DUMP * (np.arange(nrow) // pairs)
    freq = F0 + WIDTH * np.arange(NCHAN)
    # Per-antenna complex gains (both hands) and delays (ns).
    amp = rng.uniform(0.8, 1.2, (NANT, 2))
    ph = rng.uniform(-np.pi, np.pi, (NANT, 2))
    tau = rng.uniform(-3, 3, (NANT, 2)) * 1e-9
    g = amp[:, None, :] * np.exp(
        1j * (ph[:, None, :] + 2 * np.pi * freq[None, :, None] * tau[:, None, :])
    )
    data = np.zeros((nrow, NCHAN, 4), np.complex128)
    data[:, :, 0] = g[ant1, :, 0] * np.conj(g[ant2, :, 0])
    data[:, :, 3] = g[ant1, :, 1] * np.conj(g[ant2, :, 1])
    noise = 0.01 * (
        rng.standard_normal(data.shape) + 1j * rng.standard_normal(data.shape)
    )
    data += noise  # cross hands: noise only
    ws = np.ones((nrow, NCHAN, 4), np.float32)
    ws[:, :, 1:3] = 0.0  # the archive's cross hands: weight 0, not flagged
    weight = ws.mean(axis=1)
    sigma = np.where(
        weight > 0, 1 / np.sqrt(np.where(weight > 0, weight, 1)), 0
    ).astype(np.float32)
    desc = [
        tables.makearrcoldesc("DATA", 0j, shape=[NCHAN, 4], valuetype="complex"),
        tables.makearrcoldesc("MODEL_DATA", 0j, shape=[NCHAN, 4], valuetype="complex"),
        tables.makearrcoldesc(
            "WEIGHT_SPECTRUM", 0.0, shape=[NCHAN, 4], valuetype="float"
        ),
        tables.makearrcoldesc("FLAG", False, shape=[NCHAN, 4]),
        tables.makearrcoldesc("WEIGHT", 0.0, shape=[4], valuetype="float"),
        tables.makearrcoldesc("SIGMA", 0.0, shape=[4], valuetype="float"),
    ]
    t = tables.default_ms(str(path), desc)
    t.addrows(nrow)
    t.putcol("UVW", uvw)
    t.putcol("ANTENNA1", ant1.astype(np.int32))
    t.putcol("ANTENNA2", ant2.astype(np.int32))
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, DUMP))
    t.putcol("EXPOSURE", np.full(nrow, DUMP))
    t.putcol("SCAN_NUMBER", np.ones(nrow, np.int32))
    t.putcol("DATA", data.astype(np.complex64))
    model = np.zeros((nrow, NCHAN, 4), np.complex64)
    model[:, :, 0] = model[:, :, 3] = 1.0
    t.putcol("MODEL_DATA", model)
    t.putcol("WEIGHT_SPECTRUM", ws)
    t.putcol("FLAG", np.zeros((nrow, NCHAN, 4), bool))
    t.putcol("WEIGHT", weight.astype(np.float32))
    t.putcol("SIGMA", sigma)
    t.close()

    def sub(name, n):
        s = tables.table(str(Path(path) / name), readonly=False)
        if n:
            s.addrows(n)
        return s

    with sub("ANTENNA", NANT) as s:
        names = [f"m{i:03d}" for i in range(NANT)]
        s.putcol("NAME", np.array(names))
        s.putcol("STATION", np.array(names))
        s.putcol("TYPE", np.array(["GROUND-BASED"] * NANT))
        s.putcol("MOUNT", np.array(["ALT-AZ"] * NANT))
        s.putcol("POSITION", CENTRE + enu)
        s.putcol("OFFSET", np.zeros((NANT, 3)))
        s.putcol("DISH_DIAMETER", np.full(NANT, 13.5))
    with sub("SPECTRAL_WINDOW", 1) as s:
        s.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(NCHAN, WIDTH))
        s.putcol("REF_FREQUENCY", np.array([F0]))
        s.putcol("NUM_CHAN", np.array([NCHAN], np.int32))
        s.putcol("TOTAL_BANDWIDTH", np.array([WIDTH * NCHAN]))
        s.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
        s.putcol("NAME", np.array(["L"]))
    with sub("POLARIZATION", 1) as s:
        s.putcol("NUM_CORR", np.array([4], np.int32))
        s.putcell("CORR_TYPE", 0, np.array([9, 10, 11, 12], np.int32))
        s.putcell(
            "CORR_PRODUCT", 0, np.array([[0, 0], [0, 1], [1, 0], [1, 1]], np.int32)
        )
    with sub("DATA_DESCRIPTION", 1) as s:
        s.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
        s.putcol("POLARIZATION_ID", np.array([0], np.int32))
    with sub("FIELD", 1) as s:
        for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
            s.putcell(col, 0, np.array([[RA, DEC]]))
        s.putcol("NAME", np.array(["CAL"]))
        s.putcol("TIME", np.array([times[0]]))
    with sub("OBSERVATION", 1) as s:
        s.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
        s.putcell("TIME_RANGE", 0, np.array([times[0], times[-1] + DUMP]))
    with sub("FEED", NANT) as s:
        s.putcol("ANTENNA_ID", np.arange(NANT, dtype=np.int32))
        s.putcol("SPECTRAL_WINDOW_ID", np.full(NANT, -1, np.int32))
        s.putcol("NUM_RECEPTORS", np.full(NANT, 2, np.int32))
        s.putcol("BEAM_ID", np.full(NANT, -1, np.int32))
        for i in range(NANT):
            s.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
            s.putcell("POLARIZATION_TYPE", i, np.array(["X", "Y"]))
            s.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
            s.putcell("RECEPTOR_ANGLE", i, np.zeros(2))
    with sub("STATE", 0):
        pass
    print(f"{path}: {nrow} rows, cross-hand weight 0, SIGMA {sigma[0].tolist()}")


def casa(ms, out):
    from casatasks import gaincal
    from casatools import table

    run = Path(out).parent
    k = str(run / "casa.K")
    g = {}
    gaincal(
        vis=ms,
        caltable=k,
        gaintype="K",
        solint="inf",
        refant="0",
        minblperant=4,
        minsnr=0,
    )
    for name, solint in (("avg", SOLINT), ("int", "int")):
        tab = str(run / f"casa-{name}.G")
        gaincal(vis=ms, caltable=tab, gaintype="G", solint=solint, refant="0", minblperant=4,
                minsnr=0, gaintable=[k], calmode="ap")  # fmt: skip
        tb = table()
        tb.open(tab)
        flag = tb.getcol("FLAG")
        if name == "avg":
            np.save(run / "casa-avg.npy", tb.getcol("CPARAM"))
            np.save(run / "casa-ant.npy", tb.getcol("ANTENNA1"))
            np.save(run / "casa-t.npy", tb.getcol("TIME"))
        tb.close()
        g[name] = {"solutions": int(flag.size), "flagged": int(flag.sum())}
    Path(out).write_text(json.dumps({"tool": "casa", "K": k, "G": g}, indent=1))
    print(json.dumps(g))


def rang(ms, out):
    from rang import cal_gain

    run = Path(out).parent
    k = str(run / "casa.K")
    res = {}
    arms = (
        ("avg", SOLINT, True, False), ("noavg", SOLINT, False, False),
        ("int_freqavg", "int", False, True), ("avg_freqavg", SOLINT, True, True),
    )  # fmt: skip
    for name, solint, avg, favg in arms:
        try:
            table, sol, _ = cal_gain.gaincal(
                ms, solint=solint, refant=0, minblperant=4, minsnr=0.0,
                gaintable=[k], average_time=avg, average_freq=favg,
            )  # fmt: skip
            flag = np.asarray(sol.flags if hasattr(sol, "flags") else table.flag)
            res[name] = {"solutions": int(flag.size), "flagged": int(flag.sum())}
        except Exception as exc:  # noqa: BLE001 - the failure is the result
            res[name] = {"error": str(exc)}
    Path(out).write_text(json.dumps({"tool": "rang", "K": k, "G": res}, indent=1))
    print(json.dumps(res))


def compare(ms, run):
    """rang's G (average_time on and off) against CASA's (60 s) table:
    the largest |g_rang / g_casa - 1| over antennas, times and hands."""
    from rang import cal_gain

    run = Path(run)
    c = np.load(run / "casa-avg.npy")[:, 0, :].T
    ca, ct = np.load(run / "casa-ant.npy"), np.load(run / "casa-t.npy")
    out = {}
    for avg in (True, False):
        t, _, _ = cal_gain.gaincal(
            ms, solint=SOLINT, refant=0, minblperant=4, minsnr=0.0,
            gaintable=[str(run / "casa.K")], average_time=avg,
        )  # fmt: skip
        p = np.asarray(t.params)[:, 0, :]
        a, tt = np.asarray(t.column("ANTENNA1")), np.asarray(t.column("TIME"))
        r = p[np.lexsort((a, tt))] / c[np.lexsort((ca, ct))]
        out[f"average_time_{avg}"] = float(np.abs(r - 1).max())
    (run / "compare.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    {"make": lambda: make(sys.argv[2]), "casa": lambda: casa(sys.argv[2], sys.argv[3]),
     "rang": lambda: rang(sys.argv[2], sys.argv[3]),
     "compare": lambda: compare(sys.argv[2], sys.argv[3])}[sys.argv[1]]()  # fmt: skip
