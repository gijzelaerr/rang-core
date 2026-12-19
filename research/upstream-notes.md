# Upstream tool notes

Started 2026-10-29 at the user's request. This is a side project: find bugs,
performance problems and possible improvements in the radio-astronomy tools
rang depends on, and contribute fixes back. Nothing is filed or sent upstream
without the user's explicit go-ahead for that item. Timings live in
[tool-timings.md](tool-timings.md).

Status key: **observed** (seen in a rang run), **verified** (reproduced in
isolation), **filed** (issue or PR exists, with link).

## QuartiCal 0.2.7 (Numba 0.67.0)

- **Observed: JIT dominates small solves.** A 192-row, 4-station, 2048-channel
  solve with DATA = MODEL took 27 s. Of that, 23.9 s was "execute graph",
  although the solve converged immediately.
  - QuartiCal sets `cache: True` in `quartical/utils/numba.py`, so the cost is
    first-call compilation.
  - In rang this is our own problem: `tools/flagging/Dockerfile` sets
    `NUMBA_CACHE_DIR=/tmp/numba`, and every container is fresh, so the cache
    never persists.
  - Rang-side fix: mount a persistent cache volume.
  - Upstream question: how much of the 24 s survives a warm cache, given that
    `generated_jit`/overload-heavy kernels may still re-specialise per call?
    To be measured.
- **Observed: no provenance trail.** QuartiCal writes no HISTORY row, so the
  LUNO stores carry `CORRECTED_DATA_QCAL` with no record of how it was made
  (see [the candidate report](flagging-luno-candidate.md)). Possible
  contribution: optionally append a HISTORY row with the command and version
  when writing output columns.

## dask-ms 0.2.32 (Zarr export)

- **Observed: tiny-object fan-out.** The exported LUNO FEED subtable is split
  into one zarr group per antenna (56 groups), each with about 10 columns
  of single-row chunks. Fetching the needed subtables meant 2,608 objects for
  2.3 MB, which took 432 s with sequential `curl`. Worth checking whether
  dask-ms partitions subtables by default on export, and whether consolidated
  metadata (`.zmetadata`) is written; neither LUNO store root lists one.
- **Observed: object-column encoding differs between exports.** ESO137 string
  columns use the `pickle` filter, which is unsafe to decode from untrusted
  stores. LUNO uses `json2`. Check which dask-ms version switched, and whether
  readers can refuse pickle by default.

## Rang's own tooling (not upstream)

- The S3 listings in `tools/flagging/fetch-luno-support.sh` and
  `fetch-luno-solve.sh` originally ignored the 1000-key pagination limit. Fixed
  in `fetch-luno-solve.sh`; the support fetch lists no prefixes, so it is not
  affected.
- Containers wrote outputs as root until runs used `--user $(id -u):$(id -g)`.
- pytest wall time varied from 986 s to 175 s for the same 654 tests on this
  host, probably because of concurrent load. Check before treating it as a
  regression.

## Findings from the stack-consolidation study (2026-10-29)

See [stack-consolidation-feasibility.md](stack-consolidation-feasibility.md)
for the measurements. None of these has been sent anywhere.

- **Verified: a warm Numba cache removes almost all of QuartiCal's cost on
  small solves.** The same LUNO four-station solve takes 28.3 s with a cold
  cache (25.2 s "execute graph") and 3.6 s with a bind-mounted cache (1.0 s
  graph). The cache is 3.9 MB. Rang-side: `run-next.sh` already mounts a
  cache; the LUNO solve and the older wrappers do not. Upstream-relevant:
  the warm subprocess still spends 2.4 s importing `quartical.executor` and
  about 2.5 s outside the graph; a note on a persistent default cache
  location and import-time cost may be worth raising, pending the user's
  go-ahead.
- **Observed: cached and freshly compiled kernels give different bits.**
  Gains from the cold-cache run (hash `57809b86…`, matching the archive) and
  from the warm-cache run (`769a69b1…`) differ by at most 1.1e-16 absolute
  and 2.0e-14 relative, with identical gain flags and rank survey. This is
  rounding-level and expected from different compiled arithmetic order, but
  it means receipts that hash QuartiCal gains byte-for-byte depend on the
  cache state. Rang should compare gains with a tolerance, not a hash.
- **Observed: the public zarr chunking defeats station subsets.** The LUNO
  DATA array is chunked 50,000 rows × 128 channels × 4; keeping 192 rows for
  four stations decodes 3.28 GB to retain 12.6 MB (260×), after fetching
  2.72 GB. A row-chunk aligned with integrations, or a per-baseline layout,
  would let subsets be fetched by range. This is a question for the data
  publishers (RATT public bucket), not for dask-ms itself, although dask-ms's
  default export chunking chose it.
