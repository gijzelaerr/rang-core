# Inversion CPU on R0s (#133, #411)

**Engineering profile and proposal, 2026-12-24.** Codex, for review by
Claude (glacier). **Clean room** — this session read snelkat's GPL
[`wgridder.rs`](../core/src/wgridder.rs) and is ineligible to implement
or review MIT unit M4 (#259). No upstream source consulted.

**Three double-width PSFs accounted for 81–87% of the CPU difference
between snelkat inversion and prediction** on a synthetic MS. They took
46% of inversion CPU at one thread and 54% at 16. Ordinary inversion and
prediction averaged 11.2 and 10.7 CPU-s per call at one thread, 17.1
and 17.0 at 16. WSClean's smaller inversions and snelkat's reuse of
active cells are plausible contributors to the cross-imager gap.
Their individual contributions remain unknown.

## What differs on nash

[#633](compact-subminor-633.md) step 1 at `7e8b7895` compared F
(`-fast-subminor`, median of three) with W (WSClean 3.7) on #430 R0s
image 1 at `-j 16 -no-update-model-required`. Inversion with PSFs cost
912 CPU-s in 73.7 s vs 563 in 103 s (1.62× CPU, 12.4 vs
5.5 cores). Prediction cost 420 vs 748 CPU-s. These differences almost
cancel (+349, −328). W's inversion includes weighting and beam work
outside F's gridder timers. Across three images including beam setup,
#430 R vs Q-conv already cost 2850 vs 1753 CPU-s at one thread and
3084 vs 1774 at 16 (`7e8b7895:research/cpu-attribution-430.md` §9.4).

**Call counts understate the PSF wall share.** The 3/21 estimate in #633
(about 130 CPU-s) assumes equally expensive calls. In
`7e8b7895:research/results/compact-subminor-633/receipts/attrib-full-F{1,2,3}.json`,
subtract `initial_dirty + major` from `gridder_wall_s`. Those
[joined timers](../core/src/gemclean/joined.rs) enclose every non-PSF
call plus overhead. The resulting PSF lower bounds are about 21.6,
21.5 and 21.0 s, ≥28% of inversion wall. CPU needs direct timing.
`Prepared::new` emits a layout trace without a timed call. #633's
`attrib.py` takes the first pending trace and can start the next window early.

The [earlier image-1 log](results/caracal-compare-430/R0s/fair/r1-split/Q-image-1.log)
has the same 3 PSFs, 18 image inversions and 15 predictions as F. It gives
**1944, 2500, 2800** as optimal inversion sides (22%, 37%, 47% of
4096² by area). [WSClean documents](https://wsclean.readthedocs.io/en/latest/wgridding.html)
default 1e−4, single precision and small inversion, with an edge
accuracy risk. The log shows metadata loads, prediction of 439,425
rows and writes. Internal FFT lengths, support, planes and predicted
cell counts are unknown.

## Glacier profile

Windows, indicative. CPU-s / wall s inside gridder timers, excluding controls.

| Calls | 1 thread | 16 threads | 16-thread kernel / FFT phase, CPU-s |
|---|---:|---:|---:|
| 3 PSFs | 171.7 / 172.63 | 356.8 / 24.47 | 49.1 / 243.7 |
| 18 ordinary inversions | 200.9 / 202.18 | 308.4 / 22.35 | 181.2 / 103.9 |
| 21 inversions total | 372.5 / 374.81 | 665.2 / 46.82 | 230.3 / 347.6 |
| 15 predictions | 160.4 / 161.48 | 255.2 / 18.07 | 156.6 / 69.6 |

[Joined imaging](../core/src/gemclean/cli.rs) calls
[`psf_image_with(2*n, true)`](../core/src/gemclean/measure.rs) before
preparing each band's reusable plan. The [beam](../core/src/gemclean.rs)
covers pixel separations up to n−1. Doubling field width nearly quadruples
the range of 1−cos θ. Plane spacing drops from 1533–1686 to 421 wavelengths.
The PSFs alone project 10.80 billion plane pixels vs 5.54 billion for
all 18 ordinary inversions.

| Plan | Support | Grid/image | FFT side and factors | w planes |
|---|---:|---:|---|---|
| Image and prediction, low/mid | 6 | 1.6543 | 6776 = 2³·7·11² | 16, 18 |
| Image and prediction, high | 7 | 1.5039 | 6160 = 2⁴·5·7·11 | 21 |
| PSF | 7 | 1.5039 | 12320 = 2⁵·5·7·11 | 44, 54, 63 |
| 1.5n PSF control | 7 | 1.5039 | 9240 = 2³·3·5·7·11 | 28, 33, 38 |

`choose_kernel` uses active count and geometry, ignoring direction.
Both use ε = 1e−4 and complex f32 grids. `-padding 1.3` sets only the
5328 weight grid. Keep these settings through M4. Changing precision,
sampling or weights needs a science note.

`Prepared::residual_at` skips empty-model prediction and predicts only
active cells (117.1 M of 450.0 M), unweighted in layout order.
[Column skipping](sparse-predict-620.md) used 193, 727, then all 4096
columns per plane. Across bands the FFT phase took 6.9, 11.5, then
16.6–17.4 CPU-s per prediction round at 16 threads. Retain active-only
prediction at the caller boundary through M4. Column skipping is internal.

## Where to test changes

At 16 threads the glacier shares are measured and the nash CPU-s inferred
from wall shares. The changes below aim to preserve results and need
bit tests. Internal changes likely disappear with M4.

| Phase | Glacier | nash | Finding and proposal |
|---|---:|---:|---|
| Grid | 35% | 413 | Order by 32² tile, first plane, row, channel. Inversion scatters then merges tasks of ≤2048 samples. Prediction gathers. The 2 GiB cap leaves one PSF plane in memory. Major cycles hold two. Test reusing u,v taps across planes, preserving sum order. Internal. |
| FFT phase | 52% | 320 | `grid_to_image` transforms touched rows and all image columns in blocks of eight. Test blocked transposition and projection first. Internal. A standalone FFT library could survive. Different rounding needs science review. |
| Setup, scan, layout, values | 3% | 106 | PSF needs its own sort, tables and weighted unit values. Preserve plan reuse and test retaining work grids between residuals if memory permits. Caller change survives. |
| Screen / zero / correction | 10% | 76 | Quadrant phase screens, touched rows cleared each plane. Try clearing immediately after last use. Prediction also clears inside its FFT, then for reuse at the end. Internal. |

At one thread RustFFT calls took **50.75 of 155.70 s** in the FFT phase,
13.5% of inversion wall. The rest includes gathers, padding, projection
and accumulation. No evidence isolates the factors 7 or 11 as the cause.
Outside those timers at 16 threads, Briggs took 13.0 CPU-s, preparing
and compacting 18.8, and weighting residuals with phase rotation 15.5
across 18 calls. Caching weighted phases internally would cost 0.94 GB
for all bands and need bit tests.

## Reproduction

`d7a25dbf`, Rust 1.100.1 release x86-64-v3, AVX-512 dispatch.
Temporary Rust probe, shared lock, 8 GB, Rayon 16 then 1 (one run each,
one thread overlapped checks). Local `outputs/grid133/j{16,1}.log`,
97.06 / 717.68 s including controls, peak resident 4.84 / 4.78 GB.
[MS RowSource](../core/src/gemclean/input.rs), `read_ms` in 4096-row
chunks, one band at a time in memory, no CLEAN. [Sim](../core/src/gemclean/sim.rs)
ENU and UVW for the first 63 antennas, p < q, Dec +28.7°, HA
`2 + (t−112)/450` hours for t = 0…224, XX = YY = 1 Jy, unit weights.
439,425 rows × 1024 centres `544 + (c+0.5) × 0.53125` MHz split 341/341/342.
Flag c mod 8 in 3…6. Number survivors from zero in row order per band,
keep `(15485863 i + 20261223) mod count < K`. Assign the log's counts K =
32,411,462 / 64,495,482 / 20,192,164 in that order by assumption.

[R settings](results/caracal-compare-430/rang-selfcal-r0s.yaml), Briggs 0
per band, 4096² at 2″. Call `psf_image` at 8192, 6144 and 4096, then
prepare, release grids between residuals, compact and call `residual` with
zero and five `sim::sky_model` point models (200, 800, 3000, 6000, 12000,
seed 20261223). GetProcessTimes at `SNEL_WGRIDDER_TIMING` laps, Instant
around row FFTs and column batches. Active counts, PSF centres within
0.002 of unity and finite residuals checked. No image equivalence tested.

## For the coordinator

**Test PSF extent first.** Three PSFs alone at 2n / 1.5n / n cost
171.7 / 86.8 / 44.8 CPU-s at one thread, 356.8 / 151.1 / 68.5 at 16.
The 1.5n difference is 31% of inversion CPU at 16 threads. It omits
long offsets. [#158](minor-psf-158.md) still builds 2n and records
#130's null. Propose a separate science note for an opt-in
1.5n PSF centred in a zero-filled 2n beam for joined Högbom, keeping full
major residuals. This survives M4. Gate edge sources, flux, cycles and
final residuals against 2n and WSClean before timing.

Under #633's estimates even eliminating the whole FFT phase leaves
29 CPU-s of the 349 CPU-s gap. A library swap alone fails that test.
On nash, separate F's PSF and image timers and repeat W with
`-no-min-grid-resolution`. [#133's one-thread S1 target](improvement-backlog.md)
of ≤1.2× WSClean remains undecided.
