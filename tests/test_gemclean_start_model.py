# SPDX-License-Identifier: MIT
"""GeMClean's `-start-model` and `selfcal.warm_start`
(research/selfcal-warm-start.md, section 3): a clean that starts from the
model images of an earlier run works on the residual of start + increment and
writes the sum. On a small simulated MS, on the pipeline's path (multiscale,
joined channels, a spectral fit): a shallow run continued to a threshold
against one run to that threshold; a converged model continued (nothing
added, the same model and residual); grids that differ and missing images
refused. The automatic masks are carried (`-save-masks`): the masked phase
of the continued run covers the earlier run's masks. The selfcal stage passes
`-start-model` from image 2 on, and `-save-masks`, only with
`selfcal.warm_start`."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_config, core_ms_write
from rang import core_pipeline as pipe
from rang import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tests/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


det = _load("test_gemclean_report_determinism")
p9 = _load("test_p9_selfcal_apply")

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

# The pipeline's path (`core_pipeline.gemclean_arguments` with multiscale,
# four joined channels and a spectral fit), two channels here.
PATH = [
    "-multiscale", "-channels-out", "2", "-join-channels", "-fit-spectral-pol", "2",
]  # fmt: skip
# Absolute thresholds in Jy (the residual's robust sigma at DEEP is 7.5e-4):
# an automatic threshold follows the residual it is computed on, which a
# start model changes.
SHALLOW = ["-threshold", "0.05"]
DEEP = ["-threshold", "0.002"]


def _run(ms, prefix, *options, size=128, expect=0):
    det._gemclean()
    prefix.parent.mkdir(exist_ok=True)
    argv = [
        sys.executable, "-m", "rang.gemclean", "-name", str(prefix),
        "-size", str(size), str(size), "-scale", "30asec", "-weight", "briggs", "0",
        "-niter", "20000", "-mgain", "0.8", "-j", "4", "-no-update-model-required",
        *options, str(ms),
    ]  # fmt: skip
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    text = done.stdout + done.stderr
    assert (done.returncode == 0) == (expect == 0), text
    return text


def _fits(prefix, kind):
    fits = pytest.importorskip("astropy.io.fits")
    return np.squeeze(fits.getdata(f"{prefix}-{kind}.fits")).astype(float)


def _report(prefix):
    return json.loads(Path(f"{prefix}-report.json").read_text(encoding="utf-8"))


def _sigma(x):
    return 1.4826 * np.median(np.abs(x - np.median(x)))


@pytest.fixture(scope="module")
def ms(tmp_path_factory):
    det._gemclean()
    return det.make_ms(tmp_path_factory.mktemp("start-model") / "x.ms")


@pytest.fixture(scope="module")
def deep(ms):
    """One run to the threshold on the pipeline's path."""
    prefix = ms.parent / "deep" / "img"
    _run(ms, prefix, *PATH, *DEEP)
    return prefix


def test_a_shallow_run_continued_equals_one_run_to_the_threshold(ms, deep):
    shallow = ms.parent / "shallow" / "img"
    _run(ms, shallow, *PATH, *SHALLOW)
    warm = ms.parent / "warm" / "img"
    log = _run(ms, warm, *PATH, *DEEP, "-start-model", str(shallow))
    assert "start model: 2 image(s)" in log
    # The shallow run left something to do, and the continued run did it.
    flux = {p.parent.name: _fits(p, "MFS-model").sum() for p in (shallow, deep, warm)}
    assert 0.5 * flux["deep"] < flux["shallow"] < 0.97 * flux["deep"], flux
    assert abs(flux["warm"] / flux["deep"] - 1) < 0.01, flux
    for k in range(2):
        a, b = _fits(deep, f"000{k}-model").sum(), _fits(warm, f"000{k}-model").sum()
        assert abs(b / a - 1) < 0.01, (k, a, b)
    # The residuals agree to a fraction of the residual's robust sigma
    # (measured 2026-12-06: rms 0.076, largest 0.39, sigma ratio 0.982; the
    # two runs place their components in another order).
    one, two = _fits(deep, "MFS-residual"), _fits(warm, "MFS-residual")
    sigma = _sigma(one)
    difference = np.sqrt(np.mean((two - one) ** 2)) / sigma
    assert difference < 0.10, (difference, np.abs(two - one).max() / sigma)
    assert np.abs(two - one).max() < 0.5 * sigma
    assert abs(_sigma(two) / sigma - 1) < 0.03, (_sigma(two), sigma)
    # -dirty.fits is the residual of the start model, the model is the sum.
    start, added = _fits(shallow, "MFS-residual"), _fits(warm, "MFS-dirty")
    assert np.abs(added - start).max() < 1e-3 * sigma
    report = _report(warm)
    assert report["start_model"]["prefix"] == str(shallow)
    assert report["start_model"]["flux"] == pytest.approx(flux["shallow"], rel=1e-6)
    assert report["run"]["model_flux"] == pytest.approx(flux["warm"], rel=1e-6)
    assert "start_model" not in _report(deep)


