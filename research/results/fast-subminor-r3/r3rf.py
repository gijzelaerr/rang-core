# SPDX-License-Identifier: MIT
"""fast-subminor-r3 (research/fast-subminor-r3.md): R, RF and Q(3.8) on #430 R3, nash.

    python3 r3rf.py prep           # shared hold: venvs, SIFs, bounds, references
    python3 r3rf.py onegc          # shared hold: R3's upstream replayed (amendment 1)
    python3 r3rf.py run NAME       # exclusive hold: one arm run (NAMES below)
    python3 r3rf.py post NAME      # shared hold: post.sh q (Q38) or rq (R-img, RF-img); rfr
    python3 r3rf.py score          # bounds, T2 bounds, cost, receipts (no hold needed)
    python3 r3rf.py done NAME      # exit 0 when NAME has a valid result

Each arm run makes its own run.ms from R/target.ms with #65's `prep.py arm` (as q.sh
and r.sh do), reads it and its program files in full under node 1's mask, and is
measured by cpu-430's sampler.py on core 0. R and RF are `snel selfcal` of snelkat 0.7.0
(PyPI) with rang-selfcal-r3.yaml, RF adding `-fast-subminor` to image.extra_args. Q38 is
caracal-compare-430/q.sh with CASA (its WSClean) set to the WSClean 3.8 SIF.
"""

import gzip
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent
H430 = RES / "caracal-compare-430"
S65 = RES / "selfcal-caracal-65"
CPU = RES / "cpu-430"
O = Path("/home/gijs/rang-data/outputs")
T = O / "20261224-r3rf"
ENV = T / "env"
R430 = O / "20261219-caracal-compare-R3/runs"
SRC = {
    "venv-59f": O / "20261216-caracal-compare-R2/venv-single",
    "venv-py": O / "20261214-caracal-compare-S0/venv",
    "venv-bdsf": O / "20261214-caracal-compare-S0/bdsf-venv",
}
SIFS = {
    "casa": ("/home/gijs/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif", None),
    "fmt": (
        "/home/gijs/rang-data/oracle-images/rang-formats-oracle_20261030.sif",
        None,
    ),
    "wsc38": (
        "/home/gijs/rang-data/oracles/wsclean-native-nash-3.8/rang-wsclean-native-nash_3.8.sif",
        "37924c2608873120824c7a7e74403d76ab5caa7608eaea4b19f045182fee7877",
    ),
}
BUILD59 = "59f73c17451b00c8659f8e1f8c31ea1346ff8d57"
WHEEL = "snelkat-0.7.0-cp310-abi3-manylinux_2_28_x86_64.whl"
WHEEL_SHA = "7b007ed75ff296a9bac9068a238e542e9dcc0454eacdc2006ddfc09817f19bc0"
PINS = [
    "numpy==2.5.5",
    "astropy==8.0.3",
    "scipy==1.18.1",
    "python-casacore==3.8.1",
    "pyyaml==6.0.5",
]  # fmt: skip  (cpu-430's and #633 step 1's)
BOUNDS_SHA = "d70f8520710cf473464188afe67ffd652a68f5cc331a77da39dd48adb8987e26"
CFG = H430 / "rang-selfcal-r3.yaml"
QUOTA = 9500
MAX_NEIGHBOUR = 4.0
NODE1 = list(range(5, 36, 2))
MASK = ["numactl", "--physcpubind=" + ",".join(map(str, NODE1)), "--membind=1"]
# Q's #430 peak RSS on R3 was 198.6 GB, close to node 1's 252 GB: memory preferred, not bound.
QMASK = ["numactl", "--physcpubind=" + ",".join(map(str, NODE1)), "--preferred=1"]
IMG = ["R-img", "RF-img"]
COST = ["R-c1", "RF-c1", "RF-c2", "R-c2", "R-c3", "RF-c3"]  # R RF, RF R, R RF
NAMES = IMG + ["Q38"] + COST
PY = ENV / "venv-py/bin/python"
BPY = ENV / "venv-bdsf/bin/python"
V59 = ENV / "venv-59f"
V70 = ENV / "venv-070"
TARGET = T / "R/target.ms"


def log(*a):
    print(time.strftime("%Y-%m-%dT%H:%M:%S%z"), *a, flush=True)


