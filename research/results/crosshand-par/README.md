# KCROSS and Xf on one thread at solint inf? (issue #484)

Status: **proposed** (2026-12-10). Decision rule written before the
measurement; results below as they come in.

## Claim

`core/src/cal/crosshand.rs` (`kcross`, `xf`) runs `rows.par_iter()` over the
solution intervals, `p.ntime`, which is 1 or 2 at `solint: inf`, so the
accumulation over the cells runs on one thread. Source: another agent's
audit (issue #484), not measured.

## Measurement

1. **Per term on dev-cal (as configured, D's `uhf-dev.yaml`,
   `calibrate.average_time: true`):** `tools/dev_bench.py dev-cal` on main
   564b4ba8, `--threads 8`, the Kcross and Xf `seconds` (total, read,
   prepare, solve, write) from `calibrate/summary.json`.
2. **The kernel alone:** `probe.py`, `cal_kcross_solve` and `cal_xf_solve`
   on synthetic arrays of 40,000 rows x 1,024 channels (seed 484, 10 %
   flags), 1 and 2 intervals, `RAYON_NUM_THREADS` 1 and 10, 3 repeats: wall,
   process CPU, cores used (CPU / wall), ns per cell.
3. **Scaled to the package default** (`calibrate.average_time: false`):
   ns per cell x dev-cal's field 1 cells (146,475 rows x 1,024 channels).

## Decision rule

- **Real, implement:** the probe at 10 threads and 1 interval uses about one
  core (under 1.5) **and** the kernel time per term is at least 1 s in one of
  the two configurations (measured in 1, or scaled in 3). Then: parallelise
  over channel blocks with each cell's rows in the same order, bit-identical
  solutions (unit test 1 vs N threads and against the row-major loop, the
  gain-hash gate, dev-cal `differences: []`), and time it.
- **Null, measurement only:** otherwise.

Run script: `run.sh` (nash, run root
`~/rang-data/outputs/20261210-crosshand-par`, deleted after the task).
