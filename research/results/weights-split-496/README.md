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

## Results (run 2026-12-11, read 2026-12-12)

Run root on nash `~/rang-data/outputs/20261211-weights-split-496` (removed
after the read; receipts in `nash/`), `drive.sh` and `nash.sh` here. Arms:
main 37cc0ca6, branch acd061f9 (release wheels, `maturin 1.16.0`,
`--locked`; builds 384 / 382 s). The later branch commits change notes and
scripts only (`git diff acd061f9 HEAD -- core src python` is empty). Every
run under `heavy_lock.py run --slots 8 --mem 16` (dev-img-3k: `--mem 24`),
nice 19, ionice -c3, `--threads 8`; host nash, shared.

Identity, all equal:

- `cargo test --release --locked --lib -- weights:: split_channels` on nash:
  10 of 10 passed, including `split_channels_equals_reference_bit_for_bit`
  and `parallel_passes_equal_serial_bit_for_bit` (306.7 s with build,
  `nash/unit.log`).
- GeMClean on a copy of dev-smoke (field 3, 1,536² at 6″, 2 channels joined,
  `-niter 2000 -auto-threshold 3`): `-weight uniform` (MF) 15 of 15 FITS
  equal (`cmp`), weights 1.98 -> 0.89 s; `-weight briggs 0
  -no-mf-weighting` (per-channel weights) 15 of 15 FITS equal, weights
  1.86 -> 1.49 s (`nash/gem`, `nash/drive.log`).
- `tools/dev_bench.py dev-smoke`: 307 hashed items in five stages (45 FITS);
  `differences` only `image/summary.json` and `selfcal/summary.json`, equal
  under `summary_equal.py` (weights-par's, with a guard for a stage neither
  run has). GeMClean weights 1.92 -> 0.84 s (image stage), wall 57.9 ->
  56.7 s.
- `tools/dev_bench.py dev-img-3k`, six runs: 48 hashed items each (45 FITS).
  main-2 and main-3 against main-1: 0 differences. branch-1, branch-2 and
  branch-3 against main-1: `image/summary.json` only, the same hash in all
  three, equal under `summary_equal.py` (`nash/summary-equal.txt`).
- The three profile runs (`-niter 0`, timers-only builds of both arms):
  45 of 45 FITS with equal SHA-256 between base-1, base-2 and branch-1
  (`nash/prof/fits-sha256.txt`).
- Output-hash gate: PASS in the quick check (glacier, below).

Timing, dev-img-3k, interleaved M1 B1 B2 M2 M3 B3, GeMClean report `seconds`
(`table.py`; cut timings, host nash, shared 8 slots):

| run | weights s | GeMClean wall s | image stage s | peak RSS GB | weights-phase RSS peak GB |
| --- | --- | --- | --- | --- | --- |
| main-1 | 25.26 | 963.4 | 976.4 | 19.43 | 16.51 |
| branch-1 | 9.22 | 943.5 | 955.7 | 19.41 | 14.50 |
| branch-2 | 9.13 | 943.1 | 955.4 | 19.41 | 14.50 |
| main-2 | 29.84 | 965.5 | 978.7 | 19.42 | 16.50 |
| main-3 | 27.62 | 965.7 | 981.5 | 19.42 | 16.51 |
| branch-3 | 7.55 | 951.1 | 964.1 | 19.43 | 14.49 |

| | main (3 runs) | branch (3 runs) |
| --- | --- | --- |
| weights s, median (range) | 27.62 (25.26-29.84) | 9.13 (7.55-9.22) |
| GeMClean wall s, median | 965.5 | 943.5 |
| image stage s, median | 978.7 | 955.7 |
| peak RSS bytes | 19,427,536,896 / 19,422,605,312 / 19,424,133,120 | 19,413,860,352 / 19,413,999,616 / 19,425,234,944 |
| weights-phase RSS peak GB | 16.50-16.51 | 14.49-14.50 |

Profiles after the block (`prof/branch-prof.patch`, timers only, `-niter 0`,
`nash/prof`), weights phase by part:

| part | base-2 s | branch-1 s |
| --- | --- | --- |
| `grid_rows` / finish + rank filter + taper / lookup | 4.45 / 0.16 / 0.80 | 4.49 / 0.17 / 0.80 |
| gridding-weight products and counters | 5.19 | in the split |
| split into 8 output channels | 19.48 (one after the other) | 2.60 (pool; imaging weights before it 5.47) |
| weights phase as printed | 37.30 (with the profile's own counting pass, about 6 s) | 8.86 |

Null within the change: `grid_rows`' wall did not move with the band sort
(4.45 -> 4.49 s at 8 threads; base-1 4.24 s). Its CPU time, the cost #470
named (18.7 CPU s), was not measured here. The gain is the split and the
gridding-weight products.

## Quick check

`python tools/check_all.py --quick` on glacier (Windows, the check's own
lock) on 7dc53826: PASS in 1,918 s. Root Rust 23 and core 428 passed,
clippy, pytest 2,537 passed / 152 skipped, gain-hash gate PASS, output-hash
gate PASS (33.7 s, win32-amd64, reference 079b840a), Linux leg 167 passed.
CI on 7dc53826: `tests` and `docs` green. The full check with the oracle and
archive gates is left to the coordinator's merge check.

## Verdict

Kept by the rule written beforehand (cut timings, host nash, shared 8 slots).

- Identity: every check equal (10 unit tests, 30 dev-smoke GeMClean FITS,
  dev-smoke bench, six dev-img-3k runs, 45 profile FITS).
- Pays: the branch's median weights phase, 9.13 s (9.22 / 9.13 / 7.55), is
  below the lowest of main's three, 25.26 s (25.26 / 29.84 / 27.62).
  Median against median 27.62 -> 9.13 s, 3.0 times faster, 18.5 s saved.
  The image stage's median falls 978.7 -> 955.7 s (23.0 s, 2.4 %), every
  branch run below every main run; reported, not decisive.
- Peak RSS: the branch's highest (19,425,234,944 bytes, branch-3) is below
  main's highest (19,427,536,896, main-1) and its median is 10 MB lower, so
  "not above main's" holds as highest against highest; branch-3 is 1.1 to
  2.6 MB above main-3 and main-2, inside the 5 MB spread of main's own
  runs. The process peak is set later, in imaging. The weights phase's RSS
  peak falls 16.51 -> 14.50 GB.

## For the coordinator

- The measured code is acd061f9; the quick check ran on 7dc53826 (glacier),
  and the commits since are notes, scripts and receipts. The full check
  with the oracle and archive gates is left to the merge check.
- The branch is 89 commits behind main (2026-12-12) and was not merged or
  rebased: expect CHANGELOG.md and research/tool-timings.md to conflict in
  the Unreleased list and the table's last rows.
- Open from #496: `grid_rows`' band sort gave no wall gain at 8 threads
  (4.45 -> 4.49 s) and its CPU time was not measured; `apply_tapers` and
  `stokes_i_from_linear` are still serial. What is left of the phase on
  dev-img-3k (about 9 s): imaging weights about 5.5 s (`grid_rows` 4.5 s),
  the split 2.6 s.
- nash: the run root and the two worktrees (`weights-split-496-base`,
  `weights-split-496-branch`) are removed.
