#!/bin/bash
# driver: every phase in order, log to drive.log, DONE marker at the end
R=$HOME/rang-data/outputs/20261210-weights-par
N="bash $R/nash.sh"
cd "$R"
{
$N src main 517f1151 && $N src branch f4b8d5de wp.bundle && \
$N build main && $N build branch && \
{ $N unit > "$R/unit.log" 2>&1; echo "unit rc $?"; tail -5 "$R/unit.log"; } && \
$N uniform main && $N uniform branch && \
{ for f in "$R"/uniform/main/*.fits; do cmp "$f" "$R/uniform/branch/$(basename "$f")" || echo "UNIFORM DIFF $(basename "$f")"; done; echo "uniform cmp done: $(ls "$R"/uniform/main/*.fits | wc -l) files"; } && \
$N bench dev-smoke main-1 branch-1 && \
$N bench dev-img-3k main-1 branch-1 branch-2 main-2 main-3 branch-3
echo "rc $?"
} >> "$R/drive.log" 2>&1
touch "$R/DONE"
