# SPDX-License-Identifier: MIT
"""caracal-compare-430 amendment 14: the fair cost rerun of row R0s, arms Q and R.

    python fair.py prep            # input copy and check, both snelkat venvs, a smoke
    python fair.py search          # Q's settings, the core mask, by the frozen rule
    python fair.py run rN-ARM      # one timed run; ARM Q (WSClean + QuartiCal),
                                   # W (snelkat's CI wheel), V (snelkat, x86-64-v3)

chain.sh runs each under its own exclusive heavy_lock hold. Exit 4: the input is not
equivalent; exit 5: the neighbour load broke the validity rule.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parents[2]
O = Path("/home/gijs/rang-data/outputs")
T = O / "20261221-fair-430"
CAND = O / "20261219-tier1-K-threaded/r1-K/K/target-flagged.ms"
R0S = O / "20261216-caracal-compare-R0s/runs"
BASE_MAN = O / "20261205-selfcal-caracal-65/base.ms.manifest.json"
PRISTINE = T / "K/target-flagged.ms"
PY = str(O / "20261214-caracal-compare-S0/venv/bin/python")
SMOKE = O / "20261214-caracal-compare-S0/runs/K/target-flagged.ms"
COMMIT = "4846ab736849d85e83a706c25be7c5a8cacc3c85"
SRC = Path("/home/gijs/Worktrees/rang/fair-build-4846ab73")
WHEEL = T / "wheel-ci/snelkat-0.6.0-cp310-abi3-manylinux_2_28_x86_64.whl"
WHEEL_SHA = "612d7c6edac0c8a766d59c113c203985c57ddc03177d6ceae3cf29925194b84e"
SIFD = "/home/gijs/rang-data/oracles/wsclean-native-nash/"
SIF = {
    "native": SIFD + "rang-wsclean-native-nash_3.7.sif",
    "nfftw": SIFD + "rang-wsclean-native-nash-fftw_3.7.sif",
}
FMT = "/home/gijs/rang-data/oracle-images/rang-formats-oracle_20261030.sif"
MASK = {
    "old": ["taskset", "-c", "20-35"],
    "node1": ["numactl", "--physcpubind=" + ",".join(map(str, range(5, 36, 2))),
              "--membind=1"],
}  # fmt: skip
NC = T / "numba-cache"
CFG = HERE.parent.parent / "rang-selfcal-r0s.yaml"
QUOTA = 9800
MAX_NEIGHBOUR = 4.0
REF_B = "n-image"  # amendment 14.9
LIMIT = 8100  # s of search after which no further optional candidate starts


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                          check=False).stdout  # fmt: skip


def need(gb):
    for line in out(["quota", "-w"]).splitlines():
        if line.startswith("/"):
            used = int(line.split()[1].rstrip("*")) // 1048576
            if used + gb > QUOTA:
                sys.exit(f"quota {used} G + {gb} G over {QUOTA} G")
            log(f"quota {used} G, this step up to {gb} G")
            return
    sys.exit("no quota line")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def tree_sha(d):
    fs = [p for p in sorted(Path(d).rglob("*")) if p.is_file() and p.name != "table.lock"]
    with ThreadPoolExecutor(8) as ex:
        return dict(zip([str(p.relative_to(d)) for p in fs], ex.map(sha, fs)))


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1) + "\n")


def pt():
    from casacore import tables

    return tables


def prep65():
    sys.path.insert(0, str(RES / "selfcal-caracal-65"))
    import prep

    return prep


# ---- staging: a real copy, B flagged, written under the run's own mask -------------
def stage(src, run, mask):
    ms = run / "run.ms"
    run.mkdir(parents=True)
    sh([*MASK[mask], "cp", "-a", src, ms])
    if ms.is_symlink() or not ms.is_dir():
        sys.exit(f"{ms} is not a real copy")
    sh(["chmod", "-R", "u+w", ms])
    sh([*MASK[mask], PY, HERE.parent.parent / "heldout.py", ms])
    sh(["sync", "-f", ms])


def preread(mask, *paths):
    """The page-cache treatment of every arm: read the input MS and the arm's own
    program files in full under the run's mask, then time."""
    sh([*MASK[mask], "bash", "-c",
        'find "$@" -type f -print0 | xargs -0 cat > /dev/null', "_", *paths])  # fmt: skip


