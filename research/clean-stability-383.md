# A stability measure for CLEAN into noise (issue #383)

Status: **frozen 2026-12-15, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

`selfcal-sensitivity.md` (#68) showed that a deep clean is chaotic: a 7.6e-7
relative change of the visibilities moved dev-smoke's final MFS model flux by
up to 13 %, and an image with no source by 31 %. Byte-identity tests cannot
tell that sensitivity from a regression, and image gates use tolerances
guessed without it. #383 asks for a measured spread: rerun the same clean on
inputs perturbed far below the noise and report how much the products move.

## 2. Change (research tooling, nothing in a default path)

- **Perturbation in gemclean's reader:** with `RANG_GEMCLEAN_PERTURB=SEED,A`
  set, every visibility gemclean reads is multiplied by `1 + A u`, u uniform
  in the complex unit square, the `V` perturbation of #68's note. u comes from
  a hash of (SEED, row number in the MS, cell), so it does not depend on
  chunking, threads or `-j`. Unset (the default), the reader is unchanged and
  every product byte-identical. Each perturbed run prints one line on stderr
  saying so.
- **`rang-core stability K --out DIR -- <gemclean arguments>`:** runs the
  gemclean command once unperturbed and K times perturbed (seeds 1..K,
  `--amplitude`, default 7.6e-7), each with its own `-name` under DIR, and
  writes `DIR/stability.json` and `DIR/stability-std.fits`:
  - per run: the MFS model flux (sum of the MFS model image) and the MFS
    restored image's peak;
  - `model_flux`: base, mean, std and max |member − base| as fractions of the
    base;
  - `restored`: the per-pixel std over the K+1 restored MFS images
    (`stability-std.fits`), its maximum and its 99th percentile, both in units
    of the base residual's rms (1.4826 MAD);
  - `ratio`: the std map's maximum over the restored image's peak.
  The driver writes nothing else and changes nothing in any MS.

## 3. Check (rule frozen here)

`research/results/clean-stability-383/stab383.py`, cloud container, on two
simulated MSs made with `research/results/pb-alpha-167/sim167.py` seed 383
(L band, 64 antennas, 8 channels; with the 14 point sources, and a twin with
noise only). gemclean `-size 1024 1024 -scale 8asec -taper-gaussian 30asec
-weight briggs 0 -channels-out 8 -join-channels -niter 20000 -mgain 0.9
-auto-threshold 3`, with and without `-auto-mask 5 -multiscale`.

- **C0, control:** `A = 0` for K = 3 gives four byte-identical MFS restored
  and model images (std map all zero). With the variable unset, the image
  stage's output-hash gate and the full suite are unchanged.
- **C1, determinism:** one perturbed seed run twice, and at `-j 1` and `-j 4`,
  gives byte-identical images.
- **C2, sensitivity:** K = 8 at A = 7.6e-7 in each of the four cases (two
  MSs, two clean settings) gives a finite report. Its numbers are the result:
  they are reported, not gated, and no expectation is set here beyond #68's
  (noise-only spread larger than with sources, relative to the model flux).

C0 and C1 pass ships the hook and the driver as research tools.

## 4. Not claimed, not proposed here

Whether gates should read images "within 2 x the stability spread" changes
how releases are judged. It goes to the owner as a proposal with these
numbers, not into any gate on this branch. Real-field spreads (dev-smoke,
ESO 137-006) are host runs. Perturbations of the gains or the weights are not
covered.

## 5. Results

(after the run)
