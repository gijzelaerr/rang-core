# Averaged sums independent of the read block (issue #468, dev-cal)

2026-12-10. Engineering (implemented and measured), behaviour change at
rounding level; no scientific claim. Branch `avg-determinism` from main
`564d0cc0`. Host nash (Xeon E5-2695 v4, shared). Every run under
`tools/heavy_lock.py run` at nice 19 / ionice -c3 (dev-cal arms 10 slots,
16 GB). These are cut timings.

**Answer:** with `calibrate.average_time`, dev-cal at `data.memory_limit_gb`
2.4 now equals the default (8 GiB) byte for byte. The only difference is
`calibrate/summary.json`, which echoes the limit. Against main, the fix moves
the same cells that the limit used to move, by at most 1.5e-7 relative:
B 3 CPARAM, 7 PARAMERR and 7 SNR cells, Df 3 CPARAM cells, Kcross `err_ns`,
and CORRECTED_DATA. No gate reference changes. Calibrate wall time is
unchanged within noise.

## 1. The change

`core/src/cal/average.rs` (`accumulate`, `accumulate_gauge`) used to reduce
each target's rows within a read block pairwise (`np.add.reduceat`) and then
add that partial sum to the running sum. Where the blocks broke therefore set
the last f64 bit
(`research/results/df-determinism/README.md` on branch `df-determinism`,
section 3). The fix adds each source row's `w`, `w m` and `w d` to its
target's running sum in turn, in row order. The per-cell products are
unchanged, including `w re - 0 im`, the zeros of unused cells and the unzeroed
gauge model. A target's sum is now the same sequential sum however the rows
are cut. The NumPy references (`cal_chunks.accumulate_numpy`,
`accumulate_gauge_numpy`) use `np.add.at`, which applies repeated indices in
order. The pairwise helpers (`segment_*`, `pairwise_*`) are removed.

Other paths the chunk or block size reaches, checked:
- **Frequency averaging** (`cal_gain.frequency_averaged`): per row over all
  channels; `average_freq` refuses a chunk without every channel.
- **Row weights** (`row_w`) and `prepare`: per row.
- **The solvers' accumulators**: they get whole solution intervals per
  chunk, bit-identical across chunk counts (`research/w3b-chainchunks.md`;
  df-determinism x2.4).
- **Df's gauge**: exact histograms.
- **Apply**: per row.
- **Selfcal Sp/Sa with `selfcal.average_time`**: they share this kernel, and
  the matrix arm below caught the bug there.
- **`AverageCache`**: keys include `block_rows`.
- **`cal_chunks.whole_row_weights`**: per row, written into its own slot.
- **`solver_flags` residual**: per row and concatenated. Its block
  (`BLOCK_CELLS`) is a constant, not the limit.
- **`cal_stream`** (streamed diagonal solve): blocked by the limit. Its
  `diag_stream` sums an interval's cells in sweep order whatever the
  blocks, and its test `streamed_equals_whole_at_every_block_size` holds
  this.
- **`core_model` predict blocks** (`gemclean_block_rows(nchan)`, not the
  limit) and **`msv4_convert`** import blocks: per row.

None of these reduces across rows inside a block in a way that depends on
the cut. That is from code reading; only the averaged path was measured.
The averaged matrix arm sets `selfcal.average_time`, so it does not run the
non-averaged selfcal path at a low limit.

The dev-cal acceptance below covers all of them end to end.

## 2. Tests

- Rust `cal::average::tests::one_block_equals_many_blocks_bit_for_bit`:
  - 6 targets × 40 interleaved rows, 3 channels × 4 correlations, flags and
    skipped rows;
  - blocks of 1, 2, 3, 7, 13, 50 and 239 rows against one block;
  - with data, without data, and the gauge sums.
  - **Fails on main's kernel**: checked by running it against the old
    `average.rs`, "blocks of 1 rows ... differ".
