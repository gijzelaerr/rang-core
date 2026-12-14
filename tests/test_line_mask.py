# SPDX-License-Identifier: MIT
"""Step L9 (#212): `rang-core line mask`, smooth+clip 3-D clean masks,
against the L-0 rule of research/l1-line-gate.md: a NumPy reference of the
same algorithm gives the same mask except voxels within 1e-4 relative of
the threshold, and a bright source is recovered; plus the linker, the
command line and the SoFiA-2 parameter file."""

import math

import numpy as np
import pytest
from astropy.io import fits
from rang import core_cli, line_mask

_core = pytest.importorskip("rang._core")
pytestmark = pytest.mark.skipif(
    not hasattr(_core, "smooth_clip"), reason="extension without smooth_clip"
)

MAD_TO_STD = 1.482602218505602


def boxcar(a, r, axis):
    """Mean over 2r + 1 along `axis`, zeros outside, NaN as 0 (float64)."""
    if r == 0:
        return a
    a = np.nan_to_num(np.moveaxis(a, axis, -1), nan=0.0)
    pad = np.zeros((*a.shape[:-1], a.shape[-1] + 2 * r))
    pad[..., r : r + a.shape[-1]] = a
    c = np.concatenate([np.zeros((*a.shape[:-1], 1)), np.cumsum(pad, -1)], -1)
    out = (c[..., 2 * r + 1 :] - c[..., : -(2 * r + 1)]) / (2 * r + 1)
    return np.moveaxis(out, -1, axis)


def boxcar_for_gaussian(sigma):
    best, out = math.inf, (0, 0)
    for n in range(3, 7):
        r = math.sqrt(3 * sigma * sigma / n + 0.25) - 0.5
        diff = abs(r - math.floor(r + 0.5))
        if diff < best:
            best, out = diff, (math.floor(r + 0.5), n)
    return out


def noise(x, statistic, flux_range):
    x = x[np.isfinite(x)]
    x = {"negative": x[x < 0], "positive": x[x > 0], "full": x}[flux_range]
    if statistic == "std":
        return math.sqrt(np.mean(x.astype(float) ** 2))
    return MAD_TO_STD * float(np.median(np.abs(x)))


