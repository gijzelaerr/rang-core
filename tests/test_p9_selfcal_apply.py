# SPDX-License-Identifier: MIT
"""P9's apply half (research/p9-selfcal-io.md section 6): with
`selfcal.apply_in_imager`, a round before the last writes FLAG only, and the
next round's image reads the input column with that round's gains applied by
GeMClean's reader (`-apply-diagonal-gains`). The flags, the values GeMClean
images and the stage's products are bit for bit those of the column path. MS
files are written inside each test."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from rang import cal_apply, cal_selfcal, core_cli, core_config, core_ms, core_ms_write
from rang import core_pipeline as pipe
from rang import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tests/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


c5 = _load("test_c5_selfcal")

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _extension():
    try:
        from rang import _core
    except ImportError:
        pytest.skip("the extension is not built")
    if not hasattr(_core, "gemclean_main"):
        pytest.skip("the extension has no gemclean")
    return _core


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def solved(ms, term=None):
    rows = np.arange(len(column(ms, "TIME")))
    term = term or {"name": "Sa", "type": "Sa", "solint": 3}
    return cal_selfcal.solve(
        ms, term, rows=rows, field_id=0, input_column="DATA",
        model_column="MODEL_TRUE", weight_column="WEIGHT", refant=1,
    )  # fmt: skip


def spoil(sol):
    """Gains the kernel takes as bad in every way: flagged, zero (singular),
    not finite, and one hand zero (singular, not invalid)."""
    sol.flags[0, 0, 2] = True
    sol.gains[1, 0, 3] = 0.0
    sol.gains[2, 0, 4] = np.inf
    sol.gains[3, 0, 5, 1] = 0.0
    return sol


def test_bad_solutions_are_the_kernels():
    rng = np.random.default_rng(20261201)
    nt, nf, na, nrow, nchan = 4, 3, 5, 200, 6
    g = rng.standard_normal((nt, nf, na, 2)) + 1j * rng.standard_normal((nt, nf, na, 2))
    g[0, 1, 2] = 0
    g[1, 2, 3, 0] = 0
    g[2, 0, 1, 1] = np.nan
    g[3, 1, 4, 0] = 1e200
    g[3, 1, 4, 1] = 1e200  # the determinant overflows
    flags = np.zeros((nt, nf, na, 2), bool)
    flags[1, 1, 1, 0] = True
    sol = cal_selfcal.SelfcalSolution(
        name="S", type="Sa", gains=g, flags=flags, rows=np.arange(nrow),
        time_bin=rng.integers(0, nt, nrow), freq_bin=rng.integers(0, nf, nchan),
        bin_scan=np.ones(nt, int), gain_time=np.arange(nt, dtype=float),
        gain_freq=np.arange(nf, dtype=float), field_id=0, iterations=1,
        converged_fraction=1.0, clipped=0,
    )  # fmt: skip
    bad = cal_selfcal.bad_solutions(sol)
    assert bad.shape == (nt, nf, na)
    assert bad[0, 1, 2] and bad[1, 2, 3] and bad[2, 0, 1] and bad[1, 1, 1]
    assert bad[3, 1, 4]
    assert bad.sum() == 5
    a1 = rng.integers(0, na, nrow)
    a2 = rng.integers(0, na, nrow)
    flag = rng.random((nrow, nchan, 4)) < 0.05
    data = (rng.standard_normal((nrow, nchan, 4)) + 1j).astype(np.complex64)
    _, kernel = cal_apply.apply_jones(
        data, flag, a1, a2, sol.gains_2x2(), sol.valid(), sol.time_bin, sol.freq_bin
    )
    tb, fb = sol.time_bin[:, None], sol.freq_bin[None, :]
    mine = flag.any(-1) | bad[tb, fb, a1[:, None]] | bad[tb, fb, a2[:, None]]
    assert np.array_equal(kernel, np.broadcast_to(mine[..., None], kernel.shape))


@pytest.mark.parametrize("fused", [False, True])
def test_the_flags_only_apply_writes_the_same_flags(tmp_path, fused):
    arms = {}
    for arm in ("column", "flags"):
        (tmp_path / arm).mkdir()
        ms, _, _ = c5.make_ms(tmp_path / arm / "x.ms", "pa", noise=0.05)
        with core_ms_write.open_table(ms, readonly=False) as t:
            f = t.getcol("FLAG")
            f[::7, 2, 0] = True
            t.putcol("FLAG", f)
        sol = spoil(solved(ms))
        with wb.WriteBack(ms, stage="test", chunk_rows=17) as w:
            w.ensure_column("CORRECTED_DATA", init="data")
            before = column(ms, "CORRECTED_DATA")
            kw = {"input_column": "DATA", "output_column": "CORRECTED_DATA"}
            if fused:
                kw = {
                    "input_column": "CORRECTED_DATA",
                    "output_column": "CORRECTED_DATA",
                    "copy_to": "CORRECTED_1GC",
                }
            got = cal_selfcal.apply(
                w, sol, chunk_rows=17, **kw,
                **({} if arm == "column" else {"write_output": False}),
            )  # fmt: skip
        arms[arm] = (got, column(ms, "FLAG"), column(ms, "CORRECTED_DATA"), before)
        if fused:
            assert np.array_equal(column(ms, "CORRECTED_1GC"), before)
    (gc, fc, cc, bc), (gf, ff, cf, bf) = arms["column"], arms["flags"]
    assert np.array_equal(fc, ff)
    assert gf["cells_flagged_after"] > gf["cells_flagged_before"] > 0
    assert gf.pop("output_written") is False
    assert gc == gf
    assert not np.array_equal(cc, bc)  # the column path corrected it
    assert np.array_equal(cf, bf)  # the flags-only path did not touch it


def _image(ms, out, column, gains=None):
    _extension()
    out.mkdir()
    argv = [
        sys.executable, "-m", "rang.gemclean", "-name", str(out / "img"),
        "-size", "64", "64", "-scale", "20asec", "-weight", "briggs", "0",
        "-niter", "200", "-mgain", "0.8", "-auto-threshold", "1", "-j", "2",
        "-data-column", column,
        *([] if gains is None else ["-apply-diagonal-gains", str(gains)]),
        "-no-update-model-required", str(ms),
    ]  # fmt: skip
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return {p.name: p.read_bytes() for p in sorted(out.glob("*.fits"))}


def test_gemclean_images_the_gains_applied_as_the_column(tmp_path):
    ms, _, _ = c5.make_ms(tmp_path / "x.ms", "pa", noise=0.05)
    sol = spoil(solved(ms))
    nrows = len(column(ms, "TIME"))
    side = cal_selfcal.write_row_gains(sol, tmp_path / "gains.diag", nrows)
    with wb.WriteBack(ms, stage="test") as w:
        got = cal_selfcal.apply(
            w, sol, input_column="DATA", output_column="CORRECTED_DATA"
        )
    assert got["cells"] > 0
    column_path = _image(ms, tmp_path / "column", "CORRECTED_DATA")
    reader = _image(ms, tmp_path / "reader", "DATA", side)
    assert column_path.keys() == reader.keys() and column_path
    for name in column_path:
        assert column_path[name] == reader[name], name
    # A selected row without a gain is refused.
    sol.rows = sol.rows[1:]
    sol.time_bin = sol.time_bin[1:]
    short = cal_selfcal.write_row_gains(sol, tmp_path / "short.diag", nrows)
    out = tmp_path / "short"
    out.mkdir()
    done = subprocess.run(
        [sys.executable, "-m", "rang.gemclean", "-name", str(out / "img"),
         "-size", "64", "64", "-scale", "20asec", "-niter", "0",
         "-data-column", "DATA", "-apply-diagonal-gains", str(short),
         "-no-update-model-required", str(ms)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode != 0
    assert "has no gain" in done.stdout + done.stderr


def test_apply_in_imager_is_off_by_default_and_out_of_the_hash():
    config, errors = core_config.resolve({"version": 1})
    assert not errors
    assert config["selfcal"]["apply_in_imager"] is False
    assert core_config.HASH_DEFAULTS["selfcal"]["apply_in_imager"] is False


def write_config(tmp_path, extra=""):
    path = c5.write_config(tmp_path, extra)
    text = path.read_text(encoding="utf-8")
    fake = text.split("gemclean: ", 1)[1].split(",", 1)[0]
    text = text.replace(
        f"gemclean: {fake}, size: 32, scale: 2asec",
        "gemclean: auto, size: 64, scale: 20asec, niter: 200",
    )
    path.write_text(text, encoding="utf-8")
    return path


def test_the_stage_gives_the_column_paths_products(tmp_path):
    _extension()
    results = {}
    for arm, extra in (("column", ""), ("reader", "  apply_in_imager: true\n")):
        (tmp_path / arm).mkdir()
        ms, _, _ = c5.make_ms(tmp_path / arm / "x.ms", "pa", noise=0.05)
        config = write_config(
            tmp_path / arm,
            "  average_time: true\n"
            + extra
            + "data: {weights: uniform, chunk_rows: 15}\n",
        )
        with wb.WriteBack(ms, stage="test") as w:
            w.ensure_column("CORRECTED_DATA", init="data")
        run = pipe.RunDir(Path(str(ms) + ".rang-run"), ms)
        with run.locked():
            run.state["stages"]["apply"] = {"status": "done", "finished": "t1"}
            run.save()
        core_cli.dispatch(["selfcal", str(config), str(ms)])
        summary = json.loads((run.path / "selfcal" / "summary.json").read_text())
        (field,) = summary["fields"]
        stores = [
            cal_selfcal.read_store(r["store"], r["term"]["type"])[0]
            for r in field["rounds"]
        ]
        fits = {}
        for p in sorted((run.path / "selfcal").rglob("*.fits")):
            fits[str(p.relative_to(run.path))] = p.read_bytes()
        with core_ms.open_table(ms) as t:
            names = sorted(t.colnames())
            # FLAG_CATEGORY holds no arrays in these MS files
            skip = ("MODEL_DATA", "FLAG_CATEGORY")
            cols = {n: t.getcol(n) for n in names if n not in skip}
        results[arm] = (field, stores, fits, cols)
        shutil.rmtree(run.path / "selfcal" / "average-cache", ignore_errors=True)
    (fc, gc, ic, cc), (fr, gr, ir, cr) = results["column"], results["reader"]
    r1, r2 = fr["rounds"]
    assert r1["apply"]["output_written"] is False
    assert r1["apply"]["copied_to"] == "CORRECTED_1GC"
    assert "output_written" not in r2["apply"]
    assert r2["image"]["column"] == "CORRECTED_1GC"
    assert r2["image"]["gains_applied"].endswith("gains.diag")
    assert "-apply-diagonal-gains" in r2["image"]["argv"]
    assert fc["rounds"][1]["image"]["column"] == "CORRECTED_DATA"
    assert "gains_applied" not in fc["rounds"][1]["image"]
    for a, b in zip(gc, gr, strict=True):
        assert np.array_equal(a, b)
    assert ic.keys() == ir.keys() and ic
    for name in ic:
        assert ic[name] == ir[name], name
    assert cc.keys() == cr.keys()
    for name in cc:
        assert np.array_equal(cc[name], cr[name]), name
