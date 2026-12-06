# MSv4 scope: rang writes a processing set and writes an MSv2 back

2026-12-05, branch `msv4-5`, gijzelaerr/rang-core issue #5. Status:
**measured, partial** (section 7; sections 1 to 6 frozen in fb0c6eb4,
before any code of the converter existed). Later changes are dated and
labelled post hoc. Engineering only: the note checks that a conversion
keeps the bits; it makes no image, calibration or speed claim.

## 1. Where #5 stands

Merged on `main` (each with its own note): rang reads an MSv4 processing set
([msv4-interop.md](msv4-interop.md)), flags it and writes FLAG back
([msv4-flag-write.md](msv4-flag-write.md), [msv4-cli.md](msv4-cli.md)), takes
weights from it ([msv4-weights.md](msv4-weights.md)), calibrates and applies on
it ([msv4-calibrate.md](msv4-calibrate.md), [msv4-apply.md](msv4-apply.md)) and
images it ([msv4-image.md](msv4-image.md)). Every store it has read was written
by xradio's converter or xarray-ms, both of which need arcae, which has no
Windows wheel. So a Windows user cannot make a store, and nobody can turn a
store back into an MSv2 for CASA, WSClean or QuartiCal. This note scopes that
missing piece: a converter in both directions, rang's own.

## 2. Layout target and fields (frozen)

**Target:** the xradio processing-set layout, `schema_version` 4.0.1 as xradio
1.3.1 writes it: a Zarr v3 DataTree with consolidated metadata, one child per
partition, `type: visibility`, data groups in the partition's `data_groups`
attribute, children `antenna_xds` and `field_and_source_<group>_xds`. The
xarray-ms layout is the same schema; rang reads both already. A store rang
writes must pass xradio's own `check_datatree` with zero issues and open with
xradio's `open_processing_set`.

