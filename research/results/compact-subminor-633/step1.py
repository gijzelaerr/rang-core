# SPDX-License-Identifier: MIT
"""compact-subminor-633 step 1 (research/compact-subminor-633.md, "Step 1"): R, F, W on T2.

    python3 step1.py build SRC        # release wheel of SRC (a main checkout), venv, BUILD record
    python3 step1.py stage            # input check, real copy, held-out flags
    python3 step1.py runs             # R F, F R, R F, then W; one exclusive hold around this
    python3 step1.py score            # image bounds (4.2) and cost (4.3), receipts

R and F: `python -m snel.gemclean` with R0s round 1's argv (#430 amendment 14's
W-selfcal-summary.json), `-auto-mask-nmiter 2` explicit, F adding `-fast-subminor`.
W: WSClean 3.7 (native nash SIF) with q-fair.sh's image 1, `-no-update-model-required`
and `-auto-mask-nmiter 2`. Every run reads DATA of one staged copy and writes nothing
into it. Each run is measured by sampler.py (cpu-430) outside node 1's 16 cores, with
SNEL_GEMCLEAN_TRACE and SNEL_WGRIDDER_TIMING for R and F, which attrib.py turns into
deconvolution CPU (minor loops, resyncs, corrections, between the gridder calls).
"""

import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent
O = Path("/home/gijs/rang-data/outputs")
T = O / "20261223-compact-subminor-633"
SRC_MS = O / "20261221-fair-430/K/target-flagged.ms"
INPUT_CHECK = RES / "caracal-compare-430/R0s/fair/input-check.json"
HELDOUT = RES / "caracal-compare-430/heldout.py"
PY65 = O / "20261214-caracal-compare-S0/venv/bin/python"
SIF = (
    "/home/gijs/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif"
)
SIF_SHA = "d6b7725359a4648a763f7d5f2bca2dbc83626c025f2a9bdae84c0e7709c191a6"
ARGV = json.loads(
    (RES / "caracal-compare-430/R0s/fair/r1-split/W-selfcal-summary.json").read_text()
)["fields"][0]["rounds"][0]["image"]["argv"]
MASK = [
    "numactl",
    "--physcpubind=" + ",".join(map(str, range(5, 36, 2))),
    "--membind=1",
]
ORDER = ["R1", "F1", "F2", "R2", "R3", "F3", "W"]
MS = T / "run.ms"
sys.path.insert(0, str(HERE))  # attrib.py, sampler.py (from cpu-430)


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return subprocess.run(
        [str(c) for c in cmd], capture_output=True, text=True, check=False
    ).stdout


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def tree_sha(d):
    fs = [
        p for p in sorted(Path(d).rglob("*")) if p.is_file() and p.name != "table.lock"
    ]
    with ThreadPoolExecutor(8) as ex:
        return dict(zip([str(p.relative_to(d)) for p in fs], ex.map(sha, fs)))


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")


def build(src):
    src = Path(src)
    T.mkdir(parents=True, exist_ok=True)
    commit = out(["git", "-C", src, "rev-parse", "HEAD"]).strip()
    assert not out(
        ["git", "-C", src, "status", "--short", "--untracked-files=no"]
    ).strip()
    env = dict(
        os.environ, UV_INDEX_URL="https://pypi.org/simple", CARGO_BUILD_JOBS="16"
    )
    if not (T / "wheel/sha256.txt").exists():
        sh(["python3", src / "tools/wheel/build.py", T / "wheel"], env=env)
    (whl,) = (T / "wheel/dist").glob("*.whl")
    v = T / "venv"
    if not (v / "BUILD").exists():
        sh(["uv", "venv", "-q", "-p", "3.12", v], env=env)
        sh(["uv", "pip", "install", "-q", "-p", v / "bin/python", whl, "numpy==2.5.5",
            "astropy==8.0.3", "scipy==1.18.1", "python-casacore==3.8.1", "pyyaml==6.0.5"],
           env=env)  # fmt: skip
        so = next(v.glob("lib/python3.12/site-packages/snel/_core*.so"))
        dump(v / "BUILD", {"commit": commit, "wheel": str(whl), "wheel_sha256": sha(whl),
                           "so_sha256": sha(so),
                           "freeze": out(["uv", "pip", "freeze", "-p", v / "bin/python"]).splitlines()})  # fmt: skip
    log("build", commit)


