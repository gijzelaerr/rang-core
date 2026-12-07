# SPDX-License-Identifier: GPL-3.0-or-later
"""CASA's `scan` and `timerange` selection for one calibrate term (issue #74,
research/cal-select.md).

A term's `scan:` and `timerange:` restrict the rows that term solves on, as
`gaincal(scan=..., timerange=...)` restricts them; applying the table is
unchanged. The grammar is casacore's MSSelection (`MSScanGram.yy`,
`MSTimeGram.yy`, `MSTimeParse.cc`), in the subset written out below; a form
outside it is a configuration error, never a guess.

Scan (`SCAN_NUMBER`), clauses joined by commas (their union):

- `N`; `N~M` (both ends included, M > N as casacore requires);
- `<N`, `<=N`, `>N`, `>=N`; `>=N&<=M`, `>N&<M`.

Timerange (`TIME`, UTC seconds), clauses joined by commas (their union).
A time is `YYYY/MM/DD/hh:mm:ss[.f]` or `hh:mm:ss[.f]`; a missing date is the
date of the MS's first row (casacore's default). Seconds are cut to whole
milliseconds as casacore cuts them.

- `T0~T1`: `T0 <= TIME <= T1`; `T1` without a date takes `T0`'s;
- `T0+D`: `T0 <= TIME <= T0 + D`, `D` a duration `hh:mm:ss[.f]`;
- `>T`: `TIME >= T`; `<T`: `TIME <= T` (casacore includes the bound);
- `T`: `|TIME - T| <= EXPOSURE/2` of the MS's first row.

casacore's other forms (`hh:mm`, which it reads as minutes and seconds; a
bare number, read as seconds; a date alone; `*` wildcards; `[...]` edge
buffers) are refused.
"""

from __future__ import annotations

import dataclasses
import datetime
import re

_MJD0 = datetime.date(1858, 11, 17).toordinal()
_INT = r"\s*(\d+)\s*"
_SCAN_FORMS = (
    (re.compile(rf"^{_INT}$"), lambda a: (a, a)),
    (re.compile(rf"^{_INT}~{_INT}$"), None),  # range: checked below
    (re.compile(rf"^\s*<={_INT}$"), lambda a: (None, a)),
    (re.compile(rf"^\s*>={_INT}$"), lambda a: (a, None)),
    (re.compile(rf"^\s*<{_INT}$"), lambda a: (None, a - 1)),
    (re.compile(rf"^\s*>{_INT}$"), lambda a: (a + 1, None)),
)
_SCAN_BOUNDS = (
    (re.compile(rf"^\s*>={_INT}&\s*<={_INT}$"), 0),
    (re.compile(rf"^\s*>{_INT}&\s*<{_INT}$"), 1),
)
SCAN_FORMS = "N, N~M, <N, <=N, >N, >=N, >=N&<=M or >N&<M, joined by commas"
TIME_FORMS = (
    "T, T0~T1, T0+hh:mm:ss, >T or <T, joined by commas, with T "
    "YYYY/MM/DD/hh:mm:ss[.f] or hh:mm:ss[.f] (the date of the first row)"
)
_HMS = r"(\d+):(\d+):(\d+(?:\.\d*)?|\.\d+)"
_TIME = re.compile(rf"^(?:(\d+)/(\d+)/(\d+)/)?{_HMS}$")
_DURATION = re.compile(rf"^{_HMS}$")


