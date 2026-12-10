# Issue #456: share calibrate's threads and memory limit between its two processes (measured: outputs differ, stopped)

**Status: do not merge.** The branch's default split (`cost`) changes the Df
table on dev-cal. Kcross's `err_ns` in `summary.json` also moves, in its last
digits. Per the task's rule ("if outputs differ, stop and report"), no timing
rounds were run and no code was changed to make the gate pass.

This is a speed and resource change, so it merges on ordinary checks
(AGENTS.md, Claims). The base is main `d7163871`, which has #82
(`research/results/cal-concurrent/README.md`). The branch commit tested on
nash is `0cf49fb2`. All runs used nash (shared, heavy lock, nice 19 /
ionice -c3) and `tools/dev_bench.py --threads 8`. They are cut timings.

## 1. What the branch does (implemented)

**Threads**
- `rang_core::pool` (`core/src/pool.rs`) is a process-wide capped rayon pool.
  `rang._core.kernel_threads(n)` sets it (0 lifts it), and
  `kernel_pool_threads()` reads it.
- The calibration bindings (`cal_pol`, `cal_gain`, `cal_stream`,
  `cal_average`, `cal_delay`, `cal_delay_offset`, `cal_fluxscale`) run their
  kernels through `detach_kernel`, which uses the cap when one is set.
- `cal::apply` with `threads` 0 uses the cap too.
- `detach` itself is unchanged. The MS reader, its non-`Send` table and the
  thread-local error slots stay on the calling thread.

**The split**
- The child gets `RAYON_NUM_THREADS` = its share, set before its pool is
  built.
- The parent caps its kernels at the rest. This is checked per term, and the
  cap is lifted once the child has ended.
- Shares (`RANG_CAL_CONCURRENT_SPLIT`):
  - `cost` (the default): the block's share of `TERM_COST[type] x rows of
    the term's fields`. `TERM_COST` comes from #82's serial dev-cal profile.
    On dev-cal this gives a child share of 0.699: 6 threads in the child, 2
    in the parent.
  - `half`.
  - A number in (0, 1).
- With fewer than 2 threads, or a share in which a solve's field does not
  fit, the stage runs serially.

**Memory**
- Each side plans its solves (`budget.chain()`) and the child's apply
  chunks under its share of `data.memory_limit_gb`.
- The A step's flag blocks keep the whole limit's `max_rows`. That value is
  recorded in the step, so a share would show in `summary.json`.

**Tests** (`tests/test_cal_concurrent.py`)
- The split arithmetic.
- The mode variable.
- One thread runs the stage serially.
- Serial against concurrent bit for bit, at three splits:
  - `half`, with a budget whose shares cut the chunks to about 1 MiB;
  - `0.01` (1 thread in the child);
  - `0.99` (1 thread in the parent).
- These pass on CI and on nash. They run the chain **without**
  `average_time` / `average_freq`, and dev-cal's configuration sets both (see
  section 3).

## 2. Child before extendflags (not done: unsafe as the code stands)

The child does not read extendflags' flags: Gsec, Asec and F use field 2;
extendflags flags fields 1 and 0. But `flag_extend.extend_ms` touches more
than its own rows:

- `_write_rows` reads FLAG of a whole span and writes the whole span back,
  rows of other fields included. The closing digest reads FLAG over whole
  spans too.
- The parent's field cache holds the block's field as well, because
  `_field_cache` covers every term's fields. A span of cached rows is
  therefore deferred (#79) with gcal's flags as they were before Asec. Those
  stale gcal flags would be flushed over the child's at the end: a lost
  update.
- A span that touches uncached rows makes the cache flush to the MS while
  the child writes FLAG.
- `WriteBack` keeps one journal per MS (`<ms>.flagversions/<JOURNAL>`), and
  both processes would hold a session at the same time.

Starting early needs extend_ms to read and write only its own rows, and one
journal per process. The two processes overlap only after the spawn, and
these rules are what keep that safe.

## 3. Identity (`bench.sh`, dev_bench, branch `--expect` main)

| Run | calibrate s | Differences |
| --- | ---: | --- |
| dev-cal main (`bench/dev-cal-main`) | 719.8 | (reference) |
| dev-cal branch, split `cost` | 1,478.1 | `calibrate/Df/table.f0i`, `calibrate/summary.json` |
| dev-cal branch, split `half` | 833.9 | the same two; Df's table hash equal to the `cost` run's |
| dev-smoke main | 140.4 | (reference) |
| dev-smoke branch, split `cost` (child share 0.847: 1 thread here, 7 there) | 140.4 | `image/summary.json`, `selfcal/summary.json`: run metadata only (gemclean path and `gemclean_sha256`, argv paths, `flag_version`), as in #82 and #445; every table, flag, MS file and FITS image is equal |

In `summary.json` (cost against main):
- the Df step's `table_sha256` moves;
- Kcross's `err_ns` moves in the last digits (`0.0016994913010853483` to
  `...418`), while its table bytes are equal;
