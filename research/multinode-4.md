# A Dask executor for the chunk tasks (multi-node stage 2, step 3)

Issue gijzelaerr/rang-core#4, the Dask part of stage 2 as the scoping note proposed it
([multi-node-scope.md](multi-node-scope.md) section 4): the same `ChunkSpec`s through `dask.distributed`, with
`executor: local|dask` and `dask.address` as QuartiCal has them, one Dask thread x N rayon threads per worker, Rust
kernels that release the GIL, and dask-jobqueue's `SLURMCluster` and `PBSCluster`. Step 1
([multinode-executor.md](multinode-executor.md)) ranked Dask third behind rang's own spool and Ray; the coordinator
asked for a Dask executor beside the spool all the same (brief of 2026-12-05), for sites and users that already run
Dask (QuartiCal, pfb-imaging). The spool stays; nothing here changes its code. Branch `multinode-4`, from main
`83652bae`. Engineering: the gate is identity, timing is reported and labelled; no novelty is claimed.

**Status, 2026-12-05: proposed (sections 0 to 2 written before any gate run).**

## 0. What is fixed before the code

- **The contract** (step 1's 0.3): `Executor.map(specs, source)` yields partials in plan order; the parent reduces and
  is the only MS writer; `run(spec)` never writes the MS, so a re-run is safe. The Dask executor submits `run` on each
  spec with `client.submit` and takes the futures' results in submission order, with at most `2 x data.processes`
  futures in flight, as the local pool and the spool do.
- **Probes (2026-12-05, PyPI, read only).** `distributed` 2026.11.0 and `dask` 2026.11.0 (pure Python wheels,
  cp314 fine); `dask-jobqueue` 0.9.0 (2024-08-22, still the latest). With distributed 2026.11.0, 0.9.0's `SLURMJob`
  and `PBSJob` build job scripts on Windows without a scheduler (probe in the session scratchpad: `--cpus-per-task`,
  `--mem`, `select=1:ncpus=..:mem=..` and a `job_script_prologue` come out as asked).
- **The GIL.** Step 1's 5.5 said the extension releases the GIL. An audit of `core/py/src` (every `#[pyfunction]`
  and method without `detach`) found seven bindings that run a kernel with the GIL held: `cal_parang_rotate`,
  `cal_kcross_solve`, `cal_xf_solve`, `cal_df_solve` (polarisation terms, which stage 1b's chain tasks can run in a
  worker), `cal_fluxscale_scale`, `cal_gain_apply_refant` and `cal_bandpass_fill_gaps`. The others are short
  (shapes, parsing, packing) or delegate to a helper that detaches (the wgridder wrappers). With one Dask thread
  per worker a held GIL stops the worker's event loop, so heartbeats to the scheduler stall for the kernel's
  length; on long kernels the scheduler would drop the worker (`worker-ttl`, 5 min by default).

## 1. Design

- `data.executor: dask` (`core_dask.py`); `distributed` is an optional dependency (`rang-core[dask]`;
  `rang-core[dask-hpc]` adds dask-jobqueue). Keys, all resource keys (they leave every stage hash alone):
  `dask_address` (a running scheduler, workers started by the user), `dask_cluster` (`local`, default:
  a `LocalCluster` of `data.processes` worker processes on 127.0.0.1; `slurm` or `pbs`: dask-jobqueue, one job per
  worker, `data.processes` jobs), `dask_threads` (rayon threads per worker; required for slurm and pbs),
  `dask_memory_gb`, `dask_walltime`, `dask_queue`, `dask_account`, `dask_directives`, `dask_prologue`,
  `dask_interface`, `dask_wait_s`.
- **One Dask thread x N rayon threads.** Every worker the executor starts runs `--nthreads 1` with
  `RAYON_NUM_THREADS` set (local: `dask_threads`, else `data.threads / processes`, as the local pool; jobqueue: the
  job's `dask_threads` cores, booked with `--cpus-per-task` or `ncpus`). Dask's memory manager (spill, pause,
  terminate) is switched off on them: the plan bounds a task's memory by `memory_limit_gb / processes`.
- **Builds.** As the spool: on connecting, the parent reads every worker's rang version and `_core` SHA-256
  (`client.run`) and refuses a mismatch; each task carries the parent's build and a later-joining worker of
  another build refuses it.
- **Failures.** No task retries (`retries=0`): a raising task raises in plan order after the earlier partials. A
  lost worker is Dask's: the scheduler re-runs its tasks elsewhere, and after `allowed-failures` (3) losses of the
  same task raises `KilledWorker`.
- **The GIL**: the seven bindings of 0 run their kernel under `detach`, as the rest of the extension does. No
  arithmetic changes.
- `rang-core dask script CONFIG [--scheduler ADDRESS] [--python PY]` prints the worker job script dask-jobqueue
  writes for a slurm or pbs configuration, so a user can read it before submitting.

## 2. The gate (written before any gate run)

**Oracle O:** origin/main `83652bae`'s Python at default `data` settings, with this branch's `_core` build copied
in (a detached worktree), as step 1's O. Harness: `tools/oracles/multinode/run.py` with `dask_arms.py`; criteria 1-5
of step 1's section 3 (every column's SHA-256 after each stage, flag versions, every `calibrate/` file except
`summary.json` byte for byte, cleaned summaries, exit 0). **No tolerance.**

| Case | Host | Arms against O |
| --- | --- | --- |
| F, the public fixture (`1672727931_sdp_l0_scan_9.ms`) | glacier (Windows) | `Dk2` LocalCluster 2 x 1 x 1; `Dk4T` 4 workers, `chunk_rows: 7`; `DkA2` `dask_address` with a scheduler and 2 workers (nannies) started by the harness; `DkKill` as `DkA2` without nannies and `chunk_rows: 7`, the worker running the first rang task of each stage killed |
| W, `w3.ms` (40,320 rows x 4,096 channels, 7.5 GB), the small cut | glacier | `D1`, `D2`, `D4`: LocalCluster of N workers x 1 Dask thread x 2 rayon threads, `memory_limit_gb: 2N` (step 1's section 4 plan) |

Plus the unit tests (`tests/test_dask.py`, Linux and Windows CI when `distributed` is installed): keys, threads per
worker, a refused build, Slurm and PBS job scripts generated by dask-jobqueue (no scheduler, nothing submitted),
`rang-core dask script`, flag tasks through a LocalCluster and through a scheduler address equal to inline, a raising
task in plan order, flag/calibrate/apply through two Dask workers equal to one process, and a GIL test on
`cal_parang_rotate`.

**Passes when** every arm meets criteria 1-5, each `DkKill` stage killed a worker, and the unit tests pass. The
GIL change is checked by the extension's own tests, the quick check's gain-hash gate, and O running on the branch's
build.

**Timing, labelled.** W's walls per stage at D1, D2, D4 on glacier, shared host (other jobs beside them; the lock's
state recorded), so provisional. `D8` would book the whole host and is not run. S(N) = t(D1) / t(DN). No claim is
made from them; strong scaling over 1-8 nodes needs a cluster allocation (ilifu or CHPC; owner) and stays open.

**What this cannot show.** No real Slurm or PBS cluster here: the jobqueue path is tested by its generated scripts
only (and by the container Slurm of [multinode-2.md](multinode-2.md) if time allows, section 3). One host: no
shared filesystem between nodes, no network between hosts.

## 3. Results

Not yet run.
