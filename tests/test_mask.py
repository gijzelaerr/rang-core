# SPDX-License-Identifier: MIT
"""`rang.mask` (research/breizorro-mask.md): breizorro's clean mask inside
rang. The kernels against hand-made cases and, where scipy is installed,
against the scipy calls breizorro 0.2.0 makes; `rang-core mask`; and selfcal's
`cleanmask_method: breizorro` with a stand-in gemclean. The comparison with
breizorro itself (the same pixels on a real image) is in the note: breizorro
is not a test dependency.
"""

import importlib.util
import json
import textwrap
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from rang import core_cli, core_config, mask

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_c5b_selfcal_masks", ROOT / "tests/test_c5b_selfcal_masks.py"
)
c5b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c5b)


def _brute_minimum(x, size):
    before = size // 2
    padded = np.pad(x, ((before, size - 1 - before),) * 2, mode="symmetric")
    out = np.empty_like(x)
    for i in range(x.shape[0]):
        for j in range(x.shape[1]):
            out[i, j] = padded[i : i + size, j : j + size].min()
    return out


@pytest.mark.parametrize("size", [1, 2, 3, 4, 7, 50])
def test_the_minimum_filter_is_the_window_minimum(size):
    x = np.random.default_rng(size).normal(size=(23, 31)).astype(np.float32)
    got = mask.minimum_filter(x, size)
    assert got.dtype == np.float32
    assert np.array_equal(got, _brute_minimum(x, size))


def test_labels_are_edge_connected_in_raster_order():
    m = np.array(
        [
            [0, 1, 0, 0, 1],
            [0, 1, 0, 1, 1],
            [1, 0, 0, 0, 0],
            [1, 1, 0, 1, 0],
            [0, 1, 1, 1, 0],
        ]
    )
    labels, count = mask.label(m)
    assert count == 3
    want = np.array(
        [
            [0, 1, 0, 0, 2],
            [0, 1, 0, 2, 2],
            [3, 0, 0, 0, 0],
            [3, 3, 0, 3, 0],
            [0, 3, 3, 3, 0],
        ]
    )
    assert np.array_equal(labels, want)
    assert mask.label(np.zeros((4, 4)))[1] == 0


def test_dilate_erode_fill_and_minimum_size():
    m = np.zeros((9, 9), bool)
    m[4, 4] = True
    grown = mask.dilate(m, 2)
    yy, xx = np.ogrid[:9, :9]
    assert np.array_equal(grown, (yy - 4) ** 2 + (xx - 4) ** 2 <= 4)
    assert np.array_equal(mask.erode(grown, 1), (np.abs(yy - 4) + np.abs(xx - 4)) <= 1)
    assert not mask.erode(np.ones((3, 3), bool), 2).any()  # outside is false
    ring = np.zeros((7, 7), bool)
    ring[1:6, 1:6] = True
    ring[2:5, 2:5] = False
    filled = mask.fill_holes(ring)
    assert filled[3, 3] and filled.sum() == 25
    ring[1, 3] = False  # the hole is now open to the outside
    assert np.array_equal(mask.fill_holes(ring), ring)
    two = np.zeros((6, 6), bool)
    two[0, 0] = True
    two[3:5, 3:5] = True
    assert mask.islands_at_least(two, 4).sum() == 4
    assert mask.islands_at_least(two, 5).sum() == 0


def test_against_the_scipy_calls_breizorro_makes():
    nd = pytest.importorskip("scipy.ndimage")
    rng = np.random.default_rng(7)
    for shape in [(40, 57), (64, 64)]:
        x = rng.normal(size=shape).astype(np.float32)
        for size in (3, 31, 50):
            assert np.array_equal(
                mask.minimum_filter(x, size), nd.minimum_filter(x, (size, size))
            )
        for fraction in (0.05, 0.4, 0.9):
            b = rng.random(shape) < fraction
            labels, count = mask.label(b)
            want, n = nd.label(b)
            assert count == n and np.array_equal(labels, want)
            assert np.array_equal(mask.fill_holes(b), nd.binary_fill_holes(b))
            assert np.array_equal(mask.erode(b, 2), nd.binary_erosion(b, iterations=2))
            for r in (1, 3):
                rr = np.arange(-r, r + 1)
                disc = np.sqrt(rr[:, None] ** 2 + rr[None, :] ** 2) <= r
                assert np.array_equal(
                    mask.dilate(b, r), nd.binary_dilation(b, structure=disc)
                )


