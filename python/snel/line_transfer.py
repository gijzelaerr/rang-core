# SPDX-License-Identifier: MIT
"""Step L4 (#200): the continuum model at the line MS's native channels
(research/spectral-line-scope.md section 3, research/l1-line-gate.md).

Selfcal runs on an averaged copy; its model images (gemclean's
`<name>-model.fits`, or `<name>-000k-model.fits` per output channel) must
then be predicted into MODEL_DATA of the line MS, at its own thousands of
channels, before `snel line subtract`. Two modes:

- `groups` (default): as WSClean 3.7 `-predict` does, each channel of the
  line MS takes the model image of its output-channel group
  (`snel.core_model.write_model_data`, the gemclean binary's predictor and
  rows, so the bits equal `snel image`'s write).
- `polynomial` (`spectral_pol` K, K + 1 ≤ the number of model images): a
  per-pixel polynomial of degree K in x = ν/ν0 − 1 is fitted to the model
  images at their frequencies (CRVAL3 of each image) and evaluated at
  every native channel, so the model has no steps at the group edges. The
  predictor is linear in the image, so MODEL = Σₖ xᵏ Vₖ with Vₖ the
  prediction of coefficient image k at every channel: K + 1 predicts, no
  image per channel.

Cells: XX = YY = I, XY = YX = 0 on the field's cross-correlation rows, as
gemclean writes them. The field's autocorrelation rows (data description 0)
are set to zero, as WSClean 3.7 `-predict` leaves them (gate L-1 row L4,
#200: a model column that held the calibrator model or clearcal's unity
there kept it); other fields' rows keep their values, and a column added
here starts at zero.
"""

import contextlib
import tempfile
from pathlib import Path

import numpy as np

from . import core_model, core_ms, core_writeback

BLOCK_BYTES = 256 << 20


class TransferError(Exception):
    pass


_FREQ_UNITS = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9, "thz": 1e12}


def _freq_scale_hz(unit, path):
    key = unit.lower()
    if key in _FREQ_UNITS:
        return _FREQ_UNITS[key]
    from astropy import units as u

    try:
        return float(u.Unit(unit).to(u.Hz))
    except (ValueError, u.UnitConversionError) as exc:
        raise TransferError(
            f"{path}: CUNIT3 = {unit!r} is not a frequency unit"
        ) from exc


def model_frequencies(paths):
    """Frequency of pixel 1 on each model image's FREQ third axis, in Hz
    (CRVAL3, CRPIX3, CDELT3 in CUNIT3, Hz when absent; issue #575);
    TransferError when an image has no FREQ third axis or a non-frequency
    CUNIT3."""
    from astropy.io import fits

    out = []
    for p in paths:
        if not Path(p).is_file():
            raise TransferError(f"{p}: no such model image")
        h = fits.getheader(p)
        if not str(h.get("CTYPE3", "")).upper().startswith("FREQ"):
            raise TransferError(
                f"{p}: no FREQ axis (CTYPE3), cannot place it in frequency"
            )
        unit = str(h.get("CUNIT3", "") or "").strip() or "Hz"
        scale = _freq_scale_hz(unit, p)
        crval = float(h["CRVAL3"])
        crpix = float(h.get("CRPIX3", 1.0))
        offset = 0.0 if crpix == 1.0 else (1.0 - crpix) * float(h.get("CDELT3", 0.0))
        value = crval if offset == 0.0 else crval + offset
        out.append(value if scale == 1.0 else value * scale)
    return np.asarray(out, float)


def fit_terms(images, freq_hz, order, ref_hz=None):
    """Per-pixel least-squares polynomial coefficients (order + 1, ...) in
    x = ν/ν0 − 1 of `images` (N, ...) at `freq_hz` (N), ν0 their mean by
    default. Returns (terms, ν0)."""
    images = np.asarray(images, float)
    freq = np.asarray(freq_hz, float)
    n = len(freq)
    if order < 0 or order + 1 > n:
        raise TransferError(
            f"spectral_pol {order}: needs 0 ≤ order and order + 1 ≤ {n} model images"
        )
    if len(np.unique(freq)) < order + 1:
        raise TransferError("the model images need distinct frequencies")
    ref = float(np.mean(freq)) if ref_hz is None else float(ref_hz)
    x = freq / ref - 1.0
    basis = np.vander(x, order + 1, increasing=True)  # (N, K+1)
    flat = images.reshape(n, -1)
    terms, *_ = np.linalg.lstsq(basis, flat, rcond=None)
    return terms.reshape((order + 1, *images.shape[1:])), ref


