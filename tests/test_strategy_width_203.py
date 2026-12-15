# SPDX-License-Identifier: MIT
"""Issue #203: warn when a strategy written for native channels runs on
channels more than twice as wide (research/cal-avg-flag.md section 2)."""

import shutil

import numpy as np
from rang import core_config, core_pipeline, strategies

NATIVE = 856e6 / 4096


def _config(strategy, terms=None):
    raw = {"version": 1, "flag": {"strategy": strategy}}
    if terms is not None:
        raw["calibrate"] = {"primary": {"terms": terms}}
    config, errors = core_config.resolve(raw)
    assert not errors, errors
    return config


def _info(width, nchan=64):
    return {"ms": "x.ms", "chan_width": np.full(nchan, width)}


def _warn(config, width, stages=("flag",), config_path="config.yaml"):
    return core_pipeline.strategy_width_warnings(
        config, config_path, _info(width), list(stages)
    )


def test_the_known_strategies_are_meerkat_4k_l():
    assert NATIVE == 208984.375
    for name in strategies.NAMES:
        assert strategies.written_for(name) == (NATIVE, name)
    shipped = strategies.SHIPPED["tricolour:default"]
    assert strategies.written_for(str(shipped), shipped)[0] == NATIVE


def test_eight_times_averaged_warns_and_points_to_split():
    (text,) = _warn(_config("tricolour:default"), 8 * NATIVE)
    assert text.startswith(
        "flag.strategy: tricolour:default was written for 208.984 kHz"
    )
    assert "8x wider" in text
    assert "rang-core split --chanbin" in text
    assert "research/cal-avg-flag.md" in text


def test_native_and_up_to_twice_and_narrower_say_nothing():
    config = _config("caracal:calibrator_firstpass")
    for width in (NATIVE, 2 * NATIVE, NATIVE / 8, 544e6 / 4096, 856e6 / 32768):
        assert _warn(config, width) == []
    assert len(_warn(config, 2.01 * NATIVE)) == 1


def test_only_the_stages_that_run_a_strategy():
    config = _config("tricolour:default")
    assert _warn(config, 8 * NATIVE, stages=("image",)) == []


def test_a_copy_is_known_by_its_bytes_and_an_edited_one_is_not(tmp_path):
    copy = tmp_path / "mine.yaml"
    shutil.copyfile(strategies.SHIPPED["tricolour:default"], copy)
    config_path = tmp_path / "config.yaml"
    (text,) = _warn(_config("mine.yaml"), 8 * NATIVE, config_path=config_path)
    assert "mine.yaml (a copy of tricolour:default)" in text
    # a byte-order mark is read past, as the stage reads it (issue #387)
    copy.write_bytes(b"\xef\xbb\xbf" + copy.read_bytes())
    assert len(_warn(_config("mine.yaml"), 8 * NATIVE, config_path=config_path)) == 1
    # an edited file (the showcase's width-scaled copy) is not assumed to be native
    copy.write_text(copy.read_text(encoding="utf-8-sig") + "\n# scaled\n")
    assert _warn(_config("mine.yaml"), 8 * NATIVE, config_path=config_path) == []
    # and a missing file is the stage's refusal, not this check's
    assert _warn(_config("gone.yaml"), 8 * NATIVE, config_path=config_path) == []


def test_a_strategy_map_names_its_key():
    config = _config(
        {"calibrators": "caracal:calibrator_firstpass", "target": "gone.yaml"}
    )
    (text,) = _warn(config, 8 * NATIVE)
    assert text.startswith("flag.strategy.calibrators: caracal:calibrator_firstpass")


def test_an_a_term_in_calibrate():
    terms = [
        {"type": "G", "name": "G0"},
        {"type": "A", "name": "A0", "strategy": "caracal:calibrator_secondpass"},
    ]
    config = _config("tricolour:default", terms)
    texts = _warn(config, 8 * NATIVE, stages=("calibrate",))
    assert len(texts) == 1
    assert texts[0].startswith(
        "calibrate.primary A0.strategy: caracal:calibrator_secondpass"
    )
    both = _warn(config, 8 * NATIVE, stages=("flag", "calibrate"))
    assert len(both) == 2


def test_no_channel_widths_no_warning():
    config = _config("tricolour:default")
    assert (
        core_pipeline.strategy_width_warnings(
            config, "c.yaml", {"ms": "x.ms", "chan_width": np.array([])}, ["flag"]
        )
        == []
    )


def _w2():
    from test_w2_commands import NCHAN, make_ms, pytestmark, write_config

    return NCHAN, make_ms, pytestmark, write_config


def test_config_check_and_the_run_warn(tmp_path, capsys):
    import pytest
    from rang import core_ms_write

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    nchan, make_ms, _, write_config = _w2()
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(tmp_path)
    shutil.copyfile(strategies.SHIPPED["tricolour:default"], tmp_path / "strategy.yaml")
    _, _, warnings = core_pipeline.check_config(config, ms, ["flag"])
    assert not [w for w in warnings if "was written for" in w]
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        t.putcell("CHAN_WIDTH", 0, np.full(nchan, 8 * NATIVE))
    _, _, warnings = core_pipeline.check_config(config, ms, ["flag"])
    (text,) = [w for w in warnings if "was written for" in w]
    assert text.startswith("flag.strategy: strategy.yaml (a copy of tricolour:default)")


def test_flag_then_split_gives_the_native_flags_expanded(tmp_path):
    """Issue #399's order (flag at native resolution, then average): the
    averaged FLAG is the native FLAG expanded by split's rule, an averaged
    cell flagged exactly when every native cell in it is."""
    import pytest
    from rang import core_ms, core_ms_write, split
    from test_w2_commands import cli

    if not core_ms_write.has_creator():
        pytest.skip("extension built without the table writer")
    nchan, make_ms, _, write_config = _w2()
    ms = make_ms(tmp_path / "x.ms")
    config = write_config(tmp_path, "run: {stages: [flag]}\n")
    cli("run", config, ms)
    with core_ms.open_table(str(ms)) as t:
        native = t.getcol("FLAG")
    assert 0 < native.mean() < 1
    split.split(ms, tmp_path / "avg.ms", chanbin=4)
    with core_ms.open_table(str(tmp_path / "avg.ms")) as t:
        averaged = t.getcol("FLAG")
    expanded = native.reshape(native.shape[0], nchan // 4, 4, -1).all(axis=2)
    assert np.array_equal(averaged, expanded)
