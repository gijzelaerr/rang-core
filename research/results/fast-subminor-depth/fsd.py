# SPDX-License-Identifier: MIT
"""fast-subminor-depth (research/fast-subminor-depth.md): R and RF on #430 R0s at -auto-mask-nmiter 12.

    python3 fsd.py prep            # input copy and check, the two configs, the build check
    python3 fsd.py run NAME        # exclusive hold: R-1 RF-1 R-2 RF-2 R-3 RF-3 (or smoke-R, smoke-RF)
    python3 fsd.py done NAME       # exit 0 when NAME has a valid result
    python3 fsd.py post NAME       # shared hold: post.sh R0s r for one run (post-rf.sh's layout)
    python3 fsd.py pairs [smoke]   # scatter.pair against the Q-conv runs, bounds.read_against
    python3 fsd.py score [smoke]   # medians of RF/R, identity of rounds, the frozen verdict

Staging and held-out flags are amendment 14's (fair.py); runs are measured by cpu-430's
sampler.py on core 0 with node 1's 16 cores bound, and attributed by cpu-430's attrib.py, as
fast-subminor-r3's r3rf.py. One wheel for both arms: speed-main-vs-070's venv-M (main fdd42285).
"""

import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent
H430 = RES / "caracal-compare-430"
CPU = RES / "cpu-430"
sys.path[:0] = [str(H430 / "R0s/scatter"), str(H430 / "R0s/fair"), str(H430), str(CPU)]
import bounds
import fair
import scatter

O = Path("/home/gijs/rang-data/outputs")
T = Path(os.environ.get("FSD_T", O / "20261225-chain/fsd"))
W38 = O / "20261223-wsc38/q"  # the 3.8 check: its Q-conv runs, their scores (read only)
A14 = O / "20261221-fair-430"
V = O / "20261225-chain/speed/venv-M"
MAIN = "fdd42285"
PRISTINE = T / "K/target-flagged.ms"
QUOTA = 9500
MAX_NEIGHBOUR = 4.0
WATCH_S = 2400
NODE1 = list(range(5, 36, 2))
fair.MASK["fsd"] = [
    "numactl",
    "--physcpubind=" + ",".join(map(str, NODE1)),
    "--membind=1",
]
RUNS = ["R-1", "RF-1", "R-2", "RF-2", "R-3", "RF-3"]
GATED = ["q38-1", "q38-2", "q38-3"]  # Q-conv on WSClean 3.8: the gate
BESIDE = ["q37-1", "q37-2", "q37-3"]  # Q-conv on 3.7: reported, not gated
EXTRA = {
    "R": ["-auto-mask-nmiter", "12"],
    "RF": ["-auto-mask-nmiter", "12", "-fast-subminor"],
}


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return fair.out(cmd)


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")


def jl(p):
    return json.loads(Path(p).read_text())


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""):
            h.update(b)
    return h.hexdigest()


def need(gb):
    for line in out(["quota", "-w"]).splitlines():
        if line.startswith("/"):
            used = int(line.split()[1].rstrip("*")) // 1048576
            if used + gb > QUOTA:
                sys.exit(f"quota {used} G + {gb} G over {QUOTA} G")
            log(f"quota {used} G, this step up to {gb} G")
            return
    sys.exit("no quota line")


def remove(p):
    """Delete one of this harness's own products: only inside T, by exact name."""
    p = Path(p)
    assert (
        p.is_absolute()
        and T in p.parents
        and p.name in ("run.ms", "run.ms.flagversions", "score-R.ms")
    ), p
    if p.exists():
        shutil.rmtree(p)


def arm_of(name):
    return name.split("-")[1] if name.startswith("smoke-") else name.split("-")[0]


