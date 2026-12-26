# SPDX-License-Identifier: MIT
"""Issue #56: gemclean writes one progress line per major cycle as the cycle
ends (cycle, peak, threshold, components so far, wall seconds), before the
end-of-run report, and `snel watch` shows the last one."""

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from snel import core_ms_write, core_pipeline, line_image, watch

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("g8", HERE / "test_g8_gemclean.py")
g8 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g8)

LINE = re.compile(
    r"^gemclean cycle (\d+): peak (\S+), threshold (\S+), (\d+) components so far, ([\d.]+) s$"
)


def test_one_line_per_major_cycle_before_the_report(tmp_path):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    log = tmp_path / "gemclean.log"
    with log.open("w", encoding="utf-8") as fh:
        done = subprocess.run(
            [str(a) for a in (g8.script(), "-name", tmp_path / "img", *g8.SMALL, ms)],
            stdout=fh,
            stderr=subprocess.STDOUT,
            check=False,
        )
    text = log.read_text(encoding="utf-8", errors="replace").splitlines()
    assert done.returncode == 0, text[-5:]
    # The end-of-run summary the pipeline parses; no progress line matches it.
    stop = [(i, core_pipeline._GEMCLEAN_STOP.search(t)) for i, t in enumerate(text)]
    summary, m = next((i, m) for i, m in stop if m)
    cycles = int(m.group(2))
    assert sum(1 for _, m in stop if m) == 1
    found = [
        (i, LINE.match(t))
        for i, t in enumerate(text)
        if t.startswith("gemclean cycle ")
    ]
    assert len(found) == cycles >= 1
    assert all(m for _, m in found), [text[i] for i, m in found if not m]
    numbers = [int(m.group(1)) for _, m in found]
    assert numbers == list(range(1, cycles + 1))
    comps = [int(m.group(4)) for _, m in found]
    assert comps == sorted(comps)
    # Written as each cycle ends: every progress line comes before the summary.
    assert max(i for i, _ in found) < summary
    # snel watch shows the last one.
    assert watch.last_cycle_line(log) == text[found[-1][0]]


@pytest.mark.parametrize(
    "options, target, reason",
    [
        ("-abs-auto-mask 0.6 -niter 1", 0.01, "Components"),
        ("-abs-auto-mask 0.01 -nmiter 1 -niter 200", 0.01, "MajorCycles"),
        (
            "-abs-auto-mask 0.6 -auto-mask-nmiter 0 -channels-out 2 -join-channels -niter 200",
            0.01,
            "CycleBudget",
        ),
        ("-multiscale -multiscale-scales 0 -niter 1", 0.5, "Components"),
    ],
)
def test_budget_stop_in_report_and_selfcal_summary(tmp_path, options, target, reason):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    args = g8.SMALL[: g8.SMALL.index("-niter")]
    done = g8.run(
        [
            g8.script(), "-name", tmp_path / "img", *args, "-mgain", "0.8",
            "-threshold", target, "-no-update-model-required", "-j", "2",
            *options.split(), ms,
        ]
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    assert "auto-mask: threshold reached" not in done.stdout
    log = tmp_path / "gemclean.log"
    log.write_text(done.stdout, encoding="utf-8")
    run = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))["run"]
    assert run["stop"] == reason
    assert run["residual_peak_abs"] > run["target_threshold"] == target
    keys = (
        "stop",
        "components",
        "major_cycles",
        "residual_peak_abs",
        "target_threshold",
    )
    assert core_pipeline.gemclean_stop(log) == {k: run[k] for k in keys}


@pytest.mark.parametrize(
    "options, group",
    [
        ("-channels-out 2 -join-channels -mgain 1", 0),
        ("-abs-auto-mask 0.001 -mgain 0.99", 0),
        ("-channels-out 4 -mgain 0.99", 1),
    ],
)
def test_multiscale_divergence_is_reported(tmp_path, options, group):
    # #681 in miniature. Move the point off centre and between pixels, and
    # use a deep, high-gain sub-loop to trip the existing peak-growth limit.
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    separate = "-channels-out" in options and "-join-channels" not in options
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = t.getcol("CHAN_FREQ")[0]
    with core_ms_write.open_table(ms, readonly=False) as t:
        u, v, w = t.getcol("UVW").T
        x, y = np.deg2rad(np.array([-24.5, 5.6]) * 4 / 3600)
        phase = u * x - v * y - w * (np.sqrt(1 - x * x - y * y) - 1)
        data = t.getcol("DATA")
        # Only the second of four separate groups diverges, so a normal
        # last channel must not hide it in the pipeline summary.
        chans = slice(2, 4) if separate else slice(None)
        vis = np.exp(-2j * np.pi * phase[:, None] * freq[chans] / 299792458)
        data[:, chans, 0] = data[:, chans, 3] = vis
        t.putcol("DATA", data)
    done = g8.run(
        [
            g8.script(), "-name", tmp_path / "img", "-size", 64, 64, "-scale", "4asec",
            "-weight", "briggs", 0, "-gain", 1.9, "-multiscale", "-multiscale-scales", 0,
            "-multiscale-gain", 1, "-threshold", 0.0001, "-niter", 10000, "-nmiter", 3,
            "-no-update-model-required", "-j", 2, *options.split(), ms,
        ]
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    report = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))
    run = report["channels"][group]["run"] if separate else report["run"]
    cycle = run["cycles"][-1]
    assert "end Diverged" in done.stdout
    assert run["stop"] == cycle["stop"] == "Diverged"
    assert "stop Diverged;" in done.stdout
    warnings = [s for s in (done.stdout + done.stderr).splitlines() if "warning" in s]
    assert len(warnings) == 1
    assert warnings[0] in done.stderr
    match = re.fullmatch(
        rf"warning: gemclean multiscale Diverged in report cycle {cycle['index']}, "
        rf"channel group {group}, Q before (\S+), Q after (\S+)",
        warnings[0],
    )
    assert match and tuple(map(float, match.groups())) == (
        cycle["q_before"],
        cycle["q_after"],
    )
    log = tmp_path / "gemclean.log"
    log.write_text(done.stdout, encoding="utf-8")
    summary = core_pipeline.gemclean_stop(log)
    assert summary["stop"] == "Diverged"
    assert summary["components"] == run["components"]