- pytest `tests/test_run_speed_average.py`:
  - `test_numpys_sums_are_the_row_loop`: `np.add.at` equals an explicit
    per-row loop, complex included.
  - `test_one_block_equals_many_blocks[core|numpy]`: blocks of 1, 2, 3, 7,
    13 and 99 rows, data, model and gauge sums.
  - The existing core-equals-NumPy tests still hold.
- `extcheck.py` ran in each dev-cal venv before the arms and confirmed which
  kernel each build has: main `block-independent: False`, branch `True`
  (`extcheck-*.txt`).

## 3. dev-cal (`tools/dev_bench.py dev-cal --threads 8`)

Wheels: `tools/wheel/build.py` of main `564d0cc0` (395 s) and the branch
`faf749b8` (503 s), each in its own venv (`wheel-hash.txt`). The harness is
`run.sh` and `drive.sh`. Arms ran in turn: m1, b1, m2, b2, b24.

| Arm | Build | Setting | calibrate s | peak RSS GB | `differences:` |
| --- | --- | --- | ---: | ---: | --- |
| m1 | main | default (8 GiB), `--keep` | 568.5 | 5.31 | (reference for main) |
| b1 | branch | default, `--keep`, `--expect` m1 | 575.6 | 5.31 | `B/table.f0i`, `Df/table.f0i`, `summary.json`, MS `table.f18_TSM1` |
| m2 | main | default, `--expect` m1 | 597.8 | 5.31 | `[]` |
| b2 | branch | default, `--expect` b1 | 571.0 | 5.31 | `[]` |
| **b24** | branch | `data.memory_limit_gb: 2.4`, `--expect` b1 | 1,070.2 | 1.90 | **`calibrate/summary.json` only** |

**Acceptance (b24 against b1)** (`sumdiff-b1-b24.json`):
- Every table and the MS are byte-equal.
- In `summary.json`, 122 leaves differ, and none is a result: no
  `table_sha256` and no `err_ns`. They are the limit's echo (`chunking`:
  limit, rows, chunks per solve, the flag step's blocks), run paths, the
  flag-version name (a UTC time), per-step seconds and I/O counters.
- On main the same pair changed B, Df, Kcross and CORRECTED_DATA (df-determinism arm c).

**Size of the behaviour change (m1 against b1, element by element,
`cmp.py`, `cmp-m1-b1.json`)**:

| Table / column | Cells differing | Max abs | Max relative |
| --- | --- | ---: | ---: |
| B CPARAM | 3 of 258,048 | 1.9e-9 | 1.9e-9 |
| B PARAMERR | 7 of 258,048 | 1.2e-10 | 1.2e-7 |
| B SNR | 7 of 258,048 | 2.4e-4 (2^-12) | 1.5e-7 |
| Df CPARAM | 3 of 129,024 | 3.6e-12 | 9.2e-9 |
| MS CORRECTED_DATA | 2,588 of 2,287,853,568 | 1.2e-7 | 1.1e-7 |
| K, G, Gsec, F, F.append, Gpol, Kcross, Xf (every column), B/Df FLAG, MS FLAG and MODEL_DATA | 0 | - | - |

- Kcross `err_ns` (in `summary.json`, `sumdiff-m1-b1.json`):
  `0.0016994913010853483` becomes `...418`, and `0.0001424893420023922`
  becomes `...402`. These are relative changes of 4e-15 and 7e-14.
- This is the same pattern, cell for cell in count, as main's 2.4 GiB against
  8 GiB run (df-determinism section 1). Main's 8 GiB block reduced
  pairwise; the fix and small blocks both sum nearly in sequence.
- Each change is one float32 ulp or less. The table WEIGHT columns hold no
  arrays, so `cmp.py` reports them unread.

**Time cost** (calibrate stage wall, cut timing, shared host):
- Main: 568.5 and 597.8 s (mean 583.2).
- Branch: 575.6 and 571.0 s (mean 573.3).
- No cost within noise: the difference of means is -1.7 %, and main's two
  runs differ by 5 %.
- Other jobs ran beside the arms:
  - the two matrix runs below, during b1 to b2;
  - both `check_all --quick` runs, the first during the builds, m1 and b1,
    the second during m2 to b24;
  - other sessions' jobs on the shared host.
