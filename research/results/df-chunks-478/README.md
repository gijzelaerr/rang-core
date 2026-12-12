# df-chunks-478: averaged channel chunks pre-apply their channels only

Branch `df-chunks-478`, 2026-12-12, host glacier (16 threads). Issue #478
comes from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T02:08, item 3); credit for finding it is the audit's. An
engineering change that must not alter results: validated by bit-identity
(tests against the old path, the gain-hash and output-hash gates with
unchanged references), timed on a cut.

## Claims checked in the code (main 53b7c9fb, after #476)

- **Whole-band prepare per averaged channel chunk: true.**
  `cal_chunks._load_averaged` read whole rows and called `prepare(part,
  cols)` without `chans`, then cut `[:, chans]`. So each of the M channel
  chunks of an averaged B, Xf or Df solve (`calibrate.average_time`) read
  and pre-applied the whole band. #476 made a channel-sliced pre-apply
  cheap, but this path never asked for one: it stayed at #476's whole-band
  shape, which that note measured as null.
- **Df loads its chunks four times: true.** `cal_chunks.gauge` iterates
  the chunks three times (two histogram passes, one deviation pass) and
  the solve once; `_PolField.chunks` kept the arrays only when there was
  one chunk. With M chunks: 4 x M whole-band prepares where one would do.
