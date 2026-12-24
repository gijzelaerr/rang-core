# SPDX-License-Identifier: MIT
"""Reproducers for research/results/silent-failures. Run with --runxfail."""

import json
from contextlib import nullcontext
from hashlib import sha256
from unittest.mock import Mock

import numpy as np
import pytest
from astropy.io import fits
from snel import (
    cal_pol,
    check,
    core_cli,
    core_compare,
    core_pipeline,
    line_imcontsub,
    report,
)
from snel.formats import flagversions, weightversions


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="empty selection passes")
def test_check_must_run_a_step(tmp_path, monkeypatch):
    monkeypatch.setattr(check, "host_lock", nullcontext)
    log = tmp_path / "steps.json"
    code = check.main(
        ["--rust", "--only", "pytest", "--json", str(log)],
        runner=lambda *_: pytest.fail("unexpected step"),
        root=tmp_path,
    )
    assert code != 0, log.read_text(encoding="utf-8")


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="forced image step never runs"
)
def test_run_cannot_drop_forced_stage(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text(
        "version: 1\nrun: {stages: []}\naverage: {chanbin: 2}\n", encoding="utf-8"
    )
    try:
        code = core_cli.main(
            [
                "--no-receipt",
                "run",
                str(config),
                str(tmp_path / "missing.ms"),
                "--force",
                "image",
            ]
        )
    except SystemExit as exc:
        code = exc.code
    assert code != 0


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="two missing suites pass")
def test_backends_requires_suites(tmp_path):
    paths = [tmp_path / name for name in ("reference", "candidate", "result.json")]
    verdict = core_compare.run("backends", paths)
    assert not verdict["passed"], verdict


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="no weight oracles pass")
def test_weights_requires_oracles(tmp_path):
    verdict = core_compare.run("weights", [str(tmp_path), "--oracle-only"])
    assert not verdict["passed"], verdict


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="failed weights exit 0")
def test_weights_failed_structure_exits_nonzero(tmp_path):
    oracle = tmp_path / "oracle"
    oracle.mkdir()
    (oracle / "bad.json").write_text(
        json.dumps({"name": "bad", "archive_label": None}), encoding="utf-8"
    )
    np.savez(
        oracle / "bad.npz",
        IMAGING_WEIGHT_SPECTRUM=np.ones((1, 1, 4)),  # cross hands must be zero
        FIELD_ID=[0],
        ANTENNA1=[0],
        ANTENNA2=[1],
        DATA_DESC_ID=[0],
    )
    verdict = core_compare.run("weights", [str(tmp_path), "--oracle-only"])
    assert verdict["exit"] != 0 and not verdict["passed"], verdict


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="absent injection checks pass"
)
def test_injections_requires_checks_for_each_case():
    trial = {"case": "burst-s1", "controls": {"selected_policy": {"trial": "clean"}}}
    archive = {
        "clean_reference": {},
        "cases": [trial],
        "post_selection_candidate_recovery": [],
        "configuration": {
            "seed": 1,
            "strengths_inverse_weight_units": [1],
            "patterns": ["burst"],
            "time_interval": 1,
            "freq_interval": 1,
            "iterations": 1,
            "clean_split_seed": 2,
        },
    }
    result = core_compare.injections_compare(dict(archive), archive)
    assert not result["passed"], result