def measured(name, run, mask, cmd, env=None):
    e = dict(os.environ, **(env or {}))
    prov = {
        "name": name, "mask": mask, "binding": MASK[mask], "cmd": [str(c) for c in cmd],
        "env": env or {}, "harness": out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip(),
        "uptime": out(["uptime"]).strip(), "numastat_before": out(["numastat"]),
        "meminfo_before": out(["numactl", "--hardware"]),
        "governor": Path("/sys/devices/system/cpu/cpu20/cpufreq/scaling_governor").read_text().strip(),
    }  # fmt: skip
    mj = run / "measure.json"
    log("start", name)
    rc = subprocess.run([*MASK[mask], "python3", str(RES / "selfcal-caracal-65/measure.py"),
                         str(mj), "--", *map(str, cmd)], env=e, check=False).returncode  # fmt: skip
    prov.update(numastat_after=out(["numastat"]), rc=rc,
                meminfo_after=out(["numactl", "--hardware"]))  # fmt: skip
    dump(run / "provenance.json", prov)
    m = json.loads(mj.read_text())
    steps = {}
    for line in (run / "out/steps.tsv").read_text().splitlines():
        n, a, b, _ = line.split("\t")
        steps[n] = round(float(b) - float(a), 1)
    r = {"name": name, "mask": mask, "env": env or {}, "wall_s": m["wall_s"],
         "cpu_s": m["cpu_s"], "peak_rss_gb": m["peak_rss_gb"],
         "neighbour_mean": m["neighbour_cores_mean"], "neighbour_p95": m["neighbour_cores_p95"],
         "steps": steps, "rc": rc, "started": m["started"]}  # fmt: skip
    dump(run / "result.json", r)
    log("end", json.dumps(r))
    if rc:
        sys.exit(f"{name} rc={rc}")
    r["valid"] = m["neighbour_cores_mean"] <= MAX_NEIGHBOUR
    return r


# ---- prep --------------------------------------------------------------------------
def flag_equal():
    """The candidate's FLAG with B set against the FLAG of R0s's own R copy of R0's
    original, saved before snelkat's first write (rang_original)."""
    import numpy as np

    prep = prep65()
    a = pt().table(str(PRISTINE), ack=False)
    b = pt().table(str(R0S / "R/run.ms.flagversions/flags.rang_original"), ack=False)
    B = prep.held_out(1024)
    n, diff, fa = a.nrows(), 0, 0
    assert n == b.nrows()
    for r in range(0, n, 20000):
        k = min(20000, n - r)
        x, y = a.getcol("FLAG", r, k), b.getcol("FLAG", r, k)
        x[:, B, :] = True
        diff += int((x != y).sum())
        fa += int(x.sum())
    fr = int((a.getcol("FLAG_ROW") != b.getcol("FLAG_ROW")).sum())
    res = {"rows": n, "flag_cells_differ": diff, "flagged_with_B": fa,
           "flag_row_differ": fr, "cells": n * 1024 * 4}  # fmt: skip
    res["flagged_fraction"] = fa / res["cells"]
    assert np.isfinite(res["flagged_fraction"])
    return res


