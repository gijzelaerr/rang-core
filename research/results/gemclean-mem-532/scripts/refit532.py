# SPDX-License-Identifier: MIT
"""Issue #532 (research/gemclean-memlimit.md section 12): gate Q re-read on
#528's archived glacier reports with grid_n counting the residual passes'
held planes (MAJOR_GRIDS_HELD = 2, since #500), the shipped fixed parts
("proposed"), and, for the record only, a refit on the held grid_n. Read-only.

    python research/results/gemclean-mem-532/scripts/refit532.py

grid_n with the fix: each F*-bin report's "gridder: grids" buffer (the grids
the residual passes held); the extension cases with the same grid_n take the
same value. V3 and V5 (3072²) have no binary case. Their plane is inferred: of
the plane groups g that the code could give (min(4, 2 GiB / plane) == g), the
one whose plane lies between that precision's 2048² and 4096² planes (g = 4
for both), so they hold two planes. INFERRED, not read: the glacier re-run of
section 12.4 reads them.
E is recomputed with
fit528.py's formulas (which match the code's E in all 20 rows there); the
thread term is the shipped 16 MiB. Writes ../gate532.md and ../gate532.json.
"""

import importlib.util
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
R528 = HERE.parents[1] / "gemclean-mem-528"
spec = importlib.util.spec_from_file_location("fit528", R528 / "scripts" / "fit528.py")
fit528 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fit528)

GIB = 2**30
BIN = {8: ("F1-bin", "F2-bin"), 4: ("F3-bin", "F4-bin")}


def report(tag):
    return json.loads((R528 / "reports" / f"after-{tag}-report.json").read_text())


