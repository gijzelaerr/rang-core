# SPDX-License-Identifier: GPL-3.0-or-later
# Follows CASA's C++ source in part, and casacore's measures
# (`MCDirection.cc`, `MeasMath.cc`, `MeasTable.cc`, `MSDerivedValues.cc`) in
# `parallactic_angle_casa` (Copyright (C) Associated Universities, Inc.
# Washington DC, USA; (L)GPL version 2 or later): notices in
# THIRD-PARTY-NOTICES.txt.
"""The polarisation terms Gpol, KCROSS, Xf and Df with the parallactic angle
P (task C6, research/c6-polterms.md; C1 terms T6 and T8 to T11,
research/c1-calibration-chain.md).

CARACal's strategy 1 (`polcal_worker.py` at 8f7bb363, C1 steps 12 to 15),
each term a library function on one field of a one-window MS, solved with
earlier tables pre-applied as CASA does (`VisEquation::collapse2`: tables of
a lower VisCal type correct the data, the others corrupt the model; P,
type 7, always corrupts the model, first):

- `gpol(...)`: `gaincal(gaintype='G', calmode='p', parang=True)`, i.e.
  `snel.cal_gain.gaincal` with the P-rotated model;
- `kcross(...)`: `gaincal(gaintype='KCROSS', parang=True)`, CASA's FFT
  estimator (`core/src/cal/crosshand.rs`); a `Kcross Jones` table;
- `xf(...)`: `polcal(poltype='Xf')`, CASA's closed form
  (`crosshand.rs`); an `Xf Jones` table with `ANTENNA2 = -1`;
- `df(...)`: `polcal(poltype='Df')`, the linearised leakage by weighted
  least squares (`core/src/cal/leakage.rs`) with CASA's subtractive
  reference; a `Df Jones` table; `clip_df` is CARACal's
  `flagdata(mode='clip', clipminmax=[-0.6, 0.6])` on it.

`parallactic_angles(...)` gives per row the angle `a = q + RECEPTOR_ANGLE`
of both antennas in the chosen frame, `rotate(...)` applies P in the Rust
kernel (`core/src/cal/parang.rs`), and `apply(...)` corrects or corrupts
by tables (`snel.cal_apply`) and P in CASA's order, with P's flags
`spread_flags` (CASA's general-Jones rule: any flagged correlation of a cell
flags all four; task df-flag-rule, research/p-flag-spread.md).

**The parallactic-angle frame (provisional, owner decision; A1 section 7.2):**
`frame='casa'` (the default) is the hour-angle formula on astropy's apparent
(TETE) place with apparent sidereal time and each antenna's **geocentric**
latitude, from apparent north, which A1 measured to reproduce CASA
6.7.6.14's `parang=True` to a few 1e-4 degrees; `frame='rang'` is
`snel.measures.parallactic_angle` (geodetic, ICRS north), snelkat's frozen
convention before this task. They differ by up to about 0.5 degrees near
the zenith.

`snel calibrate` runs these terms from its polcal section through
`snel.cal_chain.run`, and `snel apply` applies P with
`snel.applycal.applycal(parang=True)` (task C6w, research/c6w-polwire.md);
the polarised calibrator models are `snel.calmodels.NRAO_XCAL`.

Issue #97 (research/polcal-strategies-97.md): `df(poltype='Dflls')` writes
CASA's `DfLLS Jones` (the same least-squares solve; applied as a general
Jones by its full inverse), with `refant=None` for no reference on a
polarised calibrator, and `xfparang_qu(...)` is `polcal(poltype=
'Xfparang+QU')`: the cross-hand phase per channel and the calibrator's
fractional Q, U from its parallactic-angle coverage.

`polfromgain(...)` is CASA's polfromgain (Q, U from a G table's gain
ratios). Not here: several windows, and
`preavg` (snelkat solves the cells; for a model constant over the interval
the least-squares answer is the same, see the note).
"""

import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import cal_apply, cal_gain, cal_select, core_ms, core_profile, core_writeback
from .formats import caltable

FRAMES = ("casa", "rang")
MJD_SECONDS = 86400.0


# -- the parallactic angle --------------------------------------------------


_C_LIGHT = 299792458.0
_ARCSEC = np.pi / 180.0 / 3600.0


def _pa_formula(h, d, phi):
    return np.arctan2(np.sin(h), np.tan(phi) * np.cos(d) - np.sin(d) * np.cos(h))


def _elementary(axis, angle):
    """casacore's RotMatrix(Euler(angle, axis)) per element of `angle`."""
    c, s = np.cos(angle), np.sin(angle)
    m = np.zeros(np.shape(angle) + (3, 3))
    i, j = [(1, 2), (2, 0), (0, 1)][axis - 1]
    m[..., axis - 1, axis - 1] = 1.0
    m[..., i, i] = c
    m[..., j, j] = c
    m[..., i, j] = s
    m[..., j, i] = -s
    return m


def parallactic_angle_casa(times_mjd_s, ra_rad, dec_rad, itrf_xyz_m):
    """casacore's parallactic angle (`MSDerivedValues::parAngle`, which CASA's
    `applycal(parang=True)` applies) of the J2000 direction (ra, dec) at an
    antenna's ITRF position, from astropy and erfa (research/e2b-misses.md
    9.15): the geocentric apparent place on casacore's IAU 1976/1980
    equator and equinox, casacore's apparent sidereal time (`gst94`), its
    TOPO -> HADEC step (a shift of g2 = 2 pi R / day / c towards the zenith,
    then polar motion), and the hour-angle formula with the geocentric
    latitude. Matches casacore within 2e-7 rad (`tests/data/pa_casacore.json`)."""
    return _casa_at(_casa_sky(times_mjd_s, ra_rad, dec_rad), itrf_xyz_m)


def _casa_sky(times_mjd_s, ra_rad, dec_rad):
    """The antenna-independent part of `parallactic_angle_casa`: the apparent
    place, sidereal time, the zenith shift's time factor and polar motion at
    `times_mjd_s`, computed once for every antenna (issue #450: one astropy
    transform per field instead of one per antenna; `_casa_at` does the
    same arithmetic on the same arrays, so the angles keep their bits)."""
    import erfa
    from astropy import units
    from astropy.coordinates import TETE, SkyCoord
    from astropy.time import Time
    from astropy.utils import iers

    iers.conf.auto_download = False
    times = np.atleast_1d(np.asarray(times_mjd_s, float))
    when = Time(times / MJD_SECONDS, format="mjd", scale="utc")
    # 1. geocentric apparent place, IAU 2006/2000A -> casacore's 1976/1980
    app = SkyCoord(ra_rad * units.rad, dec_rad * units.rad, frame="icrs").transform_to(
        TETE(obstime=when)
    )
    a, d = app.ra.rad, app.dec.rad
    v = np.stack([np.cos(d) * np.cos(a), np.cos(d) * np.sin(a), np.sin(d)], -1)
    tt = when.tt
    m = erfa.pnm80(tt.jd1, tt.jd2) @ np.swapaxes(erfa.pnm06a(tt.jd1, tt.jd2), -1, -2)
    v = np.einsum("...ij,...j->...i", m, v)
    # 2. casacore's apparent sidereal time (Greenwich; the longitude per antenna)
    ut1 = when.ut1
    gst = erfa.gst94(ut1.jd1, ut1.jd2)
    t_cen = (tt.mjd - 51544.5) / 36525.0
    ut_to_st = 1.002737909350795 + (5.9006e-11 - 5.9e-15 * t_cen) * t_cen
    xp, yp = iers.earth_orientation_table.get().pm_xy(when)
    xp = np.atleast_1d(xp.to_value(units.arcsec))
    yp = np.atleast_1d(yp.to_value(units.arcsec))
    return {
        "v": v,
        "gst": gst,
        "ut_to_st": ut_to_st,
        "pm_y": _elementary(1, -yp * _ARCSEC),
        "pm_x": _elementary(2, -xp * _ARCSEC),
    }


def _casa_at(sky, itrf_xyz_m):
    """`parallactic_angle_casa` at one antenna from `_casa_sky`'s part."""
    x, y, z = (float(v) for v in itrf_xyz_m)
    last = sky["gst"] + np.arctan2(y, x)
    # 3. casacore's TOPO -> HADEC: zenith shift, then polar motion
    phi = np.arctan2(z, np.hypot(x, y))
    g2 = (
        2.0
        * np.pi
        * float(np.sqrt(x * x + y * y + z * z))
        / 86400.0
        * sky["ut_to_st"]
        / _C_LIGHT
    )
    zen = np.stack(
        [
            np.cos(phi) * np.cos(last),
            np.cos(phi) * np.sin(last),
            np.full_like(last, np.sin(phi)),
        ],
        -1,
    )
    v = sky["v"] + g2[..., None] * zen
    v = v / np.linalg.norm(v, axis=-1, keepdims=True)
    rot = _elementary(3, last) @ sky["pm_y"] @ sky["pm_x"]
    w = np.einsum("...ij,...j->...i", rot, v)
    h = np.arctan2(-w[..., 1], w[..., 0])
    dd = np.arcsin(np.clip(w[..., 2], -1.0, 1.0))
    # 4. the hour-angle formula, geocentric latitude
    return _pa_formula(h, dd, phi)


def parallactic_angle_tete(times_mjd_s, ra_rad, dec_rad, itrf_xyz_m):
    """The earlier CASA-frame angle (A1 section 7.2, `simtruth`'s frozen
    CASA-frame truth): the hour-angle formula on astropy's apparent (TETE)
    place at the antenna, apparent sidereal time, the geocentric latitude.
    It differs from casacore's by up to about 7e-6 rad (research/e2b-misses.md
    9.8, 9.14)."""
    from astropy import units
    from astropy.coordinates import TETE, EarthLocation, SkyCoord
    from astropy.time import Time
    from astropy.utils import iers

    iers.conf.auto_download = False
    times = np.atleast_1d(np.asarray(times_mjd_s, float))
    x, y, z = (float(v) for v in itrf_xyz_m)
    when = Time(times / MJD_SECONDS, format="mjd", scale="utc")
    loc = EarthLocation.from_geocentric(x, y, z, unit=units.m)
    app = SkyCoord(ra_rad * units.rad, dec_rad * units.rad, frame="icrs").transform_to(
        TETE(obstime=when, location=loc)
    )
    h = when.sidereal_time("apparent", longitude=loc.lon).rad - app.ra.rad
    phi = np.arctan2(z, np.hypot(x, y))
    d = app.dec.rad
    return np.arctan2(np.sin(h), np.tan(phi) * np.cos(d) - np.sin(d) * np.cos(h))


def parallactic_angle(times_mjd_s, ra_rad, dec_rad, itrf_xyz_m, frame="casa"):
    """The parallactic angle q (rad) of one antenna at each time."""
    if frame == "casa":
        return parallactic_angle_casa(times_mjd_s, ra_rad, dec_rad, itrf_xyz_m)
    if frame == "rang":
        from . import measures

        return measures.parallactic_angle(times_mjd_s, ra_rad, dec_rad, itrf_xyz_m)
    raise ValueError(f"frame must be one of {FRAMES}")


LINEAR_FEEDS = ("X", "Y")


def feed_types(ms):
    """FEED POLARIZATION_TYPE per row as a tuple (None for a row without
    one), or None when FEED has no such column."""
    with core_ms.open_table(Path(ms) / "FEED") as t:
        if "POLARIZATION_TYPE" not in t.columns:
            return None
        return _cells(t, "POLARIZATION_TYPE")


def _cells(table, name):
    """Each row of a 1-D string-array column as a tuple, None for an
    undefined cell: one read, or row by row when cells are undefined or
    differ in shape. A defined cell that cannot be read is an error that
    names its row (#646)."""
    try:
        return [tuple(r) for r in table.getcol(name).tolist()]
    except OSError:
        out = []
        for row in range(table.nrows):
            cell = core_ms.read_array(
                table.path, table.getcol, name, row, 1, allow_undefined=True
            )
            out.append(None if cell is None else tuple(cell[0].tolist()))
        return out


def receptor_angles(ms):
    """FEED RECEPTOR_ANGLE of the first receptor per antenna (rad); CASA's
    P for linear feeds uses `q + RECEPTOR_ANGLE[0]` (A1 section 2.1), so a
    FEED whose POLARIZATION_TYPE is not X, Y is refused
    (research/feed-poltype-read.md)."""
    types = feed_types(ms) or []
    # Rows without a value, or with empty strings only, are not checked.
    other = sorted({p for p in types if p and any(p) and p != LINEAR_FEEDS})
    if other:
        raise ValueError(
            f"{ms}: FEED POLARIZATION_TYPE {[list(p) for p in other]}; P is "
            "implemented for MeerKAT's linear feeds (X, Y) only "
            "(research/meerkat-scope.md)"
        )
    with core_ms.open_table(Path(ms) / "ANTENNA") as t:
        nant = len(t.getcol("NAME"))
    with core_ms.open_table(Path(ms) / "FEED") as t:
        ant = np.asarray(t.getcol("ANTENNA_ID"))
        ang = np.asarray(t.getcol("RECEPTOR_ANGLE"), float)
    out = np.full(nant, np.nan)
    for a, row in zip(ant, ang):
        if np.isnan(out[a]):
            out[a] = row[0]
    if np.isnan(out).any():
        raise ValueError("FEED has no row for some antennas")
    return out


