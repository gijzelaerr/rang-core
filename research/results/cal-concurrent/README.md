# Issue #82: calibrate's secondary block beside the polarisation solves (measured)

This is a speed-up only, merged on ordinary checks (AGENTS.md, Claims). All
timings come from cuts on nash, a shared host, under the heavy lock, at
nice 19 / ionice -c3 with `RAYON_NUM_THREADS=8`. The arms:

- base: main `fc26816a`, wheel sha256 `9d5c4e9c...`;
- branch: `23971d4b`, wheel `ca1917e1...`.

Both wheels were built by `tools/wheel/build.py` (`arms.sh`). The later
commit `34d133ae` only formats the code (ruff) and adds one set
comprehension.

## 1. Measured first: each section's wall, cores and dependencies

`prof.sh` runs dev_bench while `sample.py` samples the process tree's CPU
time each second and stamps every log line. `sections.py` turns that into
per-term tables (`prof/*/sections.tsv`). dev-cal, base (`prof/dev-cal-base-p2`):

| Section | Terms (wall s / cores) | Wall |
| --- | --- | ---: |
| primary (fcal, field 0) | K 81 / 1.5, G 55 / 2.1, B 56 / 2.4 | 192 s |
| secondary (gcal, field 2) | Gsec 38 / 1.9, Asec 232 / 5.1, F 29 / 2.1 | 299 s |
| polcal (xcal 1, fcal 0) | extendflags 37 / 1.8, Gpol 106 / 1.5, Kcross 33 / 2.7, Xf 34 / 2.7, Df 71 / 3.2 | 281 s |

The stage takes 951 s at 2.5 cores on average (CPU 2,503 s). The rest of
the stage is set-up before K (about 120 s) and the flush and summary after
Df (about 40 s).

Dependencies in `uhf-dev.yaml`, as `chain_terms` resolves it:

- The polcal terms pre-apply only K, G, B and their own tables.
- Gsec, Asec and F read and write only gcal. F's bootstrap reads only its
  own fields.
- extendflags writes FLAG on xcal and fcal.

So the two sections share no table and no MS cell, and overlapping them
could save up to the polarisation solves after extendflags, 244 s, about
25 % of the stage. That is well above the 3 % stop rule.

## 2. What changed

