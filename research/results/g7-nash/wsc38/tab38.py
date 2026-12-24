# SPDX-License-Identifier: MIT
"""tab38.py : section 10.1's reading, from the runs' own result.json files and the scores.

Per triple: snelkat/3.8, snelkat/3.7 and 3.8/3.7 ratios of wall, CPU (measure.py's process-group
CPU, user + system) and peak memory (RSS plus peak tmpfs, section 9.5's pairing). Per comparison:
the median of the triple ratios with its range, section 6's ratio of medians with its range
(min/max, max/min), and section 6's wording ("faster" when the wall ranges do not overlap).
Writes W/summary.json; prints markdown. Reported whatever it shows; no rule.
"""

import json
import statistics as st
from pathlib import Path

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
R, Q = W / "g7", W / "q"
MEAS = ("wall", "cpu", "mem")


def load(p):
    if not p.exists():
        return None
    r = json.loads(p.read_text())
    t = p.with_name("tmpfs.json")
    r["tmpfs_gb"] = json.loads(t.read_text())["peak_bytes"] / 1e9 if t.exists() else 0.0
    r["m"] = {
        "wall": r["wall_s"],
        "cpu": r["cpu_s"],
        "mem": r["peak_rss_gb"] + r["tmpfs_gb"],
    }
    r["ok"] = r.get("rc") == 0 and r.get("valid", True)
    return r


def word(a, b):
    """Section 6: a and b lists of walls; 'a faster', 'b faster' or 'level'."""
    if max(a) < min(b):
        return "first faster"
    if max(b) < min(a):
        return "second faster"
    return "level"


def compare(runs, names):
    """runs: {version: [result or None per triple]}; names: (snelkat, 3.8, 3.7) keys."""
    out = {"triples": [], "versions": {}}
    for v in names:
        ok = [r for r in runs[v] if r and r["ok"]]
        out["versions"][v] = {
            m: {
                "median": st.median([r["m"][m] for r in ok]) if ok else None,
                "range": [min(r["m"][m] for r in ok), max(r["m"][m] for r in ok)]
                if ok
                else None,
                "n": len(ok),
            }
            for m in MEAS
        }
        out["versions"][v]["failed"] = len(runs[v]) - len(ok)
    s, a, b = names
    for k in range(len(runs[s])):
        t = {}
        for x, y in ((s, a), (s, b), (a, b)):
            rx, ry = runs[x][k], runs[y][k]
            if rx and ry and rx["ok"] and ry["ok"]:
                t[f"{x}/{y}"] = {m: rx["m"][m] / ry["m"][m] for m in MEAS}
        out["triples"].append(t)
    out["pairs"] = {}
    for x, y in ((s, a), (s, b), (a, b)):
        key = f"{x}/{y}"
        rs = [t[key] for t in out["triples"] if key in t]
        vx, vy = out["versions"][x], out["versions"][y]
        row = {}
        for m in MEAS:
            if not rs or not vx[m]["median"] or not vy[m]["median"]:
                continue
            row[m] = {
                "median_of_triples": st.median([q[m] for q in rs]),
                "triple_range": [min(q[m] for q in rs), max(q[m] for q in rs)],
                "ratio_of_medians": vx[m]["median"] / vy[m]["median"],
                "s6_range": [vx[m]["range"][0] / vy[m]["range"][1], vx[m]["range"][1] / vy[m]["range"][0]],
            }  # fmt: skip
        if vx["wall"]["range"] and vy["wall"]["range"]:
            row["wording"] = word(vx["wall"]["range"], vy["wall"]["range"])
        out["pairs"][key] = row
    return out


def g7runs(gem, arm, j, n):
    if j == 16:
        d = {"gem": R / "gem", "38": R / "v38", "37": R / "v37"}
    else:
        d = {"gem": R / "j1-gem", "38": R / "j1-v38", "37": R / "j1-v37"}
    return {
        v: [load(d[v] / f"runs/{gem if v == 'gem' else arm}-j{j}-r{k}/result.json") for k in range(1, n + 1)]
        for v in ("gem", "38", "37")
    }  # fmt: skip


