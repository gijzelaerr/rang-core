"""P11 stage 0 (research/p11-parallel-deconv.md section 4): crop a GeMClean
-replay-dump into subimage replays along minimum-|I| cut paths, and score the
concurrent subimage replays against the serial one.

    python stage0.py split <dump> <out> --maxsize 2048
    python stage0.py score <serial.json> <out> [--label ...]

The cut rule is section 3.3's: for a q x q grid, q = ceil(n / maxsize), q - 1
cuts in each orientation, each the minimum-sum monotone path of |integrated
dirty| inside the corridor split +- (n / q) / 4, found by dynamic programming
(steps to the three neighbours of the next line). Own implementation; not
radler's code.

Replay files are in the gridder's layout ([i * side + j]); the FITS mask is in
FITS order, the transpose (gemclean's read_fits_mask: grid[x * n + y] =
fits[y * n + x]).
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from astropy.io import fits


def load_dump(d):
    chans = []
    k = 0
    while (d / f"replay-{k:04d}-dirty.fits").exists():
        dh = fits.open(d / f"replay-{k:04d}-dirty.fits")
        ph = fits.open(d / f"replay-{k:04d}-psf2n.fits")
        chans.append(
            (
                dh[0].header,
                np.squeeze(dh[0].data).astype(np.float64),
                np.squeeze(ph[0].data).astype(np.float64),
            )
        )
        k += 1
    return chans


def seam(img, lo, hi):
    """Minimum-sum path through img (rows slow), one column in [lo, hi) per row,
    steps of -1, 0, +1 column; ties to the lower column."""
    a = np.abs(img[:, lo:hi])
    rows, w = a.shape
    cost = a[0].copy()
    back = np.zeros((rows, w), dtype=np.int8)
    big = np.inf
    for i in range(1, rows):
        left = np.concatenate(([big], cost[:-1]))
        right = np.concatenate((cost[1:], [big]))
        stack = np.vstack((left, cost, right))  # order: -1, 0, +1
        choice = np.argmin(stack, axis=0)  # first minimum: lower column wins ties
        back[i] = choice.astype(np.int8) - 1
        cost = stack[choice, np.arange(w)] + a[i]
    path = np.empty(rows, dtype=np.int64)
    j = int(np.argmin(cost))
    for i in range(rows - 1, -1, -1):
        path[i] = j
        j += int(back[i, j])
    return path + lo


def regions(integrated, q):
    n = integrated.shape[0]
    avg = n // q
    vcuts, hcuts = [], []
    for d in range(1, q):
        mid = n * d // q
        lo, hi = mid - avg // 4, mid + avg // 4
        vcuts.append(seam(integrated, lo, hi))  # per row i: column j
        hcuts.append(seam(integrated.T, lo, hi))  # per column j: row i
    jj = np.arange(n)[None, :]
    ii = np.arange(n)[:, None]
    col = np.zeros((n, n), dtype=np.int64)
    row = np.zeros((n, n), dtype=np.int64)
    for v in vcuts:
        col += jj >= v[:, None]
    for h in hcuts:
        row += ii >= h[None, :]
    return row * q + col, vcuts, hcuts


def box_side(n, q):
    avg = n / q
    m = math.ceil((1.25 if q == 2 else 1.5) * avg)
    return m + (m % 2)


def split(args):
    dump = Path(args.dump)
    out = Path(args.out)
    chans = load_dump(dump)
    n = chans[0][1].shape[0]
    q = math.ceil(n / args.maxsize)
    m = box_side(n, q)
    w = np.array([h["RPWEIGHT"] for h, _, _ in chans])
    a = w / w.sum()
    integrated = sum(ak * d for ak, (_, d, _) in zip(a, chans))
    reg, vcuts, hcuts = regions(integrated, q)
    meta = {"n": n, "q": q, "m": m, "maxsize": args.maxsize, "boxes": []}
    for r in range(q * q):
        ii, jj = np.nonzero(reg == r)
        i0, i1, j0, j1 = ii.min(), ii.max(), jj.min(), jj.max()
        assert i1 - i0 + 1 <= m and j1 - j0 + 1 <= m, (r, i0, i1, j0, j1, m)
        r0 = int(min(max(i0 - (m - (i1 - i0 + 1)) // 2, 0), n - m))
        c0 = int(min(max(j0 - (m - (j1 - j0 + 1)) // 2, 0), n - m))
        sub = out / f"box{r}"
        sub.mkdir(parents=True, exist_ok=True)
        for k, (h, d, p) in enumerate(chans):
            hh = fits.Header()
            for key in (
                "RPLAYOUT",
                "RPWEIGHT",
                "RPCENTRL",
                "RPPATCH",
                "RPCOLUMN",
                "RPBEAMPX",
            ):
                hh[key] = h[key]
            hh["RPPATCH"] = min(int(h["RPPATCH"]), m - 1)
            if int(h["RPCOLUMN"]) >= n + 1:
                hh["RPCOLUMN"] = m + 1
            else:
                raise SystemExit("a band-limited beam needs its own crop rule")
            dd = np.ascontiguousarray(d[r0 : r0 + m, c0 : c0 + m])
            pp = np.ascontiguousarray(p[n - m : n + m, n - m : n + m])
            fits.PrimaryHDU(dd[None, None], hh).writeto(
                sub / f"replay-{k:04d}-dirty.fits", overwrite=True
            )
            fits.PrimaryHDU(pp[None, None], hh).writeto(
                sub / f"replay-{k:04d}-psf2n.fits", overwrite=True
            )
        mask = (reg[r0 : r0 + m, c0 : c0 + m] == r).astype(np.uint8)
        fits.PrimaryHDU(np.ascontiguousarray(mask.T)).writeto(
            sub / "mask.fits", overwrite=True
        )
        meta["boxes"].append(
            {
                "region": r,
                "row0": r0,
                "col0": c0,
                "pixels": int(mask.sum()),
                "bbox": [int(i0), int(i1), int(j0), int(j1)],
            }
        )
    np.save(out / "regions.npy", reg.astype(np.int8))
    meta["cut_corridor"] = [
        [n * d // q - (n // q) // 4, n * d // q + (n // q) // 4] for d in range(1, q)
    ]
    meta["cut_ranges"] = {
        "vertical": [[int(v.min()), int(v.max())] for v in vcuts],
        "horizontal": [[int(h.min()), int(h.max())] for h in hcuts],
    }
    (out / "split.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta))


def minor_resync(rep):
    t = rep["timings"]
    return t["minor"] + t["resync"]


def score(args):
    """S0 = serial minor + resync / the largest subimage's (section 4)."""
    ser = json.loads(Path(args.serial).read_text())
    out = Path(args.out)
    meta = json.loads((out / "split.json").read_text())
    boxes = []
    for b in meta["boxes"]:
        f = out / f"box{b['region']}" / "run-replay.json"
        if not f.exists():
            continue
        rep = json.loads(f.read_text())
        boxes.append(
            {
                "region": b["region"],
                "minor_resync": minor_resync(rep),
                "clean_total": rep["timings"]["total"],
                "components": int(rep["components"]),
                "sub_minor_loops": int(rep["multiscale"]["sub_minor_loops"]),
                "model_sum": rep["model_sum"],
            }
        )
    t_ser = minor_resync(ser)
    t_par = max(b["minor_resync"] for b in boxes)
    comp = sum(b["components"] for b in boxes)
    res = {
        "label": args.label,
        "q": meta["q"],
        "m": meta["m"],
        "serial": {
            "minor_resync": t_ser,
            "components": int(ser["components"]),
            "sub_minor_loops": int(ser["multiscale"]["sub_minor_loops"]),
            "model_sum": ser["model_sum"],
            "timings": ser["timings"],
        },
        "t_par": t_par,
        "S0": t_ser / t_par,
        "components_ratio": comp / int(ser["components"]),
        "boxes": boxes,
    }
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("split")
    a.add_argument("dump")
    a.add_argument("out")
    a.add_argument("--maxsize", type=int, default=2048)
    b = s.add_parser("score")
    b.add_argument("serial")
    b.add_argument("out")
    b.add_argument("--label", default="")
    args = p.parse_args()
    {"split": split, "score": score}[args.cmd](args)
