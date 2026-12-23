# SPDX-License-Identifier: MIT
"""rfcheck.py build|run|compare : section 10.4 item 4, RF's build against #633 step 1's.

#633 step 1 ran F (R0s image 1 alone, T2 cut, R0s round 1's argv with -auto-mask-nmiter 2 and
-fast-subminor) on a release wheel of main 000d234f. RF here runs amendment 14's R build
(venv-W, the CI wheel of 4846ab73). This runs step 1's F argv once with each build on the same
staged input, untimed, and compares the FITS byte for byte, then by imgdiff.py.

    $PY rfcheck.py build      # main 000d234f: tools/wheel/build.py, venv (as #633 step 1's)
    $PY rfcheck.py run        # stage the input once; F with venv-W, then F with main's venv
    $PY rfcheck.py compare    # SHA-256 of every FITS; imgdiff.py; writes rfcheck.json
"""

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
C430 = HERE.parents[1] / "caracal-compare-430"
sys.path[:0] = [str(C430 / "R0s/fair")]
import fair

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
D = W / "q/rfcheck"
SRC = Path("/home/gijs/Worktrees/rang/main-000d234f")
COMMIT = "000d234f"
ARGV = json.loads((C430 / "R0s/fair/r1-split/W-selfcal-summary.json").read_text())[
    "fields"
][0]["rounds"][0]["image"]["argv"]
VENV = {"v4846": fair.T / "venv-W", "main": D / "venv-main"}
MS = D / "run.ms"


def build():
    if not SRC.exists():
        fair.sh(
            [
                "git",
                "-C",
                "/home/gijs/Github/rang",
                "worktree",
                "add",
                "-q",
                "--detach",
                SRC,
                COMMIT,
            ]
        )
    env = dict(
        os.environ, UV_INDEX_URL="https://pypi.org/simple", CARGO_BUILD_JOBS="16"
    )
    if not (D / "wheel/sha256.txt").exists():
        fair.sh(["python3", SRC / "tools/wheel/build.py", D / "wheel"], env=env)
    (whl,) = (D / "wheel/dist").glob("*.whl")
    v = VENV["main"]
    if not (v / "BUILD").exists():
        fair.sh(["uv", "venv", "-q", "-p", "3.12", v], env=env)
        fair.sh(["uv", "pip", "install", "-q", "-p", v / "bin/python", whl, "numpy==2.5.5",
                 "astropy==8.0.3", "scipy==1.18.1", "python-casacore==3.8.1", "pyyaml==6.0.5"],
                env=env)  # fmt: skip
        info = {"commit": fair.out(["git", "-C", SRC, "rev-parse", "HEAD"]).strip(),
                "wheel": str(whl), "wheel_sha256": fair.sha(whl)}  # fmt: skip
        fair.dump(v / "BUILD", info)


def argv(tag):
    a = [str(VENV[tag] / "bin/python"), *ARGV[1:]]
    a[a.index("-name") + 1] = str(D / tag / "image")
    a[-1] = str(MS)
    a[-1:-1] = ["-auto-mask-nmiter", "2", "-fast-subminor"]
    return a


def run():
    if not MS.exists():
        D.mkdir(parents=True, exist_ok=True)
        fair.stage(fair.PRISTINE, D / "stage", "node1")
        (D / "stage/run.ms").rename(MS)
    env = dict(os.environ, OMP_NUM_THREADS="16", OPENBLAS_NUM_THREADS="16",
               MKL_NUM_THREADS="16", RAYON_NUM_THREADS="16")  # fmt: skip
    for tag in VENV:
        d = D / tag
        if (d / "rc").exists():
            continue
        d.mkdir(exist_ok=True)
        cmd = [*fair.MASK["node1"], *argv(tag)]
        with open(d / "gemclean.log", "w") as fh:
            fh.write(" ".join(cmd) + "\n")
            fh.flush()
            rc = subprocess.run(
                cmd, env=env, stdout=fh, stderr=subprocess.STDOUT, check=False
            )
        (d / "rc").write_text(f"{rc.returncode}\n")


def compare():
    a, b = D / "v4846", D / "main"
    fa = {p.name: fair.sha(p) for p in sorted(a.glob("*.fits"))}
    fb = {p.name: fair.sha(p) for p in sorted(b.glob("*.fits"))}
    res = {"v4846": fa, "main": fb, "identical": bool(fa) and fa == fb,
           "differ": sorted(k for k in fa if fa.get(k) != fb.get(k))}  # fmt: skip
    o = D / "imgdiff.json"
    subprocess.run([fair.PY, C430.parent / "cubical-oracle/imgdiff.py",
                    a / "image", b / "image", o], check=False)  # fmt: skip
    res["imgdiff"] = json.loads(o.read_text()) if o.exists() else None
    for t in VENV:
        r = D / t / "image-report.json"
        if r.exists():
            res[f"{t}_report_run"] = json.loads(r.read_text()).get("run")
    fair.dump(D / "rfcheck.json", res)
    print(json.dumps({k: res[k] for k in ("identical", "differ")}))


if __name__ == "__main__":
    {"build": build, "run": run, "compare": compare}[sys.argv[1]]()
