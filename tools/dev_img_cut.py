# SPDX-License-Identifier: MIT
"""Image arms on the ESO 137-006 cut fixtures (research/dev-img-eso.md).

    python tools/dev_img_cut.py arm NAME --out DIR [--fixture F] [--timeout S] -- <gemclean args>
    python tools/dev_img_cut.py masks --out DIR
    python tools/dev_img_cut.py read --out DIR [--full-size research/results/wide-mask/score.json]
    python tools/dev_img_cut.py hindcast --out DIR [--fixture F]

`arm` images the fixture's MS (read in place, nothing is written to it) with
the frozen command of research/wide-mask.md plus the arm's own arguments,
into DIR/NAME/image-*, and writes DIR/NAME/arm.json (exit code, seconds).
The base arm is `arm M0 -- -auto-mask 4.0`. `masks` makes wide-mask's two
masks from DIR/M0 (m1.fits, m2.fits; needs scipy). `read` gives every arm of
DIR against M0 on the terms of tools/image_terms.py, in DIR/terms.json.
`hindcast` runs the acceptance of dev-img-eso.md section 4 and 5: M0, M0b,
the masks, M1 to M4, then `read` and the verdict.

Run it under the heavy lock with honest figures, on nash:

    python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \\
      nice -n 19 ionice -c3 <venv>/bin/python tools/dev_img_cut.py hindcast \\
      --out ~/Build/tmp/<date>-dev-img-eso/hindcast
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

FIXTURES = Path.home() / "rang-data/dev-fixtures"
# research/wide-mask.md section 2 (research/results/wide-mask/arms.sh); the
# arm's own arguments go between the two halves, as there. The fixture's DATA
# is the source's CORRECTED_DATA, and it holds part of scan 10 only.
BEFORE = [
    *("-size", "4800", "4800", "-scale", "1.5asec", "-weight", "briggs", "-0.5"),
    *("-niter", "3000000", "-mgain", "0.8", "-nmiter", "25"),
    *("-auto-threshold", "1.0", "-wgridder-accuracy", "0.0001"),
    *("-channels-out", "6", "-join-channels", "-fit-spectral-pol", "3"),
]
AFTER = [
    *("-multiscale", "-data-column", "DATA", "-field", "1", "-unit-weights"),
    *("-no-update-model-required", "-memory-limit", "31"),
]
ARMS = {
    "M0": ["-auto-mask", "4.0"],
    "M0b": ["-auto-mask", "4.0"],
    "M1": ["-fits-mask", "{out}/m1.fits"],
    "M2": ["-fits-mask", "{out}/m2.fits", "-fits-mask-scales"],
    "M3": ["-fits-mask", "{out}/m2.fits"],
    "M4": ["-auto-mask", "4.0", "-no-negative"],
}
WORSE_AT_FULL_SIZE = ("M1", "M2", "M3", "M4")
M0_SECONDS = 900  # dev-img-eso.md section 5: a quick tier
M4_FACTOR = 4
THREAD_VARS = (
    "RAYON_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
)


def image_terms():
    name = "image_terms"
    if name not in sys.modules:
        path = Path(__file__).with_name(f"{name}.py")
        spec = importlib.util.spec_from_file_location(name, path)
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


def fixture_ms(fixture, ms=None):
    path = Path(ms) if ms else FIXTURES / fixture / f"{fixture}.ms"
    if not path.is_dir():
        raise SystemExit(f"{path}: no such MS (the fixture is built on nash)")
    return path


def command(ms, prefix, extra):
    return [
        *(sys.executable, "-m", "rang.gemclean", "-name", str(prefix)),
        *BEFORE,
        *extra,
        *AFTER,
        str(ms),
    ]


def run_arm(name, out, ms, extra, threads, timeout=None):
    """Image one arm; returns its record (also DIR/NAME/arm.json)."""
    folder = Path(out) / name
    folder.mkdir(parents=True, exist_ok=True)
    extra = [a.format(out=str(Path(out))) for a in extra]
    cmd = command(ms, folder / "image", extra)
    env = dict(os.environ)
    for var in THREAD_VARS:
        env[var] = str(threads)
    record = {"arm": name, "args": extra, "threads": threads, "ms": str(ms)}
    started = time.perf_counter()
    with open(folder / "gemclean.log", "w", encoding="utf-8") as log:
        try:
            done = subprocess.run(
                cmd,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=timeout,
                check=False,
            )
            record["exit"] = done.returncode
        except subprocess.TimeoutExpired:
            record["exit"], record["stopped_after"] = None, timeout
    record["seconds"] = time.perf_counter() - started
    (folder / "arm.json").write_text(
        json.dumps(record, indent=1) + "\n", encoding="utf-8"
    )
    print(f"{name}: exit {record['exit']}, {record['seconds']:.0f} s", flush=True)
    return record


def smooth(src, dst, fwhm_arcsec):
    """The first plane of `src` convolved with a round Gaussian (the recipe
    of research/results/wide-mask/smooth.py)."""
    import numpy as np
    from astropy.io import fits
    from scipy import ndimage

    with fits.open(src) as hdul:
        head = hdul[0].header
        data = np.asarray(hdul[0].data, np.float64)
    cell = abs(head["CDELT2"]) * 3600
    plane = data.reshape(-1, *data.shape[-2:])[0]
    out = ndimage.gaussian_filter(plane, fwhm_arcsec / cell / 2.3548200450309493)
    fits.writeto(dst, out.astype(np.float32).reshape(data.shape), head, overwrite=True)


def make_masks(out):
    """m1.fits and m2.fits of dev-img-eso.md section 4, from M0's image."""
    out = Path(out)
    image = out / "M0" / "image-MFS-image.fits"
    mask = [sys.executable, "-m", "rang.core_cli", "mask"]
    steps = [
        [
            *mask,
            image,
            "-t",
            "4",
            "--dilate",
            "2",
            "--fill-holes",
            "-o",
            out / "m1.fits",
        ],
        None,
        [*mask, out / "smooth30.fits", "-t", "4", "-b", "400", "-o", out / "wide.fits"],
        [
            *mask,
            "-m",
            out / "m1.fits",
            "--merge",
            out / "wide.fits",
            "-o",
            out / "m2.fits",
        ],
    ]
    for step in steps:
        if step is None:
            smooth(image, out / "smooth30.fits", 30)
        elif subprocess.call([str(a) for a in step]):
            raise SystemExit(f"mask step failed: {' '.join(str(a) for a in step)}")


