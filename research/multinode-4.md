# A Dask executor for the chunk tasks (multi-node stage 2, step 3)

Issue gijzelaerr/rang-core#4, the Dask part of stage 2 as the scoping note proposed it
([multi-node-scope.md](multi-node-scope.md) section 4): the same `ChunkSpec`s through `dask.distributed`, with
`executor: local|dask` and `dask.address` as QuartiCal has them, one Dask thread x N rayon threads per worker, Rust
kernels that release the GIL, and dask-jobqueue's `SLURMCluster` and `PBSCluster`. Step 1
([multinode-executor.md](multinode-executor.md)) ranked Dask third behind rang's own spool and Ray; the coordinator
asked for a Dask executor beside the spool all the same (brief of 2026-12-05), for sites and users that already run
Dask (QuartiCal, pfb-imaging). The spool stays; nothing here changes its code. Branch `multinode-4`, from main
`83652bae`. Engineering: the gate is identity, timing is reported and labelled; no novelty is claimed.

**Status, 2026-12-05: implemented and measured; the identity gate passes on F and W (sections 3.1, 3.4).** Sections 0 to
2 were committed in `418a9b7d` before any gate run.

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

Code: branch `multinode-4`, the gates ran on `84a0773c`-`143b49f8`'s package code (`143b49f8` changes tests, cargo
fmt and the harness only). Builds: glacier `_core.pyd` SHA-256 `f757e0dd…`, nash `_core.abi3.so` `082f0d1e…`, the same
build in O and in every arm (the harness checks it). Receipts: [results/multinode-4/](results/multinode-4/).

### 3.1 Identity on F (glacier, Windows)

Run `D:\rang\outputs\mn4-20261205-01`, harness `tools/oracles/multinode/run.py` with `dask_arms.py`, one shared lock
ticket of 5 slots. Every arm is bit-identical to O on criteria 1-5 (`verdict.json`: `"pass": true`, 123 files compared
per arm).

| Arm | Workers | flag / calibrate / apply, s | Result |
| --- | --- | --- | --- |
| O (main `83652bae`, defaults) | inline, 4 threads | 2.07 / 1.80 / 2.28 | reference |
| Dk2 | LocalCluster 2 x 1 x 1 | 6.08 / 6.23 / 5.22 | identical |
| Dk4T | LocalCluster 4 x 1 x 1, `chunk_rows: 7` (10 flag tasks) | 4.98 / 6.68 / 6.51 | identical |
| DkA2 | `dask_address`, scheduler and 2 workers with nannies | 6.02 / 5.73 / 4.64 | identical |
| DkKill | `dask_address`, 2 workers without nannies, `chunk_rows: 7` | 4.78 / 7.06 / 5.65 | identical |

- **Kill test.** In every DkKill stage the harness killed (`taskkill /F`) the worker that was running rang tasks
  (flag: 1 task; calibrate: 2 solves; apply: 2 row chunks). The scheduler removed it at once (closed stream, no
  lease to wait for, unlike the spool's 60 s), ran its tasks on the other worker, and the stage ended identical.
- The 3-4 s over O per stage on the fixture is starting the cluster (or connecting) and spawning worker processes
  on Windows; F's tasks run in under a second.

### 3.2 Unit tests and CI

- `tests/test_dask.py` on glacier: 11 passed, 1 skipped (the Slurm test: no Slurm on Windows). On nash with
  `test_chunk_tasks.py` and `test_spool.py`: 30 passed, 1 skipped.
- CI run 47522485322 (`tests`, push of `143b49f8`) green on Linux and Windows. On Linux, CI's one-node Slurm 23.11 ran
  `test_slurm_dask_workers_equal_one_process` for real (66.7 s): dask-jobqueue's `SLURMCluster` submitted two worker
  jobs per stage with `sbatch`, and flag, calibrate and apply equal one process. CI now installs the `dask-hpc`
  extra.
- Quick checks: glacier PASS (`20261205T103624Z-quick.log`, on the GIL build), nash PASS on `143b49f8`
  (`20261205T124951Z-quick.log`; a first nash check failed on cargo fmt and on `test_chunk_tasks.py`, which used
  `executor: dask` as its example of an unknown executor; both fixed in `143b49f8`).

### 3.3 SLURMCluster on two container nodes (nash)

`tools/oracles/multinode/dask_slurm_containers.sh`: multinode-2's rootless-podman Slurm 24.11 (controller `ctl` as
login node, nodes `n1`, `n2`, one CPU each, private podman network), the same Slurm test run inside `ctl` with its
temporary directory on the shared mount. Each stage's two worker jobs ran one on `n1` (10.89.78.11) and one on `n2`
(10.89.78.12), registered to the scheduler in the parent on `ctl` (10.89.78.10), and the three stages equal one
process (pytest PASSED, 8.4 s; cluster up in about 40 s). A first run with two CPUs per node put both jobs on `n1`
(kept, `slurm-run1-onenode`, also PASSED). Not a real site: one host, local disk, no InfiniBand, no PBS.

