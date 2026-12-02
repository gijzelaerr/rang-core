# SPDX-License-Identifier: MIT
"""The development rows of one S-band block read from its result directory against
the frozen tolerances (research/sband-gate.md 5.1, 5.2): ug_summary.py's rows with
S band's labels, plus the polarisation-calibrator model row. Nothing is rescored.

    python sg_summary.py R S0|S1       -> R/summary.json, a markdown table on stdout

A row whose JSON is missing reads "not checked" (section 9: never met).
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "uhf-gate" / "scripts"))
import ug_summary as U

XCAL = {"S0": "3C 286", "S1": "3C 138"}


def main(r, block):
    out = U.rows(r, "D")  # "D": no J0408-6545 rows
    for x in out:
        x["gate"] = (x["gate"].replace("inner 1.0 deg", "inner 0.4 deg")
                     .replace("3C 286 parity", f"{XCAL[block]} parity")
                     .replace("Model row", "Primary model row"))  # fmt: skip
    m = U.load(r, "xcal-model.json")
    out.append({"gate": f"{XCAL[block]} model row" + ("" if block == "S0" else " (reported)"),
                "reading": "-" if m is None else
                f"max {m['max_abs_diff_over_peak']:.3g} of the peak ({m['rows']} rows)",
                "tolerance": "<= 1e-5", "met": None if m is None else bool(m["met"])})  # fmt: skip
    Path(r, "summary.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("| Gate | Reading | Tolerance | Outcome |\n| --- | --- | --- | --- |")
    for x in out:
        cells = [x["gate"], x["reading"], x["tolerance"], U.verdict(x["met"])]
        print("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
