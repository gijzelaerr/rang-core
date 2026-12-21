# SPDX-License-Identifier: MIT
"""`refant: auto-quality` (issue #96): a reference antenna chosen by the
calibrators' data, with CARACal's geometric choice (`snel.cal_refant`) as a
tie-break.

Over the cross-correlation rows of the calibrator fields (the `fcal`,
`bpcal`, `gcal` and `xcal` roles), per antenna:

- `connected`: the fraction of (scan, other antenna) pairs whose baseline
  has at least one unflagged parallel-hand cell, the share of the array a
  solve can reference to it directly (E2-N's m022 left 19 antennas without
  one, research/k-fallback-60.md);
- `unflagged`: the fraction of its baselines' parallel-hand cells
  unflagged;
- `scatter`: the robust scatter (1.4826 MAD) of the log of each row's mean
  unflagged parallel-hand amplitude about its baseline and scan's median,
  over its rows: how steady its gains are within a scan.

Antennas are ordered by `connected`, then `unflagged`, each in bands of
`BAND` (0.05) below the best antenna's value, so that differences of a few
cells do not decide; within a band by `scatter`; then by CARACal's rule
(antennas CARACal would pick first), then by name. The first three are the
refant list, as `auto` gives three. The ranking is recorded in the calibrate summary (`refant_auto`). Reads
FLAG and the parallel hands of DATA of the calibrator rows in blocks of
rows; no weights are used.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from . import core_chunks, core_ms

ROLES = ("fcal", "bpcal", "gcal", "xcal")
BLOCK_ROWS = 20000
BAND = 0.05
MODE = "auto-quality"


def calibrator_fields(config, ms) -> list[int]:
    """FIELD ids of the calibrator roles of `config` on `ms`."""
    with core_ms.open_table(Path(ms) / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
    ids = set()
    for role in ROLES:
        for token in config["fields"].get(role) or []:
            if isinstance(token, int) or str(token).isdigit():
                ids.add(int(token))
            elif token in names:
                ids.add(names.index(token))
            elif token in ROLES:
                continue
            else:
                raise ValueError(f"refant auto-quality: no field {token!r}")
    if not ids:
        raise ValueError(
            "refant auto-quality: no calibrator field (fcal, bpcal, gcal, xcal) is set"
        )
    return sorted(ids)


def _band(value, best):
    """0 within `BAND` of `best` (higher is better), 1 within two, ..."""
    return int(np.floor(round((best - value) / BAND, 9)))


def metrics(ms, fields, block_rows=BLOCK_ROWS):
    """Per antenna {connected, unflagged, scatter, rows} on the cross rows
    of `fields`."""
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        nant = len(t.getcol("NAME"))
    with core_ms.open_table(ms) as t:
        field_id = t.getcol("FIELD_ID")
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        scan = t.getcol("SCAN_NUMBER")
        flag_row = t.getcol("FLAG_ROW")
        rows = np.flatnonzero(np.isin(field_id, fields) & (a1 != a2))
        good = np.zeros(len(rows), np.int64)
        cells = np.zeros(len(rows), np.int64)
        amp = np.full(len(rows), np.nan)
        at = 0
        for start, n in core_chunks.runs(rows):
            for lo in range(start, start + n, block_rows):
                k = min(block_rows, start + n - lo)
                flag = t.getcol("FLAG", lo, k)[..., (0, -1)]
                data = t.getcol("DATA", lo, k)[..., (0, -1)]
                keep = ~(flag | flag_row[lo : lo + k, None, None])
                count = keep.sum((1, 2))
                good[at : at + k] = count
                cells[at : at + k] = keep[0].size
                total = np.where(keep, np.abs(data), 0.0).sum((1, 2))
                with np.errstate(invalid="ignore", divide="ignore"):
                    amp[at : at + k] = np.where(count > 0, total / count, np.nan)
                at += k
    p, q, s = a1[rows], a2[rows], scan[rows]
    out = []
    scans = np.unique(s)
    # baseline-scan medians of the log amplitude, for the scatter
    logamp = np.log(np.where(amp > 0, amp, np.nan))
    key = (np.minimum(p, q).astype(np.int64) * nant + np.maximum(p, q)) * (
        int(scans.max()) + 1 if len(scans) else 1
    ) + s
    resid = np.full(len(rows), np.nan)
    for k in np.unique(key):
        sel = key == k
        v = logamp[sel]
        if np.isfinite(v).any():
            resid[sel] = v - np.nanmedian(v)
    for a in range(nant):
        mine = (p == a) | (q == a)
        other = np.where(p == a, q, p)[mine]
        live = good[mine] > 0
        pairs = {(int(sc), int(b)) for sc, b in zip(s[mine], other)}
        live_pairs = {
            (int(sc), int(b)) for sc, b, ok in zip(s[mine], other, live) if ok
        }
        possible = len(scans) * (nant - 1)
        r = resid[mine]
        r = r[np.isfinite(r)]
        scatter = (
            float(1.4826 * np.median(np.abs(r - np.median(r)))) if len(r) else np.nan
        )
        out.append(
            {
                "id": a,
                "rows": int(mine.sum()),
                "pairs": len(pairs),
                "connected": len(live_pairs) / possible if possible else 0.0,
                "unflagged": float(good[mine].sum() / max(cells[mine].sum(), 1)),
                "scatter": scatter,
            }
        )
    return out


def choose(config, ms, caracal_order=()):
    """(names, record): the three best antennas by `metrics` on the
    calibrator fields, `caracal_order` (CARACal's qualifying names, in its
    order) breaking ties."""
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
    fields = calibrator_fields(config, ms)
    per = metrics(ms, fields)
    caracal = {n: i for i, n in enumerate(caracal_order)}
    for m in per:
        m["name"] = names[m["id"]]
        m["caracal"] = caracal.get(m["name"])
    with_data = [m for m in per if m["rows"] > 0 and m["unflagged"] > 0]
    if not with_data:
        raise ValueError(
            "refant auto-quality: no antenna has unflagged calibrator data"
        )
    best_c = max(m["connected"] for m in with_data)
    best_u = max(m["unflagged"] for m in with_data)
    for m in with_data:
        m["bands"] = [_band(m["connected"], best_c), _band(m["unflagged"], best_u)]
    ordered = sorted(
        with_data,
        key=lambda m: (
            *m["bands"],
            m["scatter"] if np.isfinite(m["scatter"]) else np.inf,
            m["caracal"] if m["caracal"] is not None else len(caracal),
            m["name"],
        ),
    )
    picked = [m["name"] for m in ordered[:3]]
    record = {
        "mode": MODE,
        "names": picked,
        "fields": fields,
        "ranking": [
            {
                k: m[k]
                for k in (
                    "name",
                    "bands",
                    "connected",
                    "unflagged",
                    "scatter",
                    "caracal",
                )
            }
            for m in ordered
        ],
    }
    return picked, record
