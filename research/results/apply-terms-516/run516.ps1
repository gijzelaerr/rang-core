# SPDX-License-Identifier: MIT
# apply-terms-516: #476's kernel bench (b476.py) on glacier, main checkout's
# extension against this worktree's, interleaved, 3 invocations x 3 runs per
# arm and shape, RAYON_NUM_THREADS=4. Run inside one shared 4-slot hold:
#   python tools/heavy_lock.py run --slots 4 --mem 12 -- pwsh -File run516.ps1
$env:RAYON_NUM_THREADS = "4"
$M = "C:\Users\gijsm\Github\rang\.venv\Scripts\python.exe"
$B = "C:\Users\gijsm\Worktrees\rang\apply-terms-516\.venv\Scripts\python.exe"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
foreach ($r in 1..3) {
  foreach ($shape in @("4 4096 0 gt", "4 4096 0 full", "64 64 2016 full", "64 64 2016 gt")) {
    $a = $shape.Split(" ")
    $m = & $M "$here\b476.py" @a 3
    "main   $r $m"
    $b = & $B "$here\b476.py" @a 3
    "branch $r $b"
  }
}