- **Observed: Tricolour 0.2.1 takes about 302 s per strategy on a 140-row ×
  4096-channel MS** (archived `gain-tv-caracal.json`, four controls at
  301.7–302.9 s). The data are 18 MB, so this is almost certainly JIT plus
  dask overhead rather than flagging work. Not yet profiled in isolation.
- **Verified: QuartiCal compiles its kernels with `fastmath`.**
  `quartical/utils/numba.py` sets `"fastmath": True` in `JIT_OPTIONS`, which
  lets LLVM reassociate and fuse multiply-adds. This probably explains the
  1e-16 difference between cold-cache and warm-cache gains. A faithful Rust
  port of the `complex` term (`core/src/solve.rs`) agrees with QuartiCal to
  1.4e-15 without `fastmath`, so the option costs reproducibility for little
  visible gain at these sizes. Possible note upstream: document it, or offer a
  strict mode for reproducible receipts. Not raised.
- **Observed: the full `complex` term ignores `solver.reference_antenna`.**
  Only the diagonal and delay-like kernels read it, so the
  `solver.reference_antenna=0` in rang's command has no effect on its solves;
  rang fixes the gauge afterwards with its own polar decomposition. Worth a
  sentence in the QuartiCal option docs. Not raised.
- **Observed: the conjugate-baseline normal equations reuse the pq weight
  order.** In `compute_jhj_jhr` the qp contribution uses the same
  XX, XY, YX, YY weights as pq, although the transposed residual pairs XY with
  YX. It matters only when the XY and YX weights differ, and it changes the
  step, not the fixed point. To be checked against QuartiCal's intent before
  any report. Not raised.
- **Measured: blosc block tables allow partial reads of the public stores.**
  The LUNO DATA chunks hold 196 independently compressed 1 MB blosc blocks,
  and the chunk header lists where each starts. Reading only the blocks that
  hold four stations' rows read 461 MB instead of 2,717 MB and decoded 512 of
  3136 blocks (`core-section6.md`). The same offsets would let a client fetch
  those byte ranges with HTTP range requests from the RATT bucket. Useful for
  dask-ms or zarr readers that today fetch whole chunks; not raised. Measured
  2026-10-29 (`core-g-http-fetch.md`): the range-request fetch of the section
  6 slice moved 15.4 % of the bytes in 11 % of the time. The bucket serves
  single ranges only, so a reader wanting fewer requests needs coalescing,
  not multi-range requests.

## Wave 1 observations (2026-10-29; observed, not raised)

- **Tricolour 0.2.1 licence metadata** (`core-d-tricolour.md`): the wheel
  declares `License: GPLv2` but ships only a BSD-3-Clause `LICENSE`; the
  string dates from the Poetry migration in PR #94. Crystalball 0.4.3 carries
  the same metadata string with a real GPL-2 text. Worth a question to the
  maintainers; rang treats Tricolour as BSD-3-Clause pending that answer.
- **Tricolour compilation cost**: of the 302 s per archived native run, 300 s
  is `ProgressBar(dt=300)` (noted above) and about 114 s of CPU is Numba
  compilation: 75 s for `sum_threshold_flagger` and 39 s again for the
  strategy step whose YAML gives `spike_width_time: 2` as an integer, which
  makes Numba compile a second specialisation; the kernels themselves take
  about 1.2 s warm. A persistent `NUMBA_CACHE_DIR` or floats in the shipped
  YAML would remove most of it. `nanmean` of an all-flagged channel logs
  "Mean of empty slice" on every call.
- **WSClean 3.6-1 `CalculateMsLimits`** (`core-c-gridder.md`):
  `gridding/msprovidercollection.cpp` computes the y bound from `u` instead
  of `v`; the limits are unaffected for rang's jobs (measured).
- **WSClean `-store-imaging-weights`** (`core-b-weighting.md`): the column is
  written during both the PSF and the dirty passes with the same values, and
  the flag must precede the MS argument on the command line (documented).
- **Survey eigensolver** (`core-f-performance.md`): the rank survey's cost is
  the root crate's classical Jacobi eigensolver in `src/response.rs`; LAPACK
  does the 864 32×32 decompositions in 0.056 s against 0.51 s, so the survey
  would drop from 0.73 s to about 0.3 s under its own equality protocol.
  NumPy's OpenBLAS pool keeps eight spinning threads during the core's
  single-threaded work (17–18 % of perf samples); `OPENBLAS_NUM_THREADS=1` in
  the drivers would free them. Both are rang-side items, not upstream.

## Task K observations (2026-10-30; observed, not raised)

- QuartiCal `complex` term on the four-station LUNO solve: the 50-iteration
  cap is reached with 98.3 % of intervals converged, in QuartiCal and in the
  port alike, on real data as on the fixture. A convergence-criterion note
  for sparse arrays may be worth raising once more data are solved.
