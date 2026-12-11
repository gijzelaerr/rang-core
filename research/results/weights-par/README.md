# weights-par (#470): imaging weight passes on the thread pool

2026-12-11. Engineering change, no science claim: outputs must stay
byte-identical. Cut timings on the dev fixtures (host nash, shared 8 slots),
not release timings.

## Change (`core/src/weights.rs`, commit 1feb25c1)

- `WeightGrid::grid_rows`: in blocks of 2^20 samples, each sample's cell is
  found on the pool (`cell_of`, the same `uv_to_xy` and `within` as
  `grid_sample`); then the grid is cut into one band of cells per thread and
  each band adds the block's samples that fall in it, in row and channel
  order, while one task sums the total in the same order. Every cell and the
  total see the serial loop's additions in the serial order, so they are its
  sums bit for bit at any thread count. Each band scans the whole block, so
  the scatter's CPU time grows with the thread count; only the cell search
  divides.
- `rank_filter`: the rows of the new grid are filled on the pool (each cell
  reads the unfiltered grid).
- `lookup_rows`: rows looked up on the pool.
- Not touched (issue #470 names them too): `apply_tapers`,
  `stokes_i_from_linear`.

## Decision rule (written before the timing runs below were read)

Written after the previous session's single profiled run (section "Earlier
profile") had been seen, before any run of this session's timing block.

- Identity first: the unit test at 1, 2 and 8 threads, every FITS of the
  dev-smoke uniform run, `differences` of `tools/dev_bench.py` dev-smoke and
  dev-img-3k limited to files that name the build (`summary.json`), and the
  output-hash gate. Any other difference: stop.
- Pays: the median of the branch's GeMClean weights phase (`seconds.weights`
  of the image report) on dev-img-3k, 3 runs per arm interleaved, is below the
  lowest of main's three runs. The image-stage wall is reported but not
  decisive: the expected gain (about 9 s) is below its run-to-run scatter
  (about 15 s, `research/tool-timings.md`, #440 and #453 rows).
- Otherwise it is pushed as a null result.

(Committed in a759750f before the timing block's results were read.)

## Earlier profile (previous session, one run per arm, not this block)

Profiling builds of main 135d3a53 and of 135d3a53 + 1feb25c1, each with only
timing lines added (`PROF`, patch diff checked against 1feb25c1: the only
lines beyond the commit are timers and prints), GeMClean on dev-img-3k
(3,072² at 3″, Briggs -0.3, `-niter 0`, 8 channels out joined, `-j 8`):

| pass | main s (CPU s) | branch s (CPU s) |
| --- | --- | --- |
| `grid_rows` | 6.91 (6.91) | 4.34 (18.69) |
| `rank_filter` | 0.33 (0.32) | 0.12 (0.60) |
| `lookup_rows` (+ alloc) | 6.66 (6.66) | 0.84 (6.69) |
| `gridding_weights_tapered` (MF) | 19.5 | 9.6 |
| weights phase (report) | 37.4 | 28.0 |

449,971,200 visibilities, grid 3,688², 636,050 nonzero cells. Every FITS of
the two runs equal (`cmp`). Their read times (157 s and 6.6 s) and walls
reflect the page cache, not the change, and are not used.

## Runs (this session, 2026-12-11, host nash)

`nash.sh` and `drive.sh` in run root `~/rang-data/outputs/20261210-weights-par`
(removed afterwards). Arms: main 517f1151; branch f4b8d5de (1feb25c1 with
origin/main 517f1151 merged in). Release wheels (`maturin 1.16.0`, `--locked`)
into one venv per arm. Every run under `heavy_lock.py run --slots 8 --mem 16`
(dev-img-3k: `--mem 24`), nice 19, ionice -c3, `--threads 8`. Another user
job (8 slots) shared the host for part of the dev-img-3k block; load 4-8 at
its end. Receipts in `nash/`: `bench.json`, the bench logs and each run's
GeMClean `image-report.json`, `unit.log`, the uniform runs' logs, reports and
FITS SHA-256 list, `drive.log`, and the earlier profile's logs and patches
(`nash/prof/`).

## Identity

- `cargo test --release --locked --lib weights::` on nash:
  `parallel_passes_equal_serial_bit_for_bit ... ok`, 9 of 9 passed (grid
  cells, total, rank-filtered and tapered grids, every looked-up weight, at
  1, 2 and 8 threads; Briggs, uniform, natural; blocks of 1, 7, 1,000 and
  2^20 samples).
- GeMClean `-weight uniform` on a copy of dev-smoke (field 3, 1,536² at 6″,
  2 channels joined, `-niter 2000 -auto-threshold 3`): all 15 FITS equal
  (`cmp`, and `nash/uniform-sha256.txt`: 15 hashes, each twice).
- `tools/dev_bench.py dev-smoke` (whole chain, image with D's Briggs 0.5):
  `differences` only `image/summary.json` and `selfcal/summary.json`, which
  name the venv and the binary's SHA-256; equal after that normalisation
  (`summary_equal.py`, copied from gemclean-read-floor). All 18 image and 76
  selfcal hashes equal.
- `tools/dev_bench.py dev-img-3k` (3,072², 8 channels, D's multiscale):
  every branch run against main-1: only `image/summary.json`, equal after
  normalisation; all 48 image hashes equal. main-2 and main-3: `[]`.
- Output-hash gate: PASS in the quick check below.

## Timing (cut timings, nash shared)

dev-img-3k, interleaved M1 B1 B2 M2 M3 B3, GeMClean report `seconds`:

| run | weights s | GeMClean wall s | image stage s (bench) |
| --- | --- | --- | --- |
| main-1 | 33.53 | 997.1 | 1,009.5 |
| branch-1 | 29.26 | 972.7 | 986.1 |
| branch-2 | 29.39 | 970.9 | 984.9 |
| main-2 | 30.51 | 973.4 | 985.9 |
| main-3 | 30.33 | 972.1 | 984.8 |
| branch-3 | 24.19 | 963.7 | 975.9 |

- Weights phase median 30.51 -> 29.26 s (-1.25 s, -4 %); branch median below
  main's lowest run (30.33 s), so the rule's "pays" holds, by 1.07 s.
- Share of imaging: the weights phase is 3.1 % of GeMClean's wall on main
  (30.5 of 973 s) and 3.0 % on the branch. Wall median 973.4 -> 970.9 s and
  image stage 985.9 -> 984.9 s: within run-to-run noise (main's own spread
  is 25 s).
- Peak RSS 18.08-18.09 GB in both arms (unchanged).
- dev-smoke (one run per arm): weights 2.59 -> 1.82 s, GeMClean wall 56.4 /
  56.5 s. Uniform on dev-smoke: weights 2.77 -> 1.97 s, wall 29.6 -> 28.0 s.
- The gain is far smaller than the earlier profile's (37.4 -> 28.0 s). That
  profile was one run per arm on an older main (135d3a53) with `-niter 0`.
  This block's main is faster (about 30.5 s), and the three passes are only
  part of the phase: `gridding_weights_tapered` spends about 5.6 s outside
  them and the per-group split about 17 s (profile). The `grid_rows` scatter
  costs 18.7 CPU s at 8 threads for 4.3 s wall, because every band scans the
  whole block.

## Quick check

`python3 tools/check_all.py --quick` on nash in a worktree of ed606920 (the
measured code plus these notes; nice 19, ionice -c3, the check's own lock):
PASS in 1,995 s. Root and core Rust tests (423 passed), pytest 2,584
passed / 81 skipped, gain-hash gate PASS, output-hash gate PASS (40.8 s,
linux-x86_64, reference 6052f6ab). The full check with the oracle
and archive gates is left to the coordinator's merge check.

## Verdict

Kept: byte-identical everywhere it was checked. The weights phase is 1.25 s
(4 %) faster at the median on dev-img-3k, passing the rule written
beforehand by 1.07 s. The image-stage gain is not resolved, and the phase is
3 % of imaging, so the most it could ever save is about 3 %.

## For the coordinator

- Open in #470: `apply_tapers` (0.000 s with no taper set) and
  `stokes_i_from_linear` are still serial. The phase's larger costs are
  outside the three passes: the per-group channel split in
  `gemclean/cli.rs::split_channels` (about 17 s of the about 30 s on
  dev-img-3k, profile) and the rest of `gridding_weights_tapered`.
- `grid_rows`' band scan costs CPU that grows with the thread count. A
  stable counting sort of cell indices by band would bound it.
