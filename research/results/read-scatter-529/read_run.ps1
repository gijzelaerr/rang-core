# SPDX-License-Identifier: MIT
# read_run.ps1: read_bench.py (from read-scatter-462) on the dev-smoke copy,
# 3 pairs x 3 warm repeats, arms off,1,auto:0.25,auto,auto:0.75 (issue #529,
# glacier), with the hold's start and end in read.notes. Run under the heavy
# lock, exclusive. Exits 3 without reading if the hold starts after 07:45
# (exclusive runs on glacier end at 08:00).
$R = 'D:\rang\outputs\20261215-scatter-auto-529'
$W = 'C:\Users\gijsm\Worktrees\rang\scatter-auto-time-529'
$D = "$W\research\results\read-scatter-529"
Set-Location $W
$now = Get-Date
if ($now.Hour -ge 8 -or ($now.Hour -eq 7 -and $now.Minute -ge 45)) {
    "skipped $(Get-Date -Format s): too late for an exclusive run" | Add-Content "$R\read.notes"
    exit 3
}
"start $(Get-Date -Format s) held $env:RANG_HEAVY_LOCK_HELD" | Add-Content "$R\read.notes"
& "$W\.venv\Scripts\python.exe" "$W\research\results\read-scatter-462\read_bench.py" "$R\dev-smoke.ms" "$D\read_bench_glacier.json" 3 3 off,1,auto:0.25,auto,auto:0.75
$rc = $LASTEXITCODE
"end $(Get-Date -Format s) rc $rc" | Add-Content "$R\read.notes"
exit $rc
