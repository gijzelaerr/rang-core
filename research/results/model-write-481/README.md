# model-write-481 (#481): the selfcal model column, written without reading it first

Status: implemented and measured on a cut (2026-12-12). An engineering change
under the Claims rule for speed-ups: byte-identical outputs, timings on a small
cut, no full-size run. The audit behind issue #481 is Antigravity's (item 1 of
its 2026-12-10 audit); its claims were checked in the code first.

## 1. The audit's claims against the code (main 53b7c9fb)

| Claim | Verdict |
| --- | --- |
| `core/src/gemclean/predict.rs` `write_model_column` reads MODEL_DATA on every chunk it then overwrites | True of that function. But it is not selfcal's path: only the `gemclean` binary run by hand reaches it (`-predict`, or its own write after imaging). The pipeline passes `-no-update-model-required` and writes through `python/rang/core_model.py` `write_model_data` (W1's `WriteBack`), which had the same read: `w.read(column, start, n)` for every chunk holding a selected row |
| "always in selfcal" | False. `selfcal.write_model` is false by default (P9): the model is predicted in memory inside the solve and MODEL_DATA is not written. The write happens with `selfcal.write_model: true` or `image.write_model: true` |
| The flush after every chunk rewrites and renames the tiled header | Stale since #491: `TsmW::flush` does not write a header whose bytes are those on disk, and a put into existing tiles leaves them so. What a flush still does is write the chunk's tiles and the sync record in `table.lock` (fsync) |
| `complex_bytes` converts byte by byte on one thread | True of the Rust function; not on the pipeline's path |

## 2. What changed

`core_model.write_model_data`, for an existing column: in a chunk whose
selected rows are consecutive, when every channel has a model image, only that
run of rows is written (zeros, then the two parallel hands), and nothing is
read. Any other chunk (a gap in the rows, such as autocorrelations between
them, or a channel without a model image, whose old cells are kept) is read,
changed and written whole as before. An added column is initialised as before.

The first form (e841aa7f) skipped the read only for a chunk selected wholly.
On dev-smoke that never happens: the stage's model chunks are 120,102 rows
(`chunking.rows.model`), the target's 148,428 rows start 984 rows into the
second chunk and end in the third. Its timings below are a null by
construction. The second form (5dff4efc) is the one kept.

Not changed, and why:

- **The flush per chunk.** One flush per written chunk is `WriteBack`'s
  contract (memory follows the chunk; a killed process loses at most the chunk
  being written) and each one that wrote counts in `table.lock`'s sync record
  (`SyncRecord::update`: the manager's change counter and the modify counter
  go up by one), so fewer flushes would change that file. The header rewrite
  the audit names is gone since #491. Cost on dev-smoke: put and flush
  together 0.9-2.4 s for 1.2 GB in two chunks (section 4), the tile writes
  included.
- **`core/src/gemclean/predict.rs`.** The task kept `core/src/gemclean*` out of
  scope. `write_model_column` still reads each chunk (`write_span`, the
  `!added` arm), flushes per chunk and converts on one thread. The same
  run-of-rows rule would apply there; left for the coordinator.

## 3. Identity

