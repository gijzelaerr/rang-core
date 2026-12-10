# Apply setup (#457): one flag-version save, not two; its table creation 7x cheaper; the apply wall unchanged within noise

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `apply-setup`; the code is 008eb459 (one change
to `core/src/ms_write.rs`), the arms ran at cd645a38 (the same Rust, plus
`tools/dev_bench.py` hashing the flag versions). Base arm:
origin/writer-spans 88433209 (#442, merged into main as d493b002 while this
ran; the branch was then merged with main e03a0f94). Host nash, shared, 8
slots and 16 GB per job (`heavy_lock.py run --slots 8 --mem 16`), nice 19 /
ionice -c3, `--threads 8`. Two lanes ran at once (dev-smoke and dev-cal), and
the quick check ran beside them. Load was 7-15. These are **cut timings**.

## 1. What the issue's three parts are (measured first)

`probe.py` wraps, without changing rang's code, the flag-version save
(`flagversions.save`, `_create`, `_differs`, `_digest`), `WriteBack.begin`,
`ensure_column`, `write` and `write_flags`, every table `getcol` and
`putcol` (tagged MS or flag version), `_field_angles` and the chunk loop. It
records inclusive wall and thread CPU per call path. `probe.sh` applies a
fresh copy of a prepared MS. `prep.sh` ran dev-smoke `flag calibrate` and
dev-cal `calibrate` with `--keep`. The copy includes the MS's
`.flagversions` and its run directory. `phases.py` sums the records into
`phases.log`.

- **One save, not two.** In a real apply, `rang_original` already exists
  (the flag stage, or calibrate on dev-cal, saved it), so
  `stage_version`'s `backup_flags` takes 0.00 s. The one save is the
  stage's `rang_apply_<time>` inside `WriteBack.begin`. The issue's 8.4 s
  "flag backup" plus 8.2 s "`WriteBack.begin`" came from #450's probe,
  which copied the MS without its `.flagversions`, so `rang_original` was
  saved again.
- **No column is created.** `WriteBack.begin` is the save plus a lock (0.00
  s). `CORRECTED_DATA` exists after calibrate on both fixtures. The
  `ensure_column` time is 0.00 s and `addcols` is never called (no
  `addcols` record in any probe's `phases.json`). Read from the code, not
  measured: the MS writer's `addcols` of a tiled column builds its one
  hypercube in one step (`add_column_in`), not per row.
- **Writer CPU is hidden.** With #442 the MS writes are one
  `CORRECTED_DATA` and one `FLAG` putcol per row chunk: 3 chunks on
  dev-smoke and 19 on dev-cal. The putcol CPU is 1.9-2.4 s and 12-13.5 s.
  `WriteBack.write`'s flush adds 2 s of wall at 0 CPU on dev-smoke (waiting on
  the disk). The chunk loop is compute-bound: the worker's compute is
  11.3-12.7 s on dev-smoke and 92-97 s on dev-cal, against the MS thread's
  reads and writes of about 7 s and 50-57 s. Fewer or larger writer calls
  would gain nothing. **Not built.**
- **Where the save's time went** (base, dev-smoke, 298,809 rows):
  `_create` 1.81 s of the 3.81 s save. Read back and compare 0.80 s, the MS
  FLAG read 0.61 s, digests 0.18 s, the version's putcol 0.38 s. A py-spy
  `--native` profile of `_create` alone (`createbench.py`, three creates,
  outside the lock) put 84 % of it in `TsmW::extend_file`. For each new row
  of a TiledShapeStMan, `set_shape` extended the cube by one row, and
  `extend_file` opened, `statx`ed and closed the tile file even when the
  extension added 0 bytes (the row fell in the last tile).
- **A file-copy backup is not byte-identical.** The flag version's FLAG is a
  TiledShapeStMan `TiledFlag` tile file of 38,273,024 bytes on dev-smoke.
  The MS's FLAG tile file (`table.f13_TSM0`) is 38,248,448 bytes. The
  manager and the tiling differ, so copying the MS's files cannot give the
  version's bytes. **Not built.**

## 2. What changed

`TsmW::extend_file` keeps each tile file's length on disk as it last set or
read it (`sized`). If an extension leaves the file within that length, it
opens nothing. Otherwise it opens, sets the length and records it, as before.
The two `File::create` calls that make a new tile file clear its entry. The
file lengths and every byte written are unchanged. Only the per-row
`open`/`statx`/`close` is gone. Every flag-version save uses this path
(`flagversions._create`), as does every table the writer creates with rows
in a TiledShapeStMan. The flag stage saves two versions (`rang_original`
and `rang_flag_<time>`), and calibrate, apply and selfcal each save one.