def row_angles(
    ms, time, antenna1, antenna2, field_id, frame="casa", receptor_angle=None
):
    """Per row the angles `a_p`, `a_q` (rad) of P for ANTENNA1 and ANTENNA2:
    the parallactic angle of field `field_id`'s PHASE_DIR at each antenna and
    time, plus the antenna's receptor angle. `receptor_angle` (rad; task
    C6w) replaces FEED's RECEPTOR_ANGLE for every antenna, in memory, as
    CARACal's `feed_angle_rotation` sets it on both receptors of a copy."""
    table = angle_table(ms, time, antenna1, antenna2, field_id, frame, receptor_angle)
    return table_angles(table, time, antenna1, antenna2)


def angle_table(
    ms, time, antenna1, antenna2, field_id, frame="casa", receptor_angle=None
):
    """`row_angles`' angles per unique time and antenna (task W3b): `(times,
    q)` with `q[t, a]` the angle of antenna `a` (0 for antennas in neither
    column) at `times[t]`, the unique values of `time`. `table_angles`
    looks rows up in it, so no per-row array of a field is needed."""
    time = np.asarray(time, float)
    used = np.union1d(np.asarray(antenna1, np.int64), np.asarray(antenna2, np.int64))
    return angle_table_at(ms, np.unique(time), used, field_id, frame, receptor_angle)


def angle_table_at(ms, times, used, field_id, frame="casa", receptor_angle=None):
    """`angle_table` from the sorted unique `times` and the antennas `used`
    (task W3b: `snel.applycal` collects them chunk by chunk)."""
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        xyz = np.asarray(t.getcol("POSITION"), float)
    with core_ms.open_table(ms / "FIELD") as t:
        # This field's cell only: another's may be unwritten (#671).
        ra, dec = np.reshape(t.getcol("PHASE_DIR", int(field_id), 1), -1)[:2]
    recept = receptor_angles(ms)
    if receptor_angle is not None:
        recept = np.full(len(recept), float(receptor_angle))
    times = np.asarray(times, float)
    q = np.zeros((len(times), len(xyz)))
    used = np.asarray(used, np.int64)
    if frame == "casa" and len(used):
        sky = _casa_sky(times, ra, dec)  # once for every antenna (issue #450)
        for a in used:
            q[:, a] = _casa_at(sky, xyz[a]) + recept[a]
        return times, q
    for a in used:
        q[:, a] = parallactic_angle(times, ra, dec, xyz[a], frame) + recept[a]
    return times, q


def table_angles(table, time, antenna1, antenna2):
    """The angles `(a_p, a_q)` of rows from an `angle_table`."""
    times, q = table
    tindex = np.searchsorted(times, np.asarray(time, float))
    a1 = np.asarray(antenna1, np.int64)
    a2 = np.asarray(antenna2, np.int64)
    return q[tindex, a1], q[tindex, a2]


def _ext():
    from snel import core

    return core.extension()


def rotate(data, angle_p, angle_q, inverse=False):
    """P on visibilities `(row, chan, 4)`: `P_p V P_q^T` (corrupt), or the
    inverse (`inverse=True`, correct); returns complex64."""
    data = np.ascontiguousarray(data, np.complex64)
    if data.ndim != 3 or data.shape[2] != 4:
        raise ValueError("data must be (row, chan, 4)")
    out = np.empty_like(data)
    _ext().cal_parang_rotate(
        data.shape[0],
        data.shape[1],
        data.view(np.float32).reshape(-1),
        np.ascontiguousarray(angle_p, np.float64),
        np.ascontiguousarray(angle_q, np.float64),
        bool(inverse),
        out.view(np.float32).reshape(-1),
    )
    return out


P_FLAG_RULES = ("spread", "none")


def spread_flags(flag, mode="spread"):
    """P's flags (task df-flag-rule, research/p-flag-spread.md). For linear
    feeds CASA's `PJones` is a general Jones matrix (`StandardVisCal.cc`,
    `syncMeta2`), applied after B, K, G, J, D, X and C, and the general
    `Jones::flagRight` then `flagLeft` (`Jones.cc`) flag every correlation
    of a cell when any one of them is flagged: so an XY flagged by a bad
    leakage flags XX and YY too. That is also what the values need: P
    rotates XX out of all four correlations. `mode='spread'` copies that
    rule on `flag` `(..., 4)`; `none` returns it unchanged."""
    if mode not in P_FLAG_RULES:
        raise ValueError(f"parang_flags {mode!r}: use one of {P_FLAG_RULES}")
    flag = np.asarray(flag, bool)
    if mode == "none":
        return flag
    return np.broadcast_to(flag.any(axis=-1, keepdims=True), flag.shape).copy()


def apply(
    data,
    flag,
    time,
    antenna1,
    antenna2,
    frequencies,
    tables,
    *,
    angles=None,
    direction="correct",
    interp="linear",
    field_id=0,
    nant=None,
    table_fields=None,
    parang_flags="spread",
):
    """Correct (or corrupt) by `tables` and, when `angles` (`(a_p, a_q)` per
    row) are given, by P in CASA's order: P is applied last when correcting
    and first when corrupting. P's flags follow `parang_flags`
    (`spread_flags`): `spread` (CASA's rule, the default) flags all four
    correlations of a cell with any correlation flagged after the tables,
    `none` leaves the flags as the tables set them. Flags are computed in
    correct order for both directions, so `corrupt` flags the cells
    `correct` does."""
    if parang_flags not in P_FLAG_RULES:
        raise ValueError(f"parang_flags {parang_flags!r}: use one of {P_FLAG_RULES}")
    tables = list(tables)
    data = np.asarray(data)
    flag = np.broadcast_to(np.asarray(flag, bool), data.shape)
    if direction == "corrupt" and angles is not None:
        data = rotate(data, *angles)
    if tables:
        data, flag = cal_apply.apply(
            data,
            flag,
            time,
            antenna1,
            antenna2,
            frequencies,
            tables,
            field_id=field_id,
            interp=interp,
            direction=direction,
            nant=nant,
            table_fields=table_fields,
        )
    if direction == "correct" and angles is not None:
        data = rotate(data, *angles, inverse=True)
    if angles is not None:
        flag = spread_flags(flag, parang_flags)
    return np.asarray(data, np.complex64), np.asarray(flag, bool)


# -- loading one field with the pre-apply -----------------------------------


@dataclass
class Loaded:
    """One field's rows, the data corrected and the model corrupted for a
    solve of type `solved`, and the solution intervals."""

    ms: Path
    field_id: int
    rows: np.ndarray
    cols: dict
    data: np.ndarray
    model: np.ndarray
    weights: np.ndarray
    flag: np.ndarray
    flag_row: np.ndarray
    freq: np.ndarray
    nant: int
    names: list
    positions: np.ndarray
    time_bin: np.ndarray
    keys: list
    angles: tuple | None
    settings: dict = field(default_factory=dict)
    # Task W3b: a chunked solve keeps no cell arrays here (data, model,
    # weights and flag None) but each row's weight sum for the solution
    # times (`snel.cal_gain.row_weights`).
    row_weights: np.ndarray | None = None


def load(
    ms,
    *,
    field_id,
    solved,
    solint="inf",
    combine="",
    uvrange="",
    gaintable=(),
    interp="linear",
    parang=True,
    frame="casa",
    data_column="DATA",
    model_column="MODEL_DATA",
    model=None,
    weight_column="WEIGHT_SPECTRUM",
    scan=None,
    receptor_angle=None,
    calwt=False,
    solve_calwt=False,
):
    """Read one field of a one-window MS for a solve of VisCal type
    `solved` (`'G'`, `'Kcross'`, `'Xf'`, `'Df'`): the model rotated by P
    (with `parang`) and then corrupted by the higher tables, the data
    corrected by the lower ones (`snel.cal_gain._pre_apply`), the weights
    from SIGMA when tables are pre-applied (as C2a measured for `gaincal`),
    rows outside `uvrange` and autocorrelations flagged by row, and CASA's
    solution intervals. Task C6w: `scan` (SCAN_NUMBERs) restricts the rows,
    `weight_column=None` gives unit weights where `weight_column` would be
    read (WEIGHT is repeated over channels), and `receptor_angle` is
    `row_angles`'. `calwt` (task xf-gap, `calibrate.xf_calwt`): the weights
    of a pre-applied solve are scaled as CASA's `calwt` scales them
    (`_PolField.calwt_factor`). `solve_calwt` (task calwt-terms,
    `calibrate.kcross_calwt`, `df_calwt`): the same scaling by the Rust
    kernel (`snel.cal_gain.calwt_factor`, CASA's `calcWtScale` per table)."""
    fld = _PolField(
        ms, field_id=field_id, solved=solved, solint=solint, combine=combine,
        uvrange=uvrange, gaintable=gaintable, interp=interp, parang=parang,
        frame=frame, data_column=data_column, model_column=model_column,
        model=model, weight_column=weight_column, scan=scan,
        receptor_angle=receptor_angle, calwt=calwt, solve_calwt=solve_calwt,
    )  # fmt: skip
    return _load_whole(fld)


