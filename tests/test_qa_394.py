# SPDX-License-Identifier: MIT
"""Issue #394: `rang-core qa` cross-matches an image's sources with RACS,
NVSS and SUMSS catalogue files. The fixtures in tests/data/qa are small
synthetic cuts in each survey's export layout (VizieR asu-tsv with
sexagesimal positions, a CASDA-style CSV, a PyBDSF `.srl`), built from the
same five sources as the image here, with known offsets and flux scales."""

import json
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, qa

DATA = Path(__file__).parent / "data" / "qa"
FREQ = 1.284e9
# (RA, Dec, flux Jy) of the image's sources; the fixtures were made from them.
SOURCES = [
    (150.0100, -29.9900, 0.50),
    (149.9850, -30.0120, 0.20),
    (150.0180, -30.0150, 0.08),
    (149.9950, -29.9800, 0.12),
    (149.9800, -29.9950, 0.05),
]
BEAM_ARCSEC = 8.0
PIX_ARCSEC = 2.0


def make_image(path, noise=5e-4, seed=394, residual=None):
    """A SIN image of the five point sources convolved with the beam (Jy/beam)."""
    from astropy.io import fits
    from astropy.wcs import WCS

    n = 256
    w = WCS(naxis=4)
    w.wcs.ctype = ["RA---SIN", "DEC--SIN", "FREQ", "STOKES"]
    w.wcs.crval = [150.0, -30.0, FREQ, 1.0]
    w.wcs.crpix = [n / 2 + 1, n / 2 + 1, 1, 1]
    w.wcs.cdelt = [-PIX_ARCSEC / 3600, PIX_ARCSEC / 3600, 1e6, 1]
    rng = np.random.default_rng(seed)
    img = noise * rng.standard_normal((n, n))
    x, y = w.celestial.world_to_pixel_values(
        [s[0] for s in SOURCES], [s[1] for s in SOURCES]
    )
    sigma = BEAM_ARCSEC / PIX_ARCSEC / (2 * np.sqrt(2 * np.log(2)))
    yy, xx = np.indices((n, n))
    for xi, yi, (_, _, flux) in zip(x, y, SOURCES, strict=True):
        img += flux * np.exp(-((xx - xi) ** 2 + (yy - yi) ** 2) / (2 * sigma**2))
    header = w.to_header()
    header["BMAJ"] = header["BMIN"] = BEAM_ARCSEC / 3600
    header["BPA"] = 0.0
    header["BUNIT"] = "JY/BEAM"
    fits.PrimaryHDU(img[None, None].astype(np.float32), header).writeto(path)
    if residual is not None:
        res = noise * rng.standard_normal((n, n))
        fits.PrimaryHDU(res[None, None].astype(np.float32), header).writeto(residual)
    return path


def test_the_finder_recovers_the_sources(tmp_path):
    img = qa.read_image(make_image(tmp_path / "a-image.fits"))
    assert img.freq_hz == FREQ
    rms = qa.robust_rms(img.data)
    assert 4e-4 < rms < 6e-4
    src = qa.find_sources(img, rms)
    assert len(src) == len(SOURCES)
    truth = qa.Catalogue("truth", FREQ, *map(np.array, zip(*SOURCES)),
                         np.full(5, np.nan))  # fmt: skip
    a, b, sep = qa.crossmatch(src, truth, 2.0)
    assert len(a) == 5 and sep.max() < 0.3
    assert np.allclose(src.flux[a], truth.flux[b], rtol=0.03)


def test_readers_take_each_surveys_layout():
    nvss = qa.read_catalogue(DATA / "nvss.tsv", "nvss")
    assert nvss.name == "NVSS" and nvss.freq_hz == 1.4e9 and len(nvss) == 7
    assert nvss.ra[0] == pytest.approx(150.0100, abs=1e-5)
    assert nvss.dec[0] == pytest.approx(-29.9900 - 1 / 3600, abs=1e-5)
    assert nvss.flux[0] == pytest.approx(0.4706)  # mJy in the file
    sumss = qa.read_catalogue(DATA / "sumss.tsv", "sumss")
    assert sumss.freq_hz == 843e6 and len(sumss) == 5
    racs = qa.read_catalogue(DATA / "racs.csv", "racs")
    assert racs.name == "RACS-low" and racs.freq_hz == 887.5e6
    assert racs.flux_err[0] == pytest.approx(3e-4)
    bdsf = qa.read_pybdsf(DATA / "pybdsf.srl", FREQ)
    assert len(bdsf) == 5 and bdsf.flux[0] == pytest.approx(0.5)
    with pytest.raises(ValueError, match="survey"):
        qa.read_catalogue(DATA / "racs.csv", "first")
    with pytest.raises(ValueError, match="no flux column"):
        qa.read_catalogue(DATA / "racs.csv", "nvss")


