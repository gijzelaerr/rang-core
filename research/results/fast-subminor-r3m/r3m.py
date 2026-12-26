# SPDX-License-Identifier: MIT
"""fast-subminor-r3 amendment 3: the L-band row on merged main 9a7c0288. fast-subminor-r3's
r3rf.py, unchanged, with its run root, venv and inputs replaced. Commands: prep, fingerprint TAG,
run NAME, done NAME, post NAME, score."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fast-subminor-r3"))
import r3rf as r

O = Path("/home/gijs/rang-data/outputs")
R = O / "20261226-r3m"
OLD = O / "20261224-r3rf"
r.T = R / "l"
r.ENV = r.T / "env"
r.PY = r.ENV / "venv-py/bin/python"
r.BPY = r.ENV / "venv-bdsf/bin/python"
r.V70 = R / "venv-M9a7"
r.TARGET = r.T / "R/target.ms"
MAIN = "9a7c0288"


def prep():
    T = r.T
    (T / "logs").mkdir(parents=True, exist_ok=True)
    (T / "R").mkdir(exist_ok=True)
    if (
        not r.TARGET.exists()
    ):  # hard links: no space, survives the old root; nothing writes to it
        subprocess.run(
            ["cp", "-al", str(OLD / "R/target.ms"), str(r.TARGET)], check=True
        )
    for p in (
        "env/sif",
        "env/venv-py",
        "env/venv-bdsf",
        "ref",
        "post-base",
        "arms/Q38",
        "score-q",
        "onegc.json",
    ):
        src, dst = OLD / p, T / p
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cp", "-a", str(src), str(dst)], check=True)
    for v in (
        "venv-py",
        "venv-bdsf",
    ):  # a copied venv's scripts name the old venv's python
        r.fix_shebangs(r.ENV / v)
    b = json.loads((r.V70 / "BUILD").read_text())
    assert b["commit"].startswith(MAIN), b["commit"]
    r.dump(T / "build.json", b)
    for arm in ("R", "RF"):
        p = T / f"selfcal-{arm}.yaml"
        r.write_cfg(arm, p)
        subprocess.run([str(r.V70 / "bin/snel"), "config", "check", str(p)], check=True)
    r.log("prep ok", b["commit"])


def fingerprint(tag):
    ref = json.loads((r.T / "ref/target-fingerprint-recheck.json").read_text())
    out = r.T / f"ref/target-fingerprint-{tag}.json"
    subprocess.run(
        [str(r.PY), str(r.HERE / "fingerprint.py"), str(r.TARGET), str(out)], check=True
    )
    got = json.loads(out.read_text())
    ok = got == ref
    r.log("fingerprint", tag, "equal" if ok else "DIFFERS")
    sys.exit(0 if ok else 4)


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "prep":
        prep()
    elif what == "fingerprint":
        fingerprint(sys.argv[2])
    elif what in ("run", "post", "done"):
        n = sys.argv[2]
        if what == "done":
            sys.exit(0 if r.done(n) else 1)
        {"run": r.run, "post": r.post}[what](n)
    elif what == "score":
        r.score()
    else:
        sys.exit(__doc__)