def sh(cmd, **k):
    return subprocess.run([str(c) for c in cmd], check=True, **k)


def out(cmd):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True,
                          check=False).stdout  # fmt: skip


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")


def jl(p):
    p = Path(p)
    if p.suffix == ".gz":
        with gzip.open(p, "rt") as f:
            return json.load(f)
    return json.loads(p.read_text())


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


def used_g():
    for line in out(["quota", "-w"]).splitlines():
        if line.startswith("/"):
            return int(line.split()[1].rstrip("*")) // 1048576
    sys.exit("no quota line")


def need(gb):
    u = used_g()
    if u + gb > QUOTA:
        sys.exit(f"quota {u} G + {gb} G over {QUOTA} G")
    log(f"quota {u} G, this step up to {gb} G")


def remove(p):
    """Delete one of this harness's own products: inside T, by exact path, logged."""
    p = Path(p)
    assert p.is_absolute() and T in p.parents, p
    assert p.name in ("run.ms", "run.ms.flagversions", "score-Q.ms", "score-R.ms",
                      "1752217944.ms"), p  # fmt: skip
    if p.exists() and not p.is_symlink():
        size = out(["du", "-sh", p]).split("\t")[0]
        with open(T / "logs/removed.log", "a") as f:
            f.write(
                f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {p} {size} quota {used_g()} G\n"
            )
        shutil.rmtree(p)


def fix_shebangs(v):
    """A copied venv's console scripts name the old venv's python: point them at this one."""
    for p in (v / "bin").iterdir():
        if p.is_file() and not p.is_symlink():
            b = p.read_bytes()
            if b.startswith(b"#!") and b"/bin/python" in b.split(b"\n", 1)[0]:
                _first, rest = b.split(b"\n", 1)
                p.write_bytes(b"#!" + str(v / "bin/python").encode() + b"\n" + rest)


# ---- prep ------------------------------------------------------------------------
def prep():
    need(5)
    for d in ("env/sif", "logs", "ref", "post-base"):
        (T / d).mkdir(parents=True, exist_ok=True)
    rec = {}
    for k, src in SRC.items():
        dst = ENV / k
        if not dst.exists():
            sh(["cp", "-a", src, dst])
            fix_shebangs(dst)
    rec["venv-59f BUILD_COMMIT"] = (V59 / "BUILD_COMMIT").read_text().strip()
    assert rec["venv-59f BUILD_COMMIT"] == BUILD59
    for k, (src, ref) in SIFS.items():
        dst = ENV / f"sif/{k}.sif"
        if not dst.exists():
            sh(["cp", "-a", src, dst])
        rec[f"sif {k}"] = {"source": src, "sha256": sha(dst), "source_sha256": sha(src)}
        assert rec[f"sif {k}"]["sha256"] == rec[f"sif {k}"]["source_sha256"]
        if ref:
            assert rec[f"sif {k}"]["sha256"] == ref, k
    env = dict(
        os.environ,
        UV_INDEX_URL="https://pypi.org/simple",
        PIP_INDEX_URL="https://pypi.org/simple",
    )
    whl = ENV / "wheel" / WHEEL
    if not whl.exists():  # the public PyPI wheel, as g7-nash fetched and checked it
        (ENV / "wheel").mkdir(exist_ok=True)
        shutil.copy2(O / "20261222-g7-nash/wheel" / WHEEL, whl)
    rec["wheel_sha256"] = sha(whl)
    assert rec["wheel_sha256"] == WHEEL_SHA, rec["wheel_sha256"]
    if not (V70 / "BUILD").exists():
        sh(["uv", "venv", "-q", "-p", "3.12", V70], env=env)
        sh(
            ["uv", "pip", "install", "-q", "-p", V70 / "bin/python", whl, *PINS],
            env=env,
        )
        so = next(V70.glob("lib/python3.12/site-packages/snel/_core*.so"))
        dump(V70 / "BUILD", {"wheel": str(whl), "wheel_sha256": sha(whl), "so_sha256": sha(so),
                             "simd_dispatch": out([V70 / "bin/python", "-c",
                                 "import json,snel._core as c;print(json.dumps(c.simd_dispatch()))"]).strip(),
                             "freeze": out(["uv", "pip", "freeze", "-p", V70 / "bin/python"]).splitlines()})  # fmt: skip
    rec["venv-070"] = jl(V70 / "BUILD")
    for arm in ("R", "RF"):
        p = T / f"selfcal-{arm}.yaml"
        write_cfg(arm, p)
        rec[f"config check {arm}"] = out(
            [V70 / "bin/snel", "config", "check", p]
        ).strip()
        assert "valid" in rec[f"config check {arm}"], rec[f"config check {arm}"]
    rec["config check 59f r3"] = out(
        [V59 / "bin/rang-core", "config", "check", H430 / "rang-r3.yaml"]
    ).strip()
    b = T / "post-base/bounds.json"
    if not b.exists():
        shutil.copy(H430 / "R0s/post/bounds.json", b)
    assert sha(b) == BOUNDS_SHA
    rec["bounds_sha256"] = BOUNDS_SHA
    # #430 R3's caltables, the reference for the replayed upstream.
    if not (T / "ref/calibrate-430.json").exists():
        dump(T / "ref/calibrate-430.json", tree_sha(R430 / "R/run/calibrate"))
    rec["harness"] = out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip()
    dump(T / "prep.json", rec)
    log("prep", json.dumps({k: v for k, v in rec.items() if k != "venv-070"}))


