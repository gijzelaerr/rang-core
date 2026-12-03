# SPDX-License-Identifier: MIT
"""Amendment A2 of research/msv4-image.md (before run 02): the report keys
that vary between N reruns of the MSv2 image stage on the same MS, on dev
MSs that are not run 02's cases, every option arm of the note's I4.

    python dev_rerun.py ROOT N

A key (indices written [*]) is listed when it takes at least two values
across the N reruns of one arm on one dev MS while every FITS of those
reruns is byte-identical. Writes ROOT/a2/dev-rerun.json and prints it.
"""

import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import msv4_image as h

DEV = {
    "dev-c10": ("D:/rang/outputs/msv4-20261116/ms/c10-flag-row.ms", "[9]"),
    "dev-c9": ("D:/rang/outputs/msv4-next-20261125/ms-src/c9.ms", "[1]"),
    # A 64-antenna simulation (research/gate3c-averaging.md's guard MS).
    "dev-g": ("D:/rang/outputs/20261128-gate3c-averaging/guard/g.ms", "[1]"),
}


def arms(scans, case):
    out = {"default": ("", "")}
    for name, (data, extra) in h.option_arms(
        "c6x" if case == "dev-g" else "c5"
    ).items():
        if name == "scans":
            data = f"data: {{scans: {scans}}}\n"
        out[name] = (data, extra)
    return out


def main(root, n):
    root = Path(root)
    work = root / "a2"
    work.mkdir(parents=True, exist_ok=True)
    result = {"N": n, "cases": {}, "excluded": []}
    listed = set()
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else list(DEV)
    for case, (ms, scans) in DEV.items():
        if case not in only:
            continue
        for arm, (data, extra) in arms(scans, case).items():
            cfg = work / f"{case}-{arm}.yaml"
            cfg.write_text(h.image_text("c5", data=data, extra=extra), encoding="utf-8")
            fits, reports, rcs = [], [], []
            for i in range(n):
                t = h.fresh(ms, work / f"{case}-{arm}-{i}" / "dev.ms")
                rcs.append(h.run_cli(None, "image", cfg, t)[0])
                if rcs[-1] == 0:
                    fits.append(h._bytes_of(t))
                    reports.append(
                        {
                            f"{f}/{r.name}": h.flat(json.loads(r.read_text()))
                            for f in h.field_dirs(t)
                            for r in (h.image_dir(t) / f).glob("*-report.json")
                        }
                    )
                shutil.rmtree(t.parent)
            rec = {"rc": rcs}
            if any(rcs):
                result["cases"][f"{case}/{arm}"] = rec
                print(case, arm, rec, flush=True)
                continue
            rec["fits_identical"] = all(f == fits[0] for f in fits)
            varying = set()
            for name in reports[0]:
                keys = set().union(*(r[name] for r in reports))
                for k in keys:
                    if len({json.dumps(r[name].get(k)) for r in reports}) > 1:
                        varying.add(re.sub(r"\[\d+\]", "[*]", k))
            rec["varying"] = sorted(varying)
            if rec["fits_identical"]:
                listed |= varying
            result["cases"][f"{case}/{arm}"] = rec
            print(case, arm, rec["fits_identical"], rec["varying"], flush=True)
    result["excluded"] = sorted(listed)
    (work / "dev-rerun.json").write_text(json.dumps(result, indent=1))
    (HERE / "a2-dev-rerun.json").write_text(json.dumps(result, indent=1))
    print("listed:", result["excluded"])


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
