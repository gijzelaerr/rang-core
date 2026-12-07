# Speed research 2: what is left after P0-P12, and where the maths can still help (2026-12-05)

Status: **research note, nothing built, nothing run.** Branch `speed-research-2`
from `main` `28d28a45`. Desk work: the repository's own records, run reports
already on disk, code reading and a literature check. Every figure is **[M]**
(read from a run's own files, path given) or **[E]** (estimated here). An
estimated saving is not a result. Each item that goes ahead needs its own note
frozen before the code (`docs/agents/propose-and-measure.md`); most are
engineering changes with a written tolerance (AGENTS.md "Claims"), not science
claims.

The owner's question (2026-12-05): think beyond the obvious, look at related
fields, improve the maths, reduce the number of major cycles. This note is the
delta against [speed-research.md](speed-research.md) (2026-11-30) and
[clean-major-cycles.md](clean-major-cycles.md) (2026-11-02): it does not
repeat them.

## 0. Result in ten lines

- **The profile has moved.** On yesterday's real run (ESO 137-006, 1 h, L band,
  4,800², 6 channels joined; section 2) imaging is 81 % of the whole chain and
  **67 % of an image is f64 FFT convolutions inside the multiscale minor loop**;
  gridding (7 major cycles) is 9 %.
- **Major cycles: the count is the schedule.** 7 cycles =
  `ln(DR)/ln(1/(1 − mgain))` + the auto-mask phase. The exact pass moves the
  working residual by 1.3-1.8 % of the cycle's peak in the first two cycles and
  6-15 % later, against `-mgain 0.8`'s 20 % (section 3). Going from 7 to 3
  saves about 5 % of an image at this size. A cycle is
  cheap; what is expensive is the 817 sub-minor loops, each about 1.3 s of FFTs.
  The cycle count becomes the lever again only where gridding dominates (full
  tracks, facets); section 3.
- **GeMClean pays for a near-exact minor cycle and uses part of it:** the 2n
  beam is 27 % of an image in the resync. Its build was 40 % of the wall on one
  5° UHF cut (300 s of data, 2 cycles forced; the full-size share is not
  known). How much of the 2n grid the early cycles need is a stage 0 (N6b).
- **Nine new items** (section 4), none in the earlier notes. Ranked first:
  single-precision FFTs for increments and peak searches (N3, 20-30 % of an
  image [E]); twice-convolved PSFs of large scales held decimated (N2, up to
  12-15 % where the memory limit binds, nothing where it does not [E]); the beam on a smaller cyclic grid or band-limited by default (N6,
  10-15 %, more on wide fields [E]); scale evaluations skipped on a provable
  bound instead of radler's heuristic (N4, 2-5 % [E]); the previous round's beams in the next
  selfcal round (N1, 3-4 % here, more on wide fields [E]; its byte-identical
  form was checked and does not apply: the PSF differs in every round [M]).
- **One instrumented run feeds four of them** (section 5): per-scale timers and a
  per-loop trace. Nothing should be built before it.
