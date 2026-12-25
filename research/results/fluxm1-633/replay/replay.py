# SPDX-License-Identifier: MIT
"""fluxm1-633 confirmation replay (README.md, "Confirmation replay: frozen reading").

Runs on nash, under heavy_lock (shared slots), in its own run root J.

    python3 replay.py prep                 # copy wsc38's K/target-flagged.ms into J and check it
    python3 replay.py restage ARM [trial]  # ARM rF or rW: re-run the arm's selfcal on a fresh copy,
                                           # then require its 60 FITS to equal the archived run's
    python3 replay.py replay ARM [trial]   # the archived final gemclean command, only change
                                           # -auto-mask-nmiter 12; validity: a genuine Threshold stop
    python3 replay.py score ARM [trial]    # M1 against the six Q-conv runs, bound 0.2 %
    python3 replay.py selftest             # the scorer reproduces the archived M1 rows and ratios

Exit 3: the restaged FITS differ from the archived run (the data are not the arm's).
Exit 6: the replay did not end on a genuine Threshold stop (void, decides nothing).
"""

import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

O = Path("/home/gijs/rang-data/outputs")
J = Path(os.environ.get("J", O / "20261225-chain/fluxm1"))
Q = O / "20261223-wsc38/q"  # the 3.8 check's run root: read only
A14 = O / "20261221-fair-430"
WT = Path(
    "/home/gijs/Worktrees/rang/wsc38-check/research/results"
)  # b2c24bd4, as rF-1 ran
sys.path.insert(0, str(WT / "caracal-compare-430/R0s/fair"))
sys.path.insert(0, str(WT / "flux-gap-65"))
import fair  # amendment 14's staging (cp -a, held-out flags, sync)

fair.MASK[
    "none"
] = []  # quality only: no core binding (RF's FITS were identical across runs)
PRISTINE = J / "K/target-flagged.ms"
VENV = A14 / "venv-W"  # the 4846ab73 CI wheel, as R and RF ran
ARCH = {"rF": Q / "rF-1", "rW": Q / "rW-1"}
PAIR = {"rF": "rF-1", "rW": "R"}  # pair-file prefixes in Q/pairs
QS = [f"q{v}-{k}" for v in (38, 37) for k in (1, 2, 3)]
BOUND = json.loads((Q / "pairs.json").read_text())["bounds"]["flux_m1"]
FINAL = "selfcal/selfcal/ILTJ153010/final"


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1) + "\n")


def trial_cfg(src, dst):
    """A cut of the arm's own config for the trial: 512 x 512 at 16 asec, one round."""
    import yaml

    c = yaml.safe_load(Path(src).read_text())
    c["image"].update(size=[512, 512], scale="16asec", niter=20000)
    c["selfcal"]["rounds"] = 1
    for k in ("terms", "clean_cutoff", "cleanmask_method", "cleanmask_thr"):
        c["selfcal"][k] = c["selfcal"][k][:1]
    Path(dst).write_text(yaml.safe_dump(c, sort_keys=False))
    return dst


def root(arm, trial):
    return J / (f"trial-{arm}" if trial else arm)


def prep():
    (J / "K").mkdir(parents=True, exist_ok=True)
    if not (J / "K/copied").exists():
        fair.sh(["cp", "-a", Q / "K/target-flagged.ms", PRISTINE])
        (J / "K/copied").touch()
    ref = json.loads((A14 / "input-check.json").read_text())["sha256"]
    got = fair.tree_sha(PRISTINE)
    check = {"equal": got == ref, "files": len(got),
             "differ": sorted(k for k in ref if ref[k] != got.get(k))}  # fmt: skip
    dump(J / "input-check.json", check)
    log("input", json.dumps(check))
    if not check["equal"]:
        sys.exit(4)


def restage(arm, trial=False):
    d = root(arm, trial)
    cfg = ARCH[arm] / "selfcal.yaml"
    if trial:
        J.mkdir(parents=True, exist_ok=True)
        cfg = trial_cfg(cfg, J / f"trial-{arm}.yaml")
    fair.stage(PRISTINE, d, "none")
    t0 = time.time()
    rc = subprocess.run(["bash", WT / "caracal-compare-430/R0s/fair/r-fair.sh", d, VENV, cfg],
                        check=False).returncode  # fmt: skip
    wall = time.time() - t0
    got = {str(p.relative_to(d / "selfcal")): fair.sha(p)
           for p in sorted((d / "selfcal").rglob("*.fits"))}  # fmt: skip
    ref = json.loads((ARCH[arm] / "result.json").read_text())["fits_sha256"]
    r = {"arm": arm, "trial": trial, "rc": rc, "wall_s": round(wall, 1), "fits": len(got),
         "equal_archived": got == ref,
         "differ": sorted(k for k in ref if ref[k] != got.get(k))}  # fmt: skip
    dump(d / "restage.json", r)
    log("restage", json.dumps({k: v for k, v in r.items() if k != "differ"}))
    if rc:
        sys.exit(rc)
    if not (trial or r["equal_archived"]):
        sys.exit(3)