def test_a_converged_model_continued_adds_nothing(ms, deep):
    again = ms.parent / "again" / "img"
    options = [*PATH, *DEEP, "-start-model", str(deep)]
    _run(ms, again, *options)
    assert _report(again)["run"]["components"] <= 2, _report(again)["run"]
    sigma = _sigma(_fits(deep, "MFS-residual"))
    for kind in ("0000-model", "0001-model", "MFS-model"):
        a, b = _fits(deep, kind), _fits(again, kind)
        assert np.abs(b - a).max() <= 1e-3 * np.abs(a).max(), kind
    # The residual of the start model is the deep run's last residual: the
    # model is read back as it was written (an asymmetric sky).
    for kind in ("0000-residual", "0001-residual", "MFS-residual"):
        a, b = _fits(deep, kind), _fits(again, kind)
        assert np.abs(b - a).max() < 0.02 * sigma, (kind, np.abs(b - a).max() / sigma)
    # With the automatic mask, as the pipeline runs it.
    masked = ms.parent / "masked" / "img"
    _run(ms, masked, *options, "-auto-mask", "5")
    assert _report(masked)["run"]["components"] <= 2
    a, b = _fits(deep, "MFS-model"), _fits(masked, "MFS-model")
    assert np.abs(b - a).max() <= 1e-3 * np.abs(a).max()


def test_other_paths_take_a_start_model(ms):
    # One channel, Högbom: <prefix>-model.fits; the continued model is the sum.
    first = ms.parent / "single-first" / "img"
    _run(ms, first, *SHALLOW)
    second = ms.parent / "single-second" / "img"
    _run(ms, second, *DEEP, "-start-model", str(first))
    whole = ms.parent / "single-whole" / "img"
    _run(ms, whole, *DEEP)
    a, b, c = (_fits(p, "model").sum() for p in (first, second, whole))
    assert 0.5 * c < a < 0.97 * c and abs(b / c - 1) < 0.01, (a, b, c)
    assert _report(second)["start_model"]["channel_flux"] == [pytest.approx(a)]
    assert _report(second)["run"]["model_flux"] == pytest.approx(b, rel=1e-6)
    # Two channels cleaned one by one, the gridder in single precision.
    apart = ["-channels-out", "2", "-single"]
    first = ms.parent / "apart-first" / "img"
    _run(ms, first, *apart, *SHALLOW)
    second = ms.parent / "apart-second" / "img"
    _run(ms, second, *apart, *DEEP, "-start-model", str(first))
    whole = ms.parent / "apart-whole" / "img"
    _run(ms, whole, *apart, *DEEP)
    for k, channel in enumerate(_report(second)["channels"]):
        a, b, c = (_fits(p, f"000{k}-model").sum() for p in (first, second, whole))
        assert 0.5 * c < a < 0.97 * c and abs(b / c - 1) < 0.01, (k, a, b, c)
        assert channel["run"]["model_flux"] == pytest.approx(b, rel=1e-6)
    b, c = (_fits(p, "MFS-model").sum() for p in (second, whole))
    assert abs(b / c - 1) < 0.01, (b, c)


def test_a_start_model_on_another_grid_or_missing_is_refused(ms, deep):
    out = ms.parent / "refused" / "img"
    for options, size, message in (
        # Another size, another pixel scale, another number of channels.
        ([*PATH], 64, "pixels on a side, but -size 64"),
        ([*PATH, "-scale", "20asec"], 128, "asec, but -scale"),
        (
            ["-multiscale", "-channels-out", "4", "-join-channels"],
            128,
            "no model image",
        ),
        (["-multiscale"], 128, "no model image"),
    ):
        log = _run(
            ms, out, *options, "-start-model", str(deep), size=size, expect=1
        )  # fmt: skip
        assert "-start-model" in log and message in log, log
        assert not list(out.parent.glob("*.fits"))
    # Another phase centre: the same images with CRVAL1 moved by 1 arcsec.
    fits = pytest.importorskip("astropy.io.fits")
    moved = ms.parent / "moved" / "img"
    moved.parent.mkdir()
    for k in range(2):
        with fits.open(f"{deep}-000{k}-model.fits") as hdul:
            hdul[0].header["CRVAL1"] += 1 / 3600
            hdul.writeto(f"{moved}-000{k}-model.fits")
    log = _run(ms, out, *PATH, "-start-model", str(moved), expect=1)
    assert "phase centre" in log, log