- CARACAL first-pass strategy on a 2048-channel sub-band that is already
  70 % flagged: `uvcontsub_flagger` drops the running flags to 39 % (as
  designed, `or_original_from_cycle: 1`), the static masks and SumThreshold
  rebuild them to 66 %, and `combine_with_input_flags` restores the input;
  166 new cells in all. Nothing wrong, but worth knowing when reading its
  logs on pre-flagged calibrator data.

## Upstream status after task U1 (2026-10-30; details in `upstream-issues/`)

Every RATT observation above was checked against its latest release
(QuartiCal 0.2.7 and v0.2.8-dev, Tricolour 0.2.1 and 0.5.0-dev, dask-ms 0.2.32).

- QuartiCal conjugate-baseline weights: **filed**
  <https://github.com/ratt-ru/QuartiCal/issues/452> (the qp half of JHJ in the
  `complex` term uses the pq weight order, swapping XY and YX weights; JHr and
  the fixed point are unaffected, the update step is not; verified against
  QuartiCal's own element kernel on 0.2.7, same pattern on v0.2.8-dev).
- QuartiCal HISTORY row: **filed** <https://github.com/ratt-ru/QuartiCal/issues/453>.
- QuartiCal JIT and cache: not filed. Upstream already caches; the cold cost was
  rang's `/tmp` `NUMBA_CACHE_DIR`. 0.2.7 measured cold 29.3 s, warm 4.0 s. See #278.
- QuartiCal `fastmath` bit differences: not filed; rounding-level, cause not isolated.
- QuartiCal `complex` and `reference_antenna`: not filed. Documented as
  diagonal-only in 0.2.7; PR #440 on v0.2.8-dev references `complex` by default.
- QuartiCal 50-iteration cap: not filed; not a defect, the port gives the same fraction.
- Tricolour licence metadata: not filed; 0.5.0-dev declares BSD-3-Clause (c36d982).
  This settles the task D question in the direction rang assumed.
- Tricolour compile cost: 300 s of the archived 302 s per run is the non-TTY
  `ProgressBar(dt=300)`, **filed** <https://github.com/ratt-ru/tricolour/issues/110>;
  the second compilation from the integer `spike_width_time` is **filed**
  <https://github.com/ratt-ru/tricolour/issues/111>. Caching is already on upstream.
- dask-ms FEED fan-out: not filed; deliberate per-row grouping (#191).
- dask-ms object encoding: not filed; JSON since #310 (2024-03).
- CARACal first-pass strategy intermediate state: not filed; by design, and the
  repository is under `caracal-pipeline`. Stimela 2.1.4 on Python 3.14: not
  filed; the release declares `<3.14`, repository under `caracal-pipeline`.
- Non-RATT items: [non-ratt-observations.md](non-ratt-observations.md), not
  reported by decision.

## S1 observations (2026-10-30; observed, not raised)

- **QuartiCal `complex` convergence, measured curve** (`simplification-review.md`
  section 2.7, on the port that equals QuartiCal to 3.3e-16 at 50 iterations):
  on the LUNO 1934−638 four-station slice 7.3 % of intervals pass the 1e-7
  criterion at 8 iterations, 49 % at 15, 98.33 % at 45; the default stop
  fraction 0.99 is reached only at 91; held-out MSE is within 2e-5 relative by
  12 iterations while gain products still move 1.3e-3 between 50 and 91. A
  loss-based or gauge-invariant criterion would stop an estimated 3–5× earlier.
  To be reproduced on QuartiCal's latest release before filing (U1 closed the
  plain iteration-cap note as not a defect; this is the improvement case).

## L1 observations (2026-10-30; observed, not raised)

- **QuartiCal `complex` at array scale** (ported, same settings as the
  archived four-station solve): 50 iterations converge 83 % of intervals on
  the 53-station LUNO chunk against 98 % on four stations. Together with S1's
  convergence curve this is the improvement case for the iteration cap and
  criterion; to be reproduced on the latest release before filing.
- **CARACal first-pass strategy on pre-flagged calibrator data**
  (`caracal-pipeline`): it flags 762,924 new cells of chunk 0 and some
  station × 32-channel bins lose every unflagged sample, so a solver loses
  those gains. Worth a documentation note once reproduced with CARACal itself.

## Literature-scan observations (2026-10-30; context, no issue)

- CARACal's `meerkat_skymodel` defaults to False although its documentation
  advises the PKS 1934−638 field model to avoid calibrator-field substructure
  effects; a design choice recorded as context for task L1-M.
- QuartiCal's v0.2.6 and v0.2.7 GitHub releases carry no release notes, so
  whether #452 or #453 is fixed must be read from the commit log.
