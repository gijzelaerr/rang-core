# SPDX-License-Identifier: MIT
"""Checks before the single read (research/selfcal-strategy.md, amendment 8).

    python precheck.py ROOT OUT.json

Provenance, resolved configuration, receipts, flags and products of the five
arms, and the shared inputs' hashes. Reads no image, gain, wall or clean value.
Run with venv-tools (python-casacore).
"""

import json
import re
import sys
from pathlib import Path

import numpy as np
import share_inputs

ARMS = ("A0", "A3", "A4", "A6", "Ac")
OPTIONS = {
    "intermediate_nmiter": {"A3": 2, "Ac": 2},
    "average_copy": {"A4": True, "Ac": True},
    "warm_start": {"A6": True, "Ac": True},
}
DEFAULT = {"intermediate_nmiter": None, "average_copy": False, "warm_start": False}
COMMIT = "830383c2279f8be6ec8900e517d3e3a40cc6ca2b"
WHEEL = "d8c345b69e78d17d84c0078daed042bc74ac7d76d8b5133e09168ca59a6f7ab4"


def flat(d, pre=""):
    for k, v in d.items():
        if isinstance(v, dict):
            yield from flat(v, f"{pre}{k}.")
        else:
            yield f"{pre}{k}", v


def flags(ms):
    """Shape and flagged count of FLAG: the column is there and readable."""
    from casacore import tables as ct

    t = ct.table(str(ms), ack=False)
    n = flagged = 0
    for s in range(0, t.nrows(), 50000):
        f = t.getcol("FLAG", s, min(50000, t.nrows() - s))
        n += f.size
        flagged += int(np.count_nonzero(f))
    cols = sorted(t.colnames())
    t.close()
    return {"cells": n, "flagged": flagged, "columns": cols}


def main(root, out):
    root = Path(root)
    rec, bad = {"arms": {}}, []

    def need(ok, what):
        if not ok:
            bad.append(what)

    cut = flags(root / "cut/cut.ms")
    rec["cut_flags"] = cut
    before = json.loads((root / "shared-before.json").read_text())
    share_inputs.hash_(root / "cut/cut.ms", root / "shared-after.json")
    after = json.loads((root / "shared-after.json").read_text())
    src = share_inputs.files(root / "cut/cut.ms")
    for c in share_inputs.COLUMNS:
        need(before[c]["sha256"] == after[c]["sha256"], f"shared {c} changed")
    base = None
    for a in ARMS:
        d = root / a
        prov = (d / "provenance.txt").read_text()
        need(prov.count(COMMIT) == 2, f"{a}: tree or wheel commit")
        need(WHEEL in prov, f"{a}: wheel hash")
        need(re.search(r"^end ", prov, re.MULTILINE), f"{a}: no end line")
        need("RAYON_NUM_THREADS=6\n" in prov, f"{a}: threads")
        need("cfg.yaml: valid" in (d / "config-check.txt").read_text(), f"{a}: config")
        need("Exit status: 0" in (d / "time-run.txt").read_text(), f"{a}: exit status")
        for c, p in share_inputs.files(d / "cut.ms").items():
            need(p.stat().st_ino == src[c].stat().st_ino, f"{a}: {c} not the cut's")
        run = d / "cut.ms.rang-run"
        cfg = dict(flat(json.loads((run / "config.resolved.json").read_text())))
        opts = {}
        for k, values in OPTIONS.items():
            (key,) = [q for q in cfg if q.split(".")[-1] == k]
            opts[k] = cfg.pop(key)
            need(opts[k] == values.get(a, DEFAULT[k]), f"{a}: {k} = {opts[k]}")
        base = base or cfg
        diff = [k for k in sorted(set(cfg) | set(base)) if cfg.get(k) != base.get(k)]
        need(not diff, f"{a}: configuration differs from A0: {diff}")
        receipts = sorted(p.name for p in (run / "receipts").iterdir())
        need(len(receipts) == 1, f"{a}: receipts {receipts}")
        for r in receipts:
            json.loads((run / "receipts" / r).read_text())
        sc = run / "selfcal" / "ILTJ153010"
        want = [run / "state.json", run / "selfcal" / "summary.json"]
        for r in ("round-1", "round-2", "final"):
            want += [sc / r / f"image-MFS-{k}.fits" for k in ("image", "residual")]
            want += [sc / r / f"image-{i:04d}-{k}.fits" for i in range(8)
                     for k in ("image", "model", "residual", "psf")]  # fmt: skip
        want += [sc / r / "gains.qc" for r in ("round-1", "round-2")]
        missing = [str(p) for p in want if not p.exists()]
        need(not missing, f"{a}: missing {missing}")
        f = flags(d / "cut.ms")
        need(f["cells"] == cut["cells"], f"{a}: FLAG shape")
        need("CORRECTED_DATA" in f["columns"], f"{a}: no CORRECTED_DATA")
        versions = sorted(p.name for p in (d / "cut.ms.flagversions").iterdir())
        need(versions, f"{a}: no flag versions")
        rec["arms"][a] = {"options": opts, "receipts": receipts, "flags": f,
                          "flagversions": versions, "differs_from_a0": diff}  # fmt: skip
    rec["shared"] = {"before": before, "after": after}
    rec["failed"] = bad
    Path(out).write_text(json.dumps(rec, indent=1) + "\n")
    print("precheck:", "PASS" if not bad else f"FAIL {bad}")
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main(*sys.argv[1:])
