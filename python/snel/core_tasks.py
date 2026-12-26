# SPDX-License-Identifier: MIT
"""Chunk tasks and their executor (multi-node stage 1, research/chunk-task-api.md).

W3's and W3b's chunk loops (research/w3-chunking.md, w3b-chainchunks.md) as
explicit tasks:

- `ChunkSpec`: one task, serialisable (`to_json`, `from_json`): what to read
  and what to compute, never a live object;
- `plan_*`: the specs of one stage step, in the order their partials are
  reduced (`index`);
- `run(spec, source=None)`: reads the cell columns the task needs and runs
  the kernel; it never writes the MS. Without a `source` it opens its own
  reader, as a worker process does;
- the reduce is the caller's: it consumes the partials in plan order and
  writes them through the stage's one `WriteBack` session (the single
  writer), so results do not depend on scheduling;
- `executor(config)`: `data.executor: local` with `data.processes` processes
  (default 1: the tasks run inline, in this process, on the stage's own
  source; above 1, a spawn process pool with `data.threads` rayon threads
  shared out among the workers); `data.executor: spool` with
  `data.spool`, a directory on a shared filesystem served by workers on any
  number of nodes (`core_spool`, research/multinode-executor.md);
  `data.executor: dask`, Dask workers through `distributed` (`core_dask`,
  research/multinode-4.md).

Splitting changes no arithmetic: every stage gives the bit-identical result
at any process count (the gate of research/chunk-task-api.md, section 3).
"""

import base64
import collections
import contextlib
import functools
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

EXECUTORS = ("local", "spool", "dask")


class ExecutorError(ValueError):
    """An executor setting that cannot run."""


# -- the task ----------------------------------------------------------------------


@dataclass
class ChunkSpec:
    """One task of a stage: `kind` names its `run` function, `index` its
    place in the plan (the reduction order), `key` its identity, `params`
    JSON-able settings and `arrays` NumPy inputs (rows, per-row metadata,
    solution slices)."""

    stage: str
    kind: str
    index: int
    ms: str
    key: dict = field(default_factory=dict)
    params: dict = field(default_factory=dict)
    arrays: dict = field(default_factory=dict)

    def to_json(self):
        arrays = {
            name: {
                "dtype": np.asarray(a).dtype.str,
                "shape": list(np.shape(a)),
                "data": base64.b64encode(np.ascontiguousarray(a).tobytes()).decode(
                    "ascii"
                ),
            }
            for name, a in self.arrays.items()
        }
        return json.dumps(
            {
                "stage": self.stage,
                "kind": self.kind,
                "index": self.index,
                "ms": self.ms,
                "key": self.key,
                "params": self.params,
                "arrays": arrays,
            },
            sort_keys=True,
        )

    @classmethod
    def from_json(cls, text):
        raw = json.loads(text)
        arrays = {
            name: np.frombuffer(base64.b64decode(a["data"]), np.dtype(a["dtype"]))
            .reshape(a["shape"])
            .copy()
            for name, a in raw["arrays"].items()
        }
        return cls(
            raw["stage"],
            raw["kind"],
            int(raw["index"]),
            raw["ms"],
            raw["key"],
            raw["params"],
            arrays,
        )


def same_spec(a, b):
    """True when two specs are equal, arrays bit for bit."""
    if (a.stage, a.kind, a.index, a.ms, a.key, a.params) != (
        b.stage,
        b.kind,
        b.index,
        b.ms,
        b.key,
        b.params,
    ):
        return False
    if a.arrays.keys() != b.arrays.keys():
        return False
    return all(
        a.arrays[k].dtype == b.arrays[k].dtype
        and a.arrays[k].shape == b.arrays[k].shape
        and a.arrays[k].tobytes() == b.arrays[k].tobytes()
        for k in a.arrays
    )


# -- run -----------------------------------------------------------------------------


def run(spec, source=None):
    """The partial of `spec`, read from `source` (the stage's reader or
    `WriteBack` session) or, when None, from a reader of `spec.ms` opened
    for this task."""
    fn = RUNNERS[spec.kind]
    if source is not None or spec.kind in SELF_READING:
        return fn(spec, source)
    store = spec.params.get("msv4")
    if store:  # a partition of an MSv4 store (research/msv4-flag-write.md)
        from . import msv4

        return fn(spec, msv4.row_source(spec.ms, **store))
    from . import core_ms

    # An apply reads the old values of the column its caller is writing.
    partial = spec.kind in ("apply-rows", "apply-casa")
    with core_ms.open_table(spec.ms, partial=partial) as reader:
        return fn(spec, reader)