- katbeam has had no PyPI release since 0.1 (2020) and EIDOS none since 1.1.2
  (2024-01).

## Upstream status after task U2 (2026-10-30; `upstream-prs.md`)

- Stimela on Python 3.14: **filed** caracal-pipeline/stimela#619, **PR** #620
  (event loop in `xrun`, fork context for scatter workers,
  `requires-python <3.15`, 3.14 in CI); review pending.
- Tricolour #111: **PR** ratt-ru/tricolour#112 on `0.5.0-dev`, **merged**;
  CARACal companion caracal-pipeline/caracal#1708 (float `spike_width_time`
  in nine strategies), approved.
- Tricolour rows as lanes: **filed** ratt-ru/tricolour#113, **PR** #114
  (1.3–2.1× for `sum_threshold_flagger` on one thread, bit-identical); CI
  awaits admin approval.
- QuartiCal convergence: **filed** ratt-ru/QuartiCal#455 (the cap ends about
  half of the default solves; a gauge-invariant criterion would not help;
  chi-squared settles by iteration 10–15).
- QuartiCal #452/#453, Tricolour #110: no PRs by maintainer direction; #452
  also affects `rotation`, `rotation_measure` and `crosshand_phase` on
  v0.2.8-dev (local test 8/8; patch kept in `upstream-prs-files/`).
- CARACal first-pass station-bins: not filed (whole-channel excision, no
  demonstrated harm; `upstream-issues/caracal-firstpass-station-bins.md`).

## L2, DDFacet-feasibility and X1 observations (2026-10-30; observed, not raised)

- RATT, QuartiCal `complex` (ported): with a model carrying 1e-3 cross-hand
  terms, 50 iterations converge 5.2 % of intervals on the whole array,
  against 93.7 % under a scalar model on the same data (L1: 83 % on
  1934−638). Input for L5 and for QuartiCal#455.
- caracal-pipeline, CARACal first-pass strategy on pre-flagged calibrator
  data: as in L1, it removes the whole training support of some
  station-bins (85 validation and 63 test samples unpredictable on 1830−211).
- `saopicc` (RATT-adjacent; not covered by the reporting decision, not
  filed): killMS 3.3.0 fails to build with GCC 15 (`Gridder.c:309`,
  incompatible pointer type; workaround `CFLAGS=-Wno-error=incompatible-pointer-types`);
  killMS 3.3.0 calls `DDFacet.Other.AsyncProcessPool._init_default()`, removed
  in DDFacet `51a1d352` (2026-05-29), so the latest killMS cannot run on
  DDFacet 1.0.0.0; DDFacet and killMS classifiers say "GPLv2" while headers
  say GPL-2-or-later, and 173 / 17 files have no header; `--Selection-Field`
  silently skips an MS whose data are in another field; Hogbom on the
  four-station 2,048-channel slice overflows and stalls (not reproduced
  elsewhere).
- Non-RATT: ducc0's kernel and grid choice depends on `nthreads` (oracles
  must fix it); `vis2dirty` defaults to `divide_by_n=True` and the opposite w
  sign from rang's DFT; maturin packs untracked `.pdb` files from
  `python-source` into Windows wheels; `maturin develop` fails in a pip-less
  uv venv; cargo collides on the `.pdb` name when lib and bin share a name;
  MSVC binaries are not byte-reproducible (PE timestamp); python-casacore has
  no Windows wheels, so the casacore paths stay Linux and container only;
  whole-object GETs from the af-south-1 bucket ran at 6.4 MB/s on one
  connection.

## L5 numbers for QuartiCal#455 (2026-10-30; to be posted as a comment after the user's say)

From the validated port of 0.2.7's `complex` term (not a fresh QuartiCal run,
except the 50-iteration figure on the LUNO slice, which is QuartiCal's own
archived 0.9833): on MeerKAT L-band 1934−638 (LUNO row chunk 0, 2 × 32
solution intervals, stop_crit 1e-7, fraction 0.99) the fraction of gains
passing at 50 iterations is 0.983 on four stations (0.99 reached at 91), 0.603
on 32 stations and 0.833 on 56 stations, and 0.86 / 0.98 after 300 iterations
on 32 / 56 stations. The held-out weighted MSE is within 1e-4 of a 300–500
iteration solve by iteration 12–16 and within 1e-5 by 24 on all three. The
gains that never pass sit in a few poorly constrained intervals. A
gauge-invariant product criterion at 1e-3 stops at 7–35 iterations within the
margin on the LUNO sets but costs 5.8e-5 on the fixture; a loss criterion at
1e-5 needs 83–184 iterations. Safeguarded Anderson acceleration (m = 3) of
the two-step map reaches 0.99 at 65 iterations on the array where plain needs
more than 300.

