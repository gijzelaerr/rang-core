# Apply every target group in one pass (#441): passes, identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
the gates, and timings on small cuts. Branch `apply-one-pass`, code commit
6715d333; main fb8aa11e. Host nash, shared, 8 slots and `--threads 8` per
arm, nice 19 / ionice -c3, one arm at a time but other jobs on the host
(load 6-19). These are **cut timings**, not full-size ones.

## Passes over the MS (the profiling shim `rang-core-prof`)

`rang-core-prof` is `rang-core` with each `applycal` / `applycal_groups`
call timed through `rang.core_profile` (read, write, the rest), and with the
kernel `cal_apply.apply` and the P angle-table scan `_field_angles` timed.
It records the chunks each call visits and what they gave
(`runs/<arm>/<arm>.passes.jsonl`, rows with `"stage": "apply"`). It changes
no result: the identity arms below ran through it.

| fixture | main | branch |
| --- | --- | --- |
| dev-smoke (3 chunks) | 2 `applycal` passes: group 1 (J1609+2641, ILTJ153010; 207,018 rows) visits 3 chunks, 46.6 s; group 2 (J1939-6342, J1331+3030; 91,791 rows) 1 chunk with rows, 14.5 s | 1 `applycal_groups` pass, 3 chunks, 34.9 s (read 6.5, write 10.0, the rest 18.4 s: kernel 3.4 and Python; the P scan took 6.0 s of the total, its reads counted as read) |
| dev-cal, `--stages calibrate apply` (19 chunks) | group 1 (J1609+2641; 117,180 rows) 5 chunks with rows, 59.9 s; group 2 (J1939-6342, J1331+3030; 441,378 rows) 16 chunks, 183.8 s; 26.8 GB read, 22.8 GB written | 1 pass, 19 chunks, 223.7 s; 20.6 GB read, 20.6 GB written |

dev-cal has no target rows, so its arms apply D's two targets with the
target field dropped from the first (`dev-cal-targets.json`, passed by
`arm.sh` as `--set apply.targets=...` to both arms). Its CORRECTED_DATA
already exists after calibrate, so there is no DATA copy to save there: the
gain is the chunks both groups share and the second metadata scan.

## Identity

- dev-smoke: `0 differences` in both rounds (`runs/smoke-b1`, `runs/smoke-b2`
  against `smoke-m1`, `smoke-m2`): every stage's files and the MS after
  every stage. Both arms ran from one worktree and venv (editable install,
  Python-only change), the commit switched between them (`round2.sh`), so
  interpreter paths in the summaries are the same.
- dev-cal `--stages calibrate apply`: `0 differences` in both rounds
  (`runs/cal-b1`, `runs/cal-b2`).
- `data.processes: 4` on dev-smoke (`p4.sh`: plain `rang-core`, since spawn
  workers cannot import the shim; `runs/smoke-p4-m`, `runs/smoke-p4-b`): one
  difference, `apply/summary.json`, and in it only
  `chunking.tasks["apply-casa"]` 28 -> 14 (one task per chunk, not per chunk
  per group). Every MS file after every stage and every other file is equal.
  Apply stage 35.9 -> 32.8 s, 229 % and 242 % CPU.
- Quick check on 6715d333: gain-hash gate PASS, output-hash gate PASS. A1 small
  (the output-hash gate's chain) has two CASA target groups, so the gate
  runs the one-pass path.

## Cut timings (apply stage wall, s; `runs/<arm>/bench.json`)

| fixture | main r1 / r2 | branch r1 / r2 | peak RSS main / branch |
| --- | --- | --- | --- |
| dev-smoke | 74.4 / 54.1 | 45.7 / 45.4 | 4.89 / 4.91 GB |
| dev-cal (apply after calibrate) | 292.6 / 286.5 | 272.8 / 273.9 | 5.02 / 5.03 GB |

CPU over wall in apply (`apply.time`): dev-smoke 98 % (main) and 138 %
(branch); dev-cal 155 % and 161 %.

## Why apply runs at about 1.2 cores (filed as #450)

With `data.processes: 1` (the default) each row chunk runs strictly in
turn on the main thread: read DATA and FLAG, the per-group numpy work
(selection, DATA copy, P rotation, `spread_flags`, scatter), the Rust kernel,
then the write. `apply-casa` is not in `core_tasks.SPLIT`, so the inline
overlap #174 gave the flag stage does not apply. Only `cal_apply.apply` is
threaded, and it is 10-14 % of the pass (3.4 of 34.9 s on dev-smoke, 30.2
of 223.7 s on dev-cal). The rest is single-threaded: read 19-22 %, write
29-30 %, Python 35-43 %; the P angle scan alone is 4-17 % of the pass.

## Files

`rang-core-prof` (the shim), `arm.sh` (one arm), `round2.sh` (the
interleaved arms), `dev-cal-targets.json`, `runs/` (bench.json, apply.time,
passes.jsonl and notes per arm). The run root on nash
(`~/rang-data/outputs/20261209-apply-one-pass`) has been removed.
