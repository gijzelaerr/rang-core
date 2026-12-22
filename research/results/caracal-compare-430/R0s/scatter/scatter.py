# SPDX-License-Identifier: MIT
"""caracal-compare-430 amendment 16: arm Q's own scatter on row R0s.

    python scatter.py preflight     # every input this campaign names exists; no load
    python scatter.py check         # amendment 14's R-Q reading, reproduced by this code
    python scatter.py run sN|cN     # one timed run: Q as in amendment 14 (s) or Q-conv (c)
    python scatter.py image3 iD|iC  # image 3 alone on amendment 14's r1-Q data (limit 2 or 12)
    python scatter.py pairs         # every pair of 16.4, and the frozen reading

chain.sh runs them. Staging, page cache, pinning and measuring are fair.py's own functions.
"""

import itertools
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / "fair"), str(HERE.parents[1])]
import bounds
import fair

T = Path("/home/gijs/rang-data/outputs/20261221-q-scatter-430")
STEPS = ["image-1", "solve-1", "image-2", "solve-2", "image-3"]
LIMIT = "12"  # -auto-mask-nmiter of Q-conv: -nmiter's default, so it never binds first
OLD = fair.R0S / "post"  # R0s's source list and K's catalogue
R_POST = fair.T / "post-W/post"  # R's scores of amendment 14
MISSED = ("flux_m1", "q1_f")


def settings():
    w = json.loads((fair.T / "search/results.json").read_text())["winner"]
    return w["mask"], fair.q_env(w["settings"], w["layout"])


def run(name):
    mask, e = settings()
    if name[0] == "c":
        e["AMN"] = LIMIT
    root = T / name
    fair.need(60)
    fair.stage(fair.PRISTINE, root, mask)
    fair.preread(mask, root / "run.ms", e["SIF"], fair.FMT, fair.NC)
    cmd = ["bash", HERE.parent / "fair/q-fair.sh", root, *STEPS]
    r = fair.measured(name, root, mask, cmd, e)
    fair.dump(root / "result.json", r)
    f = json.loads((fair.T / "input-check.json").read_text())["sha256"]
    for n in ("table.f14_TSM0", "table.dat"):
        assert fair.sha(fair.PRISTINE / n) == f[n], n
    if not r["valid"]:
        fair.log("NEIGHBOUR-LOAD", name, r["neighbour_mean"])
        sys.exit(5)


def image3(name):
    """r1-Q/run.ms holds the calibrated data its image 3 read; WSClean only reads it here."""
    mask, e = settings()
    root = T / name
    (root / "tmp").mkdir(parents=True)
    (root / "out").mkdir()
    e.update(FAIR_MS=str(fair.T / "r1-Q/run.ms"), TMPD=str(root / "tmp"))
    if name == "iC":
        e["AMN"] = LIMIT
    fair.need(15)
    fair.preread(mask, e["FAIR_MS"], e["SIF"])
    fair.measured(
        name, root, mask, ["bash", HERE.parent / "fair/q-fair.sh", root, "image-3"], e
    )
    (root / "out/gains-2.qc").symlink_to(fair.T / "r1-Q/out/gains-2.qc")


def prefix(a):
    if a == "R":
        return next((fair.T / "r1-W/selfcal/selfcal").glob("*/final/*-MFS-image.fits"))
    d = {"r1": fair.T / "r1-Q", "old": fair.R0S / "Q"}.get(a, T / a)
    return d / "out/img-3-MFS-image.fits"


def gather(P, arms):
    """One directory with every arm's own files under bounds.py's names."""
    P.mkdir(parents=True, exist_ok=True)
    for a in arms:
        src, tag = {
            "R": (R_POST, "R"), "r1": (R_POST, "Q"), "old": (OLD, "Q"),
        }.get(a, (T / f"post-{a}/post", "Q"))  # fmt: skip
        for k in ("F", "N", "cat"):
            q = P / f"{k}-{a}.json"
            if not q.exists():
                q.write_bytes((src / f"{k}-{tag}.json").read_bytes())


def pair(P, a, b):
    """post.sh's pair step for two named arms."""
    pa, pb = (str(prefix(x)).removesuffix("-MFS-image.fits") for x in (a, b))
    fin, flux = P / f"final-{a}-{b}.json", P / f"flux-{a}-{b}.json"
    fx = RES / "flux-gap-65/flux.py"
    for c in (
        [RES / "selfcal-caracal-65/score.py", "final", pa, pb, OLD / "sources.json", fin],
        [fx, "pair", pa, pb, fin, flux],
        [fx, "bdsf-ratio", flux, P / f"cat-{a}.json", P / f"cat-{b}.json", P / f"bdsf-{a}-{b}.json"],
        [RES / "cubical-oracle/imgdiff.py", pa, pb, P / f"diff-{a}-{b}.json"],
    ):  # fmt: skip
        with open(P / "pairs.log", "a") as log:
            subprocess.run([fair.PY, *map(str, c)], check=True, stdout=log, stderr=log)
    return bounds.measures(P, a, b)


