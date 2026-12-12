# SPDX-License-Identifier: MIT
"""The truth scorecard (research/eval-ladder.md): one stage of the chain on a
simulated observation with known truth, scored against that truth, an arm
against its control, paired over noise seeds.

    python tools/scorecard.py generate ROOT --seed 1
    python tools/scorecard.py control  ROOT --seed 1
    python tools/scorecard.py truthcal ROOT --seed 1
    python tools/scorecard.py arm      ROOT --seed 1 --arm I1
    python tools/scorecard.py read     ROOT [--arms I1 I4 ...]

`generate` writes the fixture `a1-mid` (A1's full design, every scan cut to
its first 8 integrations) for one noise seed into ROOT/s<seed>/gen. `control`
copies it to ROOT/s<seed>/work and runs flag, calibrate, apply and image with
the configuration of `base_config`, scoring flag and image. `truthcal`
(amendment A1) copies the control's MS to ROOT/s<seed>/workT, replaces the
target's CORRECTED_DATA by DATA corrected with the true Jones terms, and
images it with the control's settings: `controlT`, the base of the image
arms, so that an image arm is not scored through the chain's calibration
error. `arm` reruns one stage with the arm's settings:

- a flag arm on a fresh copy of the generated MS (removed afterwards);
- an image arm in workT's run directory under its own file prefix;
- a selfcal arm on a copy of the control's work directory at the same path
  (a run directory refuses another MS), put back afterwards.

`read` takes the paired differences arm - base over the seeds and gives each
primary measure a verdict (`verdict`): worse when every seed has the
worsening sign and the mean exceeds the tolerance, better the mirror image,
else no change. An arm with a worse measure is killed; a failed run is worse.

It is a screen for ideas, not evidence for a claim (research/eval-ladder.md,
section 3). Run each command under the heavy lock with honest figures; the
tool takes no lock itself. Stages run as `python -m rang.core_cli` of the
Python that runs this file.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "examples" / "ms-to-image" / "config.yaml"
STRATEGY = ROOT / "examples" / "ms-to-image" / "strategy.yaml"
TARGET = "SIM-TARGET"
# jones, sky and rfi are A1 full's; the noise seed is the paired variable.
FIXED_SEEDS = (20261106, 20261107, 20261108)
NOISE_SEEDS = {1: 20261109, 2: 20261209, 3: 20261210, 4: 20261211}
MAX_PER_SCAN = 8
THREADS = 4
IMAGE = {
    "fields": ["target"],
    "size": [2400, 2400],
    "scale": "1.5asec",
    "weight": "briggs",
    "robust": 0.0,
    "auto_threshold": 3.0,
    "auto_mask": 5.0,
    "mgain": 0.8,
    "multiscale": True,
    "channels_out": 4,
    "join_channels": True,
    "fit_spectral_pol": 2,
    "write_model": False,
}
# Primary measures per stage: (name, worsening sign, tolerance, relative).
MEASURES = {
    "flag": (("R5", -1, 0.01, False), ("FPR", +1, 0.01, False)),
    "image": (("E", +1, 0.02, True), ("B", +1, 0.005, False)),
}
MEASURES["selfcal"] = MEASURES["image"]
POINT_SIGMA = 50.0  # B: point components above this many control sigma
POINT_CLEAR_ARCSEC = 60.0  # ... and this far from any Gaussian component
# Amendment A1: image arms and their base run on truth-calibrated data.
IMAGE_BASE = "controlT"
SELFCAL_SP2 = {"rounds": 2, "terms": [{"type": "Sp"}, {"type": "Sp"}]}
# name: stage, base (the arm it is paired with), settings (dotted keys; a
# value starting with "@" is a file made by `prepare`), label (the recorded
# real-data outcome), set (development or held-out).
ARMS = {
    "K1": {
        "stage": "image",
        "base": IMAGE_BASE,
        "set": {"image.nmiter": 1},
        "label": "negative (first principles)",
        "group": "development",
    },
    "I1": {
        "stage": "image",
        "base": IMAGE_BASE,
        "set": {"image.extra_args": ["-multiscale-double"]},
        "label": "neutral",
        "group": "development",
    },
    "I4": {
        "stage": "image",
        "base": IMAGE_BASE,
        "set": {"image.auto_mask": 4.0, "image.extra_args": ["-no-negative"]},
        "label": "negative",
        "group": "development",
    },
    "I3": {
        "stage": "image",
        "base": IMAGE_BASE,
        "set": {"image.auto_mask": None, "image.fits_mask": "@mask4"},
        "label": "negative",
        "group": "held-out",
    },
    "I2": {
        "stage": "image",
        "base": "I3",
        "set": {
            "image.auto_mask": None,
            "image.fits_mask": "@mask4",
            "image.extra_args": ["-fits-mask-scales"],
        },
        "label": "negative",
        "group": "held-out",
    },
    "S2w": {
        "stage": "selfcal",
        "base": None,
        "set": {
            "selfcal": {
                **SELFCAL_SP2,
                "cleanmask_method": ["wsclean"],
                "cleanmask_thr": [5.0],
            }
        },
        "label": "base of S2",
        "group": "held-out",
    },
    "S2": {
        "stage": "selfcal",
        "base": "S2w",
        # The recorded rerun's masks: 6.5 sigma on the image before, dilated
        # by 2 pixels, holes filled (research/eso137-masked-rerun.md).
        "set": {
            "selfcal": {
                **SELFCAL_SP2,
                "cleanmask_method": ["wsclean", "breizorro"],
                "cleanmask_thr": [5.0, 6.5],
                "cleanmask_dilate": 2,
                "cleanmask_fill_holes": True,
            }
        },
        "label": "negative",
        "group": "held-out",
    },
    "S1o": {
        "stage": "selfcal",
        "base": None,
        "set": {
            "selfcal": {
                "rounds": 1,
                "terms": [{"type": "Sd"}],
                "solver_flags": {"mode": "off"},
            }
        },
        "label": "base of S1",
        "group": "held-out",
    },
    "S1": {
        "stage": "selfcal",
        "base": "S1o",
        "set": {
            "selfcal": {
                "rounds": 1,
                "terms": [{"type": "Sd"}],
                "solver_flags": {"mode": "quartical"},
            }
        },
        "label": "positive",
        "group": "held-out",
    },
    "C1": {
        "stage": "flag",
        "base": "control",
        "set": {"flag.calibrator_model.mode": "smooth"},
        "label": "negative",
        "group": "held-out",
    },
}


# --- truth image ---------------------------------------------------------------


def effective_flux(comp, freq_hz, weights):
    """A component's flux in a multi-frequency image: its mean over the
    channels, weighted by `weights` (unflagged visibilities per channel)."""
    s = comp["flux"] * (np.asarray(freq_hz) / comp["ref_freq_hz"]) ** comp["alpha"]
    w = np.asarray(weights, dtype=float)
    return float((s * w).sum() / w.sum())


def beam_covariance(bmaj_deg, bmin_deg, bpa_deg):
    """Covariance (deg^2) of a Gaussian beam in (east, north); the position
    angle is from north through east."""
    k = 1.0 / (8.0 * math.log(2.0))
    pa = math.radians(bpa_deg)
    u = np.array([math.sin(pa), math.cos(pa)])  # the major axis
    v = np.array([math.cos(pa), -math.sin(pa)])
    return k * (bmaj_deg**2 * np.outer(u, u) + bmin_deg**2 * np.outer(v, v))


def truth_image(shape, wcs, cdelt_deg, beam_cov, comps, fluxes):
    """The truth convolved with the restoring beam, in Jy/beam, on an image
    of `shape` (y, x): each component a Gaussian of covariance beam + source,
    with peak S sqrt(det beam / det sum), evaluated out to 6 sigma."""
    out = np.zeros(shape)
    det_beam = np.linalg.det(beam_cov)
    k = 1.0 / (8.0 * math.log(2.0))
    for comp, flux in zip(comps, fluxes, strict=True):
        cov = beam_cov + k * (comp["fwhm_arcsec"] / 3600.0) ** 2 * np.eye(2)
        peak = flux * math.sqrt(det_beam / np.linalg.det(cov))
        x0, y0 = (
            float(v) for v in wcs.world_to_pixel_values(comp["ra_deg"], comp["dec_deg"])
        )
        half = 6.0 * math.sqrt(np.linalg.eigvalsh(cov)[-1]) / abs(cdelt_deg[1])
        xa, xb = max(0, int(x0 - half)), min(shape[1], int(x0 + half) + 2)
        ya, yb = max(0, int(y0 - half)), min(shape[0], int(y0 + half) + 2)
        if xa >= xb or ya >= yb:
            continue
        east = (np.arange(xa, xb) - x0) * cdelt_deg[0]
        north = (np.arange(ya, yb) - y0) * cdelt_deg[1]
        inv = np.linalg.inv(cov)
        q = (
            inv[0, 0] * east[None, :] ** 2
            + 2.0 * inv[0, 1] * east[None, :] * north[:, None]
            + inv[1, 1] * north[:, None] ** 2
        )
        out[ya:yb, xa:xb] += peak * np.exp(-0.5 * q)
    return out


def robust_sigma(a):
    a = np.asarray(a)
    return float(1.4826 * np.median(np.abs(a - np.median(a))))


def clear_points(comps, clearance_arcsec=POINT_CLEAR_ARCSEC):
    """Indices of the point components further than `clearance_arcsec` from
    every Gaussian component's centre."""
    arcsec = math.radians(1.0 / 3600.0)
    gauss = [c for c in comps if c["kind"] != "point"]
    keep = []
    for i, c in enumerate(comps):
        if c["kind"] != "point":
            continue
        d = [math.hypot(c["l"] - g["l"], c["m"] - g["m"]) / arcsec for g in gauss]
        if not d or min(d) > clearance_arcsec:
            keep.append(i)
    return keep


