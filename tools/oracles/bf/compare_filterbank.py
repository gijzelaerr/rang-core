# SPDX-License-Identifier: MIT
"""B0 oracle, step 2 (research/bf-timeseries-scope.md, section 10): read the
files `sigpyproc_dump.py` wrote with `rang.filterbank` and compare with
sigpyproc's reading. Gate: every header keyword sigpyproc parsed from the
file equal, header length and nsamples equal, data equal element by element.

    python tools/oracles/bf/compare_filterbank.py <outdir> [<receipt.json>]
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import filterbank

COMPUTED = {"hdrlen", "unknown_keys", "filelen", "datalen", "nsamples", "filename"}


def main(out, receipt=None):
    manifest = json.loads((out / "manifest.json").read_text())
    rows, ok = {}, True
    for name in manifest["cases"]:
        path = out / f"{name}.fil"
        ref = json.loads((out / f"{name}.header.json").read_text())
        want = np.load(out / f"{name}.npy")
        h, got = filterbank.read(path)
        keys = sorted(set(ref) - COMPUTED)
        bad_keys = [k for k in keys if h.header.get(k) != ref[k]]
        row = {
            "keys_compared": len(keys),
            "keys_differ": bad_keys,
            "header_bytes": [h.header_bytes, ref["hdrlen"]],
            "nsamples": [h.nsamples, ref["nsamples"]],
            "shape": list(got.shape),
            "data_equal": bool(np.array_equal(got[:, 0, :], want)),
            "max_abs_diff": float(np.max(np.abs(got[:, 0, :] - want)))
            if got.size
            else 0.0,
        }
        row["pass"] = (
            not bad_keys
            and h.header_bytes == ref["hdrlen"]
            and h.nsamples == ref["nsamples"]
            and row["data_equal"]
            and ref["unknown_keys"] == []
        )
        ok &= row["pass"]
        rows[name] = row
    result = {
        "oracle": f"sigpyproc {manifest['sigpyproc']}",
        "seed": manifest["seed"],
        "cases": rows,
        "pass": ok,
    }
    text = json.dumps(result, indent=1)
    print(text)
    if receipt:
        Path(receipt).write_text(text + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None))
