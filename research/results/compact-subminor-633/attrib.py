# SPDX-License-Identifier: MIT
"""cpu-430 attribution (research/cpu-attribution-430.md section 6): CPU and wall by component.

    python3 attrib.py RUNDIR [RUNDIR...]       # writes RUNDIR/attrib.json, prints a table

Reads sampler.py's samples and stamped lines and the run's own reports. Every sample
interval's CPU delta of every process is given to the component active in that process
at the interval's midpoint:

- R, gemclean children (one per image): gridder windows from SNEL_GEMCLEAN_TRACE's
  `wgridder layout` mark and SNEL_WGRIDDER_TIMING's `total` (vis2dirty: grid+FFT,
  dirty2vis: degrid); `cycle k: minor` to the next gridder window: deconvolution;
  before the first gridder window: read+weights; between the PSF grids and the first
  minor cycle: psf+beams (other imaging); after the last gridder window: restore+write.
- R, selfcal parent: gridder windows (the solve's model prediction): predict; the rest
  of each calibration window split in order by selfcal's step walls (model, solve, apply);
  before the first and after the last image: setup / finish.
- Q: WSClean's stamped section lines (Reordering, Constructing PSF/image, Deconvolving,
  Converting model image to visibilities, Writing changed model back); QuartiCal's
  `taken to build graph` / `taken to execute graph`.

Without the trace (timed runs) R's gemclean time is one component, `image (unsplit)`.
"""

import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

TICK = 100


def load(d):
    d = Path(d)
    m = json.loads((d / "sample/measure.json").read_text())
    with gzip.open(d / "sample/samples.jsonl.gz", "rt") as f:
        samples = [json.loads(x) for x in f]
    lines = []
    if (d / "sample/lines.jsonl.gz").exists():
        with gzip.open(d / "sample/lines.jsonl.gz", "rt") as f:
            lines = [json.loads(x) for x in f]
    res = (
        json.loads((d / "result.json").read_text())
        if (d / "result.json").exists()
        else {}
    )
    return m, samples, lines, res


def kind(cmd):
    s = " ".join(cmd)
    if "snel.gemclean" in s:
        return "gemclean"
    if "py-spy" in s:
        return "py-spy"
    if "bin/snel" in s:
        return "selfcal"
    if cmd and cmd[0].endswith("wsclean"):
        return "wsclean"
    if "goquartical" in s:
        return "quartical"
    return "other"


class Windows:
    """Sorted, possibly nested labelled windows; the innermost one wins."""

    def __init__(self, default):
        self.w, self.default = [], default

    def add(self, a, b, label):
        if b > a:
            self.w.append((a, b, label))

    def at(self, t):
        best = None
        for a, b, lab in self.w:
            if a <= t < b and (best is None or b - a < best[1] - best[0]):
                best = (a, b, lab)
        return best[2] if best else self.default


TRACE = re.compile(r"gemclean trace ([0-9.]+) s: (.*?) \(")
TOTAL = re.compile(r"wgridder (vis2dirty|dirty2vis): total ([0-9.]+) s: ")


def trace_windows(lines, default, t_lo, t_hi, label_grid, label_degrid, minor=True):
    """Gridder, deconvolution and set-up windows of one process from its stamped trace
    lines. A gridder call starts at its first `wgridder` trace (less the scan and layout
    parts, which come before it) and lasts its reported total. `cycle k: minor` marks the
    end of cycle k's minor loop and resyncs (joined.rs), which start at the end of the
    last gridder call before it."""
    w = Windows(default)
    tr = [(x["t"], x["line"]) for x in lines]
    offs = [t - float(m.group(1)) for t, ln in tr if (m := TRACE.search(ln))]
    if not offs:
        return w, {}
    off = min(offs)  # the line seen soonest after it was written
    start, calls, parts, marks = None, [], defaultdict(float), []
    for t, ln in tr:
        m = TRACE.search(ln)
        if m:
            s, what = float(m.group(1)) + off, m.group(2)
            if what.startswith("wgridder") and start is None:
                start = (s, what.startswith("wgridder layout"))
            marks.append((s, what))
            continue
        m = TOTAL.search(ln)
        if m and start is not None:
            kind_, total = m.group(1), float(m.group(2))
            pr = {
                q.rsplit(" ", 1)[0]: float(q.rsplit(" ", 1)[1])
                for q in ln.split(": ", 2)[2].split(", ")
            }
            before = pr.get("scan", 0.0) + (0.0 if start[1] else pr.get("layout", 0.0))
            a = start[0] - before
            calls.append((a, a + total, kind_))
            for k, v in pr.items():
                parts[f"{kind_}.{k}"] += v
            start = None
    for a, b, what in calls:
        w.add(a, b, label_grid if what == "vis2dirty" else label_degrid)
    info = {
        "calls": len(calls),
        "calls_by_kind": {
            k: sum(1 for c in calls if c[2] == k) for k in ("vis2dirty", "dirty2vis")
        },
        "gridder_wall_s": round(sum(b - a for a, b, _ in calls), 1),
        "parts_wall_s": {k: round(v, 2) for k, v in parts.items()},
    }
    if minor and calls:
        mins = [s for s, what in marks if re.match(r"cycle \d+: minor", what)]
        psf = [s for s, what in marks if what.endswith("psf and beam")]
        psf_end = max(psf) if psf else calls[0][0]
        w.add(t_lo, calls[0][0], "read+weights")
        w.add(calls[0][0], psf_end, "psf+beams (non-gridder)")
        for s in mins:
            prev = max([b for _, b, _ in calls if b <= s] or [psf_end])
            w.add(prev, s, "deconvolution (minor+resync)")
        w.add(calls[-1][1], t_hi, "restore+write")
        info["minor_cycles"] = len(mins)
    return w, info


