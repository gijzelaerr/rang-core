# caracal-compare-430: harness for the rang vs CARACal continuum comparison

Protocol: [research/caracal-compare-430.md](../../caracal-compare-430.md) (issue #430).
**Status: step 3 smoke (row S0) ran end to end on 2026-12-14; see "Smoke result" below.** The unit tests (`tests/test_caracal_compare_430.py`) cover
`flagcopy.py` on small MSs written with python-casacore, `kconfig.py` and `bounds.py`;
the rang configurations pass `rang.core_config.validate`. Nothing here has touched
nash, CARACal, CubiCal or a real MS. Step 3's smoke (the note's section 6) is the first run.

## Files

| File | What it does |
| --- | --- |
| `rows.json` | the rows R0-R2: source MS, field roles, image size, and the CARACal deviations (key, value, reason) that apply to every arm. R2's MS is decision D6's; R3 is added by a dated amendment |
| `kconfig.py` | arm K's `run.yml`: CARACal 1.2.2's own shipped defaults (read from the installed package, GPL-2.0, not copied here) plus the row's deviations, and `run.yml.diff` |
| `k.sh` | arm K, CARACal as shipped, in four phases (to `flag`; crosscal and inspect; to `flag__2`, then `target-flagged.ms` is kept and B flagged; selfcal) |
| `q.sh` | arm Q: K's flagged target, B flagged, then WSClean 3.7 + QuartiCal 0.2.7 with mad_flags (#65's O-ws argv, field 0) |
| `r.sh` | arm R: K's calibrator flags copied into a raw copy, `rang-core run` (calibrate, apply), CASA `mstransform` + `initweights` (CARACal's own two calls), K's target flags copied in, B flagged, `rang-core selfcal` |
| `rang-r1.yaml`, `rang-r2.yaml` | R's 1GC, translated from the shipped crosscal section ([caracal-map.md](caracal-map.md)) |
| `rang-selfcal-r0.yaml` … `-r2.yaml` | R's selfcal, flux-gap-65-repeat's R+ settings, per row |
| `flagcopy.py` | copies FLAG between MSs matched by field name, time, baseline (antenna names, unordered) and channel frequency (equal, or DST finer by an integer factor); verifies by a SHA-256 read-back; refuses unmatched rows |
| `heldout.py` | #65's held-out channels B flagged in place (K's own target MS) |
| `sources.py` | the row's flux sources from K's PyBDSF catalogue alone, before R exists |
| `post.sh` | `kq` stage after K and Q (sources, Q1 of K and Q, the Q-K pair, `bounds.py freeze`); `r` stage after R (Q1 of R, R-K and R-Q pairs, `bounds.py read`) |
| `bounds.py` | each bound = the row's K-Q difference, at least the floor (D3); the reading against K and Q |
| `timed.sh` | one arm under #65's `measure.py`; tier 1 with `PIN` in an exclusive hold |
| `plant.py`, `plant-img.sh`, `R0s/` | amendment 7: the planted-source test (positions, injection, sign check, measures, the frozen rule) and its images; row R0s's chain (Q in single mode) and R's calibration diagnostic (`R0s/diag.sh`) |
| `R0s/fair/` | amendment 14: the fair cost rerun of arms Q and R on R0s (2026-12-21): `fair.py` (preparation, search, timed rounds), `chain.sh`, `q-fair.sh`, `r-fair.sh`, `post-fair.sh`, `collect.py`, and the receipts. It supersedes the Q and R times of `R0s/tier1/` |
| `common.sh`, `row.py` | shared paths (nash), the `step` runner (skips steps that finished), a reader for rows.json |

## Order for one row (on nash, each inside `tools/heavy_lock.py`)

```bash
H=~/Worktrees/rang/<branch>/research/results/caracal-compare-430
ROOT=~/rang-data/outputs/<yyyymmdd>-caracal-compare-R1
$H/timed.sh R1 K $ROOT          # CLEARCAL=1 on UHF D if 1.2.2 still needs it (smoke)
$H/timed.sh R1 Q $ROOT
$H/post.sh R1 $ROOT kq          # writes post/bounds.json: commit it before R runs
RANG_VENV=... $H/timed.sh R1 R $ROOT
$H/post.sh R1 $ROOT r           # post/read-K.json, post/read-Q.json
```