def channel_weights(ms, target=TARGET):
    """Unflagged parallel-hand cells of the target per channel."""
    from rang import core_ms

    with core_ms.open_table(str(ms / "FIELD")) as t:
        names = [str(n) for n in t.getcol("NAME")]
    with core_ms.open_table(str(ms)) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == names.index(target))
        flag = t.getcol("FLAG")[rows]
    return (~(flag[:, :, 0] | flag[:, :, -1])).sum(axis=0)


def image_products(folder, name):
    """(restored, residual, model) paths of an image: the multi-frequency
    products of joined channels, else the single image's."""
    for mid in ("-MFS", ""):
        restored = folder / f"{name}{mid}-image.fits"
        if restored.is_file():
            return tuple(
                folder / f"{name}{mid}-{kind}.fits"
                for kind in ("image", "residual", "model")
            )
    raise FileNotFoundError(f"no {name}[-MFS]-image.fits in {folder}")


def image_score(folder, name, truth, freq_hz, weights, sigma_ref=None):
    """The image measures E and B (research/eval-ladder.md section 7) and the
    reported numbers. `sigma_ref`: the control's residual sigma, which picks
    B's sources; None for the control itself."""
    from astropy.io import fits
    from astropy.wcs import WCS

    restored_path, residual_path, model_path = image_products(folder, name)
    with fits.open(restored_path) as hdul:
        header = hdul[0].header
        restored = np.asarray(hdul[0].data, dtype=float).squeeze()
    residual = np.asarray(fits.getdata(residual_path), dtype=float).squeeze()
    if not (np.isfinite(restored).all() and np.isfinite(residual).all()):
        return {"failed": "non-finite image"}
    comps = truth["target_components"]
    fluxes = [effective_flux(c, freq_hz, weights) for c in comps]
    wcs = WCS(header).celestial
    cdelt = (float(header["CDELT1"]), float(header["CDELT2"]))
    cov = beam_covariance(
        float(header["BMAJ"]), float(header["BMIN"]), float(header["BPA"])
    )
    difference = restored - truth_image(restored.shape, wcs, cdelt, cov, comps, fluxes)
    sigma = robust_sigma(residual)
    sigma_ref = sigma if sigma_ref is None else sigma_ref
    ratios, matched = [], []
    for i in clear_points(comps):
        if fluxes[i] <= POINT_SIGMA * sigma_ref:
            continue
        c = comps[i]
        x, y = (float(v) for v in wcs.world_to_pixel_values(c["ra_deg"], c["dec_deg"]))
        xi, yi = round(x), round(y)
        if not (4 <= xi < restored.shape[1] - 4 and 4 <= yi < restored.shape[0] - 4):
            continue
        ratios.append(restored[yi - 2 : yi + 3, xi - 2 : xi + 3].max() / fluxes[i])
        # Reported: the amplitude of the beam at the true position (least
        # squares over 9 x 9 pixels), free of the pixel-centre loss.
        unit = truth_image(restored.shape, wcs, cdelt, cov, [c], [1.0])
        window = (slice(yi - 4, yi + 5), slice(xi - 4, xi + 5))
        g = unit[window]
        matched.append(float((restored[window] * g).sum() / (g * g).sum()) / fluxes[i])
    model_sum = None
    if model_path.is_file():
        model_sum = float(np.asarray(fits.getdata(model_path), dtype=float).sum())
    return {
        "E": float(np.sqrt(np.mean(difference**2))),
        "B": abs(float(np.median(ratios)) - 1.0) if ratios else None,
        "sources": len(ratios),
        "median_peak_ratio": float(np.median(ratios)) if ratios else None,
        "median_matched_ratio": float(np.median(matched)) if matched else None,
        "residual_sigma": sigma,
        "sigma_ref": sigma_ref,
        "deepest_negative_sigma": float(restored.min() / sigma),
        "largest_difference_sigma": float(np.abs(difference).max() / sigma),
        "peak": float(restored.max()),
        "model_sum_jy": model_sum,
        "true_sum_jy": float(sum(fluxes)),
        "beam_arcsec": [float(header["BMAJ"]) * 3600, float(header["BMIN"]) * 3600],
    }


