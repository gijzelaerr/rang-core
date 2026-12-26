# SPDX-License-Identifier: MIT
"""Step L13 (#216): per-channel quality of a line cube against the noise
its Measurement Set predicts (research/spectral-line-scope.md section 3).

For every plane of the cube:

- `rms`: the robust rms of the plane (1.4826 × the median absolute
  deviation from the median, over finite pixels);
- `predicted`: the natural-weighting Stokes I noise from the MS, 1 /
  sqrt(sum of w_I) over the unflagged rows and channels that fall in the
  plane, with w_I = 4 / (1/w_a + 1/w_b) from the two parallel hands
  (WEIGHT_SPECTRUM, else WEIGHT). This assumes CASA's convention, WEIGHT = 1
  / sigma^2 with sigma the rms of the real and of the imaginary part; then
  a naturally weighted dirty image has exactly this noise (tested by a
  direct sum of simulated noise). Robust or uniform weighting raises the
  measured rms above it;
- `ratio`: rms / predicted;
- `flagged`: the fraction of the plane's visibilities (rows × channels ×
  parallel hands) that are flagged;
- `mean`: the mean of the plane, a continuum residual on line-free
  channels (0 for a perfect subtraction).

MS channels belong to the plane whose frequency interval (centre ±
|CDELT3| / 2) holds their centre, so a cube made with `-channels-out`
from groups of channels is matched too. Receipt and watch-page entries
come with the line stage of `snel run` (#218).
"""

import json
from pathlib import Path

import numpy as np

# CORR_TYPE codes of the parallel hands, and Stokes I.
PARALLEL_PAIRS = ((9, 12), (5, 8))  # (XX, YY), (RR, LL)
STOKES_I = 1


class QaError(Exception):
    """Refused: the message says why."""


