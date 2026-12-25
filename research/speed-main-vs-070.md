# Current main against v0.7.0 on #430's R0s row (speed-main-vs-070)

Proposed 2026-12-25, before any timed run. **A speed measurement, with no science claim.** Step 2 block,
first item. Code: [results/speed-main-vs-070/speed.py](results/speed-main-vs-070/speed.py). Run root:
`nash:~/rang-data/outputs/20261225-chain/speed/`.

## Question

How do current main and the v0.7.0 release compare in wall time, CPU time and peak memory on R0s
(`snel selfcal`, `rang-selfcal-r0s.yaml`, as in [caracal-compare-430.md](caracal-compare-430.md) and
[cpu-attribution-430.md](cpu-attribution-430.md))? Are their outputs byte-identical? If they are not,
how large is the difference?

## Arms

| Arm | Commit | Build |
| --- | --- | --- |
| V | the `v0.7.0` tag, `3e354051` | its own `tools/wheel/build.py` on nash |
| M | main `fdd42285` (pinned 2026-12-25 before any timed run, on the coordinator's word, for this job and the -fast-subminor job alike; `main-at-start.json` records it and origin/main at build time) | its own `tools/wheel/build.py` on nash |

- **Same route for both.** Each wheel is built on nash from a detached tree of its commit, with that
  commit's `tools/wheel/build.py`, at the distributable baseline (`target-cpu=x86-64`, run-time
  dispatch), as the CI wheels are built. Neither the PyPI wheel nor a CI wheel is used, so that build
  provenance cannot differ between the arms.
- **Same Python environment.** Each venv uses uv's Python 3.12 with cpu-430's pins (numpy 2.5.5,
  astropy 8.0.3, scipy 1.18.1, python-casacore 3.8.1, pyyaml 6.0.5). Each venv's `BUILD` records the
  wheel and `.so` SHA-256, `simd_dispatch()` and `uv pip freeze`.

## Method

The method is amendment 14's fair cost rerun, as cpu-430 ran it.

- **Input.** `20261221-fair-430/K/target-flagged.ms` is copied with `cp -a` into the run root. Its tree
  SHA-256 must equal amendment 14's `input-check.json`. If it does not, nothing runs.
- **Staging, for every run.** Make a real copy, add the held-out flags (`heldout.py`) and `sync`. Read
  the MS and the arm's venv in full under the run's mask, then start the clock. One run MS exists at a
  time, and it is deleted after its run.
- **Cores.** nash, node 1's 16 cores (5, 7, … 35), `numactl --membind=1`, 16 threads (cpu-430's
  `r-cpu.sh` with N = 16), nice 19, ionice -c3.
- **Hold.** One exclusive `heavy_lock.py run --` hold per run.
- **Measurement.** cpu-430's `sampler.py`, pinned to core 0, gives wall, CPU (user + sys) and peak RSS.
- **Validity.** The mean neighbour load must be at most 4 cores. An invalid run is kept and repeated, at
  most three tries.
