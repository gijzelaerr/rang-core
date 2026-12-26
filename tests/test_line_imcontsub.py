# SPDX-License-Identifier: MIT
"""Step L12 (#214): `snel line imcontsub`, contsub 1.0.5's per-pixel
B-spline continuum: the fit equals SciPy's `splrep` (FITPACK, what contsub
calls) on the same knots, the knot rule is contsub's, the seed fixes the
jitter, a masked line is kept and a smooth continuum removed."""

import numpy as np
import pytest
from snel import core_cli, line_imcontsub

fits = pytest.importorskip("astropy.io.fits")
NCHAN, NY, NX = 400, 3, 4
F0, DF = 1.40e9, 26123.046875  # 5.5 km/s channels


def freqs():
    return F0 + DF * np.arange(NCHAN)


def test_knot_layout_is_contsubs():
    x = freqs()
    imax, interior, half = line_imcontsub.knot_layout(x, 400.0)
    dv = DF / x[-2:].mean() * 3e5 / 2 + DF / x[:2].mean() * 3e5 / 2
    assert imax == int(NCHAN / (400.0 // dv)) + 1
    assert np.array_equal(interior, np.linspace(0, NCHAN, imax, dtype=int)[1:-1])
    assert half == (NCHAN // imax) // 8


def test_basis_sums_to_one_and_fit_equals_splrep():
    interpolate = pytest.importorskip("scipy.interpolate")
    x = freqs()
    _, interior, _ = line_imcontsub.knot_layout(x, 300.0)
    t = line_imcontsub._full_knots(x, x[interior][None], 3)
    b = line_imcontsub.bspline_basis(x, t, 3)[0]
    assert np.allclose(b.sum(axis=1), 1, atol=1e-12)
    rng = np.random.default_rng(4)
    y = np.sin((x - F0) / (40 * DF)) + 0.1 * rng.standard_normal(NCHAN)
    w = (rng.random(NCHAN) > 0.2).astype(float)
    got = line_imcontsub.fit_spectra(x, y[None], w[None], 3, 300.0, jitter=False)[0]
    tck = interpolate.splrep(x, y, w=w, t=x[interior], k=3, task=-1)
    want = interpolate.splev(x, tck)
    assert np.abs(got - want).max() <= 1e-8 * np.abs(want).max()


def test_seeded_jitter_matches_splrep_per_pixel():
    interpolate = pytest.importorskip("scipy.interpolate")
    x = freqs()
    rng = np.random.default_rng(9)
    y = rng.standard_normal((5, NCHAN)).cumsum(axis=1) * 0.05
    w = np.ones((5, NCHAN))
    got = line_imcontsub.fit_spectra(x, y, w, 3, 200.0, seed=17)
    again = line_imcontsub.fit_spectra(x, y, w, 3, 200.0, seed=17)
    assert np.array_equal(got, again)
    # The jitter drawn as contsub draws it: one generator, pixel by pixel.
    _, interior, half = line_imcontsub.knot_layout(x, 200.0)
    assert half > 0
    draw = np.random.default_rng(17)
    shift = draw.integers(-half, half, size=(5, interior.size))
    for p in range(5):
        tck = interpolate.splrep(
            x, y[p], w=w[p], t=x[interior + shift[p]], k=3, task=-1
        )
        want = interpolate.splev(x, tck)
        assert np.abs(got[p] - want).max() <= 1e-8 * np.abs(want).max()


def write_cube(path, data, stokes=True):
    h = fits.Header()
    for i, (ctype, crval, cdelt) in enumerate(
        (("RA---SIN", 150.0, -1e-3), ("DEC--SIN", 2.0, 1e-3), ("FREQ", F0, DF)), start=1
    ):
        h[f"CTYPE{i}"], h[f"CRVAL{i}"], h[f"CDELT{i}"], h[f"CRPIX{i}"] = (
            ctype, crval, cdelt, 1.0)  # fmt: skip
    if stokes:
        h["CTYPE4"], h["CRVAL4"], h["CDELT4"], h["CRPIX4"] = "STOKES", 1.0, 1.0, 1.0
        data = data[None]
    fits.PrimaryHDU(data.astype(np.float32), h).writeto(path)


def test_cube_masked_line_kept_and_continuum_removed(tmp_path):
    x = freqs()
    u = (x - x.mean()) / (x.max() - x.min())
    cont = (1 + 0.5 * u - 0.8 * u**2)[:, None, None] * np.arange(
        1, NY * NX + 1
    ).reshape(NY, NX)
    profile = np.zeros(NCHAN)
    profile[190:210] = np.hanning(20)
    cube = cont + 0.3 * profile[:, None, None]
    cube[:, 0, 0] = np.nan  # a blanked pixel stays NaN
    write_cube(tmp_path / "c.fits", cube)
    mask = np.zeros_like(cube)
    mask[185:215] = 1
    write_cube(tmp_path / "m.fits", mask)
    out = line_imcontsub.subtract(tmp_path / "c.fits", mask=tmp_path / "m.fits")
    assert out["pixels"] == NX * NY and out["unfitted"] == 1
    line = fits.getdata(out["line"], memmap=False)[0]
    assert np.isnan(line[:, 0, 0]).all()
    scale = np.abs(cont).max()
    good = np.ones((NY, NX), bool)
    good[0, 0] = False
    assert np.abs(line[:, good][:185]).max() <= 1e-5 * scale
    assert (
        np.abs(line[190:210, good] - 0.3 * profile[190:210, None]).max() <= 1e-5 * scale
    )
    c = fits.getdata(out["cont"], memmap=False)
    assert c.shape == (1, NCHAN, NY, NX)
    with pytest.raises(line_imcontsub.ImContSubError, match="exists"):
        line_imcontsub.subtract(tmp_path / "c.fits")
    # fit_tol: a spectrum with more than 5 % masked is not fitted.
    out = line_imcontsub.subtract(
        tmp_path / "c.fits", mask=tmp_path / "m.fits", fit_tol=5, overwrite=True
    )
    assert out["skipped"] == NX * NY


def test_command_line_and_velocity_axis_refused(tmp_path):
    x = freqs()
    cube = np.ones((NCHAN, NY, NX)) * (1 + (x - F0) / 1e8)[:, None, None]
    write_cube(tmp_path / "c.fits", cube, stokes=False)
    core_cli.dispatch(
        ["line", "imcontsub", str(tmp_path / "c.fits"), "--segments", "300"]
    )
    line = fits.getdata(tmp_path / "c-contsub-line.fits", memmap=False)
    assert line.shape == (NCHAN, NY, NX) and np.abs(line).max() < 1e-5
    with fits.open(tmp_path / "c.fits", mode="update") as h:
        h[0].header["CTYPE3"] = "VRAD"
    with pytest.raises(SystemExit):
        core_cli.dispatch(
            ["line", "imcontsub", str(tmp_path / "c.fits"), "--overwrite"]
        )


def test_a_mask_that_leaves_the_spline_undetermined_is_reported(tmp_path, capsys):
    """#646: enough unmasked channels in number, but not where the spline
    needs them. The channels it does not fix are NaN, the spectrum is counted,
    whether or not NumPy finds its matrix singular, and the other pixels do
    not change."""
    x = freqs()
    cube = np.ones((NCHAN, NY, NX)) * (1 + (x - F0) / 1e8)[:, None, None]
    cube += 1e-3 * np.random.default_rng(3).standard_normal(cube.shape)
    cube[:80, 2, 3] = np.nan  # blank past the first knot, as for flagged edges
    write_cube(tmp_path / "c.fits", cube)
    mask = np.zeros_like(cube)
    mask[190:210] = 1
    write_cube(tmp_path / "m0.fits", mask)
    mask[150:, 0, 0] = 1  # nothing in most of the band
    mask[101:, 1, 2] = 1  # one channel past the first knot, for several functions
    write_cube(tmp_path / "m1.fits", mask)
    outs = [
        line_imcontsub.subtract(
            tmp_path / "c.fits",
            prefix=tmp_path / f"o{k}",
            mask=tmp_path / f"m{k}.fits",
            segments_kms=300.0,
        )
        for k in range(2)
    ]
    counts = [(o["skipped"], o["unfitted"], o["underdetermined"]) for o in outs]
    # The blank channels have no data to lose, so that spectrum is not counted.
    assert counts == [(0, 0, 0), (0, 0, 2)]
    assert line_imcontsub.underdetermined_warning(outs[0]) is None
    bad = np.zeros((NY, NX), bool)
    bad[0, 0] = bad[1, 2] = True
    a, b = (fits.getdata(o["cont"], memmap=False)[0] for o in outs)
    assert np.array_equal(a[:, ~bad], b[:, ~bad], equal_nan=True)
    assert np.isnan(b[-1, bad]).all()
    truth = (1 + (x - F0) / 1e8)[:, None]
    # Unmasked channels keep a continuum, within the noise of the cube.
    assert np.abs(b[:101, bad] - truth[:101]).max() < 2e-3
    assert np.abs(b[80:, 2, 3] - truth[80:, 0]).max() < 2e-3
    core_cli.dispatch(
        ["line", "imcontsub", str(tmp_path / "c.fits"), "--segments", "300"]
        + ["--mask", str(tmp_path / "m1.fits")]
    )
    streams = capsys.readouterr()
    assert "warning: in 2 of 12 spectra" in streams.out + streams.err


def test_an_extrapolated_continuum_is_warned_about(tmp_path, capsys):
    """#670: quiet without a mask, for a line mask narrower than the knot
    spacing (57 channels) and for flagged band edges; a warning for a mask of
    240 channels, whose continuum is 127 Jy off for a source of 1 Jy. The
    pixels change only with `blank_noise`."""
    x = freqs()
    truth = 1 + (x - F0) / 1e8
    cube = truth[:, None, None] * np.ones((1, NY, NX))
    cube += 1e-3 * np.random.default_rng(1).standard_normal(cube.shape)
    # The noise of the example on the issue: how far off depends on it.
    cube[:, 2, 1] = (
        truth + 1e-3 * np.random.default_rng(1).standard_normal((5, NCHAN))[4]
    )
    cube[:80, 0, 3] = np.nan
    write_cube(tmp_path / "c.fits", cube)
    mask = np.zeros_like(cube)
    mask[170:220] = 1
    mask[:, 1] = 0
    mask[:4, 2, 0] = mask[-4:, 2, 0] = 1
    write_cube(tmp_path / "narrow.fits", mask)
    mask[60:300, 2, 1] = 1
    write_cube(tmp_path / "wide.fits", mask)

    def run(name, **kwargs):
        out = line_imcontsub.subtract(
            tmp_path / "c.fits", prefix=tmp_path / "o", segments_kms=300.0,
            jitter=False, overwrite=True, **kwargs,
            mask=name and tmp_path / f"{name}.fits",
        )  # fmt: skip
        return out, fits.getdata(out["cont"], memmap=False)[0]

    for name in (None, "narrow"):
        out, narrow = run(name)
        assert out["noisy"] == out["blanked"] == 0 and out["masked_noise"] < 1
        assert line_imcontsub.warnings(out) == []
    out, wide = run("wide")
    assert (out["noisy"], out["blanked"], out["unfitted"]) == (1, 0, 0)
    assert out["masked_noise"] > 1e4
    (text,) = line_imcontsub.warnings(out)
    assert "in 1 of 12 spectra" in text and "noisier than a single channel" in text
    assert np.abs(wide[:, 2, 1] - truth).max() == pytest.approx(127, abs=1)
    others = np.ones((NY, NX), bool)
    others[2, 1] = False
    assert np.array_equal(narrow[:, others], wide[:, others], equal_nan=True)
    # Off by default, and above the limit given only.
    out, kept = run("wide", blank_noise=1e9)
    assert out["blanked"] == 0 and np.array_equal(kept, wide, equal_nan=True)
    out, blank = run("wide", blank_noise=1.0)
    assert out["blanked"] == out["unfitted"] == 1
    assert np.isnan(blank[:, 2, 1]).all()
    assert np.array_equal(blank[:, others], wide[:, others], equal_nan=True)
    assert "1 of 12 spectra are NaN" in line_imcontsub.warnings(out)[1]
    # A limit under NOISE_LIMIT blanks more than is noisy, and says so.
    out, _ = run("narrow", blank_noise=0.1)
    assert out["noisy"] == 0 < out["blanked"]
    (text,) = line_imcontsub.warnings(out)
    assert f"{out['blanked']} of 12 spectra are NaN" in text
    argv = ["line", "imcontsub", str(tmp_path / "c.fits"), "--segments", "300"]
    argv += ["--no-jitter", "--overwrite", "--mask"]
    for name, warned in (("narrow", False), ("wide", True)):
        core_cli.dispatch([*argv, str(tmp_path / f"{name}.fits")])
        streams = capsys.readouterr()
        assert ("warning" in streams.out + streams.err) is warned


@pytest.mark.parametrize(
    "order, segments, used",
    [
        (5, 3000.0, slice(41, 47)),  # the normal matrix is singular in float64
        (5, 3000.0, slice(53, 62)),  # solvable, but was off by six times the noise
    ],
)
def test_a_poorly_held_spectrum_keeps_its_good_channels(order, segments, used):
    """The channels used get FITPACK's fit, and the pixels that are solved
    with them their own bytes."""
    interpolate = pytest.importorskip("scipy.interpolate")
    x = freqs()
    y = 1 + 1e-3 * np.random.default_rng(3).standard_normal((3, NCHAN))
    w = np.zeros((3, NCHAN))
    w[1, used] = 1
    w[[0, 2]] = 1
    got = line_imcontsub.fit_spectra(x, y, w, order, segments, jitter=False)
    rest = line_imcontsub.fit_spectra(
        x, y[[0, 2]], w[[0, 2]], order, segments, jitter=False
    )
    assert np.array_equal(got[[0, 2]], rest)
    _, interior, _ = line_imcontsub.knot_layout(x, segments)
    tck = interpolate.splrep(x, y[1], w=w[1], t=x[interior], k=order, task=-1)
    want = interpolate.splev(x[used], tck)
    assert np.abs(got[1, used] - want).max() <= 1e-7


def test_few_channels_make_no_line():
    """Seven channels, one per knot interval: which basis functions were left
    out made the matrix singular, and 1 Jy of continuum became a line."""
    y = np.full((1, NCHAN), np.nan)
    y[:, 56::57] = 1
    got = line_imcontsub.fit_spectra(
        freqs(), y, np.isfinite(y), segments_kms=300.0, jitter=False
    )
    assert np.abs(got[0, 56::57] - 1).max() <= 1e-12


@pytest.mark.parametrize(
    "order, used",
    [
        (5, [9, 63, 158, 202, 268, 303, 308, 319, 325, 342, 347, 372]),
        (3, [40, 41, 119, 129, 134, 153, 179, 231, 286, 369]),
    ],
)
def test_as_many_channels_as_functions_leave_no_line(order, used):
    """The fit goes through every point; the matrix has a condition number of
    3.6e14 for order 5, and rounding left microjansky lines."""
    y = np.full((1, NCHAN), np.nan)
    y[0, used] = 1 + 1e-3 * np.random.default_rng(646).normal(size=len(used))
    got = line_imcontsub.fit_spectra(
        freqs(), y, np.isfinite(y), order, segments_kms=300.0, jitter=False
    )
    assert np.abs(got[0, used] - y[0, used]).max() <= 1e-13


def test_dense_knots_share_one_decomposition(monkeypatch):
    """Knots at every channel need a projection for every pixel: one per
    mask, whatever the pixels and blocks."""
    made = []
    projection = line_imcontsub._Projection

    def count(*args):
        made.append(1)
        return projection(*args)

    monkeypatch.setattr(line_imcontsub, "_Projection", count)
    y = np.random.default_rng(1).standard_normal((40, NCHAN))
    w = np.ones(y.shape)
    w[1::2, 100:110] = 0
    got = line_imcontsub.fit_spectra(freqs(), y, w, segments_kms=6.0)
    assert len(made) == 2
    monkeypatch.setattr(line_imcontsub, "MAX_SHARED", 1)
    for i in (0, 1, 39):
        alone = line_imcontsub.fit_spectra(
            freqs(), y[i : i + 1], w[i : i + 1], segments_kms=6.0
        )
        assert np.array_equal(got[i : i + 1], alone, equal_nan=True)


def test_polynomials_are_continuum_under_any_mask():
    """A polynomial up to the order is a spline on any knots: whatever the
    channels left, it is fitted exactly there, and elsewhere to the rounding
    that the predicted noise allows, or it is NaN."""
    rng = np.random.default_rng(661)
    undetermined = 0
    for trial in range(400):
        nchan = int(rng.choice([40, 100, 400]))
        order = int(rng.integers(1, 6))
        segments = float(rng.choice([6, 12, 30, 100, 300, 1000, 3000]))
        w = np.zeros((4, nchan))
        lo, hi = np.sort(rng.integers(0, nchan + 1, 2))
        w[0] = rng.random(nchan) < rng.uniform(0.01, 1)
        w[1, lo:hi] = 1  # one block
        w[2, rng.integers(nchan) :: rng.integers(2, 60)] = 1  # a comb
        w[3] = 1  # every channel, or all but one block
        w[3, lo : hi if trial % 2 else lo] = 0
        u = np.linspace(-1, 1, nchan)
        c = rng.uniform(-1, 1, (4, order + 1))
        if trial % 4 == 0:
            c[:, 1:] = 0  # a constant
        y = np.polynomial.polynomial.polyval(u, c.T)
        ((_, fit, noise),) = line_imcontsub._fit_blocks(
            F0 + DF * np.arange(nchan), 4, lambda sl: (y[sl], w[sl]),  # noqa: B023
            order, segments, trial, bool(trial % 3),
        )  # fmt: skip
        error = np.abs(fit - y)
        assert (error[w > 0] <= 1e-7).all(), (trial, order, segments)
        error = np.nan_to_num(np.where(w > 0, 0, error)).max(axis=1)
        assert (error <= 1e-7 * np.maximum(noise, 1)).all(), (trial, order, segments)
        undetermined += int(np.isnan(fit).any(axis=1).sum())
    assert 0 < undetermined < 1600


@pytest.mark.parametrize("blank", [None, -1])  # astropy reads floats with BLANK
def test_an_integer_cube_gets_floating_point_products(tmp_path, blank):
    """An integer cannot hold the NaN of an undetermined channel."""
    cube = np.full((NCHAN, NY, NX), 100, np.int16)
    write_cube(tmp_path / "c.fits", cube)
    with fits.open(tmp_path / "c.fits", mode="update") as f:
        f[0].data = cube[None]
        if blank is not None:
            f[0].header["BLANK"] = blank
    mask = np.zeros(cube.shape)
    mask[:200, 2, 1] = 1
    write_cube(tmp_path / "m.fits", mask)
    out = line_imcontsub.subtract(
        tmp_path / "c.fits", mask=tmp_path / "m.fits", segments_kms=300.0, jitter=False
    )
    assert out["underdetermined"] == 1
    for kind, value in (("cont", 100), ("line", 0)):
        header = fits.getheader(out[kind])
        data = fits.getdata(out[kind], memmap=False)[0]
        assert header["BITPIX"] == -32 and "BLANK" not in header
        assert np.isnan(data[0, 2, 1])
        good = np.isfinite(data)
        assert good[:, 0].all() and np.allclose(data[good], value, atol=1e-4)


def test_masked_noise_is_the_scatter_of_the_fit():
    """The predicted noise against the scatter of 4,000 fits to pure noise."""
    x = freqs()
    n = 4000
    y = np.random.default_rng(8).standard_normal((n, NCHAN))
    w = np.ones((n, NCHAN))
    w[:, 120:275] = 0
    blocks = list(
        line_imcontsub._fit_blocks(
            x, n, lambda sl: (y[sl], w[sl]), 3, 300.0, 0, jitter=False
        )
    )
    got = np.concatenate([fit for _, fit, _ in blocks])[:, 120:275].std(axis=0).max()
    noise = np.concatenate([v for _, _, v in blocks])
    assert np.ptp(noise) <= 1e-9 * noise[0]
    assert got == pytest.approx(noise[0], rel=0.05) and noise[0] > 1


def test_blank_noise_off_leaves_the_line_stage_hash():
    from snel import core_config

    config, errors = core_config.resolve({"version": 1})
    assert not errors and config["line"]["imcontsub"]["blank_noise"] == 0
    before = core_config.stage_hash(config, "line")

    def hashed(change):
        fit = change(dict(config["line"]["imcontsub"]))
        line = {**config["line"], "imcontsub": fit}
        return core_config.stage_hash({**config, "line": line}, "line")

    def without(fit):
        del fit["blank_noise"]
        return fit

    assert hashed(without) == before
    assert hashed(lambda fit: {**fit, "blank_noise": 3.0}) != before


def test_support_is_the_rank_of_the_basis():
    """`_support` against the rank of the used rows, for random masks: the
    number of spare functions is the rank deficiency, and a channel is lost
    when its row adds to the rank."""
    x = np.arange(24.0)
    rng = np.random.default_rng(6)
    seen = set()

    def rank(m):
        return np.linalg.matrix_rank(m, tol=1e-9) if len(m) else 0

    for order in (1, 2, 3):
        knots = np.sort(rng.choice(np.arange(1, 23), (200, 3)), axis=1).astype(float)
        b = line_imcontsub.bspline_basis(
            x, line_imcontsub._full_knots(x, knots, order), order
        )
        used = rng.random((200, 24)) < rng.uniform(0.1, 0.9, (200, 1))
        used[::3, : rng.integers(5, 15)] = False
        spare, lost = line_imcontsub._support(b, used)
        for m, u, s, gone in zip(b, used, spare, lost):
            have = rank(m[u])
            assert s.sum() == b.shape[2] - have
            kept = m[u][:, ~s]
            assert rank(kept) == kept.shape[1]
            want = [rank(np.vstack([m[u], row])) > have for row in m]
            assert gone.tolist() == want
            seen.add((bool(s.any()), bool(gone.all())))
    assert (True, False) in seen and (False, False) in seen


@pytest.mark.parametrize("order", [1, 2, 3, 5])
@pytest.mark.parametrize("nchan,segments", [(64, 1000.0), (512, 1000.0), (700, 300.0)])
def test_local_basis_is_the_dense_basis_bit_for_bit(order, nchan, segments):
    # #547 (research/line-precision-547.md): the order + 1 non-zero
    # functions per channel, scattered, equal the full recursion's bits.
    x = 1.4e9 + 1e5 * np.arange(nchan)
    _, interior, half = line_imcontsub.knot_layout(x, segments)
    rng = np.random.default_rng(order * nchan)
    shift = rng.integers(-half, half, size=(37, interior.size)) if half else 0
    knots = line_imcontsub._full_knots(x, x[interior[None, :] + shift], order)
    got = line_imcontsub.bspline_basis(x, knots, order)
    want = line_imcontsub._bspline_basis_dense(x, knots, order)
    assert got.shape == want.shape
    assert np.array_equal(got.view(np.int64), want.view(np.int64))


def test_boxcar_f64_off_leaves_the_line_stage_hash():
    # #547: a key added at its default must not change a finished stage's hash.
    from snel import core_config

    config, errors = core_config.resolve({"version": 1})
    assert not errors and config["line"]["mask"]["boxcar_f64"] is False
    before = core_config.stage_hash(config, "line")
    legacy = {
        **config,
        "line": {**config["line"], "mask": dict(config["line"]["mask"])},
    }
    del legacy["line"]["mask"]["boxcar_f64"]
    assert core_config.stage_hash(legacy, "line") == before
    on = {
        **config,
        "line": {
            **config["line"],
            "mask": {**config["line"]["mask"], "boxcar_f64": True},
        },
    }
    assert core_config.stage_hash(on, "line") != before
