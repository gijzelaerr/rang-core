# SPDX-License-Identifier: MIT
"""caracal-compare-430: arm K's CARACal configuration (research/caracal-compare-430.md 2, 3.3).

    python kconfig.py SHIPPED_YML ROWS_JSON ROW OUT_YML [--dataid ID]

SHIPPED_YML is CARACal 1.2.2's own `meerkat-continuum-defaults.yml`, read from the
installed package (GPL-2.0, so it is not copied into this repository); `k.sh` finds it
in nash's CARACal venv and records its SHA-256. The row's `deviations` (rows.json:
dotted key -> [value, reason]) are applied and nothing else; OUT_YML.diff lists each
changed key with its shipped value, new value and reason. Needs PyYAML.
"""

import hashlib
import json
import sys
from pathlib import Path


def _set(cfg, dotted, value):
    keys = dotted.split(".")
    node = cfg
    for k in keys[:-1]:
        if not isinstance(node.get(k), dict):
            node[k] = {}
        node = node[k]
    old = node.get(keys[-1], "<unset>")
    node[keys[-1]] = value
    return old


def write(shipped, row, out, dataid=None):
    import yaml

    text = Path(shipped).read_text()
    cfg = yaml.safe_load(text)
    sha = hashlib.sha256(text.encode()).hexdigest()
    lines = [
        f"# arm K configuration: {Path(shipped).name} (SHA-256 {sha}) with these changes"
    ]
    devs = dict(row["deviations"])
    if dataid is not None:
        devs["getdata.dataid"] = [[dataid], "the row's MS (getdata)"]
    changed = 0
    for key, (value, reason) in devs.items():
        old = _set(cfg, key, value)
        changed += 1
        lines.append(f"{key}: {json.dumps(old)} -> {json.dumps(value)}  # {reason}")
    Path(out).write_text(yaml.safe_dump(cfg, sort_keys=False))
    Path(str(out) + ".diff").write_text("\n".join(lines) + "\n")
    return {"out": str(out), "changed": changed}


if __name__ == "__main__":
    shipped, rows, row, out, *opts = sys.argv[1:]
    dataid = opts[opts.index("--dataid") + 1] if "--dataid" in opts else None
    r = json.loads(Path(rows).read_text())[row]
    print(json.dumps(write(shipped, r, out, dataid)))
