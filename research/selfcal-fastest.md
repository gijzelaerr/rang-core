# Selfcal faster than CARACal's sequence (selfcal-fastest)

2026-12-07, measured (2026-12-09). Engineering change (AGENTS.md, Claims): speed-ups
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
4. Python around the kernel: no time-sort copies when the rows are already
   in time order, a parallel all-finite check before the per-cell
   `isfinite`, row weights summed per hand, FLAG passed as a uint8 view,
   slice fills of the in-memory model where rows are consecutive.

Not done: reusing GeMClean's model for pass 1's predict. GeMClean runs with
`-no-update-model-required`, so there is no model column to reuse, and
predicting it there would change what is computed. Reordering chunks to keep
the last predicted block costs more block predicts than it saves.

**Criterion (written before any measurement): byte-identity.** Unit tests
against main's arithmetic; the gain-hash gate; dev fixtures main against
branch with `differences: []` (dev-smoke, dev-cal, dev-smoke-sky + Sd, and
dev-smoke-sky + Sd forced into chunks); #65's cut main against branch: the
selfcal gain store, images and every file of the applied MS by SHA-256. No
tolerance is used; any difference is a bug.

## 3. Measured (2026-12-07, nash)

Main `26f1d0fb` against branch `736c4b98`, venvs built from each worktree
(`results/sd-parallel/build.sh`), each arm in its own shared heavy_lock hold,
nice 19, ionice -c3; single runs, so these are cut timings.

**Identity.** dev_bench's `--expect` reports 5 differences on each
dev-smoke-sky + Sd arm and 6 on dev-smoke-2r: `image-report.json` from every
GeMClean run and the two `summary.json` files that hash it. Key by key
([`compare_runs.py`](results/selfcal-fastest/compare_runs.py)) they are all
memory telemetry (heap and RSS per phase, the resident-memory inputs of the
memory estimate), interpreter paths, the GeMClean extension's hash, pids and
timestamps; the same reports differ between any two runs of one build.
Every other file under each run, FITS images, gain stores and tables, is
byte-identical:

| Pair (8 threads unless named) | Files | Differ | Non-volatile JSON keys |
| --- | ---: | ---: | ---: |
| dev-smoke-sky + Sd solint 16, chunk_rows 40,000 (5 chunks: kept states) | 329 | 0 | 0 |
| dev-smoke-sky + Sd solint 120 | 329 | 0 | 0 |
| dev-smoke-sky + Sd, branch at 2 threads | 329 | 0 | 3 (`threads` 8 vs 2) |
| dev-smoke-2r | 355 | 0 | 0 |
| dev-cal (`--expect`: 0 differences) | 271 | 0 | 0 |

#65's cut, two rounds of arm R ([`cut.sh`](results/selfcal-fastest/cut.sh),
#65's `rang-cut.yaml`): the selfcal gain stores, images and reports
(`selfcal.sha`, 144 files) and every file of the applied MS (`ms.sha`, 65
files) equal to main's. Receipts:
[`runs/cut2-main/`](results/selfcal-fastest/runs/cut2-main/),
[`runs/cut2-branch/`](results/selfcal-fastest/runs/cut2-branch/),
[`runs/smoke/`](results/selfcal-fastest/runs/smoke/) (bench.json of every arm,
chain log).

**Timings.** Cut, two rounds, 16 threads (load average 3.7-10.4):

| Piece | Main (s) | Branch (s) | |
| --- | ---: | ---: | --- |
| whole selfcal | 3,537 | **2,196** | 0.62x; peak RSS 43.0 -> 30.4 GB |
| Sd solves (2) | 1,957 | 772 | loads 8 -> 6 (692 -> 444 s), kernel + Python 1,251 -> 317 s |
| applies (2) | 502 | 361 | no DATA pre-fill (67 -> 0 s), output-column reads 182 -> 78 s |
| images (3) | 1,047 | 1,032 | GeMClean, unchanged |

Against CARACal's sequence on the same cut (arm O\*, 2,712 s,
selfcal-caracal-65.md) the branch's 2,196 s is 0.81x. Not the tier-1 #65
repeat (not run): one run per arm on a shared host, nominally equal threads.
Main's profile now times 3,537 s for what 26f1d0fb's one-round profile put at
2,117 s; the second round adds about 1,420 s.

dev fixtures, stage wall (s), main -> branch, single runs: dev-smoke-sky + Sd
solint 16 in chunks, selfcal 282 -> 194; solint 120 (one chunk) 190 -> 177;
dev-smoke-2r selfcal 152 -> 148; dev-cal calibrate 1,615 -> 1,520 (no change
on that path but the shared kernel; inside nash's spread).

The Q3 flux question (flux-gap-65.md) is not touched: these changes keep
main's bytes, so #65's measures are unchanged.

**After merging main `b51bec72`** (k-parallel's SIGMA weights computed once
per row; branch tip `5b02c97b`), venvs rebuilt from each, main's two arms run
at once and then the branch's two
([`chain2.sh`](results/selfcal-fastest/chain2.sh), receipts in
[`runs/smoke2/`](results/selfcal-fastest/runs/smoke2/), nash, shared 8 per
arm, 2026-12-09): dev-cal `differences: []` (271 files equal), calibrate
1,448 -> 1,364 s; dev-smoke-sky + Sd solint 16 in chunks, 329 files equal,
dev_bench's 2 differences the two `summary.json` (paths and the extension
hash only), selfcal 273 -> 185 s.