- Peak RSS is unchanged.
- The NumPy fallback (`accumulate_numpy`, used only for dtypes the core does
  not take) is not slower. On one block of 4,953 rows × 64 channels × 4
  correlations into 2,016 targets, glacier, Python 3.14, NumPy 2.5, best of
  3: `reduceat` 64 ms against `np.add.at` 47 ms.

## 4. Determinism matrix, averaged arm (`tools/determinism_matrix.py`)

New in the tool:
- `base OUT --average`: `calibrate.average_time`, `calibrate.average_freq`
  and `selfcal.average_time` on.
- Labels `-mG` (`data.memory_limit_gb`) and `-avg`.

Driver: `matrix.sh 0.72`. The same branch tool ran with each build's
`rang`.

`blocks.py` gives the planned averaged read block on A1 small:
- 8 GiB: 80,532 rows, so every solve reads its field in one block (1,440
  and 2,400 source rows).
- 0.72 GiB: 1,012-1,015 rows, so K, G, B, Gsec and F all split, about 8 rows
  per baseline per block.

| Build | t4-p1-avg | t4-p1-m0.72-avg | t1-p1-m0.72-avg |
| --- | --- | --- | --- |
| branch | identical | identical | identical |
| main | identical | selfcal: CORRECTED_DATA 2 of 3,194,880 (rel 3.9e-10), Sp gains 16 of 64 (rel 1.3e-13) | the same |

- The arm finds the bug on main (`matrix-main.md`, `matrix-main/matrix.json`)
  and passes on the branch (`matrix-branch.md`).
- On A1 small, main's calibrate tables happened not to change in float32;
  selfcal Sp, through the same kernel, did.
- Wall: 177 s (branch) and 212 s (main) for generate, base and three runs.

## 5. Gates and checks

- `python3 tools/check_all.py --quick` in the nash worktree at `5da1dd63`:
  - PASS in 1,913 s.
  - pytest 2,573 passed; core Rust 421 passed.
  - **gain-hash gate PASS** (archive `/home/gijs/rang-data/outputs`).
  - **output-hash gate PASS** (linux-x86_64, reference `6052f6ab`).
  - No reference changes: neither gate's configuration averages in time.
  - Measured on nash only, against `linux-x86_64`. The `win32-amd64`
    reference was not run; it is expected unchanged for the same reason.
- The first quick check at `faf749b8` failed on two things, both fixed in
  `5da1dd63`: clippy `type_complexity` in the new test, and
  `test_matrix_labels`, which expected the label regex's old group count.
  The gates passed in that run too.
- CI `tests` and `docs` are green on `5da1dd63`.
- The full local check (oracles, archives) was not run. It is left to the
  coordinator's merge check.

## For the coordinator

- Result-changing at rounding level, so it is listed in the CHANGELOG under
  "Behaviour changes". No gate reference moved, and none was regenerated.
- #456: the memory share no longer needs a `summary.json` exception for B, Df
  or Kcross. dev-cal at 2.4 GiB equals 8 GiB apart from the echo.
- The dev-cal main reference hashes (any stored `bench.json` of main with
  `average_time`) change for B, Df, `summary.json` and CORRECTED_DATA.
- Not done: dev-smoke and the UHF configurations were not run (dev-cal is the
  acceptance named in #468).

## Files

- Harness: `run.sh`, `drive.sh`, `matrix.sh`.
- Scripts: `extcheck.py`, `cmp.py`, `sumdiff.py`, `blocks.py`.
- `bench/<arm>/bench.json`, `bench/<arm>/run/calibrate/summary.json`,
  `bench/<arm>.out`.
- Comparisons: `cmp-m1-b1.json`, `sumdiff-m1-b1.json`,
  `sumdiff-b1-b24.json`.
- Matrix: `matrix-{branch,main}.md` and `matrix-{branch,main}/matrix.json`.
- `times.txt`, `wheel-hash.txt`, `extcheck-{main,branch}.txt`.

Run root `~/rang-data/outputs/20261210-avg-determinism` on nash, removed once
these receipts were committed.
