# SPDX-License-Identifier: MIT
"""One synthetic Sd cut. Run from the worktree with a fresh output directory."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np

sys.path.insert(0, str(Path("tests").resolve()))
from snel import cal_selfcal, core_chunks, core_model, core_writeback
from test_p9_selfcal_model import c5, column, sky


def run(path):
    path.mkdir(parents=True)
    c5.NANT, c5.NINT, c5.NCHAN = 16, 48, 64
    ms, _, bins = c5.make_ms(path / "x.ms", "pa", block=24, noise=0.05)
    sky(path / "m", c5.CENTRE, n=256, channels=3)
    rows = np.arange(len(bins))
    # Preserve the 4-block / 2-chunk overlap on this small fixture.
    core_model._core.gemclean_block_rows = lambda nchan: 1600
    budget = core_chunks.Budget(1, len(rows), (64, 4), chunk_rows=2880).selfcal()
    start = perf_counter()
    model = core_model.ModelRows(ms, path / "m", 0, rows, channels_out=3)
    sol = cal_selfcal.solve(
        ms, {"name": "S", "type": "Sd", "solint": 24},
        rows=rows, field_id=0, input_column="DATA", model_column="MODEL_DATA",
        weight_column="WEIGHT", budget=budget, model=model,
    )  # fmt: skip
    wall = perf_counter() - start
    summary = model.summary()
    with core_writeback.WriteBack(ms, stage="test") as w:
        cal_selfcal.apply(w, sol, input_column="DATA", output_column="CORRECTED_DATA")
    products = {
        "model": model(rows),
        "gains": sol.gains,
        "flags": sol.flags,
        "delays": sol.delays,
        "offsets": sol.offsets,
        "CORRECTED_DATA": column(ms, "CORRECTED_DATA"),
        "FLAG": column(ms, "FLAG"),
    }
    np.savez(path / "products.npz", **products)
    hashes = {k: sha256(v.tobytes()).hexdigest() for k, v in products.items()}
    print(
        json.dumps(
            dict(summary, seconds=wall, iterations=sol.iterations, hashes=hashes)
        )
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
