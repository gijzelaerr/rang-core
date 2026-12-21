# SPDX-License-Identifier: GPL-3.0-or-later
# Follows breizorro 0.2.0 (breizorro/breizorro.py): Ian Heywood & RATT, GNU GPL
# v3; its noise map is DDFacet's SkyModel/MakeMask.py minimum filter (Cyril
# Tasse, GPL-2.0-or-later). The notice is in THIRD-PARTY-NOTICES.txt.
"""Clean masks from a restored image: breizorro's method inside snelkat
(research/breizorro-mask.md).

    mask = make_mask(image, threshold=6.5, boxsize=50, dilate=2, fill_holes=True)

`make_mask` is breizorro 0.2.0's mask, pixel for pixel, for the options it
shares with it (threshold, boxsize, merge and subtract of FITS masks, island
numbering, removal and extraction, minimum size, invert, dilate, erode, fill
holes). The steps run in breizorro's order. Differences:

- NumPy and astropy only: no scipy, regions, scabha or omegaconf, and no
  upper Python version;
- blanked (NaN) pixels are never masked and do not enter the noise;
- the mask file holds one plane with the image's header, not a copy of the
  whole input cube;
- `minimum_size` keeps islands of at least that many pixels, which is what
  breizorro does (its help says "fewer than or equal");
- region files, the catalogue, the GUI and `--sum-peak` are not ported.

The morphology is written for sparse masks of large images: a van Herk
running minimum, run-length connected components and a disc dilation by
rows, each linear in the pixels.
"""

import math
from pathlib import Path

import numpy as np

DEFAULT_THRESHOLD = 6.5
DEFAULT_BOXSIZE = 50


