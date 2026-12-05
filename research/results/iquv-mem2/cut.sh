#!/bin/bash
# SPDX-License-Identifier: MIT
# research/iquv-mem2.md: one GeMClean run on the small cut (own copy of
# gate3c-averaging's p3.ms, cross hands weighted and flagged apart by
# make_cut.py), joined IQUV with arm A5's options, from Git Bash. The caller
# wraps it in the main checkout's heavy_lock.py.
#   cut.sh TAG BINARY [extra ...]  -> $P/runs/<TAG>/: fits.sha256, log.txt, report, time.json
set -u
P=D:/rang/tmp/20261205-iquv-mem2
H=$(cd "$(dirname "$0")" && pwd -W)
PY=D:/rang/tmp/20261205-iquv-mem2/venv/Scripts/python.exe
tag=$1; bin=$2; shift 2
out=$P/runs/$tag; rm -rf "$out"; mkdir -p "$out"
s=$(date +%s)
"$PY" "$H/../iquv-mem/memtime.py" "$out/time.json" -- "$bin" -name "$out/image" -size 2048 2048 \
  -scale 2asec -weight briggs 0.0 -channels-out 8 -join-channels -pol IQUV -join-polarizations \
  -data-column DATA -no-update-model-required -j 4 -niter 1000000 -mgain 0.9 \
  -auto-threshold 3.0 -auto-mask 5 -wgridder-accuracy 0.0001 -memory-report -temp-dir "$out" "$@" \
  "$P/cut.ms" > "$out/log.txt" 2>&1
rc=$?
(cd "$out" && sha256sum *.fits *mask*.json 2>/dev/null > fits.sha256; [ "${KEEP:-0}" = 1 ] || rm -f *.fits)
left=$(ls "$out" | grep -c '\.spill$\|\.tmp$' || true)
echo "$(date -Is) $tag rc=$rc secs=$(( $(date +%s) - s )) temp_left=$left" >> "$P/runs.log"
exit $rc
