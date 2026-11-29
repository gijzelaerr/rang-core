# MSv4 apply: `rang-core apply CONFIG STORE` (M9)

2026-11-30, branch `msv4-stages`, gijzelaerr/rang-core issue #5, the second
stage of v0.7.0's row "calibrate, apply, image and selfcal on MSv4 stores
(C7 lifted)". Status: **frozen, not measured.** Sections 1 to 6 are frozen
in the commit that adds this note, before any code that writes a store's
corrected data; later changes are dated and labelled post hoc. No
performance or science claim: the step checks that the apply stage on a
store writes the MSv2 stage's `CORRECTED_DATA` and `FLAG` into the store.
It builds on calibrate on a store ([msv4-calibrate.md](msv4-calibrate.md),
M8) and the flag write path ([msv4-flag-write.md](msv4-flag-write.md),
[msv4-cli.md](msv4-cli.md)).

## 1. The step

On an MSv2 the apply stage (`stage_apply`, `applycal.apply_complex`) applies
each `complex` table of the run's calibrate stage on its own solution bins,
row chunk by row chunk (`core_tasks.plan_apply`, `_run_apply`: per row
`J_p D J_q^H`, flags OR'd where a solution is flagged), and writes
`apply.column` (default `CORRECTED_DATA`, added with DATA's values when
absent) and `FLAG` in one write-back session (flag version, journal). The
arithmetic is per row: the row order does not enter it. This step runs the
same specs on a store's rows and writes their partials into the store.

## 2. Probe before the freeze (2026-11-30)

Read only (`store_vars.py`, msv4-calibrate.md section 2, and the M6/M7
notes): xradio 1.3.1 and xarray-ms 0.5.14 keep a `corrected` data group only
when the MS had `CORRECTED_DATA` (c11 here): variable `VISIBILITY_CORRECTED`,
the base group's `FLAG` and `UVW`; xradio's `corrected` weight is
`WEIGHT_CORRECTED` (the MSv2 `WEIGHT_SPECTRUM`), xarray-ms's `WEIGHT`.
Every other case has the base group only. Both writers write consolidated
metadata in the root `zarr.json` (`xarray.open_datatree` reads it), so a
variable added without updating it would not be seen. xradio keeps one
chunk per variable on these cases; xarray-ms 2 to 20 time chunks.

## 3. The piece built here (frozen scope)

**Stages on a store:** flag, calibrate and now apply (`rang-core apply
CONFIG STORE`, `rang-core run` with stages within `[flag, calibrate,
apply]`). image and selfcal stay refused, naming this note.

**What apply takes on a store** (refused, exit 2, before anything is
written, otherwise): the tables of this run directory's finished calibrate
stage (complex only, as M8 makes), `apply.targets` or the default (each
term on the fields it was solved on), `apply.column: CORRECTED_DATA` only,
`apply.parang: false`, `apply.reweight.mode: off`. Field tokens as M8.

**Where it writes.** `apply.column` is the `corrected` data group's
correlated data variable.

- With a `corrected` group: its variable's values are written, nothing else
  of its metadata changes.
- Without one: the stage first adds it, as the MSv2 stage adds
  `CORRECTED_DATA` with DATA's values: in every partition the base group's
  correlated data variable's directory is copied byte for byte to
  `VISIBILITY_CORRECTED` (the name both writers use), the partition's
  `data_groups` gains `corrected` = {correlated data
  `VISIBILITY_CORRECTED`, the base group's flag, uvw and field-and-source,
  weight W (msv4-weights.md section 3), a description naming ra-ng}, and
  the root's consolidated metadata is rewritten (`zarr.consolidate_metadata`).
  This is a schema change of the store, recorded in the summary; a store
  without the group is otherwise unchanged by it.
- `FLAG` (the base group's flag variable, which every group shares on
  both writers; refused when a partition's groups name different flag
  variables): values written, dtype kept (uint8 on xarray-ms).

Writes go **per row chunk**, into the zarr arrays' regions holding the
chunk's rows (each partition's time range, read-modify-write of the
chunk's cells; pads and other rows keep their values), as each chunk's
partial arrives when the tasks run inline. With `data.processes` above 1
(workers read `FLAG` from the store while the stage writes), a term's
partials are held and written after its map, chunk by chunk; this costs
memory, is recorded in the summary and is not measured here.

**Flag versions and journal:** the MSv2 stage's order, with
`rang.msv4_flags`: restore what this run directory's last attempt saved,
`rang_original` if absent, `rang_apply_<UTC>` saved and the journal opened,
FLAG marked written before the first write, closed at the end. A rerun
(`--force`) restores the flags first and rewrites the corrected variable
from DATA, as on an MSv2.

**Not built:** image, selfcal on a store; parang and reweight on a store;
CASA tables; columns other than `CORRECTED_DATA`; object storage. No new
`RANG_*` variable.

## 4. Oracle and cases (frozen)

**Run root** `D:\rang\outputs\20261129-msv4-stages` (M8's), fresh copies of
the inputs under `apply-NN/` for every run (the stores are written).
Cases: c1 to c5, c6x, c8, c11, c12, c13 (deciding, as M8), c14 reported.
Arms xradio (deciding) and xms-auto (reported).

**Configuration** `apply.yaml`: M8's `cal.yaml` calibrate block (terms TA,
TB, TC, TD on `[all]`, model unity) and `apply.targets: [{field: [all],
tables: [TA, TB]}]` (TB applied on top of TA: the second table reads the
corrected variable), `run.stages: [calibrate, apply]`.

**Oracle:** `rang-core run apply.yaml <case>.ms` on a fresh MS copy: its
`CORRECTED_DATA` and `FLAG`. Store cells are matched to MS cells by M5's
mapping (`msv4_m3m2._pick`, channels mapped back on c14).

**Measures:**

- **A0, exact control (deciding):** the store's apply, run (by the harness,
  through the same `rang.msv4` function the stage calls) with the MSv2
  run's own gain tables (`TA.qc`, `TB.qc` of the MSv2 run, its partitions'
  field ids mapped to the store's by MSv2 name) on a fresh copy of the
  store, writes the MSv2 run's `CORRECTED_DATA` and `FLAG` bit for bit in
  every mapped cell.