# --- flag score ----------------------------------------------------------------


def flag_measures(flagged, above5, any_rfi):
    """R5: recall on the cells above 5 sigma. FPR: the flagged fraction of
    the cells without RFI. Arrays over (row, channel)."""
    clean = ~any_rfi
    return {
        "R5": float((flagged & above5).sum() / max(1, above5.sum())),
        "FPR": float((flagged & clean).sum() / max(1, clean.sum())),
        "flagged_fraction": float(flagged.mean()),
        "precision_any": float((flagged & any_rfi).sum() / max(1, flagged.sum())),
        "rfi_fraction": float(any_rfi.mean()),
    }


def flag_score(ms, mask_path):
    from rang import core_ms

    with np.load(mask_path) as z:
        nchan = int(z["nchan"])
        above5 = np.unpackbits(z["above_5sigma"], axis=1)[:, :nchan].astype(bool)
        any_rfi = np.unpackbits(z["any"], axis=1)[:, :nchan].astype(bool)
    with core_ms.open_table(str(ms)) as t:
        flagged = t.getcol("FLAG").any(axis=2) | t.getcol("FLAG_ROW")[:, None]
    return flag_measures(flagged, above5, any_rfi)


# --- verdicts ------------------------------------------------------------------


def verdict(differences, sign, tolerance):
    """worse: every paired difference has the worsening sign and their mean
    exceeds the tolerance; better: the mirror image; else no change."""
    d = np.asarray(differences, dtype=float) * sign
    if len(d) and (d > 0).all() and d.mean() > tolerance:
        return "worse"
    if len(d) and (d < 0).all() and -d.mean() > tolerance:
        return "better"
    return "no change"


