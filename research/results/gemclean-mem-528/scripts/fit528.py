# SPDX-License-Identifier: MIT
"""Refit and gate Q of research/gemclean-memlimit.md section 11 (issue #528).

    fit528.py OUT_ROOT RESULT_DIR

Adapted from results/gemclean-memlimit/scripts/fit.py (same formulas as
core/src/gemclean/memlimit.rs). OUT_ROOT/img/<arm>/<tag>/image-report.json,
arm `after` (branch psf-mem-528) and `before` (main 7117cca1).

- Refit: the fixed parts from the branch binary's F*-bin heap phases, the
  larger of each precision's pair, rounded up to 0.1 (section 6's rule).
- Check: E recomputed with the shipped constants must equal each report's
  `memory_estimate.bytes` (to 1 byte in 1e6), so the script matches the code.
- Gate Q: every extension case of each arm, E (shipped and refit) against M
  (`peak_memory_bytes`), and the default refusal (E above 8 GiB).
Writes RESULT_DIR/fit.json and RESULT_DIR/gate.md.
"""

import json
import math
import sys
from pathlib import Path

MARGIN = 1.03
GIB = 2**30
SHIPPED = {
    8: {"k_psf": 10.6, "k_beam": 74.2, "k_clean": 186.0},
    4: {"k_psf": 10.7, "k_beam": 73.9, "k_clean": 186.7},
}
CASES = {
    "F1": ("held out", 4096),
    "F2": ("held out", 2048),
    "F3": ("held out", 4096),
    "F4": ("held out", 2048),
    "V1": ("base", 4096),
    "V2": ("base", 2048),
    "V3": ("held out", 3072),
    "V4": ("base", 4096),
    "V5": ("held out", 3072),
    "F1j16": ("held out", 4096),
}


def exact(i):
    t, c, a = i["real"], i["kept_cells"], i["weighted"]
    n2 = i["n"] ** 2
    psf2 = 4 * n2
    dense = 16 * c + i["uvw_bytes"]
    dense_m = (8 + t) * c + i["uvw_bytes"]
    return {
        "dense": dense,
        "measurement": dense + (4 * c if t == 4 else 0),
        "psf": dense_m + i["grid_2n"] + psf2 * t + (8 + 2 * t) * a,
        "beam": dense_m + psf2 * 8 + 8 * a + (8 + t) * a,
        "clean": i["uvw_bytes"] + (20 + 3 * t) * a + i["grid_n"],
        "n2": n2,
        "psf2": psf2,
    }


def heap_phases(rep):
    ph = rep["memory"]["phases"]
    lab = [p["label"] for p in ph]
    live = ph[lab.index("compact")]["heap_end_bytes"]
    psf = ph[lab.index("psf 2n")]["heap_peak_bytes"]
    beam = max(
        ph[lab.index(x)]["heap_peak_bytes"] for x in ("plan", "beam", "compacted")
    )
    i0 = lab.index("compacted") + 1
    clean = max(p["heap_peak_bytes"] for p in ph[i0:] if p["label"] != "write")
    return live, psf, beam, clean


def estimate(i, k):
    x = exact(i)
    rest = max(i["resident"] - x["dense"], 0)
    phases = {
        "read and weights": i["resident_peak"],
        "measurement": rest + x["measurement"],
        "psf 2n": rest + x["psf"] + k["k_psf"] * x["psf2"],
        "plan, beam and compaction": rest + x["beam"] + k["k_beam"] * x["n2"],
        "major and minor cycles": rest + x["clean"] + k["k_clean"] * x["n2"],
    }
    top = max(phases, key=phases.get)
    extra = 16 * 2**20 * max(0, i.get("threads", 8) - 8)
    return phases[top] * MARGIN + extra, top, phases


def up(v):
    return math.ceil(v * 10 - 1e-9) / 10


