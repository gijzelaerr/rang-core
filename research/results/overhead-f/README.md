<!-- SPDX-License-Identifier: MIT -->
# GeMClean overhead on joined Högbom image 1

2026-12-23, engineering cut on glacier (Windows, 16 logical CPUs), branch
`codex/overhead-f`, base `d7a25dbf`. Timings are indicative. The
[receipt](receipt.json) records the options, hashes, run directories,
individual timings and cycle breakdown. The denominator is the CPU time
of **one complete image**, from process startup to exit.

## Result

**Survives.** Median paired whole-image CPU savings were **4.08% at one
thread** and **1.52% at 16**. All 29 four-thread FITS and mask
products matched byte for byte on the joined cut and H4. The trial
avoids evaluating Gaussian samples that round to zero and combines FITS
transposition with pixel encoding. The pairs measure the two changes
together. Their separate contributions to the savings are unknown.

## What repeats

* Each channel uses a different visibility selection and frequency range.
  GeMClean reads the MS once, grids weights once per group, and makes
  one PSF, one convolution spectrum and one restoring fit per channel.
  The measurement plan survives the major cycles. The combined image
  needs a separate restoring fit. The three channel fits together took
  about 2 ms at either thread count. The larger “PSF and beams” interval
  includes gridding, plan preparation, the beam exterior and its FFT.
* The joined loop stores model values at touched pixels. It fits a
  spectrum **per component** and scatters the model once per channel
  at each measurement. No independent spectral fit runs between cycles.
  The f32 gridder output is widened to f64, checked and narrowed for
  storage, then expanded for working maps. Those are real extra passes.
  Even removing all three would account for only 0.304 / 1.678 CPU s
  at 1 / 16 threads here. The start-peak scan, noise estimate, weight
  counters and channel means also contain serial work. The MFS writer
  divides after accumulating, whereas the joined maps use normalized
  coefficients. Reusing a joined map would change the operation order.
* The weight replay below finds the rank filter costlier than filling the
  density grid. Imaging weights and the gridder are unchanged. This test
  images the simulated MS once per process. It cannot establish whether
  inputs stay fixed across separate selfcal images or how the cost scales
  to the observed field.

## Baseline split

Seconds, summed over all calls in one instrumented image per thread count.
CPU 1 and CPU 16 are process CPU seconds. Wall 1 and Wall 16 are elapsed
seconds. The temporary probes used `Instant` and Windows
`QueryProcessCycleTime`. To resolve intervals shorter than a process
accounting tick, apportion the total user plus kernel seconds from
`GetProcessTimes` in proportion to process cycles. Thus the individual
CPU rows are estimates. Tiny intervals include timer overhead and allocation
can charge pages on first write. The uninstrumented pairs below use
`GetProcessTimes` directly. Totals include their constituent rows.
Some setup, deallocation, reporting and process overhead fall outside
the named intervals.

The following subtotals partition the profile. The PSF subtotal includes
the one-time image plan preparation. Other joined work includes the
initial measurement buffers and final expansion. It excludes the minor
loop, its resyncs and the residual gridder calls. These boundaries and
the synthetic workload differ from the #430 host profile.

| Interval | CPU 1 | Wall 1 | CPU 16 | Wall 16 |
| --- | ---: | ---: | ---: | ---: |
| MS read, split and weights | 0.375 | 0.376 | 0.813 | 0.166 |
| PSFs and beams excluding PSF gridder | 0.875 | 0.877 | 3.156 | 0.374 |
| Other joined work around the major cycles | 0.998 | 1.010 | 3.734 | 0.743 |
| Restore, combined images and floating-point FITS | 2.447 | 2.457 | 5.132 | 1.341 |
| PSF and residual gridder calls | 17.680 | 17.728 | 41.363 | 3.602 |
| Minor loop including resync | 9.850 | 9.254 | 60.271 | 4.490 |
| Remaining time including masks and teardown | 0.134 | 0.137 | 0.155 | 0.151 |

### Read, channel split and PSFs

