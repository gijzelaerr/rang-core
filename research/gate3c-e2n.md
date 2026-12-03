# Gate 3c on E2-N: the unaveraged 1.31 % with an unbinding cap, and #49's copy share

Issues #7 (gate 3c) and #49 (selfcal copy). Branch `e2n-3c`, host nash. Protocol frozen on
2026-11-29 before any run below. It follows [gate3c-averaging.md](gate3c-averaging.md) 5.7 and A4
and [selfcal-io.md](selfcal-io.md) 4.2. No frozen verdict is rescored here: gate 3c on E2-N stays
not met as frozen in [e2n-native.md](e2n-native.md), whatever this note finds.

## 0. Seen before this note

Every number in this section was read before the freeze. Nothing below is tuned on it, and no new
split was computed on the archived scores before the freeze.

- [gate3c-rerun.md](gate3c-rerun.md) 7.1, arm U (GeMClean `-average-channels 1`) against WSClean
  on E2-N, inner 0.7°: n 323, median 1.0001, robust scatter **1.31 %**
  (`results/gate3c-compact-avg/g3c-d.json`).
  - U stopped on Components (1,000,000) after 5 major cycles, Q/Q0 4.67e-2.
  - WSClean also stopped on its 1,000,000 components (3.22 Jy).
  - So both arms were capped, at different depths.
- WSClean against itself, from two archived runs of the same argv (gate3c-averaging 0): scatter
  0.66 %, median 0.9996, n 309.
- The per-source difference is additive. Spread is 0.25-0.42 σ in every SNR bin, and scatter × SNR
  is flat (gate3c-averaging 0).
- Simulation (gate3c-averaging P3, A4): GeMClean against WSClean 0.16 % at matched depth, and
  0.17 % with a cap binding equally in both. Neither reproduces the 1.31 %.
- Candidates left there: extended emission, direction-dependent effects, real flags and weights,
  and a cap binding at different depths.
- Prediction stated there for this rerun: scatter ≤ 1 %.
- #49: E2-N's old path took about 5,530 s in the copy, out of a 49,613 s selfcal stage
  (dl0-profile 2.2). Round-1 and round-2 applies there took 855 and 614 s, with no copy in either.
  On the pilot the fused write is 3.1-3.8 % of the stage (selfcal-io 4.2).

## 1. Hypotheses

