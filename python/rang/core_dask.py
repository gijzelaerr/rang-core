# SPDX-License-Identifier: MIT
"""The Dask executor of the chunk tasks (multi-node stage 2, issue #4;
research/multinode-4.md).

`data.executor: dask` hands the same `ChunkSpec`s the local pool and the
spool run (research/chunk-task-api.md, multinode-executor.md) to Dask
workers through `distributed`, an optional dependency
(`pip install "rang-core[dask]"`). The parent stays the single MS writer and
consumes the partials in plan order, with at most 2 x `data.processes`
tasks in flight, so results are bit-identical to one process.

Where the workers come from:

- `data.dask_address` (`tcp://host:8786`): a scheduler you started, with
  workers you started (`dask worker ADDRESS --nthreads 1`, with
  `RAYON_NUM_THREADS` set to the cores each worker may use);
- else `data.dask_cluster: local` (default): a `LocalCluster` of
  `data.processes` worker processes on this machine, on 127.0.0.1;
- else `slurm` or `pbs`: dask-jobqueue's `SLURMCluster` / `PBSCluster`, one
  job per worker, `data.processes` jobs (`pip install dask-jobqueue`).

Every worker runs one Dask thread; the Rust kernels in it use
`RAYON_NUM_THREADS` rayon threads (one Dask thread x N rayon threads), and
they release the GIL, so the worker's event loop answers the scheduler
while a kernel runs. A worker of another build (rang version or `_core`
SHA-256) refuses its task, as a spool worker does. Dask's own memory
management (spill, pause, terminate) is switched off: the plan already
bounds a task's memory by `memory_limit_gb / processes`.
"""

import collections
import functools
import itertools
import math
import os
import socket
import sys
import uuid

CLUSTERS = ("local", "slurm", "pbs")

# Dask's memory manager off on every worker the executor starts: rang's plan
# bounds each task's memory, and a worker paused or killed at a fraction of
# a limit only costs a re-run.
MEMORY_ENV = {
    "DASK_DISTRIBUTED__WORKER__MEMORY__TARGET": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__SPILL": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__PAUSE": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__TERMINATE": "False",
}


class DaskError(RuntimeError):
    """A Dask executor that cannot run, or a worker of another build."""


def options(config):
    """The `data.dask_*` keys of `config`, defaults filled in."""
    data = config.get("data", {}) if config else {}

    def get(key, default=None):
        value = data.get(f"dask_{key}")
        return default if value is None else value

    return {
        "address": get("address"),
        "cluster": get("cluster", "local"),
        "threads": get("threads"),
        "memory_gb": get("memory_gb"),
        "walltime": get("walltime", "04:00:00"),
        "queue": get("queue"),
        "account": get("account"),
        "directives": list(get("directives", [])),
        "prologue": list(get("prologue", [])),
        "interface": get("interface"),
        "wait_s": float(get("wait_s", 600.0)),
    }


def problems(config):
    """[str]: Dask settings that cannot run (preflight)."""
    data = config.get("data", {}) if config else {}
    if data.get("executor") != "dask":
        return []
    opts = options(config)
    out = []
    if opts["cluster"] not in CLUSTERS:
        out.append(f"data.dask_cluster {opts['cluster']!r}: one of {list(CLUSTERS)}")
    if (
        not opts["address"]
        and opts["cluster"] in ("slurm", "pbs")
        and not opts["threads"]
    ):
        out.append(
            f"data.dask_cluster {opts['cluster']}: set data.dask_threads, "
            "the cores (rayon threads) of each worker job"
        )
    try:
        import distributed  # noqa: F401
    except ImportError:
        out.append(
            "data.executor dask needs distributed: pip install 'rang-core[dask]'"
        )
    if not opts["address"] and opts["cluster"] in ("slurm", "pbs"):
        try:
            import dask_jobqueue  # noqa: F401
        except ImportError:
            out.append(
                f"data.dask_cluster {opts['cluster']} needs dask-jobqueue: "
                "pip install dask-jobqueue"
            )
    return out


# -- the worker side -----------------------------------------------------------------


@functools.lru_cache(maxsize=1)
def _build():
    from . import core_spool

    return core_spool.build()


def run_task(spec, build):
    """A chunk task on a Dask worker: refuse it when this worker's build is
    not the parent's, else `core_tasks.run(spec)` (its own reader)."""
    from . import core_tasks

    mine = _build()
    if mine != build:
        raise DaskError(
            f"build mismatch: the parent runs {build}, this worker "
            f"({socket.gethostname()}, "
            f"pid {os.getpid()}) runs {mine}"
        )
    return core_tasks.run(spec)