def scan_text(value):
    """A term's `scan` as one CASA string: an integer, a list of integers or
    a string. None (or an empty string) is no selection."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise TypeError(f"scan: {SCAN_FORMS}, not {value!r}")
    if isinstance(value, int):
        value = [value]
    if isinstance(value, list):
        if not value or not all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in value
        ):
            raise ValueError(f"scan: a list of scan numbers, not {value!r}")
        return ",".join(str(v) for v in value)
    if not isinstance(value, str):
        raise TypeError(f"scan: {SCAN_FORMS}, not {value!r}")
    parse_scan(value)
    return value


def parse_scan(text):
    """The clauses of a CASA scan selection: a tuple of inclusive
    `(low, high)` bounds, None for an open end. ValueError names the forms
    taken."""
    out = []
    for clause in str(text).split(","):
        got = None
        for pattern, bounds in _SCAN_FORMS:
            m = pattern.match(clause)
            if m is None:
                continue
            values = [int(g) for g in m.groups()]
            if bounds is None:
                low, high = values
                if high <= low:
                    raise ValueError(
                        f"scan {text!r}: in {clause.strip()!r} the upper bound must "
                        "be above the lower (casacore's rule)"
                    )
                got = (low, high)
            else:
                got = bounds(*values)
            break
        if got is None:
            for pattern, strict in _SCAN_BOUNDS:
                m = pattern.match(clause)
                if m is None:
                    continue
                low, high = (int(g) for g in m.groups())
                if high <= low:
                    raise ValueError(
                        f"scan {text!r}: in {clause.strip()!r} the upper bound must "
                        "be above the lower (casacore's rule)"
                    )
                got = (low + strict, high - strict)
                break
        if got is None:
            raise ValueError(
                f"scan {text!r}: {clause.strip()!r} is not one of {SCAN_FORMS}"
            )
        out.append(got)
    return tuple(out)


def scan_mask(text, numbers):
    """The rows whose SCAN_NUMBER `numbers` the selection `text` keeps."""
    import numpy as np

    numbers = np.asarray(numbers)
    keep = np.zeros(numbers.shape, bool)
    for low, high in parse_scan(text):
        hit = np.ones(numbers.shape, bool)
        if low is not None:
            hit &= numbers >= low
        if high is not None:
            hit &= numbers <= high
        keep |= hit
    return keep


@dataclasses.dataclass(frozen=True)
class _Time:
    """A time as written: date fields None when not given."""

    year: int | None
    month: int | None
    day: int | None
    seconds: float  # of the day, cut to milliseconds


def _seconds(h, m, s):
    f = float(s)
    whole = int(f)
    milli = int((f - whole) * 1000)  # casacore's splitSec
    return int(h) * 3600 + int(m) * 60 + whole + milli / 1000.0


def _time(text, whole):
    m = _TIME.match(text.strip())
    if m is None:
        hint = ""
        if re.fullmatch(r"(?:\d+/\d+/\d+/)?\d+:\d+(?:\.\d*)?", text.strip()):
            hint = "; casacore reads a:b as minutes and seconds, write hh:mm:ss"
        raise ValueError(
            f"timerange {whole!r}: {text.strip()!r} is not a time ({TIME_FORMS}){hint}"
        )
    y, mo, d, h, mi, s = m.groups()
    if y is not None:
        y, mo, d = int(y), int(mo), int(d)
        if y < 1858 or not 1 <= mo <= 12 or not 1 <= d <= 31:
            raise ValueError(f"timerange {whole!r}: date {y}/{mo}/{d} out of range")
        try:
            datetime.date(y, mo, d)
        except ValueError as err:
            raise ValueError(f"timerange {whole!r}: {err}") from None
    return _Time(y, mo, d, _seconds(h, mi, s))


def parse_timerange(text):
    """The clauses of a CASA timerange, unresolved (dates may wait for the
    MS): tuples `("at", T)`, `("range", T0, T1)`, `("plus", T0, seconds)`,
    `("ge", T)`, `("le", T)`. ValueError names the forms taken."""
    out = []
    for clause in str(text).split(","):
        c = clause.strip()
        if not c:
            raise ValueError(f"timerange {text!r}: an empty clause ({TIME_FORMS})")
        if c.startswith(">"):
            out.append(("ge", _time(c[1:], text)))
        elif c.startswith("<"):
            out.append(("le", _time(c[1:], text)))
        elif "~" in c:
            a, _, b = c.partition("~")
            out.append(("range", _time(a, text), _time(b, text)))
        elif "+" in c:
            a, _, b = c.partition("+")
            m = _DURATION.match(b.strip())
            if m is None:
                raise ValueError(
                    f"timerange {text!r}: {b.strip()!r} is not a duration hh:mm:ss[.f]"
                )
            out.append(("plus", _time(a, text), _seconds(*m.groups())))
        else:
            out.append(("at", _time(c, text)))
    return tuple(out)


def _date_seconds(y, mo, d):
    return (datetime.date(y, mo, d).toordinal() - _MJD0) * 86400.0


def _first_date(first_time):
    day = int(first_time // 86400.0)
    date = datetime.date.fromordinal(_MJD0 + day)
    return date.year, date.month, date.day


def _at(t, date):
    y, mo, d = (t.year, t.month, t.day) if t.year is not None else date
    return _date_seconds(y, mo, d) + t.seconds


def time_mask(text, times, first_time, exposure):
    """The rows whose TIME `times` the timerange `text` keeps; `first_time`
    and `exposure` are TIME and EXPOSURE of the MS's first row (casacore's
    defaults). ValueError for a range whose upper bound is below its lower."""
    import numpy as np

    times = np.asarray(times, float)
    first = _first_date(float(first_time))
    keep = np.zeros(times.shape, bool)
    for clause in parse_timerange(text):
        kind = clause[0]
        if kind == "at":
            t = _at(clause[1], first)
            keep |= np.abs(times - t) <= float(exposure) / 2.0
            continue
        if kind == "ge":
            keep |= times >= _at(clause[1], first)
            continue
        if kind == "le":
            keep |= times <= _at(clause[1], first)
            continue
        t0 = _at(clause[1], first)
        if kind == "range":
            b = clause[2]
            own = clause[1].year is not None
            date = (clause[1].year, clause[1].month, clause[1].day) if own else first
            t1 = _at(b, date)
        else:
            t1 = t0 + clause[2]
        if t0 > t1:
            raise ValueError(f"timerange {text!r}: lower bound > upper bound")
        keep |= (times >= t0) & (times <= t1)
    return keep


@dataclasses.dataclass(frozen=True)
class RowSelection:
    """One term's rows: SCAN_NUMBER in `within` (calibrate's own scan list,
    or None), and the term's `scan` and `timerange` (CASA strings, or None).
    Passed as `scan` to the solvers; `rang.cal_gain._scan_keep` calls
    `keep`."""

    within: tuple | None = None
    scan: str | None = None
    timerange: str | None = None

    def keep(self, ms, keep):
        """`keep` AND the rows this selection takes from `ms`."""
        import numpy as np

        from . import core_ms

        with core_ms.open_table(ms) as t:
            numbers = np.asarray(t.getcol("SCAN_NUMBER"))
            if self.timerange is not None:
                times = np.asarray(t.getcol("TIME"), float)
                exposure = float(np.asarray(t.getcol("EXPOSURE", 0, 1))[0])
        keep = np.asarray(keep, bool).copy()
        if self.within is not None:
            keep &= np.isin(numbers, list(self.within))
        if self.scan is not None:
            keep &= scan_mask(self.scan, numbers)
        if self.timerange is not None:
            keep &= time_mask(self.timerange, times, times[0], exposure)
        return keep

    def setting(self):
        """The selection as a JSON value (a table's solve settings)."""
        out = {}
        if self.within is not None:
            out["within"] = [int(s) for s in self.within]
        if self.scan is not None:
            out["scan"] = self.scan
        if self.timerange is not None:
            out["timerange"] = self.timerange
        return out


def scan_setting(scan):
    """A solver's `scan` argument as recorded in its settings: the scan
    numbers, or a RowSelection's `setting()`."""
    if isinstance(scan, RowSelection):
        return scan.setting()
    import numpy as np

    return [int(s) for s in np.atleast_1d(scan)]


def for_term(scan, term):
    """The `scan` argument of `term`'s solves: `scan` (calibrate's own list,
    or None) itself when the term has no `scan` or `timerange`, so a term
    without them solves exactly as before; else a RowSelection."""
    own, tr = term.get("scan"), term.get("timerange")
    if own is None and tr is None:
        return scan
    within = None if scan is None else tuple(int(s) for s in scan)
    return RowSelection(within, own, tr)


__all__ = [
    "SCAN_FORMS",
    "TIME_FORMS",
    "RowSelection",
    "for_term",
    "parse_scan",
    "parse_timerange",
    "scan_mask",
    "scan_setting",
    "scan_text",
    "time_mask",
]
