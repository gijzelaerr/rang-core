# Run on a Slurm or PBS cluster

Flag, the `complex` solve and `complex` apply can hand their chunk tasks to
workers on other nodes, through one of two executors: rang's own spool
(below), or Dask (section "With Dask"). Either way the results are
bit-identical to one process.

The spool executor ({gh}`research/multinode-executor.md`) needs nothing
but a shared filesystem.
The stage itself (the *parent*) stays one process, reduces the partials in
plan order and is the only writer of the MS, so the results are bit-identical
to a run in one process, however many workers run and wherever they run.
`rang-core spool submit` starts the workers as a Slurm job array or a PBS
array job ({gh}`research/multinode-2.md`). The chain terms (K, G, B, F,
polarisation), CASA-table apply and imaging do not go through the spool yet.

## What the cluster must give you

- **One filesystem at the same path on every node** for the MS, the spool
  directory and the Python environment (a venv with rang installed). Workers
  open the MS in place by its absolute path and refuse a task from a parent
  of another build (rang version and the `_core` extension's SHA-256).
- **The parent on a node that may run for the whole stage**: a login node
  if your site allows long processes there, else a batch job of its own
  (below). It needs about one core and the memory of the reduce.
- Nothing else: no port between nodes, no service, no root. Workers and the
  parent talk only through files in the spool.

## Configuration

```yaml
data:
  executor: spool
  spool: /scratch/me/eso137/spool   # absolute; private to you (mode 700)
  processes: 8          # the workers you plan for: sets the plan's chunk sizes
  memory_limit_gb: 64   # the plan gives each worker memory_limit_gb / processes
  spool_wait_s: 3600    # how long the parent waits for a first live worker
```

Raise `spool_wait_s` above your queue's wait: the parent fails when no worker
has been seen for that long.

## Start the workers

Slurm (one worker per array task; `--directive` lines go into the script's
header unchanged):

```sh
rang-core spool submit /scratch/me/eso137/spool --scheduler slurm \
    --workers 8 --threads 4 --mem-gb 10 --walltime 04:00:00 \
    --directive=--account=b42 --directive=--partition=Main
rang-core run config.yaml my.ms
```

PBS Professional or OpenPBS (`qsub -J`; CHPC Lengau runs PBS Pro):

```sh
rang-core spool submit /mnt/lustre/users/me/spool --scheduler pbs \
    --workers 8 --threads 4 --mem-gb 10 --walltime 04:00:00 \
    --directive="-q normal" --directive="-P ASTR1234"
```

Torque (`qsub -t`) writes the same script in Torque's dialect; it has not
been run on a Torque cluster. `--scheduler local` starts the workers as
processes on this machine (any OS). `--dry-run` writes the script into
`SPOOL/launch/<id>/worker.sh` and submits nothing, so you can read or edit it
and submit it yourself. `--directive` only adds `#SBATCH` / `#PBS` header
lines; for shell lines your site needs (`module load`, `source` of an
environment), use `--dry-run`, add them to `worker.sh` before its `exec`
line, and submit it with `sbatch` or `qsub`.

Each worker runs `PYTHON -m rang.core_spool worker SPOOL --threads T
--idle-exit S` with the interpreter you ran `submit` with, and exits after
`--idle-exit` seconds (default 600) with nothing to do, so the allocation is
released when the run ends. Workers may start before or after the parent and
may join or leave during a stage.

## Follow and stop

```sh
rang-core spool status SPOOL      # live workers (host, job id), queued and done tasks
rang-core watch my.ms.rang-run    # the stage itself
rang-core spool stop SPOOL --cancel   # workers exit; scancel / qdel the jobs
```

`submit` refuses a spool with a `stop` file left in it (every worker would
exit at once); `--clear-stop` removes it.

## The parent as a batch job

When the login node may not run the stage, submit the parent as a job of its
own, after the workers:

```sh
#!/bin/bash
#SBATCH --cpus-per-task=2 --mem=32G --time=08:00:00
rang-core run config.yaml my.ms
rang-core spool stop /scratch/me/eso137/spool
```

## Lost workers and nodes

A worker keeps a heartbeat file in the spool. When a worker's heartbeat is
older than the lease (60 s), the parent puts its task back in the queue
(at most three runs per task) and another worker runs it; a task never
writes the MS, so a re-run gives the same partial. A worker killed by the
scheduler, or a node that disappears, therefore costs one lease and the
task's time, not the run. Slurm arrays are submitted with `--no-requeue`;
PBS requires array jobs to be rerunnable, so PBS may rerun a lost subjob,
which only adds a worker.

What was tested ({gh}`research/multinode-2.md`): Slurm 24.11 and OpenPBS
clusters in containers on one host, bit-identical to one process on the
public fixture and `w3.ms` (8 GB, 40,320 rows x 4,096 channels), with a worker cancelled in each
stage (Slurm and PBS) and a node killed in each stage (Slurm); a one-node
Slurm cluster in CI. Not tested: a real site's shared filesystem (NFS, Lustre, CephFS
attribute caching and clock skew between nodes delay heartbeats), site
limits on array size, and Torque.

