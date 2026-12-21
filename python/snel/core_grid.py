# SPDX-License-Identifier: GPL-3.0-or-later
# `kernel_reference` transcribes WSClean 3.6's `makeKaiserBesselKernel`
# (GPL 3, A. R. Offringa and ASTRON): notices in THIRD-PARTY-NOTICES.txt.
"""W-stacking gridder of the snelkat core (research/core-c-gridder.md).

The Rust module ports WSClean 3.6-1's `WStackingGridder` inversion path. This
wrapper adds what WSClean's Measurement Set reader does before gridding
(`stokes_i_reader`), calls the core (`invert`) and writes FITS images in
WSClean's pixel orientation (`write_fits`). Briggs weighting is task B's; the
imaging weights are an input here. The core is reached through the extension
`snel._core` (research/core-j-packaging.md, research/p7-architecture.md).
`invert(..., gridder="wgrid")` uses the exact gridder of DF1/DF2a instead
(research/df2b-wgrid.md); "wstack" stays the default.

`invert` runs on the CPU by default. `SNEL_GRIDDER_DEVICE=gpu` (or
`device="gpu"`) runs the same inversion through `wgpu` (big-plan task X2,
research/x2-wgpu.md) when the extension was built with the cargo feature
`gpu`; `SNEL_GRIDDER_GPU_PRECISION` (or `precision=`) selects `f64`, the
default and the path validated against the archived comparators, or `f32`,
a separately toleranced experimental path. Without the feature or without a
usable adapter the GPU request fails with a RuntimeError; it never falls
back to the CPU silently.
"""

import math
import os

import numpy as np

from . import core

ARCSEC = math.pi / (180.0 * 3600.0)
GRIDDERS = ("wstack", "wgrid")
# The exact gridder's accuracy in the drivers (research/df2b-wgrid.md).
WGRID_EPSILON = 1e-6
N_STATS = 8
STAT_NAMES = (
    "image_weight",
    "gridded_count",
    "visibility_weight_sum",
    "max_gridded_weight",
    "min_w",
    "max_w",
    "psf_normalization",
    "n_w_layers",
)


# The prime factors the GPU FFT takes (core/src/gpu/fft.rs `radices`: fours,
# a two and odd primes up to MAX_RADIX 16); a padded size with any other
# prime factor is refused by the GPU path (issue #400).
GPU_FFT_PRIMES = (2, 3, 5, 7, 11, 13)


def padded_size(n, padding=1.2):
    """WSClean's padded inversion size of an `n`-pixel axis, as the core's
    `grid::Settings::padded_size` computes it: `ceil(n * padding)` rounded up
    to a multiple of four."""
    size = math.ceil(n * float(padding))
    return size + (4 - size % 4) % 4


def gpu_fft_supported(n):
    """Whether the GPU FFT takes a length-`n` axis."""
    rest = int(n)
    for prime in GPU_FFT_PRIMES:
        while rest > 1 and rest % prime == 0:
            rest //= prime
    return rest == 1


def gpu_padding(n, padding=1.2):
    """A padding factor for an `n`-pixel axis whose padded size the GPU FFT
    takes (issue #400): `padding` itself when WSClean's size is supported
    (2000 at 1.2 pads to 2400, unchanged), otherwise the factor that gives
    the next supported multiple of four (2048 at 1.2: 2460 = 4 x 3 x 5 x 41
    becomes 2464 = 2^5 x 7 x 11). The CPU and GPU paths given the same
    factor grid on the same padded size."""
    target = padded_size(n, padding)
    if gpu_fft_supported(target):
        return padding
    while not gpu_fft_supported(target):
        target += 4
    factor = target / n
    while padded_size(n, factor) > target:
        factor = math.nextafter(factor, 0.0)
    while padded_size(n, factor) < target:
        factor = math.nextafter(factor, math.inf)
    if padded_size(n, factor) != target:  # pragma: no cover - arithmetic guard
        raise ValueError(f"no padding factor gives {target} for {n} pixels")
    return factor