**Partitioning:** one partition per (`OBSERVATION_ID`, `DATA_DESC_ID`,
`FIELD_ID`) of the MSv2, named `<ms stem>_<k>` in that key order. Every
partition then has one field per time (the schema's `field_name` is per time),
which xradio's `OBS_MODE` partitioning does not promise for every MS. A
(time, baseline) seen twice in a partition, or two scan numbers at one time in
a partition, is refused.

**What a partition holds (the fields rang needs):**

| Store | From the MSv2 | Notes |
| --- | --- | --- |
| `time` (Unix s) | `TIME - 3506716800.0` | exact both ways for MJD seconds in [1.75e9, 7.0e9] (Sterbenz); the writer checks `(t - c) + c == t` and refuses otherwise |
| `baseline_id`, `baseline_antenna{1,2}_name` | `ANTENNA1/2` with `ANTENNA::NAME` | baselines present in the partition, sorted by (ANTENNA1, ANTENNA2) |
| `frequency` (+ `channel_width`, `reference_frequency`, spw name) | `SPECTRAL_WINDOW` | sorted ascending as xradio does; `MSV2_CHANNEL` (frequency) keeps the MSv2 channel index, so a decreasing window comes back in its order |
| `polarization` | `POLARIZATION::CORR_TYPE` | MSv2 order |
| `VISIBILITY` complex64 | `DATA` | groups `corrected` (`VISIBILITY_CORRECTED`) and `model` (`VISIBILITY_MODEL`) when those columns exist, as xradio names them |
| `FLAG` bool | `FLAG` | |
| `WEIGHT` float32 | `WEIGHT_SPECTRUM` when the column exists and every cell is written, else `WEIGHT` repeated over channels | as msv4-interop.md 4 compares it |
| `UVW` float64 | `UVW` | |
| `EFFECTIVE_INTEGRATION_TIME`, `TIME_CENTROID` | `EXPOSURE`, `TIME_CENTROID - c` | |
| `scan_name` (per time) | `SCAN_NUMBER` as text | |
| `field_name` (per time) | `<FIELD::NAME>_<FIELD_ID>` | xradio's naming, plus a `FIELD_ID` variable in the field-and-source dataset, which `rang.msv4.field_map` already reads |
| `antenna_xds` | `ANTENNA` (all rows, MSv2 order), `FEED` receptors | unused antennas kept, so indices survive |
| `SIGMA_SPECTRUM` float32 | `SIGMA_SPECTRUM` when present | as xarray-ms writes it; rang's sigma rule reads it |

**Round-trip extras** (data variables outside the schema, which
`check_datatree` allows; xradio and xarray-ms ignore them). They exist only so
the MSv2 comes back bit for bit:

- `MSV2_ROW_ID` int64 (time, baseline_id): the MSv2 row of each cell, -1 at
  pads. The MSv2 interleaves partitions and does not sort baselines (the
  fixture puts autocorrelations first), so without it row order is lost.
- `MSV2_WEIGHT`, `MSV2_SIGMA` float32 (time, baseline_id, polarization): the
  row weights and sigmas. When `WEIGHT_SPECTRUM` exists, `WEIGHT` is not
  recoverable from it (on fixture scan 9 it equals the channel mean only to
  rounding).
- `MSV2_FLAG_ROW` bool and `MSV2_INTERVAL` float64 (time, baseline_id).

**Pads:** `VISIBILITY`, `UVW`, `WEIGHT` NaN, `FLAG` false (xradio's
`get_pad_value`), written explicitly (the zarr fill value of `VISIBILITY` is
`0j` in xradio's stores, and rang's reader drops a cell only when UVW and
VISIBILITY are NaN).

**Not carried** (an MSv2 written back has defaults there): `FLAG_CATEGORY`,
`ARRAY_ID`, `STATE_ID`, `PROCESSOR_ID`, `FEED1/2` (written back as 0, -1,
-1 and 0), `SOURCE`, `POINTING`, `HISTORY`, `WEATHER`,
`SYSCAL`, `STATE` contents, the `OBSERVATION` rows beyond telescope name. The
converter refuses an MS with more than one `ARRAY_ID` or non-zero `FEED1/2`.
`MS -> store -> MS` is therefore a round trip of the visibility data and the
metadata rang's stages read, not of the whole MS.

**Writer identity:** `creator.software_name` `rang-core`. `rang.msv4`'s weights
rule then takes the one `WEIGHT` every group names, and `field_map` reads
`FIELD_ID`; neither takes the xradio branch.

**Store to MSv2:** any visibility store rang reads (its own, xradio's,
xarray-ms's) becomes an MSv2 through `core_ms_write` (rang's own table
writer, no casacore): MAIN with `DATA` (+ `CORRECTED_DATA`, `MODEL_DATA` from
the groups), `FLAG`, `WEIGHT`, `SIGMA`, `WEIGHT_SPECTRUM`, `UVW`, `TIME`,
`ANTENNA1/2`, `DATA_DESC_ID`, `FIELD_ID`, `SCAN_NUMBER` and the time columns,
and the subtables `ANTENNA`, `FEED`, `SPECTRAL_WINDOW`, `POLARIZATION`,
`DATA_DESCRIPTION`, `FIELD`, `OBSERVATION`. With the extras, rows, channels,
`WEIGHT` and `SIGMA` come back as they were. Without them (a foreign store):
rows in (time, partition, baseline) order, pads dropped; antennas are the
union of the partitions' names in order of first appearance; `WEIGHT` is the
channel mean of the store's weight in float64 rounded to float32, `SIGMA`
`1/sqrt(WEIGHT)` (0 where WEIGHT is 0) unless `SIGMA_SPECTRUM` exists (then its
channel mean); `FIELD_ID` from `FIELD_ID` or an xradio `_<id>` suffix, else
fields numbered in order of first appearance. These are conventions, stated
and not claimed equal to anything.

**Behind the ChunkSpec:** both directions are `core_tasks` chunk tasks:
`msv4_export` reads a (partition, time block) of MSv2 rows and returns the
gridded block; `msv4_import` reads the store cells of a block of MSv2 rows and
returns the columns. The parent is the one writer (the `core_tasks` contract),
writing each partial as a whole-chunk region (store: zarr chunks of `time_rows`
times) or a row range (MSv2). Any process count gives the same bytes.

## 3. Python first; `zarrs` and arcae

- **Python first (this piece).** The converter is Python over xarray, zarr 3
  and numcodecs, the existing `[msv4]` extra (Python 3.11+); no new
  dependency. MSv2 reads and writes go through rang's Rust table reader and
  writer, so the only Python on the hot path is the zarr encode and the
  gridding index.
- **Rust `zarrs` (not built).** It would remove the Python boundary per
  chunk (Simon Perkins' point in [multi-node-scope.md](multi-node-scope.md)
  section 7), but msv4-weights.md measured `Partition.rows()` at 5-152 ms and
  msv4-image.md chose the Python reader by its frozen speed rule. A Rust
  reader or writer waits for a production-size store and a frozen speed bar.
- **arcae (open owner decision, D-arcae).** arcae reads MSv2 edge cases rang
  refuses (R1-R3 of msv2-edge-cases.md: IncrementalStMan arrays,
  TiledCellStMan) but has no Windows wheel and is 0.5.x. Options: (a) rang
  keeps its own MSv2 reader and this converter, arcae and xradio stay oracles
  (this note's default); (b) an optional `[arcae]` path (Linux/macOS) for
  MSs rang refuses; (c) contribute rang's Rust reader as an arcae backend.
  Nothing here depends on the choice.

## 4. Cases (frozen)

Sources copied into the run root `D:\rang\outputs\20261205-msv4-5\in`
(glacier) before use:

| id | source | why |
| --- | --- | --- |
| c1-c5 | the public fixture `outer_scans.zip` (copied from `D:\rang\outputs\cta-20261113-inputs`), scans 1, 4, 5, 8, 9 | the fixture: 4 antennas with autocorrelations first in each time, 4096 channels, `WEIGHT_SPECTRUM`, `SIGMA_SPECTRUM` |
| c6x | `msv4-next-20261125/ms-src/c6x.ms` (12,480 rows, 16 antennas, 4 fields, 23 scans, 64 channels) | the small cut: several fields, scans, partitions |
| c8 | `msv4-20261116/ms/c8-scan9-gaps.ms` | missing cells, so pads |
| c9 | `msv4-next-20261125/ms-src/c9.ms` (m05: two windows, 4 and 8 channels) | two cell shapes; equals `tests/data/msv4/m05.zip`'s MS |
| c10-c14 | `msv4-20261116/ms/`: `FLAG_ROW` set, `CORRECTED_DATA` and `MODEL_DATA`, `SIGMA` only, no spectral weights, decreasing frequencies | the M3 paths of msv4-interop.md 11 |

## 5. Gates and oracle (frozen)

Equality is bit-identical throughout (dtype, shape and bytes; NaN payloads and
signed zeros count), except where a row says otherwise. No tolerance.

- **R1 round trip (deciding):** MSv2 → rang store → MSv2 (rang). Read with
  `rang.core_ms`, as whole columns in row order: `DATA`, `FLAG`, `WEIGHT`,
  `WEIGHT_SPECTRUM` (where the source has it), `UVW`, `TIME`, `ANTENNA1`,
  `ANTENNA2`, and `ANTENNA::NAME`, `ANTENNA::POSITION`.
- **R2 (reported, not deciding):** `SIGMA`, `SIGMA_SPECTRUM`, `FLAG_ROW`,
  `INTERVAL`, `EXPOSURE`, `TIME_CENTROID`, `SCAN_NUMBER`, `FIELD_ID`,
  `DATA_DESC_ID`, `CORRECTED_DATA`, `MODEL_DATA`, `SPECTRAL_WINDOW::CHAN_FREQ`
  and `CHAN_WIDTH`, `POLARIZATION::CORR_TYPE`, `FIELD::NAME` and `PHASE_DIR`.
- **X1 cross-read through rang (deciding):** xradio 1.3.1 converts the same
  MSv2 (WSL, defaults as msv4-interop.md 4). `rang.msv4` reads the base group
  of both stores; rows matched by (window by frequency set, `TIME`, antenna
  names); `DATA`, `FLAG`, `WEIGHT_SPECTRUM`, `UVW`, `TIME` equal and coverage
  exact both ways.
- **X2 cross-read through xradio (deciding):** in WSL, without rang:
  `check_datatree` on rang's store reports no issue (after importing
  `xradio.measurement_set.schema`), xradio's `open_processing_set` opens it,
  and xarray compares `VISIBILITY`, `FLAG`, `WEIGHT`, `UVW` of rang's store
  with xradio's at equal (time, baseline antenna names, frequency,
  polarization), every non-pad cell of each store found in the other.
