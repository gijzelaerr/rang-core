# SPDX-License-Identifier: MIT
# read_pair.ps1: read_bench.py on the dev-smoke copy, 3 pairs, 3 warm
# repeats (issue #462, glacier), with the hold's start and end in read.notes.
# Run under the heavy lock, exclusive.
$R = 'D:\rang\outputs\20261215-scatter-462'
$W = 'C:\Users\gijsm\Worktrees\rang\scatter-time-462'
$D = "$W\research\results\read-scatter-462"
Set-Location $W
"start $(Get-Date -Format s) held $env:RANG_HEAVY_LOCK_HELD" | Add-Content "$R\read.notes"
& "$W\.venv\Scripts\python.exe" "$D\read_bench.py" "$R\fixtures\dev-smoke\dev-smoke.ms" "$D\read_bench_glacier.json" 3 3
$rc = $LASTEXITCODE
"end $(Get-Date -Format s) rc $rc" | Add-Content "$R\read.notes"
exit $rc
