# SPDX-License-Identifier: MIT
"""Residual snapshot light curves at given positions (task TS-P1,
research/ts-p1.md; issue #9).

After `snel run`, the residual of a field is its data column minus
MODEL_DATA. `light_curves` splits the field's rows into intervals of
`interval_steps` consecutive TIME values (one 8 s integration by default:
WSClean's `-intervals-out N` for N timesteps) and gives, per interval and
position:

- `flux_jy`: the exact DFT of the Stokes I residual at the position
  (`snel._core.lightcurve_dft`, `core/src/lightcurve.rs`), natural weights;
  its phase factor by a recurrence over segments of 64 channels (issue
  #482), within 1e-9 of the weighted mean visibility amplitude of
  `SNEL_LIGHTCURVE_METHOD=direct`, the sin and cos at every sample;
- `flux_snapshot_jy`: the pixel nearest to the position in the interval's
  dirty image (the exact wgridder, WSClean's FITS orientation and
  normalisation), with the pixel's offset from the position;
- `sigma_meas_jy`: 1.4826 times the median absolute deviation of that image.

With `channels_out` M (task TS-P2, research/ts-p2.md), also a dynamic
spectrum per position: the same DFT over each of M equal groups of
contiguous channels (`snel._core.lightcurve_dft_with_groups`, one pass with
the full-band DFT, bit-identical to `lightcurve_dft_grouped`; WSClean's
`-channels-out M` grouping, M must divide the channels), written to
`dynspec.csv`. A group with no weighted sample gives NaN (`null` in JSON).
The light curve itself does not change with M. Weights: the default
`weights="unit"` (TS-P3 and TS-P4, research/ts-p3.md, research/ts-p4.md)
weighs every correlation 1 in place of WEIGHT_SPECTRUM, flags still applied,
as gemclean's `-unit-weights`; `weights="ms"`, the default before TS-P4,
reads WEIGHT_SPECTRUM (else WEIGHT) and reproduces earlier outputs.

Stokes I and its weight follow WSClean's `-pol I` (`core_weights.stokes_i`):
`I = (XX + YY) / 2`, weight `min(4 w_XX, 4 w_YY)`, zero when a hand is
flagged; FLAG_ROW rows weigh zero. Rows: the field, data description 0,
cross-correlations (`core_model.selected_rows`); a field with rows on any
other data description is refused (one spectral window per MS: split it
first). Linear feeds with four correlations only (MeerKAT). The MS is only
read.

With `polarization="V"` (`--stokes V`; issue #62, research/ts-v-62.md) every
output is of Stokes V in place of I: WSClean 3.7's `-pol V` for linear feeds,
`V = -i (XY - YX) / 2`, weight `min(4 w_XY, 4 w_YX)`, zero when a hand is
flagged (`snel._core.lightcurve_stokes`, gemclean's own rule); FLAG_ROW, the
weights options, the DFT, snapshots and dynamic spectra as for I. The
default `"I"` is the I path unchanged.

`lightcurve.json` is strict JSON: a value that is not a finite number (the
flux of an interval whose samples are all flagged, for one) is written as
`null`, never as a bare `NaN` or `Infinity`. `lightcurve.csv` leaves such a
cell as `nan`, as Python writes it.
"""

import csv
import json
import math
import re
import time
from pathlib import Path

import numpy as np

from . import core, core_grid, core_model, core_ms, core_weights, core_wgridder, legacy

__all__ = [
    "LightcurveError",
    "channel_groups",
    "dft_grouped",
    "dft_with_groups",
    "light_curves",
    "lm_from_radec",
    "parse_position",
    "stokes",
    "write_outputs",
]

ARCSEC = math.pi / (180.0 * 3600.0)
LINEAR = [9, 10, 11, 12]
MAD_TO_SIGMA = 1.482602218505602
# Rows expanded over the channels at a time by `outside_grid` (4 MB at 4,096
# channels).
OUTSIDE_GRID_ROWS = 64
# Target complex64 cells per contiguous MS slab read across consecutive
# intervals (issue #565: ~64 MB of DATA per slab, ~2,048-4,096 rows at 4,096
# channels), and largest unselected row gap bridged inside one slab (bridges
# the 64 autocorrelations of a MeerKAT dump without reading across scans).
SLAB_CELLS = 2**23
SLAB_MAX_GAP = 256
# --weights (research/ts-p3.md 1a): "unit", the default since TS-P4
# (research/ts-p4.md), weighs every correlation 1, flags still applied
# (gemclean's -unit-weights); "ms" reads WEIGHT_SPECTRUM (else WEIGHT), the
# earlier default.
WEIGHTS = ("ms", "unit")
# --stokes (research/ts-v-62.md): the polarisations a light curve is made of.
POLARIZATIONS = ("I", "V")
CSV_COLUMNS = (
    "interval",
    "time_mjd_s",
    "timesteps",
    "position",
    "ra_deg",
    "dec_deg",
    "flux_jy",
    "flux_snapshot_jy",
    "sigma_meas_jy",
    "pixel_x",
    "pixel_y",
    "pixel_offset_arcsec",
    "weight_sum",
    "samples",
    "rows",
)


class LightcurveError(ValueError):
    """A refusal: the inputs cannot give a light curve as asked."""


# Sexagesimal fields as astropy's `Angle` reads them (issue #471): a suffix
# names its field's slot, `h`/`d`, `m`, `s`, in that order with none skipped
# (astropy refuses '12h30s'); only the last field may drop its suffix (it takes
# the next slot) or have a fraction; minutes and seconds after a higher field
# are below 60; `30m` or `15s` alone are arcminutes or arcseconds.
_NUM = r"(?:\d+\.?\d*|\.\d+)"
_FIELD = re.compile(rf"\s*({_NUM})\s*([hdms]?)")
_SLOT = {"h": 0, "d": 0, "m": 1, "s": 2}


def _sexagesimal(fields, text):
    """`whole + minutes/60 + seconds/3600` from three strings (None where
    absent), refusing what astropy refuses."""
    given = [f for f in fields if f is not None]
    if any("." in f for f in given[:-1]):
        raise ValueError(f"{text!r}: only the last field may have a fraction")
    whole, minutes, seconds = (0.0 if f is None else float(f) for f in fields)
    if (fields[0] is not None and minutes >= 60.0) or (
        fields[1] is not None and seconds >= 60.0
    ):
        raise ValueError(f"{text!r}: minutes and seconds must be below 60")
    return whole + minutes / 60.0 + seconds / 3600.0


