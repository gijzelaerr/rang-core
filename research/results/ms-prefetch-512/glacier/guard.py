# SPDX-License-Identifier: MIT
"""Run a command only if the exclusive hold starts in glacier's timing
window (21:00 to 07:00 local time): python guard.py ROOT command..."""

import subprocess
import sys
import time

now = time.localtime()
stamp = time.strftime("%Y-%m-%d %H:%M:%S", now)
root = sys.argv[1]
with open(f"{root}/runs.log", "a") as f:
    f.write(f"{stamp} start {' '.join(sys.argv[2:])}\n")
if 7 <= now.tm_hour < 21:
    print("outside the timing window:", stamp)
    sys.exit(3)
r = subprocess.run(sys.argv[2:], check=False, stdout=subprocess.PIPE, text=True)
with open(f"{root}/runs.log", "a") as f:
    f.write(r.stdout + time.strftime("%H:%M:%S") + " end\n")
print(r.stdout)
sys.exit(r.returncode)