@functools.lru_cache(maxsize=8)
def _strategies(text):
    from . import core_flag

    return core_flag.parse_strategy(text)


def _read_flag(spec, source):
    """The cell columns one flag block reads: [data, flag] of its rows."""
    from . import core_chunks

    block, column = spec.arrays["rows"], spec.params["column"]
    data = core_chunks.read_rows(source, column, block)
    if "subtract" in spec.params:
        # apply.target_flag.subtract_model (issue #184): the residual
        data = data - core_chunks.read_rows(source, spec.params["subtract"], block)
    return [data, core_chunks.read_rows(source, "FLAG", block)]


def _flag_kernel(spec, inputs):
    """The Tricolour port on one flag block's `inputs` (`_read_flag`, a
    list it empties, so the caller's references go with the kernel's). Reads
    no MS, so it may run on another thread than the reader (issue #174)."""
    from . import core_flag

    a, p = spec.arrays, spec.params
    data, flag = inputs
    inputs.clear()
    if "model_mhz" in p:
        # flag.calibrator_model: smooth (research/cal-avg-flag.md); the
        # baselines of a block are whole, so the per-baseline model is the
        # group's.
        data = core_flag.subtract_calibrator_model(
            data,
            flag,
            a["antenna1"],
            a["antenna2"],
            a["chan_width"],
            p["model_mhz"],
        )
    masks = [a[f"mask{i}"] for i in range(int(p["masks"]))]
    result = core_flag.flag_rows(
        data,
        flag,
        a["antenna1"],
        a["antenna2"],
        a["time"],
        a["antenna_position"],
        a["chan_freq"],
        a["chan_width"],
        a["corr_type"],
        _strategies(p["strategy"]),
        masks=masks,
        want_intensity=False,
        want_stages=False,
        time_grid=a["time_grid"],
    )
    del data
    out = result["flags"]
    new = out if p["write"] == "replace" else (flag | out)
    return {
        "rows": a["rows"],
        "flag": new,
        "before": int(flag.sum()),
        "after": int(new.sum()),
        "seconds": result["seconds"],
    }


def _run_flag(spec, source):
    """One flag block: the Tricolour port on its rows, on the group's whole
    time grid (research/w3-chunking.md 1.2)."""
    return _flag_kernel(spec, _read_flag(spec, source))


def _run_solve(spec, source):
    """One `complex` solve on the rows and channels of `spec`: a whole
    partition (`pass` 0), or a chunk of whole solution intervals in pass 1
    (stop test off, trace: returns the per-iteration counts) or pass 2 (to
    the replayed stop; research/w3-chunking.md 1.3)."""
    from . import core_chunks
    from . import core_pipeline as pipe

    a, p = spec.arrays, spec.params
    info = {"cell": tuple(p["cell"]), "weight_spectrum": p["weight_spectrum"]}
    chans = slice(*p["chans"])
    inputs = pipe._solve_inputs(
        source,
        a["rows"],
        chans,
        info,
        p["weights_mode"],
        p["model_source"],
        p["model_column"],
    )
    args = (
        inputs,
        a["antenna1"],
        a["antenna2"],
        int(p["nant"]),
        a["time_bin"],
        a["freq_bin"],
        int(p["ntime"]),
        int(p["nfreq"]),
        p["term"],
    )
    which = int(p["pass"])
    if which == 0:
        return pipe._complex_rows(*args)
    if which == 1:
        with tempfile.TemporaryDirectory(prefix="snel-w3-trace-") as tmp:
            trace = Path(tmp) / "trace.json"
            pipe._complex_rows(*args, stop_fraction=pipe.NO_STOP, trace=str(trace))
            return np.array(core_chunks.trace_counts(trace), np.int64)
    sol = pipe._complex_rows(
        *args,
        stop_fraction=pipe.NO_STOP,
        max_iterations=int(p["max_iterations"]),
        trace="",
    )
    return {"gains": sol.gains, "flags": sol.flags}