def write_cfg(arm, p):
    txt = CFG.read_text()
    old = '  extra_args: ["-no-mf-weighting", "-padding", "1.3", "-major-iteration-mode", "single"]\n'
    assert txt.count(old) == 1
    if arm == "RF":
        txt = txt.replace(old, old.replace('"single"]', '"single", "-fast-subminor"]'))
    Path(p).write_text(txt)


# ---- the upstream (amendment 1) ------------------------------------------------------
OLD_ROOT = "/home/gijs/rang-data/outputs/20261219-caracal-compare-R3/runs"
FLAGV = re.compile(r"^rang_calibrate_\d{8}T\d{6}Z$")


def summary_diff(a, b, path=""):
    """Amendment 2: every field of #430's and the replay's calibrate summary.json that
    differs, each classed as timing, flag_version_name, run_root_path or other."""
    out_ = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out_.append(
                    {
                        "path": f"{path}/{k}",
                        "class": "other",
                        "why": "missing on one side",
                    }
                )
            else:
                out_ += summary_diff(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out_.append(
                {"path": path, "class": "other", "why": f"length {len(a)} vs {len(b)}"}
            )
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                out_ += summary_diff(x, y, f"{path}[{i}]")
    elif a != b:
        last = path.rsplit("/", 1)[-1]
        if "/seconds/" in path or last in ("seconds", "wall_seconds"):
            c = "timing"
        elif (
            isinstance(a, str)
            and isinstance(b, str)
            and FLAGV.match(a)
            and FLAGV.match(b)
        ):
            c = "flag_version_name"
        elif (
            isinstance(a, str)
            and isinstance(b, str)
            and a.replace(OLD_ROOT, "ROOT") == b.replace(str(T), "ROOT")
        ):
            c = "run_root_path"
        else:
            c = "other"
        out_.append({"path": path, "class": c, "430": a, "replay": b})
    return out_


def caltable_check(cal):
    """Amendment 2: the calibration tables' own files (paths inside a table directory)
    by SHA-256; the stage's summary.json beside them field by field instead."""
    cref = jl(T / "ref/calibrate-430.json")
    tab = lambda d: {k: v for k, v in d.items() if "/" in k}
    a, b = tab(cal), tab(cref)
    d = summary_diff(
        jl(R430 / "R/run/calibrate/summary.json"),
        jl(T / "R/run/calibrate/summary.json"),
    )
    dump(T / "ref/calibrate-summary-diff.json", d)
    other = [x for x in d if x["class"] == "other"]
    return {
        "caltables_equal": a == b and len(a) > 0 and not other,
        "caltable_files": [len(a), len(b)],
        "caltables_differ": sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))[
            :50
        ],
        "summary_json_diff_classes": {
            c: sum(1 for x in d if x["class"] == c)
            for c in sorted({x["class"] for x in d})
        },
        "summary_json_other": other[:20],
    }