## Upstream status after task U3 (2026-10-30; `upstream-saopicc.md`)

- killMS GCC 14+: **filed** saopicc/killMS#25, **PR** #26 (one-line declaration
  fix, identical object code).
- killMS vs DDFacet 1.0.0.0: **filed** saopicc/killMS#27 (global `APP`,
  `_init_default`, `init()` signature all changed via cyriltasse/DDFacet#912);
  no PR, port or `<1.0` pin left to the maintainers.
- Licence classifiers: **filed** saopicc/DDFacet#73 and saopicc/killMS#23,
  **PRs** #74 and #24 (`GPLv2+`); missing headers (168 and 17 files) noted only.
- DDFacet field selection: **filed** saopicc/DDFacet#75, **PR** #76 (skip
  message names the fields present; unit test).
- DDFacet Hogbom: **filed** saopicc/DDFacet#77 (diverges to inf with more than
  one facet on a synthetic point source; one facet converges). DF0/DF5 oracles
  must use one facet or reject non-finite models.
- Neither repository has GitHub CI; DDFacet development merges on
  cyriltasse/DDFacet and saopicc `master` is synced from it, so #74 and #76 may
  be retargeted on request.

## Ecosystem survey observations (2026-10-30; reportable, not filed; `ecosystem-survey.md` section 6)

- RATT / caracal-pipeline / saopicc metadata: licence conflicts in CubiCal
  (GPL-2 vs GPLv3), simms (GPL-2 vs GPL-3-only), dask-ms and codex-africanus
  (BSD-3 text, no PyPI licence), shadems, montblanc and crystalball
  ("Other/Proprietary" classifier); repositories without a licence file;
  Python version caps below 3.13/3.14; stale GitHub releases.
- KERN packaging (the user's own): version lag (casacore 3.7.1 vs 3.8.2,
  python-casacore 3.7.1 vs 3.8.1, stimela 2.1.2.1 vs 2.1.4, IDG 1.2.0 vs
  1.3.0); `ihttps://` homepage typo in casaconfig; dead anonscm Vcs URL in
  python-casacore.

## A1 question for CARACal and Tricolour (2026-10-30; to be filed as a question after the user's say)

In CARACal's first-pass calibrator strategy, `residual_flag_initial`
(`uvcontsub_flagger`, replace semantics) discards the all-baseline
`background_static_mask` applied by the previous step. Measured on LUNO
1934−638 chunk 0: the mask alone would add 5.35 M training cells and empty
18,611 station-bins; the executed strategy adds 0.61 M and empties 691. The
behaviour is Tricolour 0.2.1's, verified stage by stage (task D criterion 3),
not a port artefact. Was that intended? (`caracal-pipeline/caracal`, with
`ratt-ru/tricolour` for the executor.)

## L1-M observations (2026-10-30; observed, not raised)

- caracal-pipeline: `meerkat_skymodel` defaults to False although the schema
  advises the lsm; on LUNO 1934−638 the lsm improves on a point by 1.9 % in
  held-out MSE, which supports the advice. The `meerkat_band` help text still
  says "for UHF band only models for PKS 1934-638 and PKS 408-65", odd for an
  L-band lsm.
- caracal-pipeline: `pks1934-638.lsm` has no header giving its flux
  convention (apparent, fitted without primary-beam correction) or origin, no
  data licence, and the Gaussian position-angle convention is undocumented;
  its steep off-axis indices (−3 to −8.6) only make sense as apparent spectra.
- Non-RATT (data): the LUNO store does not log where its MODEL_DATA came
  from; L1-M shows it is consistent with an lsm-based field prediction.

## O-CASA observations (2026-10-30; observed, not raised)

- caracal-pipeline: `refant: auto` uses `minbase` as "all baselines ≥ 150 m";
  on a core sub-array (or any antenna with a close neighbour) it returns no
  antenna, the worker logs an error and passes `refant=''`, which `gaincal` K
  rejects. The default `uvrange: '>50'` plus CASA's `minblperant` 4 leaves G
  with no solutions on short-baseline sets, and the failure only surfaces at
  `applycal` because `gaincal`/`bandpass` return without writing tables. The
  CASA-fallback flux standard is "the first listed" (Perley-Butler 2010 for
  1934−638) and `casa_calibrators.yml` is still labelled "CASA 4.7.1" although
  SR2016 exists. `get_last_gain` iterates a `set`, so the `gaintable` order
  passed to `applycal` depends on string hashing (harmless for diagonal terms).

## FS1 observation (2026-10-30; observed, not raised)

