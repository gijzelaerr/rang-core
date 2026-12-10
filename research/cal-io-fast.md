# Calibration I/O speed-ups (issues #312, #78, #79, #85)

Engineering changes (AGENTS.md, Claims): no result may change. Gate: the
output hashes of `tools/dev_bench.py` (`differences: []`) and the gain-hash
gate; timings are on small cuts (dev fixtures), labelled with host and slots.
Branch `cal-io-fast`, base 5e28eafb (main plus selfcal-fastest).

## 1. #312: where a calibrate term's time goes (implemented)

`rang.core_profile` times the outermost call of three kinds: `read` (MS reads
through `core_ms.Table` and `core_ms_write.Table`), `solve` (`cal_delay.solve`,
`cal_gain._kernel` and `solve_dd`, the KCROSS, Xf and Df kernels,
`core_flag.flag_rows`) and `write` (`WriteBack` writes with their flushes, the
flag backup, `caltable.write`). `prepare` is the rest of the term's wall
time: pre-applies, averaging, metadata, Python. Every step of
`cal_chain.run` (so every step of the calibrate summary) gets
`seconds: {total, read, prepare, solve, write}` and `io` (MS reads, rows and
bytes read and written; with #78 the cache's fills and reads), and the stage
log gets one line per term with its seconds, so `rang-core watch` shows the
running term. Work done in executor workers (`data.processes` above 1) counts
as the parent's prepare time. `tools/dev_bench.py` hashes reports without
`io` (as without `seconds`). Not done: selfcal's solve and apply
(`cal_selfcal.py` belongs to another branch).

## 2. #78: each calibrator field read once per run (implemented)

`rang.core_fieldcache`, opened by `cal_chain.run` on the rows of every field
its terms use (within calibrate's `scan`): the first read of a column that
touches a field reads the whole field's rows of that column once, from the
reader that asked (a `WriteBack` session keeps its lock), into a scratch file
beside the MS (`.rang-fields-*`, removed at the end of the run); that read
and every later read of rows of cached fields come from the file through a
memory map that touches only the channels asked for. Cached: DATA, the model
column, FLAG, FLAG_ROW, the weight and sigma columns and the row metadata.
Writes of a cached column through `core_ms_write.Table.putcol` (every FLAG
writer of the chain: A's applycal and Tricolour, extendflags, solver flags,
flag-version restores) go to the file after the MS; `putcell` drops the
column. Off with `RANG_FIELD_CACHE=0`, or when the disk lacks the column's
size plus 4 GiB. Values are the reader's own, so results are unchanged by
construction; `tests/test_field_cache.py` checks reads, every writer and the
C2e chain (with extend and with solver flags) bit for bit against the cache
off.

## 3. #79: FLAG written once per run (implemented)

With the cache open and the executor inline, a `WriteBack` write of FLAG or
FLAG_ROW whose rows are all cached goes to the cache file only and marks the
rows dirty (`core_fieldcache.FieldCache.deferred`); the journal still marks
FLAG written and `flag_writes()` still counts the chunk. The dirty rows are
written to the MS once, when the run's cache closes, or earlier, before
anything reads or writes that column of the MS itself: a read the cache does
not serve (other rows, a whole column, `getcell`), any `putcol` (a flag
version restore, a write of uncached rows) or `putcell`. So Asec's applycal
and Tricolour, extendflags and the solver flags no longer write and flush
FLAG chunk by chunk, and no read in the process sees stale flags. With
workers (`data.processes` above 1) nothing is held. A run killed before the
end leaves FLAG as the last flush wrote it, an earlier state the stage's
backup restores anyway (a forced rerun restores it first).

## 4. #85: apply without the DATA pre-fill (implemented)

`applycal` adds a missing output column with `init="deferred"`
(selfcal-fastest's): each chunk writes DATA's values where it does not
correct, chunks without a selected row included (`ApplyContext.fresh`, also
in `apply-casa` tasks), then marks the column initialised. An existing column
is read only when a row keeps its old value (rows outside the selection, or
of a table that covers no solution). `summary["column_added"]` is unchanged.
`apply_complex` (the QuartiCal store path) is left as it was.

## 5. Measurements

Host nash, shared host, 8 heavy-lock slots and `--threads 8` per arm, single
runs, several arms and other agents' jobs at once (the queue held 8 jobs).
Run root `nash:~/rang-data/outputs/20261209-cal-io-fast`; compact copies in
`results/cal-io-fast/runs/`. Main is the base 5e28eafb (`cal-io-base`), b79
is 5fcb84b7 (#312, #78, #85, #79), b85 is 3f3615a4 (#312, #78, #85).

Byte identity (dev_bench output hashes):

- dev-cal b79 vs main: `differences: []`.
- dev-smoke b79 and b85 vs main: every stage output equal except
  `image/summary.json` and `selfcal/summary.json`; their only differences are
  the venv interpreter path and the run directory (checked with `diff`).
- Unit tests: `tests/test_field_cache.py` runs the chain with the cache on and
  off and compares tables, flags and data bit for bit;
  `tests/test_apply_fresh.py` compares the fresh path with the pre-filled one.

Stage seconds (wall, shared host):

| Fixture | Stage | main | b85 | b79 |
| --- | --- | ---: | ---: | ---: |
| dev-smoke | calibrate | 200.2 | 182.5 | 201.7 |
| dev-smoke | apply | 62.4 (5.47 GB) | 70.8 (4.55 GB) | 55.4 (4.55 GB) |
| dev-cal | calibrate | 1,416.9 | running | 1,454.0 |

Per-term seconds, dev-cal b79 (total; read, prepare, solve, write): K 216.0
(187.6, 24.9, 3.5, 0.1); G 80.9; B 65.5; Gsec 50.3; Asec 238.7 (57.2, 20.7,
112.8, 48.0); F 30.8; extendflags 38.0; Gpol 157.6 (69.4, 87.9, 0.1, 0.1);
Kcross 34.5; Xf 33.6; Df 303.0 (50.8, 249.5, 2.7, 0.0). Sum 1,248.9 s: read
488.0, prepare 587.5, solve 122.6, write 50.8. On dev-smoke, K's read was
16.5 s (b79) and 4.4 s (b85) on the same code path: the host's page cache
and disk contention move a term's read time by 4x between runs.

Outcome so far (measured, single runs):

- #312 works: every term reports its split; on dev-cal the solver kernels are
  10 % of calibrate, Python preparation 47 %, reads 39 %, writes 4 %. The
  largest items are Df's preparation (249.5 s) and K's first read (187.6 s,
  the cache fill).
- #78 and #79: no speed-up shown. dev-cal calibrate 1,416.9 -> 1,454.0 s
  (+2.6 %), within the run-to-run spread of this shared host (selfcal-fastest
  measured main at 1,448 and 1,615 s on the same fixture). Reads after the
  fill are served from the cache (G, B, F, Kcross, Xf, Df read 0.0 GB from
  the MS), but the fill itself costs what the reads it replaces cost. The
  issues stay open for a timing on an idle host; the code is kept behind
  `RANG_FIELD_CACHE` (on by default, outputs identical either way).
- 2026-12-10 (added after the above): the timing of #78 with #79 asked for above,
  `RANG_FIELD_CACHE` off against on, 3 interleaved runs per arm on nash (cut
  timings, shared slots): dev-cal wall 945 vs 942 s (no change), user CPU
  -2.6 %, sys CPU +13 %; dev-smoke +2 %; outputs identical. Read-once does
  not pay on a warm page cache:
  [results/cal-read-once/README.md](results/cal-read-once/README.md).
- #85: apply's peak RSS 5.47 -> 4.55 GB (-0.92 GB) in both arms; its wall
  time 62.4 -> 55.4 and 70.8 s, so no wall-time claim.

Not yet measured: dev-cal b312 (per-term split on the base, the "before"
table), b78 (#78 alone) and b85; queued on nash under the heavy lock when this
was written.

## 6. Side findings

- `cal_chain.run` with `solver_flags` and a second B after an A step fails
  in `cal_gain.solution_times` (`row_w` None), with the cache on and off
  (issue #431).
