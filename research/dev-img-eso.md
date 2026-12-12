# `dev-img-eso`: an ESO 137-006 image cut for clean and mask ideas

2026-12-12. **Status: protocol frozen before any arm (sections 1 to 5, amendment A1 of the same
day, also before any arm); builder and driver written; not built. The calibrated source was
cleaned from nash and has to be regenerated first (about 3 h); the whole build is a campaign of
6 to 7 h on nash and is handed to its own session.** Later changes are dated and labelled post
hoc.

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

## Amendment A1 (2026-12-12, before any arm; what nash showed when it answered again)

Sections 2 to 4 were written while nash refused ssh. Three of their assumptions do not hold:

- **The source is gone.** `eso137-lband-B.ms`, `eso137-lband.ms` and every FITS image of
  `20261206-imager-next/` (arm B's and M0 to M4's) were cleaned from nash; reports, logs and
  configurations remain. Still there: the raw data (`~/rang-data/e2-a/ESO137/`,
  `ms1_primary.zarr` and `ms1_target.zarr`, 168 GB) and arm B's configuration (`config-B.yaml`,
  `firstpass-avg8.yaml` in that run root). The source is regenerated in the campaign's own run
  root: the 8x channel-averaged MS of scans 9, 10, 11 (`build-avg` of `eso137-showcase.md`,
  about 20 min), then `rang-core run config-B.yaml` with the build of `main` at the run (arm B
  took 2 h 47 min at 8 slots, 23 GB). It is not arm B's bytes: `main` has moved since 5684f5ad.
- **The target is scan 10 only** (850,950 rows; scans 9 and 11 are J1939-6342). "Scan 10 whole"
  is the full data, not a cut. The candidates become, in the same order and still two at most:
  1. `dev-img-eso`: the first 1,200 s of scan 10;
  2. `dev-img-eso-600`: the first 600 s, tried only if candidate 1 is accepted.
  No further channel averaging: at 1.67 MHz the data is already 0.65 beam of bandwidth smearing
  at 50', and the terms reach 55'.
- **The scorer cannot be checked against the old images.** Instead, before the first arm on a
  cut: M0 and M1 at full size on the regenerated data (about 35 min each), read with
  `tools/image_terms.py`; M1 must read worse, with ratios 1, 2 and 4 on the same side of their
  limits as in `results/wide-mask/score.json`. If M1 does not read worse at full size, the
  full-size verdict no longer holds on today's `main`; that is recorded as the result and no
  cut is tried.

Unchanged: the arms on a cut, the masks from the cut's own M0, M4's stop at 4 times M0, the
acceptance of section 5.

## 6. Result

None yet: not built.
