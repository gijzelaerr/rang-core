# Issue #477: no weight column for a solve with pre-applied tables

Status: measured 2026-12-12, outcome **Null** for wall time (dev-cal calibrate, nash, cut timings: `as_is`
443.0 -> 447.5 s mean, +1.0 %, ranges overlapping; `uniform` 440.6 -> 435.0 s, -1.3 %, ranges overlapping);
outputs identical; with `as_is` 4.32 GB less read from the MS and as much less written to scratch. The
Change, Audit check and Decision rule sections were committed (d983dfa9, 19:04:24) before any branch run
and before the 3 + 3 timing runs; main's own first `dev_bench` run (as_is, 18:51 to 19:04:34) ran while they
were written.

Credit: the finding is Antigravity's audit (`outputs/agent-mail/from-antigravity.md`, 2026-12-10T02:08,
item 2), filed as issue #477 unverified. This note checks it in the code and measures it.

## Audit check (read in the code, main c7ef0df6)

- **True**: a solve with pre-applied tables takes its weights from SIGMA (`cal_gain.sigma_weights`) and uses
  the weight column for nothing but its shape, yet `cal_gain._Field.__init__` (K, G, B, F) and
  `cal_pol._PolField.__init__` (Gpol, KCROSS, Xf, Df) put the weight column among the field's cells whatever
  the tables. Each such term so read the column per chunk, and the field cache (`core_fieldcache._fill`)
  read it from the MS and wrote it to a scratch file for every field such a term touched.