- **H-cap (#7).** E2-N's 1.31 % is mostly the component cap. Both imagers stopped on 1,000,000
  components at different depths. With a cap that cannot bind (`-niter 10000000`, ten times what
  either used), both stop on their threshold, and the GeMClean/WSClean scatter falls to ≤ 1 % with
  the median within 0.5 %.
- **H-play.** What remains above 1 % is no larger than WSClean's own run-to-run play, measured in
  this run (W1 against W2).
- **H-49.** With selfcal-io's fused copy, the copy's remaining cost on E2-N is the extra write in
  round 1's apply, and it is below 2 % of the selfcal stage.

Not claimed: that GeMClean's deconvolution equals WSClean's; anything about gate 3c's dirty row,
which this note does not rescore; and any speed claim.

## 2. Data, code and oracle

- **Data.** SARAO 1735268787 (E2-N), `nash:~/rang-data/outputs/e2n-20261116/e2n.ms` with its
  `.flagversions`. It is read only and copied into the run root
  `~/rang-data/outputs/20261129-e2n-3c`, which this task owns.
- **Flags.** Restored to `rang_calibrate_20261117T022650Z`, the flag stage's output, as in
  dl0-profile 2.2 (`dl0_restore.py`, unchanged).
- **rang.** Current `main` (the branch point `655ec0a0`, recorded with the wheel's extension
  sha256). It is built as a Linux wheel under `~/Build/tmp/20261129-e2n` (`tools/wheel/build.py`)
  and installed into a venv there.
- **One `rang-core run`.** E2-N's frozen `e2n.yaml` with `run.stages: [calibrate, apply, selfcal]`
  (dl0's route) and nothing else changed. It gives both items:
  - #49 reads the selfcal stage;
  - #7 images CORRECTED_1GC, which the fused copy fills with apply's output (bit-identical to
    CORRECTED_DATA after apply, as selfcal-io 4.1 checked on the pilot).
- **Imaging state** (`e3c.py imgstate`).
  - FLAG is put back to this run's `rang_selfcal_*` version, saved before selfcal's first flag
    write, so FLAG is apply's output.
  - CORRECTED_DATA is renamed `E3C_SELFCAL_DATA` and CORRECTED_1GC renamed CORRECTED_DATA, so
    every imaging argv is 7.1's, column included.
  - Then `g3r.py unit` sets the matched state, unchanged (WEIGHT_SPECTRUM away, unit WEIGHT).
  - Weights are therefore matched, and **real weights are not under test here.**
- **Changes from the 1.31 % run, all named:**
  - calibration and GeMClean come from current main, not from the E2-N wheel at `99a5261`;
  - the flags are the restored flag-stage version, not a rerun of the flag stage;
  - `-niter` is 10,000,000 in every clean arm;
  - WSClean runs twice.
- **Oracle.** WSClean 3.7 (KERN build in `rang-o-casa_6.7.6.14.sif`). It is the binary the 1.31 %
  run used, through `e2n_nash`'s apptainer substitute (`g3r.py wsclean`, unchanged), at `-j 8` and
  `-no-min-grid-resolution`. Its sha256 is recorded with the SIF's.
- **Arm argv.** Arms are built by `g3r.py` unchanged from a c3 image entry made by `e3c.py c3`:
  - 7.1's archived c3 entry (`results/gate3c-compact-avg/c3-image-summary.json`) with only
    `-niter` set to 10,000,000;
  - paths are taken from this run root.
  - Before launch, G's argv is diffed against 7.1's `d-clean-gemclean-run.json`. Only the venv,
    `-name`, the MS path and `-niter` may differ.

| Arm | Command | Booking |
| --- | --- | --- |
| d-dirty | GeMClean, U's argv with `-niter 0` | 12 slots / 64 GB, `RAYON_NUM_THREADS` 12 |
| ws-n-dirty | WSClean dirty, `-j 4` | 4 / 24 |
| **G** (`d-clean`) | GeMClean, U's argv with `-niter 10000000` | 12 / 96 |
| **W1** (`ws-n-clean`) | WSClean, the same settings, `-j 8` | 8 / 48 |
| **W2** (`w2/ws-n-clean`) | W1's argv; only `-name` and `-temp-dir` differ | 8 / 48 |

GeMClean was deterministic on E2-N: 6.2's and 7.1's arm A logs agree to every printed digit. So G
runs once.

## 3. Measures and decision rule, #7 (frozen)

The scorer is `e2_score3c_a.py`, unchanged: isolated compact sources at ≥ 10 σ within 0.7°, flux
summed over the 8 channels, robust scatter = 1.4826 MAD.

- s1, m1 are G against W1; s2, m2 are G against W2.
- s_GW = (s1 + s2)/2 and m_GW = (m1 + m2)/2.
- **Play.** s_WW is the robust scatter of W2/W1 over the sources at the same pixel in both scores,
  inner 0.7°, from the scores' per-channel WSClean fluxes.
- **Excess.** e = √max(0, s_GW² − s_WW²/2). Each W carries the play once, and W1/W2 carries it
  twice.

**Validity checks, read first:**

- **V1 (same data).** d-dirty against ws-n-dirty, dirty L∞ ≤ 1e-5; reported beside 7.1's 1.13e-6.
  If it fails, no reading is made ("the imagers did not see the same data").
- **V2 (cap).** No clean arm stops on its component limit.
  - GeMClean prints `Components` as the stop; WSClean reaches 10,000,000 components.
  - If one does, the reading is labelled "cap bound at 1e7" and H-cap is not tested.
- **V3 (depth).** Record the stop reason, components, major cycles and final threshold of G, W1
  and W2. A stop on a major-cycle limit labels the reading "depth confound".
- **V4 (data, informational).** FLAG at imaging against the archived E2-N version
  `flags.rang_selfcal_20261117T072854Z`. If they differ, the reading carries "main's calibration,
  flags differ from the 1.31 % run".

**Reading:**

| Outcome | Reading |
| --- | --- |
| s_GW ≤ 1.0 % and abs(m_GW − 1) ≤ 0.5 % | **H-cap holds.** The compact row is met with an unbinding cap. Not separated: the cap from the other changes in section 2 (main's calibration and GeMClean). |
| s_GW > 1.0 % and e ≤ 0.5 % | **H-play.** The GeMClean/WSClean term above 1 % is within WSClean's own play. It is not a GeMClean flux error, and the 1 % gate is finer than this oracle repeats. |
| s_GW > 1.0 % and e > 0.5 % | **Neither.** Not the cap and not the play. The strata of section 4 are read; if none carries the excess, it stays not attributed. |

Reported beside every outcome:

- s1 − 1.31 %, which reproduces the 1.31 % when within ± 0.3 points (7.1's band);
- the five SNR bins of section 0 for s1, s2 and s_WW;
- the inner two thirds and the full image;
- radial medians;
- off-source rms;
- the stop records.

## 4. Strata: what separates the remaining candidates (frozen; read only in the third outcome, reported always)

Each stratum is a split of the inner-0.7° sources matched in all three scores. The statistic is
noise-normalised, so the 1/SNR of section 0 drops out:

- d_GW = (F_G − (F_W1 + F_W2)/2) / σ and d_WW = (F_W1 − F_W2) / σ;
- F is the mean over the 8 channels, and σ is W1's score `sigma_jy`;
- e_d = √max(0, spread(d_GW)² − spread(d_WW)²/4), where spread = 1.4826 MAD.

A half **carries** the excess when both halves have n ≥ 40, e_d(half) ≥ 2 e_d(other half) and
e_d(half) ≥ 0.1. Splits:

- **E (extended emission).**
  - b = median of the mean of G's and W1's MFS restored images over the annulus 3-8 beam majors
    around the source, over σ.
  - Split at the median b. If the high-b half carries, extended emission is named.
- **D1 (direction-dependent, near bright sources).**
  - The bright set is the 10 highest local maxima of W1's MFS restored image over the full image,
    at least 20 beam majors apart.
  - For each source, take its distance to the nearest of them, excluding itself, and split at the
    median. If the near half carries, effects around bright sources are named: uncorrected
    direction-dependent errors, which both imagers see but deconvolve differently.
- **D2 (direction-dependent, primary beam).** Radius 0-0.35° against 0.35-0.7°. If the outer half
  carries, beam-dependent effects are named.
- **F (flags).**
  - For each output channel c: e_d,c from per-channel fluxes, and the flagged fraction f_c of field
    3 over that channel's 128 native channels, at imaging.
  - If Spearman ρ(e_d,c, f_c) ≥ 0.7 over the 8 channels, flags are named as a candidate (weak:
    8 points).
- **Weights:** not under test (matched state).

If exactly one split carries, the excess is attributed to it as a candidate, not as proven. If more
than one carries, all are listed and none is attributed. If none does: "not attributed; not separated
by E, D1, D2 or F".

## 5. Measures and decision rule, #49 (frozen)

From the run's selfcal summary and state (`e3c.py s49`):

- S is the selfcal stage's seconds (`state.json`).
- A1 and A2 are the round-1 and round-2 apply `wall_seconds` of the target field.
- The mode is the summary's `input.copy`.
- **Valid** only when the mode is `fused` and no `copy_seconds` is recorded. Otherwise the
  measurement did not test the fused path: no decision, reported.
- **B0 = A1 / S.** The whole round-1 apply, a strict upper bound on the copy's write share.
- **B1 = (A1 − A2) / S.** The write's share if the two applies otherwise cost the same. dl0's old
  path read A1 − A2 = 241 s without any copy, so B1 likely overstates it.

| Outcome | Decision |
| --- | --- |
| B0 < 2 % | **Close #49.** The copy is below 2 % of E2-N's selfcal; the pilot identity was met in selfcal-io 4.1. |
| B0 ≥ 2 % and B1 < 2 % | **Close #49**, labelled "by the round difference". |
| B1 ≥ 2 % | **Keep #49 open**, with B0 and B1. |

Reported beside the decision:

- each part of the stage as in dl0-profile 2.2: images, solves, predicts, applies, and the remainder;
- (A1 − 855 s)/S against dl0's old-path round-1 apply (different host load: information only);
- S against 49,613 s.

## 6. Cost, host and order

- **Host.** nash is shared with the UHF gate (#11, the release's critical path). Every step goes
  through `~/Github/rang/tools/heavy_lock.py` under `nice -n 19 ionice -c3`.
  - **Headroom rule (the driver's, frozen).** A step is submitted only when no ticket is waiting
    and, with this step's booking added, at least 20 slots and 64 GB stay free. Otherwise it waits
    and polls every 5 min.
- **The run** books 12 slots / 48 GB with `--no-lend` and `RAYON_NUM_THREADS=OMP_NUM_THREADS=12`.
  dl0's peak was 33.5 GiB at 16. It is the #49 timing run. The host is shared, so the share is
  read, not absolute speed.
- **Order** (`e3c.sh`, resumable by done-markers):
  1. wheel and venv;
  2. copy and restore;
  3. run;
  4. s49;
  5. imaging state and unit;
  6. c3 entry and argv diff;
  7. the dirty pair and V1;
  8. G and W1, each when its headroom exists, then W2;
  9. scores;
  10. reading.
- **Time.** About 16 h for the run (dl0: 57,780 s), 1 h for the dirty pair, and 16-20 h per clean
  arm (7.1: 56,353 and 61,850 s at the cap).
- **Wall cap (frozen).** A clean arm still running at 60 h is stopped, and its reading is "not
  measured (wall cap)". The 3072² × 2″ subset of gate3c-rerun 7 is the fallback, run only on the
  coordinator's word.
- **Records.**
  - Every step is timed by `/usr/bin/time -v`, with rows in [tool-timings.md](tool-timings.md)
    (host nash, shared).
  - The compact archive goes to `results/gate3c-e2n/`: scores, stop records, the #49 json, argv
    diffs, the reading and timings. No FITS and no MS.

## A0. Amendment, 2026-11-29 (before any run; nothing measured or seen)

The chain was stopped while it waited for headroom, before its first step had run. These fixes were
then made after a review of the frozen text and scripts:

- **Missing outcome.** Section 3's table did not name s_GW ≤ 1.0 % with abs(m_GW − 1) > 0.5 %. It
  reads "**scatter met, median not**": the compact row is not met, and H-cap holds for the scatter
  only.
- **V2 in the outcome.** If any clean arm is cap-bound, the outcome string is prefixed "cap bound at
  1e7 (V2): H-cap not tested", as section 3 states.
- **D1.** The bright set comes from W1's image and the sources from the mean image. So "excluding
  itself" excludes bright points within 2 beam majors of the source, not only the same pixel.
- **W2's score.** The scorer also reads the oracle's dirty FITS, and W2's root has none. W1's dirty
  FITS are linked into it, which changes only the score's dirty block, a block this note does not
  read.
- **Oracle record.** A step records the SIF's sha256 and the WSClean version and binary sha256
  inside it (`oracle.txt`), as section 2 promised.

## A1. Amendment, 2026-12-02 (after the dirty pair and V1, before any clean arm; coordinator)

- **The chain stopped at 22:43 SAST.** `score-d-dirty` failed on import: the scorer takes `rang` from
  this branch's worktree on nash, which had no compiled extension. The extension of the run's own
  venv (SHA-256 `32098ffa...`, the one in `wheel.json`, built from this worktree) is now linked into
  `python/rang/`. The score and V1's check were then run by hand with the script's own commands,
  `done/dirty` was set, and `e3c.sh` was started again. The dirty images are the first ones.
  The failed output is kept as `score-d-dirty.failed-20261202.*`.
- **V1 met:** dirty L-inf 1.132e-6 of the peak (limit 1e-5; 7.1 had 1.132e-6).
- **Headroom rule changed** from 20 slots and 64 GB to 8 slots and 32 GB. v0.5.0 is released, and the
  gate's H chain is one serial job beside other work on the host. The rule decides only when a step
  is submitted. Slots, memory, settings and criteria of every step are unchanged.

## 7. Measured result (2026-12-02 to 2026-12-03, nash, shared host, single read)

Archive: [results/gate3c-e2n/archive](results/gate3c-e2n/archive/) (`reading.json`, `s49.json`, the
scores, run records, argv diff and `time -v` files). Run root `nash:~/rang-data/outputs/20261129-e2n-3c`.
G ran from the new venv (extension SHA-256 `32098ffa...`, base `655ec0a0`). `c3.argv` is the template
entry; the arm's argv is in `d-clean-gemclean-run.json` and differs from 7.1's only as section 2 allows.

### 7.1 #7: neither the cap nor the play

**Validity.** V1 met (dirty L-inf 1.132e-6, limit 1e-5). V2 met and V3 clean: all three arms stopped on
their threshold after 7 major cycles, none on a limit. V4: FLAG at imaging equals the archived E2-N version.

| Arm | Components | Stop | Final threshold | Wall | Peak RSS |
| --- | ---: | --- | ---: | ---: | ---: |
| G | 1,198,323 | threshold | 40.33 uJy | 48,922 s | 61.1 GiB |
| W1 | 1,117,464 | threshold | 40.44 uJy | 42,181 s | 27.5 GiB |
| W2 | 1,045,523 | threshold | 40.93 uJy | 38,880 s | 27.5 GiB |

Components are the logs' totals; `reading.json` has WSClean's last iteration numbers (1,117,220 and
1,045,382). Walls are from a shared host with different bookings (12, 8 and 8 slots): not a speed comparison.

| Inner 0.7 deg | n | Median | Robust scatter |
| --- | ---: | ---: | ---: |
| G/W1 | 319 | 1.0002 | 1.13 % |
| G/W2 | 320 | 0.9999 | 1.28 % |
| s_GW, m_GW | | 1.0000 | **1.20 %** (limit 1.0 %) |
| W2/W1 (play) | 310 | 1.0004 | 0.94 % |
| Excess e | | | **1.00 %** (limit 0.5 %) |

**Outcome by section 3: "Neither".** The median is met, the scatter is not, and the excess is twice its
limit. H-cap fails (prediction <= 1 %: wrong) and so does H-play. s1 - 1.31 % is -0.18 points, so the
1.31 % is reproduced within 7.1's band with no cap binding. The compact row stays not met.

**Strata (section 4).** None carries: e_d is 0.263 over all; E 0.259 low / 0.271 high; D1 0.276 near /
0.244 far; D2 0.256 inner / 0.237 outer; flags Spearman 0.38 (limit 0.7). **Not attributed; not separated
by E, D1, D2 or F.**

**Reported beside it.** Scatter by SNR bin, in %:

| SNR | n | G/W1 | G/W2 | W2/W1 |
| --- | ---: | ---: | ---: | ---: |
| 10-15 | 128 | 2.01 | 2.57 | 1.77 |
| 15-25 | 79 | 1.33 | 1.53 | 0.99 |
| 25-50 | 52 | 0.65 | 0.77 | 0.61 |
| 50-200 | 39 | 0.28 | 0.22 | 0.15 |
| > 200 | 12 | 0.05 | 0.06 | 0.05 |

Inner two thirds: 0.99 % (G/W1), 1.07 % (G/W2). Full image: 0.98 and 1.08 %. Off-source rms ratio G/W:
1.002 and 1.017. Radial medians stay within 0.26 % of 1 in every bin.

**Post hoc, deciding nothing.** e counts all of G's own play as excess, because G ran once and has no play
term in section 3. Were G to carry the same independent play as one WSClean run, s_GW would be s_WW = 0.94 %;
1.20 % then leaves 0.75 %, still above 0.5 %. WSClean against itself (0.94 %) is close to the 1 % gate, so
the gate sits near this oracle's own repeatability on E2-N. It was 0.66 % between the two archived capped runs.

### 7.2 #49: close, by the round difference

Valid: `input.copy` is `fused` and no `copy_seconds` is recorded. S = 45,062 s, A1 = 1,141 s, A2 = 753 s.
**B0 = 2.53 %, B1 = 0.86 %: close #49, "by the round difference"**. B0 alone does not meet 2 %.

Parts of the stage: images 37,619 s (83.5 %), solves 3,323 s (7.4 %), predicts 2,194 s (4.9 %), applies
1,894 s (4.2 %), remainder 31 s. (A1 - 855 s)/S is 0.63 %; S is 0.908 of dl0's 49,613 s (different host load
and code: information only).

### 7.3 For the coordinator

- #7: the compact row on E2-N stays not met, without a named cause. No further run is proposed here.
- #49: close with the label above.
- Not tested: real weights (matched state), a second GeMClean run, WSClean at another thread count.