R0 runs the same (k.sh shapes its copy with `fixms.sh`, native-oracles.md section 8), and
its `bounds.json` becomes `FLOOR` for R1-R3. PyBDSF needs its own venv: export `BPY`
(flux-gap-65/build.sh); `PY` needs rang, python-casacore, astropy, scipy and PyYAML.

Cost is read from each arm's `out/*.time` for the arm's own steps; the staging copies,
`snapshot`, `heldout`, `shape` and `flags-*` steps are harness steps and not counted.

## To check on the smoke (step 3), before any row

- CARACal 1.2.2's crosscal on UHF D without `CLEARCAL` (it failed three times under 8f7bb363).
- `-sw`/`-ew` phase boundaries resume as expected; K's output MS names (`<id>-cal.ms`,
  `<id>-<target>-corr.ms`) and final image and gain paths (`continuum/image_N`,
  `g-delay-gains-2-*.parmdb`), which `post.sh` globs for.
- rang parses CARACal's UHF 1934-638 model; the L-band model difference (caracal-map.md).
- rang's F takes G2 as its reference, as CARACal's appended copy of the primary G.
- `flagcopy.py` on the real split (row counts, `verified: true`, flagged fraction equal to K's).

## Smoke result (step 3, row S0, 2026-12-14, nash; scores not read)

S0 = R0 on #65's 300 s smoke cut (`prep.py smoke` of #65's `base.ms`, which
`verify_base.py` found equal to its manifest), 1,024 pixels at 6", solint 16, CubiCal chunk
48. Run root `nash:~/rang-data/outputs/20261214-caracal-compare-S0/` (`chain.sh`,
`chain.log`, `runs/{K,Q,R,post}`); rang build 7973a34c in `venv/`. Each arm by `timed.sh`
in a shared 16-slot hold (tier 2, indicative): K 2,284 s, 45.1 GB; Q 369 s, 14.3 GB;
R 177 s, 8.5 GB; post kq 248 s, post r 140 s. All exit 0 after three harness fixes:

- 7973a34c: the shaping script (`fixms.py`, `fixms.sh`; nash's `fix_ms.txt` and all of
  `20261209-cubical/` had been removed); solint read from the row (`row.py solint`) in
  `q.sh` and `post.sh`, which had 120 fixed; `BPY` for PyBDSF; `rang-selfcal-S0.yaml`;
  R0's `source_ms` moved to #65's `base.ms`.
- c2a4c919: K's gain table is `<prefix>-g-delay-gains-2-<ms>.parmdb`.
- 3b7a0517: gain stores passed at their root to `score.py gains` (Q failed on
  `gains-2.qc/G`); R's store and final image found as #65's `score_all.sh`.

The list to check, as it stands:

- [x] `-sw`/`-ew` phases resume: `-sw flag__2 -ew flag__2`, then `-sw selfcal -ew selfcal`,
  each running obsconf on the shaped MS (the summary JSON from CARACal's msutils 1.6.9 image).
- [x] K's paths: the corr MS is `<id>-<target>-corr.ms`; final image
  `output/continuum/image_3/<prefix>_<target>_3-MFS-image.fits`; gains as c2a4c919.
- [x] `flagcopy.py` on real data: K's flagged split (field 0) into a raw copy of the cut
  (target field 3): 74,214 rows, `verified: true`, 45.35 % flagged in both (25.66 % before K's
  flag__2 with `flag_spw` off, D4), 7.7 s.
- [x] (X0, 2026-12-14; see "X0 crosscal smoke" below) CARACal crosscal on UHF D without
  `CLEARCAL` still fails (CLEARCAL=1 needed on R1); `-cal.ms` naming as expected; CARACal's F
  references the primary's appended G1 (rang's G2); rang's F reference not shown by its log.
  Before X0: not exercised; the `kind=full` branches of `k.sh` and `r.sh` have never run. A crosscal smoke on a
  cut of D is needed before R1 (not before R0).