`tools/dev_bench.py` now also hashes `<ms>.flagversions` per stage
(`flagversions_sha256`, compared like `ms_sha256`). Before, it hashed only
the MS. Version names carry the save time, so the time is written as
`<time>` in paths, `table.dat` and the version list. Tile files over 1 MiB
are hashed as they are. The write-back journal `rang-writeback.json` is
hashed as JSON without its pid, host and times, and with its version name
untimed. That last part came after the arms (see section 3).
`tests/test_dev_bench.py` covers it.

## 3. Identity

| pair (base 88433209, branch cd645a38) | `differences` | after `recheck.py` |
| --- | --- | --- |
| dev-smoke m1 / b1, all stages | `image/summary.json`, `selfcal/summary.json`, `rang-writeback.json` per stage | `[]` |
| dev-smoke m2 / b2, all stages | the same | `[]` |
| dev-cal m1 / b1, `--stages calibrate apply` | `rang-writeback.json` per stage | `[]` |

Every MS file after every stage, every table, image and report, and every
flag-version file (`table.dat`, `table.f0`, `table.f0_TSM1`, `table.f1`,
`table.info` of `rang_original` and each stage's version, and
`FLAG_VERSION_LIST`) are equal. dev-cal has 17 flag-version files after
apply and dev-smoke 27 after selfcal.

