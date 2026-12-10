# What PGO fixes in calibrate, as a source change (issue #445)

2026-12-09, measured. Engineering change (AGENTS.md, Claims): a speed-up
that must not change results, checked by byte-identity on the dev fixtures
and timed on a small cut (dev-smoke calibrate, nash, shared host). No
scientific claim. Follows [lto-pgo.md](lto-pgo.md) (#421): PGO cut
dev-smoke calibrate CPU 12 % and dev-cal calibrate wall 3.7 %, flag and
image not moved, and cannot ship.

**Outcome:** the profile's main gain is one loop in the lsm predict
(`predict_block_recurrence`). The thin-LTO build keeps the recurrence's lane
arrays `zr`, `zi` in memory and stores them on every iteration, because the
segment tail indexes them with a run-time index; the PGO build keeps them in
registers. A tail with constant lane indices gives the thin build the same
loop: dev-smoke calibrate CPU -7 % (about 60 % of PGO's -12 %), every output
byte-identical. The second gain (`sumthreshold::box_filter_axis0_with`) is
left to issue #448.

## 1. Arms and method

Wheels as `tools/wheel/build.py` builds them (maturin 1.16.0, rustc 1.93.1,
`-C target-cpu=x86-64`, release profile: thin LTO, codegen-units 1), each in
its own uv venv (Python 3.12) on nash; scripts in
[`results/cal-layout/`](results/cal-layout/):

| Arm | Source | Build |
| --- | --- | --- |
| thin | main `effff6f4` | `build.py` |
| pgo | main `effff6f4` | thin LTO + `-Cprofile-generate`, trained on `tools/e2e/run.py --installed` (A1 small, 87.9 s instrumented), `llvm-profdata merge`, then `-Cprofile-use` (`arms.sh pgo`) |
| br1 | branch `cal-layout` `ee004770` | `build.py` |

Unlike #421's PGO arm this one is thin LTO + PGO (the arm #421 did not run):
it isolates the profile from fat LTO.

The workload is dev-smoke's calibrate stage alone: `tools/dev_bench.py
dev-smoke --stages flag --keep` once (thin), then per run a copy of the
flagged MS and `rang-core calibrate` with a fresh run directory,
`RAYON_NUM_THREADS=8`, `/usr/bin/time -v`, nice 19, ionice -c3, under
`heavy_lock.py run --slots 8 --mem 24` shared (`prof.sh`).

**perf is closed on nash** (`kernel.perf_event_paranoid = 4`, no sudo), so
there are no hardware counters (branch misses, i-cache, IPC) in this note.
Instead gperftools' `libprofiler` (`LD_PRELOAD`, `CPUPROFILE_FREQUENCY=200`,
SIGPROF on CPU time, all threads) gives per-function and per-instruction
sample counts, read with `google-pprof --text` and `--disasm`. Profiled runs
are not used as timings. valgrind (cachegrind's branch and cache
simulation) is installed but was not run.

## 2. Where the profile's time goes

Samples (200 Hz) of one profiled run per arm; self samples, cumulative in
parentheses:

| Function | thin | pgo | br1 |
| --- | ---: | ---: | ---: |
| all | 98,522 | 86,736 | 91,004 |
| predict recurrence loop (a rayon `bridge_producer_consumer::helper` with `predict_block_recurrence` inlined) | 34,196 (54,240) | 25,691 (45,643) | 25,656 (46,911) |
| libm `sin`/`cos`/`sincos` under it | about 19,000 | about 19,000 | about 20,000 |
| `sumthreshold::box_filter_axis0_with` | 7,654 | 4,478 | 7,404 |
| `sumthreshold::background_2d` (cumulative) | 11,257 | 7,177 | not read |

About 8,500 of PGO's 11,800 fewer samples are the predict loop's own
instructions and about 3,200 the box filter; the sine and cosine calls, the
reads, `memcpy` and the MS writes do not move.

**The predict loop.** `predict_block_recurrence` steps `LANES = 4` phasor
chains `zr[k], zi[k]` through each 64-channel segment, then adds the last
`(b - a) mod 4` channels with `zr[k]` for a run-time `k`. That variable
index forces both arrays into memory, and the thin build stores the lane
values back to the stack inside the hot loop (four `movlpd` and two `movapd`
to `rsp` per iteration of four channels, 74 instructions). The PGO build
unrolls the tail into lanes 0-2 with constant indices, so the chains stay in
registers and the loop is 64 instructions with no stack stores. On dev-smoke
(256 channels) the tail is always empty; it is the code shape, not the work,
that costs.

**The change** (`core/src/predict.rs`): the tail is `for k in 0..LANES { if
k < xs.len() { ... zr[k] ... } }`, which unrolls with constant indices.
Every visibility gets the same products and sums in the same order, so the
result is bit for bit the same. The branch profile shows the predict loop at
25,656 samples, PGO's 25,691.

**The box filter** (issue #448): PGO peels the first 8-lane block of
`lanes_slide` in the row loop and lays the scalar remainder out inline; the
thin build vectorises `lanes_drain` across blocks with shuffles. The calls
that take the time appear to have 8-15 lanes (one block plus a remainder);
this was read from the disassembly, not from the call shapes. The flag stage
did not move with PGO (#421), so the gain is specific to the shapes the
calibrate stage's flagging passes. No source change was made here.

## 3. Timings (cut timings, nash, shared host)

dev-smoke calibrate, CPU = user + system s, wall s:

thin against pgo, interleaved in one hold (thin, pgo, pgo, thin, thin, pgo):

| Arm | user (3 runs) | median user | wall (3 runs) | median wall |
| --- | --- | ---: | --- | ---: |
| thin | 661.2 / 661.3 / 660.7 | 661.2 | 175.5 / 172.4 / 172.7 | 172.7 |
| pgo | 579.0 / 581.7 / 580.7 | 580.7 (-12.2 %) | 163.6 / 160.5 / 161.4 | 161.4 (-6.5 %) |

thin against br1, first hold (br1, thin, thin, br1, br1, thin), with the two
dev-cal identity runs (16 slots) on the host at the same time:

| Arm | user (3 runs) | median user | wall (3 runs) | median wall |
| --- | --- | ---: | --- | ---: |
| thin | 663.1 / 665.3 / 667.7 | 665.3 | 190.2 / 187.7 / 177.3 | 187.7 |
| br1 | 614.8 / 614.7 / 617.7 | 614.8 (-7.6 %) | 198.4 / 200.3 / 175.0 | 198.4 |

Every br1 run used less CPU than every thin run; the wall times of that hold
are dominated by the concurrent dev-cal I/O and are not read. The re-time
alone: section 3a.

### 3a. Re-time, main against branch

A second hold after the identity runs (`retime.sh`: thin, br1, br1, thin,
thin, br1), no other job of this task on the host; nash's 1-minute load
before each run 7.6-18.8 from other users (`retime-load.txt`):

| Arm | user (3 runs) | user + system, median | wall (3 runs) | median wall |
| --- | --- | ---: | --- | ---: |
| thin (main) | 663.7 / 663.7 / 663.0 | 710.2 | 177.1 / 224.9 / 175.6 | 177.1 |
| br1 (branch) | 612.9 / 613.7 / 616.4 | 660.5 (-7.0 %) | 169.5 / 184.9 / 173.2 | 173.2 (-2.2 %) |

CPU: every branch run below every main run, in both holds; -7.0 % (user +
system) and -7.5 % (user). Wall: the median is 2.2 % lower but one run of
each arm took 185-225 s under the host's load, so the wall difference is
within the shared host's spread and is not claimed. The single dev_bench
runs (section 4) gave calibrate 183.8 s (main) and 167.1 s (branch). Peak
RSS 4.66 GB in every arm.

dev-cal has no predict (frozen MODEL_DATA) and was not timed against main
beyond the identity runs (1,033.0 and 1,041.5 s, single runs side by side in
the same hold): the change cannot reach it. PGO's dev-cal gain (#421, -3.7 %)
is therefore elsewhere; the box filter (#448) is a candidate, not checked.

## 4. Identity

- dev-cal (`tools/dev_bench.py`, `compare` of br1 against thin):
  `differences: []` over 211 stage files and 66 MS files
  (`bench/dev-cal-differences.txt`).
- dev-smoke, whole chain (`--expect` thin): 2 differences,
  `image/summary.json` and `selfcal/summary.json`; key by key they differ
  only in the venv paths, `gemclean_sha256`, wall seconds, time-stamped
  names (gain store, flag version, model, `reused_from`) and the raw hash of
  `image-report.json`, as in [cal-kernel-fast.md](cal-kernel-fast.md)
  section 4. Every flag, table, MS file and FITS image is equal.
- Calibration tables of every calibrate run in this note (thin, pgo, br1,
  profiled and plain) have the same SHA-256 (`profiles/*-tables.sha`).
- Locally (glacier): `python tools/check_all.py --quick` PASS, gain-hash gate
  PASS, output-hash gate PASS (win32-amd64, reference `079b840a`).

## 5. Decision

- **Merge the predict change**: byte-identical, dev-smoke calibrate CPU
  -7 % (cut timing, two holds, every run below every main run), about 60 %
  of thin + PGO's -12 %. No profile, no build change.
- **Thin + PGO** (not measured in #421): dev-smoke calibrate CPU -12.2 %,
  wall -6.5 %, the same as fat + PGO; PGO's case for shipping is unchanged
  (lto-pgo.md section 6) and now smaller by this change.
- **Box filter**: issue #448 (kind: speed, area: flagging, v0.7.0).
- Not done: hardware counters (perf is closed on nash; glacier is Windows);
  cachegrind's simulated branch and cache counts on A1 small.

## 6. Clean-up

nash: `llvm-tools` removed again from the 1.93.1 toolchain,
`~/Build/tmp/20261209-cal-layout` and the run root
`~/rang-data/outputs/20261209-cal-layout` deleted after reading; the
receipts kept are in [`results/cal-layout/`](results/cal-layout/).
