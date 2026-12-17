# SPDX-License-Identifier: MIT
"""caracal-compare-430: shape a target-only cut as CARACal's transform__2 leaves it.

    python fixms.py MS TARGET

native-oracles.md section 8: CARACal 1.2.2 stops in obsconf on #65's cut (IndexError,
KeyError '3') because FIELD and SOURCE still list the three calibrators that have no
rows in the cut. This keeps only TARGET's FIELD and SOURCE rows, renumbers the target to
field 0 and source 0, and rewrites FIELD_ID of the main table. MS is changed in place
(k.sh runs it on its own copy). The summary JSON is written by fixms.sh with CARACal's
own msutils image.
"""

import json
import sys

import numpy as np


def shape(ms, target):
    from casacore import tables as pt

    f = pt.table(f"{ms}/FIELD", readonly=False, ack=False)
    names = list(f.getcol("NAME"))
    if names.count(target) != 1:
        sys.exit(f"{ms}: FIELD has {names.count(target)} rows named {target}")
    old = names.index(target)
    main = pt.table(ms, readonly=False, ack=False)
    fid = main.getcol("FIELD_ID")
    others = sorted(set(np.unique(fid).tolist()) - {old})
    if others:
        sys.exit(
            f"{ms}: main table has rows of fields {others}, not only {target} ({old})"
        )
    if old != 0:
        main.putcol("FIELD_ID", np.zeros_like(fid))
    main.close()
    drop = [i for i in range(len(names)) if i != old]
    if drop:
        f.removerows(drop)
    if "SOURCE_ID" in f.colnames():
        f.putcell("SOURCE_ID", 0, 0)
    f.close()
    src_dropped = 0
    s = pt.table(f"{ms}/SOURCE", readonly=False, ack=False)
    if s.nrows():
        sn = list(s.getcol("NAME"))
        drop = [i for i, n in enumerate(sn) if n != target]
        src_dropped = len(drop)
        if drop:
            s.removerows(drop)
        if s.nrows():
            s.putcol("SOURCE_ID", np.zeros(s.nrows(), dtype=np.int32))
    s.close()
    return {
        "ms": str(ms),
        "target": target,
        "field_was": old,
        "fields_removed": len(names) - 1,
        "source_rows_removed": src_dropped,
        "main_rows": len(fid),
    }


if __name__ == "__main__":
    print(json.dumps(shape(sys.argv[1], sys.argv[2])))