DEVICE_ENV = "SNEL_GRIDDER_DEVICE"
PRECISION_ENV = "SNEL_GRIDDER_GPU_PRECISION"
DEVICES = ("cpu", "gpu")
PRECISIONS = ("f64", "f32")
N_GPU_TIMINGS = 14
GPU_TIMING_NAMES = (
    "context_s",
    "compile_s",
    "prepare_s",
    "upload_s",
    "compute_s",
    "download_s",
    "finish_s",
    "gpu_bytes",
    "batches",
    "layers_per_batch",
    "grid_s",
    "fft_s",
    "project_s",
    "bucket_s",
)


def resolve_device(value=None):
    """The gridder device: `value`, else `SNEL_GRIDDER_DEVICE`, else cpu."""
    value = value if value is not None else os.environ.get(DEVICE_ENV, "cpu")
    value = value.strip().lower() or "cpu"
    if value not in DEVICES:
        raise ValueError(f"{DEVICE_ENV} must be one of {DEVICES}, not {value!r}")
    return value


def resolve_precision(value=None):
    """The GPU precision: `value`, else `SNEL_GRIDDER_GPU_PRECISION`, else f64."""
    value = value if value is not None else os.environ.get(PRECISION_ENV, "f64")
    value = value.strip().lower() or "f64"
    if value not in PRECISIONS:
        raise ValueError(f"{PRECISION_ENV} must be one of {PRECISIONS}, not {value!r}")
    return value


def gpu_compiled():
    """Whether this build of `snel._core` carries the wgpu gridder."""
    return hasattr(core.extension(), "grid_invert_gpu")


def gpu_adapter():
    """Description of the adapter the GPU gridder uses (initialising it once);
    RuntimeError when the feature is not compiled or no adapter is usable."""
    ext = core.extension()
    if not hasattr(ext, "grid_gpu_adapter"):
        raise RuntimeError(
            "the GPU gridder is not compiled into snel._core; build the "
            "extension with the cargo feature `gpu` "
            "(maturin develop --release --features gpu)"
        )
    return ext.grid_gpu_adapter()


def gpu_available():
    """(True, adapter) or (False, reason), without raising."""
    try:
        return True, gpu_adapter()
    except RuntimeError as error:
        return False, str(error)


def kernel(kernel_size=7, oversampling=1023):
    """The oversampled Kaiser-Bessel windowed sinc, as WSClean builds it."""
    out = np.empty(kernel_size * oversampling, np.float64)
    ext = core.extension()
    code = ext.grid_kernel(kernel_size, oversampling, out)
    if code:
        raise ValueError("invalid kernel settings")
    return out


def kernel_reference(kernel_size=7, oversampling=1023, alpha=8.6):
    """Direct NumPy transcription of `makeKaiserBesselKernel` (criterion 6)."""

    def bessel0(x, precision=1e-8):
        d, ds, total = 0.0, 1.0, 1.0
        while True:
            d += 2.0
            ds *= x * x / (d * d)
            total += ds
            if ds <= total * precision:
                return total

    n = kernel_size * oversampling
    mid = n // 2
    ratio = 1.0 / oversampling
    sinc = np.empty(mid + 1)
    sinc[0] = ratio
    x = np.arange(1, mid + 1, dtype=float)
    sinc[1:] = np.sin(math.pi * ratio * x) / (math.pi * x)
    norm = oversampling / bessel0(alpha)
    out = np.empty(n)
    for i in range(mid + 1):
        term = i / mid
        out[mid + i] = sinc[i] * bessel0(alpha * math.sqrt(1.0 - term * term)) * norm
    out[:mid] = out[n - 1 : n - 1 - mid : -1]
    return out


