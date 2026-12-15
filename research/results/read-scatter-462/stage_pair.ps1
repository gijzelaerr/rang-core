# SPDX-License-Identifier: MIT
# stage_pair.ps1 <tag>: one dev-smoke stage pair on glacier
# (issue #462), RANG_READ_SCATTER unset then 1, the second with --expect on
# the first. Each stage runs through phase_timer.py (rang-core-timed.cmd in the
# worktree's venv) for the flag and apply read seconds; the image stage's read
# is GeMClean's own `seconds.read`. Run under the heavy lock, exclusive.
param([string]$Tag = 'p1')
$ErrorActionPreference = 'Stop'
$R = 'D:\rang\outputs\20261215-scatter-462'
$W = 'C:\Users\gijsm\Worktrees\rang\scatter-time-462'
$Py = "$W\.venv\Scripts\python.exe"
$Core = "$W\.venv\Scripts\rang-core-timed.cmd"
New-Item -ItemType Directory -Force "$R\runs" | Out-Null
foreach ($arm in 'off', 'on') {
    $out = "$R\runs\$Tag-$arm"
    $env:PHASE_OUT = "$out.phases.jsonl"
    Remove-Item Env:RANG_READ_SCATTER -ErrorAction SilentlyContinue
    $extra = @()
    if ($arm -eq 'on') {
        $env:RANG_READ_SCATTER = '1'
        $extra = @('--expect', "$R\runs\$Tag-off\bench.json")
    }
    "start $arm $(Get-Date -Format s) held $env:RANG_HEAVY_LOCK_HELD" | Add-Content "$R\runs\$Tag.notes"
    Set-Location $W
    & $Py tools\dev_bench.py dev-smoke --fixtures "$R\fixtures" --d-cfg "$R\dcfg" `
        --rang-core $Core --threads 16 --out $out @extra
    $rc = $LASTEXITCODE
    "end $arm $(Get-Date -Format s) rc $rc" | Add-Content "$R\runs\$Tag.notes"
    if ($rc) { exit $rc }
}
Remove-Item Env:RANG_READ_SCATTER -ErrorAction SilentlyContinue
