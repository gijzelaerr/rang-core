# SPDX-License-Identifier: MIT
"""L0 snelkat side and comparison (research/lofar-l0.md sections 4-6).

    python run_snel.py <work dir with hba.MS, lba.MS> <oracle out dir> <results dir> [arms...]

For each arm and mode: solve with `snel.lofar.solve`, write
`rang-<set>-<arm>-<mode>.h5`, compare with DDECal's
`solve-<set>-<arm>-<mode>.h5` (`compare.py`), and write one JSON per arm
and mode plus `summary.json` with wall times.
"""

import json
import sys
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare
from snel import lofar

TIGHT = {"max_iterations": 2000, "stop_criterion": 1e-9, "stop_fraction": 1.0}
DEFAULT = {"max_iterations": 50, "stop_criterion": 1e-7, "stop_fraction": 0.99}
# arm -> (set, solint, nchan, snelkat settings, gates)
ARMS = {
    "A": ("hba", 1, 16, TIGHT, True),
    "B": ("hba", 12, 16, TIGHT, True),
    "L": ("lba", 1, 8, TIGHT, True),
    "D": ("hba", 1, 16, DEFAULT, False),
    "C": ("hba", 1, 1, DEFAULT, False),
}
MODES = ("diagonal", "diagonalphase", "scalarphase")


def main():
    work, oracle, out = (Path(p) for p in sys.argv[1:4])
    arms = sys.argv[4:] or list(ARMS)
    out.mkdir(parents=True, exist_ok=True)
    cache, summary = {}, []
    for arm in arms:
        set_, solint, nchan, opts, gates = ARMS[arm]
        ms = work / f"{set_}.MS"
        if set_ not in cache:
            t0 = time.perf_counter()
            cache[set_] = lofar.read(ms)
            summary.append({"read": set_, "wall_s": time.perf_counter() - t0})
        cols = cache[set_]
        for mode in MODES:
            dd = oracle / f"solve-{set_}-{arm}-{mode}.h5"
            if not dd.exists():
                summary.append({"arm": arm, "mode": mode, "skipped": f"no {dd.name}"})
                continue
            tracemalloc.start()
            t0 = time.perf_counter()
            sol = lofar.solve(cols, mode, solint=solint, nchan=nchan, **opts)
            wall = time.perf_counter() - t0
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            h5 = out / f"rang-{set_}-{arm}-{mode}.h5"
            lofar.write_h5parm(h5, sol, positions=cols["positions"])
            r = compare.compare(ms, h5, dd, solint, nchan, cols=cols)
            r["verdict"] = compare.verdict(r, amplitude=mode == "diagonal")
            r["rang"] = {
                "h5": h5.name,
                "wall_s": wall,
                "python_peak_mb": peak / 2**20,
                "iterations": sol.iterations,
                "converged_fraction": sol.converged_fraction,
                "settings": sol.settings,
            }
            r["arm"], r["mode"], r["gates"] = arm, mode, gates
            (out / f"cmp-{set_}-{arm}-{mode}.json").write_text(json.dumps(r, indent=1))
            line = {
                "arm": arm,
                "mode": mode,
                "gates": gates,
                "pass": all(r["verdict"].values()),
                "verdict": r["verdict"],
                "cost_rel_max": r["cost_rel_max"],
                "cost_rel_min": r["cost_rel_min"],
                "phase_med": r["phase_err_deg"]["median"],
                "phase_p95": r["phase_err_deg"]["p95"],
                "amp_med": r["amp_err"]["median"],
                "flagged": r["solutions_flagged"],
                "excluded": r["cells_excluded"],
                "rang_wall_s": wall,
                "rang_iter": sol.iterations,
                "rang_conv": sol.converged_fraction,
            }
            summary.append(line)
            print(json.dumps(line))
    (out / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
