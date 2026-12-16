# SPDX-License-Identifier: MIT
"""Issue #561: inputs whose restoring-beam areas differ by more than
BEAM_AREA_TOLERANCE are combined as before, at their own resolutions, but
the mosaic says so: a MosaicWarning, a header COMMENT and, from the
command, a warning line and `warnings` in its JSON record. Equal beams
write the same files as before."""

import json
import warnings

import numpy as np
import pytest

pytest.importorskip("scipy")
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.io import fits
from rang import core_cli, mosaic
from test_gc_mosaic import write_pointing


def _pointings(tmp_path, scale=1.0):
    paths = []
    for i, ra in enumerate((266.25, 266.55)):
        p = tmp_path / f"p{i}-image.fits"
        write_pointing(p, SkyCoord(ra * u.deg, -28.94 * u.deg))
        if i == 1 and scale != 1.0:
            with fits.open(p, mode="update") as hdul:
                hdul[0].header["BMAJ"] *= scale
        paths.append(p)
    return paths


def test_beam_area_spread():
    assert mosaic.beam_area_spread([{"BMAJ": 2.0, "BMIN": 1.0}]) is None
    assert mosaic.beam_area_spread([{"BMAJ": 2.0, "BMIN": 1.0}, {}]) is None
    spread = mosaic.beam_area_spread(
        [{"BMAJ": 2.0, "BMIN": 1.0}, {"BMAJ": 2.2, "BMIN": 1.0}]
    )
    assert spread == pytest.approx(0.1)


def test_equal_beams_say_nothing(tmp_path):
    paths = _pointings(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error", mosaic.MosaicWarning)
        mosaic.mosaic(tmp_path / "m.fits", paths, "mauch", frame="icrs")
    assert "issue #561" not in str(fits.getheader(tmp_path / "m.fits")["COMMENT"])


def test_a_small_difference_says_nothing(tmp_path):
    paths = _pointings(tmp_path, scale=1.04)
    with warnings.catch_warnings():
        warnings.simplefilter("error", mosaic.MosaicWarning)
        mosaic.mosaic(tmp_path / "m.fits", paths, "mauch", frame="icrs")


def test_unequal_beams_warn_and_keep_the_pixels(tmp_path):
    same = tmp_path / "same"
    same.mkdir()
    want, _, _ = mosaic.mosaic(same / "m.fits", _pointings(same), "mauch", frame="icrs")
    paths = _pointings(tmp_path, scale=1.5)
    with pytest.warns(mosaic.MosaicWarning, match="differ by up to 50.0 %"):
        got, _, _ = mosaic.mosaic(tmp_path / "m.fits", paths, "mauch", frame="icrs")
    assert np.array_equal(np.isnan(got), np.isnan(want))
    assert np.array_equal(got[np.isfinite(got)], want[np.isfinite(want)])
    header = fits.getheader(tmp_path / "m.fits")
    assert "issue #561" in str(header["COMMENT"])


def test_the_command_prints_the_warning(tmp_path, capsys):
    paths = _pointings(tmp_path, scale=1.5)
    out = tmp_path / "m.fits"
    core_cli.dispatch(["mosaic", str(out), *map(str, paths), "--beam", "mauch"])
    captured = capsys.readouterr()
    record = json.loads(captured.out)
    assert "rang-core mosaic: warning: input restoring-beam areas" in captured.err
    assert len(record["warnings"]) == 1
    (tmp_path / "same").mkdir()
    paths = _pointings(tmp_path / "same")
    core_cli.dispatch(["mosaic", str(out), *map(str, paths), "--beam", "mauch"])
    assert "warnings" not in json.loads(capsys.readouterr().out)
