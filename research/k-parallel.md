# Calibrate terms limited to per-interval parallelism (k-parallel)

2026-12-07, measured. Engineering change (AGENTS.md, Claims): a speed-up
that must not change results. No scientific claim; byte-identity is the
validation. Follows [sd-parallel.md](sd-parallel.md), which made
`core/src/cal/delay_offset.rs` parallel over antennas inside a solution
interval and left `core/src/cal/delay.rs` (the plain K) parallel over
intervals only.

## 1. Where each calibrate term's kernel parallelises (read from the code, before any measurement)

| Term | Kernel | Parallel over |
| --- | --- | --- |
| K (calibrate's default, `kind: delay_and_offset`), selfcal Sd | `delay_offset.rs` | intervals, and antennas within an interval (sd-parallel) |
| K with `kind: "delay"` | `delay.rs` | intervals only (`solve_traced`, `delay_errors`); the FFT `initial_estimate` serial |
| G, Gsec, Gpol, B, F (gain solves) | `diag.rs` | intervals, and antennas within an interval from 2^16 cells (`PARALLEL_CELLS`, research/run-speed.md) |
| KCROSS, Xf | `crosshand.rs` | intervals only (one pass over the data) |
| Df | `leakage.rs` | (time bin, channel) jobs |

**`delay.rs` is not on the calibrate stage's path.** `rang-core calibrate`
builds its K terms in `core_pipeline.chain_terms` without a `kind` key, and
`cal_chain.run` then calls `cal_delay.gaincal(kind="delay_and_offset")`; the
configuration schema has no `kind` for a K term (`ALLOWED_TERM_KEYS`). The
plain K kernel is reached only through the Python API
(`rang.cal_delay.gaincal(..., kind="delay")`, `rang.cal_chain.primary(...,
k_kind="delay")`) and `tests/test_cal_delay.py`. Expected therefore, written
before any run: making `delay.rs` parallel inside an interval leaves every
dev-fixture hash and the calibrate stage wall of `dev-cal` and `dev-smoke`
unchanged (a null by construction, not a check of the change). Its identity
and its speed are measured by an added arm that calls
`cal_delay.gaincal(kind="delay")` directly (section 3).

## 2. Profile of the calibrate stage on main (measured 2026-12-07, nash)

Method: `research/results/k-parallel/profile.sh` runs `tools/dev_bench.py`
on nash for main (`26f1d0fb`) under `profile_terms.py`, which samples the
process tree's CPU seconds every 0.5 s and time-stamps each table as the
chain writes it under `run/calibrate/`, so each term's wall and mean cores
are read from the segment that ends with its table. With `SPY=1` the stage
runs under py-spy (10 Hz, idle frames, `--nonblocking`); its main-thread
samples are grouped by chain step and by leaf frame (`pyspy_split.py` and
the leaf table below). `dev-cal`, 8 threads (`RAYON_NUM_THREADS`), shared
8-slot holds, nice 19, ionice -c3, nash loaded (37-44 of 44 slots booked).

Two runs of main: `prof-cal-main` (calibrate 1,721.7 s; py-spy did not
attach, so unperturbed; its per-term walls reconstructed from the table
directories' times, `prof-cal-main.segments.json`) and `spy-cal-main`
(1,662 s, sampled). The two runs' `bench.json` hashes are equal
(`differences: []`, main against main).

Per term (`spy-cal-main`; the segment ends with the term's table, so
reading, pre-applying and writing are in it):

| Term | Wall (s) | CPU (s) | Mean cores (of 8) |
| --- | ---: | ---: | ---: |
| K (`delay_and_offset`) | 253 | 341 | 1.35 |
| G | 126 | 201 | 1.59 |
| B | 132 | 232 | 1.77 |
| Gsec | 53 | 91 | 1.74 |
| Asec + F | 338 | 1,201 | 3.55 |
| Gpol | 272 | 386 | 1.42 |
| KCROSS | 73 | 135 | 1.85 |
| Xf | 73 | 138 | 1.90 |
| Df | 334 | 510 | 1.53 |
| whole stage | 1,664 | 3,245 | 1.95 |

Where the main thread is (py-spy, 1,658 s of samples), by leaf frame:

| Leaf | s | What |
| ---: | ---: | --- |
| `core_ms.py:110` `read_rows` | 342 | MS reads of each solve's field (every term re-reads it) |
| `core_ms_write.py:403` `putcol` | 208 | MS writes (Asec's flags, extendflags, applycal) |
| `core_ms_write.py:448` `getcol` | 118 | reads of the write path |
| `core_flag.py:357` `flag_rows` | 115 | Asec's flagging kernel (Rust) |
| `cal_gain.py:816`, `cal_pol.py:597` | 173 | `weights = np.where(sigma > 0, 1 / sigma**2, 0)` on SIGMA broadcast over channels (pre-applied solves) |
| `cal_gain.py:600` `row_weights` | 86 | solution-time row weights (numpy) |
| `cal_chunks.py:489-530` `_load_averaged` | ~200 | Df's unpolarised-gauge averages (`np.add.reduceat`, numpy) |
| `core_ms.py:96` `getcol` | 45 | |
| `cal_apply.py:223` `cal_apply` | 42 | pre-apply kernel (Rust) |
| `cal_chunks.py:427` `accumulate` | 37 | time-average kernel (Rust) |
| every solve kernel (`ext.cal_*`) | ~50 | K, G, B, F, Gpol, KCROSS, Xf, Df kernels together |

`dev-smoke` (`spy-smoke-main`, `--stages flag calibrate`, 8 threads;
calibrate 212 s, 729 CPU-s): K's segment 91 s at 5.0 cores (it holds the
lsm predict of the calibrator model before K), G, B, Gsec 7 s each, Asec +
F 60 s at 3.0 cores, Gpol 13 s, KCROSS and Xf 5 s each, Df 16 s, the
solves at 1.5-1.9 cores. A first `dev-smoke` profile was stopped in its
queue (its profiler marked the stage's exit wrongly, since `/usr/bin/time
-o` creates its file at the start, and py-spy did not follow the stage
through `/usr/bin/time`; both fixed, `profile_terms.py` and `profile.sh`);
the first `dev-cal` profile ran with the same two defects, so its per-term
walls are reconstructed from the tables' directory times.

**Reading.** The solve kernels take about 50 s of the 1,664 s stage (3 %):
none of K, G, B, Gpol, KCROSS, Xf or Df is limited by its kernel's
parallelism, so the sd-parallel pattern in `leakage.rs`, `crosshand.rs` or
`diag.rs` could move the stage by at most about 3 %, and is not built. The
1.4-2 cores per term are MS I/O (about 670 s of main thread: reads,
writes, at ionice -c3 on a loaded host) and single-threaded numpy on the
whole field (about 460 s: the SIGMA weights, `row_weights`, Df's gauge
averages). The byte-identical target in this task's lane is the SIGMA
weights (173 s, section 4); `row_weights` is already changed on branch
`selfcal-fastest` (same file), and Df's gauge averages sum in numpy's
reduction order, so a rewrite is not byte-identical by construction (a
follow-up, with a bit-compare test). MS I/O is out of scope.

Dated 2026-12-07, after this profile: a Python change on the calibrate path
makes `dev-cal` and `dev-smoke` identity a real check of it (section 1's
null by construction holds only for `delay.rs`).

## 3. Plan

1. `delay.rs`: the sd-parallel pattern. `accumulate` one rayon task per
   antenna over that antenna's rows in `cells` order (both sides of an
   autocorrelation in one entry, the `p` side first), the serial loop kept
   for one thread; `delay_errors` per-cell, per-hand terms in parallel
   chunks, then main's sums in main's order, with main's expressions
   (`w * x * x * v.norm2()`) unchanged. `initial_estimate`, `mid_frequency`
   and `Settings` untouched (`delay_offset.rs` imports them). Unit tests:
   main's `accumulate` and `delay_errors` verbatim in the tests, the parallel
   paths against them bit for bit at 1, 2, 4 and 8 threads, and whole
   `Solution`s at 1, 2, 4 and 8 threads.
2. Any other term section 2 shows on few cores in its kernel: the same
   pattern, the same kind of tests. (Section 2: none; the SIGMA weights
   instead, section 4.)
3. Measure: `dev-cal` and `dev-smoke` main against branch,
   `differences: []` and the calibrate stage wall (a cut timing, two runs per
   arm); and the added `kind="delay"` arm on `dev-cal`'s MS: solutions
   bit-identical, kernel wall main against branch.

## 4. Changes

1. **`delay.rs`** (plain K): section 3 item 1, as planned. `Interval` keeps
   per antenna the ranges of `cells` of its rows (`ant_rows`); `accumulate`
   runs one rayon task per antenna over them (each cell's residual computed
   once per side), and the serial loop with one thread in the pool;
   `delay_errors` computes `(w |V - v|^2, w x^2 |v|^2)` per cell and hand in
   chunks of 2^14 cells in parallel and folds them serially in groups of
   2^20 cells in main's order. Tests (`cal::delay::tests`): main's
   `accumulate` and `delay_errors` as of 26f1d0fb verbatim in the tests;
   the parallel paths against them bit for bit at 1, 2, 4 and 8 threads on a
   sim with 13 antennas (one dead), 3 time bins, 2 frequency bins,
   autocorrelations, 10 % flagged cells and 5 % zero weights; whole
   `Solution`s (delays, gains, both flag sets, iterations, fraction) equal at
   1, 2, 4 and 8 threads with and without the estimate and the referencing.
2. **SIGMA weights** (`cal_gain.sigma_weights`, used by `cal_gain._Field`
   and `cal_pol._PolField`): with pre-applied tables a solve's weights are
   `1/SIGMA^2`; main broadcast a per-row SIGMA (rows, correlations) over the
   channels and evaluated `np.where(sigma > 0, 1 / sigma**2, 0)` per
   channel in float64. The helper evaluates the same expression once per
   row and copies the float32 result to every channel: element-wise, so the
   same bytes by construction. Test
   (`test_sigma_weights_are_main_byte_for_byte`): main's expression verbatim
   against the helper, per-row and per-channel SIGMA, with 0, negative, NaN,
   ±inf, subnormal and overflowing values: equal bytes, dtype, shape,
   C-contiguous and writable. 20,000 rows × 1,024 channels on glacier:
   0.47 -> 0.10 s.

Not changed: `row_weights` (86 s; branch `selfcal-fastest` changes it),
Df's gauge averages in `cal_chunks._load_averaged` (about 200 s; numpy's
reduction order, not byte-identical by construction; a follow-up with a
bit-compare test), the MS reads and writes (about 670 s).

## 5. Results (2026-12-07, nash)

Builds ([results/sd-parallel/build.sh](results/sd-parallel/build.sh), each in a shared
6-slot hold): main `26f1d0fb` (398 s), branch `3be25c4a` (`delay.rs`, 406
s), branch `65908fd7` (`delay.rs` and the SIGMA weights; Rust unchanged,
the same extension bytes as `3be25c4a`). Receipts in
[results/k-parallel/runs/](results/k-parallel/runs/) (`bench.json` per run,
`*.profile.json.gz` with the per-term segments and CPU samples,
`*.pyspy.txt.gz`, `kdelay-*.json` and `*.time`, the chain logs).

### 5.1 Identity

| Check | Arms | Result |
| --- | --- | --- |
| unit tests | `delay.rs` parallel against main's verbatim code, 1/2/4/8 threads; `sigma_weights` against main's expression | bit-identical |
| gain-hash gate, `check_all --quick` | branch (glacier) | PASS (514 passed, 26 skipped) |
| `dev-cal` (calibrate, K on every calibrator) | main against main (`prof-cal-main`, `spy-cal-main`) | `differences: []` |
| `dev-cal` | branch run 1 against main run 1, branch run 2 against main run 2 | `differences: []` (300 files) |
| `dev-smoke` (flag, calibrate, apply, image, selfcal) | branch against main, runs 1 and 2 | equal but 5 JSON reports (`image/summary.json`, three `image-report.json`, `selfcal/summary.json`), which differ only in venv and output paths, the GeMClean binary's SHA-256, timers and heap/RSS byte counts (read with `diff`), as in sd-parallel |
| `kind="delay"` arm (`kdelay_arm.py`: `cal_delay.gaincal(kind="delay")`, field 0 of dev-cal's MS read only, solint inf, every sample: 2 intervals) | main ×2, branch ×2 | solution arrays, iterations, converged fraction and table columns: equal SHA-256 in all four |

### 5.2 Timing (cut timings, nash shared, 8 threads in 8-slot holds, nice 19, ionice -c3, 37-44 of 44 slots booked; single runs per row)

| Run | main (s) | branch (s) | branch / main |
| --- | ---: | ---: | ---: |
| `dev-cal` calibrate, run 1 | 1,721.7 | 1,493.4 | 0.87 |
| `dev-cal` calibrate, run 2 | 1,863.0 | 1,510.7 | 0.81 |
| `dev-cal` calibrate, main under py-spy (`spy-cal-main`) | 1,665.0 | | |
| `dev-smoke` calibrate, run 1 | 218.9 | 208.3 | |
| `dev-smoke` calibrate, run 2 | 214.5 | 252.9 | |
| `kind="delay"` kernel (`cal_delay_solve`), run 1 / 2 | 1,282 / 1,134 | 584 / 583 | 0.48 |
| `kind="delay"` whole `gaincal` (with the read), run 1 / 2 | 1,514 / 1,339 | 788 / 773 | 0.55 |
| `kind="delay"` process CPU use | 176 / 179 % | 584 / 594 % | |

Per term on `dev-cal` (wall s, segment ending with the term's table; main
`cal-main-2` against branch `cal-branch-1` / `cal-branch-2`): G 163 ->
104 / 103, B 195 -> 109 / 105, Gsec 62 -> 43 / 42, Asec + F 349 -> 319 /
317, Gpol 292 -> 248 / 280, KCROSS 78 -> 59 / 59, Xf 70 -> 58 / 55, Df 352
-> 299 / 299, K 291 -> 248 / 242 (K has no pre-applied table, so neither
change runs in it; its 291 s is main's run-2 spread: run 1 252 s).

Reading: on `dev-cal` the calibrate stage went from 1,665-1,863 s (three
main runs, one of them sampled by py-spy) to 1,493-1,511 s (two branch
runs). The profile bounds the change at the 173 s of SIGMA weights, about
10 % of the stage: against the fastest main run the branch saves 154-172 s,
and the per-term walls of the terms with a pre-apply move by about 160 s
in total. Read it as about 10 %; the larger gap to main's run 2 (1,863 s)
is the shared host's spread (K, which neither change touches, took 291 s
there and 252 s in run 1). On `dev-smoke` (256 channels) the
change is inside the run-to-run spread (run 2's branch includes about 50 s
of zero-CPU stalls writing F's table). The plain K's kernel is 2.1 × faster
at 8 threads on 2 intervals (CPU 1.8 -> 5.9 cores), with no pipeline effect
(section 1). Its CPU went up with it: about 4,600 CPU-s against 2,400-2,700
for main (elapsed × CPU use), the cost of computing every residual twice.
Peak RSS of the `kind="delay"` arm 56.1 GB in both arms
(booked 40 GB in the first main run, 60 GB after).

### 5.3 Known limitation (not measured)

The `kind="delay"` timing is the best case for the change: 2 intervals at 8
threads. With as many intervals as threads, the pool is already full from
the per-interval parallelism and the per-antenna split only adds the second
residual per cell, so the plain K can then be slower than main's; with one
thread it runs main's serial loop (as `delay_offset.rs`, sd-parallel
section 3.4). Not measured here.

### 5.4 For the coordinator

- The calibrate stage is not kernel-bound: on `dev-cal` the solve kernels
  are about 3 % of the main thread. The next byte-identical wins are
  outside this task's lane: MS reads (342 s of `read_rows`: every term
  re-reads its field) and writes (208 s), Df's gauge averages (about 200 s
  of numpy `reduceat`), `row_weights` (86 s; `selfcal-fastest`).
- `delay.rs`'s speed-up reaches only API users of `kind="delay"`.
- Merge: `sigma_weights` is inserted just above `row_weights` in
  `cal_gain.py`, which `selfcal-fastest` changes; the two are not measured
  together, so whichever merges second reruns `dev-cal` main against the
  merge (`differences: []`). Quick check PASS on the branch; the full
  `check_all.py` is left to the merge check. STATE.md's "delay.rs (plain K)
  still parallel per interval only" goes stale with this merge.
