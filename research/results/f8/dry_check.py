"""F8: every input path of every later job of the chains, by existence only (no visibility, label or
held-out set is opened). Run on nash from the worktree before a launch; exit 1 names what is missing.
Covers the strategies, ESO137 MAIN_0 (training, validation, development chunks), LUNO, F2's
simulations, F4's flag caches, DL2's scans and labels, the AOFlagger image and the scripts.
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

W = Path(__file__).resolve().parents[3]
O = Path.home() / "rang-data/outputs/f8-20261128"
D, C = O / "d", Path.home() / "rang-data/outputs/dl2-data-20261119"
sys.path.insert(0, str(W / "python"))
from rang import f3flag as f3
from rang import f4flag as f4
from rang import f5flag as f5

missing = []


def need(p, what=""):
    if not Path(p).exists():
        missing.append(f"{p} {what}".rstrip())


f5.use_data_root(D)
strat = W / "outputs/caracal-strategy-inputs-8f7bb363"
for name, sha in (
    (
        "mk_rfi_flagging_calibrator_fields_firstpass.yaml",
        "ce9ac66aba75c62e778eabbc951e8f9760447f7824f8fd37b26b91974ec71774",
    ),
    (
        "mk_rfi_flagging_target_fields_firstpass.yaml",
        "f9d4881baf51aa551808b862ab321080b6517d13a068fd42d86e09100b666807",
    ),
):
    p = strat / name
    need(p)
    if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() != sha:
        missing.append(f"{p}: not the pinned CARACal file")
need(D / "copy.done")
need(D / "data/eso137-pilot/verified.ok", "(manifest hash check of the ESO137 copy)")
g = "MAIN/MAIN_0"
for chunk in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 14, 15, 16, 17):
    for col in ("ANTENNA1", "ANTENNA2", "TIME", "FLAG_ROW"):
        need(f3.ESO / g / col / str(chunk))
    for col in ("DATA", "FLAG"):
        for t in f3.ESO_TILES:
            need(f3.ESO / g / col / f"{chunk}.{t}.0")
for col in ("ANTENNA1", "ANTENNA2", "TIME", "FLAG_ROW", "DATA", "FLAG"):
    need(f3.ESO / g / col / ".zarray")
for t in (
    "SPECTRAL_WINDOW/SPECTRAL_WINDOW_0/CHAN_FREQ",
    "POLARIZATION/POLARIZATION_0/CORR_TYPE",
    "ANTENNA/ANTENNA_0/POSITION",
):
    need(f3.ESO / t / "0.0")
    need(f3.INPUTS / t / "0.0")
res = D / "outputs/f5-20261120-reserved-fetch/objects"


real = {
    (k, r): f5.real_sets(k, r)
    for k in ("calibrator", "target")
    for r in ("train", "validation")
}
luno = [s.split(":")[1] for r in ("train", "validation") for s in real["calibrator", r]]
for grp in [*luno, *f5.RESERVED_GROUPS]:
    roots = (
        (res, f3.INPUTS)
        if grp in f5.RESERVED_GROUPS
        else (f4.FETCH, f3.FETCH, f3.INPUTS)
    )
    for col in ("ANTENNA1", "ANTENNA2", "TIME", "FLAG_ROW"):
        if not any((r / "MAIN" / grp / col / "0").exists() for r in roots):
            missing.append(f"LUNO {grp} {col}")
    for col in ("DATA", "FLAG"):
        for t in f3.LUNO_TILES:
            if not any((r / "MAIN" / grp / col / f"0.{t}.0").exists() for r in roots):
                missing.append(f"LUNO {grp} {col} tile {t}")
for (k, _), sets in real.items():
    root = (
        D
        / "outputs"
        / (
            "f4-20261111-07-shards-target"
            if k == "target"
            else "f4-20261111-06-shards-cal"
        )
    )
    for s in sets:
        for t in "TA":
            need(root / k / "flags" / f"{s.replace(':', '-')}-{t}.npy")
for obs in (*(f3.F2_TRAIN / f"f2sim-{i}" for i in (1, 2, 3)), f3.F2_VAL):
    need(obs / "observation.json")
    for i in range(1, 6):
        need(obs / f"scan{i}")
TRAIN = {"1571938260", "1611426666", "1629213076", "1749428161"}
DEV = (
    {("1678312253", s) for s in (36, 40, 44)}
    | {("1674958551", s) for s in (31, 35, 39)}
    | {("1579022459", s) for s in (115, 117, 121)}
)
n = 0
for e in json.loads((C / "manifests/stage1.json").read_text())["entries"]:
    key = (e["cbid"], int(e["scan"]))
    if not (e["cbid"] in TRAIN or e["cbid"] == "1573212012" or key in DEV):
        continue
    n += 1
    need(C / e["ms"] / "table.dat")
    for sub in ("ANTENNA", "SPECTRAL_WINDOW", "POLARIZATION"):
        need(C / e["ms"] / sub / "table.dat")
    for te in ("rang", "aoflagger"):
        for f in ("flag.npy", "flag_row.npy"):
            need(C / "labels" / te / e["cbid"] / f"scan{int(e['scan']):03d}" / f)
for s in [
    "examples/f5_fetch.py",
    "examples/f2_simulate.py",
    "examples/f6_shards.py",
    "examples/f5_train.py",
    "examples/f8_setpool_train.py",
    "examples/f6_tau.py",
    "examples/f7_gdrop_arms.py",
    "examples/f8_screen_r.py",
    "examples/f6_heldout.py",
    "examples/f5_heldout.py",
    "examples/f6_verdict.py",
    "examples/f5_verdict.py",
    "tools/oracles/aoflagger",
]:
    need(W / s)
sif = O / "images/rang-aflag-aoflagger_3.5.0.sif"
need(sif)
if sif.exists():
    r = subprocess.run(
        ["apptainer", "exec", str(sif), "dpkg-query", "-W", "aoflagger"],
        check=False,
        capture_output=True,
        text=True,
    )
    if "3.5.0-1kern1" not in r.stdout:
        missing.append(f"{sif}: aoflagger {r.stdout.strip()} {r.stderr.strip()[-200:]}")
print(f"{n} SARAO scans checked; {len(missing)} missing")
print("\n".join(missing))
sys.exit(bool(missing))
