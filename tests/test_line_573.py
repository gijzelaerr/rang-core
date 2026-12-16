# SPDX-License-Identifier: MIT
"""Issue #573: `stage_line` rerun consistency:
- `run.stage_dir("line", fresh=True)` removes stale cube products from previous
  runs;
- `stage_line` records `flag_version` before `uv_contsub` mutates `FLAG` (and
  restores it when rerunning on fresh `CORRECTED_DATA`);
- `--force line` after changing `line.uvlin` / `line.subtract_model` /
  `line.transfer_model` refuses stale `CORRECTED_DATA` subtractions instead of
  silently skipping them and marking the changed configuration `done`.
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms_write
from rang import core_writeback as wb

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_line_regrid", ROOT / "tests/test_line_regrid.py"
)
lr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr)


def test_force_line_records_flag_version_cleans_stage_dir_and_refuses_stale_uvlin(
    tmp_path, capsys
):
    ms, _, times = lr.make_ms(tmp_path / "in.ms", spectrum=False)
    nrow = len(times)
    model = np.ones((nrow, lr.NCHAN, 4), dtype=np.complex64)
    with wb.WriteBack(ms, stage="seed") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])

    config = tmp_path / "config.yaml"
    config.write_text(
        "version: 1\n"
        "fields: {target: [COSMOS]}\n"
        "run: {stages: [line]}\n"
        "line:\n"
        "  uvlin: {fitorder: 1, fitspw: '0~20;40~63'}\n"
        "  doppler: {enable: false}\n"
        "  cube: {enable: false}\n"
        "  qa: false\n",
        encoding="utf-8",
    )
    run_dir = Path(str(ms) + ".rang-run")
    stale_marker = run_dir / "line" / "stale_cube.fits"
    stale_marker.parent.mkdir(parents=True, exist_ok=True)
    stale_marker.write_bytes(b"stale")

    state = core_cli.dispatch(["--no-receipt", "run", str(config), str(ms)])
    assert state["stages"]["line"]["status"] == "done"
    assert not stale_marker.exists()
    assert state["stages"]["line"].get("flag_version")

    # Changing uvlin.fitorder and running --force line must NOT silently skip uvlin
    # on stale CORRECTED_DATA and succeed.
    config.write_text(
        config.read_text(encoding="utf-8").replace("fitorder: 1", "fitorder: 2"),
        encoding="utf-8",
    )
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc_info:
        core_cli.dispatch(
            ["--no-receipt", "run", str(config), str(ms), "--force", "line"]
        )
    assert exc_info.value.code != 0
    assert "RANG_UV_CONTSUB" in capsys.readouterr().err
