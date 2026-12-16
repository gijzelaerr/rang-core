# SPDX-License-Identifier: MIT
"""Issue #575: `gemclean::fits::read` BITPIX / axis checks,
`gemclean::mask::read_fits_mask` BITPIX check order (before `size` and
`chunks_exact`), and `line_transfer.model_frequencies` `CUNIT3` / `CRPIX3`
frequency conversion (byte-identical on Hz `CRPIX3 = 1` headers).
"""

from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from rang import _core, line_transfer


def _write_raw_fits(path: Path, cards: list[tuple[str, str]], payload: bytes) -> None:
    lines = []
    for k, v in cards:
        lines.append(f"{k:<8}= {v:>20}".ljust(80))
    lines.append("END".ljust(80))
    header = "".join(lines).encode("ascii")
    rem = len(header) % 2880
    if rem:
        header += b" " * (2880 - rem)
    pad = (2880 - (len(payload) % 2880)) % 2880
    path.write_bytes(header + payload + b"\x00" * pad)


def test_model_frequencies_honours_cunit3_and_crpix3(tmp_path):
    # 1. Standard Hz CRPIX3=1 header is bit-for-bit identical to float(CRVAL3).
    hz_path = tmp_path / "hz-model.fits"
    hdu = fits.PrimaryHDU(np.zeros((1, 1, 8, 8), dtype=np.float32))
    hdu.header["CTYPE3"] = "FREQ"
    hdu.header["CRVAL3"] = 1_420_405_751.77
    hdu.header["CDELT3"] = 26_123.0
    hdu.header["CRPIX3"] = 1.0
    hdu.header["CUNIT3"] = "Hz"
    hdu.writeto(hz_path)
    got_hz = line_transfer.model_frequencies([hz_path])
    assert got_hz.shape == (1,)
    assert got_hz[0] == float(hdu.header["CRVAL3"])

    # 2. External GHz and MHz headers with non-1 CRPIX3 convert to pixel 1 in Hz.
    ghz_path = tmp_path / "ghz-model.fits"
    hdu_g = fits.PrimaryHDU(np.zeros((1, 1, 8, 8), dtype=np.float32))
    hdu_g.header["CTYPE3"] = "FREQ"
    hdu_g.header["CRVAL3"] = 1.400  # at pixel 3
    hdu_g.header["CDELT3"] = 0.010  # 10 MHz
    hdu_g.header["CRPIX3"] = 3.0  # pixel 1 is 1.380 GHz
    hdu_g.header["CUNIT3"] = "GHz"
    hdu_g.writeto(ghz_path)

    mhz_path = tmp_path / "mhz-model.fits"
    hdu_m = fits.PrimaryHDU(np.zeros((1, 1, 8, 8), dtype=np.float32))
    hdu_m.header["CTYPE3"] = "FREQ"
    hdu_m.header["CRVAL3"] = 1420.0
    hdu_m.header["CDELT3"] = 1.0
    hdu_m.header["CRPIX3"] = 1.0
    hdu_m.header["CUNIT3"] = "MHz"
    hdu_m.writeto(mhz_path)

    freqs = line_transfer.model_frequencies([ghz_path, mhz_path])
    assert np.allclose(freqs, [1.38e9, 1.42e9], rtol=0, atol=1e-3)

    # 3. Non-frequency CUNIT3 raises TransferError.
    bad_path = tmp_path / "bad-model.fits"
    hdu_b = fits.PrimaryHDU(np.zeros((1, 1, 8, 8), dtype=np.float32))
    hdu_b.header["CTYPE3"] = "FREQ"
    hdu_b.header["CRVAL3"] = 100.0
    hdu_b.header["CUNIT3"] = "deg"
    hdu_b.writeto(bad_path)
    with pytest.raises(line_transfer.TransferError, match="CUNIT3"):
        line_transfer.model_frequencies([bad_path])


def test_gemclean_refuses_integer_bitpix_model_and_unsupported_mask_bitpix(tmp_path):
    # Integer BITPIX=64 model FITS must be refused cleanly, not misread as f64.
    int_model = tmp_path / "int64-model.fits"
    _write_raw_fits(
        int_model,
        [
            ("SIMPLE", "T"),
            ("BITPIX", "64"),
            ("NAXIS", "2"),
            ("NAXIS1", "4"),
            ("NAXIS2", "4"),
            ("CTYPE1", "'RA---SIN'"),
            ("CTYPE2", "'DEC--SIN'"),
            ("CRPIX1", "3.0"),
            ("CRPIX2", "3.0"),
            ("CRVAL1", "10.0"),
            ("CRVAL2", "-30.0"),
            ("CDELT1", "-0.001"),
            ("CDELT2", "0.001"),
        ],
        b"\x00" * (4 * 4 * 8),
    )
    out = np.zeros((1, 1), dtype=np.complex64)
    with pytest.raises((RuntimeError, ValueError), match="BITPIX 64"):
        _core.gemclean_predict(
            str(tmp_path / "int64"),
            1,
            None,
            1,
            1e-6,
            True,
            False,
            (np.deg2rad(10.0), np.deg2rad(-30.0)),
            np.zeros((1, 3), dtype=np.float64),
            np.array([1.4e9], dtype=np.float64),
            out,
        )

    # Mask with unsupported BITPIX=128 and minimal payload reports BITPIX, not truncated data.
    bad_mask = tmp_path / "bitpix128-mask.fits"
    _write_raw_fits(
        bad_mask,
        [
            ("SIMPLE", "T"),
            ("BITPIX", "128"),
            ("NAXIS", "2"),
            ("NAXIS1", "4"),
            ("NAXIS2", "4"),
        ],
        b"",
    )
    rc = _core.gemclean_main(
        [
            "gemclean",
            "-size",
            "4",
            "4",
            "-scale",
            "1asec",
            "-fits-mask",
            str(bad_mask),
            str(tmp_path / "nonexistent.ms"),
        ]
    )
    assert rc != 0