### 3.4 Case W, the small cut

**nash** (Linux, 36 cores, shared host: other jobs ran beside every point, so the timings are provisional). Run
`~/rang-data/outputs/20261205-multinode-4/W`, `w3.ms` copied into the run root first, each point a fresh copy, one after
another between 14:58 and 17:31 SAST under its own shared ticket (`2N + 1` slots, `16 + 3N` GB; O 4 slots), nice 19,
ionice idle, each stage one reading of `tools/oracles/nash/timed.py` (the LocalCluster's workers are children of the
stage, so their CPU is inside it). **D1, D2, D4 and D8 are bit-identical to O** (240 files each, `verdict.json`).

| Point | flag, s | calibrate, s | apply, s | total, s | CPU-s flag / calibrate / apply | foreign load, cores | peak RSS (largest process), GB |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| O (main, 4 threads) | 535.4 | 725.6 | 180.0 | 1440.9 | 1917 / 2177 / 196 | 11.8 / 10.8 / 15.6 | 2.7 / 3.3 / 6.9 |
| D1 | 966.4 | 1451.8 | 141.7 | 2559.9 | 1906 / 2520 / 210 | 13.9 / 3.7 / 6.9 | 0.6 / 0.7 / 1.1 |
| D2 | 522.8 | 786.0 | 118.7 | 1427.4 | 1925 / 2517 / 215 | 4.7 / 2.3 / 2.5 | 0.7 / 0.7 / 1.1 |
| D4 | 297.0 | 450.2 | 120.8 | 868.1 | 1897 / 2547 / 229 | 7.7 / 4.6 / 9.7 | 0.7 / 0.6 / 1.6 |
| D8 | 202.9 | 279.1 | 119.4 | 601.3 | 1920 / 2814 / 250 | 6.8 / 7.7 / 8.0 | 0.7 / 0.6 / 1.3 |

| N | S(N) flag | calibrate | apply | total | efficiency, total | spool S(N) total, step 1 (another day) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 1.85 | 1.85 | 1.19 | 1.79 | 0.90 | 1.90 |
| 4 | 3.25 | 3.23 | 1.17 | 2.95 | 0.74 | 3.05 |
| 8 | 4.76 | 5.20 | 1.19 | 4.26 | 0.53 | 4.67 |

Post hoc reading (one repeat per point, shared host; no claim):
- D1's 2,560 s is within 1 % of step 1's inline `I` (2,552 s) and spool `S1` (2,586 s) on the same plan: the Dask
  executor adds nothing measurable at one worker. Its CPU-seconds stay flat with N except calibrate at D8 (+12 %).
- Flag and calibrate scale as with the spool (5.2 at D8 for calibrate). Apply stays at about 120 s from D2 on: the
  parent is the single writer, and the partials (11 GB of output columns) now come over TCP from the workers instead
  of through files; S(N) for apply is 1.2 against the spool's 1.3-1.5.
- D8 against the spool's S8 (4.26 against 4.67) is within what one shared-host repeat on another day can show.