def recheck():
    """Amendment 2: item 3a again on the kept replay, without replaying it."""
    if (T / "onegc.json").exists():
        return
    old = jl(T / "onegc-differs.json")
    assert TARGET.is_dir() and not (T / "R/1752217944.ms").exists()
    rec = {"stop_record": "onegc-differs.json", "replay_wall_s": old["wall_s"]}
    fl_new = jl(T / "R/run/flag/summary.json")
    fl_ref = jl(H430 / "R3/run/R-flag-summary.json")
    rec["flag_sha256_equal"] = fl_new["flag_sha256"] == fl_ref["flag_sha256"]
    rec["flagged_after"] = [fl_new["flagged_after"], fl_ref["flagged_after"]]
    rec.update(caltable_check(tree_sha(T / "R/run/calibrate")))
    sh([PY, HERE / "fingerprint.py", TARGET, T / "ref/target-fingerprint-recheck.json"])
    rec["target_fingerprint"] = jl(T / "ref/target-fingerprint-recheck.json")
    rec["upstream_equal"] = (
        rec["target_fingerprint"]["equal"]
        and rec["flag_sha256_equal"]
        and rec["caltables_equal"]
    )
    if not rec["upstream_equal"]:
        dump(T / "recheck-differs.json", rec)
        sys.exit("STOP: the kept upstream differs from #430 R3 under amendment 2")
    dump(T / "onegc.json", rec)
    log("recheck", json.dumps(rec))


def onegc():
    run = T / "R"
    if (T / "onegc.json").exists():
        return
    need(600)
    env = dict(
        os.environ, RANG_VENV=str(V59), PY=str(PY), CASA=str(ENV / "sif/casa.sif")
    )
    t0 = time.time()
    rc = subprocess.run(["/usr/bin/time", "-v", "-o", T / "logs/onegc.time", "bash", HERE / "onegc.sh", T],
                        env=env, check=False).returncode  # fmt: skip
    rec = {"rc": rc, "wall_s": round(time.time() - t0, 1)}
    if rc:
        dump(T / "onegc-failed.json", rec)
        sys.exit(f"onegc rc={rc}")
    # Checks against #430 R3's receipts (R3/run in caracal-compare-430).
    ref = H430 / "R3/run"
    fl_new = jl(run / "run/flag/summary.json")
    fl_ref = jl(ref / "R-flag-summary.json")
    rec["flag_sha256_equal"] = fl_new["flag_sha256"] == fl_ref["flag_sha256"]
    rec["flagged_after"] = [fl_new["flagged_after"], fl_ref["flagged_after"]]
    cal = tree_sha(run / "run/calibrate")
    dump(T / "ref/calibrate-replay.json", cal)
    rec.update(caltable_check(cal))
    rec["target_ms_files"] = len(list(TARGET.rglob("*")))
    # Item 3a: R/target.ms against #430's receipts; a difference stops the chain here.
    sh([PY, HERE / "fingerprint.py", TARGET, T / "ref/target-fingerprint.json"])
    fp = jl(T / "ref/target-fingerprint.json")
    rec["target_fingerprint"] = fp
    rec["target_tree_sha256"] = str(T / "ref/target-tree-sha256.json")
    dump(
        T / "ref/target-tree-sha256.json", tree_sha(TARGET)
    )  # for later replays; no reference
    rec["upstream_equal"] = (
        fp["equal"] and rec["flag_sha256_equal"] and rec["caltables_equal"]
    )
    remove(run / "1752217944.ms")
    rec["quota_after"] = used_g()
    if not rec["upstream_equal"]:
        dump(T / "onegc-differs.json", rec)
        log("onegc differs", json.dumps(rec))
        sys.exit(
            "STOP: the replayed upstream differs from #430 R3's receipts (amendment 1, 3a)"
        )
    dump(T / "onegc.json", rec)
    log("onegc", json.dumps(rec))


# ---- one arm run ---------------------------------------------------------------------
def arm_of(name):
    return "Q" if name == "Q38" else name.split("-")[0]


def stage(d, ms):
    mask = QMASK if arm_of(d.name) == "Q" else MASK
    sh([*mask, PY, S65 / "prep.py", "arm", TARGET, ms])
    sh(["chmod", "-R", "u+w", ms])
    sh(["sync", "-f", ms])


