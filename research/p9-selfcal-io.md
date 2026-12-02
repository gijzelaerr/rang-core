# P9: self-calibration without the MODEL_DATA and CORRECTED_DATA round trips

Status, 2026-12-01: model half **implemented and measured, identity met** (section 4); sections 1-3 were
committed (a5df9405) before the code (7270db00). Apply half: proposed in section 6
(a4c3e1c1, before the code 4c0f48a8), **implemented and measured, identity met, a small go**
(6.4): off by default.
Engineering change, no scientific claim (AGENTS.md, Claims): it merges on the tests and on
byte-identical products on the dev fixtures. Source: [speed-research.md](speed-research.md) P9
(sections 1.1, 1.3, 2, 4), [run-speed.md](run-speed.md) 6.3 and 8.4, [selfcal-io.md](selfcal-io.md).
Branch `p9-selfcal-io`, host glacier.

## 1. What changes

P9 has two halves. The model half comes first: it is Python only, and it is the larger
([speed-research.md](speed-research.md) 1.1: models 2,650 + 2,544 s on D against applies
1,464 + 1,453 s; [run-speed.md](run-speed.md) 6.3, on D's imaging cut, has the model at 13.7 %
of the selfcal wall: predict 5.1 %, MODEL_DATA's initial fill 4.7 %, the write 4.2 %, and the
solve reads it back once per round).

**Model half (this branch, first merge).** Each round now predicts the image's model inside the
solve, per block of rows, in memory, and no longer writes `selfcal.model_column`:

- `core_model.ModelRows` holds the round's predictor: the same model images, channel map,
  gridder settings and row selection as `core_model.write_model_data`, and the same
  partition of the selected rows into predict blocks (`gemclean_block_rows(nchan)` rows of
  `core_model.selected_rows`). A block's values depend on which rows are gridded together
  (w-planes), so the blocks are the column path's blocks, not the solve's chunks.
- Called with field-row positions, it returns the cells the column path would hold:
  complex64 `(row, channel, correlation)`, the two parallel hands the prediction, the other
  correlations 0. It keeps the last predicted block. Rows outside gemclean's selection
  (autocorrelations) get 0; no solver uses them.
