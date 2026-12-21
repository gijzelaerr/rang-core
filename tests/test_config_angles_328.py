"""Issue #328: `image.scale` and `image.taper_gaussian` are read as gemclean
reads them, and `config check --ms` warns about an undersampled beam or a
field of view far wider than the primary beam."""

import math

import pytest
from snel import core_config, core_ms_write
from snel import core_pipeline as pipe
from test_w2_commands import make_ms, pytestmark  # noqa: F401

ASEC = math.radians(1 / 3600)


@pytest.mark.parametrize(
    ("text", "plain", "want"),
    [
        ("8asec", "deg", 8 * ASEC),
        ("1.5amin", "deg", 90 * ASEC),
        ("500mas", "deg", 0.5 * ASEC),
        ("0.01", "deg", 36 * ASEC),
        ("2arcsec", "deg", 2 * ASEC),
        ("10", "asec", 10 * ASEC),
        ("1deg", "asec", 3600 * ASEC),
    ],
)
def test_angles_read_as_gemclean_reads_them(text, plain, want):
    # the values of core/src/gemclean/cli.rs's parse_angle test
    assert core_config.parse_angle(text, plain) == pytest.approx(want, rel=1e-12)


def _errors(**image):
    return dict(core_config.resolve({"version": 1, "image": image})[1])


def test_bad_angles_are_refused_and_a_bare_scale_asks_for_a_unit():
    assert "unit" in _errors(scale="3furlongs")["image.scale"]
    assert "unit" in _errors(taper_gaussian="3furlongs")["image.taper_gaussian"]
    for bare in (1.5, "1.5"):
        assert "such as 1.5asec" in _errors(scale=bare)["image.scale"]
        assert "degrees" in _errors(scale=bare)["image.scale"]
    for good in ("2asec", "0.5amin", "1.5 asec"):
        assert _errors(scale=good) == {}
    # a taper's plain number is arcseconds, as gemclean reads it
    assert _errors(taper_gaussian=10) == {}
    assert _errors(taper_gaussian="10") == {}
    config, _ = core_config.resolve(
        {"version": 1, "image": {"scale": "2asec", "taper_gaussian": "10asec"}}
    )
    assert config["image"]["scale"] == "2asec"
    assert config["image"]["taper_gaussian"] == "10asec"


def test_config_check_warns_about_the_beam_and_the_field_of_view(tmp_path):
    ms = make_ms(tmp_path / "x.ms")
    info = pipe.inspect_ms(ms)

    def warnings(size, scale, stages=("image",)):
        config, _ = core_config.resolve(
            {"version": 1, "image": {"size": size, "scale": scale}}
        )
        return pipe.image_warnings(config, info, list(stages))

    # the fixture's 0.51 km longest baseline at 1285 MHz: a 94 asec beam
    assert warnings([64, 64], "20asec") == []
    (text,) = warnings([64, 64], "60asec")
    assert "undersamples the beam" in text and "94.1 asec" in text
    assert warnings([64, 64], "60asec", stages=("flag",)) == []
    # no dish diameter in the fixture: no field-of-view warning, until set
    assert warnings([8192, 8192], "20asec") == []
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.putcol("DISH_DIAMETER", [13.5] * 4)
    (text,) = warnings([8192, 8192], "20asec")
    assert "twice the primary beam FWHM" in text