| Interval | Calls | CPU 1 | Wall 1 | CPU 16 | Wall 16 |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Whole process** (wall inside CLI) | 1 | 32.3594 | 31.8405 | 114.6250 | 10.8669 |
| MS read including Stokes I | 1 | 0.1377 | 0.1384 | 0.3903 | 0.0763 |
| **Split and weights** | 1 | 0.2372 | 0.2379 | 0.4226 | 0.0900 |
| Extract group weights and copy UVW | 3 | 0.00475 | 0.00471 | 0.00460 | 0.00455 |
| Gridding weights including imaging weights and counters | 3 | 0.2169 | 0.2175 | 0.3692 | 0.0737 |
| Count and gather kept rows | 3 | 0.0125 | 0.0124 | 0.0449 | 0.00779 |
| Theoretical beams and fit estimates, three channels | 1 | 0.00563 | 0.00559 | 0.0152 | 0.00100 |
| Set up unprepared measurement | 3 | 0.00351 | 0.00344 | 0.00770 | 0.00324 |
| Allocate PSF output | 3 | 0.00006 | 0.00003 | 0.00005 | 0.00002 |
| PSF gridder call | 3 | 5.6223 | 5.6303 | 14.2712 | 1.2210 |
| Other PSF work including widening and release | 3 | 0.0566 | 0.0567 | 0.3678 | 0.0329 |
| Prepare image grid plan and choose band | 3 | 0.2893 | 0.2915 | 0.5133 | 0.1003 |
| Check f32 fit and build exterior | 3 | 0.1138 | 0.1138 | 0.4318 | 0.0299 |
| Patch and ring maxima | 3 | 0.00037 | 0.00031 | 0.00033 | 0.00030 |
| Maximum outside patch | 3 | 0.0108 | 0.0107 | 0.1494 | 0.0100 |
| Beam convolution spectrum | 3 | 0.3642 | 0.3648 | 1.6045 | 0.1745 |
| Channel restoring beam fit | 3 | 0.00205 | 0.00213 | 0.00212 | 0.00208 |
| Crop central PSF | 3 | 0.0137 | 0.0136 | 0.0140 | 0.0139 |
| Sort active data and release UVW | 3 | 0.0137 | 0.0136 | 0.0487 | 0.00493 |

### Imaging weights only, separate replay

In a separate process use each of the three actual group inputs before
its gridding-weight call. Time the public `WeightGrid` operations, once
with Briggs 0 and once with natural weighting. Use the image profile's
CPU seconds per cycle at that thread count. Compare every f32 lookup
with `input::imaging_weights_of` by `to_bits` for both classes. All
comparisons passed. The default rank filter has level 3 and size 16.
No taper was requested. The replay stops after checking the third group.
Its costs are independent of the whole-image totals above.

| Interval | Calls | CPU 1 | Wall 1 | CPU 16 | Wall 16 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Briggs, selection, wavelengths and grid allocation | 3 | 0.00011 | 0.00009 | 0.00012 | 0.00010 |
| Briggs, grid density | 3 | 0.0257 | 0.0256 | 0.0821 | 0.0123 |
| Briggs, density normalization and cell weights | 3 | 0.0171 | 0.0170 | 0.0177 | 0.0175 |
| Briggs, rank filter | 3 | 0.1609 | 0.1615 | 0.2208 | 0.0354 |
| Briggs, taper dispatch, allocation and lookup | 3 | 0.00983 | 0.00958 | 0.0225 | 0.00173 |
| Natural, selection, wavelengths and grid allocation | 3 | 0.00034 | 0.00013 | 0.00010 | 0.00007 |
| Natural, grid density | 3 | 0.0280 | 0.0279 | 0.0707 | 0.0107 |
| Natural, finish cell weights | 3 | 0.0155 | 0.0155 | 0.0149 | 0.0147 |
| Natural, rank filter | 3 | 0.1657 | 0.1668 | 0.2181 | 0.0341 |
| Natural, taper dispatch, allocation and lookup | 3 | 0.0113 | 0.0113 | 0.0196 | 0.00139 |

### Initial measurement, six major cycles and output assembly

