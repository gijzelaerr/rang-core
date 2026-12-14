# `dev-img-eso`: an ESO 137-006 image cut for clean and mask ideas

2026-12-12. **Status: measured 2026-12-12/13, candidate 1 not accepted (null; section 6). The cut
gives every full-size verdict (M1 to M4 worse, M0 again equal bytes), but its M0 takes 1,297 s
at 8 slots on nash against the limit of 900 s. `dev-img-eso` is not a fixture; candidate 2 was
not tried.** Protocol frozen before any arm (sections 1 to 5, amendment A1 of the same day, also
before any arm). Later changes are dated and labelled post hoc.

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

## 6. Result (2026-12-13)

**Candidate 1 (`dev-img-eso`, the first 1,200 s of scan 10) is not accepted: M0 takes 1,297 s
at 8 slots, over the 900 s of section 5. Every other check holds.** The outcome is null; by
section 3 no further cut is tried and `dev-img-eso-600` was not built. The full-size rerun that
section 3 asks for before a null is the scorer check of A1: the full-size verdict holds on
today's code.

Host nash, every job `nice -n 19 ionice -c3` under the heavy lock (shared holds, so wall times
are cut timings on a shared host, not exclusive timings). Extension build 45f4a148
(`batch-runner` cd5b21e0 merged with `main` 1a98c23d); tools and scripts at b63de83c (no
change to `core/`, `src/` or `python/` since 45f4a148). Run root
`nash:~/rang-data/outputs/20261212-dev-img-eso` (deleted after the measurement); scripts, logs, `arm.json`, `terms.json`,
GeMClean logs, the run's receipt and the cut's manifest are in
[`results/dev-img-eso/`](results/dev-img-eso/).

### 6.1 Source (A1)

| Step | Wall | Peak RSS | Result |
| --- | ---: | ---: | --- |
| `build-avg` (4 slots) | 3,370 s | 1.8 GB | 1,047,614 rows, 512 channels, scan 10 850,950 rows: the counts of the 2026-12-05 build; 25 GB |
| `rang-core run config-B.yaml` (8 slots) | 2 h 11 min 39 s | 22.6 GB | exit 0; flag 262 s, calibrate 321 s, apply 63 s, selfcal 7,202 s |

The MS after the run is kept as `nash:~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms`
(73 GB, with `config-B.yaml` and `firstpass-avg8.yaml`), the builder's default source; it was
moved there from the run root after the measurement, so the archived manifest and logs name the
run root. It is not arm B's bytes (A1).

### 6.2 Scorer check at full size (A1): holds

M0 and M1 with the command of `results/wide-mask/arms.sh` (`fullsize.sh`), M1's mask from this
M0, read with `tools/image_terms.py`. M1 reads **worse**; terms 1, 2 and 4 are on the same side
of their limits as in `results/wide-mask/score.json` (build 5684f5ad).

| Term (limit) | Today | `score.json` | Holds |
| --- | ---: | ---: | --- |
| 1 ring rms (1.02) | 1.0123 | 1.0160 | yes, both |
| 2 residual rms inside 10' (1.05) | 1.2954 | 1.2641 | no, both |
| 3 peaks minus M0 (20) | 269 | 259 | no, both |
| 4 compact, largest relative difference (0.01) | 0.0169 | 0.0172 | no, both |
| 5 negative model (0.5) | 0.4962 | 0.4760 | yes, both |
| 6 deepest negative (0.75) | 0.7426 | 0.7014 | yes, both |

The `acceptance` block of the archived `fullsize/terms.json` is the driver's section 5 check
and does not apply to this two-arm check. M0: 1,906 s, 22.6 GB, 7 major cycles, 461,839 components, ring sigma 19.75 uJy (`score.json`:
2,067 s, 469,638, 19.79 uJy). M1: 2,321 s, 23.0 GB.

### 6.3 Candidate 1 on the cut

`dev-img-eso`: 285,541 rows (276,330 imaged), 512 channels, 7.1 GB; built in 131 s, 1.0 GB.
Hindcast under one hold of 8 slots and 48 GB: 2 h 53 min 6 s, peak RSS 22.7 GB (the largest
arm; `/usr/bin/time` over the whole hindcast). Ring sigma of M0 31.7 uJy.

| Check (section 5) | Result |
| --- | --- |
| M0 ran | yes |
| M0 within 15 min | **no: 1,297 s** |
| M0b equals M0 | yes: every ratio 1, the restored images equal bytes (SHA-256 30b29052...) |
| M1 worse | yes |
| M2 worse | yes |
| M3 worse | yes |
| M4 worse | yes, read on its terms: it ended at its threshold in 4,115 s (limit 4 x M0 = 5,188 s), 8 major cycles (full size: 10,926 s, 10 major cycles) |

