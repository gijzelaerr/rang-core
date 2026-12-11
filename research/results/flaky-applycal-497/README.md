# Issue #497: flaky `test_one_pass_equals_one_call_per_group[2-False-True]`

2026-12-11, branch `flaky-applycal-497` from origin/main 9388aac8. All runs were on glacier (Windows 11, 16 threads),
under `tools/heavy_lock.py` (shared, 4-6 slots).

## Where it failed

The issue says nash. The failing log is on glacier: the Windows quick check of `gemclean-floor-489`
(`C:/Users/gijsm/Worktrees/rang/gemclean-floor-489/outputs/check/20261211T110916Z-quick.log`, pytest `-n` on
win32-amd64). That log keeps only pytest's last two lines, so it does not show the error.

## Cause

The test was failing on a file-system race on Windows. It was not a nondeterminism in the one-pass or per-group
apply.

- `[2-False-True]` is the only case with `processes=2`. There `core_tasks.Executor.map` runs the `apply-casa` chunks
  in a spawn process pool. Each task opens its own reader of the MS (`core_tasks.run` → `core_ms.open_table`).
- Meanwhile the parent writes the chunks that are already done through `WriteBack` (`putcol`, then `flush`).
- On every flush, `TsmW::flush` (`core/src/ms_write.rs`) replaced the header file `table.f<N>` of each tiled manager
  that had been written to, by `table.f<N>_tmp` and a rename. It did so whenever any tile changed (`changed` is set
  on every put), even when the header bytes were the same. The test MS has two such managers: CORRECTED_DATA's
  `table.f3` and FLAG's `table.f1`. A snapshot over 6 chunk writes gave both files a new file id each time, with an
  unchanged MD5.
- On Windows, a reader that opens the file while Rust's `std::fs::rename` replaces it sometimes finds no file:
  - `rename_race.rs`, one writer and two readers for 15 s: 1,148 not-found errors in 239,161 reads (0.48 %), out of
    14,427 renames.
  - The same loop with Python's `os.replace` (`MoveFileExW`; `movefile_race.py`): 0 not-found errors, but 10,723 of
    17,403 renames failed with access denied.
- So a worker's `open_table` fails with `os error 2`: the task's `OSError` reaches the caller and fails the test.
  Linux `rename(2)` is atomic, so nash and CI's Linux runner do not see it.

No stress iteration gave different bytes or summaries (`fails 0` in every log). The race raised an error and never
corrupted output.

The same exposure applies to any stage that writes an MS through `WriteBack` while process-pool, spool or Dask
workers open it, with `data.processes > 1`:

- `applycal` and `applycal_groups` (`apply-casa`);
- `apply_complex`;
- the flag stage (`core_pipeline`), when FLAG is in a tiled manager, as in MeerKAT MSs.

Each flush that wrote a tiled column replaced its header.

## Fix

Merged with main bbd65672 (2026-12-11): #491 (mswriter-short-491) had made the same skip of unchanged tiled headers
independently. The merge keeps #491's `TsmW::flush`, which also rewrites every header of a MultiFile table, whose
staging directory no other process opens. It keeps this branch's file-naming read errors (now over #491's
`open_data`) and its test. The description below is of the branch's first version (495e7a3b), equivalent for
non-MultiFile tables.

#491's kept read handles do not bring the race back:

- they live in the writer process only (`with_open_files` on its own thread); a pool worker opens with plain
  `File::open`;
- they are data files written in place (SSM/ISM files, tile files), never `table.lock` or a tiled header, which the
  reader still reads with `std::fs::read`;
- Rust opens them with read, write and delete sharing, so they block neither the parent's renames nor another
  process's opens.

- `TsmW` keeps the header bytes it last read or wrote (`header_on_disk`). A flush whose serialised header equals
  them no longer replaces the file.
  - The bytes on disk are unchanged.
  - The MultiFile events (casacore's rewrite) and the flush's return value (the `table.lock` sync record's change
    counts) are as before.
  - A header that really changes (tiles, cubes or files added) is still replaced by rename. A reader in another
    process that opens it at that moment can still miss it on Windows; no apply, flag or test path does that while
    a pool reads.
- The reader's opens of manager files and `table.lock` now name the file in the error. The first failures said only
  `io: ... (os error 2)`; with the path the error named `table.f3`.
- Test: `tests/test_w1_writeback.py::test_chunk_writes_do_not_replace_unchanged_tiled_headers` checks that the
  tiled headers' file ids and bytes stay the same over 15 chunk writes, on the SSM-flag and tiled-flag MSs. Before
  the fix the file id changed on every write.

No retry was added.

## Measurements

`stress497.py` runs the `[2-False-True]` case in a loop, with the fixture built once. Each iteration runs both arms
on fresh copies and compares them with each other and with the first iteration. Several instances ran at once, as
`run3.sh` and `run4.sh`.

| Build | Runs | Iterations | Errors (`table.f3` os error 2) | Value or summary differences |
| --- | --- | ---: | ---: | ---: |
| before, main's extension (logs a, b; the script stopped at the first error) | 2 × 500 | 453 | 2 | 0 |
| before, worktree build with path in errors (logs c, d, e) | 3 × 400 | 1,200 | 4 (both arms: True ×2, False ×2) | 0 |
| after, commit 495e7a3b (logs f, g, h) | 3 × 600 | 1,800 | 0 | 0 |
| merged with main bbd65672 (#491's skip and handle cache), commit 4157dcb0 (logs m, n, o) | 3 × 400 | 1,200 | 0 | 0 |

Before the fix the base rate is 6 errors in 1,653 iterations: about 1 in 275. Each iteration opens the MS in 105 tasks (35 chunks one-pass, 2 × 35 per group), so that is about 1 in 29,000 task opens.

After the fix: 0 errors in 1,800 iterations (189,000 task opens). At the base rate 6.5 were expected; the chance of
seeing none is exp(-6.5) = 0.15 %. Wall: before 1,382-1,388 s for 3 × 400 at 6 slots, after 1,901-1,904 s for
3 × 600 at 4 slots (about 3.2 s an iteration both times; other checks shared the host).

The earlier probe `race497.py` (pollers opening the MS while one process writes it inline) did not separate the
cases: it gave 0, 68, 0 and 0 errors over four runs. It is not used as evidence.