def _offset_sky(ms, cell):
    """Three points far from the centre of a 128-pixel image of `cell` arcsec."""
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = t.getcol("CHAN_FREQ")[0]
    vis = 0
    with core_ms_write.open_table(ms, readonly=False) as t:
        u, v, w = t.getcol("UVW").T
        for a, b, flux in ((-44.8, 38.4, 1), (38.4, -48.64, 0.6), (12.8, 51.2, 0.4)):
            x, y = np.deg2rad(np.array([a, b]) * cell / 3600)
            path = u * x - v * y - w * (np.sqrt(1 - x * x - y * y) - 1)
            vis = vis + flux * np.exp(-2j * np.pi * path[:, None] * freq / 299792458)
        data = t.getcol("DATA")
        data[..., 0] = data[..., 3] = vis
        t.putcol("DATA", data)


WIDE = [
    "-size", 128, 128, "-weight", "briggs", 0, "-niter", 4000, "-mgain", 0.5,
    "-abs-threshold", 0.005, "-no-update-model-required", "-j", 2,
]  # fmt: skip


@pytest.mark.parametrize(
    "options, place",
    [
        ("", ""),
        ("-fast-subminor", ""),
        ("-multiscale -multiscale-scales 0", ""),
        ("-channels-out 2", r", channel \d \(2 of 2 groups affected\)"),
        ("-channels-out 2 -join-channels", ""),
        ("-pol I,Q", r", polarization group \[0\] \(1 of 2 groups affected\)"),
        ("-no-wgridding", None),
        ("-mgain 0.1", None),
    ],
)
def test_a_cycle_that_loses_its_gain_is_warned_about(tmp_path, options, place):
    # Issue #678: the misfit falls in every cycle and the run ends normally.
    # Without the w-term, or with shallow cycles, nothing is lost.
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    _offset_sky(ms, 20)
    argv = [g8.script(), "-name", tmp_path / "img", *WIDE, "-scale", "20asec"]
    done = g8.run([*argv, *options.split(), ms])
    assert done.returncode == 0, done.stderr
    report = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))
    runs = report.get("runs") or [report.get("run")]
    if runs == [None]:
        runs = [c["run"] for c in report["channels"]]
    lost = [[c["lost_share"] or 0 for c in run["cycles"]] for run in runs]
    over = [sum(x > 0.1 for x in shares) for shares in lost]
    assert [run["major_cycles_over_lost_share"] for run in runs] == over
    assert not any(run["ascending_major_cycles"] for run in runs)
    said = [t for t in done.stderr.splitlines() if t.startswith("warning: ")]
    if place is None:
        assert not said and not any(over)
        return
    worst = max(x for shares in lost for x in shares)
    cycle = next(shares.index(worst) for shares in lost if worst in shares)
    assert len(said) == 1 and re.fullmatch(
        rf"warning: gemclean lost {100 * worst:.0f} % of the predicted misfit "
        rf"decrease in report cycle {cycle}{place}: source fluxes can be wrong\. "
        r".* \(#678\)",
        said[0],
    ), said


@pytest.mark.parametrize(
    "cell, options, text",
    [
        (240, "", "left a misfit too large to measure"),
        (40, "", "raised the misfit instead of lowering it"),
        (20, "-single -gain 1e-20 -niter 1", "did not lower the misfit"),
    ],
)
def test_the_warning_says_what_the_misfit_did(tmp_path, cell, options, text):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    _offset_sky(ms, cell)
    argv = [g8.script(), "-name", tmp_path / "img", *WIDE, "-scale", f"{cell}asec"]
    done = g8.run([*argv, *options.split(), ms])
    assert done.returncode == 0, done.stderr
    assert f"warning: gemclean {text} in report cycle" in done.stderr
    report = json.loads((tmp_path / "img-report.json").read_text(encoding="utf-8"))
    cycles = report["run"]["cycles"]
    over = [c for c in cycles if c["over_lost_share"]]
    assert len(over) == report["run"]["major_cycles_over_lost_share"] > 0
    assert (over[0]["lost_share"] is None) == (cell == 240)