def run(name):
    assert name in NAMES, name
    arm = arm_of(name)
    d = T / "arms" / name
    if (d / "result.json").exists():
        d.rename(T / "arms" / f"{name}.invalid-{int(time.time())}")
    elif d.exists():
        shutil.move(str(d), str(T / "arms" / f"{name}.failed-{int(time.time())}"))
    need(260)
    if arm == "Q":
        qd = d / "Q"
        ms = qd / "run.ms"
        (qd / "out").mkdir(parents=True)
        files = [ENV / "sif/wsc38.sif", ENV / "sif/fmt.sif", ENV / "venv-py"]
        env = {
            "CASA": str(ENV / "sif/wsc38.sif"),
            "FMT": str(ENV / "sif/fmt.sif"),
            "PY": str(PY),
        }
        cmd = ["bash", H430 / "q.sh", "R3", d]
        follow = [f"{qd}/out/*.log", f"{qd}/out/qclogs-*/*"]
        mask = QMASK
    else:
        ms = d / "run.ms"
        (d / "out").mkdir(parents=True)
        write_cfg(arm, d / "selfcal.yaml")
        files = [V70]
        env = {"SNEL_GEMCLEAN_TRACE": "1", "SNEL_WGRIDDER_TIMING": "1",
               **{k: "16" for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                                     "RAYON_NUM_THREADS")}}  # fmt: skip
        cmd = ["bash", HERE / "arm-r.sh", d, V70]
        follow = [f"{d}/out/selfcal.log", f"{d}/selfcal/selfcal/*/*/gemclean.log"]
        mask = MASK
    t0 = time.time()
    stage(d, ms)
    stage_s = round(time.time() - t0, 1)
    if name in ("R-img", "Q38"):  # the two arms' run.ms, from the same prep.py call
        dump(d / "run-ms-sha256.json", tree_sha(ms))
    sh([*mask, "bash", "-c", 'find "$@" -type f -print0 | xargs -0 cat > /dev/null', "_",
        ms, *files])  # fmt: skip
    prov = {"name": name, "arm": arm, "binding": mask, "cmd": [str(c) for c in cmd], "env": env,
            "harness": out(["git", "-C", HERE, "rev-parse", "HEAD"]).strip(),
            "uptime": out(["uptime"]).strip(), "numastat_before": out(["numastat"]),
            "governor": Path("/sys/devices/system/cpu/cpu5/cpufreq/scaling_governor").read_text().strip(),
            "quota": out(["quota", "-s"]).strip().splitlines()[-1], "stage_s": stage_s}  # fmt: skip
    log("start", name)
    args = []
    for f in follow:
        args += ["--follow", f]
    rc = subprocess.run(["python3", CPU / "sampler.py", d / "sample", "--pin", "0", *args, "--",
                         *mask, *map(str, cmd)], env=dict(os.environ, **env), check=False).returncode  # fmt: skip
    prov.update(numastat_after=out(["numastat"]), rc=rc)
    dump(d / "provenance.json", prov)
    m = jl(d / "sample/measure.json")
    r = {"name": name, "arm": arm, "rc": rc, "wall_s": m["wall_s"], "cpu_s": m["cpu_s"],
         "cpu_user_s": m["cpu_user_s"], "cpu_sys_s": m["cpu_sys_s"], "peak_rss_gb": m["peak_rss_gb"],
         "neighbour_mean": m["neighbour_cores_mean"], "neighbour_p95": m["neighbour_cores_p95"],
         "started": m["started"], "stage_s": stage_s}  # fmt: skip
    try:
        sys.path.insert(0, str(CPU))
        import attrib

        a = attrib.attribute(d)
        rows = {x["component"]: x["cpu_s"] for x in a["rows"]}
        if arm == "Q":
            r["deconvolution_cpu_s"] = round(
                sum(v for k, v in rows.items() if k.endswith("wsclean deconvolution")),
                1,
            )
            r["image_cpu_s"] = round(
                sum(v for k, v in rows.items() if k.startswith("wsclean")), 1
            )
        else:
            r["deconvolution_cpu_s"] = rows.get(
                "gemclean: deconvolution (minor+resync)", 0.0
            )
            r["image_cpu_s"] = round(
                sum(v for k, v in rows.items() if k.startswith("gemclean")), 1
            )
        r["attrib_info"] = a["info"]
    except Exception as e:  # noqa: BLE001  recorded; the run's own measures stand
        r["attrib_error"] = repr(e)
    if arm != "Q" and rc == 0:
        r.update(r_summary(d))
    r["valid"] = rc == 0 and m["neighbour_cores_mean"] <= MAX_NEIGHBOUR
    dump(d / "result.json", r)
    log(
        "end",
        json.dumps({k: v for k, v in r.items() if k not in ("attrib_info", "images")}),
    )
    remove(ms)
    remove(ms.parent / "run.ms.flagversions")
    if (
        name in COST
    ):  # hashes are in the summary; the cost runs' images are not read again
        for p in sorted((d / "selfcal/selfcal").glob("*/*/*.fits")):
            p.unlink()
    if rc:
        sys.exit(f"{name} rc={rc}")
    if not r["valid"]:
        sys.exit(5)


