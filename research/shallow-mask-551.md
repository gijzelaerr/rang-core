# Selfcal masks: shallow unmasked clean, then deep inside breizorro ∪ found (#551)

Frozen 2026-12-16, before the code. Scientific (imaging), off by default.

## Question

Can a selfcal image mode with these two phases reduce the negative model of
a field like ESO 137-006 without losing faint sources?

1. Clean **unmasked** to a shallow stop of `s` sigma (3-4).
2. Clean deeper, to the cut-off, inside the union of a breizorro mask
   (`rang.mask` on the previous image, rebuilt every round) and the pixels
   phase 1 found.

ESO 137-006 now has -8.1 Jy of negative components against +74.4 Jy
(research/dr-limit.md).

Earlier results this builds on:
- research/eso137-masked-rerun.md, run 1: a 6.5σ breizorro mask alone left
  602 sources of 4-6.5σ in the residual, and rms rose by 7 %.
- research/wide-mask.md: fixed masks halve the negative model, but the
  inner rms rises by 17-38 %.
- research/selfcal-warm-start.md: the default `-auto-mask 4` cleans every
  peak above 4σ anywhere, then on inside only what it found. It never
  bounds the deep clean by where emission is.

## Change

1. **gemclean `-fits-mask-after-auto`.** With `-auto-mask`/`-abs-auto-mask`
   and `-fits-mask`, phase 1 (to the auto-mask threshold) runs without the
   FITS mask, and phase 2 cleans inside the automatic mask OR the FITS mask.
   - It applies to Högbom, `-join-polarizations` and `-multiscale`. With
     multiscale, every scale's automatic mask is OR-ed with the FITS mask, or
     with the scale's eroded FITS mask under `-fits-mask-scales`.
   - Without the flag, nothing changes: today phase 1 uses the FITS mask and
     phase 2 the automatic mask alone.
2. **Config `selfcal.cleanmask_shallow`.** A per-image list like
   `cleanmask_thr`, empty by default. For an image whose `cleanmask_method`
   is `breizorro`, a value `s` adds `-auto-mask s -fits-mask-after-auto` to
   that image. An empty list hashes as before (stage hash unchanged).

## Cut (synthetic, cloud), rule decided now

Field: the #541 simulator (1024 px, 1.5", 64 antennas, 2 h, 8 channels).
Sources:
- 200 points log-uniform at 3-300σ;
- an extended Gaussian of 30 px FWHM holding 30 % of the flux;
- a 2 % gain-phase error on 8 antennas, so that selfcal has something to do.

Three seeds (554, 555, 556). Three rounds of phase selfcal and a final image,
multiscale, cut-offs 3, 2, 1.5 and 1σ as the showcase. Arms:
- **A**: `-auto-mask 5, 4, 4` (the showcase).
- **B**: breizorro 6.5σ alone (run 1).
- **C**: breizorro 6.5σ plus `cleanmask_shallow: [4]`.

Measures (final image, against the truth): negative model flux, ring
residual rms (outside 2 × the extended source), the number of true
sources ≥ 5σ with a recovered flux within 20 %, and model flux error inside
the extended source.

**Pass (outcome 1):** in every seed,
- C's negative model flux is ≤ 0.7 × A's;
- C's ring rms is ≤ 1.02 × A's;
- C recovers at least A's count minus 2;
- C's extended-source flux error is no worse than A's + 1 % of its flux.

**Outcome 2:** the negative model drops but one of the other measures fails:
reported, not proposed as a default. **Outcome 3:** no drop.

The real claim is a host run on ESO 137-006, the showcase config with C
against A (glacier or nash). It is not run here.

## Amendment 1 (2026-12-16, before any cut run): the details the cut left open

Written after the code and before any simulation was made or run. It fixes
readings the text above leaves open; the pass rule is unchanged.

- **σ** is the simulator's natural-weight image noise target, 20 µJy. The
  points are 60 µJy to 6 mJy, log-uniform, at uniform positions in the inner
  two-thirds, no separation rule.
