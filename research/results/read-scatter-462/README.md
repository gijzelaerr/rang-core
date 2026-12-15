# read-scatter-462: direct piece reads off Unix

Branch `scatter-462` from main caa8ee3a, 2026-12-14. Issue #462, the
follow-up to #439 (`research/results/reader-reuse/README.md`). An
engineering change that must not alter results: byte-identity, timing on
glacier, no claim.

Status: **timed on glacier 2026-12-15; stays off by default.** With the
variable set, `range` reads 2.35x slower, so the rule is not met. See
"Timing (glacier, 2026-12-15)" below.

## Change

`core/src/ms.rs` `read_pieces` serves the tiled reader's ascending-row reads
(`read_ascending`). On Unix it scatters the span of a tile straight into
the output with one vectored read (#439). Off Unix it reads the span into a
reused scratch buffer and copies each piece out, so Windows keeps one copy
of every byte read. With `RANG_READ_SCATTER=1` (read once per process,
registered in `core.ENVIRONMENT`) off Unix, `read_pieces_direct` instead
merges the pieces that are adjacent both in the file and in the output into
runs and reads each run with one positioned read (`FileExt::seek_read`,
ReadFile with an offset) straight into its place: no scratch, no copy, and
the gaps between pieces are not read. Unix ignores the variable.

Not done: ReadFileScatter needs a handle opened with
`FILE_FLAG_NO_BUFFERING | FILE_FLAG_OVERLAPPED`, page-sized and page-aligned
segments and a page-aligned offset, which tile pieces (cell runs of any
length at any offset) are not; it would also bypass the page cache the
stages rely on. Truly overlapped reads (several in flight) need the file
reopened with `FILE_FLAG_OVERLAPPED` and a Windows API crate the build does
not have; the synchronous positioned reads are tried first.

Trade-off to measure: the default path makes one read call per tile span
plus a memcpy; the direct path makes one call per run. Where a tile holds
many short runs (few channels sliced from wide tiles, or rows spread across
tiles), the calls may cost more than the copy saved, so the timing must
cover both `range` (long runs) and `rows_slice` (short runs).

## Byte-identity

`direct_pieces_equal_the_span_read` (core/src/ms.rs, runs on every
platform): the direct path gives the bytes and the error message of
`read_pieces` for gaps before, between and after pieces, runs adjacent in
one sense only, 500 merged pieces, 3,000 one-byte pieces, two base offsets,
a read past the end of the file, and refuses out-of-order and overrunning
pieces. `test_read_scatter_gives_the_same_reads` (tests/test_sliced_read.py)
reruns the tiled sliced-read tests in a child with the variable set, so
Windows CI reads through the real `seek_read` path. Default path unchanged, so outputs are byte-identical with the
variable unset.

## Timing method

`read_bench.py` here: `python read_bench.py <ms> <out.json> [pairs] [repeats]`
runs the #439 read patterns (`range`, `rows`, `rows_slice`) in a child
process per arm, `off` and `on` interleaved, and records the read calls'
wall, user and system seconds (`os.times`) and the SHA-256 of the bytes,
exiting 1 if the arms' hashes differ. Suggested: a dev-smoke copy on the
same disk the stages use, 3 pairs, 3 warm repeats, then one dev-smoke stage
pair (`RANG_READ_SCATTER` unset and `1`) with `tools/dev_bench.py` for the
flag, apply and image read seconds. Turn it on by default only if `range`
and `rows_slice` both read faster and the stage hashes are equal.

## Timing (glacier, 2026-12-15)

A timing on a cut (dev-smoke), not a full-size timing. Host glacier
(Windows 11, Ryzen 7 7700X, 16 threads). Both holds were exclusive
(`tools/heavy_lock.py run` without `--slots`; it waited for an otherwise
idle host), at night:
- hold A, `read_bench.py`: 02:20:55-02:23:56;
- hold B, the stage pair: 02:24:08-02:28:37.

**Inputs.**
- The dev-smoke MS was copied to `D:\rang\outputs\20261215-scatter-462\fixtures`.
  Its source was the copy on glacier that had come from nash on
  2026-12-10. That copy's total size is the manifest's 3,761,984,045
  bytes, and none of its files is newer than the copy.
- The stage pair also needs three small inputs from nash, copied read-only:
  - the fixture's `manifest.json`;
  - run D's `cfg/`, whose `firstpass_UHF.yaml` hashes to SHA-256 4c336933;
  - the 1934-638 lsm catalogue.
- The manifest's `ms` path and the config's `lsm` path were pointed at
  these copies. Nothing else changed.

**Build and scripts.**
- Build: worktree `scatter-time-462` at main 7117cca1 (`v0.6.0-905-g7117cca1`),
  `maturin develop --release`, toolchain 1.100.1.
- Scripts: `read_pair.ps1` runs `read_bench.py <ms> read_bench_glacier.json 3 3`.
  `stage_pair.ps1 p1` runs `tools/dev_bench.py dev-smoke --threads 16`, `off`
  then `on`, with `--expect` on `off`'s `bench.json`.
- Read seconds per stage come from `phase_timer.py` (copied from
  `reader-reuse/`, through a `rang-core-timed.cmd` wrapper in the venv):
  - flag: `core_chunks.read_rows`;
  - apply: `applycal._read_chunk`;
  - image: GeMClean's own `seconds.read`.
- `compare_stages.py` and `summarize.py` produce the tables below.

**Receipts.** `read_bench_glacier.json`, `stage_pair_glacier.json` and
`runs/` (`bench.json` and `phases.jsonl` per arm, and the hold notes).

### Read patterns (`read_bench.py`, 3 pairs x 3 warm repeats, 9 warm runs per arm, s)

| pattern (bytes) | arm | wall median (min-max) | user median | sys median | hashes equal |
| --- | --- | ---: | ---: | ---: | --- |
| range (3.98 GB) | off | 1.256 (1.234-1.332) | 0.734 | 0.562 | yes |
| range | on | 2.951 (2.923-2.968) | 1.156 | 1.797 | yes |
| rows (2.75 GB) | off | 1.616 (1.581-1.687) | 0.438 | 1.188 | yes |
| rows | on | 2.245 (2.202-2.315) | 0.328 | 1.922 | yes |
| rows_slice (0.61 GB) | off | 0.328 (0.315-0.331) | 0.172 | 0.156 | yes |
| rows_slice | on | 0.228 (0.224-0.242) | 0.109 | 0.125 | yes |

- **Wall time with the variable set:**
  - `range`: x2.35 (+135 %);
  - `rows`: x1.39;
  - `rows_slice`: x0.70 (-30 %).
- **Ranges.** For every pattern, the two arms' ranges do not overlap.
- **Hashes.** Every run, cold and warm, of both arms gives the same SHA-256
  per pattern (`identical: true`).
- **Clock resolution.** On Windows, `os.times` counts user and system time
  in 15.6 ms ticks.

### Stage pair (dev-smoke, `--threads 16`, one run per arm, s)

| stage | wall off -> on | read off -> on |
| --- | --- | --- |
| flag | 20.2 -> 20.7 | 1.32 -> 3.10 (`read_rows`) |
| calibrate | 33.7 -> 35.6 | 5.00 -> 5.40 (`read_rows`) |
| apply | 7.4 -> 8.0 | 1.37 -> 2.82 (`_read_chunk`) |
| image | 25.1 -> 24.9 | 0.353 -> 0.339 (GeMClean `seconds.read`) |
| selfcal | 20.2 -> 20.0 | 0.32 -> 0.27 (`read_rows`) |

- **Hashes.** `differences: []`: every output hash of every stage is equal
  across the arms. That covers the run-directory files, the MS files and the
  flag versions.
- **Environment.** `bench.json` records `RANG_READ_SCATTER=1` in the `on`
  arm only.
- **Reads in the stages.** The flag and apply reads, which read whole
  ranges of rows, take about twice as long with the variable set. The image
  read is too small (0.35 s) to tell the arms apart.

### Verdict

**The default stays off.** The rule needs `range` and `rows_slice` both to
read faster, with equal hashes.
- Hashes are equal everywhere, and `rows_slice` is 30 % faster.
- `range` is 2.35x slower, and the flag and apply reads in the stages are
  about 2x slower.

No code changes.

Likely cause (a hypothesis, not measured: call counts were not recorded):
- The direct path makes one positioned `ReadFile` per run of pieces.
- In a full-row range, a tile's pieces are mostly not adjacent in the
  output, so the runs are short and the calls many. System time triples on
  `range` (0.56 -> 1.80 s).
- The default path makes one large read per tile span and then a memcpy,
  which costs less.

A follow-up could choose per tile: the direct path only when the pieces
cover a small fraction of the span (the `rows_slice` case). It would need
its own timing.

## Per-tile choice (issue #529, 2026-12-15, code only)

Branch `scatter-auto-529` from main c6894673. `RANG_READ_SCATTER=auto` (or
`auto:<share>`, 0 to 1, default 0.5) reads a tile's pieces directly only
where their bytes are at most that share of the tile's span, and keeps the
span read and copy elsewhere. Whole-cell reads (`range`, where the pieces
fill the span) then stay on the span path that was 2.35x faster, while
channel slices (`rows_slice`, a quarter of the span) take the direct path
that was 30 % faster. `1` still means every tile, and unset is still off.
Unknown values are off. The Rust test `scatter_share_and_the_per_tile_choice`
checks the parsing and the rule. `test_read_scatter_gives_the_same_reads`
runs the sliced-read tests in a child under `1`, `auto` and `auto:0.25`.

To measure on glacier:
`python read_bench.py <ms> <out.json> 3 3 off,1,auto:0.25,auto,auto:0.75`.
Turn `auto` on by default only if `range` and `rows` stay within noise of
`off` and `rows_slice` keeps its gain at the chosen share. The `rows`
pattern was also slower with `1` (1.62 to 2.25 s); how much of its span
its pieces cover decides which side of the share it falls on.

Timed on glacier 2026-12-15 in `research/results/read-scatter-529/`: plain
`auto` makes `rows` x1.24 slower and stays off; `auto:0.25` keeps `range`
and `rows` within noise with `rows_slice` x0.88.