The two summaries differ only in the interpreter's worktree path,
`gemclean_sha256` (the extension's hash) and the embedded hash of
`image-report.json`. That last hash contains the path, and dev_bench hashes
the report file itself as equal. With the path swapped and those two keys
dropped, both summaries are equal (`recheck.py`, `recheck.log`).

`rang-writeback.json` is the write-back journal (pid, host, start and end
times, the time-named version). The arms' dev_bench (cd645a38) hashed it
raw, so it differed between any two runs: base against base (dev-smoke m2
against m1) gives the same five differences and nothing else (`recheck.log`).

## 4. Cut timings

Apply probes (`probe/<arm>`, `phases.log`). Arms interleaved m, b, m, b, m, b
per fixture. Wall s, except where marked.

| fixture | arm | apply wall | flag-version save (`fv.save`) | of which `_create` | `fv.save` CPU | peak RSS GiB |
| --- | --- | --- | --- | --- | --- | --- |
| dev-smoke | base | 20.6 / 20.2 / 21.5 (and 20.6 / 20.7 in two earlier base probes) | 3.79 / 3.83 / 3.89 | 1.78 / 1.83 / 1.84 | 3.8-3.9 | 4.9-5.2 |
| dev-smoke | branch | 26.2 / 20.5 / 20.3 | 8.21 / 2.76 / 2.38 | 0.24 / 0.28 / 0.24 | 2.2-2.4 | 4.9-5.2 |
| dev-cal | base | 118.6 / 118.9 / 122.1 | 16.66 / 16.57 / 16.55 | 3.35 / 3.31 / 3.30 | 16.6 | 5.76-5.77 |
| dev-cal | branch | 115.2 / 121.9 / 119.3 | 14.32 / 16.56 / 14.55 | 0.43 / 0.43 / 0.44 | 13.5-14.3 | 5.77 |

- **The save's table creation is 7.5x cheaper.** dev-smoke 1.82 -> 0.25 s
  and dev-cal 3.32 -> 0.43 s per save. The save's CPU falls by 1.4-1.6 and
  2.3-3.2 s.
- **The save's wall falls less, and the apply stage's wall does not move
  beyond noise.** Median save 3.83 -> 2.76 s (dev-smoke) and 16.57 ->
  14.55 s (dev-cal). Apply means: dev-smoke 20.8 against 22.3 s (20.8
  against 20.4 s without the first branch run), dev-cal 119.9 against
  118.8 s. In 2 of the 6 branch saves the wall exceeds the CPU (8.21 s
  against 2.24 s in b-dev-smoke-1, 16.56 against 14.25 s in b-dev-cal-2).
  The extra time is in parts the probe does not wrap (the version's
  flush, close, rename and fsyncs). Its cause was not measured. Base runs
  stall the same way elsewhere: dev-smoke m1's apply took 81.1 s at 53 %
  CPU while the other lane copied 61 GB.
- **The remaining save** on dev-cal (14.3 s) is the MS FLAG read 4.4 s,
  the version's read-back 4.4 s plus 1.3 s of digests, write-side digests
  1.3 s, the version's putcol 1.4 s and its flush 0.8 s. The read-back and
  fsyncs are the save's durability design (E5-42): a version is listed
  only once it reads back equal.

dev_bench stage walls (`runs/<arm>/bench.json`; s; peak RSS GB in brackets):

| arm | flag | calibrate | apply | image | selfcal |
| --- | --- | --- | --- | --- | --- |
| dev-smoke m1 | 83.8 (1.89) | 128.5 | 81.1 (4.65) | 62.8 | 79.1 |
| dev-smoke b1 | 81.9 (1.89) | 130.9 | 20.0 (5.16) | 64.2 | 69.5 |
| dev-smoke m2 | 83.4 | 128.1 | 20.6 (5.16) | 62.9 | 70.4 |
| dev-smoke b2 | 79.8 | 212.6 | 21.2 (4.65) | 63.3 | 72.2 |
| dev-cal m1 | - | 810.3 (5.45) | 122.7 (5.72) | - | - |
| dev-cal b1 | - | 834.8 (5.45) | 118.3 (5.73) | - | - |

The flag stage saves two versions and is 2-4 s shorter in both pairs, close
to the two creates saved (2 x 1.6 s of CPU). That is within this host's
noise. m1's apply (81.1 s at 53 % CPU) and b2's calibrate (212.6 s) are I/O
stalls during the other lane's 61 GB dev-cal copies. Peak RSS is unchanged.

## 5. Verdict

- Shipped: the tile-file length cache. It is a small, byte-identical cut
  of 1.5-3 s CPU per flag-version save, in every writing stage. The apply
  wall gain on these cuts is within noise.
- Measured, not built: a file-copy backup (not byte-identical), column
  creation (not on the apply path; already one step), and fewer or larger
  writer calls (the loop is compute-bound; writer CPU is hidden).
- Reframed: the issue's 16.6 s was a probe artifact (two saves). A real
  apply has one save, 3.8 s on dev-smoke and 16.6 s on dev-cal on the base.

Quick check: `python3 tools/check_all.py --quick` in a nash worktree at
cd645a38 under the heavy lock (8 slots, 16 GB): PASS in 1931 s
(`check.DONE`). The later commits change only `tools/dev_bench.py`, its test
and this note, plus the merge of main e03a0f94. The arms and the check
predate that merge. After it, `git diff origin/main HEAD --stat` lists only
`core/src/ms_write.rs`, `tools/dev_bench.py`, `tests/test_dev_bench.py`,
`CHANGELOG.md`, `research/tool-timings.md` and this directory, and CI ran
on it.

The pushed `flagversion_hashes` (journal included) was run on the probe
copies after apply (m-1, b-1, m-2, b-2 of each fixture): 22 files per
dev-smoke copy and 17 per dev-cal copy, all equal to m-1's
(`journal-check.log`). This is the real-data test of the journal hashing:
the arms' dev_bench predates it.

## For the coordinator

- Follow-ups, not filed (the brief said not to touch GitHub):
  - The apply chunk loop's compute: 92-97 s of dev-cal's 115-122 s apply.
    It is now the long side, so #450 step 2 (the NumPy work into the Rust
    kernel) is worth measuring again.
  - The save's remaining CPU on dev-cal: two FLAG reads (MS and read-back)
    of 4.4 s each and 2.6 s of SHA-256 digests. Options: one digest in
    Rust, or overlapping the read-back.
  - Where the save's unwrapped wall goes (flush, close, rename, fsyncs)
    when it exceeds its CPU, as in 2 of 6 branch saves here: not measured.
- `tools/dev_bench.py` now compares flag versions. A bench.json made before
  this change has no `flagversions_sha256`, so `--expect` against an old
  run lists every flag-version file as absent.

## Files

`probe.py`, `probe.sh`, `prep.sh`, `venv.sh`, `arm.sh`, `lane.sh`,
`lane-setup.sh`, `lane-probe-base.sh`, `lane-venv-branch.sh`, `check.sh`
(nash scripts). `phases.py` and `phases.log` (probe summary). `recheck.py`
and `recheck.log`. `createbench.py` (the `_create` profile, outside the
lock: no timing in this note rests on it). `dev-cal-targets.json`.
`prep-*/bench.json`, `runs/<arm>/` (`bench.json`, `*.time`), `*.notes`,
`probe/<arm>/` (`phases.json`, `apply.time`, `notes`). The nash run root
(`~/rang-data/outputs/20261210-apply-setup`, MS copies included) and the
three nash worktrees (`apply-setup-base`, `apply-setup`,
`apply-setup-check`) are removed after the push.