- **A1, the store chain (deciding):** after `rang-core run apply.yaml
  STORE`, `FLAG` equals the MSv2 run's in every mapped cell, and the
  corrected variable equals its `CORRECTED_DATA` within
  |c_s - c_m| <= 1e-6 * max |c_m| over the row's cells, every row
  (the gains differ by up to 1e-9 relative by row order, M8; the bound is
  float32 resolution with margin). Pads keep their stored values.
- **A2, processes and chunks (deciding):** on c5 and c6x, the store chain
  with `data: {processes: 2, threads: 2}` and with `data: {chunk_rows: 7}`
  gives the default store chain's corrected variable and `FLAG` bit for
  bit.
- **A3, what is written (deciding):** the files that differ from the input
  store are: the chunk files of the corrected variable and of `FLAG` and,
  only on a store without a `corrected` group, the new variable's
  directory, each partition's `zarr.json` and the root `zarr.json`; the
  base group's correlated data, weights, UVW and every other file are
  unchanged. `<store>.flagversions/` holds `rang_original` and
  `rang_apply_<UTC>`, journal `closed`; restoring `rang_original` gives the
  input store's `FLAG` files byte for byte. `rang-core run apply.yaml STORE
  --force apply` gives the first chain's corrected variable and `FLAG` bit
  for bit. The new group reads back through `rang.msv4` with W as its
  weight.
- **A4, the control can fail (deciding for validity):** A0 with TB's
  gains conjugated gives other bytes than the MSv2 `CORRECTED_DATA` on
  every deciding case. If not, A0 is void.
- **Refusals (deciding, part of A3):** `apply.column: MODEL_DATA`,
  `apply.parang: true`, `apply.reweight.mode: residual` (each exit 2, store
  files unchanged), and `rang-core image apply.yaml STORE`.
- **Reported, no rule:** c14; the largest A1 difference; whether A1 holds
  bit for bit; wall seconds under the lock.

## 5. Decision rule (frozen)

- **Pass:** A0 to A3 hold on every measured case of the xradio arm and A4
  holds: apply on a store is offered for merge (C7 lifted for apply).
- **Fail:** any of A0 to A3 misses, or A4 does not hold. Not offered.
- xms-auto is read the same way and reported.
- Runs numbered from 01, all recorded; the rule is read on the last run of
  the final code; a changed case, measure or tolerance is post hoc.

## 6. What a pass says, and what it does not

A pass says: on xradio 1.3.1 stores of these cases, `rang-core run` with
calibrate and apply writes the MSv2 stage's flags exactly and its
corrected data within float32 resolution into the store (bit for bit when
fed the same tables), at one or two processes and chunked, with flag
versions and a journal as on an MSv2, changing only what it says. It does
not say anything about image or selfcal on a store, parang, reweight, CASA
tables, other writers, stores of production size, or the memory of the
held partials at several processes.

## 7. Measured result

Not measured.
