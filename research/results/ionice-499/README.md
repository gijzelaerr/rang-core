# `ionice -c3` against `ionice -c2 -n7` for timing runs on nash (#499): null for the pipeline stages; the class matters only for direct I/O

Issue #499, from #494 (`../dev-bench-iowait-494/README.md`): dev_bench stages
on nash ran 11-20 s slow at equal CPU with a matching I/O wait. Hypothesis:
our jobs run `ionice -c3` (idle class) on one rotational device under
mq-deadline, so their requests wait behind other users' best-effort I/O;
`ionice -c2 -n7` (best-effort, lowest level) for timing arms would remove the
stall. The owner approved the test on 2026-12-11, for timing runs on nash only.

Measured 2026-12-12 on nash (shared, 36 cores), exclusive heavy-lock holds,
every arm at nice 19, load 2-6, other users' CPU 7-57 % of one core. Build:
origin/main 5ce1c21f (`v0.6.0-466-g5ce1c21f`, venv 409 s). Cut timings, not a
claim about results.

**Outcome: null. No rule, doc or tool change is proposed.** `-c2 -n7` does
what the scheduler says for I/O a task submits itself (a direct write beside a
best-effort writer: 4.1x faster), but the dev-smoke stages do buffered writes
and read from the page cache, so the class of the job hardly reaches the disk:
1.3 s of 111 s on calibrate under natural load, and the I/O wait under a
saturating writer stays (14 s against 16-19 s). The nash rule
(`nice -n 19 ionice -c3` for every job) stands.

## 1. Protocol

Arms: **c3** = `nice -n 19 ionice -c3`, **c2** = `nice -n 19 ionice -c2 -n7`,
interleaved c3 c2 (X2: c2 c3). `runs/driver.sh`; inputs copied into the task's
own run root by `runs/prep.sh` (`dev-smoke` fixture 3.6 GB, D's
`uhf-dev.yaml`, strategy and lsm catalogue); `runs/summary.py` makes the
tables from the receipts (`runs/summary.txt`).

- **P, probes**: 2 GB `dd oflag=direct` write, then `iflag=direct` read of
  it, 3 per arm quiet and 3 per arm beside the competitor.
- **Q, pipeline, natural load**: `tools/dev_bench.py dev-smoke --threads 8
  --stages flag calibrate apply`, 3 per arm.
- **W**: meant as Q beside the competitor. **Void as such**: the competitor
  stopped after one 2 GB pass, because it waited for `bench.json`, which
  exists from the first stage on. Kept as 3 more natural-load runs per arm.
- **X (post hoc, same day)**: W done right, the competitor from the start of
  calibrate to the end of the arm, one pair per lock hold. **2 of 3 pairs
  ran**; X3 was cancelled in the queue on the coordinator's word (it would
  have waited about 3 h behind a shared job and blocked the queue).