- `tests/test_g6_model.py`: `write_model_data` against its read-first path
  (`_read_first=True`, the code before #481) on copies of one MS, with chunks
  of 8 rows and tiles of 5 rows (the runs start and end inside tiles)
  covering a wholly selected chunk, runs at both edges, a chunk with a gap, a
  partial channel map and an added column. The column read back is
  equal byte for byte and so is every file of the MS, `table.lock` included.
  The reads are counted: 6 before, 1 after (the chunk with the gap), 6 with a
  partial channel map.
- `python tools/check_all.py --quick` on glacier: PASS on e841aa7f (2,141 s,
  cold) and on 5dff4efc (473 s); gain-hash and output-hash gates PASS with
  unchanged references. CI `tests` and `docs` green on both. The full local
  check (oracles, archives) was not run: left to the coordinator's merge check.
- nash, `tools/dev_bench.py dev-smoke --set selfcal.write_model=true`, main
  53b7c9fb against e841aa7f and against 5dff4efc: `differences: []` both times
  (every stage output and every file of the MS after every stage;
  `bench-id-*.json`).
- The six selfcal-alone runs of each form: one MS hash
  (`ab343677aa96...`, 68 files, `table.lock` left out) in all twelve.

## 4. Timings

Cut timings on nash, dev-smoke (target 148,428 rows, 256 channels, 4
correlations: 1.2 GB of MODEL_DATA, column present from calibrate, all 256
channels mapped), `selfcal.write_model: true`, one Sp round, `--threads 8`,
nice 19, ionice -c3. **Shared, beside one 8-slot job** (another task's
`rang-core run`, about 7 cores; load 6-9), not exclusive: an exclusive hold
would have waited about three hours. Main and branch interleaved, so both
arms saw the same neighbour. One worktree and one extension build for both
arms (the diff is Python only); the arm is the commit checked out.

`rang-core selfcal` alone on the prepared state (flag, calibrate, apply and
image run once; `selfcal_alone.sh`), three runs per arm, in run order:

| | model step (s) | selfcal stage (s) | peak RSS (GB) |
| --- | --- | --- | --- |
| main 53b7c9fb | 17.37, 16.07, 17.35 (median 17.35) | 70.89, 70.46, 71.83 (median 70.89) | 3.35 |
| branch 5dff4efc | 15.47, 14.71, 14.80 (median 14.80) | 70.41, 69.93, 69.86 (median 69.93) | 3.35 |

The model step is 2.5 s shorter at the median (15 %; 1.9, 1.4 and 2.6 s in
the three pairs; the arms' ranges are 1.3 and 0.8 s and do not overlap). The
stage, which is the net gain, is 1.0 s shorter (1.4 %): the same sign in all
three pairs, but the arms' ranges are 1.4 and 0.6 s, so it is **borderline**,
and no exclusive confirmation was run (below). The stage gains less than the
step: stage minus step is 53.5, 54.4, 54.5 s on main and 54.9, 55.2, 55.1 s
on the branch, about 1 s more, which the first form's runs do not show (53.4,
53.9, 54.1 against 52.9, 53.8, 53.4 s). Not explained; one reading is that
the solve, which reads MODEL_DATA next, found the column warmer after the
read-first pass. Peak RSS does not move (the solve sets it).

The first form, same protocol (`selfcal-alone-e841aa7f.jsonl`): model step
18.39, 15.75, 17.44 against 17.07, 16.36, 17.30 s; stage 71.76, 69.67, 71.56
against 70.00, 70.12, 70.71 s. **Null**, as section 2 explains: no chunk was
skipped.

In the whole `dev_bench` runs (one each, shared): model step 15.85 (main),
15.84 (e841aa7f), 15.06 s (5dff4efc); selfcal 71.2, 69.4, 69.3 s.

Where the step's time goes (`probe.py`, the function alone on the prepared
MS, two passes each way, shared): 21.7 and 19.4 s read-first, of which the two
MODEL_DATA reads 0.98 and 0.95 s and put with flush 2.4 and 1.3 s; 17.5 and
17.4 s without the read, put with flush 1.0 and 0.9 s. The rest, 16.5-18.4 s,
is the predict, the UVW reads and the fill of the cells. The MS was in the page cache in every run (`read_gb` 0.0 in
`bench.json`); on a cold or larger MS the read avoided is disk I/O, which
this cut does not measure.

Runs that gave no number, in order:

- The exclusive hold for the selfcal-alone runs (`driver.sh`) queued behind a
  shared 8-slot job due to run about three more hours; cancelled on the
  coordinator's word before it started (rc 143). All timings here are shared.
- The first shared attempt ran selfcal on copies at a new path and was
  refused (rc 2: a run directory belongs to its MS path). `selfcal_alone.sh`
  as committed copies the pristine state to the prepared path for each run.
- No exclusive confirmation afterwards: nash held two shared jobs (8 and 10
  slots), and the run root would have to be rebuilt (about 12 min of build
  and preparation) for it.

## 5. Files

`selfcal_alone.sh`, `collect.py`, `probe.py`, `driver.sh`, `driver2.sh` (what
ran on nash); `selfcal-alone-*.jsonl`, `probe.jsonl`, `bench-*.json`
(results). The nash run root (`~/rang-data/outputs/20261212-model-write-481`)
is removed.

## 6. For the coordinator

- The Rust `write_model_column` (the `gemclean` binary's own write) keeps its
  pre-read: it lies in `core/src/gemclean`, outside this task. Issue #481 as
  written names that function, so it is not closed by this branch alone.
- The gain is small on dev-smoke because the predict is most of the step and
  the cut is cached. No full-size figure; that comes at the next release gate.
- No exclusive confirmation was run. The step's gain is clear of the scatter;
  the stage's (1.0 s of 70.9 s) is borderline and needs one to be quoted as a
  gain.
