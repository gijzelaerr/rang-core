# parang-483 (#483, the `parang.rs` half): the 16 row-constant products of P, formed once per row

Status: implemented and measured on cuts (2026-12-14, hosts nash and
glacier). **Null: no gain.** The bits are kept; the time is unchanged in the
kernel alone and in dev-cal's calibrate. An engineering change under the
Claims rule for speed-ups: byte-identical outputs, timings on small cuts, no
full-size run. The issue and both of its claims come from Antigravity's audit
(`outputs/agent-mail/from-antigravity.md`, 2026-12-10T07:38, item 2); credit
for finding them is the audit's.

## 1. What was open

Issue #483 has two halves.

- **`angle_table_at` (Python): closed before this task.** The geocentric
  Astropy/ERFA/IERS terms are computed once per (times, direction) since #450
  (`_casa_sky`); only `_casa_at`'s per-antenna arithmetic is in the loop,
  about 10 % of the table, and broadcasting it over (time, antenna) was
  bit-identical but not faster (null, `research/results/cal-speed-483-486/`).
  Not redone here; `python/rang/cal_pol.py` is untouched.
- **`core/src/cal/parang.rs` (Rust): this task.** `rotate` formed the 16
  products `P_p[a][i] P_q[b][j]` inside `for c in 0..nchan`, although the
  angles are the row's.

Observation only (not changed, `cal_pol.py` being another task's file):
`frame: rang` still calls `parallactic_angle` once per antenna
(`measures.parallactic_angle`); whether that path repeats antenna-independent
terms was not profiled. The default and D's configuration use `frame: casa`.

## 2. What changed

`rotate` builds `w[a][b][i][j] = pp[a][i] * pq[b][j]` once per row and the
channel loop reads it. The products are the same f64 multiplications, and the
sums start at 0.0 and add in the same (i, j) order, so the output keeps its
bits. Nothing else is changed: the row-parallel loop, the f64 accumulation,
the cast to f32.

## 3. Bit-identity

- **Rust test** `row_products_keep_the_per_channel_bits`: the old kernel is
  kept verbatim (serial) in the test module; `rotate` equals it bit for bit
  (`to_bits`) on 257 rows x 33 channels of mixed magnitudes (1e-42 to 1e30,
  signed zeros, a NaN, an infinity), angles over several turns with 0, -0 and
  quarter turns, both directions, and at one channel; zero channels run.
- **Kernel alone, release builds:** one output hash (`f0821471a34b37c9`,
  forward and inverse) from main's and the branch's extension on nash
  (`micro483.py`), and equal bits on 20.0 M cells on glacier.
- **Quick check** on b207b368 (glacier; the code's last commit): PASS. Rust 457 passed (core) and 23
  (root), pytest 2,740 passed / 174 skipped / 1 xfailed, gain-hash and
  output-hash gates PASS with unchanged references, Linux leg 155 passed.
  CI `tests` and `docs` green on b207b368.
- **nash dev-cal, `tools/dev_bench.py`** (main db4e9c36 against the branch
  b207b368, 8 threads): `differences: []` for main-2 and for branch-1 against
  main-1 (`bench/*.json`, 312 hashes each; the wheels carry no commit, so
  `rang_commit` is null there and the commits are `drive.log`'s `SRC` lines). The six timing runs' 210 table files have one hash
  list (`tables.sha`, SHA-256 of the list `c74cb5350216ccd5`).

## 4. Timing (cut timings; null)

**Kernel alone**, `cal_parang_rotate` on 19,530 rows x 1,024 channels (one
dev-cal-shaped chunk, 20.0 M cells):

| host, threads | main | branch |
| --- | --- | --- |
| nash, 8 (shared lock 10 slots, nice 19; median of 15 calls, two invocations each, interleaved) | 0.158, 0.147 s | 0.150, 0.146 s |
| glacier, 1 (shared lock 4 slots; old and new kernel in one binary, median of 9) | 0.1047 s | 0.1082 s |
| glacier, 4 (the same) | 0.0445 s | 0.0439 s |

No difference beyond the scatter on nash; on glacier one thread reads 3 %
slower and four threads 1 % faster, in one binary under a shared hold (not an
exclusive timing). The optimiser already moved the products out of the loop,
or their cost is hidden behind the f32 -> f64 loads: either way the source
change buys nothing. glacier's binary was built with stable 1.99, nash's
wheels with 1.100; the project's 1.93 was used for clippy and the check.

**dev-cal calibrate on nash** (36-core Xeon E5-2695 v4, shared; K, G, B,
Gsec, F, Gpol, KCROSS, Xf, Df with `parang: true`; 558,558 rows x 1,024
channels; `RAYON_NUM_THREADS=8`, shared lock `--slots 10 --mem 24`, nice 19,
ionice -c3, each run on a fresh copy of the run root's own dev-cal copy;
`/usr/bin/time` elapsed, order main, branch, branch, main, main, branch):

| arm | run 1 | run 2 | run 3 | median | peak RSS |
| --- | --- | --- | --- | --- | --- |
| main db4e9c36 | 423.0 s | 429.3 s | 429.8 s | 429.3 s | 4.40 GiB |
| branch b207b368 | 421.8 s | 428.8 s | 432.0 s | 428.8 s | 4.40 GiB |

-0.5 s of 429 s, inside the arms' own spreads (6.8 s main, 10.2 s branch): **null**. `dev_bench`'s own
runs agree: 428.2 and 428.9 s (main), 428.0 s (branch), CPU 1,757.8 /
1,751.3 / 1,750.9 s. The six runs wrote Gpol, Kcross, Xf and Df
(`tables.sha`), so the terms that rotate ran in both arms. An estimate, not a
profile (calibrate was not timed per call): at 0.15 s per 20 M cells, rotating
every cell of the fixture once would take about 4 s at 8 threads, 1 % of the
stage.

Files: `nash.sh`, `drive.sh`, `micro483.py` (as run), `drive.log`,
`times.tsv`, `time-elapsed.txt`, `tables.sha`, `bench/`. Run root
`nash:~/rang-data/outputs/20261214-parang-483/` (removed after the
measurement; builds 390 and 383 s, 48 GB with the 43 GB input copy).

## For the coordinator

- Both halves of #483 are now read: the Python half was #450's, its rest a
  null; the Rust half is bit-identical and a null in time. The issue can be
  closed with the tables above; the audit's "about 50x" does not apply to
  anything left.
- The branch is safe to merge (quick check and CI green, `differences: []`)
  but gains nothing in speed; what it adds is the explicit per-row table and
  a test that pins `rotate`'s bits against the original kernel. Merging or
  dropping it is the coordinator's call. The full local check (oracles) was
  not run by this session.
- Not touched: `cal_gain.py`, `cal_chunks.py`, `cal_pol.py`.