def test_offsets_and_flux_ratios_against_each_survey(tmp_path):
    image = make_image(tmp_path / "a-image.fits", residual=tmp_path / "a-residual.fits")
    rec = qa.qa(
        image, residual=tmp_path / "a-residual.fits",
        catalogues=[("nvss", DATA / "nvss.tsv"), ("sumss", DATA / "sumss.tsv"),
                    ("racs", DATA / "racs.csv")],
    )  # fmt: skip
    assert rec["sources"]["count"] == 5 and rec["frequency_hz"] == FREQ
    assert rec["dynamic_range"] == pytest.approx(0.5 / rec["rms_jy"], rel=0.05)
    by = {c["catalogue"]: c for c in rec["catalogues"]}
    nvss = by["NVSS"]
    # The source outside the image is left out; the faint one is unmatched.
    assert nvss["catalogue_sources_in_image"] == 6 and nvss["matched"] == 5
    assert nvss["offset_dec_arcsec"]["median"] == pytest.approx(1.0, abs=0.3)
    assert abs(nvss["offset_ra_arcsec"]["median"]) < 0.3
    assert nvss["flux_ratio"]["median"] == pytest.approx(1.0, abs=0.03)
    sumss = by["SUMSS"]
    assert sumss["offset_ra_arcsec"]["median"] == pytest.approx(0.5, abs=0.3)
    assert sumss["flux_ratio"]["median"] == pytest.approx(1.1, abs=0.03)
    assert by["RACS-low"]["flux_ratio"]["median"] == pytest.approx(0.95, abs=0.03)
    # A PyBDSF list instead of the finder: the fluxes are its own.
    rec = qa.qa(
        image, sources=DATA / "pybdsf.srl", catalogues=[("racs", DATA / "racs.csv")]
    )
    assert rec["sources"]["from"] == "pybdsf"
    assert rec["catalogues"][0]["flux_ratio"]["median"] == pytest.approx(0.95, abs=1e-3)


def test_crossmatch_is_one_to_one_closest_first():
    src = qa.Catalogue("s", 1e9, np.array([10.0, 10.0 + 2 / 3600]), np.array([0.0, 0.0]),
                       np.ones(2), np.ones(2))  # fmt: skip
    cat = qa.Catalogue("c", 1e9, np.array([10.0 + 1.5 / 3600]), np.array([0.0]),
                       np.ones(1), np.ones(1))  # fmt: skip
    a, b, sep = qa.crossmatch(src, cat, 5.0)
    assert list(a) == [1] and list(b) == [0]
    assert sep[0] == pytest.approx(0.5, abs=1e-6)


def test_the_command_writes_json(tmp_path, capsys):
    image = make_image(tmp_path / "a-image.fits")
    out = tmp_path / "qa.json"
    code = core_cli.main(["qa", str(image), "--nvss", str(DATA / "nvss.tsv"),
                          "--out", str(out), "--no-matches"])  # fmt: skip
    assert code == 0
    rec = json.loads(out.read_text(encoding="utf-8"))
    assert rec["catalogues"][0]["matched"] == 5
    assert "matches" not in rec["catalogues"][0]
    assert "NVSS: 5 of 6 matched" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="missing.fits"):
        core_cli.main(["qa", str(tmp_path / "missing.fits")])


def test_the_command_writes_a_receipt_with_the_summary(tmp_path):
    image = make_image(tmp_path / "b-image.fits")
    assert core_cli.main(["qa", str(image), "--racs", str(DATA / "racs.csv")]) == 0
    receipt = tmp_path / "b-image.qa.rang-receipt.json"
    rec = json.loads(receipt.read_text(encoding="utf-8"))
    assert rec["stage"] == "qa" and rec["exit"] == 0
    assert rec["qa"]["catalogues"][0]["matched"] == 5
    assert "matches" not in rec["qa"]["catalogues"][0]
    names = {Path(p["path"]).name for p in rec["inputs"]}
    assert {"b-image.fits", "racs.csv"} <= names
    assert [Path(p["path"]).name for p in rec["outputs"]] == ["b-image.qa.json"]
    # A failed call leaves a receipt with its exit code; --no-receipt none.
    with pytest.raises(SystemExit):
        core_cli.main(["qa", str(image), "--nvss", str(tmp_path / "none.tsv"),
                       "--out", str(tmp_path / "c.qa.json")])  # fmt: skip
    failed = json.loads((tmp_path / "c.qa.rang-receipt.json").read_text("utf-8"))
    assert failed["exit"] == 2 and failed["qa"] is None
    core_cli.main(["--no-receipt", "qa", str(image), "--out", str(tmp_path / "d.json")])
    assert not (tmp_path / "d.qa.rang-receipt.json").exists()


def test_the_mcp_tool_reads_and_writes_nothing(tmp_path):
    from rang import mcp_tools

    image = make_image(tmp_path / "e-image.fits")
    before = sorted(p.name for p in tmp_path.iterdir())
    tools = mcp_tools.Tools(roots=[tmp_path, DATA])
    out = tools.qa(
        image, {"nvss": str(DATA / "nvss.tsv"), "sumss": [str(DATA / "sumss.tsv")]}
    )
    json.dumps(out, allow_nan=False)
    assert [c["matched"] for c in out["catalogues"]] == [5, 5]
    assert "matches" not in out["catalogues"][0]
    assert (
        "matches"
        in tools.qa(image, {"nvss": str(DATA / "nvss.tsv")}, matches=True)[
            "catalogues"
        ][0]
    )
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    with pytest.raises(mcp_tools.ToolError, match="survey 'first'"):
        tools.qa(image, {"first": str(DATA / "nvss.tsv")})
    with pytest.raises(mcp_tools.ToolError, match="outside"):
        mcp_tools.Tools(roots=[DATA]).qa(image)