def _angle(text, hours):
    """Degrees from one coordinate: a plain number of degrees, `hh:mm[:ss.s]`
    (hours when `hours`, else degrees) or suffixed (`12h30m15s`, `-36d15m`,
    `30m`, `15s`; an `h` field is hours, refused when not `hours`)."""
    text = text.strip()
    if not (":" in text or re.search(r"[hdms]", text)):
        return float(text)
    sign = -1.0 if text[:1] == "-" else 1.0
    body = text[1:] if text[:1] in "+-" else text
    if ":" in body:
        parts = [p.strip() for p in body.split(":")]
        if len(parts) > 3 or not all(re.fullmatch(_NUM, p) for p in parts):
            raise ValueError(f"{text!r}: write hh:mm[:ss.s]")
        parts += [None] * (3 - len(parts))
        return sign * _sexagesimal(parts, text) * (15.0 if hours else 1.0)
    fields = list(_FIELD.finditer(body))
    if not fields or "".join(f[0] for f in fields) != body.rstrip():
        raise ValueError(f"{text!r}: write 12h30m15s or 36d15m10s")
    slots, unit, last = [None] * 3, None, -1
    for k, f in enumerate(fields):
        number, suffix = f.groups()
        if suffix:
            slot = _SLOT[suffix]
            unit = unit or (suffix if suffix in "hd" else None)
        elif k == len(fields) - 1 and 0 <= last < 2:
            slot = last + 1
        else:
            raise ValueError(f"{text!r}: only the last field may drop its unit")
        if last >= 0 and slot != last + 1 or last < 0 and slot > 0 and len(fields) > 1:
            raise ValueError(
                f"{text!r}: fields in order h|d, m, s with none skipped "
                "(12h00m30s, not 12h30s)"
            )
        slots[slot], last = number, slot
    if unit is None:  # one field: arcminutes or arcseconds
        return sign * float(slots[last]) / (60.0 if last == 1 else 3600.0)
    if unit == "h" and not hours:
        raise ValueError(f"{text!r}: a declination in hours")
    return sign * _sexagesimal(slots, text) * (15.0 if unit == "h" else 1.0)


def parse_position(text, index=0):
    """`[NAME=]RA,DEC`: degrees, or sexagesimal as astropy's `Angle` reads
    it: `hh:mm:ss.s` (RA in hours) or `dd:mm:ss.s`, or with units
    (`12h30m15s`, `-36d15m10s`; no field skipped). Returns
    (name, ra_deg, dec_deg)."""
    name, sep, rest = text.partition("=")
    if not sep:
        name, rest = f"p{index}", text
    try:
        ra, dec = rest.split(",")
        ra_deg, dec_deg = _angle(ra, hours=":" in ra or "h" in ra), _angle(dec, False)
    except ValueError:
        raise LightcurveError(
            f"position {text!r}: [NAME=]RA,DEC in degrees or hh:mm:ss,dd:mm:ss"
        ) from None
    if not -90.0 <= dec_deg <= 90.0:
        raise LightcurveError(f"position {text!r}: Dec outside [-90, 90] degrees")
    return name.strip(), ra_deg % 360.0, dec_deg


def lm_from_radec(ra, dec, ra0, dec0):
    """Direction cosines (l east, m north) of (ra, dec) about (ra0, dec0) by
    the SIN projection, radians; refuses a position behind the sky plane."""
    da = ra - ra0
    cos_d, sin_d = math.cos(dec), math.sin(dec)
    east = cos_d * math.sin(da)
    north = sin_d * math.cos(dec0) - cos_d * math.sin(dec0) * math.cos(da)
    n = sin_d * math.sin(dec0) + cos_d * math.cos(dec0) * math.cos(da)
    if n <= 0.0:
        raise LightcurveError("position more than 90 degrees from the phase centre")
    return east, north


