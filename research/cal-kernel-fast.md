# Calibration kernels on the parallel hands (cal-kernel-fast, #414)

2026-12-09. Engineering change (AGENTS.md, Claims): a speed-up that must not
change results, checked by byte-identity, timed on cuts. No scientific claim.
Issue #414 (from Antigravity's review, `outputs/agent-mail/from-antigravity.md`
idea 6) proposed (1) dropping the 2x2 arithmetic with the literal zeros and
ones of `diag(g)` and `IDENTITY` in `delay_offset.rs`, `diag.rs` and
`diag_dd.rs`, bit-identical, and (2) a segmented phasor recurrence and SIMD,
within 1e-12 of the gains. The brief: measure first; step 2 only if step 1
leaves the solve a large share of its stage.

## 1. Where the solve time is (measured before any code change)

Main `69780a98`, nash, venv `venv-base`, every job a shared heavy_lock hold
(nice 19, ionice -c3) on a host shared with other agents' jobs; single runs.
Run root `nash:~/rang-data/outputs/20261209-cal-kernel-fast`, scripts
[`results/cal-kernel-fast/measure.sh`](results/cal-kernel-fast/measure.sh)
and [`profile.py`](results/cal-kernel-fast/profile.py) (selfcal-fastest's
timers plus the kept-state kernel entry points).

Results: section 4.

## 2. Step 1: parallel-hand kernels (implemented)

Only correlations 0 and 3 of the data, weights, model, residual and
operators reach the sums: QuartiCal's `delay_and_offset`, `diag_complex` and
`phase` kernels zero the cross-hand residual before `J^H r`. The 2x2 sweep
still computed all four correlations of `rop_pq = diag(g_q) M^H`,
`v_pq = (I^H diag(g_p)) rop_pq^H`, the residual (with a square root and a
division per correlation for `phase` and `delay_and_offset`), `rop_qp` and the
`I rop`, `1/|.|^2` and `I (res rop)` products of `elem`.

`cell_terms_par` (`delay_offset.rs`) and `par_cell`, `par_elem_complex`,
`par_elem_phase` (`diag.rs`) compute per hand `rop_pq = g_q conj(M)`,
`v_pq = g_p conj(rop_pq)`, `rop_qp = g_p M` and the residual and `elem`
terms by the same operations in the same order, with the products by a
literal 0 and 1 removed (no contraction, no reassociation). The sums are
added in the unchanged order of each path (serial, blocked, per antenna).

Why the bits are the same, and when the 2x2 kernels still run:

- `1 * x` is `x` exactly, and `x + 0 * y` is `x` for finite `y` up to the
  sign of a zero. A zero's sign never reaches a sum: every `jhj` and `jhr`
  starts at `+0`, and `+0 + -0` is `+0`. The only divisions are by squared
  magnitudes (`1/|v|^2`, `|v|^2/|d|^2`), which have no sign.
- `0 * y` is NaN when `y` is not finite. The 2x2 kernels let a non-finite
  cross-hand model value, a non-finite gain of the other hand, or an
  overflowing cross-hand product spread into the kept hand that way. So the
  parallel-hand kernels run only when every data, weight and model value is
  finite (a scalar model within `f32`'s range; one parallel scan per solve,
  `inputs_bounded`) and every gain of the interval has
  `1e-20 <= |g|^2 <= 1e20` (checked per accumulation, `gain_bounded`; the
  `delay_and_offset` and `phase` gains are `exp(i phi)`). Under these bounds
  every dropped cross-hand product stays below about 1e260 and every dropped
  `1/|g m|^2` is finite. Otherwise the unchanged 2x2 code runs, NaNs
  included. Python's `finite_cells` (`cal_gain.py`) replaces every
  non-finite data, model and weight value with zero and flags the cell before
  any of these solves, so `inputs_bounded` holds on every solve the pipeline
  makes; the fall-back is for direct callers of the core.

Not changed: `diag_dd.rs` (the direction-dependent term runs only in the DD
oracle tools, `tools/oracles/dd*`, never in a pipeline stage, so no fixture
or gate would time or exercise a change; left for when DD solves enter a
stage), `diag_stream.rs` (the streamed gaincal and Sp/Sa solve for an
interval that does not fit `data.memory_limit_gb`, `cal_stream.py`; it keeps
the 2x2 `accumulate_cells`), `delay.rs` (`kind: delay`) and the error terms
(already per hand).

Identity evidence (criterion written before measuring: byte-identity; any
difference is a bug):