- The solve takes it as `_Field`'s model (the existing callable hook, task W3b), so
  `MODEL_DATA` is not among the columns it reads. `cal_chunks.AverageCache` (#50) takes a
  model that is not a column: within a solve the replay's second pass still reads its
  scratch, across rounds the kept input average is reused and only FLAG and the weights are
  read.
- New key `selfcal.write_model` (bool, default false): true keeps the present path (predict
  into `model_column`, solve against the column). Also taken when the channel map leaves a
  channel without an output image (`-channel-range`): the column keeps its old values there,
  which the in-memory model cannot know. The summary's round `model` record says which path
  ran (`in_memory`) and counts the blocks predicted.

**Apply half (later, separate merge).** Images of rounds 2 and later read the input column
with the previous round's diagonal gains applied in GeMClean's reader, so the intermediate
rounds no longer write `output_column`; the last round still writes it. Not started here.

## 2. Expected differences (written before measuring)

Between `write_model: true` and the default, on the same build:

- **identical**: every gain store (`gains.qc`), every FITS of every round and of the final
  image, every calibration table, `selfcal-input.json`, and in the MS every column except the
  model column: CORRECTED_DATA, CORRECTED_1GC, FLAG, FLAG_ROW, DATA, WEIGHT_SPECTRUM, and the
  rest;
- **different by design**: the MS's model column (it keeps what it held before selfcal, so
  the target's MODEL_DATA no longer holds the last round's model), the storage manager file
  that holds it (mapped to the column through the table's data-manager info, not inferred),
  and `selfcal/summary.json` (the model record and the solve's `reads`, where MODEL_DATA
  goes to 0). A flag-version or journal entry written only by the skipped model write would
  also be listed here if it appears.

Main against the branch with `write_model: true`: no difference at all (`differences: []`
in `tools/dev_bench.py`'s comparison) apart from the summary's new keys.

## 3. Arms and decision rule

- Fixture `dev-smoke` (`docs/agents/dev-fixtures.md`), copied to
  `D:/rang/tmp/20261201-p9/fixtures`, D's `cfg` beside it; extension built once from this
  branch (the change is Python only), used by every arm.
- Arms: **M** origin/main's `python/rang`; **C** this branch, `selfcal.write_model: true`;
  **B** this branch, default. Each on dev-smoke (one round, Sp, as `tools/dev_bench.py`
  sets it) and on **dev-smoke-2r**: the same fixture with D's own two rounds (Sp then Sa,
  `average_time`), so that round 2's kept average and an image of round 1's output are
  exercised. One round does not show either.
- Identity: `dev_bench --expect` file hashes, then the MS columns compared one by one
  (SHA-256 of each column's bytes over all rows) for the files that differ.
- **Met** when M against C has no difference outside the summary's new keys, and C against B
  differs only as section 2 lists. Otherwise failed; the default stays `true` and the
  branch is not offered.
- Timing: the selfcal stage and its model and solve steps, M and B, two runs each,
  exclusive on glacier (labelled as a timing on a small cut; no threshold).

## 4. Measured result (2026-12-01, glacier)

Code: `7270db00` (model half), `656c2eec` (`dev_bench` gains `dev-smoke-2r` and `--set`).
Arm M ran origin/main `7e17b1be`'s `python/rang` (`scripts/rang-core.bat`, PYTHONPATH) with
the branch's extension (no Rust change on the branch). Every arm exclusive under the heavy lock,
`--threads 16`, in the order of `scripts/drive.sh`, 15:20-16:17; first runs `--keep` for the
column check. Archive [results/p9-selfcal-io](results/p9-selfcal-io): per arm `bench.json`,
the configuration and the selfcal summary; `colhash-1r.json`, `colhash-2r.json`
(`scripts/colhash.py`, SHA-256 of each main-table column over all rows), `rounds.txt`
(`scripts/rounds.py`), `steps.log`.

### 4.1 Identity

| comparison | dev-smoke (1 round, Sp) | dev-smoke-2r (Sp, Sa) |
| --- | --- | --- |
| M vs C (`write_model: true`), `dev_bench` hashes | `differences: []` | `differences: []` |
| C vs B (default), `dev_bench` hashes | `selfcal/summary.json`, `table.f17_TSM1` | the same two |
| main-table columns, M vs C | 25 of 25 equal | 25 of 25 equal |
| main-table columns, C vs B | 24 equal; MODEL_DATA differs | 24 equal; MODEL_DATA differs |
| second runs, B-2 and M-2 against M-1 | B: the same two files; M: none | the same |

- Every calibration table, gain store (`gains.qc`), FITS of every round and of the final image,
  every other report and every MS file other than MODEL_DATA's storage file are byte-identical
  across all arms. CORRECTED_DATA, CORRECTED_1GC, FLAG, FLAG_ROW, WEIGHT_SPECTRUM, DATA are
  equal column by column.
- The one MS file that differs is MODEL_DATA's: it is the only column whose bytes differ. (The
  storage file is tied to the column through this, not through the data-manager table: rang's
  reader does not expose `dminfo`.) In B it holds what the calibrate stage left, the same
  bytes in both fixtures (`265c8416...`), as section 2 expected.
- `selfcal/summary.json` differs by its model record (`in_memory`, blocks, predict time) and
  the solves' `reads`, which no longer list MODEL_DATA.
- Not compared: `<ms>.flagversions` (beside the MS, outside `dev_bench`'s hashes; the copies
  are deleted). By the code, the column path's model session saves no flag version
  (`rang_original` exists by then) and the last journal is the apply's in both paths; the
  journal's times differ in any two runs.
- The fixture's target is one predict block (148,428 rows < 524,288), so identity across
  several blocks rests on the tests (`tests/test_p9_selfcal_model.py`, blocks of 7 and 11
  rows, one and several chunks, the replay, Sd).
- **Identity: met** under section 3's rule, one and two rounds. The default is `false` (in
  memory) as committed.

### 4.2 Timing (a small cut: 148,428 target rows x 256 channels, one predict block)

Seconds, two runs each, M = main, B = branch default (C, one run, matches M).

