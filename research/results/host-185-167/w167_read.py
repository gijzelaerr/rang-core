# SPDX-License-Identifier: MIT
"""Issue #167, the WSClean read (research/pb-alpha-167.md section 6).

    python w167_read.py RUN

RUN (D:/rang/outputs/20261216-host167) holds sSEED.truth.json, G/ (arm G:
gemclean, `sim167.py image` and `read`, files sSEED-G{A,B}.json) and W/
(WSClean 3.8 + EveryBeam products sSEED-{A,B}-*). For each seed and arm this
builds two prefixes from WSClean's apparent channel images and residuals:

- Wb/: `-NNNN-pb.fits` is the beam WSClean divided by (its `-beam-0.fits`,
  checked against `-image` / `-image-pb`), then rang's `alpha_pb`;
- Wk/: rang's `pb_images` (katbeam 0.005), then `alpha_pb`.

Each is read with `sim167.read`. The beam-model prediction per source is the
same weighted fit on WSClean's apparent values divided by WSClean's beam
minus divided by katbeam's. Writes RUN/w167.json with section 6's verdict.
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "results" / "pb-alpha-167"))
import sim167
from rang import mosaic

LIMIT, SNR = 0.005, 10.0
EACH, MEDIAN, PRED_TOL = 0.1, 0.05, 0.02


def stage(run, seed, arm, kind):
    src = run / "W"
    dst = run / kind
    dst.mkdir(exist_ok=True)
    pre = f"s{seed}-{arm}"
    names = [f"{pre}-MFS-image.fits", f"{pre}-MFS-residual.fits"]
    for c in range(8):
        names += [f"{pre}-{c:04d}-image.fits", f"{pre}-{c:04d}-residual.fits"]
    for n in names:
        shutil.copyfile(src / n, dst / n)
    check = []
    if kind == "Wb":
        for c in range(8):
            beam, _hdr = mosaic.read_image(src / f"{pre}-{c:04d}-beam-0.fits")[:2]
            app = mosaic.read_image(src / f"{pre}-{c:04d}-image.fits")[0]
            pb = mosaic.read_image(src / f"{pre}-{c:04d}-image-pb.fits")[0]
            ok = np.isfinite(pb) & (np.abs(pb) > 0) & (beam > 0.05)
            # WSClean divides the apparent image by sqrt(beam-0) or by beam-0;
            # record which ratio its image-pb shows.
            ratio = app[ok] / pb[ok]
            check.append({
                "channel": c,
                "median_ratio_over_beam0": float(np.median(ratio / beam[ok])),
                "median_ratio_over_sqrt_beam0": float(np.median(ratio / np.sqrt(beam[ok]))),
            })  # fmt: skip
            r_b = check[-1]["median_ratio_over_beam0"]
            use = beam if abs(r_b - 1) < 1e-3 else np.sqrt(beam)
            mosaic.fits.writeto(
                dst / f"{pre}-{c:04d}-pb.fits",
                use.reshape(mosaic.fits.getdata(src / f"{pre}-{c:04d}-beam-0.fits").shape).astype(np.float32),
                mosaic.fits.getheader(src / f"{pre}-{c:04d}-beam-0.fits"),
                overwrite=True,
            )  # fmt: skip
    else:
        mosaic.pb_images(dst / pre, "katbeam", LIMIT)
    mosaic.alpha_pb(dst / pre, LIMIT, SNR)
    out = run / kind / f"s{seed}-{kind}{arm}.json"
    sim167.read(dst / pre, run / f"s{seed}.truth.json", out)
    return json.loads(out.read_text()), check


def prediction(run, seed, arm, rows_b, rows_k):
    """alpha(app / B_wsclean) - alpha(app / B_katbeam), same fit, same pixels."""
    pre = f"s{seed}-{arm}"
    ch = [run / "Wb" / f"{pre}-{c:04d}-image.fits" for c in range(8)]
    planes = np.array([mosaic.read_image(p)[0] for p in ch])
    nu = [mosaic.read_image(p)[3] for p in ch]
    sigma = [
        mosaic._mad_rms(
            mosaic.read_image(Path(str(p).replace("-image", "-residual")))[0]
        )
        for p in ch
    ]
    bw = np.array(
        [mosaic.read_image(run / "Wb" / f"{pre}-{c:04d}-pb.fits")[0] for c in range(8)]
    )
    bk = np.array(
        [mosaic.read_image(run / "Wk" / f"{pre}-{c:04d}-pb.fits")[0] for c in range(8)]
    )
    nu0 = mosaic.read_image(run / "Wb" / f"{pre}-MFS-image.fits")[3]
    out = []
    mask = np.ones((1, 1), bool)
    for rb in rows_b:
        r, c = rb["pixel"]
        app = planes[:, r, c]
        a = []
        for b in (bw, bk):
            beam = b[:, r, c]
            cor = np.where(beam >= LIMIT, app / beam, np.nan)
            a.append(
                mosaic.spectral_index(
                    app[:, None, None], cor[:, None, None], sigma, nu, nu0, mask
                )[0][0, 0]
            )
        out.append(
            {
                "pred": float(a[0] - a[1]),
                "beam_ratio_k_over_w": (bk[:, r, c] / bw[:, r, c]).tolist(),
            }
        )
    return out


def main():
    run = Path(sys.argv[1])
    report = {"rule": "research/pb-alpha-167.md section 6", "arms": {}}
    for arm in ("A", "B"):
        rows = []
        checks = {}
        for seed in (167, 168, 169):
            g = json.loads((run / "G" / f"s{seed}-G{arm}.json").read_text())["sources"]
            wb, chk = stage(run, seed, arm, "Wb")
            wk, _ = stage(run, seed, arm, "Wk")
            checks[seed] = chk
            pred = prediction(run, seed, arm, wb["sources"], wk["sources"])
            for k, (sg, sb, sk, p) in enumerate(
                zip(g, wb["sources"], wk["sources"], pred)
            ):
                rows.append({
                    "seed": seed, "source": k, "radius_deg": sg["radius_deg"],
                    "beam_top_katbeam": sg["beam_top"], "beam_top_wsclean": sb["beam_top"],
                    "alpha_true": sg["alpha_true"], "alpha_G": sg["alpha_pb"],
                    "alpha_W": sb["alpha_pb"], "alpha_Wk": sk["alpha_pb"],
                    "W_minus_G": sb["alpha_pb"] - sg["alpha_pb"],
                    "Wk_minus_G": sk["alpha_pb"] - sg["alpha_pb"],
                    "beam_pred": p["pred"],
                    "beam_ratio_k_over_w": p["beam_ratio_k_over_w"],
                    "pixel_G": sg["pixel"], "pixel_W": sb["pixel"],
                })  # fmt: skip
        gated = [r for r in rows if r["beam_top_katbeam"] >= 0.1]

        def p1(key, gated=gated):
            d = np.array([abs(r[key]) for r in gated])
            d = np.where(np.isfinite(d), d, np.inf)
            return {"max": float(d.max()), "median": float(np.median(d)),
                    "met": bool(d.max() <= EACH and np.median(d) <= MEDIAN)}  # fmt: skip

        w, wk = p1("W_minus_G"), p1("Wk_minus_G")
        resid = np.array([abs(r["W_minus_G"] - r["beam_pred"]) for r in gated])
        resid = np.where(np.isfinite(resid), resid, np.inf)
        if w["met"]:
            verdict = "met"
        elif wk["met"] and resid.max() <= PRED_TOL:
            verdict = "not met: beam model"
        elif not wk["met"]:
            verdict = "not met: imager"
        else:
            verdict = "not met: not attributed"
        report["arms"][arm] = {
            "gated": len(gated), "W_minus_G": w, "Wk_minus_G": wk,
            "W_minus_G_minus_pred_max": float(resid.max()),
            "W_minus_G_minus_pred_median": float(np.median(resid)),
            "G_minus_true_max": float(max(abs(r["alpha_G"] - r["alpha_true"]) for r in gated)),
            "W_minus_true_max": float(max(abs(r["alpha_W"] - r["alpha_true"]) for r in gated)),
            "verdict": verdict, "beam_checks": checks, "sources": rows,
        }  # fmt: skip
        print(arm, verdict, w, wk, float(resid.max()))
    (run / "w167.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
