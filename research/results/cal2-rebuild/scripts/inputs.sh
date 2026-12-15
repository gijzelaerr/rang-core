#!/usr/bin/env bash
# Copy the verified pilot store (MAIN_0, tiles 5-8) into the run root, check it against the
# repository's pilot manifest, then fetch the 78 GKB-net gain objects and check them too.
set -euo pipefail
. "$(dirname "$0")/env.sh"
S=$R/scripts
SRC=$HOME/rang-data/outputs/f8-20261128/d/data/eso137-pilot/ESO137
mkdir -p "$R/data/eso137-pilot" "$R/gains"
[ -d "$R/data/eso137-pilot/ESO137" ] || cp -a "$SRC" "$R/data/eso137-pilot/ESO137"
/usr/bin/time -f "pilot check %e s" $NICE python3 -I "$S/check_manifest.py" "$S/gemclean-heldout-pilot-manifest.json" "$R/data/eso137-pilot" "$R/pilot-check.json"
/usr/bin/time -f "gain fetch %e s" $NICE python3 -I "$S/fetch_gains.py" "$S/gemclean-heldout-gains-manifest.json" "$R/gains"
/usr/bin/time -f "gain check %e s" $NICE python3 -I "$S/check_manifest.py" "$S/gemclean-heldout-gains-manifest.json" "$R/gains" "$R/gains-check.json"
echo INPUTS-DONE