- [x] (partly) The UHF 1934-638 model: `1934-collapsed-uhf-cat.txt` is in nash's CARACal venv
  (`caracal/data/meerkat_files/`), and `rang-core config check` of `rang-r1.yaml` on R1's MS
  (read only, 9 s) raised no model error. **It refuses the configuration instead (blocks R1):**
  `data.memory_limit_gb` is the default 8, and the primary's K1/G1 at `solint inf` over 4,096
  channels need 218 GiB for one interval (K2/G2 24 GiB, the secondary's terms 44 GiB each).
  `rang-r1.yaml` needs a memory limit and a decision on the solution interval or channel
  grouping before R1. `kconfig.py`/`row.py` give R1 and R2 as expected (R1 `chan_avg` 4).
- [ ] Before R0's freeze (engineering, not a reading): model flux (M1) of K against Q and R is
  about 0.80, while PyBDSF fluxes agree to 0.1 %, so the frozen `flux_m1` bound came out near
  0.20. Not a harness path error: K's WSClean argv (CARACal's, WSClean 3.6 in stimela) equals
  `q.sh`'s apart from `-mem 100`, and K's final MFS model holds 2.74 Jy in 668 components
  against Q's 2.40 Jy in 642 (WSClean 3.7), with restored images agreeing. M1 against K
  therefore measures WSClean 3.6 against 3.7 model bookkeeping; whether M1 stays a gated
  measure against K is a protocol question for the coordinator (a dated amendment).

## R0 stage 1 (step 4: K, Q, post kq; 2026-12-14, nash; frozen before R ran)

Run root `nash:~/rang-data/outputs/20261214-caracal-compare-R0/` (`chain.sh`, `chain.log`,
`runs/{K,Q,post}`); rang build 7973a34c (S0's `venv/`); harness cc67b74f for K, be43b3ea
for Q and post kq (be43b3ea adds row X0 only). Each arm by `timed.sh` in a shared 16-slot
hold (tier 2, indicative): K 14,481 s, 143.3 GB (phase C, flag__2, 254 s; phase D, selfcal,
14,122 s at 132.2 GB); Q 2,783 s, 95.2 GB (images 537-545 s, solves 393-465 s);
post kq 2,054 s, 4.6 GB. All rc 0.

**Frozen bounds** ([R0/post/bounds.json](R0/post/bounds.json), `bounds.py freeze` with
amendment 2; committed before R runs). K-Q on R0, then the bound (the K-Q difference, at
least the floor; M1 the floor alone):

| Measure | K-Q | Floor | Bound |
| --- | ---: | ---: | ---: |
| Q1 (F) ratio | 1.0348 | 0.001 | 0.0348 |
| Q2 ratio | 1.0405 | 0.015 | 0.0405 |
| Flux M1 | 0.7264 | 0.002 | 0.002 (gated against Q only) |
| Flux PyBDSF, median ratio (333 sources) | 1.0291 | 0.002 | 0.0291 |
| Image difference (σ of K's residual) | 0.269 | 0.10 | 0.269 |

Q1 robust rms (µJy, F / N): K 61.9 / 64.1, Q 64.1 / 66.3. Final residual robust rms Q 72.1,
K 69.3 µJy; peak ratio Q/K 1.003; model sum Q/K 0.899. K and Q are further apart on R0 than
the floor measured from D's flags (image difference 0.27σ against 0.10σ; Q2 4.0 % against
1.5 %), so R0's bounds are the K-Q differences. These bounds become `FLOOR` for R1-R3.
Archive: [R0/](R0/) (post JSONs, K's `run.yml`, `run.yml.diff`, provenance, per-arm
`measure-summary.json`, `chain.sh`, `chain.log`); images, gains and MSs stay in the run root.

## X0 crosscal smoke (engineering only, scores not read; 2026-12-14, nash)

X0 = `cut.py` of UHF D 1752418159.ms (scans 1 first 20 dumps, 2 first 10, 3, 4 first 40, 5;
195,300 rows, 193 s), R1's deviations and 1GC file, a small selfcal (1,024 px at 6",
chunk 40, `gsols_timeslots` 8). Run root `nash:~/rang-data/outputs/20261214-caracal-compare-X0/`
(`chain.sh`, `chain.log`, `runs/{K,R}`); rang build 7973a34c; harness be43b3ea. It runs
the `kind=full` branches of `k.sh` and `r.sh` for the first time. Q and post are not part of X0.

