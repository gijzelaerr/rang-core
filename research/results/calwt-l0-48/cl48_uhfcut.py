# SPDX-License-Identifier: MIT
"""calwt-l0-48 (#48), research/calwt-l0-48.md section 3: the UHF cut.

    python cl48_uhfcut.py SOURCE_MS OUT_MS MANIFEST.json

Scans 1-5 and channels 2048-2559 of UHF gate run D's MS (capture block
1752418159, native L0 through mvftoms), every value copied verbatim: DATA and
WEIGHT_SPECTRUM sliced by channel, WEIGHT and SIGMA as mvftoms wrote them, FLAG
(and FLAG_ROW) from D's flag version rang_calibrate_20261127T170456Z, the small
columns as they are. Subtables copied whole; SPECTRAL_WINDOW cut to the 512
channels. The source is opened read only. Adapted from tools/dev_fixtures.py
(build), without its averaging. Needs python-casacore (public PyPI)."""

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from casacore import tables as ct

SCANS = (1, 2, 3, 4, 5)
CH0, CH1 = 2048, 2560  # channels CH0 .. CH1 - 1
FLAGVERSION = "rang_calibrate_20261127T170456Z"
ROWS_PER_CHUNK = 4032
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
    "WEIGHT",
    "SIGMA",
]
SLICED = ["DATA", "WEIGHT_SPECTRUM"]


def main(source, out, manifest):
    t0 = time.time()
    source, out = Path(source).resolve(), Path(out)
    if out.exists():
        sys.exit(f"{out} exists")
    src = ct.table(str(source), readonly=True, ack=False, lockoptions="autonoread")
    scan = src.getcol("SCAN_NUMBER")
    rows = np.flatnonzero(np.isin(scan, SCANS))
    if not np.array_equal(rows, np.arange(rows[0], rows[0] + len(rows))):
        sys.exit("scans 1-5 are not one contiguous run of rows")
    r0, nrow = int(rows[0]), len(rows)
    sel = src.selectrows(rows[:1])
    sel.copy(str(out), deep=True, valuecopy=True, copynorows=True)
    sel.close()
    dst = ct.table(str(out), readonly=False, ack=False)
    for c in list(dst.colnames()):
        if c not in SMALL:
            dst.removecols(c)
    dst.addrows(nrow)
    for val in src.getkeywords().values():
        if isinstance(val, str) and val.startswith("Table: "):
            sub = Path(val[len("Table: ") :])
            target = out / sub.name
            shutil.rmtree(target)
            st = ct.table(str(sub), readonly=True, ack=False, lockoptions="autonoread")
            st.copy(str(target), deep=True, valuecopy=True)
            st.close()
    nchan, ncorr = src.getcell("DATA", r0).shape
    nout = CH1 - CH0
    for c, value, vtype, tile in (
        ("DATA", 0j, "complex", 64),
        ("FLAG", False, "boolean", 256),
        ("WEIGHT_SPECTRUM", 0.0, "float", 128),
    ):
        desc = ct.makearrcoldesc(
            c, value, valuetype=vtype, shape=[nout, ncorr], ndim=2
        )
        dst.addcols(
            ct.maketabdesc([desc]),
            {
                "TYPE": "TiledColumnStMan",
                "NAME": f"Tiled_{c}",
                "SPEC": {"DEFAULTTILESHAPE": np.array([ncorr, tile, 64], np.int32)},
            },
        )
    fv = source.parent / f"{source.name}.flagversions" / f"flags.{FLAGVERSION}"
    flagver = ct.table(str(fv), readonly=True, ack=False)
    if flagver.nrows() != src.nrows():
        sys.exit(f"{fv}: {flagver.nrows()} rows, the MS {src.nrows()}")
    blc, trc = [CH0, 0], [CH1 - 1, ncorr - 1]
    cols = SMALL + SLICED + ["FLAG"]
    hashes = {c: hashlib.sha256() for c in cols}
    for s in range(r0, r0 + nrow, ROWS_PER_CHUNK):
        m = min(ROWS_PER_CHUNK, r0 + nrow - s)
        vals = {c: src.getcol(c, s, m) for c in SMALL}
        if "FLAG_ROW" in flagver.colnames():
            vals["FLAG_ROW"] = flagver.getcol("FLAG_ROW", s, m)
        for c in SLICED:
            vals[c] = src.getcolslice(c, blc, trc, startrow=s, nrow=m)
        vals["FLAG"] = flagver.getcolslice("FLAG", blc, trc, startrow=s, nrow=m)
        for c, v in vals.items():
            v = np.ascontiguousarray(v)
            dst.putcol(c, v, s - r0, m)
            hashes[c].update(v.tobytes())
        if (s - r0) // ROWS_PER_CHUNK % 20 == 0:
            print(f"{s - r0 + m}/{nrow} rows, {time.time() - t0:.0f} s", flush=True)
    dst.flush()
    spw_src = ct.table(str(source / "SPECTRAL_WINDOW"), readonly=True, ack=False)
    freq = spw_src.getcol("CHAN_FREQ")[0]
    width = spw_src.getcol("CHAN_WIDTH")[0]
    spw_src.close()
    if freq.size != nchan:
        sys.exit("SPECTRAL_WINDOW and DATA disagree on the channel count")
    spw = ct.table(str(out / "SPECTRAL_WINDOW"), readonly=False, ack=False)
    sl = slice(CH0, CH1)
    spw.putcol("NUM_CHAN", np.array([nout], np.int32))
    for c in ("CHAN_FREQ", "CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
        spw.putcell(c, 0, spw.getcell(c, 0)[sl])
    spw.putcell("TOTAL_BANDWIDTH", 0, float(width[sl].sum()))
    spw.putcell("REF_FREQUENCY", 0, float(freq[CH0]))
    spw.close()
    dst.close()
    src.close()
    flagver.close()
    result = {
        "source": str(source),
        "source_table_dat_sha256": hashlib.sha256(
            (source / "table.dat").read_bytes()
        ).hexdigest(),
        "out": str(out),
        "scans": list(SCANS),
        "source_rows": [r0, r0 + nrow - 1],
        "rows": nrow,
        "channels": [CH0, CH1 - 1],
        "freq_hz": [float(freq[CH0]), float(freq[CH1 - 1])],
        "flag_version": FLAGVERSION,
        "column_sha256": {c: h.hexdigest() for c, h in hashes.items()},
        "seconds": time.time() - t0,
    }
    Path(manifest).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
