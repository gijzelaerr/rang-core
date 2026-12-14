# SPDX-License-Identifier: MIT
"""Issue #168: `rang-core pbcor` and `rang-core mosaic` (rang.mosaic), the
example script's functions moved into the package; the commands write what
the functions write."""

import json

import numpy as np
import pytest

pytest.importorskip("scipy")
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.io import fits
from rang import core_cli, mosaic
from test_gc_mosaic import FLUX, SOURCE, write_pointing


def _pointings(tmp_path):
    paths = []
    for i, ra in enumerate((266.25, 266.55)):
        p = tmp_path / f"p{i}-image.fits"
        write_pointing(p, SkyCoord(ra * u.deg, -28.94 * u.deg))
        paths.append(p)
    return paths


def test_the_commands_write_what_the_functions_write(tmp_path, capsys):
    paths = _pointings(tmp_path)
    core_cli.dispatch(["pbcor", str(paths[0]), str(tmp_path / "c.fits"), "--beam", "mauch"])  # fmt: skip
    record = json.loads(capsys.readouterr().out)
    assert record["pb"] == str(tmp_path / "c-pb.fits")
    want, b = mosaic.pbcor(paths[0], tmp_path / "f.fits", beam_name="mauch")
    got = fits.getdata(tmp_path / "c.fits")
    assert np.array_equal(np.isnan(got), np.isnan(want.astype(np.float32)))
    assert np.array_equal(got[~np.isnan(got)], want.astype(np.float32)[~np.isnan(got)])
    assert np.array_equal(fits.getdata(tmp_path / "c-pb.fits"), b.astype(np.float32))
    assert record["pixels_kept"] == int(np.isfinite(want).sum())

    out = tmp_path / "m.fits"
    core_cli.dispatch(["mosaic", str(out), *map(str, paths), "--beam", "mauch"])
    record = json.loads(capsys.readouterr().out)
    plane, den, wcs = mosaic.mosaic(tmp_path / "n.fits", paths, "mauch", frame="icrs")
    got = fits.getdata(out)
    assert np.array_equal(np.isnan(got), np.isnan(plane))
    assert np.array_equal(
        got[np.isfinite(got)], plane.astype(np.float32)[np.isfinite(got)]
    )
    assert record["shape"] == list(den.shape)
    x, y = wcs.world_to_pixel(SOURCE)
    assert got[round(float(y)), round(float(x))] == pytest.approx(FLUX, rel=2e-2)
    assert "rang mosaic: 2 pointings" in str(fits.getheader(out)["HISTORY"])


def test_a_refused_input_exits_2(tmp_path, capsys):
    path = tmp_path / "flat.fits"
    fits.writeto(path, np.zeros((4, 4), np.float32))
    with pytest.raises(SystemExit) as exc:
        core_cli.dispatch(["pbcor", str(path), str(tmp_path / "o.fits"), "--beam", "mauch"])  # fmt: skip
    assert exc.value.code == 2
    assert "no FREQ axis" in capsys.readouterr().err
