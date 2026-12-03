# SPDX-License-Identifier: MIT
"""The arms of research/dev-smoke-source.md section 3: arms.py SCRATCH BASE ARM...

BASE (own or staticall) is the flag strategy: its MS copy is made, flagged and
calibrated once. Each arm restores the flags calibrate left, applies its own table
list to the target and runs the image stage; image/, the target list and the stage
times go to SCRATCH/arms/<arm>."""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import yaml
from rang import core_ms_write, core_writeback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import dev_bench  # noqa: E402

P, XY = "J1939-6342", "nearest"
OWN = ["K", "B", "Kcross", "Xf", "Df"]
ARMS = {  # arm: (base, target tables, whose FLAG on the target)
    "A0": ("own", OWN, "own"),
    "A1": ("own", ["K", "G", *OWN[1:]], "own"),
    "A2": ("staticall", OWN, "staticall"),
    "A3": ("staticall", ["K", "F", *OWN[1:]], "staticall"),
    "A4": ("staticall", ["K", "F", *OWN[1:]], "own"),
    # post hoc (section 5): own flags and channels 182 to 195 flagged on the target
    "A5": ("staticall", ["K", "F", *OWN[1:]], "own+gsm"),
    "A6": ("own", ["K", "G", *OWN[1:]], "own+gsm"),
}

scratch, base, arms = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
rang = str(Path(sys.executable).parent / "rang-core.exe")
work = scratch / "base" / base
ms = work / "dev-smoke.ms"
run = work / "run"


def stage(name, cfg, log, *extra):
    t = time.time()
    with open(log, "w") as f:
        rc = subprocess.run(
            [rang, name, str(cfg), str(ms), "--run-dir", str(run), *extra],
            stdout=f,
            stderr=subprocess.STDOUT,
            check=False,
        ).returncode
    print(base, log, name, "rc", rc, round(time.time() - t, 1), "s", flush=True)
    if rc:
        sys.exit(log.read_text()[-2000:])


def target_rows(t):
    return np.flatnonzero(t.getcol("FIELD_ID") == 3)


if not ms.exists():
    shutil.copytree(scratch / "fixtures/dev-smoke/dev-smoke.ms", ms)
    dev_bench.writable(ms)
cfg, _ = dev_bench.configure("dev-smoke", scratch / "Dcfg", work)
c = yaml.safe_load(cfg.read_text())
if base == "staticall":
    c["flag"]["strategy"] = str(
        ROOT / "research/results/gsec-scan3/firstpass_UHF_staticall.yaml"
    )
cfg.write_text(yaml.safe_dump(c, sort_keys=False))
if not (work / "calibrate.log").exists():
    stage("flag", cfg, work / "flag.log")
    stage("calibrate", cfg, work / "calibrate.log")
    core_writeback.backup_flags(ms, "dss_calibrated")
    t = core_ms_write.open_table(str(ms), readonly=True)
    np.save(work / "target-flag.npy", t.getcol("FLAG")[target_rows(t)])
    t.close()

for arm in arms:
    want, tables, flags = ARMS[arm]
    assert want == base
    core_writeback.restore_flags(ms, "dss_calibrated")
    if flags != base:
        t = core_ms_write.open_table(str(ms), readonly=False)
        full = t.getcol("FLAG")
        new = np.load(scratch / "base" / flags.split("+")[0] / "target-flag.npy")
        if flags.endswith("+gsm"):
            new[:, 182:196] = True
        full[target_rows(t)] = new
        t.putcol("FLAG", full)
        t.putcol("FLAG_ROW", full.all((1, 2)))
        t.close()
    out = scratch / "arms" / arm
    out.mkdir(parents=True)
    d = yaml.safe_load(cfg.read_text())
    for target in d["apply"]["targets"]:
        if "target" in target["field"]:
            target["tables"] = tables
            field = {"K": P, "G": P, "B": P, "F": "J1609+2641"}
            target["gainfield"] = [field.get(x, "") for x in tables]
            target["interp"] = ["linear" if x in field else XY for x in tables]
    acfg = out / "arm.yaml"
    acfg.write_text(yaml.safe_dump(d, sort_keys=False))
    # a fresh state: a forced apply would restore the flags itself
    state = json.loads((run / "state.json").read_text())
    for s in ("apply", "image"):
        state["stages"].pop(s, None)
    (run / "state.json").write_text(json.dumps(state))
    shutil.rmtree(run / "image", ignore_errors=True)
    stage("apply", acfg, out / "apply.log")
    t = core_ms_write.open_table(str(ms), readonly=True)
    rows = target_rows(t)
    f = t.getcol("FLAG")[rows]
    np.savez_compressed(
        out / "flagfrac.npz", chan=f.mean((0, 2)), row=f.mean((1, 2)), all=f.mean()
    )
    # first 300 s, the rows the reference R has
    n = 74214
    assert np.all(np.diff(rows[:n]) == 1)
    np.save(
        out / "corr300.npy", t.getcol("CORRECTED_DATA", int(rows[0]), n)[..., [0, 3]]
    )
    np.save(out / "flag300.npy", f[:n][..., [0, 3]])
    t.close()
    stage("image", acfg, out / "image.log")
    shutil.copytree(run / "image", out / "image")
    print(arm, "target flagged", round(float(f.mean()), 4), flush=True)
