# P10: Fourier-domain resync in GeMClean's multiscale minor loop

Branch `p10-fourier-minor` from `origin/main` `7e17b1be`, started 2026-12-01
on glacier (Windows, 16 threads, 63 GB). Task P10 of
[speed-research.md](speed-research.md) (section 2, row P10), after P1 and P2
([run-speed.md](run-speed.md) sections 6.2 and 7) and the P12 null
([p12-gpu-conv.md](p12-gpu-conv.md)).

**Status: implemented and measured (2026-12-01); every criterion of section 4
passes on S3 (minor + resync −35 %), criterion 4.1 only after the post hoc
reading of 5.2.** The option is the default on main since 2026-12-03 (the owner's decision, after 9.6; section 9, 9.4 is the state after #71). **D size (4 channels, 6,144²): run on 2026-12-02, every criterion passes, at a 44 GiB limit (7.5) and at the default limit of 8 (8.1).** Originally: proposed, this
note committed before any code (2a497b1c).

An engineering change (AGENTS.md "Claims"): the option is off by default and the
default path must stay byte-identical; the option itself merges on the tests and
agreement within the tolerance of section 4, written here before any measurement.
Later changes are dated and labelled post hoc.

## 1. Where the time goes now (P0 split after P2, measured)

The per-loop work of `run_multiscale_masked` (`core/src/gemclean/multiscale.rs`)
with `kc` channels:

1. **map convolutions**: `kc` shape convolutions of the working maps at the
   selected scale (compact grid, P2);
2. positions and components (the sub-minor loop proper);
3. **resync**: per channel, the new components convolved with the shape
   (compact grid), added to the model; `diff = model − model_at_major`;
   `B diff` on the `2n` grid; `map = residual − B diff`; then the integrated
   map. That is `kc` shape and `kc` beam convolutions, plus five `n × n`
   passes per channel;
4. **find_maxima**: one compact shape convolution per active scale of the
   integrated map.

| part (seconds) | S3, 4,096², 4 ch, `-j 6` (run-speed 7.1, P2 arm) | D imaging cut, 6,144², 8 ch, `-j 8` (7.2, P2 arm) |
| --- | ---: | ---: |
| minor + resync | 134.9 | 2,552 |
| map convolutions | 18.5 | 321 |
| components (twice-PSF builds included) | 9.1 | 570 |
| find_maxima | 18.3 | 284 |
| resync, all | 89.6 | 1,379 |
| of which resync shape convolutions | 16.2 | 262 |
| of which resync beam convolutions | 45.8 | 694 |
| of which the rest of the resync (`n × n` passes, allocations) | 27.6 | 423 |

## 2. Design

The resync applies `B (S ∗ C)` where `C` is the loop's new components (a
sparse image) and `S` the selected shape. Both factors are linear and the
beam's convolution already runs on the `2n` grid, so the two convolutions merge
into one: **`B̂ · Ŝ · Ĉ` on the beam's `2n` grid**, one real FFT pair per channel
instead of a compact pair plus a `2n` pair.

With the option on (`-multiscale-fourier-resync`, GeMClean's own flag, off by
default; `MultiscaleSettings::fourier_resync`):

- **Shape spectra on the `2n` grid.** Each scale's kernel, embedded at the
  origin of the `2n` grid, is transformed once; the tapered quadratic is even,
  so its spectrum is real and is kept as `f64` (`(n + 1) × 2n`: 134 MB at 4,096²,
  302 MB at 6,144²), in an LRU cache under the same `-multiscale-cache-gb`
  budget as the other caches (a rebuilt spectrum has the same bits).
  *As built (post hoc):* a third cache of the same size as each of the other
  two (`cache_each`), on top of the two the report's `cache_bytes` counts, so
  with the option the caches may hold up to 1.5 × `-multiscale-cache-gb`. Scale 0
  needs none.
- **Resync per channel:** the components of the loop scattered into an `n × n`
  image (zero elsewhere), one `2n` FFT pair with the beam's half spectrum times
  the shape spectrum (`Beam::convolve` with an extra real factor; the forward
  row pass already skips all-zero row pairs, which a sparse component image
  mostly is), then `map −= that`, in place. The model, the `diff` image and
  the second `residual − B diff` pass are gone: the map is updated by the
  increment, not rebuilt from the model.
