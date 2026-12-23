# Cheaper full-map updates in multiscale CLEAN

**Proposal, 2026-12-23.** Owner Codex, reviewer Claude (glacier).
Code read at `44ef721b`. The protocol is frozen before implementation.
At proposal time the change was unimplemented and unmeasured. Append
results and date any amendments, marking changes made after seeing
results as post hoc.

[Results, 2026-12-23](#results-2026-12-23) cover §4.1 on glacier at four threads.

**Hypothesis.** Tiling the intermediate FFT buffer in GeMClean's multiscale
beam update will save at least 5% of deconvolution CPU on the joined disc
cut, with the same number of updates, identical FITS and mask bytes and
the WSClean 3.7 agreement in §4.2.

## 1. What triggers a resync

Multiscale already cleans a fixed set of candidates. Once a batch ends,
the next scale choice needs the effect of those picks across the field.
The [G5 algorithm](g5-multiscale.md) pays for a full beam update at that
boundary. We estimate this accounts for about 45% of deconvolution CPU
on an ESO final image (§5).

The 79% in [#633 §1](compact-subminor-633.md) is the share of the *CPU
excess over WSClean* attributed to deconvolution in the interim #430 R0s
Högbom profile. In the [joined Högbom loop](../core/src/gemclean/joined.rs#L982)
a patch leaves exterior error. A low `tau`, drift, the periodic limit or a
threshold check with pending steps can force a full correction. Continued
and final stages can also flush pending steps. [#541](major-single-541.md)
addresses the `tau` trigger there.

The [weekly ESO 137-006 field](batch-set-nash.yaml) uses
[config B](results/dev-img-eso/config-B.yaml). Selfcal makes four 4,800²
images, six joined channels, a three-term fit and multiscale CLEAN.
[The CLI](../core/src/gemclean/cli.rs#L1237) refuses `-fast-subminor` here.
[Joined multiscale](../core/src/gemclean/cli.rs#L3437) calls
`run_multiscale_masked` once with all channels. Plain imaging passes one
channel and unjoined imaging makes one independent call per channel.
Returning a `Joined` result does not invoke Högbom's resync logic.

### 1.1 One beam update per nonempty sub-minor loop

1. At [cycle entry](../core/src/gemclean/multiscale.rs#L2280) all retained
   scales compete on the weighted residual. Let `P` be the largest absolute
   biased peak, `b` its scale bias, and `L` the larger of the current
   threshold and the level for returning to the major cycle. That level
   is `(1 − mgain) × first peak` with `-mgain` and zero with
   `-minor-to-threshold`. The measured rule uses a fraction of the first
   peak in cycle one, then `max(ρ × previous stale_per_flux × absolute
   flux so far, floor × first peak)`.
2. [Enter a loop](../core/src/gemclean/multiscale.rs#L2361) while `P > L`,
   with component budget and countdown left and no divergence. At the
   winning scale, select pixels inside its border and mask at or above
   `T = max((1 − multiscale_gain) × P, L) / b` in the weighted, smoothed
   channel maps. Use absolute values where negatives are allowed. The
   default `-multiscale-gain` is 0.2. When `L` strictly wins, decrement the countdown
   starting at `max(8, floor(3S/2))` for `S` retained scales. An empty set
   stalls before a resync.
3. [Only those pixels](../core/src/gemclean/multiscale.rs#L2431) get
   per-pick updates with the twice-smoothed, image-sized PSF, or the PSF
   itself at scale zero. The spectral fit, if requested, acts on each
   pick's channel amplitudes. Other pixels and scales lack the new components.
   The loop ends at peak magnitude ≤ `T`, exhausted component budget or
   divergence (default limit 4 times the starting candidate peak, with
   another check against the stage's first peak on exit).
4. [Every counted loop](../core/src/gemclean/multiscale.rs#L2547) then
   corrects **all** channel maps and reintegrates them, even at budget or
   divergence, on a repeated scale, or if equality at `T` meant zero picks.
   This restores the full field for scale comparison and cycle diagnostics.
   [Activation](../core/src/gemclean/multiscale.rs#L1617) keeps the last
   scale and those whose stored biased peaks exceed its pre-loop peak
   times `1 − gain` (the current minor gain before PSF normalisation).
   `find_maxima` searches the active scales
   again. Neither scale switching nor any Högbom trigger adds a resync.

A [dual auto-mask continuation](../core/src/gemclean/multiscale.rs#L2696)
reactivates all scales and searches the current integrated map inside
the masks. It adds beam work only through new loops. At [cycle end](../core/src/gemclean/multiscale.rs#L2744)
the Fourier path materialises the pending model. The code uses the maps
for predicted misfit and the integrated map for `stale_linf`. A fresh
visibility residual per channel supplies the next cycle or final output.
Keep that major measurement separate from image-domain corrections.

### 1.2 Cost and counters

Write `F(m) = m² log₂ m` for the work scale of a 2-D FFT pair, `n` for
image side, `K` for joined output channels and `U` for candidate pixels.
For a shape of odd width `w_s`, [compact convolutions](../core/src/gemclean/convolver_body.rs#L161)
use side `p_s = min(2n, smooth(n + floor(w_s/2) + 1))` with factors 2, 3, 5, 7.

- **Default Fourier update.** [P10](p10-fourier-minor.md) scatters each
  channel's new amplitudes `C_k` and updates its map by
  `map_k ← map_k − IFFT(FFT(C_k) × beam_spectrum_k × shape_spectrum_s)`.
  The shape factor is absent at scale zero. The search image is the
  ordered weighted sum of the updated maps. One pair per channel on side
  `m = 2n`, including at scale zero, costs
  `O(K × (F(m) + n² + U))` per loop. The CLI defaults to f32 transforms
  with f64 maps. Zero input row pairs skip forward FFTs. All retained
  columns (normally `n + 1`) still transform both ways and all output
  row pairs are inverted. Channel lanes limit concurrency. A shape
  spectrum cache miss adds one `O(F(m))` build shared across channels.
- **Model.** Per major cycle, add one compact pair per channel per
  distinct nonzero scale with pending flux, at most `K × S` pairs, plus
  the model copy and sparse accumulation. Scale zero adds directly.
  [resolve_fourier](../core/src/gemclean/multiscale.rs#L295) falls back
  for Gaussians or kernels wider than their allowed border, and rejects
  forced Fourier there. In that fallback or with
  `-no-multiscale-fourier-resync`, add the shaped increments to the model
  **each loop** and recompute each map from the major residual minus the
  beam applied to the entire cycle's model change. This adds
  `O(K F(p_s))` for a shaped loop. [#158](minor-psf-158.md)'s optional
  `-minor-psf n` uses a window and an even smooth grid at least `1.1n`.
  It can change picks and needs Fourier. Leave it off.
- **Scale work outside resync.** Each shaped winner needs `K` compact
  map convolutions, plus `2K` on a twice-PSF cache miss. Each
  [peak search](../core/src/gemclean/multiscale.rs#L1460) costs up to
  `O(A n² + Σ F(p_s))` over `A ≤ S` active scales, summing only shaped
  scales on the integrated map. Masks can skip inverse rows or a whole
  search convolution. The beam cost scales with the **sum** of loop
  counts across scales, with no further factor of `S`.

Count `multiscale[0].sub_minor_loops` and reconcile with the per-scale
sum. [Generic resync counts](../core/src/gemclean/multiscale.rs#L2905)
stay zero. Per-scale resync seconds include integration. The run's
resync timer also includes Fourier model assembly. `resync_beam` is a
subset. These are elapsed times. Cycle-start searches precede the minor
timer, and summing parallel scale timers can double count work.

## 2. One proposed change

Keep the component batches of Clark (1980, A&A 89, 377), the scale basis
of [Cornwell (2008)](https://doi.org/10.1109/JSTSP.2008.2006388) and the
single-scale sub-minor loops of [Offringa & Smirnov (2017), §§2.2 and
3.7](https://academic.oup.com/mnras/article/471/1/301/3873955).
[Earlier ESO replay](scale0-loops.md) could certify continuing scale zero
at only 40 of 381 ends. A longer loop can change both candidates and
flux allocation. [The flux study](multiscale-flux-fix.md) also found that
total flux can hide local errors.

Target [the column pass](../core/src/gemclean/convolver_body.rs#L641)
identified in [#157](imaging-profile-157.md). Each task gathers eight
adjacent complex coefficients from each row and writes the first `n` rows
back after the column transforms. For full-band f32 the row stride is
`8(n + 1)` bytes, 16,392 on the cut and 38,408 on ESO. Even a sparse input
leaves dense write-back. [#632](resync-fuse-632.md) fused Högbom inverse
rows. Here `Combine::Sub` already subtracts in the last pass and the
channels can execute concurrently.

**Arm B, proposed `-multiscale-tiled-resync`, off by default.** In the
full-band `2n` Fourier beam pass only, store the same lane buffer in bands
of 16 rows. Within each band store successive eight-column blocks, each
in row order. Pack short tails without padding. A column task now walks
16 contiguous 64-byte row segments per full f32 tile before jumping
to the next band. Have the forward and inverse row pairs write and read
that layout directly, with disjoint writers and barriers between passes.
Keep the existing zero-pair marks, FFT plans, column order within each
transform, product grouping, casts, subtraction and channel sum order.
No extra image, transpose pass, skipped output rows or changed cache
budget. Keep the current path for every other convolution.

**Can it change results?** We expect no change on or off. A single bit
of difference fails the design. Row access could cost more than the
column pass saves. Whole-column zeroing was null in #157. Test this
layout once without tuning it on the cut.

## 3. Frozen arms and inputs

Use **R** (current layout) and **B** (R with the proposed switch) in
one release build. **P** is its pre-change parent built identically.
**W** is WSClean 3.7 as a black box, with `-gridder wgridder
-no-min-grid-resolution`. Generate each MS once, hash it and its truth
catalogue or model, and use the same read-only input across arms.
Both imagers use field 0, `DATA`, Stokes I, `-no-update-model-required`,
`-multiscale`, automatic scales, tapered quadratic, bias 0.6, sub-minor
gain 0.2, component gain 0.1, `-mgain 0.8`, padding 1.2, `dual` and
`-auto-mask-nmiter 2`. GeMClean uses f32 minor transforms, Fourier on,
`-minor-psf 2n`, no beam band limit, `-save-masks` and
`-multiscale-cache-gb 4`.

**Fixture first, quality only.** Repeat [#541 M](results/major-single-541/run.sh)
in dual mode, H4.ms from [the simulator](../examples/gemclean_bench_simulate.py)
with sky seed 20261204 and noise seed 20261214. Use 64 antennas, 2 h
at 8 s, eight channels over 1.3–1.5 GHz, 20 µJy noise, 1,024² at 1.5″,
one output channel, Briggs 0.5, gridder accuracy 1e-6, `-auto-mask 6
-auto-threshold 1 -niter 1000000 -nmiter 1000 -j 4`. Run P, R, B and W.

**Timed cut, one joined image.** Use [#157's disc](imaging-profile-157.md)
as `disc.ms` from [gemclean::sim::simulate](../core/src/gemclean/sim.rs).
Fix `Sky::Disc` (eight discs and 20 points), seed 7, with the simulator's
point and noise seeds `7 XOR 0x12345678` and `7 XOR 0x5555aaaa5555aaaa`.
Use MeerKAT 64, 90 dumps of 8 s spread over 6 h, 181,440 rows, RA 0 rad,
Dec −40°, eight channels starting at 1.30 GHz in 20 MHz steps, noise
0.01 Jy per real or imaginary part. Fix the image and simulated grid at
2,048² and 2″. Use uniform weighting, MF weighting, gridder accuracy 1e-4,
`-channels-out 8 -join-channels -auto-mask 5 -auto-threshold 1
-niter 100000 -nmiter 20 -j 16`, no spectral fit. Keep the component cap
even if binding as in #157. This is a development fixture for the same
beam operation as ESO. It cannot establish a gain on the real field.

## 4. Frozen measures and kill test

### 4.1 Exactness

Before timing, compare both layouts with `to_bits` on every channel map
and integrated pixel after each update, peak values, final models,
residuals, predicted misfit and staleness. Require equal pick indices,
scales, masks, stops and counts. Use seed 632, sides 33 and 64, one and
three channels (also a two-term fit), f32 and f64 transforms, one and
all lanes, scale zero and shaped updates, sparse and dense inputs, signed
zeros and reused buffers. Exercise the unchanged Gaussian fallback and
window path with the option absent. On both MSs require equal file sets
and SHA-256 of every FITS and mask JSON, P/R **and** P/B, same output
basename, every repeat. Require the same per-scale loop and component
counts. These checks cover the switch off and on.

### 4.2 WSClean 3.7 image bounds

Apply [#633 §4](compact-subminor-633.md) to **every** B/W comparison.
Report R/W alongside, including any shared miss. Require matching
auto-mask finishing iteration, major counts within one and total model
flux (whole plane) within 1% of W on both inputs. Read iterations from
the mask JSON and W log as in [#541](results/major-single-541/score.py).

- On H4, for every truth point ≥ 200σ require
  `|F_B − F_W| ≤ 0.02 |F_W| + 3σ √(2N/Ω)` for model flux in the same
  six-pixel-radius disc of N pixels. Use σ = 1.4826 MAD of W's central
  two-thirds residual and Ω its restoring beam area in pixels.
- On the joined cut use [imgdiff](results/cubical-oracle/imgdiff.py)
  on MFS products within **0.50°** of centre (half-width 0.569° here).
  Define each σ as 1.4826 times its residual MAD there. Require rms of
  the restored difference ≤ **0.10 σ_W** and both σ and restored peak
  within **1%** of W. Record the stopping reason and whether each imager
  reached the component cap.

### 4.3 Cost and decision

After the fixture passes, run W and P once on the cut, then R B, B R,
R B, one process at a time. Use glacier, native Windows, 16 threads
under the exclusive host lock for indicative cut timings. W runs in WSL
for quality alone. Allow 1–2 h staged, budgeting up to 5 min for each
of seven native cut runs and the rest for the fixture, oracles and scoring.

Use process user + kernel seconds across `run_multiscale_masked`, excluding
the initial and major visibility `residual` calls. Include setup, peak
searches, component work, model updates and diagnostics. Take process CPU
deltas around the whole beam pass across lanes, each resync through
integration and the cycle-end model assembly separately. Avoid summing
overlapping intervals. Record counts, CPU per update, total image CPU,
wall and peak working set. Keep `-multiscale-trace` off for timing.
Require three complete pairs under the lock. Retain any interrupted pair
in the record and repeat it in the same order. Never discard a slow pair.

- **Killed** on any B failure, divergence, non-finite product, difference
  under §4.1 or missed image bound. A shared image miss blocks this
  proposal too. Report it as a baseline discrepancy.
- **Not decided** if inputs, controls, oracle evidence or valid timing
  pairs are missing and no failure above is established.
- **Survives** only with all the above checks met, unchanged resync counts
  in every pair, median paired B/R for beam CPU per update < 1 and
  median of the three paired **deconvolution CPU B/R ratios ≤ 0.95**. Otherwise
  **killed**, recorded as a speed null even if the beam alone improves.

## 5. Estimates before the test

**Resync share of deconvolution CPU, estimated at 45% on an ESO final
image and 55% on the disc.** These use recorded wall fractions as proxies,
assuming similar worker utilisation inside and outside resync and little
time in the untimed setup and diagnostics.

| Existing multiscale run | Updates × channels | Beam wall | All resync wall | Minor + resync wall | Resync share |
| --- | ---: | ---: | ---: | ---: | ---: |
| [ESO control C](results/coarse-scales/eso137/reports/C-report.json), f32, 8 threads | 809 × 6 | 534.6 s | 610.3 s | 724.0 + 610.3 s | 45.7% |
| [#157 disc](imaging-profile-157.md), f32, 4-core container | 342 × 8 | 69.6 s | 75.9 s | 61.5 + 75.9 s | 55.2% |

In [ESO control C](coarse-scales.md) the nine scale timers sum to 592.3 s
of updates, leaving 18.0 s of cycle-end assembly across seven majors.
The beam alone accounts for 40.1% of minor plus resync wall time.
Expect roughly **800** updates for a similar final image in either arm.
Depth varies over selfcal rounds. The table does not measure the weekly run.

**Disc forecast, per image on glacier at 16 threads.** Expect **342**
updates in each arm, **2,736** beam FFT pairs and about six major cycles.
As a rough CPU scale use #157's one-thread 0.10 s per channel convolution,
or 274 CPU-s for R's beam work. Scaling by the disc wall fractions gives
about **300 CPU-s resync and 540 CPU-s deconvolution** for R. Assume
half the beam CPU goes into columns (motivated by the different f64
[joined benchmark](resync-fuse-632.md)) and the layout saves a quarter
of that after paying for row access. At unchanged counts this saves about
34 CPU-s, giving B **240 CPU-s beam, 265 CPU-s resync and 506 CPU-s
deconvolution** (B/R ≈ **0.94**). The 5% bar needs about 10% off beam CPU
alone. Hardware, contention and the fraction spent moving columns could
erase the saving. None of these CPU figures is a timing.

## For the coordinator

Review the scope and the oracle bounds before implementation. Keep raw
products under `D:\rang\outputs\multiscale-resync\<run>` and link compact
receipts here with commands, versions, input and output hashes, seeds,
counts, CPU, wall, memory and all failed or null arms. Log pipeline walls
in [tool timings](tool-timings.md). This is an engineering test under the
[evaluation ladder](eval-ladder.md). A pass supports only a cut result.
Any numerical change fails this design and needs a separate proposal,
off by default with byte identity off, before the batch route. Leave
full-size timing and any default decision to the coordinator and Gijs.

## Review (Claude, glacier, 2026-12-23)

Accepted as the plan for an engineering test. Arm B must be bit-identical,
so it needs no option off by default: if §4.1 holds, B replaces the
current layout and the switch exists only for the paired timing. The
expected gain (B/R ≈ 0.94) is close to the 5% bar, so a null is likely
and is to be recorded as one. Nash timings on the R0s or ESO cut come
from the coordinator after the glacier cut, as for #632.

## Amendment 1, 2026-12-23, before any timing

This amendment is post hoc to the four-thread exactness checks below
and precedes the first paired timing. The shared-lock elapsed times
do not count. It supersedes the timing schedule and budget in §§3 and
4.3 and the choice of cut for nash in the review.

### Timing host and thread counts

Use the **same §3 joined disc** on both hosts. Timings on glacier
(native Windows) are indicative only. **The merge decision uses nash
(Linux).** The coordinator puts these runs at the back of the nash
queue. On each host take the exclusive lock and run one process at a
time. Keep H4 at `-j 4` for quality, the parent and oracle checks in
§§4.1–4.2 and the interrupted-pair rule in §4.3. Check bytes and counts
against the local control on every repeat.

For each host and thread count, report both arms' **deconvolution CPU
and wall seconds** over the same §4.3 intervals, each paired B/R and
the median of the three ratios for each measure. Also report beam CPU
per update as in §4.3. Lower CPU per update at one thread indicates a
cheaper update even without competing workers. A gain confined to 16
threads is consistent with less memory contention, though timings alone
cannot establish the cause.

Apply the 5% test to the **median paired deconvolution CPU B/R** in
each series. Report the two verdicts separately even when they disagree.

| Result | Pair order on each host | 5% test | Required for merge on nash |
| --- | --- | ---: | ---: |
| Single-core (`-j 1`) | R B, B R, R B | ≤ 0.95 | ≤ 1.01 |
| Multithreaded (`-j 16`) | R B, B R, R B | ≤ 0.95 | ≤ 0.95 |

**The 16-thread result decides**, subject to no single-core regression
above 1%. Keep §4.3's median paired beam CPU per update B/R < 1 at
`-j 16` on nash. Unchanged counts, exactness and image bounds remain
mandatory. Missing nash evidence leaves the decision open unless a
failure already kills the proposal.

### Options considered and rejected

These are estimates from snelkat's code and earlier cuts. The quantities
saved differ across options and cannot be added. Any option that changes
the image needs a separate science proposal.

- **Run longer at scale zero.** In the [ESO replay](scale0-loops.md)
  scale zero won again after 244 loops. Skipping all 244 updates would
  save at most about 12% of image wall time. Raising `-multiscale-gain`
  changes which candidates compete and when other scales can win.
- **Use a PSF patch and defer the full update.** Candidates already get
  the full PSF update at scale zero. The same replay could certify the
  leading scale at only 40 of 381 ends, worth about 1.9% of image wall
  time even before patch costs. Both approaches change the update count.
- **Shrink the beam grid.** A [1.5n grid](speed-research-2.md) saves
  44% of grid points but aliases distant sidelobes. The existing
  [`-minor-psf n` window](minor-psf-158.md) suggests about 50% less
  beam wall time on the disc (ratio 0.502, just above its 0.50 limit).
  It changed model flux and remains a separate opt-in test.
- **Coarsen only large scales.** Scales ≥ 89 px accounted for
  [107 of 337 disc updates](results/multiscale-resync-635/exactness.json).
  Halving each grid dimension there saves about 24% of all beam grid
  points (`¾ × 107/337`) but drops spectral detail. On ESO, even
  [restricting component centres](coarse-scales.md) while retaining
  full-grid resyncs gave on-source rms differences of 4.69σ and 5.28σ,
  above the 1.55σ limit.
- **Transform fewer columns.** [`-beam-band`](beam-band-131.md) suggests
  a few percent of image wall time (4.5% on dev-img-3k, below its 5%
  bar). It changed the component count at threshold and the image bytes.
- **Prune the column FFTs.** The
  [convolver](../core/src/gemclean/convolver_body.rs#L687) already skips
  zero input row pairs. Exploiting the zero-padded half of each column
  and discarding half the inverse outputs earlier would need a new FFT
  plan. Even saving one of 12 radix-2 stages each way at length 4,096
  gives about 2% of deconvolution CPU if all column time goes to
  equal-cost stages (`0.51 × 0.5 / 12`, §5). Actual savings and rounding
  are unknown.
- **Choose faster FFT lengths.** Expect no saving on the disc beam,
  already a power of two. [#157](imaging-profile-157.md) changed the
  compact grids instead, saving under 1% of the run in scale work and
  changing the loop count from 342 to 347.
- **Cache the beam times the shape.** On a shaped update this could
  [cut spectrum reads](imaging-profile-157.md) from 12 to 8 bytes per
  coefficient. At 4,096 × 2,049 complex f32 values per product, eight
  channels and six used nonzero scales would take 3 GiB just for those
  products. Defer until the saving after cache evictions is clear.
- **Fuse channel integration into inverse rows.** Subtraction is already
  fused (§2). Even eliminating *all* non-beam resync work on the §5 disc
  would save only `(75.9 − 69.6) / 137.4 ≈ 4.6%` of minor plus resync
  wall time. Preserving channel order also constrains parallel lanes.
- **Offload the FFTs.** Expect no wall saving with a transfer per
  convolution. On glacier [P12](p12-gpu-conv.md) took 132 ms for one
  f32 GPU beam convolution at 4,096² against 81–82 ms on 16 CPU threads.
  Keeping maps on the GPU would require a separate implementation and
  numerical checks.

## Results (2026-12-23)

**Implementation, #635.** The row-major buffer separated successive
eight-column reads and writes by a full row (16,392 bytes on the disc).
B packs each block across 16 rows in the existing lane allocation.
Forward tasks own whole bands, column tasks own disjoint blocks within
each band, and inverse pairs read their two rows directly into FFT
scratch. Each pass joins before the next starts. Both tails use their
actual lengths. The FFT plans, order of values in each transform, product
grouping, casts, subtraction and ordered channel integration are unchanged.
The effect on CPU time remains unknown.

**Unit exactness.** All three [tests](../core/src/gemclean/multiscale/resync_tests.rs)
passed on glacier. The seed-632 comparison runs at sides 33 and 64 with
f32 and f64 transforms. For each combination it tests one channel, three
channels with one or three lanes, and the same joined cases with a
two-term fit (20 pairs). A diagonal measurement supplies independent major
residuals on both sides, including the odd side. Both scale zero and
shaped scales made picks in every pair.

After each update we compared every map pixel, integrated pixel and
stored scale peak by `to_bits`, plus peak indices, scale, activation and
masks. The final checks cover every pick and its peak and scale, channel
and integrated models and residuals, misfit, predicted change and
staleness, masks, stops and counts. Lane counters checked the number of
tiled calls after each update, including zero on the Gaussian fallback
and window controls. A separate sequence with a nontrivial beam used the
same lanes for signed zeros, dense input and sparse first/last rows,
each with and without a shape.

**Fixture protocol.** The daytime check ran P, R and B once per input
on glacier (native Windows, shared lock, four slots and 8 GB, `-j 4`
on both). P is `d2a2d3e2`, the proposal commit with the code of
`44ef721b`. P and the common R/B executable used
`cargo +1.100.1 build --release --locked --manifest-path core/Cargo.toml --bin gemclean`
and the repository's x86-64-v3 flags. R sets
`SNEL_MULTISCALE_ROW_MAJOR=1`. B leaves it unset per the review above.
Only the full-band 2n Fourier beam subtraction uses the new layout.

Raw files are in the assigned worktree under `outputs/635/`. H4 uses
`examples/gemclean_bench_simulate.py` with the §3 seeds, Python 3.13.16
and NumPy 2.5.5. It wrote 1,814,400 rows. Its 2,000-row DFT check gave
a relative difference of 1.21e-14. The [disc generator](../core/examples/disc635.rs)
sets the 8 s dump interval independently of the 6 h track and writes
the simulator's truth pixels as little-endian f64 in row order.
Build it with `--example disc635` in the same release build. It wrote
181,440 rows with seed 7 and the §3 frequencies and noise.

**File exactness passed.** Each MS was generated once. Its file hashes
matched the initial manifest after every run. With basename `img` in
`{H4,disc}/{P,R,B}/`, both P/R and P/B matched on the file set, SHA-256
and direct byte comparisons of every FITS file (including the saved
masks) and `img-mask.json`. All FITS pixels were finite. Each run ended
normally. The per-scale loop and component counts matched and summed
to the reported totals. The table gives the common values.

| Input | FITS | Mask JSON | Updates | Components | Mask finished | Majors | Stop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| H4 | 6 | 1 | 601 | 39,591 | 5 | 6 | Threshold |
| Disc, eight joined | 46 | 1 | 337 | 100,000 | 6 | 6 | Component cap |

The disc had 2,696 beam FFT pairs. All three arms had five fewer
updates than the estimate from #157. The reason for the difference
from that earlier run is unknown. The cap was kept as specified.

The [receipt](results/multiscale-resync-635/exactness.json) gives the
commands, executable, input and truth hashes, per-scale counts and
product hashes. Each manifest hash covers UTF-8 lines of hex SHA-256,
two spaces, relative path with forward slashes and LF, sorted by path.
The [wall log](tool-timings.md) records the shared runs. One indicative
reading on the disc was **40.43 s elapsed** for B's `resync_beam`
across all 337 updates (glacier, Windows, four threads, shared lock).
It excludes integration. There is no paired CPU measurement.

**Checks.** The Windows quick check (`outputs/check/20261223T152655Z-quick.log`,
823 s, `--quick --linux off`, CI's release settings of LTO off and 16
codegen units for checks only) failed at the gain-hash gate. Its seven
archived inputs were absent. Ruff, formatting, Clippy with warnings
denied, root tests (23 passed, one ignored), core tests (538 passed,
six ignored), the extension build and the Windows output-hash gate
(33.2 s) passed. Pytest was scoped with `--pytest-paths` to the nine
`test_gemclean*.py` files, `test_w4_1_receipts.py` and the CLI page
help check (39 passed). The full Python suite and Linux leg remain open.

### For the coordinator

**Kill test not decided.** §4.1 passed here at four threads. The
WSClean 3.7 checks in §4.2 and Amendment 1's exclusive pairs at one and
16 threads remain open on glacier (indicative) and nash (decisive).
Recheck file identity and per-scale counts in each pair. Use the same
binary for R and B on each host with the environment setting above.
Collect process CPU and wall deltas over matching intervals. The archive
gate needs a checkout with its inputs.