class _PolField:
    """`load`'s field (task W3b, research/w3b-chainchunks.md): the row
    metadata, intervals and P's angle table, read whole; the cell arrays
    prepared per chunk of rows by `prepare`, as `load` prepares them."""

    def __init__(
        self, ms, *, field_id, solved, solint, combine, uvrange, gaintable, interp,
        parang, frame, data_column, model_column, model, weight_column, scan,
        receptor_angle, calwt=False, solve_calwt=False,
    ):  # fmt: skip
        ms = Path(ms)
        with core_ms.open_table(ms / "ANTENNA") as t:
            self.names = [str(n) for n in t.getcol("NAME")]
            self.positions = np.asarray(t.getcol("POSITION"), float)
        with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
            chan_freq = t.getcol("CHAN_FREQ")
        if len(chan_freq) != 1:
            raise ValueError("one spectral window only (task C6)")
        self.freq = np.asarray(chan_freq[0], float)
        self._freq_f64 = np.ascontiguousarray(self.freq, np.float64)
        with core_ms.open_table(ms) as t:
            fields = t.getcol("FIELD_ID")
        # Issue #592: an absent or unwritten spectrum column is read as
        # WEIGHT or SIGMA, as CASA does; a partly written one is refused.
        sigma_column = core_writeback.solve_column(ms, "SIGMA_SPECTRUM")
        weight_column = core_writeback.solve_column(ms, weight_column)
        rows = np.flatnonzero(cal_gain._scan_keep(ms, scan, fields == field_id))
        if not len(rows):
            raise ValueError(f"no rows of field {field_id}")
        self.ms, self.rows, self.field_id = ms, rows, int(field_id)
        self.meta = cal_gain._ms_columns(ms, cal_gain.META_COLUMNS, rows)
        m = self.meta
        a1, a2 = m["ANTENNA1"], m["ANTENNA2"]
        self.flag_row = (
            np.asarray(m["FLAG_ROW"], bool)
            | ~cal_gain.uvrange_keep(m["UVW"], uvrange)
            | (a1 == a2)
        )
        self.table = (
            angle_table(ms, m["TIME"], a1, a2, field_id, frame, receptor_angle)
            if parang
            else None
        )
        self.tables = [
            t if isinstance(t, caltable.CalTable) else caltable.read(t)
            for t in gaintable
        ]
        self.cells = ["FLAG", data_column, *cal_gain._weight_columns(weight_column)]
        self.cells.append(sigma_column)
        if model is None:
            self.cells.append(model_column)
        self.data_column, self.model_column, self.model = (
            data_column,
            model_column,
            model,
        )
        self.weight_column, self.sigma_column = weight_column, sigma_column
        self.solved, self.interp = solved, interp
        self.calwt = bool(calwt)
        self.solve_calwt = bool(solve_calwt)
        if self.calwt and self.solve_calwt:
            raise ValueError("give calwt (Xf, task xf-gap) or solve_calwt, not both")
        self._calwt_memo = None
        self._solve_calwt_memo = None
        self._pre_packed = None
        tb, keys = cal_gain.solint_bins(
            m["TIME"], m["SCAN_NUMBER"], m["FIELD_ID"], solint, combine
        )
        self.time_bin, self.keys = np.asarray(tb, np.int64), keys
        self.settings = {
            "solint": solint,
            "combine": combine,
            "uvrange": uvrange,
            "parang": bool(parang),
            "frame": frame,
            "gaintable": [t.vis_cal for t in self.tables],
            "interp": interp,
            **({} if scan is None else {"scan": cal_select.scan_setting(scan)}),
            **({} if receptor_angle is None else {"receptor_angle": receptor_angle}),
            **({"calwt": True} if self.calwt else {}),
            **({"solve_calwt": True} if self.solve_calwt else {}),
        }

    def prepare(self, pos, c, chans=None):
        """The arrays of field rows `pos` from their cell columns `c`;
        `chans` (a slice): the cell columns and the arrays hold only those
        channels (research/sliced-read.md)."""
        m = self.meta
        data = np.asarray(c[self.data_column], np.complex64)
        if self.model is None:
            mdl = c[self.model_column]
        else:
            mdl = cal_gain._model_rows(self.model, pos, len(self.rows))
            if chans is not None:
                mdl = np.asarray(mdl)[:, chans]
        mdl = np.asarray(mdl, np.complex64)
        if mdl.shape != data.shape:
            raise ValueError("model must be (row, chan, 4) for the field's rows")
        flag = np.asarray(c["FLAG"], bool)
        a1, a2 = m["ANTENNA1"][pos], m["ANTENNA2"][pos]
        angles = None
        if self.table is not None:
            angles = table_angles(self.table, m["TIME"][pos], a1, a2)
            mdl = rotate(mdl, *angles)
        if self.tables:
            data, mdl, flag = cal_gain._pre_apply_packed(
                data,
                mdl,
                flag,
                m["TIME"][pos],
                a1,
                a2,
                self._freq_f64,
                len(self.names),
                self._pre_packed_terms(),
                channels=chans,
            )
            weights, per_row = cal_gain._sigma_per_row(c[self.sigma_column])
            # Issue #517: `per_row`, the weights of a row when every channel
            # has the same (`cal_gain.row_weights`); for a 2-D SIGMA, scale
            # `per_row` by the float32 calwt factor before `over_channels`.
            if self.calwt:
                f = self.calwt_factor(m["TIME"][pos], a1, a2).astype(np.float32)
                if per_row is not None:
                    per_row = per_row * f
                else:
                    weights = weights * f[:, None, :]
            elif self.solve_calwt:
                f = self._solve_calwt_rows(pos, a1, a2).astype(np.float32)
                if per_row is not None:
                    per_row = per_row * f
                else:
                    weights = weights * f[:, None, :]
            if weights is None:
                weights = cal_gain.over_channels(per_row, data.shape)
        elif self.weight_column is None:
            weights = np.ones(data.shape, np.float32)
            per_row = np.ones((data.shape[0], data.shape[2]), np.float32)
        else:
            weights = np.asarray(c[self.weight_column], np.float32)
            per_row = None
            if weights.ndim == 2:  # WEIGHT, repeated over channels (C2e's rule)
                per_row = weights
                weights = np.broadcast_to(weights[:, None, :], data.shape)
        if (
            weights.shape != data.shape
            or weights.dtype != np.float32
            or not weights.flags.c_contiguous
        ):
            weights = np.ascontiguousarray(
                np.broadcast_to(weights, data.shape), np.float32
            )
        flag = np.ascontiguousarray(flag, bool)
        return {
            "data": np.ascontiguousarray(data, np.complex64),
            "model": np.ascontiguousarray(mdl, np.complex64),
            "weights": weights,
            "flag": flag,
            "row_w": cal_gain.row_weights(
                weights, flag, per_row=per_row, skip=self.flag_row[pos]
            ),
            "angles": angles,
        }

    def _pre_packed_terms(self):
        if self._pre_packed is None:
            self._pre_packed = cal_gain._pack_pre_apply(
                self.tables, self.interp, len(self.names), self.field_id, self.solved
            )
        return self._pre_packed

    def _solve_calwt_rows(self, pos, a1, a2):
        if self._solve_calwt_memo is None:
            ut, inv = np.unique(
                np.asarray(self.meta["TIME"], float), return_inverse=True
            )
            scale = cal_gain._calwt_time_table(
                self.tables,
                self.interp,
                self.solved,
                ut,
                len(self.names),
                self.field_id,
            )
            self._solve_calwt_memo = (inv, scale)
        return cal_gain._calwt_from_memo(self._solve_calwt_memo, pos, a1, a2)

    def _calwt_amp(self, ut):
        """Per-(unique TIME `ut`, antenna, hand) channel mean of `|J|^2` over
        channels with unflagged solutions, or None when no lower table applies."""
        lower = [
            i
            for i, t in enumerate(self.tables)
            if cal_gain.TYPE_ORDER.index(t.kind)
            < cal_gain.TYPE_ORDER.index(self.solved)
        ]
        if not lower or not len(ut):
            return None
        interp = cal_apply._interps(self.tables, self.interp)
        nant = len(self.names)
        tt = np.repeat(ut, nant)
        aa = np.tile(np.arange(nant), len(ut))
        ones = np.ones((len(tt), len(self.freq), 4), np.complex64)
        jj, fl = cal_apply.apply(
            ones, np.zeros(ones.shape, bool), tt, aa, aa, self.freq,
            [self.tables[i] for i in lower], interp=[interp[i] for i in lower],
            direction="corrupt", nant=nant, field_id=self.field_id,
        )  # fmt: skip
        amp = np.empty((len(tt), 2))
        for h, c in ((0, 0), (1, 3)):
            v = np.abs(jj[..., c].astype(np.complex128))
            ok = ~fl[..., c]
            n = ok.sum(1)
            amp[:, h] = np.where(
                n > 0, np.where(ok, v, 0.0).sum(1) / np.maximum(n, 1), 0.0
            )
        return amp.reshape(len(ut), nant, 2)

    def calwt_factor(self, time, a1, a2):
        """CASA's `calwt` weight factor per row and correlation (task
        xf-gap, research/xf-gap.md section 7): F(p, h) F(q, h'), F the
        channel mean, over channels with unflagged solutions, of |J(p, h)|^2
        for the tables that correct the data at the row's time (measured on
        CASA 6.7.6.14: |G|^2 times the channel mean of |B|^2). Computed once
        on the whole band per unique field TIME (issue #543), so read blocks
        and channel chunks reuse it."""
        t = np.asarray(time, float)
        out = np.ones((len(t), 4))
        if not len(t):
            return out
        if self._calwt_memo is None:
            ut_all = np.unique(np.asarray(self.meta["TIME"], float))
            self._calwt_memo = (ut_all, self._calwt_amp(ut_all))
        ut_all, amp_all = self._calwt_memo
        if amp_all is None:
            return out
        idx = np.searchsorted(ut_all, t)
        if len(ut_all) and np.all(
            (idx < len(ut_all)) & (ut_all[np.minimum(idx, len(ut_all) - 1)] == t)
        ):
            amp, inv = amp_all, idx
        else:
            ut, inv = np.unique(t, return_inverse=True)
            amp = self._calwt_amp(ut)
            if amp is None:
                return out
        a1, a2 = np.asarray(a1), np.asarray(a2)
        for k, (h1, h2) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
            out[:, k] = amp[inv, a1, h1] * amp[inv, a2, h2]
        return out

    def _calwt_factor_uncached(self, time, a1, a2):
        """`calwt_factor` evaluated directly on `time` without `_PolField`'s
        unique-TIME memo (the pre-#543 reference of the bit-identity tests)."""
        ut, inv = np.unique(np.asarray(time, float), return_inverse=True)
        out = np.ones((len(time), 4))
        amp = self._calwt_amp(ut)
        if amp is None:
            return out
        a1, a2 = np.asarray(a1), np.asarray(a2)
        for k, (h1, h2) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
            out[:, k] = amp[inv, a1, h1] * amp[inv, a2, h2]
        return out

    def loaded(self, arr, *, cols=None, angles=None):
        """The `Loaded` of the whole field from `prepare`'s arrays, or a
        metadata-only one (`arr` None) carrying the rows' weight sums."""
        whole = arr is not None and "data" in arr
        return Loaded(
            ms=self.ms,
            field_id=self.field_id,
            rows=self.rows,
            cols=self.meta if cols is None else cols,
            data=arr["data"] if whole else None,
            model=arr["model"] if whole else None,
            weights=arr["weights"] if whole else None,
            flag=arr["flag"] if whole else None,
            flag_row=np.ascontiguousarray(self.flag_row, bool),
            freq=self.freq,
            nant=len(self.names),
            names=self.names,
            positions=self.positions,
            time_bin=self.time_bin,
            keys=self.keys,
            angles=angles,
            settings=dict(self.settings),
            row_weights=None if whole else arr["row_w"],
        )

    def chunk_loaded(self, chunk, arr):
        """A `Loaded` of one chunk (`snel.cal_chunks.Chunk`) for the
        kernels: its rows, intervals and channels (task E2: of the averaged
        rows when the field is averaged; `rows` then the chunk's averaged
        row indices)."""
        pos = chunk.pos
        avg = getattr(self, "average", None)
        if avg is None:
            m = self.meta
            rows, a1, a2 = self.rows[pos], m["ANTENNA1"][pos], m["ANTENNA2"][pos]
            flag_row, time_bin = self.flag_row[pos], self.time_bin[pos]
        else:
            rows, a1, a2 = np.asarray(pos), avg.antenna1[pos], avg.antenna2[pos]
            flag_row, time_bin = avg.flag_row[pos], avg.time_bin[pos]
        return Loaded(
            ms=self.ms,
            field_id=self.field_id,
            rows=rows,
            cols={"ANTENNA1": a1, "ANTENNA2": a2},
            data=arr["data"],
            model=arr["model"],
            weights=arr["weights"],
            flag=arr["flag"],
            flag_row=np.ascontiguousarray(flag_row, bool),
            freq=self.freq[chunk.chans],
            nant=len(self.names),
            names=self.names,
            positions=self.positions,
            time_bin=time_bin - chunk.t0,
            keys=self.keys[chunk.t0 : chunk.t1],
            angles=None,
            settings=dict(self.settings),
        )

    def chunks(self, budget, *, per_channel, what, average=False, gauge_model=False):
        """`snel.cal_chunks.plan` of this field, and the chunk loader.
        `average` (task E2, `calibrate.average_time`): chunks of the rows
        averaged in time within each interval (`snel.cal_chunks.Average`),
        each chunk read in blocks of source rows prepared by `prepare` (the
        model rotated by P and the tables pre-applied per row) before the
        averaging; with P, no average holds two scans or more than
        `cal_chunks.PSI_TOL_DEG` of P's angle (task xf-avg-fix).
        `gauge_model` (Df, research/df-gauge.md): the averaged chunks also
        carry `cal_chunks.load_averaged`'s `gauge_model` and `gauge_flag`."""
        from . import cal_chunks

        if average:
            m = self.meta
            group = None
            if self.table is not None:
                # Task xf-avg-fix: no average across scans or a span of P's
                # angle (research/xf-avg-fix.md section 2).
                psi = table_angles(self.table, m["TIME"], m["ANTENNA1"], m["ANTENNA2"])
                group = cal_chunks.psi_groups(self.time_bin, m["SCAN_NUMBER"], psi[0])
            avg = cal_chunks.Average(
                self.time_bin, m["ANTENNA1"], m["ANTENNA2"], self.flag_row, group
            )
            self.average = avg
            chunks, block = cal_chunks.plan(
                avg.time_bin, len(self.freq), 4, budget, per_channel=per_channel,
                what=what, average=avg,
            )  # fmt: skip

            kept = {}

            def get_averaged(reader, chunk):
                # One chunk is averaged once (Df reads its chunks four times).
                if len(chunks) == 1 and kept:
                    return dict(kept)
                arr = cal_chunks.load_averaged(
                    reader, self.rows, chunk, self.cells, self._prep, block, avg,
                    gauge_model=gauge_model,
                )  # fmt: skip
                if len(chunks) == 1:
                    kept.update(arr)
                return arr

            return chunks, get_averaged
        chunks, block = cal_chunks.plan(
            self.time_bin, len(self.freq), 4, budget, per_channel=per_channel, what=what
        )

        def get(reader, chunk):
            arr = cal_chunks.load(
                reader, self.rows, chunk, self.cells, self._prep, block
            )
            return arr

        return chunks, get

    def _prep(self, pos, c, chans=None):
        arr = self.prepare(pos, c, chans=chans)
        del arr["angles"]
        return arr


def _refant_index(names, refant):
    return [
        names.index(r) if isinstance(r, str) else int(r) for r in np.atleast_1d(refant)
    ]


def _chunked(
    ms, budget, *, per_channel, what, average_time=False, gauge_model=False,
    **load_options,
):  # fmt: skip
    """`load`, or with `budget` (task W3b) the field's `_PolField` and its
    chunks: `(Loaded, None)` when the field is one chunk, else
    `(_PolField, (chunks, get))`. With `average_time` (task E2) always the
    chunks, of the time-averaged rows (`budget` None: one chunk)."""
    if average_time:
        fld = _PolField(ms, **_load_defaults(load_options))
        chunks, get = fld.chunks(
            budget, per_channel=per_channel, what=what, average=True,
            gauge_model=gauge_model,
        )  # fmt: skip
        return fld, (chunks, get)
    if budget is None:
        return load(ms, **load_options), None
    fld = _PolField(ms, **_load_defaults(load_options))
    chunks, get = fld.chunks(budget, per_channel=per_channel, what=what)
    if len(chunks) == 1:
        return _load_whole(fld), None
    return fld, (chunks, get)


