# Flag-version save (#467): reads on 4 threads, no per-flush fsync of table.lock, one fsync before the rename; dev-cal save 13.97 -> 5.99 s

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `flagversion-save`. The arms ran at d18f29d7
(code: 67e2cae6, 76a0ab0c, 318aa05b; d18f29d7 adds only timing hooks to the
bench scripts). The base arm is main 564b4ba8, the branch's merge base. Main
was merged into the branch afterwards (62f06403, no conflicts). Host nash,
shared, 8 slots and 16 GB per job (`heavy_lock.py run --slots 8 --mem 16`),
nice 19 / ionice -c3, `RAYON_NUM_THREADS=8`, `--threads 8`. Load was 8-20
(other agents' jobs). These are **cut timings**.

## 1. Where the time went (measured first)

On main a save (`flagversions.save`) runs on one thread. It reads the MS's
FLAG chunk by chunk (one reader), digests each chunk (SHA-256), puts it into
the version and flushes. It then reads the version back and compares
digests (`_differs`). Save bench on main (`savebench.py`, below), dev-cal
median: wall 13.97 s = CPU 13.88 s. Of that, `getcol` 8.99 s (MS read plus
read-back), the read-back 5.91 s, digests 2.67 s, putcol 1.40 s and
`_create` 0.45 s.

The issue's wall-over-CPU gap was found with strace (`st.sh`: fsync,
fdatasync, rename and sync_file_range of one save; quiet, or beside a 16 GB
`dd` into the run root; `receipts/st/`):

| save (one each, under strace) | wall s | CPU s | fsyncs | fsync time s (largest) |
| --- | ---: | ---: | ---: | --- |
| main dev-cal quiet | 21.38 | 14.80 | 12 | 4.00 (2.57, 1.42) |
| main dev-cal beside dd | 17.44 | 14.87 | 12 | 0.00 |
| main dev-smoke quiet | 7.79 | 2.81 | 5 | 0.05 |
| 67e2cae6 dev-cal quiet | 8.45 | 19.82 | 12 | 0.00 |
| 67e2cae6 dev-cal beside dd | 8.78 | 19.75 | 12 | 0.73 |
| 67e2cae6 dev-smoke quiet | 9.74 | 3.60 | 5 | 7.73 (4.98, 2.70) |
| d18f29d7 dev-cal quiet | 8.49 | 19.83 | 10 | 0.14 |
| d18f29d7 dev-cal beside dd | 8.54 | 19.57 | 10 | 0.27 |
| d18f29d7 dev-smoke quiet | 1.83 | 3.35 | 10 | 0.01 |

The long fsyncs are the version writer's `sync_all` of `table.lock` (the
sync record) on each flush and on close, as casacore does. Each waits on an
ext4 journal commit, which on a busy host took up to 5.0 s. The stalls come
and go with the host's writeback, not with the arm. strace -f slows the
threaded save (8.5 s against 6.0 s unstraced). main dev-smoke's 7.79 s wall
at 2.81 s CPU with 0.05 s of fsync is not explained by the traced calls.

## 2. What changed

