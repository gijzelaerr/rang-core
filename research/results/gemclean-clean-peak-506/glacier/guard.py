"""Run run.py only if the exclusive hold starts before 07:00 local time."""
import subprocess, sys, time
now = time.localtime()
stamp = time.strftime("%H:%M:%S", now)
root = sys.argv[1]
with open(f"{root}/runs.log", "a") as f:
    f.write(f"{stamp} start {' '.join(sys.argv[2:])}\n")
if now.tm_hour >= 7 and now.tm_hour < 21:
    print("outside the timing window:", stamp)
    sys.exit(3)
r = subprocess.run([sys.executable, *sys.argv[2:]], stdout=subprocess.PIPE, text=True)
with open(f"{root}/runs.log", "a") as f:
    f.write(r.stdout + time.strftime("%H:%M:%S") + " end\n")
print(r.stdout)
sys.exit(r.returncode)
