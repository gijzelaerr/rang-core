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
