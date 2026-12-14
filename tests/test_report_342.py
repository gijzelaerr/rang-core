"""Issue #342: `rang-core report RUN`, every number against a direct read."""

import json
from pathlib import Path

import numpy as np
import pytest
from rang import cal_bandpass, cal_delay, cal_gain, core_cli, core_ms, report
from rang.formats import caltable
from test_c2e_calibrate import calibrator_ms
from test_w2_commands import cli, make_ms, write_config
from test_w3b_chainchunks import unit

pytest.importorskip("rang._core")


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("report")
    ms = make_ms(tmp / "x.ms")
    config = write_config(tmp, "run: {stages: [flag, calibrate, apply]}\n")
    cli("run", config, ms)
    return ms, ms.with_name("x.ms.rang-run")


def _col(ms, name):
    with core_ms.open_table(ms) as t:
        return np.asarray(t.getcol(name))


def test_ms_flags_equal_a_direct_read(run_dir):
    ms, _run = run_dir
    got = report.flag_breakdown(ms, chunk_rows=37)  # chunks that split fields
    flag = _col(ms, "FLAG") | _col(ms, "FLAG_ROW")[:, None, None]
    a1, a2, fid = _col(ms, "ANTENNA1"), _col(ms, "ANTENNA2"), _col(ms, "FIELD_ID")
    uvw = _col(ms, "UVW")
    cross = a1 != a2
    f = flag[cross]
    assert got["cells"] == f.size and got["flagged"] == pytest.approx(f.mean())
    assert np.allclose(got["channels"]["flagged"], f.mean(axis=(0, 2)))
    for row in got["antennas"]:
        a = int(row["antenna"][1:])
        sel = (a1[cross] == a) | (a2[cross] == a)
        assert row["flagged"] == pytest.approx(f[sel].mean())
    for row in got["fields"]:
        assert row["flagged"] == pytest.approx(f[fid[cross] == row["field_id"]].mean())
    length = np.linalg.norm(uvw[cross], axis=1)
    for row in got["baseline_length_m"]:
        sel = (length >= row["from"]) & (length < row["to"])
        assert row["flagged"] == pytest.approx(f[sel].mean())


def test_report_of_a_run_and_its_files(run_dir, tmp_path):
    ms, run = run_dir
    state = json.loads((run / "state.json").read_text())
    assert core_cli.main(["report", str(ms), "--out", str(tmp_path)]) == 0
    got = json.loads((tmp_path / "report.json").read_text())
    page = (tmp_path / "report.html").read_text()
    assert got["schema"] == "rang.report" and got["run"] == str(run)
    flag = json.loads((run / "flag" / "summary.json").read_text())
    (row,) = [s for s in got["flags"]["stages"] if s["stage"] == "flag"]
    assert row["flagged_after"] == flag["flagged_after"]
    assert len(row["groups"]) == len(flag["groups"])
    secs = {s["stage"]: s["seconds"] for s in got["stages"]}
    assert secs == {k: v["seconds"] for k, v in state["stages"].items()}
    (store,) = got["calibration"]["gain_stores"]
    assert store["terms"][0]["term"] == "complex"
    assert "<svg" in page and "Flagged per antenna" in page and "<script" not in page
    # --no-ms leaves the MS breakdown out
    assert (
        core_cli.main(["report", str(run), "--out", str(tmp_path / "b"), "--no-ms"])
        == 0
    )
    assert (
        json.loads((tmp_path / "b" / "report.json").read_text())["flags"]["ms"] is None
    )
    assert report.main([str(tmp_path / "nothing")]) == 2


def test_caltable_stats_equal_the_table(tmp_path):
    ms = calibrator_ms(tmp_path / "c.ms")
    base = {"field_id": 0, "refant": 0, "weight_column": "WEIGHT", "model": unit(ms, 0)}
    k = cal_delay.gaincal(ms, solint="inf", **base)[0]
    g = cal_gain.gaincal(ms, solint="int", gaintable=[k], minblperant=2, **base)[0]
    b = cal_bandpass.bandpass(ms, combine="scan", minblperant=2, gaintable=[k, g],
                              **base)[0]  # fmt: skip
    for name, table in (("K", k), ("G", g), ("B", b)):
        path = tmp_path / f"cal.{name}"
        caltable.write(table, path)
        got = report.caltable_stats(path)
        t = caltable.read(path)
        p, f, ant = t.params, t.flags, t.column("ANTENNA1")
        assert got["flagged"] == pytest.approx(f.mean())
        for row in got["antennas"]:
            a = [str(n) for n in t.subtables["ANTENNA"]["NAME"]].index(row["antenna"])
            sel, good = ant == a, ~f[ant == a]
            if t.float_param:
                want = [
                    np.median(p[sel][..., j][good[..., j]]) for j in range(p.shape[-1])
                ]
                assert np.allclose(row["value"], want)
            else:
                assert row["amplitude"] == pytest.approx(
                    np.median(np.abs(p[sel][good]))
                )
        if name == "B":
            assert "amplitude_vs_channel" in got
        if name == "G":
            assert "amplitude_vs_time" in got


def test_image_stats_equal_numpy(tmp_path):
    from astropy.io import fits

    rng = np.random.default_rng(342)
    noise = rng.normal(0, 2e-3, (1, 1, 64, 64))
    img = noise.copy()
    img[0, 0, 32, 32] = 1.5
    img[0, 0, 10, 10] = -0.02
    model = np.zeros_like(img)
    model[0, 0, 32, 32] = 1.4
    hdr = fits.Header({"BMAJ": 2 / 3600, "BMIN": 1 / 3600, "BPA": 30.0})
    prefix = tmp_path / "image" / "f" / "img"
    prefix.parent.mkdir(parents=True)
    for kind, data in (("image", img), ("residual", noise), ("model", model)):
        fits.PrimaryHDU(data, hdr).writeto(f"{prefix}-{kind}.fits")
    (tmp_path / "state.json").write_text("{}")
    (row,) = report.images(tmp_path)
    r = noise.ravel()
    rms = 1.4826 * np.median(np.abs(r - np.median(r)))
    assert row["rms_from"] == "residual" and row["rms_jy"] == pytest.approx(rms)
    assert row["peak_jy"] == 1.5 and row["deepest_negative_jy"] == pytest.approx(
        img.min()
    )
    assert row["dynamic_range"] == pytest.approx(1.5 / rms)
    assert row["beam"]["major_arcsec"] == pytest.approx(2.0)
    assert row["model_flux_jy"] == pytest.approx(1.4)
    assert Path(row["image"]).name == "img-image.fits"
