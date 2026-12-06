# pf.py BATCH CASE... : old (main) and new (branch) rang.tfcrop references through plane() with input flags (labelled probe)
import sys, json, importlib.util

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/tfcrop-8/tools/oracles/casa")
import numpy as np, tfcrop_probe_eval as pe


def load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


mods = {
    "main": load("tf_main", "C:/Users/gijsm/Github/rang/python/rang/tfcrop.py"),
    "branch": load(
        "tf_br", "C:/Users/gijsm/Worktrees/rang/tfcrop-8/python/rang/tfcrop.py"
    ),
}
batch = sys.argv[1]
job = {c["name"]: c for c in json.load(open(batch + "/job.json"))}
for name in sys.argv[2:]:
    case = job[name]
    params = dict(case["calls"][0])
    design = name.split(".")[0]
    casa = pe.load_flags(f"{batch}/out/{name}.npz")
    pfl = list(pe.plane_flags(batch, design))
    for lab, tf in mods.items():
        tot = eq = n = tp = ng = nc = 0
        for (b, c, _nm, a, nbl), f0 in zip(pe.planes(batch, design), pfl):
            g = tf.plane(a, f0, params)
            ref = casa[b::nbl, :, c] & ~f0
            eq += bool(np.array_equal(g, ref))
            n += 1
            tp += int((g & ref).sum())
            ng += int(g.sum())
            nc += int(ref.sum())
        print(
            f"{batch[-3:]} {name:10s} {lab:6s} planes equal {eq}/{n} CASA new {nc} rang {ng} P {tp / max(ng, 1):.4f} R {tp / max(nc, 1):.4f}",
            flush=True,
        )
