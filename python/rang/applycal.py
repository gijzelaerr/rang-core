# SPDX-License-Identifier: GPL-3.0-or-later
# Follows CASA's C++ source in part (Copyright (C) Associated
# Universities, Inc. Washington DC, USA; (L)GPL version 2 or later):
# notices in THIRD-PARTY-NOTICES.txt.
"""CASA `applycal` on a Measurement Set (task C4b, research/c4b-apply-ms.md;
C1 step 7). For example::

    from rang import applycal
    summary = applycal.applycal("my.ms", ["cal.K", "cal.G", "cal.B"],
                                interp=["linear"], gainfield=["", "nearest", ""],
                                calwt=[False], field=["SIM-TARGET"])

Rows are read in chunks through W1's `rang.core_writeback.WriteBack` (a CASA
flag version is saved before the first write), corrected in the Rust kernel
(`rang.cal_apply.apply`, C4a) per field and data description, and written:
CORRECTED_DATA (added and initialised to DATA when absent, as CASA's
`calibrater.open(addcorr=True)`) for the selected rows, FLAG as the input OR
the tables' flags (`applymode='calflag'`), and, when a G, T or B table has
`calwt` true, WEIGHT and WEIGHT_SPECTRUM reset from SIGMA (SIGMA_SPECTRUM)
and scaled as CASA's `VisJones::updateWt2` (the weights replaced are kept
as weight version `rang_original`, issue #536). K, Df and general Jones terms do
not scale weights, as in CASA. Rows of fields not selected are left as they
are. CASA's argument rules are kept: a one-element `interp`, `gainfield` or
`calwt` list is broadcast; a missing `interp` is `linear`, a missing
`gainfield` is `''`.

Field maps (`gainfield`, CASA's `CTPatchedInterp`): `''` pools every field
of the table into one time series per antenna; a field name or id uses that
table field's rows; `nearest` uses, for each MS field, the table field
nearest on the sky (the only one when the table has one; a tie is an error).

`apply_complex` applies the `complex` gains of a QuartiCal gain store (W2's
`rang-core calibrate`) to the fields and scans they were solved on, on
their own solution bins (`rang.cal_apply.apply_jones`).
"""

from dataclasses import dataclass

import numpy as np

from . import cal_apply, core_ms, core_tasks, core_writeback
from .formats import caltable, quartical_store

MODES = ("calflag", "calflagstrict")
WEIGHT_KINDS = ("G", "T", "B")  # diagonal and scalar Jones (`updateWt2`)
LINEAR = (9, 10, 11, 12)


class ApplyError(ValueError):
    """An apply that cannot run as asked."""


# -- the Measurement Set's subtables -------------------------------------------


