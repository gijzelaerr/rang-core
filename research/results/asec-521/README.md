# asec-521: the A step's flagger beside its apply

Branch `asec-521` from main a2abba07, 2026-12-14, hosts nash (measurements)
and glacier (tests). Issue #521, from the leads of
`research/results/cal-hot-517/README.md` section 4: on dev-cal Asec (the
secondary's apply and flag, 163 s) sets `rang-core calibrate`'s wall time
after #517; its `core_flag.flag_rows` calls take 99.6 s (four scans, one
after the other) and its `applycal` 54 s, of which 26.4 s write
CORRECTED_DATA, which the flagger then reads back. An engineering change
that must not alter results: bit-identity, a cut timing, no claim.

Status: measured. **Outputs identical (every column and file of the MS,
CORRECTED_DATA included; 210 tables; dev-cal `differences: []`); dev-cal
calibrate 382.6 -> 361.8 s mean of 3 + 3 runs on nash (-5.4 %, ranges
17 s apart: Faster by the frozen rule), Asec 166.0 -> 151.3 s, peak RSS
4.48 -> 3.49 GB. Cut timings on one host.** The decision rule below was
committed (9a3198ce) before any run of the branch on nash. Running the four
flag scans at once is a null (section 1); the CORRECTED_DATA write stays
(31 s): only the read-back and part of the wait went (section 3).

## 1. What was measured first (main a2abba07, nash)

- **The flag calls already use the threads they have; four scans at once
  gain nothing.** `micro521.py` (the secondary's four scans of dev-cal,
  field 2, 29,295 rows x 1,024 channels each, uncorrected DATA, the UHF
  strategy, `RAYON_NUM_THREADS=8`, shared 10 slots, `micro.log`): the four
  `core_flag.flag_rows` calls one after the other 100.7 and 101.4 s wall,
  787 and 791 s CPU (7.8 cores of 8); the four calls at once on four
  Python threads 99.2 and 99.7 s, 787 and 789 s CPU (7.9 cores), the same
  flags. At `RAYON_NUM_THREADS=4` (run after the rule was committed; main
  only): 194.0 / 193.4 s one after the other, 191.5 / 191.5 s at once, 3.9
  and 4.0 cores. The core's passes are rayon loops over the baselines on one pool,
  which concurrent calls share. So the calls are independent (each gets
  its own rows; the flags are equal), but running them at the same time is
  **null (-1.6 %)**: the flagger's about 100 s on dev-cal are a serial
  sequence of calls at 8 threads whatever the order. `FlagAhead` therefore
  runs one call at a time (`FLAG_AHEAD_WORKERS = 1`; more is supported and
  tested).
- **The 26.4 s write is the whole MS's column, not the secondary's.**
  Asec's `applycal` adds CORRECTED_DATA and writes all 558,558 rows of it
  (18.9 GB; the secondary has 117,180 rows): DATA's values in the rows of
  the other fields (`ApplyContext.fresh`, issue #85), which also makes it
  read all of DATA (19.5 GB). `tools/dev_bench.py` hashes every file of
  the MS, and `rang-core lightcurve` and `--column` default to
  CORRECTED_DATA when the column exists, so the column stays (section 2).
- The secondary's four scans are consecutive rows of dev-cal (222,642 to
  339,821 of 558,558): 40 % of the apply's rows come before the first of
  them and 39 % after the last.

## 2. The change (`python/rang/cal_chain.py`, `applycal.py`, `core_flag.py`)

Python only; no Rust.

