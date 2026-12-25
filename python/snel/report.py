# SPDX-License-Identifier: MIT
"""`snel report RUN`: a first look at a run, as `report.json` and a
static `report.html` (issue #342).

It only reads the run directory (`state.json`, the stage summaries, the
receipts, the CASA tables and gain stores, the FITS images) and, unless
`--no-ms`, the MS's FLAG column in row chunks. It writes the two files into
`<run>/report/` or `--out`. The page is static: tables and inline SVG, no
script, no server and no plotting package.

What it holds:

- **stages:** status, attempts, seconds, and the wall time and peak memory
  of the command (receipt) that last ran each stage;
- **flags:** each flag-writing stage's before and after fractions and its
  per-field and per-scan groups (from the summaries); from the MS, the
  cross-correlation flag fraction per field, antenna, channel and baseline
  length;
- **calibration:** per CASA table the flagged fraction and, per antenna,
  the median amplitude and phase (delays in ns for K tables), the median
  amplitude per solution time, and a bandpass's median amplitude per
  channel; per gain-store term the same from its diagonal;
- **images:** per image the rms (1.4826 x MAD of the residual, or of the
  image when there is none), peak, dynamic range, deepest negative, beam,
  and the model's total flux;
- **selfcal:** each round's term and its solve record's numbers.
"""

import argparse
import html
import json
import math
import sys
from pathlib import Path

import numpy as np

from . import legacy

SCHEMA = "snel.report"
VERSION = 1
CHUNK_ROWS = 50_000
# Baseline-length bin edges in metres (MeerKAT's shortest is 29 m, longest 7.7 km).
BASELINE_EDGES_M = (0.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 4000.0, 8000.0, math.inf)
MAX_SERIES = 512  # points per plotted series; longer series are block-medianed
MAD_TO_SIGMA = 1.4826
IMAGE_KINDS = ("image", "residual", "model", "psf", "dirty")


def _fraction(flagged, total):
    return None if not total else float(flagged) / float(total)


def _json_safe(value):
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def resolve_run(path):
    """The run directory of `path`: itself when it holds `state.json`, else
    `<path>.snel-run` (an MS given)."""
    path = Path(path)
    if (path / "state.json").is_file():
        return path
    beside = legacy.run_dir(path)
    if (beside / "state.json").is_file():
        return beside
    raise FileNotFoundError(f"{path}: no state.json here or in {beside}")


# What the report reads of each file: a dict lists the keys it needs ("*": every
# key), a one-item list the items, a type the value (null: not measured), and
# `(None, shape)` a part that can be null (a round without a solve).
_GROUP = {"flagged_before": float, "flagged_after": float}
_FLAG_SUMMARY = {**_GROUP, "groups": [_GROUP]}
_SELFCAL_SUMMARY = {
    **_FLAG_SUMMARY,
    "fields": [{"rounds": [{"term": {}, "solve": (None, {})}]}],
}
_INDEX = {"stages": {"*": {"receipt": str}}}
_RECEIPT = {"timings": {"wall_seconds": float, "peak_rss_mb": float}}
_STAGE = {"status": str, "attempts": float, "seconds": float}
_STAGE.update(started=str, finished=str, summary=_FLAG_SUMMARY)
_STATE = {"ms": str, "stages": {"*": _STAGE}}


def _checked(value, shape, name, problems):
    """`value` as `shape` describes it: a part of another type is replaced by
    an empty one and named in `problems`."""
    if isinstance(shape, tuple):
        if value is None:
            return None
        shape = shape[1]
    if isinstance(shape, type):
        kinds = (int, float) if shape is float else shape
        if value is None or (isinstance(value, kinds) and value is not True
                             and value is not False):  # fmt: skip
            return value
        problems.append(f"{name} is not a {'string' if shape is str else 'number'}")
        return None
    if not isinstance(value, type(shape)):
        kind = "object" if isinstance(shape, dict) else "array"
        problems.append(f"{name or 'the file'} is not a JSON {kind}")
        return type(shape)()
    if isinstance(shape, list):
        return [
            _checked(item, shape[0], f"{name}[{i}]", problems)
            for i, item in enumerate(value)
        ]
    out = dict(value)
    for key in value if "*" in shape else shape.keys() & value.keys():
        part = shape.get(key, shape.get("*"))
        out[key] = _checked(
            value[key], part, f"{name}.{key}" if name else key, problems
        )
    return out


def _note(unreadable, path, problems):
    """Add what is wrong with the file `path` to the list `unreadable`."""
    for text in problems:
        entry = {"path": str(path), "error": text}
        if entry not in unreadable:
            unreadable.append(entry)


