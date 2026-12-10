# SPDX-License-Identifier: MIT
"""The averaged read block of every chain solve at given memory limits
(issue #468): `rang.cal_chunks.plan` as `core_pipeline.chain_chunk_plans`
calls it, wrapped to record each averaged solve's source rows and block.

python blocks.py CONFIG MS LIMIT_GB [LIMIT_GB ...]

Prints, per limit and solve, the source rows, the block (rows) and whether
the source rows are read in more than one block."""

import copy
import sys

from rang import cal_chunks, core_chunks, core_config, core_pipeline


def main(argv):
    config0 = core_config.resolve(core_config.load(argv[0]))[0]
    info = core_pipeline.inspect_ms(argv[1])
    seen = []
    plan0 = cal_chunks.plan

    def plan(*args, **kw):
        chunks, block = plan0(*args, **kw)
        avg = kw.get("average")
        if avg is not None:
            seen.append((avg.nsource, block, len(chunks)))
        return chunks, block

    cal_chunks.plan = plan
    for limit in argv[2:]:
        config = copy.deepcopy(config0)
        config["data"]["memory_limit_gb"] = float(limit)
        budget = core_chunks.budget(config, info)
        seen.clear()
        plans = core_pipeline.chain_chunk_plans(config, info, budget)
        for (where, _, field, _), (nsource, block, nchunks) in zip(
            plans, seen, strict=True
        ):
            print(
                f"limit {limit} {where} field {field}: {nsource} source rows, "
                f"block {block}, chunks {nchunks}, split {nsource > block}"
            )


if __name__ == "__main__":
    main(sys.argv[1:])