# ---- prep --------------------------------------------------------------------------------
def prep():
    import yaml

    need(30)
    (T / "K").mkdir(parents=True, exist_ok=True)
    if not (T / "K/copied").exists():
        sh(["cp", "-a", W38 / "K/target-flagged.ms", PRISTINE])
        (T / "K/copied").touch()
    if not (
        T / "K/output"
    ).is_symlink():  # post.sh lists K's CARACal images (layout only)
        (T / "K/output").symlink_to(W38 / "K/output")
    ref = jl(A14 / "input-check.json")["sha256"]
    got = fair.tree_sha(PRISTINE)
    check = {
        "equal": got == ref,
        "files": len(got),
        "differ": sorted(k for k in ref if ref[k] != got.get(k)),
    }
    dump(T / "input-check.json", check)
    log("input", json.dumps(check))
    if not check["equal"]:
        sys.exit(4)
    base = yaml.safe_load(fair.CFG.read_text())
    for arm, extra in EXTRA.items():
        c = yaml.safe_load(fair.CFG.read_text())
        c["image"]["extra_args"] = [*c["image"]["extra_args"], *extra]
        (T / f"cfg-{arm}.yaml").write_text(yaml.safe_dump(c, sort_keys=False))
    # RF's config is the 3.8 check's rF-1 config plus -auto-mask-nmiter 12, and R's is R0s's
    rf1 = yaml.safe_load((W38 / "rF-1/selfcal.yaml").read_text())
    rf1["image"]["extra_args"] = [*rf1["image"]["extra_args"][:-1], *EXTRA["RF"]]
    assert rf1 == yaml.safe_load((T / "cfg-RF.yaml").read_text())
    assert base == yaml.safe_load((W38 / "rW-1/selfcal.yaml").read_text())
    b = jl(V / "BUILD")
    assert b["commit"].startswith(MAIN), b["commit"]
    dump(T / "build.json", {k: v for k, v in b.items()})
    log("prep ok", b["commit"])


# ---- one run -----------------------------------------------------------------------------
def run(name):
    arm = arm_of(name)
    assert arm in EXTRA and (name in RUNS or name.startswith("smoke-")), name
    d = T / name
    if (d / "result.json").exists():
        d.rename(T / f"{name}.invalid-{int(time.time())}")
    if d.exists():
        shutil.move(str(d), str(T / f"{name}.failed-{int(time.time())}"))
    need(60)
    t0 = time.time()
    fair.stage(fair.SMOKE if name.startswith("smoke-") else PRISTINE, d, "fsd")
    stage_s = round(time.time() - t0, 1)
    cmd = ["bash", CPU / "r-cpu.sh", d, V, T / f"cfg-{arm}.yaml", "16"]
    follow = [f"{d}/out/selfcal.log", f"{d}/selfcal/selfcal/*/*/gemclean.log"]
    fair.preread("fsd", d / "run.ms", V)
    env = {
        "SNEL_GEMCLEAN_TRACE": "1",
        "SNEL_WGRIDDER_TIMING": "1",
    }  # as r3rf.py, for attrib.py
    m = fair.MASK["fsd"]
    prov = {"name": name, "arm": arm, "build": jl(V / "BUILD")["commit"], "binding": m, "env": env,
            "cmd": [str(c) for c in cmd], "harness": out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip(),
            "uptime": out(["uptime"]).strip(), "numastat_before": out(["numastat"]), "stage_s": stage_s,
            "quota": out(["quota", "-s"]).strip().splitlines()[-1]}  # fmt: skip
    log("start", name)
    args = []
    for f in follow:
        args += ["--follow", f]
    wd = subprocess.Popen(["bash", str(HERE / "watchdog.sh"), str(d), str(WATCH_S)])
    rc = subprocess.run(["python3", CPU / "sampler.py", d / "sample", "--pin", "0", *args, "--", *m,
                         *map(str, cmd)], env=dict(os.environ, **env), check=False).returncode  # fmt: skip
    wd.terminate()
    wd.wait()
    prov.update(numastat_after=out(["numastat"]), rc=rc)
    dump(d / "provenance.json", prov)
    ms_ = jl(d / "sample/measure.json")
    r = {"name": name, "arm": arm, "commit": prov["build"], "rc": rc, "wall_s": ms_["wall_s"],
         "cpu_s": ms_["cpu_s"], "peak_rss_gb": ms_["peak_rss_gb"],
         "neighbour_mean": ms_["neighbour_cores_mean"], "neighbour_p95": ms_["neighbour_cores_p95"],
         "started": ms_["started"], "stage_s": stage_s, "rusage_children": ms_.get("rusage_children"), "hang": (d / "hang.txt").exists()}  # fmt: skip
    try:
        import attrib

        a = attrib.attribute(d)
        rows = {x["component"]: x["cpu_s"] for x in a["rows"]}
        r["deconvolution_cpu_s"] = rows.get(
            "gemclean: deconvolution (minor+resync)", 0.0
        )
        r["image_cpu_s"] = round(
            sum(v for k, v in rows.items() if k.startswith("gemclean")), 1
        )
        r["attrib_rows"] = rows
    except Exception as e:  # noqa: BLE001  recorded; the run's own measures stand
        r["attrib_error"] = repr(e)
    if rc == 0:
        r["images"] = images(d)
        r["fits"] = {str(p.relative_to(d / "selfcal/selfcal")): sha(p)
                     for p in sorted((d / "selfcal/selfcal").rglob("*.fits"))}  # fmt: skip
    r["valid"] = rc == 0 and ms_["neighbour_cores_mean"] <= MAX_NEIGHBOUR
    dump(d / "result.json", r)
    log(
        "end",
        json.dumps(
            {k: v for k, v in r.items() if k not in ("attrib_rows", "images", "fits")}
        ),
    )
    remove(d / "run.ms")
    remove(d / "run.ms.flagversions")
    if name not in ("R-1", "RF-1") and not name.startswith("smoke-"):
        first = (
            T / f"{arm}-1/result.json"
        )  # rounds 2 and 3 keep their FITS only if they differ
        if rc == 0 and first.exists() and jl(first).get("fits") == r.get("fits"):
            for p in sorted((d / "selfcal/selfcal").glob("*/*/*.fits")):
                p.unlink()
    if rc:
        sys.exit(f"{name} rc={rc}")
    if not r["valid"]:
        sys.exit(5)


