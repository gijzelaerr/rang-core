# Empty columns before the prediction FFT (#620)

The first part (2026-12-22) skips empty columns. The second part
([the pixel list](#the-pixel-list-2026-12-25), 2026-12-25) also skips empty
pixels, whatever the number of occupied columns.

**The sparsity test survives.** On glacier (Windows, 2026-12-22) the two
3 mJy Högbom pilot models left 68.1% and 78.0% of their columns empty.
The deeper 1 mJy model left only 0.46% empty. These are two flag selections
on one field and a depth comparison. On a small synthetic visibility
cut with these saved models, the final predictor saved 11.8% and 14.6%
at 3 mJy (repeat 12.4% and 16.2%). The 1 mJy control changed direction
between runs. Every timed prediction matched the dense visibility bits.

## Measurements

Count a pixel when its corrected value differs from zero, with both signs
of zero empty. The first FFT transforms along `i` at fixed `j` in the
gridder's `image[i * ny + j]`. Thus an occupied FFT column is a FITS row.
Counts exclude FFT padding. [All 211 counts](results/sparse-predict-620.csv)
give the saved path, completed major cycle (`final` if unknown), image
side, occupied columns, rows and pixels. Paths starting with `outputs/620`
are worktree fixtures. All others are relative to `D:\rang\outputs`.

### Real pilot

The [pilot](gemclean-heldout.md) used received flags (A) and additional
baseline flags (B). [Issue #28](gemclean-stop28.md) saved these models
under `stop28-20261116/pilot/{a,b}-*mjy-{default,e0.02}-model.fits`,
4096² at 3 arcsec, Briggs 0.5, gain 0.1. Each shorter run's cycle records
match the prefix of the default run after removing `seconds`. Only these
endpoints were saved. Component totals alone cannot reconstruct the
other cycles. No observation was reprocessed.

| Selection | Stop | Cycle | Columns | Rows | Pixels |
| --- | --- | ---: | ---: | ---: | ---: |
| A, 3 mJy | 0.02 | 3 | 1305 | 1592 | 43366 |
| A, 3 mJy | default | 5 | 1305 | 1592 | 43376 |
| B, 3 mJy | both | 3 | 901 | 872 | 22132 |
| A, 1 mJy | 0.02 | 4 | 4077 | 3999 | 379882 |
| A, 1 mJy | default | 8 | 4077 | 4000 | 380354 |

The 195 archived inputs include 67 from `stop28-20261116`, 96 channel
models from `20261216-host167` (GeMClean and WSClean), 16 from
`u23-20261113-01/gc/gc-hogbom-r1`, 15 from `w4` and one from
`ts-p1-20261116`. Excluded multiscale runs, primary-beam corrected
products and MFS summaries. Several channels and repeat runs share support.

### Small Högbom fixtures

Each entry is **columns / rows / pixels** of the cumulative model after
that cycle. GeMClean skips prediction on the initial zero model.

| Cycle | Test fixture, 128² | Point, 256² | Crowded, 256² | Disc, 256² |
| ---: | --- | --- | --- | --- |
| 1 | 2 / 3 / 3 | 17 / 17 / 18 | 26 / 25 / 29 | 11 / 11 / 12 |
| 2 | 3 / 3 / 5 | 37 / 36 / 42 | 197 / 201 / 444 | 142 / 177 / 670 |
| 3 | 4 / 7 / 10 | 94 / 80 / 119 | 237 / 234 / 752 | 167 / 202 / 1046 |
| 4 | 71 / 86 / 390 | 182 / 181 / 350 | | |
| 5 | 101 / 103 / 733 | | | |
| 6 | 105 / 104 / 793 | | | |

Base `db819203`. Used glacier's existing `snel._core` (SHA-256
`cbc3fc566f8d939ddbe385489012e32c58083d0997e220b36be76b3f34305b8e`).
`tests/test_gemclean_report_determinism.py::make_ms` supplies the test
sky and sampling (seed 20261130, 336 rows × 8 channels). On that sampling
also used the `core/src/gemclean/sim.rs` sky recipes reproduced in Python
(xorshift seed 20261102, 50 points, 5000 crowded sources or eight discs
and 20 points). For these three, predict with `dirty2vis`, ε 1e-9, flip v
and w, add 0.005 Jy Gaussian noise per part and correlation
(`default_rng(20261102)`, real then imaginary), store complex64.
These are small cuts of the sky recipes on the fixture baselines.

GeMClean single scale, one thread, 30 arcsec, Briggs 0, gain 0.1, mgain
0.8, 2000 components, auto-threshold 1 on the original fixture and
absolute threshold 1 mJy on the others. Increased `-nmiter` from 1 to the
component stop and checked component-count prefixes. Local scripts and
products in `outputs/620/{cycles.py,sim.py,count.py,sim.log,*-report.json}`.

For the saved FITS I evaluated the centred `Setup::global_corrections`
formula in NumPy (Gauss–Legendre ES correction in u, v and w, n-shift on,
no division by n). The historical FFT plans were unavailable. Used
explicit grid side 1.5 times the image side and kernel rows 220 (f32)
and 682 (f64). Checked every pixel's zero mask before and after each
correction. Neither changed support. Also checked the 16 small models
using the f32 plans returned by the installed gridder at ε 1e-4
(128², row 198, grid 216² and 256², row 220, grid 392²). The numbers
measure corrected FITS snapshots, with the precision limits of the files.

## Implementation and checks

`degrid_images` used to pass every image column to `image_to_grid` on
every active plane. Even a completely empty column incurred a full
u transform. The change collects occupied image indices and their
wrapped grid destinations once after correction. It checks occupancy
after each strip of 64 rows. Above one-third occupancy it stops the
scan and uses the contiguous dense path. The sparse path
clears needed rows before writing into them because a reused grid
can still hold a previous plane's v FFT.
The row FFTs and phase-screen calculation are unchanged.

The first build, test and quick-check attempts timed out creating
`D:\rang\locks\heavy-mutex`. Once the lock was writable, the release
build and all 16 non-ignored `wgridder::tests` passed under the shared
four-slot, 8 GB lock on glacier for the initial version
(`outputs/620/gridder-tests.log`).

`skipping_empty_columns_keeps_visibility_bits` used the same prepared plan
for the public predictor and a forced dense prediction. Both components
matched via `to_bits` on all 42 original cases, all 48 at the half cutoff
and all 60 at the final one-third cutoff, including both signs of zero.
The final test uses f32 and f64, 0, 1, 7, 9, 14, 15, 21, 22, 41 and 42
occupied columns, no w-gridding, centred w-gridding and a shifted centre.
The image grew from 64 × 42 to 96 × 42 to exercise a partial second
strip. Each case uses a single reusable grid and 120 rows × 3 channels
(seed 620, ε 1e-4). Both revised versions passed all 16 gridder tests
(`outputs/620/{fallback,final}-gridder-tests.log`).

The quick check on the half-occupancy version
(`outputs/check/20261222T192015Z-quick.{log,json}`) **failed**. Ruff
0.17.3 and its format check, the three Cargo format and Clippy checks
(`-D warnings`), `git diff --check`, the release builds, Rust tests
(23 root and 532 core passed, 1 and 5 ignored), extension build and
Windows output hashes passed. All eight stages matched the glacier
reference `079b840a` on `win32-amd64-ucrt10.0.26100`. Pytest could not
create its default temp directory. The sandbox denied access to the
Ubuntu archive share, so the gain gate lacked its inputs, and the
Linux leg could not start Ubuntu.

Reran the full Python suite with `TMPDIR` in `outputs/620/t`. Stopped it
after it stalled at 50% (`outputs/620/pytest.log`, 1,910 pass, 90 skip
and 8 failure markers, no final summary). The last active tests involved
MCP or Zarr. Even `asyncio.run(asyncio.sleep(0))` in this venv hung in
`socket.accept` while building the event loop's socket pair. The eight
failures were not diagnosed.

On the final code, reran `python tools/check_all.py --quick` with
`-- --pytest-paths` limited to eight files. The exact command and step
results are in `outputs/check/20261222T201125Z-quick.{log,json}`.
The same Rust, formatting, Clippy, extension and output-hash checks
passed. Pytest passed 73 and skipped one in 9.57 s. The gain archive
and Linux leg remained unavailable, so this check also **failed**.

## Indicative prediction timing on glacier, small cut

Windows, 16 Rayon threads, exclusive `heavy_lock.py run --`. Used the
release core library test binary built under the shared lock. For each
saved model, set `MODEL_FITS` to the file's absolute path and run
`wgridder::tests::sparse_prediction_timing --exact --ignored --nocapture`.
Each pair compares forced dense prediction with the public predictor
on the same prepared f32 plan. The initial dense prediction is the
reference. Discard one warm-up pair, then alternate the order over four
pairs, dense first on pairs 1 and 3. Compare both visibility components
with the reference via `to_bits` after each call, outside the timer.
Times include correction, FFTs, degridding and clearing the work grids.
They exclude FITS I/O, plan construction and the rest of CLEAN. Savings
are one minus the ratio of the two median prediction times.

Synthetic UVW from `case`, seed 620, 65,536 rows × three channels
(1.0, 1.2 and 1.4 GHz), maximum |w| 6,000 λ at 1.4 GHz, no weights,
flip v and w, ε 1e-4. All three default-stop pilot plans used kernel
220, support 7, 6160² grid and 15 planes.

### First run and change of rule (2026-12-22)

Initially even one empty column triggered the sparse path. All visibility
comparisons passed. Rust 1.99.1, `outputs/620/{time620.py,pilot-timing.log}`.

| Pilot | Dense pairs (ms) | Initial pairs (ms) | Dense / initial median (ms) | Time saved |
| --- | --- | --- | ---: | ---: |
| A, 3 mJy | 802.03, 767.46, 739.77, 764.61 | 682.00, 707.27, 660.54, 656.49 | 766.03 / 671.27 | 12.4% |
| B, 3 mJy | 761.29, 741.02, 749.24, 748.40 | 635.72, 633.33, 646.28, 633.43 | 748.82 / 634.58 | 15.3% |
| A, 1 mJy | 753.03, 753.90, 755.22, 782.91 | 951.08, 958.15, 965.24, 985.70 | 754.56 / 961.70 | −27.5% |

The deep model saved only 19 transforms out of 4096 per plane while
still clearing entire rows and gathering indexed columns. It lost time
in every pair. The individual costs were not isolated.

### Half-occupancy cutoff (post hoc, 2026-12-22)

Retained the contiguous path above half occupancy and checked two more
saved models just below the cutoff. H3 is
`stop28-20261116/bright/h3-plus100-default-model.fits` (1780 of 4096
columns, 9 planes, grid 6160²). H8 is
`stop28-20261116/wsclean/h8-abs-nominres-hogbom-j8-model.fits` (1017 of
2048, 7 planes, grid 3080²). Both use kernel 220. All comparisons
passed. Rust 1.100.1, `outputs/620/{recheck620.py,fallback-timing.log}`.
Compare each rule with its own dense arm, as the compiler changed
after the first run.

| Model | Dense pairs (ms) | Half-cutoff pairs (ms) | Dense / public median (ms) | Time saved |
| --- | --- | --- | ---: | ---: |
| A, 3 mJy | 745.37, 748.81, 801.89, 785.06 | 661.40, 671.27, 691.95, 680.15 | 766.93 / 675.71 | 11.9% |
| B, 3 mJy | 763.52, 748.10, 768.00, 753.03 | 642.66, 632.90, 636.08, 639.97 | 758.28 / 638.02 | 15.9% |
| A, 1 mJy | 746.26, 746.80, 812.45, 751.91 | 765.61, 752.07, 836.13, 800.01 | 749.35 / 782.81 | −4.5% |
| H3 | 482.97, 524.24, 505.70, 487.79 | 501.86, 515.97, 533.56, 504.90 | 496.75 / 510.44 | −2.8% |
| H8 | 92.87, 93.14, 93.46, 95.42 | 96.01, 96.51, 96.87, 98.97 | 93.30 / 96.69 | −3.6% |

At 43.5% and 49.7% occupancy the sparse path lost time in seven of eight
pairs. The deep model now used the dense FFTs but still scanned the full
image. Four pairs cannot isolate the cost of the scan from timing noise.

### One-third cutoff (post hoc, 2026-12-22)

Use the sparse path up to one-third occupancy. This keeps both sparse
pilot cases (22.0% and 31.9%) and avoids both slower boundary cases.
Stop counting when a strip takes the model above the cutoff. This is
a heuristic chosen on these cuts. A full-grid crossover for other
layouts, hosts or precisions has not been measured.

Rust 1.100.1, release `--lib` test binary, `outputs/620/final-timing.log`.
The public predictor used sparse columns for the 3 mJy pilots only.

| Model | Dense pairs (ms) | Final pairs (ms) | Dense / public median (ms) | Time saved |
| --- | --- | --- | ---: | ---: |
| A, 3 mJy | 747.16, 742.78, 759.80, 743.50 | 668.48, 645.58, 660.54, 654.24 | 745.33 / 657.39 | 11.8% |
| B, 3 mJy | 748.05, 744.72, 740.50, 740.35 | 633.19, 634.60, 629.38, 643.88 | 742.61 / 633.89 | 14.6% |
| A, 1 mJy | 750.98, 758.91, 740.17, 743.48 | 756.04, 758.09, 746.07, 738.31 | 747.23 / 751.05 | −0.5% |
| H3 | 471.03, 488.82, 466.63, 471.97 | 480.26, 468.31, 478.05, 466.37 | 471.50 / 473.18 | −0.4% |
| H8 | 88.93, 89.09, 96.81, 89.46 | 88.87, 89.65, 117.64, 93.65 | 89.28 / 91.65 | −2.7% |

The third H8 pair differed by 21.5%. Kept that pair and repeated the
entire set once, post hoc, using the same binary and order
(`outputs/620/repeat-timing.log`). In both runs all 196,608 complex
visibilities per call matched the dense reference via `to_bits`.

| Model | Dense pairs (ms) | Repeat pairs (ms) | Dense / public median (ms) | Time saved |
| --- | --- | --- | ---: | ---: |
| A, 3 mJy | 753.97, 746.11, 756.37, 739.83 | 655.47, 659.15, 681.23, 650.46 | 750.04 / 657.31 | 12.4% |
| B, 3 mJy | 748.43, 754.80, 738.52, 753.64 | 629.21, 630.19, 631.39, 624.72 | 751.03 / 629.70 | 16.2% |
| A, 1 mJy | 752.00, 731.65, 748.43, 724.09 | 728.82, 745.94, 725.81, 734.50 | 740.04 / 731.66 | 1.1% |
| H3 | 483.42, 470.31, 507.34, 470.36 | 471.62, 466.91, 489.21, 478.79 | 476.89 / 475.21 | 0.4% |
| H8 | 92.25, 101.45, 92.87, 89.10 | 92.43, 91.08, 89.08, 88.72 | 92.56 / 90.08 | 2.7% |

The two sparse pilots each saved time in all eight pairs. All three
dense-path controls changed direction between runs. The controls
show no consistent gain. The reason for the H8 outlier is unknown.

## For the coordinator

The gain gate, full pytest and Linux leg still need a host check.
The measurements apply only to the prediction step on glacier.
Full-size timing on nash remains with the coordinator.

As a follow-up, accumulate components in their original order by pixel,
apply the same correction and evaluate the phase screen only where the
corrected sums survive cancellation. Check that separately against dense
prediction before considering it for Högbom.

## The pixel list (2026-12-25)

**The second half of the issue holds too.** At R0s's image size the list took
25-37 % off each prediction of a small visibility cut in a 4-core container,
with matching visibility bits. **Expected on nash, not measured: about 7 % of
R0s's prediction time and 1 % of its wall**, because degridding, which this
does not touch, is most of a full prediction.

### Kill test

A deep Högbom model occupies almost every column and still few pixels: the
1 mJy pilot above had 4077 of 4096 columns and 2.3 % of the pixels, the 3 mJy
ones 0.1-0.3 %. R0s's three images hold 47,611 components together
([cpu-attribution-430.md](cpu-attribution-430.md) 9.1), under 0.1 % of an
image's pixels each. So the first part gives nothing on them, and the dense
image copy, correction, w-screen and gather are nearly all spent on zeros.

What there is to gain, from that note's receipts (`attrib-P-M.json`,
`attrib-P1-M.json`; `dirty2vis` parts, three images plus the solves):

| Threads | Screen | FFT phase, gather included | All of `dirty2vis` | Run |
| ---: | ---: | ---: | ---: | ---: |
| 16, wall s | 8.4 | 35.1 | 250 | 1,505 |
| 1, wall s | 85.9 | 437.7 | 2,822 | 13,238 |

The screen alone is 3.4 % of prediction at 16 threads. The gather's share of
the FFT phase was unknown, so a prototype timed it. My bar was 5 % of
prediction (12 s of R0s, just above the rounds' 0.5 % spread). It was chosen
before the timing but not committed first.

### Change

`SparseImage` lists the nonzero pixels by column, each with its grid row,
corrected value and screen argument. Each plane evaluates the phase at those
pixels only, with the same expression (`screen_phase`), in a zeroed column
buffer. Empty columns skip the u transform at any occupancy. The first part's
one-third cutoff still decides whether they are also left out of the stores.
Models with more than one nonzero pixel in 64 keep the previous paths. That
cutoff is a choice: 1 in 84 still gained as much as sparser models, and
nothing denser was timed.

**Why the output bits are the same.** Nonzero pixels go through the same
operations. An empty pixel is +0 in the list, where the dense product can be
-0. Intermediate zeros can therefore differ in sign (Codex saw it in the
degridder's fused steps, where a product can also underflow to -0). A zero's
sign reaches only other zeros, and each result is added to a visibility that
starts at +0 and never becomes -0, so no visibility differs.

**Where an empty pixel does count (two reviews of PR 652, 2026-12-25).** Codex
found three kinds of plan on which earlier versions of this change were not
bit-identical. They are now excluded once per plan (`Tables::droppable`) and
take the dense path, without the first part's column skip either:

- a correction that is not finite in the gridder's precision: 0 times
  infinity is NaN. A pixel on the horizon with `divide_by_n` does this;
- a w-screen angle that overflows on some plane, though w and the screen table
  are finite (`screens_finite`). It takes inputs far outside astronomy, such as
  w near 1e298. The first part's column skip on main has this fault too;
- an explicit grid smaller than the image, where several pixels share a grid
  cell and the last one counts, empty or not. Such grids are refused since
  #655, so the exclusion and its test are gone, and `rejects_bad_input` tests
  the refusal.

`pixel_list_keeps_exceptional_values` holds the first two, and fails without
their exclusions. It also covers subnormal, largest, infinite and NaN pixels, and
exactly 63 and 64 nonzero pixels where the cutoff is 63.
`skipping_empty_columns_keeps_visibility_bits` covers both routes: 120
cases, f32 and f64, no w-gridding, centred and shifted, 0 to 42 columns,
with few pixels (list) or whole columns (dense image), and one source alone at
the phase centre. All 17 non-ignored `wgridder` tests pass. Every timed
prediction below also matched the dense one via `to_bits`.

### Timing, small cut, container

Cloud container, 4 virtual cores (Xeon 2.1 GHz, AVX-512), Rust 1.100.1,
release `--lib` test binaries of main `f3dbbcbe` and of this change, one after
the other, nothing else running. Same `sparse_prediction_timing` protocol as above
(196,608 visibilities, 10 planes, grid 6160²). Models: 4096² at 2 arcsec,
pixels drawn uniformly without replacement, exponential fluxes less an
offset (`default_rng(620)`). They are synthetic, not R0s's. Medians of four
calls of the public predictor, ms:

| Pixels | Columns | Threads | Main | List | Time saved | FFT phase | Screen | Setup |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| 200 | 198 | 4 | 879 | 701 | 20 % | 419 → 350 | 105 → 23 | 40 → 8 |
| 3,000 | 2133 | 4 | 1411 | 886 | 37 % | 949 → 548 | 105 → 22 | 37 → 9 |
| 12,000 | 3896 | 4 | 1405 | 1003 | 29 % | 946 → 642 | 107 → 23 | 33 → 10 |
| 43,000 | 4096 | 4 | 1528 | 992 | 35 % | 1045 → 641 | 116 → 23 | 35 → 14 |
| 200,000 | 4096 | 4 | 1473 | 1022 | 31 % | 995 → 646 | 112 → 23 | 35 → 32 |
| 12,000 | 3896 | 1 | 5258 | 3774 | 28 % | 3776 → 2545 | 306 → 25 | 62 → 14 |

The two binaries' dense arms, the same work, differ by up to 6 %, so the
savings are good to about that. The time left under "screen" is not phases;
it was not itemised.

**After the review's changes**, the same protocol once more (container slower
throughout, its dense arms at 1.5-1.6 s). The gain is there, and a model with
every pixel nonzero, which is turned away after its first 64 rows, shows no
cost beyond the scatter of the dense arms:

| Pixels | Threads | Main | List | Time saved | Setup |
| ---: | ---: | ---: | ---: | ---: | --- |
| 12,000 | 4 | 1633 | 1131 | 31 % | 40 → 22 |
| 200,000 | 4 | 1570 | 1173 | 25 % | 37 → 48 |
| 16,777,216 (dense path) | 4 | 1487 | 1532 | −3 % (dense arms: −2 %) | 34 → 40 |

### Expected on nash

Applying the 12,000-pixel row's fractions to the table of receipts: 18 s of
250 s at 16 threads (7 % of prediction, 1.2 % of the run's wall) and about
220 s of 2,822 s at one thread (8 %, 1.7 %). This assumes that the
container's fractions carry over, and counts early cycles, where the first
part already helps, as full. Setup is left out.

### For the coordinator

- Still to do on nash: `sparse_prediction_timing` on an R0s model FITS, and
  the R0s images' pixels against main's (expected identical).
- `dirty2vis`'s setup takes 8.1 s per R0s image at 16 threads and 8.4 s at
  one, and 14.8 s in the solves: serial, about 39 s of the run's wall. That
  is more than this change saves. The likely cause, not shown, is the serial
  zeroing of the work grids, which are freed between uses.
