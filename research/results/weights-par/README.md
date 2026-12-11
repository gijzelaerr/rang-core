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

## Results

(pending)
