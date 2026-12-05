# Written unit weights on native MeerKAT L0 data (`data.write_weights`, issue #48)

Status 2026-12-05: **measured (below): E passes on both blocks; rule 4, no default change.** Unit
weights written by `data.write_weights` cost 3.7 % in natural-weighting thermal noise on E2-N's target and
gain 2.4 % on the target of a 68 MHz mid-band UHF cut (held out for N); neither reaches the 5 % bar.

Status at freeze, 2026-12-05: **proposed; nothing in this note was run.** Branch `calwt-l0-48` from
origin/main `83652bae`, committed before the scripts that measure it. Host: **nash** (`nice -n 19
ionice -c3`, the main checkout's `tools/heavy_lock.py run`, shared slots with measured figures). Run
root `nash:~/rang-data/outputs/20261205-calwt-l0-48/`; branch worktree and venv
`nash:~/Worktrees/rang/calwt-l0-48`. Archive `research/results/calwt-l0-48/`. Results go under
"Measured result"; nothing above it changes except by a dated amendment, labelled post hoc when it
could have seen a result. Procedure: [docs/agents/propose-and-measure.md](../docs/agents/propose-and-measure.md).

## 1. What is settled, and what this note can and cannot add

- `data.write_weights` (merged 45f784c6, [calwt-48.md](calwt-48.md)) makes apply first write CASA
  `initweights(wtmode='ones', dowtsp=True)` into the MS: WEIGHT = SIGMA = WEIGHT_SPECTRUM = 1 (and
  SIGMA_SPECTRUM = 1 where it exists; CASA removes it). Bit-identical to CASA on katdal-shaped cases; on
  a LUNO cut (processed weights, not native L0) raw and unit weights were equal in thermal noise.
  calwt-48 left open the check on native L0 and froze the bar for a default change (its section 6,
  rule 2): **on native L0, unit weights must beat the raw weights in N by at least 5 % on the target.**
- E2-N's configuration (`research/results/e2n-scripts/e2n.yaml`) already calibrates with
  `data.weights: uniform`, and calwt-48 showed that the write changes neither the tables nor
  CORRECTED_DATA (arms U and Wf SHA-256 identical). So on E2-N the weights the write leaves are the
  **unity arm already scored**: [apply-calwt.md](apply-calwt.md) N, target ASKAPJ1745 e raw 1.039 against
  unity 1.078, J1744−5144 0.750 / 0.776; [weights-48.md](weights-48.md) 8.2, snapshot noise on the
  target 3.00 mJy raw against 3.64 unity, and on E2-N's `--chanbin 4` conversion e 1.070 against 1.154.
  **These E2-N numbers have been read; on E2-N this note is a confirmation through the shipped code
  path, not a held-out test.** The expected outcome there is that the write costs about 4 %.
- What this note adds: (a) the shipped write path end to end on a real 105 GiB katdal MS (every row
  written, nothing else changed); (b) N read from the weights the MS actually holds after the write;
  (c) image noise as a tool that reads the MS weights sees it (gemclean without `-unit-weights`);
  (d) **a second native-L0 block, never scored for weights:** the UHF gate block 1752418159 (run D's MS,
  [uhf-gate.md](uhf-gate.md), raw L0 through mvftoms, no `--applycal`), cut by channel at full
  resolution so katdal's raw weights stay as written.
- What it cannot add: #48's own block (1680477139) is not on nash or glacier and nothing is
  downloaded; E2-N's MVF was removed (`e2n-20261116/MVF-REMOVED.txt`), so the `--chanbin 4`
  conversion cannot be rebuilt; its weights-48 numbers stand as read. The reporter's 18 % stays
  unreproduced unless the UHF block shows it.

Read before the freeze (not scores): both MSs carry the L0 signature, WEIGHT = 1/SIGMA² per row
(median of WEIGHT·SIGMA² 1.0 over 200 rows) and WEIGHT_SPECTRUM varying across channels (median
max/min within a row 626 for E2-N, 6e7 for the UHF block, whose band edges hold near-zero weights);
neither MS has SIGMA_SPECTRUM or a CORRECTED_DATA column now.

## 2. Hypothesis and what is not claimed

**H:** on native MeerKAT L0 data calibrated by rang (`data.weights: uniform`, CARACal's choice), the
unit weights that `data.write_weights: true` leaves in the MS give a natural-weighting thermal noise on
the target at least 5 % below what katdal's raw WEIGHT_SPECTRUM gives (calwt-48 rule 2's bar), so the
write should be on by default for native L0 input.

The prior evidence (section 1) points the other way on E2-N. Not claimed: anything about 1680477139,
transient-search SNR, flagging, or novelty (CARACal's and CASA's own behaviour).

## 3. Data

- **E2N** (capture block 1735268787, L-band, 1,024 channels, 2.23 M rows): a copy of
  `nash:~/rang-data/outputs/e2n-20261116/e2n.ms` and its `.flagversions` into the run root (the source
  read only), flags restored to `rang_calibrate_20261117T022650Z` (E2-N's flag-stage output, as
  apply-calwt and weights-48 did). Configuration: `e2n.yaml` with `run.stages: [calibrate, apply]`.
- **UHF** (capture block 1752418159, UHF, run D's MS `nash:~/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms`,
  read only): a new MS in the run root holding scans 1-5 (J1939−6342, J1331+3030, J1609+2641, target
  ILTJ153010, J1609+2641; source rows 0-720,656) and channels **2048-2559** (512 of 4,096 at 132.8 kHz,
  816.0-884.0 MHz), every column copied verbatim for those rows and channels (DATA, WEIGHT_SPECTRUM, and
  WEIGHT and SIGMA as written by mvftoms), FLAG from D's flag version `rang_calibrate_20261127T170456Z`
  (D's flag-stage output, before D's calibrate). Subtables copied whole, SPECTRAL_WINDOW cut to the 512
  channels. Built by a script committed with the measurement scripts; a manifest records the SHA-256 of
  every column. Configuration: D's `cfg/uhf-dev.yaml` (the frozen UHF gate configuration, its lsm model
  and paths as run D used them) with `run.stages: [calibrate, apply]` and `apply.targets` restricted to
  the fields the cut holds (unchanged: the cut holds all four fields).

