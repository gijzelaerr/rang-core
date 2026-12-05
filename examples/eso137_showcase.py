"""ESO 137-006 showcase (2026-12-05): helpers for the showcase image made with rang-core.

    expand SRC DST   SRC (two correlations, XX YY) rewritten with four correlations,
                     XY = YX = 0 with XX's and YY's flags and weights, as
                     examples/floor3_score.py cmd_copy does for the pilot; selfcal's
                     solves take four correlations (research/w4-unsupported.md)

    build-avg OUT K STORE:GROUP ...
                     e2_convert.py build with every K channels averaged (weighted)

Run with the main checkout's venv python. Not a science claim: a showcase, settings and
timings in research/eso137-showcase.md.
"""

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms

REPO = Path(__file__).resolve().parents[1]


def _ghr():
    spec = importlib.util.spec_from_file_location(
        "ghr", REPO / "examples/gemclean_heldout_real.py"
    )
    ghr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ghr)
    return ghr


ROW_COLS = (
    "UVW",
    "TIME",
    "TIME_CENTROID",
    "ANTENNA1",
    "ANTENNA2",
    "INTERVAL",
    "EXPOSURE",
    "FLAG_ROW",
    "FIELD_ID",
    "DATA_DESC_ID",
    "SCAN_NUMBER",
    "ARRAY_ID",
    "OBSERVATION_ID",
    "FEED1",
    "FEED2",
    "PROCESSOR_ID",
    "STATE_ID",
)