- **CPU (added 2026-12-25 before any timed run, at the coordinator's request).** The sampler's `cpu_s`
  is the process tree's user + sys, children included. It is quoted with wall and peak RSS. Per-stage
  CPU comes from cpu-430's `attrib.py` on the same samples (`stage_cpu_s`), with medians and M/V in
  `compare.json`. No trace variables are set, so attrib's split is the one available without them.
- **Rounds.** Three pairs, interleaved: V M / M V / V M (`V-r1 M-r1 M-r2 V-r2 V-r3 M-r3`).
- **Quoted figures.** Each arm's median and range of wall, CPU and peak RSS, and M/V of the medians and
  per round.
- **Outputs.** SHA-256 of every product under `selfcal/selfcal` except logs and JSON reports, which
  carry times and paths: all FITS of the three images and the gain stores.
  - The two arms are byte-identical if round 1's hash maps are equal. Each arm must also be identical
    to itself across its three rounds.
  - If any file differs, `speed.py compare` gives the size of each difference: whether the data
    differ, or only header keys; the maximum and rms of M − V; the maximum over V's peak; and the
    number of pixels that differ. For the final image it adds `imgdiff.py`'s restored-difference rms
    over the residual rms. These figures are reported as they are. No bound applies, and nothing
    passes or fails on them.
- **Watchdog (added 2026-12-25 before any timed run, after the coordinator's warning about PR 650's
  table-write hang in processes forked after rayon's pool started).** `watchdog.sh` runs beside every
  run. After 2,400 s, about 1.5 times R0s's 16-core wall, it checks once a minute. If the run's
  processes used under 0.1 core over the minute, it writes each thread's state and wait channel to
  `hang.txt` and stops the run. py-spy cannot attach on nash (`ptrace_scope` 1). A stopped run is
  reported as the suspected hang and is not repeated. The harness itself does not fork into snelkat:
  `sampler.py` starts the run with `subprocess.Popen` (fork and exec), and fair.py uses threads only
  for hashing.
- **Trial.** Before the timed runs, `smoke-V` and `smoke-M` run through the whole harness on #65's
  300 s cut (`fair.SMOKE`, copied), including hashing, comparison and the table. Nothing is read from
  the trial.

## What it decides

Nothing beyond the measurement. It is a timing on a fixed input. Any speed claim that follows names this
note, the host and the commits.

## Result (2026-12-25, nash, measured)

The runs went in order V-r1, M-r1, M-r2, V-r2, V-r3, M-r3, all exclusive and all valid. Neighbour load averaged
0.28-0.29 cores (p95 0.64-0.66).

- V: v0.7.0, `3e354051`
- M: main, `fdd42285`

Each run is UHF R0s at N=16 on node 1 (cores 5-35, membind 1).

| Measure | V (r1, r2, r3) | M (r1, r2, r3) | M/V of medians | M/V per round |
| --- | --- | --- | ---: | --- |
| Wall (s) | 1,504.8, 1,507.3, 1,510.4 | 1,305.3, 1,297.6, 1,303.6 | **0.865** | 0.867, 0.861, 0.863 |
| Process-tree CPU (s, user+sys, children) | 15,502.7, 15,534.3, 15,533.8 | 13,705.2, 13,699.9, 13,759.2 | **0.882** | 0.884, 0.882, 0.886 |
| Peak RSS (GB) | 29.66, 28.74, 28.67 | 29.17, 29.16, 29.21 | 1.015 | 0.984, 1.014, 1.019 |

CPU by stage (medians) comes from `attrib.py`. It is the stage split only: these runs had no trace
variables, so GeMClean's image is unsplit.

| Stage | V | M | M/V |
| --- | ---: | ---: | ---: |
| gemclean: image (unsplit) | 11,862.2 | 10,801.7 | 0.911 |
| selfcal: calibration (other) | 3,647.0 | 2,880.5 | 0.790 |
| selfcal: finish | 18.6 | 19.0 | 1.02 |
| selfcal: waits for gemclean | 3.7 | 3.6 | 0.97 |

- **Byte-identity:** all 144 hashed products (every non-log, non-JSON file under `selfcal/selfcal`) are
  byte-identical between the arms, and within each arm across its three rounds. There is no difference to size.
- **System CPU:** user CPU went from about 14,770 s to 13,155 s, and system CPU from about 758 s to 566 s.
- **Shared jobs in the gaps:** some shared jobs ran between timed runs, never during one, because heavy_lock
  drains shared holds before it grants the exclusive lock. They are listed with their times in
  `receipts/gap-jobs.txt`.
- **Run root:** `nash:~/rang-data/outputs/20261225-chain/speed` (40 G).
- **Receipts:** `results/speed-main-vs-070/receipts/` holds the six result.json files, compare.json and the input
  check.