- **X3 foreign store to MSv2 (reported):** xradio's store → MSv2 (rang),
  compared with the source by row key on `DATA`, `FLAG`, `UVW`, `TIME`,
  antenna names, `WEIGHT_SPECTRUM`.
- **P1 chunk tasks (deciding):** c5 and c6x converted with `time_rows` 3 and
  processes 2 give the same MSv2 written back as R1, and the same decoded
  store values as the default run.
- **T1 (reported):** wall time of each conversion, glacier, shared slots,
  labelled as such.

Expected differences, written before any comparison: `creator`, `creation_date`
and data-group `date`; partition names and count (rang splits by field,
xradio by `OBS_MODE`); rang's `MSV2_*` extras and `SIGMA_SPECTRUM`; xradio's
`pointing_xds`, `weather_xds`, `system_calibration_xds`, `observation_info`
contents; zarr chunking and codecs. None of these is compared.

## 6. Decision rule (frozen)

- **Pass:** R1, X1, X2 and P1 hold on every case. The converter merges behind
  the `[msv4]` extra.
- **Partial:** R1 holds on every case and X1 or X2 misses on some; the miss is
  named here and the converter merges with it documented.
- **Fail:** R1 misses on any case not refused by section 2. Not merged.
- A converter bug found by a run may be fixed and the run repeated; every run
  is recorded with its number and the rule applies to the last run on the
  final code. A changed case list, field list or tolerance is post hoc.

