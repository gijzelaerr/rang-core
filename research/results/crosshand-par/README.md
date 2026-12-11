# KCROSS and Xf on one thread at solint inf? (issue #484)

Status: **measured, implemented** (2026-12-10). The claim is true for the
kernel. Branch `crosshand-par` (baad888d) parallelises it over channel
blocks with bit-identical solutions. On dev-cal as configured the kernel was
already only 0.25 s of a 560-600 s calibrate, so the end-to-end gain there
is within noise. Decision rule committed (51e83329) before any result was read.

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

## Results (host nash, shared 10 slots / 16 GB, nice 19 / ionice -c3)

### 1. Per term on dev-cal, main 564b4ba8 (`bench/main-1/summary.json`)

| Term | total s | prepare | read | solve | write |
| --- | --- | --- | --- | --- | --- |
| Kcross | 31.5 | 22.8 | 8.6 | **0.102** | 0.03 |
| Xf | 32.9 | 23.7 | 9.0 | **0.144** | 0.03 |

Calibrate 602.5 s. KCROSS and Xf solve 0.25 s, or 0.04 % of calibrate. Their
term walls (about 31-33 s each, 11 % of calibrate together) are prepare and
read (pre-applies, P, averaging), not `crosshand.rs`. With `average_time` on, the
kernel sees the averaged rows, not the 146,475 rows of field 1.

### 2. The kernel alone (`probe-main.jsonl`, `probe-branch.jsonl`)

40,000 rows x 1,024 channels (41M cells), wall s for repeats 0 / 1 / 2, cores = CPU / wall:

| Kernel, intervals | threads | main | cores | branch | cores |
| --- | --- | --- | --- | --- | --- |
| KCROSS, 1 | 10 | 3.23 / 2.60 / 2.57 | 1.00 | 0.44 / 0.34 / 0.32 | 7.8-8.4 |
| Xf, 1 | 10 | 3.73 / 4.08 / 3.86 | 1.00 | 0.50 / 0.49 / 0.50 | 8.0-8.1 |
| KCROSS, 2 | 10 | 1.69 / 1.27 / 1.29 | 1.9 | 0.62 / 0.31 / 0.34 | 8.0-8.3 |
| Xf, 2 | 10 | 2.02 / 1.95 / 2.08 | 1.9 | 0.48 / 0.50 / 0.48 | 8.0-8.2 |
| KCROSS, 1 | 1 | 3.54 / 2.46 / 2.48 | 1.00 | 3.41 / 2.72 / 2.66 | 1.00 |
| Xf, 1 | 1 | 3.89 / 3.95 / 3.73 | 1.00 | 4.04 / 4.09 / 4.11 | 1.00 |

So the claim holds for the kernel: one core per interval. Main costs 60-100 ns per cell. Each kernel's output
SHA-256 is the same in both arms and at both thread counts. The 10-thread speed-up is 7-8x. On one thread the
branch is within 0-10 % of main (Xf about 5 % slower).

### 3. The package default (`average_time: false`)

Scaled to field 1 (146,475 rows x 1,024 channels = 150M cells), main takes about 9 s (KCROSS, 2 intervals, so about
5 s wall) and 14 s (Xf). The branch at 10 threads needs about an eighth of that. By the rule, this is **real**.
This path could not be run end to end on dev-cal. With `--set calibrate.average_time=false`, calibrate refuses at
the 8 GiB limit: K needs 55.1 GiB and Kcross 27.9 GiB, because one interval is solved whole (`bench/um-1/calibrate.log`).
The gain applies to unaveraged solves with enough memory, and to any short-`nchan`, many-row case.

### 4. Change and proof

`kcross_sums` and `xf_sums` (`core/src/cal/crosshand.rs`) split each interval's channels into 64-channel
blocks with `par_chunks_mut`. Inside a block the rows are the outer loop, so each channel sums its rows in
their order with the same operations as before. Xf's interval total weight is now summed per block and the
blocks added. Only `total > 0` is used, and a sum of positive or NaN terms gives the same predicate in any
order.

- Unit test `channel_blocks_equal_the_row_major_loop`: 200 channels (3 blocks plus a ragged block of 8), 3
  intervals, weights 0-2, 15 % flags, whole-row flags, zero data and zero model cells. The blocked sums
  equal the old row-major loop (kept in the test) bit for bit on 1 and 4 threads, and every solution field
  is equal across the thread counts.
- `tools/check_all.py --quick` on nash (`check-quick.txt`): PASS, gain-hash gate PASS, output-hash gate PASS.
  CI `tests` and `docs` are green on baad888d.
- dev-cal, `--expect bench/main-1/bench.json`: `differences: []` for br-1, br-2, br-3, main-2 and main-3.

### 5. Timing on dev-cal (interleaved main-1, br-1, main-2, br-2, main-3, br-3, `--threads 8`)

| | main 1 / 2 / 3 | branch 1 / 2 / 3 |
| --- | --- | --- |
| calibrate s | 602.5 / 570.6 / 563.2 | 633.8 / 569.2 / 587.9 |
| Kcross solve s | 0.102 / 0.099 / 0.104 | 0.044 / 0.044 / 0.045 |
| Xf solve s | 0.144 / 0.125 / 0.125 | 0.053 / 0.050 / 0.049 |
| Kcross term s | 31.5 / 30.9 / 31.7 | 87.1 / 31.5 / 33.1 |
| Xf term s | 32.9 / 31.7 / 31.8 | 32.3 / 32.7 / 34.9 |
| peak RSS GB | 5.31 | 5.31 |

br-1's Kcross term spent 53.2 s in write (table I/O on a shared host), not in the solve. Calibrate walls
are within the host's noise: the change is 0.15 s of about 570-630 s. Timings are on a small cut, with the
quick check and other sessions running.

### For the coordinator

- Merge-ready on ordinary checks: a speed-up, byte-identical outputs, quick check PASS, CI green. The full
  check with the oracle gates is left to the merge check.
- On dev-cal the real cost of KCROSS and Xf is prepare and read, about 22 s and 9 s per term (Gpol 86 s
  prepare), which are pre-applies, P and averaging. That is worth an issue. It touches `average.rs` and
  `cal_chunks.py`, which #468 is changing, so it was not touched here.
- `average_time: false` on dev-cal is refused at 8 GiB, because one `solint: inf` interval is solved whole.

Run scripts: `run.sh`, `drive1.sh` (main build, probe, main-1), `drive2.sh` (branch build, probe,
lane A), `drive3.sh` (the `average_time: false` lane, stopped after it was refused). `times.txt` has every
phase's wall. The nash run root `~/rang-data/outputs/20261210-crosshand-par` was deleted after the task.