def read_arm(stage, arm_scores, base_scores):
    """An arm's reading from its per-seed scores and its base's (dicts by
    seed): per measure the paired differences, mean and verdict; killed when
    a measure is worse or a run failed."""
    seeds = sorted(set(arm_scores) & set(base_scores))
    failed = [s for s in seeds if "failed" in arm_scores[s]]
    out = {"seeds": seeds, "failed_seeds": failed, "measures": {}}
    usable = [s for s in seeds if s not in failed and "failed" not in base_scores[s]]
    for name, sign, tolerance, relative in MEASURES[stage]:
        diffs = []
        for s in usable:
            a, b = arm_scores[s].get(name), base_scores[s].get(name)
            if a is None or b is None:
                continue
            diffs.append((a - b) / b if relative else a - b)
        out["measures"][name] = {
            "differences": diffs,
            "mean": float(np.mean(diffs)) if diffs else None,
            "relative": relative,
            "tolerance": tolerance,
            "verdict": "worse" if failed else verdict(diffs, sign, tolerance),
        }
    verdicts = [m["verdict"] for m in out["measures"].values()]
    out["killed"] = bool(failed) or "worse" in verdicts
    out["reading"] = (
        "worse" if out["killed"] else "better" if "better" in verdicts else "no change"
    )
    return out