def r_summary(d):
    """Per image: major cycles, mask iteration, resyncs, rebuilds, seconds; FITS SHA-256
    against #430 R3's R summary (R) and against this plan's image run (cost runs)."""
    summ = jl(d / "selfcal/selfcal/summary.json")
    f = summ["fields"][0]
    ims = {}
    for k in [f"round-{i + 1}" for i in range(len(f["rounds"]))] + ["final"]:
        p = d / f"selfcal/selfcal/{f['field']}/{k}"
        rep = jl(p / "image-report.json")
        run_ = rep.get("run") or {}
        mask_it = None
        for ln in (p / "gemclean.log").read_text(errors="replace").splitlines():
            if ln.startswith("auto-mask: threshold reached in major iteration"):
                mask_it = int(ln.split()[-1])
        ims[k] = {"major_cycles": run_.get("major_cycles"), "mask_iteration": mask_it,
                  "resyncs": run_.get("resyncs"), "work": run_.get("work"),
                  "components": run_.get("components"), "model_flux": run_.get("model_flux"),
                  "stop": run_.get("stop"), "seconds": rep.get("seconds")}  # fmt: skip
    files = {
        k: rd["image"]["files"]
        for k, rd in zip(
            [f"round-{i + 1}" for i in range(len(f["rounds"]))], f["rounds"]
        )
    }
    files["final"] = f["final_image"]["files"]
    arm = arm_of(d.name)
    refs = {}
    if arm == "R":
        rf = jl(H430 / "R3/run/R-selfcal-summary.json.gz")["fields"][0]
        refs["430"] = {
            f"round-{i + 1}": rd["image"]["files"] for i, rd in enumerate(rf["rounds"])
        }
        refs["430"]["final"] = rf["final_image"]["files"]
    img = T / "arms" / f"{arm}-img" / "result.json"
    if d.name in COST and img.exists():
        refs["img"] = jl(img)["files"]
    same = {r: {k: files[k] == v.get(k) for k in files} for r, v in refs.items()}
    return {"images": ims, "files": files, "fits_equal": same,
            "steps": {k: {x: rd[x]["wall_seconds"] for x in ("image", "model", "solve", "apply") if x in rd}
                      for k, rd in zip(files, f["rounds"])}}  # fmt: skip


def done(name):
    p = T / "arms" / name / "result.json"
    return p.exists() and jl(p).get("valid")


# ---- post ------------------------------------------------------------------------------
def score_root(name):
    """A root in post.sh's layout: R/target.ms, Q (Q38's), R/selfcal (the arm's), post/."""
    s = T / f"score-{name}"
    (s / "R").mkdir(parents=True, exist_ok=True)
    for link, to in (("R/target.ms", TARGET), ("Q", T / "arms/Q38/Q")):
        if not (s / link).is_symlink():
            (s / link).symlink_to(to)
    if name != "q":
        if not (s / "R/selfcal").is_symlink():
            (s / "R/selfcal").symlink_to(T / "arms" / name / "selfcal")
        (s / "post").mkdir(exist_ok=True)
        for p in (T / "score-q/post").iterdir():
            if (
                p.is_file()
                and p.name not in ("steps.tsv", "post.log")
                and not (s / "post" / p.name).exists()
            ):
                shutil.copy2(p, s / "post" / p.name)
    else:
        (s / "post").mkdir(exist_ok=True)
        b = s / "post/bounds.json"
        if not b.exists():
            shutil.copy(T / "post-base/bounds.json", b)
        assert sha(b) == BOUNDS_SHA
    return s


