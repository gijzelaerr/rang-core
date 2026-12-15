# SPDX-License-Identifier: MIT
"""Section 12.4's read of the glacier re-run (issue #532).

    gate532_glacier.py BRANCH_ROOT MAIN_ROOT RESULT_DIR

BRANCH_ROOT/img/<tag> holds cases532.sh's runs (memthread-532), MAIN_ROOT/img/<tag>
cases532-main.sh's (main b9612fc8, the reference arm: #528's FITS were deleted).
For each of the ten cases: E (`memory_estimate.bytes`) and M (`peak_memory_bytes`)
on both arms, grid_n, the binding phase, the run's exit, and the SHA-256 of every
FITS on both arms. Rule (12.4): E >= M and E <= 1.15 M in all ten cases on the
branch, and every FITS equal to the reference arm's. Writes RESULT_DIR/gate-glacier.md
and gate-glacier.json, and copies the reports, peaks and logs into RESULT_DIR.
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

GIB = 2**30
TAGS = ["F1", "F2", "F3", "F4", "V1", "V2", "V3", "V4", "V5", "F1j16"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def arm(root, tag):  # image-report.json, image-*.fits
    d = Path(root) / "img" / tag
    rep = json.loads((d / "image-report.json").read_text())
    peak = json.loads((d / "peak.json").read_text())
    est = rep["memory_estimate"]
    phase = max(est["phases"], key=lambda p: p["bytes"])["phase"]
    fits = {p.name: sha(p) for p in sorted(d.glob("image*.fits"))}
    return {
        "E": est["bytes"],
        "M": rep["peak_memory_bytes"],
        "grid_n": est["inputs"]["grid_n"],
        "grid_2n": est["inputs"]["grid_2n"],
        "threads": est["inputs"]["threads"],
        "phase": phase,
        "returncode": peak["returncode"],
        "wall_s": peak["wall_s"],
        "fits": fits,
        "dir": d,
    }


def main():
    broot, mroot, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    rows, ok = [], True
    for tag in TAGS:
        b, m = arm(broot, tag), arm(mroot, tag)
        r = b["E"] / b["M"]
        same = bool(b["fits"]) and b["fits"] == m["fits"]
        lower, upper = b["E"] >= b["M"], b["E"] <= 1.15 * b["M"]
        ok &= lower and upper and same and b["returncode"] == 0
        rows.append(
            {
                "case": tag,
                "branch": {k: v for k, v in b.items() if k != "dir"},
                "main": {k: v for k, v in m.items() if k != "dir"},
                "E_over_M": r,
                "lower": lower,
                "upper": upper,
                "fits_equal": same,
                "n_fits": len(b["fits"]),
            }
        )
        for a, src in (("branch", b["dir"]), ("main", m["dir"])):
            shutil.copy(
                src / "image-report.json", out / "reports" / f"{a}-{tag}-report.json"
            )
            shutil.copy(src / "peak.json", out / "reports" / f"{a}-{tag}-peak.json")
            shutil.copy(src / "gemclean.log", out / "logs" / f"{a}-{tag}-gemclean.log")
    (out / "gate-glacier.json").write_text(
        json.dumps({"pass": ok, "rows": rows}, indent=1)
    )
    g = lambda x: f"{x / GIB:.4f}"
    lines = [
        (
            "| case | threads | grid_n MiB main -> branch | M (GiB) | E main (GiB) | E branch (GiB) "
            "| E/M branch | E >= M | E <= 1.15 M | FITS equal (n) | refused at 8 GiB | phase (branch) |"
        ),
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |",
    ]
    for w in rows:
        b, m = w["branch"], w["main"]
        lines.append(
            f"| {w['case']} | {b['threads']} | {m['grid_n'] / 2**20:.0f} -> {b['grid_n'] / 2**20:.0f} "
            f"| {g(b['M'])} | {g(m['E'])} | {g(b['E'])} | {w['E_over_M']:.3f} "
            f"| {'yes' if w['lower'] else 'NO'} | {'yes' if w['upper'] else 'NO'} "
            f"| {'yes' if w['fits_equal'] else 'NO'} ({w['n_fits']}) "
            f"| {'yes' if b['E'] > 8 * GIB else 'no'} | {b['phase']} |"
        )
    lines.append("")
    lines.append(
        f"Rule of 12.4 (all ten: E >= M, E <= 1.15 M, FITS equal): {'PASS' if ok else 'FAIL'}"
    )
    (out / "gate-glacier.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