def _running_minimum(x, size, axis):
    """The minimum of `x` over `size` samples along `axis`, the window and the
    edges of `scipy.ndimage.minimum_filter` (window `i - size // 2` to
    `i - size // 2 + size - 1`, the image mirrored about its edge samples)."""
    x = np.moveaxis(x, axis, -1)
    n = x.shape[-1]
    before = size // 2
    after = size - 1 - before
    pad = [(0, 0)] * (x.ndim - 1) + [(before, after)]
    padded = np.pad(x, pad, mode="symmetric")
    # van Herk / Gil-Werman: prefix and suffix minima in blocks of `size`.
    total = padded.shape[-1]
    blocks = -(-total // size)
    fill = [(0, 0)] * (x.ndim - 1) + [(0, blocks * size - total)]
    padded = np.pad(padded, fill, mode="constant", constant_values=np.inf)
    shape = padded.shape[:-1] + (blocks, size)
    prefix = np.minimum.accumulate(padded.reshape(shape), axis=-1).reshape(padded.shape)
    suffix = np.minimum.accumulate(padded.reshape(shape)[..., ::-1], axis=-1)[
        ..., ::-1
    ].reshape(padded.shape)
    out = np.minimum(suffix[..., :n], prefix[..., size - 1 : size - 1 + n])
    return np.moveaxis(out, -1, axis)


def minimum_filter(image, size):
    """`scipy.ndimage.minimum_filter(image, (size, size))` (mode reflect)."""
    return _running_minimum(_running_minimum(image, size, 0), size, 1)


def _minimum_ratio(boxsize):
    """The median of the minimum of `boxsize²` unit normal samples, as a
    positive number (DDFacet's and breizorro's table and interpolation)."""
    n = float(boxsize) ** 2.0
    x = np.linspace(-10, 10, 1000)
    f = 0.5 * (1.0 + np.array([math.erf(v / math.sqrt(2.0)) for v in x]))
    big = 1.0 - (1.0 - f) ** n
    return float(np.abs(np.interp(0.5, big, x)))


def noise_map(image, boxsize=DEFAULT_BOXSIZE):
    """breizorro's noise map: minus the minimum over a `boxsize` box, scaled
    to a standard deviation, and no lower than its own median. Blanked pixels
    count as zero. Returns (map in float64, the median)."""
    image = np.asarray(image)
    clean = np.where(np.isfinite(image), image, 0).astype(image.dtype, copy=False)
    noise = -minimum_filter(clean, int(boxsize)).astype(np.float64)
    noise /= _minimum_ratio(boxsize)
    noise[noise < 0.0] = 1.0e-10
    median = float(np.median(noise))
    noise[noise < median] = median
    return noise, median


def _runs(mask):
    """The runs of true pixels of `mask`, in raster order: (row, start, end)
    with `end` exclusive."""
    h, w = mask.shape
    padded = np.zeros((h, w + 2), np.int8)
    padded[:, 1:-1] = mask
    edge = np.diff(padded, axis=1)
    rows, starts = np.nonzero(edge == 1)
    _, ends = np.nonzero(edge == -1)
    return rows, starts, ends


def label(mask):
    """`scipy.ndimage.label(mask)` with its default (edge-connected)
    structure: (labels as int32, the number of islands), numbered in raster
    order of each island's first pixel."""
    mask = np.asarray(mask) != 0
    h, w = mask.shape
    rows, starts, ends = _runs(mask)
    count = len(rows)
    out = np.zeros((h, w), np.int32)
    if count == 0:
        return out, 0
    # Runs of the row above that share a column with each run.
    key = np.int64(w + 1)
    start_key = rows.astype(np.int64) * key + starts
    end_key = rows.astype(np.int64) * key + ends
    above = (rows.astype(np.int64) - 1) * key
    lo = np.searchsorted(end_key, above + starts, side="right")
    hi = np.searchsorted(start_key, above + ends, side="left")
    lo[rows == 0] = 0
    hi[rows == 0] = 0
    span = np.maximum(hi - lo, 0)
    below = np.repeat(np.arange(count), span)
    offset = np.arange(span.sum()) - np.repeat(np.cumsum(span) - span, span)
    up = np.repeat(lo, span) + offset
    # Union-find, the root the first run of the island.
    parent = list(range(count))
    for a, b in zip(up.tolist(), below.tolist()):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        while parent[b] != b:
            parent[b] = parent[parent[b]]
            b = parent[b]
        if a < b:
            parent[b] = a
        elif b < a:
            parent[a] = b
    root = np.array(parent)
    # Roots point at smaller indices, so one pass in order resolves them.
    for i in np.nonzero(root != np.arange(count))[0].tolist():
        root[i] = root[root[i]]
    roots, island = np.unique(root, return_inverse=True)
    out[mask] = np.repeat(island.astype(np.int32) + 1, ends - starts)
    return out, len(roots)


def dilate(mask, radius):
    """`mask` grown by a disc of `radius` pixels (breizorro's `--dilate`:
    every pixel within `radius` of a true one; outside the image is false)."""
    mask = np.asarray(mask) != 0
    r = int(radius)
    if r <= 0:
        return mask.copy()
    h, w = mask.shape
    total = np.zeros((h, w + 1), np.int32)
    np.cumsum(mask, axis=1, out=total[:, 1:])
    wide = {}
    out = np.zeros_like(mask)
    cols = np.arange(w)
    for dy in range(-r, r + 1):
        half = math.isqrt(r * r - dy * dy)
        if half not in wide:
            left = np.clip(cols - half, 0, w)
            right = np.clip(cols + half + 1, 0, w)
            wide[half] = total[:, right] > total[:, left]
        grown = wide[half]
        # A true pixel at row y reaches row y + dy.
        if dy >= 0:
            out[dy:, :] |= grown[: h - dy, :]
        else:
            out[: h + dy, :] |= grown[-dy:, :]
    return out


def erode(mask, iterations=1):
    """`scipy.ndimage.binary_erosion(mask, iterations=N)`: a pixel stays
    while its four neighbours are true (outside the image is false)."""
    mask = np.asarray(mask) != 0
    for _ in range(int(iterations)):
        kept = mask.copy()
        kept[0, :] = kept[-1, :] = False
        kept[:, 0] = kept[:, -1] = False
        kept[1:, :] &= mask[:-1, :]
        kept[:-1, :] &= mask[1:, :]
        kept[:, 1:] &= mask[:, :-1]
        kept[:, :-1] &= mask[:, 1:]
        mask = kept
    return mask


def fill_holes(mask):
    """`scipy.ndimage.binary_fill_holes(mask)`: false pixels that no
    edge-connected path of false pixels joins to the image's border become
    true."""
    mask = np.asarray(mask) != 0
    labels, count = label(~mask)
    if count == 0:
        return mask.copy()
    border = np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])
    outside = np.zeros(count + 1, bool)
    outside[border] = True
    outside[0] = True  # the mask itself
    return mask | ~outside[labels]