- `applycal.applycal(..., tap=)`: `tap(start, out, flag)` is called on the
  writing thread with each chunk's output column and FLAG just before they
  are written. It changes nothing in the apply. `pass_rows=`: the rows of
  the pass's chunks when they are not the session's `chunk_rows` (added
  after the timing runs, 2026-12-14, post hoc: see section 3, "After the
  timing runs").
- `cal_chain.FlagAhead`: the A step makes one, gives its `tap` to
  `applycal` and the object to `flag_corrected`. It copies the rows of each
  flag group (field, data description, scan; `flag_corrected`'s own
  grouping, now one function, `_flag_groups`) out of the chunks and, when a
  group's last row has come, starts that group's `core_flag.flag_rows` call
  on a worker thread (the core releases the GIL), with the arguments
  `flag_corrected` gives it (`_flag_call`, used by both). `applycal` goes on
  reading, correcting and writing meanwhile. `flag_corrected` then takes
  each group's FLAG (as `applycal` wrote it) and flags from the object
  instead of reading CORRECTED_DATA and FLAG back and flagging, and writes
  FLAG in its own session, in the same order, with the same summary.
- **CORRECTED_DATA is still written, every row of it, in the same order.**
  The column `applycal` adds is the whole MS's (558,558 rows, 18.9 GB:
  DATA's values in the rows it does not correct), `tools/dev_bench.py`
  hashes every file of the MS, and later commands take the column as their
  default when it exists (`rang-core lightcurve`, `--column`), so leaving
  it out would be a change of output. What goes is the read-back (2.9 s)
  and the wait: the flagger no longer starts after the last write.
- The values the flagger gets are the arrays `applycal` writes: the output
  column as complex64 and FLAG as bool, which is what a read of the column
  returns. A group whose rows did not all pass through `tap`, passed twice,
  or passed again after its call started is not used: `flag_corrected`
  reads and flags it as before.
- The flags the flagger finds are held packed (a bit per row and channel:
  the Tricolour port gives every correlation of a channel the same flag;
  otherwise as they are) with the sha256 of the FLAG the call was given.
  `flag_corrected` reads FLAG of the group as before and takes the held
  flags only when its sha256 is that one; else it reads the column and
  flags as before.
- Memory. A group being collected or in the flagger counts as the flag
  stage's 32 bytes a cell (`core_chunks.CELL_BYTES`), a finished one as its
  packed flags. Under a memory limit the largest group in the flagger, the
  packed flags of all groups and one apply chunk share the flag stage's
  allowance (`budget.rows("flag")` rows), so the A step's apply chunks get
  smaller: on dev-cal (8 GB: 59,734 rows of the flag stage) 15,161 rows
  instead of 29,867 beside one scan of 29,295 rows. `tap` waits for the
  running call before it collects the next group. When less than a quarter
  of the apply's chunk would be left, or a group has more rows than the
  flag stage holds (it is flagged in baseline blocks), the step runs as on
  main.
- Profile (`core_profile`): the worker threads run the untimed call
  (`core_flag.flag_rows_untimed`); the step's `solve` seconds are the time
  the step's own thread waits for a call's result (`_flag_wait`), so read,
  solve and write still do not overlap. A step's `seconds` change (they are
  times); its `io` loses the column's read-back and counts more, smaller
  apply chunks.
- `RANG_FLAG_AHEAD=0` gives main's order (apply, read back, flag); in
  `rang.core.ENVIRONMENT` and `docs/cli.md`.

## Decision rule (written before any run of the branch on nash)

Identity (required):

- `tools/dev_bench.py dev-cal` (main's copy), main against itself and the
  branch against main: `differences: []` (the calibrate tables and
  reports, every file of the MS, the flag versions);
- the 210 calibrate table files (`tables.sha`), the MS's FLAG (`flag.sha`),
  every column of the MS's main table (`ms.sha`: names, types, shapes and
  the sha256 of the cells) and the list of the MS's files (`ms.files`)
  equal in all timing runs of both arms;
- the new tests (`tests/test_asec_521.py`, with main's `flag_corrected`
  kept in the test as the reference);
- the quick check with unchanged gain-hash and output-hash references.

A piece that breaks any of these is dropped.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal (the run
root's own copy of the fixture and of D's cfg), nash, heavy lock shared 10
slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 runs per arm
interleaved main, branch, branch, main, main, branch (`drive.sh`), wall =
`/usr/bin/time -v` elapsed. Cut timings on a shared host. The rule of
`research/results/cal-hot-517/`:

- **Faster**: branch mean wall at least 2 % below main's and the arms'
  ranges apart.
- **Slower**: at least 2 % above with ranges apart: not merged.
- **Null**: anything else; recorded as such.

**Expected: Faster, by 20 to 35 s (5 to 9 % of 375 s).** Asec is now
about 54 s of apply, then 107 s of flagging. The flag calls stay 100 s, one
after the other (section 1); what can overlap them is the apply after the
secondary's first scan has been read (about 60 % of its 54 s) and what
goes is the read-back (2.9 s); the apply's first 40 % (about 20 s) comes
before any row of the secondary. Under the 8 GB limit one scan is in flight
at a time, so `tap` holds the apply until the scan before is flagged: Asec
about 22 s + 4 x 27 s + the FLAG session, 130 to 140 s against 163 s. The
gain is capped at 79 s (the parent lane, 127 s against the child lane's
206 s) and cannot reach it: the child lane stays the longer one (about
175 s).

Also reported, not deciding: the steps' seconds, user + sys CPU, peak RSS
(the branch holds a scan beside the apply: expected higher), the functions'
seconds in a profiled run of each arm, and one run of main with glibc's
malloc environment variables (section 4).

## 3. Result

Arms: main a2abba07 (`venv-main`, release wheel built on nash in 384.0 s)
and the branch at 9a3198ce (`venv-branch`: main's wheel with the branch's
`python/rang/*.py` copied over it; the branch changes no Rust;
`overlay.sha`; the commit reached nash as a git bundle, before the push).
All runs on nash, 2026-12-14 06:54 to 09:09 (nash's clock; the two malloc
runs of section 4 to 09:31), shared 10
slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`. Other sessions'
jobs held the lock beside several runs (`time/*/lock-after.txt`: cargo
tests and builds booked at 4 to 10 slots, using 1 to 5 cores); the
1-minute load before the runs was 3.0 to 6.2 (`times.tsv`). Every run's
exit code is 0.

### Identity: holds

- `dev_bench dev-cal` (main's `tools/dev_bench.py`): main-2 against main-1
  `0 differences`, branch-1 against main-1 `0 differences` (`bench/`):
  the calibrate tables and reports, every file of the MS (CORRECTED_DATA's
  storage file too, written in chunks of 15,161 rows instead of 29,867)
  and the flag versions.
- The 210 calibrate table files (`tables.sha`), FLAG (`flag.sha`,
  ba130863..., cal-hot-517's), every column of the MS's main table
  (`ms.sha`: 24 columns, names, types, shapes and the sha256 of the cells;
  CORRECTED_DATA 0939e8b0...) and the list of the MS's files (`ms.files`)
  are equal in all eight calibrate runs (3 + 3 timed, the two profiled).
  **No column is missing or added and no byte of one differs.**
- The branch's path ran: the profiled branch run's child process counts 4
  `flag_rows_untimed` calls, 4 `FlagAhead.take` and no `flag_rows` or
  CORRECTED_DATA read-back in Asec (`time/branch-prof/prof.*.json`).
- Tests (`tests/test_asec_521.py`, 18), with main's `flag_corrected` copied
  into the test as the reference, on an MS of eight scans with RFI:
  - the A step by main's functions, by the branch's without a `FlagAhead`
    and with one: summaries, every column, every file of the MS (subtables
    too) and of its flag versions (the journal apart) equal,
    for apply chunks of 7, 11, 50, 64 rows and the default, 1 and 3 worker
    threads, one and two fields, a scan selection, a selection without
    rows, and memory allowances that hold one group (with waits), cut the
    apply's chunks (7 -> 2 rows), hold none, and split a group into
    baseline blocks;
  - two calls in the flagger at once (a barrier both must reach) on worker
    threads, with the step's profile still adding up;
  - a chunk that never reaches `tap`, reaches it twice, or comes again
    after the call started: that group is read back, the result is main's;
  - FLAG changed between the apply and the flagger's write: the sha256
    differs, the group is read back and flagged again, as on main;
  - flags that differ between correlations: held unpacked, equal to main;
  - a failing flag call fails the step; the held bytes stay under the
    allowance;
  - `cal_chain.run` with `RANG_FLAG_AHEAD` 0 and 1, the secondary block in
    this process and in the child (issue #82): tables, step records, FLAG
    writes, columns and files equal; the four scans came from the chunks.
- Quick check on glacier (`check_all.py --quick` inside `heavy_lock.py run
  --slots 4 --mem 12`, PowerShell): PASS in 1,629 s at 9a3198ce (cold
  venv; Linux leg 87 s; Rust 456 core tests, pytest 2,794 passed / 174
  skipped / 1 xfailed, gain-hash gate PASS from the archive, output-hash
  gate PASS, `win32-amd64`, reference 079b840a) and PASS in 585 s at
  d8ad0156 (origin/main 1f95292b merged in; pytest 2,797 passed; both
  gates PASS), and PASS in 2,094 s at a9e13fd8 (the final code with `pass_rows`,
  origin/main 879c179c merged in; Rust 457 core tests, pytest 2,815
  passed / 174 skipped / 1 xfailed; both gates PASS). No reference
  changed. CI `tests` and `docs` green on d05b5db1 and on f99d31db (the
  final code).

### After the timing runs (post hoc, 2026-12-14)

The timed code (9a3198ce) gave `applycal` the cut chunk size as its
`chunk_rows`, which is also the size its write-back session saves the
stage's flag backup in when the A step is the stage's first writer. A
test added after the runs (`same_ms` now compares the flag versions and
the subtables) showed that backup's storage file (`table.f1`) with another
header byte when the chunks were cut (35 rows of the flag stage, chunks 7
-> 2): the flags in it equal, the file not. On dev-cal the backup is saved
before Asec, so the runs above could not show it. Fixed in c062d412: the
session keeps the `chunk_rows` it was given and only the pass's chunks are
cut (`pass_rows`). On dev-cal the two forms do the same work (the same
chunks, the same writes); the 3 + 3 timings are 9a3198ce's and were not
repeated. One more `dev_bench dev-cal` run of c062d412's `python/rang`
against main-1: `0 differences`, 361.7 s (`bench/branch-2`, `overlay.sha`).

### Timing (`time/`, `times-collected.tsv`; cut timings, nash)

| run | wall s | user s | sys s | peak RSS GB | K | G | B | Gsec | Asec | F | Gpol | Kcross | Xf | Df |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | 380.4 | 1321.3 | 303.9 | 4.48 | 49.0 | 16.8 | 18.0 | 25.0 | 166.8 | 17.1 | 67.9 | 16.2 | 14.1 | 31.5 |
| main-2 | 385.8 | 1317.7 | 301.4 | 4.48 | 49.2 | 16.2 | 17.4 | 26.1 | 165.1 | 17.6 | 67.8 | 14.2 | 14.0 | 31.8 |
| main-3 | 381.7 | 1324.4 | 302.7 | 4.48 | 49.1 | 16.7 | 18.1 | 26.1 | 166.0 | 17.2 | 68.2 | 13.7 | 13.8 | 31.7 |
| branch-1 | 361.5 | 1327.5 | 300.3 | 3.49 | 47.2 | 16.2 | 17.6 | 24.8 | 151.7 | 17.5 | 66.4 | 14.6 | 13.9 | 31.1 |
| branch-2 | 363.4 | 1324.3 | 301.0 | 3.49 | 47.0 | 16.8 | 17.9 | 24.9 | 152.2 | 16.9 | 65.1 | 13.8 | 13.9 | 31.5 |
| branch-3 | 360.5 | 1322.4 | 297.2 | 3.49 | 46.7 | 16.2 | 17.5 | 25.1 | 149.9 | 17.3 | 65.7 | 13.9 | 13.7 | 31.3 |
| mean main | 382.6 | 1321.1 | 302.7 | 4.48 | 49.1 | 16.6 | 17.8 | 25.7 | 166.0 | 17.3 | 68.0 | 14.7 | 14.0 | 31.7 |
| mean branch | 361.8 | 1324.7 | 299.5 | 3.49 | 47.0 | 16.4 | 17.7 | 24.9 | 151.3 | 17.2 | 65.7 | 14.1 | 13.8 | 31.3 |
| branch / main | -5.4 % | +0.3 % | -1.1 % | -22 % | -4.3 % | -1.0 % | -0.9 % | -3.1 % | -8.9 % | -0.4 % | -3.3 % | -4.1 % | -1.0 % | -1.2 % |
| main-prof (timers) | 385.7 | 1326.1 | 301.4 | 4.48 | 50.6 | 16.8 | 17.8 | 25.0 | 168.3 | 17.4 | 67.4 | 14.0 | 13.8 | 31.9 |
| branch-prof (timers) | 360.3 | 1321.2 | 299.4 | 3.53 | 48.3 | 16.6 | 17.6 | 24.8 | 149.7 | 16.9 | 66.4 | 14.6 | 14.0 | 31.3 |

Wall is `/usr/bin/time`'s elapsed; peak RSS is its "maximum resident set size",
the largest single process (the parent or the child of issue #82), not
their sum. `dev_bench` (one run per arm after the
timing runs): 375.0 and 373.9 s (main twice) -> 361.8 s; CPU 1,613.7 /
1,608.3 -> 1,623.7 s.

Asec in the profiled runs (`time/*-prof/prof.*.json`, child process;
seconds):

| | main | branch |
| --- | ---: | ---: |
| step total | 168.3 | 149.7 |
| `applycal` | 59.8 | 138.2, of which 75 waiting in `tap` for the scan before (3 waits) |
| its CORRECTED_DATA and FLAG writes | 32.0 | 31.0 |
| its reads (DATA, FLAG) | 14.7 | 14.7 |
| its `_compute_chunk` | 10.0 | 9.2 |
| `flag_corrected` | 108.4 | 11.0, of which 5.6 waiting for the last scan |
| the four flag calls | 101.0 | 99.4, on the worker thread |
| read-back of CORRECTED_DATA and FLAG | 2.9 | 0.4 (FLAG only) |
| apply chunks | 19 of 29,867 rows | 37 of 15,161 rows |

### Verdict

- **By the frozen rule: Faster.** 382.6 -> 361.8 s (-20.8 s, -5.4 %);
  slowest branch run 363.4 s, fastest main run 380.4 s; the two profiled
  runs agree (385.7 and 360.3 s). User + sys 1,623.8 -> 1,624.2 s: the
  same work, in less wall time.
- At the low end of the 20 to 35 s expected, and Asec itself fell by
  14.7 s (166.0 -> 151.3 s), not by the 25 to 30 s expected: while the
  first three scans are flagged the apply waits in `tap` (75 s) with the
  rows after the secondary still to do, and that rest (about 30 s, from
  the step's total less the waits and the part before the secondary; not
  timed on its own) is longer than the one flag call (25 s) beside it. The rest of the wall gain is K (-2.1 s) and the parent lane's
  steps, a few tenths each, on a host other sessions were using: not shown
  to be the branch's.
- **The 26 s write of CORRECTED_DATA is still there** (31 to 32 s in both
  arms): the column must stay (section 1). What went is the read-back
  (2.9 -> 0.4 s) and the flagger's wait for the end of the apply.
- **The four scans at once: null** (section 1).
- Peak RSS fell, 4.48 -> 3.49 GB, with the A step's apply chunks at half
  the size (which part of the stage held main's peak was not measured).
- The child lane (Gsec, Asec, F: 193 s) is still the longer one (the
  parent lane 125 s), so Asec still sets calibrate's wall time, by 68 s.
- A cut timing on one shared host (nash, 8 threads, dev-cal: 558,558 rows
  x 1,024 channels, D's configuration). Not a full-size figure.

### What differs from main, all of it

- MS, tables, flag versions, reports' results: nothing.
- The A step's `applycal` chunks: 15,161 rows instead of 29,867 under the
  default 8 GB limit (same bytes written, in more writes).
- The A step's record in `summary.json`: `seconds` (times; `solve` is now
  the time the step's thread waits for a flag call, 80 s against 101 s,
  not the calls' own 99 s) and `io` (reads 231 -> 326, read bytes 19.5 ->
  15.0 GB, writes 27 -> 46). `dev_bench` leaves both out of its hashes.
- Memory: a scan's rows are held beside an apply chunk (counted under the
  memory limit, section 2); peak RSS lower on dev-cal.
- A new environment variable, `RANG_FLAG_AHEAD` (`0`: main's order).

## 4. The other leads of cal-hot-517

### glibc malloc: -76 s on main in one run, not shipped

`malloc.sh`: one calibrate run of each arm with
`MALLOC_MMAP_MAX_=0 MALLOC_TRIM_THRESHOLD_=68719476736` (and the same as
`GLIBC_TUNABLES`; glibc 2.39): no `mmap` for large blocks and no trimming
of the heap, so the block-sized arrays reuse mapped pages instead of
faulting fresh ones in on every allocation. Environment only, no code.
Tables, FLAG, all columns and the file list equal to every other run.

| run | wall s | user s | sys s | minor faults | peak RSS GB | K | G | B | Gsec | Asec | F | Gpol | Df |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main, mean of 3 | 382.6 | 1321.1 | 302.7 | 85.6 M | 4.48 | 49.1 | 16.6 | 17.8 | 25.7 | 166.0 | 17.3 | 68.0 | 31.7 |
| main-malloc | 306.6 | 1293.3 | 149.4 | 30.1 M | 6.29 | 42.1 | 11.4 | 11.8 | 17.1 | 149.5 | 9.7 | 44.6 | 24.7 |
| branch, mean of 3 | 361.8 | 1324.7 | 299.5 | 86.9 M | 3.49 | 47.0 | 16.4 | 17.7 | 24.9 | 151.3 | 17.2 | 65.7 | 31.3 |
| branch-malloc | 307.7 | 1312.1 | 158.9 | 33.9 M | 4.67 | 44.5 | 11.7 | 11.8 | 19.4 | 144.5 | 9.5 | 47.7 | 23.4 |

- **The lead holds: main 382.6 -> 306.6 s (-76 s, -20 %), system time
  303 -> 149 s, minor faults 86 M -> 30 M.** One run per arm, a cut timing
  on a shared host; outside the frozen rule, so no verdict.
- **With these settings the two arms are equal in one run each (306.6 and
  307.7 s):** main's Asec falls to 149.5 s by itself (its apply is faster)
  and the branch's to 144.5 s. This branch's gain is measured with glibc's
  defaults only; whether it survives the malloc settings is not shown.
- The cost is memory: peak RSS 4.48 -> 6.29 GB on main (3.49 -> 4.67 GB
  on the branch), against the 8 GB limit that plans the chunks; that is
  the larger of the two processes, so the stage's total is not shown.
- Not shipped here: a default would be a `mallopt` call at the start of
  every stage on glibc (the variables only act at process start), with a
  resident set the memory limit's constants (`core_chunks`) were not
  fitted to, on calibrate only so far and for one run. A user can set the
  two variables today.

### The apply kernel's set-up: not tried

`cal_apply.apply` is 2.5 to 2.7 s of Asec (4.3 s with `_correct`), and
43.7 s over the nine solve steps (cal-hot-517). The set-up named there
(`Table::new` per call, a `Vec` of offsets per row) is in
`core/src/cal/apply.rs`: Rust, so a profile of the kernel and a wheel per
arm, for at most 2.7 s of Asec. Not cheap, not tried.

### K's `np.ones`: not tried

The unit weights of K (`cal_gain._weights_rows`, 3.0 s) are an array of
ones per block. Read from the code, not measured: a broadcast view of one
1.0 costs nothing to make, but `cal_chunks.accumulate` hands the weights
to the core as `np.ascontiguousarray(weights)`, which would write the same
array of ones there, so a gain would need a kernel that takes the weights
per row (or a scalar): Rust in the solve path.

### Asec after this branch

- The flag calls: 100 s, one after the other at 8 threads. Only a faster
  flagger shortens them (`firstpass_UHF.yaml`'s two `sum_threshold`
  passes).
- The apply waits 75 s in `tap` while it still has about 30 s of rows
  after the secondary to do. Letting it do those chunks first (an order
  of chunks that follows the flagger) would save up to about 15 s more;
  it changes the order of the writes to the MS, which must then be shown
  to leave every file's bytes alone. Not tried.
- The CORRECTED_DATA write (31 s) can only go if the A step stops adding
  the column: an output change (the column is the default input of
  `lightcurve` and `--column`, and holds the secondary's partly
  calibrated rows until the apply stage), for the owner to decide.

### Receipts

`times-collected.tsv` (`collect.py`), `times.tsv` (the driver's, with lock
waits, exit codes and load), `time/<arm>-<n>/` (`time.txt`, `tables.sha`,
`flag.sha`, `ms.sha`, `ms.files`, `lock-after.txt`, the calibrate
`summary.json`; `prof.<pid>.json` for the profiled runs: the lower pid is
the parent), `bench/` (three `bench.json` and `dev_bench`'s lines),
`cfg/dev-cal.yaml`, `overlay.sha`, `micro.log` (the 8- and 4-thread runs;
a first start on field 1 and the 1-thread run were stopped), `drive.log`,
`malloc.log`, `setup.log` (the build), `nash.sh`, `drive.sh`, `malloc.sh`,
`micro.sh`, `micro521.py`, `mscols.py`, `prof521/` (with cal-hot-517's
`prof517.py` beside it on nash). The run root on nash
(`~/rang-data/outputs/20261214-asec-521`) is removed.

## For the coordinator

- Ready to merge on ordinary checks (no result changes, references
  unchanged; Python only). The full local check was not run by this
  session. Timed code: 9a3198ce's `python/rang`; c062d412 changes how the
  cut chunk size reaches `applycal` (section 3, post hoc; identity run
  again, not timed again); the other later commits change tests, scripts
  and notes only. origin/main 879c179c is merged in: of
  `python/rang`, `core/` and `src/` it changes `core/src/cal/parang.rs`
  (parang-483) and `core/src/ms.rs`, `ms_write.rs` (ms-reader-514), which
  are in neither timed arm (both are main a2abba07's wheel).
- The gain is 20.8 s (-5.4 %), a third of what the issue hoped for: the
  flag scans do not parallelise (null) and the column's write stays.
- **The malloc lead is the larger one: -76 s (-20 %) on main in one run,
  for 1.8 GB more resident memory.** It wants its own issue (kind: speed,
  area: calibration; a `mallopt` at stage start on glibc, the memory
  constants refitted, 3 + 3 runs, the other stages checked), and it may
  absorb most of this branch's gain (one run each: 306.6 against 307.7 s).
- Other issues this leaves (kind: speed, area: calibration): the order of
  the A step's apply chunks (up to about 15 s); whether the A step must
  add CORRECTED_DATA at all (31 s; an output change, owner's decision);
  the apply kernel's set-up; unit weights without an array of
  ones (needs a kernel change).
- `FLAG_AHEAD_WORKERS` is 1 because a flag call uses all the core's
  threads; more workers are supported and tested, and are bounded by the
  memory limit.