@pytest.mark.parametrize("rule", ["-minor-to-threshold", "-stale-rule 1"])
def test_the_advice_fits_the_cycle_rule(tmp_path, rule):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    _offset_sky(ms, 20)
    argv = [g8.script(), "-name", tmp_path / "img", *WIDE, "-scale", "20asec"]
    i = argv.index("-mgain")
    del argv[i : i + 2]
    done = g8.run([*argv, *rule.split(), ms])
    assert done.returncode == 0, done.stderr
    assert "A smaller -mgain" not in done.stderr
    assert "use -mgain in place of the cycle rule given (#678)" in done.stderr


@pytest.mark.parametrize("options", ["", "-channels-out 2", "-multiscale", "-pol I,Q"])
def test_a_warning_nobody_reads_does_not_stop_the_run(tmp_path, options):
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    _offset_sky(ms, 20)
    outputs = []
    for name in ("read", "closed"):
        argv = [g8.script(), "-name", tmp_path / name, *WIDE, "-scale", "20asec"]
        argv.remove("-no-update-model-required")
        update = (
            "-no-update-model-required"
            if "-pol" in options
            else "-update-model-required"
        )
        argv += [*options.split(), update, ms]
        with core_ms_write.open_table(ms, readonly=False) as t:
            if "MODEL_DATA" in t.colnames():
                t.putcol("MODEL_DATA", 0 * t.getcol("MODEL_DATA"))
        if name == "read":
            done = g8.run(argv)
            assert "warning: gemclean" in done.stderr
        else:
            reader, writer = os.pipe()
            os.close(reader)
            try:
                done = subprocess.run(
                    [str(a) for a in argv],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=writer,
                )
            finally:
                os.close(writer)
        assert done.returncode == 0
        with core_ms_write.open_table(ms) as t:
            written = "MODEL_DATA" in t.colnames()
            model = t.getcol("MODEL_DATA").tobytes() if written else None
        assert written == ("-pol" not in options)
        files = {p.name.removeprefix(name) for p in tmp_path.glob(f"{name}-*")}
        outputs.append((files, model))
    assert outputs[0] == outputs[1]
    assert "-report.json" in outputs[0][0]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("options", ["", "-pol I,Q", "-pol I,Q -join-polarizations"])
def test_a_line_cube_names_the_output_plane(tmp_path, options, reverse):
    """Only one channel holds the sky that loses its cycles; its plane is the
    one gemclean's image of that channel ends up in, also when the frequencies
    descend, where gemclean sorts the channels first."""
    ms = g8.tiny_ms(tmp_path / "tiny.ms")
    _offset_sky(ms, 20)
    if reverse:
        with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
            t.putcol("CHAN_FREQ", t.getcol("CHAN_FREQ")[:, ::-1])
    with core_ms_write.open_table(ms, readonly=False) as t:
        data = t.getcol("DATA")
        data[:, [c for c in range(data.shape[1]) if c != 2]] *= 1e-6
        t.putcol("DATA", data)
        nchan = data.shape[1]
    given = [o for o in WIDE if o not in ("-j", 2)] + ["-scale", "20asec"]
    said = []
    line_image.run(
        ms, tmp_path / "c", given + options.split(), (1, nchan - 1), 2, log=said.append
    )
    bright = nchan - 4 if reverse else 1
    if not options:  # line image keeps the files of Stokes I only
        files = [tmp_path / f"c-{k:04d}-model.fits" for k in range(nchan - 2)]
        assert np.argmax([abs(fits.getdata(f)).max() for f in files]) == bright
    said = [t for t in said if t.startswith("warning: gemclean ")]
    assert len(said) == 1 and said[0].endswith(f"(#678); output plane {bright}")
    assert "channel" not in said[0] and "polarization" not in said[0]


def test_a_line_cube_without_a_report_names_the_batch(tmp_path):
    assert line_image._affected(tmp_path / "none.json", 3) == [0, 1, 2]


def test_the_pipeline_repeats_gemcleans_warning(tmp_path):
    log = tmp_path / "gemclean.log"
    text = "warning: gemclean lost 36 % of the predicted misfit decrease"
    log.write_text(
        f"warning: something else\nstop Threshold\n{text}\n", encoding="utf-8"
    )
    said = []
    found = core_pipeline._gemclean_warnings(log, "image: field A", said.append)
    assert found == [f"image: field A: {text.removeprefix('warning: ')}"]
    assert said == [f"snel: warning: {found[0]}"]