def main():
    root, res = Path(sys.argv[1]), Path(sys.argv[2])
    fits = {}
    for real, tags in ((8, ("F1-bin", "F2-bin")), (4, ("F3-bin", "F4-bin"))):
        ks = []
        for tag in tags:
            rep = json.loads(
                (root / "img/after" / tag / "image-report.json").read_text()
            )
            i = rep["memory_estimate"]["inputs"]
            x = exact(i)
            live, psf, beam, clean = heap_phases(rep)
            rest = live - x["dense"]
            ks.append(
                {
                    "case": tag,
                    "heap_rest": rest,
                    "k_psf": (psf - rest - x["psf"]) / x["psf2"],
                    "k_beam": (beam - rest - x["beam"]) / x["n2"],
                    "k_clean": (clean - rest - x["clean"]) / x["n2"],
                    "heap": {"check": live, "psf": psf, "beam": beam, "clean": clean},
                    "grid_2n": i["grid_2n"],
                }
            )
        fits[real] = {
            "cases": ks,
            "refit": {
                k: up(max(c[k] for c in ks)) for k in ("k_psf", "k_beam", "k_clean")
            },
            "shipped": SHIPPED[real],
        }
    rows = []
    for arm in ("before", "after"):
        for tag, (ms, _side) in CASES.items():
            d = root / "img" / arm / tag
            p = d / "image-report.json"
            if not p.exists():
                rows.append({"arm": arm, "case": tag, "missing": True})
                continue
            rep = json.loads(p.read_text())
            me = rep["memory_estimate"]
            i = me["inputs"]
            e_s, ph_s, _ = estimate(i, SHIPPED[i["real"]])
            e_r, ph_r, _ = estimate(i, fits[i["real"]]["refit"])
            m = rep["peak_memory_bytes"]
            rows.append(
                {
                    "arm": arm,
                    "case": tag,
                    "ms": ms,
                    "n": i["n"],
                    "real": i["real"],
                    "threads": i["threads"],
                    "weighted": i["weighted"],
                    "grid_2n": i["grid_2n"],
                    "M_bytes": m,
                    "E_report_bytes": me["bytes"],
                    "E_shipped_bytes": round(e_s),
                    "script_matches_code": abs(e_s - me["bytes"]) <= 1e-6 * me["bytes"],
                    "E_refit_bytes": round(e_r),
                    "phase": ph_s,
                    "phase_refit": ph_r,
                    "M_gib": m / GIB,
                    "E_gib": me["bytes"] / GIB,
                    "E_refit_gib": e_r / GIB,
                    "lower": me["bytes"] >= m,
                    "upper": me["bytes"] <= 1.15 * m,
                    "lower_refit": e_r >= m,
                    "refused_at_8": me["bytes"] / GIB > 8,
                    "wall_s": json.loads((d / "peak.json").read_text())["wall_s"],
                }
            )
    (res / "fit.json").write_text(
        json.dumps({"fits": fits, "Q": rows}, indent=1) + "\n", newline="\n"
    )
    by = {(r["arm"], r["case"]): r for r in rows if not r.get("missing")}
    out = [
        (
            "| case | MS | size | prec. | threads | M (GiB) | E before | E after | E/M after "
            "| E >= M (both arms) | E <= 1.15 M | refused at 8 GiB before / after | E after, refit | phase after |"
        ),
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- |",
    ]
    for tag, (ms, side) in CASES.items():
        a, b = by.get(("after", tag)), by.get(("before", tag))
        if a is None:
            out.append(f"| {tag} | missing |")
            continue
        prec = "f64" if a["real"] == 8 else "f32"
        eb = f"{b['E_gib']:.4f}" if b else "-"
        rb = ("yes" if b["refused_at_8"] else "no") if b else "-"
        ra = "yes" if a["refused_at_8"] else "no"
        out.append(
            f"| {tag} | {ms} | {side}² | {prec} | {a['threads']} | {a['M_gib']:.4f} | {eb} "
            f"| {a['E_gib']:.4f} | {a['E_gib'] / a['M_gib']:.3f} | "
            f"{'yes' if a['lower'] and (b is None or b['lower']) else 'NO'} | {'yes' if a['upper'] else 'no'} | {rb} / {ra} | {a['E_refit_gib']:.4f} | {a['phase']} |"
        )
    (res / "gate.md").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(out))
    for real, f in fits.items():
        print(real, "refit", f["refit"], "shipped", f["shipped"])
        for c in f["cases"]:
            print(
                "  ",
                c["case"],
                {k: round(c[k], 2) for k in ("k_psf", "k_beam", "k_clean")},
            )
    bad = [r for r in rows if not r.get("missing") and not r["script_matches_code"]]
    print("script matches code:", not bad, [(r["arm"], r["case"]) for r in bad])


if __name__ == "__main__":
    main()
