#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# V5 on nash: score every r1 run (v5_measure.py), the section 6 verdicts and the time ratios
# (v5_score.py), the S1 PSF check of section 9 (psf_halfpower.py), and a small archive.
set -uo pipefail
W=$HOME/Worktrees/rang/v5-obit
R=$HOME/rang-data/outputs/20261206-v5-obit
S=$W/research/results/v5-obit-scripts
VPY=$W/.venv/bin/python
N="nice -n 19 ionice -c3"
A=$R/archive
mkdir -p "$A/measures" "$A/timing" "$A/checks"
for d in "$R"/runs/*-r1 "$R"/runs/*-r1-niter0; do
  [ -f "$d/timing.json" ] || continue
  n=$(basename "$d")
  case $n in *niter0) ;; *) [ -s "$d/measures.json" ] || $N $VPY $S/v5_measure.py "$d" $W/research/results/v5-obit-sources.json "$R/select" > "$d/measures.json" || echo "measure failed $n";; esac
  [ -s "$d/measures.json" ] && cp "$d/measures.json" "$A/measures/$n.json"
done
for d in "$R"/runs/*; do
  [ -f "$d/timing.json" ] && cp "$d/timing.json" "$A/timing/$(basename "$d").json"
  [ -f "$d/load-before.txt" ] && head -2 "$d/load-before.txt" | tail -1 > "$A/timing/$(basename "$d").load-before.txt"
done
$VPY $S/nash/v5_score.py "$R" > "$A/v5-obit.json"
cp "$R"/select/check-*.json "$R"/select/select.out "$R"/select/v5-obit-sources-remade.json "$A/checks/" 2>/dev/null
cp "$R"/uv/*.json "$R"/runs.tsv "$R"/plan-*.log "$A/checks/" 2>/dev/null
cp "$R"/build/*.txt "$R"/build/*.time "$A/checks/" 2>/dev/null
cp "$R"/data/s1-sha256.txt "$R"/data/cal.ms-sha256.txt "$R"/data/cal.ms.copied "$A/checks/" 2>/dev/null
psf=()
for f in "$R"/runs/W-S1-j16-r1/w-MFS-psf.fits "$R"/runs/G-S1-j16-r1/g-MFS-psf.fits; do [ -f "$f" ] && psf+=("$f"); done
[ ${#psf[@]} -gt 0 ] && $VPY $S/psf_halfpower.py "${psf[@]}" > "$A/checks/psf-halfpower.json" 2>&1
du -sh "$A"
echo FINALIZE-DONE