def _run_apply(spec, source):
    """One row chunk of `applycal.apply_complex`: the gains of each
    partition its rows belong to, on their own bins (research/c4b-apply-ms.md),
    from the time-bin slices the spec carries."""
    from . import cal_apply
    from .core_chunks import _getter

    a, p = spec.arrays, spec.params
    get = _getter(source)
    start, n = int(p["start"]), int(p["n"])
    part = a["row_part"]
    data = get(p["input_column"], start, n)
    flag = get("FLAG", start, n)
    out = get(p["column"], start, n)
    new_flag = flag.copy()
    a1 = get("ANTENNA1", start, n)
    a2 = get("ANTENNA2", start, n)
    before = after = 0
    for k, lo in zip(p["parts"], p["lo"]):
        idx = np.flatnonzero(part == k)
        got, gflag = cal_apply.apply_jones(
            data[idx],
            flag[idx],
            a1[idx],
            a2[idx],
            a[f"gains{k}"],
            a[f"valid{k}"],
            a["row_bin"][idx] - int(lo),
            a[f"freq_bin{k}"],
            threads=int(p["threads"]),
        )
        out[idx] = got
        new_flag[idx] = gflag
        before += int(flag[idx].sum())
        after += int(gflag.sum())
    return {
        "start": start,
        "out": out,
        "flag": new_flag,
        "before": before,
        "after": after,
    }


def _stamp(path):
    """A cache key of a table on disk: its path and the time and size of its
    `table.dat` (a table written again in the same process is read again)."""
    p = Path(path)
    dat = p / "table.dat"
    st = (dat if dat.exists() else p).stat()
    return str(p), st.st_mtime_ns, st.st_size


@functools.lru_cache(maxsize=32)
def _caltable(stamp):
    from .formats import caltable

    return caltable.read(stamp[0])


@functools.lru_cache(maxsize=4)
def _ms_info(ms):
    from . import applycal

    return applycal.ms_info(Path(ms))


def _apply_casa_context(p, a, info):
    from . import applycal, cal_apply

    return applycal.ApplyContext(
        tables=[_caltable(_stamp(t)) for t in p["tables"]],
        interp=list(p["interp"]),
        maps=[
            # `cal_apply.POOLED` itself: `_correct` tests it by identity.
            {
                int(f): (cal_apply.POOLED if v == cal_apply.POOLED else int(v))
                for f, v in m.items()
            }
            for m in p["maps"]
        ],
        fields=list(p["fields"]),
        scan=p["scan"],
        applymode=p["applymode"],
        column=p["column"],
        weighted=list(p["weighted"]),
        spectrum=bool(p["spectrum"]),
        sigma_spectrum=bool(p["sigma_spectrum"]),
        nchan=int(p["nchan"]),
        info=info,
        threads=int(p["threads"]),
        parang=bool(p["parang"]),
        angle_tables={
            int(f): (a[f"angle_times{f}"], a[f"angle_q{f}"]) for f in p["angle_fields"]
        },
        parang_flags=p["parang_flags"],
        fresh=bool(p.get("fresh", False)),
    )


def _run_apply_casa(spec, source):
    """One row chunk of `applycal.applycal` (research/chunk-task-api-1b.md
    1.1), or of `applycal.applycal_groups` (params `groups`, issue #441):
    the tables read from their paths, P's angle tables from the spec."""
    from . import applycal

    a, p = spec.arrays, spec.params
    info = _ms_info(spec.ms)
    start, n = int(p["start"]), int(p["n"])
    if "groups" in p:
        ctxs = [_apply_casa_context(g, a, info) for g in p["groups"]]
        return applycal._apply_chunk(source, start, n, ctxs)
    return applycal._apply_rows(source, start, n, _apply_casa_context(p, a, info))


def _read_caltable(path):
    return _caltable(_stamp(path))


def _run_chain_chunk(spec, source):
    """One chunk of a replayed chain solve (research/chunk-task-api-1b.md
    1.2): the recipe runs with the parent's code up to its first replayed
    solve, which runs this chunk only (`cal_chunks.Only`). Pass 1 returns
    `(counts, error, gains)`, pass 2 `(result, row positions, row
    weights)`. The source is not used: the solve opens its own readers, as
    in the parent."""
    from . import cal_chain, cal_chunks

    p = spec.params
    fn, ms, term, field_id, tables, common = cal_chain.from_recipe(
        p["recipe"], _read_caltable
    )
    key = hashlib.sha256(json.dumps(p["recipe"], sort_keys=True).encode()).hexdigest()
    only = cal_chunks.Only(
        int(p["chunk"]), _iterations(p["max_iterations"]), float(p["stop_fraction"]),
        bool(p["trace"]), key,
    )  # fmt: skip
    try:
        with cal_chunks.dispatching(only):
            fn(ms, term, field_id, tables, common)
    except cal_chunks.ChunkDone as done:
        return done.result
    raise RuntimeError(
        f"chain-chunk {spec.key}: the recipe finished without reaching its replayed solve"
    )