- **The competitor** stands in for another user's job: `ionice -c2 -n4 dd
  if=/dev/zero bs=4M count=500 oflag=direct` looping over one 2 GB file. Its
  MB/s per pass is the measure of what an arm costs other users. Alone: 914
  MB/s (9 passes).

Per run the driver logs the load average, other users' CPU (`top`, 2 s) and
the host's I/O pressure total; `iostat -dxmt 10 sda` ran throughout
(`runs/iostat-*.log`). Other users' I/O cannot be read per user without root.

## 2. Outputs

`differences: []` against q-c3-1 in all 15 later runs (every file of the run
directory and of the MS copy after each stage): the I/O class changes no byte.

## 3. Pipeline stages

Wall s / CPU s / cgroup I/O wait s. `*`: the tool's note (wait over 2 s and
10 % of the wall).

| run | flag | calibrate | apply | total | load at start | other users' CPU |
| --- | --- | --- | --- | ---: | ---: | ---: |
| q-c3-1 | 79.7 / 567 / 0.0 | 112.4 / 563 / 1.1 | 18.7 / 41 / 0.3 | 284.1 | 2.0 | 8 % |
| q-c2-1 | 78.2 / 561 / 0.0 | 110.2 / 561 / 0.1 | 18.3 / 41 / 0.1 | 279.5 | 2.2 | 8 % |
| q-c3-2 | 81.2 / 579 / 0.1 | 111.1 / 560 / 0.9 | 17.8 / 40 / 0.6 | 282.5 | 2.4 | 8-10 % |
| q-c2-2 | 77.6 / 557 / 0.0 | 110.2 / 562 / 0.1 | 18.0 / 41 / 0.0 | 278.4 | 2.1 | 8-10 % |
| q-c3-3 | 79.4 / 568 / 0.0 | 111.8 / 561 / 1.5 | 18.8 / 40 / 1.2 | 283.3 | 2.0 | 8-10 % |
| q-c2-3 | 78.1 / 560 / 0.0 | 110.4 / 560 / 0.1 | 18.2 / 40 / 0.1 | 278.8 | 2.1 | 8-10 % |
| w-c3-1 | 77.2 / 554 / 0.2 | 110.4 / 560 / 1.3 | 17.6 / 40 / 0.1 | 277.7 | 2.6 | 8-10 % |
| w-c2-1 | 83.3 / 593 / 0.0 | 110.0 / 561 / 0.6 | 18.6 / 41 / 0.1 | 284.7 | 3.0 | 8 % |
| w-c3-2 | 77.2 / 553 / 0.1 | 111.3 / 561 / 2.1 | 17.8 / 40 / 0.1 | 278.3 | 2.3 | 8-10 % |
| w-c2-2 | 81.4 / 577 / 0.0 | 109.4 / 560 / 0.4 | 18.5 / 41 / 0.0 | 281.5 | 2.2 | 8-10 % |
| w-c3-3 | 78.5 / 564 / 0.0 | 111.3 / 559 / 2.0 | 18.9 / 40 / 1.3 | 281.7 | 2.1 | 8-10 % |
| w-c2-3 | 78.7 / 564 / 0.0 | 109.4 / 560 / 0.6 | 18.0 / 40 / 0.1 | 278.0 | 2.3 | 8-10 % |
| x-c3-1 (+competitor) | 82.8 / 591 / 0.0 | 116.0 / 560 / 16.1 * | 18.7 / 41 / 2.8 * | 289.2 | 5.4 | 7 % |
| x-c2-1 (+competitor) | 78.3 / 562 / 0.0 | 114.2 / 561 / 14.2 * | 17.9 / 40 / 2.8 * | 281.9 | 3.3 | 9 % |
| x-c2-2 (+competitor) | 76.8 / 555 / 0.0 | 115.4 / 561 / 14.4 * | 18.1 / 40 / 2.9 * | 282.8 | 1.1 | 28 % |
| x-c3-2 (+competitor) | 79.2 / 569 / 0.0 | 121.2 / 559 / 19.2 * | 19.1 / 41 / 3.7 * | 291.0 | 3.0 | 18 % |

Load (1 min) and other users' CPU (percent of one core) are the start
lines of `runs/driver.log`, which also has each end.

Each stage reads 0.00 GB from disk (the copy is in the page cache) and writes
0.1 (flag), 8.3-8.5 (calibrate) and 2.5 GB (apply), buffered.

| | calibrate wall, median (range) | calibrate I/O wait | apply wall | apply I/O wait |
| --- | --- | --- | --- | --- |
| natural load, c3 (6) | 111.3 (110.4-112.4) | 0.9-2.1 | 18.3 (17.6-18.9) | 0.1-1.3 |
| natural load, c2 (6) | 110.1 (109.4-110.4) | 0.1-0.6 | 18.3 (18.0-18.6) | 0.0-0.1 |
| beside competitor, c3 (2) | 116.0, 121.2 | 16.1, 19.2 | 18.7, 19.1 | 2.8, 3.7 |
| beside competitor, c2 (2) | 114.2, 115.4 | 14.2, 14.4 | 17.9, 18.1 | 2.8, 2.9 |

- **Natural load: no stall in either arm** in 12 runs (largest wait 2.1 s);
  the 11-20 s outliers of #494 did not occur, so this block cannot say
  whether `-c2 -n7` removes them. c2's calibrate is 1.2 s (1.1 %) faster at
  the median, with 0.8-1.5 s less wait, in 6 of 6 pairs; apply is equal.
- **Beside the competitor both arms stall**: calibrate waits 14-19 s and is
  noted in all 4 runs. c2 is 1.8 and 5.8 s faster on calibrate, 0.8 and 1.0 s
  on apply; two pairs, with x-c3-1 starting at load 5.4. `-c2 -n7` does not
  remove the wait.
- The competitor ran at 963-1,023 MB/s (median per pass) beside either arm,
  slowest pass 442-578 MB/s in both: the stages cost it nothing measurable in
  either class.

## 4. Direct-I/O probes

2 GB write, then read, seconds (MB/s).

| probe | c3 write | c2 write | c3 read | c2 read |
| --- | --- | --- | --- | --- |
| quiet 1 | 1.8 (1,127) | 2.7 (755) | 1.9 | 2.5 |
| quiet 2 | 2.3 (851) | 2.1 (971) | 1.6 | 1.8 |
| quiet 3 | **52.3 (38)** | 3.3 (603) | 3.2 | 2.4 |
| beside competitor 1 | 21.8 (92) | 4.6 (431) | 88.9 (23) | 77.8 (26) |
| beside competitor 2 | 18.5 (108) | 5.0 (399) | 228.2 (9) | 160.2 (12) |
| beside competitor 3 | 21.8 (92) | 5.0 (398) | 159.0 (13) | 151.6 (13) |

- **Direct writes: the class works as the issue supposed.** Beside the
  competitor c3 writes at 92-108 MB/s and c2 at 398-431 MB/s (4.1x at the
  medians). The competitor pays for it: 709-869 MB/s during c3's write,
  472-547 MB/s during c2's (one pass each), against 914 alone.
- **One natural stall, in c3**: quiet 3's write took 52.3 s while `sda`
  wrote 680-880 MB/s that was not this task's (`runs/iostat-142537.log`,
  14:26:07-14:26:57 local; our lock was exclusive, so another user's I/O or
  the writeback of an earlier job). The c2 probe right after it took 3.3 s.
  This is the stall of the issue, seen once, on a direct write.
- **Direct reads starve in both classes** beside the direct writer (9-26
  MB/s, 78-228 s for 2 GB): not a matter of the I/O class. Not explained
  here; the device is a PERC H730 virtual disk, whose own queue is below the
  scheduler.

## 5. Why the stages do not follow the probes

The kernel takes a request's class from the task that submits it. A buffered
write is submitted later by the flusher thread, at best-effort, whatever the
writer's class; only reads from disk, direct I/O and synchronous writes carry
the job's class. The dev-smoke stages read nothing from disk and write
buffered, so `ionice -c3` reaches the scheduler for little of their I/O. The
waits under the competitor are then the writeback throttle and the journal
behind a saturated disk, the same for both arms. (Inferred from the two
tables; not traced.)

Also: `nice -n 19` without `ionice` already gives best-effort level 7
(`ionice` reports `none: prio 0`, and the kernel derives the level from
nice), so `-c2 -n7` equals dropping `ionice -c3`.

## 6. Limits

- X has 2 pairs, not 3; X3 is pending (below). W is void as a competitor
  block.
- No run reads cold data. A stage that reads its MS from disk (a full-size
  run just after a copy by another host, or a fixture out of the page cache)
  submits those reads itself, and there c3 against c2 may matter as it does
  for the direct write. Not measured.
- The natural outlier of #494 was not reproduced in the stages; one occurred
  in a probe.
- The competitor wrote about 1.6 TB to one 2 GB file over the day (P about
  0.85, X about 0.75 TB), on a host that was otherwise near idle.

## For the coordinator

- Null: no change to `research/nash-host.md`, `docs/agents/*`, AGENTS.md or
  `tools/heavy_lock.py`. Branch `ionice-499` holds this note, the receipts in
  `runs/` and tool-timings rows. Checks: ruff on `runs/summary.py`, CI on the
  push; no quick check run (no code or docs-site change).
- Pending, only if a third pair is wanted: X3. `runs/venv.sh
  ~/Worktrees/rang/ionice-499` (worktree at origin/main), `runs/prep.sh`,
  then `nice -n 19 ionice -c3 python3 ~/Github/rang/tools/heavy_lock.py run
  -- <run root>/driver.sh X3` (about 10 min exclusive; needs
  `q-c3-1/bench.json` from `runs/` in the run root for `--expect`).
- Possible follow-up for #499 or a new issue: a cold-read arm (drop the copy
  from the page cache with `vmtouch -e` or `dd oflag=nocache`, no root), the
  one place where the class can reach a stage.
- nash: run root `~/rang-data/outputs/20261212-ionice-499` and the worktree
  removed.
