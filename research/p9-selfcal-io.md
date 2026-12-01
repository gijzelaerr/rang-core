# P9: self-calibration without the MODEL_DATA and CORRECTED_DATA round trips

Status, 2026-12-01: **proposed** (this section and sections 1-3 are committed before the code).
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
