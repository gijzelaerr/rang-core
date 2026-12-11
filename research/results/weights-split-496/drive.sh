#!/bin/bash
# driver: every phase in order, log to drive.log, DONE marker at the end
R=$HOME/rang-data/outputs/20261211-weights-split-496
N="bash $R/nash.sh"
cd "$R"
{
$N src main 37cc0ca6 && $N src branch acd061f9 ws.bundle && \
$N build main && $N build branch && \
{ $N unit > "$R/unit.log" 2>&1; echo "unit rc $?"; tail -5 "$R/unit.log"; } && \
$N gem uniform main -weight uniform && $N gem uniform branch -weight uniform && \
$N gem nomf main -weight briggs 0 -no-mf-weighting && $N gem nomf branch -weight briggs 0 -no-mf-weighting && \
{ for l in uniform nomf; do n=0; for f in "$R"/gem/$l-main/*.fits; do n=$((n+1)); cmp "$f" "$R/gem/$l-branch/$(basename "$f")" || echo "GEM DIFF $l $(basename "$f")"; done; echo "gem $l cmp done: $n files"; done; } && \
$N bench dev-smoke main-1 branch-1 && \
$N bench dev-img-3k main-1 branch-1 branch-2 main-2 main-3 branch-3
echo "rc $?"
} >> "$R/drive.log" 2>&1
touch "$R/DONE"