## 7. Measured result (2026-12-05)

Status: **measured, partial under the frozen rule** (R1, X1, P1 hold on every
case; X2 misses `WEIGHT` on c11 and c12, a writer convention named below).
Run root `D:/rang/outputs/20261205-msv4-5` (glacier, shared heavy-lock
slots); archive [results/msv4-scope/](results/msv4-scope/): `receipt-01.json`
(R1, R2, X1, X3, P1, T1), `x2-02.json` (X2), `xradio-convert.json` (xradio's
conversions and the oracle versions), `receipt-00-dev.json`,
`x2-01-log.txt`. Code `rang.msv4_convert` at the commit before this section;
harness `roundtrip.py` (Windows, the worktree's venv: Python 3.13.16, xarray
2026.12.0, zarr 3.4.2) and `xradio_side.py` (WSL: xradio 1.3.1, arcae 0.5.9,
zarr 3.4.2, xarray 2026.12.0, numcodecs 0.17.1, python-casacore 3.8.1). The
section 5 note on xarray 2026.9.0 for the earlier notes no longer holds: the
oracle venv was rebuilt and resolved 2026.12.0.

**Runs, all recorded:**

- **run-00 (development, not deciding):** main checkout's venv with the
  worktree on `PYTHONPATH`, started while xradio was still converting, so X1
  and X3 read half-written xradio stores on c4 and c6x (coverage "mismatch",
  0 xradio rows) and X3 failed on a harness bug (0-d string cells used as
  keys). R1 matched on all 13 cases.
