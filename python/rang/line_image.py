# SPDX-License-Identifier: MIT
"""Step L8 (#208, #210): a line cube made by gemclean in channel batches,
with an optional 3-D mask (research/spectral-line-scope.md section 3).

CARACal 1.2.2 images every channel alone (WSClean `-channels-out n`, no
joining). gemclean does the same within one process but holds every
channel at once (#71). Measured on a small MS (2026-12-14, issue #208):
`-channel-range s e -channels-out (e - s)` gives each channel's dirty, psf,
model, residual and image byte-identical to the one-channel run
`-channel-range c c+1`. So `run` images the selected channels in batches
of `batch`, each batch in its own gemclean process (memory follows the
batch, not the cube), and renames the planes to `<name>-NNNN-<kind>.fits`
(NNNN counts from the first selected channel) for `line cube`.

With a mask cube (one plane per selected channel, e.g. SoFiA-2's), every
channel runs alone with its own plane written as a one-plane FITS mask and
passed as `-fits-mask` (#210): each channel's clean is then the
one-channel run with that plane, by construction. The MFS images of a
batch are removed (they describe the batch, not the cube).
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

KINDS = ("dirty", "psf", "model", "residual", "image")
# gemclean options this step sets itself.
OWNED = ("-name", "-channel-range", "-channels-out", "-fits-mask", "-join-channels")


class LineImageError(Exception):
    """Refused or failed: the message says why."""


def ms_channels(ms):
    """The channel count of the one spectral window of `ms`."""
    from . import core_ms

    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as sw:
        if sw.nrows != 1:
            raise LineImageError(f"{ms}: one spectral window expected")
        return int(sw.getcol("NUM_CHAN")[0])


def _gemclean(args, log):
    """gemclean in its own process (its memory is returned at the end)."""
    command = [sys.executable, "-m", "rang.gemclean", *map(str, args)]
    done = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode != 0:
        tail = "\n".join((done.stderr or done.stdout).splitlines()[-15:])
        raise LineImageError(f"gemclean exited {done.returncode}:\n{tail}")
    last = done.stdout.strip().splitlines()[-1:] or [""]
    log(last[0])


def _mask_planes(mask, count):
    from astropy.io import fits

    with fits.open(mask, memmap=False) as hdul:
        header, data = hdul[0].header, np.asarray(hdul[0].data)
    if data.ndim == 4:
        if data.shape[0] != 1:
            raise LineImageError(f"{mask}: one Stokes plane expected")
        data = data[0]
    if data.ndim != 3 or data.shape[0] != count:
        raise LineImageError(
            f"{mask}: {data.shape[0] if data.ndim == 3 else 1} planes, "
            f"{count} channels selected; give one mask plane per channel"
        )
    return header, data


def _write_plane(header, plane, path):
    """One plane of the mask cube as gemclean's -fits-mask reads it (NAXIS
    4, one frequency and one Stokes plane)."""
    from astropy.io import fits

    h = header.copy()
    for key in ("SIMPLE", "BITPIX", "EXTEND", "BSCALE", "BZERO"):
        h.remove(key, ignore_missing=True)
    for key in [k for k in h if k.startswith("NAXIS")]:
        h.remove(key, ignore_missing=True, remove_all=True)
    data = np.asarray(plane)[None, None]
    hdu = fits.PrimaryHDU((data != 0).astype(np.uint8), h)
    hdu.writeto(path, overwrite=True)


def run(
    ms,
    name,
    gemclean_args,
    channels=None,
    batch=16,
    mask=None,
    log=None,
):
    """Image `channels` ((start, stop), default every channel) of `ms` with
    gemclean in batches; returns {"planes", "batches", "files"}.
    `gemclean_args` are the other gemclean options (size, scale, weight,
    niter, ...), passed unchanged to every batch."""
    say = log or (lambda text: None)
    for opt in OWNED:
        if opt in gemclean_args:
            raise LineImageError(f"{opt} is set by line image; leave it out")
    nchan = ms_channels(ms)
    start, stop = channels if channels is not None else (0, nchan)
    if not 0 <= start < stop <= nchan:
        raise LineImageError(f"channels {start}~{stop - 1}: the MS has 0~{nchan - 1}")
    count = stop - start
    if batch < 1:
        raise LineImageError("batch: 1 or more")
    planes = None
    if mask is not None:
        header, planes = _mask_planes(mask, count)
        batch = 1
    name = Path(name)
    name.parent.mkdir(parents=True, exist_ok=True)
    files = []
    nbatch = 0
    with tempfile.TemporaryDirectory(prefix="rang-line-image-", dir=name.parent) as tmp:
        tmp = Path(tmp)
        for lo in range(start, stop, batch):
            hi = min(lo + batch, stop)
            part = tmp / f"b{lo:05d}"
            args = ["-name", part, "-channel-range", lo, hi]
            if hi - lo > 1:
                args += ["-channels-out", hi - lo]
            if planes is not None:
                plane = tmp / f"mask-{lo:05d}.fits"
                _write_plane(header, planes[lo - start], plane)
                args += ["-fits-mask", plane]
            say(f"line image: channels {lo}~{hi - 1}")
            _gemclean([*args, *gemclean_args, ms], say)
            nbatch += 1
            for k in range(hi - lo):
                for kind in KINDS:
                    src = (
                        tmp / f"{part.name}-{k:04d}-{kind}.fits"
                        if hi - lo > 1
                        else tmp / f"{part.name}-{kind}.fits"
                    )
                    if not src.exists():
                        continue
                    dst = Path(f"{name}-{lo - start + k:04d}-{kind}.fits")
                    shutil.move(src, dst)
                    files.append(dst)
    return {"planes": count, "batches": nbatch, "files": [str(f) for f in files]}
