# MSv4 calibrate: `rang-core calibrate CONFIG STORE` (M8)

2026-11-29 (frozen 2026-11-30), branch `msv4-stages`, gijzelaerr/rang-core issue #5, the first
stage of v0.7.0's row "calibrate, apply, image and selfcal on MSv4 stores
(C7 lifted), each stage identical to the MSv2 path, with its own gate".
Status: **measured, pass** (section 7; run 01, 2026-11-30). Sections 1 to 6 are frozen in the commit
that adds this note, before any code that runs on a store; later changes are
dated and labelled post hoc. No performance or science claim: the step
checks that the calibrate stage fed from a store gives the MSv2 stage's
gains, and settles the row order a weighted stage on a store solves in
(the open point of [msv4-weights.md](msv4-weights.md) section 7).

## 1. The step

Since M7 ([msv4-cli.md](msv4-cli.md), C7) every stage but flag refuses a
store. M5 fixed the weights a weighted stage takes from a store (W, and
sigma where the store keeps one) and found that a `complex` solve fed in
the MSv2 row order is bit-identical, while in the store's own row order the
gains differ by 1.7e-12 to 9e-12 relative. This step builds the calibrate
stage on a store and measures it against the same stage on the MSv2 it was
converted from.

## 2. Probe before the freeze (2026-11-29)

