# SPDX-License-Identifier: MIT
"""Step L10 (#171): `rang-core line cube` stacks GeMClean's per-channel
FITS into one cube: planes byte-identical, the spectral axis, SPECSYS,
RESTFRQ, per-plane beams in a BEAMS table, VRAD, no Stokes axis and
blanked empty channels."""

import numpy as np
import pytest
from rang import core_cli, line_cube

fits = pytest.importorskip("astropy.io.fits")
N, NCHAN, F0, DF = 16, 5, 1.4190e9, 26123.046875


def write_channels(tmp_path, kind="image", beams=None, zero=(), name="cube"):
    """Per-channel files as gemclean writes them (NAXIS 4, FREQ, STOKES)."""
    rng = np.random.default_rng(1)
    planes = []
    for c in range(NCHAN):
        data = rng.standard_normal((1, 1, N, N)).astype(np.float32)
        if c in zero:
            data[:] = 0
        h = fits.Header()
        for i, (ctype, crval, cdelt) in enumerate(
            (("RA---SIN", 150.1, -1e-3), ("DEC--SIN", 2.2, 1e-3),
             ("FREQ", F0 + c * DF, DF), ("STOKES", 1.0, 1.0)), start=1
        ):  # fmt: skip
            h[f"CTYPE{i}"], h[f"CRVAL{i}"], h[f"CDELT{i}"] = ctype, crval, cdelt
            h[f"CRPIX{i}"] = N / 2 + 1 if i < 3 else 1.0
        h["SPECSYS"] = "TOPOCENT"
        if beams is not None:
            h["BMAJ"], h["BMIN"], h["BPA"] = beams[c]
        fits.PrimaryHDU(data, h).writeto(tmp_path / f"{name}-{c:04d}-{kind}.fits")
        planes.append(data[0, 0])
    return tmp_path / name, planes


def test_planes_axis_and_per_plane_beams(tmp_path):
    beams = [(10 / 3600 + c * 1e-4, 8 / 3600, 30.0 + c) for c in range(NCHAN)]
    name, planes = write_channels(tmp_path, beams=beams, zero=(3,))
    files = line_cube.channel_files(name)
    assert [f.name for f in files] == [f"cube-{c:04d}-image.fits" for c in range(NCHAN)]
    out = tmp_path / "cube.fits"
    r = line_cube.assemble(files, out, specsys="BARYCENT")
    assert r == {"planes": NCHAN, "blanked": [3], "beams": "per-plane",
                 "specsys": "BARYCENT"}  # fmt: skip
    with fits.open(out) as hdul:
        h, data = hdul[0].header, hdul[0].data
        assert data.shape == (1, NCHAN, N, N)
        for c in range(NCHAN):
            if c == 3:
                assert np.isnan(data[0, c]).all()
            else:
                assert data[0, c].astype("<f4").tobytes() == planes[c].tobytes()
        assert (h["CTYPE3"], h["CRVAL3"], h["CDELT3"], h["CRPIX3"]) == (
            "FREQ", F0, pytest.approx(DF), 1.0)  # fmt: skip
        assert h["SPECSYS"] == "BARYCENT" and h["RESTFRQ"] == 1.420405752e9
        assert h["CASAMBM"] is True and "BMAJ" not in h
        t = hdul["BEAMS"].data
        assert np.allclose(t["BMAJ"], [b[0] * 3600 for b in beams], rtol=1e-6)
        assert np.allclose(t["BPA"], [b[2] for b in beams])
        assert list(t["CHAN"]) == list(range(NCHAN)) and not t["POL"].any()
        assert hdul["BEAMS"].header["NCHAN"] == NCHAN


def test_velocity_axis_common_beam_and_no_stokes(tmp_path):
    beams = [(10 / 3600, 8 / 3600, 30.0)] * NCHAN
    name, _ = write_channels(tmp_path, beams=beams)
    out = tmp_path / "v.fits"
    r = line_cube.assemble(
        line_cube.channel_files(name), out, velocity=True, drop_stokes=True,
        blank_empty=False,
    )  # fmt: skip
    assert r["beams"] == "common" and r["specsys"] == "TOPOCENT"
    with fits.open(out) as hdul:
        h, data = hdul[0].header, hdul[0].data
        assert data.shape == (NCHAN, N, N) and h["NAXIS"] == 3 and "CTYPE4" not in h
        assert h["CTYPE3"] == "VRAD" and h["CUNIT3"] == "m/s"
        c = 299792458.0
        assert h["CRVAL3"] == pytest.approx(c * (1 - F0 / 1.420405752e9))
        assert h["CDELT3"] == pytest.approx(-c * DF / 1.420405752e9)
        assert h["BMAJ"] == beams[0][0] and "BEAMS" not in [x.name for x in hdul]


def test_refusals(tmp_path):
    name, _ = write_channels(tmp_path)
    files = line_cube.channel_files(name)
    with pytest.raises(line_cube.CubeError, match="evenly spaced"):
        line_cube.assemble([files[0], files[1], files[3]], tmp_path / "x.fits")
    line_cube.assemble(files, tmp_path / "x.fits")
    with pytest.raises(line_cube.CubeError, match="exists"):
        line_cube.assemble(files, tmp_path / "x.fits")
    (tmp_path / "cube-0007-image.fits").write_bytes(files[0].read_bytes())
    with pytest.raises(line_cube.CubeError, match="not 0..n-1"):
        line_cube.channel_files(name)


def test_command_line_stacks_every_kind(tmp_path):
    name, _ = write_channels(tmp_path, "image")
    write_channels(tmp_path, "residual")
    done = core_cli.dispatch(["line", "cube", str(name), "--specsys", "LSRK"])
    assert sorted(done) == ["image", "residual"]
    for kind in ("image", "residual"):
        with fits.open(f"{name}-{kind}-cube.fits") as hdul:
            assert hdul[0].header["SPECSYS"] == "LSRK"
            assert hdul[0].data.shape == (1, NCHAN, N, N)


def test_an_empty_plane_without_a_beam(tmp_path):
    """`line image` writes a channel without weighted visibilities as an
    empty plane with no beam (#208): the beam check skips it, and per-plane
    beams give it zeros."""
    beams = [(10 / 3600 + c * 1e-4, 8 / 3600, 30.0 + c) for c in range(NCHAN)]
    name, _ = write_channels(tmp_path, beams=beams, zero=(2,))
    path = tmp_path / "cube-0002-image.fits"
    with fits.open(path, mode="update") as hdul:
        for key in ("BMAJ", "BMIN", "BPA"):
            del hdul[0].header[key]
    files = line_cube.channel_files(name)
    done = line_cube.assemble(files, tmp_path / "x.fits")
    assert done["beams"] == "per-plane" and done["blanked"] == [2]
    with fits.open(tmp_path / "x.fits") as hdul:
        table = hdul["BEAMS"].data
        assert table["BMAJ"][2] == 0 and table["BMAJ"][1] > 0
    # A beamless plane that is not empty is still refused.
    name, _ = write_channels(tmp_path, beams=beams, name="b")
    with fits.open(tmp_path / "b-0002-image.fits", mode="update") as hdul:
        del hdul[0].header["BMAJ"]
    with pytest.raises(line_cube.CubeError, match="some channel files"):
        line_cube.assemble(line_cube.channel_files(tmp_path / "b"), tmp_path / "y.fits")
