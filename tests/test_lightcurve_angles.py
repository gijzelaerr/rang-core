"""Sexagesimal positions of `snel lightcurve --position` against astropy's
`Angle` (issue #471: '12h30s' was read as 12h30m00s, a 60x position error)."""

import math
import warnings

import astropy.units as u
import pytest
from astropy.coordinates import Angle
from snel import lightcurve as lc

# Every form is read as astropy reads it, or refused where astropy refuses it.
CASES = (
    # the issue's forms: a skipped field (astropy refuses them)
    "12h30s",
    "0d15s",
    "-0d15s",
    "12d15s",
    "1h30s",
    # suffixed
    "12h",
    "12h30m",
    "12h30m15s",
    "12h30m15.5s",
    "1h2m3.5s",
    "12h30m15",
    "12h30",
    "12h30.5",
    "12h30.5m",
    "12h 30m 15s",
    "12 h",
    ".5h",
    "12.h",
    "1.5h",
    "12d30m15s",
    "12d30m15",
    "12d30",
    "12.5d",
    "-12d30m",
    "+12d30m",
    "-0d15m",
    "-0d0m15s",
    "30m",
    "15s",
    "-30m",
    # refused by both
    "30m15s",
    "12.5h30m",
    "12h75m",
    "12h30m75s",
    "12h30m15s20",
    "--12d",
    "1e1d",
    "12hd",
    "12m30h",
    # colons
    "12:30",
    "12:30:15",
    "12:30:15.25",
    "-00:00:15",
    "+00:30:00",
    "12:30.5",
    "12.5:30",
    "12:30.5:15",
    "12:30:15:5",
    "12:75:00",
    "12:30:60",
)


def _astropy(text, hours):
    """Degrees, or None where astropy refuses (an error or a warning)."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            return Angle(text, unit=u.hourangle if hours else u.deg).deg
        except Exception:  # noqa: BLE001 (astropy's refusals have several types)
            return None


def _ours(text, hours):
    try:
        return lc._angle(text, hours)
    except ValueError:
        return None


@pytest.mark.parametrize("text", CASES)
@pytest.mark.parametrize("hours", (True, False))
def test_angle_reads_as_astropy(text, hours):
    if "h" in text and not hours:
        pytest.skip("a declination in hours: refused, see below")
    want, got = _astropy(text, hours), _ours(text, hours)
    if want is None:
        assert got is None, f"{text!r}: astropy refuses, snelkat read {got}"
    else:
        assert got is not None, f"{text!r}: astropy reads {want}, snelkat refuses"
        assert math.isclose(got, want, rel_tol=0, abs_tol=1e-12), (text, got, want)


def test_skipped_field_is_refused_not_shifted():
    # The issue: the seconds term landed in the minutes slot.
    for text in ("12h30s", "0d15s"):
        with pytest.raises(ValueError):
            lc._angle(text, True)
    assert math.isclose(lc._angle("12h00m30s", True), 180.0 + 30 / 3600 * 15)
    assert math.isclose(lc._angle("0d00m15s", False), 15 / 3600)


def test_positions_with_units():
    name, ra, dec = lc.parse_position("S=12h00m30s,-0d00m15s")
    assert name == "S"
    assert math.isclose(ra, Angle("12h00m30s").deg, abs_tol=1e-12)
    assert math.isclose(dec, -15 / 3600, abs_tol=1e-15)
    for text in ("12h30s,-30d", "12h,-30d15s", "12h,-1h", "12h,12:30m"):
        with pytest.raises(lc.LightcurveError):
            lc.parse_position(text)
