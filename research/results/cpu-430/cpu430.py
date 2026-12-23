# SPDX-License-Identifier: MIT
"""cpu-430 harness (research/cpu-attribution-430.md): R0s, R against Q-conv, CPU by component.

    python3 cpu430.py prep          # input copy and check, numba cache, main's wheel, venvs, py-spy
    python3 cpu430.py smoke         # the harness on #65's 300 s cut (nothing read from it)
    python3 cpu430.py run NAME      # one run: P-W, P-M, P-Q or S-N<threads>-r<round>
    python3 cpu430.py done NAME     # whether NAME has a valid result (exit 0) or not (1)

Staging, page-cache treatment and the held-out flags are amendment 14's (fair.py). Each
run is measured by sampler.py, outside the run's mask on core 0. chain.sh holds one
exclusive heavy_lock per run. Exit 5: neighbour load over 4 cores (kept, to repeat).
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent
FAIR = RES / "caracal-compare-430/R0s/fair"
sys.path.insert(0, str(FAIR))
import fair  # constants and staging of amendment 14

O = Path("/home/gijs/rang-data/outputs")
T = O / "20261223-cpu-430"
A14 = O / "20261221-fair-430"
PRISTINE = T / "K/target-flagged.ms"
COMMIT = "ef26764b"
NC = T / "numba-cache"
CFG = RES / "caracal-compare-430/rang-selfcal-r0s.yaml"
QUOTA = 9500
MAX_NEIGHBOUR = 4.0
NODE1 = list(range(5, 36, 2))
SPY_VENV = T / "venv-spy"


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return fair.out(cmd)


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")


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


def mask(n):
    return ["numactl", "--physcpubind=" + ",".join(map(str, NODE1[:n])), "--membind=1"]


def remove(p):
    """Delete one of this harness's own run products: only inside T, by exact path."""
    p = Path(p)
    assert (
        p.is_absolute()
        and T in p.parents
        and p.name in ("run.ms", "run.ms.flagversions")
    ), p
    if p.exists():
        shutil.rmtree(p)


# ---- prep ------------------------------------------------------------------------
def prep():
    need(70)
    (T / "K").mkdir(parents=True, exist_ok=True)
    if not (T / "K/copied").exists():
        sh(["cp", "-a", A14 / "K/target-flagged.ms", PRISTINE])
        (T / "K/copied").touch()
    ref = json.loads((A14 / "input-check.json").read_text())["sha256"]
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
    if not NC.exists():
        sh(["cp", "-a", A14 / "numba-cache", NC])
    for k, s in (
        ("native", "d6b7725359a4648a763f7d5f2bca2dbc83626c025f2a9bdae84c0e7709c191a6"),
    ):
        assert sha(fair.SIF[k]) == s, k
    build()


def build():
    src = Path(os.environ.get("CPU430_SRC", "/home/gijs/Worktrees/rang/cpu-430"))
    head = out(["git", "-C", src, "rev-parse", "HEAD"]).strip()
    code = out(["git", "-C", src, "diff", "--stat", COMMIT, "HEAD", "--", "core", "src", "python",
                "Cargo.toml", "Cargo.lock", "pyproject.toml", ".cargo"]).strip()  # fmt: skip
    assert not code, f"build tree's code differs from {COMMIT}: {code}"
    env = dict(
        os.environ, UV_INDEX_URL="https://pypi.org/simple", CARGO_BUILD_JOBS="16"
    )
    if not (T / "wheel-main/sha256.txt").exists():
        sh(["python3", src / "tools/wheel/build.py", T / "wheel-main"], env=env)
    (whl,) = (T / "wheel-main/dist").glob("*.whl")
    v = T / "venv-M"
    if not (v / "BUILD").exists():
        sh(["uv", "venv", "-q", "-p", "3.12", v], env=env)
        sh(["uv", "pip", "install", "-q", "-p", v / "bin/python", whl, "numpy==2.5.5",
            "astropy==8.0.3", "scipy==1.18.1", "python-casacore==3.8.1", "pyyaml==6.0.5"],
           env=env)  # fmt: skip
        so = next(v.glob("lib/python3.12/site-packages/snel/_core*.so"))
        info = {
            "commit": COMMIT, "tree_head": head, "wheel": str(whl), "wheel_sha256": sha(whl),
            "so_sha256": sha(so),
            "simd_dispatch": out([v / "bin/python", "-c",
                                  "import json,snel._core as c;print(json.dumps(c.simd_dispatch()))"]).strip(),
            "freeze": out(["uv", "pip", "freeze", "-p", v / "bin/python"]).splitlines(),
        }  # fmt: skip
        dump(v / "BUILD", info)
        log("M", json.dumps({k: x for k, x in info.items() if k != "freeze"}))
    if not (SPY_VENV / "bin/py-spy").exists():
        sh(["uv", "venv", "-q", "-p", "3.12", SPY_VENV], env=env)
        sh(
            [
                "uv",
                "pip",
                "install",
                "-q",
                "-p",
                SPY_VENV / "bin/python",
                "py-spy==0.4.1",
            ],
            env=env,
        )