def preflight():
    mask, e = settings()
    want = [fair.PRISTINE, fair.T / "input-check.json", fair.T / "r1-Q/run.ms", fair.NC, e["SIF"],
            fair.FMT, fair.T / "r1-Q/out/gains-2.qc", fair.T / "K/output", fair.PY,
            HERE.parent / "fair/post/read-Q.json", HERE.parent / "post/bounds.json",
            RES / "selfcal-caracal-65/measure.py", RES / "flux-gap-65/flux.py",
            RES / "cubical-oracle/imgdiff.py", OLD / "sources.json", OLD / "K.npz", OLD / "cat-K.json",
            R_POST / "bounds.json", *(prefix(a) for a in ("R", "r1", "old"))]  # fmt: skip
    want += [d / f"{k}-{a}.json" for d, a in ((R_POST, "R"), (R_POST, "Q"), (OLD, "Q"))
             for k in ("F", "N", "cat")]  # fmt: skip
    lost = [str(p) for p in want if not Path(p).exists()]
    print(json.dumps({"mask": mask, "env": e, "checked": len(want), "missing": lost}))
    sys.exit(1 if lost else 0)


def check():
    """Before the pairs: R against r1-Q must give amendment 14's committed reading."""
    P = T / "check"
    gather(P, ["R", "r1"])
    got = pair(P, "R", "r1")
    want = json.loads((HERE.parent / "fair/post/read-Q.json").read_text())["measures"]
    bad = {
        m: (got[m], v["value"])
        for m, v in want.items()
        if abs(got[m] - v["value"]) > 1e-9
    }
    fair.log("check", json.dumps(got), "differs" if bad else "equal", json.dumps(bad))
    sys.exit(1 if bad else 0)


def reading(rq, qq, bound):
    """16.5's name for one measure: RQ, QQ the deviations of R-Q and Q-Q pairs."""
    if max(rq) <= bound:
        return "not reproduced"
    top = max(qq)
    if sorted(rq)[len(rq) // 2] <= top:
        return "within Q's scatter"
    return "beyond Q's scatter" if min(rq) > top else "unclear"


def overall(per):
    v = {per[m] for m in MISSED}
    if v == {"not reproduced"}:
        return "the miss did not recur"
    if v == {"within Q's scatter"}:
        return "the miss is no larger than Q's own scatter"
    if v == {"beyond Q's scatter"}:
        return "the miss is larger than Q's own scatter"
    return "mixed"


def family(res, qs, bnd):
    dev = lambda a, b, m: bounds._dev(m, res[f"{a}-{b}"][m])
    out = {}
    for m in bounds.FLOOR:
        rq = [dev("R", q, m) for q in qs]
        qq = [dev(b, a, m) for a, b in itertools.combinations(qs, 2)]
        out[m] = {"R_Q": rq, "Q_Q": qq, "name": reading(rq, qq, bnd[m])}
    return {"measures": out, "overall": overall({m: v["name"] for m, v in out.items()})}


def pairs():
    P = T / "pairs"
    S, C = ["s1", "s2", "s3"], ["c1", "c2", "c3"]
    arms = ["R", "r1", "old", "iC", *S, *C]
    gather(P, arms)
    todo = [("R", q) for q in (*S, *C, "r1", "old", "iC")]
    todo += [(b, a) for f in (S, C) for a, b in itertools.combinations(f, 2)]
    todo += [(s, "r1") for s in S] + [("iC", "r1")]
    todo += [(c, s) for c, s in zip(C, S)]
    res = {f"{a}-{b}": pair(P, a, b) for a, b in todo}
    same = P / "diff-iD-r1.json"  # image 3 again, same argv and data
    a, b = (str(prefix(x)).removesuffix("-MFS-image.fits") for x in ("iD", "r1"))
    fair.sh([fair.PY, RES / "cubical-oracle/imgdiff.py", a, b, same])
    frozen = json.loads((R_POST / "bounds.json").read_text())["bounds"]
    fair.dump(T / "scatter.json", {
        "pairs": res, "bounds": frozen,
        "within_bounds": {k: bounds.read_against(v, frozen) for k, v in res.items()},
        "primary_Q": family(res, S, frozen), "Q_conv": family(res, C, frozen),
    })  # fmt: skip
    fair.log("primary", json.dumps(family(res, S, frozen)["overall"]))
    fair.log("Q-conv", json.dumps(family(res, C, frozen)["overall"]))


if __name__ == "__main__":
    {
        "run": run,
        "image3": image3,
        "check": check,
        "preflight": preflight,
        "pairs": pairs,
    }[sys.argv[1]](*sys.argv[2:])
