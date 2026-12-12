# SPDX-License-Identifier: MIT
"""tools/dev_img_cut.py (research/dev-img-eso.md): the frozen image command
and the acceptance of a cut. No image is made here."""

import importlib.util
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "dev_img_cut.py"
spec = importlib.util.spec_from_file_location("dev_img_cut", TOOL)
dev_img_cut = importlib.util.module_from_spec(spec)
sys.modules["dev_img_cut"] = dev_img_cut
spec.loader.exec_module(dev_img_cut)


def test_command_is_wide_masks_with_the_arm_between():
    cmd = dev_img_cut.command("x.ms", "out/M1/image", ["-fits-mask", "m1.fits"])
    text = " ".join(cmd[1:])
    assert text == (
        "-m rang.gemclean -name out/M1/image -size 4800 4800 -scale 1.5asec "
        "-weight briggs -0.5 -niter 3000000 -mgain 0.8 -nmiter 25 -auto-threshold 1.0 "
        "-wgridder-accuracy 0.0001 -channels-out 6 -join-channels -fit-spectral-pol 3 "
        "-fits-mask m1.fits -multiscale -data-column DATA -field 1 -unit-weights "
        "-no-update-model-required -memory-limit 31 x.ms"
    )


def compared(verdict, ring=1.0, peak=0.0):
    ratios = {
        "1_ring_rms": ring,
        "2_residual_rms_inner": 1.0,
        "3_peaks_minus_base": 0,
        "4_compact_max_rel": peak,
        "5_negative_model": 1.0,
        "6_deepest_negative": 1.0,
    }
    return {"ratios": ratios, "wide_mask": verdict}


def arms(m0_seconds=600, m4_exit=0):
    out = {name: {"exit": 0, "seconds": 500.0} for name in dev_img_cut.ARMS}
    out["M0"]["seconds"] = m0_seconds
    out["M4"]["exit"] = m4_exit
    return out


def test_accept_needs_every_full_size_verdict():
    worse = {name: compared("worse", ring=1.2) for name in ("M1", "M2", "M3", "M4")}
    good = {"M0b": compared("no difference that matters"), **worse}
    assert dev_img_cut.accept(arms(), good)["accepted"]

    one_off = {**good, "M2": compared("no difference that matters")}
    result = dev_img_cut.accept(arms(), one_off)
    assert not result["accepted"] and not result["checks"]["M2 worse"]

    slow = dev_img_cut.accept(arms(m0_seconds=1000), good)
    assert not slow["accepted"] and not slow["checks"]["M0 within 15 min"]

    unstable = {**good, "M0b": compared("no difference that matters", ring=1.01)}
    assert not dev_img_cut.accept(arms(), unstable)["checks"]["M0b equals M0"]
    moved = {**good, "M0b": compared("worse", peak=0.02)}
    assert not dev_img_cut.accept(arms(), moved)["checks"]["M0b equals M0"]


def test_a_stopped_arm_reads_worse():
    rest = {name: compared("worse", ring=1.2) for name in ("M1", "M2", "M3")}
    stopped = {"M0b": compared("no difference that matters"), **rest}
    assert dev_img_cut.accept(arms(m4_exit=None), stopped)["accepted"]
    assert not dev_img_cut.accept(arms(), stopped)["accepted"]