- Unit tests against main's verbatim 2x2 arithmetic
  (`accumulate_main` in `delay_offset.rs`, `accumulate_cells` in `diag.rs`,
  both unchanged), bit for bit in every `jhj` and `jhr`:
  `parallel_hand_kernels_are_the_two_by_two_ones` in both modules (stored and
  scalar models; exact and negative zeros, `f32` subnormals and -3e37 in
  every correlation; zero cross-hand models; autocorrelation cells; unit and
  random-amplitude gains, `exp(+-4)`; both `diag` kinds; serial, blocked and
  per-antenna paths, 1-8 threads) and
  `unbounded_values_take_the_two_by_two_kernels` (NaN, infinite, 1e11 and
  1e-11 gains, a NaN cross-hand model, a 1e39 scalar model: the 2x2 kernels
  run and give main's sums, NaNs included). The existing
  `parallel_accumulate_is_main_bit_for_bit` now runs the parallel-hand path
  against `accumulate_main`.
- Gain-hash gate, output-hash gate (215 hashes, A1 small, flag to one
  selfcal round) and dev_bench `--expect` on dev-smoke and dev-cal: section 4.

## 3. Kernel micro-timing (a cut timing)

`time_parallel_hands` (`delay_offset.rs`, `#[ignore]`): one interval of 64
antennas (2,016 baselines) and 256 channels, 516,096 cells, unit-modulus
gains; seconds per accumulation, glacier (Windows, release build) in a shared
8-slot hold, warm, 20 (serial) and 50 (8 threads) repetitions:

| Path | 2x2 | parallel hands | |
| --- | ---: | ---: | ---: |
| serial (`accumulate_serial`) | 0.0232 | 0.0210 | 0.91x |
| 8 threads (`accumulate_blocked`) | 0.0059 | 0.0049 | 0.83x |

A first, unwarmed run with 5 and 20 repetitions gave 0.0242 -> 0.0255 and
0.0113 -> 0.0061 s (0.54x): on a shared host the micro-timing does not
resolve the effect; the cut's kernel timers (section 4, 0.74x) are the
figure to use. Either way it is far from the 2.5-4x estimated in #414. A
likely reason, not measured: the compiler may already fold the exact
`1 * x` products, and the per-cell work left is the parallel hands' own
divisions and square roots, the loads, and the per-antenna summation of the
terms, which this change does not touch.

## 4. Measurements (2026-12-09, nash)

Base `69780a98` (main) against branch `93564985`, venvs built from each
worktree on nash (`venv-base`, `venv-branch`), single runs; dev fixtures at 8
threads in shared 8-slot holds, the cut at 16 threads in shared 16-slot
holds (not pinned). The two cut runs overlapped by 7 minutes (base
16:15-16:38, branch 16:31-17:00 SAST; load average 6-20). These are cut
timings on a shared host. Receipts in
[`results/cal-kernel-fast/runs/`](results/cal-kernel-fast/runs/) (bench.json
of every arm, calibrate logs, the cut's `profile.json`, `time.txt`,
`selfcal.sha`, `ms.sha`).

**Share of the solve kernels before the change (base):**

| Run | Stage wall | Kernels this change touches | Share |
| --- | ---: | ---: | ---: |
| dev-cal calibrate | 1,184.2 s | K 2.6 + G 0.0 + B 3.0 + Gsec 0.0 = 5.6 s | 0.5 % |
| dev-smoke calibrate | 189.6 s | K 0.6 + G 0.0 + B 0.4 + Gsec 0.0 = 1.0 s | 0.5 % |
| #65's cut, selfcal, one round of arm R | 1,377.8 s | Sd kernel (`trace_kept` 85.9 + `solve_kept` 75.7) = 161.6 s | 11.7 % |

On dev-cal every solve together is 120.8 s (10 %), but 112.2 s of it is
Asec's, which is an applycal and flag pass (`cal_chain`'s `kind == "A"`), not
a gain solver; Df's 2.7 s is `leakage.rs`. K is `delay_and_offset`
(`cal_chain`'s default `kind`); G, Gsec and B go through `cal_gain.solve`,
that is `diag::solve` (`diag_complex`). #312's split is read 250, prepare
551, solve 121, write 51 s: the calibrate stage is reads and Python
preparation. On the cut the Sd solve (`solve_field`) is 397 s, of which the
loads 228 s (predict 113 s) and the kernel 162 s; the images take 713 s and
the apply 168 s.

**Identity (branch against base):**

- dev-cal: `differences: []` over 211 stage files and 66 MS files
  (`tools/dev_bench.py`'s `compare`; the branch arm started before the base
  arm's bench.json existed, so the comparison was run afterwards,
  `runs/dev-cal-branch/differences.txt`).
- dev-smoke: dev_bench lists 2 differences, `image/summary.json` and
  `selfcal/summary.json`; key by key they differ only in the venv and run
  paths, the GeMClean extension's SHA-256 and the hash of
  `image-report.json` (memory telemetry, different between any two runs).
  Every flag, table, MS file and FITS image is equal.
- #65's cut: every file of the applied MS equal (79 of 79, `ms.sha`);
  of the 93 selfcal outputs the gain store, every FITS image, mask and model
  equal; the 7 that differ are the receipt, the two `gemclean.log`, the two
  `image-report.json`, `summary.json` and `state.json` (timestamps, paths,
  wall seconds, the extension hash; checked key by key for `summary.json`).
- Locally (glacier): `python tools/check_all.py --quick` PASS, gain-hash gate
  PASS, output-hash gate PASS (215 hashes, reference `079b840a`).

**Timings, base -> branch (cut timings, single runs):**

| Run | Piece | Base (s) | Branch (s) | |
| --- | --- | ---: | ---: | ---: |
| #65's cut | Sd kernel, pass 1 (`trace_kept`) | 85.9 | 58.8 | 0.68x |
| #65's cut | Sd kernel, pass 2 (`solve_kept`, 2 chunks) | 75.7 | 60.2 | 0.80x |
| #65's cut | Sd kernel, both | 161.6 | 119.0 | 0.74x |
| #65's cut | `cal_delay.solve` (kernel and its Python) | 164.5 | 121.9 | 0.74x |
| #65's cut | Sd solve (`solve_field`, loads included) | 397.0 | 349.8 | 0.88x |
| #65's cut | selfcal stage | 1,377.8 | 1,295.2 | 0.94x |
| dev-cal | K + B solve | 5.6 | 4.3 | at 0.1 s resolution, single runs: no measurable change |
| dev-cal | calibrate stage | 1,184.2 | 1,180.1 | within spread |
| dev-smoke | calibrate; selfcal | 189.6; 94.9 | 183.1; 96.5 | within spread |

The kernel's 42.6 s saving is the measured part. The stage's 82.6 s is not
a claim: about 40 s of it is in code this change does not touch (the apply's
column reads and writes 121 -> 97 s, the column add 6.3 -> 0.0 s; the rest
is spread over the loads and images), host spread on a shared host with
overlapping arms. Pass 1 at 0.68x and pass 2 at 0.80x on the same kernel
show that spread too. The kernel ran on 13.8-13.9 of
16 cores in both arms. Peak RSS 30.4 GB in both.

## 5. Step 2 (segmented phasor recurrence, SIMD): not done

After step 1 the Sd kernel is 119 s of the cut's 1,295 s selfcal (9.2 %) and
the calibrate kernels this change touches 0.4 % of dev-cal's calibrate, so
step 2's own condition (solve a large share after step 1) does not hold.
Its first half would not pay even inside the kernel: `param_to_gain` runs per
(channel, antenna) per iteration, 1,024 x 63 = 64,512 `sin_cos` pairs per
interval-iteration on the cut, against about 2.2e8 cells (220,000 rows x
1,024 channels) whose terms the same iteration computes, a ratio of about
1 to 3,400; at tens of nanoseconds per pair that is a few milliseconds of an
iteration that takes about a second. SIMD over channels without
reassociation would keep the bits, but the micro-timing (section 3) shows the
per-cell arithmetic is no longer what bounds the kernel. No tolerance was
written because no bit-changing code was made.

Where the time is instead (for the issues): on the cut the images (713 s),
the Sd loads (228 s, of which predict 113 s and column reads 87 s) and the
apply's column reads and writes (121 s in the base arm); on dev-cal the Python preparation
(551 s, Df 226 s and Gpol 86 s of it) and the reads (250 s).

## 6. For the coordinator

- Merge `cal-kernel-fast` (step 1): byte-identical on dev-cal, dev-smoke and
  #65's cut, gates PASS; Sd kernel 162 -> 119 s on the cut (single runs,
  arms overlapped 7 min).
- #414 can close with step 2 declined on these numbers (section 5);
  `diag_dd` (no stage runs it) and `diag_stream` (streamed solves of
  intervals larger than the memory limit) keep the 2x2 kernels.
- nash: run root `~/rang-data/outputs/20261209-cal-kernel-fast` (7.1 GB: two
  cut run directories of 3.0 GB, dev-smoke runs, venvs) and worktrees
  `~/Worktrees/rang/cal-kernel-base`, `~/Worktrees/rang/cal-kernel-fast`
  can go once merged; the compact receipts are in the repository.
