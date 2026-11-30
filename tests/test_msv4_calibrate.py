# SPDX-License-Identifier: MIT
"""`rang-core calibrate CONFIG STORE` (research/msv4-calibrate.md) on a
synthetic store written here with xarray (two partitions, one field each,
four antennas, autocorrelations, a model data group), and the refusals on
the xradio 1.3.1 store of m05 (two windows). The gate itself (against the
MSv2 stage on converted MSs) is the note's harness; these tests check the
wiring: the stage equals the kernel fed the store's rows, processes and
chunks change no bit, the store is not written. Everything skips without
the `[msv4]` extra."""

import json
import shutil
import zipfile
from pathlib import Path

import numpy as np
import pytest
from rang import msv4

pytestmark = pytest.mark.skipif(
    not msv4.has_msv4(), reason="the [msv4] extra is absent"
)

DATA = Path(__file__).resolve().parent / "data" / "msv4"
ANTS = ["a0", "a1", "a2", "a3"]
TERMS = """\
    terms:
      - {type: complex, name: TA, solint: int, freqint: 4, max_iterations: 30}
      - {type: complex, name: TB, solint: inf, freqint: 2, max_iterations: 60,
         stop_criterion: 1.0e-6, stop_fraction: 0.9}
"""


def _partition(seed, field, scans, t0):
    import xarray as xr

    rng = np.random.default_rng(seed)
    ntime, nchan = 6, 8
    pairs = [(i, j) for i in range(4) for j in range(i, 4)]  # sorted, autos in
    nbl = len(pairs)
    gains = 1 + 0.1 * (
        rng.normal(size=(4, nchan, 2)) + 1j * rng.normal(size=(4, nchan, 2))
    )
    vis = np.zeros((ntime, nbl, nchan, 4), np.complex64)
    for b, (p, q) in enumerate(pairs):
        for c, (x, y) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
            amp = 3.0 if x == y else 0.0
            vis[:, b, :, c] = amp * gains[p, :, x] * np.conj(gains[q, :, y])
    noise = rng.normal(size=vis.shape) + 1j * rng.normal(size=vis.shape)
    vis = (vis + 0.05 * noise).astype(np.complex64)
    model = np.zeros_like(vis)
    model[..., 0] = model[..., 3] = 3.0
    grid = ("time", "baseline_id", "frequency", "polarization")
    ds = xr.Dataset(
        {
            "VISIBILITY": (grid, vis),
            "VISIBILITY_MODEL": (grid, model),
            "FLAG": (grid, rng.random(vis.shape) > 0.97),
            "WEIGHT": (grid, (0.5 + rng.random(vis.shape)).astype(np.float32)),
            "UVW": (
                ("time", "baseline_id", "uvw_label"),
                rng.normal(size=(ntime, nbl, 3)),
            ),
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
                },
                "model": {
                    "correlated_data": "VISIBILITY_MODEL",
                    "flag": "FLAG",
                    "weight": "WEIGHT",
                    "uvw": "UVW",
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
    return ds, ant


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    import xarray as xr

    top = tmp_path_factory.mktemp("cal")
    p0, a0 = _partition(1, "CAL", ["1", "1", "1", "2", "2", "2"], 1.6e9)
    p1, a1 = _partition(2, "TGT", ["3"] * 6, 1.6e9 + 100.0)
    tree = xr.DataTree.from_dict(
        {"/p0": p0, "/p0/antenna_xds": a0, "/p1": p1, "/p1/antenna_xds": a1}
    )
    path = top / "s.ps.zarr"
    tree.to_zarr(str(path))
    return path


def _files(path):
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


def _config(path, data="", model="", terms=TERMS, field="[all]"):
    path.write_text(
        f"version: 1\n{data}calibrate:\n{model}  primary:\n    field: {field}\n{terms}",
        encoding="utf-8",
    )
    return path


def _cli(*argv):
    from rang import core_cli

    return core_cli.dispatch(["--no-pin-threads", *[str(a) for a in argv]])


def _copy(store, tmp_path, name="s.ps.zarr"):
    out = tmp_path / name
    shutil.copytree(store, out)
    return out


def _summary(store):
    path = Path(str(store) + ".rang-run") / "calibrate" / "summary.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _hashes(summary):
    return {
        (t["name"], p["field"], p["scan"]): (
            p["gains_sha256"],
            p["iterations"],
            p["converged_fraction"],
        )
        for t in summary["tables"]
        for p in t["partitions"]
    }


def test_store_info_rows_and_fields(store):
    from rang import core_config

    config = core_config.validate_file(_config(store.parent / "i.yaml"), ["calibrate"])
    info = msv4.calibrate_info(store, config)
    assert info["fields"] == ["CAL", "TGT"]
    assert info["nrows"] == 2 * 6 * 10 and info["cell"] == (8, 4)
    rows = info["rows"]
    assert list(np.unique(rows["SCAN_NUMBER"])) == [1, 2, 3]
    assert (rows["FIELD_ID"][:60] == 0).all() and (rows["FIELD_ID"][60:] == 1).all()
    source = msv4.StoreSource(store)
    data = source.getcol_rows("DATA", [65, 3])
    model = source.getcol_rows("MODEL_DATA", [65, 3])
    assert not np.array_equal(data, model)  # per column, not per source
    ps = msv4.open_processing_set(store)
    want = ps.partition("p1", "model").rows()["DATA"][5]
    assert model[0].tobytes() == want.tobytes()


@pytest.mark.parametrize(
    "model", ["", "  model: {source: column, column: MODEL_DATA}\n"]
)
def test_calibrate_equals_the_kernel_and_writes_nothing(store, tmp_path, model):
    """The store run's gains are those of `solve_partition` fed the store's
    rows by another reader, and the store's files are unchanged."""
    from rang import core_config, core_pipeline

    s = _copy(store, tmp_path)
    before = _files(s)
    config_path = _config(tmp_path / "c.yaml", model=model)
    _cli("calibrate", config_path, s)
    assert _files(s) == before
    summary = _summary(s)
    assert summary["row_order"].startswith("store")
    config = core_config.validate_file(config_path, ["calibrate"])
    info = msv4.calibrate_info(s, config)
    source = msv4.StoreSource(s)

    class Plain:  # the rows as arrays, read by index
        def __init__(self):
            n = np.arange(info["nrows"])
            self.cols = {
                c: source.getcol_rows(c, n)
                for c in ("DATA", "MODEL_DATA", "FLAG", "WEIGHT_SPECTRUM")
            }

        def getcol_rows(self, name, rows, chans=None):
            if name == "FLAG_ROW":
                return np.zeros(len(rows), bool)
            out = self.cols[name][np.asarray(rows)]
            return out if chans is None else out[:, chans]

    plain = Plain()
    cal = config["calibrate"]
    got = _hashes(summary)
    seen = 0
    for term in cal["primary"]["terms"]:
        _, rows = core_pipeline.solve_rows(config, info, "primary", term)
        for (field, _, scan), idx in core_pipeline._groups(info["rows"], rows).items():
            sol = core_pipeline.solve_partition(
                plain, idx, info, term, "as_is", cal["model"]["source"], "MODEL_DATA"
            )[0]
            import hashlib

            digest = hashlib.sha256(
                np.ascontiguousarray(sol.gains).tobytes()
            ).hexdigest()
            key = (term["name"], info["fields"][field], scan)
            assert got[key] == (digest, sol.iterations, sol.converged_fraction)
            seen += 1
    assert seen == len(got) == 6


def test_processes_and_chunks_change_no_bit(store, tmp_path):
    runs = {}
    for arm, data in (
        ("one", ""),
        ("pool", "data: {processes: 2, threads: 2}\n"),
        ("chunks", "data: {chunk_rows: 7}\n"),
    ):
        work = tmp_path / arm
        work.mkdir()
        s = _copy(store, work)
        _cli("calibrate", _config(work / "c.yaml", data=data), s)
        runs[arm] = _summary(s)
    assert _hashes(runs["one"]) == _hashes(runs["pool"]) == _hashes(runs["chunks"])
    assert runs["pool"]["chunking"]["processes"] == 2
    assert max(p["chunks"] for p in runs["chunks"]["chunking"]["partitions"]) > 1


@pytest.mark.parametrize(
    "terms, model, field, message",
    [
        ("    terms: [{type: G}]\n", "", "[all]", "complex terms only"),
        (TERMS, "  model: {source: setjy}\n", "[all]", "writes MODEL_DATA"),
        (TERMS, "", "[0]", "field id 0"),
        (
            TERMS,
            "  model: {source: column, column: CORRECTED_DATA}\n",
            "[all]",
            "corrected",
        ),
    ],
)
def test_refused_before_anything_is_written(
    store, tmp_path, capsys, terms, model, field, message
):
    s = _copy(store, tmp_path)
    before = _files(s)
    config_path = _config(tmp_path / "c.yaml", model=model, terms=terms, field=field)
    with pytest.raises(SystemExit) as exc:
        _cli("calibrate", config_path, s)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err
    assert _files(s) == before
    assert not (Path(str(s) + ".rang-run") / "state.json").exists()


def test_other_stages_and_two_windows_are_refused(store, tmp_path, capsys):
    s = _copy(store, tmp_path)
    config_path = _config(tmp_path / "c.yaml")
    for stage in ("image", "selfcal"):  # image: no image.size in this config
        with pytest.raises(SystemExit) as exc:
            _cli(stage, config_path, s)
        assert exc.value.code == 2
    _cli("config", "check", config_path, s, "--stage", "calibrate")
    with zipfile.ZipFile(DATA / "m05.zip") as z:
        z.extractall(tmp_path)
    m05 = tmp_path / "m05.ps.zarr"
    before = _files(m05)
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        _cli("calibrate", config_path, m05)
    assert exc.value.code == 2
    assert "one spectral window" in capsys.readouterr().err
    assert _files(m05) == before
