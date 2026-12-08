# SPDX-License-Identifier: MIT
# Clean-room rewrite, 2026-12-08, written only from public documentation:
# casacore note 263 "MeasurementSet Selection Syntax" and casadocs' "Visibility
# Data Selection" and gaincal pages. The rules and the sentence each rests on are
# listed in research/cal-select.md, "Clean-room rewrite, 2026-12-08".
"""A calibration term's own `scan` and `timerange` (issue #74).

CASA's `gaincal` takes `scan` and `timerange` strings in the MeasurementSet
selection syntax. A rang-core term may carry the same two keys; they restrict
the rows the term solves on, within the run's own scan list (`data.scans`).
This module parses the two strings (a documented subset of the syntax) and
turns them into a row mask.

- `scan_text(value)`: a configuration value (string, integer or list of
  integers) checked and returned as the scan string, or None when blank.
- `parse_scan(text)`, `parse_timerange(text)`: the clauses of a string; a
  form outside the subset is a `ValueError` naming the forms taken
  (`SCAN_FORMS`, `TIME_FORMS`).
- `for_term(scans, term)`: what a term's solve gets as its `scan` argument:
  `scans` itself (the run's list, or None) when the term has neither key, else
  a `RowSelection`.
- `RowSelection.keep(ms, keep)`: `keep` AND the rows the selection takes.
- `scan_setting(scan)`: the `scan` entry of a solution's recorded settings.

Scan forms: `N`; `N~M` (both ends included; N greater than M is an error);
`<N`, `<=N`, `>N`, `>=N`; clauses joined by commas, each adding rows.

Time forms: a time is `YYYY/MM/DD/hh:mm:ss[.f]` or `hh:mm:ss[.f]` (the date of
the MeasurementSet's first row); hours of 24 or more run into the next days.
`T0~T1` takes T0 <= TIME <= T1 (T1 without a date takes T0's); `T0+hh:mm:ss`
takes T0 <= TIME <= T0 + the duration; `>T` takes TIME > T and `<T` TIME < T;
a single `T` takes |TIME - T| < the first row's EXPOSURE. Fractions of a
second are used as written. Clauses are joined by commas, each adding rows.
Blanks anywhere are ignored, and a blank string selects everything.
"""

import datetime as _dt
import re

import numpy as np

from . import core_ms

SCAN_FORMS = "N, N~M, <N, <=N, >N or >=N, joined by commas, or a list of numbers"
TIME_FORMS = (
    "times YYYY/MM/DD/hh:mm:ss[.f] or hh:mm:ss[.f], as T0~T1, T0+hh:mm:ss, "
    ">T, <T or a single T, joined by commas"
)

_MJD_EPOCH = _dt.date(1858, 11, 17)
_DAY = 86400.0
_SCAN_CLAUSE = re.compile(r"(<=|>=|<|>)?(\d+)(?:~(\d+))?")
_TIME = re.compile(
    r"(?:(?P<year>\d{4})/(?P<month>\d{1,2})/(?P<day>\d{1,2})/)?"
    r"(?P<h>\d+):(?P<m>\d+):(?P<s>\d+(?:\.\d*)?)"
)
_DURATION = re.compile(r"(?P<h>\d+):(?P<m>\d+):(?P<s>\d+(?:\.\d*)?)")
_HH_MM = re.compile(r"(?:\d{4}/\d{1,2}/\d{1,2}/)?\d+:\d+(?:\.\d*)?")


def _squeeze(text):
    """`text` without blanks (blanks anywhere have no effect)."""
    return "".join(text.split())


# ---------------------------------------------------------------- scans


def parse_scan(text):
    """The clauses of scan string `text`: a tuple of `(lo, hi)`, the
    scans lo..hi with both ends included, None for an open end (`N` is
    `(N, N)`, `>N` is `(N + 1, None)`, `<N` is `(None, N - 1)`). A blank string is a ValueError here: "no
    selection" is the caller's None (`scan_text`, `for_term`)."""
    if not isinstance(text, str):
        raise TypeError(f"scan: a string ({SCAN_FORMS}), not {text!r}")
    body = _squeeze(text)
    if not body:
        raise ValueError(f"scan: an empty string ({SCAN_FORMS})")
    clauses = []
    for part in body.split(","):
        m = _SCAN_CLAUSE.fullmatch(part)
        if m is None or (m.group(1) and m.group(3)):
            raise ValueError(f"scan {text!r}: {part!r} is not one of {SCAN_FORMS}")
        op, a, b = m.group(1), int(m.group(2)), m.group(3)
        if b is not None:
            b = int(b)
            if a > b:
                raise ValueError(f"scan {text!r}: range {part!r} runs backwards")
            clauses.append((a, b))
        else:
            clauses.append(_BOUND[op](a))
    return tuple(clauses)


