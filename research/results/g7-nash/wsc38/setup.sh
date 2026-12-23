#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# g7-nash setup on nash (shared holds, not timed): the snelkat 0.7.0 venv from PyPI, and G7's
# 512-channel cal.ms rebuilt from the checked pilot store and gains with the recipe's code
# (examples/gemclean_heldout_real.py at 4eea9dff, cal2-rebuild's venv): gainload, calibrate.
#   setsid nohup bash setup.sh >> $R/setup.log 2>&1 &
set -euo pipefail
. "$(dirname "$0")/env.sh"
mkdir -p "$R/inputs" "$R/logs" "$R/bin"
q(){ echo "quota $(date +%FT%T) $1: $(quota -w | awk '/^\//{print int($2/1048576) " G"}')"; }
step(){ name=$1; slots=$2; mem=$3; shift 3
  if [ -f "$R/logs/$name.done" ]; then echo "skip $name"; return; fi
  q "before $name"
  $LOCK run --slots "$slots" --mem "$mem" -- $NICE /usr/bin/time -v -o "$R/logs/$name.time" "$@" > "$R/logs/$name.log" 2>&1
  touch "$R/logs/$name.done"
  grep -E "Elapsed|Maximum resident" "$R/logs/$name.time" | sed "s/^/$name /"
}
# 1. snelkat 0.7.0 from public PyPI, its own venv, the wheel's SHA-256 checked.
if [ ! -x "$V/bin/gemclean" ]; then rm -rf "$V"
  mkdir -p "$R/wheel"
  url=$(python3 -I -c 'import json,urllib.request as u
d=json.load(u.urlopen("https://pypi.org/pypi/snelkat/0.7.0/json"))
print([x["url"] for x in d["urls"] if x["filename"].endswith("manylinux_2_28_x86_64.whl")][0])')
  curl -sSfL -o "$R/wheel/snelkat-0.7.0-cp310-abi3-manylinux_2_28_x86_64.whl" "$url"
  echo "$WHEEL_SHA  $R/wheel/snelkat-0.7.0-cp310-abi3-manylinux_2_28_x86_64.whl" | sha256sum -c
  uv venv --python 3.12 "$V"
  uv pip install --python "$V/bin/python" --index-url https://pypi.org/simple \
    "$R/wheel/snelkat-0.7.0-cp310-abi3-manylinux_2_28_x86_64.whl" astropy scipy
  uv pip freeze --python "$V/bin/python" > "$R/bin/venv-freeze.txt"
fi
"$V/bin/gemclean" -version > "$R/bin/gemclean-version.txt" 2>&1 || true
"$V/bin/gemclean" -help > "$R/bin/gemclean-help.txt" 2>&1 || true
# 2. Inputs. Pilot store hard-linked (no quota), gains copied.
[ -d "$R/inputs/eso137-pilot" ] || cp -al "$CR/data/eso137-pilot" "$R/inputs/eso137-pilot"
[ -d "$R/inputs/gains" ] || cp -a "$CR/gains" "$R/inputs/gains"
Z=$R/inputs/eso137-pilot/ESO137/ms1_target.zarr
step gainload 1 6 $HPY "$HELD" gainload "$R/inputs/gains" "$Z" "$R/inputs/gains.npz"
tail -1 "$R/logs/gainload.log" | cut -c1-300
step calibrate 1 8 $HPY "$HELD" calibrate "$Z" "$R/inputs/gains.npz" "$R/inputs/cal.ms"
tail -1 "$R/logs/calibrate.log" | cut -c1-300
chmod -R a-w "$R/inputs/cal.ms"
(cd "$R/inputs/cal.ms" && find . -type f | LC_ALL=C sort | xargs sha256sum) > "$R/bin/cal.ms.sha256"
q "after calibrate"
# 3. Provenance of the WSClean SIF (the native nash build, as amendment 14 of #430).
sha256sum "$SIF" > "$R/bin/wsclean.provenance"
cat "$SIFD/wsclean-commit.txt" >> "$R/bin/wsclean.provenance"
apptainer exec "$SIF" wsclean -version 2>&1 | head -6 >> "$R/bin/wsclean.provenance"
echo SETUP-DONE
