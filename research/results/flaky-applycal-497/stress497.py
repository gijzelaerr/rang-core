"""Issue #497 stress: the [2-False-True] case of
tests/test_applycal_groups.py in a loop, the fixture built once. Every arm is
compared with the first iteration's arms, so a varying arm is named.
usage: stress497.py <worktree> <workdir> <iterations> [processes] [existing] [parang]"""

import json
import shutil
import sys
import time
from pathlib import Path


def main():
    wt, work, n = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    processes = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    existing = (sys.argv[5] == "1") if len(sys.argv) > 5 else False
    parang = (sys.argv[6] == "1") if len(sys.argv) > 6 else True
    sys.path[:0] = [str(wt / "python"), str(wt / "tests")]

    import numpy as np  # noqa: E402
    import test_applycal_groups as T  # noqa: E402
    from rang import applycal, cal_delay, cal_gain  # noqa: E402
    from test_c2e_calibrate import calibrator_ms  # noqa: E402
    from test_c6w_polwire import _with_feed  # noqa: E402
    from test_w3b_chainchunks import unit  # noqa: E402

    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    root = work / "fixture"
    root.mkdir()
    ms0 = _with_feed(calibrator_ms(root / "x.ms"))
    k = cal_delay.gaincal(ms0, field_id=0, refant=0, model=unit(ms0, 0), weight_column="WEIGHT")[0]
    g = cal_gain.gaincal(ms0, field_id=0, refant=0, solint="int", gaintable=[k],
                         minblperant=3, model=unit(ms0, 0), weight_column="WEIGHT")[0]
    paths = {}
    for name, t in (("K", k), ("G", g)):
        applycal.caltable.write(t, root / name)
        paths[name] = str(root / name)

    kw = {"parang": True} if parang else {}
    ref = {}
    fails = []
    errors = []
    t0 = time.time()
    for it in range(n):
        arms = {}
        for one_pass in (False, True):
            d = work / f"it{it}" / f"{one_pass}"
            ms = Path(shutil.copytree(ms0, d / "x.ms"))
            try:
                out, cols, tasks = T._run(ms, paths, one_pass, processes, existing, **kw)
            except Exception as e:  # counted, not fatal: the run goes on
                errors.append((it, one_pass, f"{type(e).__name__}: {e}"))
                print(f"iteration {it} arm {one_pass}: ERROR {type(e).__name__}: {e}", flush=True)
                break
            for s in out:
                s.pop("ms")
            arms[one_pass] = (out, cols, tasks)
        if len(arms) < 2:
            shutil.rmtree(work / f"it{it}", ignore_errors=True)
            continue
        bad = []
        for one_pass, (out, cols, tasks) in arms.items():
            if one_pass not in ref:
                ref[one_pass] = (out, cols)
                continue
            if out != ref[one_pass][0]:
                bad.append(f"{one_pass}: summary differs")
            for c in cols:
                if cols[c] != ref[one_pass][1].get(c):
                    a = np.frombuffer(cols[c], np.uint8)
                    b = np.frombuffer(ref[one_pass][1][c], np.uint8)
                    idx = np.flatnonzero(a != b) if a.size == b.size else []
                    bad.append(f"{one_pass}: {c} differs at {len(idx)} bytes, first {list(idx[:5])}")
        if arms[False][0] != arms[True][0]:
            bad.append("one != seq summaries")
        if arms[False][1] != arms[True][1]:
            bad.append("one != seq columns: " + ",".join(c for c in arms[True][1] if arms[True][1][c] != arms[False][1].get(c)))
        if processes > 1:
            o, s = arms[True][2]["apply-casa"], arms[False][2]["apply-casa"]
            if not (0 < o == s // 2):
                bad.append(f"task counts {o} vs {s}")
        if bad:
            fails.append((it, bad))
            print(f"iteration {it}: FAIL {bad}", flush=True)
        else:
            shutil.rmtree(work / f"it{it}")
        if it % 10 == 0:
            print(f"iteration {it} done, {time.time() - t0:.0f} s, fails {len(fails)}, errors {len(errors)}", flush=True)
    print(json.dumps({"iterations": n, "fails": len(fails), "errors": len(errors), "seconds": round(time.time() - t0)}))


if __name__ == "__main__":
    main()