def check_input():
    ref = R0S / "R/run.ms"
    man = json.loads(BASE_MAN.read_text())["sha256"]
    a, orig = tree_sha(PRISTINE), tree_sha(CAND)
    res = {"copy_equals_candidate": a == orig, "sha256": a}
    # Bulk columns: DATA, UVW, WEIGHT_SPECTRUM, WEIGHT, SIGMA tiles as in R0s's copy.
    names = ["table.f0", "table.f0_TSM0", "table.f13_TSM0", "table.f15_TSM0", "table.f16",
             "table.f16i", "table.f17", "table.f17i"]  # fmt: skip
    with ThreadPoolExecutor(8) as ex:
        b = dict(zip(names, ex.map(lambda n: sha(ref / n), names)))
    res["same_as_R0s_copy"] = {n: a[n] == b[n] for n in names}
    res["same_as_base_manifest"] = {n: a[n] == man.get(n) for n in names}
    import numpy as np

    x, y = pt().table(str(PRISTINE), ack=False), pt().table(str(ref), ack=False)
    cols = [c for c in x.colnames() if c not in ("DATA", "FLAG", "WEIGHT_SPECTRUM",
                                                 "FLAG_CATEGORY", "FLAG_ROW")]  # fmt: skip
    res["columns"] = [x.colnames(), y.colnames()]
    res["scalar_columns_equal"] = {
        c: bool(np.array_equal(x.getcol(c), y.getcol(c))) for c in cols if c in y.colnames()
    }
    for s in ("SPECTRAL_WINDOW", "FIELD", "ANTENNA"):
        for c in {"SPECTRAL_WINDOW": ["CHAN_FREQ"], "FIELD": ["PHASE_DIR"],
                  "ANTENNA": ["POSITION"]}[s]:  # fmt: skip
            u = pt().table(f"{PRISTINE}/{s}", ack=False).getcol(c)
            v = pt().table(f"{ref}/{s}", ack=False).getcol(c)
            res["scalar_columns_equal"][f"{s}.{c}"] = bool(np.array_equal(u, v))
    res["flags"] = flag_equal()
    res["equivalent"] = (
        res["copy_equals_candidate"]
        and all(res["same_as_R0s_copy"].values())
        and all(res["scalar_columns_equal"].values())
        and res["flags"]["flag_cells_differ"] == 0
        and res["flags"]["flag_row_differ"] == 0
    )
    dump(T / "input-check.json", res)
    log("input", json.dumps({k: v for k, v in res.items() if k not in ("sha256", "columns")}))
    return res["equivalent"]


def build():
    if not SRC.exists():
        sh(["git", "-C", "/home/gijs/Github/rang", "fetch", "-q", "origin"])
        sh(["git", "-C", "/home/gijs/Github/rang", "worktree", "add", "-q", "--detach", SRC, COMMIT])
    assert out(["git", "-C", SRC, "rev-parse", "HEAD"]).strip() == COMMIT
    assert not out(["git", "-C", SRC, "status", "--short"]).strip()
    assert sha(WHEEL) == WHEEL_SHA
    env = dict(os.environ, UV_INDEX_URL="https://pypi.org/simple", CARGO_BUILD_JOBS="16")
    if not (T / "wheel-v3/sha256.txt").exists():
        sh(["python3", SRC / "tools/wheel/build.py", T / "wheel-v3", "--target-cpu", "x86-64-v3"],
           env=env)  # fmt: skip
    (v3,) = (T / "wheel-v3/dist").glob("*.whl")
    for arm, whl in (("W", WHEEL), ("V", v3)):
        v = T / f"venv-{arm}"
        if not (v / "BUILD").exists():
            sh(["uv", "venv", "-q", "-p", "3.12", v], env=env)
            sh(["uv", "pip", "install", "-q", "-p", v / "bin/python", whl, "numpy==2.5.5",
                "astropy==8.0.3", "scipy==1.18.1", "python-casacore==3.8.1", "pyyaml==6.0.5"],
               env=env)  # fmt: skip
            so = next(v.glob("lib/python3.12/site-packages/snel/_core*.so"))
            d = subprocess.run(["objdump", "-d", str(so)], capture_output=True, text=True,
                               check=True).stdout  # fmt: skip
            info = {
                "commit": COMMIT, "wheel": str(whl), "wheel_sha256": sha(whl), "so_sha256": sha(so),
                "ymm_instructions": sum("%ymm" in x for x in d.splitlines()),
                "fma_instructions": sum("vfm" in x or "vfnm" in x for x in d.splitlines()),
                "simd_dispatch": out([v / "bin/python", "-c",
                                      "import json,snel._core as c;print(json.dumps(c.simd_dispatch()))"]).strip(),
                "freeze": out(["uv", "pip", "freeze", "-p", v / "bin/python"]).splitlines(),
            }  # fmt: skip
            dump(v / "BUILD", info)
            log(arm, json.dumps({k: x for k, x in info.items() if k != "freeze"}))


