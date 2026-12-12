# Issue #454: views instead of copies out of the field cache

Status: measured 2026-12-12, outcome **Faster** (dev-cal calibrate 495.3 -> 451.9 s mean wall, -8.8 %, cut
timing, nash; outputs identical). The Change and Decision rule sections were committed before any timing
(0776a4d1).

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

## Profile (measured, main)

`gatherlog.py` on main 700540b3, dev-cal calibrate, nash (instrumented run,
counts only; `prof-main-1.sum.txt`). Calibrate on main now takes 558.5 s
(dev_bench main-1), not the 945 s of cal-read-once.

- Cache reads: 1,524, 124.5 GB, 106.2 s. Of these 1,449 reads, 122.3 GB,
  104.4 s are one ascending run with every channel, so a view could serve
  them; no read had a channel cut or came out of order; 75 reads (2.2 GB)
  spanned several runs.
- By column: DATA 53.1 GB / 45.6 s, MODEL_DATA 53.1 GB / 45.3 s, FLAG
  18.3 GB / 15.1 s. FLAG is deferred in a one-process run, so it stays a
  copy; the branch can remove at most about 91 s of copying (DATA and
  MODEL_DATA), less whatever page faults move into `prepare`.
- Cached columns written inside the block: FLAG only (40 deferred writes,
  30 `written` calls); no DATA or MODEL_DATA write, so no column move is
  expected on dev-cal.

## Result (measured 2026-12-12, nash, cut timings)

Arms: main 700540b3 (`venv-main`) and the branch at 969faffc (`venv-branch`: main's wheel with the branch's
`python/rang/*.py` copied over it; the branch changes no Rust). The installed `core_fieldcache.py`,
`cal_chunks.py` and `core_profile.py` of each venv equal their source's by SHA-256, link count 1. The pushed
head differs from 969faffc in `python/` only by `ruff format` (one wrapped `np.memmap` call; `ast.dump` of
both files equal).

### Identity: holds

