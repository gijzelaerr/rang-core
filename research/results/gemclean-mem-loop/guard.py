# SPDX-License-Identifier: MIT
"""gemclean-mem: run a command only while the host has memory for it.
Usage: guard.py LOG.json PEAK_GB -- CMD...   (inside the heavy_lock hold)
Starts only if available RAM - PEAK_GB >= 6 GB (exit 75 otherwise); samples available RAM every
0.5 s and kills its own process tree under 3 GB (exit 76). Appends one JSON line to LOG.json."""
import json, subprocess, sys, time
import psutil

G = 1 << 30
log, peak = sys.argv[1], float(sys.argv[2])
cmd = sys.argv[sys.argv.index("--") + 1 :]
start = psutil.virtual_memory().available / G
rec = {"utc": time.strftime("%FT%TZ", time.gmtime()), "cmd": cmd, "expected_peak_gb": peak, "available_start_gib": round(start, 2)}
rc = 75
if start - peak >= 6:
    p = subprocess.Popen(cmd)
    low = start
    stopped = False
    while p.poll() is None:
        a = psutil.virtual_memory().available / G
        low = min(low, a)
        if a < 3 and not stopped:
            stopped = True
            try:
                tree = psutil.Process(p.pid).children(recursive=True) + [psutil.Process(p.pid)]
            except psutil.NoSuchProcess:
                tree = []
            for q in tree:
                try:
                    q.kill()
                except psutil.NoSuchProcess:
                    pass
        time.sleep(0.5)
    rc = 76 if stopped else p.returncode
    rec["available_min_gib"] = round(low, 2)
rec["rc"] = rc
open(log, "a").write(json.dumps(rec) + "\n")
print("guard:", json.dumps({k: v for k, v in rec.items() if k != "cmd"}), flush=True)
sys.exit(rc)
