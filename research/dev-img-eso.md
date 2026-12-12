# `dev-img-eso`: an ESO 137-006 image cut for clean and mask ideas

2026-12-12. **Status: protocol frozen before any arm (sections 1 to 5); builder and driver
written; not built: nash refused ssh from glacier on 2026-12-12, and the data is only there.**
Later changes are dated and labelled post hoc.

## 1. Why

`eval-ladder.md` section 10: a simulated sky read three clean-mask options as no change where
ESO 137-006 says worse. Imaging and mask ideas need a quick tier on real data. The full-size
image of `wide-mask.md` takes 30-40 min an arm at 8 slots on nash (M4: 3 h). A cut is useful
only if it gives the full-size verdicts, so the cut is tested against them before it is a
fixture (the scorecard's sky failed exactly there).

## 2. Source

`nash:~/rang-data/outputs/20261206-imager-next/eso137-lband-B.ms`: the MS after the last round
of arm B of `selfcal-warm-start.md` (`CORRECTED_DATA`, field 1, scans 9, 10, 11), the data of
`wide-mask.md`. Read only; the fixture goes to `~/rang-data/dev-fixtures/<name>/` with a
`manifest.json` (selection, row and channel counts, SHA-256 of every column, rebuild command),
as the other fixtures (`docs/agents/dev-fixtures.md`).

## 3. Candidates, in this order, two at most

1. **`dev-img-eso`: time.** Scan 10 whole, every channel, flags as they are, `DATA` of the
   fixture = the source's `CORRECTED_DATA`. The image command is wide-mask's unchanged (4800^2,
   1.5", Briggs -0.5, 6 channels joined, `-fit-spectral-pol 3`, `-multiscale`, `-mgain 0.8
   -nmiter 25 -auto-threshold 1.0`, unit weights).
2. **`dev-img-eso-a4`: time and channels.** The same with 4 channels averaged
   (`tools/dev_fixtures.py`'s average), tried only if candidate 1 is accepted, for a cheaper
   fixture.

The image size and cell are not cut: the terms use radii out to 55'. If candidate 1 is not
accepted the outcome is null and no further cut is tried; before that null is recorded, M0 and
M1 are rerun at full size on today's `main` (the full-size verdicts are of build 5684f5ad), to
tell a cut that loses the effect from a verdict that no longer holds.

## 4. Arms on a candidate

`tools/dev_img_cut.py hindcast`, nash, 8 slots under the heavy lock, `nice -n 19 ionice -c3`,
one arm at a time, the build of `main` at the run:

| Arm | Mask arguments | Mask |
| --- | --- | --- |
| M0 | `-auto-mask 4.0` | automatic |
| M0b | `-auto-mask 4.0` | M0 run again |
| M1 | `-fits-mask m1.fits` | `rang-core mask <M0 image> -t 4 --dilate 2 --fill-holes` |
| M2 | `-fits-mask m2.fits -fits-mask-scales` | m1 merged with `rang-core mask S -t 4 -b 400`, S = M0's image smoothed to 30" |
| M3 | `-fits-mask m2.fits` | the same mask |
| M4 | `-auto-mask 4.0 -no-negative` | automatic |

Masks are made from the candidate's own M0, by wide-mask's recipes. M4 is stopped at 4 times
M0's wall time; a stopped arm reads worse (at full size it did not converge in 3 h).

Before the first arm (added 2026-12-12, before anything ran): `tools/image_terms.py` is a
rewrite of `results/wide-mask/score.py` with its own maximum filter and has not been run on the
images that gave `score.json`. It is first run on the full-size M0 to M4 of
`nash:~/rang-data/outputs/20261206-imager-next/wide/` and must give `score.json`'s ratios (to
1e-6) and verdicts; otherwise a failed hindcast cannot tell a bad cut from a changed scorer.

## 5. Acceptance

Terms and thresholds of `wide-mask.md` section 2, unchanged (`tools/image_terms.py`), each arm
against M0. The candidate is **accepted** when all hold:

- M0b reads "no difference that matters" with every ratio within 1e-3 of 1 (or equal bytes);
- M1, M2, M3 and M4 each read **worse**, as at full size;
- M0 takes at most 15 min at 8 slots on nash (a quick tier, not a second full-size run).

Otherwise it is **not accepted**, and the note records which arm read differently and on which
term. Reported beside the verdicts: every ratio next to its full-size value
(`results/wide-mask/score.json`), wall times, peak RSS.

An accepted cut is a screen for deconvolution and mask ideas on calibrated data: one field,
frozen calibration, so it says nothing about calibration or selfcal ideas, and a reading on it
is a cut reading in the sense of `AGENTS.md`'s Claims, not a claim.

## 6. Result

None yet: not built.
