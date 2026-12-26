"""Issue #135: gemclean images several Measurement Sets as one. The images
are byte-identical to those of the same rows concatenated into one MS, and
the model column is written to each MS."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import _core, core_ms_write

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("g8", HERE / "test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)

OPTS = [
    "-size", "128", "128", "-scale", "4asec", "-weight", "briggs", "0",
    "-niter", "200", "-gain", "0.1", "-mgain", "0.8", "-abs-threshold", "0.01",
    "-data-column", "DATA", "-field", "0", "-j", "2",
]  # fmt: skip
FILES = ("dirty", "psf", "model", "residual", "image")


def _cols(ms):
    with core_ms_write.open_table(ms) as t:
        out = {}
        for n in t.colnames():
            try:
                out[n] = t.getcol(n)
            except OSError:  # a column with no arrays (FLAG_CATEGORY)
                continue
        return out


def _second(path, first):
    """`first`'s MS 4 h later with other noise and a 0.3 Jy source off centre."""
    ms = Path(shutil.copytree(first, path))
    rng = np.random.default_rng(135)
    c = _cols(first)
    data = c["DATA"].copy()
    uvw = c["UVW"]
    freq = 1.4e9
    l, m = 2e-4, -1e-4
    phase = 2j * np.pi * (uvw[:, 0] * l + uvw[:, 1] * m) * freq / 299792458.0
    data[..., 0] += 0.3 * np.exp(phase)[:, None]
    data[..., 3] += 0.3 * np.exp(phase)[:, None]
    data += 0.01 * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
        t.putcol("TIME", c["TIME"] + 4 * 3600.0)
        flag = c["FLAG"].copy()
        flag[::7, :2] = True
        t.putcol("FLAG", flag)
    return ms


def _concat(path, parts):
    """One MS holding the rows of `parts` in order (subtables of the first)."""
    ms = Path(shutil.copytree(parts[0], path))
    cols = [_cols(p) for p in parts]
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.addrows(sum(len(c["TIME"]) for c in cols[1:]))
        for name in cols[0]:
            t.putcol(name, np.concatenate([c[name] for c in cols]))
    return ms


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("multims")
    a = g8.tiny_ms(tmp / "a.ms")
    b = _second(tmp / "b.ms", a)
    return a, b, _concat(tmp / "ab.ms", [a, b])


def test_two_ms_image_as_their_concatenation(three, tmp_path):
    a, b, ab = three
    one = _core.gemclean_main(["-name", str(tmp_path / "one"), *OPTS,
                               "-no-update-model-required", str(ab)])  # fmt: skip
    two = _core.gemclean_main(["-name", str(tmp_path / "two"), *OPTS,
                               "-no-update-model-required", str(a), str(b)])  # fmt: skip
    alone = _core.gemclean_main(["-name", str(tmp_path / "a"), *OPTS,
                                 "-no-update-model-required", str(a)])  # fmt: skip
    assert one == 0 and two == 0 and alone == 0
    assert (tmp_path / "a-image.fits").read_bytes() != (
        tmp_path / "two-image.fits"
    ).read_bytes()
    for kind in FILES:
        x = (tmp_path / f"one-{kind}.fits").read_bytes()
        y = (tmp_path / f"two-{kind}.fits").read_bytes()
        assert x == y, kind


def test_the_model_column_is_written_to_each_ms(three, tmp_path):
    a, b, ab = [Path(shutil.copytree(p, tmp_path / p.name)) for p in three]
    assert _core.gemclean_main(["-name", str(tmp_path / "one"), *OPTS, str(ab)]) == 0
    assert (
        _core.gemclean_main(["-name", str(tmp_path / "two"), *OPTS, str(a), str(b)])
        == 0
    )
    whole = _cols(ab)["MODEL_DATA"]
    n = len(_cols(a)["TIME"])
    assert np.array_equal(_cols(a)["MODEL_DATA"], whole[:n])
    assert np.array_equal(_cols(b)["MODEL_DATA"], whole[n:])
    assert np.abs(whole).max() > 0


def test_refusals(three, tmp_path):
    a, b, _ = three
    other = Path(shutil.copytree(b, tmp_path / "moved.ms"))
    with core_ms_write.open_table(other / "FIELD", readonly=False) as t:
        t.putcol("PHASE_DIR", np.array([[[0.1, -1.0]]]))
    code = _core.gemclean_main(["-name", str(tmp_path / "x"), *OPTS,
                                "-no-update-model-required", str(a), str(other)])  # fmt: skip
    assert code == 2
    assert not (tmp_path / "x-image.fits").exists()