# The automatic mask in Jy: phase 1 cleans everywhere to the mask's level,
# the masked phase to the threshold, with major cycles enough to get there.
# The second run's mask level is above what the first run left, so that its
# own phase 1 marks nothing at the first run's positions.
FIRST = ["-abs-auto-mask", "0.3", "-threshold", "0.05", "-auto-mask-nmiter", "20"]
SECOND = ["-abs-auto-mask", "0.06", "-threshold", "0.002", "-auto-mask-nmiter", "20"]


def _masks(prefix):
    fits = pytest.importorskip("astropy.io.fits")
    with fits.open(f"{prefix}-masks.fits") as hdul:
        return hdul[0].data.astype(bool), hdul[0].header


@pytest.fixture(scope="module")
def masked(ms):
    """A shallow run with an automatic mask that saves its masks."""
    prefix = ms.parent / "masked-first" / "img"
    log = _run(ms, prefix, *PATH, *FIRST, "-save-masks")
    assert "masks: " in log
    return prefix


def test_the_continued_run_cleans_inside_the_earlier_masks(ms, masked):
    planes, header = _masks(masked)
    assert planes.dtype == bool and planes.shape[1:] == (128, 128)
    assert header["BITPIX"] == 8 and header["NSCALES"] == planes.shape[0]
    assert header["SCALE000"] == 0.0 and planes.any()
    first = planes.any(axis=0)
    # With the masks: the masked phase covers the first run's positions.
    carried = ms.parent / "masked-carried" / "img"
    log = _run(ms, carried, *PATH, *SECOND, "-start-model", str(masked), "-save-masks")
    assert "start masks: " in log and "warning: -start-model" not in log
    assert _report(carried)["start_model"]["masks_continued"] is True
    # The masks only grow.
    grown, _ = _masks(carried)
    assert (grown | planes == grown).all() and grown.sum() >= planes.sum()
    # Without the masks file: a warning, and this run's own masks only.
    bare = ms.parent / "masked-bare" / "img"
    bare.parent.mkdir()
    for k in range(2):
        name = f"-000{k}-model.fits"
        shutil.copyfile(f"{masked}{name}", f"{bare}{name}")
    empty = ms.parent / "masked-empty" / "img"
    log = _run(ms, empty, *PATH, *SECOND, "-start-model", str(bare))
    assert "the automatic masks start empty" in log
    assert _report(empty)["start_model"]["masks_continued"] is False
    assert not Path(f"{empty}-masks.fits").exists()
    peak = {
        p.parent.name: float(np.abs(_fits(p, "MFS-residual"))[first].max())
        for p in (masked, carried, empty)
    }
    # Inside the first run's masks the carried run is at the threshold; the
    # run whose masks started empty stays where the first run left it
    # (measured 2026-12-06: 0.0466 Jy after the first run, 0.0018 carried,
    # 0.0472 with empty masks).
    assert peak["masked-carried"] < 1.05 * 0.002, peak
    assert peak["masked-empty"] > 5 * peak["masked-carried"], peak


def test_start_masks_of_another_grid_or_scale_list_are_refused(ms, masked):
    out = ms.parent / "masks-refused" / "img"
    start = ["-start-model", str(masked)]
    # Another scale list, and a run without scales.
    for options in (
        [*PATH, *SECOND, "-multiscale-scales", "0,5,12"],
        ["-channels-out", "2", "-join-channels", *SECOND],
    ):
        log = _run(ms, out, *options, *start, expect=1)
        assert "the start masks have scales" in log, log
    # Masks of another size beside models of this one.
    small = ms.parent / "masks-small" / "img"
    _run(ms, small, *PATH, *FIRST, "-save-masks", size=64)
    mixed = ms.parent / "masks-mixed" / "img"
    mixed.parent.mkdir()
    for k in range(2):
        name = f"-000{k}-model.fits"
        shutil.copyfile(f"{masked}{name}", f"{mixed}{name}")
    shutil.copyfile(f"{small}-masks.fits", f"{mixed}-masks.fits")
    log = _run(ms, out, *PATH, *SECOND, "-start-model", str(mixed), expect=1)
    assert "masks of 64 x 64 pixels, but -size 128" in log, log
    # -save-masks needs an automatic mask.
    log = _run(ms, out, *PATH, *DEEP, "-save-masks", expect=1)
    assert "-save-masks needs -auto-mask" in log, log


def test_without_the_flags_nothing_is_added(ms, deep):
    # No masks file and no start model in the report; an automatic mask
    # alone writes no masks file either.
    assert not Path(f"{deep}-masks.fits").exists()
    assert "start_model" not in _report(deep)
    plain = ms.parent / "masked-plain" / "img"
    log = _run(ms, plain, *PATH, *FIRST)
    assert "masks: " not in log and "start m" not in log
    assert not Path(f"{plain}-masks.fits").exists()
    assert "start_model" not in _report(plain)
    # Saving the masks does not change the images.
    saved = ms.parent / "masked-first" / "img"
    for kind in ("MFS-model", "MFS-residual", "0000-model", "0001-residual"):
        a = Path(f"{plain}-{kind}.fits").read_bytes()
        assert a == Path(f"{saved}-{kind}.fits").read_bytes(), kind