def prep():
    need(90)
    T.mkdir(exist_ok=True)
    (T / "K").mkdir(exist_ok=True)
    if not (T / "K/copied").exists():
        sh(["cp", "-a", CAND, PRISTINE])
        (T / "K/copied").touch()
    if not (T / "K/output").exists():
        (T / "K/output").symlink_to(O / "20261214-caracal-compare-R0/runs/K/output")
    for k, s in (("native", "d6b7725359a4648a763f7d5f2bca2dbc83626c025f2a9bdae84c0e7709c191a6"),
                 ("nfftw", "022dd7f9bb8eef8bd92a11ce29de5d0c486d5637555d1676de3a093771ea67bd")):  # fmt: skip
        assert sha(SIF[k]) == s, k
    if not check_input():
        log("INPUT-NOT-EQUIVALENT")
        sys.exit(4)
    build()
    if not NC.exists():  # the cache the 2026-12-18 runs used (same SIF, filled on nash)
        sh(["cp", "-a", "/tmp/numba", NC])
    for arm in ("W", "V"):  # smoke on #65's 300 s cut; its times are not used
        run = T / f"smoke-{'wheel' if arm == 'W' else 'v3'}"
        if not (run / "result.json").exists():
            stage(SMOKE, run, "old")
            measured(run.name, run, "old", ["bash", HERE / "r-fair.sh", run, T / f"venv-{arm}", CFG])


# ---- search ------------------------------------------------------------------------
def q_env(s, layout):
    e = {"SIF": SIF[s["sif"]], "GRIDDER": s["gridder"], "PG": str(s["pg"]), "NC": str(NC),
         "DT": str(layout[0]), "ST": str(layout[1])}  # fmt: skip
    if s.get("pdec"):
        e["PDEC"] = str(s["pdec"])
    if s.get("preo"):
        e["PREO"] = str(s["preo"])
    return e


def restore_flags(ms):
    a, b = pt().table(str(T / "search/flag-table"), ack=False), pt().table(str(ms), readonly=False, ack=False)
    for r in range(0, a.nrows(), 20000):
        k = min(20000, a.nrows() - r)
        b.putcol("FLAG", a.getcol("FLAG", r, k), r, k)
        b.putcol("FLAG_ROW", a.getcol("FLAG_ROW", r, k), r, k)
    b.close()
    sh(["sync", "-f", ms])


def add_columns(ms):
    """MODEL_DATA and CORRECTED_DATA, filled, so that no candidate pays for making them."""
    t = pt().table(str(ms), readonly=False, ack=False)
    dm = t.getdminfo("DATA")
    for c in ("MODEL_DATA", "CORRECTED_DATA"):
        d = t.getcoldesc("DATA")
        d["comment"] = c
        dm["NAME"] = c
        t.addcols(pt().maketabdesc(pt().makecoldesc(c, d)), dm)
        for r in range(0, t.nrows(), 20000):
            k = min(20000, t.nrows() - r)
            t.putcol(c, t.getcol("DATA", r, k), r, k)
    t.close()


def compare_image(ref, oth):
    """compare.py's cleaned rule; it reads img-TAG-*.fits, the arm writes img-1-TAG-*."""
    for d in (ref, oth):
        for p in Path(d).glob("img-1-*.fits"):
            q = p.with_name("img-" + p.name[len("img-1-"):])
            if not q.is_symlink():
                q.symlink_to(p.name)
    r = out([PY, RES / "native-oracles/compare.py", "wsclean", ref, oth, "clean"])
    return json.loads(r.strip().splitlines()[-1])


def compare_gains(a, b):
    import numpy as np

    sys.path.insert(0, str(RES / "selfcal-caracal-65"))
    import score

    ga, va, _, _ = score.read_gains(a)
    gb, vb, _, _ = score.read_gains(b)
    ok = va & vb
    d = float(np.max(np.abs(gb[ok] - ga[ok]) / np.abs(ga[ok]))) if ok.any() else None
    same = bool(np.array_equal(va, vb))
    return {"max_rel": d, "valid_equal": same, "pass": same and d is not None and d <= 1e-3}