def _load_defaults(options):
    out = {
        "solint": "inf", "combine": "", "uvrange": "", "gaintable": (),
        "interp": "linear", "parang": True, "frame": "casa", "data_column": "DATA",
        "model_column": "MODEL_DATA", "model": None,
        "weight_column": "WEIGHT_SPECTRUM", "scan": None, "receptor_angle": None,
        "calwt": False, "solve_calwt": False,
    }  # fmt: skip
    out.update(options)
    return out


def _load_whole(fld):
    pos = np.arange(len(fld.rows))
    cols = cal_gain._ms_columns(fld.ms, fld.cells, fld.rows)
    arr = fld.prepare(pos, cols)
    c = dict(fld.meta)
    c.update(cols)
    return fld.loaded(arr, cols=c, angles=arr.pop("angles"))


def _each_chunk(fld, chunks, get, row_w=None):
    """`(chunk, Loaded of the chunk)` for every chunk, the rows' weight sums
    stored into `row_w`."""
    with core_ms.open_table(fld.ms) as reader:
        for c in chunks:
            arr = get(reader, c)
            if row_w is not None:
                row_w[arr.get("src", c.pos)] = arr["row_w"]
            yield c, fld.chunk_loaded(c, arr)
            del arr


def _times(ld, ntime):
    if ld.row_weights is not None:  # a chunked solve (task W3b)
        return cal_gain.times_from_row_weights(
            ld.cols["TIME"], ld.time_bin, ld.row_weights, ntime
        )
    used = ld.flag | ld.flag_row[:, None, None]
    return cal_gain.solution_times(
        ld.cols["TIME"], ld.time_bin, ld.weights, used, ntime
    )


def _scans(ld, ntime):
    return np.array(
        [ld.cols["SCAN_NUMBER"][ld.time_bin == t].min() for t in range(ntime)]
    )


def _table(kind, ld, values, flags, snr, err, refant, ntime, single_channel):
    """A CASA table of `kind` from `(interval, ant, chan, par)` arrays."""
    times, span = _times(ld, ntime)
    scans = _scans(ld, ntime)
    nant = ld.nant
    t_idx = np.repeat(np.arange(ntime), nant)
    a_idx = np.tile(np.arange(nant), ntime)
    float_param = kind in caltable.FLOAT_KINDS
    dtype = np.float32 if float_param else np.complex64
    refant = np.broadcast_to(np.asarray(refant, np.int64), (ntime,))
    n = len(t_idx)
    main = {
        "TIME": [float(times[t]) for t in t_idx],
        "FIELD_ID": [ld.field_id] * n,
        "SPECTRAL_WINDOW_ID": [0] * n,
        "ANTENNA1": [int(a) for a in a_idx],
        "ANTENNA2": [int(refant[t]) for t in t_idx],
        "INTERVAL": [float(span[t]) for t in t_idx],
        "SCAN_NUMBER": [int(scans[t]) for t in t_idx],
        "OBSERVATION_ID": [0] * n,
        ("FPARAM" if float_param else "CPARAM"): [
            values[t, a].astype(dtype) for t, a in zip(t_idx, a_idx)
        ],
        "PARAMERR": [err[t, a].astype(np.float32) for t, a in zip(t_idx, a_idx)],
        "FLAG": [flags[t, a].astype(bool) for t, a in zip(t_idx, a_idx)],
        "SNR": [snr[t, a].astype(np.float32) for t, a in zip(t_idx, a_idx)],
        "WEIGHT": [None] * n,
    }
    vis_cal = f"{kind} Jones"
    keywords = {
        "ParType": "Float" if float_param else "Complex",
        "MSName": str(ld.ms.name),
        "VisCal": vis_cal,
        "PolBasis": "unknown",
        "CASA_Version": "6.7.6-14",
    }
    subtables = caltable.subtables_from_ms(ld.ms, single_channel=single_channel)
    return caltable.CalTable(
        vis_cal, main, subtables, keywords, ["Calibration", vis_cal, ""]
    )


def _flat(ld, skip=None):
    """The arrays of a kernel call, rows as loaded; non-finite cells flagged
    and zeroed (`snel.cal_gain.finite_cells`: the Df kernel's leakages were
    all NaN with their flags clear from one NaN visibility). `skip` (bool
    per channel, or None): those channels' cells flagged too (issue #92,
    KCROSS `skip_filled_b`). Returns `(arrays, n)`, `n` the non-finite
    cells flagged (issue #507)."""
    flag_row = np.asarray(ld.flag_row, bool) | (
        np.asarray(ld.cols["ANTENNA1"]) == np.asarray(ld.cols["ANTENNA2"])
    )
    data, model, weights, flag, n = cal_gain.finite_cells_counted(
        np.ascontiguousarray(ld.data, np.complex64),
        np.ascontiguousarray(ld.model, np.complex64),
        ld.weights,
        ld.flag,
        flag_row,
    )
    if skip is not None:
        flag = np.asarray(flag, bool) | np.asarray(skip, bool)[None, :, None]
    return (
        np.ascontiguousarray(data).view(np.float32).reshape(-1),
        np.ascontiguousarray(model).view(np.float32).reshape(-1),
        np.ascontiguousarray(weights.reshape(-1), np.float32),
        np.ascontiguousarray(flag.reshape(-1), np.uint8),
        np.ascontiguousarray(ld.flag_row, np.uint8),
        np.ascontiguousarray(ld.cols["ANTENNA1"], np.uint32),
        np.ascontiguousarray(ld.cols["ANTENNA2"], np.uint32),
        np.ascontiguousarray(ld.time_bin, np.uint32),
    ), n


def _summed_settings(settings, parts):
    """`settings` (a copy) with the chunks' summed non-finite count (issue
    #507), `parts` their settings dicts."""
    out = dict(settings)
    out.pop(cal_gain.NONFINITE, None)
    cal_gain._note_nonfinite(out, sum(p.get(cal_gain.NONFINITE, 0) for p in parts))
    return out


# -- Gpol -------------------------------------------------------------------


def gpol(
    ms,
    *,
    field_id,
    solint="60s",
    combine="",
    refant=0,
    refantmode="flex",
    minsnr=3.0,
    minblperant=4,
    uvrange="",
    gaintable=(),
    interp="linear",
    parang=True,
    frame="casa",
    model_column="MODEL_DATA",
    model=None,
    receptor_angle=None,
    **solve_options,
):
    """CARACal's Gpol: `gaincal(gaintype='G', calmode='p', parang=True)` on
    the polarised calibrator. The model is rotated by P here and passed to
    `snel.cal_gain.gaincal`, which pre-applies `gaintable` (G is solved
    with B, K and KCROSS correcting the data and G, Df, Xf corrupting the
    model). Returns `(CalTable, GainSolution, info)`. `solve_options`
    reach `gaincal`; `scan` (task C6w) also selects the model's rows, and
    `receptor_angle` is `row_angles`'."""
    ms = Path(ms)
    with core_ms.open_table(ms) as t:
        fields = t.getcol("FIELD_ID")
    rows = np.flatnonzero(
        cal_gain._scan_keep(ms, solve_options.get("scan"), fields == field_id)
    )
    if solve_options.get("budget") is not None:
        # Task W3b: the model is read and rotated per chunk, by P's angle
        # table over the field's rows (the angles `row_angles` gives).
        given = model
        table = None
        if parang:
            c = cal_gain._ms_columns(ms, ["TIME", "ANTENNA1", "ANTENNA2"], rows)
            table = angle_table(
                ms, c["TIME"], c["ANTENNA1"], c["ANTENNA2"], field_id, frame,
                receptor_angle,
            )  # fmt: skip

        def model(pos):
            from . import core_chunks

            if given is None:
                with core_ms.open_table(ms) as t:
                    part = core_chunks.read_rows(t, model_column, rows[pos])
            else:
                part = cal_gain._model_rows(given, pos, len(rows))
            part = np.asarray(part, np.complex64)
            if table is not None:
                part = rotate(
                    part, *table_angles(table, c["TIME"][pos], c["ANTENNA1"][pos],
                                        c["ANTENNA2"][pos])
                )  # fmt: skip
            return part

        parang_done = True
    else:
        parang_done = False
    if not parang_done and model is None:
        model = cal_gain._ms_columns(ms, [model_column], rows)[model_column]
    if not parang_done:
        model = np.asarray(model, np.complex64)
    angles = None
    if parang and not parang_done:
        c = cal_gain._ms_columns(ms, ["TIME", "ANTENNA1", "ANTENNA2"], rows)
        angles = row_angles(
            ms, c["TIME"], c["ANTENNA1"], c["ANTENNA2"], field_id, frame,
            receptor_angle,
        )  # fmt: skip
        model = rotate(model, *angles)
    elif parang:
        angles = table_angles(table, c["TIME"], c["ANTENNA1"], c["ANTENNA2"])
    if parang and solve_options.get("average_time"):
        # Task xf-avg-fix: no average across scans or a span of P's angle.
        solve_options["average_psi"] = angles[0]
    table, sol, info = cal_gain.gaincal(
        ms,
        field_id=field_id,
        solint=solint,
        combine=combine,
        calmode="p",
        refant=refant,
        refantmode=refantmode,
        minsnr=minsnr,
        minblperant=minblperant,
        uvrange=uvrange,
        gaintable=gaintable,
        interp=interp,
        model=model,
        **solve_options,
    )
    info["parang"] = bool(parang)
    info["frame"] = frame
    return table, sol, info


# -- KCROSS -----------------------------------------------------------------


@dataclass
class KcrossSolution:
    delay_ns: np.ndarray
    ok: np.ndarray
    err_ns: np.ndarray
    spectrum: np.ndarray
    settings: dict = field(default_factory=dict)


@core_profile.timed("solve")
def kcross_solve(ld, skip=None):
    """CASA's KCROSS estimator on loaded arrays, one delay per interval.
    `skip` (bool per channel, or None): channels left out of the fit, as if
    flagged (issue #92)."""
    ntime = len(ld.keys)
    nrow, nchan = ld.data.shape[:2]
    if skip is not None and np.shape(skip) != (nchan,):
        raise ValueError(f"skip has {np.size(skip)} channels, the data {nchan}")
    delay = np.zeros(ntime)
    ok = np.zeros(ntime, np.uint8)
    err = np.zeros(ntime)
    spec = np.zeros(2 * ntime * nchan)
    arrays, nonfinite = _flat(ld, skip)
    _ext().cal_kcross_solve(
        nrow,
        nchan,
        ntime,
        *arrays,
        np.ascontiguousarray(ld.freq, np.float64),
        delay,
        ok,
        err,
        spec,
    )
    return KcrossSolution(
        delay_ns=delay,
        ok=ok.astype(bool),
        err_ns=err,
        spectrum=spec.view(np.complex128).reshape(ntime, nchan),
        settings=_summed_settings(ld.settings, [{cal_gain.NONFINITE: nonfinite}]),
    )


KCROSS_ESTIMATORS = ("casa", "refined")


def kcross_refine(spectrum, freq, tau_ns, iterations=20, tol_ns=1e-9):
    """The delay (ns) that maximises `|sum_c S_c exp(-2 pi i nu_c tau)|`
    over the channels with data (equal weights, as CASA's FFT of the
    normalised spectrum), by Newton steps from `tau_ns` (CASA's FFT and
    parabola). Removes the parabola's bias (up to 2.2e-4 ns, C6 section 9);
    task C6w, `estimator: refined`, owner decision 5 of C6."""
    s = np.asarray(spectrum, np.complex128)
    nu = np.asarray(freq, float)
    use = np.abs(s) > 0
    if use.sum() < 2:
        return float(tau_ns)
    s, nu = s[use], nu[use] - nu[use].mean()
    w = 2 * np.pi * nu
    tau = float(tau_ns) * 1e-9
    for _ in range(iterations):
        e = s * np.exp(-1j * w * tau)
        f0, f1, f2 = e.sum(), (-1j * w * e).sum(), (-(w**2) * e).sum()
        d1 = 2 * (np.conj(f0) * f1).real
        d2 = 2 * (abs(f1) ** 2 + (np.conj(f0) * f2).real)
        if not d2 < 0:
            break
        step = -d1 / d2
        tau += step
        if abs(step) * 1e9 < tol_ns:
            break
    return tau * 1e9