def _image(n=96):
    """Unit noise with a point and a ring (a hole to fill), and a blank."""
    image = np.random.default_rng(3).normal(size=(n, n)).astype(np.float32)
    image[20, 30] += 60.0
    yy, xx = np.ogrid[:n, :n]
    r = np.hypot(yy - 60, xx - 60)
    image[(r > 6) & (r < 10)] += 40.0
    image[5, 5] = np.nan
    return image


def test_the_mask_of_an_image():
    image = _image()
    info = {}
    m = mask.make_mask(image, 6.5, 50, info=info)
    assert m.dtype == bool and m[20, 30] and not m[60, 60]
    assert not m[5, 5]  # blanked
    assert not (m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any())
    assert 0.5 < info["median_noise"] < 2.0  # the noise is one
    filled = mask.make_mask(image, 6.5, 50, dilate_radius=1, fill=True)
    assert filled[60, 60] and filled.sum() > m.sum()
    numbered = mask.make_mask(image, number_islands=True, info=info)
    assert numbered.dtype == np.int32 and info["islands"] == numbered.max() == 2
    one = mask.make_mask(mask=numbered, remove_islands=[1])
    assert one.dtype == np.int32 and set(np.unique(one)) == {0, 2}
    assert (
        mask.make_mask(mask=numbered, extract_islands=[1], make_binary=True).sum() == 1
    )
    assert np.array_equal(mask.make_mask(mask=m, invert=True), ~m)
    with pytest.raises(ValueError):
        mask.make_mask(image, mask=m)


def _write(path, image):
    header = fits.Header()
    header["CTYPE1"], header["CTYPE2"] = "RA---SIN", "DEC--SIN"
    header["CRVAL1"], header["CRVAL2"] = 30.0, -40.0
    header["CRPIX1"] = header["CRPIX2"] = image.shape[0] // 2 + 1
    header["CDELT1"], header["CDELT2"] = -2.0 / 3600, 2.0 / 3600
    header["CUNIT1"] = header["CUNIT2"] = "deg"
    header["BUNIT"] = "Jy/beam"
    fits.PrimaryHDU(image[None, None], header).writeto(path)


def test_the_command_writes_one_plane(tmp_path, capsys):
    image = tmp_path / "x-image.fits"
    _write(image, _image())
    core_cli.dispatch(["mask", str(image), "--dilate", "1", "--fill-holes"])
    record = json.loads(capsys.readouterr().out)
    out = tmp_path / "x-image.mask.fits"
    assert record["mask"] == str(out)
    with fits.open(out) as hdus:
        data, header = hdus[0].data, hdus[0].header
    assert data.shape == (1, 1, 96, 96) and header["BUNIT"] == "mask"
    assert header["CRVAL1"] == 30.0 and data.dtype.kind == "f"
    assert record["pixels"] == int(np.count_nonzero(data)) > 0
    want = mask.make_mask(_image(), dilate_radius=1, fill=True)
    assert np.array_equal(data[0, 0] != 0, want)
    # An existing mask edited: the ring's island taken out by its coordinates.
    edited = tmp_path / "edited.fits"
    argv = ["mask", "-m", str(out), "-o", str(edited), "--number-islands"]
    core_cli.dispatch([*argv, "--remove-islands", "2"])
    assert (
        fits.getdata(edited).max() == 1
        and fits.getheader(edited)["BUNIT"] == "Source_ID"
    )
    with pytest.raises(SystemExit):
        core_cli.dispatch(["mask", str(image), "-m", str(out)])


def _resolved(text):
    raw = core_config._yaml().safe_load(textwrap.dedent(text))
    return core_config.resolve(raw)


def test_selfcal_takes_breizorro_from_image_two():
    base = c5b.BASE

    def refused(text):
        config, errors = _resolved(text)
        assert errors == []
        return {r.path: r.text for r in core_config.refusals(config, ["selfcal"])}

    got = refused(base + "selfcal: {cleanmask_method: [breizorro]}\n")
    assert "no image before" in got["selfcal.cleanmask_method[0]"]
    # Issue #127: image 1 takes the image stage's image of the same run.
    config, _ = _resolved(base + "selfcal: {cleanmask_method: [breizorro]}\n")
    assert core_config.refusals(config, ["image", "selfcal"]) == []
    ok = "selfcal: {rounds: 2, cleanmask_method: [none, breizorro], cleanmask_thr: [5]}\n"
    assert refused(base + ok) == {}
    config, _ = _resolved(base + ok)
    assert "-fits-mask" not in c5b.argv_of(config, 2)  # the stage sets it
    assert config["selfcal"]["cleanmask_boxsize"] == 50


