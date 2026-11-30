# SPDX-License-Identifier: MIT
"""The cut of UHF run D for the selfcal-strategy arms (research/selfcal-strategy.md
section 3): every target row, a native 1,024-channel sub-band.

    python make_cut.py blocks [--source MS] [--out DIR]
    python make_cut.py build --start S [--nchan 1024] [--source MS] [--out DIR]

`blocks` reads FLAG of the target rows from the flag version before D's selfcal
stage and writes `blocks.json` (the flagged fraction per 256-channel block and
the chosen 1,024-channel window). `build` writes `<out>/cut/cut.ms` and
`<out>/cut/manifest.json`: the target rows, channels [S, S + nchan), DATA and
CORRECTED_1GC sliced from D, FLAG and FLAG_ROW from that flag version,
WEIGHT_SPECTRUM, WEIGHT and SIGMA as D has them, every subtable copied and
SPECTRAL_WINDOW cut. D is opened read only. Needs python-casacore and numpy
(public PyPI). Modelled on tools/dev_fixtures.py (branch dev-fixtures).
"""

import argparse
import hashlib
import json
import platform
import shutil
import sys
import time
from pathlib import Path

import numpy as np

D_ROOT = Path.home() / "rang-data/outputs/uhf-gate-20261126/D"
D_MS = D_ROOT / "1752418159.ms"
OUT = Path.home() / "rang-data/outputs/20261130-selfcal-strategy"
TARGET = "ILTJ153010"
FLAGS = "rang_selfcal_20261128T123304Z"
BLOCK = 256
WINDOW = 1024
CHUNK = 3906  # two integrations of 1,953 baselines