## With Dask

Experimental. Tested: outputs bit-identical to one process on the public
fixture and on a small cut at 1, 2, 4 and 8 workers (total speed-up 1.79,
2.95 and 4.26 at 2, 4 and 8 workers on a shared 36-core host; the spool gave
4.67 at 8), and SLURMCluster on a one-node and a two-node test Slurm. Not yet
tested: a real multi-node cluster, and PBS with Dask. For production runs the
spool is the tested route.

`data.executor: dask` ({gh}`research/multinode-4.md`) submits the same
chunk tasks to Dask workers through `distributed`, an optional dependency:

```sh
pip install "rang-core[dask]"       # LocalCluster and dask_address
pip install "rang-core[dask-hpc]"   # also dask-jobqueue, for Slurm and PBS
```

As with the spool, the parent reduces in plan order and is the only writer
of the MS, the workers read it in place (one filesystem at the same path on
every node), and a worker of another rang build refuses its tasks. Unlike
the spool, the workers talk to a Dask scheduler over TCP, so the nodes need
open ports between them (the scheduler's, 8786 by default, and the
workers'). Every worker runs one Dask thread; its Rust kernels use
`RAYON_NUM_THREADS` rayon threads and release the GIL, so the worker keeps
answering the scheduler while they run.

On one machine (a LocalCluster of `processes` worker processes, each
`threads / processes` rayon threads):

```yaml
data:
  executor: dask
  processes: 4
  threads: 16
```

On workers you started yourself (`dask scheduler`, then on each node
`RAYON_NUM_THREADS=8 dask worker tcp://head:8786 --nthreads 1`):

```yaml
data:
  executor: dask
  dask_address: tcp://head:8786
  processes: 8          # the workers you plan for: sets the plan's chunk sizes
```

On Slurm or PBS through dask-jobqueue, one batch job per worker, started by
the parent (which must run where the compute nodes can reach it, a login
node or a job of its own):

```yaml
data:
  executor: dask
  dask_cluster: slurm   # or pbs (CHPC Lengau runs PBS Pro)
  processes: 8          # worker jobs
  dask_threads: 8       # cores per job, all given to rayon
  memory_limit_gb: 128  # each job gets 128 / 8 + 2 GB unless dask_memory_gb says
  dask_walltime: "06:00:00"
  dask_queue: Main
  dask_account: b42
  dask_interface: ib0   # the network the nodes share, if not the default
  dask_prologue:
    - module load python/3.12
    - source /scratch/me/venv/bin/activate
  dask_directives: ["--exclusive"]
  dask_wait_s: 3600     # longer than your queue's wait
```

Read the job script before you run:

```sh
rang-core dask script config.yaml --scheduler tcp://head:8786
```

What was tested ({gh}`research/multinode-4.md`): LocalClusters and a
scheduler address on Windows, bit-identical to one process on the public
fixture and `w3.ms`, with a worker killed in each stage; `SLURMCluster` on
a one-node Slurm 23.11 in CI and on a two-node Slurm 24.11 in containers
(one worker job per node), bit-identical to one process on a synthetic MS;
the PBS job script as dask-jobqueue 0.9.0 writes it. **Not tested:** PBS
(no PBS run with Dask), a real site's network and shared filesystem.
dask-jobqueue has had no release since 2024-08
({gh}`research/multinode-executor.md` section 0); if it stops working with
a later `distributed`, use the spool or start the workers yourself and set
`dask_address`.

## An Apptainer image

`tools/apptainer/rang-core.def` builds an image of rang-core from its
published wheels (or from a wheel you built) with `distributed` and
dask-jobqueue, about 110 MB:

```sh
apptainer build rang-core.sif rang-core.def
apptainer exec --bind /scratch rang-core.sif rang-core run config.yaml my.ms
```

Bind-mount the MS, the spool and the run directory at the same paths as on
the parent.
