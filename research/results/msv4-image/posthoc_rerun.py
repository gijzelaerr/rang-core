"""Post hoc (after run 01): do the two I4 report keys vary between reruns of the MSv2 stage on the same MS?"""
import json, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, r"C:/Users/gijsm/Worktrees/rang/msv4-image/research/results/msv4-image")
import msv4_image as h
root = Path(r"D:/rang/outputs/20261130-msv4-image"); work = root / "posthoc"
out = {}
for case, arm, key in (("c5", "unitw", ".memory_estimate.phase"), ("c6x", "multiscale", "gap")):
    data, extra = h.option_arms(case)[arm]
    c = work / f"{case}-{arm}.yaml"; c.write_text(h.image_text(case, data=data, extra=extra))
    vals = []
    for i in range(4):
        t = h.fresh(h.paths(root)[case][0], work / f"{case}-{arm}-{i}" / f"{case}.ms")
        rc = h.run_cli(None, "image", c, t)[0]
        rep = {}
        for f in h.field_dirs(t):
            items = h.flat(json.loads((h.image_dir(t) / f / "image-report.json").read_text()))
            rep[f] = {k: v for k, v in items.items() if key in k}
        vals.append(rep)
        shutil.rmtree(t.parent)
    out[f"{case}/{arm}"] = {"distinct_runs": len({json.dumps(v, sort_keys=True) for v in vals}), "values": vals}
    print(case, arm, out[f"{case}/{arm}"]["distinct_runs"], flush=True)
(work / "posthoc-rerun.json").write_text(json.dumps(out, indent=1))