def reference(cube, kernels_xy, kernels_z, threshold, replacement, statistic, rng_):
    blank = np.isnan(cube)
    rms0 = noise(cube, statistic, rng_)
    mask = np.zeros(cube.shape, bool)
    near = np.zeros(cube.shape, bool)
    for fwhm in kernels_xy:
        for width in kernels_z:
            if fwhm == 0 and width <= 1:
                data = cube.astype(float)
            else:
                data = cube.astype(float).copy()
                if replacement >= 0:
                    hit = mask & np.isfinite(data)
                    data[hit] = np.copysign(replacement * rms0, data[hit])
                if fwhm > 0:
                    r, n = boxcar_for_gaussian(fwhm / math.sqrt(8 * math.log(2)))
                    for _ in range(n):
                        data = boxcar(data, r, 2)
                    for _ in range(n):
                        data = boxcar(data, r, 1)
                data = boxcar(data, width // 2, 0)
                data[blank] = np.nan
            limit = threshold * noise(data, statistic, rng_)
            a = np.abs(data)
            near |= np.isfinite(a) & (np.abs(a - limit) <= 1e-4 * limit)
            mask |= np.isfinite(a) & (a > limit)
    return mask, near


def synthetic(seed=5, shape=(40, 48, 52)):
    rng = np.random.default_rng(seed)
    cube = rng.normal(0, 1.0, shape)
    z, y, x = np.indices(shape)
    source = 10.0 * np.exp(
        -((x - 20) ** 2 + (y - 30) ** 2) / (2 * 3.0**2) - (z - 18) ** 2 / (2 * 4.0**2)
    )
    faint = 0.6 * np.exp(
        -((x - 40) ** 2 + (y - 12) ** 2) / (2 * 4.0**2) - (z - 25) ** 2 / (2 * 6.0**2)
    )
    cube = cube + source + faint
    cube[5, 3:6, 7:9] = np.nan
    return cube.astype(np.float32), source


@pytest.mark.parametrize(
    "statistic,flux_range,replacement",
    [("mad", "negative", 2.0), ("std", "full", -1.0), ("mad", "positive", 0.5)],
)
def test_matches_the_numpy_reference(statistic, flux_range, replacement):
    cube, source = synthetic()
    nz, ny, nx = cube.shape
    mask = np.zeros(cube.shape, np.uint8)
    records = _core.smooth_clip(
        cube, mask, nz, ny, nx, [0.0, 3.0, 6.0], [0, 3, 7, 15], 4.0, replacement,
        statistic, flux_range, 0,
    )  # fmt: skip
    want, near = reference(
        cube, [0.0, 3.0, 6.0], [0, 3, 7, 15], 4.0, replacement, statistic, flux_range
    )
    differ = (mask.astype(bool) != want) & ~near
    assert not differ.any(), int(differ.sum())
    assert len(records) == 12 and sum(r["added"] for r in records) == mask.sum()
    # The bright source: every voxel above 3 sigma of its own peak detected.
    assert mask[source > 3.0].all()
    assert not mask[np.isnan(cube)].any()


def test_cadence_and_refusals():
    cube = np.zeros((2, 3, 4), np.float32)
    mask = np.zeros(cube.shape, np.uint8)
    with pytest.raises(ValueError, match="no noise"):
        _core.smooth_clip(cube, mask, 2, 3, 4, [0.0], [0], 4.0, 2.0, "mad", "full", 0)
    noisy = np.random.default_rng(1).normal(size=(2, 3, 4)).astype(np.float32)
    with pytest.raises(ValueError, match="odd"):
        _core.smooth_clip(noisy, mask, 2, 3, 4, [0.0], [4], 4.0, 2.0, "mad", "full", 0)
    with pytest.raises(ValueError, match="statistic"):
        _core.smooth_clip(
            noisy, mask, 2, 3, 4, [0.0], [0], 4.0, 2.0, "gauss", "full", 0
        )
    with pytest.raises(ValueError, match="voxels"):
        _core.smooth_clip(noisy, mask, 2, 3, 5, [0.0], [0], 4.0, 2.0, "mad", "full", 0)


def _write(path, cube, stokes=True):
    h = fits.Header()
    data = cube[None] if stokes else cube
    h["CTYPE1"], h["CTYPE2"], h["CTYPE3"] = "RA---SIN", "DEC--SIN", "FREQ"
    h["CRVAL3"], h["CDELT3"], h["CRPIX3"] = 1.4e9, 1e5, 1.0
    if stokes:
        h["CTYPE4"], h["CRVAL4"] = "STOKES", 1.0
    fits.PrimaryHDU(data, h).writeto(path)


def test_make_links_and_writes_the_cube_header(tmp_path):
    cube, source = synthetic()
    _write(tmp_path / "c.fits", cube)
    rec = line_mask.make(tmp_path / "c.fits", tmp_path / "m.fits")
    with fits.open(tmp_path / "m.fits", memmap=False) as h:
        mask, header = np.asarray(h[0].data), h[0].header
    assert mask.shape == (1, *cube.shape) and header["CTYPE3"] == "FREQ"
    assert rec["voxels"] == int(mask.sum()) <= rec["detected"]
    assert rec["linker"]["sources"] >= 1
    assert mask[0][source > 3.0].all()
    # Noise spikes alone (smaller than 5 x 5 x 5) are dropped by the linker.
    free = np.random.default_rng(9).normal(size=(30, 30, 30)).astype(np.float32)
    _write(tmp_path / "n.fits", free, stokes=False)
    rec = line_mask.make(tmp_path / "n.fits", tmp_path / "nm.fits", threshold=5.0)
    assert rec["linker"]["sources"] == 0 and rec["voxels"] == 0
    with pytest.raises(line_mask.MaskError, match="exists"):
        line_mask.make(tmp_path / "n.fits", tmp_path / "nm.fits")


def test_command_line(tmp_path):
    cube, _ = synthetic(shape=(20, 32, 32))
    _write(tmp_path / "c.fits", cube)
    rec = core_cli.dispatch(
        ["line", "mask", str(tmp_path / "c.fits"), "--kernels-z", "0,3",
         "--min-xy", "3", "--min-z", "3"]
    )  # fmt: skip
    assert (tmp_path / "c-mask.fits").exists()
    assert [k["width_z"] for k in rec["kernels"]] == [0, 3, 0, 3, 0, 3]


def test_sofia_parameters_and_missing_binary(tmp_path, monkeypatch):
    text = line_mask.sofia_parameters(
        tmp_path / "c.fits", tmp_path, "c", [0, 3], [0, 3, 7], 4.0,
        ["linker.minSizeZ=3"],
    )  # fmt: skip
    assert "scfind.kernelsXY = 0, 3\n" in text
    assert "scfind.kernelsZ = 0, 3, 7\n" in text
    assert text.endswith("linker.minSizeZ = 3\n")
    with pytest.raises(line_mask.MaskError, match="KEY=VALUE"):
        line_mask.sofia_parameters(
            tmp_path / "c.fits", tmp_path, "c", [0], [0], 4, ["x"]
        )
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(line_mask.MaskError, match="SoFiA-2 not found"):
        line_mask.sofia(tmp_path / "c.fits", tmp_path / "out")


def test_spectral_noise_scaling(tmp_path):
    rng = np.random.default_rng(2)
    cube = rng.normal(0, 1.0, (12, 40, 40)).astype(np.float32)
    cube[6] *= 10.0  # one loud channel
    _write(tmp_path / "c.fits", cube, stokes=False)
    plain = line_mask.make(
        tmp_path / "c.fits", tmp_path / "a.fits", kernels_xy=[0], kernels_z=[0],
        threshold=4.0, link=False,
    )  # fmt: skip
    scaled = line_mask.make(
        tmp_path / "c.fits", tmp_path / "b.fits", kernels_xy=[0], kernels_z=[0],
        threshold=4.0, link=False, scale_noise="spectral",
    )  # fmt: skip
    with fits.open(tmp_path / "a.fits") as a, fits.open(tmp_path / "b.fits") as b:
        loud_a = int(np.asarray(a[0].data)[6].sum())
        loud_b = int(np.asarray(b[0].data)[6].sum())
    # Unscaled, the loud channel is all detections; scaled, it is like the rest.
    assert loud_a > 100 and loud_b < 10
    assert scaled["scale_noise"] == "spectral" and plain["scale_noise"] == "none"
    noise = line_mask.channel_noise(cube)
    assert 8 < noise[6] / np.median(noise) < 12