# ---- one run -----------------------------------------------------------------------
def spec(name):
    """(arm, threads, profile) of a run name."""
    if name in ("P-W", "P-M", "P-Q"):
        return name[2], 16, True
    if name.startswith("S-N"):
        n = int(name[3:].split("-")[0])
        assert n in (4, 8, 12, 16), name
        return "M", n, False
    if name.startswith("smoke-"):
        return name[6], 16, True
    sys.exit(f"run name {name}")


def venv(arm):
    return {"W": A14 / "venv-W", "M": T / "venv-M"}[arm]


def run(name, src=None):
    arm, n, profile = spec(name)
    d = T / name
    if (d / "result.json").exists():
        d.rename(T / f"{name}.invalid-{int(time.time())}")
    if d.exists():
        shutil.move(str(d), str(T / f"{name}.failed-{int(time.time())}"))
    need(60)
    m = mask(n)
    fair.MASK["cpu"] = m
    fair.stage(src or PRISTINE, d, "cpu")
    env = {}
    if arm == "Q":
        files = [Path(fair.SIF["native"]), Path(fair.FMT)]
        env = {"SIF": fair.SIF["native"], "GRIDDER": "wgridder", "PG": "3", "NC": str(NC),
               "DT": "2", "ST": "8", "AMN": "12"}  # fmt: skip
        cmd = [
            "bash",
            HERE / "q-cpu.sh",
            d,
            "image-1",
            "solve-1",
            "image-2",
            "solve-2",
            "image-3",
        ]
        follow = [f"{d}/out/*.log", f"{d}/out/qclogs-*/*"]
    else:
        files = [venv(arm)]
        cmd = ["bash", HERE / "r-cpu.sh", d, venv(arm), CFG, str(n)]
        follow = [f"{d}/out/selfcal.log", f"{d}/selfcal/selfcal/*/*/gemclean.log"]
        if profile:
            env = {
                "SNEL_PROFILE": "1",
                "SNEL_GEMCLEAN_TRACE": "1",
                "SNEL_WGRIDDER_TIMING": "1",
            }
            if arm == "M":
                env["SPY"] = str(SPY_VENV / "bin/py-spy")
    fair.preread("cpu", d / "run.ms", *files)
    prov = {
        "name": name, "arm": arm, "threads": n, "profile": profile, "binding": m,
        "cmd": [str(c) for c in cmd], "env": env,
        "harness": out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip(),
        "uptime": out(["uptime"]).strip(), "numastat_before": out(["numastat"]),
        "governor": Path("/sys/devices/system/cpu/cpu5/cpufreq/scaling_governor").read_text().strip(),
        "quota": out(["quota", "-s"]).strip().splitlines()[-1],
    }  # fmt: skip
    log("start", name, json.dumps({k: prov[k] for k in ("arm", "threads", "profile")}))
    args = []
    for f in follow:
        args += ["--follow", f]
    rc = subprocess.run(["taskset", "-c", "0", "python3", HERE / "sampler.py", d / "sample", *args,
                         "--", *m, *map(str, cmd)], env=dict(os.environ, **env),
                        check=False).returncode  # fmt: skip
    prov.update(numastat_after=out(["numastat"]), rc=rc)
    dump(d / "provenance.json", prov)
    ms_ = json.loads((d / "sample/measure.json").read_text())
    steps = {}
    for line in (d / "out/steps.tsv").read_text().splitlines():
        k, a, b, _ = line.split("\t")
        steps[k] = round(float(b) - float(a), 1)
    r = {"name": name, "arm": arm, "threads": n, "profile": profile, "rc": rc,
         "wall_s": ms_["wall_s"], "cpu_s": ms_["cpu_s"], "cpu_user_s": ms_["cpu_user_s"],
         "cpu_sys_s": ms_["cpu_sys_s"], "peak_rss_gb": ms_["peak_rss_gb"],
         "neighbour_mean": ms_["neighbour_cores_mean"], "neighbour_p95": ms_["neighbour_cores_p95"],
         "rusage_children": ms_["rusage_children"], "steps": steps, "started": ms_["started"]}  # fmt: skip
    if arm != "Q":
        r.update(r_summary(d))
    r["valid"] = rc == 0 and ms_["neighbour_cores_mean"] <= MAX_NEIGHBOUR
    dump(d / "result.json", r)
    log(
        "end",
        json.dumps(
            {
                k: v
                for k, v in r.items()
                if k not in ("rounds", "fits", "rusage_children")
            }
        ),
    )
    remove(d / "run.ms")
    remove(d / "run.ms.flagversions")
    if not profile:  # the hashes are in the summary; the images are not read again
        for p in sorted((d / "selfcal/selfcal").glob("*/*/*.fits")):
            p.unlink()
    if rc:
        sys.exit(f"{name} rc={rc}")
    if not r["valid"]:
        sys.exit(5)


