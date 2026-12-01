# P10: Fourier-domain resync in GeMClean's multiscale minor loop

Branch `p10-fourier-minor` from `origin/main` `7e17b1be`, started 2026-12-01
on glacier (Windows, 16 threads, 63 GB). Task P10 of
[speed-research.md](speed-research.md) (section 2, row P10), after P1 and P2
([run-speed.md](run-speed.md) sections 6.2 and 7) and the P12 null
([p12-gpu-conv.md](p12-gpu-conv.md)).

**Status: proposed (2026-12-01).** This note is committed before any code.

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
  budget as the other caches (a rebuilt spectrum has the same bits). Scale 0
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

(none yet)