def worker_info():
    """What a worker reports when the parent connects (`client.run`)."""
    return {
        "build": _build(),
        "pid": os.getpid(),
        "rayon_threads": os.environ.get("RAYON_NUM_THREADS"),
    }


# -- dask-jobqueue -------------------------------------------------------------------


def job_memory_gb(opts, processes, memory_limit_gb):
    """A worker job's memory: `dask_memory_gb`, else the plan's share
    (`memory_limit_gb / processes`) plus 2 GB for the interpreter and the
    partial in flight, rounded up."""
    if opts["memory_gb"]:
        return float(opts["memory_gb"])
    return float(math.ceil(memory_limit_gb / max(1, processes)) + 2)


def jobqueue_kwargs(opts, processes, memory_limit_gb, python=None):
    """The keyword arguments of dask-jobqueue's `SLURMCluster` or
    `PBSCluster` (and of their `SLURMJob` / `PBSJob`) for `opts`: one job per
    worker, one Dask thread, `dask_threads` cores booked and given to rayon."""
    kind = opts["cluster"]
    if kind not in ("slurm", "pbs"):
        raise DaskError(f"data.dask_cluster {kind!r} is not a job queue")
    threads = opts["threads"]
    if not threads:
        raise DaskError(f"data.dask_cluster {kind} needs data.dask_threads")
    threads = int(threads)
    mem = job_memory_gb(opts, processes, memory_limit_gb)
    mem_text = f"{mem:g}GB"
    prologue = [f"export RAYON_NUM_THREADS={threads}"]
    prologue += [f"export {k}={v}" for k, v in MEMORY_ENV.items()]
    prologue += list(opts["prologue"])
    kw = {
        "cores": 1,  # Dask threads per worker; rayon gets the job's cores
        "processes": 1,
        "memory": mem_text,
        "walltime": opts["walltime"],
        "python": python or sys.executable,
        "job_name": "rang-worker",
        "job_script_prologue": prologue,
        "job_extra_directives": list(opts["directives"]),
    }
    if opts["queue"]:
        kw["queue"] = opts["queue"]
    if opts["account"]:
        kw["account"] = opts["account"]
    if opts["interface"]:
        kw["interface"] = opts["interface"]
    if kind == "slurm":
        kw["job_cpu"] = threads
        kw["job_mem"] = f"{mem:g}G"
    else:
        kw["resource_spec"] = f"select=1:ncpus={threads}:mem={mem_text}"
    return kw


def job_script(config, scheduler="tcp://SCHEDULER:8786", python=None):
    """The batch script one worker job runs, as dask-jobqueue writes it for
    `config` (no scheduler is started and nothing is submitted)."""
    from dask_jobqueue.pbs import PBSJob
    from dask_jobqueue.slurm import SLURMJob

    from . import core_tasks

    opts = options(config)
    _, processes, _ = core_tasks.settings(config)
    from . import core_chunks

    limit = core_chunks.limit_gb(config.get("data"))
    kw = jobqueue_kwargs(opts, processes, limit, python)
    cls = SLURMJob if opts["cluster"] == "slurm" else PBSJob
    return cls(scheduler=scheduler, name="rang-worker", **kw).job_script()


def main(argv=None):
    """`rang-core dask script CONFIG [--scheduler ADDRESS] [--python PY]`:
    print the job script of one worker of CONFIG's slurm or pbs cluster."""
    import argparse

    from . import core_config

    ap = argparse.ArgumentParser(
        prog="rang-core dask",
        description="The Dask executor's worker job script (research/multinode-4.md).",
    )
    sub = ap.add_subparsers(dest="verb", required=True)
    sp = sub.add_parser(
        "script",
        help="print one worker's batch script for data.dask_cluster slurm or pbs",
    )
    sp.add_argument("config", help="a rang configuration with data.executor dask")
    sp.add_argument(
        "--scheduler",
        default="tcp://SCHEDULER:8786",
        help="the scheduler address written into the script",
    )
    sp.add_argument(
        "--python", default=None, help="the workers' interpreter (default: this one)"
    )
    args = ap.parse_args(argv)
    config, errors = core_config.resolve(core_config.load(args.config))
    if errors:
        for path, text in errors:
            print(f"rang-core dask: {path}: {text}", file=sys.stderr)
        return 2
    opts = options(config)
    if opts["cluster"] not in ("slurm", "pbs"):
        print("rang-core dask: data.dask_cluster must be slurm or pbs", file=sys.stderr)
        return 2
    try:
        import dask_jobqueue  # noqa: F401
    except ImportError:
        print("rang-core dask: needs dask-jobqueue: pip install dask-jobqueue",
              file=sys.stderr)  # fmt: skip
        return 2
    print(job_script(config, args.scheduler, args.python), end="")
    return 0