def _run_chain_field(spec, source):
    """One field of a chain term, solved whole by the recipe (its replayed
    solves chunked here, under this process's budget)."""
    from . import cal_chain

    fn, ms, term, field_id, tables, common = cal_chain.from_recipe(
        spec.params["recipe"], _read_caltable
    )
    return fn(ms, term, field_id, tables, common)


def _run_msv4_export(spec, source):
    from . import msv4_convert

    return msv4_convert.run_export(spec, source)


def _run_msv4_import(spec, source):
    from . import msv4_convert

    return msv4_convert.run_import(spec, source)


RUNNERS = {
    "msv4-export": _run_msv4_export,
    "msv4-import": _run_msv4_import,
    "flag-block": _run_flag,
    "solve": _run_solve,
    "apply-rows": _run_apply,
    "apply-casa": _run_apply_casa,
    "chain-chunk": _run_chain_chunk,
    "chain-field": _run_chain_field,
}
# Kinds whose task opens its own reader (an MSv4 store, research/msv4-scope.md).
SELF_READING = ("msv4-import",)
# Kinds run in two halves by the inline executor (issue #174): the read, on
# the thread that owns the source, and a kernel that reads no MS, on a worker
# thread, so the next task's read and the caller's write of the last partial
# overlap the kernel.
SPLIT = {"flag-block": (_read_flag, _flag_kernel)}


def _iterations(value):
    """A pass's iteration count: one int, or a list of one per run of a
    two-run solve (K with `zero_start`, research/k-ambiguity.md section 10)."""
    if isinstance(value, (list, tuple)):
        return [int(v) for v in value]
    return int(value)


def chain_chunk_spec(recipe, chunk, max_iterations, stop_fraction, trace):
    """A `chain-chunk` spec: chunk `chunk` of the first replayed solve of
    `recipe` (`snel.cal_chain.recipe`), pass 1 (`trace`) or pass 2."""
    return ChunkSpec(
        "calibrate",
        "chain-chunk",
        int(chunk),
        recipe["ms"],
        {
            "term": recipe["term"].get("name"),
            "field": recipe["field"],
            "chunk": int(chunk),
            "pass": 1 if trace else 2,
        },
        {
            "recipe": recipe,
            "chunk": int(chunk),
            "max_iterations": _iterations(max_iterations),
            "stop_fraction": float(stop_fraction),
            "trace": bool(trace),
        },
    )


def chain_field_spec(recipe, index):
    """A `chain-field` spec: the whole solve of `recipe` on its field."""
    return ChunkSpec(
        "calibrate",
        "chain-field",
        int(index),
        recipe["ms"],
        {"term": recipe["term"].get("name"), "field": recipe["field"]},
        {"recipe": recipe},
    )


# -- plans ---------------------------------------------------------------------------


