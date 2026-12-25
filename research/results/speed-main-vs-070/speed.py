# SPDX-License-Identifier: MIT
"""speed-main-vs-070 harness (research/speed-main-vs-070.md): R0s, main against v0.7.0.

    python3 speed.py prep            # input copy and check, the v0.7.0 wheel and venv
    python3 speed.py build-main      # resolve origin/main now, build its wheel and venv (recorded)
    python3 speed.py run NAME        # one timed run: V-r<k> or M-r<k>; smoke-V / smoke-M on #65's cut
    python3 speed.py done NAME       # exit 0 when NAME has a valid result
    python3 speed.py compare [smoke] # hashes across arms, the size of any difference, the table

Staging, page-cache treatment, held-out flags and the 16 cores of node 1 are amendment 14's
(fair.py), the measurement is cpu-430's sampler.py on core 0, the run script cpu-430's r-cpu.sh
at 16 threads. Both wheels are built here by the same route: each commit's own
tools/wheel/build.py (distributable baseline, as the CI wheels), one Python, one set of pins.
Exit 5: neighbour load over 4 cores (kept, to repeat).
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
CPU = RES / "cpu-430"
sys.path.insert(0, str(RES / "caracal-compare-430/R0s/fair"))
import fair  # amendment 14's staging

O = Path("/home/gijs/rang-data/outputs")
T = Path(os.environ.get("SPEED_T", O / "20261225-chain/speed"))
A14 = O / "20261221-fair-430"
PRISTINE = T / "K/target-flagged.ms"
SMOKE = T / "K/smoke.ms"
GIT = Path("/home/gijs/Github/rang")
V070 = "3e354051"
MAIN_PIN = "fdd42285"  # main when this job was set up to start; pinned 2026-12-25
CFG = RES / "caracal-compare-430/rang-selfcal-r0s.yaml"
QUOTA = 9500
MAX_NEIGHBOUR = 4.0
NODE1 = list(range(5, 36, 2))
fair.MASK["speed"] = [
    "numactl",
    "--physcpubind=" + ",".join(map(str, NODE1[:16])),
    "--membind=1",
]
PINS = [
    "numpy==2.5.5",
    "astropy==8.0.3",
    "scipy==1.18.1",
    "python-casacore==3.8.1",
    "pyyaml==6.0.5",
]
ENV = dict(os.environ, UV_INDEX_URL="https://pypi.org/simple", CARGO_BUILD_JOBS="16")
KEEP = ("r1",)
WATCH_S = 2400  # about 1.5 x R0s's 16-core wall (1,524 s in g7-nash 10.6)  # rounds whose FITS stay until compare has read them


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


# ---- prep and builds ---------------------------------------------------------------
def prep():
    need(30)
    (T / "K").mkdir(parents=True, exist_ok=True)
    if not (T / "K/copied").exists():
        sh(["cp", "-a", A14 / "K/target-flagged.ms", PRISTINE])
        (T / "K/copied").touch()
    if not SMOKE.exists():
        sh(["cp", "-a", fair.SMOKE, SMOKE])
    ref = json.loads((A14 / "input-check.json").read_text())["sha256"]
    got = fair.tree_sha(PRISTINE)
    check = {"equal": got == ref, "files": len(got),
             "differ": sorted(k for k in ref if ref[k] != got.get(k))}  # fmt: skip
    dump(T / "input-check.json", check)
    log("input", json.dumps(check))
    if not check["equal"]:
        sys.exit(4)
    build("V", V070)


def build(arm, commit):
    """The wheel of COMMIT, built from its own tree with its own tools/wheel/build.py."""
    full = out(["git", "-C", GIT, "rev-parse", commit]).strip()
    v = T / f"venv-{arm}"
    if (v / "BUILD").exists():
        info = json.loads((v / "BUILD").read_text())
        if info["commit"] == full:
            log(arm, "already built", full)
            return
        shutil.move(str(v), str(T / f"venv-{arm}.old-{info['commit'][:8]}"))
    src = Path(f"/home/gijs/Worktrees/rang/speed-src-{full[:8]}")
    if not src.exists():
        sh(["git", "-C", GIT, "worktree", "add", "--detach", src, full])
    w = T / f"wheel-{arm}-{full[:8]}"
    if not (w / "sha256.txt").exists():
        if w.exists():
            shutil.move(str(w), str(T / f"{w.name}.failed-{int(time.time())}"))
        sh(["python3", src / "tools/wheel/build.py", w], env=ENV)
    (whl,) = (w / "dist").glob("*.whl")
    sh(["uv", "venv", "-q", "-p", "3.12", v], env=ENV)
    sh(["uv", "pip", "install", "-q", "-p", v / "bin/python", whl, *PINS], env=ENV)
    so = next(v.glob("lib/python3.12/site-packages/snel/_core*.so"))
    info = {
        "arm": arm, "commit": full, "wheel": str(whl), "wheel_sha256": sha(whl), "so_sha256": sha(so),
        "rustflags_log": out(["grep", "-m3", "-i", "rustflags\\|target-cpu", w / "build.log"]).strip(),
        "simd_dispatch": out([v / "bin/python", "-c",
                              "import json,snel._core as c;print(json.dumps(c.simd_dispatch()))"]).strip(),
        "freeze": out(["uv", "pip", "freeze", "-p", v / "bin/python"]).splitlines(),
    }  # fmt: skip
    dump(v / "BUILD", info)
    log(arm, json.dumps({k: x for k, x in info.items() if k != "freeze"}))


def build_main():
    sh(["git", "-C", GIT, "fetch", "-q", "origin"])
    head = out(["git", "-C", GIT, "rev-parse", "origin/main"]).strip()
    dump(
        T / "main-at-start.json",
        {
            "origin_main": head,
            "pinned": MAIN_PIN,
            "resolved": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        },
    )
    log("main at start", head)
    # 2026-12-25 (coordinator, before any timed run): main pinned at fdd42285 for this job and job 4
    build("M", MAIN_PIN)


# ---- one run -----------------------------------------------------------------------
def run(name):
    arm = name.split("-")[1] if name.startswith("smoke-") else name.split("-")[0]
    assert arm in ("V", "M"), name
    d = T / name
    if (d / "result.json").exists():
        d.rename(T / f"{name}.invalid-{int(time.time())}")
    if d.exists():
        shutil.move(str(d), str(T / f"{name}.failed-{int(time.time())}"))
    need(60)
    v = T / f"venv-{arm}"
    fair.stage(SMOKE if name.startswith("smoke-") else PRISTINE, d, "speed")
    cmd = ["bash", CPU / "r-cpu.sh", d, v, CFG, "16"]
    follow = [f"{d}/out/selfcal.log", f"{d}/selfcal/selfcal/*/*/gemclean.log"]
    fair.preread("speed", d / "run.ms", v)
    m = fair.MASK["speed"]
    prov = {
        "name": name, "arm": arm, "build": json.loads((v / "BUILD").read_text()), "binding": m,
        "cmd": [str(c) for c in cmd], "harness": out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip(),
        "uptime": out(["uptime"]).strip(), "numastat_before": out(["numastat"]),
        "governor": Path("/sys/devices/system/cpu/cpu5/cpufreq/scaling_governor").read_text().strip(),
        "quota": out(["quota", "-s"]).strip().splitlines()[-1],
    }  # fmt: skip
    log("start", name)
    args = []
    for f in follow:
        args += ["--follow", f]
    # watchdog for the suspected PR 650 hang: after WATCH_S, under 0.1 core for a minute stops the run
    wd = subprocess.Popen(["bash", str(HERE / "watchdog.sh"), str(d), str(WATCH_S)])
    rc = subprocess.run(["python3", CPU / "sampler.py", d / "sample", "--pin", "0", *args,
                         "--", *m, *map(str, cmd)], check=False).returncode  # fmt: skip
    wd.terminate()
    wd.wait()
    prov.update(numastat_after=out(["numastat"]), rc=rc)
    dump(d / "provenance.json", prov)
    ms_ = json.loads((d / "sample/measure.json").read_text())
    r = {"name": name, "arm": arm, "commit": prov["build"]["commit"], "rc": rc,
         "wall_s": ms_["wall_s"], "cpu_s": ms_["cpu_s"], "cpu_user_s": ms_["cpu_user_s"],
         "cpu_sys_s": ms_["cpu_sys_s"], "peak_rss_gb": ms_["peak_rss_gb"],
         "neighbour_mean": ms_["neighbour_cores_mean"], "neighbour_p95": ms_["neighbour_cores_p95"],
         "started": ms_["started"]}  # fmt: skip
    r["hashes"] = hashes(d)
    r["rusage_children"] = ms_.get("rusage_children")
    try:  # per-stage CPU from the sampler's per-process samples and log stamps (cpu-430's attrib.py)
        sys.path.insert(0, str(CPU))
        import attrib

        r["stage_cpu_s"] = {
            x["component"]: x["cpu_s"] for x in attrib.attribute(d)["rows"]
        }
    except Exception as e:  # noqa: BLE001  recorded; the run's own measures stand
        r["stage_cpu_error"] = repr(e)
    r["hang"] = (d / "hang.txt").exists()
    r["valid"] = rc == 0 and ms_["neighbour_cores_mean"] <= MAX_NEIGHBOUR
    dump(d / "result.json", r)
    log("end", json.dumps({k: x for k, x in r.items() if k != "hashes"}))
    remove(d / "run.ms")
    remove(d / "run.ms.flagversions")
    if not name.endswith(KEEP) and not name.startswith("smoke-"):
        for p in sorted((d / "selfcal/selfcal").glob("*/*/*.fits")):
            p.unlink()
    if rc:
        sys.exit(f"{name} rc={rc}")
    if not r["valid"]:
        sys.exit(5)


def hashes(d):
    """SHA-256 of every product under selfcal/selfcal except logs and JSON reports, which
    carry times and paths: the FITS and the gain stores."""
    base = d / "selfcal/selfcal"
    return {str(p.relative_to(base)): sha(p) for p in sorted(base.rglob("*"))
            if p.is_file() and p.suffix not in (".log", ".json")}  # fmt: skip


def done(name):
    p = T / name / "result.json"
    return p.exists() and json.loads(p.read_text()).get("valid")


# ---- compare -----------------------------------------------------------------------
def fits_diff(a, b):
    import numpy as np
    from astropy.io import fits

    with fits.open(a) as ha, fits.open(b) as hb:
        x, y = (np.asarray(h[0].data, float) for h in (ha, hb))
        hdr = [k for k in set(ha[0].header) | set(hb[0].header)
               if ha[0].header.get(k) != hb[0].header.get(k)]  # fmt: skip
    dd = x - y
    peak = float(np.nanmax(abs(y)))
    return {"data_equal": bool(np.array_equal(x, y, equal_nan=True)), "header_keys_differ": sorted(hdr),
            "max_abs": float(np.nanmax(abs(dd))), "rms": float(np.sqrt(np.nanmean(dd**2))),
            "max_abs_over_peak": float(np.nanmax(abs(dd))) / peak if peak else None,
            "pixels_differ": int((dd != 0).sum())}  # fmt: skip


def compare(smoke=False):
    import statistics as st

    names = (
        ["smoke-V", "smoke-M"]
        if smoke
        else [f"{a}-r{k}" for k in (1, 2, 3) for a in "VM"]
    )
    res = {
        n: json.loads((T / n / "result.json").read_text())
        for n in names
        if (T / n / "result.json").exists()
    }
    v = [res[n] for n in names if n in res and res[n]["arm"] == "V"]
    m = [res[n] for n in names if n in res and res[n]["arm"] == "M"]
    table = {}
    for key in ("wall_s", "cpu_s", "peak_rss_gb"):
        a, b = [x[key] for x in v], [x[key] for x in m]
        table[key] = {"V": a, "M": b, "V_median": st.median(a), "M_median": st.median(b),
                      "M_over_V_of_medians": st.median(b) / st.median(a),
                      "M_over_V_per_round": [y / x for x, y in zip(a, b)]}  # fmt: skip
    stages = {}
    for k in sorted({c for x in v + m for c in x.get("stage_cpu_s", {})}):
        a, b = (
            [x.get("stage_cpu_s", {}).get(k) for x in v],
            [x.get("stage_cpu_s", {}).get(k) for x in m],
        )
        if None not in a + b and st.median(a):
            stages[k] = {
                "V_median": st.median(a),
                "M_median": st.median(b),
                "M_over_V": st.median(b) / st.median(a),
            }
    hv, hm = v[0]["hashes"], m[0]["hashes"]
    same_v = all(x["hashes"] == hv for x in v)
    same_m = all(x["hashes"] == hm for x in m)
    differ = sorted(k for k in hv.keys() | hm.keys() if hv.get(k) != hm.get(k))
    sizes = {}
    pa, pb = T / v[0]["name"] / "selfcal/selfcal", T / m[0]["name"] / "selfcal/selfcal"
    for k in differ:
        if k.endswith(".fits") and (pa / k).exists() and (pb / k).exists():
            sizes[k] = fits_diff(pb / k, pa / k)  # M - V
    final = "ILTJ153010/final/image"
    img = None
    if (
        (pa / f"{final}-MFS-image.fits").exists()
        and (pb / f"{final}-MFS-image.fits").exists()
        and differ
    ):
        o = T / ("compare-smoke-imgdiff.json" if smoke else "compare-imgdiff.json")
        sh([fair.PY, RES / "cubical-oracle/imgdiff.py", pb / final, pa / final, o])
        img = json.loads(o.read_text())
    r = {"runs": names, "valid": {n: res[n]["valid"] for n in res}, "commits": {"V": v[0]["commit"], "M": m[0]["commit"]},
         "table": table, "stage_cpu": stages, "byte_identical_between_arms": not differ, "within_arm_identical": {"V": same_v, "M": same_m},
         "files": len(hv), "files_differ": differ, "differences": sizes, "imgdiff_final_M_minus_V": img}  # fmt: skip
    dump(T / ("compare-smoke.json" if smoke else "compare.json"), r)
    log(
        "compare",
        json.dumps({k: x for k, x in r.items() if k not in ("differences",)})[:4000],
    )


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "prep":
        prep()
    elif what == "build-main":
        build_main()
    elif what == "run":
        run(sys.argv[2])
    elif what == "done":
        sys.exit(0 if done(sys.argv[2]) else 1)
    elif what == "compare":
        compare("smoke" in sys.argv[2:])
    else:
        sys.exit(__doc__)