- **Counted** on the test MS (`tests/test_e2_average_time.py`, 120 rows x
  16 channels, two chunks): Df prepared 15,360 row-channels, 8 times the
  field; now 3,840, twice the field (its channels once, whole rows once
  for the rows' weight sums).
- **It bites at the default limit on a full-size band.** On the cut below
  (63 antennas, 4,096 channels) Df gets 2 chunks at 8 GiB, 4 at 4 GiB, 9 at
  2 GiB, 33 at 1 GiB. On dev-cal (1,024 channels, nash) the plan was not
  read here; the audit's "about 70 s of prepare" for it is not checked.
- **Not checked or changed** (the issue's other items): the
  `frequency_averaged` temporaries (`cal_gain.py`), a memo for
  `_PolField.calwt_factor` (still run on the whole band for every read
  block of an Xf chunk with `calwt`; its rows are antennas, not
  baselines), a Rust kernel for `frequency_averaged` and `row_weights`.

## The change

- `cal_chunks._load_averaged`: a chunk that holds some channels only
  reads those channels of the columns that have a channel axis and calls
  `prepare(part, cols, chans=chunk.chans)`, as `cal_chunks.load` has done
  since `research/sliced-read.md`. Same read blocks, same rows, same
  accumulation kernel on the same cells in the same order. `row_w` (a sum
  over all channels after the pre-apply's flags) comes from
  `whole_row_weights`: one pass of whole-row blocks per set of source
  rows, memoised, shared by all channel chunks of the interval. Whole
  chunks and the `AverageCache` path (selfcal) are untouched. The old
  path stays reachable as `_load_averaged(..., sliced=False)`, the tests'
  reference.
- `cal_pol.df`: with averaged chunks and more than one of them, the first
  pass writes each chunk's arrays to a `cal_chunks.PassCache` (scratch
  files beside the MS, removed at the end, as G's replay uses since P8)
  and the other three passes read them back as loaded. The averaged
  arrays are compact (one row per baseline and interval). The scratch is
  152 B per averaged row and channel (the gauge model is complex128):
  about 1.3 GB for a 63-antenna, 4,096-channel field of one interval. Unaveraged Df
  chunks are not kept (the unaveraged field is the size of the MS); they
  were already read sliced.
- Prepares of the field per Df solve: 4 x M before; 2 now, whatever M.
  B and Xf (one pass): M before; 2 now (1 when M is 1, as before).

**Nothing forced a change of operation order, so bit-identity holds.**

## Bit-identity

- `tests/test_e2_average_time.py`, two new tests on the polarisation test
  MS with K and a B with flagged solutions pre-applied, at a budget that
  gives two channel chunks (asserted; the older averaged tests at
  `budget(400)` get one chunk and never reached this path):
  - `test_channel_chunks_equal_the_whole_band_path_bit_for_bit` (Df with
    its gauge model, Xf with `calwt`): every array of every chunk (`data`,
    `model`, `weights`, `flag`, `src`, `row_w`, `gauge_model`,
    `gauge_flag`; dtype, shape, bytes) equals `sliced=False`, at read
    blocks of 1, 7, 50 and all source rows; the prepares are the chunk's
    width apart from one whole-band pass.
  - `test_chunked_tables_equal_the_whole_band_path`: the Df (with
    `min_data_fraction`), Xf (`calwt`) and B tables (CPARAM, FLAG,
    PARAMERR, SNR, TIME bytes) equal those of the old path (whole-band
    loads, Df's four loads per chunk); Df prepares twice the field, the
    old path eight times or more; no scratch directory is left.
- `tests/test_chunk_tasks_1b.py::test_an_averaged_b_runs_its_channel_chunks_in_workers`:
  an averaged B on channel chunks through the chunk-task executor (two
  processes) gives the table of one process. In a task's counted pass the
  sliced load returns no `row_w`, as `load` does; the replayed solves
  (`cal_gain`, `cal_delay`) read it in the solve pass only, and the
  polarisation solves (`_each_chunk`) never run inside a chunk task.
- **What the gates cover.** The gain-hash and output-hash gates passed
  with unchanged references, but their configurations were not checked
  for `average_time` with several channel chunks; assume they do not
  reach the new path. The identity evidence for it is these tests and the
  table hashes of the cut below.
- **Not covered:** every identity run gave the model as an array (the
  unit model). A model read from the `MODEL_DATA` column goes through the
  same sliced `read_rows` as DATA (as in `cal_chunks.load`), but no test
  here compares it on averaged channel chunks.
- The tests have teeth: preparing the wrong channel window in the sliced
  path (`chans=slice(0, width)`) fails all three.
- The cut below: the Df and B table hashes are equal between main's tree
  and the branch's in all 12 runs, and equal at 8 and 2 GiB.
- `python tools/check_all.py --quick` on 3f6ea7b4 (with this note, the
  CHANGELOG entry and the timing rows uncommitted) inside
  `heavy_lock.py run --slots 4 --mem 12`, from PowerShell: PASS in 1,757 s
  (Linux leg 54 s): Rust 444 core tests, pytest 2,719 passed / 174 skipped
  / 1 xfailed, gain-hash gate PASS (12.6 s, read from the archive, not
  skipped), output-hash gate PASS (`win32-amd64`, reference 079b840a). No
  reference changed.

## Timing (cut, shared lock, not a gate run)

Cut: `w3.ms` (W3's whole-array set: 63 antennas, 4,096 channels, 40,320
rows, 7.5 GB), copied from `D:\rang\outputs\w3\data` to
`~/Build/tmp/20261212-df-chunks-478` (removed afterwards). Field 0
(J1939-6342, 24,192 rows, 12 dumps, 2 scans), unit model,
`average_time`, `combine: scan`. `b478.py setup` solves K (`inf`), G
(`int`) and B once (102 s); `b478.py run` times Df with K, G, B
pre-applied and B with K, G, at `data.memory_limit_gb` 8 (the default)
and 2, `RAYON_NUM_THREADS=4`. The dev fixtures are on nash, not glacier,
so dev-cal was not run.

Arms: main's tree (`git archive 53b7c9fb python`) against the branch's
(3f6ea7b4), the same extension in both (main checkout's `_core.pyd`,
built 2026-12-12 16:08, SHA-256 4434a926...; the change is Python only).
Interleaved M B M B M B per limit (`run478.sh`, `t478.log`; one earlier
pair in `t478-probe.log`), inside `heavy_lock.py run --slots 4 --mem 12`
on glacier in the owner's daytime (16:50-17:32), another session's
4-slot job beside it.

| Solve, limit | chunks | prepares of the field, main -> branch | main, s | branch, s | median |
| --- | --- | --- | --- | --- | --- |
| Df, 8 GiB | 2 | 8 -> 2 | 111.6 / 114.2 / 113.8 | 36.1 / 35.3 / 36.9 | 113.8 -> 36.1 s (3.2x) |
| Df, 2 GiB | 9 | 36 -> 2 | 487.8 / 467.3 / 497.2 | 67.1 / 65.0 / 87.8 | 487.8 -> 67.1 s (7.3x) |
| B, 8 GiB | 1 | 1 -> 1 | 12.4 / 12.4 / 12.6 | 11.2 / 12.3 / 19.1 | 12.4 -> 12.3 s (null: same path) |
| B, 2 GiB | 5 | 5 -> 2 | 57.9 / 60.4 / 68.7 | 37.1 / 38.4 / 47.3 | 60.4 -> 38.4 s (1.6x) |

- These are solve times of one field on a cut, from a library call, not
  the calibrate stage; Xf was not timed (the cut has no polarised
  calibrator rows). A one-pass solve on two chunks prepares the field
  twice before and after: no gain expected there, not measured.
- Peak memory was not measured. The sliced blocks hold fewer cells than
  the whole-row blocks the plan allows for; the row-weight pass reads the
  same whole-row blocks as before.
- Exclusive timings (after 21:00) **not taken**: pending.

## Not done

- The issue's other items (above), and Df's unaveraged chunks, which
  still load three times for the gauge test and once for the solve
  (sliced). Keeping the gauge test's ratios (8 or 16 B per cell) across
  its passes would make that two.
- The whole-band pass for the rows' weight sums remains: one prepare of
  the field per solve. Summing them per channel chunk would change the
  order of a float sum, so not bit-identical.
- No dev-cal or full-size timing; none is needed to merge (engineering
  change, byte-identical).

## For the coordinator

- Ready to merge on the quick check and CI; the full local check
  (oracles) was not run by this session.
- #478: the repeated pre-apply (the title) is done; the items under "Not
  done" are open. No issue filed, no comment posted.
- Exclusive timing after 21:00 is pending. With the cut copied again to
  `B=~/Build/tmp/<date>-df-chunks-478` (`cp -r` of
  `D:\rang\outputs\w3\data\w3.ms`), main's tree in `$B/main`
  (`git archive 53b7c9fb python | tar -x -C $B/main`, plus the
  extension copied into `$B/main/python/rang`; put the same `_core.pyd`
  in `$W/python/rang`, the change is Python only), `W` the branch checkout
  and `V` a Python with rang's dependencies:
  `PYTHONPATH=$W/python $V $W/research/results/df-chunks-478/b478.py setup $B/w3.ms $B/tables 8`,
  then
  `python ~/Github/rang/tools/heavy_lock.py run -- sh $W/research/results/df-chunks-478/run478.sh $B $W $V 8 3`
  and the same with `2 3`.