def plan_flag(ms, info, groups, max_rows, column, write, strategy_text, masks,
              model_fields=(), model_mhz=None, subtract=None):  # fmt: skip
    """The flag stage's specs: per (field, ddid, scan) group (`groups`, an
    ordered {key: row indices}) one block, or blocks of consecutive
    baselines in Tricolour's order when the group has more than `max_rows`
    rows, each on the group's whole time grid. Groups of `model_fields` are
    flagged with the smooth calibrator model of `model_mhz` removed first
    (`flag.calibrator_model`, research/cal-avg-flag.md). `strategy_text` is
    one strategy, or {FIELD id: strategy} (`flag.strategy` as a map, issue
    #199). `subtract`: a column subtracted from `column` before flagging
    (`apply.target_flag.subtract_model`, issue #184). Returns (specs, blocks
    per group)."""
    from . import core_chunks, core_flag

    rows_meta = info["rows"]
    shared = {
        "antenna_position": np.asarray(info["antenna_position"]),
        "chan_freq": np.asarray(info["chan_freq"]),
        "chan_width": np.asarray(info["chan_width"]),
        "corr_type": np.asarray(info["corr_type"]),
    }
    for i, m in enumerate(masks):
        shared[f"mask{i}"] = np.asarray(m)
    specs, nblocks = [], []
    for g, ((field_id, ddid, scan), idx) in enumerate(groups.items()):
        time_grid = np.unique(rows_meta["TIME"][idx])
        ubl = core_flag.unique_baselines(
            rows_meta["ANTENNA1"][idx], rows_meta["ANTENNA2"][idx]
        )
        if len(idx) <= max_rows:
            parts = [idx]
        else:
            lookup = {(int(a), int(b)): k for k, (a, b) in enumerate(ubl)}
            bl = np.array(
                [
                    lookup[(int(a), int(b))]
                    for a, b in zip(
                        rows_meta["ANTENNA1"][idx], rows_meta["ANTENNA2"][idx]
                    )
                ],
                np.int64,
            )
            parts = [
                idx[np.isin(bl, chosen)]
                for chosen in core_chunks.baseline_blocks(bl, len(ubl), max_rows)
            ]
        nblocks.append(len(parts))
        params = {
            "column": column,
            "write": write,
            "strategy": (
                strategy_text[int(field_id)]
                if isinstance(strategy_text, dict)
                else strategy_text
            ),
            "masks": len(masks),
        }
        if int(field_id) in model_fields:
            params["model_mhz"] = float(model_mhz)
        if subtract is not None:
            params["subtract"] = subtract
        for b, block in enumerate(parts):
            specs.append(
                ChunkSpec(
                    "flag",
                    "flag-block",
                    len(specs),
                    str(ms),
                    {
                        "group": g,
                        "field_id": int(field_id),
                        "ddid": int(ddid),
                        "scan": int(scan),
                        "block": b,
                        "blocks": len(parts),
                    },
                    dict(params),
                    {
                        "rows": np.asarray(block, np.int64),
                        "antenna1": rows_meta["ANTENNA1"][block],
                        "antenna2": rows_meta["ANTENNA2"][block],
                        "time": rows_meta["TIME"][block],
                        "time_grid": time_grid,
                        **shared,
                    },
                )
            )
    return specs, nblocks


def solve_spec(ms, index, key, info, rows, chans, time_bin, freq_bin, ntime, nfreq,
               term, read, which, max_iterations=None):  # fmt: skip
    """A `solve` spec (`which`: 0 whole partition, 1 or 2 the pass of a
    chunk)."""
    weights_mode, model_source, model_column = read
    a = info["rows"]
    return ChunkSpec(
        "calibrate",
        "solve",
        index,
        str(ms),
        dict(key),
        {
            "pass": int(which),
            "chans": [int(chans.start), int(chans.stop)],
            "cell": [int(c) for c in info["cell"]],
            "weight_spectrum": bool(info.get("weight_spectrum")),
            "weights_mode": weights_mode,
            "model_source": model_source,
            "model_column": model_column,
            "nant": len(info["antennas"]),
            "ntime": int(ntime),
            "nfreq": int(nfreq),
            "term": _jsonable(term),
            "max_iterations": None if max_iterations is None else int(max_iterations),
        },
        {
            "rows": np.asarray(rows, np.int64),
            "antenna1": a["ANTENNA1"][rows],
            "antenna2": a["ANTENNA2"][rows],
            "time_bin": np.asarray(time_bin),
            "freq_bin": np.asarray(freq_bin),
        },
    )


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def plan_apply(ms, chunks, row_part, row_bin, grids, input_column, column, threads):
    """`applycal.apply_complex`'s specs: one per row chunk `(start, n)` that
    holds rows of a solved partition, with the time-bin slice of each of
    its partitions' gains (`grids[k]`: gains, valid, freq_bin)."""
    specs = []
    for start, n in chunks:
        part = row_part[start : start + n]
        if not (part >= 0).any():
            continue
        bins = row_bin[start : start + n]
        arrays = {"row_part": part, "row_bin": bins}
        parts, los = [], []
        for k in np.unique(part[part >= 0]):
            k = int(k)
            mine = bins[part == k]
            lo, hi = int(mine.min()), int(mine.max()) + 1
            gains, valid, fb = grids[k]
            arrays[f"gains{k}"] = gains[lo:hi]
            arrays[f"valid{k}"] = valid[lo:hi]
            arrays[f"freq_bin{k}"] = fb
            parts.append(k)
            los.append(lo)
        specs.append(
            ChunkSpec(
                "apply",
                "apply-rows",
                len(specs),
                str(ms),
                {"start": int(start), "n": int(n)},
                {
                    "start": int(start),
                    "n": int(n),
                    "parts": parts,
                    "lo": los,
                    "input_column": input_column,
                    "column": column,
                    "threads": int(threads),
                },
                arrays,
            )
        )
    return specs


