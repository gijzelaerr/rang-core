# Written unit weights on native MeerKAT L0 data (`data.write_weights`, issue #48)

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

**A1, 2026-12-05 15:15 SAST, procedural (after UHF arm A's N was read; no arm W had run).** Section 4 step 4
assumed `rang-core run` would rerun calibrate when `data.write_weights` changes its hash. It refuses instead
("calibrate finished with a different configuration ... run it again with `--force`"), so arm W runs
`rang-core run --force all`, which first restores the flags saved before each stage (the same state step 3
restores). Nothing else changes; the measures and the rule are as frozen. Worth knowing for users: turning the
key on for an MS rang already calibrated needs `--force all` (calwt-48 already named the hash move).

## Measured result

(not yet run)
