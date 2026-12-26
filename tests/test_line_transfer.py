# SPDX-License-Identifier: MIT
"""Step L4 (#200): `snel line transfer-model`, the continuum model at
the line MS's native channels, against the L-0 rules of
research/l1-line-gate.md: `groups` equals `snel image`'s write bit for
bit; `polynomial` gives a point source's spectrum S(ν) at every channel
(|V| within 1e-5 of S, phase linear in ν) and equals a one-image predict of
the polynomial evaluated at the channel."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import (
    core_cli,
    core_model,
    core_ms,
    core_ms_write,
    core_writeback,
    line_transfer,
)

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_g6_model", ROOT / "tests" / "test_g6_model.py"
)
g6 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g6)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

N = 64
SCALE = 2.0 / 3600


def write_model(path, image, freq_hz=None):
    """g6's model image, with a FREQ third axis at `freq_hz` when given."""
    from astropy.io import fits

    g6.write_fits(path, image, SCALE, g6.CENTRE)
    if freq_hz is not None:
        with fits.open(path, mode="update") as h:
            h[0].header["CTYPE3"] = "FREQ"
            h[0].header["CRVAL3"] = float(freq_hz)
            h[0].header["CDELT3"] = 1e5
            h[0].header["CRPIX3"] = 1.0


def target(ms):
    rows = core_model.selected_rows(ms, 0)
    with core_ms.open_table(ms) as t:
        return t.getcol("MODEL_DATA")[rows]


def spectrum(freq, ref):
    return 1.0 + 300.0 * (freq / ref - 1.0) - 2e4 * (freq / ref - 1.0) ** 2