Every arm exited 0; no arm counts as worse for a crash or a stop. Ratios, the cut beside full
size (`score.json`); bold: the other side of the limit than at full size.

| Arm | | 1 (1.02) | 2 (1.05) | 3 (20) | 4 (0.01) | 5 (0.5) | 6 (0.75) | Verdict | Wall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| M1 | cut | **1.0224** | 1.3297 | 180 | 0.0218 | 0.4252 | 0.6692 | worse | 1,390 s |
| | full | 1.0160 | 1.2641 | 259 | 0.0172 | 0.4760 | 0.7014 | worse | 2,422 s |
| M2 | cut | 1.1643 | 1.3651 | 38 | 0.0222 | 0.1262 | **0.7639** | worse | 1,015 s |
| | full | 1.2392 | 1.3822 | 23 | 0.0176 | 0.0960 | 0.5664 | worse | 1,671 s |
| M3 | cut | 1.0067 | 1.2348 | 134 | 0.0201 | 0.4400 | 0.7159 | worse | 1,243 s |
| | full | 0.9989 | 1.1710 | 221 | 0.0157 | 0.4993 | 0.5956 | worse | 2,135 s |
| M4 | cut | 1.3396 | 3.8837 | 251 | 0.1918 | 9.6e-7 | 0.2559 | worse | 4,115 s |
| | full | 1.3985 | 5.8739 | 340 | 0.6634 | 5.5e-7 | 0.1803 | worse | 10,926 s |

M0 1,297 s, M0b 1,278 s: the repeat is within 1.5 %, so the time over the limit is not a load
spike. The hold was shared and without `--no-lend`. Two terms change side on the cut (M1's ring rms, 1.022 against the
limit 1.02; M2's deepest negative); neither changes a verdict, which rests on terms 1, 2 and 4.

### 6.4 Reading

- The cut reads the four options as full size does, with ratios close to the full-size ones.
  It fails on cost alone: a third of the rows takes 68 % of full-size M0's wall time (1,297 s
  against 1,906 s; 6 major cycles against 7, 245,731 components against 461,839). The time is in
  the 4,800^2 multiscale clean, which a cut in time does not shorten.
- Not measured: whether the first 600 s would fit in 900 s, or an exclusive timing of M0. From
  the scaling above a shorter cut is not expected to get there (an expectation, not a result).
- A first build of the cut was refused by GeMClean ("StandardStMan column count mismatches the
  table"). The builder removed the large columns after a deep copy; the error is consistent with
  removed columns' slots staying in a StandardStMan (an MS written by rang keeps WEIGHT and
  SIGMA there), which was not isolated in a minimal case. No arm ran on it. The builder now
  copies only the columns it keeps (b63de83c), which GeMClean reads; every column hash of the
  second build equals the first's. Filed as issue #514. The fixtures built before
  (`dev-smoke`, `dev-cal`, `dev-img-3k`) were not rebuilt with the changed builder.
- The unaccepted cut was removed from `~/rang-data/dev-fixtures/`; with the kept source it
  rebuilds (the manifest's rebuild command, no `--source` needed) in about 2 min with the column hashes of `results/dev-img-eso/manifest.json`.

### 6.5 For the coordinator

- Owner decision: the 15 min limit is the only failed check. Options, each a dated post hoc
  change to section 5 if taken: accept the cut as a 22 min tier (a full hindcast of an idea is
  then one arm, 17 to 23 min, beside a reused M0); or keep the null. A smaller image is not an
  option within this protocol (the terms reach 55').
- `nash:~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms` (73 GB) is kept for a rebuild;
  the run root `20261212-dev-img-eso` was deleted. The nash worktree
  `~/Worktrees/rang/dev-img-eso` and its venvs (`.venv`, `.venv-fx` with python-casacore) are
  left in place.
- The quick check passed on nash at 45f4a148; the later commits change one tool
  (`tools/dev_fixtures.py`), scripts and notes, and are covered by CI only.
- The builder change applies to every fixture build; the existing fixtures were not rebuilt.
- **Recommendation (the protocol's author and this session; not a result):** keep the null. The
  cut saves a third of the time (1,297 s against 1,906 s for full-size M0) and would count only
  after a post hoc change of the limit. What the campaign gives instead: the real-data tier for
  clean and mask ideas is the full-size image stage itself on the kept source, M0 1,906 s and
  M1 2,321 s at 8 slots (nash, shared hold), read with `tools/image_terms.py`, which reproduced
  wide-mask's verdict. That is inside the "cut that runs in an hour or two" of `AGENTS.md`; the
  hours of wide-mask's campaign were in the selfcal chain, not the imaging. A tier under 15 min
  (a smaller image or more threads) would be a new protocol; none is started or filed.
- Issue #514 (reader, removed StandardStMan columns) is filed on v0.7.0.
