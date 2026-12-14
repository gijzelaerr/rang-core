# SPDX-License-Identifier: MIT
"""`rang-core image CONFIG STORE` (research/msv4-image.md) on a synthetic
store written here with xarray (two partitions, one field each, four
antennas, autocorrelations, a phase centre per field). The gate itself
(against the MSv2 stage on converted MSs) is the note's harness; these
tests check the wiring: GeMClean's input from a store is the store's rows
formed by the MS path's Stokes rule, the image stage runs and writes
nothing into the store, and what a store cannot take is refused. Everything
skips without the `[msv4]` extra or the extension."""

import json
from pathlib import Path

import numpy as np
import pytest
from rang import msv4

pytestmark = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)

ANTS = ["a0", "a1", "a2", "a3"]
CENTRES = {"CAL": (5.1, -1.1), "TGT": (5.2, -0.6)}


def _core():
    try:
        from rang import _core
    except ImportError:
        pytest.skip("the extension is not built")
    if not hasattr(_core, "gemclean_main_source"):
        pytest.skip("the extension predates research/msv4-image.md")
    return _core


def _partition(seed, field, scans, t0):
    import xarray as xr

    rng = np.random.default_rng(seed)
    ntime, nchan = 6, 8
    pairs = [(i, j) for i in range(4) for j in range(i, 4)]  # sorted, autos in
    nbl = len(pairs)
    vis = (
        rng.normal(size=(ntime, nbl, nchan, 4))
        + 1j * rng.normal(size=(ntime, nbl, nchan, 4))
    ).astype(np.complex64)
    vis[..., 0] += 3.0
    vis[..., 3] += 3.0
    grid = ("time", "baseline_id", "frequency", "polarization")
    uvw = 200.0 * rng.normal(size=(ntime, nbl, 3))
    ds = xr.Dataset(
        {
            "VISIBILITY": (grid, vis),
            "FLAG": (grid, rng.random(vis.shape) > 0.9),
            "WEIGHT": (grid, (0.5 + rng.random(vis.shape)).astype(np.float32)),
            "UVW": (("time", "baseline_id", "uvw_label"), uvw),
        },
        coords={
            "time": t0 + 8.0 * np.arange(ntime),
            "baseline_id": np.arange(nbl),
            "baseline_antenna1_name": ("baseline_id", [ANTS[p] for p, _ in pairs]),
            "baseline_antenna2_name": ("baseline_id", [ANTS[q] for _, q in pairs]),
            "frequency": 1.0e9 + 1.0e6 * np.arange(nchan),
            "polarization": ["XX", "XY", "YX", "YY"],
            "uvw_label": ["u", "v", "w"],
            "field_name": ("time", [field] * ntime),
            "scan_name": ("time", scans),
        },
        attrs={
            "schema_version": "4.0.1",
            "type": "visibility",
            "creator": {"software_name": "test"},
            "data_groups": {
                "base": {
                    "correlated_data": "VISIBILITY",
                    "flag": "FLAG",
                    "weight": "WEIGHT",
                    "uvw": "UVW",
                    "field_and_source": "field_and_source_base_xds",
                },
            },
        },
    )
    ds["frequency"].attrs["channel_width"] = {"data": 1e6, "units": "Hz"}
    ant = xr.Dataset(
        {
            "ANTENNA_POSITION": (
                ("antenna_name", "cartesian_pos_label"),
                5.1e6 + 100.0 * rng.random((4, 3)),
            )
        },
        coords={"antenna_name": ANTS},
    )
    centre = xr.Dataset(
        {
            "FIELD_PHASE_CENTER_DIRECTION": (
                ("field_name", "sky_dir_label"),
                np.asarray([CENTRES[field]]),
                {"units": "rad"},
            )
        },
        coords={"field_name": [field], "sky_dir_label": ["ra", "dec"]},
        attrs={"type": "field_and_source"},
    )
    return ds, ant, centre


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    import xarray as xr

    top = tmp_path_factory.mktemp("img")
    p0, a0, f0 = _partition(1, "CAL", ["1", "1", "1", "2", "2", "2"], 1.6e9)
    p1, a1, f1 = _partition(2, "TGT", ["3"] * 6, 1.6e9 + 100.0)
    tree = xr.DataTree.from_dict(
        {
            "/p0": p0,
            "/p0/antenna_xds": a0,
            "/p0/field_and_source_base_xds": f0,
            "/p1": p1,
            "/p1/antenna_xds": a1,
            "/p1/field_and_source_base_xds": f1,
        }
    )
    path = top / "s.ps.zarr"
    tree.to_zarr(str(path))
    return path