def accept(arms, comparisons):
    """dev-img-eso.md section 5. `arms`: name -> arm.json record;
    `comparisons`: name -> tools/image_terms.py comparison against M0 (absent
    for an arm with no image). Returns the checks and `accepted`."""
    checks = {}
    m0 = arms.get("M0")
    checks["M0 ran"] = bool(m0) and m0["exit"] == 0
    checks["M0 within 15 min"] = bool(m0) and m0["seconds"] <= M0_SECONDS
    again = comparisons.get("M0b")
    checks["M0b equals M0"] = (
        bool(again)
        and all(
            abs(value - (0 if key.startswith("3") else 1)) <= 1e-3
            for key, value in again["ratios"].items()
            if key[0] != "4"
        )
        and again["ratios"]["4_compact_max_rel"] <= 1e-3
    )
    for name in WORSE_AT_FULL_SIZE:
        arm, compared = arms.get(name), comparisons.get(name)
        stopped = bool(arm) and arm["exit"] != 0
        worse = stopped or (bool(compared) and compared["wide_mask"] == "worse")
        checks[f"{name} worse"] = bool(arm) and worse
    return {"checks": checks, "accepted": all(checks.values())}


def read(out, full_size=None):
    """Every arm of `out` against M0; writes and returns terms.json."""
    terms = image_terms()
    out = Path(out)
    arms = {
        p.parent.name: json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(out.glob("*/arm.json"))
    }
    if "M0" not in arms or arms["M0"]["exit"] != 0:
        raise SystemExit(f"{out}: no finished M0")
    base, off = terms.measure(out / "M0" / "image")
    spots = [tuple(p) for p in base["spots"]]
    report = {"M0": {**arms["M0"], "numbers": base}}
    comparisons = {}
    for name, arm in arms.items():
        if name == "M0":
            continue
        report[name] = dict(arm)
        if arm["exit"] != 0:
            report[name]["wide_mask"] = "worse"
            continue
        mask = {"M1": "m1.fits", "M2": "m2.fits", "M3": "m2.fits"}.get(name)
        numbers, _ = terms.measure(
            out / name / "image",
            spots=spots,
            off=off,
            mask=out / mask if mask else None,
        )
        comparisons[name] = terms.compare(numbers, base)
        report[name].update(numbers=numbers, **comparisons[name])
    report["acceptance"] = accept(arms, comparisons)
    if full_size:
        old = json.loads(Path(full_size).read_text(encoding="utf-8"))
        report["full_size"] = {
            name: {"ratios": old[name]["ratio"], "verdict": old[name]["verdict"]}
            for name in WORSE_AT_FULL_SIZE
            if name in old
        }
    (out / "terms.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8"
    )
    for name, rec in report.items():
        if name in arms and name != "M0":
            ratios = rec.get("ratios", {})
            shown = ", ".join(f"{k[0]}: {v:.4g}" for k, v in sorted(ratios.items()))
            print(f"{name}: {rec.get('wide_mask')} ({rec['seconds']:.0f} s; {shown})")
    for check, holds in report["acceptance"]["checks"].items():
        print(f"{'ok ' if holds else 'NOT'} {check}")
    print("accepted" if report["acceptance"]["accepted"] else "not accepted")
    return report


def hindcast(out, ms, threads, full_size=None):
    m0 = run_arm("M0", out, ms, ARMS["M0"], threads)
    if m0["exit"] != 0:
        raise SystemExit("M0 failed: see M0/gemclean.log")
    run_arm("M0b", out, ms, ARMS["M0b"], threads)
    make_masks(out)
    for name in ("M1", "M2", "M3"):
        run_arm(name, out, ms, ARMS[name], threads)
    run_arm("M4", out, ms, ARMS["M4"], threads, timeout=M4_FACTOR * m0["seconds"])
    return read(out, full_size)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("arm", "masks", "read", "hindcast"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        if name in ("arm", "hindcast"):
            p.add_argument("--fixture", default="dev-img-eso")
            p.add_argument("--ms", help="the MS, if not the fixture's own path")
            p.add_argument("--threads", type=int, default=8)
        if name in ("read", "hindcast"):
            p.add_argument("--full-size", help="wide-mask's score.json, shown beside")
        if name == "arm":
            p.add_argument("name")
            p.add_argument("--timeout", type=float)
            p.add_argument("extra", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command == "arm":
        extra = args.extra[1:] if args.extra[:1] == ["--"] else args.extra
        ms = fixture_ms(args.fixture, args.ms)
        record = run_arm(args.name, args.out, ms, extra, args.threads, args.timeout)
        return 0 if record["exit"] == 0 else 1
    if args.command == "masks":
        make_masks(args.out)
        return 0
    if args.command == "read":
        return 0 if read(args.out, args.full_size)["acceptance"] is not None else 1
    ms = fixture_ms(args.fixture, args.ms)
    return (
        0
        if hindcast(args.out, ms, args.threads, args.full_size)["acceptance"][
            "accepted"
        ]
        else 1
    )


if __name__ == "__main__":
    sys.exit(main())
