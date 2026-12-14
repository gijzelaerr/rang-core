# asec-521: the A step's flagger beside its apply

Branch `asec-521` from main a2abba07, 2026-12-14, hosts nash (measurements)
and glacier (tests). Issue #521, from the leads of
`research/results/cal-hot-517/README.md` section 4: on dev-cal Asec (the
secondary's apply and flag, 163 s) sets `rang-core calibrate`'s wall time
after #517; its `core_flag.flag_rows` calls take 99.6 s (four scans, one
after the other) and its `applycal` 54 s, of which 26.4 s write
CORRECTED_DATA, which the flagger then reads back. An engineering change
that must not alter results: bit-identity, a cut timing, no claim.

Status: implemented, identity tested on glacier; **not yet timed**. The
decision rule below is committed before any run of the branch on nash.

## 1. What was measured first (main a2abba07, nash)

- **The flag calls already use the threads they have; four scans at once
  gain nothing.** `micro521.py` (the secondary's four scans of dev-cal,
  field 2, 29,295 rows x 1,024 channels each, uncorrected DATA, the UHF
  strategy, `RAYON_NUM_THREADS=8`, shared 10 slots, `micro.log`): the four
  `core_flag.flag_rows` calls one after the other 100.7 and 101.4 s wall,
  787 and 791 s CPU (7.8 cores of 8); the four calls at once on four
  Python threads 99.2 and 99.7 s, 787 and 789 s CPU (7.9 cores), the same
  flags. The core's passes are rayon loops over the baselines on one pool,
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
  are written. It changes nothing in the apply.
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