def search():
    S = T / "search"
    ms = S / "run.ms"
    need(120)
    if not (S / "ready").exists():
        stage(PRISTINE, S, "old")
        add_columns(ms)
        t = pt().table(str(ms), ack=False)
        t.select("FLAG,FLAG_ROW").copy(str(S / "flag-table"), deep=True).close()
        t.close()
        sh(["sync", "-f", ms])
        (S / "ready").touch()
        dump(S / "results.json", {"t0": time.time(), "runs": [], "dropped": []})
    st = json.loads((S / "results.json").read_text())

    def done(n):
        return next((r for r in st["runs"] if r["name"] == n), None)

    def go(name, step, s, layout, mask, ref=None):
        """One candidate step. Its run directory is S/NAME, whose run.ms is S's."""
        if r := done(name):
            return r
        d = S / name
        d.mkdir(exist_ok=True)
        e = q_env(s, layout)
        r = json.loads((d / "result.json").read_text()) if (d / "result.json").exists() else None
        if r and r["rc"] and r["env"] == e and r["mask"] == mask:
            # The tool itself refused the setting: recorded, never a candidate.
            r.update(step=step, settings=s, layout=layout, valid=True, eligible=False,
                     failed=(d / "out" / f"{step}.log").read_text()[-600:])  # fmt: skip
            st["runs"].append(r)
            dump(S / "results.json", st)
            log("candidate", name, "does not run, rc", r["rc"])
            return r
        if r and r["rc"] == 0 and r["env"] == e and r["mask"] == mask:
            r["valid"] = r["neighbour_mean"] <= MAX_NEIGHBOUR  # finished before a restart
        else:
            if step == "image-1":  # the solves write FLAG
                restore_flags(ms)
            preread(mask, ms, e["SIF"], FMT)
            cmd = ["env", f"FAIR_MS={ms}", "bash", HERE / "q-fair.sh", d, step]
            r = measured(name, d, mask, cmd, e)
        r.update(step=step, settings=s, layout=layout)
        if step.startswith("solve"):
            r["numba_cache_files"] = sum(p.is_file() for p in NC.rglob("*"))
            restore_flags(ms)
        if ref:
            o = d / "out"
            r["equivalence"] = (
                compare_image(S / ref / "out", o) if step == "image-1"
                else compare_gains(S / ref / "out/gains-1.qc", o / "gains-1.qc")
            )  # fmt: skip
            # 14.9: the reference argv has two CLEAN outcomes; n-image holds the other one.
            if step == "image-1" and not r["equivalence"]["pass"] and name != REF_B:
                b = compare_image(S / REF_B / "out", o)
                r["equivalence"] = {"pass": b["pass"], REF_B: b, ref: r["equivalence"]}
        r["eligible"] = r["valid"] and (r["equivalence"]["pass"] if ref else True)
        st["runs"].append(r)
        dump(S / "results.json", st)
        log("candidate", name, r["wall_s"], "eligible", r["eligible"])
        return r

    def late(name):
        if done(name) or time.time() - st["t0"] < LIMIT:
            return False
        if name not in st["dropped"]:
            st["dropped"].append(name)
            dump(S / "results.json", st)
            log("dropped", name, "(time limit)")
        return True

    base = {"sif": "native", "gridder": "wgridder", "pg": 1}
    lay = [2, 8]
    best = go("i-pg1", "image-1", base, lay, "old")
    ref = "i-pg1"

    def attempt(name, change, mask="old"):
        nonlocal best
        r = go(name, "image-1", {**best["settings"], **change}, lay, mask, ref)
        if r["eligible"] and r["wall_s"] < best["wall_s"]:
            best = r

    attempt("i-pg3", {"pg": 3})
    attempt("i-pg2", {"pg": 2})
    attempt("i-wstacking", {"gridder": "wstacking"})
    s2 = go("s-2x8", "solve-1", best["settings"], [2, 8], "old")
    s1 = go("s-1x16", "solve-1", best["settings"], [1, 16], "old", "s-2x8")
    solve = s1 if s1["eligible"] and s1["wall_s"] < s2["wall_s"] else s2
    lay = solve["layout"]

    # The core mask, both arms. Q: 3 images and 2 solves; R: one self-calibration round.
    qi = go("n-image", "image-1", best["settings"], lay, "node1", ref)
    qs = go("n-solve", "solve-1", best["settings"], lay, "node1", "s-2x8")
    # 14.9: the old mask again, so that both masks' solves read a wgridder model and the
    # image's own scatter is seen; a mask changes no setting, so only the load can bar it.
    ob = go("i-pg3-b", "image-1", best["settings"], lay, "old", ref)
    sb = go("s-2x8-b", "solve-1", best["settings"], lay, "old")
    probe = T / "probe.yaml"
    if not probe.exists():
        import yaml

        c = yaml.safe_load(CFG.read_text())
        sc = c["selfcal"]
        sc["rounds"] = 1
        for k in ("terms", "clean_cutoff", "cleanmask_method", "cleanmask_thr"):
            sc[k] = sc[k][:1]
        probe.write_text(yaml.safe_dump(c))
    rp = {}
    for m in ("old", "node1"):
        n = f"probe-{m}"
        if not (r := done(n)):
            stage(PRISTINE, T / n, m)
            preread(m, T / n / "run.ms", T / "venv-W/lib")
            r = measured(n, T / n, m, ["bash", HERE / "r-fair.sh", T / n, T / "venv-W", probe])
            st["runs"].append(r)
            dump(S / "results.json", st)
            sh(["bash", HERE / "clean-run.sh", n])
        rp[m] = r["wall_s"]
    if "mask" not in st:
        q = {"old": 1.5 * (best["wall_s"] + ob["wall_s"]) + 2 * sb["wall_s"],
             "node1": 3 * qi["wall_s"] + 2 * qs["wall_s"]}  # fmt: skip

        def prefer(w):
            r = w["node1"] / w["old"]
            return "node1" if r <= 0.97 else "old" if r >= 1.03 else None

        pq, pr = prefer(q), prefer(rp)
        st["mask"] = {"q_s": q, "r_s": rp, "q_prefers": pq, "r_prefers": pr,
                      "chosen": pq or pr or "old", "disagree": bool(pq and pr and pq != pr)}  # fmt: skip
        dump(S / "results.json", st)
    mask = st["mask"]["chosen"]
    log("mask", json.dumps(st["mask"]))
    if mask == "node1":
        best, solve = qi, qs
    for name, change in (("i-pdec2048", {"pdec": 2048}), ("i-preo16", {"preo": 16}),
                         ("i-nfftw", {"sif": "nfftw"}),
                         ("i-tuned", {"gridder": "tuned-wgridder"})):  # fmt: skip
        if not late(name):
            attempt(name, change, mask)
    st["winner"] = {"settings": best["settings"], "layout": lay, "mask": mask,
                    "image": best["name"], "solve": solve["name"]}  # fmt: skip
    st["search_s"] = time.time() - st["t0"]
    dump(S / "results.json", st)
    log("SEARCH-WINNER", json.dumps(st["winner"]), f"{st['search_s']:.0f} s")
    sh(["bash", HERE / "clean-run.sh", "search-ms"])


