# MSv4 image: GeMClean reads a store (M10)

2026-11-30, branch `msv4-image`, gijzelaerr/rang-core issue #5, the third
stage of v0.7.0's row "calibrate, apply, image and selfcal on MSv4 stores
(C7 lifted), each stage identical to the MSv2 path, with its own gate".
Status: **measured; run 03 passes** (2026-11-30, after A3's report-determinism fix; runs 01 and 02 failed as frozen on report keys that varied between identical MSv2 runs; I5's report clause differs from the base only by the key A3 removed). Sections 1 to 7 are frozen in the commit that
adds this note, before any code that reads a store for GeMClean; later
changes are dated and labelled post hoc. No science claim. One performance
decision (section 5, which reader) is made by a frozen rule. It builds on
calibrate ([msv4-calibrate.md](msv4-calibrate.md), M8) and apply
([msv4-apply.md](msv4-apply.md), M9) on a store.

## 1. The step

The image stage (`stage_image`) runs GeMClean (`python -m rang.gemclean`,
the extension's `gemclean_main`, or a gemclean binary) on an MS: GeMClean
reads the MS itself (`gemclean::input::read_ms_sink`: the selected rows'
UVW, the data column, FLAG, WEIGHT_SPECTRUM or WEIGHT, FLAG_ROW; CHAN_FREQ,
CHAN_WIDTH, CORR_TYPE and the field's PHASE_DIR from the subtables) and
forms Stokes and weights per row chunk. On a store the stage is refused
(C7). This step gives GeMClean a store reader, so that `rang-core run`
images a store's `base` group, or its `corrected` group after apply,
without converting it.

## 2. Probe before the freeze (2026-11-30)

MSv2 side only; no store was read for imaging and no reader code exists.
Scripts and receipts in `D:\rang\outputs\20261130-msv4-image\probe\`
(`permute_ms.py`, `order_probe.py`, `arms_probe.py`, `arms/*.json`;
archived with the receipt). Image stage on an MS copy, `fields: [all]`,
`size: [256, 256]`, `scale: 20asec` (c6x `10asec`), `threads: 4`, otherwise
the stage's defaults (Briggs 0, `auto_threshold: 3`, accuracy 1e-4 single).

- **Reruns are exact.** Two copies of c5 imaged give byte-identical FITS
  (dirty, psf, model, residual, restored). The report differs only in
  `argv` and `ms` (paths), every key holding `seconds`
  (`seconds.*`, `run.seconds.*`, `run.cycles[*].seconds.*`,
  `run.correction_seconds_per_step`), `peak_memory_bytes` and
  `memory_estimate.{bytes, gib, inputs.resident, inputs.resident_peak,
  phases[*].bytes}` (measured process memory).
- **Row order changes the bytes.** The stores are sorted by (time,
  antenna1, antenna2) and hold no MSv2 row number (msv4-calibrate.md
  section 2); within a time the fixture MSs order cross rows (0,1), (0,2),
  (1,2), (0,3), ... The same MS with its rows rewritten in (TIME, ANTENNA1,
  ANTENNA2) order by rang's table writer (126 of 140 rows move on c5, 120
  of 136 on c8, 0 of 12,480 on c6x) gives other bytes: the gridder keeps
  row order within a tile (`wgridder::layout`) and sums in that order. On
  c1, c5, c8, c11, c13 and 10 option arms (below) the largest
  |difference| / max |image| over all FITS is 2.8e-6 (c1, IQUV), PSFs
  2.5e-7 to 1.3e-6, restored images up to 5.6e-7; FITS cards that differ:
  `BMAJ`, `BMIN`, `BPA`, `WSCIMGWG`; component counts, major cycles, stop
  reasons and the nonzero support of every model equal in every probed run
  (the probe script's own last-line comparison was wrong for IQUV, where
  the per-polarisation summary line is not last; the reports agree). On
  c6x (rows already in that order) every FITS and report is identical.
- Option arms that ran: Briggs 0 (default), natural, uniform,
  `channels_out: 2` with `join_channels`, `average_channels: 2`, `pol: IQUV`
  with `join_polarizations` and `extra_args: [-reorder]`, `multiscale`,
  `minuvw_m`/`maxuvw_m` (c5 35-65 m, c6x 300-3000 m), `data.scans` (c5
  [9], c6x [1, 2, 3, 4, 6, 8]), `data.weights: uniform`. `minuvw_m: 100`
  selects nothing on the fixture (baselines 29-74 m) and was replaced.
- Stores: xradio keeps one chunk per variable (blosc lz4, no shuffle);
  xarray-ms 0.5-0.7 MB zstd chunks (c5 VISIBILITY `[4, 5, 2048, 2]`). On
  c6x xradio's partitions have 120 baselines (no autocorrelations: the MS
  has none), xarray-ms's 136 (autocorrelation cells all pads).
- `zarrs` 0.23.14 (MIT OR Apache-2.0) reads zarr v3 with blosc and zstd
  through the C libraries `blosc-src` and `zstd-sys`; not yet built here.

## 3. The piece built here (frozen scope)

**Stages on a store:** flag, calibrate, apply and now image (`rang-core
image CONFIG STORE`, `rang-core run` with stages within `[flag, calibrate,
apply, image]`). selfcal stays refused, naming this note.

**GeMClean's input becomes a source.** Under `read_ms_sink`, `band`,
`channel_widths` and `selected_rows` the MS's main table and subtables are
read through one interface: rows (`nrows`, a column's cells for rows
`start..start + count`, whether a column exists) and the band (`CHAN_FREQ`,
`CHAN_WIDTH`, `CORR_TYPE` of a data description, `PHASE_DIR` of a field,
the number of fields). The MS implements it with the present reads; the
row mask, the weight-spectrum rule, the chunk loop and the Stokes and
weight arithmetic (`stokes_cell`, `stokes::cell`) are one code for both.
The MS path's outputs do not change (measure I5).

**The store's rows** are calibrate's (`rang.msv4.StoreSource`): the
partitions in `ProcessingSet.names` order, each in `Partition.rows()`
order, pads dropped. Per row: `FIELD_ID` and `SCAN_NUMBER` as
`rang.msv4.calibrate_info` gives them, `DATA_DESC_ID` 0, `ANTENNA1`,
`ANTENNA2`, `UVW`, `FLAG_ROW` false; `DATA` from the base group,
`CORRECTED_DATA` and `MODEL_DATA` from their groups (absent column when the
group is absent), `FLAG` and `WEIGHT_SPECTRUM` (W, msv4-weights.md) from
the base group. The band: the first partition's frequencies, its
`channel_width` attribute per channel, the correlation codes, one spectral
window and correlation setup over every partition (as M8; c9 refused), the
`FIELD_PHASE_CENTER_DIRECTION` of the field's partition (radians). Reads
follow the zarr chunk grid along time, so each chunk of a variable is
decoded once per pass.

**Which reader feeds it** is decided by section 5 before it is built in
the tree: (P) the store read in Python by `rang.msv4` and handed to the
extension's GeMClean through the source interface, or (R) the same rows
read in Rust with the `zarrs` crate. Whichever is chosen, the store rules
(W, pads, field ids, uint8 FLAG) stay as `rang.msv4` defines them.

**What image takes on a store** (refused, exit 2, before anything is
written, otherwise): `image.write_model: false` (a MODEL_DATA write into a
store is not built); with reader P, `image.gemclean: auto` (a gemclean
binary given by path reads MSv2 only); gemclean's `-predict` and
`-update-model` on a store refused by gemclean. `image.column` `auto`
(`CORRECTED_DATA` after this run's apply, else `DATA`), `DATA`,
`CORRECTED_DATA` or `MODEL_DATA`, refused when the group is absent. The
stage writes nothing into the store. Run directory `<store>.rang-run`.

**Not built:** selfcal on a store; a model write into a store; several
windows; polarisations other than XX, XY, YX, YY on a store (M8's rule);
object storage. `-memory-limit` runs on a store, but its estimate was
calibrated on MS reads (gemclean-memlimit.md) and is not checked here. A
field split over several partitions is read in partition order, which may
not be time order; not measured (no such case). No new `RANG_*` variable.

## 4. Oracle and cases (frozen)

**Run root** `D:\rang\outputs\20261130-msv4-image`. Inputs copied first
(`inputs/ms/<case>.ms`, `inputs/ps/<arm>/<case>.ps.zarr`, file counts and
bytes checked); every run works on a fresh copy of what it writes.

| case | MS | stores |
| --- | --- | --- |
| c1 to c5 | `msv4-20261116/fixture/outer_scans/` scans 1, 4, 5, 8, 9 | `msv4-20261116/ps/<arm>/` |
| c8, c11, c12, c13, c14 | `msv4-20261116/ms/` | same root |
| c6x, c9 | `msv4-next-20261125/ms-src/` | `msv4-next-20261125/ps/<arm>/<case>-before.ps.zarr` |

Deciding cases c1 to c5, c6x, c8, c11, c12, c13 (as M8, M9); c14 reported;
c9 a refusal. Arms `xradio` (xradio 1.3.1, **deciding**) and `xms-auto`
(xarray-ms 0.5.14, reported, read by the same rule).

**Configurations.** `image.yaml`: section 2's (stages `[image]`).
`chain.yaml`: M9's `apply.yaml` (M8's terms TA to TD on `[all]`, model
unity, `apply.targets` TA then TB) with stages `[calibrate, apply, image]`
and section 2's image block (the image reads `CORRECTED_DATA`, the store's
`corrected` group). Option arms: the ten of section 2, on c5 and c6x.

**The control MS.** For each case and arm, the MS copy rewritten by rang's
table writer (`core_ms_write`) with its main-table rows in the store's row
order: the MS row of each store row by M5's mapping (`msv4_m3m2._pick`),
in `StoreSource` order. Subtables unchanged.

**Measures:**

- **I0, inputs exact (deciding):** GeMClean's input read from the store
  (the Stokes I rows: UVW, frequencies, visibilities, weights, row flags,
  phase centre, total rows; channel widths; the weight-spectrum flag) equals
  the same read from the control MS bit for bit, for `DATA` on every case
  and `CORRECTED_DATA` after the chain on c5, c6x, c11. Read through a
  function of the extension that returns the arrays `read_ms` forms.
- **I1, exact control (deciding):** `rang-core image image.yaml STORE`
  against `rang-core image image.yaml CONTROL_MS`: every FITS of every field
  (dirty, psf, model, residual, restored) byte-identical; each
  `-report.json` equal after dropping the keys of section 2's rerun list
  (`argv`, `ms`, keys holding `seconds`, `peak_memory_bytes`, the five
  `memory_estimate` keys).
- **I2, against the MSv2 stage (deciding):** `rang-core image image.yaml
  STORE` against the same on the MS copy itself (MSv2 order).
  Named in advance as not bit-identical where the MS's row order differs
  from the store's (section 2); there:
  - per FITS: |difference| <= **3e-5** x max |MSv2 image| over the image
    (ten times the probe's largest 2.8e-6); the nonzero support of each
    model image equal; header cards equal except `BMAJ`, `BMIN`, `BPA`
    (relative 1e-6) and `WSCIMGWG` (relative 1e-12);
  - per report, after the rerun list: every string, integer and boolean
    equal (components, major cycles, stop reasons, rows, visibilities
    weighted, per cycle); `weight_sum` relative 1e-12; beam axes and angle
    relative 1e-6; other floats reported (largest relative difference), no
    rule.
  Where no row moves (c6x and any case whose control MS equals the MS row
  for row) I2 is I1's rule: byte-identical.
  A differing component count, major-cycle count or stop reason is its own
  outcome ("CLEAN path differs"), not a tolerance miss.
- **I3, the chain, chunks, processes (deciding):** on c5, c6x, c11:
  `rang-core run chain.yaml STORE` against `rang-core run chain.yaml
  CONTROL_MS`: images byte-identical and reports equal as I1 (the gains and
  CORRECTED_DATA are equal by M8's K0 and M9's A1). On c5 and c6x, the
  store chain with `data: {chunk_rows: 7}` and with `data: {processes: 2,
  threads: 2}` gives the default store chain's FITS byte for byte.
- **I4, options (deciding):** on c5 and c6x, each option arm of section 2:
  I1's rule (store against control MS) and I2's rule (store against the
  MS).
- **I5, the MSv2 path unchanged (deciding):** after the change, the image
  stage on c5 and c6x MS copies (`image.yaml`, and the IQUV and chan2join
  arms) gives the FITS of the same runs with an extension built from this
  branch's base `0f3b0cb8` (built and kept before any code change) byte
  for byte, and reports equal as I1. The Rust and Python test suites pass.
- **I6, teeth (deciding for validity):** (a) after the chain on c5 and
  c11, the store's image read from the base group instead of `corrected`
  gives other FITS bytes than the control MS's CORRECTED_DATA image;
  (b) on xradio c11 and c12, the store read with the base group's own
  weight variable (1/SIGMA^2) instead of W gives other FITS bytes than
  I1's. If either does not hold, I0 and I1 are void on those cases.
- **I7, nothing written, refusals (deciding):** every file of a store has
  the same sha256 before and after `rang-core image image.yaml STORE`. Each
  of these exits 2, leaves the store unchanged and writes no image stage
  state: `image.write_model: true`; `image.gemclean` set to a binary's path
  (reader P only); c9's store; `image.column: MODEL_DATA` on a store
  without a `model` group; `rang-core run` with selfcal on a store;
  `python -m rang.gemclean -predict ... STORE`. `rang-core config check
  image.yaml STORE` exits 0 on c5.
- **Reported, no rule:** c14 (xradio sorts channels; the control cannot
  reorder channels: store against MS, I2's numbers); the xms-auto arm;
  wall seconds; peak memory.

## 5. The reader (frozen rule)

**Bench stores (synthetic, labelled so).** c5's two stores (xradio,
xms-auto) tiled 60 times along time (840 times x 10 baselines x 4,096
channels x 4 correlations: VISIBILITY 1.1 GB, WEIGHT 0.55 GB, FLAG 0.14
GB uncompressed), times shifted by whole scan lengths, every variable
otherwise repeated, each writer's codecs and chunk shapes as on c5 (xradio
one chunk per variable, blosc lz4; xarray-ms its c5 chunk shapes, zstd 0),
written with zarr 3.4.2 into `bench/`. Not used by the gate.

**Measure.** The seconds spent reading GeMClean's input from a bench store
in GeMClean's own request pattern (the default image stage's read of
`DATA`, field 0; every row, every column it reads, in its row chunks):
(P) inside the image stage, the Python source's cumulative read time, which
it reports in the gemclean log; (R) an out-of-tree program
(`~/Build/tmp/20261130-rang-zarrs`, zarrs 0.23.14 with its `blosc` and
`zstd` features) that reads the same variables over the same time ranges
and assembles the same row-major cells (pads dropped) into memory. Each 3
times, median; heavy lock 4 slots `--no-lend`, `RAYON_NUM_THREADS=4`, blosc
threads 4. Also reported: the image stage's wall on the bench stores with
reader P and `size: [1024, 1024]`, scale 20asec, otherwise section 2's
block; the peak memory of both; R's build (crates added, C libraries,
build time, extension size).

**Rule.** R is built into the tree, in place of P, only if all hold:
R builds and runs on this host (Windows, MSVC); on both bench stores R's
median read time is at most **0.5** x P's; and on both, P's read time is at
least **10 %** of the image stage's wall. Otherwise P is built (no new
crate). The choice and its numbers are recorded here; R's prototype stays
outside the tree. If R is chosen, sections 3 and 4 apply to it unchanged
and the work stops after the choice for a new note on its store rules.

## 6. Decision rule (frozen)

- **Pass:** I0, I1, I2, I3, I4, I5 and I7 hold on every measured case of
  the `xradio` arm and I6 holds: image on a store (section 3 scope) is
  offered for merge, C7 lifted for image.
- **CLEAN path differs:** I0, I1, I3, I5, I6, I7 hold, and I2 or I4's MSv2
  comparison misses only by a CLEAN path outcome. The reader is right; the
  store's row order changes a CLEAN decision on that case. Not offered; an
  owner ruling on the row order is needed.
- **Fail:** any other miss (I0, I1, I3, I5, I7, or I2/I4 beyond the
  tolerance), or I6 does not hold. Not offered.
- `xms-auto` is read the same way and reported as met or not met.
- Runs are numbered from 01 and all recorded; a bug found by a run may be
  fixed and the run repeated; the rule is read on the last run of the final
  code. A changed case, measure or tolerance is post hoc.

## 7. What a pass says, and what it does not

A pass says: on xradio 1.3.1 stores of these cases, `rang-core run` images
a store's `DATA`, or its `corrected` group after calibrate and apply on the
store, and gives the images the MSv2 path gives on the same rows in the
store's order bit for bit (chunked and at two processes), and the MSv2
stage's images within 3e-5 of the peak with the same CLEAN path in the MS's
own order. It does not say that a store image equals the MSv2 image byte for
byte (it does not where rows move), nor anything about selfcal on a store,
model writes, several windows, stores of production size (the bench stores
are synthetic), the memory limit on a store, or other writers.

## Amendments

- **A1 (2026-11-30, before any gate run; no result seen).** I0 named "the
  weight-spectrum flag" as deciding. On c13 (WEIGHT only) the MS read takes
  WEIGHT repeated over channels and sets the flag false, while the store
  holds W per channel (msv4-weights.md W1: the same values), so the flag
  differs by construction there; it is internal (`StokesI`), enters no
  output, and the weights themselves stay deciding in I0. The flag is
  reported, not deciding. Found while writing the harness, before the
  extension with the store reader had been run on any case.

- **A2 (2026-11-30, after run 01, before run 02; the coordinator's ruling:
  run 02, no merge on run 01's post hoc reading).** The report keys left
  out of I1, I2 and I4's report comparisons are defined by a rule, not by
  name: a key (indices as `[*]`) is left out only if it takes at least two
  values across **N = 5** reruns of the MSv2 image stage on the same MS,
  with every FITS of those reruns byte-identical, for some option arm
  (default and the ten of I4) on a dev MS that is not a run 02 case. Dev
  MSs: `msv4-20261116/ms/c10-flag-row.ms` (fixture scan 9 with FLAG_ROW,
  4 antennas), `msv4-next-20261125/ms-src/c9.ms` (refused by the MSv2
  stage, two windows: no reading), and the 64-antenna simulation
  `20261128-gate3c-averaging/guard/g.ms` (907,200 rows; option values as
  c6x's), each copied fresh per rerun. Measured (heavy lock 4 slots
  `--no-lend`, `RAYON_NUM_THREADS=4`; script
  [dev_rerun.py](results/msv4-image/dev_rerun.py), receipts
  `a2-dev-rerun-c10-c9.json`, `a2-dev-rerun-g.json`): every FITS
  byte-identical in all 100 reruns; the keys that vary are exactly those
  section 2's list names (`argv`, `ms`, keys holding `seconds`, including
  the multi-polarisation `runs[*]` forms, `peak_memory_bytes`, the five
  `memory_estimate` keys). **The measured list adds nothing**: neither
  `memory_estimate.phase` nor the multiscale CLEAN diagnostics varied on
  the dev MSs, so both stay deciding in run 02. The harness's exclusion
  pattern already equals the list; run 02 runs it unchanged and is read
  once.

- **A3 (2026-11-30, after run 02, before run 03; post hoc: written after
  runs 01 and 02 were seen; the coordinator's ruling: fix the cause, then
  run 03, leave the gate alone).** GeMClean's code changed after run 02,
  for the report-determinism finding below, in two places:
  - the multiscale predicted misfit change (`dq_predicted`, hence `gap`,
    `gap_relative`, `max_abs_gap_relative`) is summed in a fixed order
    (`multiscale.rs` `ordered_dot`: fixed 4,096-pixel chunks summed in
    parallel, the chunk sums added in index order) instead of rayon's
    `sum`, whose order followed the work split. The value is reported only;
    CLEAN does not use it;
  - `memory_estimate.phase` is removed from `-report.json`: per
    `memlimit.rs` it is the name of the largest phase estimate, an argmax
    over measured resident memory, and it drives no decision (the
    `-memory-limit` refusal compares `bytes`); it stays in the log line and
    in the refusal message. No reader of the key exists in the repository
    (Python, watch, the MCP server, docs, tests, notebooks); CHANGELOG
    records the removal.
  Checks of the change (receipts beside the harness): the MSv2 image stage
  on c5 and c6x (default, multiscale, unitw) gives FITS byte-identical to
  the base `0f3b0cb8` extension (`fix_fits.py`, `fix-fits.json`), so
  CLEAN's decisions are unchanged; the multiscale tests and the gain-hash
  gate pass in the quick check; a new test
  (`tests/test_gemclean_report_determinism.py`) runs a small simulated MS
  twice, multiscale and single scale, and requires byte-identical FITS and
  reports equal outside the measured keys (passed 5 times of 5).
  **Unchanged:** the cases, every tolerance and decision rule, and A2's
  rule and list. The gate's report comparison no longer sees
  `memory_estimate.phase` because the key no longer exists in the report,
  not because the list grew. Run 03 runs the same harness on all cases and
  is read once; a fail is recorded and not retried.

## Measured result (2026-11-30)

**Reader (section 5): P, Python through the extension.** Bench log
[results/msv4-image/bench/bench-01.log](results/msv4-image/bench/bench-01.log)
(generator, driver and R's source beside it), heavy lock 4 slots
`--no-lend`, `RAYON_NUM_THREADS=4`, `BLOSC_NTHREADS=4`, host glacier
(shared with F8), 3 interleaved rounds, medians:

| bench store | P read | R read (zarrs) | R / P | image stage wall (P, 1024^2) | P share | P peak memory |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| xradio (one chunk per variable, blosc lz4) | 1.94 s | 1.94 s | 1.00 | 17.2 s | 11 % | 3.93 GB |
| xarray-ms (451 zstd chunks read) | 4.83 s | 2.04 s | 0.42 | 21.1 s | 23 % | 1.03 GB |

R built and ran on Windows (zarrs 0.23.14, MIT OR Apache-2.0, with
`blosc-src` and `zstd-sys`; first build 70 s at 4 jobs, 4.2 MB binary;
the same row checksum as P). R is at most 0.5 x P on the xarray-ms store
only, so the rule gives P: no new crate, the store rules stay in
`rang.msv4` only. Process note: P was built in the tree before this
measurement, since section 5 measures P inside the image stage; the rule
decided that it stays.

**Gate: run 01, outcome under the frozen rule: fail** (xradio fail,
xms-auto not met), on two report keys of I4; every FITS of every measure
is as required. Receipt
[results/msv4-image/receipt-01.json](results/msv4-image/receipt-01.json),
harness [msv4_image.py](results/msv4-image/msv4_image.py), log
`measure-01.log`, controls `controls.json`, I5
[i5-01.json](results/msv4-image/i5-01.json), probe scripts and JSON in
`probe/`. Run root `D:\rang\outputs\20261130-msv4-image\run-01`, code
`e8d42f06` (harness `00f8f991`: I2's "no row moves" read per field, as
section 4 names c6x, fixed before the run; `2eee6f22` only adds type
aliases), worktree venv, heavy lock 4 slots 8 GB `--no-lend`,
`RAYON_NUM_THREADS=4`; 1,678 s of runs (01:36-02:05 UTC).

| measure | xradio | xms-auto |
| --- | --- | --- |
| I0 inputs, store against control MS (DATA, 10 cases; CORRECTED_DATA after the chain on c5, c6x, c11) | bit for bit | bit for bit |
| I1 image stage, store against control MS: FITS bytes, report | 10/10 | 10/10 |
| I2 store against the MSv2 stage | 10/10; c6x byte-identical; elsewhere largest 1.6e-6 of the peak (bound 3e-5), cards and CLEAN path equal | same |
| I3 chain calibrate, apply, image (c5, c6x, c11); `chunk_rows: 7`, processes 2 (c5, c6x) | holds, bit for bit | holds |
| I4 ten option arms on c5, c6x | 19/20: **c5 `unitw` misses** (report key `memory_estimate.phase`; FITS byte-identical; against the MSv2 stage within 3e-7) | 18/20: c5 `unitw` (same key); **c6x `multiscale` against the MSv2 stage** (four CLEAN diagnostics, `run.cycles[0].gap` and kin; FITS byte-identical) |
| I5 MSv2 path unchanged (c5, c6x; default, IQUV, chan2join) against the base `0f3b0cb8` extension | holds | - |
| I6 teeth: base group for corrected (c5, c11); own weight (c11, c12) | 4/4 and 2/2 differ | 2/2 differ |
| I7 store unchanged by image (10 cases); 6 refusals exit 2, store unchanged, no image state; config check 0 | holds | holds |

- **The two misses are report keys outside section 2's rerun list that
  vary between reruns of the MSv2 stage itself** (post hoc, below). In
  both, every FITS is byte-identical to the control MS's; the miss is not
  in what the store reader feeds GeMClean.
- **c14 (reported):** the MSv2 path refuses the MS (gemclean: channel
  frequencies must be ascending), as it refuses the xarray-ms store, which
  keeps the descending order; xradio's store, channels sorted, images. No
  comparison is possible.
- **Cost (reported):** the image stage on a store is slower on these small
  cases: c5 4.1 s against 1.4 s on the MS, c6x 11.2 s (xradio) and 14.8 s
  (xarray-ms) against 3.0 s; each field's gemclean opens the store and
  builds its row index anew. The chain at `chunk_rows: 7` on c6x: 470 s
  (xradio), 268 s (xarray-ms): M8's and M9's per-task store reads.
- Reader P holds each decoded zarr chunk while it is read: on xradio's
  one-chunk variables that is the whole variable (3.9 GB peak on the
  1.1 GB bench store); GeMClean's MS path reads in chunks. Not measured
  against the memory limit.

**Post hoc (2026-11-30, after run 01; the rule and the outcome
unchanged).** [posthoc_rerun.py](results/msv4-image/posthoc_rerun.py),
[posthoc-rerun.json](results/msv4-image/posthoc-rerun.json): the MSv2
image stage run four times on fresh copies of the same MS gives 4 distinct
values of `memory_estimate.phase` on c5 `unitw` (the phase whose measured
resident memory peaks) and 2 distinct sets of the multiscale CLEAN
diagnostics on c6x. They belong with section 2's rerun list, which was
taken from one default-arm rerun. With those keys left out every measure
of run 01 holds on both writers; that reading is post hoc, not the frozen
outcome.

**So:** `rang-core run` images an MSv4 store (base or `corrected` group)
through the extension's GeMClean, with the MSv2 path's Stokes and weight
code, in the store's row order: images byte-identical to the MSv2 path on
the same rows in the store's order, within 1.6e-6 of the peak of the MSv2
stage in the MS's order (byte-identical where each field's rows keep their
order, c6x), chunked and at two processes. Frozen outcome: fail, on two
nondeterministic report keys. selfcal on a store is not built.

## Run 02 (2026-11-30, under A2, read once)

**Outcome under the frozen rule with A2's list: fail** (xradio fail,
xms-auto not met), on one report key. Receipt
[results/msv4-image/receipt-02.json](results/msv4-image/receipt-02.json),
log `measure-02.log`; run root `run-02`, code `8106bf2b` (core as
`2eee6f22`, the extension built from it), heavy lock 4 slots 8 GB
`--no-lend`, `RAYON_NUM_THREADS=4`, 1,624 s of runs (03:02-03:30 UTC).

- I0, I1, I2, I3, I6 and I7 hold on both writers, as in run 01 (I2's
  largest 1.6e-6 of the peak; c6x byte-identical; chain, `chunk_rows: 7`
  and processes 2 bit for bit; I5 from run 01 stands, code unchanged).
- I4: 19/20 per writer. The miss, on both writers, is c5 `unitw`:
  `memory_estimate.phase` differs between the store's run and the control
  MS's run (I1's rule), and between the store's and the MSv2 stage's
  (I2's), every FITS byte-identical, values within 3e-7. c6x `multiscale`,
  run 01's other miss, holds in run 02.
- So the frozen outcome stays fail; nothing the store reader feeds
  GeMClean differs in either run. Not offered for merge under the rule.

## Run 03 (2026-11-30, after A3, read once)

**Outcome under the frozen rule (A2's list, A3's code): pass on xradio,
met on xms-auto.** Receipt
[results/msv4-image/receipt-03.json](results/msv4-image/receipt-03.json),
log `measure-03.log`; code `b6ec2f6c`, heavy lock 4 slots 8 GB
`--no-lend`, `RAYON_NUM_THREADS=4`, host glacier (shared), 1,640 s of runs
(04:17-04:45 UTC).

- I0, I1, I2, I3, I4, I6 and I7 hold on both writers: I4 36/36 arms
  (c5 `unitw` and c6x `multiscale` included), I2's largest 1.6e-6 of the
  peak, c6x byte-identical, the chain, `chunk_rows: 7` and processes 2 bit
  for bit, the store unchanged, six refusals exit 2.
- **I5 re-read after A3** ([i5-03.json](results/msv4-image/i5-03.json)):
  against the base `0f3b0cb8` extension every FITS is byte-identical on
  all six runs (c5, c6x; default, IQUV, chan2join), and the reports are
  equal except `memory_estimate.phase` on the two default runs (present in
  the base report, absent in this branch's). That key was removed by A3 on
  purpose; it is the only difference. Read strictly, I5's report clause
  misses on it; the coordinator's acknowledgement of that schema change is
  needed. The multiscale and unitw arms' FITS equal the base's too
  (`fix-fits.json`).

- The determinism test first ran both runs in one process; on Linux CI the
  report's `memory.buffers` (a process-wide record) then grew between them.
  It now runs each gemclean in its own process, as the image stage and the
  gate always do (test change only, after run 03). On Linux the report's
  `memory.phases[*]` also carries the measured `heap_end_bytes`,
  `heap_peak_bytes` (the heap peak follows the worker threads' concurrent
  allocations), `rss_bytes`, `rss_peak_bytes` and `swap_bytes` (the
  counting allocator; `memory` is null in the Windows builds the gate ran
  on), which the test treats as measured, like `peak_memory_bytes`; the
  phase labels and the buffer sizes stay compared.

So: with the report made deterministic, image on a store passes its gate on
every measure of run 03; the one open point is I5's report clause against
a base that still writes the removed key.

## Finding: two report keys of the MSv2 image stage are not deterministic

Separate from the store reader (recorded 2026-11-30 from runs 01 and 02,
the post hoc reruns and A2's dev reruns). On identical inputs the MSv2
image stage writes byte-identical FITS but can write different values of:

- **`memory_estimate.phase`**: the name of the phase with the largest
  estimate (`gemclean/memlimit.rs`: an argmax over five phases, the first,
  "read and weights", being the measured resident peak, the others built
  on measured resident memory). When two phases are close, allocator and
  timing noise in the measured resident memory picks the winner: 4
  distinct values in 4 reruns on c5 `unitw`; it never varied in 5 reruns
  on the dev MSs.
- **The multiscale CLEAN diagnostics** `run.cycles[*].dq_predicted`,
  `gap`, `gap_relative` and `run.max_abs_gap_relative`
  (`gemclean/multiscale.rs`): the predicted misfit change sums a rayon
  `par_iter().map().sum()`, whose reduction order follows the
  work-stealing split, so the last bits change with thread scheduling (2
  distinct sets in 4 reruns on c6x; none on the dev MSs). The value is
  reported only; it takes no part in CLEAN's decisions, which is why the
  images do not change. The single-scale path sums serially.

Both are report-determinism issues, not image-determinism issues. A fix
(an ordered reduction for `dot`; a tie-free or estimate-only phase
choice, or leaving the phase out of byte comparisons) is a separate
change for the coordinator.

## For the coordinator

Branch `msv4-image`: note `cc0176c9` (frozen before code), A1 `b96963f6`,
code `e8d42f06`, A2 `8106bf2b`, A3 and the gemclean fix `b6ec2f6c`. Reader
P by the frozen rule. Runs 01 and 02 failed as frozen (recorded); run 03
passes on both writers. I5 re-read after A3: FITS byte-identical to the
base extension, reports differ only by the removed `memory_estimate.phase`;
acknowledge that schema change. CHANGELOG has the store image and the
report change. Open: selfcal and `write_model` on a store; the per-field
store reopen cost; P's whole-chunk memory on one-chunk stores; the memory
limit on a store. The full local check is the coordinator's.