def _field_id(ms, field):
    """(FIELD_ID, name) of one field, by CASA MSSelection's rule for a
    single field token (issue #588): an integer is an ID; a digit string is
    an ID first and a name only when no FIELD row has that ID; a string in
    double quotes is a name only (so '"1"' picks the field named 1 even
    where FIELD_ID 1 exists); any other string is a name. Probed in CASA
    6.7.6.14 for #585 (commit 938f828e). One field is needed here, so a
    name on several FIELD rows is refused rather than pooled."""
    if isinstance(field, bool):
        raise LightcurveError(f"field {field!r}: give a field name or integer id")
    with core_ms.open_table(Path(ms) / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
    if isinstance(field, (int, np.integer)):
        index = int(field)
        if not 0 <= index < len(names):
            raise LightcurveError(f"field {index} does not exist ({len(names)} fields)")
        return index, names[index]
    text = str(field).strip()
    quoted = len(text) >= 2 and text[0] == text[-1] == '"'
    if quoted:
        text = text[1:-1]
    elif text.isdigit() and int(text) < len(names):
        return int(text), names[int(text)]
    matches = [i for i, n in enumerate(names) if n == text]
    if len(matches) > 1:
        raise LightcurveError(
            f"field {text!r} matches multiple FIELD rows {matches}; give one integer field id"
        )
    if not matches:
        if text.isdigit() and not quoted:
            raise LightcurveError(
                f"field {text!r} is neither a field id ({len(names)} fields) "
                f"nor a field name ({', '.join(names)})"
            )
        raise LightcurveError(f"field {text!r} not in the MS ({', '.join(names)})")
    return matches[0], text


def _one_data_description(ms, field_id, field_name):
    """B-16 (research/v030-review.md): the light curves image data
    description 0 only, so a field with rows on another one is refused
    rather than silently cut to its first window."""
    found = set()
    with core_ms.open_table(ms) as t:
        for start in range(0, t.nrows, core_model.SELECT_CHUNK):
            n = min(core_model.SELECT_CHUNK, t.nrows - start)
            ddid = t.getcol("DATA_DESC_ID", start, n)
            mine = ddid[t.getcol("FIELD_ID", start, n) == field_id]
            found.update(int(d) for d in np.unique(mine))
    if found - {0}:
        raise LightcurveError(
            f"field {field_name} has rows on data descriptions {sorted(found)}: "
            "lightcurve reads DATA_DESC_ID 0 only; split the MS to one spectral "
            "window first (for example CASA split with spw=...)"
        )


def _finite_or_null(value):
    """`value` with every float that is not finite replaced by None (B-13)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite_or_null(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_or_null(v) for v in value]
    if isinstance(value, np.ndarray):
        return _finite_or_null(value.tolist())
    if isinstance(value, np.generic):
        return _finite_or_null(value.item())
    return value


def _columns(ms, column, model_column, weights="ms"):
    from . import core_pipeline

    with core_ms.open_table(ms) as t:
        names = t.colnames()
        if column is None:
            column = "CORRECTED_DATA" if "CORRECTED_DATA" in names else "DATA"
            if column == "DATA":
                core_ms.check_fallback(t, "CORRECTED_DATA")
        if column not in names:
            core_ms.check_fallback(t, column)
            raise LightcurveError(f"column {column} not in the MS")
        if model_column is not None and model_column not in names:
            core_ms.check_fallback(t, model_column)
            raise LightcurveError(
                f"column {model_column} not in the MS: run snel image with "
                "image.write_model: true first, or pass --no-model"
            )
        if weights != "ms":
            return column, model_column, None
        if "WEIGHT_SPECTRUM" not in names:
            core_ms.check_fallback(t, "WEIGHT_SPECTRUM")
        has_ws = False
        if "WEIGHT_SPECTRUM" in names and t.nrows:
            ref_col = "DATA" if "DATA" in names else column
            cell = tuple(t.getcol(ref_col, 0, 1).shape[1:])
            ddid = np.asarray(t.getcol("DATA_DESC_ID"))
            try:
                has_ws = core_pipeline._weight_spectrum_state(ms, t, ddid, cell)
            except core_pipeline.Refused as exc:
                raise LightcurveError(str(exc)) from None
        if has_ws:
            weight = "WEIGHT_SPECTRUM"
        elif "WEIGHT" in names:
            weight = "WEIGHT"
        else:
            raise LightcurveError(
                f"{ms}: neither WEIGHT_SPECTRUM nor WEIGHT in the MS; "
                "pass --weights unit"
            )
    return column, model_column, weight


# Issue #213 / #562: the run stages that change the data, flags or model a
# model was imaged from.
DATA_STAGES = ("flag", "calibrate", "apply", "selfcal", "line")


def _stage_time(entry):
    return entry.get("finished") or entry.get("started") or ""


def model_provenance(ms, field_id, model_column):
    """Issue #213 / #562: what wrote `model_column` of `field_id`, read from
    the run directory next to the MS (`<ms>.snel-run/state.json`, snel
    run's default): a dict with `status` current (the image stage's model,
    finished cleanly after every stage attempt that changes the data, flags or
    model), stale (with `why`), or unknown (no run directory, no imaging stage
    has ever started, or a column snel run does not track). A column
    written outside the run (gemclean or WSClean on their own) is not seen.
    Only MODEL_DATA is tracked: the image stage writes it with
    `image.write_model`; the selfcal stage's final image writes no model, so
    after selfcal the column holds an earlier model."""
    run = legacy.run_dir(Path(ms).resolve())
    out = {"column": model_column, "run_state": None, "status": "unknown"}
    path = run / "state.json"
    if model_column is None or not path.is_file():
        return out
    out["run_state"] = path.as_posix()
    if model_column != "MODEL_DATA":
        out["why"] = f"snel run does not track {model_column}"
        return out
    raw_stages = json.loads(path.read_text(encoding="utf-8")).get("stages", {})
    stages = {
        k: v for k, v in raw_stages.items() if isinstance(v, dict) and v.get("status")
    }
    imaging = [k for k in ("image", "selfcal") if k in stages]
    if not imaging:
        out["why"] = "no image or selfcal stage has run"
        return out
    last = max(imaging, key=lambda k: (_stage_time(stages[k]), k == "selfcal"))
    out["imaged_by"] = last
    if last == "selfcal":
        st = stages["selfcal"].get("status")
        out["status"] = "stale"
        if st in ("done", "stale"):
            out["why"] = (
                "the selfcal stage's final image wrote no model, so MODEL_DATA "
                "holds a model from before it (calibrate's, or a selfcal round's "
                "with selfcal.write_model)"
            )
        else:
            out["why"] = (
                f"the selfcal stage is {st} (and selfcal's final image writes no "
                "model), so MODEL_DATA does not hold a current model"
            )
        return out
    img_entry = stages["image"]
    img_status = img_entry.get("status")
    img_finished = img_entry.get("finished")
    if img_status == "stale":
        out["status"] = "stale"
        since = img_entry.get("stale_since")
        where = f" (since {since})" if since else ""
        out["why"] = (
            f"the image stage is stale{where}, so MODEL_DATA no longer matches "
            "the current data"
        )
        return out
    if img_status != "done" or not img_finished:
        out["status"] = "stale"
        out["why"] = (
            f"the image stage is {img_status}, so MODEL_DATA does not hold a "
            "finished image model"
        )
        return out
    summary = run / "image" / "summary.json"
    record = None
    if summary.is_file():
        images = json.loads(summary.read_text(encoding="utf-8")).get("images", [])
        record = next((r for r in images if r.get("field_id") == field_id), None)
    if record is None or record.get("model") is None:
        out["status"] = "stale"
        out["why"] = (
            "the image stage wrote no model of this field (image.write_model: "
            "false), so MODEL_DATA does not hold its image's model"
        )
        return out
    later = [
        k if stages[k].get("status") == "done" else f"{k} ({stages[k].get('status')})"
        for k in DATA_STAGES
        if k in stages and _stage_time(stages[k]) > img_finished
    ]
    if later:
        out["status"] = "stale"
        out["why"] = (
            f"{', '.join(later)} changed or ran on the MS after the image stage "
            "wrote its model"
            if any("(" in item for item in later)
            else f"{', '.join(later)} changed the data after the image stage wrote its model"
        )
        return out
    argv = record.get("argv", [])
    out["status"] = "current"
    out["written_by"] = "image"
    out["finished"] = img_finished
    if "-name" in argv:
        out["image_prefix"] = argv[argv.index("-name") + 1]
    out["model_files"] = {
        k: v for k, v in sorted(record.get("files", {}).items()) if "-model" in k
    }
    return out


def intervals(times, steps):
    """The distinct TIME values, sorted, in groups of `steps`: a list of
    arrays of TIME values (the last group may be shorter)."""
    if isinstance(steps, bool) or steps < 1:
        raise LightcurveError("interval steps must be at least one")
    unique = np.unique(times)
    return [unique[k : k + steps] for k in range(0, len(unique), steps)]


def _read(t, name, rows):
    return t.getcol_rows(name, rows)


def stokes(data, weights, flags, polarization="I"):
    """(vis, weight) of `polarization` from (..., 4) XX, XY, YX, YY cells:
    I by `core_weights.stokes_i`, V by `snel._core.lightcurve_stokes`."""
    if polarization == "I":
        return core_weights.stokes_i(data, weights, flags)
    if polarization not in POLARIZATIONS:
        raise LightcurveError(
            f"stokes must be one of {', '.join(POLARIZATIONS)}, not {polarization!r}"
        )
    data = np.ascontiguousarray(data, np.complex64)
    weights = np.ascontiguousarray(weights, np.float32)
    flags = np.ascontiguousarray(flags, np.uint8)
    if data.shape[-1] != 4 or weights.shape != data.shape or flags.shape != data.shape:
        raise LightcurveError("data, weights and flags with four correlations required")
    vis = np.zeros(data.shape[:-1], np.complex64)
    weight = np.zeros(data.shape[:-1], np.float32)
    core.extension().lightcurve_stokes(polarization, data, weights, flags, vis, weight)
    return vis, weight


def _residual_from_arrays(
    data, model, weights, flags, flag_row, uvw, nchan, polarization="I"
):
    if model is not None:
        data = data - model
    if weights is None:  # --weights unit: every correlation weighs 1
        weights = np.ones(data.shape, np.float32)
    elif weights.ndim == 2:  # WEIGHT: one value per correlation
        weights = np.broadcast_to(weights[:, None, :], data.shape)
    vis, weight = stokes(data, weights, flags, polarization)
    weight[np.asarray(flag_row, dtype=bool)] = 0.0
    uvw = np.ascontiguousarray(uvw, np.float64)
    if vis.shape[1] != nchan:
        raise LightcurveError("data column and SPECTRAL_WINDOW disagree on channels")
    return uvw, vis, weight


def _residual(t, rows, column, model_column, weight_column, nchan, polarization="I"):
    return _residual_from_arrays(
        _read(t, column, rows),
        None if model_column is None else _read(t, model_column, rows),
        None if weight_column is None else _read(t, weight_column, rows),
        _read(t, "FLAG", rows),
        _read(t, "FLAG_ROW", rows),
        _read(t, "UVW", rows),
        nchan,
        polarization,
    )


def _interval_batches(sels, bad_ddid_prefix, max_slab_rows):
    """Group consecutive intervals' sorted row selections `sels` into
    `("slab", start, count, [k, ...])` contiguous MS slabs (bridging
    autocorrelation gaps `<= SLAB_MAX_GAP` where every row in `[start, stop)`
    is on DATA_DESC_ID 0) or `("rows", k)` fallbacks (issue #565)."""
    batches = []
    i = 0
    n = len(sels)
    while i < n:
        sel = sels[i]
        if not len(sel):
            batches.append(("rows", i))
            i += 1
            continue
        start = int(sel[0])
        stop = int(sel[-1]) + 1
        internal_ok = (
            stop - start <= max(max_slab_rows, len(sel) + SLAB_MAX_GAP)
            and bad_ddid_prefix[stop] == bad_ddid_prefix[start]
            and (len(sel) <= 1 or int(np.diff(sel).max()) <= SLAB_MAX_GAP)
        )
        if not internal_ok:
            batches.append(("rows", i))
            i += 1
            continue
        ks = [i]
        j = i + 1
        while j < n and len(sels[j]):
            nxt = sels[j]
            nxt_start = int(nxt[0])
            nxt_stop = int(nxt[-1]) + 1
            if (
                nxt_start < stop
                or nxt_start - stop > SLAB_MAX_GAP
                or nxt_stop - start > max_slab_rows
                or bad_ddid_prefix[nxt_stop] != bad_ddid_prefix[start]
                or (len(nxt) > 1 and int(np.diff(nxt).max()) > SLAB_MAX_GAP)
            ):
                break
            stop = nxt_stop
            ks.append(j)
            j += 1
        batches.append(("slab", start, stop - start, ks))
        i = j
    return batches


def _iter_interval_residuals(
    t, sels, bad_ddid_prefix, column, model_column, weight_column, nchan, polarization
):
    """Yield `(k, read_seconds, uvw, vis, weight)` for every interval in
    order, reading contiguous MS slabs and selecting cross-correlations in
    memory (issue #565)."""
    max_slab_rows = max(2080, SLAB_CELLS // max(1, nchan * 4))
    for batch in _interval_batches(sels, bad_ddid_prefix, max_slab_rows):
        if batch[0] == "rows":
            k = batch[1]
            t0 = time.perf_counter()
            uvw, vis, weight = _residual(
                t, sels[k], column, model_column, weight_column, nchan, polarization
            )
            yield k, time.perf_counter() - t0, uvw, vis, weight
            continue
        _, start, count, ks = batch
        t0 = time.perf_counter()
        slab_data = t.getcol(column, start, count)
        slab_model = (
            None if model_column is None else t.getcol(model_column, start, count)
        )
        slab_weights = (
            None if weight_column is None else t.getcol(weight_column, start, count)
        )
        slab_flags = t.getcol("FLAG", start, count)
        slab_flag_row = t.getcol("FLAG_ROW", start, count)
        slab_uvw = t.getcol("UVW", start, count)
        read_elapsed = time.perf_counter() - t0
        for idx_in_batch, k in enumerate(ks):
            t_form = time.perf_counter()
            rel = sels[k] - start
            uvw, vis, weight = _residual_from_arrays(
                slab_data[rel],
                None if slab_model is None else slab_model[rel],
                None if slab_weights is None else slab_weights[rel],
                slab_flags[rel],
                slab_flag_row[rel],
                slab_uvw[rel],
                nchan,
                polarization,
            )
            extra = read_elapsed if idx_in_batch == 0 else 0.0
            yield k, extra + (time.perf_counter() - t_form), uvw, vis, weight
        del slab_data, slab_model, slab_weights, slab_flags, slab_flag_row, slab_uvw


def dft(uvw, freq, vis, weight, lm):
    """(flux per position, weight sum, samples) of one interval by the Rust
    kernel; flux is NaN where no sample has weight."""
    num, wsum, samples = core.extension().lightcurve_dft(
        np.ascontiguousarray(uvw, np.float64),
        np.ascontiguousarray(freq, np.float64),
        np.ascontiguousarray(vis, np.complex64),
        np.ascontiguousarray(weight, np.float32),
        np.ascontiguousarray(lm, np.float64).reshape(-1, 2),
    )
    flux = np.array(num) / wsum if wsum > 0 else np.full(len(num), np.nan)
    return flux, float(wsum), int(samples)


def _positive_int(value, name):
    if isinstance(value, bool):
        raise LightcurveError(f"{name} {value!r}: give a positive integer")
    try:
        iv = int(value)
    except (TypeError, ValueError):
        raise LightcurveError(f"{name} {value!r}: give a positive integer") from None
    if isinstance(value, float) and iv != value:
        raise LightcurveError(f"{name} {value!r}: give a positive integer")
    if iv < 1:
        raise LightcurveError(f"{name} {value!r}: give a positive integer")
    return iv


def channel_groups(freq, channels_out):
    """The groups of `channels_out` (M): a list of (first channel, last
    channel, mean frequency in Hz) of M equal contiguous groups; refuses
    when M does not divide the channels."""
    nchan = len(freq)
    m = _positive_int(channels_out, "--channels-out")
    if nchan < 1 or nchan % m:
        raise LightcurveError(
            f"--channels-out {channels_out} must divide the {nchan} channels"
        )
    k = nchan // m
    return [(g * k, (g + 1) * k - 1, float(np.mean(freq[g * k : (g + 1) * k])))
            for g in range(m)]  # fmt: skip


def dft_grouped(uvw, freq, vis, weight, lm, groups):
    """(flux (position, group), weight sum per group, samples per group) of
    one interval by the Rust kernel; NaN where a group has no weight."""
    num, wsum, samples = core.extension().lightcurve_dft_grouped(
        np.ascontiguousarray(uvw, np.float64),
        np.ascontiguousarray(freq, np.float64),
        np.ascontiguousarray(vis, np.complex64),
        np.ascontiguousarray(weight, np.float32),
        np.ascontiguousarray(lm, np.float64).reshape(-1, 2),
        int(groups),
    )
    wsum = np.asarray(wsum, np.float64)
    num = np.asarray(num, np.float64).reshape(-1, int(groups))
    with np.errstate(invalid="ignore", divide="ignore"):
        flux = np.where(wsum > 0, num / np.where(wsum > 0, wsum, 1.0), np.nan)
    return flux, wsum, np.asarray(samples, np.int64)


def dft_with_groups(uvw, freq, vis, weight, lm, groups):
    """`dft` and `dft_grouped` of one interval in one pass of the Rust kernel
    (issue #482): `((flux, weight sum, samples), (flux (position, group),
    weight sum per group, samples per group))`, each bit-identical to its own
    function, with every phase factor evaluated once and not twice."""
    (num, wsum, samples), (gnum, gwsum, gsamples) = (
        core.extension().lightcurve_dft_with_groups(
            np.ascontiguousarray(uvw, np.float64),
            np.ascontiguousarray(freq, np.float64),
            np.ascontiguousarray(vis, np.complex64),
            np.ascontiguousarray(weight, np.float32),
            np.ascontiguousarray(lm, np.float64).reshape(-1, 2),
            int(groups),
        )
    )
    flux = np.array(num) / wsum if wsum > 0 else np.full(len(num), np.nan)
    gwsum = np.asarray(gwsum, np.float64)
    gnum = np.asarray(gnum, np.float64).reshape(-1, int(groups))
    with np.errstate(invalid="ignore", divide="ignore"):
        gflux = np.where(gwsum > 0, gnum / np.where(gwsum > 0, gwsum, 1.0), np.nan)
    return (flux, float(wsum), int(samples)), (
        gflux,
        gwsum,
        np.asarray(gsamples, np.int64),
    )


# The w-stacking snapshot's settings (`core_grid.invert`): WSClean's
# defaults. Issue #217 (research/results/wstack-217/, nash): against the
# wgridder on a MeerKAT snapshot (max |w| 12.4 klambda, 2000 x 2 arcsec)
# they leave 1.9 % of the peak at the image edges and 0.11 % in the inner
# half, as WSClean 3.6 and 3.7's w-stacking do (snelkat matches them to
# 6e-7 of the peak). Kernel 15 with padding 2.0 lowers the edge floor to
# 0.16 %; 256 layers on top to 0.021 %, which is still 20 times 1e-5: the
# exact wgridder (the default) is the accurate path.
WSTACK_DEFAULTS = {"layers": 64, "kernel": 7, "padding": 1.2}


def wstack_settings(layers=None, kernel=None, padding=None):
    """The w-stacking settings with the given ones in place of
    `WSTACK_DEFAULTS`; `LightcurveError` for values the gridder cannot take."""
    out = dict(WSTACK_DEFAULTS)
    for key, value in (("layers", layers), ("kernel", kernel), ("padding", padding)):
        if value is not None:
            out[key] = value
    if int(out["layers"]) < 1:
        raise LightcurveError(f"w-stacking layers {out['layers']}: give 1 or more")
    if int(out["kernel"]) < 1 or int(out["kernel"]) % 2 == 0:
        raise LightcurveError(f"w-stacking kernel {out['kernel']}: an odd size")
    if not float(out["padding"]) >= 1.0:
        raise LightcurveError(f"w-stacking padding {out['padding']}: 1 or more")
    return {
        "layers": int(out["layers"]),
        "kernel": int(out["kernel"]),
        "padding": float(out["padding"]),
    }


def snapshot(
    uvw,
    freq,
    vis,
    weight,
    size,
    scale_arcsec,
    epsilon=1e-6,
    gridder="wgrid",
    device="cpu",
    wstack=None,
):
    """The interval's dirty image, `(size, size)` in WSClean's FITS pixel
    order, divided by the weight sum (natural weighting), float64.
    `gridder` "wgrid" is the exact wgridder (CPU); "wstack" is snelkat's
    w-stacking gridder (`core_grid.invert`, `wstack` from `wstack_settings`:
    64 w layers, kernel 7, padding 1.2 by default; see `WSTACK_DEFAULTS` for
    its accuracy at the edges, issue #217) on `device` cpu or gpu (f64;
    research/ts-p1.md 13.3), normalised by its PSF centre. Its padded grid is
    the next size the GPU FFT takes at or above the padding
    (`core_grid.gpu_padding`; issue #400), on both devices so
    they stay comparable: 2048 pads to 2464, not 2460, which the GPU path
    refused; sizes already supported, such as 2000 (2400), are unchanged."""
    wsum = float(np.sum(weight, dtype=np.float64))
    if wsum <= 0.0:
        return np.full((size, size), np.nan)
    if gridder == "wstack":
        ws = wstack or WSTACK_DEFAULTS
        out = core_grid.invert(
            uvw,
            freq,
            np.ascontiguousarray(vis, np.complex64),
            np.ascontiguousarray(weight, np.float32),
            np.ones(weight.shape, np.float32),
            width=size,
            height=size,
            scale_arcsec=scale_arcsec,
            w_layers=ws["layers"],
            kernel_size=ws["kernel"],
            padding=core_grid.gpu_padding(size, ws["padding"]),
            gridder="wstack",
            device=device,
            precision="f64",
        )
        return np.asarray(out["dirty"], np.float64)
    if gridder != "wgrid":
        raise LightcurveError(f"gridder must be wgrid or wstack, not {gridder!r}")
    pix = scale_arcsec * ARCSEC
    # Issue #565: run the double-precision wgridder (`single=False`) directly
    # on `vis` and `weight` in their native dtypes (`complex64`/`float32` from
    # `_residual`), which `core/src/wgridder.rs` widens in registers to the
    # exact IEEE-754 float64 values without copying 198 MB per MeerKAT dump.
    images, _ = core_wgridder._gridding(
        uvw,
        freq,
        vis,
        weight,
        None,
        (size, size),
        (pix, pix),
        epsilon,
        False,
        ("dirty",),
        {"flip_v": True, "flip_w": True},
    )
    return images["dirty"].T / wsum


def pixel_of(east, north, size, scale_arcsec):
    """The nearest pixel (x, y) of the FITS array (0-based) to (l, m) =
    (east, north) and its offset in arcsec; None when outside the image."""
    step = scale_arcsec * ARCSEC
    fx, fy = size / 2 - east / step, size / 2 + north / step
    x, y = round(fx), round(fy)
    if not (0 <= x < size and 0 <= y < size):
        return None
    offset = math.hypot((x - fx) * scale_arcsec, (y - fy) * scale_arcsec)
    return x, y, offset


def outside_grid(uvw, freq, weight, scale_arcsec):
    """Weighted samples with |u| or |v| at or beyond 1/(2 x scale)
    wavelengths: the edge of a snapshot grid of that pixel size (WSClean
    with -no-min-grid-resolution drops them; research/ts-p1.md, 9.1).

    Only the rows that can reach the edge are expanded over the channels
    (issue #482): |u| x (freq / c) is largest at the highest frequency, since
    a rounded product does not decrease when a non-negative factor grows, so
    a row whose larger of |u| and |v| stays below the edge there has no
    sample beyond it. The count is the one of the full (rows, 2, channels)
    product, which took 132 MB per interval of 2,016 rows and 4,096
    channels."""
    limit = 1.0 / (2.0 * scale_arcsec * ARCSEC)
    wave = np.asarray(freq) / 299_792_458.0
    if not wave.size or not len(uvw):
        return 0
    if not np.all(wave >= 0.0):  # no order to lean on: every row
        reach = np.arange(len(uvw))
    else:
        # `not (x < limit)` keeps a NaN coordinate's row, as the full product.
        longest = np.abs(uvw[:, :2]).max(axis=1) * wave.max()
        reach = np.flatnonzero(~(longest < limit))
    count = 0
    for start in range(0, len(reach), OUTSIDE_GRID_ROWS):
        rows = reach[start : start + OUTSIDE_GRID_ROWS]
        lam = np.abs(uvw[rows, :2, None]) * wave[None, None, :]
        beyond = (lam[:, 0] >= limit) | (lam[:, 1] >= limit)
        count += int(np.count_nonzero(beyond & (np.asarray(weight)[rows] > 0)))
    return count


def radec_from_pixel(x, y, size, scale_arcsec, ra0, dec0):
    """(RA, Dec) in degrees of FITS pixel (x, y), 0-based: the inverse SIN
    projection of l = -(x - size/2) scale, m = (y - size/2) scale."""
    step = scale_arcsec * ARCSEC
    east, north = -(x - size / 2) * step, (y - size / 2) * step
    n = math.sqrt(max(0.0, 1.0 - east * east - north * north))
    dec = math.asin(north * math.cos(dec0) + n * math.sin(dec0))
    ra = ra0 + math.atan2(east, n * math.cos(dec0) - north * math.sin(dec0))
    return math.degrees(ra) % 360.0, math.degrees(dec)


def local_peaks(image, threshold):
    """(y, x) of pixels >= `threshold` that are at least as large as all eight
    neighbours (edge pixels compare with the neighbours they have)."""
    padded = np.pad(image, 1, constant_values=-np.inf)
    centre = padded[1:-1, 1:-1]
    keep = centre >= threshold
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy or dx:
                keep &= centre >= padded[1 + dy : padded.shape[0] - 1 + dy,
                                         1 + dx : padded.shape[1] - 1 + dx]  # fmt: skip
    return np.argwhere(keep)


def candidates(image, sigma, threshold, k, when, size, scale_arcsec, centre):
    """Blind candidates of one snapshot (research/ts-p1.md 13.2): local maxima
    at or above `threshold` sigma, and of the negated image (sign -1, the
    null)."""
    out = []
    if not (sigma and np.isfinite(sigma) and sigma > 0):
        return out
    for sign in (1, -1):
        for y, x in local_peaks(sign * image, threshold * sigma):
            ra, dec = radec_from_pixel(x, y, size, scale_arcsec, *centre)
            flux = float(image[y, x])
            out.append(
                {
                    "interval": k,
                    "time_mjd_s": when,
                    "sign": sign,
                    "x": int(x),
                    "y": int(y),
                    "ra_deg": ra,
                    "dec_deg": dec,
                    "flux_jy": flux,
                    "snr": flux / sigma,
                }
            )
    return out


def robust_sigma(image):
    """1.4826 times the median absolute deviation from the median."""
    values = image[np.isfinite(image)]
    if not values.size:
        return float("nan")
    med = np.median(values)
    return float(MAD_TO_SIGMA * np.median(np.abs(values - med)))


def light_curves(
    ms,
    positions,
    field=0,
    column=None,
    model_column="MODEL_DATA",
    interval_steps=1,
    size=1024,
    scale_arcsec=4.0,
    images=True,
    epsilon=1e-6,
    on_snapshot=None,
    log=None,
    gridder="wgrid",
    device="cpu",
    wstack=None,
    candidate_sigma=None,
    channels_out=None,
    weights="unit",
    polarization="I",
    allow_stale_model=False,
):
    """Light curves of `positions` ((name, ra_deg, dec_deg) tuples) in the
    residual of `field` (id or name). `model_column=None` uses the data
    column alone. `on_snapshot(k, image, header)` receives each snapshot
    image (for FITS output). A model the run directory shows to be stale
    (`model_provenance`, issue #213) is refused unless `allow_stale_model`.
    `channels_out` M adds the dynamic spectrum
    (`dynspec_*` arrays and `dynspec_groups`; research/ts-p2.md). Returns a
    dict: settings, intervals, positions
    and per-interval arrays. `wstack` (issue #217): the w-stacking
    snapshot's `layers`, `kernel` and `padding` (`wstack_settings`), for
    `gridder` "wstack" only."""
    ms = Path(ms)
    started = time.perf_counter()
    if isinstance(interval_steps, bool) or int(interval_steps) < 1:
        raise LightcurveError("interval steps must be at least one")
    size = _positive_int(size, "size")
    if isinstance(scale_arcsec, bool):
        raise LightcurveError(
            f"scale_arcsec {scale_arcsec!r}: give a positive finite number"
        )
    try:
        scale_f = float(scale_arcsec)
    except (TypeError, ValueError):
        raise LightcurveError(
            f"scale_arcsec {scale_arcsec!r}: give a positive finite number"
        ) from None
    if not math.isfinite(scale_f) or scale_f <= 0.0:
        raise LightcurveError(
            f"scale_arcsec {scale_arcsec!r}: give a positive finite number"
        )
    scale_arcsec = scale_f
    if candidate_sigma is not None:
        if not images:
            raise LightcurveError("candidates need the snapshots")
        if isinstance(candidate_sigma, bool):
            raise LightcurveError(
                f"candidate_sigma {candidate_sigma!r}: give a positive finite threshold"
            )
        try:
            csig = float(candidate_sigma)
        except (TypeError, ValueError):
            raise LightcurveError(
                f"candidate_sigma {candidate_sigma!r}: give a positive finite threshold"
            ) from None
        if not math.isfinite(csig) or csig <= 0.0:
            raise LightcurveError(
                f"candidate_sigma {candidate_sigma!r}: give a positive finite threshold"
            )
        candidate_sigma = csig
    if gridder == "wstack":  # issue #217: `wstack_settings` keys, or None
        wstack = wstack_settings(**(wstack or {}))
    if not positions:
        raise LightcurveError("at least one position is required")
    names = [p[0] for p in positions]
    if len(set(names)) != len(names):
        raise LightcurveError("position names must differ")
    field_id, field_name = _field_id(ms, field)
    _one_data_description(ms, field_id, field_name)
    column, model_column, weight_column = _columns(ms, column, model_column, weights)
    provenance = model_provenance(ms, field_id, model_column)
    if provenance["status"] == "stale":
        text = (
            f"{model_column} of field {field_name} does not hold the model of the "
            f"last image ({provenance['run_state']}): {provenance['why']}"
        )
        if not allow_stale_model:
            raise LightcurveError(
                text + "; image with image.write_model: true after the last "
                "stage, or pass --no-model; if MODEL_DATA was written outside the "
                "run since (gemclean, WSClean -predict), pass --allow-stale-model"
            )
        provenance["allowed"] = True
        if log:
            log(f"warning: {text}; subtracted anyway (--allow-stale-model)")
    if weights not in WEIGHTS:
        raise LightcurveError(f"weights must be one of {', '.join(WEIGHTS)}")
    if weights == "unit":
        weight_column = None
    if polarization not in POLARIZATIONS:
        raise LightcurveError(
            f"stokes must be one of {', '.join(POLARIZATIONS)}, not {polarization!r}"
        )
    freq, corr, centre = core_model.band(ms, field_id)
    groups = None if channels_out is None else channel_groups(freq, channels_out)
    if list(corr) != LINEAR:
        raise LightcurveError(
            f"CORR_TYPE {corr}: four linear correlations XX, XY, YX, YY required "
            "(MeerKAT)"
        )
    lm = np.array(
        [
            lm_from_radec(math.radians(ra), math.radians(dec), *centre)
            for _, ra, dec in positions
        ]
    )
    pixels = [pixel_of(x, y, size, scale_arcsec) for x, y in lm] if images else None
    rows = core_model.selected_rows(ms, field_id)
    if not len(rows):
        raise LightcurveError(f"no cross-correlation rows of field {field_name}")
    header = core_grid.wcs_header(centre, size, size, scale_arcsec, freq)
    if polarization == "V":
        header["CRVAL4"] = 4.0  # the FITS STOKES code of V (WSClean's too)
    out = {
        "schema": "rang.lightcurve",
        "version": 1,
        "ms": ms.as_posix(),
        "field": {"id": field_id, "name": field_name, "phase_dir_rad": list(centre)},
        "settings": {
            "column": column,
            "model_column": model_column,
            "weight_column": weight_column,
            "interval_steps": int(interval_steps),
            "images": bool(images),
            "size": int(size),
            "scale_arcsec": float(scale_arcsec),
            "epsilon": float(epsilon),
            "weighting": "natural",
            "polarization": polarization,
            "gridder": gridder,
            "device": device,
            # Issue #217: only where they differ from the defaults, so a
            # default run's summary is as before.
            **(
                {"wstack": wstack}
                if gridder == "wstack" and wstack and wstack != WSTACK_DEFAULTS
                else {}
            ),
            "candidate_sigma": candidate_sigma,
            "channels_out": None if groups is None else len(groups),
            "weights": weights,
        },
        "positions": [
            {
                "name": n,
                "ra_deg": ra,
                "dec_deg": dec,
                "l": float(lm[k, 0]),
                "m": float(lm[k, 1]),
                "pixel": None if not images or pixels[k] is None else pixels[k][:2],
                "pixel_offset_arcsec": None
                if not images or pixels[k] is None
                else pixels[k][2],
            }
            for k, (n, ra, dec) in enumerate(positions)
        ],
        "nchan": len(freq),
        "model_provenance": provenance,
    }
    if groups is not None:
        out["dynspec_groups"] = [
            {"group": g, "first_channel": a, "last_channel": b, "freq_hz": f}
            for g, (a, b, f) in enumerate(groups)
        ]
    with core_ms.open_table(ms) as t:
        ddid_all = np.asarray(t.getcol("DATA_DESC_ID"))
        bad_ddid_prefix = np.concatenate(
            [[0], np.cumsum(ddid_all != 0, dtype=np.int64)]
        )
        times = t.getcol_rows("TIME", rows)
        order = np.lexsort((rows, times))
        rows, times = rows[order], times[order]
        spans = intervals(times, int(interval_steps))
        out["intervals"] = len(spans)
        arrays = {
            key: []
            for key in (
                "time_mjd_s",
                "timesteps",
                "flux_jy",
                "flux_snapshot_jy",
                "sigma_meas_jy",
                "weight_sum",
                "samples",
                "rows",
                "outside_grid",
            )
        }
        if groups is not None:
            arrays.update(
                {"dynspec_flux_jy": [], "dynspec_weight_sum": [], "dynspec_samples": []}
            )
        seconds = {"read": 0.0, "dft": 0.0, "image": 0.0}
        found = []
        sels = []
        lo = 0
        for span in spans:
            hi = int(np.searchsorted(times, span[-1], side="right"))
            sels.append(np.sort(rows[lo:hi]))
            lo = hi
        for k, read_dt, uvw, vis, weight in _iter_interval_residuals(
            t,
            sels,
            bad_ddid_prefix,
            column,
            model_column,
            weight_column,
            len(freq),
            polarization,
        ):
            span = spans[k]
            sel = sels[k]
            t1 = time.perf_counter()
            if groups is None:
                flux, wsum, samples = dft(uvw, freq, vis, weight, lm)
            else:
                (flux, wsum, samples), (gflux, gw, gn) = dft_with_groups(
                    uvw, freq, vis, weight, lm, len(groups)
                )
                arrays["dynspec_flux_jy"].append(gflux.tolist())
                arrays["dynspec_weight_sum"].append(gw.tolist())
                arrays["dynspec_samples"].append(gn.tolist())
            t2 = time.perf_counter()
            snap_flux = [None] * len(positions)
            sigma = None
            if images:
                image = snapshot(
                    uvw,
                    freq,
                    vis,
                    weight,
                    size,
                    scale_arcsec,
                    epsilon,
                    gridder,
                    device,
                    wstack,
                )
                sigma = robust_sigma(image)
                if candidate_sigma is not None:
                    found.extend(
                        candidates(
                            image,
                            sigma,
                            candidate_sigma,
                            k,
                            float(np.mean(span)),
                            size,
                            scale_arcsec,
                            centre,
                        )
                    )
                snap_flux = [
                    None if p is None else float(image[p[1], p[0]]) for p in pixels
                ]
                if on_snapshot is not None:
                    on_snapshot(k, image, {**header, "DATE-OBS": _utc(span[0])})
            seconds["read"] += read_dt
            seconds["dft"] += t2 - t1
            seconds["image"] += time.perf_counter() - t2
            arrays["time_mjd_s"].append(float(np.mean(span)))
            arrays["timesteps"].append(len(span))
            arrays["flux_jy"].append([float(f) for f in flux])
            arrays["flux_snapshot_jy"].append(snap_flux)
            arrays["sigma_meas_jy"].append(sigma)
            arrays["weight_sum"].append(wsum)
            arrays["samples"].append(samples)
            arrays["rows"].append(len(sel))
            arrays["outside_grid"].append(
                outside_grid(uvw, freq, weight, scale_arcsec) if images else None
            )
            if log is not None and (k % 50 == 0 or k == len(spans) - 1):
                log(f"interval {k + 1}/{len(spans)}")
    out.update(arrays)
    if candidate_sigma is not None:
        if not images:
            raise LightcurveError("candidates need the snapshots")
        out["candidates"] = found
    beyond = sum(n or 0 for n in arrays["outside_grid"])
    out["outside_grid_total"] = beyond if images else None
    if beyond and log is not None:
        log(
            f"warning: {beyond} weighted samples lie beyond 1/(2 x {scale_arcsec} "
            "arcsec) in u or v; the snapshots include them (aliased, exact at pixel "
            "centres), WSClean -no-min-grid-resolution drops them: use a smaller "
            "--scale to match WSClean"
        )
    out["seconds"] = {**seconds, "total": time.perf_counter() - started}
    return out


def _utc(mjd_s):
    from datetime import datetime, timedelta, timezone

    epoch = datetime(1858, 11, 17, tzinfo=timezone.utc)
    when = epoch + timedelta(seconds=float(mjd_s))
    return when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]


def _cell(value):
    if value is None:
        return ""
    return repr(value) if isinstance(value, float) else value


def write_outputs(result, out_dir):
    """`lightcurve.json` and `lightcurve.csv` in `out_dir` (created)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "lightcurve.json").write_text(
        json.dumps(_finite_or_null(result), indent=1, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    if result.get("candidates") is not None:
        keys = ("interval", "time_mjd_s", "sign", "x", "y", "ra_deg", "dec_deg",
                "flux_jy", "snr")  # fmt: skip
        with open(out_dir / "candidates.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(keys)
            for c in result["candidates"]:
                writer.writerow([_cell(c[k]) for k in keys])
    if result.get("dynspec_groups") is not None:
        keys = ("interval", "time_mjd_s", "position", "group", "first_channel",
                "last_channel", "freq_hz", "flux_jy", "weight_sum", "samples")  # fmt: skip
        with open(out_dir / "dynspec.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(keys)
            for k in range(result["intervals"]):
                for s, pos in enumerate(result["positions"]):
                    for g in result["dynspec_groups"]:
                        j = g["group"]
                        writer.writerow(
                            [
                                k,
                                repr(result["time_mjd_s"][k]),
                                pos["name"],
                                j,
                                g["first_channel"],
                                g["last_channel"],
                                repr(g["freq_hz"]),
                                repr(float(result["dynspec_flux_jy"][k][s][j])),
                                repr(float(result["dynspec_weight_sum"][k][j])),
                                result["dynspec_samples"][k][j],
                            ]
                        )
    with open(out_dir / "lightcurve.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for k in range(result["intervals"]):
            for s, pos in enumerate(result["positions"]):
                pixel = pos["pixel"] or (None, None)
                writer.writerow(
                    [
                        k,
                        repr(result["time_mjd_s"][k]),
                        result["timesteps"][k],
                        pos["name"],
                        repr(pos["ra_deg"]),
                        repr(pos["dec_deg"]),
                        repr(result["flux_jy"][k][s]),
                        _cell(result["flux_snapshot_jy"][k][s]),
                        _cell(result["sigma_meas_jy"][k]),
                        _cell(pixel[0]),
                        _cell(pixel[1]),
                        _cell(pos["pixel_offset_arcsec"]),
                        repr(result["weight_sum"][k]),
                        result["samples"][k],
                        result["rows"][k],
                    ]
                )
    return out_dir
