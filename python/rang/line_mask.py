# SPDX-License-Identifier: MIT
"""Step L9 and L14 (#212): 3-D clean masks of a line cube by smooth+clip,
and SoFiA-2 as an external tool for the catalogue
(research/spectral-line-scope.md section 3, owner decision D2).

`make` runs `rang._core.smooth_clip` (a clean-room Rust implementation of
the smooth+clip algorithm of Serra et al. 2012, as SoFiA-2's `scfind` and
`linker` document it) and writes a mask cube with the input's header, for
`rang-core line image --mask`. The defaults are CARACal 1.2.2's line
masks (kernels 0, 3, 6 pixels and 0, 3, 7, 15 channels, 4σ) and SoFiA-2's
linker (radius 1, at least 5 pixels and 5 channels, positive sources).

`sofia` runs an installed SoFiA-2 (GPL-3.0+, a separate program; never
imported or shipped) on a cube with a parameter file it writes, for the
source catalogue. It is what the masks are compared against too (gate
L-1, run locally).
"""

import shutil
import subprocess
from pathlib import Path

import numpy as np

KERNELS_XY = (0.0, 3.0, 6.0)
KERNELS_Z = (0, 3, 7, 15)


class MaskError(Exception):
    pass


def _read(cube):
    from astropy.io import fits

    with fits.open(cube, memmap=False) as hdul:
        header = hdul[0].header.copy()
        data = np.asarray(hdul[0].data)
    if data.ndim == 4:
        if data.shape[0] != 1:
            raise MaskError(f"{cube}: one Stokes plane only, not {data.shape[0]}")
        data = data[0]
    if data.ndim != 3:
        raise MaskError(
            f"{cube}: a 3-D cube (or 4-D with one Stokes), not {data.ndim}-D"
        )
    return header, np.ascontiguousarray(data, np.float32)


def make(
    cube,
    out,
    kernels_xy=KERNELS_XY,
    kernels_z=KERNELS_Z,
    threshold=4.0,
    replacement=2.0,
    statistic="mad",
    flux_range="negative",
    link=True,
    radius=(1, 1, 1),
    min_xy=5,
    min_z=5,
    keep_negative=False,
    sample=1_000_000,
    scale_noise="none",
    overwrite=False,
    boxcar_f64=False,
):
    """Write the smooth+clip mask of `cube` to `out` (uint8 0/1, the cube's
    header and shape) and return the record: kernels (noise and voxels
    added), voxels in the mask, sources kept by the linker. `radius` is
    (z, y, x) in pixels and channels. `scale_noise="spectral"` divides each
    channel by its own noise (`statistic` over `flux_range`) first, as
    SoFiA-2's scaleNoise in spectral mode, so that the threshold holds in
    every channel; the linker's flux is the unscaled cube's. `boxcar_f64`
    keeps the boxcars' running sums in float64 (off: float32, as before;
    research/line-precision-547.md)."""
    from astropy.io import fits

    from . import _core

    out = Path(out)
    if out.exists() and not overwrite:
        raise MaskError(f"{out} exists; pass overwrite")
    header, data = _read(cube)
    nz, ny, nx = data.shape
    mask = np.zeros(data.shape, np.uint8)
    if scale_noise not in ("none", "spectral"):
        raise MaskError(f"scale_noise {scale_noise!r}: none or spectral")
    scaled = data
    if scale_noise == "spectral":
        noise = channel_noise(data, statistic, flux_range)
        scaled = np.ascontiguousarray(
            data / np.where(noise > 0, noise, np.nan)[:, None, None], np.float32
        )
    try:
        kernels = _core.smooth_clip(
            scaled, mask, nz, ny, nx,
            [float(k) for k in kernels_xy], [int(k) for k in kernels_z],
            float(threshold), float(replacement), statistic, flux_range, int(sample),
            bool(boxcar_f64),
        )  # fmt: skip
    except ValueError as exc:
        raise MaskError(f"{cube}: {exc}") from None
    record = {
        "cube": str(Path(cube).resolve()),
        "kernels": [dict(k) for k in kernels],
        "threshold": float(threshold),
        "replacement": float(replacement),
        "statistic": statistic,
        "flux_range": flux_range,
        "detected": int(mask.sum()),
        "scale_noise": scale_noise,
    }
    if boxcar_f64:
        record["boxcar_f64"] = True
    if link:
        labels, n = _core.smooth_clip_link(
            data, mask, nz, ny, nx, tuple(int(r) for r in radius),
            int(min_xy), int(min_z), bool(keep_negative),
        )  # fmt: skip
        mask = (np.asarray(labels).reshape(data.shape) > 0).astype(np.uint8)
        record["linker"] = {
            "radius_zyx": [int(r) for r in radius],
            "min_xy": int(min_xy),
            "min_z": int(min_z),
            "keep_negative": bool(keep_negative),
            "sources": int(n),
        }
    record["voxels"] = int(mask.sum())
    shaped = mask.reshape((1, *mask.shape)) if header.get("NAXIS") == 4 else mask
    header["HISTORY"] = "rang-core line mask: smooth+clip (Serra et al. 2012)"
    for key in ("BSCALE", "BZERO", "BUNIT"):
        header.pop(key, None)
    hdu = fits.PrimaryHDU(shaped, header)
    hdu.writeto(out, overwrite=overwrite)
    record["out"] = str(out.resolve())
    return record


