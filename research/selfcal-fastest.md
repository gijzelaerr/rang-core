# Selfcal faster than CARACal's sequence (selfcal-fastest)

2026-12-07, in progress. Engineering change (AGENTS.md, Claims): speed-ups
that must not change results, checked by byte-identity on the dev fixtures
and on #65's cut, timed on that cut (a cut timing). No scientific claim.
Goal (owner): rang's selfcal faster than CARACal's sequence (WSClean 3.7 +
QuartiCal 0.2.7) at equal threads on #65's cut, where arm O\* took 2,712 s
([selfcal-caracal-65.md](selfcal-caracal-65.md), "Measured result: cut round
1"). After [sd-parallel.md](sd-parallel.md) rang's two-round arm R is
estimated at about 3,700 s.

## 1. Where the time goes (profile, before any code change)

Main `26f1d0fb` (sd-parallel merged) under
[`results/selfcal-fastest/profile.py`](results/selfcal-fastest/profile.py):
wall (`perf_counter`) and process CPU (`process_time`) timers around the
pieces of the Sd solve and the apply, no package edit; nested timers are
inclusive. One selfcal round of #65's arm R on its cut
([`cut-1round.yaml`](results/selfcal-fastest/cut-1round.yaml), as
sd-parallel's: 439,425 rows, 1,024 channels, 63 antennas, 2 intervals of
120 and 105 integrations), nash, 16 threads pinned to cores 20-35, nice 19,
ionice -c3, shared 16-slot hold, load average 10.7-18.1 (a cut timing, tier
2). Run `profile-cut.sh venv-main prof-cut-main` 13:07-13:43 SAST; receipts
in [`runs/prof-cut-main/`](results/selfcal-fastest/runs/prof-cut-main/).
Whole run 2,117 s (35:18), 645 % CPU, peak RSS 42.97 GB.

| Piece | Calls | Wall (s) | Cores | Notes |
| --- | ---: | ---: | ---: | --- |
| images (round 1, final) | 2 | 748 | (subprocess) | GeMClean |
| **Sd solve** (`cal_delay._solve_field`) | 1 | **1,021** | 7.5 | `summary.json` 1,022 |
| - loads (`cal_chunks.load`) | 4 | 416 | 3.2 | 2 chunks (one per interval), each loaded twice |
| -- column reads (DATA 155, WEIGHT_SPECTRUM 33, FLAG 11) | 12 | 199 | 0.6 | 2 x 14.4 GB of DATA at ~190 MB/s |
| -- model predict (`ModelRows`, 8 blocks) | 4 | 150 | 7.8 | 120 s in the gridder, 30 s filling the cells |
| -- prepare (weights, row sums, flags) | 4 | ~67 | | single-threaded NumPy |
| - `cal_delay.solve` | 4 | 599 | 10.5 | |
| -- kernel pass 1 (`cal_delay_offset_trace`, 50 iterations, stop off) | 2 | 251 | 13.9 | 134 + 117 s |
| -- kernel pass 2 (`cal_delay_offset_solve`, 37 iterations + errors) | 2 | 206 | 12.7 | 110 + 96 s |
| -- Python in `solve`: `finite_cells` | 4 | 58 | 1.0 | `isfinite` over data, model, weights |
| -- Python in `solve`: time sort copies, casts | 4 | ~84 | 1.0 | every array copied although the rows are already in time order |
| gain store (`to_store`) | 1 | 0.1 | | |
| **apply** (`summary.json`) | 1 | **334** | | |
| - flag backups (`writeback_session`: `rang_original`, `rang_selfcal_*`) | | ~86 | | outside `cal_selfcal.apply` |
| - `cal_selfcal.apply` | 1 | 248 | 1.1 | |
| -- CORRECTED_DATA added and filled with DATA (`ensure_column(init="data")`) | 1 | 69 | 1.0 | then overwritten in every row |
| -- reads: DATA 69 (with the fill's), CORRECTED_DATA 37, FLAG 5 | | 111 | 1.0 | CORRECTED_DATA read only to be overwritten |
| -- writes: CORRECTED_DATA 62 (with the fill's), FLAG 25 | | 87 | 1.0 | |
| -- `apply_jones` | 3 | 5.5 | 6.6 | |

Reading:

1. **The cut's solve is chunked, so it replays.** `data.memory_limit_gb: 48`
   gives the selfcal solve 275,597 rows a chunk (`CELL_BYTES["selfcal"]` 45
   B a cell); the cut's 439,425 rows are two chunks of one interval each.
   `cal_chunks.replayed` (task W3b) then traces each chunk for all 50
   iterations with the stop test off, finds the one-call stop (37), and
   solves each chunk again for 37 iterations: 174 chunk-iterations where the
   one call does 74, and every row read and predicted twice. Pass 2 alone
   (the kernel 206 s plus two loads) is about what QuartiCal spends.
2. The kernel itself is parallel now (13-14 of 16 cores); it is 457 s of the
   1,021, of which about 60 % is iterations that are thrown away or redone.
3. Python around the kernel is 142 s (copies and `isfinite` on one core) and
   the loads 416 s, about half of them in the second pass.
4. The apply fills a new CORRECTED_DATA with DATA (69 s) and reads it back
   (37 s) only to overwrite every row.
5. The flag backups (86 s) are the write-back safety policy; not touched.

dev-smoke-sky + Sd (`solint 120`, `average_time: false`; 148,428 rows, 256
channels; 8 threads, shared 8-slot hold; `profile-smoke.sh`, receipt
[`runs/prof-sky-main/`](results/selfcal-fastest/runs/prof-sky-main/)): one
chunk, so no replay; selfcal stage 198 s, Sd solve 65 s, of which the load 15
s (predict 8 s), the kernel 44 s (27 iterations, 7.0 of 8 cores), `isfinite`
2 s; apply 25 s. On a fixture that fits in one chunk only the kernel
change (2 below) can show.

## 2. Changes (proposed; each must keep main's bytes)

1. **Kept states for a chunked Sd solve** (`cal_chunks.replayed_kept`,
   `delay_offset::solve_recorded`, `solve_with_prior`,
   `solve_from_snapshot`): every chunk but the last is traced as in pass 1
   and keeps, per iteration, its parameters, parameter flags and the gain
   flags `finish` would give (66 kB an interval-iteration on the cut); the
   last chunk is solved once with their summed counts in its stop test, so it
   stops at the one-call stop while it iterates; each earlier chunk is then
   finished from its state at that iteration (its delay errors on its
   reloaded data), not iterated again. Bit-identical by construction: the
   iterations are deterministic, the stop test sums the same integers, and
   `finish` reads only what is kept. Falls back to `replayed` inside a
   dispatched chain, for `zero_start`, `delay`, above 1 GiB of kept state,
   and when an earlier chunk's trace ends in a solver error. On the cut: 3
   loads instead of 4, 87 chunk-iterations instead of 174.
2. **Each residual once** (`Interval::accumulate`): per block of 2^17
   cells, both sides' `elem` terms of every cell in parallel over the cells,
   then one task per antenna adding its cells' terms in the serial loop's
   order (sd-parallel computed each residual twice, once per side).
3. **Apply**: a CORRECTED_DATA added by the apply is not pre-filled with
   DATA (`ensure_column(init="deferred")`: the column stays marked as being
   initialised until every row is written, so an interrupted session
   initialises it again); rows outside the solution get DATA's values in the
   same chunk write; a chunk whose rows are all in the solution is not read
   from the output column.
4. Python around the kernel (copies, `isfinite`) and the loads: next, after
   1-3 are measured.

**Criterion (written before any measurement): byte-identity.** Unit tests
against main's arithmetic; the gain-hash gate; dev fixtures main against
branch with `differences: []` (dev-smoke, dev-cal, dev-smoke-sky + Sd, and
dev-smoke-sky + Sd forced into chunks); #65's cut main against branch: the
selfcal gain store, images and every file of the applied MS by SHA-256. No
tolerance is used; any difference is a bug.
