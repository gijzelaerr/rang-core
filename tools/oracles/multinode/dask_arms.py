# SPDX-License-Identifier: MIT
"""The Dask arms of research/multinode-4.md (section 2), for run.py.

Case F (the public fixture):

    Dk2     data.executor dask, a LocalCluster the stage starts: 2 workers x
            1 Dask thread x 1 rayon thread
    Dk4T    the same with 4 workers and chunk_rows 7 (many tasks)
    DkA2    data.dask_address: a scheduler and 2 workers (`dask worker
            --nthreads 1`, with nannies) started by this harness per stage
    DkKill  as DkA2 without nannies and with chunk_rows 7; the worker running
            the first chunk task of each stage is killed (taskkill /F,
            SIGKILL), so the scheduler must run its task on the other worker

Case W (w3.ms, the small cut):

    D<N>    a LocalCluster of N workers x 1 Dask thread x 2 rayon threads,
            processes N, memory_limit_gb 2N (multinode-executor.md section 4's
            plan, so D<N> runs the same tasks as S<N>)
"""

import json
import os
import re
import signal
import socket
import subprocess
import threading
import time

MEMORY_ENV = {
    "DASK_DISTRIBUTED__WORKER__MEMORY__TARGET": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__SPILL": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__PAUSE": "False",
    "DASK_DISTRIBUTED__WORKER__MEMORY__TERMINATE": "False",
}
W_THREADS = 2
W_GB = 2


def spec(case, arm):
    """The arm's settings, or None when `arm` is not a Dask arm."""
    if case == "F":
        table = {
            "Dk2": (["processes: 2", "threads: 2"], 0, True, False),
            "Dk4T": (["processes: 4", "threads: 4", "chunk_rows: 7"], 0, True, False),
            "DkA2": (["processes: 2"], 2, True, False),
            "DkKill": (["processes: 2", "chunk_rows: 7"], 2, False, True),
        }
        if arm not in table:
            return None
        data, external, nanny, kill = table[arm]
        return {"data": ["executor: dask", "dask_wait_s: 120", *data],
                "external": external, "nanny": nanny, "kill": kill,
                "threads": 1, "rayon": 1}  # fmt: skip
    m = re.fullmatch(r"D(\d+)", arm)
    if case == "W" and m:
        n = int(m.group(1))
        return {
            "data": [
                "executor: dask",
                f"processes: {n}",
                f"memory_limit_gb: {W_GB * n}",
                f"dask_threads: {W_THREADS}",
            ],
            "external": 0,
            "nanny": True,
            "kill": False,
            "threads": W_THREADS,
            "rayon": W_THREADS,
        }
    return None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _group():
    if os.name == "posix":
        return {"start_new_session": True}
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}


def _killer(address, record, halt):
    """Kill the worker that runs the first rang task, once."""
    from distributed import Client

    with Client(address, timeout="60s") as client:
        while not halt.is_set():
            busy = {
                w: keys
                for w, keys in client.processing().items()
                if any(str(k).startswith("rang-") for k in keys)
            }
            if busy:
                worker = sorted(busy)[0]
                pid = client.run(os.getpid, workers=[worker])[worker]
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                                   capture_output=True, check=False)  # fmt: skip
                else:
                    os.kill(pid, signal.SIGKILL)
                record["killed"] = {"pid": pid, "worker": worker,
                                    "keys": [str(k) for k in busy[worker]],
                                    "unix": time.time()}  # fmt: skip
                return
            halt.wait(0.05)


def stage(d, name, a, py, env):
    """One stage of an arm with external workers: scheduler and workers up,
    the driver, then everything down. Returns the driver's exit code."""
    dk = a["dask"]
    address = f"tcp://127.0.0.1:{dk['port']}"
    record = {"stage": name, "address": address}
    logs, procs = [], []

    def start(cmd, label, extra_env=None):
        log = open(d / f"{label}-{name}.log", "w", encoding="utf-8")  # noqa: SIM115
        logs.append(log)
        p = subprocess.Popen(cmd, env=dict(env, **(extra_env or {})), stdout=log,
                             stderr=subprocess.STDOUT, **_group())  # fmt: skip
        procs.append(p)
        return p

    start([py, "-m", "distributed.cli.dask_scheduler", "--host", "127.0.0.1",
           "--port", str(dk["port"]), "--no-dashboard"], "scheduler")  # fmt: skip
    wenv = dict(MEMORY_ENV, RAYON_NUM_THREADS=str(a["threads"]))
    for i in range(dk["external"]):
        cmd = [py, "-m", "distributed.cli.dask_worker", address, "--nthreads", "1",
               "--memory-limit", "0", "--no-dashboard",
               "--nanny" if dk["nanny"] else "--no-nanny", "--name", f"w{i}"]  # fmt: skip
        start(cmd, f"worker{i}", wenv)
    record["pids"] = [p.pid for p in procs]
    halt = threading.Event()
    killer = None
    if dk["kill"]:
        killer = threading.Thread(target=_killer, args=(address, record, halt))
        killer.start()
    t0 = time.time()
    proc = subprocess.run([py, "-m", "rang.core_cli", name, "config.yaml", "work.ms"],
                          cwd=d, env=env, check=False)  # fmt: skip
    record["driver_wall_s"] = round(time.time() - t0, 2)
    halt.set()
    if killer:
        killer.join()
    for p in reversed(procs):  # workers first, the scheduler last
        if p.poll() is None:
            p.terminate()
        try:
            p.wait(60)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
    record["exits"] = [p.returncode for p in procs]
    for log in logs:
        log.close()
    (d / f"stage-{name}.json").write_text(json.dumps(record, indent=1) + "\n")
    return proc.returncode