def held_grids():
    """grid_n as counted (the whole group) -> grid_n the residual passes held,
    and the cases where that is inferred (see the module docstring)."""
    out, planes = {}, {}
    for real, tags in BIN.items():
        for tag in tags:
            rep = report(tag)
            i = rep["memory_estimate"]["inputs"]
            held = [
                b["bytes"]
                for b in rep["memory"]["buffers"]
                if b["label"] == "gridder: grids"
            ]
            out[i["grid_n"]] = held[0]
            planes[(real, i["n"])] = held[0] // 2  # every F*-bin case holds two planes
    inferred = {}
    for tag in fit528.CASES:
        i = report(tag)["memory_estimate"]["inputs"]
        if i["grid_n"] in out:
            continue
        lo, hi = planes[(i["real"], 2048)], planes[(i["real"], 4096)]
        ok = [g for g in (1, 2, 3, 4)
              if i["grid_n"] % g == 0 and min(4, 2**31 // (i["grid_n"] // g)) == g
              and lo <= i["grid_n"] // g <= hi]  # fmt: skip
        assert len(ok) == 1, (tag, ok)
        g = ok[0]
        out[i["grid_n"]] = i["grid_n"] // g * min(g, 2)
        inferred[tag] = g
    return out, inferred


def refit(fixed_grid):
    fits = {}
    for real, tags in BIN.items():
        ks = []
        for tag in tags:
            rep = report(tag)
            i = dict(rep["memory_estimate"]["inputs"])
            i["grid_n"] = fixed_grid.get(i["grid_n"], i["grid_n"])
            x = fit528.exact(i)
            live, psf, beam, clean = fit528.heap_phases(rep)
            rest = live - x["dense"]
            ks.append({"case": tag,
                       "k_psf": (psf - rest - x["psf"]) / x["psf2"],
                       "k_beam": (beam - rest - x["beam"]) / x["n2"],
                       "k_clean": (clean - rest - x["clean"]) / x["n2"]})  # fmt: skip
        fits[real] = {
            "cases": ks,
            "refit": {
                k: math.ceil(max(c[k] for c in ks) * 10 - 1e-9) / 10
                for k in ("k_psf", "k_beam", "k_clean")
            },
        }
    return fits


def main():
    fixed_grid, inferred = held_grids()
    fits = refit(fixed_grid)
    refitted = {r: f["refit"] for r, f in fits.items()}
    rows = []
    for tag in fit528.CASES:
        rep = report(tag)
        i = rep["memory_estimate"]["inputs"]
        m = rep["peak_memory_bytes"]
        j = dict(i, grid_n=fixed_grid.get(i["grid_n"], i["grid_n"]))
        arms = {
            "shipped": fit528.estimate(i, fit528.SHIPPED[i["real"]]),
            "proposed": fit528.estimate(j, fit528.SHIPPED[i["real"]]),
            "grid_n held, refit": fit528.estimate(j, refitted[i["real"]]),
        }
        row = {"case": tag, "real": i["real"], "threads": i["threads"], "n": i["n"],
               "grid_n": i["grid_n"], "grid_n_held": j["grid_n"], "M_gib": m / GIB}  # fmt: skip
        for a, (e, top, _) in arms.items():
            row[a] = {"E_gib": e / GIB, "E_over_M": e / m, "phase": top, "lower": e >= m,
                      "upper": e <= 1.15 * m, "refused_at_8": e / GIB > 8}  # fmt: skip
        assert (
            abs(row["shipped"]["E_gib"] * GIB - rep["memory_estimate"]["bytes"])
            < 1e-6 * m
        )
        rows.append(row)
    out = ["Refit on the held grid_n (larger of each pair, rounded up):", ""]
    out += ["| | k_psf | k_beam | k_clean |", "| --- | ---: | ---: | ---: |"]
    for real, f in fits.items():
        p = "f64" if real == 8 else "f32"
        for c in f["cases"]:
            out.append(
                f"| {c['case']} ({p}) | {c['k_psf']:.2f} | {c['k_beam']:.2f} | {c['k_clean']:.2f} |"
            )
        r = f["refit"]
        out.append(f"| refit {p} | {r['k_psf']} | {r['k_beam']} | {r['k_clean']} |")
    out += ["", ("| case | prec. | threads | grid_n counted -> held (MiB) | M (GiB) | E/M shipped "
            "| E/M proposed | E/M grid_n held, refit (not applied) | E proposed (GiB) | phase | refused at 8 GiB, shipped / proposed |"),
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |"]  # fmt: skip
    for r in rows:
        prec = "f64" if r["real"] == 8 else "f32"
        g = f"{r['grid_n'] / 2**20:.0f} -> {r['grid_n_held'] / 2**20:.0f}"
        g += " (inferred)" if r["case"] in inferred else ""
        ref = " / ".join(
            "yes" if r[a]["refused_at_8"] else "no" for a in ("shipped", "proposed")
        )
        out.append(f"| {r['case']} | {prec} | {r['threads']} | {g} | {r['M_gib']:.4f} | "
                   f"{r['shipped']['E_over_M']:.3f} | {r['proposed']['E_over_M']:.3f} | "
                   f"{r['grid_n held, refit']['E_over_M']:.3f} | {r['proposed']['E_gib']:.4f} | {r['proposed']['phase']} | {ref} |")  # fmt: skip
    out += ["", "Gate Q (E >= M everywhere; E <= 1.15 M everywhere):"]
    for a in ("shipped", "proposed", "grid_n held, refit"):
        lo = all(r[a]["lower"] for r in rows)
        up = all(r[a]["upper"] for r in rows)
        out.append(f"- {a}: {'yes' if lo else 'NO'}, {'yes' if up else 'NO'}")
    (HERE.parent / "gate532.md").write_text(
        "\n".join(out) + "\n", encoding="utf-8", newline="\n"
    )
    (HERE.parent / "gate532.json").write_text(
        json.dumps({"fits": fits, "rows": rows, "inferred_group": inferred}, indent=1)
        + "\n",
        newline="\n",
    )
    print("\n".join(out))


if __name__ == "__main__":
    main()