def report(folder):
    return json.loads((folder / "image-report.json").read_text())["run"]


def cycles(run):
    return [
        (c["peak_start"], c["threshold"], c["components"], c["stop"])
        for c in run["cycles"]
    ]


def replay(arm, trial=False):
    d = root(arm, trial)
    src = (d if trial else ARCH[arm]) / FINAL
    argv = shlex.split((src / "gemclean.log").read_text().splitlines()[0])
    i = argv.index("-name")
    assert argv[-1].endswith("/run.ms") and "-auto-mask-nmiter" not in argv, argv
    out = d / "replay"
    out.mkdir()
    argv[i + 1] = str(out / "image")
    argv[-1:] = ["-auto-mask-nmiter", "12", str(d / "run.ms")]
    env = dict(os.environ, **{k: "16" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                                "MKL_NUM_THREADS", "RAYON_NUM_THREADS")})  # fmt: skip
    with open(out / "gemclean.log", "w") as f:
        f.write(shlex.join(argv) + "\n")
        f.flush()
        t0 = time.time()
        rc = subprocess.run(
            argv, stdout=f, stderr=subprocess.STDOUT, env=env, check=False
        ).returncode
    wall = time.time() - t0
    new, old = report(out), report(src)
    cn, co = cycles(new), cycles(old)
    k = len(co)
    r = {"arm": arm, "trial": trial, "rc": rc, "wall_s": round(wall, 1), "argv": argv,
         "cycles": len(cn), "archived_cycles": k,
         "first_cycles_equal": cn[:k] == co, "last_stop": cn[-1][3] if cn else None,
         "genuine_threshold": bool(cn) and cn[-1][3] == "Threshold",
         "last_peak_uJy": cn[-1][0] * 1e6 if cn else None,
         "last_target_uJy": cn[-1][1] * 1e6 if cn else None,
         "model_flux": new.get("model_flux"), "archived_model_flux": old.get("model_flux"),
         "components": new.get("components"), "stop": new.get("stop")}  # fmt: skip
    dump(out / "replay.json", r)
    log("replay", json.dumps({k: v for k, v in r.items() if k != "argv"}))
    if rc:
        sys.exit(rc)
    if not r["genuine_threshold"]:
        sys.exit(6)


def m1(pre, rows):
    import flux

    a = flux.load(str(pre))
    t = [flux.terms(a, *flux.to_pix(a["hd"], r["ra"], r["dec"])) for r in rows]
    return [float("nan") if v is None else v["M1"] for v in t]  # None: near an edge


def pairs(arm):
    return {
        q: json.loads((Q / f"pairs/flux-{PAIR[arm]}-{q}.json").read_text()) for q in QS
    }


def score(arm, trial=False):
    import numpy as np

    d = root(arm, trial)
    new = d / "replay/image"
    res = {"arm": arm, "trial": trial, "bound": BOUND, "prefix": str(new), "pairs": {}}
    for q, p in pairs(arm).items():
        rows = p["rows"]
        x = np.array(m1(new, rows))
        assert trial or np.isfinite(x).all(), q
        o = np.array([r["O"]["M1"] for r in rows])
        old = np.array([r["R"]["M1"] for r in rows])
        v = float(np.median(x / o))
        res["pairs"][q] = {"n": len(rows), "flux_m1": v, "deviation": abs(v - 1),
                           "within": abs(v - 1) <= BOUND,
                           "archived_flux_m1": p["M1_median_ratio"],
                           "median_new_over_archived": float(np.median(x / old)),
                           "lower_than_Q": int((x < o).sum())}  # fmt: skip
    res["pass_all"] = all(v["within"] for v in res["pairs"].values())
    dump(d / "score.json", res)
    log("score", json.dumps(res))


def selftest():
    """The scorer on the archived final images reproduces the archived rows and ratios."""
    import numpy as np

    out = {}
    for arm in ("rF", "rW"):
        for q, p in pairs(arm).items():
            rows = p["rows"]
            x = np.array(m1(ARCH[arm] / FINAL / "image", rows))
            ref = np.array([r["R"]["M1"] for r in rows])
            o = np.array([r["O"]["M1"] for r in rows])
            v = float(np.median(x / o))
            out[f"{arm}-{q}"] = {"rows_equal": bool((x == ref).all()),
                                 "max_rel": float(np.max(abs(x / ref - 1))),
                                 "flux_m1": v, "archived": p["M1_median_ratio"],
                                 "equal": v == p["M1_median_ratio"]}  # fmt: skip
    J.mkdir(parents=True, exist_ok=True)
    dump(J / "selftest.json", out)
    ok = all(v["equal"] for v in out.values())
    log("selftest", "PASS" if ok else "FAIL", json.dumps(out))
    sys.exit(0 if ok else 7)


if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    trial = "trial" in args
    if what == "prep":
        prep()
    elif what == "selftest":
        selftest()
    elif what in ("restage", "replay", "score"):
        assert args[0] in ARCH, args
        globals()[what](args[0], trial)
    else:
        sys.exit(__doc__)