# --- runs ----------------------------------------------------------------------


def seed_dir(root, seed):
    return Path(root) / f"s{seed}"


def set_dotted(config, key, value):
    node = config
    parts = key.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def base_config(threads=THREADS):
    import yaml

    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    config["image"] = {**copy.deepcopy(IMAGE), "threads": threads, "name": "control"}
    config.setdefault("data", {})["threads"] = threads
    config["run"]["stages"] = ["flag", "calibrate", "apply", "image"]
    return config


def write_config(folder, config, name):
    import yaml

    shutil.copy(STRATEGY, folder / STRATEGY.name)
    path = folder / name
    path.write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8", newline="\n"
    )
    return path


def stage_env(threads):
    env = dict(os.environ)
    for var in (
        "RAYON_NUM_THREADS",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
    ):
        env[var] = str(threads)
    return env


def call(cmd, log, env=None):
    """(exit code, seconds) of a command, its output in `log`."""
    started = time.perf_counter()
    with open(log, "w", encoding="utf-8") as out:
        rc = subprocess.call(
            [str(c) for c in cmd], stdout=out, stderr=subprocess.STDOUT, env=env
        )
    return rc, time.perf_counter() - started


def run_stage(stage, config, ms, threads, log, force=False):
    """`force`: rerun a stage that finished with another configuration (an
    image arm in the control's run directory)."""
    cmd = [sys.executable, "-m", "rang.core_cli", stage, config, ms]
    cmd += ["--force"] if force else []
    return call(cmd, log, stage_env(threads))


def the_ms(folder):
    found = sorted(p for p in Path(folder).glob("*.ms") if p.is_dir())
    if len(found) != 1:
        raise SystemExit(f"expected one .ms in {folder}, found {len(found)}")
    return found[0]


def run_dir(ms):
    return ms.with_name(ms.name + ".rang-run")


def keep_products(root, seed, arm, folder, name):
    """Copy an image's files (prefix `name`) to ROOT/s<seed>/products/<arm>:
    the next forced image in the same run directory may remove them."""
    keep = seed_dir(root, seed) / "products" / arm
    if keep.exists():
        shutil.rmtree(keep)
    keep.mkdir(parents=True)
    for path in folder.glob(f"{name}-*"):
        if path.is_file():
            shutil.copy2(path, keep / path.name)
    return keep


def truth_of(root, seed):
    """(truth, channel frequencies, the RFI mask's path) of a seed. The
    generator writes no truth files for a subset of integrations, so the sky
    comes from the design itself (rang.simtruth.target_sky)."""
    from rang import simtruth

    design = design_of(seed)
    truth = {"target_components": simtruth.target_sky(design)}
    mask = min((seed_dir(root, seed) / "gen").glob("*.rfi_mask.npz"))
    return truth, np.array(design.freq), mask


def save_score(root, seed, arm, record):
    folder = seed_dir(root, seed) / "scores"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{arm}.json"
    path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    return path


def load_score(root, seed, arm):
    path = seed_dir(root, seed) / "scores" / f"{arm}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def cmd_generate(args):
    gen = seed_dir(args.root, args.seed) / "gen"
    gen.mkdir(parents=True, exist_ok=True)
    seeds = ",".join(str(s) for s in (*FIXED_SEEDS, NOISE_SEEDS[args.seed]))
    cmd = [sys.executable, "-m", "rang.simtruth_ms", "generate", "full", gen]
    cmd += ["--max-per-scan", MAX_PER_SCAN, "--seeds", seeds, "--workers", args.workers]
    rc, seconds = call(cmd, gen / "generate.log")
    print(f"generate s{args.seed}: exit {rc}, {seconds:.0f} s")
    return rc


