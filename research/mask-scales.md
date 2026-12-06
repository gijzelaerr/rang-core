# Rang: a FITS mask that bounds the multiscale shapes (`-fits-mask-scales`)

Status, 2026-12-06: **implemented, protocol frozen, not measured.** Branch `mask-scales`.

Why: Landman, 2026-12-05, on the ESO 137-006 showcase: clean with a mask before selfcal; the
unmasked model had wide-field haze. The masked rerun ([eso137-masked-rerun.md](eso137-masked-rerun.md))
did not lower the model flux beyond 10′, because with multiscale a FITS mask confines the
component centres, not the flux ([gemclean-ms-mask.md](gemclean-ms-mask.md), a known limitation,
as in WSClean 3.7 and radler). No novelty claim: this is mask erosion per scale, done inside the
imager.

## 1. What it does

With `-fits-mask M -fits-mask-scales`, scale `s` may centre a component only on pixels whose
distance to the nearest pixel outside `M` is more than half the scale's kernel side (an exact
Euclidean distance transform, once per run; `mask::distance_squared_to_outside`, `mask::eroded`).
The model then has no flux outside `M`. A scale that fits nowhere is never picked. Without the flag
nothing changes (same bytes). With the automatic per-scale masks in force (`-auto-mask` after its
switch) those take over, as they do for the plain FITS mask today; the measurement below runs
without `-auto-mask`.

## 2. Protocol (frozen before the first run)

One binary from this branch, `-j 8`, shared slots, both arms of a field back to back.

**S, simulated sky with truth** (H4 of `D:/rang/outputs/20261103-gemclean-heldout/sim/data`, mask
`h4-points.fits` of `gemclean-ms-mask-20261117`: discs of 6 px on the 30 points, the 31 Gaussians
(6.10 Jy) outside on purpose). Settings as RM there: `-size 2048 2048 -scale 1.5asec -weight
briggs 0.5 -niter 10000000 -gain 0.1 -mgain 0.95 -nmiter 1000 -abs-threshold 0.00004 -multiscale
-fits-mask`. Arms: S0 as is (RM, which diverged in both imagers), S1 with `-fits-mask-scales`, SH
Högbom (RH, the control).

**E, ESO 137-006** (`D:/rang/outputs/20261205-eso137-masked/eso137-lband.ms`, CORRECTED_DATA of
`run-single`), 4c's settings with `-multiscale-single` given and `-auto-mask` removed, mask from
`rang-core mask` at 4σ, dilated 2, on `run-single`'s final image. Arms: E0 `-fits-mask`, E1 with
`-fits-mask-scales`. `run-single`'s final image (automatic masks, no FITS mask) is quoted beside
them, not gated.

**Rule.**

- S1 passes when: no nonzero model pixel outside the mask; the run does not end `Diverged`; model
  flux inside the mask within 2 % of SH's; residual rms (central 2N/3) at most 1.05 times SH's.
- E1 is *better* than E0 when: no nonzero model pixel outside the mask; Σ|model| beyond 10′ lower
  than E0's by more than 10 %; ring rms (12-25′) at most 1.02 times E0's; deepest negative not
  deeper by more than 1σ; peak within 0.5 %. The 4c yardstick says two runs of one setting differ
  by 0.1σ off source, 1σ on source and a few 0.1 % in model flux; differences of that size count
  as none.
- **Null** when S1 passes but E1 misses the rms or negative terms: the flag does what it says and
  does not make this image better; it stays an option, the limitation text names it, and no
  default or pipeline setting changes. **Defect** when S1 has model flux outside the mask.
- Reported, not gated: allowed pixels, components and flux per scale, loops, major cycles, wall
  times, peaks above 5σ outside the mask.

A pipeline key (`image.fits_mask_scales`, use in selfcal) is proposed only if E1 is better.