def channel_noise(data, statistic="mad", flux_range="negative"):
    """The noise of every channel of `data` (z, y, x) about 0: `std` the rms,
    `mad` 1.4826 × the median |x|, over the finite voxels of `flux_range`;
    0 where none qualifies."""
    out = np.zeros(data.shape[0])
    for z, plane in enumerate(data):
        v = plane[np.isfinite(plane)]
        v = {"negative": v[v < 0], "positive": v[v > 0], "full": v}[flux_range]
        if v.size == 0:
            continue
        if statistic == "std":
            out[z] = float(np.sqrt(np.mean(v.astype(float) ** 2)))
        else:
            out[z] = 1.482602218505602 * float(np.median(np.abs(v)))
    return out


def sofia_binary(path=None):
    """The SoFiA-2 executable: `path`, else `sofia` on PATH."""
    found = shutil.which(str(path)) if path else shutil.which("sofia")
    if not found:
        raise MaskError(
            "SoFiA-2 not found: install it (https://gitlab.com/SoFiA-Admin/SoFiA-2, "
            "GPL-3.0+, Linux or WSL) and put `sofia` on PATH, or pass --sofia"
        )
    return found


def sofia_parameters(cube, outdir, name, kernels_xy, kernels_z, threshold, extra=()):
    """The text of a SoFiA-2 parameter file: input, output, the scfind
    kernels and threshold, then `extra` lines (KEY = VALUE) as given."""
    lines = [
        f"input.data = {Path(cube).resolve()}",
        f"output.directory = {Path(outdir).resolve()}",
        f"output.filename = {name}",
        "output.overwrite = true",
        "output.writeCatASCII = true",
        "output.writeMask = true",
        "scfind.enable = true",
        "scfind.kernelsXY = " + ", ".join(f"{k:g}" for k in kernels_xy),
        "scfind.kernelsZ = " + ", ".join(str(int(k)) for k in kernels_z),
        f"scfind.threshold = {threshold:g}",
    ]
    for item in extra:
        key, sep, value = str(item).partition("=")
        if not sep or not key.strip():
            raise MaskError(f"SoFiA-2 parameter {item!r}: KEY=VALUE")
        lines.append(f"{key.strip()} = {value.strip()}")
    return "\n".join(lines) + "\n"


def sofia(
    cube,
    outdir,
    name=None,
    kernels_xy=KERNELS_XY,
    kernels_z=KERNELS_Z,
    threshold=4.0,
    extra=(),
    binary=None,
    log=None,
):
    """Run SoFiA-2 on `cube` into `outdir` and return the paths it wrote
    (parameter file, catalogue, mask) with its return code."""
    exe = sofia_binary(binary)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    name = name or Path(cube).stem
    par = outdir / f"{name}.par"
    par.write_text(
        sofia_parameters(cube, outdir, name, kernels_xy, kernels_z, threshold, extra),
        encoding="utf-8",
        newline="\n",
    )
    if log:
        log(f"line sofia: {exe} {par}")
    done = subprocess.run([exe, str(par)], capture_output=True, text=True, check=False)
    (outdir / f"{name}.sofia.log").write_text(
        done.stdout + done.stderr, encoding="utf-8", newline="\n"
    )
    if done.returncode != 0:
        raise MaskError(
            f"SoFiA-2 exited {done.returncode}; log {outdir / (name + '.sofia.log')}"
        )
    return {
        "parameters": str(par),
        "catalogue": str(outdir / f"{name}_cat.txt"),
        "mask": str(outdir / f"{name}_mask.fits"),
        "returncode": done.returncode,
    }