def kcross(
    ms,
    *,
    field_id,
    solint="inf",
    combine="",
    refant=None,
    estimator="casa",
    budget=None,
    average_time=False,
    skip_channels=None,
    **load_options,
):
    """CARACal's KCROSS: `gaincal(gaintype='KCROSS', parang=True)`. Returns
    `(CalTable, KcrossSolution, Loaded)`; the table is CASA's `Kcross Jones`
    (`FPARAM (1, 2)`, the delay in ns on X and 0 on Y for every antenna,
    `ANTENNA2 = -1`, `SNR` 0 as CASA writes it, snelkat's delay error in
    `PARAMERR`). `refant` is recorded only: KCROSS has no antenna
    reference, it depends on the refant of the earlier terms. `estimator`
    (task C6w): `casa`, CASA's FFT and parabola; `refined`, then
    `kcross_refine`. `average_time` (task E2): solve on the rows averaged
    in time within each interval, after P and the pre-apply per row.
    `skip_channels` (issue #92, `skip_filled_b`; bool per channel, or None):
    channels left out of the fit, as if flagged; None leaves the solve as
    it was."""
    if estimator not in KCROSS_ESTIMATORS:
        raise ValueError(f"estimator must be one of {KCROSS_ESTIMATORS}")
    ld, parts = _chunked(
        ms, budget, per_channel=False, what=f"KCROSS field {field_id}",
        field_id=field_id, solved="Kcross", solint=solint, combine=combine,
        average_time=average_time, **load_options,
    )  # fmt: skip
    skip = None if skip_channels is None else np.asarray(skip_channels, bool)
    if parts is None:
        sol = kcross_solve(ld, skip)
    else:  # task W3b: one delay per interval, chunks of whole intervals
        fld, (chunks, get) = ld, parts
        row_w = np.zeros(len(fld.rows))
        got = [
            kcross_solve(c_ld, skip) for _, c_ld in _each_chunk(fld, chunks, get, row_w)
        ]
        sol = KcrossSolution(
            delay_ns=np.concatenate([s.delay_ns for s in got]),
            ok=np.concatenate([s.ok for s in got]),
            err_ns=np.concatenate([s.err_ns for s in got]),
            spectrum=np.concatenate([s.spectrum for s in got]),
            settings=_summed_settings(fld.settings, [s.settings for s in got]),
        )
        del got
        ld = fld.loaded({"row_w": row_w})
    if estimator == "refined":
        sol.settings["fft_delay_ns"] = sol.delay_ns.tolist()
        sol.delay_ns = np.array(
            [
                kcross_refine(sol.spectrum[t], ld.freq, sol.delay_ns[t])
                if sol.ok[t]
                else sol.delay_ns[t]
                for t in range(len(sol.delay_ns))
            ]
        )
    sol.settings["estimator"] = estimator
    if not sol.ok.any():
        raise cal_gain.NoSolutions(f"KCROSS wrote no solutions for field {field_id}")
    ntime, nant = len(ld.keys), ld.nant
    values = np.zeros((ntime, nant, 1, 2))
    values[:, :, 0, 0] = sol.delay_ns[:, None]
    flags = np.repeat(~sol.ok[:, None, None, None], nant, 1) & np.ones(
        (1, 1, 1, 2), bool
    )
    err = np.zeros((ntime, nant, 1, 2))
    err[:, :, 0, 0] = sol.err_ns[:, None]
    # SNR 0, as CASA writes it (issue #474): KcrossJones inherits
    # KJones::useGenericSolveOne() == false, so Calibrater's self-solve
    # branch never calls formSolveSNR and the zeroed SNR array is kept, as
    # O-CASA measured for K (research/c2b-delay.md, snel.cal_delay). The
    # former |delay| / err was not an SNR: near 0 for a small, well
    # determined delay. snelkat's delay error stays in PARAMERR.
    snr = np.zeros((ntime, nant, 1, 2))
    table = _table("Kcross", ld, values, flags, snr, err, -1, ntime, True)
    sol.settings["refant"] = None if refant is None else str(refant)
    return table, sol, ld


# -- Xf ---------------------------------------------------------------------


@dataclass
class XfSolution:
    x: np.ndarray
    ok: np.ndarray
    err: np.ndarray
    settings: dict = field(default_factory=dict)


@core_profile.timed("solve")
def xf_solve(ld):
    """CASA's Xf closed form on loaded arrays, per interval and channel."""
    ntime = len(ld.keys)
    nrow, nchan = ld.data.shape[:2]
    x = np.zeros(2 * ntime * nchan)
    ok = np.zeros(ntime * nchan, np.uint8)
    err = np.zeros(ntime * nchan)
    arrays, nonfinite = _flat(ld)
    _ext().cal_xf_solve(
        nrow,
        nchan,
        ntime,
        *arrays,
        np.ascontiguousarray(ld.freq, np.float64),
        x,
        ok,
        err,
    )
    return XfSolution(
        x=x.view(np.complex128).reshape(ntime, nchan),
        ok=ok.reshape(ntime, nchan).astype(bool),
        err=err.reshape(ntime, nchan),
        settings=_summed_settings(ld.settings, [{cal_gain.NONFINITE: nonfinite}]),
    )


# Issue #527: Xf's 180-degree branch. The closed form picks the branch per
# channel, so where the calibrator's polarised flux is weak or its angle
# departs from the model (UHF 3C 286 below ~750 MHz) a stretch of channels
# can land on the other branch: x and -x differ by a 90-degree turn of the
# model's Q, U. Applied to a target, that stretch flips the sign of U and V.
BRANCH_WINDOW = 4  # fixed neighbours that predict the next channel
# A channel whose own Xf SNR (1/err) is below this has a phase noise of more
# than ~20 degrees: its branch is not determined, and a flip there is noise,
# not a jump. Such channels are not warned under `branch: casa`; under
# `branch: continuous` they are moved, recorded and marked `low_snr` (#598).
BRANCH_MIN_SNR = 3.0


class XfBranchJump(UserWarning):
    """Xf channels on the other 180-degree branch from their neighbours."""


def continuous_branch(x, ok, err, window=BRANCH_WINDOW, min_snr=BRANCH_MIN_SNR):
    """Issue #527: `(x, flipped)` with each interval's channels moved to the
    branch (x or -x) that continues their neighbours. Two passes per
    interval:

    1. the channels with SNR (`1/err`) at least `min_snr`: a walk from the
       highest-SNR channel out both ways, a channel flipped when it points
       away (negative real part) from the SNR^2-weighted sum of the last
       `window` channels already fixed on its side;
    2. every other unflagged channel against the SNR^2-weighted sum of the
       `window` nearest pass-1 channels (all channels walk as in pass 1 when
       there are fewer than two of those).

    Low-SNR channels thus never carry the branch across a stretch. Assumes
    the instrument's cross-hand phase moves by well under 90 degrees over
    `window` channels. `x` `(interval, chan)` complex, `ok` and `err` alike;
    `flipped` is a bool array of the channels moved. Flagged channels are
    skipped and left as they are."""
    x = np.array(x, np.complex128, copy=True)
    ok = np.asarray(ok, bool)
    err = np.asarray(err, float)
    snr = np.where(err > 0, 1.0 / np.where(err > 0, err, 1.0), np.inf)
    w = np.where(ok, np.where(np.isfinite(snr), snr * snr, 1.0), 0.0)
    flipped = np.zeros(x.shape, bool)

    def flip(t, c, ref):
        if (x[t, c] * np.conj(ref)).real < 0:
            x[t, c] = -x[t, c]
            flipped[t, c] = True

    for t in range(x.shape[0]):
        good = np.flatnonzero(ok[t])
        sure = good[snr[t, good] >= min_snr]
        if sure.size < 2:
            sure = good
        if sure.size < 2:
            continue
        seed = sure[np.argmax(w[t, sure])]
        for path in (sure[sure > seed], sure[sure < seed][::-1]):
            fixed = [seed]
            for c in path:
                flip(t, c, np.sum(w[t, fixed[-window:]] * x[t, fixed[-window:]]))
                fixed.append(c)
        rest = np.setdiff1d(good, sure, assume_unique=True)
        if rest.size:
            pos = np.searchsorted(sure, rest)
            for c, k in zip(rest, pos):
                lo, hi = max(0, k - window), min(sure.size, k + window)
                near = sure[lo:hi]
                near = near[np.argsort(np.abs(near - c), kind="stable")[:window]]
                flip(t, c, np.sum(w[t, near] * x[t, near]))
    return x, flipped


def _runs(idx):
    """Runs of consecutive channel numbers in the sorted `idx`."""
    return np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1) if idx.size else []


def branch_ranges(flipped, freq, low=None):
    """`[{"interval", "channels", "from_mhz", "to_mhz"}]`: the runs of
    channels in `flipped` `(interval, chan)`, for the record and warning.
    With `low` (issue #598, the channels below `BRANCH_MIN_SNR`), each run
    also has `low_snr`, the number of its channels in `low`, and
    `low_snr_channels`, their runs as `[first, last]` channel pairs."""
    freq = np.asarray(freq, float)
    out = []
    for t in range(flipped.shape[0]):
        for run in _runs(np.flatnonzero(flipped[t])):
            r = {
                "interval": int(t),
                "channels": [int(run[0]), int(run[-1])],
                "from_mhz": round(float(freq[run[0]]) / 1e6, 4),
                "to_mhz": round(float(freq[run[-1]]) / 1e6, 4),
            }
            if low is not None:
                weak = run[low[t, run]]
                r["low_snr"] = int(weak.size)
                r["low_snr_channels"] = [[int(w[0]), int(w[-1])] for w in _runs(weak)]
            out.append(r)
    return out


def branch_message(ranges, field_id, fixed):
    """The warning for `branch_ranges`' list. With `fixed` (branch
    continuous; issue #598) it gives each interval's whole span, so the last
    moved channel is always named, and how many are below `BRANCH_MIN_SNR`."""
    n = sum(r["channels"][1] - r["channels"][0] + 1 for r in ranges)
    if fixed:
        weak = sum(r.get("low_snr", 0) for r in ranges)
        spans = {}
        for r in ranges:
            lo, hi, k = spans.get(r["interval"], (r["from_mhz"], r["to_mhz"], 0))
            spans[r["interval"]] = (min(lo, r["from_mhz"]), max(hi, r["to_mhz"]), k + 1)
        where = "; ".join(
            f"interval {t} {lo:.2f}-{hi:.2f} MHz ({k} run(s))"
            for t, (lo, hi, k) in list(spans.items())[:6]
        ) + ("; ..." if len(spans) > 6 else "")
        return (
            f"Xf field {field_id}: {n} channel(s) moved to the continuous branch "
            f"(branch: continuous), {weak} of them below SNR {BRANCH_MIN_SNR:g}: "
            f"{where} (issues #527, #598)"
        )
    where = "; ".join(
        f"interval {r['interval']} {r['from_mhz']:.2f}-{r['to_mhz']:.2f} MHz"
        for r in ranges[:6]
    ) + ("; ..." if len(ranges) > 6 else "")
    what = (
        "sit on the other 180-degree branch from their neighbours; applied to a "
        "target they flip the sign of U and V there (set the Xf term's branch: "
        "continuous if the instrument's cross-hand phase is smooth)"
    )
    return f"Xf field {field_id}: {n} channel(s) {what}: {where} (issue #527)"


def _place(out, chunk, values):
    """Put a chunk's `(interval, chan, ...)` values into the whole array."""
    out[chunk.t0 : chunk.t1, chunk.chans] = values


def xf(
    ms, *, field_id, solint="inf", combine="scan", budget=None, average_time=False,
    branch="casa", **load_options,
):  # fmt: skip
    """CARACal's Xf: `polcal(poltype='Xf')` (`parang=True` always). CASA
    ignores the refant for X (`XJones::setSolve`). Returns
    `(CalTable, XfSolution, Loaded)`; the table is CASA's `Xf Jones`
    (`CPARAM (nchan, 1)`, the array value on every antenna,
    `ANTENNA2 = -1`). `budget` (task W3b): chunks of whole intervals or of
    channels of one interval (Xf is per interval and channel).
    `average_time` (task E2) as `kcross`. `branch` (issue #527): `casa`
    keeps each channel's closed-form branch and warns (`XfBranchJump`) where
    channels sit on the other branch from their neighbours; `continuous`
    moves them (`continuous_branch`) and warns. The warned channels are in
    `sol.settings["branch_jumps"]` when there are any: under `casa` those
    with SNR at least `BRANCH_MIN_SNR`, under `continuous` every moved
    channel, those below `BRANCH_MIN_SNR` marked (`low_snr`,
    `low_snr_channels`; issue #598)."""
    if branch not in ("casa", "continuous"):
        raise ValueError(f"Xf branch {branch!r}: casa or continuous")
    ld, parts = _chunked(
        ms, budget, per_channel=True, what=f"Xf field {field_id}",
        field_id=field_id, solved="Xf", solint=solint, combine=combine,
        average_time=average_time, **load_options,
    )  # fmt: skip
    if parts is None:
        sol = xf_solve(ld)
    else:
        fld, (chunks, get) = ld, parts
        shape = (len(fld.keys), len(fld.freq))
        x = np.empty(shape, np.complex128)
        ok = np.empty(shape, bool)
        err = np.empty(shape)
        row_w = np.zeros(len(fld.rows))
        parts = []
        for c, c_ld in _each_chunk(fld, chunks, get, row_w):
            s = xf_solve(c_ld)
            _place(x, c, s.x)
            _place(ok, c, s.ok)
            _place(err, c, s.err)
            parts.append(s.settings)
        sol = XfSolution(
            x=x, ok=ok, err=err, settings=_summed_settings(fld.settings, parts)
        )
        ld = fld.loaded({"row_w": row_w})
    if not sol.ok.any():
        raise cal_gain.NoSolutions(f"Xf wrote no solutions for field {field_id}")
    moved, flipped = continuous_branch(sol.x, sol.ok, sol.err)
    snr = 1.0 / np.where(sol.err > 0, sol.err, 1.0)
    sure = flipped & ((sol.err <= 0) | (snr >= BRANCH_MIN_SNR))
    ranges = None
    if branch == "continuous":
        sol.x = moved
        sol.settings["branch_moved"] = int(flipped.sum())
        # Issue #598: the record is the move, low-SNR channels marked; it
        # was built from `sure` and left those out of the warned range.
        if flipped.any():
            ranges = branch_ranges(flipped, ld.freq, low=flipped & ~sure)
    elif sure.any():
        ranges = branch_ranges(sure, ld.freq)
    if ranges:
        sol.settings["branch_jumps"] = ranges
        warnings.warn(
            branch_message(ranges, field_id, branch == "continuous"),
            XfBranchJump,
            stacklevel=2,
        )
    ntime, nant = len(ld.keys), ld.nant
    nchan = len(ld.freq)
    values = np.broadcast_to(sol.x[:, None, :, None], (ntime, nant, nchan, 1))
    flags = np.broadcast_to(~sol.ok[:, None, :, None], (ntime, nant, nchan, 1))
    err = np.broadcast_to(sol.err[:, None, :, None], (ntime, nant, nchan, 1))
    with np.errstate(divide="ignore"):
        snr = np.where(err > 0, 1.0 / np.where(err > 0, err, 1), 0.0)
    table = _table("Xf", ld, values, flags, snr, err, -1, ntime, False)
    return table, sol, ld


