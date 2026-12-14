# SPDX-License-Identifier: MIT
"""Primary-beam correction, linear mosaic and a press-style rendering.

The last three steps of docs/tutorials/galactic-centre.md. pbcor and
mosaic are `rang-core pbcor` and `rang-core mosaic` now (issue #168), with
the same functions (`rang.mosaic`); this script runs them and the rendering:

    python gc_mosaic.py pbcor  IMAGE.fits OUT.fits [--beam katbeam|mauch] [--band L|UHF]
    python gc_mosaic.py mosaic OUT.fits IMAGE.fits [IMAGE.fits ...] [--frame galactic] [--band L|UHF]
    python gc_mosaic.py render MOSAIC.fits OUT.png [--faint-max JY] [--bright-max JY]

Inputs are gemclean's (or WSClean's) restored images, not corrected for the
primary beam. The beam is the Stokes I power beam at the image's frequency,
azimuthally averaged, as Heywood et al. (2022, ApJ 925, 165) did with eidos:

- `katbeam` (default): SARAO's model for the image's MeerKAT band, read
  through the `beam` extra (`pip install 'rang-core[beam]'`), averaged over
  72 angles: MKAT-AA-L-JIM-2020 (table 900-1650 MHz) or MKAT-AA-UHF-JIM-2020
  (550-1050 MHz), chosen from the image frequency by `rang.meerkat.katbeam_model`
  (L inside the 856-1088 MHz overlap; `--band UHF` overrides); S band has no
  katbeam model and is refused. Outside its table katbeam uses the beam of the
  table's edge frequency;
- `mauch`: the analytic cosine beam of Mauch et al. (2020, ApJ 888, 61),
  eq. 3, theta_pb = 57.5' (nu / 1.5 GHz)^-1.

Pixels where the beam is below `--cutoff` (0.5, the paper's) are blanked.
The mosaic weights every pointing by its beam squared (equal noise per
pointing assumed): M = sum(B_i I_i) / sum(B_i^2), with I_i the uncorrected
image, which is sum(B_i^2 (I_i / B_i)) / sum(B_i^2). The rendering is the
paper's Figure 1 scheme: linear greyscale for faint emission and a heat map
with a square-root stretch above `--faint-max`.

Nothing here is a rang result; the tutorial says which steps were measured.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
from rang.mosaic import (  # noqa: F401 (the functions this script had, for its users)
    MosaicError,
    beam_function,
    beam_katbeam,
    beam_mauch,
    cutoff_radius,
    katbeam_name,
    mosaic,
    output_wcs,
    pbcor,
    pointing_centre,
    read_image,
    restoring_beam,
    separation_deg,
)

# pbcor and mosaic are `rang-core pbcor` and `rang-core mosaic` (rang.mosaic,
# issue #168); this script keeps the press-style rendering.

# --- render ---------------------------------------------------------------


def robust_sigma(values):
    v = values[np.isfinite(values)]
    return 1.4826 * np.median(np.abs(v - np.median(v)))


def block_mean(plane, n):
    if n <= 1:
        return plane
    ny, nx = (plane.shape[0] // n) * n, (plane.shape[1] // n) * n
    view = plane[:ny, :nx].reshape(ny // n, n, nx // n, n)
    with np.errstate(invalid="ignore"):
        return np.nanmean(view, axis=(1, 3))


def render_rgb(plane, faint_min=None, faint_max=None, bright_max=None, heat="afmhot"):
    """RGB array: linear grey below faint_max, square-root heat map above."""
    from matplotlib import colormaps

    sigma = robust_sigma(plane)
    finite = plane[np.isfinite(plane)]
    faint_min = -2.0 * sigma if faint_min is None else faint_min
    faint_max = 10.0 * sigma if faint_max is None else faint_max
    if bright_max is None:
        bright_max = max(np.percentile(finite, 99.95), 2.0 * faint_max)
    # grey runs from black to 0.7, where the heat map's orange continues it
    grey = 0.7 * np.clip((plane - faint_min) / (faint_max - faint_min), 0.0, 1.0)
    hot = np.sqrt(np.clip((plane - faint_max) / (bright_max - faint_max), 0.0, 1.0))
    rgb = np.repeat(grey[..., None], 3, axis=-1)
    bright = plane > faint_max
    # the heat map starts at 0.45 of its range, about as bright as the grey's top
    rgb[bright] = colormaps[heat](0.45 + 0.55 * hot[bright])[:, :3]
    rgb[~np.isfinite(plane)] = 0.0
    return rgb, {
        "sigma": sigma,
        "faint_min": faint_min,
        "faint_max": faint_max,
        "bright_max": bright_max,
    }


def render(mosaic_path, out_png, downsample=1, **levels):
    import matplotlib.pyplot as plt

    plane, _, _, _ = read_image(mosaic_path)
    plane = block_mean(plane, downsample)
    rgb, used = render_rgb(plane, **levels)
    plt.imsave(out_png, rgb, origin="lower")
    return rgb, used


# --- command line ---------------------------------------------------------


BAND_HELP = (
    "katbeam's model: MeerKAT band L or UHF (S has none); default: the band "
    "holding the image frequency, L in the 856-1088 MHz overlap"
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("pbcor", help="correct one image for the primary beam")
    p.add_argument("image", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--beam", choices=["katbeam", "mauch"], default="katbeam")
    p.add_argument("--cutoff", type=float, default=0.5)
    p.add_argument("--freq-mhz", type=float, default=None)
    p.add_argument("--band", choices=["L", "UHF", "S"], default=None, help=BAND_HELP)

    m = sub.add_parser("mosaic", help="beam-squared-weighted linear mosaic")
    m.add_argument("out", type=Path)
    m.add_argument("images", type=Path, nargs="+")
    m.add_argument("--beam", choices=["katbeam", "mauch"], default="katbeam")
    m.add_argument("--cutoff", type=float, default=0.5)
    m.add_argument("--frame", choices=["galactic", "icrs"], default="galactic")
    m.add_argument("--pixel-arcsec", type=float, default=None)
    m.add_argument("--band", choices=["L", "UHF", "S"], default=None, help=BAND_HELP)

    r = sub.add_parser("render", help="PNG in the paper's two-colour scheme")
    r.add_argument("mosaic", type=Path)
    r.add_argument("out", type=Path)
    r.add_argument(
        "--faint-min", type=float, default=None, help="Jy/beam (default -2 sigma)"
    )
    r.add_argument(
        "--faint-max", type=float, default=None, help="Jy/beam (default 10 sigma)"
    )
    r.add_argument(
        "--bright-max",
        type=float,
        default=None,
        help="Jy/beam (default 99.95th percentile)",
    )
    r.add_argument(
        "--downsample", type=int, default=1, help="block-average N x N pixels first"
    )

    args = parser.parse_args(argv)
    try:
        return _run(args)
    except MosaicError as exc:
        raise SystemExit(str(exc)) from None


def _run(args):
    if args.command == "pbcor":
        pbcor(args.image, args.out, args.beam, args.cutoff, args.freq_mhz, args.band)
    elif args.command == "mosaic":
        _, den, _ = mosaic(
            args.out,
            args.images,
            args.beam,
            args.cutoff,
            args.frame,
            args.pixel_arcsec,
            band=args.band,
        )
        print(
            f"{args.out}: {den.shape[1]} x {den.shape[0]} pixels, "
            f"{np.count_nonzero(den)} with data"
        )
    else:
        _, used = render(
            args.mosaic,
            args.out,
            args.downsample,
            faint_min=args.faint_min,
            faint_max=args.faint_max,
            bright_max=args.bright_max,
        )
        print(f"{args.out}: " + ", ".join(f"{k} {v:.3g}" for k, v in used.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
