"""#124 arms (research/selfcal-absorption-124.md section 2): at the loop's first round, Sp and Sa
(solint 8) solved on DATA against five models: T the true sky, U the CLEAN of DATA, X the CLEAN of
DATA corrected by the true gains, C U with minuvw_m 1000, D the CLEAN of DATA at auto-threshold 1.
Scored by examples/check_c5.py's products against truth; model error per baseline bin.

    python arms124.py OUT CASE     # one case (c5pa, c5pa-held, c5pa-held2): OUT/arms-CASE.json
    python arms124.py OUT score    # the frozen rule over the three cases: OUT/score.json

Rang venv; the repository's `python` on PYTHONPATH.
"""

import itertools
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "examples"))

import check_c5 as c5
from rang import cal_selfcal, core_model
from rang import core_ms_write as tables

CASES = ("c5pa", "c5pa-held", "c5pa-held2")
FIELD = 3
IMAGE = [
    "-size", "2048", "2048", "-scale", "2asec", "-weight", "briggs", "0.0", "-niter", "100000",
    "-wgridder-accuracy", "0.0001", "-field", str(FIELD), "-no-update-model-required",
    "-memory-limit", "8",
]  # fmt: skip
TERMS = ({"type": "Sp", "solint": 8}, {"type": "Sa", "solint": 8})
BINS_M = (0, 500, 1000, 2000, 4000, 6000, np.inf)


def gemclean(ms, prefix, threshold, log):
    argv = [sys.executable, "-m", "rang.gemclean", "-name", str(prefix), *IMAGE,
            "-auto-threshold", str(threshold), "-data-column", "DATA", str(ms)]  # fmt: skip
    started = time.perf_counter()
    with open(log, "w", encoding="utf-8") as f:
        subprocess.run(argv, stdout=f, stderr=subprocess.STDOUT, check=True)
    return time.perf_counter() - started


def predict(ms, prefix):
    core_model.write_model_data(
        ms, prefix, FIELD, column="MODEL_DATA", epsilon=1e-4, wgridding=True, single=True,
        stage="selfcal",
    )  # fmt: skip


