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


def test_an_infinite_scale_is_refused(three, tmp_path, capfd):
    a = Path(shutil.copytree(three[0], tmp_path / "ms" / "a.ms"))
    name = str(tmp_path / "m")
    images = ["-name", name, *OPTS, "-no-update-model-required", str(a)]
    assert _core.gemclean_main(images) == 0
    before = _files(tmp_path / "ms")
    for scale in ("inf", "nan", "-1asec"):
        capfd.readouterr()
        predict = ["-predict", "-name", name, "-field", "0", "-scale", scale, str(a)]
        assert _core.gemclean_main(predict) == 2
        assert "-scale must be positive and finite" in capfd.readouterr().err
    assert _files(tmp_path / "ms") == before
