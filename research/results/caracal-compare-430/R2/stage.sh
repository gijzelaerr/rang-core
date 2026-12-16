#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430 row R2, staging (decision D6, before any arm): a copy of E2-N's
# converted MS (1735268787) in R2's own run root, its native flags restored from the
# flag version rang_original, then the checks against E2-N's receipts:
#   FLAG and FLAG_ROW SHA-256 against results/e2n/flaghash-input.json (gate 2a's reference),
#   the DATA-state probe against results/e2n/datastate.json, a SHA-256 of DATA (recorded),
#   rang-core config check of rang-r2.yaml on the copy.
# Usage: stage.sh RUN_ROOT      (in a shared heavy_lock hold)
set -euo pipefail
H=$(dirname "$(dirname "$(realpath "$0")")")
source "$H/common.sh"
root=$(realpath "$1"); out=$root/stage; steps=$out/steps.tsv; mkdir -p "$out" "$root/ms"
E=/home/gijs/rang-data/outputs/e2n-20261116
ms=$root/ms/1735268787.ms
step copy-ms cp -a "$E/e2n.ms" "$ms"
step copy-fv cp -a "$E/e2n.ms.flagversions" "$ms.flagversions"
step restore casa "$root/ms" "from casatasks import flagmanager; flagmanager(vis='$ms', mode='restore', versionname='rang_original', merge='replace')"
step flaghash "$PY" "$H/../e2-acceptance-scripts/e2_flaghash.py" "$ms" "$out/flaghash.json"
step datastate "$PY" "$H/../e2n-scripts/e2n_datastate.py" "$ms" "$out/datastate.json"
step datahash "$PY" "$H/R2/datahash.py" "$ms" "$out/datahash.json"
step config-check "$RANG_VENV/bin/rang-core" config check "$H/rang-r2.yaml" "$ms"
"$PY" - "$H" "$out" <<'PY'
import json, sys
from pathlib import Path
h, out = Path(sys.argv[1]), Path(sys.argv[2])
ref = json.loads((h / "../e2n/flaghash-input.json").read_text())
got = json.loads((out / "flaghash.json").read_text())
ds_ref = json.loads((h / "../e2n/datastate.json").read_text())["fields"]
ds = json.loads((out / "datastate.json").read_text())["fields"]
res = {
    "rows_equal": got["rows"] == ref["rows"],
    "flag_equal": got["flag_sha256"] == ref["flag_sha256"],
    "flag_row_equal": got["flag_row_sha256"] == ref["flag_row_sha256"],
    "datastate_equal": {f: ds[f]["DATA"] == ds_ref[f]["DATA"] for f in ds_ref if f in ds},
}
res["pass"] = res["rows_equal"] and res["flag_equal"] and res["flag_row_equal"] and all(res["datastate_equal"].values())
(out / "check.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res))
sys.exit(0 if res["pass"] else 1)
PY