**glacier** (Windows, 16 threads, shared, provisional). Run `D:\rang\outputs\mn4-20261205-01`, `w3.ms` copied per arm
from `D:\rang\outputs\w3\data\w3.ms`, each arm its own shared ticket (O 5 slots, D1 3, D2 5). **D1 and D2 are
bit-identical to O** (240 files each). D4 was not obtained: its 9-slot, 28 GB ticket waited 1 h 25 min behind a full
lock (48 of 48 GB booked) and was withdrawn; nash's D4 and D8 stand in for it.

| Point | flag, s | calibrate, s | apply, s | total, s |
| --- | ---: | ---: | ---: | ---: |
| O (main, 4 threads) | 232.5 | 335.9 | 54.8 | 623.1 |
| D1 (1 worker x 2 rayon threads) | 386.9 | 574.2 | 54.4 | 1015.4 |
| D2 (2 x 2) | 211.5 | 334.8 | 48.3 | 594.6 |

S(2) = 1.83 flag, 1.72 calibrate, 1.13 apply, 1.71 total. Windows has no `wait4`, so CPU-seconds and peak RSS are
not recorded there.

### 3.5 GIL

`cal_parang_rotate` on 60,000 rows x 64 channels at one rayon thread (glacier): main's build held the GIL for the
whole kernel (longest gap another Python thread saw 0.070, 0.070, 0.077 s against kernel times 0.076, 0.076, 0.083 s);
the branch's build released it (0.007, 0.008, 0.010 s against 0.077, 0.098, 0.084 s). `test_the_polarisation_kernels_release_the_gil`
asserts the gap is under half the kernel time. The other six bindings use the same `detach`; they are not timed
separately. The gain-hash gate passes on the branch build (both quick checks).

### 3.6 Apptainer

`tools/apptainer/rang-core.def` (python:3.12-slim-bookworm, rang-core from PyPI or a given wheel, distributed and
dask-jobqueue, `%test` imports them): built on nash with `apptainer build --fakeroot` in 45.8 s, 107 MB, from
rang-core 0.5.0 on PyPI (which predates the Dask executor). The image was built, not run as a worker; the wheel path
(`--build-arg WHEEL=`) was not tried.

## 4. What this does not show, and what is open

- **Strong scaling over 1-8 real nodes** (#4's stage 2 gate) needs a cluster allocation (ilifu or CHPC; owner). Open.
- **PBS with Dask**: only the generated job script is tested. No PBS run (multinode-2's OpenPBS containers could host
  one; not done here).
- No shared filesystem between hosts, no InfiniBand, no site firewall: the Dask executor needs open TCP ports between
  the parent and the nodes, which the spool does not.
- Matched-accuracy comparisons against QuartiCal and `wsclean-mp` (#4) are not touched: the executor changes where
  tasks run, not what they compute.
- dask-jobqueue 0.9.0 (2024-08) works with distributed 2026.11.0 today; nothing guarantees it will with later
  releases (step 1's R4).
- The Apptainer image was built from rang-core 0.5.0 on PyPI, which has no Dask executor; an image of this branch
  needs a wheel of it (`--build-arg WHEEL=`), not tried.

## For the coordinator

- **Outcome:** `data.executor: dask` merged-ready: LocalCluster, `dask_address`, `dask_cluster: slurm | pbs`
  (dask-jobqueue), `rang-core dask script`. Identity holds with no tolerance on F (4 arms, glacier, worker killed per
  stage) and W (D1-D8 nash, D1-D2 glacier). SLURMCluster ran for real on CI's one-node Slurm and nash's two-node
  container Slurm.
- **GIL:** seven bindings held the GIL (polarisation solvers, fluxscale, apply_refant, fill_gaps); fixed. Step 1's 5.5
  sentence "the extension releases the GIL" was not true of them.
- **New optional dependencies:** `distributed` (extra `dask`), plus `dask-jobqueue` (extra `dask-hpc`); no hard
  dependency. CI installs `dask-hpc`.
- **Full local check** (`tools/check_all.py`) not run: the Rust change touches only bindings (GIL release), and the
  gain-hash gate passed in both quick checks. Left to the merge check.
- **Owner:** an ilifu or CHPC allocation for the 1-8 node strong-scaling point; whether the Dask executor is advertised
  beside the spool or kept as the secondary path (step 1 ranked it third).
