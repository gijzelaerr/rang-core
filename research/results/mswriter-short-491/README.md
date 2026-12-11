# MsWriter short reads and flushed puts (#491): kept reader, kept handles, no unchanged header rewrite

2026-12-11. Engineering change (AGENTS.md, Claims): byte identity on a
micro-benchmark and on dev-smoke and dev-cal (`tools/dev_bench.py`), cut
timings. No result changes. Branch `mswriter-short-491` from origin/main
43d140a9.

## Question

Issue #491 (from #466): through `MsWriter` each short read cost about 5 ms
and each flushed put about 4 ms on glacier, so a caller writing many short
runs (#466's 1,625 FLAG runs) paid seconds of fixed cost. Where does the
per-call cost go, and can it go without changing bytes or durability?

## Profile

`micro2.py`: a fresh copy of an MS, the writer opened once, then 300 calls of
each kind on sorted random 3-row runs: `read_clean` (getcol FLAG, nothing
written since), `cycle` (getcol FLAG, OR a pattern in, putcol, flush: #466's
shape), `cycle_nosync` (the same with `set_sync(False)`, i.e. without the
`table.lock` fsync), `put_flush` (putcol FLAG_ROW, flush). It prints ms per
call and SHA-256 of the MS files (table.lock apart), of table.lock, and of
every value read. MSs: `synth` (examples/w1_writeback.py `make_ms`, 20,000
rows, 64 channels, 4 correlations, FLAG tiled, 16 antennas) and, on nash,
dev-smoke's MS (22 columns, FLAG tiled).

On main, per call:

| cost | glacier (Windows), synth | nash (Linux), dev-smoke |
| --- | --- | --- |
| a read when nothing was written | 0.19 ms | 1.67 ms |
| a read right after a flush | 3.7-5.8 ms | 1.7 ms |
| the `table.lock` fsync of a flush | 1.5-2.1 ms | 0.25-8 ms (load) |

Where it went (glacier: `probe.py`/`probe2.py`, Python-side opens timed
after each flush; nash: `openprobe.py`):

- **Windows: opening a file this process has just written.** Every read
  opened `crate::ms::Table` anew, which opens the table's data files. After
  a flush, opening the FLAG tile file took 2.7-3.3 ms and the (renamed)
  tiled header 0.5 ms; reading through a handle kept open across the same
  flushes took 0.004 ms. Unwritten files open in 0.08-0.1 ms. This is the
  on-open scan of a modified file (real-time protection); nothing in rang
  can make that open cheaper, only avoid it.
- **Linux: re-parsing the table at every read.** On dev-smoke,
  `core_ms.open_table` costs 1.79 ms (table.dat, every manager's header and
  StandardStMan index) and a 3-row FLAG read on an open table 0.014 ms.
- **The tiled header rewrite.** Every flush of a tiled manager that wrote
  tiles wrote its header to `table.f<N>_tmp` and renamed it over
  `table.f<N>`, even when its bytes had not changed (a put into existing
  tiles); about 0.5 ms on Windows plus the next open's scan.
- **The `table.lock` fsync** of every flush (the sync record, as casacore
  does): 1.5-2 ms on glacier, 0.1-8 ms on nash depending on load.
- Python-to-Rust conversion: not a cost (`put` without flush 0.004 ms on
  synth; the arrays are borrowed, not copied).

## Change

`core/src/ms.rs`, `core/src/ms_write.rs`:

1. **The writer keeps its reader.** `TableWriter` keeps the task E reader
   (`crate::ms::Table`) it opened at a read, with the row count it was opened
   with, and uses it for the next read. `put_file` drops it whenever the
   flush writes anything the reader parsed at open: `table.dat` (any table
   change, every close), any StandardStMan or IncrementalStMan change
   (headers, indexes, bucket counts), any tiled header actually written, a
   manager created this session; a row count change drops it too. A put into
   existing tiles keeps it: tile data is read from the files at every read.
2. **The writer keeps its read handles.** A thread-local `OpenFiles` lends the
   reader the handles of data files it opened at earlier reads
   (`with_open_files`, `open_data`): StandardStMan and IncrementalStMan data
   files and tile files only, the files written in place. Never `table.dat`
   or a tiled header (replaced by rename) nor an indirect array file
   (removed and made anew); never `table.lock` (POSIX would drop the lock).
   Forgotten when the table changes; not used for MultiFile tables. Every
   routed reader seeks before it reads (`read_at`, `read_pieces`), so clones
   sharing a position are safe.
3. **No rewrite of an unchanged tiled header.** `TsmW` keeps the header's
   bytes as read at open or last written; a flush whose serialised header
   equals them does not write `table.f<N>_tmp` nor rename it (a MultiFile
   table still logs every header write). The manager still reports its
   change, so the `table.lock` sync record counts it as before.

Kept: the `table.lock` fsync of every flush and of the close (casacore's
behaviour, `set_sync` unchanged; #467 turns it off only for a flag version
no reader sees). It is now most of what a flushed put costs (below); taking
it out of `WriteBack` sessions would be a durability decision for the owner,
not part of this change. No data file is fsynced, before or after
(research/w1-writeback.md).

Tests: `tests/test_mswriter_short_reads.py`:
`test_reads_through_the_writer_see_every_write` (SSM and tiled FLAG: 40
rounds of short reads, flushed FLAG puts, FLAG_ROW and WEIGHT puts and
`getcol_rows`, then rows added, a column added, every read against a model
and the MS read fresh after close) and
`test_a_put_into_existing_tiles_leaves_the_tiled_headers` (a put into
existing tiles leaves both tiled headers' bytes and mtimes; added rows
rewrite them). The writer suites (w1, w2, e5, e6, selfcal madflags) pass.

## Identity

- Micro-benchmark: in every run on both hosts the MS files, `table.lock`
  and every value read are byte-identical between main and the branch
  (`ms_sha256`, `lock_sha256`, `reads_sha256` in `win-micro.jsonl`,
  `nash-micro.txt`; synth `8b2abf4d...`, `529e3575...`, `c93fe710...`;
  dev-smoke `9af31f4e...`, `57363d41...`, `f57694a4...`).
- `tools/dev_bench.py` on nash, `--expect` main-1's `bench.json`
  (`dev-bench.txt`):
  - **dev-cal** (calibrate): `differences: []` for branch-1, main-2 and
    branch-2.
  - **dev-smoke** (flag, calibrate, apply, image, selfcal; every stage's
    files and the MS after each stage): `differences: []` for main-2 and
    main-3; the three branch runs list only `image/summary.json` and
    `selfcal/summary.json`, whose `gemclean` key names the arm's own venv
    (`.../mswriter-short-491-main/.venv/bin/python` against
    `.../mswriter-short-491/.venv/bin/python`) and whose `gemclean_sha256`
    hashes that arm's build, as in apply-calwt-fast. With those two keys and
    the worktree path dropped as well (`compare.py`, dev_bench's own
    `_stable` and hashing otherwise), every stage file of every arm equals
    main-1's: `[]`, 310 files. Every MS hash after every stage is equal.
  - **apply alone** on fresh copies of one prepared dev-smoke MS (`flag
    calibrate --keep` on main; `alane.sh`, `aprobe.sh`): the MS, its flag
    versions and the apply run directory hash to `48aaa940c5e3...` in all
    ten runs, main and branch.

## Cut timings

### Micro-benchmark (ms per call, 300 calls each)

glacier (Windows 11, shared, daytime), synth; main = the main checkout's
`_core.pyd` built from 9388aac8 (code of 43d140a9), branch a24baae2;
M B M B M B (`win-micro.jsonl`; `win-micro-v1.jsonl` is the branch without
the kept reader):

| call | main | branch |
| --- | --- | --- |
| read, nothing written | 0.193-0.198 | 0.006-0.008 |
| read + put + flush (fsync on) | 5.97-6.41 | 1.45-2.86 |
| read + put + flush (fsync off) | 3.90-4.18 | 0.023-0.045 |
| FLAG_ROW put + flush | 1.50-2.12 | 1.48-2.90 |

nash (Xeon E5-2695 v4, shared, 2 slots, nice 19 / ionice -c3, load 6-20),
main 43d140a9 vs branch (same two commits, applied as a patch, `40f4be88`),
M B M B M B M (`nash-micro.txt`):

| call | synth main | synth branch | dev-smoke main | dev-smoke branch |
| --- | --- | --- | --- | --- |
| read, nothing written | 0.102-0.107 | 0.015-0.016 | 1.67-1.71 | 0.026-0.028 |
| read + put + flush (fsync on) | 0.42-0.47 | 0.15-0.22 | 2.1-9.9 | 2.3-2.8 |
| read + put + flush (fsync off) | 0.29-0.33 | 0.068-0.073 | 1.87-2.05 | 0.080-0.082 |
| FLAG_ROW put + flush | 0.13-0.24 | 0.14-0.17 | 0.39-0.48 | 0.41-0.53 |

The fixed cost without the fsync goes from 3.9-4.2 ms to 0.02-0.05 ms on
Windows and from 1.9-2.1 ms to 0.08 ms on nash; what is left of a flushed
put is the fsync of `table.lock`, which this change does not touch. On nash
that fsync is load-dependent (0.25 ms to 8 ms per flush within minutes);
the branch's dev-smoke runs with fsync fell at load 10-20, two of main's
at load 6-11. The FLAG_ROW put (StandardStMan) is unchanged: its flush
changes the manager, so the reader is reopened, and its cost is the fsync.

### dev_bench

nash, shared, `--threads 8`, 8 slots / 24 GB, nice 19 / ionice -c3, load
4-20; main 43d140a9 (`mswriter-short-491-main` worktree) vs branch
(`40f4be88`, the two commits as a patch on 43d140a9), each lane M B M B
(M B M B M B for dev-smoke), dev-smoke and dev-cal lanes side by side.

| run | stage | main | branch |
| --- | --- | --- | --- |
| dev-cal | calibrate | 504.8 / 512.6 s | 514.9 / 516.2 s |
| dev-smoke | total | 479.0 / 481.8 / 475.3 s | 482.2 / 490.8 / 507.5 s |
| dev-smoke | flag | 77.6 / 82.1 / 79.8 s | 78.7 / 79.9 / 81.6 s |
| dev-smoke | calibrate | 115.4 / 114.3 / 112.7 s | 112.4 / 111.5 / 123.8 s |
| dev-smoke | apply | 18.3 / 18.4 / 18.8 s | 18.1 / 34.4 / 32.3 s |
| dev-smoke | image | 60.2 / 58.3 / 59.9 s | 60.0 / 60.4 / 60.5 s |
| dev-smoke | selfcal | 62.5 / 65.3 / 63.8 s | 72.5 / 63.6 / 68.3 s |
| dev-smoke prepared MS | apply alone | 20.9 / 18.3 / 17.6 / 19.5 s | 17.7 / 17.9 / 18.9 / 17.4 s |

Within noise, as expected: since #466 the pipeline makes few short writer
calls. The cProfile'd apply (`mp`, `bp`) makes 34 writer reads, 8 puts and
7 flushes in the whole stage, so the saving there is about 34 x 1.6 ms =
0.05 s. Two branch dev-smoke applies took 32-34 s inside the dev_bench
lanes (load 13-18); apply alone on the same prepared MS, interleaved M B
M B M B M B at load 3-10, took 17.4-18.9 s on the branch against 17.6-20.9
s on main, with peak RSS 5.38-5.43 GB in both, so that was the host, not
the change. The fixed cost removed here matters for callers that make
hundreds of short calls: #466's run-by-run form of `_or_flags` (1,625
reads and 1,622 flushed puts) would now pay about 1,625 x (1.7 - 0.03) ms
less on dev-smoke-sized MSs on nash and about 1,625 x 4 ms less on
Windows; a caller still pays the fsync of each flush.

## Coordinator

- Not a science claim; merges on ordinary checks. Byte-identity: micro and
  dev_bench above. `python tools/check_all.py --quick` PASS on glacier
  (1,709 s; pytest 2,540 passed, gain-hash and output-hash gates PASS, Linux
  leg 167 passed); CI `tests` and `docs` green on a24baae2. The full check
  (oracles, archives) is left to the coordinator's merge check.
- Remaining per-flush cost is the `table.lock` fsync (casacore's). A
  `WriteBack` session could fsync once at close as #467 does for versions;
  that changes what a power cut leaves and is the owner's call (candidate
  follow-up issue, not filed here).
- Receipts here: `micro2.py`, `prof.sh`, `drive.sh`, `probe2.py`,
  `openprobe.py`, `probe.py`, `compare.py`, `times.py`, `alane.sh`,
  `aprobe.sh`, `win-micro*.jsonl`, `nash-micro.txt`, `dev-bench.txt`.
  Run root on nash removed after copying the receipts.
