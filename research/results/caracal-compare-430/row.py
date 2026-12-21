# SPDX-License-Identifier: MIT
"""caracal-compare-430: one value of a row in rows.json, for the shell drivers.

    python row.py ROW KEY            # e.g. R1 kind, R1 fields.target, R1 dev.selfcal.img_cell
    python row.py ROW chan_avg       # transform__2.split_field.chan_avg, else 1
    python row.py ROW solint         # selfcal.calibrate.gsols_timeslots[0], else 120 (shipped)
    python row.py ROW q_major_iteration_mode   # arm Q's WSClean mode (amendment 7), else empty
    python row.py ROW upstream   # whose 1GC and flags Q and R start from: K, or R (amendment 13.2)

Lists print comma-joined. `dev.KEY` reads a deviation's value; a missing one prints
the empty string.
"""

import json
import sys
from pathlib import Path

rows = json.loads((Path(__file__).parent / "rows.json").read_text())


def get(row, key):
    r = rows[row]
    if key == "chan_avg":
        return r["deviations"].get("transform__2.split_field.chan_avg", [1])[0]
    if key == "solint":
        return r["deviations"].get("selfcal.calibrate.gsols_timeslots", [[120]])[0][0]
    if key == "q_major_iteration_mode":
        return r.get(key, [""])[0]
    if key == "upstream":
        return r.get(key, ["K"])[0]
    if key.startswith("dev."):
        return r["deviations"].get(key[4:], [""])[0]
    node = r
    for k in key.split("."):
        node = node[k]
    return node


if __name__ == "__main__":
    v = get(*sys.argv[1:3])
    print(",".join(map(str, v)) if isinstance(v, list) else v)