def _read_json(path, unreadable, shape, optional=True):
    """The object in `path`, of the `shape` that the report needs (`_checked`);
    {} when there is no such file. One that is there and cannot be read, or
    is missing and not `optional`, is {} too. What is wrong goes on the list
    `unreadable` (#671)."""
    path = Path(path)
    problems = []
    try:
        record = legacy.modern(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        if not (optional and isinstance(exc, FileNotFoundError)):
            problems.append(str(exc))
        record = {}
    else:
        record = _checked(record, shape, "", problems)
    _note(unreadable, path, problems)
    return record


class StateError(ValueError):
    """The run's state.json cannot be read, so there is no run to report."""


def read_state(run, unreadable):
    """`run`'s state.json as a dict (#647: a damaged one is an error, not a
    run without stages; a damaged stage goes on the list `unreadable`)."""
    path = run / "state.json"
    try:
        state = legacy.modern(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise StateError(f"{path} cannot be read: {exc}") from exc
    if not isinstance(state, dict) or not isinstance(state.get("stages", {}), dict):
        raise StateError(f"{path} is not a run's state")
    problems = []
    state = _checked(state, _STATE, "", problems)
    _note(unreadable, path, problems)
    return state


# -- stages and receipts -------------------------------------------------------


def stages(run, state, unreadable):
    path = run / "receipts" / "index.json"
    index = _read_json(path, unreadable, _INDEX).get("stages", {})
    out = []
    for name, entry in state.get("stages", {}).items():
        row = {
            "stage": name,
            "status": entry.get("status"),
            "attempts": entry.get("attempts"),
            "seconds": entry.get("seconds"),
            "started": entry.get("started"),
            "finished": entry.get("finished"),
        }
        file = index.get(name, {}).get("receipt")
        if file:
            receipt = _read_json(path.parent / file, unreadable, _RECEIPT, False)
            timings = receipt.get("timings", {})
            row.update(
                receipt=file,
                command_wall_seconds=timings.get("wall_seconds"),
                command_peak_rss_mb=timings.get("peak_rss_mb"),
            )
        elif name in index:
            _note(unreadable, path, [f"stages.{name} names no receipt"])
        out.append(row)
    return out


# -- flags ---------------------------------------------------------------------


def flag_summaries(run, state, unreadable):
    """Per flag-writing stage: before and after fractions and its groups."""
    out = []
    for name, entry in state.get("stages", {}).items():
        shape = _FLAG_SUMMARY if name != "selfcal" else _SELFCAL_SUMMARY
        summary = _read_json(run / name / "summary.json", unreadable, shape)
        summary = summary or entry.get("summary", {})
        if "flagged_after" not in summary and "flagged_before" not in summary:
            continue
        row = {
            "stage": name,
            "flagged_before": summary.get("flagged_before"),
            "flagged_after": summary.get("flagged_after"),
            "groups": [
                {
                    k: g.get(k)
                    for k in (
                        "field",
                        "field_id",
                        "scan",
                        "rows",
                        "flagged_before",
                        "flagged_after",
                    )
                }
                for g in summary.get("groups", [])
            ],
        }
        if summary.get("known_rfi"):
            row["known_rfi"] = summary["known_rfi"]
        out.append(row)
    return out


def flag_breakdown(ms, chunk_rows=CHUNK_ROWS):
    """The cross-correlation flag fraction of `ms` (FLAG or FLAG_ROW) per
    field, antenna, channel and baseline length, read in row chunks."""
    from . import core_ms

    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
    with core_ms.open_table(ms / "FIELD") as t:
        fields = [str(n) for n in t.getcol("NAME")]
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = (
            np.asarray(t.getcol("CHAN_FREQ", 0, 1)[0], float)
            if t.nrows
            else np.zeros(0, float)
        )
    nant, nfield = len(names), len(fields)
    edges = np.asarray(BASELINE_EDGES_M)
    nbin = len(edges) - 1
    ant_flag = np.zeros(nant)
    ant_all = np.zeros(nant)
    field_flag = np.zeros(nfield)
    field_all = np.zeros(nfield)
    bin_flag = np.zeros(nbin)
    bin_all = np.zeros(nbin)
    chan_flag = chan_all = None
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
        for start in range(0, nrows, chunk_rows):
            n = min(chunk_rows, nrows - start)
            a1 = np.asarray(t.getcol("ANTENNA1", start, n), np.int64)
            a2 = np.asarray(t.getcol("ANTENNA2", start, n), np.int64)
            cross = a1 != a2
            if not cross.any():
                continue
            flag = np.asarray(t.getcol("FLAG", start, n), bool)
            flag_row = np.asarray(t.getcol("FLAG_ROW", start, n), bool)
            fid = np.asarray(t.getcol("FIELD_ID", start, n), np.int64)
            uvw = np.asarray(t.getcol("UVW", start, n), float)
            _, nch_chunk, ncorr_chunk = flag.shape
            cells = nch_chunk * ncorr_chunk
            raw_per_row = flag.sum(axis=(1, 2), dtype=np.int64)
            fr_cross = flag_row[cross]
            per_row = np.where(fr_cross, float(cells), raw_per_row[cross].astype(float))
            if chan_flag is None:
                chan_flag = np.zeros(nch_chunk)
                chan_all = np.zeros(nch_chunk)
            unflagged_rows = cross & ~flag_row
            n_cross = int(cross.sum())
            n_full_row = int((cross & flag_row).sum())
            if unflagged_rows.all():
                chan_part = flag.sum(axis=(0, 2), dtype=np.int64)
            elif unflagged_rows.any():
                chan_part = flag[unflagged_rows].sum(axis=(0, 2), dtype=np.int64)
            else:
                chan_part = 0
            chan_flag += n_full_row * ncorr_chunk + chan_part
            chan_all += n_cross * ncorr_chunk
            a1, a2, fid, uvw = a1[cross], a2[cross], fid[cross], uvw[cross]
            for a in (a1, a2):
                ant_flag += np.bincount(a, per_row, nant)
                ant_all += np.bincount(a, minlength=nant) * cells
            field_flag += np.bincount(fid, per_row, nfield)
            field_all += np.bincount(fid, minlength=nfield) * cells
            length = np.hypot(np.hypot(uvw[:, 0], uvw[:, 1]), uvw[:, 2])
            b = np.clip(np.searchsorted(edges, length, side="right") - 1, 0, nbin - 1)
            bin_flag += np.bincount(b, per_row, nbin)
            bin_all += np.bincount(b, minlength=nbin) * cells
    total_flag, total_all = float(field_flag.sum()), float(field_all.sum())
    nchan = 0 if chan_all is None else len(chan_all)
    chan_freq = (
        freq[:nchan]
        if freq.size >= nchan and freq.size
        else np.arange(nchan, dtype=float)
    )
    return {
        "ms": str(ms),
        "cells": int(total_all),
        "flagged": _fraction(total_flag, total_all),
        "fields": [
            {
                "field": fields[f],
                "field_id": f,
                "flagged": _fraction(field_flag[f], field_all[f]),
            }
            for f in range(nfield)
            if field_all[f]
        ],
        "antennas": [
            {"antenna": names[a], "flagged": _fraction(ant_flag[a], ant_all[a])}
            for a in range(nant)
            if ant_all[a]
        ],
        "baseline_length_m": [
            {
                "from": float(edges[i]),
                "to": float(edges[i + 1]),
                "flagged": _fraction(bin_flag[i], bin_all[i]),
            }
            for i in range(nbin)
            if bin_all[i]
        ],
        "channels": {
            "freq_mhz": (chan_freq / 1e6).tolist(),
            "flagged": []
            if chan_all is None
            else (chan_flag / np.maximum(chan_all, 1)).tolist(),
        },
    }


# -- calibration ---------------------------------------------------------------


def _median(values):
    values = np.asarray(values, float)
    values = values[np.isfinite(values)]
    return float(np.median(values)) if values.size else None


def _block_median(values, limit=MAX_SERIES):
    values = np.asarray(values, float)
    if values.size <= limit:
        return values
    k = -(-values.size // limit)
    pad = np.full(k * (-(-values.size // k)) - values.size, np.nan)
    with np.errstate(all="ignore"):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmedian(np.concatenate([values, pad]).reshape(-1, k), axis=1)


def _antenna_stats(params, flags, ant, names, float_param, kind):
    """Per antenna: flagged fraction and medians of the unflagged cells."""
    out = []
    for a in sorted({int(x) for x in ant}):
        sel = ant == a
        p, f = params[sel], flags[sel]
        good = ~f
        row = {
            "antenna": names[a] if 0 <= a < len(names) else str(a),
            "flagged": float(f.mean()) if f.size else None,
        }
        if float_param:
            # K tables: delays in ns, one per polarisation.
            row["value"] = [
                _median(p[..., k][good[..., k]]) for k in range(p.shape[-1])
            ]
            row["unit"] = "ns" if kind.startswith("K") else ""
        else:
            row["amplitude"] = _median(np.abs(p[good]))
            row["phase_deg"] = _median(np.degrees(np.angle(p[good])))
        out.append(row)
    return out


def caltable_stats(path):
    """A CASA calibration table's flags and per-antenna values, plus the
    median amplitude per solution time and (B) per channel per antenna."""
    from .formats import caltable

    table = caltable.read(path)
    params = table.params
    flags = table.flags
    ant = table.column("ANTENNA1").astype(int)
    time = table.column("TIME").astype(float)
    names = [str(n) for n in table.subtables.get("ANTENNA", {}).get("NAME", [])]
    out = {
        "path": str(path),
        "kind": table.kind,
        "rows": table.nrows,
        "flagged": float(flags.mean()) if flags.size else None,
        "antennas": _antenna_stats(
            params, flags, ant, names, table.float_param, table.kind
        ),
    }
    if table.float_param:
        return out
    amp = np.where(flags, np.nan, np.abs(params))
    times = np.unique(time)
    series = {}
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        if len(times) > 1:
            for a in sorted(set(ant.tolist())):
                sel = ant == a
                t_a = time[sel]
                med = [np.nanmedian(amp[sel][t_a == t]) for t in times]
                series[names[a] if 0 <= a < len(names) else str(a)] = _block_median(
                    med
                ).tolist()
            out["amplitude_vs_time"] = {
                "time_s": _block_median(times - times[0]).tolist(),
                "antennas": series,
            }
        if params.shape[1] > 1:
            spectra = {}
            for a in sorted(set(ant.tolist())):
                med = np.nanmedian(amp[ant == a], axis=(0, 2))
                spectra[names[a] if 0 <= a < len(names) else str(a)] = _block_median(
                    med
                ).tolist()
            freq = table.solution_frequencies(
                int(table.column("SPECTRAL_WINDOW_ID")[0])
            )
            out["amplitude_vs_channel"] = {
                "freq_mhz": _block_median(freq / 1e6).tolist(),
                "antennas": spectra,
            }
    return out


def gain_store_stats(path):
    """A QuartiCal-style gain store's terms: per partition the flagged
    fraction, and per antenna the median diagonal amplitude and phase."""
    from .formats import quartical_store

    out = {"path": str(path), "terms": []}
    for term, parts in quartical_store.read(path).items():
        flagged = cells = 0
        per_ant = {}
        for part in parts:
            g = part.gains_2x2()
            f = np.asarray(part["gain_flags"], bool)
            flagged += int(f.sum())
            cells += f.size
            diag = np.stack([g[..., 0, 0], g[..., 1, 1]], -1)  # (t, f, ant, dir, 2)
            good = ~f[..., None].repeat(2, -1)
            for a in range(diag.shape[2]):
                d, ok = diag[:, :, a], good[:, :, a]
                per_ant.setdefault(a, []).append(d[ok])
        out["terms"].append(
            {
                "term": term,
                "partitions": len(parts),
                "flagged": _fraction(flagged, cells),
                "antennas": [
                    {
                        "antenna": str(a),
                        "amplitude": _median(np.abs(np.concatenate(v))),
                        "phase_deg": _median(np.degrees(np.angle(np.concatenate(v)))),
                    }
                    for a, v in sorted(per_ant.items())
                ],
            }
        )
    return out


def calibration(run):
    """Every CASA table and gain store under `<run>/calibrate` and
    `<run>/selfcal`; one that cannot be read has an `error` (#647)."""
    from .formats import caltable

    tables, stores = [], []
    for top in ("calibrate", "selfcal"):
        base = run / top
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_dir():
                continue
            if path.suffix == ".qc":
                try:
                    stores.append(gain_store_stats(path))
                except (OSError, ValueError, KeyError) as exc:
                    stores.append({"path": str(path), "error": str(exc)})
            elif (path / "table.dat").is_file():
                try:
                    keywords = caltable.table_keywords(path)
                except Exception as exc:  # noqa: BLE001 - whatever a damaged table raises
                    error = f"cannot be read: {type(exc).__name__}: {exc}"
                    tables.append({"path": str(path), "error": error})
                    continue
                if "VisCal" not in keywords:
                    continue
                try:
                    tables.append(caltable_stats(path))
                except (OSError, ValueError, KeyError) as exc:
                    tables.append({"path": str(path), "error": str(exc)})
    return {"tables": tables, "gain_stores": stores}


# -- images --------------------------------------------------------------------


def _inplace_mad_sigma(values):
    flat = np.asarray(values, dtype=np.float64).ravel()
    if not flat.size:
        return None
    with np.errstate(over="ignore", invalid="ignore"):
        all_finite = math.isfinite(float(np.sum(flat)))
    buf = flat.copy() if all_finite else flat[np.isfinite(flat)]
    n = buf.size
    if not n:
        return None
    k = n // 2
    buf.partition(k)
    hi = float(buf[k])
    if n & 1:
        med = hi
    else:
        lo = float(buf[:k].max())
        s = lo + hi
        med = 0.5 * s if math.isfinite(s) else (0.5 * lo + 0.5 * hi)
    np.subtract(buf, med, out=buf)
    np.abs(buf, out=buf)
    buf.partition(k)
    hi2 = float(buf[k])
    if n & 1:
        mad = hi2
    else:
        lo2 = float(buf[:k].max())
        s2 = lo2 + hi2
        mad = 0.5 * s2 if math.isfinite(s2) else (0.5 * lo2 + 0.5 * hi2)
    return float(MAD_TO_SIGMA * mad)


def _plane(path):
    from astropy.io import fits

    with fits.open(str(path), memmap=False) as hdus:
        raw = hdus[0].data
        header = hdus[0].header
        if raw is not None and getattr(raw, "ndim", 0) > 2:
            raw = raw[(0,) * (raw.ndim - 2)]
        data = np.asarray(raw, float)
    while data.ndim > 2:
        data = data[0]
    return data, header


def image_stats(image, residual=None, model=None):
    """rms (1.4826 x MAD of `residual`, else of `image`), peak, dynamic
    range, deepest negative, beam (arcsec, deg) and the model's sum."""
    data, header = _plane(image)
    ref_plane = _plane(residual)[0] if residual is not None else data
    rms = _inplace_mad_sigma(ref_plane)
    finite = data[np.isfinite(data)]
    peak = float(finite.max()) if finite.size else None
    out = {
        "image": str(image),
        "rms_from": "residual" if residual is not None else "image",
        "rms_jy": rms,
        "peak_jy": peak,
        "dynamic_range": None if not rms or peak is None else peak / rms,
        "deepest_negative_jy": float(finite.min()) if finite.size else None,
        "beam": None,
        "model_flux_jy": None,
    }
    if "BMAJ" in header:
        out["beam"] = {
            "major_arcsec": float(header["BMAJ"]) * 3600.0,
            "minor_arcsec": float(header["BMIN"]) * 3600.0,
            "pa_deg": float(header.get("BPA", 0.0)),
        }
    if model is not None:
        m = _plane(model)[0]
        out["model_flux_jy"] = float(np.nansum(m))
    return out


def images(run):
    """Every `<prefix>-image.fits` under the run directory, with the
    residual and model of the same prefix."""
    out = []
    for path in sorted(run.rglob("*-image.fits")):
        prefix = str(path)[: -len("-image.fits")]
        residual = Path(prefix + "-residual.fits")
        model = Path(prefix + "-model.fits")
        try:
            row = image_stats(
                path,
                residual if residual.is_file() else None,
                model if model.is_file() else None,
            )
        except (OSError, ValueError) as exc:
            row = {"image": str(path), "error": str(exc)}
        row["name"] = str(path.relative_to(run))
        out.append(row)
    return out


# -- selfcal -------------------------------------------------------------------


def _scalars(record):
    if not isinstance(record, dict):
        return {}
    return {
        k: v
        for k, v in record.items()
        if isinstance(v, (int, float, str, bool)) or v is None
    }


def selfcal(run, unreadable):
    summary = _read_json(run / "selfcal" / "summary.json", unreadable, _SELFCAL_SUMMARY)
    if not summary:
        return []
    out = []
    for fld in summary.get("fields", []):
        for rnd in fld.get("rounds", []):
            term = rnd.get("term", {})
            out.append(
                {
                    "field": fld.get("field"),
                    "round": rnd.get("round"),
                    "term": term.get("type"),
                    "solint": term.get("solint"),
                    "solve": _scalars(rnd.get("solve")),
                }
            )
    return out


# -- the report ----------------------------------------------------------------


def build(path, read_ms=True, chunk_rows=CHUNK_ROWS):
    """The report of the run at `path` (a run directory or its MS) as a dict."""
    run = resolve_run(path)
    unreadable = []
    state = read_state(run, unreadable)
    report = {
        "schema": SCHEMA,
        "version": VERSION,
        "run": str(run),
        "ms": state.get("ms"),
        "config": state.get("config_path"),
        "telescope": state.get("telescope"),
        "updated": state.get("updated"),
        "stages": stages(run, state, unreadable),
        "flags": {"stages": flag_summaries(run, state, unreadable), "ms": None},
        "calibration": calibration(run),
        "images": images(run),
        "selfcal": selfcal(run, unreadable),
        "unreadable": unreadable,
    }
    ms = state.get("ms")
    if read_ms and ms and (Path(ms) / "table.dat").is_file():
        report["flags"]["ms"] = flag_breakdown(ms, chunk_rows)
    return _json_safe(report)


# -- HTML ----------------------------------------------------------------------

_CSS = """
body{font-family:system-ui,sans-serif;margin:2em;max-width:72em;color:#222}
table{border-collapse:collapse;margin:.5em 0 1.5em}
td,th{border:1px solid #ccc;padding:.2em .6em;text-align:right}
th{background:#f3f3f3}td:first-child,th:first-child{text-align:left}
h2{border-bottom:1px solid #ccc;padding-bottom:.2em;margin-top:2em}
svg{background:#fafafa;border:1px solid #ddd;margin:.3em 0 1em}
.muted{color:#777}
"""
_COLOURS = (
    "#4269d0",
    "#efb118",
    "#ff725c",
    "#6cc5b0",
    "#3ca951",
    "#ff8ab7",
    "#a463f2",
    "#97bbf5",
    "#9c6b4e",
    "#9498a0",
)


def _fmt(value, digits=4):
    if value is None:
        return "-"
    if isinstance(value, float):
        if value == 0 or 1e-3 <= abs(value) < 1e5:
            return f"{value:.{digits}g}"
        return f"{value:.3e}"
    return html.escape(str(value))


def _pct(value):
    return "-" if value is None else f"{100 * value:.1f} %"


def _table(headers, rows):
    head = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def svg_lines(series, x, *, title, xlabel, ylabel, width=720, height=220):
    """An inline SVG line plot of `series` ({label: values}) against `x`."""
    pad_l, pad_b, pad_t, pad_r = 56, 34, 22, 10
    xs = np.asarray(x, float)
    ys = [np.asarray(v, float) for v in series.values()]
    finite = np.concatenate([y[np.isfinite(y)] for y in ys]) if ys else np.zeros(0)
    if xs.size < 2 or finite.size == 0:
        return f'<p class="muted">{html.escape(title)}: nothing to plot</p>'
    x0, x1 = float(np.nanmin(xs)), float(np.nanmax(xs))
    y0, y1 = float(finite.min()), float(finite.max())
    if y1 == y0:
        y0, y1 = y0 - 0.5, y1 + 0.5
    if x1 == x0:
        x1 = x0 + 1
    w, h = width - pad_l - pad_r, height - pad_t - pad_b

    def px(v):
        return pad_l + (v - x0) / (x1 - x0) * w

    def py(v):
        return pad_t + (1 - (v - y0) / (y1 - y0)) * h

    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'role="img" aria-label="{html.escape(title)}">'
        ),
        f'<text x="{pad_l}" y="14" font-size="12">{html.escape(title)}</text>',
        f'<line x1="{pad_l}" y1="{pad_t + h}" x2="{pad_l + w}" y2="{pad_t + h}" stroke="#999"/>',
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + h}" stroke="#999"/>',
        (
            f'<text x="{pad_l + w / 2}" y="{height - 4}" font-size="11" '
            f'text-anchor="middle">{html.escape(xlabel)}</text>'
        ),
        (
            f'<text x="12" y="{pad_t + h / 2}" font-size="11" text-anchor="middle" '
            f'transform="rotate(-90 12 {pad_t + h / 2})">{html.escape(ylabel)}</text>'
        ),
    ]
    for v, anchor, yy in ((y0, "end", pad_t + h), (y1, "end", pad_t + 8)):
        parts.append(
            f'<text x="{pad_l - 4}" y="{yy}" font-size="10" '
            f'text-anchor="{anchor}">{_fmt(v, 3)}</text>'
        )
    for v, anchor, xx in ((x0, "start", pad_l), (x1, "end", pad_l + w)):
        parts.append(
            f'<text x="{xx}" y="{pad_t + h + 14}" font-size="10" '
            f'text-anchor="{anchor}">{_fmt(v, 4)}</text>'
        )
    for k, y in enumerate(ys):
        colour = _COLOURS[k % len(_COLOURS)]
        n = min(len(y), len(xs))
        segment = []
        for xv, yv in zip(xs[:n], y[:n]):
            if np.isfinite(yv):
                segment.append(f"{px(xv):.1f},{py(yv):.1f}")
            elif segment:
                parts.append(_polyline(segment, colour))
                segment = []
        if segment:
            parts.append(_polyline(segment, colour))
    parts.append("</svg>")
    return "".join(parts)


def _polyline(points, colour):
    if len(points) == 1:
        x, y = points[0].split(",")
        return f'<circle cx="{x}" cy="{y}" r="1.5" fill="{colour}"/>'
    return (
        f'<polyline fill="none" stroke="{colour}" stroke-width="1" '
        f'stroke-opacity="0.8" points="{" ".join(points)}"/>'
    )


def svg_bars(labels, values, *, title, ylabel, width=720, height=200):
    """An inline SVG bar chart of `values` (0-1 fractions) per label."""
    pad_l, pad_b, pad_t = 56, 46, 22
    n = len(values)
    if n == 0:
        return ""
    w, h = width - pad_l - 10, height - pad_t - pad_b
    bw = w / n
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'role="img" aria-label="{html.escape(title)}">'
        ),
        f'<text x="{pad_l}" y="14" font-size="12">{html.escape(title)}</text>',
        f'<text x="{pad_l - 4}" y="{pad_t + 8}" font-size="10" text-anchor="end">100 %</text>',
        f'<text x="{pad_l - 4}" y="{pad_t + h}" font-size="10" text-anchor="end">0</text>',
        (
            f'<text x="12" y="{pad_t + h / 2}" font-size="11" text-anchor="middle" '
            f'transform="rotate(-90 12 {pad_t + h / 2})">{html.escape(ylabel)}</text>'
        ),
    ]
    step = max(1, n // 32)
    for i, (label, v) in enumerate(zip(labels, values)):
        v = 0.0 if v is None else float(v)
        bh = v * h
        x = pad_l + i * bw
        parts.append(
            f'<rect x="{x + 0.1 * bw:.1f}" y="{pad_t + h - bh:.1f}" '
            f'width="{0.8 * bw:.1f}" height="{bh:.1f}" fill="{_COLOURS[0]}">'
            f"<title>{html.escape(str(label))}: {100 * v:.1f} %</title></rect>"
        )
        if i % step == 0:
            parts.append(
                f'<text x="{x + bw / 2:.1f}" y="{pad_t + h + 10}" font-size="9" '
                f'text-anchor="end" transform="rotate(-60 {x + bw / 2:.1f} '
                f'{pad_t + h + 10})">{html.escape(str(label))}</text>'
            )
    parts.append("</svg>")
    return "".join(parts)


def render_html(report):
    """The report as one static HTML page."""
    out = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        f"<title>snel report: {html.escape(str(report.get('ms')))}</title>",
        f"<style>{_CSS}</style></head><body>",
        (
            f"<h1>Run report</h1><p>MS <code>{html.escape(str(report.get('ms')))}</code>, "
            f"run <code>{html.escape(report['run'])}</code>, telescope "
            f"{html.escape(str(report.get('telescope')))}, updated "
            f"{html.escape(str(report.get('updated')))}.</p>"
        ),
    ]
    if report["unreadable"]:
        out.append("<h2>Files that cannot be read</h2>")
        out.append("<p>What they hold is missing below.</p>")
        out.append(
            _table(
                ["file", "error"],
                [
                    [html.escape(e["path"]), html.escape(e["error"])]
                    for e in report["unreadable"]
                ],
            )
        )
    out += [
        "<h2>Stages</h2>",
        _table(
            [
                "stage",
                "status",
                "attempts",
                "seconds",
                "command wall (s)",
                "command peak RSS (MB)",
            ],
            [
                [
                    html.escape(s["stage"]),
                    _fmt(s.get("status")),
                    _fmt(s.get("attempts")),
                    _fmt(s.get("seconds")),
                    _fmt(s.get("command_wall_seconds")),
                    _fmt(s.get("command_peak_rss_mb")),
                ]
                for s in report["stages"]
            ],
        ),
    ]
    flags = report["flags"]
    out.append("<h2>Flags</h2>")
    if flags["stages"]:
        out.append(
            _table(
                ["stage", "before", "after"],
                [
                    [
                        html.escape(s["stage"]),
                        _pct(s.get("flagged_before")),
                        _pct(s.get("flagged_after")),
                    ]
                    for s in flags["stages"]
                ],
            )
        )
        for s in flags["stages"]:
            if s["groups"]:
                out.append(f"<p>{html.escape(s['stage'])} by field and scan</p>")
                out.append(
                    _table(
                        ["field", "scan", "rows", "before", "after"],
                        [
                            [
                                _fmt(g.get("field")),
                                _fmt(g.get("scan")),
                                _fmt(g.get("rows")),
                                _pct(g.get("flagged_before")),
                                _pct(g.get("flagged_after")),
                            ]
                            for g in s["groups"]
                        ],
                    )
                )
    ms = flags.get("ms")
    if ms:
        out.append(
            f"<p>From the MS now (cross-correlations, {ms['cells']:,} cells): "
            f"{_pct(ms['flagged'])} flagged.</p>"
        )
        out.append(
            _table(
                ["field", "flagged"],
                [[html.escape(f["field"]), _pct(f["flagged"])] for f in ms["fields"]],
            )
        )
        out.append(
            svg_bars(
                [a["antenna"] for a in ms["antennas"]],
                [a["flagged"] for a in ms["antennas"]],
                title="Flagged per antenna",
                ylabel="flagged",
            )
        )
        ch = ms["channels"]
        out.append(
            svg_lines(
                {"flagged": ch["flagged"]},
                ch["freq_mhz"],
                title="Flagged per channel",
                xlabel="MHz",
                ylabel="flagged",
            )
        )
        out.append(
            _table(
                ["baseline length (m)", "flagged"],
                [
                    [f"{b['from']:g}-{b['to']:g}", _pct(b["flagged"])]
                    for b in ms["baseline_length_m"]
                ],
            )
        )
    cal = report["calibration"]
    if cal["tables"] or cal["gain_stores"]:
        out.append("<h2>Calibration</h2>")
    for t in cal["tables"]:
        out.append(
            f"<h3>{html.escape(Path(t['path']).name)} ({html.escape(str(t.get('kind') or 'unreadable'))})</h3>"
        )
        if "error" in t:
            out.append(f"<p class='muted'>{html.escape(t['error'])}</p>")
            continue
        out.append(f"<p>{t['rows']} solutions, {_pct(t['flagged'])} flagged.</p>")
        ants = t["antennas"]
        if ants and "value" in ants[0]:
            out.append(
                _table(
                    ["antenna", "flagged", f"value ({ants[0].get('unit', '')})"],
                    [
                        [
                            html.escape(a["antenna"]),
                            _pct(a["flagged"]),
                            ", ".join(_fmt(v) for v in a["value"]),
                        ]
                        for a in ants
                    ],
                )
            )
        else:
            out.append(
                _table(
                    ["antenna", "flagged", "median amplitude", "median phase (deg)"],
                    [
                        [
                            html.escape(a["antenna"]),
                            _pct(a["flagged"]),
                            _fmt(a.get("amplitude")),
                            _fmt(a.get("phase_deg")),
                        ]
                        for a in ants
                    ],
                )
            )
        if "amplitude_vs_time" in t:
            s = t["amplitude_vs_time"]
            out.append(
                svg_lines(
                    s["antennas"],
                    s["time_s"],
                    title="Amplitude against time",
                    xlabel="s from the first solution",
                    ylabel="amplitude",
                )
            )
        if "amplitude_vs_channel" in t:
            s = t["amplitude_vs_channel"]
            out.append(
                svg_lines(
                    s["antennas"],
                    s["freq_mhz"],
                    title="Amplitude against frequency",
                    xlabel="MHz",
                    ylabel="amplitude",
                )
            )
    for st in cal["gain_stores"]:
        out.append(f"<h3>{html.escape(Path(st['path']).name)}</h3>")
        if "error" in st:
            out.append(f"<p class='muted'>{html.escape(st['error'])}</p>")
            continue
        for term in st["terms"]:
            out.append(
                f"<p>{html.escape(term['term'])}: {term['partitions']} partitions, "
                f"{_pct(term['flagged'])} flagged.</p>"
            )
            out.append(
                _table(
                    ["antenna", "median amplitude", "median phase (deg)"],
                    [
                        [
                            html.escape(a["antenna"]),
                            _fmt(a["amplitude"]),
                            _fmt(a["phase_deg"]),
                        ]
                        for a in term["antennas"]
                    ],
                )
            )
    if report["images"]:
        out.append("<h2>Images</h2>")
        out.append(
            _table(
                [
                    "image",
                    "rms (Jy)",
                    "rms from",
                    "peak (Jy)",
                    "dynamic range",
                    "deepest negative (Jy)",
                    "beam (arcsec, deg)",
                    "model flux (Jy)",
                ],
                [
                    [
                        html.escape(i["name"]),
                        _fmt(i.get("rms_jy")),
                        _fmt(i.get("rms_from")),
                        _fmt(i.get("peak_jy")),
                        _fmt(i.get("dynamic_range")),
                        _fmt(i.get("deepest_negative_jy")),
                        "-"
                        if not i.get("beam")
                        else f"{i['beam']['major_arcsec']:.2f} x {i['beam']['minor_arcsec']:.2f}, "
                        f"{i['beam']['pa_deg']:.1f}",
                        _fmt(i.get("model_flux_jy")),
                    ]
                    for i in report["images"]
                ],
            )
        )
    if report["selfcal"]:
        out.append("<h2>Self-calibration</h2>")
        keys = sorted({k for r in report["selfcal"] for k in r["solve"]})
        out.append(
            _table(
                ["field", "round", "term", "solint", *keys],
                [
                    [
                        _fmt(r["field"]),
                        _fmt(r["round"]),
                        _fmt(r["term"]),
                        _fmt(r["solint"]),
                        *[_fmt(r["solve"].get(k)) for k in keys],
                    ]
                    for r in report["selfcal"]
                ],
            )
        )
    out.append(
        "<p class='muted'>Written by snel report (issue #342).</p></body></html>"
    )
    return "\n".join(out)


def write(report, out_dir):
    """`report.json` and `report.html` in `out_dir`; returns their paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    js = out_dir / "report.json"
    page = out_dir / "report.html"
    js.write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    page.write_text(render_html(report), encoding="utf-8", newline="\n")
    return js, page


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="snel report",
        description="Write report.json and a static report.html for a run (issue #342).",
    )
    p.add_argument("run", help="the run directory, or the MS beside its .snel-run")
    p.add_argument("--out", help="the output directory (default <run>/report)")
    p.add_argument(
        "--no-ms",
        action="store_true",
        help="leave out the per-antenna, channel and baseline-length flags (no MS read)",
    )
    p.add_argument(
        "--chunk-rows", type=int, default=CHUNK_ROWS, help="MS rows per read"
    )
    args = p.parse_args(argv)
    try:
        report = build(args.run, read_ms=not args.no_ms, chunk_rows=args.chunk_rows)
    except (FileNotFoundError, StateError) as exc:
        print(f"snel report: {exc}", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else Path(report["run"]) / "report"
    js, page = write(report, out)
    for entry in report["unreadable"]:
        print(
            f"snel report: warning: {entry['path']} cannot be read and is left out: "
            f"{entry['error']}",
            file=sys.stderr,
        )
    print(f"wrote {js}")
    print(f"wrote {page}")
    return 0


__all__ = [
    "build",
    "caltable_stats",
    "flag_breakdown",
    "gain_store_stats",
    "image_stats",
    "main",
    "render_html",
    "write",
]
