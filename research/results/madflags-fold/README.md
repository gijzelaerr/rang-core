# selfcal.solver_flags folded into the Sd solve, parallel rule (#435): identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity on #65's cut, the smoke
cut and the dev fixtures, and timings on cuts. No result changes. Branch
`madflags-fold`; main fb8aa11e. Arms: **main** (fb8aa11e, the separate pass of
[selfcal-madflags.md](../../selfcal-madflags.md)), **fold** (7a97f142, the fold
alone), **kernel** (37a496f1, the fold plus the parallel rule and core
exclusions; the branch head 3a61ad80 adds clippy fixes only). Host nash,
shared, 16 slots per arm (`heavy_lock`), nice 19 / ionice -c3, one arm at a
time with other jobs on the host (neighbour cores, mean: 5.5-13.4).
These are **cut timings**, not full-size ones.

## Design

- **`on_solved` hook.** `cal_delay._solve_field` takes `on_solved(chunk, arr,
  sol)`, called after each chunk's final solve (not in a replay trace, not
  with `average`) with the chunk's prepared arrays still in memory and its
  solution.
- **`_Fold`** (`rang.cal_selfcal`). The `on_solved` of the Sd solve when
  `selfcal.solver_flags` is on. Per solution interval of the chunk: the
  residual on the chunk's final gains, with gain flags and the gain clip as
  `solve` makes them (`solver_flags.residual_cells`), then QuartiCal's
  `mad_flags` rule (`solver_flags.interval_flags`). These are the same calls
  as the separate pass, which read every interval's data again and predicted
  its model a second time. An interval is taken as a view when its rows are
  contiguous (the usual case). `finish` writes the added cells and the record
  (`solver_flags.folded: true`) as the pass does. The pass stays as the
  reference and as the fallback when some interval was not folded.
  Test: `test_the_fold_is_the_separate_pass_cell_for_cell` (one chunk,
  replayed_kept chunks, replayed chunks, flagged gains).
- **Parallel `flags_quartical`** (`core/src/flag_residual.rs`). Each
  (correlation, part) gather, the baselines' medians and the rows run in
  parallel. Every median sees the values it saw serially, so the flags are
  byte for byte the serial ones. The serial form stays under `cfg(test)` as
  `flags_quartical_serial`. Test: `parallel_quartical_rule_is_the_serial_one`
  (flags, NaN, infinities, a zero-MAD baseline, autocorrelations).
- **`flag_residual_excluded` in the core.** The cells that take no part in
  the statistics, computed on complex64 data and model, float32 weights and
  bool flags (C order). Any other dtype uses the numpy form. Test:
  `test_the_core_exclusions_are_the_numpy_ones`.
- Synthetic interval of 15,624 rows x 1,024 channels (glacier, 4 threads):
  rule 1.28 -> 0.19 s, exclusions 0.44 -> 0.05 s.

## Identity

`compare.py` checks FLAG (SHA-256, bytes, rows), both rounds' `gains.qc`
stores and all 60 FITS against main (`res/identity-*.json`, `.out`):

| comparison | FLAG | stores | FITS | `all_equal` |
| --- | --- | --- | --- | --- |
| smoke, fold vs main | equal | 2/2 | 60/60 | true |
| cut, fold vs main | equal | 2/2 | 60/60 | true |
| smoke, kernel vs main | equal | 2/2 | 60/60 | true |
| cut, kernel vs main | equal | 2/2 | 60/60 | true |

Both rounds add the same cells in every arm: 422,854 and 13,878 on the cut,
65,709 and 3,545 on smoke (`rounds.tsv`).

Dev fixtures, `selfcal.solver_flags` off (the default), kernel against main
(`tools/dev_bench.py --threads 8`, 8 slots; `dev/*/bench.json`):

- dev-cal: `differences: []`.
- dev-smoke: two differences, `image/summary.json` and `selfcal/summary.json`.
  The JSON diff of each pair shows only run metadata: venv and run-directory
  paths in argv, `reused_from`, `store` and the model name; wall and predict
  seconds; `flag_version` and `apply_finished` (timestamps);
  `gemclean_sha256` (the SHA-256 of the `rang._core` extension, which this
  branch changes); and the hashes of the `image-report.json` files.
  The `image-report.json` pairs differ only in paths, timings, cache and
  memory figures. Every FITS, store and MS column is equal.

## Cut timings

#65's cut (`selfcal-madflags/rang-cut-madflags.yaml`, two Sd rounds and a
final image; `runs/c-*/measure.json`):

| arm | whole run | CPU | peak RSS | pass, round 1 / 2 | Sd solve incl. pass, round 1 / 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| main | 2,766 s | 15,321 s | 30.3 GB | 218.6 / 219.8 s | 573.4 / 566.3 s |
| fold | 2,628 s (-5.0 %) | 14,120 s (-7.8 %) | 53.8 GB | 139.4 / 137.8 s | 489.0 / 486.0 s |
| kernel | 2,350 s (-15.0 %) | 13,962 s (-8.9 %) | 30.7 GB | 14.6 / 14.6 s | 368.9 / 361.3 s |

Smoke cut (`rang-smoke-madflags.yaml`, 300 s; `runs/s-*/measure.json`):

| arm | whole run | CPU | peak RSS | pass, round 1 / 2 |
| --- | ---: | ---: | ---: | ---: |
| main | 352 s | 1,494 s | 8.61 GB | 26.6 / 24.5 s |
| fold | 341 s | 1,466 s | 11.38 GB | 22.5 / 21.2 s |
| kernel | 307 s (-12.7 %) | 1,441 s | 8.44 GB | 2.7 / 2.6 s |

- The Sd solve without the pass is 350-354 s per round on the cut in every
  arm, so the whole-run saving is the pass: about 205 s per round with the
  kernel, 2 x 205 = 410 s against the 416 s measured.
- `predict_seconds` in the selfcal summary is 150-151 s per round on main and
  91 s in the folded arms on the cut: the separate pass predicted the model a
  second time. On smoke it is 6.2-6.5 s in every arm.
- The fold alone raised the peak (53.8 GB on the cut, 11.4 GB on smoke). The
  kernel commit takes each interval as a view instead of an indexed copy,
  and its peak is back at main's.
- The pass seconds are the `solver_flags.seconds` of each round
  (`runs/*/selfcal-summary.json`, collected in `rounds.tsv` with the solve,
  apply, image and predict seconds).

The parallel rule and core exclusions are shared code. They also run in
`calibrate.<field>.solver_flags` (`rang.solver_flags`) and in the flag
stage's residual rule with `method: quartical` (`rang.flag_residual`). Those
paths were not timed here.

## Files

`chain.sh` (main and fold, smoke and cut, then compare), `chain2.sh` (kernel
against main, then the dev fixtures), `build.sh` (one arm's venv),
`compare.py` (FLAG, stores, FITS), `chain.out`, `chain2.out` (the chain logs),
`res/` (identity JSONs and outputs, build times), `runs/<arm>/` (`measure.json`
with wall, CPU and peak RSS samples, `provenance.txt`, `selfcal-summary.json`),
`dev/` (bench.json and stage `/usr/bin/time` output per fixture and arm),
`rounds.tsv`. The run root on nash
(`~/rang-data/outputs/20261210-madflags-fold`, 157 GB with the cut and smoke
MS copies and every arm's run directory) is kept for the coordinator to
discard after the merge.