def stage():
    ref = json.loads(INPUT_CHECK.read_text())["sha256"]
    got = tree_sha(SRC_MS)
    differ = sorted(k for k in ref if ref[k] != got.get(k))
    check = {"source": str(SRC_MS), "equal": not differ, "files": len(got), "reference_files": len(ref),
             "differ_or_missing": differ, "extra": sorted(set(got) - set(ref))}  # fmt: skip
    dump(T / "input-check.json", check)
    log("input", json.dumps(check))
    if not check["equal"]:
        sys.exit(4)
    if not MS.exists():
        sh([*MASK, "cp", "-a", SRC_MS, MS])
        sh(["chmod", "-R", "u+w", MS])
        sh([*MASK, PY65, HELDOUT, MS])
        sh(["sync", "-f", MS])


SMOKE = (
    O / "20261214-caracal-compare-S0/runs/K/target-flagged.ms"
)  # cpu-430's smoke cut


def argv(arm, name, ms=MS):
    if arm == "W":
        return [
            "apptainer", "exec", SIF, "stdbuf", "-oL", "-eL", "wsclean", "-name", T / name / "image",
            "-field", "0", "-data-column", "DATA", "-weight", "briggs", "0", "-size", "4096", "4096",
            "-padding", "1.3", "-scale", "2.0asec", "-niter", "1000000", "-gain", "0.1",
            "-mgain", "0.9", "-pol", "I", "-channels-out", "3", "-join-channels",
            "-auto-threshold", "0.5", "-auto-mask", "10", "-fit-spectral-pol", "2",
            "-save-source-list", "-no-mf-weighting", "-j", "16", "-abs-mem", "100",
            "-parallel-gridding", "3", "-gridder", "wgridder", "-major-iteration-mode", "single",
            "-no-update-model-required", "-auto-mask-nmiter", "2", ms,
        ]  # fmt: skip
    a = [str(T / "venv/bin/python"), *ARGV[1:]]
    a[a.index("-name") + 1] = str(T / name / "image")
    a[-1] = str(ms)
    a[-1:-1] = ["-auto-mask-nmiter", "2"]
    if ms != MS:  # plumbing smoke: 1024^2 on the smoke cut, nothing read from it
        i = a.index("-size")
        a[i + 1 : i + 3] = ["1024", "1024"]
    if arm == "F":
        a[-1:-1] = ["-fast-subminor"]
    return a


def run_one(name, ms=MS):
    arm = name[0] if not name.startswith("smoke-") else name[6]
    d = T / name
    if (d / "result.json").exists():
        return
    d.mkdir(exist_ok=True)
    cmd = argv(arm, name, ms)
    env = dict(os.environ, OMP_NUM_THREADS="16", OPENBLAS_NUM_THREADS="16", MKL_NUM_THREADS="16",
               RAYON_NUM_THREADS="16")  # fmt: skip
    if arm != "W":
        env.update(SNEL_GEMCLEAN_TRACE="1", SNEL_WGRIDDER_TIMING="1")
    logf = d / ("gemclean.log" if arm != "W" else "image-1.log")
    log("start", name, " ".join(map(str, cmd)))
    with open(logf, "w") as fh:
        fh.write(" ".join(map(str, cmd)) + "\n")
        fh.flush()
        rc = subprocess.run(
            ["python3", HERE / "sampler.py", d / "sample", "--pin", "0", "--follow", logf, "--",
             *MASK, *map(str, cmd)], env=env, stdout=fh, stderr=subprocess.STDOUT, cwd=d, check=False,
        ).returncode  # fmt: skip
    m = json.loads((d / "sample/measure.json").read_text())
    r = {"name": name, "arm": arm, "rc": rc, "wall_s": m["wall_s"], "cpu_s": m["cpu_s"],
         "peak_rss_gb": m["peak_rss_gb"], "neighbour_mean": m["neighbour_cores_mean"],
         "cmd": [str(c) for c in cmd], "uptime": out(["uptime"]).strip()}  # fmt: skip
    r["valid"] = rc == 0 and m["neighbour_cores_mean"] <= 4.0
    dump(d / "result.json", r)
    log("end", json.dumps({k: v for k, v in r.items() if k != "cmd"}))
    if (
        rc and name == "R1"
    ):  # no control: stop; a failed F run is a result (step 1's rule)
        sys.exit(f"{name} rc={rc}")