def images(d):
    """Per image: cycles, the mask line (both forms), the last cycle's own stop."""
    out_ = {}
    for p in sorted((d / "selfcal/selfcal").glob("*/*/image-report.json")):
        run_ = jl(p).get("run") or {}
        mask_it, form = None, None
        for ln in (p.parent / "gemclean.log").read_text(errors="replace").splitlines():
            for f in ("auto-mask: threshold reached in major iteration",
                      "auto-mask: mask construction ended in major iteration"):  # fmt: skip
                if ln.startswith(f):
                    mask_it, form = (
                        int(ln.split()[-1]),
                        f.split(": ")[1].split(" in ")[0],
                    )
        cyc = run_.get("cycles") or []
        out_[p.parent.name] = {"major_cycles": len(cyc), "mask_iteration": mask_it, "mask_line": form,
                               "last_cycle_stop": cyc[-1]["stop"] if cyc else None, "stop": run_.get("stop"),
                               "components": run_.get("components"), "model_flux": run_.get("model_flux")}  # fmt: skip
    return out_


def done(name):
    p = T / name / "result.json"
    return p.exists() and jl(p).get("valid")


# ---- post and pairs ----------------------------------------------------------------------
def post(name):
    root = T / f"post-{name}"
    if (root / "post/read-Q.json").exists():
        return
    need(40)
    rc = subprocess.run(["bash", HERE / "post-fsd.sh", T, name], check=False).returncode
    remove(root / "post/score-R.ms")
    if rc:
        sys.exit(f"post {name} rc={rc}")


def final_image(a):
    if a.startswith("q3"):
        return W38 / a / "out/img-3-MFS-image.fits"
    return next((T / a / "selfcal/selfcal").glob("*/final/*-MFS-image.fits"))


def differing():
    """Rounds 2 and 3 whose FITS differ from their arm's round 1 (scored as well)."""
    res = {
        n: jl(T / n / "result.json") for n in RUNS if (T / n / "result.json").exists()
    }
    first = {a: res.get(f"{a}-1", {}).get("fits") for a in EXTRA}
    return [
        n
        for n in RUNS[2:]
        if n in res
        and res[n].get("rc") == 0
        and res[n].get("fits") != first[res[n]["arm"]]
    ]


def pairs(smoke=False):
    P = T / ("pairs-smoke" if smoke else "pairs")
    P.mkdir(parents=True, exist_ok=True)
    # the trial scores the 3.8 check's rF-1 (T/arch-rF1, a link): it must reproduce pairs.json's rF-1-q38-1
    arms = ["arch-rF1"] if smoke else ["R-1", "RF-1", *differing()]
    qs = GATED[:1] if smoke else GATED + BESIDE
    for a in qs:
        for k in ("F", "N", "cat"):
            q = P / f"{k}-{a}.json"
            if not q.exists():
                q.write_bytes((W38 / f"post-{a}/post/{k}-Q.json").read_bytes())
    for a in arms:
        for k in ("F", "N", "cat"):
            q = P / f"{k}-{a}.json"
            if not q.exists():
                q.write_bytes((T / f"post-{a}/post/{k}-R.json").read_bytes())
    scatter.prefix = final_image
    todo = [(a, q) for a in arms for q in qs]
    if not smoke:
        todo.append(("RF-1", "R-1"))  # beside
    res = {f"{a}-{b}": scatter.pair(P, a, b) for a, b in todo}
    frozen = jl(scatter.R_POST / "bounds.json")["bounds"]
    assert frozen == jl(W38 / "pairs.json")["bounds"], frozen
    dump(P.parent / ("pairs-smoke.json" if smoke else "pairs.json"), {
        "pairs": res, "bounds": frozen,
        "within_bounds": {k: bounds.read_against(v, frozen) for k, v in res.items()}})  # fmt: skip
    if smoke:
        ref = jl(W38 / "pairs.json")["pairs"]["rF-1-q38-1"]
        dump(P.parent / "pairs-smoke-check.json", {"new": res["arch-rF1-q38-1"], "archived": ref,
                                                   "equal": res["arch-rF1-q38-1"] == ref})  # fmt: skip
        log("pairs smoke check", res["arch-rF1-q38-1"] == ref)
    log("pairs", len(res))