# -- Xfparang+QU (issue #97) --------------------------------------------------


@dataclass
class XfQUSolution:
    """`Xfparang+QU`: the cross-hand phase `x` `(interval, chan)` (unit
    complex), `ok`, and per interval the calibrator's fractional `q`, `u`."""

    x: np.ndarray
    ok: np.ndarray
    q: np.ndarray
    u: np.ndarray
    settings: dict = field(default_factory=dict)


def _per_time(index, n, values):
    out = np.zeros((n,) + values.shape[1:], values.dtype)
    np.add.at(out, index, values)
    return out


@core_profile.timed("solve")
def xfparang_qu_solve(ld):
    """snelkat's `Xfparang+QU` on loaded arrays (research/polcal-strategies-97.md):
    per interval and time, the cross hands `(XY + conj(YX)) / 2` averaged over
    baselines with the cells' weights trace a line through the complex plane
    as the parallactic angle turns the calibrator's Q, U; per channel the
    least-squares slope of that line (imaginary part on real part, with an
    intercept, which takes the leakage offset) gives `x = exp(i arctan
    slope)`. The cross hands turned by `-x`, over the model's Stokes I, are
    then fitted over every channel at once as `-Q sin 2psi + U cos 2psi`
    plus one offset per channel (`psi` the baselines' mean angle of P at
    that time). A channel with fewer than three times is not solved."""
    ntime = len(ld.keys)
    nchan = ld.data.shape[1]
    flag = ld.flag | ld.flag_row[:, None, None]
    w = np.where(flag, 0.0, ld.weights)
    d, m = ld.data, ld.model
    a_p = np.asarray(ld.angles[0], float)
    x = np.ones((ntime, nchan), np.complex128)
    ok = np.zeros((ntime, nchan), bool)
    q = np.full(ntime, np.nan)
    u = np.full(ntime, np.nan)
    tb = np.asarray(ld.time_bin)
    time = np.asarray(ld.cols["TIME"], float)
    for k in range(ntime):
        rows = np.flatnonzero(tb == k)
        if not len(rows):
            continue
        ut, ti = np.unique(time[rows], return_inverse=True)
        nt = len(ut)
        wxy, wyx = w[rows, :, 1], w[rows, :, 2]
        num = _per_time(ti, nt, wxy * d[rows, :, 1] + wyx * np.conj(d[rows, :, 2]))
        den = _per_time(ti, nt, wxy + wyx)
        live = den > 0
        z = num / np.where(live, den, 1.0)
        wi = w[rows, :, 0] + w[rows, :, 3]
        mi = _per_time(ti, nt, wi * (m[rows, :, 0] + m[rows, :, 3]).real / 2)
        wsum = _per_time(ti, nt, wi)
        model_i = mi / np.where(wsum > 0, wsum, 1.0)
        live &= np.abs(model_i) > 0
        c2 = _per_time(ti, nt, np.cos(2 * a_p[rows]))
        s2 = _per_time(ti, nt, np.sin(2 * a_p[rows]))
        psi = 0.5 * np.arctan2(s2, c2)
        for c in range(nchan):
            use = live[:, c]
            if use.sum() < 3:
                continue
            re, im = z[use, c].real, z[use, c].imag
            re0, im0 = re - re.mean(), im - im.mean()
            sxx = float(np.sum(re0 * re0))
            if sxx <= 0:
                continue
            x[k, c] = np.exp(1j * np.arctan(float(np.sum(re0 * im0)) / sxx))
            ok[k, c] = True
        if not ok[k].any():
            continue
        good = live & ok[k][None, :]
        r = (z * np.conj(x[k])[None, :]).real / np.where(good, model_i, 1.0)
        ti_g, ch_g = np.nonzero(good)
        cols = np.unique(ch_g)
        a = np.zeros((len(ti_g), 2 + len(cols)))
        a[:, 0] = -np.sin(2 * psi[ti_g])
        a[:, 1] = np.cos(2 * psi[ti_g])
        a[np.arange(len(ti_g)), 2 + np.searchsorted(cols, ch_g)] = 1.0
        sol = np.linalg.lstsq(a, r[ti_g, ch_g], rcond=None)[0]
        q[k], u[k] = sol[0], sol[1]
    return XfQUSolution(x=x, ok=ok, q=q, u=u, settings=dict(ld.settings))


def xfparang_qu(
    ms, *, field_id, solint="inf", combine="scan", average_time=False,
    **load_options,
):  # fmt: skip
    """CARACal's `polcal(poltype='Xfparang+QU')` on the polarised calibrator
    (issue #97; CASA ignores the refant for X). Returns `(CalTable,
    XfQUSolution, Loaded)`; the table is CASA's `Xfparang Jones` (`CPARAM
    (nchan, 1)`, the array value on every antenna, `ANTENNA2 = -1`, SNR and
    PARAMERR 0 as CASA writes them) with the table keyword `QU = {"QU":
    [[Q], [U]]}` per window. The parallactic angle must turn over the
    interval: without coverage the line has no direction and Q, U are not
    determined."""
    ld, _ = _chunked(
        ms, None, per_channel=True, what=f"Xfparang+QU field {field_id}",
        field_id=field_id, solved="Xf", solint=solint, combine=combine,
        average_time=average_time, **load_options,
    )  # fmt: skip
    if ld.angles is None:
        raise ValueError("Xfparang+QU needs parang (the angles of P)")
    sol = xfparang_qu_solve(ld)
    if not sol.ok.any():
        raise cal_gain.NoSolutions(
            f"Xfparang+QU wrote no solutions for field {field_id}: it needs at "
            "least three times with parallactic-angle coverage"
        )
    ntime, nant, nchan = len(ld.keys), ld.nant, len(ld.freq)
    values = np.broadcast_to(sol.x[:, None, :, None], (ntime, nant, nchan, 1))
    flags = np.broadcast_to(~sol.ok[:, None, :, None], (ntime, nant, nchan, 1))
    zero = np.zeros((ntime, nant, nchan, 1))
    table = _table("Xfparang", ld, values, flags, zero, zero, -1, ntime, False)
    good = np.isfinite(sol.q)
    q, u = float(np.mean(sol.q[good])), float(np.mean(sol.u[good]))
    table.keywords["QU"] = {"QU": np.array([[q], [u]])}
    sol.settings.update({
        "q": q, "u": u, "p": float(np.hypot(q, u)),
        "chi_deg": float(np.degrees(0.5 * np.arctan2(u, q))),
        "x_mean_deg": float(np.degrees(np.angle(np.mean(sol.x[sol.ok])))),
    })  # fmt: skip
    return table, sol, ld


# -- polfromgain ------------------------------------------------------------


@dataclass
class PolFromGainAntenna:
    """One antenna's fit of `polfromgain`: `ok`, fractional `q`, `u`, the
    mean squared gain ratio `r2`, its angle coverage (rad) and samples, and
    `reason` when it was not used."""

    ok: bool
    q: float = 0.0
    u: float = 0.0
    r2: float = float("nan")
    coverage: float = 0.0
    nsamp: int = 0
    reason: str = ""


def polfromgain_angle(times_s, ra_rad, dec_rad, itrf_xyz_m):
    """`polfromgain`'s parallactic angle (rad) at an antenna, as CASA 6.7.6's
    task computes it, which is not `parallactic_angle_casa`: the hour angle
    from the local apparent sidereal time (casacore's GAST, `gst94`, plus
    the antenna's longitude) minus the J2000 right ascension of the table's
    DELAY_DIR, the WGS84 (geodetic) latitude, and the J2000 declination; no
    apparent place. Values below zero are lifted by 2 pi when the latitude
    is below the declination (CASA's guard against the +-180 cycle)."""
    import erfa

    sky = _casa_sky(np.atleast_1d(np.asarray(times_s, float)), ra_rad, dec_rad)
    x, y, z = (float(v) for v in itrf_xyz_m)
    _, lat, _ = erfa.gc2gd(1, np.array([x, y, z]))
    last = np.mod(sky["gst"] + np.arctan2(y, x), 2 * np.pi)
    h = last - ra_rad
    pa = np.arctan2(
        np.cos(lat) * np.sin(h),
        np.sin(lat) * np.cos(dec_rad) - np.cos(lat) * np.sin(dec_rad) * np.cos(h),
    )
    if lat < dec_rad:
        pa = np.where(pa < 0.0, pa + 2 * np.pi, pa)
    return pa


def polfromgain_fit(gx, gy, flag, angle, minpacov_rad):
    """CASA's per-antenna fit of `polfromgain`: the squared amplitude ratio
    `|gx/gy|^2` against `1, cos 2a, sin 2a` by least squares, flagged
    samples zeroed (rows kept, as CASA keeps them); `q = c1 / c0 / 2`,
    `u = c2 / c0 / 2`. Fewer than 3 unflagged samples, coverage below
    `minpacov_rad` or `c0 < 0` leave the antenna out."""
    flag = np.asarray(flag, bool)
    angle = np.asarray(angle, float)
    nsamp = int(np.sum(~flag))
    if nsamp < 3:
        return PolFromGainAntenna(False, nsamp=nsamp, reason="fewer than 3 samples")
    cover = float(abs(angle[~flag].max() - angle[~flag].min()))
    if cover < minpacov_rad:
        return PolFromGainAntenna(
            False, coverage=cover, nsamp=nsamp, reason="parallactic coverage"
        )
    a = np.ones((len(angle), 3))
    a[:, 1] = np.cos(2 * angle)
    a[:, 2] = np.sin(2 * angle)
    a[flag] = 0.0
    ax, ay = np.abs(gx).astype(float), np.abs(gy).astype(float)
    ax[ax == 0.0] = 1.0
    ay[ay == 0.0] = 1.0
    ratio2 = np.square(ax / ay)
    ratio2[flag] = 0.0
    c = np.linalg.lstsq(a, ratio2, rcond=None)[0]
    if c[0] < 0.0:
        return PolFromGainAntenna(
            False, r2=float(c[0]), coverage=cover, nsamp=nsamp, reason="unphysical"
        )
    return PolFromGainAntenna(
        True, q=float(c[1] / c[0] / 2), u=float(c[2] / c[0] / 2), r2=float(c[0]),
        coverage=cover, nsamp=nsamp,
    )  # fmt: skip


def _remove_pol(params, rows, angle, q, u):
    """CASA's `rempol`: divide gx by `sqrt(1 + Qpsi)` and gy by
    `sqrt(1 - Qpsi)`, `Qpsi = q cos 2a + u sin 2a` (the first channel, as
    CASA's task does)."""
    qpsi = q * np.cos(2 * angle) + u * np.sin(2 * angle)
    params[rows, 0, 0] /= np.sqrt(1.0 + qpsi)
    params[rows, 0, 1] /= np.sqrt(1.0 - qpsi)