def r_summary(d):
    """Per-step walls and gemclean's own timers from the selfcal summary, and whether the
    images equal amendment 14's r1-W by SHA-256."""
    st = json.loads((d / "selfcal/state.json").read_text())
    summ = None
    for v in (
        st.get("stages", {}).values() if isinstance(st.get("stages"), dict) else []
    ):
        if isinstance(v, dict) and "summary" in v:
            summ = v["summary"]
    if summ is None:
        summ = st
    (d / "selfcal-state.json").write_text(json.dumps(st, indent=1))
    f = find_fields(st)
    ref = json.loads((FAIR / "r1-split/W-selfcal-summary.json").read_text())["fields"][
        0
    ]
    res = {"rounds": [], "fits": {}}
    for k, rd in enumerate(f["rounds"]):
        rep = json.loads(
            (
                d / f"selfcal/selfcal/{f['field']}/round-{k + 1}/image-report.json"
            ).read_text()
        )
        res["rounds"].append({
            "image": rd["image"]["wall_seconds"], "model": rd["model"]["wall_seconds"],
            "predict": rd["model"].get("predict_seconds"), "solve": rd["solve"]["wall_seconds"],
            "solver_flags": rd["solve"]["settings"].get("solver_flags", {}).get("seconds"),
            "apply": rd["apply"]["wall_seconds"], "gemclean_seconds": rep.get("seconds"),
            "gemclean_threads": rep.get("threads"),
        })  # fmt: skip
        res["fits"][f"round-{k + 1}"] = (
            rd["image"]["files"] == ref["rounds"][k]["image"]["files"]
        )
    rep = json.loads(
        (d / f"selfcal/selfcal/{f['field']}/final/image-report.json").read_text()
    )
    res["final"] = {"image": f["final_image"]["wall_seconds"], "gemclean_seconds": rep.get("seconds"),
                    "gemclean_threads": rep.get("threads"), "clean": f["final_image"].get("clean")}  # fmt: skip
    res["fits"]["final"] = f["final_image"]["files"] == ref["final_image"]["files"]
    return res


def find_fields(o):
    if isinstance(o, dict):
        if (
            "fields" in o
            and isinstance(o["fields"], list)
            and o["fields"]
            and "rounds" in o["fields"][0]
        ):
            return o["fields"][0]
        for v in o.values():
            r = find_fields(v)
            if r:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find_fields(v)
            if r:
                return r
    return None


def done(name):
    p = T / name / "result.json"
    return p.exists() and json.loads(p.read_text()).get("valid")


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "prep":
        prep()
    elif what == "smoke":
        for arm in sys.argv[2:] or ["M", "Q"]:
            run(f"smoke-{arm}", src=fair.SMOKE)
    elif what == "run":
        run(sys.argv[2])
    elif what == "done":
        sys.exit(0 if done(sys.argv[2]) else 1)
    else:
        sys.exit(__doc__)
