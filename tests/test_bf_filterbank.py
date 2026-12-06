# SPDX-License-Identifier: MIT
"""B0 (research/bf-timeseries-scope.md): the SIGPROC filterbank reader
against an independent pure-Python writer (struct, written from the SIGPROC
format description, not from the reader)."""

import struct

import numpy as np
import pytest
from rang import filterbank

INTS = {
    "telescope_id",
    "machine_id",
    "data_type",
    "nbits",
    "nchans",
    "nifs",
    "nsamples",
    "nbeams",
    "ibeam",
    "barycentric",
}
FLOATS = {
    "tstart",
    "tsamp",
    "fch1",
    "foff",
    "src_raj",
    "src_dej",
    "az_start",
    "za_start",
    "refdm",
}


def _s(text):
    b = text.encode()
    return struct.pack("<i", len(b)) + b


def write(path, header, data, *, extra=b"", tail=b""):
    out = _s("HEADER_START")
    for key, value in header.items():
        out += _s(key)
        if key in INTS:
            out += struct.pack("<i", value)
        elif key in FLOATS:
            out += struct.pack("<d", value)
        elif key == "signed":
            out += struct.pack("<b", value)
        else:
            out += _s(value)
    out += extra + _s("HEADER_END")
    path.write_bytes(
        out
        + np.ascontiguousarray(data).astype(data.dtype.newbyteorder("<")).tobytes()
        + tail
    )
    return len(out)


def base(nbits, nchans=16, nifs=1, foff=-0.8359375):
    return {
        "source_name": "SIM-B0",
        "telescope_id": 64,
        "machine_id": 0,
        "data_type": 1,
        "fch1": 1711.58203125,
        "foff": foff,
        "nchans": nchans,
        "nbits": nbits,
        "nifs": nifs,
        "tstart": 60650.5,
        "tsamp": 3.0624e-4,
        "src_raj": 123456.7,
        "src_dej": -301234.5,
    }


@pytest.mark.parametrize(
    ("nbits", "dtype", "signed"),
    [
        (8, np.uint8, None),
        (8, np.int8, 1),
        (16, np.uint16, None),
        (32, np.float32, None),
    ],
)
@pytest.mark.parametrize("nifs", [1, 2])
@pytest.mark.parametrize("foff", [-0.8359375, 0.25])
def test_round_trip(tmp_path, nbits, dtype, signed, nifs, foff):
    rng = np.random.default_rng(20261205 + nbits + nifs)
    nt, nch = 37, 16
    if dtype is np.float32:
        data = rng.normal(size=(nt, nifs, nch)).astype(np.float32)
    else:
        info = np.iinfo(dtype)
        data = rng.integers(
            info.min, info.max, size=(nt, nifs, nch), endpoint=True
        ).astype(dtype)
    hdr = base(nbits, nch, nifs, foff)
    if signed is not None:
        hdr["signed"] = signed
    path = tmp_path / "x.fil"
    hb = write(path, hdr, data)

    h = filterbank.read_header(path)
    assert h.header_bytes == hb
    assert (h.nsamples, h.trailing_bytes, h.nchans, h.nifs, h.nbits) == (
        nt,
        0,
        nch,
        nifs,
        nbits,
    )
    for key, value in hdr.items():
        assert h.header[key] == value, key
    assert "nsamples" not in h.header
    np.testing.assert_array_equal(
        h.frequencies_mhz(), hdr["fch1"] + np.arange(nch) * foff
    )

    _, got = filterbank.read(path)
    assert got.dtype == np.float32 and got.shape == (nt, nifs, nch)
    np.testing.assert_array_equal(got, data.astype(np.float32))

    _, part = filterbank.read(path, start=5, count=7)
    np.testing.assert_array_equal(part, data[5:12].astype(np.float32))
    _, end = filterbank.read(path, start=30, count=100)
    np.testing.assert_array_equal(end, data[30:].astype(np.float32))


def test_header_nsamples_kept_and_file_size_used(tmp_path):
    data = np.arange(10 * 4, dtype=np.uint8).reshape(10, 1, 4)
    hdr = base(8, 4) | {"nsamples": 999}
    path = tmp_path / "x.fil"
    write(path, hdr, data, tail=b"\x01\x02")
    with pytest.warns(UserWarning, match="2 bytes"):
        h = filterbank.read_header(path)
    assert h.header["nsamples"] == 999
    assert (h.nsamples, h.trailing_bytes) == (10, 2)
    with pytest.warns(UserWarning):
        _, got = filterbank.read(path)
    np.testing.assert_array_equal(got, data.astype(np.float32))


def test_frequency_table_flags_skipped(tmp_path):
    path = tmp_path / "x.fil"
    extra = _s("FREQUENCY_START") + _s("FREQUENCY_END")
    write(path, base(8, 4), np.zeros((3, 1, 4), np.uint8), extra=extra)
    assert filterbank.read_header(path).nsamples == 3


def test_refusals(tmp_path):
    path = tmp_path / "x.fil"
    write(path, base(4, 4), np.zeros((3, 1, 2), np.uint8))
    with pytest.raises(ValueError, match="not supported"):
        filterbank.read_header(path)
    write(path, base(8, 4), np.zeros((3, 1, 4), np.uint8), extra=_s("mystery"))
    with pytest.raises(ValueError, match="unknown header keyword"):
        filterbank.read_header(path)
    path.write_bytes(b"SIMPLE  =                    T" + b" " * 50)
    with pytest.raises(ValueError, match="not a SIGPROC filterbank"):
        filterbank.read_header(path)
    write(path, base(8, 4), np.zeros((3, 1, 4), np.uint8))
    with pytest.raises(ValueError, match="beyond"):
        filterbank.read(path, start=4)