def islands_at_least(mask, minimum_size):
    """`mask` without the islands of fewer than `minimum_size` pixels."""
    labels, count = label(mask)
    areas = np.bincount(labels.ravel(), minlength=count + 1)
    keep = areas >= minimum_size
    keep[0] = False
    return keep[labels]


def make_mask(
    image=None,
    threshold=DEFAULT_THRESHOLD,
    boxsize=DEFAULT_BOXSIZE,
    *,
    mask=None,
    merge=(),
    subtract=(),
    number_islands=False,
    remove_islands=(),
    extract_islands=(),
    minimum_size=0,
    make_binary=False,
    invert=False,
    dilate_radius=0,
    erode_iterations=0,
    fill=False,
    info=None,
):
    """breizorro's mask, its steps in its order. Either `image` (a restored
    image, 2-D: pixels above `threshold` times the noise map of `boxsize`,
    the border row and column false) or `mask` (an existing mask) starts it;
    `merge` and `subtract` are 2-D arrays; islands are given by number.
    Returns a bool array, or int32 island numbers when the islands were
    numbered (or came numbered in `mask`) and no later step made the mask
    binary. `info`, a dict,
    receives `median_noise` and `islands`."""
    info = {} if info is None else info
    if (image is None) == (mask is None):
        raise ValueError("give a restored image or a mask, not both")
    if image is not None:
        image = np.asarray(image)
        if image.ndim != 2:
            raise ValueError("the image must be one plane")
        noise, median = noise_map(image, boxsize)
        info["median_noise"] = median
        with np.errstate(invalid="ignore"):
            out = image > threshold * noise
        out[:, -1] = out[:, 0] = False
        out[0, :] = out[-1, :] = False
        numbered = False
    else:
        out = np.asarray(mask)
        if out.ndim != 2:
            raise ValueError("the mask must be one plane")
        # An existing mask keeps its island numbers until a step drops them.
        numbered = out.dtype != bool
        if numbered:
            out = np.where(np.isfinite(out), out, 0).astype(np.int32)
    if merge:
        for other in merge:
            out = (out != 0) | (np.asarray(other) != 0)
        numbered = False
    for other in subtract:
        out = np.where(np.asarray(other) != 0, 0, out).astype(out.dtype)
    if number_islands:
        out, info["islands"] = label(out)
        numbered = True
    for island in remove_islands:
        out = np.where(out == island, 0, out).astype(out.dtype)
    if extract_islands:
        out = np.where(np.isin(out, list(extract_islands)), out, 0).astype(out.dtype)
    if minimum_size:
        out, numbered = islands_at_least(out, minimum_size), False
    if make_binary:
        out, numbered = out != 0, False
    if invert:
        out, numbered = out == 0, False
    if dilate_radius:
        out, numbered = dilate(out, dilate_radius), False
    if erode_iterations:
        out, numbered = erode(out, erode_iterations), False
    if fill:
        out, numbered = fill_holes(out), False
    return out.astype(np.int32) if numbered else out != 0


def read_plane(path):
    """The first plane of a FITS image and its header (breizorro's
    `get_image_data`: `[0, 0, :, :]` of four axes, `[0, :, :]` of three)."""
    from astropy.io import fits

    with fits.open(path, memmap=False) as hdus:
        data = hdus[0].data
        header = hdus[0].header.copy()
    if data is None or data.ndim < 2:
        raise ValueError(f"{path}: no image in the primary HDU")
    while data.ndim > 2:
        data = data[0]
    return np.array(data), header


