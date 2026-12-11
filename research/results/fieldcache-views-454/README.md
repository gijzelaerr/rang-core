# Issue #454: views instead of copies out of the field cache

Status: proposed (this section is committed before any timing).

## Change

`rang.core_fieldcache` serves each calibrate read of a cached field from its
scratch file by copying the cells out of a memory map (`_gather`); on dev-cal
that was 1,931 reads, 153 GB, 127.7 s (`research/results/cal-read-once/`).
The branch hands out a read-only view of the file instead of the copy when

- the read is made inside `core_fieldcache.views()`, which only the solves'
  chunk loads open (`cal_chunks.load`, `whole_row_weights`,
  `_load_averaged`: their `prepare` functions write into none of their
  inputs; a write into a view raises, it cannot pass silently);
- the rows are one ascending run of cached slots and every channel is read
  (a channel cut or a reorder is still copied, contiguous as before);
- the column is not deferred (FLAG, FLAG_ROW in a one-process run) and has
  not been written in the block.

The first write of a column after a view moves the column to a new file, so
the view keeps the values it was read with, as a copy did; a written column
is copied from then on (at most one move per column).

## Decision rule (frozen before timing)

Identity (required for any merge):
- `tools/dev_bench.py` dev-cal and dev-smoke, branch against main:
  `differences: []`;
- the gain-hash gate and the output-hash gate pass (`check_all.py --quick`).

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal, nash, heavy
lock 10 slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 runs
per arm interleaved main, branch, branch, main, main, branch
(`nash.sh time`), `/usr/bin/time -v`.

- **Faster**: branch mean wall at least 2 % below main's and the arms'
  ranges apart (slowest branch run faster than the fastest main run).
- **Null**: anything else that is not slower. Recorded as a null for wall
  time; the change still merges on identity when the branch's mean
  user + sys CPU is not higher than main's by more than 1 % and its mean
  peak RSS (`Maximum resident set size`, which counts mapped file pages)
  is not higher than main's by more than 10 %.
- **Slower**: branch mean wall at least 2 % above main's with ranges apart,
  or the CPU or RSS bound above broken: not merged; reported as negative.

Also reported, not deciding: per step `read` and `prepare` seconds from
the calibrate summaries (a view moves page faults from `read` to the first
touch in `prepare`, so `read` alone proves nothing), and the I/O-wait
columns of `dev_bench` (#494) for any slow arm.

## Profile (measured, main)

`gatherlog.py` on main 700540b3, dev-cal calibrate, nash (instrumented run,
counts only; `prof-main-1.sum.txt`). Calibrate on main now takes 558.5 s
(dev_bench main-1), not the 945 s of cal-read-once.

- Cache reads: 1,524, 124.5 GB, 106.2 s. Of these 1,449 reads, 122.3 GB,
  104.4 s are one ascending run with every channel, so a view could serve
  them; no read had a channel cut or came out of order; 75 reads (2.2 GB)
  spanned several runs.
- By column: DATA 53.1 GB / 45.6 s, MODEL_DATA 53.1 GB / 45.3 s, FLAG
  18.3 GB / 15.1 s. FLAG is deferred in a one-process run, so it stays a
  copy; the branch can remove at most about 91 s of copying (DATA and
  MODEL_DATA), less whatever page faults move into `prepare`.
- Cached columns written inside the block: FLAG only (40 deferred writes,
  30 `written` calls); no DATA or MODEL_DATA write, so no column move is
  expected on dev-cal.

## Status (2026-12-11 17:30)

- Implemented and pushed (`fieldcache-views-454`); CI tests and docs green.
- Local `check_all.py --quick` on glacier: pytest 2,538 passed, gain-hash
  gate PASS, output-hash gate PASS (every hash kept); the only failure was
  `ruff format`, fixed in 507ce8ae.
- **Not measured yet**: ssh to nash was refused (publickey) from about
  16:40; the host watchdog saw the same. Started before that and still
  running or finished on nash: the branch profile (`prof/branch-1`), dev_bench
  dev-cal branch-1 against main-1, dev-smoke main-1 and branch-1
  (`drive2.sh`, marker `DRIVE2.DONE`). The 3 x 3 interleaved timing has not
  started.

### To resume

In `~/rang-data/outputs/20261211-fieldcache-views-454` on nash:

1. `cat DRIVE2.DONE bench-cal.log bench-smoke.log prof-branch.log`; the two
   bench lines must end without differences (`grep -A3 differences
   bench/*/branch-1.out`); `python3 gathersum.py prof/branch-1/log` gives the
   bytes served as views.
2. Timing, one at a time: `for r in main-1 branch-1 branch-2 main-2 main-3
   branch-3; do ./nash.sh time ${r%-*} ${r#*-}; done` (nohup, then
   `times.tsv`), and apply the decision rule above.
3. Remove the run root by its exact path when done.