# -- the parent side -----------------------------------------------------------------


class Session:
    """A Dask client for one stage: started at the first `map`, closed by
    `close`. `processes` is the number of workers planned for (the window
    and, for a cluster it starts, the workers it starts)."""

    def __init__(self, opts, processes, rayon_threads, memory_limit_gb=8.0):
        self.opts = opts
        self.processes = int(processes)
        self.rayon_threads = rayon_threads
        self.memory_limit_gb = float(memory_limit_gb)
        self.client = None
        self.cluster = None
        self.build = None
        self.tag = uuid.uuid4().hex[:8]
        self._keys = itertools.count()
        self.counts = collections.Counter()
        self.workers = {}

    def start(self):
        if self.client is not None:
            return self.client
        try:
            from distributed import Client
        except ImportError as e:
            raise DaskError(
                "data.executor dask needs distributed: pip install 'rang-core[dask]'"
            ) from e
        opts = self.opts
        if opts["address"]:
            self.client = Client(opts["address"], timeout=f"{opts['wait_s']}s")
        elif opts["cluster"] == "local":
            from distributed import LocalCluster

            # memory_limit=0 switches the memory manager off (the nanny sets
            # `env` after dask has read its configuration, so MEMORY_ENV
            # would not).
            env = {"RAYON_NUM_THREADS": str(int(self.rayon_threads))}
            self.cluster = LocalCluster(
                n_workers=self.processes,
                threads_per_worker=1,
                processes=True,
                host="127.0.0.1",
                dashboard_address=None,
                memory_limit=0,
                env=env,
            )
            self.client = Client(self.cluster)
        else:
            if opts["cluster"] == "slurm":
                from dask_jobqueue import SLURMCluster as Cluster
            elif opts["cluster"] == "pbs":
                from dask_jobqueue import PBSCluster as Cluster
            else:
                raise DaskError(
                    f"data.dask_cluster {opts['cluster']!r}: one of {list(CLUSTERS)}"
                )
            kw = jobqueue_kwargs(opts, self.processes, self.memory_limit_gb)
            self.cluster = Cluster(**kw)
            self.cluster.scale(jobs=self.processes)
            self.client = Client(self.cluster)
        self.client.wait_for_workers(1, timeout=opts["wait_s"])
        self.build = _build()
        self._check_workers()
        return self.client

    def _check_workers(self):
        """Refuse when a connected worker runs another build; record each
        worker's pid, Dask threads and rayon threads."""
        info = self.client.run(worker_info)
        threads = {
            addr: w.get("nthreads")
            for addr, w in self.client.scheduler_info()["workers"].items()
        }
        bad = {a: i["build"] for a, i in info.items() if i["build"] != self.build}
        if bad:
            raise DaskError(
                f"build mismatch: the parent runs {self.build}; workers {bad}"
            )
        for addr, i in info.items():
            self.workers[addr] = {
                "pid": i["pid"],
                "dask_threads": threads.get(addr),
                "rayon_threads": i["rayon_threads"],
            }

    def map(self, specs):
        client = self.start()
        pending = collections.deque()
        window = 2 * self.processes
        try:
            for spec in specs:
                key = f"rang-{spec.stage}-{spec.kind}-{self.tag}-{next(self._keys)}"
                pending.append(
                    client.submit(run_task, spec, self.build, key=key, pure=False)
                )
                self.counts["submitted"] += 1
                if len(pending) >= window:
                    yield pending.popleft().result()
            while pending:
                yield pending.popleft().result()
        finally:
            for f in pending:
                f.cancel()

    def record(self):
        out = {
            "dask_address": self.opts["address"],
            "dask_cluster": None if self.opts["address"] else self.opts["cluster"],
            "dask_tasks": dict(self.counts),
        }
        if self.workers:
            out["dask_workers"] = len(self.workers)
            out["dask_threads_per_worker"] = sorted(
                {w["dask_threads"] for w in self.workers.values()}
            )
            out["rayon_threads_per_worker"] = sorted(
                {str(w["rayon_threads"]) for w in self.workers.values()}
            )
        return out

    def close(self):
        if self.client is not None:
            self.client.close()
            self.client = None
        if self.cluster is not None:
            self.cluster.close()
            self.cluster = None


__all__ = [
    "CLUSTERS",
    "DaskError",
    "Session",
    "job_script",
    "jobqueue_kwargs",
    "main",
    "options",
    "problems",
    "run_task",
]