- **run-01 (deciding for R1, R2, X1, X3, P1, T1):** the worktree's venv after
  every xradio store was complete, harness bug fixed (no converter change
  since run-00). A first launch of run-01 did not start (the lock wrapper
  found WSL's `bash`); nothing ran.
- **X2 attempt 01:** stopped at c9 on a harness bug: the cell key lacked the
  window, so c9's two windows collided at one time. c1-c8 had all matched.
  **X2 attempt 02** (key includes the window, same stores) decides.

| case | rows | partitions (rang / xradio) | R1 | R2 | X1 | X2 schema / open / values | X3 | P1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| c1-c4 | 20 each | 1 / 1 | match | match | match | 0 issues / ok / match | match | |
| c5 | 140 | 1 / 1 | match | match | match | 0 / ok / match | match | match |
| c6x | 12,480 | 4 / 4 | match | match | match | 0 / ok / match | match | match |
| c8 (pads) | 136 | 1 / 1 | match | match | match | 0 / ok / match | match | |
| c9 (two windows) | 36 | 2 / 2 | match | match | match | 0 / ok / match | match | |
| c10 (`FLAG_ROW`) | 140 | 1 / 1 | match | match | match | 0 / ok / match | match | |
| c11 (corrected, model) | 140 | 1 / 1 | match | match | match | 0 / ok / **WEIGHT mismatch** (1,070,235 of 2,293,760 cells) | match | |
| c12 (`SIGMA` only) | 140 | 1 / 1 | match | match | match | 0 / ok / **WEIGHT mismatch** (all cells) | match | |
| c13 (no spectral weights) | 140 | 1 / 1 | match (`WEIGHT_SPECTRUM` absent in both) | match | match | 0 / ok / match | match (no source `WEIGHT_SPECTRUM`) | |
| c14 (decreasing) | 140 | 1 / 1 | match | match | match | 0 / ok / match | match | |

- **R1:** `DATA`, `FLAG`, `WEIGHT`, `WEIGHT_SPECTRUM`, `UVW`, `TIME`,
  `ANTENNA1`, `ANTENNA2`, `ANTENNA::NAME` and `::POSITION` bit-identical as
  whole columns in MSv2 row order on all 13 cases, including the fixture's
  autocorrelations-first order, c6x's interleaved fields and c14's
  decreasing channels.
- **R2:** every reported column present in the source matches too (`SIGMA`,
  `SIGMA_SPECTRUM`, `FLAG_ROW` on c10, `INTERVAL`, `EXPOSURE`,
  `TIME_CENTROID`, `SCAN_NUMBER`, `FIELD_ID`, `DATA_DESC_ID`,
  `CORRECTED_DATA` and `MODEL_DATA` on c11 and c12, `CHAN_FREQ`,
  `CHAN_WIDTH`, `CORR_TYPE`, `FIELD::NAME`, `PHASE_DIR`).
- **X2's miss is xradio's base weight.** On c11 and c12 (both have
  `CORRECTED_DATA`) xradio 1.3.1 writes the MSv2 `WEIGHT_SPECTRUM` as
  `WEIGHT_CORRECTED` and a base-group `WEIGHT` derived from sigma: on c11 it
  equals 1/`SIGMA_SPECTRUM`² within 1e-6 relative in 137 of 140 rows, on c12
  (no `SIGMA_SPECTRUM`) 1/`SIGMA`² in 139 of 140 rows (a diagnostic read on
  2026-12-05 after the run; the remaining rows were not examined). This is
  the rule [msv4-weights.md](msv4-weights.md) measured. rang writes
  `WEIGHT_SPECTRUM` as the one `WEIGHT` every group names. X1, where
  `rang.msv4` takes xradio's `WEIGHT_CORRECTED` under the msv4-weights rule,
  matches on both cases, so a rang stage reads the same values from either
  store. This difference was not listed under section 5's expected
  differences, so the frozen rule gives **partial**. It is named here and not
  changed post hoc. Copying xradio's rule would make rang's base weight
  differ from the MSv2 weight its own stages use; an xradio-based reader
  meanwhile gets a different base weight from rang's store than from
  xradio's (owner decision D-weight below).
- **X3:** xradio's stores written back by rang (no extras: rows in time,
  partition, baseline order) equal the source row by row in `DATA`, `FLAG`,
  `UVW`, `TIME`, antenna names and (ascending channels) `WEIGHT_SPECTRUM`
  on all 13 cases (c11, c12: xradio's `WEIGHT_CORRECTED`, by the weights rule).
- **P1:** c5 and c6x at `time_rows` 3, `block_rows` 97 and 2 processes:
  the MSv2 written back equals run-01's in every R1 and R2 column, and every
  decoded store variable equals the default run's.
- **T1 (glacier, 2 shared slots, small cases, labelled as such):** MSv2 →
  store 0.28-1.42 s per case (6.4 s for the first case, imports included),
  store → MSv2 0.32-1.20 s; c6x 1.42 s and 1.20 s for 12,480 rows × 64
  channels; P1 at 2 processes 3.7 s (c5) and 7.4 s (c6x), process start-up
  included. xradio's converter in WSL: 2.6-8.5 s per case. No speed claim.
- **Sizes:** rang's c5 store 36 MB against xradio's 27 MB (rang keeps
  `SIGMA_SPECTRUM` and the extras), c6x 52 MB against 52 MB.

**Departures from section 2, post hoc (2026-12-05), none changing a compared
value:**

- The store also carries `MSV2_CHAN_WIDTH` (frequency) and a partition
  attribute `rang_msv2` (MSv2 `OBSERVATION_ID`, `DATA_DESC_ID`, `FIELD_ID`,
  window and polarization ids, and whether `WEIGHT_SPECTRUM` and
  `SIGMA_SPECTRUM` were present). R2's `DATA_DESC_ID` and `CHAN_WIDTH`
  matches depend on them; xradio's schema check accepts them.
- Blocks are appended along `time` by xarray (`append_dim`) in plan order,
  not written as pre-created regions; each block is still whole zarr chunks.
- After the run, `time_rows` defaults to a byte budget (`CHUNK_BYTES`,
  256 MiB of `VISIBILITY` per chunk, 1 to 64 times) instead of a fixed 64:
  a full MeerKAT dump (2016 baselines × 4096 channels × 4 correlations,
  about 264 MB per time) would otherwise make 17 GB chunks, beyond Blosc's
  2 GiB buffer. Every measured case gives 64 under the budget, so run-01's
  stores are what the new default writes; chunking does not change values
  (P1).
- An unreadable `SIGMA_SPECTRUM` is now refused instead of silently left
  out. **Not covered by any case:** `WEIGHT_SPECTRUM` or `SIGMA_SPECTRUM`
  present but unwritten (the `WEIGHT` fallback runs per block, so a
  partition with both kinds of block gets `WEIGHT` repeated where unwritten
  and loses `WEIGHT_SPECTRUM` on the way back); no full-size dump was
  converted.

**run-02 (2026-12-05, final code: byte-budget `time_rows`, `SIGMA_SPECTRUM`
refusal):** R1, R2, X1, X3 and P1 repeated on all 13 cases, all as in run-01
(`receipt-02.json`). X2 was not rerun: run-01's stores are what the final
code writes (64 times per chunk on every case).

**Extra check, post hoc (not in the rule):** python-casacore 3.8.1 (WSL)
read rang's written-back MSs of c5, c6x, c8, c9, c10, c11, c13 and c14 from run-01: `DATA`, `FLAG`, `WEIGHT`, `WEIGHT_SPECTRUM`, `SIGMA`, `UVW`, `TIME`, `ANTENNA1/2`, `FIELD_ID`, `SCAN_NUMBER`, `CORRECTED_DATA` per `DATA_DESC_ID`, and `ANTENNA::NAME` and `POSITION`, equal the source read the same way, byte for byte, on all eight (`casacore-read.json`).

Unit tests (`tests/test_msv4_convert.py`) repeat R1, X1, X3 and P1 on m05
(c9's MS and xradio's store of it, `tests/data/msv4/m05.zip`) in CI.

## For the coordinator

- Offered for merge as **partial**: X2's `WEIGHT` on c11 and c12 is xradio's
  base-weight convention (section 7); everything else passes.
- Open owner decisions: D-arcae (section 3); D-weight: the base group's
  weight in a rang-written store with `CORRECTED_DATA` (now the MSv2
  `WEIGHT_SPECTRUM`, as rang's stages use; xradio writes a sigma-derived
  weight there). Nothing posted on #5.
- Not done: a CLI command (`rang-core convert`), a Rust `zarrs` path,
  object storage, the `POINTING`/`SOURCE`/`STATE` subtables.