| | M | B | |
| --- | ---: | ---: | ---: |
| dev-smoke selfcal stage | 38.7 / 39.7 | 36.8 / 36.1 | -7.0 % |
| dev-smoke-2r selfcal stage | 60.9 / 57.6 | 49.4 / 50.0 | -16.1 % |
| model + solve per round (mean of all six rounds) | 8.72 | 4.40 | -50 % |
| of which model step | 5.43-5.87 | 0.14 (images read, centre checked) | |
| of which solve | 2.99-3.46 | 4.15-4.47 (predict 1.61-1.71 inside) | |

- Per round, the MODEL_DATA fill, write and read-back (about 4.3 s) are gone; the predict
  (1.6 s, 30 % of main's model step) moved into the solve. Applies and images are unchanged.
- **D, estimated [E]:** on this cut, as on D, MODEL_DATA exists before selfcal, and the
  predict is 1.65 of the model step's 5.45 s (30 %). The same share on D's 5.2 ks of model
  steps leaves about 1.6 ks of predict and removes about 3.6 ks, plus each solve's
  MODEL_DATA read (1.2 GB per pass on this cut, 115 GB per round on D). Not measured on D.
  (Run-speed 6.3's imaging cut, where the column was added, has 36 % predict.)
- **Memory:** the solve now holds one predict block (`gemclean_block_rows`: 2^27 cells,
  1 GiB of complex64 at any channel count, plus the extension's transient copy) besides its
  chunk, which `plan.selfcal()` does not count. The model step held the same block before,
  outside the solve. Peak RSS is not recorded on Windows (`dev_bench` uses `/usr/bin/time`).

### 4.3 Limits and next

- The target's MODEL_DATA no longer holds the last round's model after selfcal. A user who
  wants it sets `selfcal.write_model: true` (WSClean writes it by default; CARACal reads it).
- A solve whose chunks hold only some channels (per-channel terms under a tight budget)
  predicts each block once per channel chunk; the summary's `blocks_predicted` shows it. D's
  Sp and Sa use one frequency bin and whole-row chunks, so each block is predicted once per
  solve (asserted in the tests, also with the replay's two passes).
- With the round-1 apply's new flags, round 2 reads the input again in every arm (the #50
  digest fallback, `reads`: CORRECTED_1GC 148,428 rows in round 2): unchanged by P9. But the
  failed kept-average attempt has already read FLAG and predicted the model of the rows it
  covered before the full read. With one predict block (this cut) that costs nothing; on D
  (about 27 blocks of 32,768 rows) those blocks are predicted twice in round 2.
  `blocks_predicted` against `blocks` in the summary shows it.
- **Apply half: not started.** It needs GeMClean's reader to apply diagonal gains from the
  previous round's store (Rust, `core/src/gemclean`) and saves only the intermediate rounds'
  CORRECTED_DATA writes (the last round still writes it, and round 1's apply carries #49's
  CORRECTED_1GC copy): on D about one apply, 1.45 ks [E]. Proposed as a separate merge.
- Post hoc (2026-12-01, after the runs): the in-memory model record's `setup_seconds` is
  renamed `wall_seconds` (the model step's own time), which `examples/check_selfcal_arms.py`
  sums; `examples/check_c5b.py`, which reads the last round's MODEL_DATA, sets
  `write_model: true`. The archived summaries have the old name; no hash is affected
  (`dev_bench` drops keys with `seconds`).

## 5. For the coordinator

- Merge `p9-selfcal-io` (model half): tests and CI green, identity met on dev-smoke one and
  two rounds. The full local check (oracles, archives) is left to the merge check: the
  change touches `cal_gain`, `cal_chunks` and `core_model`'s refactor only on the selfcal
  path, and the calibrate path's model-column read is unchanged.
- **Owner decision:** the default is in memory, so after selfcal the target's MODEL_DATA
  keeps what it held before (not the last round's model). `selfcal.write_model: true`
  restores the old behaviour. Flip the default to `true` if users rely on MODEL_DATA.
- Apply half: separate task (GeMClean reader applies the previous round's gains), about
  1.45 ks on D [E]; re-rank it against P10-P12 before starting.

## 6. Apply half: proposal (2026-12-01, branch `p9-apply`, before the code)

### 6.1 What changes

New key `selfcal.apply_in_imager` (bool, default **false**: today's path, unchanged). With it
true, a round that is not the last does not write `selfcal.output_column`:

- **The apply of round k < rounds** still runs, but only for FLAG: it computes the cells the
  kernel would flag (`cal_apply.apply_jones`'s rule: any flagged correlation of the cell, or
  either antenna's gain invalid, singular or not finite, flags all four) and ORs them into FLAG
  as today. It reads FLAG, ANTENNA1 and ANTENNA2 and writes FLAG; it neither reads the input
  column (unless round 1 carries #49's copy, which it still makes, with the same marker) nor
  reads or writes the output column. `ensure_column(output_column)` stays where it is, so the
  MS's columns and storage files are the same as today's. The flags-only rule is taken from the
  Rust kernel itself (`apply_jones` on one synthetic cell per time bin, frequency bin and
  antenna), not re-derived.
- **The image of round k + 1** reads `selfcal.input_column` with round k's gains applied by
  GeMClean's reader: new GeMClean option `-apply-diagonal-gains <file>`, a sidecar written by
  the pipeline next to round k's `gains.qc` holding exactly what `cal_selfcal.apply` passes to
  the kernel: `gains_2x2()` (complex128, the identity where invalid), `valid()`, the time bin
  of every MS row (-1 outside the solution's rows) and the frequency bin of every channel.
  The reader applies them with the same Rust code (`cal::apply`, `G_p^-1 V G_q^-H` in float64
  from the column's complex64, cast back to complex64), on the chunk's four correlations at
  full resolution, before Stokes I is formed and before any channel selection or averaging:
  the values the column would have held. It refuses a selected row without a bin, an MS
  without four correlations and a registered row source (MSv4 store).
- The last round's apply, the final image and the round's solve are unchanged; the solves of
  rounds 2 and later read the input column, as today.

DI only: one diagonal term per round, the previous round's (a round's term replaces the one
before; terms do not accumulate, as today). WSClean's `-apply-facet-solutions` is the DD
analogue; nothing DD here.

### 6.2 Identity rule (written before measuring)

The option on against off, the same build:

- **identical**: every FITS of every round and of the final image, every `gains.qc`, every
  calibration table and every MS column (CORRECTED_DATA, CORRECTED_1GC, FLAG, FLAG_ROW,
  MODEL_DATA, DATA, WEIGHT_SPECTRUM, ...) after the stage, and every MS file;
- **different by design**: `selfcal/summary.json` (the round-k+1 image's `argv` and its
  `column`, the apply record of round k: `output_written: false`, its wall time), GeMClean's
  `-report.json` of the images of rounds 2 and later (`argv`, `data_column`), their
  `gemclean.log`'s first line (the command), and the new sidecar files
  (`round-k/gains.diag`).
- With one round (dev-smoke) nothing changes: `differences: []`.
- The default (`false`) against main: `differences: []` on dev-smoke and dev-smoke-2r.

If an image differs, the branch is not offered as identical; a tolerance would be written
here, dated, before any further run.

### 6.3 Arms, go/no-go

- Fixture `dev-smoke` (glacier copy `D:/rang/tmp/20261130-run-speed/fixtures`, read only,
  D's cfg beside it). Arms: **M** origin/main; **O** this branch, default; **A** this branch,
  `--set selfcal.apply_in_imager=true`. dev-smoke (one round): M, A. dev-smoke-2r (Sp, Sa):
  M, O, A, the first runs `--keep` and their main-table columns hashed (`colhash.py`).
  Second runs of O and A on dev-smoke-2r for timing. Every arm exclusive under the heavy lock,
  `--threads 16`.
- **Go** when identity holds as 6.2 says and, on dev-smoke-2r, A's round-1 apply time saved
  minus A's added round-2 image time (both from the summaries, two runs each) is positive and
  larger than the spread between each arm's two runs. Otherwise a recorded null: the branch
  keeps the note and timings only.
- D, estimated [E]: one intermediate apply's write, about 1.45 ks, less the reader's apply in
  round 2's image (GeMClean reads the column several times when it joins polarisations or
  reorders; each read applies the gains again).

### 6.4 Measured (2026-12-01, glacier)

Code `4c0f48a8`. Arm M ran origin/main `c2784a7e`'s `python/rang` and its own `_core.pyd`
(copied from the main checkout, built after that commit's last core change), O and A this
branch's `.venv`. Every arm exclusive under the heavy lock (host otherwise idle), `--threads 16`,
20:27-20:55, in the order of `scripts/drive.sh`. Archive
[results/p9-selfcal-io/apply](results/p9-selfcal-io/apply): per arm `bench.json` and the
selfcal summary, `colhash-2r.json`, `steps.log`, the scripts.

Identity, against 6.2:

| comparison | `dev_bench` differences | beyond them |
| --- | --- | --- |
| dev-smoke-2r, O (default) vs M | `image/summary.json`, `selfcal/summary.json` | only the build: interpreter path, `gemclean_sha256`, the raw hash of each `-report.json` (which holds argv) |
| dev-smoke-2r, A (option) vs O | `round-1/gains.diag` (new), `round-2/image-report.json`, `selfcal/summary.json` | summary: round 1's `output_written: false`, round 2's image column CORRECTED_1GC, its argv and `gains_applied`; every FITS hash equal |
| dev-smoke-2r, main-table columns M, O, A | | 25 of 25 equal (CORRECTED_DATA, CORRECTED_1GC, FLAG, ...) |
| dev-smoke (1 round), A vs M | the two summaries | only the build, as above |
| second runs O-2, A-2 against their first | `[]` | |

No MS file differs between any arms. **Identity: met** as 6.2 wrote it; no tolerance needed.
The tests show the same on several chunks, flagged and singular gains (`tests/test_p9_selfcal_apply.py`:
the kernel's flags, the flags-only apply plain and fused with #49's copy, GeMClean's images from
the reader equal to the column's byte for byte, the stage's FITS, stores and columns).

Timing (seconds, two runs each; a small cut, 148,428 target rows x 256 channels):

| | O (default) | A (`apply_in_imager`) | difference of means |
| --- | ---: | ---: | ---: |
| round-1 apply | 12.44 / 12.23 | 11.05 / 11.09 | -1.27 |
| round-2 image | 16.17 / 16.82 | 16.40 / 17.08 | +0.25 (within run scatter 0.65) |
| apply + image | 28.61 / 29.05 | 27.45 / 28.17 | -1.02 (spread 0.44 / 0.72) |
| selfcal stage | 48.8 / 49.3 | 47.8 / 48.6 | -0.85 (-1.7 %) |

Main's one run: 48.8 s, round-1 apply 12.26. **Go/no-go: go**, by 6.3's rule (1.02 s saved,
more than either arm's spread), but small: on this cut round 1's apply is mostly #49's copy into
CORRECTED_1GC, which stays; only the CORRECTED_DATA write (1.2 GB) goes, about 10 % of the apply.

- **D, estimated [E], revised down:** with D's two rounds the intermediate apply is round 1's,
  which carries the copy. What goes is one write of the output column (115 GB on D), not the
  whole apply: on this cut's proportion about 0.15 ks of round 1's 1.46 ks, up to about half of
  it (0.7 ks) if D's apply is bound by its writes. The 1.45 ks of the proposal was the whole
  apply and does not hold. The reader's apply in round 2's image is lost in the image's scatter
  here; on D it is repeated per polarisation read (one with Stokes I).
- With three or more rounds every further intermediate round saves its whole column write
  (no copy then), and the flags-only apply reads no visibilities at all.
- The final round's CORRECTED_DATA and the target's FLAG are as before. After a run with the
  option, CORRECTED_DATA of the selected rows is written only by the last round (as before, it
  ends as the last round's correction); a run stopped between rounds leaves it holding the input
  rather than an earlier round's correction.

### 6.5 For the coordinator

- Merge `p9-apply` (off by default): identity met on dev-smoke and dev-smoke-2r, tests green;
  the default path's only change is `apply_jones`'s refactor into shared helpers (same
  arithmetic; the gain-hash gate and the apply tests pass). The full local check (oracles,
  archives) is left to the merge check.
- Whether to make `apply_in_imager` the default: it saves little on D's two rounds (0.15-0.7 ks
  [E]); a D-size apply timing would settle it. It ranks below P10 and P11.