- caracal-pipeline: the Reynolds 1994 manual model for 1934−638 equals
  SR2016/PB2010 to ≤ 6.4e-8 below 3.5 GHz (harmless for MeerKAT); above 11 GHz
  it diverges (up to 140 % against SR2016 by 50 GHz) because it has no
  high-frequency piece.

## B1 observations (2026-10-30)

- RATT (`ratt-ru/eidos`, candidate to file): EIDOS 1.1.2 breaks on NumPy ≥ 2.4
  because it calls `np.sum` on a generator; a one-line fix. Its grid
  orientation convention is undocumented (B1 found it ambiguous).
- Non-RATT: the SARAO 2023 holography release (DOI 10.48479/wdb0-h061) is
  CC BY-NC 4.0 (the literature scan said CC BY) and stores a 35 GB npz
  uncompressed; its metrics file reports power half-widths at half maximum in
  arcminutes without saying so. The SKA SDP pointing pipeline keeps a fully
  flagged reference antenna (`_determine_refant`'s replacement is discarded)
  and marks fully flagged chunks valid at their starting values; its
  ska-sdp-datamodels 1.1.0 pin stamps integrations at TIME − INTERVAL/2.

## Upstream status after task RV1 (2026-10-30; `rv1-revalidate.md`)

- Tricolour 0.5.0 not released; `0.5.0-dev` `367ff54` reproduces 0.2.1 flag
  for flag on the four task D controls (kernel chain and CLI). The licence
  metadata is BSD-3-Clause there.
- Tricolour #110: resolved in 0.5.0-dev (no ProgressBar; the CLI takes
  13–15 s per control, mostly Ray start-up, against 302 s).
- Tricolour #111: fixed by #112 (one signature measured). The issue is still
  open because the PR targeted a non-default branch; it can be closed with a
  comment pointing to #112.
- Tricolour `uvrange` semantics changed in 0.5.0 (|uvw| against
  0.5·|Δp|²; effective 778 m becomes 550 m for CARACal's `0~550`; 165 of 1540
  MeerKAT baselines). Text in `upstream-issues/tricolour-uvrange-semantics.md`;
  a release-note request, not a defect; not filed (user item).
- QuartiCal 0.2.8 not released; `v0.2.8-dev` `d54c46b` contains the #452
  fix (#456), verified against the core's independent port of the fix to
  1e-15 on two inputs. #440 makes `complex` referenced by default: rang's
  archived command (`solver.reference_antenna=0`) now yields gains in a
  different gauge with identical products. The dev branch still reports
  version `0.2.7`, and Tricolour's reports `0.0.0`.
- PR #114 (rows as lanes) needs a rebase onto `0.5.0-dev` (it predates #112;
  conflicts in `tests/test_flagging.py`); a push to the user's fork needs the
  user's go-ahead (user item).

## B1-2 observations (2026-10-30; data stores; candidates to file on the RATT data trackers)

- ESO137 `ms1_target_subset.zarr` (ratt-public-data): MODEL_DATA is
  identically zero (row chunk 0); DATA is uncalibrated (antenna-dependent
  XX–YY phases up to 1.9 rad, no CORRECTED_DATA in the subset), worth
  documenting for users who image it directly; every string column is a
  pickle-filtered object array, so reading names means unpickling remote
  data (json2 or vlen-utf8 would be safe); FEED RECEPTOR_ANGLE is −π/2 for
  both receptors (LUNO has 0 for both).
- LUNO calibrator stores: WEIGHT_SPECTRUM over-states the noise variance by
  10–16× (1934, MAIN_1) and 60× (1830, MAIN_2), measured from adjacent-channel
  and adjacent-dump differences (agree to 2–15 %); extends C1's factor of
  about 5.6 for the closure noise.
- caracal-pipeline, saopicc: nothing new.

## DF-IO observations (2026-10-30; `dfio-formats.md`; to reproduce on the latest releases and file)

RATT (reportable under the user's rule; reproduce on the latest release
first):
- **Tigger (tigger-lsm 1.8.0)**: `ASCII.save` writes a multi-term
  spectral index as a Python list repr into the `spi` column (`[-0.0977,
  -0.606, …]`), which its own loader cannot parse; `BBS.save` writes
  MajorAxis/MinorAxis and Orientation in radians where makesourcedb/LSMTool
  read arcsec and degrees (and `BBS.load` reads them back unconverted), and
  writes the list into `SpectralIndex:0`, so `BBS.load` skips that source;
  `ModelHTML.load` uses `eval` on `mdlval` (a crafted `.lsm.html` runs
  code); extra source attributes are rendered from a `set`, so `.lsm.html`
  bytes depend on `PYTHONHASHSEED`; many `SyntaxWarning: invalid escape
  sequence` on Python 3.12.
- **Crystalball 0.4.3**: `import_from_wsclean` stacks the SpectralIndex
  lists with `np.asarray`, so a list with components of different spectral
  orders fails under NumPy 2 ("inhomogeneous shape").