- In `cal_chain.run`, `concurrent_plan` looks for a split in the resolved
  terms: a block of K, G, B, F and A terms between the last table a
  polarisation term pre-applies and the polarisation terms themselves. If
  the block is independent, it runs in a spawned child process
  (`_Block`, `_block_main`). The parent does the following, in order:
  1. it runs the primary terms, then extendflags (whose flags the field
     cache holds back, #79);
  2. it writes the held flags to the MS and fills the cache's FLAG and
     FLAG_ROW for the polarisation fields;
  3. it starts the child;
  4. it solves Gpol, Kcross, Xf and Df;
  5. it waits for the child and puts the child's steps and tables back in
     term order.
- The concurrent path runs only when all of these hold:
  - no polarisation term uses a table of the block;
  - the block uses only tables made before it or in it;
  - the field sets are disjoint;
  - the extend steps come before the polarisation solves;
  - the field cache is on, the executor is inline and solver flags are off;
  - the host is not Windows (lifted by #455, 2026-12-10:
    `research/results/cal-concurrent-win/README.md`);
  - `RANG_CAL_CONCURRENT` is not `0`.
  Otherwise the stage runs serially, as before.
- Who writes what, and in which order: the parent writes no MS cell while the
  child runs. It reads FLAG of its fields from the cache and DATA and
  MODEL_DATA from files the child never writes. FLAG writes reach the MS in a
  fixed order: the parent's extendflags first, before the spawn, then the
  child's at its end. In the serial run both were written together at the
  end. The rows are disjoint, and the final bytes are equal (section 3).
- The reader risk: every writer close rewrites `table.lock`'s sync record in
  place. While the child runs, the parent opens the MS with the row count it
  had before the spawn (`core_ms.known_rows`), so it never reads that file.
  This uses a new optional `rows` argument of `MsTable`, an additive pyo3
  binding over `ms::Table::open_with_rows`. The writer already replaces
  `table.dat` and the tile headers through a temporary file and a rename.
- The child's FLAG chunk count is added to the parent's
  `core_writeback.flag_writes()`, which the pipeline uses to tell whether
  the stage changed the flags.
- Each process keeps its own rayon pool of `RAYON_NUM_THREADS` threads,
  because results do not depend on a smaller pool there. Together they reach
  about 10.7 cores at the peak (Df beside Asec), so the timed runs booked 10
  slots.

Tests: `tests/test_cal_concurrent.py`.

- The plan and every refusal.
- The registry entry for `RANG_CAL_CONCURRENT`.
- `known_rows` opens a table whose `table.lock` sync record is torn (without
  it the open fails).
- The chain run serially and concurrently gives the same tables, MS columns
  and MS files (`table.lock` aside), the same steps in term order and the
  same FLAG write count, and the concurrent path is shown to have run.
- An error in the child fails the run.

## 3. Identity (`tools/dev_bench.py`, branch `--expect` base)

- dev-cal: `differences: []` (`prof/dev-cal-branch-p2/bench.json`).
- dev-smoke (flag, calibrate, apply, image, selfcal): every table, flag, MS
  file and FITS image is equal. Two run-metadata differences remain:
  - in `image/summary.json` and `selfcal/summary.json`, the interpreter
    path (`venv-base` against `venv-branch`) and `gemclean_sha256`, the
    hash of the rebuilt extension;
  - cal-layout (#445) saw the same two.
- The child path ran in both, as the log line "Gsec, Asec, F: in a child
  process" shows.
- The six timed runs below gave one `tables.sha` and one FLAG and
  CORRECTED_DATA hash across both arms (`time/*/`).

## 4. Timing (`time.sh`, `timing.sh`: 3 interleaved runs per arm, cut timings)

The calibrate stage alone runs on a fresh writable copy of dev-cal (the
`cp -a` copies of #78 stayed read-only and failed). Each run is its own
heavy-lock hold (shared, 10 slots, 16 GB). The tree peak RSS is the sum of
the parent's and the child's resident sets (shared pages count twice);
`maxrss` is `/usr/bin/time`'s largest single process. All figures are in
`times.tsv`.

| Arm | Wall s (r1, r2, r3) | Median | CPU s (user + sys), median | Tree peak RSS GB | Max single RSS GB |
| --- | --- | ---: | ---: | ---: | ---: |
| base | 947.2, 925.7, 963.3 | 947.2 | 2,503 | 4.98-5.30 | 5.45 |
| branch | 713.6, 717.7, 726.9 | 717.7 | 2,507 | 6.96-7.44 | 5.31 |

- Wall: 947 -> 718 s (-24.2 %). Every branch run is below every base run.
- CPU: unchanged.
- Peak memory: parent and child together reach about 2.1 GB more than the
  base's 5.0-5.3 GB.
- dev-smoke calibrate in the identity runs (single runs): 160.7 -> 139.5 s.

## 5. What is left

- The child is now the critical path: Asec takes 232 s of its 301 s. The
  parent waits 47 s for it after Df. That figure and the next come from the
  run's stamped log on nash, which was removed with the run root; the
  committed `calibrate.log` has the per-term seconds.
- Before the child starts, extendflags (41 s) and the flush, prefill and
  spawn (28 s) run alone. Starting the child before extendflags would need
  extendflags' writes held until the child ends. Not tried.
- (2026-12-10: measured and lifted by #455,
  `research/results/cal-concurrent-win/README.md`.) Windows stays serial: a rename of `table.dat` may meet a reader's open
  handle there. Not measured.
- Also serial with `RANG_SOLVE_TRACE` (one trace file per solve, one process
  only).
- Known limitation, threads and memory: the parent and the child each keep
  the whole `RAYON_NUM_THREADS` pool and the whole chunk budget.
  - Under `--threads 8` the stage peaks at about 10.7 cores.
  - Parent and child together are not bounded by `data.memory_limit_gb`.
    On dev-cal they measured 7.4 GB against the 8 GiB default; other inputs
    were not measured.
  - The `--slots 8` recipe in `docs/agents/dev-fixtures.md` under-books
    calibrate now: book 10.
  - #82 proposed half the threads and memory for each process. That split
    was not tried; it would need byte identity checked at the smaller pool.
- (2026-12-10: fixed by #455, the child no longer runs `__main__`;
  `research/results/cal-concurrent-win/README.md`.) The child is spawned, so a script that calls `cal_chain.run` without an
  `if __name__ == "__main__":` guard re-imports its main module in the
  child.
