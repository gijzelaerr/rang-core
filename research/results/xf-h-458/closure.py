#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458, the post hoc reads of the amendment, from score458.py's
signed.json (signed arg(x / x_CASA,stored) per channel, degrees).

- shift(arm) = signed(arm) - signed(casa): what swapping that arm's tables
  to rang's does to CASA's own solve.
- closure: shift(B) + shift(Kcross) + shift(par) against shift(rang).
- remainder: signed(stored rang) - signed(rang): rang's Xf minus CASA's solve
  on all of rang's tables (solver, model, data handling).
Kept channels only (signed.json's "kept", score458.py's skip_filled_b mask).

    python closure.py signed.json -> JSON on stdout
"""

import json
import sys

import numpy as np

BANDS = [(580, 853), (853, 873), (873, 877), (877, 913), (913, 925),
         (962, 1050), (1050, 1088)]  # fmt: skip


def wrap(x):
    return (x + 180.0) % 360.0 - 180.0


def stats(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if not x.size:
        return {"n": 0}
    a = np.abs(x)
    return {"n": int(x.size), "signed_median": float(np.median(x)),
            "abs_median": float(np.median(a)), "abs_p95": float(np.percentile(a, 95)),
            "abs_max": float(a.max())}  # fmt: skip


def main(signed_path):
    with open(signed_path, encoding="utf-8") as fh:
        s = json.load(fh)
    nu = np.asarray(s["nu_mhz"])
    kept = np.zeros(nu.size, bool)
    kept[s.pop("kept")] = True
    g = {k: np.asarray([np.nan if v is None else v for v in s[k]], float)
         for k in s if k != "nu_mhz"}  # fmt: skip
    shift = {
        a: wrap(g[a] - g["casa"]) for a in ("B", "Kcross", "par", "rang") if a in g
    }
    out = {"shift": {}, "closure": {}, "remainder": {}}

    def banded(x):
        r = {"kept": stats(np.where(kept, x, np.nan))}
        for lo, hi in BANDS:
            m = kept & (nu >= lo) & (nu < hi)
            r[f"{lo}-{hi}"] = stats(x[m])
        return r

    for a, x in shift.items():
        out["shift"][a] = banded(x)
    if all(a in shift for a in ("B", "Kcross", "par", "rang")):
        out["closure"] = banded(
            wrap(shift["B"] + shift["Kcross"] + shift["par"] - shift["rang"])
        )
    if "rang" in g:
        out["remainder"] = banded(wrap(g["stored"] - g["rang"]))
        out["stored"] = banded(g["stored"])
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