def cmd_control(args):
    base = seed_dir(args.root, args.seed)
    work = base / "work"
    if work.exists():
        raise SystemExit(f"{work} exists: remove it to rerun the control")
    truth, freq, mask = truth_of(args.root, args.seed)
    work.mkdir(parents=True)
    source = the_ms(base / "gen")
    started = time.perf_counter()
    shutil.copytree(source, work / source.name)
    seconds = {"copy": time.perf_counter() - started}
    ms = work / source.name
    config = write_config(work, base_config(args.threads), "control.yaml")
    record = {"arm": "control", "seed": args.seed, "seconds": seconds}
    for stage in ("flag", "calibrate", "apply", "image"):
        rc, seconds[stage] = run_stage(
            stage, config, ms, args.threads, work / f"control-{stage}.log"
        )
        print(f"control s{args.seed} {stage}: exit {rc}, {seconds[stage]:.0f} s")
        if rc:
            record["failed"] = f"{stage} exited {rc}"
            save_score(args.root, args.seed, "control", record)
            return 1
        if stage == "flag":
            record["flag"] = flag_score(ms, mask)
    weights = channel_weights(ms)
    folder = keep_products(
        args.root, args.seed, "control", run_dir(ms) / "image" / TARGET, "control"
    )
    record["image"] = image_score(folder, "control", truth, freq, weights)
    print(json.dumps({k: record[k] for k in ("flag", "image")}, indent=1))
    save_score(args.root, args.seed, "control", record)
    return 0


def design_of(seed):
    import dataclasses

    from rang import simtruth

    names = ("jones", "sky", "rfi", "noise")
    seeds = dict(zip(names, (*FIXED_SEEDS, NOISE_SEEDS[seed]), strict=True))
    return dataclasses.replace(simtruth.design("full"), seeds=seeds)


def truth_calibrate(ms, mask_path, seed):
    """Overwrite the target's CORRECTED_DATA with DATA corrected by the true
    Jones terms (rang.simtruth.correct, to the sky frame), one integration at
    a time; flags and weights stay. Returns the number of rows written."""
    from rang import core_ms, core_ms_write
    from rang import simtruth as st

    d = design_of(seed)
    times, scans, fields, within = st.schedule(d)
    _, q, _ = st.geometry(d, times, fields)
    jones = st.jones(d, times, scans, fields, within)
    with np.load(mask_path) as z:
        tindex = np.array(z["row_tindex"], dtype=np.int64)
    with core_ms.open_table(str(ms / "FIELD")) as t:
        target = [str(n) for n in t.getcol("NAME")].index(TARGET)
    with core_ms.open_table(str(ms)) as t:
        a1 = np.array(t.getcol("ANTENNA1"), dtype=np.int64)
        a2 = np.array(t.getcol("ANTENNA2"), dtype=np.int64)
        on_target = t.getcol("FIELD_ID") == target
        # Runs of rows of one integration on the target.
        edges = np.flatnonzero(np.diff(tindex)) + 1
        runs = [
            (int(a), int(b))
            for a, b in zip([0, *edges], [*edges, len(tindex)], strict=True)
            if on_target[a]
        ]
        blocks = [(a, b, t.getcol("DATA", startrow=a, nrow=b - a)) for a, b in runs]
    written = 0
    out = core_ms_write.open_table(str(ms), readonly=False)
    try:
        for a, b, data in blocks:
            rows = st.Rows(tindex[a:b], a1[a:b], a2[a:b])
            fixed = st.correct(data, jones, d, rows, q, parang=True)
            out.putcol("CORRECTED_DATA", fixed.astype(np.complex64), startrow=a)
            written += b - a
    finally:
        out.close()
    return written