# Integer scans: >N is >=N+1 and <N is <=N-1.
_BOUND = {
    None: lambda n: (n, n),
    "<": lambda n: (None, n - 1),
    "<=": lambda n: (None, n),
    ">": lambda n: (n + 1, None),
    ">=": lambda n: (n, None),
}


def scan_mask(scan, numbers):
    """The rows of SCAN_NUMBER `numbers` that scan string `scan` (or its
    `parse_scan` clauses) takes: any clause taking a row keeps it."""
    numbers = np.asarray(numbers)
    clauses = parse_scan(scan) if isinstance(scan, str) else tuple(scan)
    if not clauses:
        return np.ones(numbers.shape, bool)
    out = np.zeros(numbers.shape, bool)
    for lo, hi in clauses:
        hit = np.ones(numbers.shape, bool)
        if lo is not None:
            hit &= numbers >= lo
        if hi is not None:
            hit &= numbers <= hi
        out |= hit
    return out


def _is_int(value):
    return isinstance(value, (int, np.integer)) and not isinstance(value, bool)


def scan_text(value):
    """Configuration value `value` as a scan string: a string is checked
    and returned as written (None when blank), an integer N gives "N" and a
    list of integers "N1,N2,...". Other types are a TypeError, a string
    outside the forms or a negative number a ValueError."""
    if value is None:
        return None
    if _is_int(value):
        if value < 0:
            raise ValueError(f"scan: scan numbers are not negative, not {value}")
        return str(int(value))
    if isinstance(value, (list, tuple)):
        if not value or not all(_is_int(v) for v in value):
            raise TypeError(
                f"scan: a list of scan numbers ({SCAN_FORMS}), not {value!r}"
            )
        if any(v < 0 for v in value):
            raise ValueError(f"scan: scan numbers are not negative, not {value!r}")
        return ",".join(str(int(v)) for v in value)
    if not isinstance(value, str):
        raise TypeError(f"scan: a string ({SCAN_FORMS}), not {value!r}")
    if not _squeeze(value):
        return None
    parse_scan(value)
    return value


# ---------------------------------------------------------------- times


def _date_seconds(year, month, day, text):
    try:
        date = _dt.date(int(year), int(month), int(day))
    except ValueError as err:
        raise ValueError(f"timerange {text!r}: {year}/{month}/{day}: {err}") from None
    return (date - _MJD_EPOCH).days * _DAY


def _seconds(m):
    return int(m.group("h")) * 3600.0 + int(m.group("m")) * 60.0 + float(m.group("s"))


def _time(part, text):
    """One time: `(date, seconds)`, date the MJD seconds of its calendar day
    (None when not written) and seconds since that day's start."""
    m = _TIME.fullmatch(part)
    if m is None:
        if _HH_MM.fullmatch(part):
            raise ValueError(
                f"timerange {text!r}: {part!r} has two fields; the selection syntax "
                "drops fields from the left, so it would read as minutes and seconds. "
                f"Write hh:mm:ss ({TIME_FORMS})"
            )
        raise ValueError(f"timerange {text!r}: {part!r} is not a time ({TIME_FORMS})")
    date = None
    if m.group("year") is not None:
        date = _date_seconds(m.group("year"), m.group("month"), m.group("day"), text)
    return date, _seconds(m)


def _backwards(t0, t1):
    """Whether range T0~T1 ends before it starts, when that is known
    without the MeasurementSet (None when T1 has a date and T0 none)."""
    if t1[0] is None:  # T1 takes T0's date
        return t1[1] < t0[1]
    if t0[0] is not None:
        return t1[0] + t1[1] < t0[0] + t0[1]
    return None


def parse_timerange(text):
    """The clauses of timerange string `text`: a tuple of `(op, t0, t1)`
    with op one of `"~", "+", ">", "<", "="`; `t0` a time `(date, seconds)`
    (date None when not written), `t1` the end time of `~`, the duration in
    seconds of `+`, else None. A blank string is a ValueError here: "no
    selection" is the caller's None (`for_term`, the configuration)."""
    if not isinstance(text, str):
        raise TypeError(f"timerange: a string ({TIME_FORMS}), not {text!r}")
    body = _squeeze(text)
    if not body:
        raise ValueError(f"timerange: an empty string ({TIME_FORMS})")
    clauses = []
    for part in body.split(","):
        if not part:
            raise ValueError(f"timerange {text!r}: an empty clause ({TIME_FORMS})")
        if part[0] in "<>":
            if part[1:2] == "=":
                raise ValueError(
                    f"timerange {text!r}: {part!r}: only > and < ({TIME_FORMS})"
                )
            clauses.append((part[0], _time(part[1:], text), None))
        elif "~" in part:
            first, _, last = part.partition("~")
            t0, t1 = _time(first, text), _time(last, text)
            if _backwards(t0, t1):
                raise ValueError(
                    f"timerange {text!r}: {part!r} ends before it starts "
                    "(lower bound > upper bound)"
                )
            clauses.append(("~", t0, t1))
        elif "+" in part:
            first, _, length = part.partition("+")
            m = _DURATION.fullmatch(length)
            if m is None:
                raise ValueError(
                    f"timerange {text!r}: {length!r} is not a duration hh:mm:ss[.f] "
                    f"({TIME_FORMS})"
                )
            clauses.append(("+", _time(first, text), _seconds(m)))
        else:
            clauses.append(("=", _time(part, text), None))
    return tuple(clauses)


