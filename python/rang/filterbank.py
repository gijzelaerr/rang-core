# SPDX-License-Identifier: MIT
"""SIGPROC filterbank reader: product B0 of the beamformed time-series scope
(research/bf-timeseries-scope.md, section 3; issue #19).

`read_header(path)` gives the header as a dict plus the layout; `read(path,
start, count)` gives float32 data of shape `(samples, nifs, nchans)` with
the channel frequencies. The parsing and unpacking are in Rust
(`rang._core.filterbank_header`, `filterbank_read`, `core/src/filterbank.rs`).

Supported: `nbits` 8 (unsigned, or signed when `signed` is 1), 16
(unsigned) and 32 (float); either sign of `foff`; any `nifs`. `nsamples` is
computed from the file size; the header's own value, if any, stays in
`header["nsamples"]`. A trailing partial sample is not read and gives a
warning. 1-, 2- and 4-bit data and unknown keywords raise ValueError.

Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
see `LICENSES/MIT.txt`.
"""

import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import _core


@dataclass(frozen=True)
class FilterbankHeader:
    """A filterbank header and the layout of its data."""

    header: dict
    header_bytes: int
    nsamples: int
    trailing_bytes: int

    @property
    def nchans(self) -> int:
        return int(self.header["nchans"])

    @property
    def nifs(self) -> int:
        return int(self.header.get("nifs", 1))

    @property
    def nbits(self) -> int:
        return int(self.header["nbits"])

    @property
    def tsamp(self) -> float:
        return float(self.header["tsamp"])

    def frequencies_mhz(self) -> np.ndarray:
        """Channel centre frequencies in MHz: `fch1 + i * foff`."""
        h = self.header
        return h["fch1"] + np.arange(self.nchans, dtype=np.float64) * h["foff"]


def read_header(path) -> FilterbankHeader:
    """The header of the filterbank at `path`."""
    entries, header_bytes, nsamples, trailing = _core.filterbank_header(Path(path))
    header = {}
    for key, value in entries:
        header.setdefault(key, value)
    if trailing:
        warnings.warn(
            f"{path}: {trailing} bytes after the last whole sample are not read",
            stacklevel=2,
        )
    return FilterbankHeader(header, header_bytes, nsamples, trailing)


def read(path, start: int = 0, count: int | None = None):
    """(header, data) for `count` samples (all when None) from `start`:
    data is float32 of shape `(samples, nifs, nchans)`."""
    hdr = read_header(path)
    n, values = _core.filterbank_read(Path(path), start, count)
    return hdr, values.reshape(n, hdr.nifs, hdr.nchans)
