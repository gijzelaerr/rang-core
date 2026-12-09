# SPDX-License-Identifier: MIT
"""Issues #76 and #77: the configuration check refuses a setjy standard (and
manual model values) the run would refuse, and `calibrate.model.extrapolate`
evaluates a setjy standard outside its valid range, warned and recorded,
without changing the stage hash of a configuration that leaves it out."""

import numpy as np
import pytest
from rang import calmodels, core_config, core_ms_write, fluxstd
from rang import core_pipeline as pipe

UHF = np.linspace(544e6, 1088e6, 16)  # MeerKAT UHF, below CARACal 2016's 843 MHz


def resolve(model, **calibrate):
    raw = {"version": 1, "calibrate": {"model": model, **calibrate}}
    config, errors = core_config.resolve(raw)
    assert errors == [], errors
    return config


def refusals(model):
    config = resolve(model)
    return {(r.path, r.text) for r in core_config.refusals(config, ["calibrate"])}


def paths(model):
    return {p for p, _ in refusals(model)}


@pytest.mark.parametrize(
    "standard", [None, "SR2016", "Stevens-Reynolds 2016", "PB2010", "caracal", "Baars"]
)
def test_known_setjy_standards_pass(standard):
    assert paths({"source": "setjy", "standard": standard}) == set()


def test_setjy_standard_manual_is_refused_pointing_to_source_manual():
    (text,) = [t for p, t in refusals({"source": "setjy", "standard": "manual"})]
    assert "unknown setjy standard 'manual'" in text
    assert "source: manual" in text
    for name in fluxstd.STANDARD_ALIASES:
        assert name in text
    with pytest.raises(core_config.ConfigError, match="source: manual"):
        core_config.validate(
            {"version": 1, "calibrate": {"model": {"source": "setjy", "standard": "Manual"}}},
            ["calibrate"],
        )  # fmt: skip


def test_unknown_setjy_standard_lists_the_known_ones_without_the_hint():
    (text,) = [t for p, t in refusals({"source": "setjy", "standard": "PB2013"})]
    assert "known: " in text and "source: manual" not in text
    # Not refused when calibrate does not run.
    config = resolve({"source": "setjy", "standard": "PB2013"})
    assert all(
        r.path != "calibrate.model.standard"
        for r in core_config.refusals(config, ["flag"])
    )


def test_manual_values_the_run_refuses_are_refused_by_the_check():
    good = {"source": "manual", "flux_jy": [15.0], "reffreq_hz": 1.4e9}
    assert paths(good) == set()
    assert paths({**good, "flux_jy": [0.0]}) == {"calibrate.model.flux_jy"}
    assert paths({**good, "flux_jy": [-1.0, 0.1]}) == {"calibrate.model.flux_jy"}
    assert paths({**good, "reffreq_hz": 0}) == {"calibrate.model.reffreq_hz"}
    assert paths({**good, "spix": [float("nan")]}) == {"calibrate.model.spix"}
    with pytest.raises(ValueError):  # what the run would have said
        calmodels.Manual([0.0], 1.4e9)


def test_extrapolate_only_with_setjy():
    assert paths({"source": "setjy", "extrapolate": True}) == set()
    manual = {"source": "manual", "flux_jy": [1.0], "reffreq_hz": 1e9}
    assert paths({**manual, "extrapolate": True}) == {"calibrate.model.extrapolate"}
    assert paths({"source": "unity", "extrapolate": True}) == {
        "calibrate.model.extrapolate"
    }
    raw = {"version": 1, "calibrate": {"model": {"extrapolate": "yes"}}}
    _, errors = core_config.resolve(raw)
    assert [p for p, _ in errors] == ["calibrate.model.extrapolate"]


@pytest.mark.parametrize("stage", ["calibrate", "apply"])
def test_extrapolate_false_leaves_the_stage_hash(stage):
    base = resolve({"source": "setjy", "standard": "caracal"})
    explicit = resolve({"source": "setjy", "standard": "caracal", "extrapolate": False})
    on = resolve({"source": "setjy", "standard": "caracal", "extrapolate": True})
    before = core_config.stage_hash(base, stage)
    # The hash a configuration had before the key existed.
    old = {
        **base,
        "calibrate": {
            **base["calibrate"],
            "model": {
                k: v
                for k, v in base["calibrate"]["model"].items()
                if k != "extrapolate"
            },
        },
    }
    assert core_config.stage_hash(old, stage) == before
    assert core_config.stage_hash(explicit, stage) == before
    assert core_config.stage_hash(on, stage) != before


def test_model_spec_passes_extrapolate():
    on = resolve({"source": "setjy", "standard": "caracal", "extrapolate": True})
    spec = pipe.model_spec(on["calibrate"]["model"], None)
    assert spec.extrapolate and spec.standard == "caracal"
    off = resolve({"source": "setjy"})
    spec = pipe.model_spec(off["calibrate"]["model"], None)
    assert spec == calmodels.Standard(standard="Stevens-Reynolds 2016")


def _info(freq):
    return {"fields": ["J0408-6545", "TGT"], "chan_freq": np.asarray(freq)}


def _config(**model):
    raw = {
        "version": 1,
        "fields": {"fcal": ["J0408-6545"], "target": ["TGT"]},
        "calibrate": {"model": {"source": "setjy", **model}},
    }
    config, errors = core_config.resolve(raw)
    assert errors == [], errors
    return config