def post(name):
    env = dict(os.environ, PY=str(PY), BPY=str(BPY), CASA=str(ENV / "sif/casa.sif"),
               FMT=str(ENV / "sif/fmt.sif"))  # fmt: skip
    if name == "rfr":
        return rfr(env)
    assert name in ("q", "R-img", "RF-img"), name
    s = score_root(name)
    stage_ = "q" if name == "q" else "rq"
    done_f = s / "post" / ("F-Q.json" if name == "q" else "read-Q.json")
    if done_f.exists():
        return
    need(260)
    rc = subprocess.run(["/usr/bin/time", "-v", "-o", T / f"logs/post-{name}.time", "bash",
                         H430 / "post.sh", "R3", s, stage_], env=env, check=False).returncode  # fmt: skip
    remove(s / "post" / ("score-Q.ms" if name == "q" else "score-R.ms"))
    if rc:
        sys.exit(f"post {name} rc={rc}")


def rfr(env):
    """RF against R: post.sh's pair() with RF as `R` and R as `Q` (file names only), and
    the Q1 files of the two score roots; then bounds.py read."""
    s = T / "score-rfr"
    p = s / "post"
    p.mkdir(parents=True, exist_ok=True)
    a, b = T / "score-RF-img/post", T / "score-R-img/post"
    shutil.copy2(a / "F-R.json", p / "F-R.json")
    shutil.copy2(b / "F-R.json", p / "F-Q.json")
    shutil.copy2(a / "cat-R.json", p / "cat-R.json")
    shutil.copy2(b / "cat-R.json", p / "cat-Q.json")
    shutil.copy2(T / "score-q/post/sources.json", p / "sources.json")
    shutil.copy2(T / "post-base/bounds.json", p / "bounds.json")
    pre = {k: final_prefix(T / "arms" / f"{k}-img") for k in ("R", "RF")}
    rc = subprocess.run(
        ["bash", HERE / "rfr.sh", pre["RF"], pre["R"], p], env=env, check=False
    ).returncode
    if rc:
        sys.exit(f"rfr rc={rc}")


def final_prefix(d):
    (img,) = (d / "selfcal/selfcal").glob("*/final/*-MFS-image.fits")
    return str(img)[: -len("-MFS-image.fits")]


# ---- score -------------------------------------------------------------------------------
def wsc_final(qd):
    """Q's image 3: major iterations and the iteration in which the auto-mask threshold
    was reached (#633 step1.py's parse of the WSClean log)."""
    txt = (qd / "out/image-3.log").read_text(errors="replace").splitlines()
    major, mask_it, cur = None, None, 0
    for ln in txt:
        if ln.startswith(" == Deconvolving ("):
            cur = int(ln.split("(")[1].split(")")[0])
        if ln.startswith("Auto-masking threshold reached"):
            mask_it = cur
        if ln.endswith("major iterations were performed."):
            major = int(ln.split()[0])
    return {"major_cycles": major, "mask_iteration": mask_it}


def t2(arm_res, comp_res, diff):
    checks = {
        "mask_iteration_matches": arm_res["mask_iteration"]
        == comp_res["mask_iteration"],
        "major_within_one": abs(arm_res["major_cycles"] - comp_res["major_cycles"])
        <= 1,
        "model_flux_within_1pc": abs(diff["model_sum_ratio"] - 1) <= 0.01,
        "diff_rms_le_0.10_sigma_w": diff["diff_rms_over_resid_b"] <= 0.10,
        "sigma_within_1pc": abs(diff["resid_rrms_ratio"] - 1) <= 0.01,
        "peak_within_1pc": abs(diff["peak_ratio"] - 1) <= 0.01,
    }
    return {"arm": {k: arm_res[k] for k in ("mask_iteration", "major_cycles")},
            "comparator": {k: comp_res[k] for k in ("mask_iteration", "major_cycles")},
            "imgdiff": diff, "checks": checks, "all": all(checks.values())}  # fmt: skip


