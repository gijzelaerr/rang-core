# SPDX-License-Identifier: MIT
"""Repeat one dumped polarisation solve (`dumpwrap.py`'s recipe) under
several memory limits and read-block sizes, and compare the tables.

python df_blocks.py RECIPE OUT LABEL=LIMIT_GB:BLOCK... [--against NAME=TABLE...]

BLOCK is `@PATH` (a table written earlier, compared only), `plan` (the block `rang.cal_chunks.plan` gives at that limit) or a
number of source rows: `plan` is wrapped so that an averaged solve reads its
source rows in blocks of that many; the chunks stay as planned. Writes
OUT/<label>/<term> (the table, before the chain's clip) and OUT/report.json:
per label the planned block and chunks, and per pair of tables (and per
`--against` table, e.g. a dev_bench run's) each main column equal or not,
with the cells differing and the largest |a - b| and |a - b| / |b|."""

import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import cal_chain, cal_chunks, core_chunks
from rang.formats import caltable

MS_ROWS = 558558  # dev-cal (manifest.json)
CELL = (1024, 4)


def compare(a, b):
    out = {}
    for name in sorted(set(a.main) | set(b.main)):
        if name not in a.main or name not in b.main:
            out[name] = "missing"
            continue
        try:
            x = np.asarray([np.asarray(c) for c in a.main[name]])
            y = np.asarray([np.asarray(c) for c in b.main[name]])
        except ValueError:
            out[name] = "ragged"
            continue
        if x.shape != y.shape:
            out[name] = f"shape {x.shape} != {y.shape}"
            continue
        if x.dtype.kind not in "fc":
            n = int((x != y).sum())
            out[name] = "equal" if n == 0 else {"cells": n}
            continue
        same = (x == y) | (np.isnan(x) & np.isnan(y))
        n = int((~same).sum())
        if n == 0:
            out[name] = "equal"
            continue
        d = np.abs(x - y)[~same]
        r = d / np.maximum(np.abs(y)[~same], np.finfo(float).tiny)
        out[name] = {
            "cells": n,
            "of": int(x.size),
            "max_abs": float(d.max()),
            "max_rel": float(r.max()),
        }
    return out


def main(argv):
    recipe = json.loads(Path(argv[0]).read_text())
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rest = argv[2:]
    against = {}
    if "--against" in rest:
        i = rest.index("--against")
        against = dict(x.split("=", 1) for x in rest[i + 1 :])
        rest = rest[:i]
    variants = []
    for v in rest:
        label, spec = v.split("=", 1)
        limit, block = spec.split(":", 1)
        variants.append((label, float(limit), block))

    orig_plan = cal_chunks.plan
    seen = {}
    force = {}

    def plan(*args, **kw):
        chunks, block = orig_plan(*args, **kw)
        if kw.get("average") is not None:
            seen.update(planned_block=int(block), chunks=len(chunks))
            if force.get("block") is not None:
                block = int(force["block"])
            seen["block"] = int(block)
        return chunks, block

    cal_chunks.plan = plan
    report = {"recipe": argv[0], "variants": {}, "pairs": {}, "against": {}}
    tables = {}
    for label, limit, block in variants:
        if block.startswith("@"):  # a table written earlier: compare only
            tables[label] = caltable.read(block[1:])
            continue
        fn, ms, term, field, tabs, common = cal_chain.from_recipe(recipe, caltable.read)
        common["budget"] = core_chunks.Budget(limit, MS_ROWS, CELL).chain()
        force["block"] = None if block == "plan" else int(block)
        seen.clear()
        t0 = time.time()
        table, _record = fn(ms, term, field, tabs, common)
        secs = time.time() - t0
        path = out / label / term.get("name", term["type"])
        caltable.write(table, path)
        tables[label] = table
        report["variants"][label] = {
            "memory_limit_gb": limit,
            "block_arg": block,
            **seen,
            "seconds": round(secs, 1),
            "table_sha256": cal_chain._sha(table),
        }
        print(label, report["variants"][label], flush=True)
    labels = list(tables)
    for i, a in enumerate(labels):
        for b in labels[i + 1 :]:
            report["pairs"][f"{a} vs {b}"] = compare(tables[a], tables[b])
        for name, path in against.items():
            report["against"][f"{a} vs {name}"] = compare(
                tables[a], caltable.read(path)
            )
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