def stokes_i_reader(data, weight_spectrum, flags, flag_rows=None):
    """What WSClean's reader hands the gridder for `-pol I` on XX,XY,YX,YY.

    `data`, `weight_spectrum` and `flags` are `(nrow, nchan, 4)`. Returns the
    Stokes sample `(XX + YY) / 2` as complex64 (zero where not finite) and the
    weight `4 min(w_XX, w_YY)` as float32, zero where either correlation is
    flagged or not finite, and zero on rows with `flag_rows` set.
    """
    data = np.asarray(data, np.complex64)
    weight_spectrum = np.asarray(weight_spectrum, np.float32)
    flags = np.asarray(flags, bool)
    if (
        data.shape != weight_spectrum.shape
        or data.shape != flags.shape
        or data.shape[-1] != 4
    ):
        raise ValueError(
            "four-correlation data, weights and flags of one shape required"
        )
    xx, yy = data[..., 0], data[..., 3]
    sample = (xx + yy) * np.float32(0.5)
    sample = np.where(np.isfinite(sample), sample, np.complex64(0)).astype(np.complex64)
    good_xx = ~flags[..., 0] & np.isfinite(xx)
    good_yy = ~flags[..., 3] & np.isfinite(yy)
    w_xx = weight_spectrum[..., 0] * np.float32(4.0)
    w_yy = weight_spectrum[..., 3] * np.float32(4.0)
    weight = np.where(good_xx & good_yy, np.minimum(w_xx, w_yy), np.float32(0)).astype(
        np.float32
    )
    if flag_rows is not None:
        weight[np.asarray(flag_rows, bool)] = 0.0
    return sample, weight


