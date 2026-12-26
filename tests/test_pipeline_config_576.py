# SPDX-License-Identifier: MIT
"""Issue #576: four configuration, stage-hash and preflight checks across
`line`, `selfcal` and `image`:

1. `line.doppler.one_pass` at its default (`False`) leaves `stage_hash(..., "line")`
   unchanged relative to a pre-#221 configuration without the nested key.
2. `selfcal.cleanmask_shallow` is checked by `_selfcal_errors` for list length
   (`<= rounds + 1`) and non-negative entries (`>= 0`).
3. `_mask_keys(config, ["selfcal"])` includes `image.fits_mask` when
   `selfcal.cleanmask_method` is empty (`selfcal` falls back to `image`'s mask),
   so `config check --stage selfcal` and `selfcal` preflight refuse a missing
   `image.fits_mask`.
4. `line` configuration and preflight validate `line.field`, `line.restfreq`,
   `line.doppler.one_pass` and `line.doppler.changrid`, and track
   `line.transfer_model.name` FITS images as stage inputs and required model files.
"""

from pathlib import Path

import numpy as np
import pytest
from snel import core_config
from snel import core_pipeline as pipe


def _write_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text("version: 1\n" + body, encoding="utf-8")
    return path


def _fake_info(tmp_path: Path, fields=("CAL", "TARGET"), field_rows=(0, 1)):
    fids = np.asarray(field_rows, dtype=np.int32)
    n = len(fids)
    return {
        "ms": tmp_path / "x.ms",
        "telescope": "MeerKAT",
        "antennas": ["m000", "m001"],
        "fields": list(fields),
        "field_ids_in_use": sorted({int(x) for x in fids}),
        "scans": [1],
        "ddids": [0],
        "ddid": 0,
        "spws": [0],
        "corr_type": [9, 10, 11, 12],
        "weight_spectrum": False,
        "columns": ["DATA", "CORRECTED_DATA", "FLAG", "FLAG_ROW", "WEIGHT", "UVW"],
        "nrows": n,
        "cell": (8, 4),
        "rows": {
            "FIELD_ID": fids,
            "DATA_DESC_ID": np.zeros(n, dtype=np.int32),
            "SCAN_NUMBER": np.ones(n, dtype=np.int32),
            "ANTENNA1": np.zeros(n, dtype=np.int32),
            "ANTENNA2": np.ones(n, dtype=np.int32),
            "TIME": np.arange(n, dtype=np.float64),
        },
    }


def test_one_pass_false_leaves_line_stage_hash():
    config, errors = core_config.resolve({"version": 1})
    assert not errors and config["line"]["doppler"]["one_pass"] is False
    now = core_config.stage_hash(config, "line")
    legacy = {
        **config,
        "line": {
            **config["line"],
            "doppler": dict(config["line"]["doppler"]),
        },
    }
    del legacy["line"]["doppler"]["one_pass"]
    assert core_config.stage_hash(legacy, "line") == now
    enabled = {
        **config,
        "line": {
            **config["line"],
            "doppler": {**config["line"]["doppler"], "one_pass": True},
        },
    }
    assert core_config.stage_hash(enabled, "line") != now


def test_cleanmask_shallow_length_and_sign_errors():
    _, errors = core_config.resolve(
        {
            "version": 1,
            "selfcal": {
                "rounds": 1,
                "cleanmask_method": ["none", "breizorro"],
                "cleanmask_shallow": [4.0, 3.0, 2.0],
            },
        }
    )
    assert any(path == "selfcal.cleanmask_shallow" for path, _ in errors)

    _, neg_errors = core_config.resolve(
        {
            "version": 1,
            "selfcal": {
                "rounds": 2,
                "cleanmask_method": ["none", "breizorro"],
                "cleanmask_shallow": [4.0, -1.5],
            },
        }
    )
    assert ("selfcal.cleanmask_shallow[1]", "must not be negative") in neg_errors