def smoke():
    """Plumbing only (shared hold): F's argv on the smoke cut, trace lines live, attrib rows."""
    run_one("smoke-F", SMOKE)
    import attrib

    a = attrib.attribute(T / "smoke-F")
    print(json.dumps([(r["component"], r["cpu_s"]) for r in a["rows"]]))
    rep = json.loads((T / "smoke-F/image-report.json").read_text())["run"]
    print(
        json.dumps({k: rep[k] for k in ("resyncs", "work", "seconds", "major_cycles")})
    )


def runs():
    assert sha(SIF) == SIF_SHA
    sh([*MASK, "bash", "-c", 'find "$@" -type f -print0 | xargs -0 cat > /dev/null', "_",
        MS, T / "venv", SIF])  # fmt: skip
    for name in ORDER:
        run_one(name)


def gem(name):
    rep = json.loads((T / name / "image-report.json").read_text())
    run = rep["run"]
    import attrib

    a = attrib.attribute(T / name)
    rows = {r["component"]: r["cpu_s"] for r in a["rows"]}
    dec = rows.get("gemclean: deconvolution (minor+resync)", 0.0)
    # Inclusive (section 4.3: setup, model updates, diagnostics): plus the work between the
    # `cycle k: minor` mark and the next gridder call, attrib's `image (other)`.
    dec_inc = dec + rows.get("gemclean: image (other)", 0.0)
    log_ = (T / name / "gemclean.log").read_text()
    mask_it = None
    for ln in log_.splitlines():
        if ln.startswith(
            (
                "auto-mask: threshold reached in major iteration",
                "auto-mask: mask construction ended in major iteration",
            )
        ):
            mask_it = int(ln.split()[-1])
    return {
        "major_cycles": run["major_cycles"], "components": run["components"],
        "model_flux_report": run["model_flux"], "stop": run["stop"], "mask_iteration": mask_it,
        "resyncs": run["resyncs"], "full_scans": run["work"]["full_scans"],
        "seconds": run["seconds"], "deconvolution_cpu_s": round(dec, 1),
        "deconvolution_inclusive_cpu_s": round(dec_inc, 1),
        "attrib": a["rows"],
    }  # fmt: skip


def wsc(name):
    txt = (T / name / "image-1.log").read_text().splitlines()
    major, mask_it, cur = None, None, 0
    for ln in txt:
        if ln.startswith(" == Deconvolving ("):
            cur = int(ln.split("(")[1].split(")")[0])
        if ln.startswith("Auto-masking threshold reached"):
            mask_it = cur
        if ln.endswith("major iterations were performed."):
            major = int(ln.split()[0])
    import attrib

    a = attrib.attribute(T / name)
    dec = sum(
        r["cpu_s"]
        for r in a["rows"]
        if r["component"].endswith("wsclean deconvolution")
    )
    summ = [ln for ln in txt if ln.startswith("Inversion: ")]
    return {"major_cycles": major, "mask_iteration": mask_it, "deconvolution_cpu_s": round(dec, 1),
            "deconvolution_inclusive_cpu_s": round(dec, 1),
            "summary": summ, "attrib": a["rows"]}  # fmt: skip