The 21 measurements include three initial dirty images and 18 updated
residuals. The first three models are zero. No start model or spill file
was used. The MAD estimate runs once per cycle. The automatic mask is
made once, used in cycles 5 and 6. The report counts 17 periodic and one
threshold resync. Timing the actual calls also captures five end-of-cycle
flushes, giving 23. Delta rows are part of those calls. The receipt
orders cycle wall sums from 0 (initial) through 6.

| Interval | Calls | CPU 1 | Wall 1 | CPU 16 | Wall 16 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Construct spectral fit | 1 | 0.00002 | 0.00000 | 0.00002 | 0.00000 |
| Joined setup, coefficients and model slots | 1 | 0.00179 | 0.00177 | 0.00169 | 0.00167 |
| Allocate and scatter dense model | 21 | 0.00375 | 0.00345 | 0.00364 | 0.00404 |
| Check for zero and convert model to f32 if needed | 21 | 0.1179 | 0.1184 | 0.5637 | 0.0404 |
| Allocate residual output | 21 | 0.00052 | 0.00022 | 0.00048 | 0.00026 |
| Gridder residual call including prediction | 21 | 12.0580 | 12.0981 | 27.0915 | 2.3813 |
| Widen residual to f64 | 21 | 0.0882 | 0.0870 | 0.5268 | 0.0359 |
| Release prepared grids | 21 | 0.1432 | 0.1453 | 0.1440 | 0.1439 |
| Check and narrow initial residual | 3 | 0.0199 | 0.0198 | 0.0896 | 0.0113 |
| Clone dirty images, integrate and copy initial sum | 1 | 0.0301 | 0.0301 | 0.0887 | 0.0233 |
| MAD noise estimate and thresholds | 6 | 0.1067 | 0.1067 | 0.1029 | 0.1020 |
| Automatic mask setup branch | 2 | 0.00016 | 0.00013 | 0.00022 | 0.00020 |
| Start peak in active region | 6 | 0.0107 | 0.0106 | 0.0107 | 0.0105 |
| Allocate touched set | 6 | 0.00014 | 0.00008 | 0.00012 | 0.00007 |
| Copy integrated residual | 6 | 0.0244 | 0.0242 | 0.0273 | 0.0270 |
| Initialize working map and tile peaks | 6 | 0.0121 | 0.0119 | 0.0809 | 0.00567 |
| Apply stage mask if present | 6 | 0.00528 | 0.00531 | 0.00895 | 0.00234 |
| Expand channel maps to f64 | 6 | 0.0765 | 0.0764 | 0.5145 | 0.0344 |
| Per-cycle state, pending lists and mask copy | 6 | 0.00235 | 0.00226 | 0.00175 | 0.00169 |
| Candidate set, values and masked tile refresh | 6 | 0.0390 | 0.0389 | 0.1375 | 0.0212 |
| Minor loop excluding resync | 6 | 4.7050 | 4.0803 | 44.7170 | 3.4096 |
| Resync including final flushes | 23 | 5.1448 | 5.1734 | 15.5542 | 1.0805 |
| Resize reusable delta in resync | 23 | 0.00354 | 0.00328 | 0.00371 | 0.00298 |
| Scatter model increments in resync | 69 | 0.00168 | 0.00048 | 0.00102 | 0.00047 |
| Clear touched deltas in resync | 69 | 0.00134 | 0.00026 | 0.00123 | 0.00028 |
| Release working channel maps and touched set | 6 | 0.0208 | 0.0211 | 0.0256 | 0.0254 |
| Check and narrow replacement residual | 18 | 0.1194 | 0.1199 | 0.5471 | 0.0849 |
| Integrate new residuals | 6 | 0.0442 | 0.0466 | 0.4136 | 0.0290 |
| Maximum stale error | 6 | 0.0102 | 0.0101 | 0.1485 | 0.0103 |
| Cycle record and advance integrated map | 6 | 0.00650 | 0.00639 | 0.0113 | 0.0112 |
| Integrate sparse model and make output models | 1 | 0.00036 | 0.00033 | 0.00025 | 0.00023 |
| Expand dirty, model and residual channels for output | 1 | 0.0313 | 0.0313 | 0.1868 | 0.0184 |
| Mask reporting, construction and write | 1 | 0.0375 | 0.0379 | 0.0387 | 0.0386 |