- **The model** is built once per major cycle, not per loop: each loop's
  components are kept as a sparse list per (scale, channel); at the end of the
  minor cycle every scale's list is convolved with its shape on its compact grid
  (P2's convolver) and added to the model; scale 0's components are added
  directly, as today. `kc × (scales used)` compact convolutions per cycle in
  place of `kc` per loop.
- **find_maxima** (the brief's "one inverse FFT per active scale of the
  integrated spectrum"): measured in the micro-bench in two forms, and wired in
  only if it is faster: (a) today's compact convolution per active scale; (b) one
  forward `2n` FFT of the integrated map, then per active scale one inverse `2n`
  FFT of its product with that scale's `2n` spectrum. (b) moves the
  convolutions from compact grids back to `2n`, so it may be slower; the bench
  decides.
- Not changed: the map convolutions (they need each channel's map at the
  selected scale on its compact grid; a spectral version would move them to
  `2n` too), the twice-convolved PSFs, the sub-minor loop, the auto-mask, the
  major cycle, the report keys of a run without the option.

**Why this is rounding only, and where it is not.** Today the shape-convolved
components are cropped to `n × n` before the beam; in `B̂ Ŝ Ĉ` nothing is
cropped. The two agree exactly (up to rounding) when `S ∗ C` lies inside the
image, i.e. when every component is at least the kernel half-width from the
edge. Components are taken only from pixels at least `border =
ceil(scale / 2)` from the edge, and the tapered quadratic's side is
`2 ceil(scale / 2) + 1`, so its half-width is the border: no component's
shape reaches outside the image. The beam term never wraps (the `2n` grid
holds every offset of an `n × n` image). A band-limited beam (`-beam-band`)
keeps fewer spectrum columns: then `B_band (S ∗ C)` today and `B̂_band Ŝ Ĉ`
are the same operator. **Refused:** `-multiscale-shape gaussian` with the option
(the Gaussian's box is about 2.25 × the scale, wider than the border, so the
uncropped spectrum would differ by more than rounding); and any scale whose
kernel half-width exceeds its border (checked at start, an error, not a silent
fall back).

## 3. Expected gain and the go/no-go rule

From section 1, the option removes the resync shape convolutions (16.2 s of
134.9 on S3; 262 of 2,552 on the D cut), most of the resync's other passes
(27.6; 423) and makes the beam convolution's input sparse, while adding the
shape factor to each beam convolution and the per-cycle model builds. The
ceiling (everything above removed, the beam unchanged) is about 33 % on S3
and 27 % on the D cut.

**Go/no-go micro-bench** (`core/src/bin/p10_bench.rs`, before any wiring into
the minor loop), at 4,096² with 4 channels and 6,144² with 8 channels, `-j 16`
under the heavy lock: synthetic `2n` PSFs per channel, scales of 0, 21, 89 and
649 px, component sets as a sub-minor loop makes them (a few hundred pixels
across the image). Timed per loop, both arms, everything included (pointwise
passes, allocations): today's resync (as in `run_multiscale_masked`) against
the Fourier resync; find_maxima (a) against (b); one compact model build per
(scale, channel). **Projection** onto section 1's split: projected saving =
resync seconds × (1 − Fourier/today, the worse of the measured scales) +
find_maxima seconds × max(0, 1 − (b)/(a)) − the per-cycle model builds (cycles
× channels × scales used × one compact convolution). **Go** if the projected
saving is at least 10 % of minor + resync on S3's split; else the work stops
with a null and its numbers.

## 4. Tolerance (frozen 2026-12-01, before any measurement)

Oracle: the default path of the same build (today's per-loop compact shape
convolution and `2n` beam convolution, `Convolver::compact`, `Beam::convolve`).

1. **Operator parity.** The Fourier resync's map increment `B (S ∗ C)` within
   1e-12 of the reference increment's peak (max |Δ| / max |reference|), per
   channel, in unit tests (small grids, scales 0 and > 0, a band-limited beam)
   and in the micro-bench at both sizes. find_maxima (b), if wired, the same
   bound on the convolved integrated map.
2. **End to end** (P2's criteria, run-speed section 7), option on against
   option off, same build, same arguments:
   - (a) restored MFS image: max |Δ| at most one residual MAD σ of the
     option-off run (its report's `residual_mad_sigma`);
   - (b) MFS model total flux within 0.1 %;
   - (c) components within 2 %, major cycles equal.
   On S3 (4,096², 4 channels out joined, 2-term fit, multiscale, auto-mask 5,
   auto-threshold 3, mgain 0.9, `-nmiter 3`, run-speed 7.1's settings) and on
   dev-smoke's image stage (1,536², 2 channels out, the fixture's
   configuration, `tools/dev_bench.py --stages image` with the flag in
   `image.extra_args`), on glacier.
3. **Default path unchanged:** with the option off, every FITS of S3 and every
   hash of dev-smoke's image stage byte-identical (SHA-256) between
   `origin/main` and the branch, plus the test suite and the gain-hash gate.
4. **Speed:** minor + resync at least 10 % faster with the option on, on S3,
   `-j 16`, exclusive hold on glacier, at least two runs per arm. Below that the
   outcome is a null, recorded with its numbers.

**Scope of the measurement.** End to end on S3 and dev-smoke only (glacier). D
size (6,144², 8 channels) is micro-bench only: the 2n replay dump of
dev-img-replay does not exist and nash is held for the UHF release gate.

## 5. Measurements

### 5.1 The go/no-go micro-bench (2026-12-01, before any wiring)

`p10_bench <n> <channels> <reps>` (`core/src/bin/p10_bench.rs`), glacier,
heavy lock exclusive, `RAYON_NUM_THREADS=16` (the hold's), 17:35-17:38
local; one warm-up loop, then 3 (4,096²) or 2 (6,144²) timed. Synthetic
`2n` PSFs (an elliptical Gaussian plus 1e-3 uniform noise, one per channel),
uniform-noise residuals, 300 components per loop at uniform positions
inside the border with per-channel values, S3's automatic scales. Outputs
`D:/rang/tmp/20261201-p10/bench{4096,6144}.txt` (deleted with the scratch;
the figures are copied here).

Seconds per sub-minor loop, all channels, everything included (scatter,
convolutions, the `n × n` passes, the integrated map):

| scale (side) | 4,096², 4 ch: today | Fourier | ratio | 6,144², 8 ch: today | Fourier | ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 (1) | 0.649 | 0.304 | 0.469 | 3.093 | 1.471 | 0.476 |
| 21.6 (23) | 0.682 | 0.332 | 0.487 | 3.213 | 1.615 | 0.503 |
| 86.4 (89) | 0.695 | 0.332 | 0.478 | 3.403 | 1.639 | 0.482 |
| 691 (693) | 0.691 | 0.329 | 0.477 | 3.280 | 1.567 | 0.478 |

- One compact shape convolution (a model build per scale and channel at the
  cycle's end): 0.040-0.042 s at 4,096², 0.091-0.112 s at 6,144².
- A shape's real `2n` spectrum: 0.26 s to build at 4,096², 0.89-0.97 s at
  6,144² (once per scale while cached); its imaginary part at most 1.1e-15 of
  the real part's peak.
- **find_maxima form (b)** (one forward `2n` FFT of the integrated map, an
  inverse per scale) against (a) (a compact convolution per scale), 3 scales:
  0.374 against 0.111 s at 4,096² (3.38×), 0.959 against 0.268 s at 6,144²
  (3.58×). Parity 1.5e-15 and 3.4e-15 of the peak. **(b) is not wired**: the
  `2n` transforms cost more than the compact pairs they would replace.

**Projection** (section 3's rule, the worst ratio): S3, 89.6 s of resync ×
(1 − 0.487) = 46.0 s, less the model builds (3 cycles × 4 channels × at most
7 shapes × 0.042 s ≤ 3.5 s), at least 42.5 s of 134.9 s: **31 %**. The D cut,
1,379 × (1 − 0.503) = 685 s, less at most 2 × 8 × 8 × 0.112 = 14 s: 671 of
2,552 s, **26 %**. Both above the 10 % bar: **go**. (Section 1's split was
measured at `-j 6` and `-j 8`, the ratios at `-j 16`.)

**Operator parity (criterion 4.1)**, max |Δ| over the maps' change / its peak,
per scale: scale 0 exactly 0 (both arms are the same `2n` convolution of the
same image); 21.6 px 4.0e-14 (4,096²) and 4.0e-14 (6,144²); 86.4 px 3.7e-13
and 4.6e-13: **within 1e-12**. **691 px: 9.7e-12 and 1.26e-11, over the
frozen 1e-12** (outcome as frozen: fail at the largest scale). The unit test
`fourier_resync_is_the_beam_after_the_shape` (n = 96, scales up to 41 px, a
whole and a band-limited beam) passes at 1e-12.

### 5.2 Amendment (2026-12-01, post hoc: written after 5.1): the 691 px parity

The bench measured each arm's increment as `residual − map`, i.e.
`r − (r − B S C)`, with `r` uniform noise of magnitude 0.5 and an increment
whose peak at the 691 px scale is 5e-6: recovering it costs about 1e-16 × 0.5,
which is 1e-11 of that peak in either arm. The 9.7e-12 and 1.26e-11 measure
that subtraction, not the operator. `p10_bench diag <n> <scale>` (added after
5.1) forms both increments directly (one channel, the same kind of beam and
components) and compares them with a compensated (Neumaier) direct sum
`Σ_c Σ_e C(c) S(e) B(p − c − e)` at six pixels (the largest arm difference,
the increment's peak, four others):

| n, scale | max \|today − Fourier\| / peak | today − direct (largest, of the peak) | Fourier − direct |
| --- | ---: | ---: | ---: |
| 4,096, 691 px | 8.6e-16 | 8.6e-16 | 5.2e-16 |
| 6,144, 86.4 px | 1.2e-15 | 9.7e-16 | 4.9e-16 |
| 6,144, 691 px | 2.2e-15 | 2.4e-15 | 3.6e-16 |

So the operator meets 1e-12 at every scale with three orders of magnitude to
spare, and the Fourier resync is no less accurate than today's path against
the direct sum. Criterion 4.1 as frozen (the bench's figure) failed at the
691 px scale; the reading here is post hoc and is reported as such.

### 5.3 S3 end to end (2026-12-01, glacier, exclusive, `-j 16`)

S3 at section 4.2's settings (`-multiscale-cache-gb 30`), driver
`D:/rang/tmp/20261201-p10/s3.sh`, 17:47-17:59 local, in the order main,
off1, on1, off2, on2. `main` is `origin/main` 7e17b1be (worktree
`p10-base`), `off` and `on` this branch at 9a5b2bee, each extension built
`maturin develop --release` in its own venv. Scores by
[results/p10-fourier-minor/p10_score.py](results/p10-fourier-minor/p10_score.py)
(run-speed's `p2_score.py`); hashes, splits and argv in
[results/p10-fourier-minor/s3-hashes.json](results/p10-fourier-minor/s3-hashes.json).

- **Criterion 4.3, default path:** all 25 FITS of `main`, `off1` and `off2`
  byte-identical (SHA-256). **Pass.**
- `on1` and `on2` byte-identical to each other (deterministic).
- `main`'s minor + resync (97.4 s) ran while the dev-smoke fixture was being
  copied on the same disk; the same code as `off` (93.6 / 93.2 s), not a
  branch speed-up.

| criterion | off (1 / 2) | on (1 / 2) | frozen bound | |
| --- | ---: | ---: | --- | --- |
| restored MFS max \|Δ\| (Jy) | | 7.5e-9 (both pairs) | ≤ 2.41e-5 (σ_MAD) | pass |
| MFS model flux, relative | | 1.3e-9 | ±0.1 % | pass |
| components, major cycles | 22,900, 3 | 22,900, 3 | ±2 %, equal | pass |
| minor + resync (s) | 93.6 / 93.2 | 61.1 / 60.9 | ≤ 0.9 × off | pass (−35 %) |
| minor (s) | 28.6 / 28.5 | 28.4 / 28.3 | | |
| resync (s) | 64.9 / 64.7 | 32.7 / 32.5 | | −50 % |
| wall (s) | 127.0 / 126.6 | 94.4 / 94.6 | | −25 % |
| peak RSS (GB) | 16.56 | 17.50 | | +0.94 (the shape spectra) |

P0 split (s, off1 against on1): resync shape 8.3 → 0.6 (now the per-cycle
model builds), resync beam 31.7 → 24.3 (the beam pair with a sparse input
and the shape factor), the resync's other passes (resync − shape − beam)
24.9 → 7.8; map convolutions, components and find_maxima unchanged (9.9 /
9.7, 5.7 / 5.7, 13.1 / 12.9); convolver builds 0.4 → 1.1 (the `2n`
spectra); convolutions counted 1,059 → 911. **S3: every criterion of
section 4 passes.**

### 5.4 dev-smoke (2026-12-01, glacier, exclusive, `--threads 16`)

`tools/dev_bench.py dev-smoke` (this branch's, with its new `--set`), the
fixture copied from `D:/rang/tmp/20261130-run-speed/fixtures` with D's
`cfg/` (driver `D:/rang/tmp/20261201-p10/smoke.sh`), whole fixture (flag,
calibrate, apply, image, selfcal), 18:00-18:20 local, in the order main,
off, on, off2, on2; `on` with `--set image.extra_args='["-multiscale-fourier-resync"]'`,
which the image stage and selfcal's images both pass to GeMClean.
`bench.json` of every arm and the scores:
[results/p10-fourier-minor/](results/p10-fourier-minor/).

- **Criterion 4.3:** `off` against `main`: 2 differences, both
  `summary.json` (the arm's venv path and the GeMClean binary's SHA-256);
  every table, gain store and FITS byte-identical. **Pass.** `off2` against
  `off` and `on2` against `on`: no differences (deterministic).
- **Criterion 4.2, image stage** (1,536², 2 channels out, 315,684
  components, 107 sub-minor loops, 2 major cycles): restored MFS max |Δ|
  3.1e-8 against σ_MAD 1.08e-2, model flux 3.0e-11 relative, components and
  cycles equal. **Pass.**
- Timing (reported; criterion 4.4 is S3's): image-stage minor + resync 27.5 /
  29.4 s off, 30.9 / 26.8 s on; resync 4.76 → 2.46 s (−48 %), but this image
  spends its minor loop in the sub-minor components (20.8-26.6 s, the same
  code in both arms), whose run-to-run spread (±2 s) is larger than the
  saving. Whole bench (flag to selfcal) within run-to-run spread.
- **Outside the frozen scope, observed:** the selfcal stage's final image
  (after one Sp round on the image stage's model) differs more: its model
  flux is 0.192 Jy off and 0.217 Jy on (13 %), restored MFS max |Δ| 7.2e-4
  against σ_MAD 6.2e-3 (within), components 27,782 and 27,792. The round's
  phase gains differ by at most 7.6e-7 relative (4.4e-5 degrees), the
  propagation of the image stage's 3e-11 model change.

  **Control** (after review, the same evening): dev-smoke's `off` arm rerun
  with `--keep` (every hash as `off`), then the selfcal stage's final
  GeMClean command (its `argv` from `selfcal/summary.json`, `-j 16`) run
  twice on that kept MS, without and with the option: model flux
  0.191974661327386 and 0.191974661327387 Jy (4e-15 relative), restored MFS
  max |Δ| 0 (in the f32 FITS), 27,782 components each
  ([results](results/p10-fourier-minor/dev-smoke-selfcal-final-control.json)).
  On the same data the option changes this image by rounding only; the 13 %
  comes from the selfcal gains (7.6e-7 apart) that the image stage's
  rounding-level model change produced. This final model (0.2 Jy, against
  8.6 Jy for the image stage) is mostly components of both signs in noise,
  and its sum is not stable to a 1e-6 change in the data; any rounding-level
  change upstream should do the same (not tested on main).

### 5.5 Tests

- `fourier_resync_is_the_beam_after_the_shape` (operator, n = 96, scales up
  to 41 px, whole and band-limited beams; form (b) too): within 1e-12 of the
  peak.
- `the_fourier_resync_run_is_the_default_run` (added after review): a joined
  two-channel multiscale run (64², scales 0, 4, 8 px), option on against off.
  Without a mask: the same 2,473 picks, models and residuals within 1e-9 of
  their peaks. With the automatic mask: the same 748 components and 4
  cycles, but the picks differ from step 301 (cycle 3), so the test applies
  P2's criteria there (components within 2 %, model flux within 0.1 %). The
  cause is radler's sub-minor stop: after a pick at the loop's peak pixel at
  scale 0, the value left there is (1 − 0.2) of the peak, the loop's own
  threshold `(1 − sub_minor_gain) × peak`, so `maxv > thr` is a tie that
  rounding decides (off: 0.00319034 continues the loop; on: the loop ends).
  Any rounding change to the multiscale path can flip such ties. A Gaussian
  shape with the option is refused.

## 6. Outcome and for the coordinator

- **P10 passes as an option** (`-multiscale-fourier-resync`, GeMClean's
  flag; in the pipeline through `image.extra_args`): on S3, minor + resync
  −35 % (93.4 → 61.0 s), resync −50 %, wall −25 %, peak RSS +0.94 GB, image
  within 3e-4 σ of the default path; the default path is byte-identical
  (S3's 25 FITS, dev-smoke's whole fixture). The micro-bench projects 26 % of
  minor + resync for the D cut at 6,144² with 8 channels (not run end to end:
  no 2n replay dump, nash held for the gate).
- **Not wired:** find_maxima from the integrated spectrum (form (b)), 3.4-3.6×
  slower than P2's compact convolutions; the map convolutions stay compact.
  After P2, the brief's "one inverse FFT per active scale" no longer pays.
- **Parity:** the frozen bench figure failed at the 691 px scale (9.7e-12,
  1.26e-11 > 1e-12); 5.2 shows it was the bench's subtraction, and both arms
  agree with a compensated direct sum to 2.4e-15 of the peak (post hoc).
- **Default on?** Not decided here. Before it is: a D-size run (a replay or
  the D imaging cut on nash after the gate). dev-smoke's selfcal final image
  moves 13 % in model flux under a rounding-level upstream change (5.4: the
  option alone changes it by 4e-15); worth an issue of its own, not a P10
  blocker.
- **Checks run:** `tools/check_all.py --quick` (gain-hash gate included) and
  the targeted tests; the full oracle check is left to the coordinator's
  merge check.
- Merge: the branch's commits (proposal 2a497b1c, code, results).

## 7. Amendment, 2026-12-02 (post hoc, written before any D-size arm): the D-size run

Section 4 left D size to the micro-bench. This section fixes the end-to-end
D-size run that section 6 asks for before the option can be the default.
**Status: blocked on glacier's memory at first (7.4); run the same day, result in 7.5.**

### 7.1 Data

The cut of run-speed 6.3 is gone from nash and its script was never committed.
Its substitute, chosen by the coordinator: the first 300 s of the fixture
`dev-img-3k` (nash, read only; target scan 4 of UHF gate run D), copied to
glacier. All 23 columns of the copy equal the manifest's SHA-256. The cut
([dsize_cut.py](results/p10-fourier-minor/dsize_cut.py), record and hashes in
[dsize-cut.json](results/p10-fourier-minor/dsize-cut.json)) has 74,214 rows, 38
integrations and 1,024 channels, 25.7 % of the cells flagged. Both arms image the same
cut; they are not comparable with run-speed 7.2. Differences from 7.2's data:

- The channels are already averaged by 4 (4,096 to 1,024), so no
  `-average-channels 4`; GeMClean's averaging check does not run.
- The column is `CORRECTED_DATA` (D's CORRECTED_1GC), not `DATA`.
- **Weights: `-unit-weights` is left out.** With it, `input.rs` sets every
  correlation's weight to 1 and WEIGHT_SPECTRUM is not read, so an averaged cell
  with one unflagged native channel would weigh as much as one with four. In
  7.2 the option applied to the native channels and `average_channels` summed
  them, so a cell weighed its unflagged count. That count is the fixture's
  WEIGHT_SPECTRUM. Stokes I takes `4 min(w_XX, w_YY)`: the same as 7.2 where the
  XX and YY flags agree, and at least as large where they do not.

### 7.2 Settings, arms, criteria

- **Settings** ([dsize_settings.txt](results/p10-fourier-minor/dsize_settings.txt)):
  7.2's, with 4 channels out, `-multiscale-cache-gb 8`, `-j 16` and
  `-memory-limit 44`, identical in both arms. Departures from D: 4 output
  channels (D has 8), 300 s of one scan, 2 major cycles, the cache of 8 GiB and the limit of 44
  (D's default limit is 8, which gives the 4 GB cache floor and fewer channels at once).
- **Arms**, in this order: off1, on1, off2, on2, through the extension
  ([dsize_arm.sh](results/p10-fourier-minor/dsize_arm.sh)), each in its own
  exclusive hold with the GPU lock inside it; the extension's SHA-256, the FITS
  hashes and the available memory are recorded per arm.
- **Criteria: section 4's, unchanged**, read by `p10_score.py` on (off1, on1) and
  (off2, on2); both pairs must pass: 4.2 (a) restored MFS max |delta| at most one
  residual MAD sigma of the off run, (b) MFS model flux within 0.1 %, (c)
  components within 2 % and major cycles equal; 4.4 minor + resync at least 10 %
  faster. Reported, no bound: wall time and `peak_memory_bytes`.
- **Validity:** the "channels at once" line must be the same in off and on. The
  on arm's third cache counts against the same budget, so a binding limit could
  give it fewer lanes; if the lines differ the pair is void and is reported.
- A run that the memory guard stops is a failed run, not a result.

### 7.3 Memory estimate

GeMClean has no estimate on this path (multiscale, more than one output channel:
"no estimate for this path"), so `-memory-limit` is not checked there and only
sizes the lanes. Three probes of the on path on the cut, memory only, not arms
([dsize-probes.json](results/p10-fourier-minor/dsize-probes.json); each cache is
the 6,144-pixel one times the pixel ratio):

| probe | cache | peak (GiB) |
| --- | ---: | ---: |
| 3,072², 4 channels | 2 GiB (8 at 6,144²) | 9.72 |
| 3,072², 4 channels | 1 GiB (4 at 6,144²) | 8.56 |
| 2,048², 4 channels | 0.44 GiB (4 at 6,144²) | 4.68 |

The last two give a fixed part of 1.6 GiB plus a part in proportion to the pixels
[E]: at 6,144², **29.5 GiB with a 4 GiB cache and 34.1 GiB with 8**; four times
the 3,072² peak, the upper figure, is 34.3 and 38.9. Eight channels add about
15.7 GiB (the loop's images, beams, PSFs and lanes), about 50 GiB, over 44: hence 4.

Before these, a 1,024² run of off and on on a cut of dev-smoke (1 cycle) tested
the driver and the scoring script. It scored as a pass; it is not evidence on D.

### 7.4 Why no arm has run

On 2026-12-02 an idle glacier had 30-34 GiB available of 63. A Hyper-V machine of
the owner's (16 GB assigned) has run since the 05:46 boot and is not ours to stop;
desktop programs and WSL hold the rest. The guard starts a run only with
6 GiB above its expected peak, so the 34.1 GiB run needs 40 GiB available, and the
4 GiB cache run 36. Neither fits. A smaller cache holds no convolver at 6,144²
(1.8 GB each), which would time the rebuilds. Fewer than 4 channels was not
decided. A run that pages would also make criterion 4.4 worthless. The default is unchanged.

### 7.5 Result (2026-12-02, 16:20-17:21, glacier, exclusive, GPU lock held per arm)

The owner shut the virtual machine down, 51.4 GiB was available, and the four arms
ran as frozen in 7.2 ([dsize_run_arms.sh](results/p10-fourier-minor/dsize_run_arms.sh),
guard peak 39 GiB), in the order off1, on1, off2, on2, all from one extension
(SHA-256 `40c26174b2d7…`, checkout c8316e32; not the probes' build, which the quick
check replaced). Argv, hashes, splits, available memory:
[dsize-arms.json](results/p10-fourier-minor/dsize-arms.json); scores, run once:
[off1-on1](results/p10-fourier-minor/dsize-off1-on1.json),
[off2-on2](results/p10-fourier-minor/dsize-off2-on2.json).

- **Validity:** every arm logged "4 of 4 channels at once" (budget 23.38 GiB; caches
  up to 8.00 GiB off, 12.00 on). Available memory never fell under 17.3 GiB.
- **Deterministic:** the 25 FITS of off1 and off2 are byte-identical, and those of
  on1 and on2. 10 of the 25 are the same in off1 and on1: the dirty images and the PSFs.

| criterion | off (1 / 2) | on (1 / 2) | bound | |
| --- | ---: | ---: | --- | --- |
| 4.2 (a) restored MFS max \|Δ\| (Jy) | | 1.5e-8 / 1.5e-8 | ≤ 1.04e-4 (σ_MAD) | pass |
| 4.2 (b) MFS model flux, relative | | 9.1e-11 / 9.1e-11 | ±0.1 % | pass |
| 4.2 (c) components, major cycles | 8,183, 2 | 8,183, 2 | ±2 %, equal | pass |
| 4.4 minor + resync (s) | 574.4 / 566.6 | 421.6 / 424.9 | ≤ 0.9 × off | pass (−27 %, −25 %) |
| minor (s) | 266.8 / 262.5 | 262.2 / 264.9 | | |
| resync (s) | 307.6 / 304.1 | 159.4 / 160.0 | | −48 %, −47 % |
| wall, GeMClean's report (s) | 969.8 / 961.5 | 815.4 / 820.8 | | −16 %, −15 % |
| peak memory (GiB) | 30.34 / 30.34 | 32.56 / 32.57 | | +2.2 (the shape spectra) |

Section 5.1 projected 26 % of minor + resync for the D cut. The fit of 7.3 gave
34.1 GiB for the on arm; measured 32.6.

**What this does not show.** 4 output channels, not D's 8; 300 s of one scan; two
major cycles; an 8 GiB cache and a 44 GiB limit. At D's default limit of 8 the
caches sit at their floor, where the on path adds a third cache: neither its memory
nor its time is measured there.

**Recommendation on the default (not changed here).** Section 6 asked for a D-size
run before the default; it passes with no measured reason against. I recommend
making the option the default, as a separate change, with these in it: (1) a way to
turn it off; (2) the default path kept for `-multiscale-shape gaussian` and for a
scale whose kernel half-width exceeds its border, which the option refuses; (3)
restored images that differ by rounding, so the hashes that pin them are re-made;
(4) a run at D's default `-memory-limit` (8) first, for the extra cache. Two known
sensitivities stay: rounding decides auto-mask ties (5.5), and dev-smoke's selfcal
final image moved 13 % in model flux (5.4).

## 8. Amendment, 2026-12-02 (post hoc, after 7.5, written before any of its arms): D's default limit

7.5 left open what the option does at the limit rang passes by default
(`-memory-limit 8`), where the caches sit at their floor and the on path adds a third
cache. **Status: frozen before any arm (b8741d43); run the same day, result in 8.1.**

- **Same as 7.2:** the cut, the settings, the order (off1, on1, off2, on2), the
  exclusive hold and GPU lock per arm, the guard, and section 4's criteria 4.2 (a),
  (b), (c) and 4.4, read once by `p10_score.py` on (off1, on1) and (off2, on2). Both
  pairs must pass. The bounds are not changed for the limit.
- **Changed:** `-memory-limit 8` and no `-multiscale-cache-gb`
  ([dsize_limit8_settings.txt](results/p10-fourier-minor/dsize_limit8_settings.txt)).
  Run D's own argv (its reports on nash) has no `-multiscale-cache-gb`; D ran 0.4.0,
  which had no such default limit, so it passed no `-memory-limit` either. "D's
  default" here is what the pipeline now passes for D's configuration.
- **Channels at once:** the line may differ between off and on, because the on path's
  third cache counts against the same budget. That is part of what is measured: it
  is reported and **does not void the pair**, unlike 7.2.
- **Peak memory** (`peak_memory_bytes`) is reported for both arms against the 8 GiB
  limit. The limit is not checked on this path (7.3), so a peak above it is
  expected and is not a criterion.
- **4 output channels, not D's 8:** the owner's 16 GB virtual machine may be started
  at any time, so the plan is for about 34 GiB available, with 6 GiB kept free by
  the guard. Probes of the on path, one channel at a time, at the cache floor (4e9
  bytes) scaled by the pixels, memory only
  ([dsize-limit8-probes.json](results/p10-fourier-minor/dsize-limit8-probes.json)):

  | channels out | 2,048² peak (GiB) | 3,072² | fit at 6,144² [E] | 4 × the 3,072² peak |
  | --- | ---: | ---: | ---: | ---: |
  | 8 | 6.38 | 12.46 | 45.3 | 49.8 |
  | 4 | 4.35 | 7.88 | 26.9 | 31.5 |

  8 channels need 51 GiB available with the guard's margin, more than the plan and
  about all the host has with the machine off. 4 channels: guard peak 28 GiB, so a
  run starts with at least 34 GiB available. The probes set the limit to 2 GiB to
  force one channel at a time; they say nothing of off against on.
- **Extension:** 7.5's build (`40c26174…`) was replaced by the quick check after the
  merge of main. All four arms use the one in place now, SHA-256
  `e9cdc2c5aa6f…`; no source line under `core`, `src` or `python` differs from
  7.5's checkout except the version and lock files. It is not rebuilt until the
  arms are done. Driver:
  [dsize_limit8_run.sh](results/p10-fourier-minor/dsize_limit8_run.sh).

### 8.1 Result (2026-12-02, 18:03-19:08, glacier, exclusive, GPU lock held per arm)

The four arms ran in the frozen order, from one extension (`e9cdc2c5aa6f…`, checkout
b8741d43), guard peak 28 GiB, at least 26.0 GiB available throughout. Argv, hashes,
splits: [dsize-limit8-arms.json](results/p10-fourier-minor/dsize-limit8-arms.json);
scores, run once:
[off1-on1](results/p10-fourier-minor/dsize-limit8-off1-on1.json),
[off2-on2](results/p10-fourier-minor/dsize-limit8-off2-on2.json).

| criterion | off (1 / 2) | on (1 / 2) | bound | |
| --- | ---: | ---: | --- | --- |
| 4.2 (a) restored MFS max \|Δ\| (Jy) | | 1.5e-8 / 1.5e-8 | ≤ 1.04e-4 (σ_MAD) | pass |
| 4.2 (b) MFS model flux, relative | | 9.1e-11 / 9.1e-11 | ±0.1 % | pass |
| 4.2 (c) components, major cycles | 8,183, 2 | 8,183, 2 | ±2 %, equal | pass |
| 4.4 minor + resync (s) | 623.3 / 635.3 | 506.8 / 509.5 | ≤ 0.9 × off | pass (−19 %, −20 %) |
| minor (s) | 322.5 / 330.5 | 321.1 / 323.3 | | |
| resync (s) | 300.8 / 304.9 | 185.7 / 186.2 | | −38 %, −39 % |
| wall, GeMClean's report (s) | 1,021.9 / 1,029.1 | 900.4 / 902.4 | | −12 %, −12 % |
| peak memory (GiB), limit 8 | 24.94 / 24.95 | 26.36 / 26.36 | reported | +1.4 |

- **Channels at once: 1 of 4 in all four arms** (budget 0.00 GiB), so off and on did
  not differ. The caches may hold 3.73 GiB off and 5.59 GiB on.
- **The limit does not hold on this path, with or without the option:** the peak is
  3.1 times it (off) and 3.3 times it (on). Every arm logged that the caches and one
  lane are above the budget and that `-memory-limit` is not checked here.
- **Less gain than at 44 GiB** (−27 and −25 % there): the caches are smaller, and the
  convolver builds cost 56 s off and 89 s on, which includes rebuilding the shapes'
  `2n` spectra. The resync saving is the same order (115-119 s against 144-148 s).
- **Same images:** off1 and off2 byte-identical, on1 and on2 too (25 FITS each).
  All 25 FITS of l8-off1 equal 7.5's off1 and those of l8-on1 equal 7.5's on1, across
  the other limit, cache and extension: the limit changes no value.

**What this does not show:** 8 output channels (not run, 8 above), a whole scan, or
more than two major cycles.

**Recommendation on the default (not changed here):** unchanged from 7.5, and its
condition (4), a run at the default limit, is now met. The option can be the default
on these criteria, at a gain of about 19 % of minor + resync and 12 % of the wall
time at the default limit, for 1.4 GiB more peak memory. Conditions (1) to (3) of
7.5 remain, and so do its two sensitivities.

## 9. The default, prepared on branch `p10-default` (2026-12-03; merged the same day on the owner's decision, after 9.6)

Written before its measurements. An engineering change; the bounds are section 4's, unchanged.

- **Setting.** `MultiscaleSettings::fourier_resync` is `Auto` (the default), `On`
  (`-multiscale-fourier-resync`) or `Off` (`-no-multiscale-fourier-resync`, new); the last flag
  given wins. In the pipeline: `image.multiscale_fourier_resync` null, true or false.
- **Where the Fourier resync is not exact** (section 2: `-multiscale-shape gaussian`, or a kernel
  wider than its scale's border, which the tapered quadratic never is): `Auto` keeps the
  per-loop resync and logs `multiscale: the Fourier resync does not apply, the per-loop resync is
  used: ...`; `On` is refused as before, also by the pipeline's configuration check for the Gaussian.
- **The cache sizes** follow the resync the run uses, so `Off` and an `Auto` Gaussian run size
  their caches as main does. The report has `fourier_resync` only when the Fourier one ran.
- **Not changed:** `rang._core.multiscale_image` (the DD loops' clean) keeps the per-loop resync, which its
  results were measured with.

**To hold before the hand-back:**

1. `-no-multiscale-fourier-resync` and an `Auto` Gaussian run: every FITS byte-identical to main's
   extension, on dev-smoke's selfcal final image, dev-smoke's image stage and the dev-img-3k cut; on
   S3 every FITS equal to the archived `off1` hashes
   ([s3-hashes.json](results/p10-fourier-minor/s3-hashes.json)).
2. The default equals `-multiscale-fourier-resync` byte for byte on the same three, and the archived
   `on1` hashes on S3.
3. The default against the switched-off path: section 4's 4.2, reported for each image. dev-smoke's two images
   are reported but do not decide ([selfcal-sensitivity.md](selfcal-sensitivity.md) 7).
4. Pinned hashes that change: each listed with the size of its change.

### 9.1 Result (2026-12-03, glacier, shared 16-slot holds, `-j 16`)

[default_arms.sh](results/p10-fourier-minor/default_arms.sh) with main's extension (sources
e36af30e, SHA-256 `31ef5a23…`) and the branch's (`e97ddf52…`);
[default-identity.json](results/p10-fourier-minor/default-identity.json) by
`default_identity.py`, scores `default-score-*.json` by `p10_score.py`.

| | dev-smoke selfcal final | dev-smoke image stage | dev-img-3k 300 s, 3,072², 4 ch | S3, 4,096², 4 ch |
| --- | ---: | ---: | ---: | ---: |
| 1. switched off = main (FITS) | 15 of 15 | 15 of 15 | 25 of 25 | 25 of 25 (archived `off1`) |
| 1. Gaussian, not asked for = main | 15 of 15 | 15 of 15 | 25 of 25 | not run |
| 2. default = explicit | 15 of 15 | 15 of 15 | 25 of 25 | 25 of 25 (archived `on1`) |
| default = main (the dirty images, the PSFs, more where f32 hides it) | 12 of 15 | 6 of 15 | 10 of 25 | 10 of 25 (5.3's arms) |
| 3. restored MFS max \|Δ\| (Jy) / σ_MAD | 0 / 6.2e-3 | 3.1e-8 / 1.1e-2 | 1.5e-8 / 2.3e-4 | 7.5e-9 / 2.4e-5 |
| 3. MFS model flux, relative | 4e-15 | 3.0e-11 | 6.8e-12 | 1.3e-9 |
| 3. components, cycles | equal | equal | equal | equal |
| minor + resync (s), off → default (one run, shared, not a timing) | 4.8 → 3.9 | 25.5 → 23.7 | 98.9 → 71.3 | 81.8 → 54.9 |
| peak memory (GiB), off → default | 2.24 → 2.34 | 2.31 → 2.39 | 10.35 → 11.06 | 15.79 → 16.55 |

- **Every point of the list holds.** (`default-score-image.json` says `pass: false` from criterion 4.4 only, the
  speed, which these single shared runs do not test.) The Gaussian arms log the fall-back line; an explicit
  `-multiscale-fourier-resync` with a Gaussian exits 2 with the reason. Only runs with the Fourier
  resync have `fourier_resync` in the report.
- **The cut to its own stop** (no `-nmiter`, 54,507 components, 4 cycles, 3 sigma inside the mask;
  `default-score-3kfull.json`): every criterion of 4.2 passes: restored max |Δ| 2.1e-8 Jy =
  1.5e-4 σ_MAD, model flux 4.3e-8, components and cycles equal; minor + resync 245.0 → 186.7 s
  (one run each, shared host). selfcal-sensitivity.md 8.1.
- **A kernel wider than its border** cannot be made from the command line with the tapered
  quadratic, so that fall-back is tested on the function that decides it
  (`the_fourier_resync_falls_back_only_when_not_asked_for`), not on a run.
- **Pinned hashes (4).** No test, fixture manifest, notebook or workflow in the repository pins the hash of a
  multiscale image: none had to be re-made, and the test suite passes with the new default. What
  the default changes are the archived research hashes, which stay as records:

  | archive | was (off) | the default now gives | size of the change (restored MFS, model flux) |
  | --- | --- | --- | --- |
  | `s3-hashes.json` | `main`, `off1`, `off2` | `on1` (25 of 25) | 7.5e-9 Jy = 3.1e-4 σ; 1.3e-9 |
  | `dsize-arms.json`, `dsize-limit8-arms.json` | `off1`, `off2` | `on1`, `on2` by section 2's construction (not rerun) | 1.5e-8 Jy = 1.4e-4 σ; 9.1e-11 |
  | dev-smoke `bench.json`s, image stage | `off` | `on` | 3.1e-8 Jy = 2.9e-6 σ; 3.0e-11 |
  | dev-smoke `bench.json`s, selfcal final | `off` | `on` | 0.12 σ; 13 % of a 0.19 Jy net flux ([selfcal-sensitivity.md](selfcal-sensitivity.md): generic, not P10) |

- **dev-smoke's `--expect` against an older main** will list the image and selfcal FITS, and
  selfcal's stores (gains by 7.6e-7), as differences. `--set image.multiscale_fourier_resync=false` gives
  the old bytes.
- **Not done here:** nash, D's full size, the full local check with the oracles (left to the
  coordinator's merge check). `rang._core.multiscale_image` is untouched.

### 9.2 Through the pipeline (2026-12-03, glacier, shared 16 slots)

`tools/dev_bench.py dev-smoke`, whole fixture, the branch's build at 743f1d08 (main merged; no change under
`core` or `src`), against the arms of [selfcal-sensitivity.md](selfcal-sensitivity.md) 6.1, made with
main's code:

- `--set image.multiscale_fourier_resync=false` against main's default: 5 differences, all JSON reports
  that hold the argv or the extension's SHA-256 (`image-report.json` of three images, two
  `summary.json`). Every FITS, gain store, table and MS file is byte-identical.
- No setting against main with `-multiscale-fourier-resync` in `image.extra_args`: the same 5 reports, every
  FITS, gain store, table and MS file byte-identical.

`default-pipe-off-bench.json`, `default-pipe-on-bench.json`.

**For the coordinator:** a run that moves to a build with this default changes its resync path in the
middle. Campaigns in flight (UHF H, the S-band gate) keep their own wheel or set
`image.multiscale_fourier_resync: false` from the first build that has the key; not checked here.

### 9.3 After the merge of main 40759485 (#71, dev-smoke-sky), 2026-12-03

**What changed since fd8aa4ce** (written with the merge, before any arm of 9.4):

- The memory estimate and the caches' split of #71 read the setting itself, which is no longer a yes or no. Both now ask what the
  run will do: `cache_within` and `cache_hold` by `uses_fourier()`; `check_memory_multiscale`, which knows the scales, by
  `resolve_fourier`, the function the loop asks, so a Gaussian shape or a kernel wider than its border is estimated on the
  per-loop path. Neither path's estimate is always the larger one, so the larger of the two would not do.
- The loop still gets the setting as asked, decides itself and logs the fall-back line.
- With a memory limit an explicit `-multiscale-fourier-resync` that cannot hold is now refused before the first PSF.
- The memory test (`core/tests/gemclean_memlimit.rs`) has five cases: joined off, joined default, separate off, separate default, joined
  Gaussian. Its "off" cases pass the switch; without that they would have moved to the new default and left the
  per-loop path untested.
- No code of the resync itself changed on either side beyond #71's own, which left the FITS byte-identical.

**To run again, with section 4's bounds unchanged:** 1 to 3 of section 9's list on the same data, S3 against its archived hashes; the
pipeline of 9.2; the estimate E against the peak working set M at 3,072² on the 300 s cut, limits 8 and 44, default, off and Gaussian
(E at least M in each). **New:** 8 output channels at 3,072², two major cycles, `-memory-limit 24`, default against off (4.2) and off
against main (bytes); `dev-smoke-sky` with `-nmiter 2` in both arms, judged by the bounds of `docs/agents/dev-fixtures.md` (net model flux
0.1 %, restored max |Δ| 1 σ_MAD). Driver: [merged_arms.sh](results/p10-fourier-minor/merged_arms.sh).

### 9.4 Result (2026-12-03, 06:45-08:25, glacier, shared holds; single runs beside other jobs, no timing)

Branch at 026870be (merge of fd8aa4ce and main 40759485): extension `92544c5a…`, `gemclean.exe` `58e5ac60…`. Main at 40759485: `494e6793…`,
`6421fa3a…`. `-j 8`, except S3 and the 8 channels at `-j 4`. The cut's columns equal `dsize-cut.json`. All figures:
[merged-results.json](results/p10-fourier-minor/merged-results.json), by `merged_collect.py`.

**Bytes.** Everything 9 asked for holds again:

| | dev-smoke selfcal final | image stage | dev-img-3k 300 s, 3,072², 4 ch | S3, 4,096², 4 ch |
| --- | ---: | ---: | ---: | ---: |
| switched off = main (FITS) | 15 of 15 | 15 of 15 | 25 of 25 | 25 of 25 (archived `off1`) |
| Gaussian, not asked for = main | 15 of 15 | 15 of 15 | 25 of 25 | not run |
| default = explicit | 15 of 15 | 15 of 15 | 25 of 25 | 25 of 25 (archived `on1`) |
| default = main | 12 of 15 | 6 of 15 | 10 of 25 | |

- **Pipeline (dev-smoke, whole chain):** switched off against main, and no setting against main with
  `-multiscale-fourier-resync` in `image.extra_args`: 5 differences each, the JSON reports with the argv and the binary's hash. Every other file is equal.
- The cut at limits 8 and 44 gives the FITS that #71 archived, off and default alike (`records.json`). At 8 channels the
  45 FITS of off equal main's.

**Criteria 4.2, default against off** (bounds as frozen):

| | restored MFS max \|Δ\| (Jy) / σ_MAD | model flux, relative | components, cycles |
| --- | ---: | ---: | --- |
| dev-smoke selfcal final | 0 / 6.2e-3 | 4.2e-15 | equal |
| dev-smoke image stage | 3.1e-8 / 1.1e-2 | 3.0e-11 | equal |
| 3,072², 4 channels | 1.5e-8 / 2.3e-4 | 6.8e-12 | 7,157, 2 |
| S3 | 7.5e-9 / 2.4e-5 | 1.3e-9 | 22,900, 3 |
| **3,072², 8 channels (new)** | 1.5e-8 / 2.2e-4 | 1.7e-10 | 7,118, 2 |

All pass. `pass: false` for the dev-smoke image stage is criterion 4.4 only, the speed (−8 %, one shared run), as in 9.1.

**`dev-smoke-sky`, `-nmiter 2` in both arms** (bounds of `docs/agents/dev-fixtures.md`: flux 0.1 %, 1 σ_MAD): image stage 4.7e-10 Jy = 2.1e-6 σ,
flux 2e-16, 7,989 components in both. Selfcal final 3.7e-9 Jy = 1.7e-5 σ, flux 1.1e-9, 8,554 in both; it contains the Sp solve's response to the
image stage's rounding, which that tolerance was not measured with. **Both are within the bounds.** 34 hashes differ: FITS, reports, the
Sp gains, the corrected column.

**Memory: E, the estimate, against M, the peak working set (GiB).**

| run | M off | M default | E off | E default | E / M off | E / M default |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3,072², 4 ch, limit 8 | 7.00 | 7.25 | 7.84 | 7.99 | 1.119 | 1.102 |
| 3,072², 4 ch, limit 44 | 8.78 | 9.76 | 9.94 | 11.24 | 1.132 | 1.152 |
| 3,072², 8 ch, limit 24 | 14.69 | 15.27 | 16.05 | 16.59 | 1.092 | 1.086 |
| dev-smoke image stage, limit 8 | 1.90 | 1.97 | 2.25 | 2.58 | 1.185 | 1.305 |
| dev-smoke selfcal final, limit 8 | 1.82 | 1.93 | 2.14 | 2.47 | 1.177 | 1.279 |
| S3, cache 30 GiB, no limit | 11.49 | 12.24 | – | – | – | – |
| 6,144², 4 ch, limit 8 (refused, exit 2) | – | – | 18.80 | 19.37 | – | – |
| 6,144², 8 ch, limit 8 (refused, exit 2) | – | – | 32.16 | 31.11 | – | – |

- **E is at least M in every run with a limit**, Gaussian included (limit 8: M 7.02, E 7.97; limit 44: 8.66, 10.46; both log the fall-back line), and M is under the limit
  in every one. The Gaussian's E is the per-loop path's with its wider shapes, not the Fourier resync's.
- **The memory test passes** with five cases, Windows here and Linux in CI (`tests` on 026870be). Heap bounds: joined off and default 54.76 images,
  separate off and default 51.75, as #71; the new joined Gaussian case measured 56.60 (attributed to its wider shapes, not traced block by block), bound 58.3, set after that
  measurement by the same 3 % rule (the first run had reused the 56.4 of the tapered case and failed on it). The kernel wider than its border
  cannot be made from the command line; the function that decides it is tested, not a run.
- **The estimate with the default is 0.1 to 1.3 GiB above the old path's in the runs at 3,072² and 0.6 at 6,144² with 4 channels** (1.1 lower with 8). A run with a limit that only just
  fits the old path can now be refused, and is not switched to the old path on its own.

**8 output channels at 3,072²** (74,214 rows, 300 s, 2 major cycles, limit 24, `-j 4`, one run per arm): default against off passes 4.2 (above), off
equals main byte for byte; M 14.69 → 15.27 GiB (+0.6), all 8 channels at once in each. Minor + resync 328 → 295 s (−10 %), the minor loop slower
(101 → 133 s) and the resync faster (228 → 162), wall 498 and 499 s. One run on a shared host at 4 threads: no speed claim either way. The default arm's initial
dirty images (11.6 → 17.5 s) and major cycles (43 → 54 s) were slower too, and that code is the same in both arms: the host's load changed between them. **Not shown:** 6,144² with
8 channels, a whole scan, more than 2 major cycles, a limit that binds.

**For the owner's decision: what speaks for and against at D's size.** The gain of 7.5 and 8.1 was measured before #71, at the limits 44 and 8. Limit 8
is now refused at 6,144². After #71 that size has one pair of runs, at limit 20 (multiscale-memlimit.md 4): the Fourier resync was the slower of the two (1,422 against 1,238 s,
shared host), with the caches near their minimum. **No run after #71 at 6,144² with a roomy limit exists**, with or without the Fourier resync. *(Superseded the same day by 9.5 and 9.6.)*

**Limits.** Single runs on a shared host; timings are not comparable. Not run: 6,144² again, nash, the full local check with the oracles (left to
the coordinator's merge check), a Gaussian S3, the cut to its own stop (9.1 had it; its FITS at two cycles are unchanged), Linux at a real size.

**Failed attempts.** The memory test's first run (above). The fixture copy's first start (a `bash` that was WSL's) and the cut's first start (a relative interpreter
path) failed at once. The first build of main's extension installed the wrong crate (`maturin -m core/py/Cargo.toml`) and was replaced before any
arm. No arm was rerun or left out.

**For the coordinator.**

- Branch `p10-default`: the measured product code (026870be), these records, and main 66bbe908 merged after the arms (records and one
  oracle script, no product code). Not merged into main: the owner decides.
- Left to the merge check: the full local check with the oracles.
- A `-memory-limit` that fits only the per-loop resync is refused with the default, not switched to the per-loop resync; the configurations
  listed in multiscale-memlimit.md 6 are above 8 GiB either way.
- The memory test's separate default and joined Gaussian cases passed on Linux in CI; their margins there were not read.
- `research/README.md` on main holds two index lines twice (DL0 profile, run speed); not touched here.

### 9.5 Amendment, 2026-12-03 (written before any of its runs): is it faster after #71?

9.4 settled the images, not the speed: the gains of 5.3, 7.5 and 8.1 were measured before #71 changed the caches, the lanes and the limit.

**Hypothesis.** On the merged code the Fourier resync (default, "on") has a lower wall time than the per-loop resync
(`-no-multiscale-fourier-resync`, "off").

**Runs.** One `gemclean.exe` (SHA-256 `58e5ac60…`, the product code of 026870be, copied to the scratch), glacier, `-j 16`, each run in its own
exclusive heavy-lock hold with the GPU lock inside; no `-memory-report`. The cut is the 300 s of dev-img-3k, settings as in 9.4 (2 major cycles).

| set | data and limit | order |
| --- | --- | --- |
| a | 6,144², 4 channels, limit 44 (roomy) | off1 on1 on2 off2 |
| b | 6,144², 4 channels, limit 20 (tight) | off1 on1 on2 off2 |
| c | S3 (4,096², 4 channels, cache 30 GiB, no limit, 3 cycles) end to end, 5.3's arguments ("replay" read as the run again, not `-replay`) | off1 on1 on2 off2 |
| d | 3,072², 8 channels, limit 24 | off1 on1 |

Sets in the order d, c, b, a, because only a needs about 38 GiB available. If a and b together pass 3 h, their second pairs are dropped, a's last, and that is said.

**Measured per run:** the wall time (GeMClean's report, `seconds.wall`: the decision figure), minor, resync, major and the split, peak working set M,
convolvers and twice-convolved sets built, the FITS hashes. Validity: the hashes of a set's two off runs are equal, and so are those of its two on
runs; b's equal #71's archived ones. A run that the memory guard stops is a failed run, reported. A pair is repeated only if a hold was
disturbed, with the reason; nothing else is rerun.

**Rule (frozen).** R = median wall on / median wall off, per set (two runs per arm: the mean; one run: the run).

1. **Default on** if R(a) ≤ 0.97 and R(b), R(c) and R(d) ≤ 1.02.
2. **On only with a roomy limit** (the per-loop resync where the caches would not hold every item) if R(a) ≤ 0.97, R(c) and R(d) ≤ 1.02, and R(b) > 1.02.
3. **Opt-in** (main's state today) in every other case, also when R(a) is between 0.97 and 1: too little for other bytes and a third cache.

Single exception, for d, which has one pair: if R(d) > 1.02, one more pair (on2 off2) is run and the four decide. If the two runs of one arm in a set differ by
more than the distance from R to its bound, the set is called undecided beside the rule's outcome. The rule is a recommendation; the owner decides.

Driver: [timing_run.sh](results/p10-fourier-minor/timing_run.sh), [timing_arm.py](results/p10-fourier-minor/timing_arm.py).

**Amendment to 9.5, 2026-12-03, 10:05** (d, c and b-off1 had run; b-on1 was queued; the rule and its bounds are unchanged).

- **Pause.** After b-off1 (ended 09:53) the exclusive ticket waits for a GPU training of F8 (4 slots, to about 11:45) and an S-band download (1 slot),
  by the coordinator's decision. b-on1 and later run after it: same build, same data, nothing else changed. b-off2 closes the set
  after the pause, so it checks b-off1; a is wholly after it.
- **Memory.** At 10:02 Windows had 4.2 GB available, WSL's file cache holding about 44 GB. A 6,144² run starts only with its expected peak plus 4 GB
  available (the guard asks for 6: 26 GiB for b, 38 for a, and refuses otherwise); else a check every 5 minutes, at most 45, then a report instead of a start.
- **Recorded from b-on1 on:** available memory before and after, and the pages read in and written out by the whole host during the run.
  **Invalid run:** available under 2 GiB at any moment (the guard ends a run under 3), or over 1 GiB written out, or over 5 GiB read in (the cut is
  3.8 GB, a mapped read of it would count). It is repeated and the first one stays, labelled.
- **10:28, b-on1 refused, no run:** F8's training ended at 10:27 (earlier than planned); the guard found 21.4 GiB available, wanted 26, and exited 75.
  `timing_run.sh` now checks the memory before it queues, so that a wait holds no lock (changed here, before any further run).
- **Rule for b, 2026-12-03, 10:44 (first written as 10:50; the commit 6f24a159 is at 10:44:47), by the coordinator.** b-on1 (started 10:28:30) overlapped the start-up of the S-band download from 10:28:34 to about 10:28:54
  (Python and katdal start, RDB hashing, idle priority; no measured effect). **I had already read b-on1's wall, 945.0 s, and b-off1's, 1,057 s, when this line was
  written.** One extra run, **b-on3**, same settings, exclusive, goes at the end of the queue. R(b) is decided **without b-on1**: the median of b-on2 and b-on3
  against the median of b-off1 and b-off2. All three b-on walls are reported, and the medians with and without b-on1, and whether the outcome of 9.5 depends on it.
- b-on1 also read 4.88 GiB in from disk over the host (bound 5) and wrote 0.0 out, 46 GiB available at its start and 51 at its end.
- **11:19, b-off2 invalid by the rule of 10:05** (walls so far already read: b-off1 1,057, b-on1 945, b-on2 929, b-off2 1,113 s). The host read 87.5 GiB in during it (bound 5), wrote 0.02 out,
  and never had less than 27 GiB available, so it was not memory. Windows' SearchIndexer.exe has read 684 GiB since boot and is a candidate; not shown for that window, and not touched.
  The run stays, labelled; **b-off3** repeats it after b-on3. The bound is not changed. R(b) is then the median of b-on2 and b-on3 against that of b-off1 and b-off3; every wall is
  reported, and the ratio with the invalid run and b-on1 in it too. b-off1 ran before paging was recorded, so it cannot be checked. An invalid run of a is repeated once in the same way.
- **11:57, a-off1 invalid by the same bound, narrowly:** 5.15 GiB read in (bound 5), 0.02 written out; wall 1,005 s, read before this line. The bound was a guess at what a mapped read of the
  cut costs and is not changed now; **a-off3** repeats it once, after b-off3. The wall of a-off1 stays in the report.

### 9.6 Result of 9.5 (2026-12-03, 09:03-13:24, glacier, one exclusive hold per run, `-j 16`)

**By the frozen rule: outcome 1, default on.** R = median wall on / median wall off, GeMClean's `seconds.wall`;
[timing-results.json](results/p10-fourier-minor/timing-results.json) by `timing_collect.py`.

| set | off walls (s) | on walls (s) | R | bound | R with every run |
| --- | --- | --- | ---: | ---: | ---: |
| a: 6,144², 4 ch, limit 44 | 922 (1,005 and 915 invalid) | 777, 769 | **0.838** | 0.97 | 0.838 |
| b: 6,144², 4 ch, limit 20 | 1,057, 1,011 (1,113 invalid) | 929, 908 (945 left out) | **0.888** | 1.02 | 0.879 |
| c: S3, 4,096², 4 ch | 126, 127 | 98, 106 | **0.809** | 1.02 | 0.809 |
| d: 3,072², 8 ch, limit 24 | 258 | 196 | **0.760** | 1.02 | 0.760 |

- **b-on1 does not change the outcome.** The three on walls of b are 945, 929 and 908 s: median 918 without b-on1 (R 0.888), 929 with it (against the valid off runs 0.898).
- **Spread.** The largest spread of one arm is 8.4 % (c, on), and 9.8 % for a's three off runs counting the invalid ones; the distance from R to its bound is 13 % at a, 13 % at b,
  21 % at c and 26 % at d. No set is undecided by 9.5's test. But d has one run per arm and a one valid off run, so those spreads rest on nothing (d) or on invalid runs (a).
- **Same images:** within each arm every FITS hash is equal (25, or 45 in d); a and b, off and on, equal #71's archived 6,144² hashes.

| valid runs, seconds | minor | resync | major | M (GiB) | E (GiB) | convolvers / twice-convolved sets built |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| a off / on (mean) | 165 / 168 | 324 / 167 | 72 / 75 | 28.17 / 30.93 | 35.9 / 37.1 | 9, 6 / 9, 6 |
| b off / on (mean of off1 off3, on2 on3) | 296 / 307 | 320 / 186 | 70 / 72 | 18.18 / 18.20 | 19.8 / 20.0 | 267, 170 / 419, 170 |
| c off / on (mean) | 33 / 34 | 56 / 30 | 10 / 10 | 11.6 / 12.4 | – | 7, 4 / 7, 4 |
| d off / on | 56 / 56 | 123 / 63 | 18 / 17 | 14.87 / 15.41 | 16.3 / 16.8 | 8, 8 / 8, 8 |

E is at least M in every run with a limit. The on path takes 2.8 GiB more at 6,144² with a roomy limit, 0.5 to 0.8 at the smaller sizes, and nothing more at limit 20.
The wall outside minor, resync and major (PSFs, weights, writing) is about 360 s at 6,144² and the same code in both arms.

**Why #71's single pair at 6,144², limit 20, had the Fourier arm slower (1,422 against 1,238 s).** Read from its records, not a new run: the parts that are the same code in both arms were
slower in its Fourier arm (map convolutions 128 against 101 s, `find_maxima` 139 against 101, components 184 against 147, twice-convolved builds 156 against 125) and so was the time outside
the loop (537 against 373 s). That is consistent with the host's load during that arm; its resync was faster (264 against 366 s). Attributed, not proved. In exclusive holds the on arm is 12 % faster.

**What the tight limit does cost** (b against a), both resyncs:

- **Twice-convolved sets:** 170 builds against 6, about 100 s in each arm. One set is 4 × 6,144² f64 = 1.2 GB, so the caches of 1.2 to 1.8 GB each hold one.
- **Convolvers and the shapes' 2n spectra, on arm only:** 419 convolver builds against 267, and 50 against 17 s in `convolver_builds`, which also times the spectra's rebuilds. The Fourier path splits the same budget over three
  caches instead of two, so each holds less.
- **Memory per lane is not it:** one lane at a time in both arms, and the resync's beam convolutions are the part that falls (262 → 144 s).

**Possible fix, proposed and not built; the same bytes.** Divide the budget by rebuild cost instead of equally: the convolvers and 2n spectra are small and cheap to hold, so keep them all first and give the
twice-convolved sets what is left. The most it can win is the on arm's extra build time, about 33 s of 920 (3.6 %); at a roomy limit nothing. Every cached item is rebuilt to the same bits, so it would change no FITS.
Not worth doing before a use at a tight limit asks for it.

**Validity, dated facts** (rules in 9.5's amendments; the bounds were not changed):

- b-off2 (87.5 GiB read in by the host, bound 5), a-off1 (5.15) and a-off3 (7.51) are invalid by the paging bound. Available memory was never under 16 GiB in any run and at most 0.02 GiB
  was written out, so it was not memory pressure on these figures; the reader was not identified (Windows' SearchIndexer.exe, 684 GiB since boot, is a candidate). The bound is a guess, and at its edge:
  the a-on runs read 0.2 and 0.9 GiB. **a-off3 was the one allowed repeat and failed too, so a has one valid off run.** Its excluded off runs took 1,005 and 915 s against the valid 922; with the fastest of the three R(a) is 0.844.
- The runs a, b-on1 onwards and the repeats ran after a pause of 35 minutes (F8's training, 09:53 to 10:28) and one memory refusal at 10:28, which started no run; a-off1 and a-on1 also waited 11 and 7 minutes for other sessions' checks. Same build (`58e5ac60…`), same data.
  b-off1 (before) and b-off3 (after) agree to 4.5 %. b-off1, c and d have no paging record. A Python prompt that I started by mistake at 10:44 stayed open in the background until about 13:05, so during
  b-on2 to b-off3; its CPU use was not recorded (it waited for input).
- Of the planned runs nothing was dropped: a and b took about 3 h of holds with the repeats, 2.1 h without.

**Not shown.** 4 output channels at 6,144² (8 refused at any limit under 31), a whole scan, more than 2 major cycles (3 for S3), another host, Linux, and a limit between 20 and 44.

### 9.7 Splitting the cache budget by rebuild cost: null (2026-12-04, glacier; no product code)

The follow-up of 9.6 ("divide the budget by rebuild cost: keep the convolvers and 2n spectra first, give the twice-convolved
sets what is left") was checked on an access trace before any code. An engineering question: it could change no FITS, only
how often items are rebuilt. **Outcome: null. No split or eviction rule that holds no more bytes than today's caches rebuilds
less on the trace, and at limit 20 the caches are already at the size the limit allows. No branch code.**

- **The premise does not hold at D's size.** At 6,144², 4 channels: a twice-convolved set is 1.21 GB, a 2n spectrum 0.60 GB,
  a convolver 0.31 GB (compact grid 6,174). Keeping every convolver and spectrum of the 8 shaped scales takes 7.3 GB; b's caches
  held 2.53 GiB (2.72 GB, 3 convolvers, 1 set, 1 spectrum) beside one 0.84 GiB lane in a 3.38 GiB budget, so `-memory-limit`
  binds them, not the three-way split. With one set and one spectrum in use (1.81 GB) the 0.91 GB left hold 3 convolvers:
  today's split. Read from 9.6's records (b-on2: `cache_bytes` 2,344,726,558, the two log lines); the 6,144² cut was not
  rerun, since the dev-img-3k fixture is on nash only.
- **Trace.** A temporary build of main 4d6a7e7a that prints each `Cache::reserve` (cache, scale, miss) to stderr, not
  committed: S3 (4,096², 4 channels, 5.3's arguments) with `-multiscale-cache-gb 1` in place of 30, so the caches bind as in b
  (each 0.5 GiB: 2 convolvers, 1 set, 1 spectrum). One run, shared 16-slot hold, not a timing: wall 117 s (98-106 s at 30 GiB in
  9.6), 9.6 s rebuilding twice-convolved sets and 6.9 s convolvers and spectra; 22,900 components, 3 cycles; **all 25 FITS equal
  the archived `on1` hashes** ([s3-hashes.json](results/p10-fourier-minor/s3-hashes.json)), so the budget changes no byte here either.
  [cache-trace-s3.txt](results/p10-fourier-minor/cache-trace-s3.txt): 328 convolver, 111 set and 43 spectrum accesses.
- **Replay** ([cache_sim.py](results/p10-fourier-minor/cache_sim.py), [cache-sim.json](results/p10-fourier-minor/cache-sim.json)):
  costs per build 0.183 s (set), 0.08 (spectrum), 0.027 (convolver), from the run's split. The replay reproduces the run's builds
  exactly (175 convolvers, 53 sets, 26 spectra; 16.5 s). Within today's held bytes (1.17 GB):

  | rule | rebuild seconds (of 117 wall) |
  | --- | ---: |
  | today: three LRU caches, 2 / 1 / 1 items | 16.50 |
  | any other split by items (each cache at least one) | does not fit |
  | the convolver cache evicting the most recently used (the scan in `find_maxima` is cyclic) | 17.13 |
  | one pooled byte budget, LRU | 16.42 |
  | one pooled byte budget, GreedyDual-Size (rebuild cost per byte) | 17.94 |

  Only by holding the bytes the integer split leaves unused (up to 1.5 × `-multiscale-cache-gb`, +0.44 GB here) would the
  replay save 3.1 s (4 convolvers, 1 set, 1 spectrum: 13.4 s), 2.6 % of the wall, under S3's spread within an arm (8.4 %, 9.6).
  That is a larger cache, not a better split; with `-memory-limit` the estimate's shrinking already spends that slack.
- **Limits.** One trace, on S3; costs per build estimated from one run (spectrum against convolver split assumed 3 : 1); the item
  in use is not taken out of the pool in the replay. Not run: the 6,144² cut (nash fixture), an implementation, a timing.

**For the coordinator:** close the follow-up of 9.6 as null; nothing to merge but these records. A gain at a tight limit would need
fewer bytes per item (convolvers counted at their own size instead of the widest's, f32 twice-convolved sets), not a new split.