- dev-cal calibrate (`dev_bench`, branch-1 against main-1): `differences: []`.
- dev-smoke, all five stages: `differences` lists `image/summary.json` and `selfcal/summary.json`; `[]` after
  `recheck.py` (`recheck.log`). Under `dev_bench`'s `_stable` view the two summaries differ in five leaves, all
  the venv's interpreter path (`gemclean` and the images' `argv[0]`: `venv-main` / `venv-branch`); the three
  `image-report.json` files have equal `_stable` hashes (`recheck2.py`, `recheck2.log`). Every other hash of
  the two `bench.json` files (`bench/`: every MS file after every stage, every flag version, table and FITS)
  is equal. (The frozen rule says `differences: []`; reading these two entries as equal after the recheck is
  the repository's standing practice, as in apply-calwt-fast and flagversion-save; noted here on 2026-12-12.)
- The six timing runs: all 210 calibrate table files (`tables.sha`) and the MS's FLAG column equal in all six
  (`time/hashes.txt`).
- Quick check on glacier (2026-12-11): pytest 2,538 passed, gain-hash gate PASS, output-hash gate PASS; the
  only failure was `ruff format`, fixed in 507ce8ae. CI green on fbeb92de.

### Profile, branch (`prof-branch-1.sum.txt`, instrumented, counts only)

883 of the 1,524 cache reads, 99.4 of 124.5 GB, were served as views in 0.2 s; all cache reads took 21.2 s
(main 106.2 s). DATA 45.6 -> 0.9 s, MODEL_DATA 45.3 -> 5.0 s (6.7 GB of the two columns not viewed: 30 reads, 4.80 GB, of
MODEL_DATA in `cal_pol.model`, outside `views()`, and 12 several-run reads, 1.94 GB; `recheck2.log`), FLAG 15.1 -> 15.0 s (deferred, still a copy). No DATA or MODEL_DATA write,
so no column moved to a new file.

### Timing (`nash.sh time`, `time/`)

`rang-core calibrate` alone on a fresh dev-cal copy, heavy lock shared 10 slots / 24 GB, nice 19, ionice -c3,
`RAYON_NUM_THREADS=8`, order main, branch, branch, main, main, branch. Wall is `/usr/bin/time`'s elapsed time
(`time/<arm>-<n>.time.txt`); the `wall_s` column of `times.tsv` includes the wait for the heavy lock (up to
74 min behind another task's exclusive holds) and is not used.

| run | wall s | user s | sys s | peak RSS GB | minor faults | read s | prepare s | others on the lock while it ran |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| main-1 | 493.9 | 1448.3 | 446.1 | 4.403 | 146.6 M | 196.7 | 342.8 | none |
| main-2 | 498.0 | 1445.8 | 452.3 | 4.403 | 146.7 M | 200.0 | 343.8 | a 4-slot job (about 1 core) |
| main-3 | 494.2 | 1455.0 | 446.9 | 4.403 | 147.8 M | 194.4 | 346.2 | a 4-slot job (about 1 core) |
| branch-1 | 437.6 | 1405.0 | 393.5 | 4.401 | 120.4 M | 108.7 | 339.7 | a quick check (8 slots, about 4 cores) |
| branch-2 | 438.9 | 1410.4 | 389.1 | 4.401 | 120.5 M | 107.9 | 340.3 | the same quick check |
| branch-3 | 479.1 | 1419.1 | 415.0 | 4.400 | 120.1 M | 115.2 | 358.9 | two 8-slot jobs (about 16 cores) |
| mean main | 495.3 | 1449.7 | 448.4 | 4.403 | | 197.0 | 344.3 | |
| mean branch | 451.9 | 1411.5 | 399.2 | 4.401 | | 110.6 | 346.3 | |
| branch / main | -8.8 % | -2.6 % | -11.0 % | 0.0 % | -18 % | -43.9 % | +0.6 % | |

`read` and `prepare` are the calibrate log's per-term seconds summed over the eleven terms (terms overlap, so
the sums exceed the wall). All six exit 0, no major faults.

### Verdict by the frozen rule: Faster

- Mean wall 451.9 s against 495.3 s, 8.8 % below main (rule: at least 2 %); the slowest branch run (479.1 s)
  is faster than the fastest main run (493.9 s), so the ranges are apart.
- User + sys CPU 1,810.7 s against 1,898.1 s (-4.6 %); peak RSS equal (4.40 GB: the views' mapped pages did
  not raise it).
- The copies' time left `read` (-86 s summed over terms) and did not come back as first-touch page faults in
  `prepare` (+2 s, inside its spread).
- branch-3 ran beside about 16 busy cores of other shared jobs and is 41 s slower than the other two branch
  runs; the two branch runs under light load are 11.5 % below main's mean. The host was shared in every run,
  so this is a cut timing, not a full-size one.
- Not measured: cold storage (the issue asks for one run), dev-smoke timing (its `dev_bench` pair ran beside
  other jobs of this task and is identity evidence only), full-size data.

### Receipts

`time/` (`times.tsv`, the six `time.txt`, per-term lines, `hashes.txt`, the driver's `time.log`),
`prof-main-1.sum.txt`, `prof-branch-1.sum.txt`, `recheck.py`, `recheck.log`, `recheck2.py`, `recheck2.log`,
`bench/` (the four `bench.json`), `drive.log` (the profile and
`dev_bench` lines). The run root on nash (`~/rang-data/outputs/20261211-fieldcache-views-454`) is removed.

### History

2026-12-11 17:30: implemented and pushed; ssh to nash was refused (publickey) from about 16:40 with the
profile and the `dev_bench` pairs running there; they finished unattended. 2026-12-12: nash reachable again,
recheck and the six timing runs made.

## For the coordinator

- Outcome Faster by the pre-committed rule; identity holds. Ready to merge on ordinary checks (speed-up,
  cut timing). Branch is behind main (based on 700540b3): `CHANGELOG.md` and `research/tool-timings.md` will
  need the usual merge.
- Open for #454: one cold-storage run; FLAG stays a copy in a one-process run (15 s of the 21 s left);
  `cal_pol.model`'s MODEL_DATA reads (4.8 GB, about 4 s) are outside `views()`.
- No local `check_all.py` ran on the two result commits (notes, receipts and research scripts only); the
  quick check was on 969faffc (glacier). The full check is left to the merge.