def ms_info(ms):
    """FIELD names and phase centres, the window of each data description and
    its CHAN_FREQ, and the antenna count of `ms`."""
    with core_ms.open_table(ms / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
        try:
            phase = np.asarray(t.getcol("PHASE_DIR"), np.float64)
        except OSError:  # undefined cells; only gainfield 'nearest' needs them
            phase = np.full((len(names), 1, 2), np.nan)
    with core_ms.open_table(ms / "DATA_DESCRIPTION") as t:
        spw_of = [int(s) for s in t.getcol("SPECTRAL_WINDOW_ID")]
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freqs = [
            np.asarray(t.getcol("CHAN_FREQ", i, 1)[0], float) for i in range(t.nrows)
        ]
    with core_ms.open_table(ms / "ANTENNA") as t:
        nant = t.nrows
    return {
        "fields": names,
        "phase_dir": phase.reshape(len(names), -1, 2)[:, 0, :],
        "spw_of_ddid": spw_of,
        "chan_freq": freqs,
        "nant": nant,
    }


def _unit(lon_lat):
    lon, lat = lon_lat[..., 0], lon_lat[..., 1]
    return np.stack(
        [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=-1
    )


def separation(a, b):
    """Great-circle separation (radians) of (lon, lat) pairs."""
    ua, ub = _unit(np.asarray(a, float)), _unit(np.asarray(b, float))
    cross = np.linalg.norm(np.cross(ua, ub), axis=-1)
    return np.arctan2(cross, np.sum(ua * ub, axis=-1))


def field_map(table, gainfield, info):
    """{MS field id: table FIELD_ID or `cal_apply.POOLED`} for one table and
    its `gainfield`, as CASA's `CTPatchedInterp` (module docstring)."""
    present = sorted({int(f) for f in table.column("FIELD_ID")})
    nfield = len(info["fields"])
    text = "" if gainfield is None else str(gainfield).strip()
    if text == "":
        return dict.fromkeys(range(nfield), cal_apply.POOLED)
    ct_field = table.subtables.get("FIELD", {})
    ct_names = [str(n) for n in ct_field.get("NAME", [])]
    if text == "nearest":
        if len(present) == 1:
            return dict.fromkeys(range(nfield), present[0])
        dirs = np.array(
            [
                np.asarray(ct_field["PHASE_DIR"][f], float).reshape(-1, 2)[0]
                for f in present
            ]
        )
        out = {}
        for f in range(nfield):
            sep = separation(dirs, info["phase_dir"][f])
            order = np.argsort(sep, kind="stable")
            if len(order) > 1 and sep[order[1]] == sep[order[0]]:
                raise ApplyError(
                    f"gainfield nearest: two table fields are equally near MS field "
                    f"{info['fields'][f]!r}, as CASA refuses"
                )
            out[f] = present[int(order[0])]
        return out
    if text.isdigit():
        chosen = int(text)
    elif text in ct_names:
        chosen = ct_names.index(text)
    else:
        raise ApplyError(
            f"gainfield {text!r}: not a field of the table (fields {ct_names}); give one "
            "name or id, nearest, or an empty string"
        )
    if chosen not in present:
        raise ApplyError(f"gainfield {text!r}: the table has no solutions for it")
    return dict.fromkeys(range(nfield), chosen)


def _broadcast(values, n, default, name):
    if values is None:
        values = []
    if isinstance(values, (str, bool)):
        values = [values]
    values = list(values)
    if len(values) == 1:
        return values * n
    if len(values) > n:
        raise ApplyError(f"{name}: {len(values)} values for {n} tables")
    return values + [default] * (n - len(values))


def _field_ids(field, info):
    if field is None:
        return list(range(len(info["fields"])))
    if isinstance(field, (str, int)):
        field = [field]
    out = []
    for f in field:
        if isinstance(f, (int, np.integer)) and 0 <= int(f) < len(info["fields"]):
            out.append(int(f))
        elif isinstance(f, str) and f in info["fields"]:
            out.extend(i for i, n in enumerate(info["fields"]) if n == f)
        elif isinstance(f, str) and f.isdigit() and int(f) < len(info["fields"]):
            out.append(int(f))
        else:
            raise ApplyError(f"field {f!r}: not a field of the MS ({info['fields']})")
    return sorted(set(out))


# -- weights -------------------------------------------------------------------


def _reset_weights(sigma, sigma_spectrum, nchan, spectrum):
    """CASA's weights from sigma: 1/sigma^2 (0 where sigma is not positive),
    per channel from SIGMA_SPECTRUM when it exists, else SIGMA repeated."""

    def inv2(s):
        s = np.asarray(s, np.float32)
        out = np.zeros_like(s)
        good = s > 0
        out[good] = np.float32(1) / (s[good] * s[good])
        return out

    if not spectrum:
        return inv2(sigma), None
    if sigma_spectrum is not None:
        ws = inv2(sigma_spectrum)
    else:
        ws = np.repeat(inv2(sigma)[:, None, :], nchan, axis=1)
    return None, ws


def _median_over_channels(ws):
    """casacore `partialMedians(ws, axis 1)` as CASA writes WEIGHT: the
    element at index (n - 1) // 2 of the sorted channel values, so the lower
    of the two middle values for an even n (measured after run -02 of
    research/c4b-apply-ms.md: CASA's WEIGHT equals it on every value; the
    upper one missed by up to 9.5e-3). `np.partition` puts that element
    where the sort would, NaN last as the sort does (issue #469)."""
    k = (ws.shape[1] - 1) // 2
    return np.partition(ws, k, axis=1)[:, k, :]


def _b_scale(table, interp, spw, table_field, nant, times):
    """BJones::calcWtScale: per (antenna, time, receptor) the mean of |B|^2
    over the solution channels unflagged after time interpolation; 1 where
    none is. Returns (nant, len(times), 2) float32."""
    t_mode = interp.split(",")[0].strip()
    out = np.ones((nant, len(times), 2), np.float32)
    params, flags = table.params, table.flags
    for a in range(nant):
        rows, t = cal_apply._rows(table, a, spw, table_field)
        if not len(rows):
            continue
        amp = np.abs(params[rows]).astype(np.float32)  # (slot, chan, 2)
        val, flg = caltable._interpolate(t, amp, flags[rows], times, t_mode)
        a2 = np.where(flg, np.float32(0), val * val)
        n = (~flg).sum(axis=1).astype(np.float32)  # (time, 2)
        mean = np.where(n > 0, a2.sum(axis=1, dtype=np.float32) / np.maximum(n, 1), 1)
        norm = np.sqrt(mean.astype(np.float32))
        out[a] = (norm * norm).astype(np.float32)
    return out


def _weight_scale(kind, table, interp, spw, table_field, chunk, freqs, nant):
    """(rows, chan or 1, 4) float32 weight scale of one table on one group.
    A G or T table with one solution channel has the same value on every
    data channel (the kernel's frequency resampling of one channel returns
    it for every channel), so it is evaluated at the first channel only and
    returned as (rows, 1, 4) (issue #469)."""
    a1, a2, time = chunk["ANTENNA1"], chunk["ANTENNA2"], chunk["TIME"]
    if kind == "B":
        uniq, inv = np.unique(time, return_inverse=True)
        s = _b_scale(table, interp, spw, table_field, nant, uniq)
        sp, sq = s[a1, inv.reshape(-1)], s[a2, inv.reshape(-1)]
        out = np.stack(
            [
                sp[:, 0] * sq[:, 0],
                sp[:, 0] * sq[:, 1],
                sp[:, 1] * sq[:, 0],
                sp[:, 1] * sq[:, 1],
            ],
            axis=-1,
        )
        return out[:, None, :].astype(np.float32)
    if len(table.solution_frequencies(spw)) == 1:
        freqs = freqs[:1]
    ones = np.ones((len(time), len(freqs), 4), np.complex64)
    g, _ = cal_apply.apply(
        ones,
        False,
        time,
        a1,
        a2,
        freqs,
        [table],
        spw=spw,
        interp=[interp],
        direction="corrupt",
        nant=nant,
        table_fields=[table_field],
    )
    return (np.abs(g.astype(np.complex128)) ** 2).astype(np.float32)


# -- applycal ------------------------------------------------------------------


def _field_angles(w, chunk_rows, fields, frame, receptor_angle):
    """P's angle table (`rang.cal_pol.angle_table`) of each of `fields`, over
    all of its rows: the field's unique times and antennas are collected
    chunk by chunk, so no per-row array of the MS is held (task W3b,
    research/w3b-chainchunks.md); the angles equal `row_angles`'."""
    from . import cal_pol

    times = {int(f): [] for f in fields}
    used = {int(f): [] for f in fields}
    for s, n in w.chunks(chunk_rows):
        fid = w.read("FIELD_ID", s, n)
        if not np.isin(fid, list(times)).any():
            continue
        t, a1, a2 = (w.read(k, s, n) for k in ("TIME", "ANTENNA1", "ANTENNA2"))
        for f, seen in times.items():
            sel = fid == f
            if sel.any():
                seen[:] = [np.unique(np.concatenate([*seen, t[sel]]))]
                used[f] = [np.unique(np.concatenate([*used[f], a1[sel], a2[sel]]))]
    return {
        f: cal_pol.angle_table_at(
            w.ms, times[f][0], used[f][0].astype(np.int64), f, frame, receptor_angle
        )
        for f in times
        if times[f]
    }


def _load(t):
    return t if isinstance(t, caltable.CalTable) else caltable.read(t)


def _all_paths(gaintable):
    """True when every table is given by its path (a worker can read it)."""
    return all(not isinstance(t, caltable.CalTable) for t in gaintable)


@dataclass
class ApplyContext:
    """What one row chunk of `applycal` needs besides its rows
    (research/chunk-task-api-1b.md 1.1): the tables, the settings resolved
    once per call, and P's angle tables of the fields."""

    tables: list
    interp: list
    maps: list  # per table {MS field id: table FIELD_ID or cal_apply.POOLED}
    fields: list
    scan: list | None
    applymode: str
    column: str
    weighted: list
    spectrum: bool
    sigma_spectrum: bool
    nchan: int
    info: dict
    threads: int
    parang: bool
    angle_tables: dict  # {field id: (times, angles)}
    parang_flags: str
    # Issue #85: the output column was added by this call (or left being
    # initialised by an interrupted one) and holds nothing yet, so each chunk
    # writes DATA's values (clearcal's) in the rows it does not correct.
    fresh: bool = False

    @property
    def write_weights(self):
        return any(self.weighted)


def _apply_rows(source, start, nrow, ctx):
    """The partial of one row chunk `(start, nrow)` read from `source` (the
    `WriteBack` session or a reader): the output column, the new FLAG and,
    with calwt, WEIGHT and WEIGHT_SPECTRUM of the chunk, the counts and the
    uncovered (table, field, spw); None when no row of the chunk is
    selected (with `ctx.fresh`, a partial of DATA's values and no FLAG).
    Never writes. The output column is read only when a selected row keeps
    its old value or a row is not selected (issue #85). One group of
    `_apply_chunk`."""
    part = _apply_chunk(source, start, nrow, [ctx])
    if part is None:
        return None
    group = part.pop("groups")[0] or {
        "rows": 0,
        "before": 0,
        "after": 0,
        "uncovered": [],
    }
    return {
        "start": part["start"],
        **{k: group[k] for k in ("rows", "before", "after")},
        "out": part["out"],
        "flag": part["flag"],
        "weight": part["weight"],
        "wspec": part["wspec"],
        "uncovered": group["uncovered"],
    }


def _apply_chunk(source, start, nrow, ctxs):
    """The partial of one row chunk for the target groups `ctxs` (one
    `ApplyContext` each, on disjoint rows, with the same output column and
    `fresh`; issue #441): DATA, FLAG and the weights read once, each group's
    rows corrected with its own tables, and the output column, FLAG and,
    when a group with calwt has rows here, WEIGHT and WEIGHT_SPECTRUM of the
    chunk, with per group (None where it has no row) the counts and the
    uncovered (table, field, spw). None when no group has a row in the chunk
    (with `fresh`, a partial of DATA's values and no FLAG). Never writes.
    Each group's rows get what its own `_apply_rows` pass would give them.
    `_read_chunk`, `_compute_chunk` and `_keep_old` in turn (issue #450)."""
    inputs = _read_chunk(source, start, nrow, ctxs)
    return _keep_old(source, _compute_chunk(inputs, ctxs), ctxs[0].column)


def _read_chunk(source, start, nrow, ctxs):
    """Every read of `_apply_chunk` but the old values of rows a table does
    not cover (`_keep_old`): the inputs of `_compute_chunk`, which reads no
    MS, so it may run on another thread than `source`'s (issue #450)."""
    from .core_chunks import _getter

    read = _getter(source)
    first = ctxs[0]
    fresh, column = first.fresh, first.column
    c = {
        k: read(k, start, nrow)
        for k in ("FIELD_ID", "DATA_DESC_ID", "TIME", "ANTENNA1", "ANTENNA2")
    }
    scans = None
    sels = []
    for ctx in ctxs:
        sel = np.isin(c["FIELD_ID"], ctx.fields)
        if ctx.scan is not None:
            if scans is None:
                scans = read("SCAN_NUMBER", start, nrow)
            sel &= np.isin(scans, ctx.scan)
        sels.append(sel)
    union = np.logical_or.reduce(sels)
    inputs = {"start": int(start), "nrow": int(nrow), "c": c, "sels": sels}
    if not union.any():
        inputs["empty"] = True
        inputs["values"] = _data_values(read, start, nrow) if fresh else None
        return inputs
    inputs["empty"] = False
    inputs["all"] = bool(union.all())
    inputs["data"] = read("DATA", start, nrow)
    inputs["flag"] = read("FLAG", start, nrow)
    inputs["old"] = None
    if not fresh and not inputs["all"]:
        inputs["old"] = read(column, start, nrow)
    inputs["weights"] = None
    # read only where a group with calwt has rows, as its own pass would.
    # WEIGHT and WEIGHT_SPECTRUM are not read here: calwt resets them from
    # SIGMA, so only the rows it does not write need their old values,
    # which `_keep_old` reads when there are any (issue #469).
    if any(ctx.write_weights and sel.any() for ctx, sel in zip(ctxs, sels)):
        inputs["weights"] = {
            "sigma": read("SIGMA", start, nrow),
            "sigsp": (
                read("SIGMA_SPECTRUM", start, nrow) if first.sigma_spectrum else None
            ),
        }
    return inputs


def _keep_old(source, part, column):
    """`part` with the old values of the output column written into the rows
    a table did not cover, when `_compute_chunk` held no old value there
    (`part['keep']`, removed here with `part['nrow']`), and the old WEIGHT
    and WEIGHT_SPECTRUM in the rows calwt did not write (`part['wkeep']`;
    issue #469). Reads `source`, so it runs on the thread that owns it,
    before the chunk is written."""
    if part is None:
        return None
    idx = part.pop("keep", None)
    nrow = part.pop("nrow", None)
    widx = part.pop("wkeep", None)
    if idx is None and widx is None:
        return part
    from .core_chunks import _getter

    read = _getter(source)
    if idx is not None:
        part["out"][idx] = read(column, part["start"], nrow)[idx]
    if widx is not None:
        part["weight"][widx] = read("WEIGHT", part["start"], nrow)[widx]
        if part["wspec"] is not None:
            part["wspec"][widx] = read("WEIGHT_SPECTRUM", part["start"], nrow)[widx]
    return part


def _inline_partials(w, chunks, ctxs, overlap=True):
    """`_apply_chunk`'s partials of `chunks` in order, in this process: with
    `overlap` (and two chunks or more, no profile open: its timers are not
    thread-safe) chunk i is corrected on a worker thread while this thread,
    the one that owns `w`, hands back chunk i-1 for writing and reads chunk
    i+1 (`core_tasks.overlapped`, issue #450). The partials are those of the
    serial loop."""
    from . import core_profile

    column = ctxs[0].column
    if not overlap or len(chunks) < 2 or core_profile.active():
        for start, nrow in chunks:
            yield _apply_chunk(w, start, nrow, ctxs)
        return
    for part in core_tasks.overlapped(
        chunks,
        lambda chunk: _read_chunk(w, chunk[0], chunk[1], ctxs),
        lambda chunk, inputs: _compute_chunk(inputs, ctxs),
    ):
        yield _keep_old(w, part, column)


def _compute_chunk(inputs, ctxs):
    """`_apply_chunk`'s partial from the inputs `_read_chunk` gave, with
    `keep` (the row indices for `_keep_old`, or None) and `nrow`. Reads no
    MS (issue #450)."""
    first = ctxs[0]
    fresh = first.fresh
    start, nrow, c, sels = (inputs[k] for k in ("start", "nrow", "c", "sels"))
    if inputs["empty"]:
        if not fresh:
            return None
        return {
            "start": start,
            "out": inputs["values"],
            "flag": None,
            "weight": None,
            "wspec": None,
            "groups": [None] * len(ctxs),
        }
    data, flag, weights = inputs["data"], inputs["flag"], inputs["weights"]
    if weights is not None:
        # filled by calwt in its rows, by `_keep_old` in the others
        weights = {
            **weights,
            "weight": np.empty((nrow, data.shape[2]), np.float32),
            "wspec": np.empty(data.shape, np.float32) if first.spectrum else None,
            "done": np.zeros(nrow, bool),
        }
    if fresh:
        out = np.array(data, np.complex64)  # clearcal's copy of DATA
    elif inputs["all"]:
        out = np.empty(data.shape, np.complex64)  # filled below
    else:
        out = inputs["old"]
    new_flag = flag.copy()
    weighted = weights is not None
    # rows of an existing column that keep their old value, when `out`
    # was not read from it
    keep = [] if inputs["all"] and not fresh else None
    groups = []
    for ctx, sel in zip(ctxs, sels):
        if not sel.any():
            groups.append(None)
            continue
        uncovered = _correct(ctx, c, sel, data, flag, out, new_flag, weights, keep)
        groups.append(
            {
                "rows": int(sel.sum()),
                "before": int(flag[sel].sum()),
                "after": int(new_flag[sel].sum()),
                "uncovered": sorted(uncovered),
            }
        )
    wkeep = np.flatnonzero(~weights["done"]) if weighted else None
    return {
        "start": start,
        "out": out,
        "flag": new_flag,
        "weight": weights["weight"] if weighted else None,
        "wspec": weights["wspec"] if weighted else None,
        "groups": groups,
        "keep": np.concatenate(keep) if keep else None,
        "wkeep": wkeep if wkeep is not None and len(wkeep) else None,
        "nrow": nrow,
    }


def _correct(ctx, c, sel, data, flag, out, new_flag, weights, keep):
    """Correct the rows `sel` of one chunk with the tables of `ctx`, in
    place: `out`, `new_flag` and, with calwt, `weights` (`_apply_chunk`).
    Rows a table does not cover keep their value; their indices go to
    `keep` when it is a list (`out` holds no old value there). Returns the
    uncovered (table, field, spw)."""
    from . import cal_pol

    tables, interp, maps, info = ctx.tables, ctx.interp, ctx.maps, ctx.info
    spectrum, nchan = ctx.spectrum, ctx.nchan
    uncovered = set()
    keys = np.stack([c["FIELD_ID"], c["DATA_DESC_ID"]], axis=1)[sel]
    rows_sel = np.flatnonzero(sel)
    for fid, ddid in np.unique(keys, axis=0):
        idx = rows_sel[(keys[:, 0] == fid) & (keys[:, 1] == ddid)]
        # every row of the chunk: views, not copies (issue #469)
        rows = slice(None) if len(idx) == len(sel) else idx
        spw = info["spw_of_ddid"][int(ddid)]
        freqs = info["chan_freq"][spw]
        use, strict_flag = [], False
        for i, t in enumerate(tables):
            tf = maps[i][int(fid)]
            rows_t = t.column("SPECTRAL_WINDOW_ID") == spw
            if tf is not cal_apply.POOLED:
                rows_t &= t.column("FIELD_ID") == tf
            if rows_t.any():
                use.append(i)
            else:
                uncovered.add((i, int(fid), spw))
                strict_flag |= ctx.applymode == "calflagstrict"
        group = {k: v[rows] for k, v in c.items()}
        if len(use) < len(tables):
            # `VisEquation::VBOKforCalApply` fails when any term has
            # no calibration for the buffer: `Calibrater::correct2`
            # then neither initialises CORRECTED_DATA nor resets the
            # weights there; `calflagstrict` flags every cell.
            if strict_flag:
                new_flag[idx] = True
            if keep is not None:
                keep.append(idx)
            continue
        if tables:
            got, gflag = cal_apply.apply(
                data[rows],
                flag[rows],
                group["TIME"],
                group["ANTENNA1"],
                group["ANTENNA2"],
                freqs,
                tables,
                spw=spw,
                interp=interp,
                threads=ctx.threads,
                nant=info["nant"],
                table_fields=[maps[i][int(fid)] for i in use],
            )
        else:
            got, gflag = data[rows], flag[rows]
        if ctx.parang:
            angles = cal_pol.table_angles(
                ctx.angle_tables[int(fid)],
                group["TIME"],
                group["ANTENNA1"],
                group["ANTENNA2"],
            )
            got = cal_pol.rotate(got, *angles, inverse=True)
            gflag = cal_pol.spread_flags(gflag, ctx.parang_flags)
        out[rows] = got
        new_flag[rows] = gflag
        if ctx.write_weights:
            sigma, sigsp = weights["sigma"], weights["sigsp"]
            if spectrum and sigsp is not None:
                _, ws = _reset_weights(sigma[rows], sigsp[rows], nchan, True)
            else:
                # SIGMA per row: every channel holds the same value, so the
                # spectrum stays (rows, 1, 4) while every scale does too
                # (issue #469)
                ws, _ = _reset_weights(sigma[rows], None, nchan, False)
                ws = ws[:, None, :]
            for i in use:
                if not ctx.weighted[i]:
                    continue
                s = _weight_scale(
                    tables[i].kind,
                    tables[i],
                    interp[i],
                    spw,
                    maps[i][int(fid)],
                    group,
                    freqs,
                    info["nant"],
                )
                if not spectrum:
                    s = s[:, :1, :]
                ws = (ws * s).astype(np.float32)
            if spectrum:
                weights["wspec"][rows] = ws  # broadcast over the channels
                weights["weight"][rows] = (
                    ws[:, 0, :] if ws.shape[1] == 1 else _median_over_channels(ws)
                )
            else:
                weights["weight"][rows] = ws[:, 0, :]
            weights["done"][rows] = True
    return uncovered


def _data_values(read, start, nrow):
    """DATA of rows `start` to `start + nrow - 1` as the output column's
    cells (`core_writeback`'s `init="data"`)."""
    return read("DATA", start, nrow).astype(np.complex64, copy=False)


def applycal(
    ms,
    gaintable,
    interp=None,
    gainfield=None,
    calwt=(False,),
    field=None,
    applymode="calflag",
    column="CORRECTED_DATA",
    chunk_rows=None,
    session=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="apply",
    threads=0,
    scan=None,
    parang=False,
    frame="casa",
    receptor_angle=None,
    parang_flags="spread",
    executor=None,
    tap=None,
    pass_rows=None,
):
    """Apply CASA calibration tables (paths or `CalTable`s) to `ms` as CASA
    `applycal` (module docstring). `session` lets a caller pass an open
    `WriteBack`. `scan` (a list of SCAN_NUMBERs, CASA's `scan`; task C2e)
    restricts the rows corrected. `parang` (task C6w) corrects by the
    parallactic angle P after the tables, as CASA's `parang=True` and
    `rang.cal_pol.apply`, in `frame` (`rang.cal_pol.row_angles`, with
    `receptor_angle` replacing FEED's); the angles of each field are
    computed once over all of the field's rows, so they do not depend on
    the chunking. `parang_flags` is P's flag rule
    (`rang.cal_pol.spread_flags`): `spread`, CASA's, flags all four
    correlations of a cell with any one flagged after the tables; `none`
    keeps the tables' flags (rang before task df-flag-rule). `executor` (a
    `rang.core_tasks.Executor`; default inline): with tables given as paths,
    the row chunks are `apply-casa` tasks run by it and written here in
    plan order (research/chunk-task-api-1b.md 1.1). `tap` and `pass_rows`
    as `applycal_groups`'s. Returns a summary."""
    group = {
        "gaintable": gaintable,
        "interp": interp,
        "gainfield": gainfield,
        "calwt": calwt,
        "field": field,
    }
    return applycal_groups(
        ms,
        [group],
        applymode=applymode,
        column=column,
        chunk_rows=chunk_rows,
        session=session,
        flag_backup=flag_backup,
        stage=stage,
        threads=threads,
        scan=scan,
        parang=parang,
        frame=frame,
        receptor_angle=receptor_angle,
        parang_flags=parang_flags,
        executor=executor,
        tap=tap,
        pass_rows=pass_rows,
    )[0]


def disjoint(ms, fields):
    """Whether the field selections `fields` (one per target group, as
    `applycal`'s `field`) share no field, so `applycal_groups` may apply
    them in one pass."""
    from pathlib import Path

    info = ms_info(Path(ms))
    seen = set()
    for f in fields:
        ids = set(_field_ids(f, info))
        if ids & seen:
            return False
        seen |= ids
    return True


def applycal_groups(
    ms,
    groups,
    applymode="calflag",
    column="CORRECTED_DATA",
    chunk_rows=None,
    session=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="apply",
    threads=0,
    scan=None,
    parang=False,
    frame="casa",
    receptor_angle=None,
    parang_flags="spread",
    executor=None,
    tap=None,
    pass_rows=None,
):
    """`applycal` of several target groups in one pass over the MS (issue
    #441): `groups` is a list of dicts with `gaintable` and, optionally,
    `interp`, `gainfield`, `calwt` and `field` (as `applycal`'s), on
    disjoint fields; the other arguments are shared. Each chunk's DATA and
    FLAG are read and its output column and FLAG written once for all
    groups. The bytes written and the summaries returned (one per group, in
    order) are those of one `applycal` call per group in order, the column
    being added (`column_added`) by the first. `tap` (issue #521):
    `tap(start, out, flag)` is called, on this thread and before the chunk
    is written, with each chunk's output column and FLAG as they are about
    to be written (`flag` None for a chunk of a fresh column without a
    selected row); it must not change them and writes nothing. `pass_rows`
    (issue #521): the rows of each chunk of the pass when not `chunk_rows`,
    which stays the session's (its flag backup is saved in those)."""
    from pathlib import Path

    from . import cal_pol

    ms = Path(ms)
    if applymode not in MODES:
        raise ApplyError(f"applymode {applymode!r}: rang applies {list(MODES)}")
    if parang_flags not in cal_pol.P_FLAG_RULES:
        raise ApplyError(
            f"parang_flags {parang_flags!r}: use one of {list(cal_pol.P_FLAG_RULES)}"
        )
    if not groups:
        raise ApplyError("no target group given")
    loaded = []
    for g in groups:
        tables = [_load(t) for t in g["gaintable"]]
        if not tables and not parang:
            raise ApplyError("no gaintable given")
        n = len(tables)
        interp = [
            m or "linear" for m in _broadcast(g.get("interp"), n, "linear", "interp")
        ]
        gainfield = _broadcast(g.get("gainfield"), n, "", "gainfield")
        calwt = [
            bool(c) for c in _broadcast(g.get("calwt", (False,)), n, False, "calwt")
        ]
        for m in interp:
            cal_apply.parse_interp(m)
        loaded.append((g, tables, interp, gainfield, calwt))
    lay = core_writeback.layout(ms)
    if tuple(int(c) for c in lay["corr_type"]) != LINEAR:
        raise ApplyError(
            f"{ms}: correlations {list(lay['corr_type'])}; apply needs XX, XY, YX, YY (W4)"
        )
    info = ms_info(ms)
    has = lay["columns"]
    spectrum = "WEIGHT_SPECTRUM" in has
    nchan = lay["cell"][0]
    scans = None if scan is None else [int(s) for s in np.atleast_1d(scan)]
    prepared, seen = [], set()
    for g, tables, interp, gainfield, calwt in loaded:
        gaintable = g["gaintable"]
        fields = _field_ids(g.get("field"), info)
        if seen & set(fields):
            raise ApplyError(
                "applycal_groups: the target groups share fields "
                f"{[info['fields'][f] for f in sorted(seen & set(fields))]}; "
                "apply them one by one"
            )
        seen |= set(fields)
        maps = [field_map(t, gf, info) for t, gf in zip(tables, gainfield)]
        weighted = [c and t.kind in WEIGHT_KINDS for t, c in zip(tables, calwt)]
        summary = {
            "ms": str(ms),
            "tables": [
                {
                    "kind": t.kind,
                    "interp": m,
                    "gainfield": gf,
                    "calwt": c,
                    "calwt_effective": w,
                    "field_map": {
                        info["fields"][f]: (
                            v if v is not cal_apply.POOLED else "pooled"
                        )
                        for f, v in mp.items()
                        if f in fields
                    },
                }
                for t, m, gf, c, w, mp in zip(
                    tables, interp, gainfield, calwt, weighted, maps
                )
            ],
            "fields": [info["fields"][f] for f in fields],
            "scans": scans,
            "applymode": applymode,
            "column": column,
            "weights_written": any(weighted),
            "parang": bool(parang),
            "parang_flags": parang_flags if parang else None,
            "rows": 0,
            "cells_flagged_before": 0,
            "cells_flagged_after": 0,
            "uncovered": [],
        }
        prepared.append((gaintable, tables, interp, maps, fields, weighted, summary))
    own = session is None
    w = session or core_writeback.WriteBack(
        ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
    )
    if own:
        w.begin()
    summaries = [p[-1] for p in prepared]
    try:
        # Issue #85: a new output column is not first filled with DATA and
        # then overwritten; each chunk writes DATA's values where it does
        # not correct (`ApplyContext.fresh`), the bytes the copy gave.
        added = column not in w.colnames()
        fresh = w.ensure_column(column, init="deferred")
        for i, summary in enumerate(summaries):
            # as one call per group: the first adds the column
            summary["column_added"] = bool(added) and i == 0
        angle_tables = {}
        if parang:
            angle_tables = _field_angles(
                w, chunk_rows, sorted(seen), frame, receptor_angle
            )
            for summary in summaries:
                summary["frame"] = frame
                if receptor_angle is not None:
                    summary["receptor_angle"] = float(receptor_angle)
        ctxs = [
            ApplyContext(
                tables=tables,
                interp=interp,
                maps=maps,
                fields=fields,
                scan=scans,
                applymode=applymode,
                column=column,
                weighted=weighted,
                spectrum=spectrum,
                sigma_spectrum="SIGMA_SPECTRUM" in has,
                nchan=nchan,
                info=info,
                threads=threads,
                parang=bool(parang),
                angle_tables={
                    f: a for f, a in angle_tables.items() if f in set(fields)
                },
                parang_flags=parang_flags,
                fresh=bool(fresh),
            )
            for _, tables, interp, maps, fields, weighted, _ in prepared
        ]
        chunks = list(w.chunks(pass_rows or chunk_rows))
        executor = executor or core_tasks.INLINE
        paths = (
            [[str(t) for t in p[0]] for p in prepared]
            if all(_all_paths(p[0]) for p in prepared)
            else None
        )
        if executor.inline or paths is None:
            # In this process (tables given as CalTables have no path a
            # worker could read; research/chunk-task-api-1b.md 1.1).
            partials = _inline_partials(w, chunks, ctxs, executor.overlap)
        else:
            specs = core_tasks.plan_apply_casa(ms, chunks, ctxs, paths)
            partials = executor.map(specs, w)
        uncovered = [set() for _ in summaries]
        for part in partials:
            if part is None:
                continue
            start = part["start"]
            for k, g in enumerate(part["groups"]):
                if g is None:
                    continue
                uncovered[k].update(tuple(u) for u in g["uncovered"])
                summaries[k]["rows"] += g["rows"]
                summaries[k]["cells_flagged_before"] += g["before"]
                summaries[k]["cells_flagged_after"] += g["after"]
            if tap is not None:
                tap(start, part["out"], part["flag"])
            w.write(column, start, part["out"])
            if part["flag"] is None:  # a fresh column's unselected chunk
                continue
            w.write_flags(start, part["flag"])
            if part["weight"] is not None:
                w.write("WEIGHT", start, part["weight"])
                if spectrum:
                    w.write("WEIGHT_SPECTRUM", start, part["wspec"])
        if fresh:
            w.initialised(column)
        for summary, unc in zip(summaries, uncovered):
            summary["uncovered"] = [
                {"table": i, "field": info["fields"][f], "spw": s}
                for i, f, s in sorted(unc)
            ]
    except BaseException as exc:
        if own:
            w.close(error=exc)
        raise
    if own:
        w.close()
    return summaries


# -- the complex term ------------------------------------------------------------


def apply_complex(
    ms,
    store,
    term,
    solints,
    fields=None,
    column="CORRECTED_DATA",
    chunk_rows=None,
    session=None,
    flag_backup=core_writeback.DEFAULT_BACKUP,
    stage="apply",
    threads=0,
    input_column="DATA",
    executor=None,
):
    """Apply the `complex` gains of `term` in a QuartiCal gain store to the
    rows of the fields and scans they were solved on, on their own bins
    (`solints`: the term's `(solint, freqint)` as W2's calibrate used them),
    reading `input_column` (DATA; `column` itself to chain a second term)
    and writing `column`, FLAG OR'd. `fields`: MS field ids to apply to
    (default: every solved field); a field without its own partition is
    refused (transfer is not implemented: CASA G tables, C2a). Row chunks
    are chunk tasks run by `executor` (default: inline;
    research/chunk-task-api.md), written here in row order. Returns a
    summary."""
    from pathlib import Path

    from .core_pipeline import solution_grid

    ms = Path(ms)
    parts = quartical_store.read_term(store, term)
    by_key = {}
    for p in parts:
        if p.type != "complex":
            raise ApplyError(f"{store}: partition {p.name} is {p.type}, not complex")
        key = (
            int(p.attrs["FIELD_ID"]),
            int(p.attrs["SCAN_NUMBER"]),
            int(p.attrs["DATA_DESC_ID"]),
        )
        by_key[key] = p
    solved = sorted({k[0] for k in by_key})
    info = ms_info(ms)
    fields = solved if fields is None else _field_ids(fields, info)
    missing = [info["fields"][f] for f in fields if f not in solved]
    if missing:
        raise ApplyError(
            f"term {term!r} was not solved on {missing}; a complex term is applied "
            "only where it was solved (research/c4b-apply-ms.md, owner decision 2): "
            "solve G and F terms to transfer gains"
        )
    lay = core_writeback.layout(ms)
    nchan = lay["cell"][0]
    solint, freqint = solints
    own = session is None
    w = session or core_writeback.WriteBack(
        ms, flag_backup=flag_backup, stage=stage, chunk_rows=chunk_rows
    )
    if own:
        w.begin()
    summary = {
        "term": term,
        "store": str(store),
        "fields": [info["fields"][f] for f in fields],
        "partitions": [],
    }
    try:
        added = w.ensure_column(column, init="data")
        summary["column_added"] = bool(added)
        # The bins of each partition need all its rows' times, so the row
        # columns are read whole (small); data columns go chunk by chunk.
        nrows = lay["nrows"]
        meta = {
            k: np.concatenate([w.read(k, s, m) for s, m in w.chunks(chunk_rows)])
            for k in ("FIELD_ID", "SCAN_NUMBER", "DATA_DESC_ID", "TIME")
        }
        row_bin = np.full(nrows, -1, np.int64)
        row_part = np.full(nrows, -1, np.int64)
        grids = []
        for key, p in by_key.items():
            fid, scan, ddid = key
            if fid not in fields:
                continue
            rows = np.flatnonzero(
                (meta["FIELD_ID"] == fid)
                & (meta["SCAN_NUMBER"] == scan)
                & (meta["DATA_DESC_ID"] == ddid)
            )
            if not len(rows):
                continue
            order = rows[np.argsort(meta["TIME"][rows], kind="stable")]
            spw = info["spw_of_ddid"][ddid]
            tb, fb, gt, gf = solution_grid(
                meta["TIME"][order], nchan, info["chan_freq"][spw], solint, freqint
            )
            stored_t, stored_f = (
                np.asarray(p["gain_time"], float),
                np.asarray(p["gain_freq"], float),
            )
            if (
                len(gt) != len(stored_t)
                or len(gf) != len(stored_f)
                or not (np.array_equal(gt, stored_t) and np.array_equal(gf, stored_f))
            ):
                raise ApplyError(
                    f"{term} partition {p.name}: its bins ({len(stored_t)} x {len(stored_f)}) "
                    f"are not those of solint {solint}, freqint {freqint} on these rows"
                )
            row_bin[order] = tb
            row_part[order] = len(grids)
            gains = p.gains_2x2()[:, :, :, 0]
            valid = (np.asarray(p["gain_flags"])[:, :, :, 0] == 0) & np.isfinite(
                gains
            ).all(axis=(-1, -2))
            grids.append((gains, valid, fb))
            summary["partitions"].append(
                {
                    "partition": p.name,
                    "field": info["fields"][fid],
                    "scan": scan,
                    "rows": len(rows),
                    "valid_fraction": float(valid.mean()),
                }
            )
        flagged_before = flagged_after = 0
        specs = core_tasks.plan_apply(
            ms, w.chunks(chunk_rows), row_part, row_bin, grids, input_column,
            column, threads,
        )  # fmt: skip
        executor = executor or core_tasks.INLINE
        for part in executor.map(specs, w):
            w.write(column, part["start"], part["out"])
            w.write_flags(part["start"], part["flag"])
            flagged_before += part["before"]
            flagged_after += part["after"]
            del part
        summary["cells_flagged_before"] = flagged_before
        summary["cells_flagged_after"] = flagged_after
    except BaseException as exc:
        if own:
            w.close(error=exc)
        raise
    if own:
        w.close()
    return summary


__all__ = [
    "MODES",
    "ApplyError",
    "apply_complex",
    "applycal",
    "applycal_groups",
    "disjoint",
    "field_map",
    "ms_info",
    "separation",
]