def cmd_truthcal(args):
    """Amendment A1: ROOT/s<seed>/workT, a copy of the control's MS whose
    target CORRECTED_DATA is truth-calibrated, and its image `controlT`."""
    base = seed_dir(args.root, args.seed)
    work_t = base / "workT"
    if work_t.exists():
        raise SystemExit(f"{work_t} exists: remove it to rerun")
    truth, freq, mask = truth_of(args.root, args.seed)
    source = the_ms(base / "work")
    work_t.mkdir()
    started = time.perf_counter()
    shutil.copytree(source, work_t / source.name)
    ms = work_t / source.name
    seconds = {"copy": time.perf_counter() - started}
    started = time.perf_counter()
    rows = truth_calibrate(ms, mask, args.seed)
    seconds["truth_calibrate"] = time.perf_counter() - started
    record = {"arm": IMAGE_BASE, "seed": args.seed, "seconds": seconds, "rows": rows}
    config = write_config(
        work_t, arm_config(IMAGE_BASE, work_t, ms, args.threads), f"{IMAGE_BASE}.yaml"
    )
    rc, seconds["image"] = run_stage(
        "image", config, ms, args.threads, work_t / f"{IMAGE_BASE}-image.log"
    )
    for key, value in seconds.items():
        print(f"{IMAGE_BASE} s{args.seed} {key}: {value:.0f} s")
    if rc:
        record["failed"] = f"image exited {rc}"
        print(record["failed"])
    else:
        folder = keep_products(
            args.root, args.seed, IMAGE_BASE, run_dir(ms) / "image" / TARGET, IMAGE_BASE
        )
        record["image"] = image_score(
            folder, IMAGE_BASE, truth, freq, channel_weights(ms)
        )
        print(json.dumps(record["image"], indent=1))
    save_score(args.root, args.seed, IMAGE_BASE, record)
    return 1 if rc else 0


def prepare(value, work, ms):
    """The file behind an "@" setting, made from the image arms' base."""
    if value == "@mask4":
        mask = work / "mask4.fits"
        if not mask.is_file():
            folder = work.parent / "products" / IMAGE_BASE
            restored = image_products(folder, IMAGE_BASE)[0]
            cmd = [sys.executable, "-m", "rang.core_cli", "mask", restored]
            cmd += ["-t", "4", "-o", mask]
            rc, _ = call(cmd, work / "mask4.log")
            if rc:
                raise SystemExit(f"rang-core mask exited {rc}: {work / 'mask4.log'}")
        return mask.name
    raise ValueError(value)


def arm_config(arm, work, ms, threads):
    config = base_config(threads)
    for key, value in ARMS.get(arm, {"set": {}})["set"].items():
        if isinstance(value, str) and value.startswith("@"):
            value = prepare(value, work, ms)
        set_dotted(config, key, copy.deepcopy(value))
    config["image"]["name"] = arm
    if arm == IMAGE_BASE or ARMS[arm]["stage"] == "image":
        config["image"]["column"] = "CORRECTED_DATA"
    elif ARMS[arm]["stage"] == "selfcal":
        config["run"]["stages"].append("selfcal")
    return config


def cmd_arm(args):
    arm, spec = args.arm, ARMS[args.arm]
    base = seed_dir(args.root, args.seed)
    stage = spec["stage"]
    work = base / ("workT" if stage == "image" else "work")
    ms = the_ms(work)
    truth, freq, mask = truth_of(args.root, args.seed)
    reference = IMAGE_BASE if stage == "image" else "control"
    control = load_score(args.root, args.seed, reference)
    if control is None or "failed" in control:
        raise SystemExit(f"no usable {reference} score for seed {args.seed}")
    record = {"arm": arm, "seed": args.seed, "stage": stage, "seconds": {}}
    seconds = record["seconds"]
    if stage == "flag":
        scratch = base / f"flag-{arm}"
        if scratch.exists():
            shutil.rmtree(scratch)
        scratch.mkdir()
        source = the_ms(base / "gen")
        shutil.copytree(source, scratch / source.name)
        config = write_config(
            scratch, arm_config(arm, work, ms, args.threads), "arm.yaml"
        )
        rc, seconds["flag"] = run_stage(
            "flag",
            config,
            scratch / source.name,
            args.threads,
            base / f"{arm}-flag.log",
        )
        if rc:
            record["failed"] = f"flag exited {rc}"
        else:
            record["flag"] = flag_score(scratch / source.name, mask)
        shutil.rmtree(scratch)
    elif stage == "image":
        config = write_config(
            work, arm_config(arm, work, ms, args.threads), f"{arm}.yaml"
        )
        rc, seconds["image"] = run_stage(
            "image", config, ms, args.threads, work / f"{arm}-image.log", force=True
        )
        if rc:
            record["failed"] = f"image exited {rc}"
        else:
            folder = keep_products(
                args.root, args.seed, arm, run_dir(ms) / "image" / TARGET, arm
            )
            record["image"] = image_score(
                folder,
                arm,
                truth,
                freq,
                channel_weights(ms),
                control["image"]["residual_sigma"],
            )
    else:  # selfcal: on a copy of the work directory at the same path
        kept = base / "work.kept"
        if kept.exists():
            raise SystemExit(f"{kept} exists: a selfcal arm did not finish; restore it")
        started = time.perf_counter()
        work.rename(kept)
        try:
            shutil.copytree(kept, work)
            seconds["copy"] = time.perf_counter() - started
            config = write_config(
                work, arm_config(arm, work, ms, args.threads), f"{arm}.yaml"
            )
            rc, seconds["selfcal"] = run_stage(
                "selfcal", config, ms, args.threads, base / f"{arm}-selfcal.log"
            )
            if rc:
                record["failed"] = f"selfcal exited {rc}"
            else:
                folder = run_dir(ms) / "selfcal" / TARGET / "final"
                name = next(
                    n
                    for n in (arm, "image", "control")
                    if list(folder.glob(f"{n}*-image.fits"))
                )
                record["selfcal"] = image_score(
                    folder,
                    name,
                    truth,
                    freq,
                    channel_weights(ms),
                    control["image"]["residual_sigma"],
                )
                keep = base / "products" / arm
                if keep.exists():
                    shutil.rmtree(keep)
                shutil.copytree(folder, keep)
        finally:
            shutil.rmtree(work, ignore_errors=True)
            kept.rename(work)
    for key, value in seconds.items():
        print(f"{arm} s{args.seed} {key}: {value:.0f} s")
    print(json.dumps(record.get(stage, record.get("failed")), indent=1))
    save_score(args.root, args.seed, arm, record)
    return 0