def test_a_plain_run_carries_its_mask(ms):
    # Högbom, joined channels: one plane, the model's nonzero pixels.
    options = ["-channels-out", "2", "-join-channels"]
    first = ms.parent / "plain-first" / "img"
    _run(ms, first, *options, *FIRST, "-save-masks")
    planes, header = _masks(first)
    assert planes.shape == (1, 128, 128) and header["SCALE000"] == 0.0
    union = (_fits(first, "0000-model") != 0) | (_fits(first, "0001-model") != 0)
    assert (planes[0] == union).all()
    second = ms.parent / "plain-second" / "img"
    log = _run(ms, second, *options, *SECOND, "-start-model", str(first), "-save-masks")
    assert "start masks: 1 plane(s)" in log
    grown, _ = _masks(second)
    assert (grown[0] | planes[0] == grown[0]).all()
    peak = float(np.abs(_fits(second, "MFS-residual"))[planes[0]].max())
    assert peak < 1.5 * 0.002, peak


def test_warm_start_is_off_by_default_and_out_of_the_hash():
    config, errors = core_config.resolve({"version": 1})
    assert not errors
    assert config["selfcal"]["warm_start"] is False
    assert core_config.HASH_DEFAULTS["selfcal"]["warm_start"] is False
    warm, errors = core_config.resolve({"version": 1, "selfcal": {"warm_start": True}})
    assert not errors
    assert core_config.stage_hash(warm, "selfcal") != core_config.stage_hash(
        config, "selfcal"
    )


def _starts(image):
    argv = image["argv"]
    return argv[argv.index("-start-model") + 1] if "-start-model" in argv else None


@pytest.mark.parametrize("warm", [False, True])
def test_the_stage_starts_images_2_on_from_the_image_before(tmp_path, warm):
    p9._extension()
    ms, _, _ = p9.c5.make_ms(tmp_path / "x.ms", "pa", noise=0.05)
    # CARACal's automatic mask (gemclean's -auto-mask) on every image.
    extra = "  cleanmask_method: [wsclean]\n  cleanmask_thr: [6.0]\n"
    extra += "  clean_cutoff: [3.0]\n"
    extra += "  warm_start: true\n" if warm else ""
    config = p9.write_config(tmp_path, extra + "data: {weights: uniform}\n")
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace("niter: 200", "niter: 200, mgain: 0.8"))
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA", init="data")
    run = pipe.RunDir(Path(str(ms) + ".rang-run"), ms)
    with run.locked():
        run.state["stages"]["apply"] = {"status": "done", "finished": "t1"}
        run.save()
    core_cli.dispatch(["selfcal", str(config), str(ms)])
    summary = json.loads((run.path / "selfcal" / "summary.json").read_text())
    (field,) = summary["fields"]
    images = [r["image"] for r in field["rounds"]] + [field["final_image"]]
    assert len(images) == 3
    prefixes = [im["argv"][im["argv"].index("-name") + 1] for im in images]
    if not warm:
        assert [_starts(im) for im in images] == [None, None, None]
        assert all("start_model" not in im for im in images)
        assert all("-save-masks" not in im["argv"] for im in images)
        assert not list((run.path / "selfcal").rglob("*-masks.fits"))
        return
    # Image 1 starts empty; images 2 and 3 (the final one) from the one before.
    assert [_starts(im) for im in images] == [None, prefixes[0], prefixes[1]]
    assert [im.get("start_model") for im in images] == [None, *prefixes[:2]]
    # Every image saves its masks, and images 2 and 3 continue them.
    assert all("-auto-mask" in im["argv"] for im in images)
    assert all("-save-masks" in im["argv"] for im in images)
    assert all(Path(f"{p}-masks.fits").is_file() for p in prefixes)
    # Each image's start is the model of the one before; its own is the sum.
    fits = pytest.importorskip("astropy.io.fits")
    flux = [float(fits.getdata(f"{p}-model.fits").sum()) for p in prefixes]
    assert min(flux) > 0
    for k in (1, 2):
        report = json.loads(Path(f"{prefixes[k]}-report.json").read_text())
        assert report["start_model"]["prefix"] == images[k]["start_model"]
        assert report["start_model"]["masks_continued"] is True
        assert report["start_model"]["flux"] == pytest.approx(flux[k - 1], rel=1e-5)
        assert report["run"]["model_flux"] == pytest.approx(flux[k], rel=1e-5)