def score():
    res = {}
    for n in NAMES:
        p = T / "arms" / n / "result.json"
        res[n] = jl(p) if p.exists() else {"name": n, "rc": None}
    ok = {n: res[n].get("rc") == 0 for n in NAMES}
    out_ = {
        "runs": {
            n: {k: v for k, v in r.items() if k != "attrib_info"}
            for n, r in res.items()
        }
    }
    gated = {}
    q_ok = ok["Q38"] and (T / "score-q/post/F-Q.json").exists()
    qf = wsc_final(T / "arms/Q38/Q") if ok["Q38"] else None
    for arm in ("R", "RF"):
        n = f"{arm}-img"
        rp = T / f"score-{n}/post/read-Q.json"
        if not (ok[n] and q_ok and rp.exists()):
            gated[arm] = {
                "decided": False,
                "why": "run or post missing/failed",
                "failed_run": ok[n] is False,
            }
            continue
        rd = jl(rp)
        diff = jl(T / f"score-{n}/post/diff-R-Q.json")
        tt = t2(res[n]["images"]["final"], qf, diff)
        gated[arm] = {
            "bounds_430": rd,
            "t2": tt,
            "all": not rd["missed"] and tt["all"],
            "decided": True,
        }
    rfr_p = T / "score-rfr/post/read-Q.json"
    if rfr_p.exists():
        diff = jl(T / "score-rfr/post/diff-R-Q.json")
        gated["RF_vs_R"] = {"bounds_430": jl(rfr_p),
                            "t2": t2(res["RF-img"]["images"]["final"], res["R-img"]["images"]["final"], diff),
                            "reported_only": True}  # fmt: skip
    out_["bounds"] = gated
    rf = gated.get("RF", {})
    if rf.get("decided") is False and rf.get("failed_run"):
        verdict = "Fail (RF run failed)"
    elif not rf.get("decided"):
        verdict = "Not decided"
    else:
        verdict = "Pass" if rf["all"] else "Fail"
    out_["verdict"] = verdict
    pairs = [(f, r) for f, r in (("RF-c1", "R-c1"), ("RF-c2", "R-c2"), ("RF-c3", "R-c3"))
             if res[f].get("valid") and res[r].get("valid")]  # fmt: skip
    keys = ("deconvolution_cpu_s", "image_cpu_s", "cpu_s", "wall_s", "peak_rss_gb")

    def ratio(k):
        rs = [res[f][k] / res[r][k] for f, r in pairs if res[r].get(k)]
        return {"pairs": pairs, "rounds": [round(x, 4) for x in rs],
                "median": round(statistics.median(rs), 4) if rs else None,
                "range": [round(min(rs), 4), round(max(rs), 4)] if rs else None}  # fmt: skip

    out_["cost_RF_over_R"] = {k: ratio(k) for k in keys}
    vals = lambda arm, k: [
        res[n][k]
        for n in COST
        if n.startswith(arm + "-") and res[n].get("valid") and k in res[n]
    ]
    out_["cost_abs"] = {arm: {k: {"median": statistics.median(v) if (v := vals(arm, k)) else None,
                                  "range": [min(v), max(v)] if v else None} for k in keys}
                        for arm in ("R", "RF")}  # fmt: skip
    if ok["Q38"]:
        out_["cost_abs"]["Q38"] = {k: res["Q38"].get(k) for k in keys}
    # Resyncs by cause (drift, tau, every, threshold, total) and full rebuilds
    # (work.full_scans) from each image's report.
    out_["resyncs"] = {n: {k: {"resyncs": im.get("resyncs"),
                               "full_scans": (im.get("work") or {}).get("full_scans")}
                           for k, im in res[n].get("images", {}).items()}
                       for n in IMG + COST if res[n].get("images")}  # fmt: skip
    out_["prep"] = jl(T / "prep.json") if (T / "prep.json").exists() else None
    out_["onegc"] = jl(T / "onegc.json") if (T / "onegc.json").exists() else None
    rec = HERE / "receipts"
    rec.mkdir(exist_ok=True)
    dump(T / "score.json", out_)
    print(json.dumps({"verdict": verdict, "bounds": {k: v.get("all") for k, v in gated.items()},
                      "cost": out_["cost_RF_over_R"]}, indent=1))  # fmt: skip


if __name__ == "__main__":
    what = sys.argv[1]
    if what in ("run", "post", "done"):
        n = sys.argv[2]
        if what == "done":
            sys.exit(0 if done(n) else 1)
        {"run": run, "post": post}[what](n)
    else:
        {"prep": prep, "onegc": onegc, "recheck": recheck, "score": score}[what]()
