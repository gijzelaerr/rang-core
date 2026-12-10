# Issue #78: reads of each calibrator field per calibrate stage (measured)

#78 is already implemented on main (`rang.core_fieldcache`, cal-io-fast,
`research/cal-io-fast.md` section 2). This task measured what the cache does.
No code changed. Host nash, shared, 8 heavy-lock slots, `--threads 8`, main
9d2cbef3, wheel sha256 be872f90... Every run copies the MS first, so its MS
reads come from a warm page cache. Cold storage and 4,096 channels were not
measured.

## Read counts (`readlog.py`, instrumented; counts only)

These come from the calibrate process only. dev-cal is calibrate alone;
dev-smoke is flag then calibrate.

| Fixture | cache | MS reads | GB | s | fills (GB, s; scratch write s) | cache reads (n, GB, s) | stage s |
| --- | --- | ---: | ---: | ---: | --- | --- | ---: |
| dev-cal | off | 2,082 | 168.4 | 199.9 | - | - | 947.7 |
| dev-cal | on | 164 + 552 fill | 15.3 + 35.1 | 21.1 + 38.9 | 35 (35.1, 74.1; 33.0) | 1,931, 153.1, 127.7 | 933.3 |
| dev-smoke | off | 298 | 13.0 | 18.6 | - | - | 159.1 |
| dev-smoke | on | 112 + 62 fill | 4.5 + 2.2 | 8.2 + 3.6 | 35 (2.2, 5.4; 1.7) | 199, 8.6, 7.1 | 159.6 |

Per field with the cache off, dev-cal field 0 reads DATA 47.2 GB, MODEL_DATA
38.7 GB and FLAG 13.0 GB. With the cache on, each is read once: 9.66, 9.66
and 1.21 GB. The full tables are in `counts/*.sum.txt`.

Identity: cache off against on gives `differences: []` on dev-cal
(calibrate) and on dev-smoke (flag and calibrate only).

Per-step seconds from the calibrate summaries on dev-cal, off against on:
- read: 183.9 against 209.7 s;
- write: 122.9 against 51.4 s, from #79's deferred FLAG writes (extendflags
  63.5 against 1.9 s);
- steps: 823 against 773 s;
- stage: 947.7 against 933.3 s.

The deferred flags are written back at the end of the stage, which gives
back most of the steps' gain.

## Reading

- Each calibrator field and column is now read from the MS once per stage.
  On a warm page cache, serving the cache costs about what it replaces: the
  memory-map copy runs at about 1.15 GB/s (`gatherbench.py`), against MS reads
  at 0.84 GB/s.
- I/O is still about 25 % of the stage, so the brief's "under 3 %" null rule
  is not met literally.
- What a change in the cache layer could still remove on dev-cal:
  - about 27 s from replacing the memory-map gather with `readinto` (1.46 GB/s);
  - 33 s of scratch writes, but only with a memory tier. Field 0 alone is
    19.3 GB of DATA and MODEL_DATA against the 8 GiB `data.memory_limit_gb`.

  Together that is about 3 % of the stage within the budget, too small to
  show in three runs on a shared host.
- Recorded as a null for further cache work. The 128 s of per-term copies
  out of the cache is the follow-up.

## Timings (measured 2026-12-10)

Cut timings on host nash, shared with other jobs (heavy lock, 8 slots,
`nice 19`, `ionice -c3`, `RAYON_NUM_THREADS=8`), main 9d2cbef3. `rang-core
calibrate` alone under `/usr/bin/time -v` on a fresh copy of the MS (dev-cal:
the fixture; dev-smoke: its flagged copy from `time.sh prep`), n = 3 per arm,
interleaved off on on off off on. Load average before a run 0.9-7.2.
`RANG_FIELD_CACHE=0` turns off the cache and with it #79's deferred FLAG
writes (`cal_chain.py`, `defer` is passed to the cache), so off against on is
#78 and #79 together. Mean (min-max); RSS is `/usr/bin/time`'s maximum
resident kB / 10^6, as in the cal-layout row of `tool-timings.md`.

