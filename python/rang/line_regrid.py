# SPDX-License-Identifier: MIT
"""Step L6 (#204): Doppler regridding of a Measurement Set to BARY or LSRK
on an explicit channel grid, into a new MS (CASA `mstransform` regridms
parity; research/spectral-line-scope.md section 3, gate note
research/l1-line-gate.md).

For every row the input channel frequencies (TOPO) are moved to the output
frame by that row's factor f_frame / f_topo (`frame_factors`: astropy's
barycentric correction at the row's TIME for its field's phase centre,
seen from the array centre, plus the Sun's LSRK velocity for LSRK; the
convention of `calmodels.lsrk_over_topo`, 40 m/s from casacore in C7a).
Each output channel then takes the input channel nearest to it
(`nearest`, CARACal's default) or the linear interpolation of the two
around it (`linear`). Output channels outside the row's input band are
flagged with zero data and weight.

The output MS is new: the main table holds every row of the input with
DATA (from the chosen input column, CORRECTED_DATA by default, as
CARACal's `datacolumn: corrected`), FLAG and, where the input has them,
WEIGHT_SPECTRUM and SIGMA_SPECTRUM on the new grid (by CASA 6.7
mstransform's rule by default, `weights`); the other main columns
are copied and the subtables copied whole, with the spectral window
rewritten (CHAN_FREQ, CHAN_WIDTH, EFFECTIVE_BW, RESOLUTION, NUM_CHAN,
REF_FREQUENCY, TOTAL_BANDWIDTH, MEAS_FREQ_REF). Run the uv continuum fit
(`line uvcontsub`) before this step, on the topocentric channels, as
CARACal's mstransform does.

Clean-room from casadocs (mstransform) and CARACal 1.2.2's configuration
keys; no code read from either.
"""

import math
import re
import shutil
from pathlib import Path

import numpy as np

from . import core_ms, core_ms_write, line_fit, measures
from .formats import _aipsio, flagversions

C_LIGHT = 299792458.0
HI_REST_HZ = 1.420405752e9
# casacore MFrequency types (MEAS_FREQ_REF).
FRAME_CODES = {"LSRK": 1, "BARY": 3, "TOPO": 5}
SPECTRAL = ("DATA", "CORRECTED_DATA", "MODEL_DATA", "FLAG", "FLAG_CATEGORY")
SPECTRA = ("WEIGHT_SPECTRUM", "SIGMA_SPECTRUM")
# An output channel wider than this many input channels would need the
# input averaged first, which mstransform does and this step does not.
MAX_WIDTH_RATIO = 1.5


class RegridError(Exception):
    """The regrid refused to run: the message says why."""


# -- frames ------------------------------------------------------------------------


def frame_factors(times_s, ra_rad, dec_rad, itrf_xyz_m, frame):
    """f_frame / f_topo for a source at (ra, dec) (ICRS, rad) seen from
    `itrf_xyz_m` at MS TIMEs `times_s` (UTC seconds of MJD), as an array:
    1 - v / c with v the radial-velocity correction from the topocentric
    frame to `frame` (BARY: astropy's barycentric correction; LSRK: that
    plus the Sun's LSRK velocity projected on the source; TOPO: 1)."""
    times = np.atleast_1d(np.asarray(times_s, float))
    frame = frame.upper()
    if frame == "TOPO":
        return np.ones(times.shape)
    if frame not in FRAME_CODES:
        raise RegridError(f"frame {frame!r}: give BARY, LSRK or TOPO")
    units, _, _, SkyCoord, Time = measures._astropy()
    when = Time(times / measures.MJD_SECONDS, format="mjd", scale="utc")
    source = SkyCoord(ra_rad * units.rad, dec_rad * units.rad, frame="icrs")
    v = source.radial_velocity_correction(
        "barycentric", obstime=when, location=measures.location(itrf_xyz_m)
    ).to_value(units.m / units.s)
    v = np.asarray(v, float).reshape(times.shape)
    if frame == "LSRK":
        from astropy.coordinates import ICRS, LSRK

        kms, masyr = units.km / units.s, units.mas / units.yr
        at_rest = ICRS(
            ra=0 * units.deg, dec=0 * units.deg, distance=1 * units.pc,
            pm_ra_cosdec=0 * masyr, pm_dec=0 * masyr, radial_velocity=0 * kms,
        )  # fmt: skip
        sun = at_rest.transform_to(LSRK()).velocity.d_xyz.to_value(units.m / units.s)
        n = np.array(
            [np.cos(dec_rad) * np.cos(ra_rad), np.cos(dec_rad) * np.sin(ra_rad),
             np.sin(dec_rad)]
        )  # fmt: skip
        v = v + float(np.asarray(sun) @ n)
    return 1.0 - v / C_LIGHT


