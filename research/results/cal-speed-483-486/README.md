# cal-speed-483-486: two calibration speed-ups from the Antigravity audit

Branch `cal-speed-483-486`, 2026-12-12, host glacier (16 threads), shared
heavy lock only (`--slots 4 --mem 8`, the owner's daytime use). Both issues
come from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T07:38, item 2); credit for finding them is the audit's. Engineering
changes: byte-identity is the validation, timings are on small cuts and
labelled as such.

## #486: diag.rs builds the antenna index once per interval (shipped)

**Claim checked in the code: true.** `accumulate_by_antenna` built the
per-antenna CSR (`start`, `roles`, 2 x cells x 8 B) on every Gauss-Newton
iteration of every interval with at least `PARALLEL_CELLS` = 65,536 cells
(and two or more threads), although the interval's cells never change.

**Change.** `AntennaIndex` (`core/src/cal/diag.rs`) is built once per such
interval in `solve_traced`, beside `interval_cells`, under the same condition
`accumulate` uses (`by_antenna`), and passed down through `run_interval`.
Roles are packed `(i << 1) | as_p` in a `u32` (8 B per cell instead of 16;
an interval of more than 2^31 - 1 cells is refused by an assert, which no
real interval approaches). The role order is unchanged (cell order; for
`p == q`, as `p` before as `q`), which is the whole bit-identity argument.
`diag_dd.rs` is untouched.

**Memory.** The index is now held for every large interval for the whole
solve instead of transiently per running interval: 8 B per cell of each
large interval, against the `CellRef` list's 16 B and the problem's ~80 B
per cell (data, model, weights), so about +8 % of the solve's input-sized
memory.

**Correctness.** New unit tests `antenna_index_lists_each_role_in_cell_order`
(each role once, cell order, `p` before `q` for an autocorrelation) and
`prebuilt_index_solve_is_the_serial_one_with_autocorrelations` (9 antennas x
2048 channels, 73,728 cells per interval, autocorrelation cells; 1 vs 3
threads bit-identical for `ap` and `p`, and the index built for exactly the
large intervals). The existing `antenna_parallel_sums_are_the_serial_ones`
and `parallel_hand_kernels_are_the_two_by_two_ones` pass. Quick check on
bbcc5f1f: PASS (Rust 438, pytest 2,663 passed / 174 skipped, gain-hash gate
PASS, output-hash gate PASS). Caveat: the gain-hash gate's archived solves go
through `core.solve_complex` and A1 small has 16 antennas x 64 channels, so
neither gate is known to reach a 65,536-cell interval; the new path is
covered by the unit tests and the bench hashes below.

**Timing (synthetic cut, not a gate run).** `b486.py`: `rang._core.cal_gain_solve`
on a MeerKAT-shaped synthetic problem, 64 antennas (2,016 baselines), 2
intervals of one dump x 1,024 channels (2,064,384 cells each), 50 iterations
(stop criterion 0), `RAYON_NUM_THREADS=4`; main's extension (main checkout,
built 2026-12-12 07:23 from main with the same `diag.rs`) and the branch's,
interleaved 3 x 3 runs each (`run486.sh`, `t486.log`). Medians of the three
per-invocation medians:

| kind | main | branch | change | output hash (both) |
| --- | --- | --- | --- | --- |
| `ap` (`diag_complex`) | 1.838 s | 1.035 s | -44 % | `02203125a9602472` |
| `p` (`phase`) | 2.849 s | 2.216 s | -22 % | `23c434e1f905e2dd` |

Gains, flags, SNR and errors are byte-identical (hash over all four). The
serial build of the old index was a large share of each iteration at this
size; real MeerKAT G/B solves with intervals of one or more dumps x hundreds
of channels are in this regime. Not measured on the dev fixtures (nash
unreachable).

## #483: angle_table_at (null result, nothing shipped)

**Claim checked in the code: already fixed.** The audit says `angle_table_at`
recomputes the geocentric Astropy/ERFA/IERS terms once per antenna. Issue
#450 (fbe414d3, 2026-12-10 02:51 +0200, about five hours before the audit)
already moved them into `_casa_sky`, computed once per (times, ra, dec); only
`_casa_at`'s per-antenna arithmetic stays in the loop.

**Measured (small cut).** `b483.py`, 64 MeerKAT antennas
(`data/meerkat.itrf.txt`), numpy 2.5.4, under the shared lock; medians of 7:

| unique times | `_casa_sky` | per-antenna loop | broadcast prototype |
| --- | --- | --- | --- |
| 100 | 10.4 ms | 2.7 ms | 1.0 ms |
| 450 | 37.3 ms | 6.0 ms | 6.0 ms |
| 2,000 | 173.8 ms | 19.9 ms | 28.4 ms (19.1 ms at best block, `blk.py`) |
| 7,200 | 707.5 ms | 89.6 ms | 112.1 ms |

The loop is about 10 % of the table. A prototype broadcasting it over
(time, antenna) (`_casa_many`, blocked; bit-identical to the loop on all 64
antennas at 5 time sets x 4 directions on this machine) saved 1.7 ms at 100
times, broke even at 450 and was slower beyond, since the stacked 3x3 matmul
and einsum dominate either way. **Null: the prototype was dropped** (the
scripts `b483.py` and `blk.py` call it and no longer run on the branch). The
`core/src/cal/parang.rs` half of #483 (16 row-constant products inside the
channel loop) was outside this task's brief and is untouched.

**Test added anyway.** `tests/test_cal_pol.py::test_shared_sky_part_keeps_every_antennas_bits`:
on MeerKAT's 64 antennas at three time sets (one dump, 40 x 8 s, 24 x 1 h)
and two directions, the shared `_casa_sky` plus `_casa_at` (what
`angle_table_at` does) has the bits of a separate `parallactic_angle_casa`
per antenna.

## For the coordinator

- #486: ready to merge on the quick check; close #486 with the table above.
  The full local check (oracles) was not run by this session.
- #483: the angle-table half is already done by #450, the remaining loop
  gives nothing; the `parang.rs` channel-loop hoist is still open. `_casa_sky`
  (the astropy TETE transform) is about 90 % of the table's time, an
  observation only: it is called once per field, so it is rarely worth
  touching.