# ---- score -------------------------------------------------------------------------------
def score(smoke=False):
    names = ["smoke-R", "smoke-RF"] if smoke else RUNS
    res = {
        n: jl(T / n / "result.json") for n in names if (T / n / "result.json").exists()
    }
    pj = jl(T / ("pairs-smoke.json" if smoke else "pairs.json"))
    wb = pj["within_bounds"]
    by = {
        a: [
            res[n] for n in names if n in res and res[n]["arm"] == a and res[n]["valid"]
        ]
        for a in EXTRA
    }
    table = {}
    for k in ("wall_s", "cpu_s", "image_cpu_s", "deconvolution_cpu_s", "peak_rss_gb"):
        a, b = [x.get(k) for x in by["R"]], [x.get(k) for x in by["RF"]]
        if a and b and None not in a + b:
            table[k] = {"R": a, "RF": b, "R_median": statistics.median(a), "RF_median": statistics.median(b),
                        "RF_over_R_of_medians": statistics.median(b) / statistics.median(a),
                        "RF_over_R_per_pair": [y / x for x, y in zip(a, b)]}  # fmt: skip
    stages = {}  # every attrib.py row: per-stage CPU medians and RF/R
    for k in sorted({c for x in by["R"] + by["RF"] for c in x.get("attrib_rows", {})}):
        a = [x.get("attrib_rows", {}).get(k) for x in by["R"]]
        b = [x.get("attrib_rows", {}).get(k) for x in by["RF"]]
        if a and b and None not in a + b and statistics.median(a):
            stages[k] = {"R_median": statistics.median(a), "RF_median": statistics.median(b),
                         "RF_over_R": statistics.median(b) / statistics.median(a)}  # fmt: skip
    first = {a: by[a][0].get("fits") if by[a] else None for a in EXTRA}
    identical = {n: res[n].get("fits") == first[res[n]["arm"]] for n in res}
    gate_q = GATED[:1] if smoke else GATED
    verdict = {}
    scored = [names[0], names[1]] + ([] if smoke else differing())
    for n in scored:
        rows = {q: wb.get(f"{n}-{q}") for q in gate_q}
        verdict[n] = {"pairs": {q: (v["missed"] if v else "absent") for q, v in rows.items()},
                      "all_pass": all(v and v.get("comparable") for v in rows.values())}  # fmt: skip
    rf_runs = [n for n in res if res[n]["arm"] == "RF"]
    rf_ok = all(verdict[n]["all_pass"] for n in scored if n in rf_runs) and all(
        identical[n] or n in scored for n in rf_runs
    )
    genuine = {n: all(i["last_cycle_stop"] == "Threshold" for i in res[n].get("images", {}).values())
               for n in res}  # fmt: skip
    counts = rf_ok and (smoke or len(by["RF"]) == 3) and all(genuine.values())
    r = {"runs": {n: {k: v for k, v in x.items() if k not in ("attrib_rows", "fits")} for n, x in res.items()},
         "table": table, "stage_cpu": stages, "rounds_identical_to_round_1": identical, "final_stops_genuine": genuine,
         "verdict_against_q38": verdict,
         "beside_q37": {k: v for k, v in wb.items() if "q37" in k},
         "RF_vs_R": wb.get("RF-1-R-1"),
         "speed_result_counts": counts}  # fmt: skip
    dump(T / ("score-smoke.json" if smoke else "score.json"), r)
    log(
        "score",
        json.dumps(
            {k: r[k] for k in ("table", "verdict_against_q38", "speed_result_counts")}
        ),
    )


if __name__ == "__main__":
    what, args = sys.argv[1], sys.argv[2:]
    if what == "prep":
        prep()
    elif what == "run":
        run(args[0])
    elif what == "done":
        sys.exit(0 if done(args[0]) else 1)
    elif what == "post":
        post(args[0])
    elif what == "differing":
        print(" ".join(differing()))
    elif what == "pairs":
        pairs("smoke" in args)
    elif what == "score":
        score("smoke" in args)
    else:
        sys.exit(__doc__)