def test_preflight_refuses_out_of_range_unless_extrapolate():
    config = _config(standard="caracal")
    (text,) = pipe._setjy_problems(config, _info(UHF))
    assert "0408-65" in text and "calibrate.model.extrapolate: true" in text
    assert pipe._setjy_problems(_config(standard="caracal", extrapolate=True), _info(UHF)) == []  # fmt: skip
    lband = 1.284e9 + 208984.375 * (np.arange(16) - 8)
    assert pipe._setjy_problems(config, _info(lband)) == []


def test_preflight_refuses_a_field_not_in_the_standard_and_unverified_models():
    config = _config(standard="SR2016")  # SR2016 holds 1934-638 only
    (text,) = pipe._setjy_problems(config, _info(UHF))
    assert "is not in Stevens-Reynolds 2016" in text
    unverified = [m for m in fluxstd.MODELS.values() if not m.verified]
    if unverified:  # PB2017 sources transcribed from the paper
        m = unverified[0]
        info = {
            "fields": [m.source, "TGT"],
            "chan_freq": np.array([sum(m.valid_hz) / 2]),
        }
        raw = {
            "version": 1,
            "fields": {"fcal": [m.source], "target": ["TGT"]},
            "calibrate": {"model": {"source": "setjy", "standard": m.standard}},
        }
        config, _ = core_config.resolve(raw)
        (text,) = pipe._setjy_problems(config, info)
        assert "not verified against CASA" in text


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
def test_set_model_extrapolates_and_records_the_span(tmp_path):
    from test_calmodels import make_ms

    ms = make_ms(tmp_path / "m.ms")
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        t.putcell("CHAN_FREQ", 0, UHF)
    plain = {"standard": "caracal", "source": "0408-65"}
    with pytest.raises(ValueError, match="outside"):
        calmodels.set_model(ms, "TGT", plain)
    receipt = calmodels.set_model(ms, "TGT", {**plain, "extrapolate": True})
    (span,) = receipt["extrapolated"].values()
    assert list(receipt["extrapolated"]) == ["TGT/spw0"]
    assert span["valid_hz"] == list(fluxstd.CARACAL_0408_RANGE)
    assert span["below_hz"] == [UHF[0], 843e6] and span["above_hz"] is None
    assert span["channels_outside"] == int((UHF < 843e6).sum())
    assert receipt["spec"]["extrapolate"] is True
    # Inside the range nothing is recorded, as before the key.
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        t.putcell("CHAN_FREQ", 0, np.linspace(0.9e9, 1.6e9, 16))
    receipt = calmodels.set_model(ms, "TGT", {**plain, "extrapolate": True})
    assert "extrapolated" not in receipt


@pytest.mark.parametrize(
    "model, key, owner",
    [
        ({"source": "manual", "standard": "SR2016"}, "standard", "setjy"),
        ({"source": "lsm", "lsm": "a.lsm", "standard": "caracal"}, "standard", "setjy"),
        ({"source": "setjy", "flux_jy": [1.0]}, "flux_jy", "manual"),
        ({"source": "setjy", "reffreq_hz": 1e9}, "reffreq_hz", "manual"),
        ({"source": "lsm", "lsm": "a.lsm", "spix": [-0.7]}, "spix", "manual"),
        ({"source": "setjy", "lsm": "a.lsm"}, "lsm", "lsm"),
        ({"source": "unity", "column": "MY_MODEL"}, "column", "column"),
        ({"source": "column", "polindex": [0.1]}, "polindex", "manual"),
    ],
)
def test_keys_the_source_ignores_are_refused(model, key, owner):
    manual = {"flux_jy": [1.0], "reffreq_hz": 1e9}
    if model["source"] == "manual":
        model = {**manual, **model}
    (text,) = [t for p, t in refusals(model) if p == f"calibrate.model.{key}"]
    assert f"only with source: {owner}" in text
    assert f"source: {model['source']} would ignore it" in text
    if model["source"] == "manual":  # the pointer to the right keys
        assert "flux_jy, spix, reffreq_hz" in text


def test_keys_at_their_default_are_not_refused():
    # column has a default (MODEL_DATA), not null: only another value counts.
    assert paths({"source": "setjy", "column": "MODEL_DATA"}) == set()
    assert paths({"source": "lsm", "lsm": "a.lsm", "extrapolate": False}) == set()
    assert paths({"source": "column", "column": "MY_MODEL"}) == set()


def test_ignored_key_refusals_leave_the_stage_hash():
    # The check refuses; it adds no key, so valid configurations hash as before.
    base = resolve({"source": "setjy", "standard": "caracal"})
    assert core_config.stage_hash(base, "calibrate") == core_config.stage_hash(
        resolve({"source": "setjy", "standard": "caracal", "column": "MODEL_DATA"}),
        "calibrate",
    )


def _lsm_config(tmp_path, lsm):
    path = tmp_path / "c.yaml"
    path.write_text(
        "version: 1\n"
        "run: {stages: [calibrate]}\n"
        f"calibrate: {{model: {{source: lsm, lsm: {lsm}}}}}\n"
    )
    return path


def test_config_check_refuses_a_missing_lsm_file_without_an_ms(tmp_path):
    path = _lsm_config(tmp_path, "pks1934-638.lsm")
    with pytest.raises(pipe.Refused, match="calibrate.model.lsm: no file") as err:
        pipe.check_config(path)
    assert str(tmp_path / "pks1934-638.lsm") in str(err.value)
    assert "relative to the configuration file" in str(err.value)
    (tmp_path / "pks1934-638.lsm").write_text("")
    config, stages, _ = pipe.check_config(path)
    assert stages == ["calibrate"]
    # Not checked when calibrate does not run.
    (tmp_path / "pks1934-638.lsm").unlink()
    assert pipe._missing_model_files(config, path, ["image"]) == []