- **QuartiCal 0.2.7 / dask-ms**: chunks are written by multithreaded blosc
  with blocks out of order (valid blosc; noted because readers that assume
  ascending block offsets fail).

saopicc (DDFacet, killMS):
- **killMS 3.3.0** `MergeSols.py` writes `last_InterPol.obj` (a pickle of
  its options) into the working directory and reads it back with
  `pickle.load`; `ClassMergeSols` loads inputs with `allow_pickle=True`.
- **DDFacet 1.0.0.0** pins `numpy<=2.3.2`, `python-casacore<=3.7.1`,
  `tables<=3.10.2`, `dask<2024.11`, which conflict with QuartiCal 0.2.7 and
  Crystalball closures (four venvs were needed).

## A-FLAG observations (2026-10-31; observed, not raised; candidates to file once the user says so)

- **Input flags take part in SumThreshold.**
  - `_average_freq` zeroes flagged samples. `_sum_threshold1d` uses the
    input flags only for the noise estimate, so a flagged sample enters
    every window as 0 − background.
  - Wherever the background exceeds χ₁, every input flag is detected as a
    negative outlier. The windows, `time_extend` and `freq_extend` then
    grow it, and each major iteration repeats the growth.
  - On the four A-FLAG controls this makes almost all of the first
    `sum_threshold` step's new flags: 93,341 → 224 and 119,029 → 112 when
    only this is changed.
  - AOFlagger removes flagged samples instead (`missing`).
  - The code is inherited from katsdpsigproc `twodflag.py`. Worth a
    question: is the growth intended, and should it be a documented option?
- **Only the last major iteration is returned.** `sum_threshold_flagger`
  returns the last major iteration's `out_flags`, not the accumulated
  `iter_flags`. If a later iteration finds nothing new, the earlier
  iterations' detections are discarded. The tuned⁺ ablation shows this on
  the holdout controls: iterations 1–2 add about 10,000 cells, and the
  step returns none.
- **Documented differences, no report needed.**
  - `rho: 1.3` against AOFlagger's fixed ρ = 4/3.
  - The window sequence.
  - A per-channel and per-chunk MAD estimate against AOFlagger's global
    winsorized mode.

## L5-C observation (2026-10-31; QuartiCal #455 comment to file once the user says so)

- CASA 6.7.6 `gaincal` G solved on the same 2 × 32 intervals of the LUNO four-station slice is slowest in the same intervals as QuartiCal 0.2.7's `complex` (measured with rang's validated port of it: Spearman 0.70 of the per-interval distance to each solver's own long run; all 4 intervals whose products still move by 1e-4 between 50 and 500 iterations are unsettled for CASA; post hoc, all 7 intervals with a gain failing the 1e-7 test at 50 iterations are in CASA's top 2 %, and six of the seven are under-constrained: an antenna with one observed baseline, or no observed triangle). CASA shows no tail because its chi-squared stop ends earlier (its own 50-iteration cap never binds; its products stay 4e-5 median from its restarted solution), with a held-out error within 1e-4 of the port's. This supports counting only constrained intervals in the stop fraction.

## DF5-O observations (2026-11-02; pfb-imaging; candidates to file once the user says so)

1. pfb-imaging 0.0.11: the `[full]` closure resolves to xarray ≥ 2026.4,
   which needs zarr ≥ 3, while dask-ms 0.2.32 needs zarr < 3; `pfb init`
   fails (`open_group() got an unexpected keyword argument
   'zarr_format'`). Proposed: an `xarray<2026.4` bound in the `full` extra
   (or a zarr-3 dask-ms).
2. pfb-imaging 0.0.11: `set_envs` forces `NUMBA_THREADING_LAYER=tbb` and
   loads the wheel's `libtbb.so` with `ctypes`, but numba's `tbbpool` still
   cannot find `libtbb.so.12` in a plain venv (`<venv>/lib` is not on the
   loader path): `kclean` stops with "No threading layer could be loaded".
   Proposed: preload `libtbb.so.12`, or fall back to `omp`.
3. pfb-imaging 0.0.11: `kclean`'s flux mop moved no pixel by more than
   3.6e-12 Jy on this field (model cube with and without it, thresholds
   reached in 5 cycles). Observation, not an issue yet: whether the mop
   does anything at the threshold stop deserves a look.
4. pfb-imaging 0.0.11 ships `deconv/hogbom.py` but no command uses it
   (`kclean` is Clark); a Högbom minor cycle on the CLI would give a Högbom
   oracle. Feature request.

## B1-3 observations (2026-11-02; data stores; candidates to file once the user says so)