def invert(
    uvw,
    frequencies,
    data,
    weights,
    imaging_weights,
    width=512,
    height=512,
    scale_arcsec=8.0,
    w_layers=64,
    kernel_size=7,
    oversampling=1023,
    padding=1.2,
    gridder="wstack",
    epsilon=WGRID_EPSILON,
    device=None,
    precision=None,
):
    """Dirty image and PSF, `(height, width)` arrays in FITS pixel order, with
    WSClean's counters. `data` is the complex64 Stokes sample per (row,
    channel), `weights` the reader weight and `imaging_weights` WSClean's
    per-channel imaging weight. The grid is `padding` times larger than the
    image and trimmed afterwards, as WSClean does by default.

    `gridder` is "wstack" (the default: WSClean 3.6-1's w-stacking gridder,
    the archive reproducer) or "wgrid" (the exact gridder of DF1/DF2a at
    `epsilon`, research/df2b-wgrid.md): one pass for dirty and PSF in
    double precision, the two weights multiplied in the core, the same
    orientation, PSF-centre normalisation and counter names; `w_layers`,
    `kernel_size`, `oversampling` and `padding` do not apply to it.

    `device` and `precision` default to the environment (module docstring);
    on the GPU the
    result also carries `gpu`, the path's timing breakdown. A row that
    carries weight (`weights` and `imaging_weights` nonzero in a channel)
    with a non-finite uvw is refused (issue #507,
    `core_wgridder.check_uvw`)."""
    from . import core_wgridder

    core_wgridder.check_uvw(uvw, weights, imaging_weights)
    if gridder == "wgrid":
        if resolve_device(device) != "cpu":
            # The exact gridder has no GPU path; never run a GPU request on
            # the CPU silently (module docstring).
            raise RuntimeError(
                "the wgrid gridder runs on the CPU only; the GPU path is the "
                "wstack gridder's (unset SNEL_GRIDDER_DEVICE or pass device='cpu')"
            )
        return _invert_wgrid(
            uvw,
            frequencies,
            data,
            weights,
            imaging_weights,
            width,
            height,
            scale_arcsec,
            epsilon,
        )
    if gridder != "wstack":
        raise ValueError(f"gridder must be one of {GRIDDERS}, not {gridder!r}")
    device = resolve_device(device)
    uvw = np.ascontiguousarray(uvw, np.float64)
    frequencies = np.ascontiguousarray(frequencies, np.float64)
    data = np.ascontiguousarray(data, np.complex64)
    weights = np.ascontiguousarray(weights, np.float32)
    imaging_weights = np.ascontiguousarray(imaging_weights, np.float32)
    nrow, nchan = data.shape
    if uvw.shape != (nrow, 3) or frequencies.shape != (nchan,):
        raise ValueError("uvw must be (nrow, 3) and frequencies (nchan,)")
    if weights.shape != (nrow, nchan) or imaging_weights.shape != (nrow, nchan):
        raise ValueError("weights must match data")
    dirty = np.empty((height, width), np.float64)
    psf = np.empty((height, width), np.float64)
    stats = np.empty(N_STATS, np.float64)
    data_view = data.view(np.float32)
    ext = core.extension()
    gpu = None
    if device == "gpu":
        precision = resolve_precision(precision)
        gpu_adapter()
        timings = np.zeros(N_GPU_TIMINGS, np.float64)
        code = ext.grid_invert_gpu(
            nrow,
            nchan,
            width,
            height,
            kernel_size,
            oversampling,
            w_layers,
            scale_arcsec * ARCSEC,
            scale_arcsec * ARCSEC,
            float(padding),
            uvw,
            frequencies,
            data_view,
            weights,
            imaging_weights,
            precision,
            dirty,
            psf,
            stats,
            timings,
        )
        gpu = dict(zip(GPU_TIMING_NAMES, (float(v) for v in timings)))
        gpu["precision"] = precision
        for key in ("gpu_bytes", "batches", "layers_per_batch"):
            gpu[key] = int(gpu[key])
        if code:
            raise RuntimeError(f"core GPU gridder failed with code {code}")
        record = dict(zip(STAT_NAMES, (float(v) for v in stats)))
        record["gridded_count"] = int(record["gridded_count"])
        record["n_w_layers"] = int(record["n_w_layers"])
        return {"dirty": dirty, "psf": psf, "stats": record, "gpu": gpu}
    code = ext.grid_invert(
        nrow,
        nchan,
        width,
        height,
        kernel_size,
        oversampling,
        w_layers,
        scale_arcsec * ARCSEC,
        scale_arcsec * ARCSEC,
        float(padding),
        uvw,
        frequencies,
        data_view,
        weights,
        imaging_weights,
        dirty,
        psf,
        stats,
    )
    if code:
        raise RuntimeError(f"core gridder failed with code {code}")
    record = dict(zip(STAT_NAMES, (float(v) for v in stats)))
    record["gridded_count"] = int(record["gridded_count"])
    record["n_w_layers"] = int(record["n_w_layers"])
    return {"dirty": dirty, "psf": psf, "stats": record, "gridder": "wstack"}


def _weight_counters(weights, imaging_weights, block=4096):
    """WSClean's counters of the gridded samples (`w * iw != 0`, the product
    formed in float32 as the core forms it), in row blocks so that no
    full-size product is kept: image weight, count, visibility weight sum
    and the largest gridded weight."""
    total = vsum = 0.0
    count = 0
    largest = 0.0
    for start in range(0, len(weights), block):
        w = weights[start : start + block]
        cum = w * imaging_weights[start : start + block]
        live = cum != 0
        total += float(cum.sum(dtype=np.float64))
        vsum += float(w[live].sum(dtype=np.float64))
        count += int(np.count_nonzero(live))
        if cum.size:
            largest = max(largest, float(cum.max()))
    return total, count, vsum, largest


