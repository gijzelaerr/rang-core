# SPDX-License-Identifier: MIT
"""Issue #562: `rang-core lightcurve` must treat stale or failed imaging /
downstream stages in `state.json` as `stale` (so issue #213's refusal fires
instead of reporting `"unknown"` or a false `"current"`), and `--weights ms`
must check whether `WEIGHT_SPECTRUM` cells are defined (issue #382) instead of
crashing on an unwritten `WEIGHT_SPECTRUM` column."""

import json
import shutil

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write
from rang import lightcurve as lc
from test_w2_commands import cli, make_ms, write_config

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _write_state(ms, entries, images=None):
    run = ms.with_name(ms.name + ".rang-run")
    run.mkdir(parents=True, exist_ok=True)
    (run / "state.json").write_text(json.dumps({"stages": entries}), "utf-8")
    if images is not None:
        (run / "image").mkdir(exist_ok=True)
        (run / "image" / "summary.json").write_text(
            json.dumps({"images": images}), "utf-8"
        )


def _image_record(model=True):
    return {
        "field_id": 0,
        "argv": ["gemclean", "-name", "/r/t"],
        "files": {"t-image.fits": "a", "t-model.fits": "b"},
        "model": {"rows": 1} if model else None,
    }


def _lightcurve(ms, out, *extra):
    argv = ["lightcurve", str(ms), "--position", "0,0", "--no-images"]
    core_cli.dispatch([*argv, "--out", str(out), "--field", "TGT", *extra])
    return json.loads((out / "lightcurve.json").read_text("utf-8"))


def test_provenance_detects_stale_and_failed_stages(tmp_path):
    # 1. `image` marked stale after an earlier stage reran: must report
    # "stale" (not "unknown", which previously bypassed #213's refusal).
    ms_stale = tmp_path / "stale_img.ms"
    _write_state(
        ms_stale,
        {
            "flag": {"status": "done", "finished": "2026-12-16T10:05:00+00:00"},
            "image": {
                "status": "stale",
                "finished": "2026-12-16T10:02:00+00:00",
                "stale_since": "flag 2026-12-16T10:05:00+00:00",
            },
        },
        [_image_record()],
    )
    got = lc.model_provenance(ms_stale, 0, "MODEL_DATA")
    assert got["status"] == "stale"
    assert got["imaged_by"] == "image"
    assert "stale" in got["why"] and "flag" in got["why"]

    # 2. `image` failed (either first run or a `--force` rerun with an earlier
    # `summary.json` present): must report "stale", never "unknown" or "current".
    for img_status in ("failed", "running"):
        ms_fail = tmp_path / f"img_{img_status}.ms"
        _write_state(
            ms_fail,
            {
                "apply": {"status": "done", "finished": "2026-12-16T10:01:00+00:00"},
                "image": {
                    "status": img_status,
                    "started": "2026-12-16T10:03:00+00:00",
                },
            },
            [_image_record()],
        )
        got = lc.model_provenance(ms_fail, 0, "MODEL_DATA")
        assert got["status"] == "stale", (img_status, got)
        assert img_status in got["why"]

    # 3. `image` finished cleanly, then a data-changing stage (`selfcal`,
    # `apply`, `calibrate`, `flag`, or `line`) ran afterwards and failed or is
    # still running: must NOT report a false "current".
    for stage in ("selfcal", "apply", "calibrate", "flag", "line"):
        for st in ("failed", "running"):
            ms_after = tmp_path / f"after_{stage}_{st}.ms"
            _write_state(
                ms_after,
                {
                    "image": {
                        "status": "done",
                        "finished": "2026-12-16T10:02:00+00:00",
                    },
                    stage: {
                        "status": st,
                        "started": "2026-12-16T10:04:00+00:00",
                    },
                },
                [_image_record()],
            )
            got = lc.model_provenance(ms_after, 0, "MODEL_DATA")
            assert got["status"] == "stale", (stage, st, got)
            assert stage in got["why"]

    # 4. `line` finished after `image` (overwrites MODEL_DATA / subtracts it
    # from CORRECTED_DATA): must report "stale", not "current".
    ms_line = tmp_path / "after_line_done.ms"
    _write_state(
        ms_line,
        {
            "image": {"status": "done", "finished": "2026-12-16T10:02:00+00:00"},
            "line": {"status": "done", "finished": "2026-12-16T10:06:00+00:00"},
        },
        [_image_record()],
    )
    got = lc.model_provenance(ms_line, 0, "MODEL_DATA")
    assert got["status"] == "stale"
    assert "line" in got["why"]