def expand(src, dst):
    src, dst = Path(src), Path(dst)
    ghr = _ghr()
    s0 = time.perf_counter()
    with core_ms.open_table(src / "SPECTRAL_WINDOW") as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
        width = np.asarray(sw.getcol("CHAN_WIDTH", 0, 1)[0], np.float64)
    with core_ms.open_table(src / "ANTENNA") as an:
        position, diameter = an.getcol("POSITION"), an.getcol("DISH_DIAMETER")
    with core_ms.open_table(src / "FIELD") as fi:
        phase_dir = fi.getcol("PHASE_DIR", 0, 1)
        name = fi.getcol("NAME")
    with core_ms.open_table(src) as t:
        nrow = int(t.nrows)
        times = t.getcol("TIME")
    ghr.new_ms(
        dst,
        nrow,
        freq.size,
        4,
        freq,
        width,
        position,
        diameter,
        phase_dir,
        np.unique(times),
    )
    flagged = 0
    with core_ms.open_table(src) as t, ghr.tables.table(str(dst), readonly=False) as o:
        for r0 in range(0, nrow, ghr.ROW_CHUNK):
            n = min(ghr.ROW_CHUNK, nrow - r0)
            for c in ROW_COLS:
                o.putcol(c, t.getcol(c, r0, n), r0, n)
            d = t.getcol("DATA", r0, n)
            w = t.getcol("WEIGHT_SPECTRUM", r0, n)
            f = t.getcol("FLAG", r0, n)
            z = np.zeros_like(d[..., 0])
            o.putcol(
                "DATA",
                np.stack([d[..., 0], z, z, d[..., 1]], -1).astype(np.complex64),
                r0,
                n,
            )
            o.putcol(
                "WEIGHT_SPECTRUM",
                np.stack([w[..., 0], w[..., 0], w[..., 1], w[..., 1]], -1),
                r0,
                n,
            )
            o.putcol(
                "FLAG",
                np.stack([f[..., 0], f[..., 0], f[..., 1], f[..., 1]], -1),
                r0,
                n,
            )
            flagged += int(f.sum())
            wr, sr = t.getcol("WEIGHT", r0, n), t.getcol("SIGMA", r0, n)
            o.putcol(
                "WEIGHT", np.stack([wr[:, 0], wr[:, 0], wr[:, 1], wr[:, 1]], -1), r0, n
            )
            o.putcol(
                "SIGMA", np.stack([sr[:, 0], sr[:, 0], sr[:, 1], sr[:, 1]], -1), r0, n
            )
    with ghr.tables.table(str(dst / "FIELD"), readonly=False) as fo:
        fo.putcol("NAME", np.asarray(name))
    rec = {
        "src": str(src),
        "dst": str(dst),
        "rows": nrow,
        "channels": int(freq.size),
        "flagged_cells_2corr": flagged,
        "seconds": time.perf_counter() - s0,
    }
    (dst.parent / (dst.name + ".expand.json")).write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def build_avg(out, factor, groups):
    """research/results/e2-acceptance-scripts/e2_convert.py `build`, with every
    `factor` adjacent channels averaged as they are written: DATA the weighted
    mean over unflagged cells (weights WEIGHT_SPECTRUM, 1 where it is 0),
    WEIGHT_SPECTRUM their sum, FLAG where every input cell is flagged; CHAN_FREQ the mean, widths the sum."""
    spec = importlib.util.spec_from_file_location(
        "e2_convert", REPO / "research/results/e2-acceptance-scripts/e2_convert.py"
    )
    e2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e2)
    k = int(factor)
    raw_cube = e2.Group.cube
    cache = {}

    def cube(self, col, start, n, c0, c1):
        key = (self.name, str(self.store), start, n)
        if col == "DATA":
            d = raw_cube(self, "DATA", start, n, c0, c1)
            w = raw_cube(self, "WEIGHT_SPECTRUM", start, n, c0, c1).astype(np.float64)
            f = raw_cube(self, "FLAG", start, n, c0, c1)
            nch = (c1 - c0) // k
            ncorr = d.shape[-1]
            bad = f | ~np.isfinite(d)
            # the archive's cross hands carry weight 0 but are not flagged: average
            # those with equal weights, flag only where every input cell is flagged
            weq = np.where(w > 0, w, 1.0)
            weq = np.where(bad, 0.0, weq)[:, : nch * k].reshape(n, nch, k, ncorr)
            w = np.where(bad, 0.0, w)[:, : nch * k].reshape(n, nch, k, ncorr)
            d = np.where(bad, 0, d)[:, : nch * k].reshape(n, nch, k, ncorr)
            tot = w.sum(axis=2)
            teq = weq.sum(axis=2)
            flag = teq <= 0
            mean = (d * weq).sum(axis=2) / np.where(flag, 1.0, teq)
            cache.clear()
            cache[key] = {"WEIGHT_SPECTRUM": tot.astype(np.float32), "FLAG": flag}
            return mean.astype(np.complex64)
        return cache[key][col]

    raw_create = e2.create
    raw_put = e2.put_table
    e2.Group.cube = cube
    e2.create = lambda path, nrow, nchan: raw_create(path, nrow, nchan // k)

    def put_table(ms, name, cols, nrow, skip=("ROWID",)):
        if name == "SPECTRAL_WINDOW":
            cols = dict(cols)
            fr = np.asarray(cols["CHAN_FREQ"], np.float64)
            nch = fr.shape[1] // k
            cols["CHAN_FREQ"] = fr[:, : nch * k].reshape(-1, nch, k).mean(axis=2)
            for c in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
                v = np.asarray(cols[c], np.float64)
                cols[c] = v[:, : nch * k].reshape(-1, nch, k).sum(axis=2)
            cols["NUM_CHAN"] = np.array([nch], np.int32)
            cols["TOTAL_BANDWIDTH"] = np.array([float(cols["CHAN_WIDTH"].sum())])
        return raw_put(ms, name, cols, nrow, skip)

    e2.put_table = put_table
    s0 = time.perf_counter()
    e2.main(["build", str(out), *groups])
    rec = {
        "out": str(out),
        "factor": k,
        "groups": list(groups),
        "seconds": time.perf_counter() - s0,
    }
    Path(str(out) + ".avg.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "expand":
        expand(sys.argv[2], sys.argv[3])
    elif cmd == "build-avg":
        build_avg(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        raise SystemExit(__doc__)