def _write_terms(paths, terms, outdir):
    """Coefficient images with the first model image's header, as
    `<outdir>/term<k>-model.fits`; returns their names (without -model.fits)."""
    from astropy.io import fits

    with fits.open(paths[0], memmap=False) as h:
        header = h[0].header.copy()
        shape = h[0].data.shape
    names = []
    for k, term in enumerate(terms):
        name = Path(outdir) / f"term{k}"
        fits.PrimaryHDU(np.asarray(term, np.float64).reshape(shape), header).writeto(
            f"{name}-model.fits"
        )
        names.append(name)
    return names


def zero_autocorrelations(ms, field, column, stage, data_desc=0, session=None):
    """Zero `column` on `field`'s autocorrelation rows of `data_desc`,
    through the open write session `session` when one is given. Returns the
    number of rows set."""
    if session is None:
        reader = core_ms.open_table(ms)
    else:
        reader = contextlib.nullcontext(session.table)
    with reader as t:
        rows = np.flatnonzero(
            (np.asarray(t.getcol("FIELD_ID")) == field)
            & (np.asarray(t.getcol("ANTENNA1")) == np.asarray(t.getcol("ANTENNA2")))
            & (np.asarray(t.getcol("DATA_DESC_ID")) == data_desc)
        )
        if rows.size == 0:
            return 0
        sample = np.asarray(t.getcol_rows(column, rows[:1]))
        row_bytes = max(8, int(sample.nbytes))
        step = max(1, (64 << 20) // row_bytes)
        dirty = np.zeros(rows.size, dtype=bool)
        for a in range(0, rows.size, step):
            b = min(a + step, rows.size)
            vals = np.asarray(t.getcol_rows(column, rows[a:b]))
            dirty[a:b] = np.any(vals, axis=tuple(range(1, vals.ndim)))
    if not dirty.any():
        return 0
    done = 0
    if session is None:
        writer = core_writeback.WriteBack(ms, stage=stage)
    else:
        writer = contextlib.nullcontext(session)
    with writer as w:
        for start, n in w.chunks():
            lo = np.searchsorted(rows, start)
            hi = np.searchsorted(rows, start + n)
            if lo == hi or not dirty[lo:hi].any():
                continue
            values = np.array(w.read(column, start, n))
            values[rows[lo:hi] - start] = 0
            w.write(column, start, values)
            done += hi - lo
    return done


def transfer(
    ms,
    name,
    field,
    *,
    channels_out=1,
    spectral_pol=None,
    ref_hz=None,
    column="MODEL_DATA",
    epsilon=1e-6,
    wgridding=True,
    stage="line-transfer-model",
    log=None,
):
    """Predict `name`'s model images into `column` of `ms` at its native
    channels; `spectral_pol` None is the `groups` mode. Returns a summary."""
    ms = Path(ms)
    paths = core_model.model_paths(name, channels_out)
    if spectral_pol is None:
        autos = 0  # a column added now holds 0 there

        def after(w):
            nonlocal autos
            autos = zero_autocorrelations(ms, int(field), column, stage, session=w)

        try:
            s = core_model.write_model_data(
                ms, name, int(field), column=column, channels_out=channels_out,
                epsilon=epsilon, wgridding=wgridding, stage=stage,
                after=after,
            )  # fmt: skip
        except ValueError as exc:
            raise TransferError(str(exc)) from None
        return {
            "mode": "groups",
            "channels_out": int(channels_out),
            **s,
            "autocorrelations_zeroed": autos,
        }

    from astropy.io import fits

    freqs = model_frequencies(paths)
    images = []
    for p in paths:
        with fits.open(p, memmap=False) as h:
            images.append(np.asarray(h[0].data, np.float64))
    terms, ref = fit_terms(np.stack(images), freqs, int(spectral_pol), ref_hz)
    try:
        freq, corr, _ = core_model.band(ms, int(field))
        a, b = core_model._hands(corr)
    except ValueError as exc:
        raise TransferError(str(exc)) from None
    x = freq / ref - 1.0
    powers = np.vander(x, int(spectral_pol) + 1, increasing=True).T  # (K+1, nchan)
    nchan, ncorr = len(freq), len(corr)
    with tempfile.TemporaryDirectory(prefix="snel-terms-") as tmp:
        names = _write_terms(paths, terms, tmp)
        del images, terms  # the native predictors own the coefficient images
        rows = core_model.selected_rows(ms, int(field))
        predictors = []
        for n in names:
            try:
                predictors.append(
                    core_model._predictor(
                        ms,
                        n,
                        int(field),
                        data_desc=0,
                        channels_out=1,
                        channel_range=None,
                        average_channels=1,
                        epsilon=epsilon,
                        wgridding=wgridding,
                        single=False,
                    )
                )
            except ValueError as exc:
                raise TransferError(str(exc)) from None
        step = max(1, BLOCK_BYTES // max(1, nchan * 8 * (len(names) + 1)))

        def model_of(uvw):
            out = np.zeros((uvw.shape[0], nchan), np.complex128)
            for k, p in enumerate(predictors):
                out += p["predict"](uvw) * powers[k][None, :]
                # Keep only one term's gridder scratch live at a time.
                p["native"].release_buffers()
            return out.astype(np.complex64)

        def blocks_in(start, n):
            lo = np.searchsorted(rows, start)
            hi = np.searchsorted(rows, start + n)
            for s0 in range(lo, hi, step):
                yield rows[s0 : min(hi, s0 + step)]

        def fill(w, values, start, n):
            done = 0
            for sel in blocks_in(start, n):
                uvw = np.ascontiguousarray(
                    w.read("UVW", int(sel[0]), int(sel[-1] - sel[0] + 1))[sel - sel[0]],
                    np.float64,
                )
                vis = model_of(uvw)
                r = sel - start
                values[r] = 0
                values[r, :, a] = vis
                values[r, :, b] = vis
                done += len(sel)
            return done

        session = core_writeback.WriteBack(ms, stage=stage)
        try:
            core_model.check_blocks(
                ms,
                [p["native"] for p in predictors],
                (sel for chunk in session.chunks() for sel in blocks_in(*chunk)),
            )
        except ValueError as exc:
            raise TransferError(str(exc)) from None
        written = autos = 0
        with session as w:
            added = column not in w.colnames()
            if added:

                def init(start, n):
                    nonlocal written
                    values = np.zeros((n, nchan, ncorr), np.complex64)
                    written += fill(w, values, start, n)
                    return values

                w.ensure_column(column, init=init)
            else:
                w.ensure_column(column, init=None)
                w.start_column(column, [int(field)])
                for start, n in w.chunks():
                    lo = np.searchsorted(rows, start)
                    hi = np.searchsorted(rows, start + n)
                    if lo == hi:
                        continue
                    values = np.array(w.read(column, start, n), np.complex64)
                    written += fill(w, values, start, n)
                    w.write(column, start, values)
                autos = zero_autocorrelations(ms, int(field), column, stage, session=w)
                w.finish_column(column)
    if log:
        log(f"line transfer-model: {written} rows, {nchan} channels, "
            f"polynomial order {spectral_pol} about {ref / 1e6:.6f} MHz")  # fmt: skip
    return {
        "mode": "polynomial",
        "column": column,
        "added": bool(added),
        "channels_out": int(channels_out),
        "spectral_pol": int(spectral_pol),
        "ref_hz": ref,
        "model_freqs_hz": freqs.tolist(),
        "rows_selected": len(rows),
        "rows_written": int(written),
        "channels": nchan,
        "autocorrelations_zeroed": autos,
    }