SMALL = [
    "ANTENNA1",
    "ANTENNA2",
    "ARRAY_ID",
    "DATA_DESC_ID",
    "EXPOSURE",
    "FEED1",
    "FEED2",
    "FIELD_ID",
    "INTERVAL",
    "OBSERVATION_ID",
    "PROCESSOR_ID",
    "SCAN_NUMBER",
    "STATE_ID",
    "TIME",
    "TIME_CENTROID",
    "UVW",
]
SLICED = {"DATA": "DATA", "CORRECTED_1GC": "CORRECTED_1GC"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def target_rows(ct, src):
    field = ct.table(str(Path(src.name()) / "FIELD"), readonly=True, ack=False)
    names = list(field.getcol("NAME"))
    field.close()
    fid = names.index(TARGET)
    rows = np.flatnonzero(src.getcol("FIELD_ID") == fid)
    breaks = np.flatnonzero(np.diff(rows) != 1) + 1
    runs = [(int(r[0]), len(r)) for r in np.split(rows, breaks)]
    return fid, rows, runs


def flag_table(ct, source):
    fv = Path(f"{source}.flagversions") / f"flags.{FLAGS}"
    return ct.table(str(fv), readonly=True, ack=False)


def blocks(source, out):
    from casacore import tables as ct

    t0 = time.time()
    src = ct.table(str(source), readonly=True, ack=False, lockoptions="autonoread")
    fid, rows, runs = target_rows(ct, src)
    fv = flag_table(ct, source)
    if fv.nrows() != src.nrows():
        sys.exit("flag version rows differ from the MS")
    nchan = src.getcell("FLAG", int(rows[0])).shape[0]
    flagged = np.zeros(nchan)
    for start, n in runs:
        for s in range(start, start + n, CHUNK * 8):
            m = min(CHUNK * 8, start + n - s)
            flagged += fv.getcol("FLAG", s, m).sum(axis=(0, 2))
    cells = len(rows) * src.getcell("FLAG", int(rows[0])).shape[1]
    frac = flagged / cells
    nb = nchan // BLOCK
    per_block = [float(frac[i * BLOCK : (i + 1) * BLOCK].mean()) for i in range(nb)]
    k = WINDOW // BLOCK
    windows = [
        {"start": i * BLOCK, "flagged": float(np.mean(per_block[i : i + k]))}
        for i in range(nb - k + 1)
    ]
    best = min(windows, key=lambda w: (w["flagged"], w["start"]))
    spw = ct.table(str(source / "SPECTRAL_WINDOW"), readonly=True, ack=False)
    freq = spw.getcol("CHAN_FREQ")[0]
    spw.close()
    rec = {
        "rule": "research/selfcal-strategy.md 3: the 1,024-channel window at a "
        "multiple of 256 with the lowest flagged fraction of the target rows in "
        f"{FLAGS}; ties to the lower start",
        "field_id": int(fid),
        "rows": len(rows),
        "per_256_block": per_block,
        "windows": windows,
        "chosen": {
            **best,
            "end": best["start"] + WINDOW,
            "freq_mhz": [
                float(freq[best["start"]] / 1e6),
                float(freq[best["start"] + WINDOW - 1] / 1e6),
            ],
        },
        "seconds": round(time.time() - t0, 1),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "blocks.json").write_text(json.dumps(rec, indent=1) + "\n")
    print(json.dumps(rec["chosen"]))


def build(source, out, start, nchan):
    from casacore import tables as ct

    t0 = time.time()
    cdir = out / "cut"
    ms_out = cdir / "cut.ms"
    if cdir.exists():
        sys.exit(f"{cdir} exists")
    cdir.mkdir(parents=True)
    src = ct.table(str(source), readonly=True, ack=False, lockoptions="autonoread")
    fid, rows, runs = target_rows(ct, src)
    fv = flag_table(ct, source)
    sel = src.selectrows(rows)
    sel.copy(str(ms_out), deep=True, valuecopy=True, copynorows=True)
    sel.close()
    dst = ct.table(str(ms_out), readonly=False, ack=False)
    for c in list(dst.colnames()):
        if c not in SMALL and c != "FLAG_ROW":
            dst.removecols(c)
    dst.addrows(len(rows))
    for val in src.getkeywords().values():
        if isinstance(val, str) and val.startswith("Table: "):
            sub = Path(val[len("Table: ") :])
            target = ms_out / sub.name
            shutil.rmtree(target)
            st = ct.table(str(sub), readonly=True, ack=False, lockoptions="autonoread")
            st.copy(str(target), deep=True, valuecopy=True)
            st.close()
    ncorr = src.getcell("DATA", int(rows[0])).shape[1]
    # D's post chain renamed WEIGHT_SPECTRUM away (unit weights); the arms use
    # weights: uniform, so the cut carries WEIGHT_SPECTRUM only if D has it.
    has_ws = "WEIGHT_SPECTRUM" in src.colnames()

    def arr(col, value, vtype, tile):
        desc = ct.makearrcoldesc(
            col, value, valuetype=vtype, shape=[nchan, ncorr], ndim=2
        )
        dm = {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled_{col}",
            "SPEC": {
                "DEFAULTTILESHAPE": np.array([ncorr, min(nchan, tile), 64], np.int32)
            },
        }
        dst.addcols(ct.maketabdesc([desc]), dm)

    for c in SLICED:
        arr(c, 0j, "complex", 64)
    arr("FLAG", False, "boolean", 256)
    if has_ws:
        arr("WEIGHT_SPECTRUM", 0.0, "float", 128)
    for c in ("WEIGHT", "SIGMA"):
        desc = ct.makearrcoldesc(c, 0.0, valuetype="float", shape=[ncorr], ndim=1)
        dst.addcols(
            ct.maketabdesc([desc]),
            {"TYPE": "StandardStMan", "NAME": f"SSM_{c}", "SPEC": {}},
        )
    blc, trc = [start, 0], [start + nchan - 1, ncorr - 1]
    names = [*SMALL, "FLAG_ROW", *SLICED, "FLAG", "WEIGHT", "SIGMA"]
    names += ["WEIGHT_SPECTRUM"] if has_ws else []
    hashes = {c: hashlib.sha256() for c in names}
    o = 0
    for first, n in runs:
        for s in range(first, first + n, CHUNK):
            m = min(CHUNK, first + n - s)
            outs = {c: src.getcol(c, s, m) for c in SMALL}
            outs["FLAG_ROW"] = fv.getcol("FLAG_ROW", s, m)
            for c, from_c in SLICED.items():
                outs[c] = src.getcolslice(from_c, blc, trc, [], s, m)
            outs["FLAG"] = fv.getcolslice("FLAG", blc, trc, [], s, m)
            if has_ws:
                outs["WEIGHT_SPECTRUM"] = src.getcolslice(
                    "WEIGHT_SPECTRUM", blc, trc, [], s, m
                )
            outs["WEIGHT"] = src.getcol("WEIGHT", s, m)
            outs["SIGMA"] = src.getcol("SIGMA", s, m)
            for c in names:
                v = np.ascontiguousarray(outs[c])
                dst.putcol(c, v, o, m)
                hashes[c].update(v.tobytes())
            o += m
        print(f"cut: {o}/{len(rows)} rows, {time.time() - t0:.0f} s", flush=True)
    dst.flush()
    spw_src = ct.table(str(source / "SPECTRAL_WINDOW"), readonly=True, ack=False)
    freq = spw_src.getcol("CHAN_FREQ")[0]
    cols = {
        c: spw_src.getcol(c)[0] for c in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION")
    }
    spw_src.close()
    spw = ct.table(str(ms_out / "SPECTRAL_WINDOW"), readonly=False, ack=False)
    sl = slice(start, start + nchan)
    spw.putcol("NUM_CHAN", np.array([nchan], np.int32))
    spw.putcell("CHAN_FREQ", 0, freq[sl])
    for c, v in cols.items():
        spw.putcell(c, 0, v[sl])
    spw.putcol("TOTAL_BANDWIDTH", np.array([float(cols["CHAN_WIDTH"][sl].sum())]))
    spw.putcol("REF_FREQUENCY", np.array([float(freq[sl].mean())]))
    spw.close()
    dst.close()
    src.close()
    fv.close()
    manifest = {
        "schema": "rang.selfcal-strategy-cut",
        "note": "research/selfcal-strategy.md section 3",
        "ms": str(ms_out),
        "rows": len(rows),
        "field_id": int(fid),
        "channels": [int(start), int(start + nchan)],
        "freq_mhz": [float(freq[start] / 1e6), float(freq[start + nchan - 1] / 1e6)],
        "flags": FLAGS,
        "weight_spectrum": has_ws,
        "columns": {**SLICED, "FLAG": f"{FLAGS} FLAG", "FLAG_ROW": f"{FLAGS} FLAG_ROW"},
        "column_sha256": {c: h.hexdigest() for c, h in hashes.items()},
        "bytes": sum(p.stat().st_size for p in ms_out.rglob("*") if p.is_file()),
        "source": {
            "ms": str(source),
            "table_dat_sha256": sha256_file(source / "table.dat"),
        },
        "made": {
            "host": platform.node(),
            "python": sys.version.split()[0],
            "casacore": __import__("casacore").__version__,
            "numpy": np.__version__,
            "seconds": round(time.time() - t0, 1),
            "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
    }
    (cdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(
        json.dumps({k: manifest[k] for k in ("rows", "channels", "freq_mhz", "bytes")})
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("blocks", "build"):
        s = sub.add_parser(name)
        s.add_argument("--source", default=str(D_MS))
        s.add_argument("--out", default=str(OUT))
        if name == "build":
            s.add_argument("--start", type=int, required=True)
            s.add_argument("--nchan", type=int, default=WINDOW)
    a = p.parse_args(argv)
    source, out = Path(a.source).resolve(), Path(a.out)
    if a.cmd == "blocks":
        blocks(source, out)
    else:
        build(source, out, a.start, a.nchan)


if __name__ == "__main__":
    main()