def robust_rms(plane):
    v = np.asarray(plane, float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        return float("nan")
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


_FITS_DTYPES = {8: ">u1", 16: ">i2", 32: ">i4", 64: ">i8", -32: ">f4", -64: ">f8"}


def cube_planes(path):
    """(planes (nchan, ny, nx) as float64, centre frequencies, |width|)."""
    from astropy.io import fits

    with fits.open(path, memmap=False) as hdul:
        h, data = hdul[0].header, np.asarray(hdul[0].data, float)
    if h.get("CTYPE3") != "FREQ":
        raise QaError(f"{path}: axis 3 is {h.get('CTYPE3')!r}; line qa takes FREQ")
    if data.ndim == 4:
        data = data[0]
    n = data.shape[0]
    freq = h["CRVAL3"] + (np.arange(n) + 1 - h["CRPIX3"]) * h["CDELT3"]
    return data, freq, abs(float(h["CDELT3"]))


def _stream_cube_planes(path):
    """(freq, |width|, iterator yielding each (ny, nx) plane as float64)."""
    from astropy.io import fits

    with open(path, "rb") as fh:
        h = fits.Header.fromfile(fh)
        offset = fh.tell()
    if h.get("CTYPE3") != "FREQ":
        raise QaError(f"{path}: axis 3 is {h.get('CTYPE3')!r}; line qa takes FREQ")
    naxis = int(h.get("NAXIS", 0))
    bitpix = int(h.get("BITPIX", 0))
    can_raw = (
        bitpix in _FITS_DTYPES
        and h.get("BSCALE", 1) == 1
        and h.get("BZERO", 0) == 0
        and naxis in (3, 4)
        and (naxis == 3 or int(h.get("NAXIS4", 1)) == 1)
    )
    if not can_raw:
        planes, freq, width = cube_planes(path)
        return freq, width, iter(planes)
    nx, ny, n = int(h["NAXIS1"]), int(h["NAXIS2"]), int(h["NAXIS3"])
    freq = h["CRVAL3"] + (np.arange(n) + 1 - h["CRPIX3"]) * h["CDELT3"]
    width = abs(float(h["CDELT3"]))
    dt = np.dtype(_FITS_DTYPES[bitpix])
    plane_bytes = nx * ny * dt.itemsize

    def gen():
        with open(path, "rb") as fh:
            fh.seek(offset)
            for _ in range(n):
                raw = fh.read(plane_bytes)
                yield np.frombuffer(raw, dtype=dt).reshape(ny, nx).astype(float)

    return freq, width, gen()


def stokes_i_weight(weight, flag, corr_type):
    """w_I per row and channel (rows, nchan) from weights and flags (rows,
    nchan, ncorr); 0 where a needed hand is flagged or has no weight."""
    corr = [int(c) for c in corr_type]
    w = np.where(np.asarray(flag, bool), 0.0, np.asarray(weight, float))
    if STOKES_I in corr:
        return w[..., corr.index(STOKES_I)]
    for a, b in PARALLEL_PAIRS:
        if a in corr and b in corr:
            wa, wb = w[..., corr.index(a)], w[..., corr.index(b)]
            with np.errstate(divide="ignore"):
                out = 4.0 / (1.0 / wa + 1.0 / wb)
            return np.where((wa > 0) & (wb > 0), out, 0.0)
    raise QaError(f"correlations {corr}: no Stokes I or parallel hands")


def _has_weight_spectrum(ms, table, ddid, cell):
    from . import core_ms, core_pipeline

    if "WEIGHT_SPECTRUM" not in table.colnames() or not table.nrows:
        core_ms.check_fallback(table, "WEIGHT_SPECTRUM")
        return False
    try:
        return core_pipeline._weight_spectrum_state(ms, table, ddid, cell)
    except core_pipeline.Refused as exc:
        raise QaError(str(exc)) from None


def ms_channel_sums(ms, chunk_rows=4096, field=None, data_desc=0):
    """(CHAN_FREQ, sum of w_I per MS channel, flagged and total counts of
    the parallel hands per channel) over cross-correlation rows of `ms`
    (on `data_desc` and, when given, `field`)."""
    from . import core_ms
    from .formats import flagversions

    ms = Path(ms)
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as sw:
        if sw.nrows != 1:
            raise QaError(f"{ms}: one spectral window expected")
        freq = np.asarray(sw.getcol("CHAN_FREQ")[0], float)
    with core_ms.open_table(ms / "POLARIZATION") as po:
        corr = [int(c) for c in po.getcol("CORR_TYPE", 0, 1)[0]]
    hands = [i for i, c in enumerate(corr) if c in (1, 5, 8, 9, 12)]
    wsum = np.zeros(freq.size)
    nflag = np.zeros(freq.size)
    ntot = np.zeros(freq.size)
    with core_ms.open_table(ms) as t:
        ddid = np.asarray(t.getcol("DATA_DESC_ID")) if t.nrows else np.empty(0, int)
        spectrum = _has_weight_spectrum(ms, t, ddid, (freq.size, len(corr)))
        for lo, n in flagversions.spans(t.nrows, chunk_rows):
            keep = np.asarray(t.getcol("ANTENNA1", lo, n)) != np.asarray(
                t.getcol("ANTENNA2", lo, n)
            )
            if data_desc is not None:
                keep &= ddid[lo : lo + n] == int(data_desc)
            if field is not None:
                keep &= np.asarray(t.getcol("FIELD_ID", lo, n)) == int(field)
            if not keep.any():
                continue
            flag = np.asarray(t.getcol("FLAG", lo, n), bool)[keep]
            flag |= np.asarray(t.getcol("FLAG_ROW", lo, n), bool)[keep, None, None]
            if spectrum:
                weight = t.getcol("WEIGHT_SPECTRUM", lo, n)[keep]
            else:
                weight = np.broadcast_to(
                    t.getcol("WEIGHT", lo, n)[keep, None, :], flag.shape
                )
            wsum += stokes_i_weight(weight, flag, corr).sum(axis=0)
            nflag += flag[..., hands].sum(axis=(0, 2))
            ntot += int(keep.sum()) * len(hands)
    return freq, wsum, nflag, ntot


def channel_qa(cube, ms=None, field=None):
    """The per-plane quality (module docstring) as a dict of lists."""
    freq, width, planes = _stream_cube_planes(cube)
    rms, mean = [], []
    for p in planes:
        rms.append(robust_rms(p))
        mean.append(float(np.nanmean(p)) if np.isfinite(p).any() else float("nan"))
    out = {
        "freq_hz": freq.tolist(),
        "rms": rms,
        "mean": mean,
    }
    if ms is not None:
        mfreq, wsum, nflag, ntot = ms_channel_sums(ms, field=field)
        plane_of = np.floor((mfreq - (freq[0] - width / 2)) / width).astype(int)
        if freq.size > 1 and freq[1] < freq[0]:
            plane_of = np.floor(((freq[0] + width / 2) - mfreq) / width).astype(int)
        inside = (plane_of >= 0) & (plane_of < freq.size)
        w = np.bincount(plane_of[inside], wsum[inside], freq.size)
        f = np.bincount(plane_of[inside], nflag[inside], freq.size)
        t = np.bincount(plane_of[inside], ntot[inside], freq.size)
        with np.errstate(divide="ignore", invalid="ignore"):
            predicted = np.where(w > 0, 1 / np.sqrt(w), np.nan)
            out["predicted"] = predicted.tolist()
            out["ratio"] = (np.asarray(out["rms"]) / predicted).tolist()
            out["flagged"] = np.where(t > 0, f / t, np.nan).tolist()
    return out


def write(cube, out, ms=None, field=None):
    """`channel_qa` written as JSON (schema `snel.line-qa`, version 1),
    with a summary: the median ratio and the worst plane."""
    qa = channel_qa(cube, ms, field=field)
    summary = {"planes": len(qa["rms"])}
    if "ratio" in qa:
        r = np.asarray(qa["ratio"], float)
        if np.isfinite(r).any():
            summary["median_ratio"] = float(np.nanmedian(r))
            summary["worst_plane"] = int(np.nanargmax(r))
            summary["worst_ratio"] = float(np.nanmax(r))
    record = {
        "schema": "snel.line-qa",
        "version": 1,
        "cube": str(Path(cube).resolve()),
        "ms": str(Path(ms).resolve()) if ms else None,
        "summary": summary,
        "channels": qa,
    }
    Path(out).write_text(
        json.dumps(record, indent=1, allow_nan=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return record