- **Reads on threads** (67e2cae6, `python/rang/formats/flagversions.py`).
  The MS's FLAG chunks are read in row parts (multiples of 1024 rows) on up
  to 4 threads (`READ_THREADS`, at most `RAYON_NUM_THREADS`), each part
  through its own reader. The next chunk is read while this one is written.
  The digests run on the same pool. The read-back (`_read_back`) reads and
  digests the version's parts on the pool too. The puts and flushes are the
  same calls in the same order, on the calling thread. With one thread, with
  `flags` given, or inside a field cache (`core_fieldcache`, #79) the save
  runs as before, through one reader. With threads two chunks are in memory
  at once (dev-cal: 2 x 69,888 rows of FLAG).
- **No fsync of table.lock per flush** (76a0ab0c, `core/src/ms_write.rs`
  `TableWriter::set_sync`, `MsWriter.set_sync`). A version is written under
  its temporary name (`.rang-partial`), which no reader opens, so its writer
  turns the per-flush fsync off. The bytes written are the same (Rust test).
  Other tables keep casacore's behaviour (on by default).
- **One fsync of the version before the rename** (318aa05b,
  `_fsync_tree`). Every file of the version (tile files, `table.dat`,
  `table.lock`, `table.info`) and its directories are fsynced once, after the
  read-back and before `os.replace` into place and the list line. On main the
  version's data files were never fsynced, only `table.lock` and the
  directories. Durability is therefore stronger than main's, at 0.02-0.54 s
  per save. Test: every file is synced before the rename, and the list line
  after it (`tests/test_w1_writeback.py`).

The issue's proposal "read FLAG once and hash while writing": main already
reads the MS's FLAG once (#249), and the second read is the read-back, the
save's durability check (E5-42). The read-back is kept and runs on threads.

## 3. Identity

| pair (base 564b4ba8, branch d18f29d7) | `differences` | after `recheck.py` |
| --- | --- | --- |
| dev-smoke m1 / b1, all stages | `image/summary.json`, `selfcal/summary.json` | `[]` (`receipts/recheck.log`) |
| dev-cal m1 / b1, `--stages calibrate apply` | `[]` | - |

Every MS file after every stage, every run-directory file, and every
flag-version file are equal. dev_bench hashes `<ms>.flagversions` (#457),
with the save time in version names written as `<time>` and the write-back
journal without its pid, host and times. That is 27 flag-version files after
dev-smoke's selfcal and 17 after dev-cal's apply. The two summaries differ
only in the interpreter's worktree path, `gemclean_sha256` and the embedded
hash of `image-report.json`, as in #457's pairs.
`tests/test_w1_writeback.py` also checks that a threaded save's files are
byte-identical to a one-thread save's.

## 4. Cut timings

**Save bench** (`savebench.py` via `sb.sh`, `receipts/sb/`): `flagversions.save`
alone on a symlink tree of the fixture (dev-smoke one chunk, dev-cal 8
chunks of 69,888 rows, as apply). 3 rounds interleaved m, b per fixture, 3
saves per run, so 9 saves per arm. Wall s, median [range].

| fixture | arm | wall | process CPU | main-thread CPU | `_fsync_tree` |
| --- | --- | --- | --- | --- | --- |
| dev-smoke | main | 2.27 [2.26-2.45] | 2.27 | 2.27 | - |
| dev-smoke | branch | 1.31 [1.29-1.35] | 2.61 | 0.93 | 0.02 [0.01-0.03] |
| dev-cal | main | 13.97 [13.72-14.93] | 13.88 | 13.81 | - |
| dev-cal | branch | 5.99 [5.84-6.59] | 15.82 | 4.17 | 0.16 [0.06-0.54] |

The save is 1.7x faster on dev-smoke and 2.3x on dev-cal. Its CPU rises
0.3 and 1.9 s (more readers, part concatenation). In these runs main's wall
equals its CPU: the fsync stalls of section 1 did not occur during the bench.

**Apply probes** (`probe.py` via `probe.sh`, `receipts/probe/`,
`receipts/phases.log`): one apply on a fresh copy of the prepared MS, with
`sync` before it. 3 rounds interleaved m, b per fixture. Wall s.

| fixture | arm | apply wall | flag-version save | read-back | save CPU | fsync+rename+list | peak RSS GiB |
| --- | --- | --- | --- | --- | --- | --- | --- |
| dev-smoke | main | 21.10 / 19.02 / 19.55 | 2.27 / 2.31 / 2.26 | 0.80-0.85 | 2.26-2.31 | 0.00 | 5.15 |
| dev-smoke | branch | 22.11 / 18.87 / 19.35 | 1.38 / 1.37 / 1.31 | 0.22-0.24 | 2.69-2.96 | 0.02-0.08 | 4.68-5.18 |
| dev-cal | main | 123.21 / 130.31 / 120.90 | 14.00 / 14.65 / 14.07 | 5.92-5.94 | 13.83-14.11 | 0.00 | 5.72-5.76 |
| dev-cal | branch | 111.03 / 109.58 / 111.38 | 6.83 / 6.95 / 6.04 | 1.47-1.52 | 15.69-16.15 | 0.29-1.08 | 5.78-5.79 |

The save inside apply falls 14.07 -> 6.83 s (dev-cal median) and 2.27 ->
1.37 s (dev-smoke). dev-cal's apply median falls 123.2 -> 111.0 s;
dev-smoke's is unchanged within noise (19.6 against 19.4 s). The rest of
apply is the chunk loop's compute (93-106 s on dev-cal).

**Apply probes without `sync`** (`probe2.sh`, `lane3.sh`, `receipts/probe2/`,
`receipts/phases2.log`): as above, but the copy's dirty pages are still being
written back when apply starts, as after calibrate in a run. This tests the
version's fsync under writeback. 3 rounds interleaved, run on 2026-12-11.

| fixture | arm | apply wall | flag-version save | fsync+rename+list |
| --- | --- | --- | --- | --- |
| dev-smoke | main | 19.59 / 20.28 / 21.51 | 2.30 / 2.27 / 2.91 | 0.00-0.02 |
| dev-smoke | branch | 18.66 / 18.04 / 19.93 | 2.03 / 1.35 / 1.38 | 0.02-0.74 |
| dev-cal | main | 120.01 / 119.92 / 120.04 | 14.60 / 13.98 / 14.05 | 0.00 |
| dev-cal | branch | 115.01 / 111.67 / 109.03 | 6.78 / 6.30 / 6.20 | 0.25-0.38 |

The one fsync costs at most 0.74 s, even under writeback. dev-cal's apply
median falls 120.0 -> 111.7 s; dev-smoke's 20.3 -> 18.7 s.

**dev_bench arms** (`receipts/runs/<arm>/bench.json`, one run each, for
identity; stage wall s):

| arm | flag | calibrate | apply | image | selfcal |
| --- | --- | --- | --- | --- | --- |
| dev-smoke m1 | 80.6 | 117.9 | 21.2 | 62.6 | 66.3 |
| dev-smoke b1 | 78.8 | 113.6 | 36.4 | 60.9 | 65.6 |
| dev-cal m1 | - | 567.7 | 118.2 | - | - |
| dev-cal b1 | - | 536.2 | 134.9 | - | - |

In both pairs the branch's apply has the same user and system CPU as main's
(dev-smoke 42.4 against 41.7 s, dev-cal 312.2 against 311.8 s), at a lower
CPU share (116 against 196 %, 231 against 263 %). The branch's dev-smoke arm
ran beside the quick check, the dev-cal arm after it. The 15-17 s are
idle wall, not work. They did not recur in 12 interleaved probes with or
without `sync`, where the version's fsync, rename and list took at most
0.74 s. Each arm is a single run, kept for identity; the probes are the
timing. The cause of the arms' idle wall was not traced (dev_bench records
no per-phase times).

## 5. Check and CI

- Quick check (`check.sh`, nash worktree at d18f29d7, under the heavy lock):
  PASS in 1869 s; 2574 passed, 81 skipped; gain-hash and output-hash gates
  PASS (`receipts/check-d18f29d7.tail`).
- Quick check of 73858d60 (main merged in, these results): PASS in 1899 s,
  gain-hash and output-hash gates PASS (`receipts/check-73858d60.tail`).
- CI `tests` and `docs` green on d18f29d7 and 73858d60 (Linux and Windows).
- Not run: the full check (CASA, QuartiCal and WSClean oracles). The change
  writes no result, and the flag-version bytes are covered by the identity
  above.

## For the coordinator

- Shipped: the save is 2.3x faster on dev-cal (13.97 -> 5.99 s), 1.7x on
  dev-smoke; dev-cal apply 123.2 -> 111.0 s in the probes. Each version is
  now fsynced once before it is listed; on main its data files never were.
- The remaining save on dev-cal is about 9 s of FLAG reads (MS and
  read-back, summed over threads) and 2.4 s of digests, now overlapped.
  Each save in every writing stage (flag twice, calibrate, apply, selfcal)
  gains the same.
- Open: the dev_bench arms' apply had 15-17 s more idle wall on the branch
  (one run each, equal CPU), which the probes did not reproduce (section 4).
  If a later dev_bench pair shows it again, time the save inside it.
- Follow-up, not filed (the brief said not to touch GitHub): the save's
  digests (SHA-256, 2.4 s CPU on dev-cal) could move into Rust beside the
  read.

## Files

Nash scripts: `lane0.sh`, `lane1.sh`, `lane2.sh`, `lane3.sh` (the order of
the jobs), `st.sh` (strace), `sb.sh` and `savebench.py` (save bench),
`prep.sh`, `probe.sh`, `probe2.sh` and `probe.py` (apply probes), `phases.py`
(probe summary), `arm.sh` (dev_bench arms), `check.sh`, `recheck.py`,
`dev-cal-targets.json`. `receipts/`: the save bench JSONs and notes, the
strace JSONs, traces and Dirty/Writeback snapshots, each probe's
`phases.json`, `notes` and `apply.time`, `phases.log`, each arm's
`bench.json` and stage `.time` files, `lane.log`, the check's DONE markers
and tail, `recheck.log`. The run root on nash
(`~/rang-data/outputs/20261210-flagversion-save`, MS copies) was deleted
after the receipts were copied.