## 4. Arms (per block, on one copy, in this order)

1. **A:** `rang-core run` as configured (`data.write_weights: false`). The MS then holds the calibrated
   CORRECTED_DATA and katdal's raw weights, untouched.
2. Score A (N, below) for the raw weights (F) and unity (U) in one pass; SHA-256 of CORRECTED_DATA,
   FLAG, WEIGHT, SIGMA, WEIGHT_SPECTRUM; copy of the calibrate and apply directories; images I-raw.
3. Restore FLAG to the block's flag version of section 3 (the state A started from).
4. **W:** the same configuration with `data.write_weights: true`, `rang-core run` (if the key changes
   calibrate's hash, calibrate reruns; its tables are then compared with A's).
5. Score W (N) from the weights the MS now holds; the same hashes; images I-W.

## 5. Measures

- **E (engineering, gating):** after W, WEIGHT, SIGMA and WEIGHT_SPECTRUM equal 1 on every row and
  cell; no SIGMA_SPECTRUM column (none before); CORRECTED_DATA and FLAG SHA-256 equal to A's; DATA
  unchanged (SHA-256 equal to the copy's before A). If calibrate reran, every table file's SHA-256 equal
  to A's; if they differ, the max relative difference of CORRECTED_DATA is reported instead and E is
  read on the weights alone (a determinism finding, recorded, not a weights failure).
- **N (noise efficiency, decides H):** apply-calwt's scorer (`calwt_score.py`, as archived in
  `results/calwt-48/c48_score.py`), unchanged except the field list and one change: arm W's weights are
  read from W's MS. Per field, Stokes V = (XY − YX)/2i of CORRECTED_DATA; σ² per (baseline, 16-channel
  block, scan) from the even consecutive-dump pairs; on the odd pairs `S(w) = Σ w²|d|² / (Σ w)²` and
  `e(w) = sqrt(S(w)/S(1/σ̂²))`. Arms F (raw), U (unity, from A's pass) and W. Since E makes A's and W's
  CORRECTED_DATA identical, e(W)/e(F) is the ratio of the implied natural-weighting noise itself.
  Consistency check: |e(W) − e(U)| ≤ 1e-6 (the write is unity). Fields: E2N ASKAPJ1745 (target) and
  J1744−5144; UHF ILTJ153010 (target) and J1609+2641. Quintiles of |d|²w reported for F.
- **I (images, reported, not gating):** gemclean dirty Stokes V of the target, natural and Briggs
  −0.5 (the reporter's), MS weights (no `-unit-weights`), one MFS image, E2N 4,096² at 3″, UHF 4,096² at
  4″, `-niter 0`; robust rms (1.4826 MAD) over the inner quarter of the image, raw against W. Both
  earlier notes found V-image rms on bright fields is not thermal; the targets are scored here because
  their V sky is expected empty, and N still decides.

## 6. Decision rule (frozen)

1. **E fails** on either block: the write is fixed first; nothing below is read as a weights result.
2. **E passes and e(W) ≤ 0.95 e(F) on the target of both blocks:** recommend `data.write_weights` on by
   default for native L0 input to the owner. The detector would be built in its own commit with tests,
   keyed on the L0 signature (WEIGHT = 1/SIGMA² per row and WEIGHT_SPECTRUM varying across channels by
   more than a factor 2 within a row) and, where present, an mvftoms HISTORY entry without
   `--applycal`; the owner decides before it is switched on (it is destructive, needs `uniform`, and
   moves every stage hash).
3. **The blocks disagree** (one meets the bar, the other does not): no default change; a
   `rang-core config check` warning on the L0 signature is the candidate, left to the owner.
4. **Neither meets the bar:** no default change and no detector; `docs/limits.md` gets the measured
   numbers (what the write costs or gains on native L0), and #48 is answered with them.

Recorded whatever the outcome: e for F, U and W per field, the cost in per cent, I, E's hashes, and
the wall times (research/tool-timings.md, host nash).

## 7. Stages

1. This note, committed and pushed. 2. Scripts (cut builder, driver, scorer, image statistics),
   committed before they run on the blocks. 3. E2N arms A then W. 4. UHF cut, arms A then W (after
   E2N's copy is removed if the quota needs it; at most 300 GB under the run root at any time).
5. Result, rule, README, STATE and limits lines. 6. Run root removed; compact JSON, logs' heads and
   hashes in `research/results/calwt-l0-48/`.

## Amendments

**A1, 2026-12-05 15:15 SAST, post hoc (procedural): after UHF arm A's N was read (F and U; U equals W by construction), before any arm W ran.** Section 4 step 4
assumed `rang-core run` would rerun calibrate when `data.write_weights` changes its hash. It refuses instead
("calibrate finished with a different configuration ... run it again with `--force`"), so arm W runs
`rang-core run --force all`, which first restores the flags saved before each stage (the same state step 3
restores). Nothing else changes; the measures and the rule are as frozen. Worth knowing for users: turning the
key on for an MS rang already calibrated needs `--force all` (calwt-48 already named the hash move).

## Measured result

All on nash, 2026-12-05, branch `calwt-l0-48` at `39e69a11` (rang-core 0.5.0 from this worktree, built with
`maturin develop --release`), 8 threads per run stage, shared slots. Archive:
[results/calwt-l0-48/](results/calwt-l0-48/) (scripts, both blocks' configurations, state, score and image
JSON, `/usr/bin/time` files, driver logs; `cl48_launch.sh` started each driver once the extension existed).

### Inputs

- **E2N:** copy of `e2n-20261116/e2n.ms` (14 min 29 s), flags restored to `rang_calibrate_20261117T022650Z`
  (flagged 0.638).
- **UHF:** [cl48_uhfcut.py](results/calwt-l0-48/cl48_uhfcut.py), 720,657 rows (source rows 0-720,656), 512
  channels at 816.0-883.9 MHz, 998 s; FLAG from `rang_calibrate_20261127T170456Z`, flagged 0.138 as built
  ([uhf/state/cut-manifest.json](results/calwt-l0-48/uhf/state/cut-manifest.json) holds every column's
  SHA-256; DATA, WEIGHT_SPECTRUM, FLAG, WEIGHT and SIGMA equal those the state script read back from the MS
  before arm A). **Data fact, read after the result:** within the cut katdal's raw WEIGHT_SPECTRUM is nearly
  flat across channels (400 target cross rows of D's MS, XX: median within-row max/min 1.32 over channels
  2048-2559, against a p95/p5 of 190 over the full 4,096 channels). So on this cut raw and unit weights
  differ mainly by a per-row (baseline and time) scale, not by the band shape that dominates the full band;
  the UHF result is for this 68 MHz mid-band cut, not for the whole block.
  Run D's gate-3c steps `c3-unit-on`/`-off` set unit weights for the WSClean image comparison (as
  e2-acceptance's `unit-on`); they score no weights against noise, so N on this block is new here. rang warns that UHF is outside the validated L band; the frozen UHF gate configuration was run as
  it is.

### E, the write at scale: **pass on both blocks**

The oracle is CASA `initweights(wtmode='ones', dowtsp=True)`, which writes exactly 1 (calwt-48 O1, bit-identical
to rang on three katdal-shaped cases); so "0 values ≠ 1" is the comparison with it, and neither MS had a
SIGMA_SPECTRUM column on which the two differ.

| Block | rows | WEIGHT, SIGMA, WEIGHT_SPECTRUM ≠ 1 after W | SIGMA_SPECTRUM | CORRECTED_DATA, FLAG W vs A | DATA vs before A | calibrate tables (270 files) | A's weights vs before A |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| E2N | 2,229,489 | 0 of 8.9 M, 8.9 M, 9.13 G values | absent (as before) | SHA-256 identical | identical | identical | untouched |
| UHF | 720,657 | 0 of 2.9 M, 2.9 M, 1.48 G values | absent (as before) | SHA-256 identical | identical | identical | untouched |

Calibrate reran in W (A1: `--force all`) and produced byte-identical tables, so arm W's CORRECTED_DATA is
A's and every difference between the arms is the weights alone. E2N's arm A also reproduces apply-calwt's
2026-11-20 scores (rang 0.3.0) to the last printed digit (target F 1.0394757487, U 1.0783217453).

### N, natural-weighting noise efficiency (decides H)

e = sqrt(S(w)/S(1/σ̂²)), lower is better; F = katdal's raw WEIGHT_SPECTRUM (arm A's MS), U = unity in the
same pass, W = what arm W's MS holds. e(W) equals e(U) to every digit on all four fields (the consistency
check, bound 1e-6).

| Block, field | cells | F: raw | W: written ones | W / F | quintiles of \|d\|²w, F |
| --- | ---: | ---: | ---: | ---: | --- |
| E2N ASKAPJ1745 (target) | 141,119,350 | 1.0395 | 1.0783 | **1.037 (3.7 % worse)** | [1.01 1.21 1.01 0.89 0.88] |
| E2N J1744−5144 | 20,126,942 | 0.7501 | 0.7755 | 1.034 | [1.00 1.08 1.06 0.95 0.92] |
| UHF ILTJ153010 (target) | 55,892,379 | 1.0263 | 1.0017 | **0.976 (2.4 % better)** | [0.72 0.86 0.98 1.10 1.34] |
| UHF J1609+2641 | 2,235,269 | 0.8829 | 0.8626 | 0.977 | [0.72 0.87 0.98 1.10 1.33] |

On UHF the raw weights over-weight their top quintile by 1.34 (#48's symptom in the same direction, milder than
the reporter's 1.95); unit weights are better there, by 2.4 %, against the 5 % bar. On E2N the raw weights track
the noise and unit weights cost 3.7 %, as apply-calwt measured. J1744−5144 and J1609+2641 sit below 1 for every
arm (short scans, noisy held-out ideal; apply-calwt section 6); the arms still compare on the same cells.

### I, dirty Stokes V of the target (reported, not gating)

gemclean `-niter 0`, MS weights, robust rms over the inner quarter (whole image in brackets), µJy/beam:

| Block | natural A (raw) / W | W / A | Briggs −0.5 A / W | W / A |
| --- | --- | ---: | --- | ---: |
| E2N, 4,096² at 3″ | 12.55 / 13.21 (10.16 / 11.05) | 1.053 | 10.43 / 10.13 (10.37 / 10.09) | 0.971 |
| UHF, 4,096² at 4″ | 21.05 / 20.41 (19.62 / 19.04) | 0.970 | 31.76 / 31.83 (31.68 / 31.75) | 1.002 |

On UHF the natural image follows N (−3.0 % against −2.4 %). On E2N the natural rms exceeds the Briggs −0.5 rms in
both arms, which thermal noise does not do: the natural V image there holds structure (weights-48 A2's
short-baseline V), so its +5.3 % and Briggs −2.9 % say how the weights redistribute it, not the thermal noise.
At the reporter's Briggs −0.5 the written ones are within 3 % of raw on both blocks.

### Verdict by section 6: **rule 4**

E passes on both blocks. Neither target reaches e(W) ≤ 0.95 e(F): E2N 1.037, UHF 0.976. So `data.write_weights`
stays off by default, no native-L0 detector is built, and `docs/limits.md` gets the numbers. What each block says
for a user: on E2N's L-band block, scored over its full band, katdal's raw weights are the better choice
(3.7 %); on the 68 MHz mid-band UHF cut unit weights are (2.4 %), and the raw weights there show #48's
top-quintile excess at about a third of the reporter's size. The difference is not explained here; candidates,
first the most likely: the cut's width (within it the raw weights carry only a per-row scale, see Inputs), then
band, correlator mode, or katdal's weight scaling per block; the reporter's 18 % (1680477139, `--chanbin 4`) is still not reproduced on any block held here.

Wall times (nash, shared, 8 threads): E2N calibrate 2,246 / 1,823 s and apply 1,328 / 1,660 s (A / W; 59 min 41 s
and 58 min 9 s per run, peak 5.5 GiB); UHF calibrate 865 / 739 s, apply 244 / 257 s (18 min 32 s, 16 min 39 s,
7.8 GiB). Rows in [tool-timings.md](tool-timings.md).

## For the coordinator

- #48, native-L0 check: done. `data.write_weights` works at scale (E2N 2.23 M rows, UHF 0.72 M rows: every weight
  1, CORRECTED_DATA, FLAG, DATA and all calibrate tables byte-identical to the unwritten run). Noise: E2N target
  +3.7 % (worse), target of a 68 MHz mid-band UHF cut −2.4 % (better); rule 4, no default change, no detector.
  A full-band UHF arm (269 GB source, about 0.5 TB with the run's columns) would say whether the UHF sign holds
  across the band; not run (quota guidance 300 GB per task).
- Turning the key on for an MS rang already calibrated needs `rang-core run --force all` (A1); the refusal names
  the sections, so it is not silent.
- Suggested answer on #48 (owner's words decide): on two native-L0 blocks the written unit weights change the
  natural-weighting thermal noise by +3.7 % (L band, E2-N, full band) and −2.4 % (a 68 MHz mid-band cut of UHF
  block 1752418159), and the dirty V image rms by under 3 % at Briggs −0.5 (V image rms, not thermal noise on
  E2-N); the UHF block shows the reporter's over-weighted top quintile (1.34), but not 18 %; `apply.reweight`
  (stokes_v) beat both raw and unit weights in N on E2-N (weights-48; not run on UHF); the key stays opt-in.
- The UHF cut builder's peak RSS was 56 GiB against 8 GB booked (casacore's slice reads of the 4,096-channel
  source); book 64 GB if it is rerun.