def test_cli_refuses_stale_image_after_flag_rerun_and_failed_later_stage(
    tmp_path, capsys
):
    ms = make_ms(tmp_path / "x.ms")
    cfg = write_config(
        tmp_path,
        "  write_model: true\nrun: {stages: [flag, calibrate, apply, image]}\n",
    )
    cli("run", cfg, ms)
    ok = _lightcurve(ms, tmp_path / "lc_ok")
    assert ok["model_provenance"]["status"] == "current"

    # Rerunning `flag --force` marks `image` stale in `<ms>.rang-run/state.json`.
    cfg_flag = write_config(
        tmp_path,
        "  write_model: true\nrun: {stages: [flag]}\n",
        name="flag_only.yaml",
    )
    cli("run", cfg_flag, ms, "--force", "flag")
    state = json.loads(
        (ms.with_name("x.ms.rang-run") / "state.json").read_text("utf-8")
    )
    assert state["stages"]["image"]["status"] == "stale"

    with pytest.raises(SystemExit) as exc:
        _lightcurve(ms, tmp_path / "lc_refused_stale")
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "image stage is stale" in err
    assert not (tmp_path / "lc_refused_stale" / "lightcurve.json").exists()

    allowed = _lightcurve(ms, tmp_path / "lc_allowed", "--allow-stale-model")
    assert allowed["model_provenance"]["status"] == "stale"
    assert allowed["model_provenance"]["allowed"] is True

    # Restore `image` to current, then simulate a mid-stage `apply` failure
    # recorded in `state.json`: CLI must refuse instead of trusting MODEL_DATA.
    cli("run", cfg, ms)
    assert (
        _lightcurve(ms, tmp_path / "lc_ok2")["model_provenance"]["status"] == "current"
    )
    state_path = ms.with_name("x.ms.rang-run") / "state.json"
    state = json.loads(state_path.read_text("utf-8"))
    state["stages"]["apply"] = {
        "status": "failed",
        "started": "9999-12-31T23:59:59+00:00",
        "finished": "9999-12-31T23:59:59+00:00",
        "error": "StageFailed: simulated mid-apply failure",
    }
    state_path.write_text(json.dumps(state), "utf-8")
    with pytest.raises(SystemExit) as exc2:
        _lightcurve(ms, tmp_path / "lc_refused_failed_apply")
    assert exc2.value.code == 2
    assert "apply (failed)" in capsys.readouterr().err


def _declare_weight_spectrum(ms, rows_to_write, value=2.5):
    with core_ms_write.open_table(ms, readonly=False) as t:
        cell = tuple(t.getcol("DATA", 0, 1).shape[1:])
        t.addcols(
            core_ms_write.makearrcoldesc(
                "WEIGHT_SPECTRUM", 0.0, ndim=2, valuetype="float"
            )
        )
        for r in rows_to_write:
            t.putcell("WEIGHT_SPECTRUM", int(r), np.full(cell, value, dtype=np.float32))


def test_weights_ms_handles_unwritten_and_partial_weight_spectrum(tmp_path, capsys):
    base = make_ms(tmp_path / "base.ms")
    with core_ms.open_table(base) as t:
        nrows = t.nrows

    # Reference `--weights ms` on an MS without WEIGHT_SPECTRUM (uses WEIGHT).
    ref = _lightcurve(base, tmp_path / "lc_ref", "--no-model", "--weights", "ms")
    assert ref["settings"]["weight_column"] == "WEIGHT"

    # 1. Declared but completely unwritten WEIGHT_SPECTRUM: falls back to
    # WEIGHT without crashing, giving identical fluxes and weight sums.
    unwritten = tmp_path / "unwritten.ms"
    shutil.copytree(base, unwritten)
    _declare_weight_spectrum(unwritten, [])
    got_unwritten = _lightcurve(
        unwritten, tmp_path / "lc_unwritten", "--no-model", "--weights", "ms"
    )
    assert got_unwritten["settings"]["weight_column"] == "WEIGHT"
    assert got_unwritten["flux_jy"] == ref["flux_jy"]
    assert got_unwritten["weight_sum"] == ref["weight_sum"]

    # 2. Fully written WEIGHT_SPECTRUM: uses WEIGHT_SPECTRUM.
    written = tmp_path / "written.ms"
    shutil.copytree(base, written)
    _declare_weight_spectrum(written, range(nrows), value=2.5)
    got_written = _lightcurve(
        written, tmp_path / "lc_written", "--no-model", "--weights", "ms"
    )
    assert got_written["settings"]["weight_column"] == "WEIGHT_SPECTRUM"
    assert np.allclose(
        got_written["weight_sum"], 4.0 * 2.5 * np.asarray(got_written["samples"])
    )

    # 3. Partially written WEIGHT_SPECTRUM (row 0 only, #382): `--weights ms`
    # refuses cleanly (exit 2), while `--weights unit` ignores weight columns.
    partial = tmp_path / "partial.ms"
    shutil.copytree(base, partial)
    _declare_weight_spectrum(partial, [0], value=2.5)
    with pytest.raises(SystemExit) as exc:
        _lightcurve(partial, tmp_path / "lc_partial", "--no-model", "--weights", "ms")
    assert exc.value.code == 2
    assert "WEIGHT_SPECTRUM" in capsys.readouterr().err

    got_unit = _lightcurve(
        partial, tmp_path / "lc_partial_unit", "--no-model", "--weights", "unit"
    )
    assert got_unit["settings"]["weight_column"] is None