def _invert_wgrid(
    uvw,
    frequencies,
    data,
    weights,
    imaging_weights,
    width,
    height,
    scale_arcsec,
    epsilon,
):
    """`invert` through the exact gridder (`core_wgridder.fits_image`)."""
    from . import core_wgridder

    data = np.asarray(data)
    if data.dtype not in (np.complex64, np.complex128):
        data = data.astype(np.complex64)
    data = np.ascontiguousarray(data)
    weights = np.ascontiguousarray(weights, np.float32)
    imaging_weights = np.ascontiguousarray(imaging_weights, np.float32)
    nrow, nchan = data.shape
    if np.shape(uvw) != (nrow, 3) or np.shape(frequencies) != (nchan,):
        raise ValueError("uvw must be (nrow, 3) and frequencies (nchan,)")
    if weights.shape != (nrow, nchan) or imaging_weights.shape != (nrow, nchan):
        raise ValueError("weights must match data")
    image_weight, count, vsum, largest = _weight_counters(weights, imaging_weights)
    if image_weight == 0.0:
        raise RuntimeError("core gridder failed: no visibility carries weight")
    out = core_wgridder.fits_image(
        uvw,
        frequencies,
        data,
        weights,
        width,
        height,
        scale_arcsec,
        epsilon=epsilon,
        imaging_weights=imaging_weights,
    )
    info = out["info"]
    centre = out["psf_centre_raw"]
    stats = {
        "image_weight": image_weight,
        "gridded_count": count,
        "visibility_weight_sum": vsum,
        "max_gridded_weight": largest,
        "min_w": info["wmin_d"],
        "max_w": info["wmax_d"],
        "psf_normalization": image_weight / centre if centre else 0.0,
        "n_w_layers": info["nplanes"],
    }
    return {
        "dirty": out["dirty"],
        "psf": out["psf"],
        "stats": stats,
        "gridder": "wgrid",
        "wgridder": {
            "epsilon": float(epsilon),
            "backend": core_wgridder.backend(),
            "psf_centre_raw": float(centre),
            **info,
        },
    }


def wcs_header(phase_dir_rad, width, height, scale_arcsec, frequencies):
    """FITS keywords in WSClean's convention for a SIN image at the phase
    centre; the frequency axis spans the channel edges."""
    ra = math.degrees(phase_dir_rad[0])
    if ra > 180.0:
        ra -= 360.0
    dec = math.degrees(phase_dir_rad[1])
    frequencies = np.asarray(frequencies, float)
    step = frequencies[1] - frequencies[0] if len(frequencies) > 1 else 0.0
    low, high = frequencies[0] - step / 2, frequencies[-1] + step / 2
    scale = scale_arcsec / 3600.0
    return {
        "BUNIT": "JY/BEAM",
        "BTYPE": "Intensity",
        "EQUINOX": 2000.0,
        "LONPOLE": 180.0,
        "CTYPE1": "RA---SIN",
        "CRPIX1": width / 2 + 1,
        "CRVAL1": ra,
        "CDELT1": -scale,
        "CUNIT1": "deg",
        "CTYPE2": "DEC--SIN",
        "CRPIX2": height / 2 + 1,
        "CRVAL2": dec,
        "CDELT2": scale,
        "CUNIT2": "deg",
        "CTYPE3": "FREQ",
        "CRPIX3": 1.0,
        "CRVAL3": (low + high) / 2,
        "CDELT3": high - low,
        "CUNIT3": "Hz",
        "CTYPE4": "STOKES",
        "CRPIX4": 1.0,
        "CRVAL4": 1.0,
        "CDELT4": 1.0,
        "SPECSYS": "TOPOCENT",
    }


def write_fits(path, image, header, extra=None):
    """Write a `(height, width)` image as a 4-axis float32 FITS file in the
    same pixel order WSClean uses (row y, column x; no flip)."""
    from astropy.io import fits

    image = np.asarray(image, np.float32)
    hdu = fits.PrimaryHDU(image[np.newaxis, np.newaxis, :, :])
    for key, value in header.items():
        hdu.header[key] = value
    hdu.header["ORIGIN"] = "snelkat core gridder"
    for key, value in (extra or {}).items():
        hdu.header[key] = value
    hdu.writeto(str(path), overwrite=False)
