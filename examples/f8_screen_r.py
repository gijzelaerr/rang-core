"""F8 section 7 step 1, the R screens (research/f8-flagger.md): R5 on ESO137 chunk 7
(targets, >= 0.84) and R3 on LUNO MAIN_7 (calibrators, <= 1.35), on the uninjected
DATA only, with the complete scorer's own record (`f5_heldout.uninjected`): T is
computed, A comes from F4's flag cache when present, else AOFlagger as the scorer runs it.

Usage: python examples/f8_screen_r.py OUT.json --method M.json --set eso:7
       [--r5-min 0.84] [--r3-max 1.35] [--flags-from DIR] [--data-root D]
       [--sarao-root C] [--ao-sif SIF] [--f8-development]
"""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from rang import f3flag as f3
from rang import f4flag as f4
from rang import f5flag as f5

HERE = Path(__file__).resolve().parent


def _module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--method", type=Path, required=True)
    p.add_argument("--set", required=True)
    p.add_argument("--r5-min", type=float)
    p.add_argument("--r3-max", type=float)
    p.add_argument("--flags-from", type=Path)
    p.add_argument("--data-root")
    p.add_argument("--sarao-root")
    p.add_argument("--ao-sif")
    p.add_argument("--f8-development", action="store_true")
    a = p.parse_args()
    if a.data_root:
        f5.use_data_root(a.data_root)
    if a.ao_sif:
        f5.AO_SIF = a.ao_sif
    hd6, hd5 = _module("f6_heldout"), _module("f5_heldout")
    hd6.SARAO_ROOT, hd6.F8_DEVELOPMENT = a.sarao_root, a.f8_development
    if a.set.startswith("sarao:"):
        scan = hd6.load_sarao_set(a.set, False)
    else:
        scan = (
            hd6.load_eso_set(a.set, False) if a.set.startswith("eso:") else None
        ) or (f5.load(a.set))
    w3 = f3.w3_flags(scan)
    s_rows = f4.strength_rows(scan, w3)
    name = a.set.replace(":", "-")
    m = json.loads(a.method.read_text())
    cache = (
        a.flags_from / m["class"] / "flags" / f"{name}-A.npy" if a.flags_from else None
    )
    if "teachers" in scan:
        a_flag, a_src = scan["teachers"]["A"] | w3, "session C, AOFlagger 2.13"
    elif cache is not None and cache.exists():
        a_flag, a_src = np.load(cache), f"F4 cache {cache}"
    else:
        work = a.out.parent / f"{a.out.stem}-aoflag"
        a_flag, rec_a = f5.a_flags(scan, w3, work / "clean")
        a_src = rec_a
    method = hd5.Method(a.method)
    rec, _, _ = hd5.uninjected(scan, w3, method, a_flag, s_rows)
    t_add, a_add = rec["added"]["T"], rec["added"]["A"]
    r3 = rec["added"]["method"] / max(t_add, 1)
    lower = 0.5 * min(t_add, a_add) / max(t_add, 1)
    r5 = (rec.get("R5") or {}).get("method")
    ok = True
    if a.r5_min is not None:
        ok &= r5 is not None and r5 >= a.r5_min
    if a.r3_max is not None:
        ok &= lower <= r3 <= a.r3_max
    out = {
        "set": a.set,
        "method_file": str(a.method),
        "A_source": a_src,
        "R3": r3,
        "R3_lower": lower,
        "R5_method": r5,
        "bars": {"r5_min": a.r5_min, "r3_max": a.r3_max},
        "screen_pass": bool(ok),
        "record": rec,
    }
    a.out.write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: out[k] for k in ("set", "R3", "R5_method", "screen_pass")}))


if __name__ == "__main__":
    main()
