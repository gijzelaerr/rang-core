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

(Filled in as the runs finish; run root
`nash:~/rang-data/outputs/20261209-cal-io-fast`.)

## 6. Side findings

- `cal_chain.run` with `solver_flags` and a second B after an A step fails
  in `cal_gain.solution_times` (`row_w` None), with the cache on and off
  (issue #431).
