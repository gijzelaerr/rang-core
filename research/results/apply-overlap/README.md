# Overlap the CASA apply's I/O with its correction (#450): identity and cut timings

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `apply-overlap`, code commit fbe414d3, on
`apply-one-pass` 59d13e76 (#441, merged into main as fc26816a; the base arm). Host nash,
shared, 8 slots and `--threads 8` per arm, nice 19 / ionice -c3, plain
`rang-core` (no profiling shim: a profile forces the serial loop). Two lanes
ran at once (dev-smoke and dev-cal, 8 slots each) with other jobs on the host
(load 4-22). These are **cut timings**, not full-size ones.

## What changed

1. **Overlap.** `applycal._apply_chunk` is now `_read_chunk` (every MS read),
   `_compute_chunk` (selection, DATA copy, the Rust kernel, P, flags, weights;
   reads no MS) and `_keep_old` (old values of rows a table does not cover,
   read on the MS's thread just before the write). With one process the
   chunks run through `core_tasks.overlapped`, the loop of #174's flag
   overlap pulled out of `_map_overlapped`: chunk i is corrected on one
   worker thread while the MS's thread writes chunk i-1 and reads chunk
   i+1. The loop is serial when `Executor.overlap` is off, for one chunk, or
   with a `core_profile` open. Worker processes (processes > 1) run
   `_apply_chunk` as before. At most three chunks are held.
2. **P's angles.** The 6 s "angle scan" of #441's profile was not the scan.
   The metadata reads are 0.09 s on dev-smoke (298,809 rows). The time was
   `cal_pol.angle_table_at`, which ran one astropy apparent-place transform
   per antenna (63 per field), and those are antenna-independent.
   `_casa_sky` now computes that part once per field and `_casa_at` does the
   per-antenna arithmetic on the same arrays in the same order, so every
   angle keeps its bits. Measured (`angles2.py`, `angles2.log`, old
   `cal_pol.py` vs new, same venv): dev-smoke 4 fields 5.11 -> 0.14 s,
   dev-cal 3 fields 6.95 -> 0.16 s, with the SHA-256 of every field's table
   equal. The scan stays, because the process-pool specs carry the tables
   before the pass. Per-chunk angle tables are bitwise equal to the
   whole-field table too (`angles.py`, subsets of 1, half and every third
   time, all 4 dev-smoke fields), but with the scan at 0.09 s they buy
   nothing. Calibrate's P solves (Gpol, Kcross, Xf, Df) use the same
   function.
3. **Numpy work into Rust (optional): not done.** Derived, not measured
   (a profile forces the serial loop, so no branch arm splits the time): in
   #441's serial profile of dev-smoke's pass, read 6.5 + write 10.0 s = 16.5 s
   on the MS's thread against Python 18.4 - 6.0 (P's angles) + kernel 3.4 =
   15.8 s of compute. With the two overlapped, the MS's thread's I/O is the
   longer side, so moving the numpy into the kernel would shorten a step
   that is mostly hidden already. The measured pass (31 s stage) is above
   that bound, which leaves GIL contention between the threads as a
   candidate for the next step.
   Measured since (`research/results/apply-rust-chunk/README.md`): no GIL
   contention; the loop is at its 3-chunk pipeline bound, and step 2 was
   not built.

## Identity

| fixture, processes | rounds | `differences` |
| --- | --- | --- |
| dev-smoke, 1 | 2 (`smoke-m1`/`b1`, `m2`/`b2`) | `image/summary.json`, `selfcal/summary.json` only: the interpreter path (`apply-overlap-main/.venv` vs `apply-overlap/.venv`). With the main arm's worktree path written as the branch's, both are equal (`recheck.py`, `recheck.log`): `[]` |
| dev-smoke, 4 | 1 (`smoke-p4-m`/`b`) | the same two summaries, the same cause; `[]` after the path swap |
| dev-cal `--stages calibrate apply`, 1 | 2 (`cal-m1`/`b1`, `m2`/`b2`) | `[]` |
| dev-cal `--stages calibrate apply`, 4 | 1 (`cal-p4-m`/`b`, `data.memory_limit_gb=24`) | `[]` |

Every MS file after every stage, every table and image, and `apply/summary.json`
are equal. The arms ran from two worktrees, `apply-overlap-main` at
59d13e76 and `apply-overlap` at fbe414d3. The extension `.so` was built once at 59d13e76 and
copied, with the venv, into the base arm's worktree. The Rust is unchanged
between the commits, and `rang_commit` in each `bench.json` names the
checkout each arm's Python ran from. That copy explains the interpreter
path in the summaries. dev-cal apply targets gcal | fcal+xcal
(`dev-cal-targets.json`, as in #441). The first p4 dev-cal arms were refused
before writing: calibrate's preflight needs 2.2 GiB per solution interval,
above 8 GB / 4 processes (`runs/cal-p4-*.refused.notes`). They were rerun
with `data.memory_limit_gb=24` in both arms.

Unit tests (`tests/test_apply_overlap.py`; nash, with the apply, groups,
fresh, c4b, cal_pol, c6w, chunk-task, reweight and p9 files: 80 passed)
cover the following. The overlapped apply equals `overlap=False` byte for
byte (summaries and CORRECTED_DATA, FLAG, FLAG_ROW, WEIGHT,
WEIGHT_SPECTRUM) on a new and an existing column, with part and all of the
rows selected, with an uncovered table (the `_keep_old` path, asserted
hit), with calwt, P and two groups. The overlapped loop is asserted to run.
`overlapped` reads on the caller's thread, runs kernels on one other thread
and raises a failed read or kernel in its turn. The angle table equals the
per-antenna `parallactic_angle` bit for bit. ruff check and format pass.

## Cut timings (apply stage; wall s, CPU over wall, peak RSS GiB; `runs/<arm>/apply.time`, `bench.json`)

| fixture, processes | base 59d13e76 r1 / r2 | branch fbe414d3 r1 / r2 |
| --- | --- | --- |
| dev-smoke, 1 | 42.8 / 43.9 s; 142 / 140 %; 4.55 / 4.55 | 31.1 / 31.7 s; 190 / 184 %; 4.86 / 4.66 |
| dev-smoke, 4 | 30.4 s; 254 %; 1.58 | 25.5 s; 290 %; 1.27 |
| dev-cal (after calibrate), 1 | 272.3 / 266.6 s; 157 / 159 %; 4.68 / 4.68 | 172.0 / 207.7 s; 246 / 201 %; 5.23 / 5.21 |
| dev-cal (after calibrate), 4 | 172.6 s; 309 %; 4.66 | 162.7 s; 338 %; 5.41 |

With one process, apply takes 27 % less wall on dev-smoke (about 11 s, of
which about 5 s is P's angles) and 22-37 % less on dev-cal. Cores rise from
1.4-1.6 to 1.8-2.5. Peak RSS rises by up to 0.55 GiB (up to three chunks in
flight). dev-cal's r2 branch arm (207.7 s) ran while the host's load was
about 20. Calibrate stage (dev-cal, the same arms): 1000.9 / 958.2 vs
974.2 / 947.1 s (p1), 1043.9 vs 1071.2 s (p4), within host noise. Its P
solves' angle tables are now about 7 s cheaper, which is under the noise on
these arms.

## Files

`arm.sh` (one arm), `lane-smoke.sh`, `lane-cal.sh`, `lane-cal-p4.sh` (the
interleaved arms), `recheck.py` and `recheck.log` (typed from the run's output; the nash copy is gone), `angles.py`,
`angles-smoke.log`, `angles2.py`, `angles2.log`, `dev-cal-targets.json` and
`runs/` (bench.json, apply.time, calibrate.time and notes per arm). The run
root on nash (`~/rang-data/outputs/20261210-apply-overlap`) and both nash
worktrees have been removed.

## Merge with main (2026-12-10)

Merged with main c85a3717 (after #441, #448, #435, #440 and #446). Only
`CHANGELOG.md` and `research/tool-timings.md` conflicted (both sides kept).
The arms above were not rerun: 59d13e76 is an ancestor of main, and main has
not changed `applycal.py`, `cal_pol.py` or `core_tasks.py` since it; the
merged tree's copies of those files and of `tests/test_apply_overlap.py` are
byte-equal to fbe414d3. Main's one change on the apply path, #446's
`cal_apply.py`, adds the `nearestvalid` code to `INTERP` and the parser's
message (no shared state, default `linear` unchanged). Identity stands as
measured: dev-cal `differences: []`; dev-smoke equal but for the
interpreter path in two summaries, `[]` after the path swap.
