# SPDX-License-Identifier: MIT
"""Make the development fixtures: small, frozen cuts of UHF gate run D.

research/speed-research.md section 6.1 and docs/agents/dev-fixtures.md. Each
fixture is a Measurement Set cut from D by scan and time, averaged in
frequency, plus a configuration template; `tools/dev_bench.py` runs the
stages on a copy and times them.

    python tools/dev_fixtures.py build dev-smoke [--source MS] [--out DIR]
    python tools/dev_fixtures.py build dev-cal
    python tools/dev_fixtures.py build dev-img-3k
    python tools/dev_fixtures.py build dev-img-eso     (source: ESO_MS below)
    python tools/dev_fixtures.py replay-images [--round-dir DIR]
    python tools/dev_fixtures.py list

Needs python-casacore and numpy (public PyPI). The source is opened read only
and nothing is written beside it; the fixture goes to
`<out>/<name>/<name>.ms`, its manifest to `<out>/<name>/manifest.json`, and
the whole fixture directory is made read only when it is complete.

The average (snelkat's convention for these regression fixtures, not CASA's
mstransform): over each group of `average` adjacent channels and each
correlation, data and model are the means of the unflagged channels, with unit
weights (D ran with `data.weights: uniform`); a group with no unflagged channel
is flagged and holds the plain mean. WEIGHT_SPECTRUM is the number of
unflagged channels in the group, WEIGHT its mean over channels, SIGMA
1/sqrt(WEIGHT) (0 where WEIGHT is 0). The channel frequency is the group's
mean, the width its sum.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

D_ROOT = Path.home() / "rang-data/outputs/uhf-gate-20261126/D"
D_MS = D_ROOT / "1752418159.ms"
D_RUN = D_ROOT / "1752418159.ms.snel-run"
OUT = Path.home() / "rang-data/dev-fixtures"
# The MS after the last selfcal round of arm B of research/selfcal-warm-start.md
# (the data of research/wide-mask.md), regenerated as research/dev-img-eso.md
# amendment A1 says (the first copy was cleaned from nash); pass --source if
# it is elsewhere. Source of the ESO 137-006 image cuts.
ESO_MS = Path.home() / "rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms"
ESO_RUN = (
    "ESO 137-006 L band, CORRECTED_DATA after the last selfcal round of arm B "
    "(research/selfcal-warm-start.md), read only"
)

# Columns copied row by row (small); the big ones are rewritten averaged.
SMALL = [
    "ANTENNA1",
    "ANTENNA2",
    "ARRAY_ID",
    "DATA_DESC_ID",
    "EXPOSURE",
    "FEED1",
    "FEED2",
    "FIELD_ID",
    "FLAG_ROW",
    "INTERVAL",
    "OBSERVATION_ID",
    "PROCESSOR_ID",
    "SCAN_NUMBER",
    "STATE_ID",
    "TIME",
    "TIME_CENTROID",
    "UVW",
]

# D's scans (R/listobs.txt): 1, 10 J1939-6342 (fcal, bpcal); 2, 9 J1331+3030
# (xcal); 3, 5, 6, 8 J1609+2641 (gcal); 4, 7 ILTJ153010 (target).
# `scans`: {scan: seconds from the scan's first integration, or None: whole}.
# `columns`: {output column: (D column, flag version or None for FLAG now)}.
FIXTURES = {
    "dev-smoke": {
        "use": "before every push: the whole pipeline, pol chain included",
        "scans": {1: 240, 2: 120, 3: None, 5: None, 4: 600},
        "average": 16,
        "data": {"DATA": "DATA"},
        "model": None,
        "flags": "snel_flag_20261127T155237Z",
        "flags_note": "flags before D's flag stage, so the smoke run flags too",
    },
    "dev-tiny": {
        "use": "a check of this script: two integrations of scan 3",
        "scans": {3: 16},
        "average": 16,
        "data": {"DATA": "DATA"},
        "model": "MODEL_DATA",
        "flags": None,
        "flags_note": "D's FLAG as it is now",
    },
    "dev-cal": {
        "use": "every calibrate change: K, G, B, Gsec, F, Gpol, Kcross, Xf, Df",
        "scans": {
            1: None,
            2: None,
            3: None,
            5: None,
            6: None,
            8: None,
            9: None,
            10: None,
        },
        "average": 4,
        "data": {"DATA": "DATA"},
        "model": "MODEL_DATA",
        "flags": "snel_calibrate_20261127T170456Z",
        "flags_note": "flags before D's calibrate stage",
    },
    "dev-img-3k": {
        "use": "end-to-end image changes: target scan 4, image 3,072^2 at 3 arcsec",
        "scans": {4: None},
        "average": 4,
        "data": {"DATA": "DATA", "CORRECTED_DATA": "CORRECTED_1GC"},
        "model": None,
        "flags": "snel_selfcal_20261128T123304Z",
        "flags_note": "flags before D's selfcal stage (round 1's image input); "
        "CORRECTED_DATA is D's CORRECTED_1GC (the 1GC corrected data)",
    },
    # research/dev-img-eso.md (amendment A1): the target (field 1) is scan 10.
    "dev-img-eso": {
        "use": "clean and mask ideas on real data: ESO 137-006, the first 1,200 s "
        "of scan 10, image 4,800^2 at 1.5 arcsec (tools/dev_img_cut.py)",
        "scans": {10: 1200},
        "average": 1,
        "data": {"DATA": "CORRECTED_DATA"},
        "model": None,
        "flags": None,
        "flags_note": "the source's FLAG as it is; DATA is its CORRECTED_DATA",
        "source": str(ESO_MS),
        "source_run": ESO_RUN,
    },
    "dev-img-eso-600": {
        "use": "the same, the first 600 s (candidate 2 of research/dev-img-eso.md)",
        "scans": {10: 600},
        "average": 1,
        "data": {"DATA": "CORRECTED_DATA"},
        "model": None,
        "flags": None,
        "flags_note": "the source's FLAG as it is; DATA is its CORRECTED_DATA",
        "source": str(ESO_MS),
        "source_run": ESO_RUN,
    },
}

ROWS_PER_CHUNK = 4032  # two integrations of 2,016 baselines


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def average(data, flag, k):
    """(row, chan, corr) data and flags -> averaged data, flag, weight
    spectrum; see the module docstring."""
    nrow, nchan, ncorr = data.shape
    d = data.reshape(nrow, nchan // k, k, ncorr).astype(np.complex128)
    f = flag.reshape(nrow, nchan // k, k, ncorr)
    w = (~f).astype(np.float64)
    sw = w.sum(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        good = (w * d).sum(axis=2) / sw
    out = np.where(sw > 0, good, d.mean(axis=2))
    return out.astype(np.complex64), sw <= 0, sw.astype(np.float32)


def git_head():
    try:
        return subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # noqa: BLE001 - provenance only
        return None


def select_rows(t, scans):
    """Row numbers of `t` for {scan: seconds or None}, ascending."""
    scan = t.getcol("SCAN_NUMBER")
    tm = t.getcol("TIME")
    rows = []
    for s, secs in scans.items():
        m = scan == s
        if secs is not None:
            t0 = tm[m].min()
            m &= tm < t0 + secs - 1e-3
        rows.append(np.flatnonzero(m))
    return np.sort(np.concatenate(rows))


def make_readonly(path):
    for root, dirs, files in os.walk(path):
        for name in files + dirs:
            p = os.path.join(root, name)
            os.chmod(
                p, os.stat(p).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
            )
    os.chmod(
        path, os.stat(path).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    )


def build(name, source, out, rows_per_chunk=ROWS_PER_CHUNK):
    from casacore import tables as ct

    spec = FIXTURES[name]
    k = spec["average"]
    fdir = Path(out) / name
    ms_out = fdir / f"{name}.ms"
    if fdir.exists():
        sys.exit(f"{fdir} exists; remove it first (chmod -R u+w, rm -rf)")
    source = Path(source).resolve()
    if fdir.resolve().is_relative_to(source.parent):
        sys.exit("refusing to write beside the source")
    fdir.mkdir(parents=True)
    t0 = time.time()
    src = ct.table(str(source), readonly=True, ack=False, lockoptions="autonoread")
    rows = select_rows(src, spec["scans"])
    nrow = len(rows)
    # Contiguous runs of source rows, so reads are slices.
    breaks = np.flatnonzero(np.diff(rows) != 1) + 1
    runs = [(int(r[0]), len(r)) for r in np.split(rows, breaks)]

    # Only the small columns are copied: removing the others afterwards leaves
    # their slots in a StandardStMan that held them (an MS written by snelkat
    # keeps WEIGHT and SIGMA there), which snelkat's reader refuses.
    sel = src.selectrows(rows)
    small = sel.select(", ".join(c for c in sel.colnames() if c in SMALL))
    small.copy(str(ms_out), deep=True, valuecopy=True, copynorows=True)
    small.close()
    sel.close()
    dst = ct.table(str(ms_out), readonly=False, ack=False)
    dst.addrows(nrow)
    # copynorows empties the subtables too: copy them whole.
    for val in src.getkeywords().values():
        if isinstance(val, str) and val.startswith("Table: "):
            sub = Path(val[len("Table: ") :])
            target = ms_out / sub.name
            shutil.rmtree(target)
            st = ct.table(str(sub), readonly=True, ack=False, lockoptions="autonoread")
            st.copy(str(target), deep=True, valuecopy=True)
            st.close()

    spw = ct.table(str(source / "SPECTRAL_WINDOW"), readonly=True, ack=False)
    if spw.nrows() != 1:
        sys.exit("one spectral window expected")
    freq = spw.getcol("CHAN_FREQ")[0]
    width = spw.getcol("CHAN_WIDTH")[0]
    spw.close()
    nchan = freq.size
    if nchan % k:
        sys.exit(f"{nchan} channels not a multiple of {k}")
    nout = nchan // k
    ncorr = src.getcell("DATA", int(rows[0])).shape[1]

    def arr(col, value, vtype, tile):
        desc = ct.makearrcoldesc(
            col, value, valuetype=vtype, shape=[nout, ncorr], ndim=2
        )
        dm = {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled_{col}",
            "SPEC": {
                "DEFAULTTILESHAPE": np.array([ncorr, min(nout, tile), 64], np.int32)
            },
        }
        dst.addcols(ct.maketabdesc([desc]), dm)

    out_cols = list(spec["data"]) + (["MODEL_DATA"] if spec["model"] else [])
    for c in out_cols:
        arr(c, 0j, "complex", 64)
    arr("FLAG", False, "boolean", 256)
    arr("WEIGHT_SPECTRUM", 0.0, "float", 128)
    for c in ("WEIGHT", "SIGMA"):
        desc = ct.makearrcoldesc(c, 0.0, valuetype="float", shape=[ncorr], ndim=1)
        dst.addcols(
            ct.maketabdesc([desc]),
            {"TYPE": "StandardStMan", "NAME": f"SSM_{c}", "SPEC": {}},
        )

    flagver = None
    if spec["flags"]:
        fv = source.parent / f"{source.name}.flagversions" / f"flags.{spec['flags']}"
        flagver = ct.table(str(fv), readonly=True, ack=False)
        if flagver.nrows() != src.nrows():
            sys.exit(f"{fv}: {flagver.nrows()} rows, the MS {src.nrows()}")

    hashes = {
        c: hashlib.sha256()
        for c in SMALL + out_cols + ["FLAG", "WEIGHT_SPECTRUM", "WEIGHT", "SIGMA"]
    }
    o = 0
    read_s = write_s = 0.0
    for start, n in runs:
        for s in range(start, start + n, rows_per_chunk):
            m = min(rows_per_chunk, start + n - s)
            ta = time.time()
            small = {c: src.getcol(c, s, m) for c in SMALL}
            flag = (
                flagver.getcol("FLAG", s, m)
                if flagver is not None
                else src.getcol("FLAG", s, m)
            )
            frow = (
                flagver.getcol("FLAG_ROW", s, m)
                if flagver is not None and "FLAG_ROW" in flagver.colnames()
                else None
            )
            if frow is not None:
                small["FLAG_ROW"] = frow
            big = {c: src.getcol(spec["data"].get(c, c), s, m) for c in out_cols}
            read_s += time.time() - ta
            outs = {}
            for c in out_cols:
                avg, f_out, ws = average(big[c], flag, k)
                outs[c] = avg
            outs["FLAG"] = f_out
            outs["WEIGHT_SPECTRUM"] = ws
            wt = ws.mean(axis=1).astype(np.float32)
            outs["WEIGHT"] = wt
            with np.errstate(divide="ignore"):
                outs["SIGMA"] = np.where(wt > 0, 1 / np.sqrt(wt), 0).astype(np.float32)
            outs.update(small)
            tb = time.time()
            for c, v in outs.items():
                v = np.ascontiguousarray(v)
                dst.putcol(c, v, o, m)
                hashes[c].update(v.tobytes())
            write_s += time.time() - tb
            o += m
        print(f"{name}: {o}/{nrow} rows, {time.time() - t0:.0f} s", flush=True)
    dst.flush()

    sspw = ct.table(str(ms_out / "SPECTRAL_WINDOW"), readonly=False, ack=False)
    f2 = freq.reshape(nout, k).mean(axis=1)
    w2 = width.reshape(nout, k).sum(axis=1)
    sspw.putcol("NUM_CHAN", np.array([nout], np.int32))
    for c, v in (
        ("CHAN_FREQ", f2),
        ("CHAN_WIDTH", w2),
        ("EFFECTIVE_BW", w2),
        ("RESOLUTION", w2),
    ):
        sspw.putcell(c, 0, v)
    sspw.close()
    dst.close()
    src.close()
    if flagver is not None:
        flagver.close()

    du = sum(p.stat().st_size for p in ms_out.rglob("*") if p.is_file())
    manifest = {
        "schema": "snel.dev-fixture",
        "name": name,
        "use": spec["use"],
        "ms": str(ms_out),
        "bytes": du,
        "rows": int(nrow),
        "channels": int(nout),
        "average": k,
        "correlations": int(ncorr),
        "selection": {
            "scans": {str(a): b for a, b in spec["scans"].items()},
            "note": "seconds from each scan's first integration; null: whole scan",
            "source_rows_first_last": [int(rows[0]), int(rows[-1])],
        },
        "columns": {c: spec["data"].get(c, c) for c in out_cols},
        "flags": {"version": spec["flags"], "note": spec["flags_note"]},
        "averaging": "unit-weight mean of unflagged channels per group and correlation; "
        "group with none flagged with the plain mean; WEIGHT_SPECTRUM = unflagged count, "
        "WEIGHT its channel mean, SIGMA 1/sqrt(WEIGHT) (tools/dev_fixtures.py)",
        "column_sha256": {c: h.hexdigest() for c, h in hashes.items()},
        "source": {
            "ms": str(source),
            "run": spec.get(
                "source_run",
                "UHF gate run D (research/uhf-gate.md), 0.4.0 wheel, read only",
            ),
            "table_dat_sha256": sha256_file(source / "table.dat"),
        },
        "made": {
            "by": "tools/dev_fixtures.py build " + name,
            "commit": git_head(),
            "host": platform.node(),
            "python": sys.version.split()[0],
            "casacore": __import__("casacore").__version__,
            "numpy": np.__version__,
            "seconds": round(time.time() - t0, 1),
            "read_seconds": round(read_s, 1),
            "write_seconds": round(write_s, 1),
            "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
        "rebuild": f"python3 tools/heavy_lock.py run --slots 2 --mem 16 -- nice -n 19 ionice -c3 "
        f"<venv>/bin/python tools/dev_fixtures.py build {name}",
    }
    (fdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    make_readonly(fdir)
    print(
        json.dumps({k2: manifest[k2] for k2 in ("name", "rows", "channels", "bytes")})
    )
    return manifest


def replay_images(round_dir, out):
    """Copy round 1's dirty and PSF images (the n x n ones the run wrote) and
    its log and report into `<out>/dev-img-replay`, with their SHA-256. The
    2n PSFs come from `gemclean -dump-psf-2n` (a later piece)."""
    round_dir = Path(round_dir)
    fdir = Path(out) / "dev-img-replay"
    fdir.mkdir(parents=True, exist_ok=False)
    t0 = time.time()
    files = sorted(round_dir.glob("image-*-dirty.fits")) + sorted(
        round_dir.glob("image-*-psf.fits")
    )
    files += [
        p
        for p in (round_dir / "gemclean.log", round_dir / "image-report.json")
        if p.exists()
    ]
    rec = {}
    for p in files:
        shutil.copy2(p, fdir / p.name)
        rec[p.name] = {"bytes": p.stat().st_size, "sha256": sha256_file(fdir / p.name)}
    manifest = {
        "schema": "snel.dev-fixture",
        "name": "dev-img-replay",
        "use": "minor-loop changes: round 1's dirty images and PSFs, no visibilities",
        "source": {
            "dir": str(round_dir),
            "run": "UHF gate run D selfcal round 1, read only",
        },
        "files": rec,
        "missing": "the 2n x 2n PSFs (gemclean dump, a later piece)",
        "made": {
            "by": "tools/dev_fixtures.py replay-images",
            "commit": git_head(),
            "host": platform.node(),
            "seconds": round(time.time() - t0, 1),
            "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
    }
    (fdir / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    make_readonly(fdir)
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="cut one fixture MS from D")
    b.add_argument("name", choices=sorted(FIXTURES))
    b.add_argument("--source", help="default: the fixture's source (D's MS)")
    b.add_argument("--out", default=str(OUT))
    b.add_argument("--rows-per-chunk", type=int, default=ROWS_PER_CHUNK)
    r = sub.add_parser("replay-images", help="copy round 1's dirty and PSF images")
    r.add_argument("--round-dir", default=str(D_RUN / "selfcal/ILTJ153010/round-1"))
    r.add_argument("--out", default=str(OUT))
    sub.add_parser("list", help="the fixtures and their selections")
    a = p.parse_args(argv)
    if a.cmd == "build":
        source = a.source or FIXTURES[a.name].get("source", str(D_MS))
        build(a.name, source, a.out, a.rows_per_chunk)
    elif a.cmd == "replay-images":
        replay_images(a.round_dir, a.out)
    else:
        print(json.dumps(FIXTURES, indent=1))


if __name__ == "__main__":
    main()