def _apply_casa_params(ctx, paths):
    return {
        "tables": list(paths),
        "interp": list(ctx.interp),
        "maps": [{str(f): v for f, v in m.items()} for m in ctx.maps],
        "fields": [int(f) for f in ctx.fields],
        "scan": ctx.scan,
        "applymode": ctx.applymode,
        "column": ctx.column,
        "weighted": [bool(w) for w in ctx.weighted],
        "spectrum": bool(ctx.spectrum),
        "sigma_spectrum": bool(ctx.sigma_spectrum),
        "nchan": int(ctx.nchan),
        "threads": int(ctx.threads),
        "parang": bool(ctx.parang),
        "parang_flags": ctx.parang_flags,
        "angle_fields": sorted(int(f) for f in ctx.angle_tables),
        "fresh": bool(ctx.fresh),
    }


def plan_apply_casa(ms, chunks, ctx, paths):
    """`applycal.applycal`'s specs: one per row chunk `(start, n)`, with
    the tables by `paths` and the call's settings (`ctx`, an
    `applycal.ApplyContext`); P's angle tables as arrays. A chunk with no
    selected row gives a None partial, as the serial loop skips it (with
    `ctx.fresh`, a partial of DATA's values: issue #85). With `ctx` a list
    of contexts and `paths` a list of their path lists (the target groups
    of `applycal.applycal_groups`, issue #441), each task applies every
    group to its chunk and gives `applycal._apply_chunk`'s partial."""
    if isinstance(ctx, (list, tuple)):
        params = {"groups": [_apply_casa_params(c, p) for c, p in zip(ctx, paths)]}
        angle_tables = {f: a for c in ctx for f, a in c.angle_tables.items()}
    else:
        params = _apply_casa_params(ctx, paths)
        angle_tables = ctx.angle_tables
    arrays = {}
    for f, (times, q) in angle_tables.items():
        arrays[f"angle_times{int(f)}"] = np.asarray(times)
        arrays[f"angle_q{int(f)}"] = np.asarray(q)
    return [
        ChunkSpec(
            "apply",
            "apply-casa",
            i,
            str(ms),
            {"start": int(start), "n": int(n)},
            {**params, "start": int(start), "n": int(n)},
            arrays,
        )
        for i, (start, n) in enumerate(chunks)
    ]


# -- the executor ----------------------------------------------------------------------


def settings(config):
    """(executor, processes, threads) of `config['data']`."""
    from . import core_chunks

    data = config.get("data", {}) if config else {}
    kind = data.get("executor") or "local"
    processes = core_chunks.processes_of(config)
    threads = data.get("threads")
    return kind, processes, None if threads is None else int(threads)


def spool_settings(config):
    """(spool directory or None, seconds to wait for a live worker)."""
    data = config.get("data", {}) if config else {}
    return data.get("spool"), float(data.get("spool_wait_s") or 600.0)


def total_threads(threads=None):
    """The thread budget the workers share: `data.threads`, else the
    process's RAYON_NUM_THREADS, else the CPU count."""
    if threads:
        return int(threads)
    env = os.environ.get("RAYON_NUM_THREADS")
    if env and env.strip().isdigit() and int(env) > 0:
        return int(env)
    return os.cpu_count() or 1


def map_file_hashes(read, paths, threads=None):
    """Read independent files concurrently, yielding results in path order.

    A worker streams one file at a time. Bound both the number of open
    files and the queued futures (a run can contain many small gain files).
    """
    workers = min(len(paths), 8, total_threads())
    if threads:
        workers = min(workers, threads)
    if workers <= 1:
        yield from map(read, paths)
        return
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(workers) as pool:
        for start in range(0, len(paths), 128):
            yield from pool.map(read, paths[start : start + 128])


def _init_worker(threads):
    # Before any kernel runs: the core's rayon pool is built at first use.
    os.environ["RAYON_NUM_THREADS"] = str(int(threads))