def _real_image_gemclean(tmp_path):
    """The stand-in gemclean, its restored image a real FITS image."""
    gem = c5b.fake_gemclean(tmp_path)
    # The stand-in's restored image: a real FITS image this time.
    restored = tmp_path / "restored.fits"
    _write(restored, _image(32) * 1e-3)
    script = tmp_path / "fake-gemclean.py"
    text = script.read_text(encoding="utf-8").replace(
        "open(name + '-image.fits', 'w').write('fake\\n')",
        f"shutil.copy({str(restored)!r}, name + '-image.fits')",
    )
    assert "restored.fits" in text
    script.write_text(text, encoding="utf-8")
    return gem


def test_the_stage_masks_each_image_from_the_one_before(tmp_path):
    ms, _, _ = c5b.c5.make_ms(tmp_path / "x.ms", "pa")
    gem = _real_image_gemclean(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text(
        textwrap.dedent(
            f"""\
            version: 1
            fields: {{target: [TGT]}}
            image: {{gemclean: '{gem.as_posix()}', size: 32, scale: 2asec, mgain: 0.9}}
            selfcal:
              rounds: 2
              terms: [{{type: Sp, solint: 3}}, {{type: Sa, solint: 3}}]
              refant: m001
              input_column: DATA
              cleanmask_method: [wsclean, breizorro]
              cleanmask_thr: [10, 5]
              cleanmask_boxsize: 8
              cleanmask_dilate: 1
            """
        ),
        encoding="utf-8",
    )
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    run = Path(str(ms) + ".rang-run")
    summary = json.loads((run / "selfcal" / "summary.json").read_text())
    (field,) = summary["fields"]
    one, two = (r["image"] for r in field["rounds"])
    final = field["final_image"]
    assert one["fits_mask"] is None and "breizorro" not in one
    for image in (two, final):
        made = Path(image["fits_mask"])
        assert made.name == "breizorro-mask.fits" and made.is_file()
        assert image["argv"][image["argv"].index("-fits-mask") + 1] == str(made)
        assert "-auto-mask" not in image["argv"]
        record = image["breizorro"]
        assert record["threshold"] == 5.0 and record["boxsize"] == 8
        assert made.name in image["files"]
    assert Path(two["breizorro"]["source"]).parent.name == "round-1"
    assert Path(final["breizorro"]["source"]).parent.name == "round-2"
    want = mask.make_mask(_image(32) * 1e-3, 5.0, 8, dilate_radius=1)
    assert np.array_equal(fits.getdata(two["fits_mask"]).squeeze() != 0, want)


def test_image_one_masks_from_the_image_stage_image(tmp_path, capsys):
    """Issue #127: `cleanmask_method: [breizorro]` in a run whose image
    stage runs first masks image 1 from that stage's image; without it the
    stage refuses before writing (exit 2)."""
    ms, _, _ = c5b.c5.make_ms(tmp_path / "x.ms", "pa")
    gem = _real_image_gemclean(tmp_path)
    text = textwrap.dedent(
        f"""\
        version: 1
        fields: {{target: [TGT]}}
        image: {{gemclean: '{gem.as_posix()}', size: 32, scale: 2asec, mgain: 0.9}}
        selfcal:
          rounds: 1
          terms: [{{type: Sp, solint: 3}}]
          refant: m001
          input_column: DATA
          cleanmask_method: [breizorro]
          cleanmask_thr: [5]
          cleanmask_boxsize: 8
        """
    )
    config = tmp_path / "config.yaml"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        core_cli.dispatch(["selfcal", str(config), str(ms)])
    assert exc.value.code == 2
    assert "add image to run.stages" in capsys.readouterr().err
    run = Path(str(ms) + ".rang-run")
    assert not (run / "selfcal").exists()
    config.write_text(text + "run: {stages: [image, selfcal]}\n", encoding="utf-8")
    core_cli.dispatch(["run", str(config), str(ms)])
    image = json.loads((run / "image" / "summary.json").read_text())
    (record,) = image["images"]
    imaged = Path(record["argv"][record["argv"].index("-name") + 1])
    summary = json.loads((run / "selfcal" / "summary.json").read_text())
    (field,) = summary["fields"]
    (one,) = (r["image"] for r in field["rounds"])
    made = Path(one["fits_mask"])
    assert made.name == "breizorro-mask.fits" and made.parent.name == "round-1"
    assert one["argv"][one["argv"].index("-fits-mask") + 1] == str(made)
    assert Path(one["breizorro"]["source"]).parent == imaged.parent
    assert "reused_from" not in one  # a masked image is made, not copied
    want = mask.make_mask(_image(32) * 1e-3, 5.0, 8)
    assert np.array_equal(fits.getdata(made).squeeze() != 0, want)