QMARK = [
    ("Reordering", "reorder (I/O)"),
    ("Initializing model visibilities", "reorder (I/O)"),
    ("== Constructing PSF ==", "grid+FFT"),
    ("== Constructing image ==", "grid+FFT"),
    ("== Deconvolving", "deconvolution"),
    ("== Converting model image to visibilities ==", "degrid/predict"),
    ("Inversion: ", "restore+write"),
    ("Adding model data column", "MODEL_DATA write"),
    ("Writing changed model back", "MODEL_DATA write"),
    ("Cleaning up temporary files", "restore+write"),
]


def q_windows(lines, procs):
    """Per-process windows for Q's WSClean and QuartiCal steps from stamped lines."""
    by_file = defaultdict(list)
    for x in lines:
        by_file[Path(x["file"]).name].append((x["t"], x["line"]))
    wins = []
    for name, tl in by_file.items():
        if name.startswith("image-"):
            cur, t0 = None, None
            for t, ln in tl:
                for key, lab in QMARK:
                    if key in ln and lab != cur:
                        if cur is not None:
                            wins.append((t0, t, f"wsclean {lab_of(cur)}"))
                        cur, t0 = lab, t
                        break
            if cur is not None:
                wins.append((t0, tl[-1][0] + 1, f"wsclean {lab_of(cur)}"))
        elif name.startswith("solve-"):
            ts = [t for t, _ in tl]
            built = [t for t, ln in tl if "taken to build graph" in ln]
            ran = [t for t, ln in tl if "taken to execute graph" in ln]
            if ts and built and ran:
                wins.append(
                    (ts[0] - 25, built[0], "quartical graph build")
                )  # before its first line
                wins.append((built[0], ran[0], "quartical execute"))
                wins.append((ran[0], ts[-1] + 5, "quartical finish"))
    return wins


def lab_of(x):
    return x


