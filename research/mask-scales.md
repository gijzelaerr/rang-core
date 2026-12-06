# Rang: a FITS mask that bounds the multiscale shapes (`-fits-mask-scales`)

Status, 2026-12-06: **measured: null on ESO 137-006.** The flag does what it says (simulated sky
passes; no model flux outside the mask) and the image is not better: the diffuse emission that the
207 and 414 px scales carried has no place inside a 4σ island mask and stays in the residual (ring
rms 24.6 against 20.0 µJy). It stays an option; no default or pipeline setting changes. Branch
`mask-scales`.

Why: Landman, 2026-12-05, on the ESO 137-006 showcase: clean with a mask before selfcal; the
unmasked model had wide-field haze. The masked rerun ([eso137-masked-rerun.md](eso137-masked-rerun.md))
did not lower the model flux beyond 10′, because with multiscale a FITS mask confines the
component centres, not the flux ([gemclean-ms-mask.md](gemclean-ms-mask.md), a known limitation,
as in WSClean 3.7 and radler). No novelty claim: this is mask erosion per scale, done inside the
imager.

## 1. What it does

With `-fits-mask M -fits-mask-scales`, scale `s` may centre a component only on pixels whose
distance to the nearest pixel outside `M` is more than the shape's support radius (the farthest
nonzero kernel element; post hoc, see 3) (an exact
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

## 3. Measured (2026-12-06, glacier, 8 shared slots)

Runs in `D:/rang/outputs/20261206-mask-scales`. Binary of `daf48b27` for S and E0, E1; of the
fixed commit for E1b.

**S (H4, 2048²).**

| arm | end | model inside, Jy | Σ\|m\| outside, Jy | nonzero pixels outside | residual rms (central 2N/3), mJy | wall, s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| S0 `-multiscale` | Diverged | 1.7253 | 10.646 | 4,190,910 | 1.62 | 155 |
| S1 with `-fits-mask-scales` | Threshold | 1.6889 | 0 | 0 | 2.289 | 16 |
| SH Högbom | Threshold | 1.6888 | 0 | 0 | 2.289 | 12 |

**S1 passes.** With discs of 6 px only scale 0 fits (3,394 of 3,394 pixels, 0 at every other
scale), so S1 is Högbom inside the mask; S0 diverges as RM did.

**E (ESO 137-006, 4800² x 6, mask 524,252 pixels, 2.3 % of the image).** Allowed centres in E1b:
all at scale 0; 120,137 at 13 px; 87,997 at 26; 47,169 at 52; 13,819 at 103; none at 207 and above.

| | E0 `-fits-mask` | E1b with `-fits-mask-scales` | `run-single` final (automatic masks; not gated) |
| --- | ---: | ---: | ---: |
| ring rms 12-25′, µJy | 20.00 | 24.64 (1.23x) | 19.77 |
| peak, Jy/beam | 0.24074 | 0.24167 (+0.39 %) | 0.24094 |
| peak / rms | 12,035 | 9,808 | 12,187 |
| deepest negative, mJy | −0.539 | −0.553 (0.7σ deeper) | −0.736 |
| model, Jy | 77.27 | 67.09 | 66.26 |
| Σ\|m\| outside the mask, Jy | 15.39 | 1.2e-4 (largest pixel 7.8e-10) | 13.07 |
| Σ\|m\| beyond 10′, Jy (+ / −) | 21.84 (+18.58 / −3.26) | 6.31 (+6.19 / −0.12) | 18.59 (+11.77 / −6.82) |
| peaks > 5σ outside the mask | 620 | 337 | 10 |
| components / sub-minor loops / major cycles | 758,303 / 989 / 7 | 652,013 / 428 / 6 | 450,431 / 789 / 7 |
| model per scale 0, 13, 26, 52, 103, 207, 414 px, Jy | 4.3, 3.1, 10.0, 17.6, 22.3, 18.2, 2.2 | 5.7, 4.0, 16.4, 23.1, 17.9, 0, 0 | 3.5, 2.3, 8.1, 17.0, 21.4, 13.9, 0.2 |
| wall, s (not a same-hour pair) | 1,265 | 880 | 865 |

By the rule: "no nonzero model pixel outside the mask" is not met to the letter, since the model
is built with FFTs: outside the mask it is transform round-off (at most 7.8e-10 Jy/pixel against a
model peak of 0.086, with f32 transforms). Reading the term as "round-off only" is post hoc. With
that reading, Σ|m| beyond 10′ is 71 % lower, the peak and the negative
terms are met, **the rms term is not (1.23 times). Null**: the image is not better. The model
loses 10 Jy, the 207 and 414 px scales' share, and that emission is in the residual. A mask that
bounds the shapes needs islands as wide as the emission; a 4σ threshold mask does not have them
for the lobes' diffuse parts. Side result: the plain FITS mask (E0) puts 15.4 Jy of |model|
outside the mask and leaves 620 peaks above 5σ; the automatic masks alone remain the best of the
three on this field.

*Post hoc, 2026-12-06.* E1 (first build) had a rim of model one pixel outside the mask, up to
6.3e-6 Jy/pixel, Σ|m| 4.1e-4 Jy: the erosion used half the kernel side and the shape's nonzero
support is wider. Fixed to the exact support radius, with a unit test
(`a_scale_bounding_mask_keeps_the_model_inside`, f64 and f32); E1b is the rerun. E1's image
figures were the same within the yardstick (rms 24.64, peak 0.24225, model 67.10 Jy). S1 was not
rerun: only scale 0 fits there, and its radius is 0 in both builds.

## 4. For the coordinator

Branch `mask-scales`, on top of `single-default` (merge that first). Adds `-fits-mask-scales`
(opt-in; nothing changes without it), `mask::distance_squared_to_outside`, two unit tests, the
flag in the MCP list, a line in `docs/limits.md`, and [coarse-scales.md](coarse-scales.md) (N7,
proposal only; its stage 0 uses this branch's per-scale masks). No pipeline key. Run directories
can go after the merge: `D:/rang/outputs/20261206-mask-scales` (9 GB).
