#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10 inputs on nash (shared holds, not timed), in this amendment's own run root:
# 1. G7's cal.ms and the snelkat 0.7.0 venv, rebuilt by setup.sh (../setup.sh unchanged),
#    checked file by file against section 8's SHA-256 list (receipts/cal.ms.sha256);
# 2. amendment 14's R0s input (fair-430 K/target-flagged.ms), a real copy, checked file by file
#    against amendment 14's input-check.json; K/output linked as fair.py's prep links it.
# Ends with SETUP-DONE or exits non-zero.
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
mkdir -p "$W/logs" "$Q/K"
bash "$H/setup.sh"
if cmp -s "$R/bin/cal.ms.sha256" "$H/../receipts/cal.ms.sha256"; then
  echo "cal.ms EQUAL to g7-nash section 8"
else
  diff "$R/bin/cal.ms.sha256" "$H/../receipts/cal.ms.sha256" | head; echo "cal.ms DIFFERS"; exit 4
fi
if [ ! -f "$Q/K/copied" ]; then
  q=$(quota -w | awk '/^\//{print int($2/1048576)}')
  [ $((q + 30)) -le 9500 ] || { echo "quota $q G + 30 G over 9,500 G"; exit 3; }
  rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/q/K/target-flagged.ms"
  $LOCK run --slots 2 --mem 4 -- $NICE cp -a "$FT/K/target-flagged.ms" "$Q/K/target-flagged.ms"
  touch "$Q/K/copied"
fi
[ -L "$Q/K/output" ] || ln -s "$(readlink "$FT/K/output")" "$Q/K/output"
$LOCK run --slots 8 --mem 8 -- $NICE python3 -I - "$Q/K/target-flagged.ms" "$FT/input-check.json" <<'PY'
import hashlib, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
d, ref = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text())["sha256"]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()
fs = [p for p in sorted(d.rglob("*")) if p.is_file() and p.name != "table.lock"]
with ThreadPoolExecutor(8) as ex:
    got = dict(zip([str(p.relative_to(d)) for p in fs], ex.map(sha, fs)))
bad = sorted(k for k in set(got) | set(ref) if got.get(k) != ref.get(k))
print(f"R0s input: {len(got)} files, {len(bad)} differ from input-check.json", bad[:5])
sys.exit(1 if bad else 0)
PY
echo SETUP-DONE
