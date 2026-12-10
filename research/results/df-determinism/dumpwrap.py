# SPDX-License-Identifier: MIT
"""`rang-core` with one addition: each polarisation solve's recipe
(`rang.cal_chain.recipe`: term, field, pre-applied tables by path, `common`
with its `ChainBudget`) is written to $DUMP_DIR/<term name>-<field>.json
before the solve runs, so `df_blocks.py` can repeat that exact solve.
Nothing else changes."""

import json
import os
import sys
from pathlib import Path

from rang import cal_chain

_orig = cal_chain._solve_fields


def _solve_fields(fn_name, ms, term, tables, common, executor):
    if fn_name == "solve_pol":
        out = Path(os.environ["DUMP_DIR"])
        out.mkdir(parents=True, exist_ok=True)
        for f in term["fields"]:
            r = cal_chain.recipe(fn_name, ms, term, f, tables, common)
            name = term.get("name", term["type"])
            (out / f"{name}-{f}.json").write_text(json.dumps(r, indent=1))
    return _orig(fn_name, ms, term, tables, common, executor)


cal_chain._solve_fields = _solve_fields

if __name__ == "__main__":
    from rang.core_cli import main

    sys.argv[0] = "rang-core"
    sys.exit(main())