def imgdiff(a, b):
    o = T / f"imgdiff-{a}-{b}.json"
    sh(
        [
            T / "venv/bin/python",
            RES / "cubical-oracle/imgdiff.py",
            T / a / "image",
            T / b / "image",
            o,
        ]
    )
    return json.loads(o.read_text())


def score():
    res, ok = {}, {}
    for name in ORDER:
        p = T / name / "result.json"
        res[name] = (
            json.loads(p.read_text()) if p.exists() else {"name": name, "rc": None}
        )
        try:
            res[name].update(wsc(name) if name == "W" else gem(name))
            ok[name] = res[name]["rc"] == 0
        except Exception as e:  # noqa: BLE001  a failed run is a result, recorded as such
            res[name]["error"] = repr(e)
            ok[name] = False
    bounds = {}
    for name in ORDER[:-1]:
        if not (ok[name] and ok["W"]):
            bounds[name] = {"checks": {}, "all": False, "failed_run": True}
            continue
        d = imgdiff(name, "W")
        g, w = res[name], res["W"]
        checks = {
            "mask_iteration_matches": g["mask_iteration"] == w["mask_iteration"],
            "major_within_one": abs(g["major_cycles"] - w["major_cycles"]) <= 1,
            "model_flux_within_1pc": abs(d["model_sum_ratio"] - 1) <= 0.01,
            "diff_rms_le_0.10_sigma_w": d["diff_rms_over_resid_b"] <= 0.10,
            "sigma_within_1pc": abs(d["resid_rrms_ratio"] - 1) <= 0.01,
            "peak_within_1pc": abs(d["peak_ratio"] - 1) <= 0.01,
        }
        bounds[name] = {"imgdiff": d, "checks": checks, "all": all(checks.values())}
    pairs = [
        (f, r) for f, r in [("F1", "R1"), ("F2", "R2"), ("F3", "R3")] if ok[f] and ok[r]
    ]

    def ratio(key):
        rs = [res[f][key] / res[r][key] for f, r in pairs]
        return {
            "pairs": pairs,
            "rounds": [round(x, 4) for x in rs],
            "median": round(statistics.median(rs), 4) if rs else None,
        }

    keys = (
        "deconvolution_cpu_s",
        "deconvolution_inclusive_cpu_s",
        "cpu_s",
        "wall_s",
        "peak_rss_gb",
    )
    cost = {k: ratio(k) for k in keys}
    f_all = all(bounds[n]["all"] for n in ("F1", "F2", "F3"))
    out_ = {"runs": {k: {x: v for x, v in r.items() if x != "attrib"} for k, r in res.items()},
            "bounds": bounds, "cost_F_over_R": cost,
            "verdict_F": "meets the image bounds" if f_all else "fails the image bounds",
            "build": json.loads((T / "venv/BUILD").read_text()),
            "input_check": json.loads((T / "input-check.json").read_text())}  # fmt: skip
    out_["build"].pop("freeze", None)
    rec = HERE / "receipts"
    rec.mkdir(exist_ok=True)
    dump(rec / "step1.json", out_)
    for name in ORDER:
        if "attrib" in res[name]:
            dump(rec / f"attrib-{name}.json", {"rows": res[name]["attrib"]})
    print(json.dumps({"verdict_F": out_["verdict_F"], "cost": cost,
                      "bounds": {k: v["checks"] for k, v in bounds.items()}}, indent=1))  # fmt: skip


if __name__ == "__main__":
    {
        "build": lambda: build(sys.argv[2]),
        "stage": stage,
        "smoke": smoke,
        "runs": runs,
        "score": score,
    }[sys.argv[1]]()