Inside the minor loop, two serial `Instant` intervals accumulated over
39,911 picks gave 0.01985 / 0.02798 s wall for fitting and evaluating
the two-term spectrum, and 0.01938 / 0.01780 s for noting touched pixels,
accumulating the model, predicted change and pending updates (1 / 16
threads). These short timings include probe overhead. They are already
in the minor-loop row.

### Restoration and FITS

| Interval | Calls | CPU 1 | Wall 1 | CPU 16 | Wall 16 |
| --- | ---: | ---: | ---: | ---: | ---: |
| MFS weighted means of PSF, dirty, model and residual | 4 | 0.0401 | 0.0400 | 0.0409 | 0.0409 |
| Embed combined PSF and fit restoring beam | 1 | 0.0131 | 0.0132 | 0.0128 | 0.0128 |
| **Restore** | 4 | 1.5811 | 1.5863 | 4.2607 | 0.4645 |
| Evaluate dense Gaussian | 4 | 0.8299 | 0.8309 | 1.5398 | 0.0986 |
| Transform Gaussian and release kernel | 4 | 0.3945 | 0.3954 | 1.8538 | 0.2344 |
| Convolve model | 4 | 0.3015 | 0.3021 | 0.8054 | 0.0704 |
| Add residual and other restore work | 4 | 0.0553 | 0.0579 | 0.0617 | 0.0611 |
| **Write floating-point FITS** | 20 | 0.8127 | 0.8176 | 0.8179 | 0.8224 |
| Transpose grid to FITS order | 20 | 0.3512 | 0.3522 | 0.3547 | 0.3538 |
| Encode and append big-endian pixels | 20 | 0.3241 | 0.3243 | 0.3247 | 0.3272 |
| Padding, file creation and write | 20 | 0.0794 | 0.0810 | 0.0804 | 0.0817 |

## Trial and identity checks

The dense restoring kernel contained almost entirely exact positive
zeros. A diagnostic refit from the control PSFs and channel weights,
using the simulated baselines and frequencies, counted the following
samples by `to_bits` on each 4,096² grid. The greatest offset is the
maximum of the two absolute pixel offsets.

| Image | Nonzero samples of 16,777,216 | Greatest offset | Trial reach |
| --- | ---: | ---: | ---: |
| 0000 | 43,741 | 133 | 216 |
| 0001 | 31,651 | 114 | 184 |
| 0002 | 23,853 | 99 | 160 |
| MFS | 33,001 | 116 | 188 |

The initial count is in `outputs/oh/zero.log`. Its exploratory radius
used a looser bound. A second diagnostic (`outputs/oh/zero2.log`, Rust
1.100.1) extracted the trial reach and shifted lookup from the source
and compared all 67,108,864 samples by `to_bits` against `kernel_double`
at the corresponding unshifted indices. All matched. Both probes used
the three control PSF FITS arrays, their weighted mean computed in f64,
and the theoretical fit estimates for the fully selected S1 rows.

The old path evaluated all 67,108,864 exponentials and passed four full
arrays to the convolver. The trial supplies the shifted Gaussian directly
to the existing paired-row transform. For the exponent −Q, with
Q = ax² + bxy + cy² and d = min(a,c) positive, |b| ≤ d implies
Q ≥ d(x² + y²)/2. Beyond ceil(√(2048/d)) the minimum Q exceeds 1024,
leaving substantial margin past f64 underflow. Use the full grid if
the bound or the overflow check fails. The FFT stays on 2n, retaining
the row pairing and every column.

The FITS writer previously transposed to a full f64 image, then
reread that array to convert the precision and byte order. The trial
encodes directly into the output bytes during the same tiled transpose.
It keeps the existing FITS-order API and header and padding logic.