def attribute(d):
    m, samples, lines, res = load(d)
    procs = {int(k): v for k, v in m["processes"].items()}
    kinds = {p: kind(v["cmd"]) for p, v in procs.items()}
    # Process lifetimes from the samples.
    life = defaultdict(lambda: [1e18, -1e18])
    for s in samples:
        for p in s["p"]:
            p = int(p)
            life[p][0] = min(life[p][0], s["t"])
            life[p][1] = max(life[p][1], s["t"])
    for p, v in procs.items():  # a better start, from /proc
        life[p][0] = min(life[p][0], v["start_s"])
    gem = sorted(
        [p for p, k in kinds.items() if k == "gemclean"], key=lambda p: life[p][0]
    )
    # Python wrapper and the Rust process: one python -m snel.gemclean process each.
    by_file = defaultdict(list)
    for x in lines:
        by_file[x["file"]].append(x)
    windows = {}
    info = {}
    images = sorted(
        [f for f in by_file if f.endswith("gemclean.log")],
        key=lambda f: by_file[f][0]["t"],
    )
    for p, f in zip(gem, images):
        traced = any(TRACE.search(x["line"]) for x in by_file[f])
        if traced:
            w, inf = trace_windows(by_file[f], "image (other)", life[p][0], life[p][1] + 0.5,
                                   "grid+FFT", "degrid/predict")  # fmt: skip
        else:
            w, inf = Windows("image (unsplit)"), {}
        windows[p] = w
        rep = Path(f).parent / "image-report.json"
        if rep.exists():
            rj = json.loads(rep.read_text())
            inf["report_seconds"] = rj.get("seconds")
            inf["run_seconds"] = (rj.get("run") or {}).get("seconds")
            inf["resyncs"] = (rj.get("run") or {}).get("resyncs")
            inf["major_cycles"] = (rj.get("run") or {}).get("major_cycles")
        info[f"gemclean {Path(f).parent.name}"] = inf
    # The selfcal parent.
    par = [p for p, k in kinds.items() if k == "selfcal"]
    rounds = res.get("rounds") or []
    for p in par:
        sl = [x for f, xs in by_file.items() if f.endswith("selfcal.log") for x in xs]
        w, inf = trace_windows(sl, "calibration (other)", 0, 1e9, "grid (parent)",
                               "predict (solve model)", minor=False)  # fmt: skip
        gl = [(life[g][0], life[g][1]) for g in gem]
        if gl:
            w.add(0, gl[0][0], "setup")
            w.add(gl[-1][1], 1e9, "finish")
            for k, rd in enumerate(rounds):
                if k + 1 >= len(gl):
                    break
                a = gl[k][1]
                b = a + (rd.get("model") or 0)
                c = b + (rd.get("solve") or 0)
                e = c + (rd.get("apply") or 0)
                w.add(a, b, "model")
                w.add(b, c, "solve (excl. predict)")
                w.add(c, max(e, c), "apply")
                w.add(max(e, c), gl[k + 1][0], "calibration (other)")
            for a, b in gl:
                w.add(a, b, "waits for gemclean")
        windows[p] = w
        info["selfcal parent"] = inf
    qw = q_windows(lines, procs)
    for p, k in kinds.items():
        if k in ("wsclean", "quartical"):
            w = Windows(f"{k} (other)")
            for a, b, lab in qw:
                if lab.startswith(k):
                    w.add(a, b, lab)
            windows[p] = w
    # Integrate.
    cpu = defaultdict(float)
    wall = defaultdict(
        float
    )  # wall of the component in its process (sum over processes)
    busy_hist = defaultdict(lambda: defaultdict(int))
    thr_sys = defaultdict(float)
    prev_p, prev_th, prev_t = {}, {}, 0.0
    for s in samples:
        t, dt = s["t"], s["t"] - prev_t
        mid = prev_t + dt / 2
        labels = {}
        for p, (ut, st, _) in s["p"].items():
            p = int(p)
            a = prev_p.get(p, (0, 0))
            dcpu = (ut + st - a[0] - a[1]) / TICK
            lab = windows[p].at(mid) if p in windows else kinds.get(p, "other")
            if p in windows:
                lab = f"{kinds[p]}: {lab}"
            labels[p] = lab
            cpu[lab] += dcpu
            wall[lab] += dt
            thr_sys[lab] += (st - a[1]) / TICK
            prev_p[p] = (ut, st)
        nbusy = defaultdict(int)
        for tid, (pid, ut, st, _, _) in s["th"].items():
            a = prev_th.get(tid, (ut, st))
            if (ut + st - a[0] - a[1]) / TICK >= 0.5 * dt:
                nbusy[pid] += 1
            prev_th[tid] = (ut, st)
        for p, lab in labels.items():
            busy_hist[lab][nbusy.get(p, 0)] += 1
        prev_t = t
    rows = []
    for lab in sorted(cpu, key=lambda k: -cpu[k]):
        h = busy_hist[lab]
        n = sum(h.values())
        mean_busy = sum(k * v for k, v in h.items()) / n if n else 0
        rows.append({"component": lab, "cpu_s": round(cpu[lab], 1), "wall_s": round(wall[lab], 1),
                     "cores": round(cpu[lab] / wall[lab], 2) if wall[lab] else None,
                     "sys_s": round(thr_sys[lab], 1), "mean_busy_threads": round(mean_busy, 2),
                     "busy_hist": dict(sorted(h.items()))})  # fmt: skip
    out = {"run": str(d), "wall_s": m["wall_s"], "cpu_s": m["cpu_s"], "cpu_user_s": m.get("cpu_user_s"),
           "cpu_sys_s": m.get("cpu_sys_s"), "rows": rows, "info": info,
           "kinds": {str(p): k for p, k in kinds.items()}}  # fmt: skip
    (Path(d) / "attrib.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


def show(o):
    print(
        f"{o['run']}: wall {o['wall_s']} s, CPU {o['cpu_s']} s (sys {o['cpu_sys_s']})"
    )
    print(
        f"{'component':48s} {'CPU s':>9s} {'wall s':>8s} {'cores':>6s} {'sys s':>7s} {'busy':>5s}"
    )
    for r in o["rows"]:
        if r["cpu_s"] < 1 and r["wall_s"] < 5:
            continue
        print(f"{r['component'][:48]:48s} {r['cpu_s']:9.1f} {r['wall_s']:8.1f} {r['cores'] or 0:6.2f} "
              f"{r['sys_s']:7.1f} {r['mean_busy_threads']:5.1f}")  # fmt: skip
    print(json.dumps(o["info"], indent=None)[:3000])


if __name__ == "__main__":
    for d in sys.argv[1:]:
        show(attribute(d))
