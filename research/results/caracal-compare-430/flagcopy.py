# SPDX-License-Identifier: MIT
"""caracal-compare-430: copy CARACal's flags into another MS (research/caracal-compare-430.md 3.2).

    python flagcopy.py copy SRC_MS DST_MS OUT.json [--fields NAME,NAME] [--unmatched refuse|flag]
    python flagcopy.py verify SRC_MS DST_MS OUT.json [--fields NAME,NAME]

`copy` replaces FLAG (and FLAG_ROW) of DST's rows in the named fields (default: every
field of SRC that DST also has) by the FLAG of SRC's matching rows. Rows are matched by
field NAME, TIME (to the millisecond), and the baseline as an unordered pair of antenna
NAMEs, so a split
that renumbers fields or antennas (CARACal's transform worker, CASA mstransform) still
matches. Channels are matched by frequency: equal grids, or DST finer by an integer
factor k (each SRC channel covers k DST channels, as after CARACal's `chan_avg`). A DST
row in the named fields without a SRC row is refused (default) or flagged whole
(`--unmatched flag`, reported). Rows of other fields are not touched. `copy` ends with
`verify`, which reads both back and compares a SHA-256 of the flags in matched order.

Needs python-casacore and numpy (public PyPI). SRC is opened read only.
"""

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np

CHUNK = 20000
FREQ_TOL = 0.01  # of a SRC channel width


def _pt():
    from casacore import tables as pt

    return pt


# --- pure functions (tested without casacore) -----------------------------------------


def pack_keys(field, tms, ant1, ant2, times):
    """One int64 key per row: (index of the row's time in `times`, field, ant1, ant2).
    `field`, `ant1`, `ant2` are small non-negative ints (< 4096), `tms` integer ms."""
    ti = np.searchsorted(times, tms)
    if np.any(ti >= len(times)) or np.any(times[np.minimum(ti, len(times) - 1)] != tms):
        raise ValueError("a time is missing from the time axis")
    f, a, b = (np.asarray(v, np.int64) for v in (field, ant1, ant2))
    if max(f.max(initial=0), a.max(initial=0), b.max(initial=0)) >= 4096:
        raise ValueError("field or antenna index >= 4096")
    return ((ti.astype(np.int64) * 4096 + f) * 4096 + a) * 4096 + b


def match_rows(src_keys, dst_keys):
    """For each DST key, the SRC row with the same key, or -1. SRC keys must be unique."""
    order = np.argsort(src_keys, kind="stable")
    sk = src_keys[order]
    if sk.size and np.any(sk[1:] == sk[:-1]):
        raise ValueError("duplicate rows in SRC (same field, time and baseline)")
    pos = np.searchsorted(sk, dst_keys)
    pos_c = np.minimum(pos, max(len(sk) - 1, 0))
    hit = (
        (pos < len(sk)) & (sk[pos_c] == dst_keys)
        if sk.size
        else np.zeros(len(dst_keys), bool)
    )
    out = np.full(len(dst_keys), -1, np.int64)
    out[hit] = order[pos_c[hit]]
    return out


def chan_factor(src_freq, src_width, dst_freq):
    """k such that DST channel j lies in SRC channel j // k; checks every frequency."""
    ns, nd = len(src_freq), len(dst_freq)
    if nd % ns:
        raise ValueError(f"DST has {nd} channels, not a multiple of SRC's {ns}")
    k = nd // ns
    centre = dst_freq.reshape(ns, k).mean(axis=1)
    tol = FREQ_TOL * np.abs(src_width)
    if np.any(np.abs(centre - src_freq) > tol):
        raise ValueError("channel frequencies do not line up")
    return k


def expand(flags, k):
    """(rows, ns, corr) to (rows, ns*k, corr)."""
    return np.repeat(flags, k, axis=1) if k > 1 else flags