def island_number(spec, labels, header):
    """An island of `labels` from breizorro's specification: a number, or
    `RA:DEC` coordinates astropy's SkyCoord reads (`20h10m13s:14d15m20s`)."""
    spec = str(spec)
    if spec.isdigit():
        return int(spec)
    if ":" not in spec:
        raise ValueError(f"invalid island specification: {spec}")
    from astropy.coordinates import SkyCoord
    from astropy.wcs import WCS

    wcs = WCS(header).celestial
    x, y = wcs.world_to_pixel(SkyCoord(*spec.split(":", 1)))
    x, y = round(float(x)), round(float(y))
    inside = 0 <= y < labels.shape[0] and 0 <= x < labels.shape[1]
    value = int(labels[y, x]) if inside else 0
    if not value:
        raise ValueError(f"coordinates {spec} do not select an island")
    return value


def write_mask(path, mask, header, numbered=False, unit=None):
    """`mask` as a one-plane FITS image with `header`'s axes and coordinates
    (float32; `BUNIT` mask, or Source_ID for island numbers, or `unit`)."""
    from astropy.io import fits

    header = header.copy()
    naxis = int(header.get("NAXIS", 2))
    data = np.asarray(mask, np.float32).reshape((1,) * (naxis - 2) + mask.shape)
    header["BITPIX"] = -32
    for axis in range(3, naxis + 1):
        header[f"NAXIS{axis}"] = 1
    header["BUNIT"] = unit or ("Source_ID" if numbered else "mask")
    for key in ("BSCALE", "BZERO", "BLANK", "DATAMIN", "DATAMAX"):
        header.remove(key, ignore_missing=True)
    fits.PrimaryHDU(data=data, header=header).writeto(path, overwrite=True)


def mask_file(
    restored_image=None,
    outfile=None,
    *,
    mask_image=None,
    threshold=DEFAULT_THRESHOLD,
    boxsize=DEFAULT_BOXSIZE,
    savenoise=False,
    merge=(),
    subtract=(),
    number_islands=False,
    remove_islands=(),
    extract_islands=(),
    minimum_size=0,
    make_binary=False,
    invert=False,
    dilate=0,
    erode=0,
    fill_holes=False,
):
    """breizorro on files: the mask of `restored_image` (or the edited
    `mask_image`) written to `outfile` (default `<name>.mask.fits`, or
    `<name>.out.fits` from a mask). `merge` and `subtract` are FITS masks;
    islands are numbers or `RA:DEC`. Returns a record: the output path, the
    masked pixels and fraction, the median noise and the island count."""
    if (restored_image is None) == (mask_image is None):
        raise ValueError("give restored_image or mask_image, not both")
    source = Path(restored_image if restored_image is not None else mask_image)
    data, header = read_plane(source)
    if outfile is None:
        tail = ".mask.fits" if restored_image is not None else ".out.fits"
        outfile = source.with_name(source.stem + tail)
    others = {}
    for name in (*merge, *subtract):
        other, _ = read_plane(name)
        if other.shape != data.shape:
            raise ValueError(f"{name}: {other.shape} is not the image's {data.shape}")
        others[name] = other
    info = {}
    first = {
        "merge": [others[n] for n in merge],
        "subtract": [others[n] for n in subtract],
        "number_islands": number_islands,
        "info": info,
    }
    if restored_image is not None:
        if savenoise:
            noise, _ = noise_map(data, boxsize)
            write_mask(
                source.with_name(source.stem + ".noise.fits"),
                noise,
                header,
                unit="noise",
            )
        out = make_mask(data, threshold, boxsize, **first)
    else:
        out = make_mask(mask=data, **first)
    # Coordinates select islands of the mask as it is after the numbering.
    out = make_mask(
        mask=out,
        remove_islands=[island_number(s, out, header) for s in remove_islands],
        extract_islands=[island_number(s, out, header) for s in extract_islands],
        minimum_size=minimum_size,
        make_binary=make_binary,
        invert=invert,
        dilate_radius=dilate,
        erode_iterations=erode,
        fill=fill_holes,
    )
    numbered = out.dtype != bool
    write_mask(outfile, out, header, numbered)
    pixels = int(np.count_nonzero(out))
    return {
        "mask": str(outfile),
        "source": str(source),
        "threshold": threshold if restored_image is not None else None,
        "boxsize": boxsize if restored_image is not None else None,
        "median_noise": info.get("median_noise"),
        "islands": info.get("islands"),
        "pixels": pixels,
        "fraction": pixels / out.size,
    }
