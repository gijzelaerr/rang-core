# SPDX-License-Identifier: MIT
"""Issue #532 (research/gemclean-memlimit.md section 12): gate Q re-read on
#528's archived glacier reports with the proposed constants. Read-only; no run.

    python research/results/gemclean-mem-532/scripts/refit532.py

Inputs: research/results/gemclean-mem-528/reports/after-<case>-report.json
(branch psf-mem-528 arm, merged) and fit.json's refit. E is recomputed by
fit528.py's formulas (which match the code's E in all 20 rows there) with
the thread term as a parameter. Writes ../gate532.md and ../gate532.json.
"""

import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
R528 = HERE.parents[1] / "gemclean-mem-528"
spec = importlib.util.spec_from_file_location("fit528", R528 / "scripts" / "fit528.py")
fit528 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fit528)

GIB = 2**30
MIB = 2**20
REFIT = {
    int(k): v["refit"]
    for k, v in json.loads((R528 / "fit.json").read_text())["fits"].items()
}
ARMS = {
    "shipped": (fit528.SHIPPED, 16),
    "refit only": (REFIT, 16),
    "thread term only": (fit528.SHIPPED, 8),
    "proposed": (REFIT, 8),
}


def estimate(i, k, thread_mib):
    e, top, _ = fit528.estimate(i, k)
    extra = 16 * MIB * max(0, i["threads"] - 8)  # fit528's (the shipped) term
    return e - extra + thread_mib * MIB * max(0, i["threads"] - 8), top


def main():
    rows = []
    for tag in fit528.CASES:
        rep = json.loads((R528 / "reports" / f"after-{tag}-report.json").read_text())
        i = rep["memory_estimate"]["inputs"]
        m = rep["peak_memory_bytes"]
        row = {"case": tag, "real": i["real"], "threads": i["threads"], "n": i["n"],
               "M_gib": m / GIB, "E_report_gib": rep["memory_estimate"]["bytes"] / GIB}  # fmt: skip
        for arm, (ks, t) in ARMS.items():
            e, top = estimate(i, ks[i["real"]], t)
            row[arm] = {"E_gib": e / GIB, "E_over_M": e / m, "phase": top,
                        "lower": e >= m, "upper": e <= 1.15 * m, "refused_at_8": e / GIB > 8}  # fmt: skip
        assert (
            abs(row["shipped"]["E_gib"] - row["E_report_gib"])
            < 1e-6 * row["E_report_gib"]
        )
        rows.append(row)
    f1, f1j16 = rows[0], rows[-1]
    slope = (f1j16["M_gib"] - f1["M_gib"]) * GIB / MIB / 8
    out = [
        f"Measured growth F1 -> F1j16: {slope:.2f} MiB per thread above 8.",
        "",
        "| case | prec. | threads | M (GiB) | "
        + " | ".join(f"E/M {a}" for a in ARMS)
        + " | E proposed (GiB) | refused at 8 GiB, shipped / proposed |",
        "| --- | --- | ---: | ---: | "
        + " | ".join("---:" for _ in ARMS)
        + " | ---: | --- |",
    ]
    for r in rows:
        prec = "f64" if r["real"] == 8 else "f32"
        cells = " | ".join(f"{r[a]['E_over_M']:.3f}" for a in ARMS)
        ref = "/".join(
            "yes" if r[a]["refused_at_8"] else "no" for a in ("shipped", "proposed")
        )
        out.append(f"| {r['case']} | {prec} | {r['threads']} | {r['M_gib']:.4f} | {cells} "
                   f"| {r['proposed']['E_gib']:.4f} | {ref} |")  # fmt: skip
    ok = {
        a: (all(r[a]["lower"] for r in rows), all(r[a]["upper"] for r in rows))
        for a in ARMS
    }
    out += ["", "Gate Q per arm (E >= M everywhere, E <= 1.15 M everywhere):"]
    out += [
        f"- {a}: {'yes' if lo else 'NO'}, {'yes' if up else 'NO'}"
        for a, (lo, up) in ok.items()
    ]
    (HERE.parent / "gate532.md").write_text(
        "\n".join(out) + "\n", encoding="utf-8", newline="\n"
    )
    (HERE.parent / "gate532.json").write_text(
        json.dumps(
            {"refit": REFIT, "slope_mib_per_thread": slope, "rows": rows}, indent=1
        )
        + "\n",
        newline="\n",
    )
    print("\n".join(out))


if __name__ == "__main__":
    main()
