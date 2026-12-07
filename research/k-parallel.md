# Calibrate terms limited to per-interval parallelism (k-parallel)

2026-12-07, in progress. Engineering change (AGENTS.md, Claims): a speed-up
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