def true_corrected(ms, out):
    """A copy of `ms` whose DATA is S_p^-1 V S_q^-H with the true gains."""
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ms, out)
    truth = c5.truth_of(ms)
    c = c5.columns(out, ["TIME", "ANTENNA1", "ANTENNA2", "DATA"])
    block = truth["block"][np.searchsorted(truth["time"], c["TIME"])]
    g = truth["gains"]  # (block, chan, ant, 2)
    gp = g[block, :, c["ANTENNA1"]]  # (row, chan, 2)
    gq = g[block, :, c["ANTENNA2"]]
    data = np.asarray(c["DATA"]).copy()
    for k, (i, j) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        data[..., k] /= gp[..., i] * np.conj(gq[..., j])
    with tables.open_table(out, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
    return out


def model_error(ms):
    c = c5.columns(
        ms, ["UVW", "FIELD_ID", "MODEL_DATA", "MODEL_TRUE", "ANTENNA1", "ANTENNA2"]
    )
    keep = (c["FIELD_ID"] == FIELD) & (c["ANTENNA1"] != c["ANTENNA2"])
    length = np.linalg.norm(c["UVW"][keep], axis=1)
    d = np.asarray(c["MODEL_DATA"])[keep][..., 0]
    m = np.asarray(c["MODEL_TRUE"])[keep][..., 0]
    out = {}
    for lo, hi in itertools.pairwise(BINS_M):
        s = (length >= lo) & (length < hi)
        if s.any():
            rel = np.sqrt(
                np.mean(np.abs(d[s] - m[s]) ** 2) / np.mean(np.abs(m[s]) ** 2)
            )
            out[f"{lo:g}-{hi:g}"] = float(rel)
    return out


def solve(ms, model_column, **extra):
    rows = np.flatnonzero(c5.columns(ms, ["FIELD_ID"])["FIELD_ID"] == FIELD)
    res = {}
    for term in TERMS:
        sol = cal_selfcal.solve(
            ms, {"name": term["type"], **term}, rows=rows, field_id=FIELD, input_column="DATA",
            model_column=model_column, weight_column="WEIGHT_SPECTRUM", refant=0,
            gain_clip=(0.5, 2.0), **extra,
        )  # fmt: skip
        got = c5.against_truth(ms, sol)["products"]
        res[term["type"]] = {
            "phase_deg": got["phase_deg"], "amp_rel": got["amp_rel"],
            "iterations": int(sol.iterations),
            "converged_fraction": float(sol.converged_fraction),
        }  # fmt: skip
    return res


def run(out, case):
    d = out / case
    d.mkdir(parents=True, exist_ok=True)
    ms = c5.generate(case, d)
    res = {"case": case, "arms": {}, "model_error": {}, "clean_seconds": {}}
    res["arms"]["T"] = solve(ms, "MODEL_TRUE")
    imgs = d / "images"
    imgs.mkdir(exist_ok=True)
    xms = true_corrected(ms, d / f"{case}-truecorr.ms")
    for arm, source, threshold in (("U", ms, 3.0), ("X", xms, 3.0), ("D", ms, 1.0)):
        prefix = imgs / arm
        res["clean_seconds"][arm] = gemclean(
            source, prefix, threshold, imgs / f"{arm}.log"
        )
        predict(ms, prefix)
        res["model_error"][arm] = model_error(ms)
        res["arms"][arm] = solve(ms, "MODEL_DATA")
        if arm == "U":
            res["arms"]["C"] = solve(ms, "MODEL_DATA", minuvw_m=1000.0)
        print(case, arm, {t: round(v["phase_deg"]["p95"], 3) for t, v in res["arms"][arm].items()},
              flush=True)  # fmt: skip
    print(
        case,
        "T",
        {t: round(v["phase_deg"]["p95"], 3) for t, v in res["arms"]["T"].items()},
    )
    print(
        case,
        "C",
        {t: round(v["phase_deg"]["p95"], 3) for t, v in res["arms"]["C"].items()},
    )
    shutil.rmtree(xms)
    with open(out / f"arms-{case}.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")


def rule(out):
    rows, shares, ratios = [], [], {"C": [], "D": []}
    for case in CASES:
        res = json.loads((out / f"arms-{case}.json").read_text(encoding="utf-8"))
        p = {a: v["Sa"]["phase_deg"]["p95"] for a, v in res["arms"].items()}
        miss = p["U"] - p["T"]
        share = None if miss <= 0.1 else (p["U"] - p["X"]) / miss
        shares.append(share)
        for a, r in ratios.items():
            r.append(p[a] / p["U"])
        rows.append({"case": case, "Sa_phase_p95": p, "miss": miss, "absorption_share": share,
                     "C_ratio": p["C"] / p["U"], "D_ratio": p["D"] / p["U"]})  # fmt: skip
    split = [s for s in shares if s is not None]
    if not split:
        verdict = "no miss to split"
    elif all(s >= 0.67 for s in split):
        verdict = "absorption dominates"
    elif all(s <= 0.33 for s in split):
        verdict = "incompleteness dominates"
    else:
        verdict = "mixed"
    arms = {}
    for a, r in ratios.items():
        if all(x <= 0.8 for x in r):
            arms[a] = "helps"
        elif any(x >= 1.2 for x in r):
            arms[a] = "hurts"
        else:
            arms[a] = "null"
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"note": "research/selfcal-absorption-124.md section 4", "rows": rows,
                   "split": verdict, "arms": arms}, f, indent=1)  # fmt: skip
        f.write("\n")
    for r in rows:
        print(r)
    print(verdict, arms)


def main(out, what):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if what == "score":
        rule(out)
    else:
        run(out, what)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