class Executor:
    """`map(specs, source)`: the partials of `specs` in plan order. One
    local process runs them inline on `source`; more run them in a spawn
    process pool, each worker reading through its own reader, with at most
    2 x processes tasks in flight. `kind="spool"` hands them to the workers
    of a spool directory (`core_spool`) instead, `processes` being the number
    of workers planned for (it sets the window and the per-worker memory).
    `kind="dask"` submits them to Dask workers (`core_dask`, with `dask` the
    options of `core_dask.options`)."""

    def __init__(
        self,
        processes=1,
        threads=None,
        kind="local",
        spool=None,
        spool_wait_s=600.0,
        dask=None,
        memory_limit_gb=8.0,
        overlap=True,
    ):
        if kind not in EXECUTORS:
            raise ExecutorError(f"data.executor {kind!r}: one of {list(EXECUTORS)}")
        if int(processes) < 1:
            raise ExecutorError("data.processes must be at least 1")
        if kind == "spool" and not spool:
            raise ExecutorError("data.executor spool needs data.spool, a directory")
        self.kind = kind
        self.processes = int(processes)
        self.threads = threads
        self.spool = spool
        self.spool_wait_s = spool_wait_s
        self.dask = dask
        self.memory_limit_gb = memory_limit_gb
        # Inline only: overlap reads and writes with the kernels (`SPLIT`).
        self.overlap = bool(overlap)
        self._pool = None
        self._spool = None
        self._dask = None
        # Tasks mapped, by kind (the stage's `chunking` record).
        self.counts = collections.Counter()

    @property
    def inline(self):
        return self.kind == "local" and self.processes == 1

    @property
    def threads_per_process(self):
        if self.kind == "spool":
            return None  # spool workers bring their own (--threads)
        if self.kind == "dask":
            opts = self.dask or {}
            if opts.get("address"):
                return None  # the workers' own RAYON_NUM_THREADS
            if opts.get("threads"):
                return int(opts["threads"])
        if self.processes == 1 and self.kind == "local":
            return None
        return max(1, total_threads(self.threads) // self.processes)

    def describe(self):
        out = {
            "executor": self.kind,
            "processes": self.processes,
            "threads_per_process": self.threads_per_process,
        }
        if self.counts:
            out["tasks"] = dict(sorted(self.counts.items()))
        if self.kind == "spool":
            out["spool"] = str(self.spool)
            if self._spool is not None:
                out["spool_counts"] = self._spool.record()
        if self.kind == "dask" and self._dask is not None:
            out.update(self._dask.record())
        return out

    def _start(self):
        if self._pool is None:
            import multiprocessing
            from concurrent.futures import ProcessPoolExecutor

            self._pool = ProcessPoolExecutor(
                max_workers=self.processes,
                mp_context=multiprocessing.get_context("spawn"),
                initializer=_init_worker,
                initargs=(self.threads_per_process,),
            )
        return self._pool

    def map(self, specs, source=None):
        specs = list(specs)
        self.counts.update(s.kind for s in specs)
        if self.inline:
            if self.overlap and _overlappable(specs, source):
                yield from _map_overlapped(specs, source)
                return
            for spec in specs:
                yield run(spec, source)
            return
        if self.kind == "spool":
            yield from self._map_spool(specs)
            return
        if self.kind == "dask":
            yield from self._map_dask(specs)
            return
        pool = self._start()
        pending = collections.deque()
        window = 2 * self.processes
        try:
            for spec in specs:
                pending.append(pool.submit(run, spec))
                if len(pending) >= window:
                    yield pending.popleft().result()
            while pending:
                yield pending.popleft().result()
        finally:
            for f in pending:
                f.cancel()

    def _map_spool(self, specs):
        from . import core_spool

        if self._spool is None:
            self._spool = core_spool.Spool(self.spool, self.spool_wait_s)
        sp = self._spool
        map_id = sp.new_map()
        pending = collections.deque()
        window = 2 * self.processes
        try:
            for spec in specs:
                pending.append(sp.submit(spec, map_id))
                if len(pending) >= window:
                    yield sp.result(pending.popleft())
            while pending:
                yield sp.result(pending.popleft())
        finally:
            if pending:
                sp.discard()

    def _map_dask(self, specs):
        from . import core_dask

        if self._dask is None:
            self._dask = core_dask.Session(
                self.dask or core_dask.options({}),
                self.processes,
                self.threads_per_process,
                self.memory_limit_gb,
            )
        yield from self._dask.map(specs)

    def close(self):
        if self._dask is not None:
            self._dask.close()
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
        if self._spool is not None:
            self._spool.discard()


def _overlappable(specs, source):
    """Whether `_map_overlapped` may run `specs`: all of a `SPLIT` kind, read
    from the caller's `source`, and on disjoint rows, so that reading a task's
    rows before the caller has written the last partial reads what the serial
    loop reads."""
    from . import core_profile

    # core_profile's timers are not thread-safe; a profiled map runs serially
    if source is None or len(specs) < 2 or core_profile.active():
        return False
    if any(s.kind not in SPLIT or "rows" not in s.arrays for s in specs):
        return False
    rows = np.concatenate([np.asarray(s.arrays["rows"]).reshape(-1) for s in specs])
    return len(np.unique(rows)) == len(rows)


def _map_overlapped(specs, source):
    """The partials of `specs` in plan order, as the serial loop gives them,
    with task i's kernel on one worker thread while this thread (the only
    one that touches `source`: the core's tables are bound to the thread
    that opened them) yields partial i-1 for the caller to write and reads
    task i+1. At most three tasks are held: one in the kernel, one read
    ahead and one partial being written. A failed read is raised in its
    turn, after the partials before it (issue #174)."""
    return overlapped(
        specs,
        lambda spec: SPLIT[spec.kind][0](spec, source),
        lambda spec, inputs: SPLIT[spec.kind][1](spec, inputs),
    )


def overlapped(items, read, kernel):
    """`kernel(item, read(item))` of each of `items` in order, as the serial
    loop gives them, with item i's kernel on one worker thread while this
    thread yields result i-1 for the caller to write and runs `read` of item
    i+1: `read` (and the caller, between results) may touch the MS, which is
    bound to this thread; `kernel` must not. At most three items are held:
    one in the kernel, one read ahead and one result being written. A failed
    read is raised in its turn, after the results before it (issue #174;
    the CASA apply's chunks, issue #450)."""
    from concurrent.futures import ThreadPoolExecutor, wait

    items = list(items)

    def prefetch(item):
        try:
            return read(item), None
        except Exception as exc:  # noqa: BLE001 - raised in its turn, not dropped
            return None, exc

    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="snel-kernel")
    future = done = None
    try:
        if not items:
            return
        ahead = prefetch(items[0])
        for i, item in enumerate(items):
            inputs, error = ahead
            ahead = None
            if error is not None:
                if done is not None:
                    part, done = done, None
                    yield part
                    del part
                raise error
            future = pool.submit(kernel, item, inputs)
            del inputs
            if done is not None:
                part, done = done, None
                yield part  # the caller writes it while the kernel runs
                del part
            if i + 1 < len(items):
                ahead = prefetch(items[i + 1])
            done, future = future.result(), None
        if done is not None:
            part, done = done, None
            yield part
    finally:
        if future is not None:
            # joined, not read: the error already being raised wins
            future.cancel()
            wait([future])
        pool.shutdown(wait=True)