# ---- timed runs --------------------------------------------------------------------
def run(name):
    arm = name.split("-")[1]
    w = json.loads((T / "search/results.json").read_text())["winner"]
    need({"Q": 60, "W": 45, "V": 45}[arm])
    root = T / name
    mask = w["mask"]
    stage(PRISTINE, root, mask)
    if arm == "Q":
        e = q_env(w["settings"], w["layout"])
        preread(mask, root / "run.ms", e["SIF"], FMT, NC)
        r = measured(name, root, mask, ["bash", HERE / "q-fair.sh", root, "image-1", "solve-1",
                                        "image-2", "solve-2", "image-3"], e)  # fmt: skip
        r["numba_cache_files"] = sum(p.is_file() for p in NC.rglob("*"))
    else:
        v = T / f"venv-{arm}"
        preread(mask, root / "run.ms", v / "lib")
        r = measured(name, root, mask, ["bash", HERE / "r-fair.sh", root, v, CFG])
        r["fits_sha256"] = {
            str(p.relative_to(root / "selfcal")): sha(p)
            for p in sorted((root / "selfcal").rglob("*.fits"))
        }
    dump(root / "result.json", r)
    f = json.loads((T / "input-check.json").read_text())["sha256"]
    for n in ("table.f14_TSM0", "table.dat"):  # the shared input must stay untouched
        assert sha(PRISTINE / n) == f[n], n
    if not r["valid"]:
        log("NEIGHBOUR-LOAD", name, r["neighbour_mean"])
        sys.exit(5)


if __name__ == "__main__":
    {"prep": prep, "search": search, "run": run}[sys.argv[1]](*sys.argv[2:])