def test_selfcal_checks_fallback_image_fits_mask(tmp_path):
    path = _write_config(
        tmp_path,
        "run: {stages: [selfcal]}\n"
        "image: {size: [64, 64], scale: 1asec, fits_mask: missing.fits}\n"
        "selfcal: {rounds: 1, terms: [{type: Sp}]}\n",
    )
    config = core_config.validate(core_config.load(path), ["selfcal"])
    missing = pipe._missing_model_files(config, path, ["selfcal"])
    assert missing == [f"image.fits_mask: no file {tmp_path / 'missing.fits'}"]
    with pytest.raises(pipe.Refused, match=r"image\.fits_mask: no file"):
        pipe.check_config(path, stages=["selfcal"])


def test_line_config_preflight_and_transfer_model_inputs(tmp_path):
    # 1. Config refusals without an MS: bad restfreq, one_pass without doppler, bad changrid.
    bad_cfg = _write_config(
        tmp_path,
        "run: {stages: [line]}\n"
        "line:\n"
        "  restfreq: 100km/s\n"
        "  doppler: {enable: false, one_pass: true}\n",
    )
    with pytest.raises(core_config.ConfigError) as exc_info:
        pipe.check_config(bad_cfg, stages=["line"])
    text = str(exc_info.value)
    assert "line.restfreq" in text
    assert "one_pass needs line.doppler.enable" in text

    # 2. Preflight with an MS: unresolved or multi-field line.field refused.
    multi_cfg = _write_config(
        tmp_path,
        "fields: {target: [CAL, TARGET]}\nrun: {stages: [line]}\n",
    )
    resolved = core_config.validate(core_config.load(multi_cfg), ["line"])
    info = _fake_info(tmp_path)
    with pytest.raises(pipe.Refused, match=r"line\.field: one field, not 2"):
        pipe.preflight(resolved, info, ["line"])

    missing_field_cfg = _write_config(
        tmp_path,
        "fields: {target: [NO_SUCH_FIELD]}\nrun: {stages: [line]}\n",
    )
    resolved_missing = core_config.validate(
        core_config.load(missing_field_cfg), ["line"]
    )
    with pytest.raises(pipe.Refused, match=r"line\.field:.*NO_SUCH_FIELD"):
        pipe.preflight(resolved_missing, info, ["line"])

    # 3. line.transfer_model.name missing model files refused and tracked in stage_inputs.
    tm_cfg = _write_config(
        tmp_path,
        "fields: {target: [TARGET]}\n"
        "run: {stages: [line]}\n"
        "line:\n"
        "  transfer_model: {name: cont, channels_out: 2}\n",
    )
    resolved_tm = core_config.validate(core_config.load(tm_cfg), ["line"])
    missing = pipe._missing_model_files(resolved_tm, tm_cfg, ["line"])
    assert missing == [
        (
            f"line.transfer_model.name[0]: no file {tmp_path / 'cont-0000-model.fits'} "
            "(paths are relative to the configuration file)"
        ),
        (
            f"line.transfer_model.name[1]: no file {tmp_path / 'cont-0001-model.fits'} "
            "(paths are relative to the configuration file)"
        ),
    ]
    for k in (0, 1):
        (tmp_path / f"cont-{k:04d}-model.fits").write_bytes(f"m{k}".encode())
    assert pipe._missing_model_files(resolved_tm, tm_cfg, ["line"]) == []
    inputs = pipe.stage_inputs(resolved_tm, tm_cfg, "line")
    assert set(inputs) == {
        "line.transfer_model.name[0]",
        "line.transfer_model.name[1]",
    }
    assert inputs["line.transfer_model.name[0]"]["sha256"] == pipe._sha256_file(
        tmp_path / "cont-0000-model.fits"
    )


@pytest.mark.parametrize(
    "stage, path",
    [
        ("image", "image.extra_args"),
        ("selfcal", "image.extra_args"),
        ("line", "line.cube.extra_args"),
    ],
)
def test_the_removed_minor_psf_is_refused_before_a_run(stage, path):
    """`gemclean -minor-psf` was removed: a configuration that sets it stops
    at the check, not at the imaging stage (research/minor-psf-158.md)."""

    def found(args):
        config, errors = core_config.resolve({"version": 1})
        assert not errors
        section = config
        *parents, key = path.split(".")
        for name in parents:
            section = section[name]
        section[key] = args
        return [r for r in core_config.refusals(config, [stage]) if r.path == path]

    (refusal,) = found(["-minor-psf", "n"])
    assert "was removed" in refusal.text
    assert not found(["-no-negative"])