def three_images(tmp_path, ms, offset=(0, 0)):
    freq, _, _ = core_model.band(ms, 0)
    picks = freq[[0, 3, 7]]
    ref = float(np.mean(picks))
    for k, f in enumerate(picks):
        image = np.zeros((N, N))
        image[N // 2 + offset[0], N // 2 + offset[1]] = spectrum(f, ref)
        write_model(tmp_path / f"m-{k:04d}-model.fits", image, f)
    return freq, ref


def test_groups_equal_the_image_write(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    three_images(tmp_path, ms, offset=(1, -1))
    other = tmp_path / "y.ms"
    shutil.copytree(ms, other)
    s = line_transfer.transfer(ms, tmp_path / "m", 0, channels_out=3)
    core_model.write_model_data(other, tmp_path / "m", 0, channels_out=3, stage="t")
    assert s["mode"] == "groups"
    with core_ms.open_table(ms) as a, core_ms.open_table(other) as b:
        assert a.getcol("MODEL_DATA").tobytes() == b.getcol("MODEL_DATA").tobytes()


@pytest.mark.parametrize("spectral_pol", [None, 2])
@pytest.mark.parametrize("fails_at", [1, 2])  # the model, the autocorrelations
def test_a_transfer_that_stops_leaves_the_model_refused(
    tmp_path, monkeypatch, spectral_pol, fails_at
):
    """#646: half a new model over an old one is not read as a model."""
    ms = g6.make_ms(tmp_path / "x.ms")
    three_images(tmp_path, ms)
    with core_writeback.WriteBack(ms) as w:
        w.ensure_column("MODEL_DATA")  # an existing column, unity everywhere
        a2 = np.array(w.read("ANTENNA2", 0, w.nrows))
        a2[:2] = w.read("ANTENNA1", 0, 2)
        w.write("ANTENNA2", 0, a2)
    args = (ms, tmp_path / "m", 0)
    kwargs = {"channels_out": 3, "spectral_pol": spectral_pol}
    putcol, calls = core_ms_write.Table.putcol, []

    def failing(self, name, *put):
        calls.append(name)
        if len(calls) == fails_at:
            raise OSError("disk full")
        putcol(self, name, *put)

    with monkeypatch.context() as m:
        m.setattr(core_ms_write.Table, "putcol", failing)
        with pytest.raises(OSError, match="disk full"):
            line_transfer.transfer(*args, **kwargs)
    assert set(calls) == {"MODEL_DATA"} and len(calls) == fails_at
    with pytest.raises(core_writeback.IncompleteColumn):
        target(ms)
    assert line_transfer.transfer(*args, **kwargs)["autocorrelations_zeroed"] == 2
    assert target(ms).any()


def test_polynomial_gives_the_spectrum_at_every_channel(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    freq, ref = three_images(tmp_path, ms)
    s = line_transfer.transfer(ms, tmp_path / "m", 0, channels_out=3, spectral_pol=2)
    assert s["mode"] == "polynomial" and s["rows_written"] == s["rows_selected"] == 40
    m = target(ms)
    want = spectrum(freq, ref)
    assert np.abs(m[..., 0] - want[None, :]).max() <= 1e-5 * want.max()
    assert np.array_equal(m[..., 0], m[..., 3]) and not m[..., 1:3].any()
    # Degree 1 through three points of a parabola: the least-squares line.
    other = tmp_path / "y.ms"
    shutil.copytree(ms, other)
    line_transfer.transfer(other, tmp_path / "m", 0, channels_out=3, spectral_pol=1)
    assert np.abs(target(other)[..., 0] - want[None, :]).max() > 1e-3


def test_off_centre_amplitude_and_phase(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    freq, ref = three_images(tmp_path, ms, offset=(1, 1))
    line_transfer.transfer(ms, tmp_path / "m", 0, channels_out=3, spectral_pol=2)
    m = target(ms)[..., 0].astype(np.complex128)
    want = spectrum(freq, ref)
    assert np.abs(np.abs(m) - want[None, :]).max() <= 1e-5 * want.max()
    # phase(ν) = 2π ν τ per row: phase / ν the same at every channel.
    per_hz = np.angle(m) / freq[None, :]
    assert np.abs(np.angle(m)).max() < 3.0
    spread = np.abs(per_hz - per_hz[:, :1]) * freq[None, :]
    assert spread.max() <= 1e-4


def test_polynomial_equals_a_predict_of_the_evaluated_image(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    rng = np.random.default_rng(4)
    freq, _ = core_model.band(ms, 0)[0], None
    picks = freq[[0, 3, 7]]
    images = []
    for k, f in enumerate(picks):
        image = np.zeros((N, N))
        image[rng.integers(20, 44, 6), rng.integers(20, 44, 6)] = rng.uniform(0.5, 2, 6)
        images.append(image)
        write_model(tmp_path / f"m-{k:04d}-model.fits", image, f)
    line_transfer.transfer(ms, tmp_path / "m", 0, channels_out=3, spectral_pol=2)
    got = target(ms)[..., 0]
    terms, ref = line_transfer.fit_terms(np.stack(images), picks, 2)
    for c in (1, 5):
        x = freq[c] / ref - 1
        evaluated = sum(t * x**k for k, t in enumerate(terms))
        one = tmp_path / f"c{c}.ms"
        shutil.copytree(ms, one)
        g6.write_fits(tmp_path / f"e{c}-model.fits", evaluated, SCALE, g6.CENTRE)
        core_model.write_model_data(one, tmp_path / f"e{c}", 0, stage="t")
        ref_vis = target(one)[:, c, 0]
        scale = np.abs(ref_vis).max()
        assert np.abs(got[:, c] - ref_vis).max() <= 1e-5 * scale


def test_refusals_and_command_line(tmp_path):
    ms = g6.make_ms(tmp_path / "x.ms")
    image = np.zeros((N, N))
    image[N // 2, N // 2] = 1.0
    g6.write_fits(tmp_path / "n-0000-model.fits", image, SCALE, g6.CENTRE)
    g6.write_fits(tmp_path / "n-0001-model.fits", image, SCALE, g6.CENTRE)
    with pytest.raises(line_transfer.TransferError, match="FREQ"):
        line_transfer.transfer(ms, tmp_path / "n", 0, channels_out=2, spectral_pol=1)
    three_images(tmp_path, ms)
    with pytest.raises(line_transfer.TransferError, match="order"):
        line_transfer.transfer(ms, tmp_path / "m", 0, channels_out=3, spectral_pol=3)
    s = core_cli.dispatch(
        ["line", "transfer-model", str(ms), "--name", str(tmp_path / "m"),
         "--field", "TGT", "--channels-out", "3", "--spectral-pol", "2"]
    )  # fmt: skip
    assert s["mode"] == "polynomial" and s["rows_written"] == 40


@pytest.mark.parametrize("spectral_pol", [None, 1])
def test_autocorrelation_rows_are_zero(tmp_path, spectral_pol):
    """Gate L-1 row L4 (#200): WSClean -predict leaves the field's
    autocorrelation rows at zero; an existing model column that held values
    there (a calibrator model, clearcal's unity) is zeroed there too, and
    only on that field's rows."""
    ms = g6.make_ms(tmp_path / "x.ms")
    three_images(tmp_path, ms)
    with core_ms_write.open_table(ms, readonly=False) as t:
        a1 = t.getcol("ANTENNA1")
        every_fifth = np.arange(len(a1)) % 5 == 0  # autocorrelations
        t.putcol("ANTENNA2", np.where(every_fifth, a1, t.getcol("ANTENNA2")))
        field = t.getcol("FIELD_ID")
        a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
        shape = t.getcol("DATA").shape
    from snel import core_writeback

    with core_writeback.WriteBack(ms, stage="t") as w:
        w.ensure_column(
            "MODEL_DATA", init=lambda s, n: np.ones((n, *shape[1:]), np.complex64)
        )
    s = line_transfer.transfer(
        ms, tmp_path / "m", 0, channels_out=3, spectral_pol=spectral_pol
    )
    model = g6.model_column(ms)
    autos = (a1 == a2) & (field == 0)
    assert s["autocorrelations_zeroed"] == int(autos.sum()) > 0
    assert not np.any(model[autos])
    other = field != 0
    assert np.all(model[other] == 1)  # the other field keeps its values
    assert np.any(model[(a1 != a2) & (field == 0)])


@pytest.mark.parametrize("spectral_pol", [None, 1])
def test_a_refused_prediction_leaves_the_ms_unchanged(tmp_path, spectral_pol):
    """Issue #655: nothing is written, no journal or flag backup either."""
    ms = g6.make_ms(tmp_path / "x.ms")
    three_images(tmp_path, ms)
    rows = core_model.selected_rows(ms, 0)
    with core_ms_write.open_table(ms, readonly=False) as t:
        far = t.getcol("UVW")
        far[int(rows[-1]), 2] = 1e14
        t.putcol("UVW", far)
    before = g6._files(tmp_path)  # with what lies beside the MS
    for match, epsilon in (("too many w", 1e-6), ("no appropriate", 1e-30)):
        with pytest.raises(line_transfer.TransferError, match=match):
            line_transfer.transfer(
                ms, tmp_path / "m", 0, channels_out=3, spectral_pol=spectral_pol,
                epsilon=epsilon,
            )  # fmt: skip
        assert g6._files(tmp_path) == before