def polfromgain(ms, table, *, paoffset_deg=0.0, minpacov_deg=30.0, remove=True):
    """CASA's `polfromgain` (issue #97, CARACal's strategy 3 first step): a
    calibrator's fractional Q, U from the parallactic-angle modulation of
    the X/Y gain amplitude ratio of a G table solved against an unpolarised
    model (`smodel=[1, 0, 0, 0]`, `parang=False`). Per field and window,
    each antenna's fit (`polfromgain_fit`) on the first channel; Q, U are
    the mean over the antennas that passed. Returns `(result, corrected)`:
    `result` as CASA returns it, `{field name: {"Spw<i>": [1, Q, U, 0],
    "SpwAve": [1, Qm, Um, 0]}}` plus `"antennas"` with every fit, and
    `corrected`, when `remove`, a copy of the table with the polarisation
    divided out of the gains (antennas that failed get the field's mean).
    A fractional polarisation of 1 or more is refused, as CASA refuses it.
    The angle is `polfromgain_angle` plus FEED's RECEPTOR_ANGLE (the last
    FEED row per antenna and window, as CASA reads it) and `paoffset_deg`."""
    ms = Path(ms)
    tab = table if isinstance(table, caltable.CalTable) else caltable.read(table)
    if tab.float_param:
        raise ValueError(f"polfromgain needs a complex G table, not {tab.vis_cal}")
    params = tab.params.astype(np.complex128)
    if params.shape[1] != 1 or params.shape[2] != 2:
        raise ValueError(
            "polfromgain needs a G table with one channel and two "
            f"correlations, not {list(params.shape[1:])}"
        )
    flags = tab.flags
    with core_ms.open_table(ms / "ANTENNA") as t:
        xyz = np.asarray(t.getcol("POSITION"), float)
    with core_ms.open_table(ms / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
    nant = len(xyz)
    with core_ms.open_table(ms / "FEED") as t:
        fant = np.asarray(t.getcol("ANTENNA_ID"), int)
        fspw = np.asarray(t.getcol("SPECTRAL_WINDOW_ID"), int)
        fang = np.asarray(t.getcol("RECEPTOR_ANGLE"), float)
    nspw = 1 + max(
        int(fspw.max(initial=0)), int(tab.column("SPECTRAL_WINDOW_ID").max())
    )
    recept = np.zeros((nant, nspw))
    for a, s, ang in zip(fant, fspw, fang):
        # SPECTRAL_WINDOW_ID -1 is every window
        recept[a, s if s >= 0 else slice(None)] = np.asarray(ang).reshape(-1)[0]
    dirs = [
        np.asarray(d, float).reshape(-1)[:2]
        for d in tab.subtables["FIELD"]["DELAY_DIR"]
    ]
    fld = tab.column("FIELD_ID").astype(int)
    spw = tab.column("SPECTRAL_WINDOW_ID").astype(int)
    ant = tab.column("ANTENNA1").astype(int)
    time = tab.column("TIME").astype(float)
    offset = np.radians(paoffset_deg)
    minpacov = np.radians(minpacov_deg)
    result = {}
    for f in np.unique(fld):
        ra, dec = dirs[f]
        name = names[f]
        entry = {}
        fits = {}
        means = []
        for s in np.unique(spw):
            angles, used = {}, []
            per_ant = {}
            for a in range(nant):
                rows = np.flatnonzero((fld == f) & (spw == s) & (ant == a))
                if not len(rows):
                    continue
                angle = polfromgain_angle(time[rows], ra, dec, xyz[a]) + recept[a, s]
                angle = angle + offset
                angles[a] = (rows, angle)
                flag = flags[rows, 0, 0] | flags[rows, 0, 1]
                fit = polfromgain_fit(
                    params[rows, 0, 0], params[rows, 0, 1], flag, angle, minpacov
                )
                per_ant[a] = fit
                if fit.ok:
                    used.append(a)
                    if remove:
                        if np.hypot(fit.q, fit.u) >= 1.0:
                            raise ValueError(
                                f"polfromgain: spurious fractional polarisation "
                                f"on antenna {a} (field {name}, spw {s})"
                            )
                        _remove_pol(params, rows, angle, fit.q, fit.u)
            fits[f"Spw{s}"] = {str(a): vars(v) for a, v in per_ant.items()}
            if not used:
                warnings.warn(
                    f"polfromgain: no good polarisation solutions for field "
                    f"{name} spw {s}", stacklevel=2,
                )  # fmt: skip
                continue
            q = float(np.mean([per_ant[a].q for a in used]))
            u = float(np.mean([per_ant[a].u for a in used]))
            entry[f"Spw{s}"] = [1.0, q, u, 0.0]
            means.append((q, u))
            if remove and np.hypot(q, u) < 1.0:
                for a, (rows, angle) in angles.items():
                    if a not in used:
                        _remove_pol(params, rows, angle, q, u)
        if means:
            qm, um = np.mean(means, axis=0)
            entry["SpwAve"] = [1.0, float(qm), float(um), 0.0]
        entry["antennas"] = fits
        result[name] = entry
    corrected = None
    if remove:
        import copy

        corrected = copy.deepcopy(tab)
        corrected.main["CPARAM"] = [p.astype(np.complex64) for p in params]
    return result, corrected


def polfromgain_main(argv):
    """`snel polfromgain MS TABLE [--caltable OUT] [--paoffset DEG]
    [--minpacov DEG]`: CASA's polfromgain; JSON on stdout."""
    import argparse
    import json

    parser = argparse.ArgumentParser(
        prog="snel polfromgain",
        description="A calibrator's fractional Q, U from the parallactic "
        "modulation of a G table's X/Y gain ratio (CASA's polfromgain).",
    )
    parser.add_argument("ms")
    parser.add_argument("table")
    parser.add_argument("--caltable", help="write a copy with the polarisation removed")
    parser.add_argument(
        "--paoffset", type=float, default=0.0, help="degrees (default 0)"
    )
    parser.add_argument(
        "--minpacov", type=float, default=30.0,
        help="minimum parallactic coverage per antenna, degrees (default 30)",
    )  # fmt: skip
    args = parser.parse_args(argv)
    if args.caltable and Path(args.caltable).exists():
        raise SystemExit(f"{args.caltable} exists; choose another name or delete it")
    try:
        result, corrected = polfromgain(
            args.ms, args.table, paoffset_deg=args.paoffset,
            minpacov_deg=args.minpacov, remove=bool(args.caltable),
        )  # fmt: skip
    except (OSError, ValueError) as exc:
        raise SystemExit(f"snel polfromgain: {exc}") from exc
    if corrected is not None:
        caltable.write(corrected, args.caltable)
    print(json.dumps(result, indent=2))
    return 0


# -- Df ---------------------------------------------------------------------


DF_POLTYPES = ("Df", "Dflls")


@dataclass
class DfSolution:
    """Leakages `(interval, chan, ant, 2)` (d_x, d_y), referenced as CASA
    does, flags, snelkat's errors and SNR (`1/err`, CASA's `formSolveSNR`)."""

    d: np.ndarray
    flags: np.ndarray
    err: np.ndarray
    snr: np.ndarray
    var_re: np.ndarray
    var_im: np.ndarray
    chi2: np.ndarray
    neq: np.ndarray
    npar: np.ndarray
    refant_used: np.ndarray
    gauge_fixed: bool
    settings: dict = field(default_factory=dict)


def _flex_order(refants, positions):
    """The primary refant(s), then the others by distance from the first
    (CASA's flex priority list)."""
    first = refants[0]
    dist = np.linalg.norm(positions - positions[first], axis=1)
    rest = [int(a) for a in np.argsort(dist, kind="stable") if a not in refants]
    return list(refants) + rest


def unpolarised_gauge(model, flag, tol=1e-6):
    """`(degenerate, rho)`: whether `rho = M_YY / M_XX` is one value over
    the unflagged cells (then the leakages have a free complex number,
    `leakage.rs`), and that value."""
    ok = ~flag[..., 0] & ~flag[..., 3] & (np.abs(model[..., 0]) > 0)
    if not ok.any():
        return True, 1.0
    rho = model[..., 3][ok] / model[..., 0][ok]
    r0 = np.median(rho.real) + 1j * np.median(rho.imag)
    degenerate = bool(np.max(np.abs(rho - r0)) <= tol * max(1.0, abs(r0)))
    return degenerate, complex(r0)


def _no_reference(refant):
    return refant is None or (isinstance(refant, str) and refant.strip() == "")


def _refant_order(names, positions, refant):
    """`(refants, order)`: the refant(s) and CASA's flex list; with no
    refant (issue #97, `Dflls` with `refant=''`) none and every antenna in
    index order (used only by a degenerate gauge, which is then refused)."""
    if _no_reference(refant):
        return [], list(range(len(names)))
    refants = _refant_index(names, refant)
    return refants, _flex_order(refants, positions)


def _check_reference(degenerate, refants):
    if degenerate and not refants:
        raise ValueError(
            "Df with no refant: the calibrator is unpolarised, so the leakages "
            "have a free complex number and need a refant"
        )


def df_solve(ld, refant=0, minsnr=3.0, minblperant=4, gauge=None, exact=0):
    """The Df solve on loaded arrays (`leakage.rs`), then CASA's
    subtractive reference and `minsnr` (SNR = 1/err). `gauge` (task W3b):
    `unpolarised_gauge`'s result over the whole field, when `ld` is a
    chunk of it. `refant=None` (issue #97): no reference, for a polarised
    calibrator only. `exact` (issue #418): that many fixed-point steps
    towards the full Jones product (`_df_exact`)."""
    refants, order = _refant_order(ld.names, ld.positions, refant)
    if gauge is None:
        gauge = unpolarised_gauge(ld.model, ld.flag | ld.flag_row[:, None, None])
    degenerate, rho = gauge
    _check_gauge(degenerate, rho)
    _check_reference(degenerate, refants)
    raw = _df_kernel(ld, order, minblperant, degenerate)
    raw = _df_exact(ld, raw, order, minblperant, degenerate, exact)
    return _df_finish(raw, ld.settings, refants, order, degenerate, minsnr, minblperant)


EXACT_ITERATIONS = 3


def _df_exact(ld, raw, order, minblperant, degenerate, iterations):
    """Issue #418 (research/df-exact-418.md): the leakage solve against the
    full product `D_p M D_q^H`, `D = [[1, d_x], [d_y, 1]]`, whose cross
    hands are the linear model plus `d_x,p conj(d_y,q) M_YX` (XY) and
    `d_y,p conj(d_x,q) M_XY` (YX). A fixed-point step subtracts those terms,
    with the current leakages (flagged ones as 0), from the data's cross
    hands and repeats the linear solve; the step contracts by about
    `|d|^2 p`, so three steps from the linear answer reach the exact one
    to rounding. On an unpolarised model the terms are 0 and nothing
    changes. The kernel's flags, errors and chi2 are those of the last
    step."""
    if not iterations:
        return raw
    from dataclasses import replace

    a1 = np.asarray(ld.cols["ANTENNA1"], np.int64)
    a2 = np.asarray(ld.cols["ANTENNA2"], np.int64)
    tb = np.asarray(ld.time_bin, np.int64)
    m_xy = ld.model[:, :, 1].astype(np.complex128)
    m_yx = ld.model[:, :, 2].astype(np.complex128)
    nonfinite = raw.get(cal_gain.NONFINITE, 0)
    for _ in range(int(iterations)):
        d = np.where(raw["flags"], 0.0, raw["d"])  # (interval, chan, ant, 2)
        dp = d[tb, :, a1]  # (row, chan, 2)
        dq = d[tb, :, a2]
        data = ld.data.astype(np.complex128)
        data[:, :, 1] -= dp[..., 0] * np.conj(dq[..., 1]) * m_yx
        data[:, :, 2] -= dp[..., 1] * np.conj(dq[..., 0]) * m_xy
        step = replace(ld, data=data.astype(ld.data.dtype))
        raw = _df_kernel(step, order, minblperant, degenerate)
    raw[cal_gain.NONFINITE] = nonfinite
    return raw


def _check_gauge(degenerate, rho):
    if degenerate and abs(rho - 1) > 1e-6:
        raise ValueError(
            f"Df: the model's M_YY / M_XX is the constant {rho}, so the leakages "
            "are not determined; a polarised calibrator needs parallactic coverage"
        )


@core_profile.timed("solve")
def _df_kernel(ld, order, minblperant, degenerate):
    """The Df kernel on loaded arrays: per (interval, channel) arrays."""
    ntime = len(ld.keys)
    nrow, nchan = ld.data.shape[:2]
    nant = ld.nant
    n = ntime * nchan
    d = np.zeros(4 * n * nant)
    fl = np.zeros(2 * n * nant, np.uint8)
    vr = np.zeros(2 * n * nant)
    vi = np.zeros(2 * n * nant)
    chi2 = np.zeros(n)
    neq = np.zeros(n)
    npar = np.zeros(n)
    gauge = np.zeros(n, np.int64)
    arrays, nonfinite = _flat(ld)
    _ext().cal_df_solve(
        nrow,
        nchan,
        ntime,
        nant,
        *arrays,
        int(minblperant),
        bool(degenerate),
        order,
        d,
        fl,
        vr,
        vi,
        chi2,
        neq,
        npar,
        gauge,
    )
    return {
        "d": d.view(np.complex128).reshape(ntime, nchan, nant, 2),
        "flags": fl.reshape(ntime, nchan, nant, 2).astype(bool),
        "vr": vr.reshape(ntime, nchan, nant, 2),
        "vi": vi.reshape(ntime, nchan, nant, 2),
        "chi2": chi2.reshape(ntime, nchan),
        "neq": neq.reshape(ntime, nchan),
        "npar": npar.reshape(ntime, nchan),
        "gauge": gauge.reshape(ntime, nchan),
        cal_gain.NONFINITE: nonfinite,
    }


def _df_finish(raw, settings, refants, order, degenerate, minsnr, minblperant):
    """CASA's subtractive reference, errors, SNR and `minsnr` on the
    kernel's arrays over every interval and channel."""
    d, flags, vr, vi = raw["d"], raw["flags"], raw["vr"], raw["vi"]
    chi2, neq, npar, gauge = raw["chi2"], raw["neq"], raw["npar"], raw["gauge"]
    ntime, nchan = chi2.shape
    used = gauge.copy()
    if not degenerate and not refants:
        used[:] = -1  # issue #97: no reference (CASA's refant='')
    elif not degenerate:
        # CASA's case D: d_x,p -= d_x,r; d_y,p += conj(d_x,r), per channel, with
        # the first refant of the flex list unflagged in the channel.
        for t in range(ntime):
            for c in range(nchan):
                for r in order:
                    if not flags[t, c, r].any():
                        z = d[t, c, r, 0]
                        d[t, c, :, 0] -= z
                        d[t, c, :, 1] += np.conj(z)
                        used[t, c] = r
                        break
                else:
                    used[t, c] = -1
    red = chi2 / np.maximum(neq - npar, 1)
    err = np.sqrt(np.maximum(red[..., None, None], 0) * (vr + vi) / 2)
    with np.errstate(divide="ignore"):
        snr = np.where(err > 0, 1.0 / np.where(err > 0, err, 1), np.inf)
    # The gauge antenna's d_x is held at 0 (its error 0): it is not a failed
    # solution, as CASA's own error for it, before referencing, is finite.
    good = ~flags & (snr > minsnr)
    flags = ~good
    snr_out = np.where(np.isfinite(snr), snr, 0.0)
    return DfSolution(
        d=d,
        flags=flags,
        err=err,
        snr=snr_out,
        var_re=vr,
        var_im=vi,
        chi2=chi2,
        neq=neq,
        npar=npar,
        refant_used=used,
        gauge_fixed=bool(degenerate),
        settings={
            **_summed_settings(settings, [raw]),
            "refant": refants,
            "minsnr": float(minsnr),
            "minblperant": int(minblperant),
        },
    )


def _kept(passes, get):
    """`get` through `passes` (a `snel.cal_chunks.PassCache`): a chunk is
    loaded once and its arrays are read back for every later pass."""

    def kept(reader, chunk):
        arr = passes.get(id(chunk))
        if arr is None:
            arr = get(reader, chunk)
            passes.put(id(chunk), arr)
        return arr

    return kept


def _df_chunks(
    fld, chunks, get, refants, order, minsnr, minblperant, min_data_fraction,
    exact=0,
):  # fmt: skip
    """`df` over chunks: the gauge test over the whole field
    (`snel.cal_chunks.gauge`, three passes over the chunks), then the solve
    of each chunk. Returns `(DfSolution, data fraction or None, row_w)`."""
    from . import cal_chunks

    def cells():
        # Averaged in time: the model averaged with one weight shared by
        # the correlations (research/df-gauge.md).
        with core_ms.open_table(fld.ms) as reader:
            for c in chunks:
                arr = get(reader, c)
                c_ld = fld.chunk_loaded(c, arr)
                row = c_ld.flag_row[:, None, None]
                if "gauge_model" in arr:
                    yield arr["gauge_model"], arr["gauge_flag"] | row
                else:
                    yield c_ld.model, c_ld.flag | row
                del arr, c_ld

    degenerate, rho = cal_chunks.gauge(cells)
    _check_gauge(degenerate, rho)
    _check_reference(degenerate, refants)
    ntime, nchan, nant = len(fld.keys), len(fld.freq), len(fld.names)
    raw = {
        "d": np.empty((ntime, nchan, nant, 2), np.complex128),
        "flags": np.empty((ntime, nchan, nant, 2), bool),
        "vr": np.empty((ntime, nchan, nant, 2)),
        "vi": np.empty((ntime, nchan, nant, 2)),
        "chi2": np.empty((ntime, nchan)),
        "neq": np.empty((ntime, nchan)),
        "npar": np.empty((ntime, nchan)),
        "gauge": np.empty((ntime, nchan), np.int64),
    }
    frac = np.empty((ntime, nchan)) if min_data_fraction is not None else None
    row_w = np.zeros(len(fld.rows))
    raw[cal_gain.NONFINITE] = 0
    for c, c_ld in _each_chunk(fld, chunks, get, row_w):
        part = _df_kernel(c_ld, order, minblperant, degenerate)
        # A chunk is whole intervals or channels of one: its solve is whole.
        part = _df_exact(c_ld, part, order, minblperant, degenerate, exact)
        raw[cal_gain.NONFINITE] += part.pop(cal_gain.NONFINITE)
        for key, value in part.items():
            _place(raw[key], c, value)
        if frac is not None:
            _place(frac, c, data_fraction(c_ld))
    sol = _df_finish(raw, fld.settings, refants, order, degenerate, minsnr, minblperant)
    return sol, frac, row_w


def df(
    ms,
    *,
    field_id,
    solint="inf",
    combine="scan",
    refant=0,
    minsnr=3.0,
    minblperant=4,
    min_data_fraction=None,
    budget=None,
    average_time=False,
    poltype="Df",
    exact=False,
    **load_options,
):
    """CARACal's Df: `polcal(poltype='Df')` on the (unpolarised) leakage
    calibrator (`parang=True` always). Returns `(CalTable, DfSolution,
    Loaded)`; the table is CASA's `Df Jones` (`CPARAM (nchan, 2)`,
    `ANTENNA2` the refant used). `min_data_fraction` (task C6w, C6's owner
    decision 3; None: off, the default) flags every leakage of a channel
    and interval whose unflagged cross-hand cells are below that fraction
    of the interval's cross-hand cells (rows not flagged as a whole). This
    is snelkat's rule: CASA has none (its flags in such channels come from its
    iterative solver, research/c6w-polwire.md). `budget` (task W3b): chunks
    of whole intervals or of channels of one interval, the gauge test over
    the whole field first (`snel.cal_chunks.gauge`). `average_time` (task
    E2) as `kcross`; the gauge test and `min_data_fraction` then see the
    averaged cells, the gauge test the model averaged with one weight
    shared by the correlations (research/df-gauge.md). `poltype='Dflls'`
    (issue #97, research/polcal-strategies-97.md): CASA's `Dflls`, the same
    solve (snelkat's solve is the linear least squares CASA's `Dflls` does)
    written as `DfLLS Jones`, which `snel.cal_apply` applies as a general
    Jones by its full inverse; `refant=None` there gives no reference
    (CARACal's `refant=''`), for a polarised calibrator only. `exact`
    (issue #418, research/df-exact-418.md; Dflls only, whose table is
    applied by its full inverse): the solve against the full Jones product,
    `EXACT_ITERATIONS` fixed-point steps from the linear answer."""
    if poltype not in DF_POLTYPES:
        raise ValueError(f"Df poltype {poltype!r}: one of {DF_POLTYPES}")
    if exact and poltype != "Dflls":
        raise ValueError(
            "Df exact needs poltype Dflls: a Df table is applied by CASA's linear "
            "approximation, so an exact solve would not match its apply"
        )
    iterations = EXACT_ITERATIONS if exact else 0
    if _no_reference(refant) and poltype != "Dflls":
        raise ValueError("Df needs a refant; only poltype Dflls takes none")
    ld, parts = _chunked(
        ms, budget, per_channel=True, what=f"Df field {field_id}",
        field_id=field_id, solved="Df", solint=solint, combine=combine,
        average_time=average_time, gauge_model=average_time, **load_options,
    )  # fmt: skip
    if parts is None:
        sol = df_solve(
            ld, refant=refant, minsnr=minsnr, minblperant=minblperant, exact=iterations
        )
        frac = data_fraction(ld) if min_data_fraction is not None else None
    else:
        from . import cal_chunks

        fld, (chunks, get) = ld, parts
        refants, order = _refant_order(fld.names, fld.positions, refant)
        # Issue #478: Df reads its chunks four times (the gauge test's three
        # passes, then the solve). Averaged chunks are compact, so the first
        # pass keeps each one's arrays in scratch files beside the MS and the
        # other passes take them back as loaded (bit for bit; one chunk is
        # kept in memory by `_PolField.chunks`).
        passes = (
            cal_chunks.PassCache(fld.ms) if average_time and len(chunks) > 1 else None
        )
        try:
            sol, frac, row_w = _df_chunks(
                fld, chunks, get if passes is None else _kept(passes, get), refants,
                order, minsnr, minblperant, min_data_fraction, iterations,
            )  # fmt: skip
        finally:
            if passes is not None:
                passes.close()
        ld = fld.loaded({"row_w": row_w})
    if min_data_fraction is not None:
        low = frac < float(min_data_fraction)
        sol.flags = sol.flags | low[:, :, None, None]
        sol.settings["min_data_fraction"] = float(min_data_fraction)
        sol.settings["data_fraction_flagged_channels"] = int(low.sum())
    if sol.flags.all():
        raise cal_gain.NoSolutions(f"Df wrote no solutions for field {field_id}")
    values = sol.d.transpose(0, 2, 1, 3)
    flags = sol.flags.transpose(0, 2, 1, 3)
    err = sol.err.transpose(0, 2, 1, 3)
    snr = sol.snr.transpose(0, 2, 1, 3)
    used = sol.refant_used
    ref = np.array([int(u[u >= 0][0]) if (u >= 0).any() else -1 for u in used])
    kind = "DfLLS" if poltype == "Dflls" else "Df"
    sol.settings["poltype"] = poltype
    if exact:
        sol.settings["exact_iterations"] = iterations
    table = _table(kind, ld, values, flags, snr, err, ref, len(ld.keys), False)
    return table, sol, ld


def data_fraction(ld):
    """`(interval, chan)`: unflagged cross-hand cells over the cross-hand
    cells of the rows not flagged as a whole (Df's `min_data_fraction`)."""
    ntime = len(ld.keys)
    live = ~ld.flag_row
    cross = ~ld.flag[:, :, 1:3]  # (row, chan, 2)
    good = np.zeros((ntime, ld.flag.shape[1]))
    total = np.zeros(ntime)
    np.add.at(good, ld.time_bin[live], cross[live].sum(axis=-1))
    np.add.at(total, ld.time_bin[live], 2.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(total[:, None] > 0, good / total[:, None], 0.0)


def clip_df(table, limit=0.6):
    """CARACal's `flagdata(vis=Df, mode='clip', clipminmax=[-0.6, 0.6],
    datacolumn='CPARAM')`: flag leakages whose amplitude exceeds `limit`.
    Returns a new table and the number of newly flagged parameters."""
    params = table.params
    flags = table.flags
    new = flags | (np.abs(params) > limit)
    main = dict(table.main)
    main["FLAG"] = [f for f in new]
    out = caltable.CalTable(
        table.vis_cal, main, table.subtables, dict(table.keywords), list(table.info)
    )
    return out, int(new.sum() - flags.sum())


def flag_channels(table, mask):
    """Flag every solution of `table` in the channels `mask` (bool per
    channel; issue #92, Xf and Df in B's filled channels). Returns a new
    table and the number of newly flagged parameters; values are kept."""
    flags = table.flags
    mask = np.asarray(mask, bool)
    if mask.shape != (flags.shape[1],):
        raise ValueError(
            f"a mask of {mask.size} channels for a table of {flags.shape[1]}"
        )
    new = flags | mask[None, :, None]
    main = dict(table.main)
    main["FLAG"] = [f for f in new]
    out = caltable.CalTable(
        table.vis_cal, main, table.subtables, dict(table.keywords), list(table.info)
    )
    return out, int(new.sum() - flags.sum())


__all__ = [
    "FRAMES",
    "KCROSS_ESTIMATORS",
    "LINEAR_FEEDS",
    "P_FLAG_RULES",
    "DfSolution",
    "KcrossSolution",
    "Loaded",
    "XfSolution",
    "apply",
    "clip_df",
    "data_fraction",
    "df",
    "df_solve",
    "feed_types",
    "flag_channels",
    "gpol",
    "kcross",
    "kcross_refine",
    "kcross_solve",
    "load",
    "parallactic_angle",
    "parallactic_angle_casa",
    "parallactic_angle_tete",
    "receptor_angles",
    "rotate",
    "row_angles",
    "spread_flags",
    "unpolarised_gauge",
    "xf",
    "xf_solve",
]
