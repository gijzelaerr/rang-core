"""mcp_loop.py <worktree> <tag> <runs> <parallel> <burners>: run
test_confirmed_run_backs_up_then_runs `runs` times, `parallel` pytest processes
at once, beside `burners` busy-loop processes; print pass/fail counts and the
FileNotFoundError count."""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

root, tag, runs, par, burners = (
    Path(sys.argv[1]),
    sys.argv[2],
    int(sys.argv[3]),
    int(sys.argv[4]),
    int(sys.argv[5]),
)
py = root / ".venv" / "Scripts" / "python.exe"
out = Path(__file__).parent / "mcp-logs" / tag
out.mkdir(parents=True, exist_ok=True)
TEST = "tests/test_mcp_server.py::test_confirmed_run_backs_up_then_runs"


def one(i):
    t = time.time()
    r = subprocess.run(
        [str(py), "-m", "pytest", "-q", "-p", "no:cacheprovider", TEST],
        check=False,
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    text = r.stdout + r.stderr
    (out / f"{i:03d}.log").write_text(text, encoding="utf-8")
    return r.returncode, "FileNotFoundError" in text, time.time() - t


burn = [
    subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(burners)
]
start = time.time()
try:
    with ThreadPoolExecutor(par) as pool:
        results = list(pool.map(one, range(runs)))
finally:
    for b in burn:
        b.kill()
fails = sum(1 for rc, _, _ in results if rc != 0)
fnf = sum(1 for _, f, _ in results if f)
mean = sum(r[2] for r in results) / len(results)
print(
    f"{tag}: {runs - fails}/{runs} passed, {fails} failed, {fnf} with FileNotFoundError; "
    f"{par} at once, {burners} burners, mean {mean:.1f} s per run, {time.time() - start:.0f} s wall"
)
