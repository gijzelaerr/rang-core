# SPDX-License-Identifier: MIT
"""`rang-core stability`: how far a clean moves when its input moves far
below the noise (issue #383, research/clean-stability-383.md).

    rang-core stability K --out DIR [--amplitude A] -- <gemclean arguments>

Runs the gemclean command once as given and K times with every visibility
multiplied by 1 + A u (u uniform in the complex unit square, seeds 1..K,
gemclean's `RANG_GEMCLEAN_PERTURB`), each as `DIR/run-N`, and writes
`DIR/stability.json` and `DIR/stability-std.fits` (the per-pixel standard
deviation of the restored MFS images). `-no-update-model-required` is added,
so no Measurement Set is written. A research tool: no stage calls it.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

DEFAULT_AMPLITUDE = 7.6e-7  # #68's V perturbation (selfcal-sensitivity.md)
ENV = "RANG_GEMCLEAN_PERTURB"


class StabilityError(ValueError):
    """A command line this tool refuses (exit 2)."""


def _mad_rms(plane):
    v = plane[np.isfinite(plane)]
    return 1.4826 * float(np.median(np.abs(v - np.median(v)))) if v.size else np.nan


def products(prefix):
    """The MFS (or single-channel) restored, model and residual images."""
    prefix = Path(prefix)
    for stem in (prefix.name + "-MFS", prefix.name):
        paths = {
            kind: prefix.with_name(f"{stem}-{kind}.fits")
            for kind in ("image", "model", "residual")
        }
        if all(p.is_file() for p in paths.values()):
            return paths
    raise StabilityError(f"{prefix}: no restored, model and residual images")


def _plane(path):
    from astropy.io import fits

    with fits.open(path) as hdul:
        data = np.asarray(hdul[0].data, dtype=np.float64)
    return data.reshape(data.shape[-2:])


def summarise(prefixes):
    """The report of `stability.json` for runs at `prefixes` (the first is
    the unperturbed one) and the std map."""
    paths = [products(p) for p in prefixes]
    restored = np.array([_plane(p["image"]) for p in paths])
    flux = np.array([float(np.nansum(_plane(p["model"]))) for p in paths])
    peaks = np.nanmax(restored.reshape(len(paths), -1), axis=1)
    rms = _mad_rms(_plane(paths[0]["residual"]))
    std = restored.std(axis=0)
    base = flux[0]
    rel = (flux - base) / base if base != 0 else np.full_like(flux, np.nan)
    finite = std[np.isfinite(std)]
    return {
        "runs": [
            {"prefix": str(p), "model_flux": float(f), "restored_peak": float(k)}
            for p, f, k in zip(prefixes, flux, peaks)
        ],
        "model_flux": {
            "base": float(base),
            "mean": float(flux.mean()),
            "std_fraction": float(flux.std() / abs(base)) if base else None,
            "max_abs_change_fraction": float(np.abs(rel).max()) if base else None,
        },
        "restored": {
            "residual_rms": rms,
            "std_max_sigma": float(finite.max() / rms) if finite.size else None,
            "std_p99_sigma": float(np.percentile(finite, 99) / rms)
            if finite.size
            else None,
            "identical": bool(np.all(restored == restored[0])),
        },
        "ratio": float(finite.max() / peaks[0]) if finite.size else None,
    }, std


def run(k, out, amplitude, gemclean_args, python=sys.executable):
    if k < 1:
        raise StabilityError("K must be at least 1")
    if not (np.isfinite(amplitude) and amplitude >= 0):
        raise StabilityError("--amplitude must be finite and at least 0")
    if "-name" in gemclean_args:
        raise StabilityError("leave out -name: each run gets DIR/run-N")
    args = list(gemclean_args)
    if "-no-update-model-required" not in args:
        args = ["-no-update-model-required", *args]
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    prefixes = []
    for n in range(k + 1):
        prefix = out / f"run-{n}"
        env = dict(os.environ)
        env.pop(ENV, None)
        if n:
            env[ENV] = f"{n},{amplitude!r}"
        argv = [python, "-m", "rang.gemclean", "-name", str(prefix), *args]
        with open(out / f"run-{n}.log", "w", encoding="utf-8", newline="\n") as log:
            code = subprocess.run(
                argv, check=False, env=env, stdout=log, stderr=subprocess.STDOUT
            )
        if code.returncode:
            raise StabilityError(f"run {n} exited {code.returncode}: {out}/run-{n}.log")
        prefixes.append(prefix)
    report, std = summarise(prefixes)
    report.update({"k": k, "amplitude": amplitude, "gemclean_args": args, "issue": 383})
    from astropy.io import fits

    image = products(prefixes[0])["image"]
    with fits.open(image) as hdul:
        shape, header = hdul[0].data.shape, hdul[0].header.copy()
    header["HISTORY"] = (
        f"rang stability (issue #383): std of {k + 1} restored images, "
        f"amplitude {amplitude}"
    )
    fits.writeto(
        out / "stability-std.fits",
        std.reshape(shape).astype(np.float32),
        header,
        overwrite=True,
    )
    (out / "stability.json").write_text(
        json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    return report


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--" not in argv:
        print("usage: " + __doc__.strip().splitlines()[3].strip(), file=sys.stderr)
        raise SystemExit(2)
    cut = argv.index("--")
    parser = argparse.ArgumentParser(
        prog="rang-core stability",
        description="the spread of a clean under input changes far below the noise "
        "(issue #383)",
    )
    parser.add_argument("k", type=int, help="perturbed runs (seeds 1..K)")
    parser.add_argument("--out", required=True, help="directory for the runs")
    parser.add_argument(
        "--amplitude",
        type=float,
        default=DEFAULT_AMPLITUDE,
        help=f"relative size of the change (default {DEFAULT_AMPLITUDE})",
    )
    options = parser.parse_args(argv[:cut])
    try:
        report = run(options.k, options.out, options.amplitude, argv[cut + 1 :])
    except StabilityError as exc:
        print(f"rang-core stability: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    print(json.dumps({k: report[k] for k in ("model_flux", "restored", "ratio")}))
    return 0
