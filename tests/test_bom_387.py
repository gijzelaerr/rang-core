# SPDX-License-Identifier: MIT
"""Issue #387 (audit row 22): user-supplied text files saved with a UTF-8
byte-order mark (Windows Notepad writes one) read as the same file without
it: configurations, flag strategies, sky models in every text format, and a
flag-version list."""

from pathlib import Path

import pytest
from snel import core_config, core_flag, msv4
from snel.formats import flagversions, sky

ROOT = Path(__file__).resolve().parents[1]
STRATEGY = ROOT / "tests/data/w2/mk_rfi_flagging_calibrator_fields_firstpass.yaml"
SKY = (
    "#format: name ra_h ra_m ra_s dec_d dec_m dec_s i emaj_s emin_s pa_d freq0 spi\n"
    "A0 19 39 25.03 -63 42 45.7 15.0 0.0 0.0 0.0 1300000000.0 -0.1\n"
    "A1 19 39 20.00 -63 40 00.0 2.0 10.0 5.0 30.0 1300000000.0 -0.7\n"
)


def _bom(path, text):
    path.write_text(text, encoding="utf-8-sig")
    assert path.read_bytes()[:3] == b"\xef\xbb\xbf"
    return path


def _key(sources):
    return [(s.name, s.ra, s.dec, s.i, s.spi, s.emaj, s.emin, s.pa) for s in sources]


def test_a_configuration_with_a_bom_loads(tmp_path):
    text = "run:\n  stages: [flag]\n"
    plain = tmp_path / "plain.yaml"
    plain.write_text(text, encoding="utf-8")
    assert core_config.load(_bom(tmp_path / "bom.yaml", text)) == core_config.load(
        plain
    )


def test_a_strategy_with_a_bom_parses_as_without(tmp_path):
    text = STRATEGY.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="outside a strategy"):
        core_flag.parse_strategy("﻿" + text)  # what a utf-8 read gave
    path = _bom(tmp_path / "s.yaml", text)
    config = {"flag": {"strategy": str(path)}}
    got, read = msv4._strategy(config, None)
    assert got == path
    assert core_flag.parse_strategy(read) == core_flag.parse_strategy(text)


@pytest.mark.parametrize(
    ("name", "dump"),
    [
        ("m.lsm.html", lambda s: sky.dumps_html(s, freq0=1.3e9)),
        ("m.lsm.txt", sky.dumps_ascii),
        ("m.txt", sky.dumps_ascii),
        ("m.wsclean", sky.dumps_wsclean),
        ("w.txt", sky.dumps_wsclean),
    ],
)
def test_sky_models_with_a_bom_load_as_without(tmp_path, name, dump):
    sources = sky.loads(SKY)
    text = dump(sources)
    plain = tmp_path / "plain" / name
    plain.parent.mkdir()
    plain.write_text(text, encoding="utf-8")
    bom = _bom(tmp_path / name, text)
    assert sky.kind_of(bom) == sky.kind_of(plain)
    assert _key(sky.load_any(bom)) == _key(sky.load_any(plain))


def test_a_bbs_sky_model_with_a_bom_loads(tmp_path):
    text = (
        "FORMAT = Name, Type, Ra, Dec, I, ReferenceFrequency='1.3e9', SpectralIndex='[]'\n"
        "A0, POINT, 19:39:25.03, -63.42.45.7, 15.0, 1.3e9, [-0.1]\n"
    )
    plain = tmp_path / "plain.skymodel"
    plain.write_text(text, encoding="utf-8")
    bom = _bom(tmp_path / "bom.skymodel", text)
    assert _key(sky.load_any(bom)) == _key(sky.load_any(plain))


def test_a_flag_version_list_with_a_bom_is_read(tmp_path):
    ms = tmp_path / "x.ms"
    flagversions.root(ms).mkdir()
    _bom(flagversions.root(ms) / flagversions.LIST, "main : x\n")
    assert flagversions.versions(ms) == [("main", "x")]
    assert flagversions.exists(ms, "main")