Read only, on the 2026-11-16 and 2026-11-25 stores and MSs; scripts in
`D:\rang\outputs\20261129-msv4-stages\probe\` (archived with the receipt):

- **Row order** (`order_probe.py`, c5, c11, c13, both writers). Every MS is
  time-major; within a time its rows are the four autocorrelations first,
  then (0,1), (0,2), (1,2), (0,3), ... (the correlator's order). Both
  writers' stores are sorted by (time, antenna1, antenna2). Store TIME equals
  MS TIME under the row mapping (max |dt| 0). The stores hold no variable or
  attribute that records the MSv2 row number (`store_vars.py`: c11's data,
  weight, flag, UVW, `TIME_CENTROID`, `EFFECTIVE_INTEGRATION_TIME`; no row
  index in either writer). So **a stage that has only the store cannot feed
  rows in the MSv2 order**: that order is not in the store, and a rule
  inferred from these cases (one observation, one converter) would be a
  guess. The order is decided here, not left to the result: the stage
  solves in the store's order (time-major, `baseline_id` order), and the gate
  below tests that with an exact control and a frozen tolerance.
- **Stop test** (`iter_probe.py`, MSv2 side only, no store solve). M5's term
  (solint int, freqint 256, 50 iterations) runs to its maximum on every
  case, so its 1e-12 figure never saw the stop test fire. Three more terms
  stop early on most cases (iterations on the MSv2 path, `unity` model):
  TB (solint inf, freqint 64, 100 it., 1e-6, 0.9): 25 on c5 and c8, 37-97
  on 16 of c6x's 23 groups; TC (solint 2, freqint 16, 200 it., 1e-5, 0.95):
  41-49 on c5, c8, c11-c13, 59-197 on 16 of c6x's groups; TD (solint int,
  freqint inf, 100 it., 1e-6, 0.99): 19-41 on c1-c5, c8, c11-c13.
- **Cases.** c1 to c5 are five distinct scans of the public fixture
  (4 antennas, 4,096 channels, 20 to 140 rows); c11, c12 carry c5's
  `DATA` (c11 adds `CORRECTED_DATA`, `MODEL_DATA`, and `MODEL_DATA` differs
  from `DATA`; c12 `SIGMA` per row); c13 has `WEIGHT` only; c6x has 4 fields,
  23 scans, 16 antennas, 128 channels, 4 partitions in each store (one per
  field); c8 has gaps; c9 has two windows (4 and 8 channels), which the MSv2
  path refuses (`inspect_ms`: one cell shape); c14 has decreasing
  frequencies, which xradio sorts. xradio names c6x's fields
  `<name>_<id>`, xarray-ms keeps the MSv2 names and no ids.

## 3. The piece built here (frozen scope)

**Stages on a store:** `flag` and now `calibrate` (`rang-core calibrate
CONFIG STORE`, `rang-core run` with `run.stages` within `[flag, calibrate]`).
`apply`, `image` and `selfcal` stay refused, the message naming this note.

**What calibrate takes on a store** (refused, exit 2, before anything is
written, otherwise):

- `complex` terms only. K, G, B, A, F and the polarisation terms run through
  `cal_chain` (CASA tables, MSv2 reads, sigma weights where a table is
  pre-applied; xradio keeps no sigma) and are refused by name.
- `calibrate.model.source` `unity` or `column`. `column` reads
  `MODEL_DATA` from the store's `model` data group and `CORRECTED_DATA`
  from `corrected` (refused when the group is absent). `setjy`, `manual` and
  `lsm` write `MODEL_DATA` and are refused (a model write into a store is
  not built).
- Fields by `all`, role or MSv2 name (a store's `<name>_<id>` also taken, as
  `flag.fields`); field ids are refused (an xarray-ms store keeps none).
- One spectral window and correlation setup over every partition (equal
  frequencies, polarisations XX, XY, YX, YY, equal antenna names), as the
  MSv2 path's single data description; otherwise refused naming the
  partitions. A partition the reader refuses, or whose W is refused
  (msv4-weights.md section 3), refuses the stage. `data.weights` `as_is`
  reads W; `uniform` unit weights, as on an MSv2.

**Rows** (`rang.msv4`): the store's rows are the partitions' rows, in
`ProcessingSet.names` order, each in `Partition.rows()` order, pads dropped.
Per row: `ANTENNA1`, `ANTENNA2` (indices into the common antenna names),
`TIME` (MJD seconds), `FIELD_ID` (the MSv2 id where `field_map` gives one,
else the field's index in first-appearance order), `DATA_DESC_ID` 0,
`SCAN_NUMBER` (the integer scan name; refused when not an integer). A
composite row source reads any list of these rows: `DATA` from the base
group, `MODEL_DATA` and `CORRECTED_DATA` from their own groups (per column,
not per source), `FLAG` and W from the base group, `FLAG_ROW` false.

**The stage** is `stage_calibrate`'s complex path unchanged
(`_solve_term`, `solve_partitions`, `partition_grid`'s stable sort by TIME,
chunked solves and their replayed stop, the gain store `<term>.qc` in the
run directory), fed the store's rows and the composite source. Chunk tasks
carry `params["msv4"]` so a worker process opens the same composite source.
`calibrate` writes nothing into the store: no model, no flags (the
`solver_flags` and residual-flag passes belong to `cal_chain`'s terms,
refused here). Run directory `<store>.rang-run`, as for flag.

**Not built:** apply, image, selfcal on a store (next notes); a `MODEL_DATA`
write into a store; chain terms; field ids on a store; several windows.
No new `RANG_*` variable; the CLI's options do not change.

## 4. Oracle and cases (frozen)

**Run root** `D:\rang\outputs\20261129-msv4-stages` (new). Inputs are copied
before any measurement (`inputs/ms/<case>.ms`, `inputs/ps/<arm>/<case>.ps.zarr`),
file counts and bytes checked; only the copies are read or run on:

| case | MS | stores |
| --- | --- | --- |
| c1 to c5 | `msv4-20261116/fixture/outer_scans/` scans 1, 4, 5, 8, 9 | `msv4-20261116/ps/<arm>/` |
| c8, c11, c12, c13, c14 | `msv4-20261116/ms/` | same root |
| c6x, c9 | `msv4-next-20261125/ms-src/` | `msv4-next-20261125/ps/<arm>/<case>-before.ps.zarr` |

Arms `xradio` (xradio 1.3.1, **deciding**) and `xms-auto` (xarray-ms 0.5.14
with `auto_corrs`, reported), as in M5. The stores were written on
2026-11-16 and 2026-11-25 (msv4-interop.md, msv4-flag-write.md); none is
rewritten.

**Configuration** `cal.yaml` (every case): `calibrate.primary.field: [all]`,
model `unity`, `data.weights: as_is`, four `complex` terms, solved in this
order: TA (solint int, freqint 256, 50 iterations, 1e-7, 0.99; M5's), TB,
TC and TD (section 2). `cal-model.yaml` (c11 only): the same with
`model: {source: column, column: MODEL_DATA}`, terms TA and TB.

**Oracle:** `rang-core calibrate cal.yaml <case>.ms` (the MSv2 stage,
this branch, run directory beside the run root's MS copy). The store run is
`rang-core calibrate cal.yaml <case>.ps.zarr`. Solutions are matched by
term and (MSv2 field name, scan).

**Measures:**

- **K0, exact control (deciding):** for every term and solution partition
  of the store run, the MSv2 path's `solve_partition` on the MS copy
  (`core_ms` reader, the MS's `inspect_ms` info), with the partition's MSv2
  rows passed in the store's order (each store row's MS row by M5's
  mapping, `msv4_m3m2._pick`) and the run's term and model, gives the store
  run's gains bit for bit (sha256 of the gains equal to the store summary's
  `gains_sha256`), equal flags, iterations and converged fraction. On c11
  with `cal-model.yaml` the model is read from the MS's `MODEL_DATA`.
- **K1, against the MSv2 stage (deciding):** per term and solution
  partition: the same partitions (term, field name, scan) in both runs;
  equal `rows`, `time_bins`, `freq_bins`, `iterations`,
  `converged_fraction`, `valid_fraction`; `gain_time` and `gain_freq` equal
  bit for bit; `gain_flags` equal; gains within **relative 1e-9** (max over
  cells finite in both and nonzero in the MSv2 run of |g_s - g_m| / |g_m|;
  M5's largest 9e-12 times 100). An iteration count or flag that differs is
  a K1 miss, whatever the gains.
- **K2, chunks and processes (deciding):** on c5 and c6x stores, the store
  run with `data: {processes: 2, threads: 2}` and with `data: {chunk_rows:
  7}` (chunked solves, two passes) gives the default store run's gains,
  flags, iterations and converged fractions bit for bit (`gains_sha256`
  and `.qc` contents).
- **K3, nothing written, refusals (deciding):** every file of each store
  has the same sha256 before and after its runs. Each of these exits 2,
  leaves the store's files unchanged and writes no stage state:
  `cal.yaml` with a G term; model `setjy`; `calibrate.primary.field: [0]`;
  c9's store (two windows); `rang-core apply cal.yaml STORE`.
  `rang-core config check cal.yaml STORE` exits 0 for `cal.yaml` on c5.
- **K4, the controls can fail (deciding for validity):** on c11 and c12
  (xradio), K0 with the base group's own weight variable for W (the reader
  before M5) gives other gains bytes than the store run; on c11 with
  `cal-model.yaml`, K0 with `MODEL_DATA` read from the base group (DATA
  against DATA) gives other gains bytes. If either does not hold, K0 is
  void on those cases.
- **Reported, no rule:** c14 (frequencies sorted by xradio: the store run's
  frequency bins are in ascending order; gains compared after matching bins
  by `gain_freq`, max relative difference); the max relative gain
  difference of K1 per term; whether the store run equals the MSv2 run bit
  for bit anywhere; wall seconds of each run under the lock.

## 5. Decision rule (frozen)

- **Pass:** K0, K1, K2 and K3 hold on every measured case of the `xradio`
  arm and K4 holds. Then the store order is the row order of a weighted
  stage on a store (gains within 1e-9 of the MSv2 stage, bit-identical to
  the MSv2 kernel fed the same order), and calibrate on a store (section 3
  scope) is offered for merge: C7 lifted for calibrate.
- **Order not accepted:** K0, K2, K3 and K4 hold, K1 misses (an iteration
  count, a flag or the tolerance). The wiring is right but the store order
  changes results beyond what is accepted: not offered; a later step needs
  an order-independent accumulation in the solver or an owner ruling.
- **Fail:** K0, K2 or K3 misses, or K4 does not hold. Not offered.
- `xms-auto` is read the same way and reported as met or not met.
- A bug found by a run may be fixed and the run repeated; runs are numbered
  from 01 and all recorded; the rule is read on the last run of the final
  code. A changed case, measure or tolerance is post hoc.

## 6. What a pass says, and what it does not

A pass says: on xradio 1.3.1 stores of these cases the calibrate stage with
`complex` terms and a `unity` or `column` model, run on the store, gives the
MSv2 stage's solution grid, flags and iteration counts exactly and its gains
within 1e-9 relative, and its gains are those of the MSv2 kernel fed the
store's row order bit for bit, at one or two processes and chunked. It does
not say that a store run is bit-identical to the MSv2 run (it is not, by
row order), nor anything about chain terms, model writes, several windows,
other writers, partly unwritten weights, `FLAG_ROW` (dropped by both
writers, M4) or stores of production size (the largest here is c6x).

## 7. Measured result (2026-11-30)

**Outcome under the frozen rule: pass** on the `xradio` arm; the `xms-auto`
arm is **met** on every deciding measure. The store order is adopted as the
row order of calibrate on a store; C7 is lifted for calibrate (section 3
scope). Receipt [results/msv4-calibrate/receipt-01.json](results/msv4-calibrate/receipt-01.json),
harness [msv4_calibrate.py](results/msv4-calibrate/msv4_calibrate.py), log
`measure-01.log`, `copy.json` (36 trees, 1.1 GB, counts and bytes checked).
Run root `D:\rang\outputs\20261129-msv4-stages`, host glacier (Windows,
shared), code `63c8901b`, the main checkout's `.venv` (xarray 2026.9.0,
zarr 3.4.2) with `PYTHONPATH` at the worktree's `python/` (extension copied
from the main checkout; `core/` and `src/` unchanged), heavy lock 4 slots
8 GB `--no-lend`, `RAYON_NUM_THREADS=4`. One run (01), 1,115 s.

| measure | xradio | xms-auto |
| --- | --- | --- |
| K0 kernel fed the store's order = store run, bit for bit | 130/130 solutions | 130/130 |
| K1 against the MSv2 stage (1e-9, flags, iterations exact) | 134/134 partitions hold; 130/130 deciding bit-identical | holds on every deciding case |
| K2 processes 2, `chunk_rows: 7` (c5, c6x) | bit-identical (up to 32 chunks) | bit-identical |
| K3 nothing written; 5 refusals exit 2, no state; config check 0 | holds | holds |
| K4 own weight (c11, c12), DATA as model (c11) | 4/4, 4/4, 2/2 differ | 2/2 differ (own weight n/a) |

- **K1 is stronger than the rule asked:** every deciding solution of the
  store run equals the MSv2 stage's bit for bit (max relative difference
  0 on all four terms, the stop test firing on TB, TC and TD), so on these
  cases calibrate on a store is identical to the MSv2 path, not merely
  within 1e-9. M5's 1.7e-12 to 9e-12 in the store order is not seen here.
  Section 8 (post hoc) explains why and what it does not cover: these MSs'
  cross rows meet each antenna's partners in the same order as the store's,
  so the 1e-9 bound was not exercised by K1.
- **c14 (reported):** xradio sorts channels ascending; after matching the
  MSv2 bins by `gain_freq`, flags and iterations equal and gains within
  2.1e-13 (TC) and 2.3e-14 or less (TA, TB, TD). On xms-auto the harness
  sorted the MSv2 bins although xarray-ms keeps the MS's descending order,
  so its c14 "misses" (gain_freq, flags, 31-171 relative) are the harness's
  mapping, not the stage; TD (`freqint: inf`) is bit-identical there. Not
  rerun (reported only).
- **Refusal messages:** a G term (CASA-style chain), `setjy` (writes
  MODEL_DATA), field id 0, c9 (partitions with different frequencies), and
  `apply` (not built yet) each name their reason; every store and MS copy
  hashes the same before and after.
- **Cost (reported):** the store run takes the MSv2 run's time on the
  fixture scans (c5 1.5 s against 1.4 s) and on c6x with xradio (25.1 s
  against 25.4 s); xarray-ms's c6x 45.8 s. `chunk_rows: 7` on c6x: 402 s
  (xradio, one zarr chunk per variable: each chunk task decodes the whole
  partition's variable) and 227 s (xarray-ms, 2 to 20 time chunks), against
  25-46 s unchunked. A store read per chunk task is the cost to cut before
  production-size stores (the open Rust reader question, msv4-weights.md
  section 8).
- **Process note:** during run 01, for about two minutes while only inline
  runs (c6x xradio `chunk_rows: 7`) were active, `python/rang/msv4.py` in the
  worktree held uncommitted apply code (additions only); it was reverted
  before any later process started, and the running process had imported
  the committed module at its start. No spawned worker read it.

**So:** calibrate with `complex` terms and a `unity` or `column` model runs on
an MSv4 store, in the store's row order, and on these cases gives the MSv2
stage's gains bit for bit. apply is next ([msv4-apply.md](msv4-apply.md)).

## 8. Post hoc checks (2026-11-30, after run 01; reported, no rule)

Labelled post hoc: written after the result was seen; they change neither
the frozen rule nor the outcome. Script
[posthoc_checks.py](results/msv4-calibrate/posthoc_checks.py), receipts
`posthoc-shuffle.json`, `posthoc-pads.json`, `posthoc-schema.json` beside it.

- **Why K1 is bit-identical, and the order the bound is for.** Within a
  time the MSs order cross rows (0,1), (0,2), (1,2), (0,3), ... and the
  stores (0,1), (0,2), (0,3), (1,2), ...: each antenna meets its partners in
  ascending order in both, so a solver that accumulates per antenna sums
  the same terms in the same order. On c5, c8 and c6x (terms TA-TD), the
  MSv2 kernel fed the MS's own order equals the store's (time, antenna1,
  antenna2) order bit for bit on every solve (100 of 100); fed three seeded
  random orders within each time (seeds 1-3), the gains differ by up to
  8.9e-14 (c5), 5.6e-14 (c8) and 1.2e-11 (c6x, 16 antennas) relative, with
  flags and iteration counts equal on all 300 shuffled solves. So an MS in
  another baseline order would be within the frozen 1e-9 on these cases,
  not bit-identical; "identical to the MSv2 path" holds for MSs whose
  baselines run in ascending antenna order per antenna, as here
  (MeerKAT's converted fixture and the c6x simulation). 141 s, 2 slots.
- **A writer outside rang reads what rang wrote** (for M9; recorded here
  with the other checks): xradio 1.3.1 (a fresh WSL venv from PyPI, with
  s3fs and dask, removed afterwards) opens M9's chain outputs of c5, c6x and
  c11 on both writers with `open_processing_set`, lists the `corrected`
  group in every partition, and `check_datatree` reports the same issues as
  on the input store (none, or xradio's own `pointing_xds` issue on its
  c5 and c11 stores).
- **M9's pads** (msv4-apply.md A1's clause): on c8 (4 pad cells per
  writer) the corrected variable at the pads equals the base group's
  values and FLAG at the pads is unchanged after the apply.

## For the coordinator

Branch `msv4-stages`: note `c95ce28e` (frozen before code), code `63c8901b`,
result `fad26d4c`. **Pass** on both writers: calibrate with `complex` terms
and a `unity` or `column` model runs on a store in the store's row order,
130/130 deciding solutions bit-identical to the MSv2 stage, processes 2 and
chunked runs bit-identical, nothing written to the store, refusals by name.
Not identical for an MS whose baseline order differs per antenna (section 8:
within 1.2e-11, below the frozen 1e-9). Open: chain terms (CASA tables,
xradio keeps no sigma), a MODEL_DATA write into a store (setjy), field ids
on a store, several windows, and the read cost per chunk task (`chunk_rows:
7` on c6x 402 s against 25 s). The full local check is left to the
coordinator's merge check.