def _files(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize("column", [False, True])
@pytest.mark.parametrize("fault", ["w-planes", "type"])
def test_a_refused_ms_leaves_the_others_unwritten(
    three, tmp_path, capfd, column, fault
):
    """Issue #669: every MS is checked before the first is written, by
    -predict and after imaging, in either order."""
    work = tmp_path / "ms"
    work.mkdir()
    a, b = [Path(shutil.copytree(p, work / p.name)) for p in three[:2]]
    name = str(tmp_path / "m")
    images = ["-name", name, *OPTS, "-no-update-model-required"]
    assert _core.gemclean_main([*images, str(a), str(b)]) == 0
    predict = ["-predict", "-name", name, "-field", "0", "-j", "2"]
    if column:
        assert _core.gemclean_main([*predict, str(a), str(b)]) == 0
        assert np.abs(_cols(a)["MODEL_DATA"]).max() > 0
    if fault == "w-planes":
        with core_ms_write.open_table(b, readonly=False) as t:
            uvw = t.getcol("UVW")
            uvw[-1, 2] = 1e14
            t.putcol("UVW", uvw)
        predict += ["-model-column", "MODEL_DATA"]
        want = "too many w planes"
    else:
        # A column of `b` that cannot hold a model; `a` has no such column.
        with core_ms_write.open_table(b, readonly=False) as t:
            desc = core_ms_write.makearrcoldesc("OTHER", 0.0, shape=[4], ndim=1)
            t.addcols(desc)
        predict += ["-model-column", "OTHER"]
        want = "not a complex array column"
    before = _files(work)
    for order in ([a, b], [b, a]):
        capfd.readouterr()
        assert _core.gemclean_main([*predict, *map(str, order)]) == 2
        error = capfd.readouterr().err
        assert want in error and "b.ms" in error
        assert _files(work) == before
    if fault == "type":
        imaging = ["-name", name, *OPTS, "-model-column", "OTHER"]
        assert _core.gemclean_main([*imaging, str(a), str(b)]) == 2
        assert want in capfd.readouterr().err
        assert _files(work) == before


PREDICT = ["-predict", "-field", "0", "-j", "2"]
SHAPE = (g8.NCHAN, 4)  # a model cell, NumPy order


@pytest.fixture(scope="module")
def modelled(three, tmp_path_factory):
    """The first two MSs, the prefix of their model images, and the model
    column a prediction gives each."""
    tmp = tmp_path_factory.mktemp("modelled")
    a, b = [Path(shutil.copytree(p, tmp / p.name)) for p in three[:2]]
    name = str(tmp / "m")
    images = ["-name", name, *OPTS, "-no-update-model-required"]
    assert _core.gemclean_main([*images, str(a), str(b)]) == 0
    done = [Path(shutil.copytree(p, tmp / f"done-{p.name}")) for p in (a, b)]
    assert _core.gemclean_main([*PREDICT, "-name", name, *map(str, done)]) == 0
    return a, b, name, [_cols(p)["MODEL_DATA"] for p in done]


def _copies(modelled, tmp_path):
    work = tmp_path / "ms"
    work.mkdir()
    return work, *[Path(shutil.copytree(p, work / p.name)) for p in modelled[:2]]


def _refused(work, argv, sets, want, capfd):
    """gemclean refuses `sets` in either order, naming the last, and changes
    no file."""
    before = _files(work)
    for order in (sets, sets[::-1]):
        capfd.readouterr()
        assert _core.gemclean_main([*argv, *map(str, order)]) == 2
        error = capfd.readouterr().err
        assert want in error and sets[-1].name in error, error
        assert _files(work) == before


def _rebuild(ms, manager=None, cells=None, rows=None, no_uvw=None):
    """`ms` with its main table made anew: its first `rows` rows, a
    MODEL_DATA of variable shape in `manager` holding `cells` (None: a row
    without an array), and no UVW in row `no_uvw`. The manager "Direct" is an
    IncrementalStMan with cells of fixed shape in its buckets, of which one
    has no room for two. "Mixed" has larger buckets, shared with a column AUX
    whose arrays are in another file. "Scalar" is the IncrementalStMan of
    FIELD_ID alone, without a MODEL_DATA."""
    cols = _cols(ms)
    if rows is not None:
        cols = {n: v[:rows] for n, v in cols.items()}
    descs = [
        core_ms_write.makescacoldesc(n, v.dtype.type(0).item())
        if v.ndim == 1
        else core_ms_write.makearrcoldesc("UVW", 0.0, ndim=1, valuetype="double")
        if n == "UVW" and no_uvw is not None
        else core_ms_write.makearrcoldesc(
            n, v.dtype.type(0).item(), shape=v.shape[1:], valuetype=TYPES[v.dtype.name]
        )
        for n, v in cols.items()
    ]
    dminfo = None
    if manager == "Scalar":
        scalar = {"TYPE": "IncrementalStMan", "NAME": "ISM", "COLUMNS": ["FIELD_ID"]}
        dminfo = {"*1": {**scalar, "SPEC": {}}}
    elif manager:
        direct = manager in ("Direct", "Mixed")
        shape = {"shape": SHAPE, "options": 5} if direct else {"ndim": 2}
        descs.append(
            core_ms_write.makearrcoldesc("MODEL_DATA", 0j, valuetype="complex", **shape)
        )
        tile = [4, 8, 64] if manager == "TiledShapeStMan" else [4, 8]
        spec = {"DEFAULTTILESHAPE": tile} if manager.startswith("Tiled") else {}
        columns = ["MODEL_DATA"]
        if manager == "Mixed":
            descs.append(core_ms_write.makearrcoldesc("AUX", 0.0, shape=[3]))
            columns.append("AUX")
        if direct:
            cell = 8 * int(np.prod(SHAPE))
            spec = {"BUCKETSIZE": cell * (2 if manager == "Direct" else 16)}
            manager = "IncrementalStMan"
        dminfo = {
            "*1": {
                "TYPE": manager,
                "NAME": "TiledModel",
                "COLUMNS": columns,
                "SPEC": spec,
            }
        }
    new = ms.with_name("new")
    nrow = len(cols["TIME"])
    with core_ms_write.create_table(new, descs, nrow=nrow, dminfo=dminfo) as t:
        for n, v in cols.items():
            if n == "UVW" and no_uvw is not None:
                for row in set(range(nrow)) - {no_uvw}:
                    t.putcell(n, row, v[row])
            elif nrow:
                t.putcol(n, v)
        if dminfo and "AUX" in dminfo["*1"]["COLUMNS"]:
            t.putcell("AUX", 0, np.ones(3))  # the later rows share it
        for row, cell in enumerate(cells or ()):
            if cell is not None:
                t.putcell("MODEL_DATA", row, cell)
    for old in ms.glob("table.*"):
        old.unlink()
    for part in new.iterdir():
        part.rename(ms / part.name)
    new.rmdir()


TYPES = {
    "float64": "double", "float32": "float", "complex64": "complex",
    "int32": "int", "bool": "boolean",
}  # fmt: skip


@pytest.mark.parametrize(
    "manager", ["", "StandardStMan", "TiledShapeStMan", "TiledColumnStMan"]
)
@pytest.mark.parametrize("shape", [SHAPE[::-1], (32,)])
def test_a_column_of_other_cells_as_large_is_refused(
    modelled, tmp_path, capfd, manager, shape
):
    """Issue #669: as many bytes per cell is not the model's cell shape."""
    work, a, b = _copies(modelled, tmp_path)
    with core_ms_write.open_table(b, readonly=False) as t:
        desc = core_ms_write.makearrcoldesc(
            "MODEL_DATA", 0j, shape=shape, valuetype="complex"
        )
        tile = {"DEFAULTTILESHAPE": [*shape[::-1], 64]}
        spec = tile if manager.startswith("Tiled") else {}
        dminfo = {"TYPE": manager, "NAME": "TiledModel", "SPEC": spec}
        t.addcols(desc, dminfo if manager else None)
        t.putcol("MODEL_DATA", np.ones((g8.NROW, *shape), np.complex64))
    argv = [*PREDICT, "-name", modelled[2]]
    _refused(work, argv, [a, b], "4 correlations × 8 channels", capfd)
    before = _files(work)
    imaging = ["-name", str(tmp_path / "i"), *OPTS, str(a), str(b)]
    assert _core.gemclean_main(imaging) == 2
    assert _files(work) == before


@pytest.mark.parametrize("fault", ["none", "shape", "unset", "all"])
@pytest.mark.parametrize(
    "manager",
    ["StandardStMan", "IncrementalStMan", "TiledShapeStMan", "TiledCellStMan"],
)
def test_every_row_of_a_variable_shape_column_is_checked(
    modelled, tmp_path, capfd, manager, fault
):
    """Issue #669: a prediction writes every MS whole or changes none,
    whatever cells the later rows hold."""
    _, _, name, want = modelled
    work, a, b = _copies(modelled, tmp_path)
    old = np.full(SHAPE, 7 - 2j, np.complex64)
    cells = [old] * g8.NROW
    if fault == "all":
        cells = [old.T] * g8.NROW
    elif fault != "none":
        cells[58] = old.T if fault == "shape" else None
    _rebuild(b, manager, cells)
    part = [*PREDICT, "-name", name, "-channel-range", "2", "5"]
    if manager == "IncrementalStMan" and fault == "unset":
        fault = "none"  # a row takes the value of the row before
    if fault != "none":
        # Channels that keep their values: every row is read first.
        _refused(work, part, [a, b], "MODEL_DATA", capfd)
    argv = [*PREDICT, "-name", name]
    if manager == "TiledShapeStMan" and fault in ("shape", "all"):
        _refused(work, argv, [a, b], "cannot change shape", capfd)
        return
    # The other managers give a row the model's shape.
    assert _core.gemclean_main([*argv, str(a), str(b)]) == 0
    for ms, model in zip((a, b), want, strict=True):
        assert np.array_equal(_cols(ms)["MODEL_DATA"], model)
    if fault == "none":
        assert _core.gemclean_main([*part, str(b)]) == 0


@pytest.mark.parametrize("fault", ["name", "rows"])
def test_a_column_that_cannot_be_added_is_refused(modelled, tmp_path, capfd, fault):
    """Issue #669: its data manager's name is taken, or the MS has no rows."""
    work, a, b = _copies(modelled, tmp_path)
    if fault == "name":
        with core_ms_write.open_table(b, readonly=False) as t:
            desc = core_ms_write.makearrcoldesc("OTHER", 0.0, shape=[4])
            spec = {"DEFAULTTILESHAPE": [4, 64]}
            t.addcols(
                desc, {"TYPE": "TiledShapeStMan", "NAME": "TiledModel", "SPEC": spec}
            )
        want = "TiledModel is already used"
    else:
        _rebuild(b, rows=0)
        want = "1 to 2^31-1 rows"
    _refused(work, [*PREDICT, "-name", modelled[2]], [a, b], want, capfd)


def test_an_impossible_scale_is_refused(three, tmp_path, capfd):
    a = Path(shutil.copytree(three[0], tmp_path / "ms" / "a.ms"))
    name = str(tmp_path / "m")
    images = ["-name", name, *OPTS, "-no-update-model-required", str(a)]
    assert _core.gemclean_main(images) == 0
    before = _files(tmp_path / "ms")
    for scale in ("inf", "nan", "-1asec", "0", "0asec", "-0", "1e-323asec"):
        capfd.readouterr()
        predict = ["-predict", "-name", name, "-field", "0", "-scale", scale, str(a)]
        assert _core.gemclean_main(predict) == 2
        assert "-scale must be positive and finite" in capfd.readouterr().err
    capfd.readouterr()
    predict = ["-predict", "-name", name, "-field", "0", "-size", "0", "0", str(a)]
    assert _core.gemclean_main(predict) == 2
    assert "-size must be an even number" in capfd.readouterr().err
    assert _files(tmp_path / "ms") == before


@pytest.mark.parametrize("selected", [False, True])
def test_only_the_uvw_of_selected_rows_is_read(modelled, tmp_path, capfd, selected):
    """Issue #669: the check and the write read the same rows, so a row of
    another field without a UVW stops neither."""
    _, _, name, want = modelled
    work, a, b = _copies(modelled, tmp_path)
    row = g8.NROW - 2
    with core_ms_write.open_table(b, readonly=False) as t:
        field = t.getcol("FIELD_ID")
        field[row - 1 : row + 1] = 0 if selected else 1
        t.putcol("FIELD_ID", field)
    _rebuild(b, no_uvw=row)
    argv = [*PREDICT, "-name", name]
    if selected:
        _refused(work, argv, [a, b], "UVW", capfd)
        return
    assert _core.gemclean_main([*argv, str(a), str(b)]) == 0
    assert np.array_equal(_cols(a)["MODEL_DATA"], want[0])
    with core_ms_write.open_table(b) as t:
        got = t.getcol("MODEL_DATA")
    kept = np.r_[: row - 1, row + 1]
    assert np.array_equal(got[kept], want[1][kept])
    assert not got[row - 1 : row + 1].any()


@pytest.mark.parametrize("part", [[], ["-channel-range", "2", "5"]])
def test_a_model_without_room_in_its_buckets_is_refused(
    modelled, tmp_path, capfd, part
):
    """Issues #669 and #676: the check tries the puts in memory first."""
    work, a, b = _copies(modelled, tmp_path)
    _rebuild(b, "Direct", [np.zeros(SHAPE, np.complex64)] * g8.NROW)
    argv = [*PREDICT, *part, "-name", modelled[2]]
    _refused(work, argv, [a, b], "does not fit its bucket", capfd)


def test_a_model_in_buckets_shared_with_an_array_column(modelled, tmp_path):
    """The puts tried first may split a bucket that points to other arrays."""
    _, a, b = _copies(modelled, tmp_path)
    _rebuild(b, "Mixed", [np.zeros(SHAPE, np.complex64)] * g8.NROW)
    argv = [*PREDICT, "-name", modelled[2]]
    assert _core.gemclean_main([*argv, str(a), str(b)]) == 0
    got = _cols(b)
    assert np.array_equal(got["MODEL_DATA"], modelled[3][1])
    assert (got["AUX"] == 1).all()


def _enforced(tmp_path):
    """Whether a read-only file refuses this user (not root)."""
    probe = tmp_path / "probe"
    probe.touch()
    probe.chmod(0o444)
    try:
        probe.open("r+b").close()
    except PermissionError:
        return True
    finally:
        probe.chmod(0o644)
        probe.unlink()
    return False


@pytest.mark.parametrize(
    "manager",
    [
        "", "StandardStMan", "IncrementalStMan", "Direct", "TiledShapeStMan",
        "TiledCellStMan", "resized", "Scalar", "no rows selected",
    ],
)  # fmt: skip
def test_a_read_only_file_stops_every_ms_or_none(modelled, tmp_path, capfd, manager):
    """Issue #669: with a main table's directory or any one of its files
    read-only, a prediction writes every MS or changes none."""
    if not _enforced(tmp_path):
        pytest.skip("read-only files can be written by this user")
    work, a, b = _copies(modelled, tmp_path)
    if manager == "resized":
        _rebuild(b, "TiledCellStMan", [np.zeros(SHAPE[::-1], np.complex64)] * g8.NROW)
    elif manager == "Scalar":
        _rebuild(b, manager)
    elif manager == "no rows selected":
        assert _core.gemclean_main([*PREDICT, "-name", modelled[2], str(b)]) == 0
        with core_ms_write.open_table(b, readonly=False) as t:
            t.putcol("FIELD_ID", np.ones(g8.NROW, np.int32))
    elif manager == "Direct":
        _rebuild(b, manager, list(modelled[3][1]))
    elif manager:
        _rebuild(b, manager, [np.zeros(SHAPE, np.complex64)] * g8.NROW)
    argv = [*PREDICT, "-name", modelled[2]]
    before = _files(work)
    stopped = 0
    for path in [b, *sorted(b.glob("table.*"))]:
        mode = 0o555 if path == b else 0o444
        for order in ([a, b], [b, a]):
            path.chmod(mode)
            code = _core.gemclean_main([*argv, *map(str, order)])
            path.chmod(mode | 0o200)
            capfd.readouterr()
            if code == 2:
                stopped += 1
                assert _files(work) == before, path.name
                continue
            assert code == 0, path.name
            for ms, model in zip((a, b), modelled[3], strict=True):
                assert np.array_equal(_cols(ms)["MODEL_DATA"], model), path.name
            for file, data in before.items():
                (work / file).write_bytes(data)
            for file in _files(work).keys() - before.keys():
                (work / file).unlink()
    assert stopped
