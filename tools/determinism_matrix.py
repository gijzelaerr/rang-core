# SPDX-License-Identifier: MIT
"""The thread and process determinism matrix of every stage on A1 small
(issue #390, research/determinism-matrix.md).

    python tools/determinism_matrix.py generate OUT [--workers 1,2,4,16]
    python tools/determinism_matrix.py base OUT [--chunk-rows R] [--average]
                                                [--config OVERLAY.yaml]
    python tools/determinism_matrix.py run OUT LABEL [LABEL ...]
    python tools/determinism_matrix.py report OUT

`generate` writes A1 small once per generator worker count into OUT/gen-wN/
and keeps each MS's canonical arrays. `base` runs the output-hash gate's
chain (tools/output_hash_gate.py: flag, calibrate, apply, image, one
selfcal round) at one thread and one process from the MS of `gen-w2` (the
gate's) and keeps a snapshot of the working directory (MS, run directory,
flag versions) before each stage in OUT/snap/<stage>/, and the base's
canonical items in OUT/base/. `--average` (issue #468): the averaged
arm, `calibrate.average_time`, `calibrate.average_freq` and
`selfcal.average_time` on; its labels end in `-avg` and need a run root of
their own (every snapshot after flag differs from the plain base's).
`--config` (issue #434): a YAML overlay merged into the gate's configuration
(mappings merged key by key, anything else replaced), such as the
polarisation chain, two selfcal rounds or Sd, or multiscale with joined
channels (tools/determinism/*.yaml); the base records it and every `run`
of that root applies it, so one root holds one configuration. The chain
ends with `lightcurve` (issue #434; the gate's lightcurve case, run on the
snapshot image left, as the gate does); a root made before it has no
lightcurve column.

`run` runs every stage alone from its snapshot (restored at OUT/work, the
base's own path: a run directory refuses an MS at another path), so that a difference in one
stage does not hide the next: LABEL `tN-pM[-cR][-mG][-avg][-rK]` sets N
threads (RAYON_NUM_THREADS, `data.threads`, `image.threads`), M processes
(`data.processes`), R rows per chunk (`data.chunk_rows`, so that a small
MS has chunks for the processes to share), G GiB of `data.memory_limit_gb`
(with `-avg`: a limit low enough to cut an averaged solve's read block,
`cal_chunks.plan`), the averaged arm (`-avg`, against a base made with
`--average`) and a repeat number K. Each
stage's canonical items go to OUT/LABEL/items.npz and items.json, with the
stage times; a stage that exits non-zero is recorded as refused. Run the
labels of one thread count under one heavy-lock hold with honest slots.

`report` compares every run with the base item by item: identical bytes,
or the number of differing elements, the largest absolute difference and
the largest relative difference (|a - b| / |b| over the elements where b
is not zero), and writes OUT/matrix.json and OUT/matrix.md.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import output_hash_gate as gate

LABEL = re.compile(
    r"^t(\d+)-p(\d+)(?:-c(\d+))?(?:-m(\d+(?:\.\d+)?))?(-avg)?(?:-r\d+)?$"
)
GATE_MS = f"gen-w{gate.GENERATE_WORKERS}"
CHAIN = (*gate.STAGES[1:], gate.LC_CASE)
# The stages before issue #434 (a run root's base without "stages").
OLD_CHAIN = gate.STAGES[1:]
# The snapshot a stage starts from where it is not its own: the light curves
# are of image's outputs (the gate's lightcurve case), i.e. selfcal's input.
START = {gate.LC_CASE: "selfcal"}
# One working path for the base and every run: a run directory records the
# path of its MS and refuses another one.
WORK = "work"


def merge(base: dict, overlay: dict) -> dict:
    """`overlay` over `base`: mappings merged key by key, anything else
    (lists included) replaced."""
    out = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = value
    return out


def write_config(
    work: Path,
    threads,
    processes,
    chunk_rows,
    *,
    average=False,
    memory_gb=None,
    overlay=None,
):
    """The gate's configuration (`output_hash_gate.write_config`), with the
    averaged arm's keys (`average`, issue #468), `data.memory_limit_gb`
    (`memory_gb`) when given, and `overlay` (issue #434, `merge`) last."""
    import yaml

    path = gate.write_config(work, threads, processes, chunk_rows)
    if not average and memory_gb is None and not overlay:
        return path
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if average:
        config["calibrate"]["average_time"] = True
        config["calibrate"]["average_freq"] = True
        config["selfcal"]["average_time"] = True
    if memory_gb is not None:
        config["data"]["memory_limit_gb"] = memory_gb
    if overlay:
        config = merge(config, overlay)
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def run_one(stage: str, config: Path, ms: Path, threads: int) -> None:
    """One stage of the chain (`lightcurve`: the gate's lightcurve case)."""
    if stage == gate.LC_CASE:
        out = ms.with_name(gate.LC_CASE)
        if out.exists():
            shutil.rmtree(out)
        gate.run_lightcurve(ms, threads, log=ms.parent / f"{stage}.log")
    else:
        gate.run_stage(stage, config, ms, threads)


def read_overlay(path) -> dict:
    import yaml

    if path is None:
        return {}
    overlay = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(overlay, dict):
        raise SystemExit(f"--config {path}: want a mapping")
    return overlay


def save(out: Path, records: list, extra: dict) -> None:
    arrays, meta = {}, []
    for i, (stage, name, value) in enumerate(records):
        if isinstance(value, str):
            meta.append({"stage": stage, "name": name, "text": value})
        else:
            arrays[f"a{i}"] = np.asarray(value)
            meta.append({"stage": stage, "name": name, "key": f"a{i}"})
    out.mkdir(parents=True, exist_ok=True)
    np.savez(out / "items.npz", **arrays)
    (out / "items.json").write_text(
        json.dumps({"items": meta, **extra}, indent=1), encoding="utf-8"
    )


def load(out: Path):
    """{(stage, name): array-or-text}, the rest of items.json."""
    meta = json.loads((out / "items.json").read_text(encoding="utf-8"))
    with np.load(out / "items.npz", allow_pickle=True) as z:
        items = {
            (m["stage"], m["name"]): (m["text"] if "text" in m else z[m["key"]])
            for m in meta.pop("items")
        }
    return items, meta


def _collect(stage, ms, run_dir):
    return [
        (stage, n, v if isinstance(v, str) else np.array(v))
        for n, v in gate.stage_items(stage, ms, run_dir)
    ]


def cmd_generate(out: Path, workers: list[int]) -> None:
    for w in workers:
        work = out / f"gen-w{w}"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir(parents=True)
        started = time.perf_counter()
        ms = gate.generate(work, w)
        seconds = round(time.perf_counter() - started, 2)
        records = _collect("generate", ms, None)
        save(work, records, {"seconds": {"generate": seconds}})
        print(f"gen-w{w}: {seconds} s", flush=True)


def _copy_work(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def cmd_base(out: Path, chunk_rows, average=False, overlay=None, until=None) -> None:
    """The chain at t1-p1 with a snapshot before each stage (`average`:
    the averaged arm's configuration; `overlay`: `--config`; `until`: the
    last stage of the chain, issue #162, for a root that checks one stage)."""
    chain = CHAIN if until is None else CHAIN[: CHAIN.index(until) + 1]
    work = out / WORK
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    shutil.copytree(out / GATE_MS / gate.MS_NAME, work / gate.MS_NAME)
    ms = work / gate.MS_NAME
    run_dir = ms.with_name(ms.name + ".snel-run")
    records = _collect("generate", ms, run_dir)
    config = write_config(work, 1, 1, chunk_rows, average=average, overlay=overlay)
    seconds = {}
    for stage in chain:
        if stage in START:
            _copy_work(out / "snap" / START[stage], work)
        else:
            _copy_work(work, out / "snap" / stage)
        started = time.perf_counter()
        run_one(stage, config, ms, 1)
        seconds[stage] = round(time.perf_counter() - started, 2)
        records += _collect(stage, ms, run_dir)
        print(f"base {stage}: {seconds[stage]} s", flush=True)
    save(
        out / "base",
        records,
        {
            "seconds": seconds,
            "chunk_rows": chunk_rows,
            "average": average,
            "overlay": overlay or {},
            "stages": list(chain),
        },
    )
    shutil.rmtree(work)


def chain_of(meta: dict) -> tuple:
    """The stages of a run root, from its base's record."""
    return tuple(meta.get("stages", OLD_CHAIN))


def cmd_run(out: Path, label: str, only=None) -> None:
    m = LABEL.match(label)
    if not m:
        raise SystemExit(f"label {label!r}: want tN-pM[-cR][-mG][-avg][-rK]")
    threads, processes = int(m.group(1)), int(m.group(2))
    chunk_rows = int(m.group(3)) if m.group(3) else None
    memory_gb = float(m.group(4)) if m.group(4) else None
    average = bool(m.group(5))
    _, base_meta = load(out / "base")
    if average != bool(base_meta.get("average")):
        raise SystemExit(
            f"label {label!r}: the base of {out} was made "
            + ("with" if base_meta.get("average") else "without")
            + " --average"
        )
    overlay = base_meta.get("overlay") or {}
    records, seconds, refused = [], {}, {}
    if (out / label).exists():
        shutil.rmtree(out / label)
    (out / label).mkdir(parents=True)
    chain = chain_of(base_meta)
    if only is not None and not set(only) <= set(chain):
        raise SystemExit(f"--stages {','.join(only)}: not all in {', '.join(chain)}")
    ran = [s for s in chain if only is None or s in only]
    for stage in ran:
        work = out / WORK
        _copy_work(out / "snap" / START.get(stage, stage), work)
        ms = work / gate.MS_NAME
        config = write_config(
            work, threads, processes, chunk_rows, average=average,
            memory_gb=memory_gb, overlay=overlay,
        )  # fmt: skip
        started = time.perf_counter()
        try:
            run_one(stage, config, ms, threads)
        except RuntimeError as exc:
            refused[stage] = str(exc)[-1500:]
            print(f"{label} {stage}: refused", flush=True)
            continue
        finally:
            seconds[stage] = round(time.perf_counter() - started, 2)
            log = work / f"{stage}.log"
            if log.exists():
                shutil.copy(log, out / label / f"{stage}.log")
        run_dir = ms.with_name(ms.name + ".snel-run")
        records += _collect(stage, ms, run_dir)
        # The stage's report says how it chunked and where its tasks ran.
        if (run_dir / stage / "summary.json").exists():
            shutil.copy(
                run_dir / stage / "summary.json", out / label / f"{stage}-summary.json"
            )
        print(f"{label} {stage}: {seconds[stage]} s", flush=True)
    shutil.rmtree(out / WORK)
    save(
        out / label,
        records,
        {
            "seconds": seconds,
            "refused": refused,
            "stages": ran,
            "threads": threads,
            "processes": processes,
            "chunk_rows": chunk_rows,
            "memory_limit_gb": memory_gb,
            "average": average,
            "overlay": overlay,
        },
    )


def difference(a, b) -> dict:
    """Identical bytes, or the size of the difference."""
    if isinstance(a, str) or isinstance(b, str):
        return {"identical": a == b}
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape or a.dtype != b.dtype:
        return {"identical": False, "shape": [list(a.shape), list(b.shape)]}
    if gate.array_digest(a) == gate.array_digest(b):
        return {"identical": True}
    if a.dtype == object or a.dtype.kind in "USb":
        n = int(np.count_nonzero(a != b))
        return {"identical": False, "elements": n, "of": int(a.size)}
    av = a.astype(np.complex128 if a.dtype.kind == "c" else np.float64)
    bv = b.astype(av.dtype)
    d = np.abs(av - bv)
    d[np.isnan(av) & np.isnan(bv)] = 0.0
    d[np.isnan(d)] = np.inf  # NaN on one side only
    n = int(np.count_nonzero(d))
    scale = np.abs(bv)
    nz = scale > 0
    rel = float(np.max(d[nz] / scale[nz])) if np.any(nz) else float("nan")
    return {
        "identical": False,
        "elements": n,
        "of": int(a.size),
        "max_abs": float(np.max(d)),
        "max_rel": rel,
        "peak": float(np.nanmax(scale)),
    }


def compare(items: dict, base: dict, stage: str) -> dict:
    keys = sorted(
        {k for k in base if k[0] == stage} | {k for k in items if k[0] == stage}
    )
    per = {}
    for k in keys:
        if k not in items or k not in base:
            per[k[1]] = {
                "identical": False,
                "missing_in": "run" if k not in items else "base",
            }
        else:
            per[k[1]] = difference(items[k], base[k])
    return per


def cmd_report(out: Path) -> None:
    report = {"generate": {}, "runs": {}}
    gens = sorted(p for p in out.glob("gen-w*") if (p / "items.json").exists())
    if gens:
        g0, _ = load(out / GATE_MS)
        for g in gens:
            items, meta = load(g)
            report["generate"][g.name] = {
                "seconds": meta["seconds"]["generate"],
                "items": compare(items, g0, "generate"),
            }
    base, base_meta = load(out / "base")
    chain = chain_of(base_meta)
    report["stages"] = list(chain)
    report["overlay"] = base_meta.get("overlay") or {}
    runs = sorted(
        (
            p
            for p in out.iterdir()
            if LABEL.match(p.name) and (p / "items.json").exists()
        ),
        key=lambda p: [
            int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.name)
        ],
    )
    for r in runs:
        items, meta = load(r)
        stages = {}
        for stage in chain:
            if stage not in meta.get("stages", chain):
                stages[stage] = {"skipped": True}
                continue
            if stage in meta["refused"]:
                stages[stage] = {"refused": meta["refused"][stage]}
                continue
            per = compare(items, base, stage)
            stages[stage] = {
                "identical": all(v["identical"] for v in per.values()),
                "seconds": meta["seconds"].get(stage),
                "items": per,
            }
        report["runs"][r.name] = stages
    (out / "matrix.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    text = markdown(report)
    (out / "matrix.md").write_text(text, encoding="utf-8")
    print(text)


def _worst(items: dict) -> str:
    bad = {k: v for k, v in items.items() if not v["identical"]}
    if not bad:
        return "identical"
    name, v = max(bad.items(), key=lambda kv: kv[1].get("max_abs", 0.0))
    if "max_abs" in v:
        return (
            f"{len(bad)} differ; worst {name}: {v['elements']}/{v['of']}, "
            f"abs {v['max_abs']:.2g}, rel {v['max_rel']:.2g}"
        )
    return f"{len(bad)} differ; {name}: {v}"


def markdown(report: dict) -> str:
    lines = []
    if report["generate"]:
        lines += [f"| Generator | Seconds | Against {GATE_MS} |", "| --- | --- | --- |"]
        for name, g in report["generate"].items():
            lines.append(f"| {name} | {g['seconds']} | {_worst(g['items'])} |")
        lines.append("")
    chain = report.get("stages", OLD_CHAIN)
    lines.append("| Run | " + " | ".join(chain) + " |")
    lines.append("| --- |" + " --- |" * len(chain))
    for name, run in report["runs"].items():
        cells = []
        for s in chain:
            st = run[s]
            if "refused" in st:
                cells.append("refused")
            elif st.get("skipped"):
                cells.append("-")
            else:
                cells.append(_worst(st["items"]))
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    g = sub.add_parser("generate")
    g.add_argument("out")
    g.add_argument("--workers", default="1,2,4,16")
    b = sub.add_parser("base")
    b.add_argument("out")
    b.add_argument("--chunk-rows", type=int, default=None)
    b.add_argument(
        "--average",
        action="store_true",
        help="the averaged arm (issue #468): calibrate.average_time, "
        "calibrate.average_freq and selfcal.average_time on",
    )
    b.add_argument(
        "--config",
        default=None,
        help="a YAML overlay merged into the gate's configuration (issue #434); "
        "every run of this root applies it",
    )
    b.add_argument(
        "--until",
        choices=CHAIN,
        default=None,
        help="stop the chain after this stage (issue #162): snapshots and "
        "runs end there",
    )
    r = sub.add_parser("run")
    r.add_argument("out")
    r.add_argument("labels", nargs="+")
    r.add_argument(
        "--stages",
        default=None,
        help="comma-separated stages of the base's chain to run (default: all)",
    )
    rep = sub.add_parser("report")
    rep.add_argument("out")
    a = p.parse_args(argv)
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if a.command == "generate":
        cmd_generate(out, [int(w) for w in a.workers.split(",")])
    elif a.command == "base":
        cmd_base(out, a.chunk_rows, a.average, read_overlay(a.config), a.until)
    elif a.command == "run":
        only = a.stages.split(",") if a.stages else None
        for label in a.labels:
            cmd_run(out, label, only)
    else:
        cmd_report(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
