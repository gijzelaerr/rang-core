# SPDX-License-Identifier: MIT
"""Issue #571: `line_stage` images `CORRECTED_DATA` when present on `image_ms`
(as when `line.doppler.enable` is `False` after `subtract_model` and `uvlin`
wrote `CORRECTED_DATA`), falling back to `DATA` when `CORRECTED_DATA` is absent
(as on `<ms>.mst` after Doppler regrid).
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from snel import core_cli, core_ms_write
from snel import core_writeback as wb

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_line_regrid", ROOT / "tests/test_line_regrid.py"
)
lr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr)


def test_doppler_disabled_images_continuum_subtracted_corrected_data(tmp_path):
    ms, _, times = lr.make_ms(tmp_path / "in.ms", spectrum=False)
    nrow = len(times)
    # Put a 10 Jy continuum model in MODEL_DATA, 10.01 Jy continuum + 0.5 Jy line on ch 2 in DATA.
    model = np.zeros((nrow, lr.NCHAN, 4), dtype=np.complex64)
    model[..., 0] = 10.0
    model[..., 3] = 10.0
    data = model.copy()
    data[..., 0] += 0.01
    data[..., 3] += 0.01
    data[:, 2, 0] += 0.5
    data[:, 2, 3] += 0.5
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data)
    with wb.WriteBack(ms, stage="seed") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])

    config = tmp_path / "config.yaml"
    config.write_text(
        "version: 1\n"
        "fields: {target: [COSMOS]}\n"
        "run: {stages: [line]}\n"
        "line:\n"
        "  subtract_model: true\n"
        "  uvlin: {enable: false}\n"
        "  doppler: {enable: false}\n"
        "  cube:\n"
        "    firstchan: 0\n"
        "    nchans: 5\n"
        "    npix: [32, 32]\n"
        "    cell: 20\n"
        "    niter: 0\n"
        "    batch: 5\n"
        "    mask_iterations: 1\n"
        "  qa: false\n",
        encoding="utf-8",
    )
    state = core_cli.dispatch(["--no-receipt", "run", str(config), str(ms)])
    assert state["stages"]["line"]["status"] == "done"
    cube_path = Path(str(ms) + ".snel-run") / "line" / "HI_0.image.fits"
    with fits.open(cube_path, memmap=False) as h:
        cube = np.asarray(h[0].data)[0]
    peaks = np.nanmax(cube, axis=(1, 2))
    # Continuum (10 Jy) was subtracted from CORRECTED_DATA: line-free channels ~ 0 Jy, not ~ 10 Jy.
    assert peaks[0] < 0.05
    assert peaks[1] < 0.05
    assert peaks[2] > 0.4
