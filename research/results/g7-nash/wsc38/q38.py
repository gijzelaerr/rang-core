# SPDX-License-Identifier: MIT
"""g7-nash section 10 (amendment 2), step 3: #430 R0s arm Q-conv on WSClean 3.7 and 3.8.

    $PY q38.py run NAME     # one timed run, inside the exclusive hold: q37-N, q38-N or rW-N
    $PY q38.py check        # amendment 14's R-Q reading reproduced by this code (1e-9)
    $PY q38.py pairs        # the five measures for every pair below, and R0s's bounds

Amendment 16's scatter.py and fair.py, unchanged, imported with the run root moved to this
amendment's and the input moved to its own copy (q/K/target-flagged.ms, checked against
input-check.json by setup-wsc38.sh). A round is scatter.py's Q-conv run (amendment 14's arm Q,
`-auto-mask-nmiter 12` on image 3) with the 3.8 SIF in place of 3.7 for q38-N. rW-N is
amendment 14's arm R as it ran there (fair.py's run: snelkat's CI wheel, venv-W, r-fair.sh), in
this run root; its FITS SHA-256 are compared with amendment 14's r1-W.
"""

import itertools
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
C430 = HERE.parents[1] / "caracal-compare-430/R0s"
sys.path[:0] = [str(C430 / "scatter"), str(C430 / "fair"), str(C430.parent)]
import bounds
import fair
import scatter

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
T = W / "q"
OLD16 = Path("/home/gijs/rang-data/outputs/20261221-q-scatter-430")
SIF38 = "/home/gijs/rang-data/oracles/wsclean-native-nash-3.8/rang-wsclean-native-nash_3.8.sif"
scatter.T = T
fair.PRISTINE = T / "K/target-flagged.ms"
fair.QUOTA = 9500  # this task's cap, below fair.py's 9,800 G
A16 = ("c1", "c2", "c3")  # amendment 16's Q-conv rounds on 3.7, beside the anchor
_prefix = scatter.prefix


def prefix(a):
    if a in A16:
        return OLD16 / a / "out/img-3-MFS-image.fits"
    if a.startswith(("rF", "rW")):
        return next((T / a / "selfcal/selfcal").glob("*/final/*-MFS-image.fits"))
    return _prefix(a)


scatter.prefix = prefix


def rf_config():
    """Section 10.4: R0s's selfcal config with `-fast-subminor` added to image.extra_args."""
    import yaml

    p = T / "rang-selfcal-r0s-rf.yaml"
    if not p.exists():
        c = yaml.safe_load(fair.CFG.read_text())
        c["image"]["extra_args"] = [*c["image"]["extra_args"], "-fast-subminor"]
        p.write_text(yaml.safe_dump(c, sort_keys=False))
    return p


def run_r(name):
    w = json.loads((fair.T / "search/results.json").read_text())["winner"]
    mask, root, v = w["mask"], T / name, fair.T / "venv-W"
    cfg = rf_config() if name.startswith("rF") else fair.CFG
    fair.need(45)
    fair.stage(fair.PRISTINE, root, mask)
    fair.preread(mask, root / "run.ms", v / "lib")
    cmd = ["bash", C430 / "fair/r-fair.sh", root, v, cfg]
    r = fair.measured(name, root, mask, cmd)
    r["fits_sha256"] = {
        str(p.relative_to(root / "selfcal")): fair.sha(p)
        for p in sorted((root / "selfcal").rglob("*.fits"))
    }
    ref = json.loads((fair.T / "r1-W/result.json").read_text()).get("fits_sha256", {})
    r["fits_equal_amendment14_r1W"] = bool(ref) and r["fits_sha256"] == ref
    fair.dump(root / "result.json", r)
    if not r["valid"]:
        fair.log("NEIGHBOUR-LOAD", name, r["neighbour_mean"])
        sys.exit(5)


