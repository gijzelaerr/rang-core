# P5 guard (v8d section 4): fresh-seed N1-type planes; seed given on the command line, recorded in p5/seed.txt
import sys, json, shutil

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa")
import numpy as np, tfcrop_probe as tp
from pathlib import Path

seed = int(sys.argv[1])
P = Path(f"D:/rang/outputs/tfcrop-8-20261205/probes/p5-{seed}")
P.mkdir(parents=True, exist_ok=True)
R = Path("D:/rang/outputs/tfcrop-8-20261205/probes")
shutil.copy(R / "t24x40x256.ms.json", P)
shutil.copytree(R / "t24x40x256.ms", P / "t24x40x256.ms", dirs_exist_ok=True)
info = json.load(open(P / "t24x40x256.ms.json"))
data, flag, meta = tp.design_noise(info, seed=seed)
np.savez(P / "N1.npz", data=data, flag=flag)
meta |= info
(P / "N1.json").write_text(json.dumps(meta))
base = {"mode": "tfcrop", "flagdimension": "freq", "extendflags": False}
arms = {
    "p1": base | {"maxnpieces": 1},
    "p7": base,
    "line": base | {"freqfit": "line"},
    "caracal": {
        "mode": "tfcrop",
        "extendflags": False,
        "usewindowstats": "std",
        "timecutoff": 4.0,
        "freqcutoff": 3.0,
    },
}
job = [
    {
        "name": f"N1.{a}",
        "template": "/p/t24x40x256.ms",
        "data": "/p/N1.npz",
        "calls": [c],
    }
    for a, c in arms.items()
]
(P / "job.json").write_text(json.dumps(job, indent=1))
(P / "seed.txt").write_text(str(seed))