# -- weights ---------------------------------------------------------------------


def casa_sigma(weight):
    """SIGMA_SPECTRUM from a regridded WEIGHT_SPECTRUM as CASA 6.7
    mstransform writes it: 1 / sqrt(w), and -1 where w is 0 or less."""
    w = np.asarray(weight)
    good = w > 0
    out = np.where(good, 1 / np.sqrt(np.where(good, w, 1).astype(float)), -1.0)
    return out.astype(w.dtype)


def casa_row_weights(weight, sigma, flag):
    """WEIGHT and SIGMA per row and correlation from the regridded spectra
    as CASA 6.7 mstransform writes them: the means over the unflagged
    channels (over every channel where a correlation has none unflagged;
    that case is not read from CASA)."""
    keep = ~np.asarray(flag, bool)
    n = keep.sum(axis=1)
    all_flagged = n == 0
    out = []
    for values in (weight, sigma):
        v = np.asarray(values, float)
        mean_kept = (v * keep).sum(axis=1) / np.where(all_flagged, 1, n)
        out.append(np.where(all_flagged, v.mean(axis=1), mean_kept))
    return out[0], out[1]


# -- the output grid ------------------------------------------------------------


_QUANTITY = re.compile(r"\s*([-+0-9.eE]+)\s*([a-zA-Z/]*)\s*")
_FREQ_UNITS = {"": 1.0, "hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}
_VEL_UNITS = {"m/s": 1.0, "km/s": 1e3}


def _quantity(text):
    """(value in Hz or m/s, "freq" or "vel") of '1.42GHz', '26.1kHz',
    '-100km/s', or a bare number (Hz)."""
    m = _QUANTITY.fullmatch(str(text))
    if m is None:
        raise RegridError(f"cannot read {text!r}: give a number with Hz, MHz or km/s")
    value, unit = float(m.group(1)), m.group(2).lower()
    if unit in _FREQ_UNITS:
        return value * _FREQ_UNITS[unit], "freq"
    if unit in _VEL_UNITS:
        return value * _VEL_UNITS[unit], "vel"
    raise RegridError(
        f"unit {m.group(2)!r} in {text!r}: give Hz, kHz, MHz, GHz or km/s"
    )


def output_grid(nchan, start, width, restfreq_hz=HI_REST_HZ):
    """Output channel centres (Hz) of `nchan` channels from `start` by
    `width`, each a frequency ('1.41GHz') or a radio velocity ('-50km/s',
    f = restfreq (1 - v / c)); start and width must be of one kind. In
    velocity the channels follow the velocity, so frequency falls when the
    width is positive, as CASA orders them. Returns (centres, widths)."""
    nchan = int(nchan)
    if nchan < 1:
        raise RegridError(f"nchan {nchan}: give 1 or more")
    s, skind = _quantity(start)
    w, wkind = _quantity(width)
    if skind != wkind:
        raise RegridError("start and width must both be frequencies or velocities")
    if w == 0:
        raise RegridError("width 0")
    if skind == "vel":
        s = restfreq_hz * (1 - s / C_LIGHT)
        w = -restfreq_hz * w / C_LIGHT
    centres = s + w * np.arange(nchan)
    return centres, np.full(nchan, w)


# -- the MS ---------------------------------------------------------------------------


def _spw(ms):
    with core_ms.open_table(ms) as t:
        ddids = set()
        for start, n in flagversions.spans(t.nrows, 1 << 20):
            ddids.update(np.unique(t.getcol("DATA_DESC_ID", start, n)).tolist())
    with core_ms.open_table(Path(ms) / "DATA_DESCRIPTION") as dd:
        spw_of = dd.getcol("SPECTRAL_WINDOW_ID")
    spws = sorted({int(spw_of[d]) for d in ddids})
    if len(spws) != 1:
        raise RegridError(
            f"{ms} has rows in spectral windows {spws}; regrid one at a time "
            "(split one out first)"
        )
    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ", spws[0], 1)[0], float)
        width = np.asarray(sw.getcol("CHAN_WIDTH", spws[0], 1)[0], float)
        ref = int(sw.getcol("MEAS_FREQ_REF", spws[0], 1)[0])
    return spws[0], freq, width, ref


def _field_dirs(ms):
    with core_ms.open_table(Path(ms) / "FIELD") as f:
        d = np.asarray(f.getcol("PHASE_DIR"), float)
    return d.reshape(d.shape[0], -1, 2)[:, 0, :]


def _array_centre(ms):
    with core_ms.open_table(Path(ms) / "ANTENNA") as a:
        pos = np.asarray(a.getcol("POSITION"), float)
    if not np.isfinite(pos).all() or np.abs(pos).max() < 1e5:
        raise RegridError(f"{ms}: ANTENNA POSITION is not an ITRF position")
    return measures.array_centre(pos)


def row_factors(ms, frame):
    """f_frame / f_topo of every row of `ms` (TIME, the row's field)."""
    with core_ms.open_table(ms) as t:
        time = np.asarray(t.getcol("TIME"), float)
        field = np.asarray(t.getcol("FIELD_ID"), int)
    if frame.upper() == "TOPO":
        return np.ones(time.shape)
    dirs = _field_dirs(ms)
    centre = _array_centre(ms)
    out = np.empty(time.shape)
    for fid in np.unique(field):
        rows = field == fid
        times, back = np.unique(time[rows], return_inverse=True)
        ra, dec = dirs[fid]
        out[rows] = frame_factors(times, ra, dec, centre, frame)[back]
    return out


def first_row_factors(ms, factors):
    """Per row, the factor of the first row of that row's field: the frame
    factor CASA 6.7 mstransform puts in the weight's width ratio (gate L-1
    re-run, #204: with `field` selecting one field, CASA's ratio is that
    field's first row; it is the same row for a one-field MS)."""
    with core_ms.open_table(ms) as t:
        field = np.asarray(t.getcol("FIELD_ID"), int)
    out = np.empty(len(factors))
    for fid in np.unique(field):
        rows = np.flatnonzero(field == fid)
        out[rows] = factors[rows[0]]
    return out


def _rms_phase(factors, f_mid, k_mean, step, samples=2000):
    """The shift (in channels, in [-0.5, 0.5)) of a grid at the mean factor
    that minimises the mean squared offset of the rows' frame frequency at
    `f_mid` from the nearest channel centre (issue #539)."""
    k, count = np.unique(np.asarray(factors, float), return_counts=True)
    p = f_mid * (k - k_mean) / step
    phases = np.arange(samples) / samples - 0.5
    d = p[None, :] - phases[:, None]
    d = d - np.round(d)
    cost = (count[None, :] * d**2).sum(axis=1)
    return float(phases[int(np.argmin(cost))])


def common_grid(ms, frame, fields=None, align="extreme"):
    """CARACal's `changrid: auto` (mstransform doppler): the grid in `frame`
    that every row of `fields` (FIELD ids, default all) covers, one input
    channel narrower at each end for the Doppler shift's change during the
    observation, at the widest frame channel width. Returns (nchan, start,
    width) as strings with Hz, for `regrid`.

    `align="mean"` (issue #539, research/grid-align-539.md): the channels
    are placed at the input channels times the rows' mean factor (step: the
    widest input width times that factor), the ones inside the `extreme`
    grid's span, so a nearest regrid's frame offsets average to zero over
    the track instead of lying in [-drift, 0]. `align="rms"` (post hoc,
    section 5 of that note): the same, shifted by the fraction of a channel
    that makes the rows' mean squared offset from their nearest channel
    centre (at mid-band) least."""
    if align not in ("extreme", "mean", "rms"):
        raise RegridError(f"grid alignment {align!r}: extreme, mean or rms")
    _, freq, width, ref = _spw(ms)
    if ref != FRAME_CODES["TOPO"]:
        raise RegridError(f"{ms}: changrid auto needs TOPO input (frame code {ref})")
    factors = row_factors(ms, frame)
    if fields is not None:
        with core_ms.open_table(ms) as t:
            keep = np.isin(np.asarray(t.getcol("FIELD_ID"), int), list(fields))
        if not keep.any():
            raise RegridError(f"{ms}: no rows of fields {sorted(fields)}")
        factors = factors[keep]
    lo_k, hi_k = float(factors.min()), float(factors.max())
    step = float(np.abs(width).max()) * hi_k
    if freq[-1] >= freq[0]:
        first = freq[0] * hi_k + step
        last = freq[-1] * lo_k - step
        sign = 1.0
    else:
        first = freq[0] * lo_k - step
        last = freq[-1] * hi_k + step
        sign = -1.0
    if align in ("mean", "rms"):
        k_mean = float(factors.mean())
        step = float(np.abs(width).max()) * k_mean
        base = freq[0] * k_mean
        if align == "rms":
            base += _rms_phase(factors, freq[len(freq) // 2], k_mean, step) * step
        m = math.ceil((first - base) * sign / step - 1e-9)
        m_last = math.floor((last - base) * sign / step + 1e-9)
        first = base + sign * m * step
        nchan = m_last - m + 1
    else:
        nchan = int(np.floor((last - first) * sign / step)) + 1
    if nchan < 1:
        raise RegridError(f"{ms}: the Doppler shift leaves no common channel")
    return str(nchan), f"{first:.3f}Hz", f"{sign * step:.3f}Hz"


DOPPLER_MAGIC = b"RANGDPF1"


def write_doppler_factors(ms, out, frame="BARY", fields=None, align="extreme"):
    """The sidecar `gemclean -doppler-factors` reads (issue #226,
    research/gridder-doppler-226.md): the magic, the row count (u64), the
    frame name in 8 bytes and `row_factors` (f64, one per MS row), little
    endian. Returns a summary with the common grid in the frame
    (`common_grid`) as gemclean's `-doppler-grid START WIDTH N`, channels
    ascending."""
    frame = frame.upper()
    if frame not in ("BARY", "LSRK"):
        raise RegridError(f"frame {frame!r}: give BARY or LSRK")
    factors = np.asarray(row_factors(ms, frame), "<f8")
    with open(out, "wb") as f:
        f.write(DOPPLER_MAGIC)
        f.write(np.uint64(factors.size).astype("<u8").tobytes())
        f.write(frame.ljust(8).encode("ascii"))
        f.write(factors.tobytes())
    nchan, start, width = common_grid(ms, frame, fields, align)
    n = int(nchan)
    start, width = _quantity(start)[0], _quantity(width)[0]
    if width < 0:
        start, width = start + (n - 1) * width, -width
    return {
        "factors": str(out),
        "frame": frame,
        "rows": int(factors.size),
        "factor_min": float(factors.min()) if factors.size else None,
        "factor_max": float(factors.max()) if factors.size else None,
        "grid": {"start_hz": start, "width_hz": width, "nchan": n},
        "gemclean": f"-doppler-factors {out} -doppler-grid {start:.3f} {width:.3f} {n}",
    }


def _main_layout(ms, nout, ncorr, data_columns, spectra):
    desc, dminfo = [], {}
    tile_rows = max(1, 32768 // max(1, nout * ncorr))
    names = [*data_columns, *spectra, "FLAG"]
    for i, name in enumerate(names):
        if name == "FLAG":
            desc.append(
                core_ms_write.makearrcoldesc("FLAG", False, shape=[nout, ncorr])
            )
        else:
            spectrum = name in SPECTRA
            desc.append(
                core_ms_write.makearrcoldesc(
                    name,
                    0.0 if spectrum else 0j,
                    shape=[nout, ncorr],
                    valuetype="float" if spectrum else "complex",
                )
            )
        dminfo[f"*{i + 1}"] = {
            "TYPE": "TiledColumnStMan",
            "NAME": "Tiled" + "".join(p.capitalize() for p in name.lower().split("_")),
            "COLUMNS": [name],
            "SPEC": {"DEFAULTTILESHAPE": [ncorr, nout, tile_rows]},
        }
    return desc, dminfo


def _copy_subtables(ms, out, t):
    """Every subtable of `ms` copied whole over the defaults in `out`, and
    linked from the main table."""
    keywords = _aipsio.table_keywords(ms)
    for name, value in keywords.items():
        if isinstance(value, str) and value.startswith("Table: "):
            src = Path(ms) / name
            if not (src / "table.dat").is_file():
                continue
            dst = Path(out) / name
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
            t.putkeyword(name, f"Table: {dst}")


def _write_spw(out, spw, centres, widths, frame):
    with core_ms_write.open_table(Path(out) / "SPECTRAL_WINDOW", readonly=False) as s:
        n = len(centres)
        s.putcell("CHAN_FREQ", spw, np.asarray(centres, float))
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            values = widths if col == "CHAN_WIDTH" else np.abs(widths)
            s.putcell(col, spw, np.asarray(values, float))
        s.putcell("NUM_CHAN", spw, np.int32(n))
        s.putcell("REF_FREQUENCY", spw, float(centres[0]))
        s.putcell("TOTAL_BANDWIDTH", spw, float(np.abs(widths).sum()))
        s.putcell("MEAS_FREQ_REF", spw, np.int32(FRAME_CODES[frame]))
        s.flush()


def regrid(
    ms,
    out,
    frame="BARY",
    nchan=None,
    start=None,
    width=None,
    restfreq_hz=HI_REST_HZ,
    interpolation="nearest",
    datacolumn="corrected",
    weights="casa",
    chunk_rows=None,
    overwrite=False,
    log=None,
    prepare=None,
):
    """Regrid `ms` to `frame` into the new MS `out` (see the module
    docstring). The grid is `nchan` channels from `start` by `width`
    (`output_grid`); when all three are None it is the input grid moved to
    the frame at the first row's time (start = f_0 × factor, the input
    width and count), CASA's default; explicit grids are what gate L-1
    compares. `datacolumn`: "corrected" (CORRECTED_DATA, else DATA, into
    DATA), "data" (DATA into DATA) or "all" (DATA, CORRECTED_DATA and
    MODEL_DATA, each where present). `weights`: "casa" (CASA 6.7
    mstransform's rule, read at gate L-1: WEIGHT_SPECTRUM picked (nearest)
    or interpolated as the data (linear), times the output channel width
    over the input width in the frame; SIGMA_SPECTRUM 1 / sqrt(weight), -1
    where the weight is 0; WEIGHT and SIGMA the means over unflagged
    channels; the frame factor of the ratio is that of the first row of
    the row's field) or "propagated" (the picked weight, or the inverse of the
    propagated variance of the two-channel combination; WEIGHT and SIGMA
    copied). `prepare(table, lo, n)` (issue #221, `line.one_pass`), with
    `datacolumn` "corrected" or "data": the chunk's data column (`"data"`)
    and, where it gives them, FLAG and FLAG_ROW as the regrid is to read
    them, in place of the input's. Returns a summary dict."""

    def say(text):
        if log is not None:
            log(f"line regrid: {text}")

    ms, out = Path(ms), Path(out)
    frame = frame.upper()
    if frame not in FRAME_CODES:
        raise RegridError(f"frame {frame!r}: give BARY, LSRK or TOPO")
    if interpolation not in ("nearest", "linear"):
        raise RegridError(f"interpolation {interpolation!r}: nearest or linear")
    if weights not in ("casa", "propagated"):
        raise RegridError(f"weights {weights!r}: casa or propagated")
    if out.exists():
        if not overwrite:
            raise RegridError(f"{out} exists; remove it or pass overwrite")
        shutil.rmtree(out)
    if out.resolve() == ms.resolve():
        raise RegridError("the output MS must differ from the input")
    spw, freq_in, width_in, ref = _spw(ms)
    if ref not in (FRAME_CODES["TOPO"], FRAME_CODES[frame]):
        raise RegridError(
            f"{ms}: spectral window {spw} is in frame code {ref}; regrid takes TOPO "
            f"data (or data already in {frame})"
        )
    with core_ms.open_table(ms) as t:
        nrows = t.nrows
        incols = list(t.columns)
        sample = t.getcol("FLAG", 0, 1)
    ncorr = sample.shape[2]
    if datacolumn == "corrected":
        source = "CORRECTED_DATA" if "CORRECTED_DATA" in incols else "DATA"
        data_map = {"DATA": source}
    elif datacolumn == "data":
        data_map = {"DATA": "DATA"}
    elif datacolumn == "all":
        data_map = {
            c: c for c in ("DATA", "CORRECTED_DATA", "MODEL_DATA") if c in incols
        }
    else:
        raise RegridError(f"datacolumn {datacolumn!r}: corrected, data or all")
    if prepare is not None and datacolumn == "all":
        raise RegridError("prepare takes one data column: corrected or data")
    spectra = [c for c in SPECTRA if c in incols]
    factors = row_factors(ms, frame if ref == FRAME_CODES["TOPO"] else "TOPO")
    ref_factors = first_row_factors(ms, factors)
    if nchan is None and start is None and width is None:
        centres = freq_in * factors[0]
        widths = width_in.copy()
    elif None in (nchan, start, width):
        raise RegridError("give nchan, start and width together (or none of them)")
    else:
        centres, widths = output_grid(nchan, start, width, restfreq_hz)
    ratio = float(np.abs(widths).max() / np.abs(width_in).min())
    if ratio > MAX_WIDTH_RATIO:
        raise RegridError(
            f"output channels are {ratio:.2f} input channels wide; above "
            f"{MAX_WIDTH_RATIO} the input must be averaged first (not done here: "
            "average with CASA mstransform chanaverage, or choose a narrower width)"
        )
    nout = len(centres)
    say(f"{nrows} rows, {len(freq_in)} -> {nout} channels, {frame}, {interpolation}")
    desc, dminfo = _main_layout(ms, nout, ncorr, list(data_map), spectra)
    copied = []
    with core_ms_write.default_ms(str(out), desc, dminfo) as t:
        _copy_subtables(ms, out, t)
        t.addrows(nrows)
        outcols = set(t.colnames())
        skip = set(SPECTRAL) | set(SPECTRA)
        copied = [c for c in incols if c in outcols and c not in skip]
        dropped = [c for c in incols if c not in outcols and c not in skip]
        rows_per = chunk_rows or max(
            64, (64 << 20) // max(1, 8 * max(nout, len(freq_in)) * ncorr * 3)
        )
        with core_ms.open_table(ms) as src:
            for lo, n in flagversions.spans(nrows, rows_per):
                k = factors[lo : lo + n]
                k_ref = ref_factors[lo : lo + n]
                if interpolation == "nearest":
                    picks, inside = line_fit.nearest_picks(
                        freq_in, width_in, k, centres
                    )
                else:
                    a, b, tw, inside = line_fit.linear_picks(freq_in, k, centres)
                given = prepare(src, lo, n) if prepare is not None else {}
                flag = np.asarray(
                    given["FLAG"] if "FLAG" in given else src.getcol("FLAG", lo, n),
                    bool,
                )
                for name, column in data_map.items():
                    values = given["data"] if given else src.getcol(column, lo, n)
                    if interpolation == "nearest":
                        new = line_fit.regrid_nearest(values, picks, inside, 0)
                    else:
                        new = line_fit.regrid_linear(values, a, b, tw, inside)
                    t.putcol(name, new, lo)
                if interpolation == "nearest":
                    new_flag = line_fit.regrid_nearest(flag, picks, inside, True)
                else:
                    new_flag = line_fit.regrid_linear_flag(flag, a, b, tw, inside)
                t.putcol("FLAG", new_flag, lo)
                if weights == "casa" and "WEIGHT_SPECTRUM" in spectra:
                    w = src.getcol("WEIGHT_SPECTRUM", lo, n)
                    if interpolation == "nearest":
                        new = line_fit.regrid_nearest(w, picks, inside, 0).astype(float)
                        r = line_fit.width_ratio(widths, width_in, k_ref, picks)
                    else:
                        new = line_fit.regrid_linear_weight_casa(w, a, b, tw, inside)
                        r = line_fit.width_ratio(widths, width_in, k_ref, a, b, tw)
                    new_w = (new * r[:, :, None]).astype(w.dtype)
                    t.putcol("WEIGHT_SPECTRUM", new_w, lo)
                    new_s = casa_sigma(new_w)
                    if "SIGMA_SPECTRUM" in spectra:
                        t.putcol("SIGMA_SPECTRUM", new_s, lo)
                    rows_w, rows_s = casa_row_weights(new_w, new_s, new_flag)
                    row_cols = {"WEIGHT": rows_w, "SIGMA": rows_s}
                else:
                    row_cols = {}
                    for name in spectra:
                        values = src.getcol(name, lo, n)
                        if interpolation == "nearest":
                            new = line_fit.regrid_nearest(values, picks, inside, 0)
                        elif name == "WEIGHT_SPECTRUM":
                            new = line_fit.regrid_linear_weight(
                                values, a, b, tw, inside
                            )
                        else:  # SIGMA_SPECTRUM from the propagated weight
                            w = line_fit.regrid_linear_weight(
                                1 / np.where(values > 0, values, np.inf) ** 2,
                                a, b, tw, inside,
                            )  # fmt: skip
                            new = np.where(w > 0, 1 / np.sqrt(np.where(w > 0, w, 1)), 0)
                            new = new.astype(values.dtype)
                        t.putcol(name, new, lo)
                for name in copied:
                    values = given.get(name)
                    if values is None:
                        values = src.getcol(name, lo, n)
                    if name == "FLAG_ROW":
                        values = np.asarray(values, bool) | new_flag.reshape(n, -1).all(
                            axis=1
                        )
                    elif name in row_cols:
                        values = row_cols[name].astype(np.asarray(values).dtype)
                    t.putcol(name, values, lo)
                t.flush()
        t.putkeyword(
            "RANG_REGRID",
            {
                "source": str(ms.resolve()),
                "frame": frame,
                "interpolation": interpolation,
                "restfreq_hz": float(restfreq_hz),
                "datacolumn": datacolumn,
                "weights": weights,
            },
        )
        t.flush()
    _write_spw(out, spw, centres, widths, frame)
    if dropped:
        say(f"main-table columns not copied: {', '.join(dropped)}")
    say(f"wrote {out}")
    return {
        "rows": int(nrows),
        "nchan_in": len(freq_in),
        "nchan_out": int(nout),
        "frame": frame,
        "interpolation": interpolation,
        "factor_min": float(factors.min()),
        "factor_max": float(factors.max()),
        "columns": {k: v for k, v in data_map.items()},
        "weights": weights,
        "dropped": dropped,
    }