| Fixture | cache | wall s | user s | sys s | user + sys s | peak RSS GB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| dev-cal | off | 945.2 (937.7-952.2) | 2,098.1 (2,095.8-2,101.9) | 390.7 (388.1-392.3) | 2,488.8 | 5.70 (5.699-5.699) |
| dev-cal | on | 942.4 (938.5-944.6) | 2,043.4 (2,042.0-2,045.3) | 440.8 (434.5-447.0) | 2,484.2 | 5.72 (5.715-5.716) |
| dev-smoke | off | 156.2 (155.0-157.2) | 608.6 (607.6-610.1) | 40.1 (39.3-40.8) | 648.7 | 4.66 (4.664-4.664) |
| dev-smoke | on | 159.6 (158.7-160.4) | 608.4 (607.0-609.3) | 42.1 (41.7-42.6) | 650.5 | 4.66 (4.664-4.665) |

On against off:
- dev-cal: wall -0.3 %; the off arm's range holds the whole on arm, so no
  change. User CPU -54.7 s (-2.6 %) and sys CPU +50.1 s (+12.8 %), both
  outside each other's ranges: CPU moves from user to system (the scratch
  files' writes and page faults), total CPU equal (-0.2 %). RSS +0.3 %.
- dev-smoke: wall +3.3 s (+2.1 %), ranges apart; user equal, sys +5.2 %.

Identity: `tables.sha` (sha256 of every file under `run/calibrate`, except
`*.json`, `*.log` and `table.lock`) and `flag.sha` (sha256 of the copy's
FLAG column after calibrate) are the same in all six runs of a fixture,
cache off and on: dev-cal tables 0f319c39..., FLAG ba130863...; dev-smoke
tables 7070ead9..., FLAG 12f6748a... (`timing/time/*/`).

**Verdict: read-once does not pay on these cuts.** Each field is read from
the MS once (the counts above), but on a warm page cache the fill and the
copies out of the cache cost what the reads they replace cost: no wall-time
change on dev-cal, 2 % slower on dev-smoke, user CPU traded for system CPU.
It stays on by default because outputs are identical and it reads far less
from the MS (dev-cal 168 GB down to 50 GB); a gain on cold storage or at
4,096 channels is possible but not measured.

### Failed runs (read-only copy) and the fix

The first dev-cal half of phase 2 (07:37-07:49) failed six times, rc 1
after 48-55 s: the dev-cal fixture is read-only (`dr-xr-xr-x`), `cp -a` kept
the mode, and calibrate's write check refused the copy ("is not writable
... Nothing was written", `core_writeback._check_writable`). The cleanup
`rm` then failed on the read-only copies too (468 permission-denied lines in
`phase2.log` on nash); the six run directories were then moved to `time-failed-readonly/`. Phase 2 wrote `PHASE2.FAILED`. Fix (8a8c2c96):
`time.sh` runs `chmod -R u+w` on the copy; `phase2b.sh` reran the dev-cal
half (08:26-10:08, all rc 0, `PHASE2B.DONE`). The dev-smoke half was not
affected (its source is a writable copy). Receipts: `timing/times-failed-readonly.tsv`,
`timing/failed-readonly-calibrate-tail.txt`.

### Receipts

Run root `nash:~/rang-data/outputs/20261210-cal-read-once`; copied here:
`timing/times.tsv` (the twelve timed runs), `timing/times-failed-readonly.tsv`,
`timing/phase2b.log`, `timing/time/<fixture>-main-<mode>-<run>/{tables,flag}.sha`,
and the scripts `time.sh`, `phase2.sh`, `phase2b.sh`.

## For the coordinator

- #78 (with #79) is implemented on main and measured: byte-identical, each
  field read once, no wall-time gain on dev-cal (945 vs 942 s), +2 % on
  dev-smoke, user CPU -2.6 % offset by sys CPU +13 %. Suggest closing #78 as
  done with this null for speed, and a follow-up issue for the 128 s of
  per-term copies out of the cache (or a memory tier) if wanted.
- Not measured: cold storage, 4,096 channels (S band).
- Left on nash: the run root above, including `time-failed-readonly/`; nothing
  deleted.