def stage_scores(root, arm, stage):
    """{seed: the arm's score of `stage`, or {"failed": ...}}."""
    out = {}
    for seed in NOISE_SEEDS:
        record = load_score(root, seed, arm)
        if record is None:
            continue
        if "failed" in record:
            out[seed] = {"failed": record["failed"]}
        elif stage in record:
            out[seed] = record[stage]
        elif stage == "selfcal" and "image" in record:  # the control as a base
            out[seed] = record["image"]
    return out


def cmd_read(args):
    arms = args.arms or [a for a, s in ARMS.items() if s["base"]]
    report = {}
    for arm in arms:
        spec = ARMS[arm]
        scores = stage_scores(args.root, arm, spec["stage"])
        base = stage_scores(args.root, spec["base"], spec["stage"])
        if not scores or not base:
            continue
        reading = read_arm(spec["stage"], scores, base)
        reading.update(label=spec["label"], group=spec["group"], base=spec["base"])
        report[arm] = reading
    out = Path(args.root) / "scorecard.json"
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for arm, r in report.items():
        parts = []
        for name, m in r["measures"].items():
            mean = "-" if m["mean"] is None else f"{m['mean']:+.4g}"
            unit = " rel" if m["relative"] else ""
            parts.append(f"{name} {mean}{unit} ({m['verdict']})")
        print(
            f"{arm:4s} vs {r['base']:8s} seeds {len(r['seeds'])} "
            f"[{r['label']}] -> {r['reading']}{' KILLED' if r['killed'] else ''}: "
            + "; ".join(parts)
        )
    print(f"written {out}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("generate", "control", "truthcal", "arm", "read"):
        p = sub.add_parser(name)
        p.add_argument("root", type=Path)
        if name != "read":
            p.add_argument(
                "--seed", type=int, choices=sorted(NOISE_SEEDS), required=True
            )
            p.add_argument("--threads", type=int, default=THREADS)
        if name == "generate":
            p.add_argument("--workers", type=int, default=4)
        if name == "arm":
            p.add_argument("--arm", choices=sorted(ARMS), required=True)
        if name == "read":
            p.add_argument("--arms", nargs="*", choices=sorted(ARMS))
    args = parser.parse_args(argv)
    command = {
        "generate": cmd_generate,
        "control": cmd_control,
        "truthcal": cmd_truthcal,
        "arm": cmd_arm,
        "read": cmd_read,
    }[args.command]
    return command(args)


if __name__ == "__main__":
    sys.exit(main())