- **CARACal 1.2.2 crosscal on UHF D without `CLEARCAL`: fails as under 8f7bb363.** The first
  K attempt stopped after 3,661 s in phase B at `delay_cal-1gc1-0-0-secondary` (CASA gaincal:
  "TSM: no array in row 39060 of column MODEL_DATA" in `d-cut-cal.ms`;
  `runs/K/out/phase-B-noclearcal.log`). With `CLEARCAL=1` (`clearcal(addmodel=True)` over
  every field before phase B, 60 s), phase B ran (7,951 s) and K finished rc 0. `CLEARCAL=1`
  is therefore needed on R1; it is a `k.sh` step, not a `run.yml` key, so it is recorded in
  the row's `chain.sh` and here, not in `run.yml.diff`.
- **K's paths:** `msdir/<id>-cal.ms` and `msdir/<id>-ILTJ153010-corr.ms` as `k.sh` and
  `r.sh` expect; tables `output/caltables/<prefix>-<id>-1gc1_{primary,secondary}.*`.
- **CARACal's F:** `fluxscale(caltable=<prefix>-<id>-1gc1_primary_append-0.G1,
  reference=['J1939-6342'])`, the appended copy of the primary's second G (rang's G2), as
  caracal-map.md assumes. rang's F (`rang-X0.yaml`) solved in 59 s; whether its reference is
  G2 is not shown by its log, so that item stays open for a reading on R1.
- **flagcopy on the full path:** K's `d-cut-cal.ms` into R's raw copy (fields J1939-6342 and
  J1609+2641, 4,096 channels): 97,650 rows, `verified: true`, 75.6 % flagged, 20.6 s. K's
  flagged target into R's split (1,024 channels): 78,120 rows, `verified: true`, 90.4 %
  flagged, 5.3 s. The target fraction is high on this 40-dump cut (flag__2 on a short scan);
  to be compared on R1, not read here.
- **Cost (tier 2, shared 16 slots, indicative):** K 12,355 s, 89.0 GB on the second try
  (the first: staging 68 s, phase A 362 s, failed B 3,661 s; then clearcal 60 s, B 7,951 s at 88.2 GB, C 300 s, D 4,012 s at 44.5 GB);
  R 1,558 s, 64.6 GB (`rang-core run` 1,078 s at 64.3 GB, split 68 s, weights 12 s,
  selfcal 120 s). rang-core warned that UHF is outside the validated L band (docs/limits.md).

Archive: [X0/](X0/) (`chain.sh`, `chain.log`, `cut.json`, K's `run.yml.diff`, provenance,
per-arm `measure-summary.json` and `steps.tsv`, R's flag-copy receipts).

## R3 fetch (amendment 5's selection; 2026-12-14/15, nash): blocked by the lost-chunk bound

Run root `nash:~/rang-data/outputs/20261214-caracal-compare-R3/` (`fetch.sh`,
`scripts/uhfs_fetch.py` and `uhfs_convert.sh` from uhf-s-fetch, `logs/`, receipts in
`mvf/1752217944-receipts/`). Selection: katdal scans 1 3 5 9 13 17 19 21 23 25 27 29 31 33
35 39 43 48 50 (2,057 dumps), 45,322 chunks (41,208 `sdp-l0`, 4,114 `sdp-l1-flags`).

- **Pass 1** (2026-12-14 15:25-20:16 SAST, 6 workers, 40 MB/s cap): 17,464 s, 698.1 GB,
  45,113 chunks; 7 `correlator_data` chunks failed on read/connect timeouts (rc 1), 202 lost
  (HTTP 404). Receipts kept as `fetch-pass1.json`, `logs/fetch-pass1.{log,time}`.
- **Pass 2** (2026-12-15 14:42-14:46 SAST, the resume: only missing files are fetched): the 7
  arrived (0.12 GB, 237 s), so the token still works; the same 202 answered 404. 202 is above
  the script's bound of max(5, 0.1 %) = 45 chunks, so it exits 3 and withholds `fetch.done`.
  Convert was not run; no MS exists.
- **What is lost:** only `sdp-l1-flags` chunks, both channel halves of 101 dumps, about every
  tenth dump, spread over 17 of the 19 selected scans (target scans 19, 23, 33: 23, 20 and 20
  dumps of 375; calibrator scans 1-8 each). Every visibility chunk is present. D lost 14
  and H 24 such chunks (uhf-s-fetch.md), both under the bound. If converted, katdal would
  mark these 101 dumps `data_lost` (4.9 % of the selection), the same for every arm.
- **Needs an owner decision** (a dated amendment), not taken here: accept the 202 lost flag
  chunks (raise `--max-lost` for this block, then a second pass an hour later writes
  `fetch.done`, then `SCANS=... bash scripts/uhfs_convert.sh 1752217944`, about 230 GB), or
  choose another block. There is no R3 chain to run yet in any case: R3's bounds are R2's,
  and R2 has not run.

## R0 stage 2 (arm R, post r; 2026-12-15, nash): read against the frozen bounds

Arm R ran on harness ba6cc125, the commit that froze the bounds, and rang build 7973a34c.
It ran by `timed.sh` in a shared 16-slot hold (tier 2, indicative): 1,628 s at 29.9 GB (heldout 114 s,
`rang-core selfcal` 1,514 s). post r took 922 s at 4.6 GB. All steps returned rc 0. Read with `bounds.py read`
([R0/post/read-K.json](R0/post/read-K.json), [read-Q.json](R0/post/read-Q.json)):

| Measure | Bound | R/K | Within | R/Q | Within |
| --- | ---: | ---: | --- | ---: | --- |
| Q1 (F) ratio | 0.0348 | 1.0346 | yes | 0.9997 | yes |
| Q2 ratio | 0.0405 | 1.0402 | yes | 0.9997 | yes |
| Flux M1 | 0.002 | 0.7253 | not gated | 0.9999 | yes |
| Flux PyBDSF, median ratio | 0.0291 | 1.0303 (334 sources) | **no** | 1.0001 (321) | yes |
| Image difference (σ) | 0.269 | 0.268 | yes | 0.032 | yes |

**Against Q, R is comparable on every measure.** It is closer to Q than K is: 0.03σ image
difference, and PyBDSF flux within 0.01 %. **Against K, R misses one gated measure.** The
PyBDSF flux ratio is 1.0303, which is 0.0012 beyond the bound of 0.0291 (the K-Q
difference). So `comparable` is false against K on R0. On every measure, R's distance from K
is about Q's distance from K. R tracks Q, and the K-Q gap is what decides the reading. By
section 1, K decides a K-Q disagreement, so R0 does not pass at tier 2.

Q1 robust rms (µJy, F / N): R 64.1 / 66.3, against K 61.9 / 64.1 and Q 64.1 / 66.3.
Cost at tier 2: R 1,628 s against K 14,481 s (8.9 times less wall time) and Q 2,783 s.
R's peak was 29.9 GB, against K's 143.3 GB. The tier-1 timing (three runs per arm,
exclusive) has not been run.

## R3 conversion after amendment 6 (2026-12-15, nash; no visibility read)

Driver `fetch-convert.sh` in the run root, archived in [R3/](R3/) with the receipts:

- **Fetch passes 3 and 4** ran with `--max-lost 0.0045` and found the identical 202 chunks,
  with no failures. The lists in `fetch-pass3.json` and `fetch-pass4.json` are each checked
  against `fetch-pass1.json`. Pass 3 (15:45, 226 s) recorded the list. Pass 4 (16:51, 367 s)
  ran more than an hour later, and `fetch.done` was written at 16:57.
- **Conversion** used `uhfs_convert.sh` with amendment 5's 19 scans. Quota was 9,168 G before
  and 9,365 G after.
  - `mvftoms.py -f -a --chanbin 4 --flags static,cam,data_lost,ingest_rfi,predicted_rfi`:
    rc 0, 4,573 s, 7.6 GB peak.
  - prep: 77 s, no token hits, SIGMA_SPECTRUM removed.
  - MS SHA-256 of every file: 829 s. The manifest `ms-sha256.txt` itself has SHA-256
    `a92d96f2…047f`.
  - MS `~/rang-data/outputs/20261214-caracal-compare-R3/ms/1752217944.ms`: 208,630,136,457 B,
    4,146,912 rows (2,057 dumps x 2,016 baselines), fields J0408-6545, J0521+1638,
    J0440-4333 and ACJ0343M3917 (`ms-map.json`).
- **Check of amendment 6's handling** (`verify_lost.py`, 30 s, against the local RDB's
  timestamps):
  - All 101 lost dumps are in the MS, 203,616 rows. In every row, FLAG is true for every
    channel and correlation, set by katdal's `data_lost` at conversion. No row needed an
    explicit flag.
  - FLAG_ROW is false on these rows, as mvftoms writes it everywhere. The check reads FLAG,
    which is what amendment 6 requires.
  - Control: the 189 neighbouring dumps that are not lost are 27.6 % flagged on average.
  - Receipt: `verify-lost.json`.
- **Correction to amendment 6** (post hoc, a fact, not a choice): dump 2709, the first dump of
  scan 33, is in the MS. Amendment 6 said `--quack 1` would drop it, but it did not drop the
  first dump of each scan here. So 101 lost dumps reach the MS, not 100, all flagged.
- R3's arms wait for R2's bounds (section 5). Nothing of R3 has been read.

## R2 arm K in progress (2026-12-16 20:15, nash; nothing scored)

Run root `nash:~/rang-data/outputs/20261216-caracal-compare-R2/runs/K/`, `R2/chain.sh kq`,
one shared 16-slot 160 GB hold (`timed.sh R2 K`), queued from 10:20.

- Phases so far (`out/steps.tsv`): A 8:22 (16.0 GB peak), B crosscal 1:51:42 (66.8 GB),
  C transform__2 .. flag__2 33:22 (60.0 GB), snapshot `target-flagged.ms` 1:37 (74 G),
  held-out 1:51. Phase D (selfcal) from 15:19: image_1 22 min, CubiCal cal_1 on 9 tiles of
  about 227k rows, tile 7/9 at 19:08.
- **One core, 131 GB resident: expected.** The frozen deviation
  `selfcal.cal_cubical.dist_max_chunks: 1` (as `cal_timeslots_chunk`, rows.json, same as
  R0) makes CubiCal solve one chunk at a time (`--dist-ncpu 16 --dist-max-chunks 1
  --dist-nthread 1`); plan section 6 step 6 already estimates about 12-13 h a solve at one
  thread. Per-tile I/O peaks are flat (54-87 GB in the I/O process), not climbing. R0's
  phase D was 3.9 h on 2 tiles; R2's is about 4.5 times the rows. The cost: the 16-slot
  hold sits at about 1 core for 10+ h (it lends 12 slots by measurement, but other
  tickets queued for hours behind it).
- **K's crosscal wholly flags 42 of R2's 62 antennas.** Flag summaries in
  `output/diagnostic_plots/` (CARACal's own `flag_stats`):
  - after `flag` (calibrators): no antenna wholly flagged, median antenna 81.8 %, fields
    J1744-5144 78.6 %, J1939-6342 77.2 %;
  - after crosscal: 42 antennas wholly flagged, J1744-5144 97.5 %, J1939-6342 96.9 %;
  - target after `flag__2`: ASKAPJ1745 95.8 % (scans 6, 8, 10: 96.5, 95.7, 95.4 %);
    CubiCal reads 98.1-98.3 % of the target's visibilities as flagged, 91.8 % of rows.
  - Input flags were 31.5 % (e2n-native.md).
  - Surviving antennas: m000 (the shipped `refant: '0'`) and m033, m044-m046,
    m048-m053, m055-m063.
  - Phase B's CASA log has 997 `Insufficient unflagged antennas` messages from gaincal at
    `refant m000, refantmode flex, minsnr 3`. The cause, as far as read: solutions are
    missing for those antennas, and applycal's calflag then flags all their data. Why
    gaincal finds too few antennas (the calibrator flags at 77-79 % after `flag`, E2-N's
    wholly flagged baselines, e2n-followup.md) is not yet established.
- Section 3.2 makes every arm start selfcal from K's target flags, so as frozen, R2 compares
  K, Q and R on about 20 antennas and 4 % of the target's visibilities. The run was not
  stopped. Whether R2 is still a fair L-band row is for the coordinator and owner.
- Disk: X0's `runs/` and `d-cut.ms` (227 G; engineering smoke, archive in [X0/](X0/)) were
  deleted at 20:05 for R2's Q copy and post's score copies.

## R3 without arm K (amendment 13; 2026-12-19 to 2026-12-21, nash)

R comparable against Q (WSClean + QuartiCal) on R3, all five gated measures within R0s's
bounds; arm K was dropped, so nothing is claimed about CARACal
([note](../../caracal-compare-430.md), "R3 read"). `R3/chain.sh`, `R3/diag.sh` and
`R3/gainflag.py` are the drivers; [R3/run/](R3/run/) holds the receipts (large JSON files
gzipped; `measure.json` samples dropped). Measurement Sets and images stay on nash.