* `restoration_matches_full_gaussian_grid` checks every omitted sample
  against positive zero, every real and imaginary spectrum value, every
  smoothed pixel and every restored pixel by `to_bits` against the
  dense Gaussian path. Five cases cover odd and even grids, a rotated
  Gaussian, equality at the bound, and full-grid fallbacks.
* `grid_writer_matches_separate_transpose_and_encoding` checks each
  transposed f64 by `to_bits` against explicit indexing, then compares
  complete files at BITPIX −32 and −64 for five sides straddling the
  tile boundary. Inputs include negative zero, infinities, a NaN with
  payload, a subnormal and the largest finite f64.
* Direct file comparisons in 1 MiB blocks and SHA-256 matched every
  four-thread product. S1 had 21 FITS and one mask JSON, H4 had six FITS
  and one mask JSON. Both counts include the mask FITS. The reports
  themselves contain timings. The joined cut stopped at threshold after
  six cycles, 39,911 components and 900 mask pixels. H4 stopped at
  threshold after six cycles and 39,591 components. The H4 control and
  trial took 25.40 and 26.39 s wall. Its write time fell from 0.051
  to 0.019 s, while CLEAN rose from 22.28 to 23.25 s. Those single
  verification runs do not measure an H4 speed gain.

## Independent timing pairs

A is the base and B is the trial. Five pairs at each thread count,
in order, one fresh process per image. Run all 16-thread pairs
then all one-thread pairs. Hold the shared lock across both arms
of each pair. Time process creation through exit, excluding the lock
and hashing. Every timed product manifest matched the four-thread
reference. The write interval is GeMClean’s own wall timer for
restoration, MFS assembly and FITS output. All times are seconds.

| Threads | Pair | Order | CPU A | CPU B | CPU saved | Wall A | Wall B | Write A | Write B |
| ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1 | AB | 33.234 | 30.422 | 8.46% | 32.812 | 30.116 | 2.575 | 0.981 |
| 1 | 2 | BA | 32.562 | 31.234 | 4.08% | 32.199 | 30.853 | 2.487 | 0.961 |
| 1 | 3 | AB | 32.266 | 31.188 | 3.34% | 31.885 | 30.818 | 2.455 | 0.969 |
| 1 | 4 | BA | 32.500 | 31.469 | 3.17% | 31.886 | 30.968 | 2.468 | 0.967 |
| 1 | 5 | AB | 31.781 | 30.312 | 4.62% | 31.313 | 29.752 | 2.446 | 0.969 |
| 16 | 1 | AB | 115.344 | 113.656 | 1.46% | 10.883 | 10.250 | 1.369 | 0.656 |
| 16 | 2 | BA | 117.766 | 113.422 | 3.69% | 10.846 | 10.133 | 1.330 | 0.671 |
| 16 | 3 | AB | 113.562 | 113.547 | 0.01% | 11.097 | 10.098 | 1.371 | 0.655 |
| 16 | 4 | BA | 119.531 | 114.609 | 4.12% | 11.166 | 10.386 | 1.352 | 0.664 |
| 16 | 5 | AB | 117.438 | 115.656 | 1.52% | 11.364 | 10.530 | 1.356 | 0.668 |

The decision statistic is the median of the five paired savings
100 × (1 − B/A). Times in the summary are the separate arm medians.
The rule requires at least 3% whole-image CPU savings on either
thread count with every product preserved.

| Threads | Median CPU A → B | CPU saved | Median wall A → B | Wall saved | Median write A → B |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 32.500 → 31.188 | 4.08% | 31.886 → 30.818 | 4.18% | 2.468 → 0.969 |
| 16 | 117.438 → 113.656 | 1.52% | 11.097 → 10.250 | 6.98% | 1.356 → 0.664 |

All five one-thread pairs passed 3%. At 16 threads two of five passed
and the median missed. The median paired reduction in the write interval
was 60.83% and 50.85% respectively. Treat the whole-image difference
with care. For example, the first one-thread pair also spent 0.86 s
less wall time in the unchanged resync. Its cause is unknown.

## Reproduction

