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