- **Only with `data.weights: as_is`**: with `uniform` (CARACal's `prep.specweights`; run D, and so the dev
  fixtures' configuration) `weight_column` is None and no term reads a weight column. The audit's "Gpol read
  69.4 s on dev-cal" is therefore not WEIGHT_SPECTRUM: the #454 profile of dev-cal lists DATA 53.1 GB,
  MODEL_DATA 53.1 GB and FLAG 18.3 GB as the whole 124.5 GB of cache reads. `as_is` is the configuration
  default.
- **Since #454** a weight column read inside `views()` is a view of the scratch file, not a copy, so what is
  left to save under `as_is` is the fill (one MS read and one scratch write of the column per field no
  table-free term uses), the reads outside `views()` and the scratch disk.
- The issue's second proposal (one persistent memory map per column instead of a map per `_gather`) is not
  taken here: #454 removed most `_gather` copies; what is left is FLAG (deferred) and several-run reads.

## Change

- `cal_gain._Field`: the weight column is among `cells` only when no table is pre-applied; `prepare` then
  builds the SIGMA weights with the data's shape (before: the shape of the weights it had read, which is the
  data's shape for WEIGHT_SPECTRUM and for a WEIGHT repeated over the channels).
- `cal_chain._solve_pol`: a polarisation term with pre-applied tables is solved with `weight_column=None`,
  which `_PolField` already takes (no weight column among its cells; `prepare` reads SIGMA in that branch
  whatever the weight column). `cal_pol.py` is not changed.
- A term without tables (the first K of a chain; selfcal's solves) reads the column as before.
- Not changed: the A steps (`applycal` reads WEIGHT_SPECTRUM only for rows calwt does not rewrite), direct
  calls of `cal_pol`'s solves outside the chain (they keep the caller's `weight_column`).

No option: results are the same bytes, so the change is on by default.

## Decision rule (frozen before any branch run and the timing runs)

Identity (required for any merge):
- `tools/dev_bench.py dev-cal`, branch against main, in both configurations, `differences: []`:
  `uniform` (the fixture's own; the changed lines run but no weight column existed to drop) and
  `data.weights: as_is` (`--set data.weights=as_is`; the case of the issue);
- the gain-hash gate and the output-hash gate pass with unchanged references (`check_all.py --quick`);
- the new tests: the chain with the weight column among the cells of every term (the old cells, restored by
  a patch) gives the same tables and MS columns; the cache fills the weight column only for the field of
  the table-free term.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal, nash, heavy lock shared 10 slots / 24 GB,
nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 runs per arm interleaved main, branch, branch, main, main,
branch (`nash.sh time`), wall = `/usr/bin/time -v` elapsed (not the driver's `times.tsv`, which includes the
wait for the lock). Two sets: `as_is` (where the change can act) and `uniform` (the fixture's
configuration; expected null by construction, run as the control). Cut timings on a shared host.

Per set:
- **Faster**: branch mean wall at least 2 % below main's and the arms' ranges apart (slowest branch run
  faster than the fastest main run).
- **Slower**: branch mean wall at least 2 % above main's with ranges apart: reported as negative, not
  merged.
- **Null**: anything else. The change still merges on identity (it removes reads and scratch bytes and adds
  none).

Also reported, not deciding: the bytes the cache filled and the MS bytes read per run (the steps' `io` in
`calibrate/summary.json`), user + sys CPU, peak RSS.

## Result (measured 2026-12-12, nash, cut timings)

Arms: main c7ef0df6 (`venv-main`) and the branch at 53b7f33e (`venv-branch`: main's wheel with the branch's
`python/rang/*.py` copied over it; the branch changes no Rust). The installed `cal_gain.py` and
`cal_chain.py` of each venv equal their source's by SHA-256 (`overlay.sha`).

### Identity: holds

- `dev_bench dev-cal`, branch-1 against main-1: `differences: []` with `data.weights: as_is` and with the
  fixture's `uniform` (`bench/<cfg>/branch-1/bench.json`).
- The twelve timing runs: the calibrate table files (`tables.sha`) and the MS's FLAG column are equal in all
  six runs of a configuration (`times-collected.tsv`, last two columns; the two configurations differ from
  each other, as they should).
- Quick check on glacier at the code of 53b7f33e: pytest 2,723 passed, gain-hash gate PASS, output-hash gate
  PASS (references unchanged), Linux leg 136 passed; its only failure was `ruff format` on the new test,
  fixed before the commit (the two touched test files re-run, 16 passed). CI `tests` and `docs` green on
  53b7f33e.
- Tests: `test_a_solve_with_tables_does_not_read_the_weight_column` (`tests/test_field_cache.py`; the chain
  with the old cells restored gives the same tables and MS columns; the cache fills WEIGHT for field 0, K's,
  only, against fields 0 and 1 before) and
  `test_a_polarisation_solve_with_tables_reads_no_weight_column` (`tests/test_calwt_terms.py`).

### Bytes (steps' `io` in `calibrate/summary.json`, equal in the three runs of an arm)

| `data.weights` | arm | MS bytes read | cache fills | bytes served by the cache (copies and views) |
| --- | --- | ---: | ---: | ---: |
| as_is | main | 64.26 GB | 44 | 167.78 GB |
| as_is | branch | 59.94 GB | 42 | 142.25 GB |
| uniform | main | 55.10 GB | 41 | 137.41 GB |
| uniform | branch | 55.10 GB | 41 | 137.41 GB |

With `as_is` the branch no longer fills WEIGHT_SPECTRUM for field 2 (Gsec: 6.26 -> 4.34 GB read) and field 1
(Gpol: 12.01 -> 9.61 GB): 4.32 GB less read from the MS and the same 4.32 GB not written to scratch. K
(no table) still reads field 0's 4.83 GB of it. The cache serves 25.5 GB less; how much of that was views
(no copy since #454) and how much copies was not measured (`cache_views` counts reads, not bytes; by the
code a whole-channel read of one run of rows inside `views()` is a view). With `uniform` nothing changes, as
the code says.

### Timing (`nash.sh time`, `time/<cfg>/`)

`rang-core calibrate` alone on a fresh dev-cal copy, heavy lock shared 10 slots / 24 GB, nice 19,
ionice -c3, `RAYON_NUM_THREADS=8`, order main, branch, branch, main, main, branch per configuration. Wall is
`/usr/bin/time`'s elapsed time. The host was shared: the lock's state read just after each run
(`lock-after.txt`, not during it) shows another task's shared 8-slot job at about 5 to 8 cores after nine of
the twelve, a 2-slot job at about 1 core after uniform main-3, and nothing else after uniform main-2 and
branch-2.

| cfg | run | wall s | user s | sys s | peak RSS GB | read s | prepare s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| as_is | main-1 | 449.2 | 1404.4 | 422.7 | 4.613 | 125.7 | 348.3 |
| as_is | main-2 | 442.0 | 1397.0 | 401.2 | 4.614 | 122.1 | 334.4 |
| as_is | main-3 | 437.8 | 1385.7 | 386.1 | 4.613 | 119.9 | 322.2 |
| as_is | branch-1 | 447.8 | 1403.3 | 410.3 | 4.614 | 120.1 | 351.4 |
| as_is | branch-2 | 458.5 | 1401.3 | 431.1 | 4.612 | 128.3 | 358.4 |
| as_is | branch-3 | 436.3 | 1394.5 | 388.9 | 4.614 | 113.7 | 328.5 |
| as_is | mean main | 443.0 | 1395.7 | 403.3 | 4.613 | 122.6 | 335.0 |
| as_is | mean branch | 447.5 | 1399.7 | 410.1 | 4.613 | 120.7 | 346.1 |
| as_is | branch / main | +1.0 % | +0.3 % | +1.7 % | 0.0 % | -1.5 % | +3.3 % |
| uniform | main-1 | 450.0 | 1403.7 | 407.9 | 4.612 | 110.5 | 359.8 |
| uniform | main-2 | 439.2 | 1396.1 | 376.3 | 4.615 | 102.1 | 332.4 |
| uniform | main-3 | 432.7 | 1402.8 | 387.1 | 4.612 | 106.5 | 339.1 |
| uniform | branch-1 | 438.1 | 1394.8 | 392.4 | 4.614 | 109.5 | 336.8 |
| uniform | branch-2 | 429.8 | 1389.3 | 380.9 | 4.613 | 105.7 | 330.5 |
| uniform | branch-3 | 437.1 | 1400.0 | 391.0 | 4.614 | 110.9 | 335.6 |
| uniform | mean main | 440.6 | 1400.9 | 390.4 | 4.613 | 106.4 | 343.8 |
| uniform | mean branch | 435.0 | 1394.7 | 388.1 | 4.614 | 108.7 | 334.3 |
| uniform | branch / main | -1.3 % | -0.4 % | -0.6 % | 0.0 % | +2.2 % | -2.8 % |

`read` and `prepare` are the steps' seconds summed over the eleven terms. All twelve runs exit 0. The
`dev_bench` pairs (identity evidence, one run per arm): as_is 437.2 -> 438.8 s, uniform 437.1 -> 429.3 s.

### Verdict by the frozen rule: Null, both sets

- `as_is`: branch mean 447.5 s against 443.0 s (+1.0 %, under the 2 % of the rule), ranges overlapping
  (branch 436.3-458.5 s, main 437.8-449.2 s). The 4.32 GB of reads and of scratch writes it saves are about
  7 % of the MS bytes read, and they do not show in the wall time: main's `as_is` runs are no slower than
  its `uniform` runs (443.0 against 440.6 s), so reading and copying the whole column was already inside
  the spread of this host.
- `uniform` (the fixture's configuration): -1.3 %, ranges overlapping; the two arms run the same reads, so
  this set measures the spread (17 s between main's own runs).
- No gain claimed. The change merges on identity as the rule says: fewer reads, less scratch disk (the
  column's size for every field that only table terms use), nothing added.
- Not measured: full-size data, a slow or cold disk (where 4 GB of reads and writes per 43 GB MS could
  show), a chain whose weight column is WEIGHT (small either way).

### Receipts

`times-collected.tsv` (`collect.py`), `times.tsv` (the driver's, with lock waits; not used for wall),
`time/<cfg>/<arm>-<n>/` (`time.txt`, `tables.sha`, `flag.sha`, `lock-after.txt`, the calibrate
`summary.json`), `bench/<cfg>/` (the four `bench.json`, the `dev_bench` lines, the two configurations),
`overlay.sha`, `drive1.log`, `drive2.log`, `build-tail.log`, `nash.sh`, `drive2.sh`. The run root on nash
(`~/rang-data/outputs/20261212-fieldcache-ws-477`) is removed.

## For the coordinator

- Outcome Null for wall time by the pre-committed rule; identity holds in both weight modes. Ready to merge
  on ordinary checks (no result changes, references unchanged). No gain is claimed in the CHANGELOG.
- The audit's claim held only for `data.weights: as_is`; its dev-cal figure (Gpol read 69.4 s) was not
  WEIGHT_SPECTRUM, because dev-cal runs `uniform`. Issue #477's text could say so when it is closed.
- `cal_pol.py` was off limits, so the polarisation terms are handled in `cal_chain._solve_pol`; a direct
  caller of `cal_pol`'s solves with tables still lists the weight column among the cells (two lines in
  `_PolField.__init__` would fix that, for whoever holds that file).
- The issue's other proposal (one persistent memory map per column) is not done; after #454 it concerns
  FLAG's copies and several-run reads only. Worth a new issue only if a profile shows the maps.
- The quick check ran on the code before `ruff format` wrapped one line of a test; the full check is left
  to the merge.