def run(name):
    if name.startswith(("rW", "rF")):
        return run_r(name)
    mask, e = scatter.settings()
    e["AMN"] = scatter.LIMIT
    if name.startswith("q38"):
        e["SIF"] = SIF38
    else:
        assert name.startswith("q37"), name
    root = T / name
    fair.need(60)
    fair.stage(fair.PRISTINE, root, mask)
    fair.preread(mask, root / "run.ms", e["SIF"], fair.FMT, fair.NC)
    cmd = ["bash", C430 / "fair/q-fair.sh", root, *scatter.STEPS]
    r = fair.measured(name, root, mask, cmd, e)
    r["image3_end"] = ended(root)
    fair.dump(root / "result.json", r)
    f = json.loads((fair.T / "input-check.json").read_text())["sha256"]
    for n in ("table.f14_TSM0", "table.dat"):
        assert fair.sha(fair.PRISTINE / n) == f[n], n
    if not r["valid"]:
        fair.log("NEIGHBOUR-LOAD", name, r["neighbour_mean"])
        sys.exit(5)


def ended(root):
    """Whether image 3 stopped at its threshold or at a major-iteration limit (16.1)."""
    t = (root / "out/image-3.log").read_text(errors="replace")
    n = re.findall(r"(\d+) major iterations were performed", t)
    return {
        "threshold": "because the threshold was reached" in t,
        "limit": "not continuing deconvolution" in t,
        "major_iterations": int(n[-1]) if n else None,
    }


def gather(P, arms):
    P.mkdir(parents=True, exist_ok=True)
    for a in arms:
        if a in ("R", "r1", "old"):
            scatter.gather(P, [a])
            continue
        src = (OLD16 if a in A16 else T) / f"post-{a}/post"
        tag = "R" if a.startswith("rF") else "Q"
        for k in ("F", "N", "cat"):
            q = P / f"{k}-{a}.json"
            if not q.exists():
                q.write_bytes((src / f"{k}-{tag}.json").read_bytes())


def check():
    gather(T / "check", ["R", "r1"])
    scatter.check()


def pairs():
    P = T / "pairs"
    new, old = (
        [f"q{v}-{k}" for k in (1, 2, 3) if (T / f"q{v}-{k}/post-ok").exists()]
        for v in ("38", "37")
    )
    mine = [*old, *new]
    rf = [f"rF-{k}" for k in (1, 2, 3) if (T / f"post-rF-{k}.ok").exists()]
    gather(P, ["R", *mine, *A16, *rf])
    todo = [(f, q) for f in rf for q in mine]  # 10.4: RF against each Q-conv arm
    todo += [(f, "R") for f in rf]  # RF against R, beside
    todo += [
        ("R", q) for q in (*mine, *A16)
    ]  # R (amendment 14's scores) against every Q-conv
    todo += [
        (f"q38-{n[-1]}", n) for n in old if f"q38-{n[-1]}" in new
    ]  # 3.8 vs 3.7, per triple
    for f in (new, old):
        todo += [
            (b, a) for a, b in itertools.combinations(f, 2)
        ]  # each version against itself
    todo += [
        (o, c) for o in old[:1] for c in A16
    ]  # 3.7 against amendment 16's 3.7 rounds
    res = {f"{a}-{b}": scatter.pair(P, a, b) for a, b in todo}
    frozen = json.loads((scatter.R_POST / "bounds.json").read_text())["bounds"]
    ends = {
        a: json.loads((T / a / "result.json").read_text()).get("image3_end")
        for a in mine
    }
    fair.dump(T / "pairs.json", {
        "pairs": res, "bounds": frozen, "image3_end": ends,
        "within_bounds": {k: bounds.read_against(v, frozen) for k, v in res.items()},
    })  # fmt: skip
    fair.log("pairs", len(res))


if __name__ == "__main__":
    {"run": run, "check": check, "pairs": pairs}[sys.argv[1]](*sys.argv[2:])