- The ESO137 subset's ANTENNA has 61 antennas without m014, m017, m032 (read by
  opcode scan). LUNO's ANTENNA table has 56, without m006, m008, m015–m017, m028,
  m034, m060. caracal-pipeline, saopicc: nothing.

## Upstream status after U4 (2026-11-02; `u4-upstream.md`)

- Tigger 1.8.0: **filed** ratt-ru/tigger-lsm#55 (ASCII and BBS save), #56 (`eval` in `ModelHTML.load`, public: no security policy) and #57 (`np.float64(...)` from NumPy scalars).
- Purr 1.5.3: **filed** ratt-ru/purr#39, **PR** #40 (declares `kittens`, imports `Kittens` from astro-kittens; on a case-insensitive filesystem this also breaks astro-tigger-lsm).
- Crystalball 0.4.3: **filed** caracal-pipeline/crystalball#83.
- pfb-imaging 0.0.11: **filed** ratt-ru/pfb-imaging#390 (`[full]` closure, also on `main`) and #391 (`kclean`/TBB against 0.0.x: `set_num_threads` before `set_envs` in `core/kclean.py`; `kclean` is gone on `main`).
- Tricolour: **filed** ratt-ru/tricolour#115 (`uvrange` release note); #114 rebased to c1000f1, mergeable, CI green.
- QuartiCal #455: L5-C comment **posted**.
- killMS 3.3.0: **filed** saopicc/killMS#28 (public: no security policy).
- casacure 3.8.36: **filed** tmolteno/casacure#24, #25, #26, #28 (casacore cannot read its fixed-shape string columns), #29 (`putcell` refuses arrays for float, int64, short, complex, dcomplex); **PR** #27 (ragged `getcol` raises).

## Upstream batch, 2026-12-19 (owner: "Do all 3")

Filed as gijzelaerr on GitHub and git.astron.nl, and as gijsmolenaar on gitlab.com (the
account WSClean #207-#209 used). Each was rechecked on the upstream's current master first.

- radler: [RD/radler#2](https://git.astron.nl/RD/radler/-/work_items/2), `dual` freezes the
  Högbom auto-mask after iteration 1's first minor loop (dual-mask-430.md; still in master
  `fe609b8`). The draft in `results/dual-mask-430/` is sent.
- WSClean: [#213](https://gitlab.com/aroffringa/wsclean/-/work_items/213) `-reorder` help;
  [#214](https://gitlab.com/aroffringa/wsclean/-/work_items/214) 3.8 `-j 1` 6-23 % slower
  (wsclean38-rebaseline.md section 7).
- CARACal: [#1719](https://github.com/caracal-pipeline/caracal/issues/1719) `refant: auto`
  empty on core sub-arrays, and the name-order sort (o-casa.md, e0-refant-extend.md);
  [#1720](https://github.com/caracal-pipeline/caracal/issues/1720) `get_last_gain` iterates a
  set (order changes with PYTHONHASHSEED, reproduced); [#1721](https://github.com/caracal-pipeline/caracal/issues/1721)
  licence question (GPL-2.0-only or or-later) for `cal_refant.py`.
- python-casacore: [#297](https://github.com/casacore/python-casacore/issues/297)
  `_format_cell` drops its reshape (reproduced on 3.8.1).
- maturin: [#3411](https://github.com/PyO3/maturin/issues/3411), a develop `.pdb` named
  after the lib target is packed by `maturin build` (reproduced on 1.16.0 with a minimal
  project; #3024's filter matches the module name only).
- Tricolour: [#116](https://github.com/ratt-ru/tricolour/issues/116), question on input
  flags inside SumThreshold and the last-iteration return (a-flag-aoflagger.md); #113
  closed (#114 merged into `0.5.0-dev`).
- PRs: [eidos#34](https://github.com/ratt-ru/eidos/pull/34) (NumPy 2.4 `np.sum(generator)`,
  FITS data identical on NumPy 2.2.6 and 2.5.5), [tigger-lsm#60](https://github.com/ratt-ru/tigger-lsm/pull/60)
  (literal-only `mdlval` parser for #56; 5,387 values equal to `eval` on the repo's model),
  [crystalball#86](https://github.com/caracal-pipeline/crystalball/pull/86) (pad
  SpectralIndex lists for #83). dask#12716: no PR, #12727 and #12881 by others already
  propose the fix.
- Left open: QuartiCal #452 and #459 until 0.2.8 ships; both already say v0.2.8-dev fixes
  them, so no new comment. rang-core #195 closed (aoflagger#44/#45 fixed by !286/!287, not
  yet in a release: rerun the A-FLAG bridge on the first one that has them).
- AIRI: #3 answered 2026-11-30 (astro shelf licence "updated"; the new terms not yet read); `upstream-issues/dl-licences.md`.