- **Prior** (this repository's record): tolerance-class engineering changes
  pass regularly (P1, P2, P5, P10); result-changing strategy changes failed
  (P3, P6); nulls happen (P11 twice, P12). N1-N4 and N6 are of the first kind.

## 1. Ledger: what is already decided (do not redo)

| Idea | Note | State |
| --- | --- | --- |
| Duplicate image (H1), core averaging (H2), cache to memory (P1), n+K scale grids (P2), predict recurrence (P5), one-pass replay (P8), Fourier resync (P10), channel-parallel convolutions | [run-speed](run-speed.md), [p10-fourier-minor](p10-fourier-minor.md) | **merged** |
| Cap the empty large scales (P7, `-multiscale-max-scales`) | speed-research 2 | option exists; **not set in the showcase run** (`max_scales` 0: scales of 827 and 1,654 px active, 0 components) |
| No MODEL_DATA/CORRECTED_DATA in selfcal (P9: `write_model: false`, `apply_in_imager`) | [selfcal-io](selfcal-io.md), selfcal-strategy "For the coordinator" | **merged** |
| Shallow intermediate rounds (P3), warm start (P6), all three together | [selfcal-strategy](selfcal-strategy.md) | **failed their gate** (flux median 0.979; scatter 1.18 % and 1.09 % against 1 %) |
| Selfcal on a channel-averaged copy (P4) | same | failed on M4 only, a faulty frozen measure; **worth one retest** on new data |
| Parallel deconvolution in subimages (P11) | [p11-parallel-deconv](p11-parallel-deconv.md) | **null twice** (1.21× at best against 2.0×) |
| GPU FFT convolutions (P12), GPU gridding (#12) | [p12-gpu-conv](p12-gpu-conv.md), [gpu-grid](gpu-grid.md) | **null** on the RTX 4070 Ti |
| Cache split by rebuild cost | p10 9.7 | **null** |
| Close-to-threshold stop (`-stop-tolerance 0.02`) | [gemclean-stop28](gemclean-stop28.md) | −1.25 cycles; **ships off** |
| Certified cycle rules; measured-bound rule; optimisation phase | [clean-major-cycles](clean-major-cycles.md) | **more** passes (7-30; 2-8; 6-10) |
| 2n PSF run to the threshold | same; [g5-multiscale](g5-multiscale.md) | 2-3 passes on simulations; GeMClean's own rule without `-mgain` took 3 on S2 and H4. **The pipeline passes `-mgain` explicitly, so it is not used** |
| Visibility-free Gram major cycle; proximal solver on it | [gridder-theory](gridder-theory.md), [gram-solver](gram-solver.md) | does not pay at 5-7 cycles; 11-21× the instructions |
| Learned proposals, masks, gain warm start | dl4a, dl4b, dl4c | **F or null** |
| pfb `sara` against GeMClean | [rml-gap](rml-gap.md) | worse on 4 of 4 |
| BDA for gridding | [gate3c-averaging](gate3c-averaging.md) | 8-13 % of gridding only |
| `-beam-band` (band-limited resync) | [gemclean-speed](gemclean-speed.md) G1 | 11-16 % on H2, H3, 4-5 % on S1, **kept off**; measured before multiscale and P10 |

## 2. The profile on main, 2026-12-05

### 2.1 A 1 h L-band scan [M]

`D:/rang/outputs/20261205-eso137-showcase/lband/run/` on glacier
([eso137-showcase.md](eso137-showcase.md)): 512 channels, 61 antennas,
`rang-core run` then `rang-core selfcal` (Sp, Sp, Sa at 60 s), GeMClean 4,800²
at 1.5″, 6 channels joined, multiscale, auto-mask 4, auto-threshold 1,
`-mgain 0.8`, memory limit 31, 8 threads (the report's `threads`). **A shared host: these are shares,
not timings.** Stage walls from [tool-timings.md](tool-timings.md) and
`selfcal/summary.json`:

| stage | seconds | share |
| --- | ---: | ---: |
| flag | 510 | 7.2 % |
| calibrate | 224 | 3.2 % |
| apply | 115 | 1.6 % |
| selfcal: four GeMClean images (1,173, 1,411, 1,490, 1,628) | 5,702 | **80.9 %** |
| selfcal: three solves | 257 | 3.6 % |
| selfcal: three applies | 222 | 3.2 % |
| selfcal: models | 4 | 0.1 % |
| **total** | **7,044** | |

Inside the final image (`final/image-report.json`; 7 major cycles, 432,331
components of which 359,056 at scale 0, 817 sub-minor loops, 15,734
convolutions, 485 twice-convolved PSF sets built for 7 used scales):

| part | seconds | share of 1,628 |
| --- | ---: | ---: |
| resync, beam convolutions (2n grid, f64) | 434 | 26.7 % |
| twice-convolved PSF builds (cache thrash) | 261 | 16.0 % |
| `find_maxima` (one convolution per active scale and loop) | 215 | 13.2 % |
| map convolutions | 166 | 10.2 % |
| resync shape, convolver builds | 10 | 0.6 % |
| **FFT convolutions, sum** | **1,086** | **66.7 %** |
| inner loop without the builds (components 495 − 261, positions 21) | 255 | 15.7 % |
| resync, the rest | 36 | 2.2 % |
| major cycles (7) and the first dirty image | 141 | 8.7 % |
| PSF and beams | 69 | 4.2 % |
| read, weights, write | 37 | 2.3 % |

The other three images have the same shares within a few points. The two
largest scales (827 and 1,654 px) took 0 components in all four images; how
often `activate()` still had them convolved is not in the report (section 5,
step 1). The twice-convolved builds depend on the memory limit: P10's set a
(6,144², limit 44) built 6 sets in 3.5 s, set b (limit 20) 170 in 100 s.

### 2.2 A 5° UHF image on a small cut [M]

`research/results/p10-fourier-minor/timing-results.json`, run `a-on1`
(glacier, exclusive, `-j 16`): 6,144² at 3″, 4 channels, 74,214 rows, 2 major
cycles by `-nmiter 2`, memory limit 44. Wall 777 s: **PSF and beams 307 s
(40 %)**, minor 169, resync 167, major 77, first dirty image 21, write 20.

The PSF build is not gridding (the dirty image of the same data is 21 s). It
is the w-stack of the 2n grid: 4× the pixels and, since the number of w-planes
grows with the field's area, about 4× the planes, so about 16× a dirty image
[E: 21 × 16 = 336 against 307 measured]. On the 2° L-band field of 2.1 the
same phase is 4 %. D's round 1 on the 0.4.0 wheel had 661 s of it per image
([speed-research.md](speed-research.md) 1.2).

### 2.3 What is not known

**No full-size profile of current main exists.** D ran on 0.4.0 (50.7 h); H ran
the gate chain, not a profiled `rang-core run`. After H2, P8, P5 and
`write_model: false` the calibrate and selfcal-solve shares at 4,096 channels
are unmeasured; dev-smoke gave calibrate 16.9× and the whole chain 5.7×
([run-speed.md](run-speed.md) 8.3) on 256 channels. The first measurement to
ask for is one `tools/dev_bench.py` pass of dev-cal and dev-img-3k on nash with
the report's timers, before anything in section 4 is ranked for UHF.

## 3. Major cycles, answered with numbers

- **Share now.** 130 s of 1,628 for 7 cycles (18.6 s each) [M]; with the first
  dirty image 8.7 %.
- **Why 7.** [clean-major-cycles.md](clean-major-cycles.md) finding 1: "mgain
  sets its own count". Peak 52.3 mJy, residual σ 17.8 µJy, threshold 1σ, so
  DR 2,940; at `-mgain 0.8` each cycle lowers the peak fivefold:
  ln 2,940 / ln 5 = 5.0, plus the auto-mask phase and the last check [E for
  the 2] = 7. At `-mgain 0.9` the same sum gives 3.5 + 2, D's 4-5.
- **How much of it is accuracy [M].** Two measures from the report's cycles. In
  misfit, `gap_relative` is 2.1e-4 at most. Pointwise, which is what binds
  (clean-major-cycles 6.3), `stale_linf` is the largest difference between the
  minor cycle's working residual and the exact one at the cycle's end: 0.67 mJy
  on a 52.3 mJy starting peak (1.3 %), 0.19 on 10.3 (1.8 %), then 6.0, 11.2,
  12.4, 14.7 and 10.9 % in cycles 3 to 7, where the peak is within a factor of
  30 of the noise and the 1e-4 single-precision gridder shows. So the first two
  cycles have a tenfold margin under `-mgain 0.8` and the later ones less than
  twofold: the early cycles could be merged, the late ones not on this
  evidence.
- **Ceiling.** 7 → 3 cycles would save 4 × 18.6 = 74 s, **4.6 % of the image**
  [E]; merging only the first two or three, 1-2 %. On the UHF cut 2 cycles are 77 s of 777.
- **Already measured here:** 2-3 passes for a 2n PSF run to the threshold
  (512² and 1,024² simulations, Högbom); 3 cycles for GeMClean multiscale
  without `-mgain` on S2 and H4; −1.25 cycles from `-stop-tolerance 0.02`.
  **Not measurable as configured:** the measured rule is refused with
  `-auto-mask` (`core_config.py`: radler's mask stages are defined on
  `-mgain`), so every pipeline image runs on `-mgain`.
- **Where the count matters again.** When gridding is the larger share: a full
  track at 4,096 channels, IQUV, and above all facets with per-facet gains
  (each facet a predict and a grid). There the levers are, in order: the
  a higher or boosted `-mgain` in the first cycles (N6a), CG or momentum on
  the major-loop update (section 6), `-stop-tolerance`, and
  early cycles on a subset of the data (N8).
- **What limits "one pass".** Not the misfit gap but single pixels: after the
  first pass the exact peak is 15.6-24.2 mJy against a 15 mJy threshold
  (clean-major-cycles 6.3). And with `-wgridder-accuracy 1e-4` in single
  precision the exact inner peak can end up to 25 % above the threshold
  whatever the rule ([clean-overview.md](clean-overview.md) decision 3). Two
  to three is the floor on this record.

## 4. New items

Savings are shares of the image wall on 2.1's profile unless stated, all [E].
Classes as in speed-research: **B** byte-identical, **T** a written tolerance
against main, **G** a quality comparison.

### N1. Reuse the beams across selfcal rounds (T; the byte-identical form does not apply)

A phase or amplitude solve changes CORRECTED_DATA, not uvw or weights. If the
flags did not change either, the PSF and the 2n beams of round r+1 would be
the bytes of round r and could be kept under a hash key.

- **Checked on 2.1's run [M]: the key would never have matched.** The SHA-256 of
  every `image-*-psf.fits` differs between all four images
  (`selfcal/summary.json`). The cause was not traced; the likely one is
  solution flags applied in the imager, which change the weights' support each
  round. So the byte-identical form saves nothing on this run.
- **What remains is a tolerance form.** The 2n beam is only the minor cycle's
  operator: a beam from the previous round, wrong by the few rows flagged
  since, raises the Gram gap and nothing else, since every major cycle is
  exact. The `n × n` PSF that is written and fitted for the restoring beam
  still has to be this round's; that is one dirty-image-sized pass, not the
  16× of 2.2.
- Saving: 3 × about 70-85 s of 6,195, **3-4 % of the selfcal stage** on 2.1; on a
  5° UHF image the 2n build is 40 % of a 2-cycle image and 661 s per image on
  D, so two of three images lose most of it.
- Stage 0: on a dump of two rounds, `stale_linf` over the peak and the cycle
  count of round 2 run with round 1's beams. Go on the same rule as N6b.
- Effort 2-3 days. Prior art: WSClean `-reuse-psf` (section 6).

### N2. Twice-convolved PSFs of large scales held decimated (T)

The sub-minor loop subtracts `B ∗ S_s ∗ S_s` (per channel, `n²` f64: 1.1 GB a
set at 4,800², 6 channels) at the tracked positions. Seven used scales need
7.7 GB; the cache held 7.4 GB in three parts, so two sets fit and **485 sets
were built** in one image, 261 s [M]. P10 9.7 showed no better split of the same
bytes. The bytes themselves can shrink:

- `B ∗ S_s ∗ S_s` is smooth on the scale `s√2`. Held on a grid decimated by
  `d ≈ s/6` (2, 4, 8, 16, 32, 64 for scales 13 to 414) and read with cubic
  interpolation, the six sets take 0.37 GB instead of 6.6 GB. Every set then
  stays cached: about 7 builds instead of 485.
- Or, simpler and weaker: hold the sets as f32 (twice as many fit).
- Saving: most of 261 s less the interpolation in the inner loop (large scales
  are 17 % of the components): **12-15 % where the limit binds**, as here at
  limit 31 and at the default limit of 8; about nothing at a roomy limit
  (2.1's last line). The control arm is simply a larger cache.
- The interpolation error adds to the Gram gap (now 2e-4) and is removed at
  the next exact pass; components are no longer the same bits, as with P2.
- Stage 0 (no product code): from a dump, the max error of the decimated,
  interpolated set against the exact one per scale and `d`; go if below 1e-3 of
  the set's peak at a total under 1 GB. Then a trace replay for the build
  count, as P10 9.7 did.
- Effort 3-5 days.

### N3. Single precision where the value is an increment or a search (T)

Every minor-loop FFT is f64 (`rustfft`, `Convolver` in
`core/src/gemclean.rs`). Three of the four uses do not need it:

- **The resync** adds `B ∗ S ∗ C` for the loop's new components to an f64 map
  (since P10 an increment, not a rebuild). An f32 transform's error is
  relative to the increment, not to the map: iterative refinement, safe at any
  dynamic range. 434 s.
- **`find_maxima` and the map convolutions** produce convolved copies that are
  searched for peaks and read for component values; the residual itself is
  not rounded. An error of 1e-7 of the local peak moves a pick or a value at
  that level, and the next exact pass sees the model as placed. 381 s.
- **The twice-convolved sets** (N2).
- The f64 residual at each major cycle is untouched, so the final residual and
  the stop are as exact as today.
- Saving: f32 transforms of this size are memory-bound, so the gain is from
  half the bytes and twice the SIMD lanes: 1.5-2× on 1,086 s [E], **20-30 %**,
  and the spectra and convolvers take half the cache.
- Stage 0: `p10_bench`-style micro-bench of `rustfft` f32 against f64 at
  9,600² and at the compact sizes, `-j 12` and `-j 16`, exclusive; go at 1.5×.
  Half a day.
- Risk: a field with DR above about 1e6, where an f32 peak search of the full
  map is coarser than the noise; the option stays switchable and the note
  writes the DR bound.
- Prior art: section 6. Effort 3-5 days after the go.

### N4. Scale evaluation skipped on a provable bound (T against today's heuristic)

Each loop convolves the integrated map with every active scale to find the
next scale (215 s). Which scales are active is radler's `ActivateScales`, a
test on stale maxima. After a loop at scale `s`
with components `c_i`, the map at scale `j` changes by
`−Σ_i c_i (B ∗ S_s ∗ S_j)(· − p_i)`, so its peak moves by at most
`κ_sj Σ_i |c_i|` with `κ_sj = max |B ∗ S_s ∗ S_j|`, one number per pair of
scales, computed once. Keep for each scale an upper bound `U_j` (last exact
peak plus the accumulated `κ Σ|c|`) and recompute a scale only when
`bias_j U_j` could reach the best exact biased peak. The selection is then
that of evaluating every scale in every loop, provably; it need not equal
today's, which rests on the heuristic.

- Related to lazy greedy selection (CELF), but that rests on submodularity,
  which matching pursuit lacks; here the bound is the triangle inequality on
  the update. No published use for CLEAN scales was found (section 6).
- GeMClean already copies radler's `ActivateScales`, which skips scales on
  their stale maxima without a bound (section 6), so part of this is taken.
  What the bound adds: the skip becomes exact, and it can hold a scale out for
  longer than the heuristic dares. Saving beyond today's: **2-5 %**, to be read
  from the trace.
- The bound is one line of the triangle inequality and fits the Lean
  development in `formal/` (the same shape as `Clean.gapForm_le`).
- Stage 0: a per-loop trace (selected scale, each scale's exact peak, the
  loop's `Σ|c|`) and the `κ` matrix from a dump; count offline how many
  convolutions the rule skips. Go at 30 % of `find_maxima`.
- Effort 2-3 days after the go.

### N5. Sub-minor loops that end when the selection can change (T, research)

A loop ends when the scale's peak has fallen by `sub_minor_gain` 0.2 (radler's
rule), hence 817 loops and about 1.3 s of transforms each. With N4's bounds
the loop can instead run until another scale's bound reaches the current
scale's peak: when one scale dominates (scale 0 holds 83 % of the components)
loops get longer and fewer; when scales compete it reverts to today's
behaviour. For scale 0 the tracked subtraction uses the PSF itself, so inside
the position set the loop is exact Clark.

- Saving: unknown; the trace of N4's stage 0 gives the loop count the rule
  would produce. Cheap first arm, config only: `sub_minor_gain` 0.2, 0.35, 0.5
  on one real image.
- Risk: DD12 found multiscale sensitive in a loop ([dd12-msclean.md](dd12-msclean.md));
  a different sequence of scales can change the model's character, and
  WSClean's own help calls 0.2 already a sign of instability (section 6).
  Class T with the image tolerance of P2, then one gate image. Low prior.

### N6. Use the exact beam, or stop paying for it

The resync convolves on the 2n grid so that the beam never wraps. Pointwise the
working residual is then within 1.3-1.8 % of the exact one in the first two
cycles, where `-mgain 0.8` allows 20 % (section 3).

- **N6a, use it (config, G-lite).** `-mgain` 0.9 and 0.95 (the measured rule is
  refused with `-auto-mask`), or a first-cycle boost as WSClean's
  `-mgain-boosting`, on the showcase MS and on dev-img-3k: cycles, wall,
  `stale_linf` per cycle, model flux, residual rms, compact fluxes. Saving
  1-5 % here (section 3), more where gridding dominates.
- **N6b, pay less (T).** The beam on a cyclic grid of 1.5n: offsets up to
  0.75n stay exact, and only pairs of sources more than 0.75n apart along an
  axis see an aliased far sidelobe. Transform points fall to 0.56×: resync
  beam 434 → about 245 s, **10-12 %**; and the PSF build falls from about 16×
  to about 5× a dirty image (2.25× pixels, 2.25× planes), which on the 5°
  cut is 307 → about 100 s (25 % of that 2-cycle run; less of a full image). The gap rises; by how much
  is the stage 0.
- **N6c, `-beam-band` as the default (T, exists).** Measured at 11-16 % on H2
  and H3 before multiscale and P10, kept off for lack of a settled timing. The
  resync is now 27 % of a multiscale image; one exclusive pair on S3 and
  dev-img-3k re-reads it.
- Stage 0 for N6b: on a dump, `stale_linf` over the cycle's peak and the cycle
  count at 2n, 1.5n and 1.25n with `-mgain 0.8`; go if the ratio stays under
  half of `1 − mgain` in every cycle and the count is unchanged. The late
  cycles' 11-15 % leave little room, so the likely form is a 1.5n beam for the
  early cycles only.
- N6a and N6b pull in opposite directions; the dump decides which one a field
  gets. Effort: N6a and N6c a day each; N6b 3-5 days.

### N7. Large scales on coarse grids (T, research)

`B̂ Ŝ_s Ĉ` is low-pass for a scale of `s` pixels: the increment of a
large-scale loop, its convolved maps and its maxima can be computed on a grid
decimated by about `s/6`, at `1/d²` of the transform cost, and brought to the
full grid only when a fine scale is next evaluated (N4's bounds say when). In
tomography and MRI this is multigrid or multilevel reconstruction; in radio,
Wakker and Schwarz's multi-resolution CLEAN (1988) and section 6.

- Ceiling: unknown until loops and seconds are split by scale. If loops are
  spread evenly over the seven scales [E, not measured], six sevenths of the
  transforms are at scales of 13 px and up: **30-50 %**.
- Risk: the tapered quadratic is compact, so its spectrum has a tail; the
  truncation is an error per loop, removed at the exact pass. Weeks of work.
  Only after the per-scale split says the ceiling is real.
- 2026-12-07: closed as a null. Stage 0 ([coarse-scales.md](coarse-scales.md) 3c): centres on
  a lattice change the ESO 137-006 image by 4.7σ (`s / 13`) and 5.3σ (`s / 6`) rms on source
  against 1.55σ allowed.

### N8. Early major cycles on a subset of the data (T)

Tomography's ordered subsets: a pass that only has to be right to `1 − mgain`
of the peak does not need every visibility. Cycles before the last grid every
k-th integration (or one channel in k); the last cycles use all data, so the
final residual is exact. Noise in a 1/k pass is √k higher, harmless while the
peak is far above it.

- Saving: at most the gridding share: 5 % here, the larger part of an image
  where gridding dominates. Exclusive with N6a (fewer cycles leave none to
  subsample).
- Prior art in radio: DDFacet's sparsification (section 6). Park until a
  profile shows gridding above 25 %.

### N9. The flag stage (profile first)

510 s, 7.2 % of 2.1 and the largest stage outside imaging; 4,890 s on D. No
note has profiled it. One py-spy pass on the showcase MS says whether it is
SumThreshold arithmetic, the read, or NumPy preparation, as 6.3-6.4 of
run-speed did for calibrate. No proposal before that.

### Retest, not new: P4

Selfcal on a channel-averaged copy missed only M4, a centroid measure that
flips by a pixel on a 1 % brightness change ([selfcal-strategy.md](selfcal-strategy.md),
post hoc). It needs a position estimator tested on known shifts, data not used
before, an exclusive timing, and current main as baseline (the model writes it
saved are gone, so its 12 % may be less).

## 4a. Stage 0, measured (2026-12-06)

Branch `speed-research-2`: per-scale timers in the report, `-multiscale-trace`
(per sub-minor loop, with the bound kappa), `stage0_bench`, and
`tools/multiscale_trace.py`. Instrumented and traced runs give the same bytes
as main on the small cut (cal2.ms, 1440², 2 channels, headers and data).
Full-size run: ESO 137-006 L band, 4800², 6 channels joined, 9 scales,
`-auto-mask 4 -auto-threshold 1`, glacier, 8 shared slots, in
`D:/rang/outputs/20261205-eso137-masked/diag-automask` (trace, report,
`trace-analysis.json`). 803 sub-minor loops, 429,353 components, 7 major cycles.

**Where the time is** (seconds as the report's per-scale timers give them; wall 2,354 s traced, 1,628 s for the same work in the
showcase run):

| scale, px | loops | components | find maxima | map conv. | components | resync | twice builds |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 381 | 356,425 | 27 | 31 | 215 | 255 | 7 |
| 13 | 77 | 14,329 | 34 | 26 | 54 | 53 | 46 |
| 26 | 91 | 16,305 | 34 | 31 | 61 | 63 | 52 |
| 52 | 84 | 13,353 | 31 | 29 | 63 | 58 | 53 |
| 103 | 77 | 17,890 | 40 | 34 | 78 | 54 | 59 |
| 207 | 69 | 9,455 | 33 | 25 | 55 | 48 | 44 |
| 414 | 24 | 1,596 | 23 | 8 | 18 | 16 | 16 |
| 827, 1654 | 0 | 0 | 3 | 0 | 0 | 0 | 0 |

The major cycles are 18-23 s each, 8 % of the image; reading, weights, PSFs
and beams 7 %; the minor loop is 84 %.

| item | measured | verdict |
| --- | --- | --- |
| N2 decimated twice-convolved PSFs | cubic error over peak at d = s/6: 1.2-3.3 %; under 1e-3 only at d = 2 (scale 26), 4 (52), 8 (103), 16 (207, 414); none at 13 | **no-go** at s/6; the memory gain at the passing factors is real (4-256x per scale above 26) but the error rule wants a proof per scale |
| N3 f32 | storing the twice-convolved PSF in f32: 3-5e-8 of peak. FFT bench not run (needs an idle host; another session held the lock all night) | open |
| N4 lazy scales from the bound | kappa bound: 0 violations in 803 loops (377 on the cut), tightest ratio 0.45. Searches: today's heuristic 3,650, lazy exact 3,652 (224.6 s against 220.0 s). On the cut 1,621 against 1,331 | **no-go** for speed at full size (0 %). Side result: today's pick is not the exact best scale in 125 of 816 lines, each time because the best scale was inactive |
| N5 loop ends | scale 0 takes 381 loops for 356 k components at 0.67 s of resync per loop | input only |
| N7 coarse grids for scales >= 52 | 254 of 803 loops, about 785 s of the timers, a third of the image | ceiling 30 %, as estimated |
| new: cache | the twice-convolved PSFs (1.1 GB each) are rebuilt 457 times, 277 s; the cache held 3 of the 7 used. A replay of the trace gives 457 at 3 (as measured), 364 at 4, 227 at 5, 76 at 6, 7 at 7 | done in part, below |

**Cache change (in this branch, byte-identical).** What the convolver and
spectrum caches leave of their shares goes to the twice-convolved PSFs
(`cache_capacities`). Under `-memory-limit 31` that is 4 held instead of 3:
364 builds (the replay's number), 234 s against 277 s, 35 of 35 FITS files the
same bytes as the run before it, estimate 29.95 against 28.89 GiB, peak
resident 28.3 against 26.6 GiB. 2 % of the image. Holding all seven needs 4.4
GB more, or f32 storage (same memory as today's three, error 3-5e-8 of peak,
not byte-identical): 270 s, 17 % of the showcase's final image. That is N3's
cheapest piece and the next thing to try.

**Timing caveat.** The same work took 1,628 s in the showcase run and 2,291 s
here untraced, both on 8 shared slots; run 1 of the masked rerun
(`research/eso137-masked-rerun.md`, branch `breizorro-mask`) saw 1,141-1,515 s
for the first three images and 2,307 s for the last with the same binary. Wall
times of shared-slot runs on this host differ by 40 % between hours; only
counts and same-hour pairs are compared above.

## 4b. N3 as `-multiscale-single`: proposal and tolerance (frozen 2026-12-06, before the first full-size run)

Branch `faster-image`. Three steps, each its own commit:

1. Scale 0 reads the PSFs in place instead of a cached copy. Same bytes
   (1600² x 2 cut of the ESO 137-006 MS, 35-file check at full size below).
2. The convolver's body compiled for `f64` and `f32` behind one wrapper
   (`gemclean/convolver_body.rs`). The `f64` path: same bytes on the cut.
3. `-multiscale-single`, off by default: the shape convolvers and the beam's
   resync convolver transform in `f32`, the twice-convolved PSFs are held in
   `f32`. Images, the sub-minor loop's arithmetic, the model and the major
   cycles stay `f64`; the residual written is an exact `f64` major cycle after
   the last minor loop, so single precision can only change which components
   are picked and by how much.

Bench (`stage0_bench fft 4800 m 5`, glacier, exclusive, 8 and 16 threads):
f64/f32 time 1.82 at m = 4864, 1.85 at 6480, 2.32 at 9600 (1.79, 1.90, 2.38
at 16 threads); error 1.4-1.8e-7 of the convolved image's peak.

**Hypothesis.** The timers' convolution items (find maxima, map convolutions,
resync, twice builds) are 69 % of the minor loop; at 1.8-2.3x and a cache
that holds every scale, an image is 30-38 % quicker.

**Tolerance**, the same data imaged with and without the flag by one binary,
back to back, ESO 137-006 L band 4800² x 6 with the showcase's final settings:

- the frozen image rule of `research/eso137-masked-rerun.md` against the f64
  run: ring rms within +2 %, peak/std within -2 %, deepest negative no deeper,
  at most 30 residual peaks above 5 sigma outside the mask;
- restored MFS image, f32 run minus f64 run: rms <= 0.02 sigma and largest
  absolute difference <= 0.5 sigma, sigma the f64 run's ring rms;
- model flux within 0.1 %.

**Scope.** The error per convolution is about 2e-7 of the convolved image's
peak, against a noise of 8e-5 of the peak here: three decades of room. At a
dynamic range near 1e6 there is none; the flag is not for that, and stays off
by default until a deeper field is measured.

**Speed** is read from the same-hour pair: wall, and the timers and counts.

## 4c. `faster-image`, measured (2026-12-06)

ESO 137-006 L band, the calibrated data of the masked rerun, 4800² x 6
channels joined, 9 scales, `-auto-mask 4 -auto-threshold 1 -memory-limit 31
-j 8`, glacier, 8 shared slots, runs back to back between 10:43 and 13:00.
Outputs under `D:/rang/outputs/20261205-eso137-masked/`.

| run | binary | wall, s | minor, s | twice builds | peak GiB | bytes |
| --- | --- | --- | --- | --- | --- | --- |
| `pair-f64` | step 1 (scale 0 reads the PSFs) | 1,556 | 1,259 | 213 | 26.6 | = `diag-cache5`, 35 of 35 files |
| `pair-f32` | the same, `-multiscale-single` | 1,101 | 813 | 6 | 21.7 | – |
| `pair2-f64` | + chunk 2,048, maps reused | 1,409 | 1,124 | 213 | 26.7 | = `pair-f64`, 35 of 35 |
| `pair2-f32` | the same, `-multiscale-single` | 908 | 647 | 6 | 21.8 | = `pair-f32`, 35 of 35 |
| `yard-f64` | the same, `-no-multiscale-fourier-resync` | 1,621 | 1,339 | 6 | 27.0 | – |

**Same bytes, quicker:** 1,556 s to 1,409 s (1.10x) from the chunk and the
reused maps; the components timer (it includes the twice builds) 328 s to
224 s. Step 1's gain against main is not timed in the same hour: 364 to 213
builds, 234 s to 135 s on the timers.

**`-multiscale-single`:** 1,409 s to 908 s (1.55x), 4.9 GiB less. Timers, f64
to f32: find maxima 221 to 136, map convolutions 137 to 85, resync 486 to 287,
twice builds 142 to 3, components less the builds 82 to 85.

**Tolerance of 4b: failed as frozen, on the difference terms.**

| | f64 | f32 | f64, per-loop resync (yardstick) |
| --- | --- | --- | --- |
| ring rms, uJy/beam | 19.68 | 19.63 | 19.63 |
| peak / std | 12,246 | 12,284 | 12,271 |
| deepest negative, mJy/beam | -0.717 | -0.717 | -0.709 |
| residual peaks > 5 sigma outside the mask | 7 | 7 | 4 |
| model flux, Jy | 66.440 | 66.188 (-0.38 %) | 66.494 (+0.08 %) |
| components | 429,353 | 482,215 | 466,025 |
| restored image minus f64: rms off source, sigma | – | 0.101 | 0.109 |
| the same on source (in the mask), sigma | – | 0.99 | 1.03 |
| largest difference, sigma | – | 17.9 | 34.8 |

The image rule passes (rms, peak/std, negative, peaks). The difference terms
do not: 0.10 sigma against 0.02, 17.9 sigma against 0.5, model 0.38 % against
0.1 %. The component counts agree through major cycle 2 and part at cycle 3.

**Yardstick, post hoc (2026-12-06, after the result).** The per-loop resync is
the Fourier resync up to `f64` rounding. That run departs from the f64 run by
as much as the f32 run does (0.109 sigma off source, 1.03 on source, 8.5 %
more components). So a 430,000-component clean to 1 sigma is not reproducible
to better than about 0.1 sigma off source and 1 sigma on source under a
rounding-level change, and the frozen difference terms were set below what
`f64` itself meets. The f32 run is inside that spread; its model flux
(-0.38 % against +0.08 %) is the one term where it sits further out. One
field, one run each: no claim beyond this image.

**Standing.** `-multiscale-single` stays off by default. Evidence to switch
the default: a field with dynamic range above 1e5 and the same table.

## 4d. The showcase selfcal with `faster-image` and `-multiscale-single` (2026-12-06)

The rule frozen in `research/eso137-masked-rerun.md` before this run: selfcal
wall <= 4,130 s on 8 shared slots of glacier; ring rms <= 20.2 uJy/beam;
peak/std >= 11,900; deepest negative no deeper than -0.727 mJy/beam; at most
30 residual peaks above 5 sigma outside the mask.

Run: `D:/rang/outputs/20261205-eso137-masked/run-single`, `config-single.yaml`
(the showcase's config, `image.gemclean` the step 5 binary, `image.extra_args:
[-multiscale-single]`), flag and calibrate of the masked rerun kept, apply and
selfcal forced. 12:47-13:46, 8 shared slots, the host otherwise idle; the
baseline ran the evening before with other jobs on the host.

| | baseline | this run |
| --- | --- | --- |
| selfcal, s | 6,195 | **3,351** (1.85x) |
| images, s | 1,173, 1,411, 1,490, 1,628 | 614, 700, 735, 865 |
| components | 184,597, 301,124, 405,302, 432,331 | 185,894, 301,918, 404,697, 450,431 |
| ring rms per image, uJy/beam | 27.44, 21.8, 20.3, 19.79 | 27.47, 21.56, 20.31, **19.72** |
| peak / std | 12,150 | 12,187 |
| peak, Jy/beam | 0.24094 | 0.24094 |
| deepest negative, mJy/beam | -0.727 | **-0.736** |
| residual peaks > 5 sigma outside the mask | 14 | 9 |
| model flux, Jy | 66.31 | 66.26 |

**By the rule:** quicker passes (3,351 s against 4,130 s); rms, peak/std and
peaks pass; the deepest negative fails by 0.009 mJy/beam (0.46 sigma). Two
`f64` runs of 4c that differ at rounding level have -0.717 and -0.709, so the
term is inside one run's scatter, but the rule was frozen and it is not met:
**same image within the run-to-run spread, 1.85x quicker; not "same or
better" on every term.**

Of the 1.85x: about 1.1x is from the same-bytes steps and 1.55x from single
precision on the final image (4c); the rest is the host being idle (the same
f64 work took 1,628 s in the baseline and 1,556 s here).

## 4e. f32 multiscale as the default (2026-12-06, post hoc to 4b)

*Dated amendment, post hoc.* The difference tolerance frozen in 4b failed as frozen (4c). On
2026-12-06 the owner adopted the f64 rounding-level control of 4c as the yardstick instead: two f64
runs that differ only in rounding (`-no-multiscale-fourier-resync` against the default) depart by
0.109σ off source and 1.03σ on source on ESO 137-006, and f32 against f64 departs by 0.101σ and
0.99σ. On that reading f32 changes the image no more than rounding does, and the owner asked for it
as the default with an opt-out (`-multiscale-double`), subject to one check at high dynamic range.

### High dynamic range check: rule (frozen before any image number of these runs was read)

Field: J1939-6342 (field 0, scans 9 and 11 of the ESO 137 L-band MS, `CORRECTED_DATA` after the
crosscal and the target's selfcal tables; no selfcal on the calibrator itself). Settings as 4c
(4800², 1.5″, 6 channels joined, `-auto-mask 4 -auto-threshold 1 -mgain 0.8 -multiscale`, `-j 8`),
one binary from main `91397465`, three runs: `hdr-f64` (default), `hdr-f32` (`-multiscale-single`),
`hdr-yard` (`-no-multiscale-fourier-resync`, f64). Only wall times and logs' cycle lines were seen
before this rule was committed. Each report's `single` key is checked.

1. *Reach.* `hdr-f64` has peak / rms ≥ 1e5 (rms in the 12-25′ ring of the restored MFS image). If
   not, the field does not test the owner's condition; the figure reached is stated and a simulated
   point source with noise set for 1e5 to 1e6 takes its place.
2. *Image.* f32's ring rms and peak / rms within 2 % of f64's; peak within 0.1 %.
3. *Difference.* rms of (f32 − f64) off source and on source, and max |f32 − f64|, each at most
   1.5 times the same figure for (yard − f64).

All three met: f32 is the default with no bound stated beyond the DR reached. 2 or 3 not met: f32
stays the default only below the highest DR at which it has passed (12,000, 4c), and the help and
`docs/limits.md` say to use `-multiscale-double` above it. The scales that carried the flux are
reported, because scale 0 reads the f64 PSFs in place and a point source may exercise the f32
twice-convolved PSFs little.

### High dynamic range check: measured (2026-12-06)

Runs in `D:/rang/outputs/20261205-eso137-masked/hdr-{f64,f32,yard}`, glacier, 8 shared slots,
binary `D:/rang/tmp/20261206-hdr/gemclean.exe` built from `91397465` before the default was
changed in this branch (the reports' `single` key: absent, true, absent). Wall 1,179, 977 and
1,190 s, not same-hour pairs: no ratio is claimed. σ is the 12-25′ ring MAD of the f64 residual,
86.9 µJy.

| | f64 | f32 | yard (f64) |
| --- | ---: | ---: | ---: |
| peak, Jy/beam | 14.75232 | 14.75263 | 14.75225 |
| ring rms, µJy | 85.81 | 86.16 (+0.41 %) | 85.94 (+0.15 %) |
| ring MAD σ, µJy | 86.89 | 87.36 (+0.54 %) | 87.01 (+0.13 %) |
| peak / rms | 171,926 | 171,224 (−0.41 %) | 171,662 (−0.15 %) |
| deepest negative, mJy | −8.20 | −8.35 | −8.18 |
| model, Jy | 15.6327 | 15.5908 (−0.27 %) | 15.6364 (+0.02 %) |
| components / sub-minor loops | 869,683 / 338 | 854,191 / 341 | 866,483 / 341 |
| difference from f64, whole image rms | | 0.151σ | 0.109σ |
| off source (|I| < 5σ) | | 0.129σ | 0.096σ |
| on source (|I| > 5σ, 166,595 px) | | 0.929σ | 0.619σ |
| maximum | | 9.45σ | 9.08σ |

1. *Reach:* met, 1.7e5.
2. *Image:* met (rms +0.41 %, MAD +0.54 %, peak / rms −0.41 %, peak +2.1e-5).
3. *Difference:* off source 1.34 times the control, maximum 1.04 times: met. On source 1.50
   times with |I| > 5σ, and 1.55, 1.50, 1.54 with |I| > 20σ, r < 1′, r < 5′ (the rule did not
   define "on source"; these four were chosen after the numbers were seen). **At the limit; taken
   as not met.** One control run: its own scatter is not known.

Reach of the test: scale 0 carried 15.38 of 15.63 Jy and reads the f64 PSFs in place; scales 13
and 26 px carried 0.26 Jy in 73 of 338 loops; no larger scale was used. The f32 twice-convolved
PSFs were exercised little, the f32 transforms of the resync in every loop. An extended source at
this dynamic range is not tested.

**Outcome, by the rule:** f32 is the default; the help and `docs/limits.md` state that it has
passed at a dynamic range of 12,000 and that at 170,000 the image departs 1.3 to 1.5 times as
much as rounding does (0.9σ on source, 4.5e-6 of the peak), with `-multiscale-double` as the
choice above about 1e4 when that matters. No automatic switch. The Python kernel binding
`rang._core.multiscale_image` (a synthetic-image test entry, `tests/test_dd12.py`) keeps f64.

## 5. Order of work

One run with report keys only (class B, as P0), on the showcase MS and on
dev-img-3k:

1. **Timers and counts per scale** (loops, components, seconds of each part) and
   a **per-loop trace** (selected scale, every scale's exact biased peak,
   `Σ|c|`, positions). Feeds N2, N4, N5, N7.
2. **A dump** of the 2n PSFs and one cycle's residuals (the `-replay` path of
   dev-img-replay). Feeds N2's error table, N4's `κ`, N6b's gap.
3. **The f32 micro-bench** (N3) and **one exclusive `-beam-band` pair** (N6c).
4. **A full-size profile of main** on nash (2.3).

Then, by ceiling over effort on 2.1's profile:

| Rank | Item | Saving [E] | Class | Effort | P(pass) |
| --- | --- | ---: | --- | --- | --- |
| 1 | N3 f32 increments and searches | 20-30 % of an image | T | 3-5 d | 0.6 |
| 2 | N2 decimated twice-convolved sets | 12-15 % at a binding memory limit, else 0 | T | 3-5 d | 0.5 |
| 3 | N6c `-beam-band` default, then N6b 1.5n beam | 10-15 %; the 2n build on wide fields | T | 1 d; 3-5 d | 0.6; 0.3 |
| 4 | N4 lazy scales from a bound | 2-5 % | B against a bound-exact reference; T against today's heuristic | 2-3 d | 0.5 |
| 5 | N1 previous round's beams | 3-4 % of selfcal; 2 of 3 beam builds on wide fields | T | 2-3 d | 0.4 |
| 6 | N6a higher or boosted `-mgain` | 1-5 % | G-lite | 1 d | 0.5 |
| 7 | N5 bound-driven loops | unknown | T | 1-2 w | 0.2 |
| 8 | N7 coarse grids for large scales (closed as a null 2026-12-07, [coarse-scales.md](coarse-scales.md) 3c) | 30-50 % if loops are spread | T | 3-4 w | 0.2 |
| 9 | N8 subset cycles, N9 flag profile, P4 retest | ≤ 5 %; unknown; ≤ 12 % | T; –; G | – | – |

The items overlap: N3's 1,086 s contain N2's builds and N6's beam
convolutions. Applied in sequence on 2.1's seconds at middle figures (N2
removes 230 s; N6 0.6× on the beam; N3 1/1.7 on what transforms remain; N4
30 s): 1,628 → about 1,400 → 1,225 → 925 → 895 s, **about 45 % of an image,
1.8× on imaging and 1.6× on the chain of 2.1 [E; each step to be measured on
its own, and N2's part only at a binding limit]**. None is a novelty claim: radler already runs single
precision on image-size and 1.5n grids; this is GeMClean reaching the cost of the method
it matches while keeping the exact pass.

## 6. Literature

Checked 2026-12-05 by two web searches (primary sources fetched unless
marked **[unverified]**; radler read at `git.astron.nl/RD/radler`, `main` and
`v1.2.0`). Nothing found gives a measured speed-up for this profile; what the
sources do settle:

| Item | What the source states | Bears on |
| --- | --- | --- |
| radler `cpp/math/fft_convolver.cc`, `multiscale_transforms.cc` (LGPL-3.0-only) | The minor cycle is **single precision** throughout (`fftwf_`, float images); scale convolutions at image size, circular; the PSF is image-size | N3: GeMClean is the outlier at f64 on 2n |
| radler `main` after seven multiscale merge requests of 2026-10-26 ([MR 224](https://git.astron.nl/RD/radler/-/merge_requests/224), a merge-request description, not a publication) | Residual update by direct subtraction of the truncated PSF for ≤ 32 components, else an FFT padded to 1.5n; the scale search as one forward FFT and one inverse per active scale. Deconvolution 552 → 159 s on 12 channels, 4,292 × 7,292, 11 scales, in sub-images; the residual-update change alone −14 % and a changed output | N6b (1.5n; radler's comment argues it for an image-size PSF and records divergence from too little padding); which radler commit WSClean 3.8 pins is [unverified] |
| radler `multiscale_algorithm.cc`, `ActivateScales` | Scales are re-convolved only while their **stale** stored maximum is within `1 − gain` of the cleaned scale's: a heuristic, no bound. GeMClean copies it | N4: the gain over the heuristic is smaller than `find_maxima`'s 215 s suggests; the bound would make the skip exact and could skip more |
| WSClean `commandline.cpp`, help of `-multiscale-gain` | "Default currently 0.2, but shows sign of instability. A value of 0.1 might be more stable." | N5: deeper sub-minor loops go against upstream's own warning |
| Offringa & Smirnov 2017, [arXiv:1706.06786](https://arxiv.org/abs/1706.06786) | Cost O(N_i N_p + N_m N_s N_p log N_p) with N_m the number of sub-minor loops | section 2: the 817 loops are the term |
| Lazy greedy: Leskovec et al. 2007 ([CELF](https://www.cs.cmu.edu/~jure/pubs/detect-kdd07.pdf)), up to 700× over plain greedy | Stale gains are bounds **by submodularity**, which matching pursuit lacks | N4 must use its own bound (the triangle inequality on the update), not staleness. No use of bounds to skip scales in radio deconvolution was found |
| Müller, Hsieh & Bhatnagar 2025, [arXiv:2511.17410](https://arxiv.org/abs/2511.17410) | CG and momentum on the major-loop update: 3-5× fewer major cycles on real VLA and VLBA data; no wall times, no code (CASA `tclean` calls) | section 3: acts on the 9 %; the candidate for the facet and full-track regime (speed-research P13, now with numbers) |
| Hsieh, Bhatnagar & Rau 2026 (WAsp), [arXiv:2604.22691](https://arxiv.org/abs/2604.22691) | G055.7+3.4: MS-MFS 7 major cycles and 56 min, WAsp 5 and 33 min; per-iteration cost about 5× MS-MFS | a gain on a major-cycle-dominated dataset; not this profile |
| DDFacet `--Comp-Sparsification` (Tasse et al. 2018, [arXiv:1712.02078](https://arxiv.org/abs/1712.02078) 5.3) | Random blocks dropped in early major cycles, typically 100, 100, 30, 10, 1; no timing table; above 100 I/O dominates | N8 is prior art in radio; gridding only |
| WSClean `-reuse-psf`, `-continue`; DDFacet `[Cache] PSF`; ddf-pipeline (`reuse_psf=True`, `dirty_from_resid=True`, 1-2 major cycles per call, continuing from the model); CASA `calcpsf=False` | Reuse exists everywhere; **no source measures the saving** or the quality cost of carrying a model between rounds | N1; P6's failed gate here is the only measurement found |
| WSClean docs (basic cleaning); oxkat `WSC_MGAIN = 0.9`; flint 0.7; CASA `cyclefactor` | "With a reasonable good PSF, using 0.9 is possible without loss of accuracy"; no source gives the cycle count against the minor cycle's PSF size | N6a: clean-major-cycles is the only such measurement found |
| Multi-resolution CLEAN (Wakker & Schwarz 1988, through Cornwell 2008, [arXiv:0806.2228](https://arxiv.org/abs/0806.2228); original [unverified]); Kumar & Donatelli 2026, [arXiv:2603.28756](https://arxiv.org/abs/2603.28756) (CT, coarse-to-fine about 5×) | Smoothed, decimated dirty image and PSF, scales in sequence. **No multiscale CLEAN that convolves large scales on a decimated grid, with a measured cost, was found** (2020-2026) | N2, N7: unclaimed as far as searched; also unproven |
| Cornwell 2008; Batch-OMP (Rubinstein et al. 2008); efficient Asp-Clean ([arXiv:1606.07872](https://arxiv.org/abs/1606.07872)); Autocorr-CLEAN ([arXiv:2504.16058](https://arxiv.org/abs/2504.16058), "up to a magnitude faster than the classical CLEAN", in LibRA) | Minor loops without FFTs from precomputed cross-scale terms or PSF patches; tested on small or simulated images | a further candidate after section 5's split: at 439 components per loop radler's ≤ 32-component direct path rarely applies here |
| MRI: Fessler et al. 2005; Baron et al. 2018 ([PMC6755916](https://pmc.ncbi.nlm.nih.gov/articles/PMC6755916)) | Toeplitz embedding of the Gram operator on a 2× grid, 2× over NUFFT on GPU; off-resonance costs L FFT pairs per product | already in radio as the PSF minor cycle; with w it is the Gram operator of gridder-theory, ruled out |
| Mixed precision: Nagy & Onisk, [arXiv:2409.08335](https://arxiv.org/abs/2409.08335) | Iterative refinement for inverse problems, accuracy near double; no timings. No published f32-inner, f64-residual CLEAN found; the major cycle already has that structure | N3 |
| Flagging: AOFlagger 3 ([arXiv:2301.01562](https://arxiv.org/abs/2301.01562)), Tricolour ([arXiv:2206.09179](https://arxiv.org/abs/2206.09179)), Pal & Kale 2026 ([arXiv:2610.21158](https://arxiv.org/abs/2610.21158)) | SIMD and threads; 370 MB/s near disk speed; GPU SumThreshold no faster than CPU in the one measurement | N9: nothing to borrow; profile first |
| Safe screening (Ndiaye et al. 2017), ordered subsets (Kim et al. 2015), multilevel FISTA for RI (Lauga et al. 2024, [arXiv:2403.13385](https://arxiv.org/abs/2403.13385)) | Gains on unstructured designs, on data passes, or on the proximal solver | not this profile |

Not verified: the original Wakker & Schwarz and Starck papers, StOMP's
content, the 2021 Asp memo, minor-cycle precision in DDFacet and CASA,
CARACal's default `-mgain`.

## 7. For the coordinator

- **Branch `single-default`** (from main 91397465; 4e): the command line's multiscale default is
  the f32 minor loop, `-multiscale-double` the f64 path (pipeline: `image.extra_args`). The library
  default and the Python kernel binding `rang._core.multiscale_image` stay f64. Every multiscale
  image changes at the rounding-control level: dev-fixture image hashes (`dev-img-3k`) and
  release-gate images will differ; the gain-hash gate is unchanged (PASS), no test asserts
  multiscale bytes.
- **High dynamic range check** (J1939-6342, DR 1.7e5): reach and image terms met; the on-source
  difference is 1.50-1.55 times the rounding control's, at the frozen 1.5 limit, on one control
  run; taken as not met. By the rule the default stays f32 and the help, `docs/limits.md` and the
  CHANGELOG advise `-multiscale-double` above about 1e4; nothing switches by itself. The calibrator
  used scales 0, 13 and 26 px only, so the f32 twice-convolved PSFs were exercised little.
  **Owner decision:** accept this, or ask for an extended source above 1e5 or more control runs.
- Runs in `D:/rang/outputs/20261205-eso137-masked/hdr-{f64,f32,yard}` (2 GB each); scratch
  `D:/rang/tmp/20261206-hdr` removed.

Earlier, merged:

- **Branch `faster-image`** (from main 4c4407ad): scale 0 reads the PSFs in
  place; the convolver's body compiled for f64 and f32
  (`gemclean/convolver_body.rs`, register rows added); `-multiscale-single`
  (off by default, also `Beam::convolving_in`, `Convolver::*_in`); sub-minor
  chunk 2,048; convolved maps reused. Default path: same bytes, 35 of 35
  files at 4800² x 6, 1.10x plus the scale-0 step.
- **Measured** (4c, 4d): `-multiscale-single` 1.55x per image, 4.9 GiB less;
  the showcase selfcal 6,195 s to 3,351 s; image rule met except the deepest
  negative by 0.46 sigma; the 4b difference terms failed as frozen, and an
  f64 rounding-level run fails them as much (post hoc).
- **Verdicts so far:** N2 at s/6 no-go; N4 no-go for speed; N3 go as an
  option; N7 ceiling about 30 % of what is left.
- **Owner decisions:** (1) `-multiscale-single` as the default for selfcal's
  intermediate images, or everywhere, after a field above 1e5 dynamic range;
  (2)-(4) as before: radler's schedule (N5, N6a), a gap-raising beam grid
  (N6b), P4's retest, and the scale heuristic's 15 % non-best picks.
- **Data:** `D:/rang/outputs/20261205-eso137-masked` holds the MS (73 GB) and
  every run named here; scratch `D:/rang/tmp/20261206-faster` removed.
- Wall times on shared slots differ by up to 40 % between hours on glacier;
  compare same-hour pairs or counts.
