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

Timings (3 interleaved runs each, off and on, uninstrumented, `/usr/bin/time
-v`): `time.sh` and `phase2.sh`, still running when this was committed. They
land in `nash:~/rang-data/outputs/20261210-cal-read-once/times.tsv`;
`PHASE2.DONE` (or `PHASE2.FAILED`) marks the end.