- the Gpol and Xf tables are equal, and so are every output of the child
  (Gsec, Asec's flags and CORRECTED_DATA, F) and the MS files.

So only terms the parent solved under its cap moved.

Under `half` (4 + 4 threads, 4 GiB each), Df's table is byte-equal to the
`cost` run's (2 threads, 2.4 GiB), and both differ from main's (8 threads,
8 GiB, one process). Kcross's `err_ns` differs in the last digits among all
three. That is consistent with Df giving one answer when chunked and another
when whole, but it does not prove it.

**Not separated: thread count or chunk size.** The parent ran Kcross, Xf and
Df both at 2 threads and at a 0.30 x 8 GiB chunk budget. This run cannot say
which of the two moved the bytes, and `half` changes both as well.

What main claims:
- `research/determinism-matrix.md`: every stage is bit-identical across 1 to
  16 threads and across chunking, on its own small set without `average_time`.
- `research/w3b-chainchunks.md`: chunked polarisation solves are bit-identical
  on its arms.

Neither covers dev-cal's settings (`average_time: true`, `average_freq:
true`): Df's averaged chunks (`cal_chunks.Average`), and its gauge test
streamed over several chunks (section 1.3 there).

**The isolating pair for the coordinator** (main's wheel alone, calibrate on
dev-cal, compare the Df table hash):
1. `data.memory_limit_gb` 2.4 at 8 threads: chunking alone;
2. `RAYON_NUM_THREADS=2` at 8 GiB: threads alone.

Whichever moves Df is a determinism bug on main, independent of this branch.

## 4. Speed (one run each, not the 3-round timing)

- Wall: main 719.8 s, cost 1,478.1 s, half 833.9 s. Both splits are slower
  than main.
- Where the cost run lost it: the parent's Df took 816.0 s (prepare 683.2 s),
  against about 71 s at the whole budget. At its share, Df is chunked and
  reads its field up to four times (w3b 1.3).
- Df started about 270 s after the spawn. The child ended at about 348 s.
  The share is re-read only between terms, so Df ran its whole 816 s under
  the 2-thread cap and the small budget.
- Kcross took 50.0 s and Xf 95.8 s (about 33 s each in #82) at 2 threads.
- Under `half`, Df took 83.0 s, but Asec took 353.1 s at 4 threads (about
  232 s at 8 in #82). The child is the critical path, and halving its
  threads costs more than the parent gains.

From `sample.py` (`bench/*.samples.tsv`; `summarise.py`, 10 s windows):

| Run | Parent peak cores | Child peak cores | Sum peak cores | Parent peak RSS GB | Child peak RSS GB | Sum peak RSS GB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dev-cal main | 3.59 | 8.01 | 11.55 | 3.14 | 5.24 | 8.28 |
| dev-cal cost | 2.94 | 6.03 | 7.58 | 2.09 | 3.60 | 4.30 |
| dev-cal half | 2.96 | 4.03 | 6.53 | 2.09 | 2.44 | 3.63 |

- The caps held. While the child ran, the parent peaked at 1.57 cores (cap 2)
  and the child at 6.03 (cap 6). The parent's whole-run peak of 2.94 is from
  K, G and B, before the spawn.
- On main the child is the larger process (5.24 GB, Asec), not the parent
  as #82's README assumed. So the flag blocks left on the whole limit are in
  the larger process.

## 5. What is left (for the coordinator)

- Do not merge `cal-concurrent-budget` as it is. The pushed default `cost`
  changes Df on dev-cal, and CI does not cover that.
- Run the isolating pair in section 3. The answer decides the next step:
  - if threads move Df, the thread split needs that kernel fixed first;
  - if chunking moves Df, a parent memory share is out until Df's chunked,
    averaged path is bit-identical. It would also be too slow: 816 s.
- In both cases a threads-only split, with the cap lifted the moment the
  child ends (not between terms), is the smaller next step. Sharing the
  flag step's memory too needs either `chunking` treated as volatile in
  `dev_bench`, or an accepted `summary.json` difference.
- The nash quick check of `0cf49fb2` failed on four tests:
  - `docs/cli.md` stale;
  - `core/src/pool.rs` missing from `research/results/mit-relicense-audit/files.csv`;
  - this README missing.
  All four were fixed in the next commits and pass on CI. The quick check was
  not rerun on nash. `tests/test_cal_concurrent.py` passed there.

## Files

- `arms.sh`, `bench.sh`, `time.sh`, `phase.sh`: the harness. `time.sh` and
  `phase.sh round` were not run.
- `sample.py`, `summarise.py`: per-process CPU and RSS.
- `bench/`: each run's `bench.json`, `calibrate.log` and samples, plus the
  dev-cal runs' calibrate `summary.json`.
- `drive1.sh`: the build-and-identity driver that ran on nash.
- `build-times.tsv`, `wheel-hashes.txt`.