def digest(chunks):
    h = hashlib.sha256()
    for c in chunks:
        h.update(np.ascontiguousarray(c, np.bool_).tobytes())
    return h.hexdigest()


# --- MS access --------------------------------------------------------------------------


def _names(ms, sub):
    t = _pt().table(f"{ms}/{sub}", ack=False)
    n = list(t.getcol("NAME"))
    t.close()
    return n


def _spw(ms):
    t = _pt().table(f"{ms}/SPECTRAL_WINDOW", ack=False)
    if t.nrows() != 1:
        sys.exit(f"{ms}: {t.nrows()} spectral windows; one is supported")
    f = np.asarray(t.getcell("CHAN_FREQ", 0), float)
    w = np.asarray(t.getcell("CHAN_WIDTH", 0), float)
    t.close()
    return f, w


def _rows(ms, field_names):
    """Row columns of an MS, with field and antenna indices mapped to shared name lists."""
    t = _pt().table(str(ms), ack=False)
    cols = {c: t.getcol(c) for c in ("TIME", "FIELD_ID", "ANTENNA1", "ANTENNA2")}
    ncorr = t.getcell("FLAG", 0).shape[1] if t.nrows() else 0
    t.close()
    fn = _names(ms, "FIELD")
    an = _names(ms, "ANTENNA")
    return cols, fn, an, ncorr


def _keys(ms, wanted, all_ants, times=None):
    cols, fn, an, ncorr = _rows(ms, wanted)
    fidx = np.array([wanted.index(n) if n in wanted else -1 for n in fn])
    f = fidx[cols["FIELD_ID"]]
    aidx = np.array([all_ants.index(n) for n in an])
    a, b = aidx[cols["ANTENNA1"]], aidx[cols["ANTENNA2"]]
    # A baseline is an unordered pair: a split that reorders the ANTENNA table may
    # swap ANTENNA1 and ANTENNA2 (the visibility is conjugated; its flags are not).
    a1, a2 = np.minimum(a, b), np.maximum(a, b)
    tms = np.round(cols["TIME"] * 1000.0).astype(np.int64)
    sel = f >= 0
    return {"field": f, "tms": tms, "a1": a1, "a2": a2, "sel": sel, "ncorr": ncorr}


def plan(src, dst, fields=None):
    sf, df = _names(src, "FIELD"), _names(dst, "FIELD")
    wanted = fields or [n for n in sf if n in df]
    missing = [n for n in wanted if n not in sf or n not in df]
    if missing or not wanted:
        sys.exit(f"fields not in both MSs: {missing or 'none named'}")
    ants = sorted(set(_names(src, "ANTENNA")) | set(_names(dst, "ANTENNA")))
    s = _keys(src, wanted, ants)
    d = _keys(dst, wanted, ants)
    if s["ncorr"] != d["ncorr"]:
        sys.exit(f"correlations differ: {s['ncorr']} and {d['ncorr']}")
    times = np.unique(np.concatenate([s["tms"], d["tms"]]))
    sk = pack_keys(
        s["field"][s["sel"]],
        s["tms"][s["sel"]],
        s["a1"][s["sel"]],
        s["a2"][s["sel"]],
        times,
    )
    dk = pack_keys(
        d["field"][d["sel"]],
        d["tms"][d["sel"]],
        d["a1"][d["sel"]],
        d["a2"][d["sel"]],
        times,
    )
    src_rows = np.flatnonzero(s["sel"])
    dst_rows = np.flatnonzero(d["sel"])
    m = match_rows(sk, dk)
    match = np.where(m >= 0, src_rows[np.maximum(m, 0)], -1)  # per selected DST row
    fs, ws = _spw(src)
    fd, _ = _spw(dst)
    k = chan_factor(fs, ws, fd)
    return {"fields": wanted, "dst_rows": dst_rows, "src_of_dst": match, "k": k,
            "src_selected": int(s["sel"].sum()), "nchan_src": len(fs), "nchan_dst": len(fd)}  # fmt: skip