INLINE = Executor()


@contextlib.contextmanager
def executor(config):
    """The executor `config['data']` asks for, closed on exit."""
    kind, processes, threads = settings(config)
    spool, wait_s = spool_settings(config)
    dask = None
    if kind == "dask":
        from . import core_dask

        dask = core_dask.options(config)
    from . import core_chunks

    limit = core_chunks.limit_gb((config or {}).get("data"))
    ex = Executor(processes, threads, kind, spool, wait_s, dask, float(limit))
    try:
        yield ex
    finally:
        ex.close()


def problems(config):
    """[str]: executor settings that cannot run (preflight)."""
    kind, processes, _ = settings(config)
    spool, _ = spool_settings(config)
    out = []
    if kind not in EXECUTORS:
        out.append(f"data.executor {kind!r}: one of {list(EXECUTORS)}")
    if kind == "spool" and not spool:
        out.append("data.executor spool needs data.spool, a directory")
    if kind == "spool" and spool and not os.path.isabs(str(spool)):
        out.append(
            f"data.spool {spool!r} must be an absolute path (every worker opens it)"
        )
    if kind == "dask":
        from . import core_dask

        out += core_dask.problems(config)
    if (kind != "local" or processes > 1) and os.environ.get("SNEL_SOLVE_TRACE"):
        out.append(
            "SNEL_SOLVE_TRACE writes one trace file per solve; it needs "
            "data.processes: 1 (research/chunk-task-api.md 1.1)"
        )
    return out


__all__ = [
    "EXECUTORS",
    "INLINE",
    "ChunkSpec",
    "Executor",
    "ExecutorError",
    "executor",
    "map_file_hashes",
    "plan_apply",
    "plan_flag",
    "problems",
    "run",
    "same_spec",
    "settings",
    "solve_spec",
    "spool_settings",
    "total_threads",
]