Use the worktree `C:\Users\gijsm\Worktrees\rang\codex-overhead-f`,
raw root `outputs/oh`. Use the main checkout's `tools/heavy_lock.py run
--slots J --mem 8 --` for each shared hold. J is four for builds and
simulation and equals the requested thread count for imaging. Build
`base.exe` and `trial.exe` with Rust 1.99.1 and the repository x86-64-v3
configuration, `cargo build -j 4 --locked --release --manifest-path
core/Cargo.toml --bin gemclean`. The temporary `prof.exe` used the same
build flags. Its outputs at both thread counts matched the S1 reference
manifest.

Generate each MS once with `examples/gemclean_bench_simulate.py` from
the base using the commands in the receipt, Python 3.13.16, NumPy 2.5.5
and four Rayon threads. Both simulations use 64 MeerKAT antennas, two
hours, 20 µJy noise and 25 dumps per chunk. The simulator's 2,000-row
direct DFT check gave relative errors of 6.82e−14 and 1.21e−14.

* S1 uses 50 points at declination −30°, seeds 20261102 and 20261104,
  90 dumps at 80 s, 181,440 rows and nine channels spanning 600–1,000 MHz
  (1,632,960 visibilities). Use the [R0s options](../caracal-compare-430/rang-selfcal-r0s.yaml)
  with [image 1 thresholds](../../compact-subminor-633.md), 2,048² at
  2″, three joined channels, Briggs 0, `single`, `-fast-subminor`
  and `-save-masks`. No MS model update.
* H4 uses seeds 20261204 and 20261214, 900 dumps at 8 s, 1,814,400 rows,
  eight channels from 1.3 to 1.5 GHz and one multiscale output at
  1,024² and 1.5″. The cited `research/multiscale-resync.md` was absent
  at the base. The [#155 receipt](../find-maxima-155/receipt.json)
  provided the H4 options. The generated MS manifest matches its SHA-256.

Run `<arm>.exe -name outputs/oh/<dir>/img -j J <options> outputs/oh/<fixture>.ms`
with the receipt's exact options and `RAYON_NUM_THREADS=J`. The directory
is `<fixture>-j<J>-<arm>` for verification and profiling, with
`weight-prof` for the separate weight replay, or `S1-j<J>-p<pair>-<arm>`
for the paired runs. The manifest digest uses sorted UTF-8 lines of
lowercase SHA-256, two spaces, slash-separated relative path and LF.

## Provenance and verification

The four modified Rust files already have provenance and SPDX register
entries. The new files are research records, outside the source register.

| File | Class | License | Origin |
| --- | --- | --- | --- |
| `README.md` | a | MIT | Analysis of the local code and measurements |
| `receipt.json` | a | MIT | Glacier run logs, timings and product hashes |

The scoped Windows `python tools/check_all.py --quick` passed in 169 s
(`outputs/check/20261223T210524Z-quick.log`). Rust 1.100.1, release
LTO off and 16 codegen units for checks only. The first pass
(`outputs/check/20261223T205745Z-quick.log`, 450 s) failed when pytest
could not access the shared Windows temporary directory. The retry set
`PYTEST_ADDOPTS` to use a worktree-local `--basetemp`. Its Windows
backslashes were parsed as escapes, so the generated directory was
moved under `outputs/check/overhead-f-pytest` after the run. For a fresh
run use forward slashes and an unused directory under `outputs/check`.

* Formatting, Ruff, diff check, builds and Clippy with warnings denied
  passed. Root tests passed 23 with one ignored, core 539 with six
  ignored. Both new tests also passed in a focused release run.
* The nine `test_gemclean*.py` files and `test_licence_register.py`
  passed all 30 tests. All eight synthetic output-hash stages passed
  on both checks against the existing Windows reference.
* Used `--linux off --extras test,imaging,formats,msv4` and selected
  the above steps with `--only` and `--pytest-paths`. No archived
  gain solves, full pytest, GPU, Linux or CI run.

## For the coordinator

Claude to review the Gaussian bound, row pairing, FITS byte comparisons
and paired timings. The shared-host measurements cover one synthetic
field on Windows. The coordinator owns the full merge checks and any
timing on the #430 observation. No push or merge from this branch.
