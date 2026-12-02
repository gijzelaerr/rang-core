# SPDX-License-Identifier: MIT
"""gemclean-mem: per run, the peaks (peak.py, GeMClean's report) and the printed estimate, as JSON.
Usage: collect.py RUNS_DIR OUT.json"""
import glob, json, os, re, sys

GIB = 1 << 30
out = {}
for arm in sorted(os.listdir(sys.argv[1])):
    for case in sorted(os.listdir(os.path.join(sys.argv[1], arm))):
        d = os.path.join(sys.argv[1], arm, case)
        r = {}
        if os.path.exists(f"{d}/peak.json"):
            p = json.load(open(f"{d}/peak.json"))
            r.update(wall_s=round(p["wall_s"], 1), rc=p["returncode"], largest_gib=round(p["largest_kib"] / (1 << 20), 3),
                     tree_sum_gib=round(p["tree_sum_kib"] / (1 << 20), 3))
        reps = sorted(glob.glob(f"{d}/**/*report.json", recursive=True))
        peaks = []
        for f in reps:
            try:
                j = json.load(open(f))
            except Exception:
                continue
            if "peak_memory_bytes" in j:
                e = j.get("memory_estimate")
                peaks.append({"report": os.path.relpath(f, d), "peak_gib": round(j["peak_memory_bytes"] / GIB, 3),
                              "estimate_gib": round(e["gib"], 3) if isinstance(e, dict) else None})
        if peaks:
            r["gemclean"] = peaks
        logs = glob.glob(f"{d}/**/*.log", recursive=True) + glob.glob(f"{d}/out.txt")
        for f in logs:
            for line in open(f, errors="replace"):
                if "channels at once" in line or "memory estimate:" in line or "no estimate" in line:
                    r.setdefault("lines", []).append(line.strip()[:220])
        out[f"{arm}/{case}"] = r
json.dump(out, open(sys.argv[2], "w"), indent=1)
for k, v in out.items():
    g = v.get("gemclean", [])
    print(k, v.get("largest_gib"), v.get("tree_sum_gib"), v.get("wall_s"), [(x["peak_gib"], x["estimate_gib"]) for x in g])
