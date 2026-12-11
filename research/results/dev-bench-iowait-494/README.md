# dev_bench I/O wait per stage (#494): stage outliers of +11 to +20 s at equal CPU match the stage's measured I/O wait; `--sync` does not remove them

Issue #494: single `tools/dev_bench.py` arms showed 15-28 s extra wall at
equal CPU (flagversion-save, apply-calwt-fast), which interleaved probes did
not reproduce. Hypotheses: writeback of pages dirtied by earlier stages, or
another job's I/O, landing in the stage.

Engineering change (tool only), cut timings on nash, 2026-12-11. Shared host,
one heavy-lock booking of 8 slots / 24 GB, `--threads 8`, nice 19 / ionice
-c3, load 6-19. Build: origin/main 9388aac8 in the worktree's venv (413 s).

## 1. What the tool now records

Per stage in `bench.json` (Linux; `null` or absent elsewhere):

- `cpu_seconds`: user + system of the stage's processes (`RUSAGE_CHILDREN`).
- `io.cgroup_io_some_seconds` / `_full_`: the stall time the kernel's PSI
  charges to the job's own cgroup (`/proc/self/cgroup` -> `io.pressure`).
  This is the "I/O wait" the tool prints and notes.
- `io.host_io_some_seconds` / `_full_`: the same for the whole host
  (`/proc/pressure/io`). On nash it sometimes reads *lower* than the
  cgroup's (n1 image 1.2 vs 3.9 s); read the cgroup figure.
- `io.d_state_seconds`, `io.io_stall_seconds`: every thread of the stage's
  process tree sampled every 0.2 s; time with a thread in D state, and with a
  thread in D and none running. They agree with the cgroup PSI to about 1-3 s.
- `io.read_gb`, `io.write_gb` (`/proc/self/io`, which holds reaped
  children's I/O), `io.dirty_gb_at_start` / `_at_end` (host Dirty +
  Writeback).
- `note` when the wait exceeds 2 s and 10 % of the wall; `--expect` prints
  wall, CPU and I/O wait of both runs per stage.
- `--sync` (off by default): `sync -f` on the output's file system after the
  copy and before each stage, timed as `sync_before_seconds` outside the
  stage.

Not available: the per-task blkio delay (`/proc/<pid>/stat` field 42) needs
`kernel.task_delayacct=1`, which is 0 on nash and needs root.

Host facts that matter: `/home` on nash is one rotational device (`sda`,
`rotational=1`) under mq-deadline with `prio_aging_expire` 10 s, so `ionice
-c3` requests can wait up to 10 s behind other users' best-effort requests;
`vm.dirty_bytes` 4 GiB, `dirty_background_bytes` 1 GiB host-wide.

## 2. Runs

`runs/driver.sh`: m0 is origin/main's `dev_bench.py` (reference hashes), then
the branch's tool interleaved n1 s1 n2 s2 n3 s3 (n: default, s: `--sync`), all
dev-smoke stages, `--expect m0`; then pn / ps (flag, calibrate, apply) with a
6 GB `dd conv=fsync` writer at best-effort class started when apply began.

**Hashes: 0 differences** against m0 in all 8 arms (`runs/<arm>.out`).

Wall s / CPU s / cgroup I/O wait s per stage:

| arm | flag | calibrate | apply | image | selfcal | total |
| --- | --- | --- | --- | --- | --- | ---: |
| m0 (old tool) | 80.7 | 111.9 | 18.9 | 61.4 | 64.5 | 479.4 |
| n1 | 81.4 / 572 / 0.9 | 109.6 / 563 / 0.3 | 17.8 / 40.4 / 0.5 | 64.8 / 364 / 3.9 | 61.7 / 257 / 0.7 | 476.4 |
| s1 | 79.6 / 568 / 0.0 | 112.0 / 565 / 1.0 | 20.1 / 41.3 / 2.1 | 60.8 / 362 / 0.2 | 62.8 / 257 / 1.6 | 481.0 |
| n2 | 82.0 / 584 / 0.0 | 116.4 / 564 / 2.7 | 18.1 / 40.4 / 0.4 | 60.3 / 359 / 0.1 | 63.7 / 256 / 2.8 | 482.2 |
| s2 | 76.4 / 549 / 0.0 | **131.7 / 563 / 19.7** | 17.9 / 40.8 / 0.5 | 59.8 / 359 / 0.0 | 65.4 / 264 / 3.3 | 506.6 |
| n3 | 78.3 / 556 / 0.4 | 113.3 / 563 / 2.0 | 17.8 / 40.6 / 0.4 | 59.7 / 360 / 0.0 | **76.9 / 262 / 13.3** | 486.3 |
| s3 | 79.4 / 560 / 0.9 | **123.5 / 564 / 9.9** | 18.8 / 40.8 / 1.3 | 58.4 / 349 / 0.0 | 62.8 / 262 / 1.2 | 486.0 |
| pn (+writer) | 80.7 / 576 / 0.0 | 112.0 / 563 / 0.6 | 18.6 / 40.2 / 1.1 | - | - | 284.1 |
| ps (+writer) | 77.8 / 559 / 0.0 | 117.1 / 564 / 6.2 | **27.9 / 42.4 / 6.6** | - | - | 297.1 |

`sync_before_seconds` in the s arms: 0.0-1.4 s, except s2 calibrate 12.6 s.

## 3. Findings

1. **Natural outliers occurred, and the new columns explain each one.**
   Three stages ran 11-20 s over the median of the same stage in the arms
   without a note (calibrate 112.0 s, selfcal 63.3 s), at equal CPU: s2
   calibrate +19.7 s wall, 19.7 s wait; s3 calibrate +11.5 s, 9.9 s wait; n3
   selfcal +13.6 s, 13.3 s wait. Each got a `note`. Every stage without a
   note is within 4.4 s of that median.
2. **Not writeback from earlier stages.** s3 calibrate started with 0.0 GB
   dirty (after a sync) and still waited 9.9 s; s2 calibrate waited 19.7 s
   after a 12.6 s sync. In both the host pressure was high at the same time
   (8.8 and 10.4 s). The wait is the stage's own I/O (calibrate writes
   8.3-9.4 GB, selfcal 4.3 GB) queued behind other jobs' I/O on the shared
   disk, consistent with idle-class requests on mq-deadline.
3. **`--sync` does not remove the outliers**: 2 of the 3 outliers were in
   `--sync` arms. It stays as an option (it removes the copy's dirty pages,
   up to 1 GB at flag's start) but is off by default, so earlier timing rows
   stay comparable.
4. **Provoked writer, weak.** The 6 GB writer finished in 6.2-6.4 s (about
   1 GB/s), much faster than the disk saturation planned, so it barely
   touched pn's apply (1.1 s wait). ps's apply ran 27.9 s (+9.8 s over the
   18.1 s median) with 6.6 s wait and was noted. Whether `--sync` changes the effect
   of a concurrent writer is not separable from this one pair.

## 4. How to read a dev_bench timing now

A stage with a `note` (or a wall difference in the `--expect` lines that
matches its I/O wait difference) is not evidence of a regression; rerun it
or compare `cpu_seconds` and the wall minus the wait. Two arms that differ in
wall but not in CPU or wait are a real difference.

## For the coordinator

- Branch `dev-bench-iowait-494`: tool, tests, docs, CHANGELOG, tool-timings,
  this note with receipts in `runs/` (bench.json, outputs, scripts).
- Quick check PASS on glacier (1,596 s) at 076c7524.
- Not done: a stronger provocation (a writer that saturates the disk for
  tens of seconds) to measure `--sync` under a concurrent writer; and
  whether `ionice -c2 -n7` instead of `-c3` removes the outliers (the
  mq-deadline explanation suggests it would, at a cost to other jobs).
  Run root and nash worktree removed.
