# weights-split-496 (#496): GeMClean's weights phase without the per-channel copies

2026-12-11. Engineering change, no science claim: outputs must stay
byte-identical. Cut timings on the dev fixtures (host nash, shared 8 slots),
not release timings.

## Profile before the change (main 37cc0ca6 = origin/main + #470)

One profiling build of 37cc0ca6 with timers only (`prof/base-prof.patch`),
GeMClean on dev-img-3k (3,072² at 3″, Briggs -0.3, `-niter 0`, 8 channels
out joined, MF weighting, `-j 8`; 439,425 rows × 1,024 channels =
449,971,200 visibilities), `prof/base-1.out`:

| part | s |
| --- | --- |
| `imaging_weights_tapered` (grid_rows 4.24, finish + rank filter + taper 0.17, lookup 0.81) | about 5.3 |
| `gridding_weights_tapered`: products and counters (serial) | 4.43 |
| `split_channels`: 8 output channels one after the other | 15.06 |
| of which gather vis + weight / gather gridding weights / counters / uvw clone / compaction | 7.3 / 4.1 / 1.5 / 0.06 / 1.1 |

(The profile's `imaging_weights` line, 11.28 s, includes a serial pass of
about 6 s that counted samples per band for this table; it is not in the
code.) `grid_rows`' scatter: with one band of cells per thread, 91 % of the
samples fall in band 0 (409.4 M of 450.0 M; uv coverage is densest at
small v, the grid's first rows), so the parallel scatter was serial in
effect while every thread scanned every sample.

## Change

- `split_channels` (`core/src/gemclean/cli.rs`): each output channel is
  gathered straight from the Stokes I data into its kept rows: one serial
  pass finds the kept rows (a nonzero gridding weight in the channel) and
  sums the counters in row and channel order, then the kept rows' uvw,
  visibilities and gridding weights are filled on the pool into vectors of
  their final size. No per-channel copy of all rows, no uvw clone, no
  compaction. With MF weighting the full `rows × nchan` gridding-weight
  array is no longer formed: the product `weight × imaging weight` is taken
  where it is read, and the output channels are built on the pool. The
  per-channel-weights path (`-no-mf-weighting`) keeps its loop over
  channels with the same gather.
- `gridding_weights_tapered` (`core/src/gemclean/input.rs`): products on the
  pool; the counters stay one serial sum beside them (`rayon::join`).
- `WeightGrid::grid_rows` (`core/src/weights.rs`): each thread's run of a
  block sorts its samples into bands of grid rows (about 32 bands per
  thread over the half of the grid samples reach), keeping their order;
  each band then adds its samples run by run. Each cell sees the serial
  order, and the scatter's work no longer grows with the thread count.

Every sum keeps the serial order, so outputs are to be equal bit for bit.

## Decision rule (written before any timing run of the branch)

Written after the profile above (main only) had been seen, before any
timing run of the branch.

- Identity first: the unit tests at 1, 2 and 8 threads
  (`split_channels_equals_reference_bit_for_bit` against a copy of the
  earlier `split_channels` and serial counters, MF and per-channel weights,
  Briggs, uniform, natural with a taper, the empty-channel error;
  `parallel_passes_equal_serial_bit_for_bit` for `grid_rows`); every FITS
  of GeMClean on dev-smoke with `-weight uniform` (MF) and with
  `-weight briggs 0 -no-mf-weighting` (per-channel weights, not covered by
  the bench fixtures); `tools/dev_bench.py` dev-smoke and dev-img-3k
  `differences` limited to `summary.json` files that name the build; the
  output-hash gate. Any other difference: stop.
- Pays: the median of the branch's GeMClean weights phase (`seconds.weights`
  of the image report) on dev-img-3k, 3 runs per arm interleaved
  (M1 B1 B2 M2 M3 B3), is below the lowest of main's three runs. The image
  stage wall is reported but not decisive (run-to-run scatter about 15-25 s).
- Peak RSS must not rise above main's.
- Otherwise it is pushed as a null result.

## Results so far (2026-12-11, incomplete)

Run root on nash `~/rang-data/outputs/20261211-weights-split-496`, `drive.sh`
and `nash.sh` here. Arms: main 37cc0ca6, branch acd061f9 (release wheels,
`maturin 1.16.0`, `--locked`; builds 384 / 382 s). Every run under
`heavy_lock.py run --slots 8 --mem 16` (dev-img-3k: `--mem 24`), nice 19,
ionice -c3, `--threads 8`.

Identity, all equal so far:

- `cargo test --release --locked --lib -- weights:: split_channels` on nash:
  10 of 10 passed, including `split_channels_equals_reference_bit_for_bit`
  and `parallel_passes_equal_serial_bit_for_bit` (306.7 s with build).
- GeMClean on a copy of dev-smoke (field 3, 1,536² at 6″, 2 channels joined,
  `-niter 2000 -auto-threshold 3`): `-weight uniform` (MF) 15 of 15 FITS
  equal (`cmp`), weights 1.98 -> 0.89 s; `-weight briggs 0
  -no-mf-weighting` (per-channel weights) 15 of 15 FITS equal, weights
  1.86 -> 1.49 s.
- `tools/dev_bench.py dev-smoke`: `differences` only `image/summary.json`
  and `selfcal/summary.json`, equal after `summary_equal.py` (copied from
  weights-par). GeMClean weights 1.92 -> 0.84 s (image stage), wall 57.9 ->
  56.7 s.
- `tools/dev_bench.py dev-img-3k`: branch-1 and branch-2 against main-1 only
  `image/summary.json` (normalised comparison pending); main-2, main-3: none.
- Output-hash gate: PASS in the quick check (glacier, below).

Timing, dev-img-3k, interleaved M1 B1 B2 M2 M3 B3, GeMClean report `seconds`:

| run | weights s | GeMClean wall s | image stage s | peak RSS GB | weights-phase RSS peak GB |
| --- | --- | --- | --- | --- | --- |
| main-1 | 25.26 | 963.4 | 976.4 | 19.43 | 16.51 |
| branch-1 | 9.22 | 943.5 | - | 19.41 | 14.50 |
| branch-2, main-2, main-3, branch-3 | not read | | | | |

The block ran to at least branch-3's start (16:22); from about 16:35 ssh to
nash refused the session's key, so the last four reports, the decision
rule's verdict and the post-block profiles (`prof/branch-prof.patch`,
queued after `DONE`, marker `PROF-DONE`) are not read yet. Fill the table
with `python table.py <run root>/bench/dev-img-3k` after copying each run's
`run/image/ILTJ153010/image-report.json` to `<run>/image-report.json`.

## Quick check

`python tools/check_all.py --quick` on glacier (Windows, the check's own
lock) on 7dc53826: PASS in 1,918 s. Root Rust 23 and core 428 passed,
clippy, pytest 2,537 passed / 152 skipped, gain-hash gate PASS, output-hash
gate PASS (33.7 s, win32-amd64, reference 079b840a), Linux leg 167 passed.
CI on 7dc53826: `tests` and `docs` green. The full check with the oracle and
archive gates is left to the coordinator's merge check.