def cell(x, m):
    if not x[m]["median"]:
        return "–"
    return f"{x[m]['median']:.1f} [{x[m]['range'][0]:.1f}-{x[m]['range'][1]:.1f}]"


def fmt(row, m):
    if m not in row:
        return "–"
    r = row[m]
    return (
        f"{r['median_of_triples']:.4f} [{r['triple_range'][0]:.4f}, {r['triple_range'][1]:.4f}]; "
        f"{r['ratio_of_medians']:.4f} [{r['s6_range'][0]:.4f}, {r['s6_range'][1]:.4f}]"
    )


def show(title, c, names):
    print(f"\n### {title}\n")
    print("| Version | Wall s, median [range] | CPU s | Memory GB | Failed |")
    print("| --- | --- | --- | --- | ---: |")
    for v in names:
        x = c["versions"][v]

        print(
            f"| {v} | {cell(x, 'wall')} | {cell(x, 'cpu')} | {cell(x, 'mem')} | {x['failed']} |"
        )
    print(
        "\n| Ratio | Wall: median of triples [range]; ratio of medians [s6 range] | CPU | Memory | Wording |"
    )
    print("| --- | --- | --- | --- | --- |")
    for key, row in c["pairs"].items():
        print(
            f"| {key} | {fmt(row, 'wall')} | {fmt(row, 'cpu')} | {fmt(row, 'mem')} | {row.get('wording')} |"
        )
    print("\nPer triple:", json.dumps(c["triples"]))


def main():
    out = {}
    names = ("gem", "38", "37")
    for title, key, args in (
        ("5.2 -j 16, GD/WN", "j16-GD-WN", ("GD", "WN", 16, 3)),
        ("5.2 -j 16, GC/WM", "j16-GC-WM", ("GC", "WM", 16, 3)),
        ("5.2 -j 1, GC/WM", "j1-GC-WM", ("GC", "WM", 1, 3)),
        ("5.2 -j 1, GD/WN", "j1-GD-WN", ("GD", "WN", 1, 1)),
    ):
        out[key] = compare(g7runs(*args), names)
        show(title, out[key], names)
    q = {
        "R": [load(Q / f"rW-{k}/result.json") for k in (1, 2, 3)],
        "RF": [load(Q / f"rF-{k}/result.json") for k in (1, 2, 3)],
        "38": [load(Q / f"q38-{k}/result.json") for k in (1, 2, 3)],
        "37": [load(Q / f"q37-{k}/result.json") for k in (1, 2, 3)],
    }
    out["430-R0s"] = compare(q, ("R", "38", "37"))
    show("#430 R0s, R / Q-conv", out["430-R0s"], ("R", "38", "37"))
    out["430-R0s-RF"] = compare(q, ("RF", "38", "37"))
    show("#430 R0s, RF / Q-conv (10.4)", out["430-R0s-RF"], ("RF", "38", "37"))
    out["430-RF-R"] = compare(q, ("RF", "R", "37"))
    show("#430 R0s, RF / R (10.4)", out["430-RF-R"], ("RF", "R", "37"))
    print(
        "\nR FITS equal to amendment 14's r1-W:",
        [r and r.get("fits_equal_amendment14_r1W") for r in q["R"]],
    )
    print(
        "Q-conv image 3 ended:",
        {
            f"{v}-{k + 1}": r and r.get("image3_end")
            for v in ("38", "37")
            for k, r in enumerate(q[v])
        },
    )
    for f in (W / "search.json", R / "scores/compare.json", Q / "pairs.json"):
        out[f.name] = json.loads(f.read_text()) if f.exists() else None
    print("\nSearch:", json.dumps(out["search.json"]))
    (W / "summary.json").write_text(json.dumps(out, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