@pytest.mark.parametrize("fault", ["short_flags", "no_stages"])
@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="missing flag evidence passes"
)
def test_flags_requires_matching_shapes_and_stages(tmp_path, fault):
    core, host, oracle = (tmp_path / p for p in ("core", "host", "oracle"))
    hashes = {}
    for label in core_compare.FLAG_CONTROLS:
        c, h, o = core / label, host / "native" / label, oracle / label
        for directory in (c, h, o):
            directory.mkdir(parents=True)
        flags = np.zeros((2, 1, 4), bool)
        np.savez(
            c / "flags.npz",
            FLAG=flags[:1] if fault == "short_flags" else flags,
            added=flags,
        )
        np.savez(h / "frozen-proposal.npz", added=flags)
        np.savez(c / "stages.npz", window=flags)
        np.savez(
            o / "stages.npz", **({} if fault == "no_stages" else {"window": flags})
        )
        for directory in (c, o):
            np.savez(directory / "intensity.npz", intensity=np.ones(2, np.float32))
        hashes[label] = {}
        for name in ("before-native.npz", "after-native.npz"):
            np.savez(h / name, FLAG=flags)
            hashes[label][name] = sha256((h / name).read_bytes()).hexdigest()
        (h / "diagnostic.ms").mkdir()
        hashes[label]["diagnostic.ms"] = core_compare.tree_sha256(h / "diagnostic.ms")
    receipt = {"host_hashes": hashes, "archive_added_count": dict.fromkeys(hashes, 0)}
    for directory in (core, oracle):
        (directory / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    result = core_compare.flags_run(core, host, oracle, tmp_path)
    assert not result["pass"], result["criteria"]


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="singular spline counted as fitted"
)
def test_continuum_reports_underdetermined_pixel(tmp_path):
    # Six samples for four coefficients, but no support for the last basis function.
    cube, mask = tmp_path / "flat.fits", tmp_path / "mask.fits"
    header = fits.Header(
        {"CTYPE3": "FREQ", "CRVAL3": 1e9, "CRPIX3": 1.0, "CDELT3": 1e6}
    )
    fits.writeto(cube, np.ones((12, 1, 1)), header)
    fits.writeto(mask, (np.arange(12) >= 6).astype(np.uint8)[:, None, None], header)
    result = line_imcontsub.subtract(
        cube, mask=mask, order=1, segments_kms=1200, jitter=False
    )
    line = fits.getdata(result["line"]).ravel()
    assert result["unfitted"] == 1, (result, line)


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="unreadable spectrum becomes WEIGHT"
)
def test_pipeline_rejects_weight_io_error():
    table = Mock()
    table.getcol.side_effect = OSError("truncated WEIGHT_SPECTRUM tile")
    try:
        used = core_pipeline._weight_spectrum_state(
            "x.ms", table, np.array([0]), (2, 4)
        )
    except (OSError, core_pipeline.Refused):
        return
    column = core_pipeline.weight_column({"weight_spectrum": used}, "as_is")
    assert column != "WEIGHT", column


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="incomplete weight backup succeeds"
)
def test_weight_backup_rejects_weight_io_error(tmp_path):
    def read(column, start, count):
        if column == "WEIGHT_SPECTRUM":
            raise OSError("truncated WEIGHT_SPECTRUM tile")
        return {
            "DATA": np.ones((1, 2, 4), np.complex64),
            "WEIGHT": np.ones((1, 4), np.float32),
            "DATA_DESC_ID": np.array([0]),
        }[column]

    ms = tmp_path / "x.ms"
    try:
        weightversions.save(ms, "before", read, ["WEIGHT", "WEIGHT_SPECTRUM"], 1)
    except (OSError, ValueError):
        return
    saved = weightversions.columns(ms, "before")
    assert "WEIGHT_SPECTRUM" in saved, saved


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="FEED read error skips basis check"
)
def test_receptor_angles_require_readable_feed_types(tmp_path, monkeypatch):
    def read(name, *rows):
        if name == "POLARIZATION_TYPE":
            raise OSError("damaged FEED column")
        return {"NAME": ["m000"], "ANTENNA_ID": [0], "RECEPTOR_ANGLE": [[0.1, 0.2]]}[
            name
        ]

    table = Mock(columns=["POLARIZATION_TYPE"], nrows=1, getcol=read)
    monkeypatch.setattr(cal_pol.core_ms, "open_table", lambda path: nullcontext(table))
    try:
        angles = cal_pol.receptor_angles(tmp_path)
    except (OSError, ValueError):
        return
    assert not angles.size, f"accepted angles {angles} without verifying linear feeds"


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="prediction guesses averaging factor"
)
def test_model_write_requires_actual_average(tmp_path, monkeypatch):
    prefix = tmp_path / "image"
    img = {
        "average_channels": 8,
        "average_channels_max_loss": 0.01,
        "channels_out": 1,
        "extra_args": [],
        "wgridder_accuracy": 1e-6,
    }
    write = Mock()
    monkeypatch.setattr(core_pipeline.core_model, "write_model_data", write)
    (tmp_path / "image-report.json").write_text('{"averaging":', encoding="utf-8")
    try:
        core_pipeline.write_model(img, tmp_path / "x.ms", 0, prefix)
    except (OSError, ValueError, core_pipeline.Refused):
        return
    assert not write.called, write.call_args


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="corrupt run state gives empty report"
)
def test_report_rejects_truncated_state(tmp_path):
    (tmp_path / "state.json").write_text('{"stages":', encoding="utf-8")
    assert report.main([str(tmp_path), "--no-ms"]) != 0


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="bad table vanishes from report"
)
def test_report_identifies_unreadable_calibration_table(tmp_path):
    path = tmp_path / "calibrate" / "gain.G"
    path.mkdir(parents=True)
    (path / "table.dat").write_bytes(b"cut")
    calibration = report.calibration(tmp_path)
    assert any("error" in t for t in calibration["tables"]), calibration


@pytest.mark.parametrize("kind", ["flag", "weight"])
@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="unreadable run state permits restore"
)
def test_restore_requires_readable_stage_state(tmp_path, monkeypatch, kind):
    ms = tmp_path / "x.ms"
    ms.mkdir()
    run = core_pipeline.default_run_dir(ms)
    run.mkdir()
    (run / "state.json").write_text('{"stages":', encoding="utf-8")
    versions = flagversions if kind == "flag" else weightversions
    monkeypatch.setattr(versions, "exists", lambda *_: True)
    restore = Mock(return_value={"columns": ["WEIGHT"], "spread": []})
    monkeypatch.setattr(core_pipeline.core_writeback, f"restore_{kind}s", restore)
    try:
        core_cli.main(
            [f"{kind}versions", str(ms), "restore", "original", "--no-backup"]
        )
    except SystemExit as exc:
        assert exc.code != 0
    assert not restore.called, restore.call_args