def test_flag_row_is_read_from_msv2_flag_row_where_the_store_has_it(tmp_path):
    # Issue #193: one partition keeps the MSv2 FLAG_ROW (as rang's converter
    # writes it), the other has none: GeMClean's reader gives the first's
    # row flags and false for the second, as StoreSource does.
    import xarray as xr

    p0, a0, f0 = _partition(1, "CAL", ["1", "1", "1", "2", "2", "2"], 1.6e9)
    p1, a1, f1 = _partition(2, "TGT", ["3"] * 6, 1.6e9 + 100.0)
    row = np.zeros(p0["UVW"].shape[:2], bool)
    row[1, 3] = row[4, 0] = row[5, 7] = True
    p0["MSV2_FLAG_ROW"] = (("time", "baseline_id"), row)
    tree = xr.DataTree.from_dict(
        {
            "/p0": p0,
            "/p0/antenna_xds": a0,
            "/p0/field_and_source_base_xds": f0,
            "/p1": p1,
            "/p1/antenna_xds": a1,
            "/p1/field_and_source_base_xds": f1,
        }
    )
    path = tmp_path / "r.ps.zarr"
    tree.to_zarr(str(path))
    ps = msv4.open_processing_set(path)
    assert ps.partition("p0").flag_row_variable == "MSV2_FLAG_ROW"
    assert ps.partition("p1").flag_row_variable is None
    want = np.concatenate([ps.partition(n).rows()["FLAG_ROW"] for n in ps.names])
    assert want.sum() == 3
    source = msv4.StoreSource(path)
    got = source.getcol_rows("FLAG_ROW", np.arange(source.nrows))
    assert got.tobytes() == want.tobytes()
    image = msv4.ImageSource(path)
    _, raw = image.read("FLAG_ROW", 0, image.nrows())
    assert np.frombuffer(raw, bool).tobytes() == want.tobytes()
    _, raw = image.read("FLAG_ROW", 5, 20)
    assert np.frombuffer(raw, bool).tobytes() == want[5:25].tobytes()


def _copy(store, tmp_path):
    import shutil

    dst = tmp_path / "s.ps.zarr"
    shutil.copytree(store, dst)
    return dst


def _files(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


def _config(path, extra="", run="[image]"):
    path.write_text(
        f"version: 1\nrun: {{stages: {run}}}\nimage:\n  fields: [all]\n"
        f"  size: [64, 64]\n  scale: 60asec\n  threads: 2\n  niter: 50\n{extra}",
        encoding="utf-8",
    )
    return path


def _cli(*argv):
    from rang import core_cli

    return core_cli.main([str(a) for a in argv])


def test_inputs_are_the_store_rows_by_the_ms_rule(store):
    core = _core()
    src = msv4.ImageSource(store)
    assert src.fields == ["CAL", "TGT"]
    assert src.phase_dir(1) == CENTRES["TGT"]
    source = msv4.StoreSource(store)
    rows = np.arange(source.nrows)
    field = src.rows["FIELD_ID"]
    cross = src.rows["ANTENNA1"] != src.rows["ANTENNA2"]
    for f in (0, 1):
        got = core.gemclean_inputs(
            str(store), "DATA", f, source=msv4.ImageSource(store)
        )
        keep = rows[(field == f) & cross]
        data = source.getcol_rows("DATA", keep)
        flag = source.getcol_rows("FLAG", keep)
        w = source.getcol_rows("WEIGHT_SPECTRUM", keep)
        xx, yy = data[..., 0], data[..., 3]
        re = (yy.real + xx.real) * np.float32(0.5)
        im = (yy.imag + xx.imag) * np.float32(0.5)
        weight = np.minimum(w[..., 0] * 4, w[..., 3] * 4)
        weight[flag[..., 0] | flag[..., 3]] = 0
        vis = np.frombuffer(got["vis"], np.float32).reshape(len(keep), -1, 2)
        assert np.array_equal(vis[..., 0], re) and np.array_equal(vis[..., 1], im)
        assert np.array_equal(np.frombuffer(got["weight"], np.float32), weight.ravel())
        uvw = source.base[f].ds["UVW"].values.reshape(-1, 3)
        local = keep - source.offsets[f]
        ti, bi = source.cells[f]
        want = source.base[f].ds["UVW"].values[ti[local], bi[local]]
        assert np.array_equal(
            np.frombuffer(got["uvw"], np.float64).reshape(-1, 3), want
        )
        assert uvw.shape[1] == 3
        assert got["phase_dir"] == CENTRES[["CAL", "TGT"][f]]
        assert got["rows_total"] == source.nrows
        assert np.array_equal(np.frombuffer(got["widths"], np.float64), np.full(8, 1e6))


def test_image_stage_on_a_store_writes_nothing_into_it(store, tmp_path):
    _core()
    s = _copy(store, tmp_path)
    before = _files(s)
    _cli("image", _config(tmp_path / "c.yaml"), s)
    assert _files(s) == before
    out = Path(str(s) + ".rang-run") / "image"
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["row_order"].startswith("store")
    for name in ("CAL", "TGT"):
        files = sorted(p.name for p in (out / name).glob("*.fits"))
        assert "image-dirty.fits" in files and "image-image.fits" in files
        log = (out / name / "gemclean.log").read_text(encoding="utf-8")
        assert "store reads:" in log


@pytest.mark.parametrize(
    "extra, run, message",
    [
        ("  write_model: true\n", "[image]", "write_model"),
        ("  gemclean: /no/such/gemclean\n", "[image]", "gemclean"),
        ("  column: MODEL_DATA\n", "[image]", "MODEL_DATA"),
        ("", "[image, selfcal]", "selfcal"),
    ],
)
def test_refused_before_anything_is_written(
    store, tmp_path, capsys, extra, run, message
):
    _core()
    s = _copy(store, tmp_path)
    before = _files(s)
    with pytest.raises(SystemExit) as exc:
        _cli("run", _config(tmp_path / "c.yaml", extra=extra, run=run), s)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err
    assert _files(s) == before


def test_gemclean_refuses_to_write_a_store(store, tmp_path, capfd):
    _core()
    from rang import gemclean

    s = _copy(store, tmp_path)
    before = _files(s)
    code = gemclean.main(
        ["-size", "64", "64", "-scale", "60asec", "-name", str(tmp_path / "x"), str(s)]
    )
    assert code == 2
    assert "model column" in capfd.readouterr().err
    assert _files(s) == before
