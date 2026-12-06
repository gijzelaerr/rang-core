# pause the fetch when any job takes the exclusive lock; stops only python processes running sg_refetch.py fetch
$steps = 'D:\rang\data\sband-heldout-mvf\logs\steps.log'
while ($true) {
  if ((Get-Content $steps -Tail 1) -match 'job exit rc 0') { 'fetch finished, no pause needed'; exit 0 }
  $s = (python C:/Users/gijsm/Github/rang/tools/heavy_lock.py status) | Select-Object -First 1
  if ($s -match '^exclusive: (?!free)') {
    $t = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    [IO.File]::AppendAllText($steps, "$t paused: a job holds the lock exclusively`n")
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'sg_refetch\.py fetch' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    "PAUSED $t"; exit 0
  }
  Start-Sleep 10
}
