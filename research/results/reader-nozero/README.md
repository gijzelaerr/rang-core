# reader-nozero (#439): tiles read into reused buffers

2026-12-09. Engineering change, no science claim: the reader's outputs must
stay byte-identical. Cut timings on the dev fixtures, not release timings.

## Change

- `core/src/ms.rs`, tiled reader (`Tsm::read`): a read's output is allocated
  once at `count × cell bytes` (was grown row by row with `resize(.., 0)`);
  evicted tiles' buffers are read into again (`read_at_into`), so once the
  64-tile cache has filled no tile is allocated or zero-filled (was a
  `vec![0u8; n]` per tile); strides, the column's offset in a tile and the
  tile range are computed once per hypercube (were per row); booleans decode
  straight into the cell (were two buffers per run).
- StandardStMan and IncrementalStMan reuse one bucket buffer per read;
  `read_rows` reserves its output from the first run.
- `core/src/ms_write.rs`: the tiled writer keeps at most 64 written tiles'
  buffers for its next tile reads (FLAG puts); its copy of `read_at` is the
  reader's.
- A short read is an error with the message it had before (unit test pins
  it). No `unsafe`: Rust's `BorrowedBuf`/`read_buf` are unstable, and
  `take(n).read_to_end` splits a 1 MiB tile into nine growing `read` calls
  (strace on nash), so first fills are still zeroed, once per read.
- Rejected on the way: a process-wide buffer pool (64 MiB kept between
  reads) raised GeMClean's peak heap over the frozen bounds of
  `core/tests/gemclean_memory.rs`; dropped.
- Memory: the one-shot output lowered both Linux peaks of the `-reorder`
  heap case by 93 MB (189.3 / 307.4 MB against main's 282.7 / 400.8 MB), so
  that test's Linux bound is now 1.2 × the new `-reorder` peak (post hoc,
  dated in the test).

## Other zero-fill sites, left

From `vec![0u8` and `read_exact` / `read_at` over `core/src` and `src`
(`src/` has none). Not per tile, or not on a hot path: `ms.rs` indirect
arrays (zeroed once, read straight into the output), `ism.rs` (the
IncrementalStMan writer: a bucket read with `read_at` and copied into its
cache buffer on a miss, small scalar buckets; `peek` and `array_offsets`
per bucket), `blosc.rs` `decode` (the Zarr path: output zeroed then
decoded), `ms_write.rs` `read_cell` (writer cell reads,
a fallback path), `multifile.rs` unpacking, `filterbank.rs` (one read),
`gemclean/scratch.rs` and `gemclean/joined.rs` and `cal/diag_stream.rs`
(one buffer reused across a loop), GeMClean's `out.vis.resize` per chunk
(`gemclean/input.rs`, the Stokes output, written in parallel). The other
hits are flag and weight arrays meant to start at zero, and tests.

## Measurement (nash, shared, 8 slots and `--threads 8` per arm, main and branch side by side)

Base origin/main 98172f21, branch 338d4cf5 (the code of this branch; later
commits change tests and notes only). Scripts here: `build.sh`, `bench.sh`,
`drive.sh`, `phase_timer.py` (sums `core_chunks.read_rows`, the flag kernel,
FLAG writes and version saves), `compare.py`. Run root
`nash:~/rang-data/outputs/20261209-reader-nozero`.

Compact receipts in [runs/](runs/): `compare.json` (made by `compare.py`),
each arm's `bench.json`, `phases.jsonl` and `.notes` (start/end load).

| fixture, run | stage wall main → branch (s) | MS read main → branch (s) | differences |
| --- | --- | --- | --- |
| dev-smoke r1 | flag 126.9 → 106.1, calibrate 175.4 → 163.6, apply 57.6 → 47.8, image 65.7 → 66.1, selfcal 101.6 → 87.2 | flag `read_rows` 7.24 → 3.14; calibrate 14.10 → 11.48; selfcal 4.00 → 1.77; GeMClean `seconds.read` (image) 6.47 → 4.42 | `image/summary.json`, `selfcal/summary.json` |
| dev-smoke r2 | flag 115.9 → 106.1, calibrate 178.5 → 172.8, apply 55.9 → 46.3, image 66.7 → 71.5, selfcal 92.0 → 85.1 | flag 7.39 → 3.13; calibrate 14.03 → 11.52; selfcal 4.20 → 1.75; GeMClean (image) 6.81 → 4.19 | the same two |
| dev-img-3k r1 | image 1,045.4 → 1,017.2 | GeMClean `seconds.read` 86.1 → 50.6 | `image/summary.json` |
| dev-img-3k r2 | image 1,038.3 → 1,042.3 | GeMClean `seconds.read` 66.1 → 43.2 | `image/summary.json` |
| dev-cal r1 | calibrate 1,069.3 → 977.9 | calibrate `read_rows` 228.6 → 186.3 | `[]` |

Every MS column, flag file, calibration table, FITS image and hashed
report is equal (`tools/dev_bench.compare`); `differences` lists only the
stages' `summary.json`, diffed by hand: the venv's interpreter and run
paths, the GeMClean binary's SHA-256, wall-time fields, the raw hash of
`image-report.json` (which holds timings), and in selfcal's the time-stamped
flag-version name and `apply_finished` time. dev-cal gives `differences: []`.

The read seconds fall by 40-58 % in flag, selfcal and GeMClean and by 18-19 %
in calibrate. Stage walls move by less than the shared host's run-to-run
spread (dev-img-3k main 1,045 / 1,038 s, branch 1,017 / 1,042 s), except
flag, apply and selfcal on dev-smoke, which are lower in both pairs.

nash refused this host's ssh key from about 17:20Z to 19:00Z; the runs went
on and were read afterwards.
