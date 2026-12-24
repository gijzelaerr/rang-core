# A smaller gridded PSF for joined Högbom (#639)

**Proposal only, 2026-12-24.** Codex, for review by Claude (glacier).
The protocol below is frozen in this commit before code or runs. Wait
for review and the owner's approval. **The default stays 2n whatever
the outcome.** Date amendments and mark any made after seeing the
relevant results as post hoc.

**Hypothesis.** Gridding each channel's point spread function (PSF) at
1.5n and centring it in a zero-filled 2n beam saves at least 3% of
whole-image CPU and wall time with ordinary joined Högbom and 5% of
both with `-fast-subminor`, within §4's image and flux bounds.

## 1. What changes

Here n is the even image side in pixels. A component and a target pixel
can be n−1 pixels apart on either axis. To cover all those differences,
[`deconvolve_channels`](../core/src/gemclean/cli.rs) calls
[`psf_image_with(2 * n, …)`](../core/src/gemclean/measure.rs) for each
band before preparing the n-side measurement. It grids weighted unit
visibilities at the image cell spacing. Doubling the field also increases
the range of 1−cos θ and hence the number of w planes. In the
[#133 synthetic profile](gridding-cpu-133.md) the three PSFs at n = 4096
used 44 + 54 + 63 planes at 2n, against 28 + 33 + 38 at 1.5n. The FFT
sides were 12,320 and 9,240.

**Recommend a separate `-psf-grid 2n|1.5n`.** Omission and explicit
`2n` take today's path. Scope the smaller value to joined-channel
Stokes I Högbom in `single` mode with `-mgain` and exact major residuals,
as proposed below. Reject unsupported paths, including multiscale,
replay and joined polarisations. Keep the two speed switches independent.

- [#158](minor-psf-158.md) saves **zero PSF gridding**. The CLI parses
  `-minor-psf n|2n` as a multiscale setting, rejects it without
  `-multiscale` and requires Fourier resync for `n`. Both values build
  the 2n PSF. With `n`, `make_beam` selects
  [`Beam::convolving_window_in`](../core/src/gemclean.rs) for the
  multiscale resync, a circular convolution of the n-window on a smooth
  even grid at least 1.1n wide. The crop, beam fit and twice-convolved
  PSFs still have the full input. Overloading this flag would give a
  single value two different meanings. Reserve any future n-side build
  for `-psf-grid` after its own test. It loses offsets beyond n/2.
- #130 tested folding the **resync** onto a smaller cyclic grid. Its
  bounded replay was null on speed and left the PSF build untouched
  (`65e81c5e:research/beam-grid-130.md`, final decision). Keep the
  linear 2n resync here, with no wrap into the opposite edge.

Grid **one PSF** per band at side m = 2 ceil(3n/4), with the same cell,
weights, precision, accuracy and w setting. Copy that square into a
zero-filled 2n square starting at (n−m/2, n−m/2). This maps its peak
to (n,n). Use that beam throughout, including patch, exterior, bounds,
resync, restoring fit and central n crop for output. Charge allocation
and copy. A separate 2n inversion would defeat the saving. Even inside
the retained window, a different plan can change samples and the fit.

The retained offsets on **each** axis are [−m/2, m/2). For n divisible
by four the +0.75n endpoint is already outside. At larger separations
on either axis the ordinary loop misses the other source's sidelobe,
even after a map resync. Its exterior bound describes the truncated beam.
The [fast candidate update](../core/src/gemclean.rs) already clips to
[−n/2, n/2) in each direction, so that update loses no further offsets.
It still reads newly gridded values and the full working maps still use
the beam. Picks, mask membership, resync counts and stopping can move.

Keep [`joined.rs`](../core/src/gemclean/joined.rs)'s initial dirty image,
prediction and **every** major residual, including the last. For each
channel remeasure the complete current model against the data on the
original n grid. This corrects missing sidelobes at the next major, but
cannot undo a frozen mask or guarantee the same model. The precedent is
Clark (1980, A&A 89, 377) and Offringa & Smirnov (2017, MNRAS 471, 301)
on minor loops and correction. No novelty or full-size claim.

## 2. Evidence and the engineering test to do first

**WSClean 3.7.** In the [R0s fair image-1 log, lines 18–54](results/caracal-compare-430/R0s/fair/r1-split/Q-image-1.log)
the three PSF constructions report optimal inversion sizes **1944²,
2500² and 2800²** before writing the PSFs and starting the dirty images.
The requested image is 4096². [W-gridding documentation](https://wsclean.readthedocs.io/en/latest/wgridding.html)
describes default small inversion, including an edge accuracy risk,
and automatic padding. The internal padded FFT sizes and PSF extent in
units of the requested cell are **unknown**. Neither those log lines
nor a minor-loop window establishes n, 1.5n or 2n at that cell spacing.

**Why the CPU doubles is unresolved.** In #133 on glacier (Windows,
indicative, one sample each, overlapping checks at one thread), the
three 2n PSFs took 171.7 CPU-s in 172.63 s at `-j 1` and 356.8 CPU-s
in 24.47 s at `-j 16`. Wall improved 7.05× while average busy logical
cores rose from 0.99 to 14.58. The FFT phase alone took 243.7 CPU-s
at 16, so **at least 72 of the extra 185 CPU-s** fall there even
if all single-thread PSF CPU were in that phase.

In snelkat's [gridder](../core/src/wgridder.rs), `choose_kernel` uses a
fixed cost model independent of worker count. The 2 GiB group cap fits
only one 12,320² complex f32 plane at either count. `grid_to_image`
parallelises touched row FFTs, then gathers eight columns per block,
transforms them and projects into strided image rows. Its timer includes
all that traffic. Shared bandwidth, simultaneous hardware threads,
scratch-pool contention and scheduling are hypotheses. The timers do
not identify a culprit or prove a fix.

**Separate engineering item first (#133/#411).** Keep 2n. Repeat the
same PSF plans at 1, 4, 8 and 16 workers on an idle glacier, pinning
one thread per physical core before adding siblings. Separate row FFT,
column gather, column FFT and projection CPU and wall. Log worker waits
and bandwidth where available. If a pass saturates, test a worker cap
there alone, keeping transform calls and accumulation order fixed. Against
the unmodified build at each count, require `to_bits` equality of every
PSF sample and byte-identical fixture FITS and masks by direct comparison.
Only pursue a CPU saving with no whole-image wall regression. If adopted,
put it in both controls and treatments before testing #639. No identity
or speed result is assumed.

**Clean room.** This review used snelkat's own code, research, the above
documentation and archived logs. Reading snelkat's GPL `wgridder.rs`
makes this session ineligible for MIT M4. No upstream source consulted.

## 3. Frozen arms and cuts

| Arm | PSF grid | Högbom |
|---|---|---|
| R | 2n, option absent | ordinary, fast off |
| S | 1.5n | ordinary, fast off |
| F | 2n, option absent | `-fast-subminor` |
| G | 1.5n | `-fast-subminor` |
| W | WSClean 3.7 wgridder | default fast loop, common external oracle as in #633 |

Compare S with R and W, G with F and W. Also report R/W and F/W to
show any pre-existing gap. Never credit F/R to the smaller PSF.

**Common settings.** One fixed input per cut, field 0, `DATA`, empty
initial model, Stokes I, 2″ cells, Briggs 0 per band, padding 1.3,
w-gridding at 1e−4. Use `-channels-out 3 -join-channels -no-mf-weighting
-fit-spectral-pol 2 -gain 0.1 -mgain 0.9 -niter 1000000
-major-iteration-mode single -auto-mask 10 -auto-threshold 0.5
-auto-mask-nmiter 2 -no-update-model-required -j 16`. No multiscale,
beam band limit or other approximation switch. W gets
`-gridder wgridder -parallel-gridding 3`. Keep flags and weights fixed.

**E, synthetic edge test first.** Use [`gemclean::sim::simulate`](../core/src/gemclean/sim.rs)
with the following proposed pixel model substituted before prediction.
Use its 64 MeerKAT antennas, transit-centred 6 h track, 90 dumps of
8 s, RA 0, Dec −40°, 12 channel centres 1.30 GHz + c × 12 MHz
(c = 0…11), unit weights, no flags, 0.02 Jy Gaussian noise per real
and imaginary part per correlation. Set `SimSpec.seed = 20261224`
(noise seed = `20261224 XOR 0x5555aaaa5555aaaa`). Use its 1e−9 predictor. This
tests the deconvolver on pixel-centred truth, with no primary beam.

At n = 2048 set L = 128, C = 1024, H = 1920. Plant these flat-spectrum
points in Jy at zero-based FITS (x,y), gridder index `x * n + y`.

| y \ x | L | C | H |
|---|---:|---:|---:|
| L | 0.180 | 0.080 | 0.035 |
| C | 0.160 | 0.100 | 0.025 |
| H | 0.120 | 0.045 | 0.060 |

Opposite edges differ by 1792 pixels on one axis and opposite corners
by 1792 on both, beyond the 1536 cutoff. The centre is within 896
on both axes of every plant. Add the 200 triples (i,j,f) from
`sim::point_sources(2048, 200, 20260639)` at
(512 + floor(i/2), 512 + floor(j/2)) with flux 0.02 f Jy, adding
coincident pixels. Thus the outer eight apertures are isolated. Keep
the catalogue and MS hash. Give W `-no-min-grid-resolution` on E as in
[#541](results/major-single-541/run.sh) to limit edge interpolation
error. Use native Windows GeMClean on glacier and the Linux oracle in
WSL on the same MS. Budget 1–2 h including controls, with indicative
timings at 16 threads. Freeze the catalogue before the first image.

**T2, R0s image 1 later, coordinator on nash.** Only after E passes,
repeat [#633 §3 and step 1](compact-subminor-633.md) on the pre-solve
image alone. This is the [#65 development cut](selfcal-caracal-65.md)
of public MeerKAT UHF 1752418159 (SCI-20241101-MH-01,
[SARAO credit](uhf-s-fetch.md)), ILTJ153010, 225 integrations,
439,425 rows × 1024 averaged channels. Verify
`~/rang-data/outputs/20261221-fair-430/K/target-flagged.ms` against
[the hashes](results/caracal-compare-430/R0s/fair/input-check.json).
On a real copy [flag](results/caracal-compare-430/heldout.py) zero-based
channels with c mod 8 in {3,4,5,6}. No random draw. Use 4096² and the
[step 1 commands and W container hash](results/compact-subminor-633/step1.py),
including GeMClean's `-memory-limit 48` and W's default inversion
settings. Keep node 1, odd cores 5–35, memory node 1, nice 19. Run once
under this protocol. At #633's times the 12 GeMClean images and one W
take about 54 min after staging, with a 1–2 h budget.

## 4. Frozen measures and decision

**4.1 Implementation checks.** On E with fast off and on, compare the
pre-change build with both omission and explicit `2n` on the proposed
build. Match build settings, paths and output names. Require identical
file sets and SHA-256 for every FITS and `*-mask.json`. Test the embedding
at the centre, both endpoints and one pixel beyond each edge, including
n = 2 mod 4. Check zero padding and absence of wrap with impulses.
In joined tests compare the channel and integrated residuals pixel by
pixel (`to_bits` at output precision) with a fresh visibility measurement
of that arm's final in-memory model and the same integration. Do this in
all four GeMClean arms outside the timers. Trace three PSF builds at
the specified side and n-side major residuals. A hidden 2n PSF build
in either treatment fails the check.

**4.2 Quality before speed.** For **every** treatment repeat and **each**
reference B (its paired 2n run and W), apply [#633 §4.2](compact-subminor-633.md).
Use [stage counts](results/major-single-541/score.py) and
[MFS image measures](results/cubical-oracle/imgdiff.py). Use all pixels on E
and radius ≤ 0.95° about the FITS centre on T2 for the image measures.
Define σ as 1.4826 times residual MAD about the median in that region.

| Measure | Required against B |
|---|---|
| Major iteration finishing auto-masking | Same iteration |
| Major cycles | Absolute difference ≤ 1 |
| Sum of MFS model over the entire plane | Within 1% of B |
| RMS of MFS restored difference | ≤ 0.10 σ_B |
| Residual σ and maximum restored pixel | Each within 1% of B |

On E let A and A_B be the treatment and reference MFS model fluxes in Jy
summed in the same disc of radius 6 pixels (inclusive, N pixels).
Score **all eight edge and corner plants regardless of S/N**, plus every
other truth point ≥ 200 times W's inner noise. For aperture tests only,
use s_B = 1.4826 MAD of B's residual in the central two thirds per axis
as in [#541 F2](results/major-single-541/score.py), and Ω_B = π BMAJ BMIN /
(4 ln 2 × pixel area) from B's restored header in consistent angular units.
Require **each** aperture to satisfy

    |A − A_B| ≤ 0.02 |A_B| + 3 s_B √(2N/Ω_B).

For each outer plant of true flux S_injected also require
`|A − S_injected| ≤ 0.02 S_injected + 3 s_W √(N/Ω_W)`.
Report signed errors and the worst position. For GeMClean show residuals
at all eight positions after each major, plus the 2n beam values at
their pair offsets. A good central image cannot rescue a missed corner.

**4.3 Cost.** On each cut pre-read the input once. Use one release build
for R, S, F and G, fresh processes and separate outputs. The coordinator
uses an exclusive main-checkout heavy lock on an idle host for timings.
Run W once for quality and context, then three paired rounds in order
`R S F G`, `G F S R`, `F G R S`. Score all products and keep every run.
Use process-tree user + kernel CPU seconds and elapsed wall seconds from
launch to exit, including read, weighting, gridding, embedding, beam fit,
all minor and major work, restore and writes. Exclude staging, build,
queue time and scoring. Use Windows process accounting on glacier and
[#633's sampler](results/compact-subminor-633/sampler.py) on nash.
Record peak working set/RSS, thread counts, load, exit and stop reasons.
Require mean competing load ≤ 1 logical core on glacier and ≤ 4 cores
outside node 1 on nash as in #633. Invalidate timings over these limits.

Count every extra cycle in full. Log picks, mask transition, resyncs by
cause, all full-map rebuilds, initial dirty, prediction and inversion
counts, per-cycle time and stale peak error. Time PSF calls directly,
separate from plan preparation and beam construction. Neither gridder
timers nor a per-cycle average decides speed.

**4.4 Kill test.** On **each cut separately**, for CPU and wall separately,
take the median of the three within-round ratios. Require **S/R ≤ 0.97
and G/F ≤ 0.95** for both measures. These floors ask for most of the
estimated saving in §5. Never pool modes, hosts or metrics.

1. A failed implementation check **kills** the proposal. A treatment
   crash, non-finite product, exhausted component or major-cycle budget,
   or missed quality bound **kills** the arm.
   A speed miss after quality passes is **killed, null on cost**. Either
   mode failing kills this proposal. Stop before T2 if E fails.
2. Without a decisive failure, missing or invalid input, control, oracle
   or timing evidence leaves it **not decided**. Record interruptions,
   missing pairs and unrun stages. Never substitute a favourable repeat.
3. E passing earns T2 only. The proposal **survives** for consideration
   as an opt-in change only if both cuts pass every check.

## 5. Whole-image estimates before the test

[#133](gridding-cpu-133.md) measured **PSF gridding alone** on glacier
(Windows, synthetic, indicative). At 16 threads the three calls fell
from 356.8 to 151.1 CPU-s, down 57.7% or 205.7 CPU-s. The one-thread
pair was 171.7 and 86.8 CPU-s. The 31% figure in #133 uses **inversion**
CPU as its denominator. That probe ran no CLEAN.

For scale, use #633 step 1 on nash, build `000d234f`, receipts at
`7e8b7895:research/results/compact-subminor-633/receipts/`
(`step1.json`, `attrib-full-F{1,2,3}.json`). Subtract `initial_dirty`
and `major` from `gridder_wall_s` as in #133. This leaves a median
lower bound of 21.5 s for the three PSFs. Use this time and F's mean
inversion occupancy of 12.4 cores as proxies for both modes. That puts
about 267 CPU-s in the PSFs. Assume unchanged occupancy,
major count and other costs, with negligible embedding overhead. Applying
57.7% to both proxies gives **about 154 CPU-s and 12.4 s wall saved per
image**. Neither transfer across hosts has been measured.

| R0s image 1, 16 threads | Archived 2n CPU-s / wall s | Estimated 1.5n CPU-s / wall s | Estimated saving CPU / wall |
|---|---:|---:|---:|
| Fast off | 3751 / 304.9 | 3597 / 292.5 | 4.1% / 4.1% |
| Fast on | 1975 / 190.6 | 1821 / 178.2 | 7.8% / 6.5% |

**One extra major could erase the saving.** For F, split 420 prediction
CPU-s across five majors and (912 − 267) ordinary inversion CPU-s across
six rounds including the initial dirty. That gives about 192 CPU-s per
extra major and 75.84 / 5 ≈ 15.2 s wall from the major timer, before
extra minor work. The estimated saving becomes a **loss of 38 CPU-s and
2.8 s**. Actual occupancy, the PSF split, extra picks, resyncs and the
cycle response remain unknown.

## For the coordinator

**Not decided.** No #639 implementation or measurement. Review the
engineering test first and the grid option, edge sky and thresholds
before authorising code. Preserve commands, versions, build and input
hashes, seeds, run paths, images' scores, failures and nulls. Keep raw
products under ignored `outputs/smaller-psf-639/`, link compact receipts
from `research/results/smaller-psf-639/` and log pipeline timings.

Follow the [evaluation ladder](eval-ladder.md) and [batch list](batch-list.md).
At an approved opt-in merge, record the cut verdict, mark the option
unmeasured at full size in the CHANGELOG and add the batch row. The
current multiscale ESO entry cannot exercise this proposal. A full-size
claim waits for a suitable joined Högbom batch on `main` with both
fast settings and a frozen rule. Keep 2n as default.
