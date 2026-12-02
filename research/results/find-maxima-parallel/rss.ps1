# find-maxima-parallel: peak working set of S3 replays, main against branch (both resync paths, 3 cycles, -j 16).
$scr = 'D:/rang/tmp/20261202-findmax'
$scales = '0,21.602083646195844,43.20416729239169,86.40833458478338,172.81666916956675,345.6333383391335,691.266676678267,1382.533353356534'
$bins = @{ main = 'C:/Users/gijsm/Worktrees/rang/findmax-base/core/target/release/gemclean.exe';
           branch = 'C:/Users/gijsm/Worktrees/rang/find-maxima-parallel/core/target/release/gemclean.exe' }
foreach ($p in 'def', 'fou') {
  foreach ($a in 'main', 'branch') {
    $d = "$scr/rss/$a-$p"; New-Item -ItemType Directory -Force $d | Out-Null
    $argv = @('-name', "$d/run", '-size', '4096', '4096', '-scale', '1asec', '-channels-out', '4', '-niter', '1000000',
      '-nmiter', '3', '-mgain', '0.9', '-auto-threshold', '3', '-join-channels', '-fit-spectral-pol', '2', '-multiscale',
      '-multiscale-cache-gb', '30', '-multiscale-scales', $scales, '-j', '16', '-replay', "$scr/dump/replay")
    if ($p -eq 'fou') { $argv += '-multiscale-fourier-resync' }
    $proc = Start-Process -FilePath $bins[$a] -ArgumentList $argv -PassThru -NoNewWindow -RedirectStandardOutput "$d/out.txt"
    $peak = 0
    while (-not $proc.HasExited) { $proc.Refresh(); if ($proc.PeakWorkingSet64 -gt $peak) { $peak = $proc.PeakWorkingSet64 }; Start-Sleep -Milliseconds 200 }
    "{0} {1} peak_ws_gb {2:N2}" -f $a, $p, ($peak / 1GB)
  }
}