- **Extended source:** one circular Gaussian, FWHM 30 px (45"), centred at
  a uniform position in the inner third, flux 0.3/0.7 × the points' sum, so it
  holds 30 % of the total.
- **Gain error:** "2 % gain-phase error" is read as a constant phase offset on
  8 antennas (drawn per seed, not the reference antenna) with |g − 1| = 2 %,
  φ = ±2 asin(0.01) (sign random). The data are multiplied by g_p g_q^*.
- **Seeds:** for seed S in 554, 555, 556: sky seed S, noise seed S + 1000,
  gain seed S + 2000. 64 antennas, 2 h at 8 s, 8 channels 1.3-1.5 GHz, dec
  −45°.
- **Selfcal:** `rang-core selfcal` on DATA, 3 rounds of `Sp` at solint 15
  integrations, reference antenna the first; image section size 1024, scale
  1.5asec, Briggs 0, mgain 0.9, multiscale, niter 1e6;
  `clean_cutoff: [3, 2, 1.5, 1]`.
- **Arms.** Image 1 has no image before it in a selfcal-only run, so it is
  `-auto-mask 5` in every arm; the arms differ from image 2 on:
  - A: `cleanmask_method: [wsclean]`, `cleanmask_thr: [5, 4]`;
  - B: `cleanmask_method: [wsclean, breizorro]`, `cleanmask_thr: [5, 6.5]`;
  - C: B plus `cleanmask_shallow: [4]`.
- **Measures** on the final image (image 4):
  - negative model flux: the sum of the negative pixels of the model image;
  - ring rms: the residual image's rms over pixels farther than 60 px
    (2 × FWHM) from the Gaussian's centre;
  - recovered: true points ≥ 5σ (100 µJy) whose restored-image maximum within
    2 px of the true position is within 20 % of the true flux;
  - extended flux error: |model sum − true sum| within 60 px of the Gaussian's
    centre (true sum: the Gaussian and any points there), as % of the
    Gaussian's flux.
- Scripts: research/results/shallow-mask-551/sim551.py and score551.py.

## Result (2026-12-16): outcome 3, no drop

Run in the cloud on 1f9b9973 (scripts and numbers in
research/results/shallow-mask-551: `sim551.py`, `arm.sh`, `score551.py`,
`score.json`; about 110 s per selfcal run).

| seed | arm | negative model (mJy) | ring rms (µJy) | recovered ≥ 5σ | extended error |
|---|---|---|---|---|---|
| 554 | A | −2.6 | 29.68 | 164 / 183 | 4.00 % |
| 554 | B | −10.1 | 29.62 | 165 / 183 | 1.63 % |
| 554 | C | −12.5 | 29.43 | 164 / 183 | 1.57 % |
| 555 | A | −2.9 | 29.59 | 162 / 178 | 3.61 % |
| 555 | B | −12.0 | 29.49 | 162 / 178 | 1.34 % |
| 555 | C | −14.1 | 29.32 | 162 / 178 | 1.34 % |
| 556 | A | −1.6 | 29.61 | 162 / 171 | 3.33 % |
| 556 | B | −11.2 | 29.54 | 162 / 171 | 1.94 % |
| 556 | C | −12.1 | 29.39 | 161 / 171 | 1.86 % |

By the rule this is **outcome 3**: C's negative model is 4.3 to 7.6 times
A's, not below 0.7 times. Ring rms (−0.6 to −0.9 %), recovered sources
(within 1) and the extended-source error (1.3-1.9 % against 3.3-4.0 %) pass
or improve, but they do not count without the drop.

Post hoc (not part of the rule; `where551.py`, `where.txt`): most of the
breizorro arms' extra negative flux, 8.7-9.9 mJy of it, sits within 6 px of a
true point source, inside the breizorro mask. The shallow phase adds only
0.4-1.8 mJy elsewhere. So the breizorro mask alone (B) is what raises it.
**Why** the deep clean to 1σ inside a point's mask island places negative
components there is not known. It has not been tested; one candidate is
multiscale components over-fitting the point and its 1° phase-error
sidelobes inside the island, which the 4σ automatic mask never opens.

Limits of the cut: in this field arm A's negative model is 0.7 % of its
positive model, while on ESO 137-006 it is 11 %. So the field does not
reproduce the condition the question is about. The cut shows that the
mechanism does not lower the negative model in a field without that
problem, and that the breizorro mask itself adds negative flux around
points. It does not show what happens on ESO.

The options stay off by default and are not proposed as a default. The ESO
host run (C against A) is the only test of the question itself. Whether it
is worth the host time after this result is the coordinator's call.