def time_mask(timerange, times, first_time, exposure):
    """The rows of TIME `times` (MJD seconds) that timerange string
    `timerange` (or its `parse_timerange` clauses) takes; `first_time` and
    `exposure` are the first row's TIME and EXPOSURE (the default date and
    the width of a single time). Any clause taking a row keeps it."""
    times = np.asarray(times, np.float64)
    clauses = (
        parse_timerange(timerange) if isinstance(timerange, str) else tuple(timerange)
    )
    if not clauses:
        return np.ones(times.shape, bool)
    day0 = np.floor(first_time / _DAY) * _DAY
    out = np.zeros(times.shape, bool)
    for op, t0, t1 in clauses:
        date0 = t0[0] if t0[0] is not None else day0
        a = date0 + t0[1]
        if op == "~":
            b = (t1[0] if t1[0] is not None else date0) + t1[1]
            if b < a:
                raise ValueError(
                    "timerange: a range ends before it starts (lower bound > upper bound)"
                )
            out |= (times >= a) & (times <= b)
        elif op == "+":
            out |= (times >= a) & (times <= a + t1)
        elif op == ">":
            out |= times > a
        elif op == "<":
            out |= times < a
        else:
            out |= np.abs(times - a) < exposure
    return out


# ---------------------------------------------------------------- terms


class RowSelection:
    """A term's `scan` and `timerange` within the run's scan list `scans`
    (None: every scan). Both keys given: a row must satisfy both."""

    def __init__(self, scans=None, scan=None, timerange=None):
        self.scans = None if scans is None else [int(s) for s in np.atleast_1d(scans)]
        self.scan = scan_text(scan)
        if timerange is not None and not isinstance(timerange, str):
            raise TypeError(f"timerange: a string ({TIME_FORMS}), not {timerange!r}")
        self.timerange = timerange if timerange and _squeeze(timerange) else None
        # Parsed now, so a bad string fails here and not in a solve.
        self._scan = parse_scan(self.scan) if self.scan else ()
        self._time = parse_timerange(self.timerange) if self.timerange else ()

    def keep(self, ms, keep=None):
        """`keep` (a row mask; None for every row) AND the rows of `ms`
        this selection takes."""
        with core_ms.open_table(ms) as t:
            numbers = np.asarray(t.getcol("SCAN_NUMBER"))
            out = np.ones(numbers.shape, bool) if keep is None else np.array(keep, bool)
            if self.scans is not None:
                out &= np.isin(numbers, self.scans)
            if self._scan:
                out &= scan_mask(self._scan, numbers)
            if self._time:
                times = np.asarray(t.getcol("TIME"), np.float64)
                exposure = 0.0
                if any(op == "=" for op, _, _ in self._time):
                    exposure = float(np.asarray(t.getcol("EXPOSURE", 0, 1)).ravel()[0])
                first = float(times[0]) if times.size else 0.0
                out &= time_mask(self._time, times, first, exposure)
        return out

    def setting(self):
        """The recorded form, also used in messages: `within` the run's
        scans (left out when every scan), and the `scan` and `timerange`
        strings given."""
        out = {} if self.scans is None else {"within": list(self.scans)}
        if self.scan is not None:
            out["scan"] = self.scan
        if self.timerange is not None:
            out["timerange"] = self.timerange
        return out

    def __repr__(self):
        return (
            f"RowSelection(scans={self.scans!r}, scan={self.scan!r}, "
            f"timerange={self.timerange!r})"
        )

    def __eq__(self, other):
        return isinstance(other, RowSelection) and self.setting() == other.setting()

    __hash__ = None


def for_term(scans, term):
    """The `scan` argument of `term`'s solve: `scans` itself (the run's scan
    list, or None) when the term gives neither `scan` nor `timerange`, else
    a `RowSelection` of both within `scans`."""
    scan = term.get("scan")
    timerange = term.get("timerange")
    if isinstance(scan, str) and not _squeeze(scan):
        scan = None
    if isinstance(timerange, str) and not _squeeze(timerange):
        timerange = None
    if scan is None and timerange is None:
        return scans
    return RowSelection(scans, scan, timerange)


def scan_setting(scan):
    """The `scan` entry of a solve's recorded settings: a list of scan
    numbers as integers, or a `RowSelection`'s recorded form."""
    if scan is None:
        return None
    if isinstance(scan, RowSelection):
        return scan.setting()
    return [int(s) for s in np.atleast_1d(scan)]
