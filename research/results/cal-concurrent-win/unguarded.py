# An unguarded script calling cal_chain.run: no `if __name__ == "__main__"`.
import os
import pathlib
import shutil
import sys
import time

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/cal-concurrent-win/tests")
print("MODULE BODY RUNS in pid", os.getpid(), "__name__", __name__, flush=True)
from rang import cal_chain
from test_c2e_calibrate import calibrator_ms
from test_c6w_polwire import _with_feed
from test_cal_concurrent import _terms

root = pathlib.Path(
    sys.argv[1]
    if len(sys.argv) > 1
    else "C:/Users/gijsm/Build/tmp/20261210-cal-concurrent-win/ug"
)
if root.exists():
    shutil.rmtree(root)
ms = _with_feed(calibrator_ms(root / "x.ms", seed=82))
lines = []
t0 = time.time()
out = cal_chain.run(
    ms,
    _terms(),
    out_dir=root / "tables",
    weight_column="WEIGHT",
    log=lambda s: print("LOG", s, flush=True),
)
print("DONE", list(out["tables"]), round(time.time() - t0, 1), flush=True)
