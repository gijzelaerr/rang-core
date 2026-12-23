# SPDX-License-Identifier: MIT
"""tab38.py : section 10's reading, from the runs' own result.json files (and the scores).

Per step 1 pair and per step 3 round against the 3.7 anchor: the ratio 3.8/3.7 of wall, CPU
(measure.py's process-group CPU, user + system) and peak memory (RSS plus peak tmpfs, section
9.5's pairing; step 3 has no tmpfs). The rule: 3.8 within 5 % of 3.7 in wall on every step 1 pair
and every step 3 round. Step 2 is reported only. Writes W/summary.json; prints markdown.
"""

import json
from pathlib import Path

W = Path("/home/gijs/rang-data/outputs/20261223-wsc38")
R, Q = W / "g7", W / "q"


def load(p):
    return json.loads(p.read_text()) if p.exists() else None


def g7(d):
    r = load(d / "result.json")
    if r is None:
        return None
    t = load(d / "tmpfs.json")
    r["tmpfs_gb"] = t["peak_bytes"] / 1e9 if t else 0.0
    r["mem_gb"] = r["peak_rss_gb"] + r["tmpfs_gb"]
    tv = r.get("time_v", {})
    r["usersys_s"] = float(tv.get("user_s", 0)) + float(tv.get("sys_s", 0))
    return r


def ratio(a, b):
    if not a or not b or a.get("rc") or b.get("rc") or not a.get("valid", True):
        return None
    return {
        "wall": a["wall_s"] / b["wall_s"],
        "cpu": a["cpu_s"] / b["cpu_s"],
        "mem": a.get("mem_gb", a["peak_rss_gb"]) / b.get("mem_gb", b["peak_rss_gb"]),
    }


def row(r):
    if r is None:
        return "not run | | | |"
    ph = r.get("phases", {})
    return (
        f"{r['wall_s']:.1f} | {r['cpu_s']:.0f} | {r['peak_rss_gb']:.2f} | {r.get('tmpfs_gb', 0):.2f} "
        f"| rc {r['rc']}, nb {r['neighbour_mean']:.2f}, valid {r.get('valid')}, "
        f"maj {ph.get('major_cycles')}, inv {ph.get('inversion')}, pred {ph.get('prediction')}, "
        f"dec {ph.get('deconvolution')}"
    )


def main():
    out = {"step1": {}, "step3": {}, "step2": {}, "ref": None}
    ref = g7(R / "ref/runs/GD-j16-r1")
    s8 = "1d784e1b56197c87c4d6bb339a4b1b63c65d5473dd3ec79bf5862431e1d4a744"
    if ref:
        out["ref"] = {
            "wall_s": ref["wall_s"],
            "model_equal_section8": ref["sha256"].get("model") == s8,
        }
    print("## Step 1 (-j 16, T4)\n")
    print(
        "| Arm | Pair | 3.7 wall s | CPU s | RSS GB | tmpfs GB | | 3.8 wall s | CPU s | RSS GB | tmpfs GB | | 3.8/3.7 wall | CPU | mem |"
    )
    print(
        "| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |"
    )
    ok = True
    for arm in ("WN", "WM"):
        for p in (1, 2, 3):
            a = g7(R / f"v38/runs/{arm}-j16-r{p}")
            b = g7(R / f"v37/runs/{arm}-j16-r{p}")
            x = ratio(a, b)
            out["step1"][f"{arm}-p{p}"] = {"v38": a, "v37": b, "ratio": x}
            within = x is not None and abs(x["wall"] - 1) <= 0.05
            ok &= within
            rs = (
                f"{x['wall']:.4f} | {x['cpu']:.4f} | {x['mem']:.4f}"
                if x
                else "– | – | –"
            )
            print(f"| {arm} | {p} | {row(b)} | {row(a)} | {rs} |")
    print("\n## Step 3 (R0s Q-conv)\n")
    anc = load(Q / "q37-1/result.json")
    print(
        "| Round | Wall s | CPU s | Peak RSS GB | Steps | Image 3 ended | 3.8/3.7 wall | CPU | mem |"
    )
    print("| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: |")
    for n in ("q37-1", "q38-1", "q38-2", "q38-3"):
        r = load(Q / n / "result.json")
        x = ratio(r, anc) if n != "q37-1" else None
        out["step3"][n] = {"run": r, "ratio": x}
        if n != "q37-1":
            within = x is not None and abs(x["wall"] - 1) <= 0.05
            ok &= within
        if r is None:
            print(f"| {n} | not run | | | | | | | |")
            continue
        rs = f"{x['wall']:.4f} | {x['cpu']:.4f} | {x['mem']:.4f}" if x else "– | – | –"
        print(f"| {n} | {r['wall_s']:.1f} | {r['cpu_s']:.0f} | {r['peak_rss_gb']:.1f} | {r['steps']} "
              f"| {r.get('image3_end')} | {rs} |")  # fmt: skip
    print("\n## Step 2 (-j 1, WM, no T4; reported only)\n")
    a, b = g7(R / "j1-v38/runs/WM-j1-r1"), g7(R / "j1-v37/runs/WM-j1-r1")
    out["step2"] = {"v38": a, "v37": b, "ratio": ratio(a, b)}
    print(f"3.7: {row(b)}\n\n3.8: {row(a)}\n\nratio {out['step2']['ratio']}")
    out["rule_holds"] = ok
    print(
        f"\nRule (3.8 within 5 % of 3.7 in wall on every step 1 pair and step 3 round): {ok}"
    )
    print(f"GD reference: {out['ref']}")
    (W / "summary.json").write_text(json.dumps(out, indent=1, default=str) + "\n")


if __name__ == "__main__":
    main()