def _read_rows(t, rows, col="FLAG"):
    """FLAG of arbitrary rows, read in sorted contiguous runs."""
    if not len(rows):
        return np.zeros((0, 0, 0), bool)
    out = np.empty((len(rows),) + t.getcell(col, int(rows[0])).shape, bool)
    order = np.argsort(rows)
    r = rows[order]
    start = 0
    while start < len(r):
        end = start + 1
        while end < len(r) and r[end] == r[end - 1] + 1 and end - start < CHUNK:
            end += 1
        out[order[start:end]] = t.getcol(col, int(r[start]), end - start)
        start = end
    return out


def copy(src, dst, out, *opts):
    t0 = time.time()
    fields = opts[opts.index("--fields") + 1].split(",") if "--fields" in opts else None
    unmatched = (
        opts[opts.index("--unmatched") + 1] if "--unmatched" in opts else "refuse"
    )
    p = plan(src, dst, fields)
    miss = p["src_of_dst"] < 0
    if miss.any() and unmatched != "flag":
        sys.exit(f"{int(miss.sum())} DST rows have no SRC row (use --unmatched flag)")
    pt = _pt()
    ts = pt.table(str(src), ack=False)
    td = pt.table(str(dst), readonly=False, ack=False)
    has_row = "FLAG_ROW" in td.colnames()
    rows, srcs = p["dst_rows"], p["src_of_dst"]
    changed = 0
    for i in range(0, len(rows), CHUNK):
        dr, sr = rows[i : i + CHUNK], srcs[i : i + CHUNK]
        old = _read_rows(td, dr)
        new = np.ones_like(old)
        ok = sr >= 0
        if ok.any():
            new[ok] = expand(_read_rows(ts, sr[ok]), p["k"])
        changed += int((new != old).sum())
        sel = td.selectrows(dr.tolist())
        sel.putcol("FLAG", new)
        if has_row:
            sel.putcol("FLAG_ROW", new.all(axis=(1, 2)))
        sel.close()
    td.close()
    ts.close()
    res = {"src": str(src), "dst": str(dst), "fields": p["fields"], "chan_factor": p["k"],
           "nchan_src": p["nchan_src"], "nchan_dst": p["nchan_dst"],
           "dst_rows": len(rows), "unmatched_flagged": int(miss.sum()),
           "src_rows_in_fields": p["src_selected"], "cells_changed": changed,
           "seconds": round(time.time() - t0, 1)}  # fmt: skip
    res.update(verify(src, dst, None, *opts))
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))
    return res


def verify(src, dst, out=None, *opts):
    fields = opts[opts.index("--fields") + 1].split(",") if "--fields" in opts else None
    p = plan(src, dst, fields)
    pt = _pt()
    ts = pt.table(str(src), ack=False)
    td = pt.table(str(dst), ack=False)
    rows, srcs = p["dst_rows"], p["src_of_dst"]
    ok = srcs >= 0
    a, b = [], []
    for i in range(0, len(rows), CHUNK):
        dr, sr, o = rows[i : i + CHUNK], srcs[i : i + CHUNK], ok[i : i + CHUNK]
        a.append(_read_rows(td, dr[o]))
        b.append(expand(_read_rows(ts, sr[o]), p["k"]))
    ts.close()
    td.close()
    res = {"flags_sha256_dst": digest(a), "flags_sha256_src_mapped": digest(b)}
    res["verified"] = res["flags_sha256_dst"] == res["flags_sha256_src_mapped"]
    res["flagged_fraction"] = (
        float(np.mean(np.concatenate([x.ravel() for x in a]))) if a else None
    )
    if out:
        Path(out).write_text(json.dumps(res, indent=1))
        print(json.dumps(res))
    if not res["verified"]:
        sys.exit("verify: DST flags differ from SRC's")
    return res


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    {"copy": copy, "verify": verify}[verb](*args)
