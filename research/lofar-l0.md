# L0: LOFAR read and DI gain solve against DP3 DDECal (proposal, frozen before code)

Gate L0 of [telescopes-scope.md](telescopes-scope.md) section 6 and V7 piece 1's
first step ([v7-lofar-scope.md](v7-lofar-scope.md) section 7). Owner decision
2026-12-09: start now as research on shared slots; shipping stays on milestone
"Later" (issue #16). Written 2026-12-09 on branch `lofar-l0` from
`origin/telescopes-scope` `8ca0d357`.

**Status: proposed (this section frozen at the commit that adds it).**
Outcome: see section 8, written after the runs; any later change to sections
1-7 is dated and labelled post hoc.

## 1. Question and hypothesis

Does rang-core read real LOFAR calibrator data and solve the direction-
independent diagonal gains (`diagonal`), per-hand phases (`diagonalphase`) and
one phase per station (`scalarphase`) to DDECal's converged solution, on the
same model column? Hypothesis: yes; both solvers minimise the same weighted
least-squares cost, so converged solutions agree within V7's bounds. This is an
engineering parity gate (no science claim, no novelty); it merges on these
checks.

## 2. Data (downloaded 2026-12-09, owner-approved; untrusted, never executed)

LINC's public CI data, `https://support.astron.nl/software/ci_data/linc/<file>`,
which redirects to `https://users.astron.nl/dijkema/software/ci_data/linc/`
(a personal directory; licence not stated, so archived by hash, not copied
anywhere public). Kept in `D:\rang\lofar\linc-ci-<name>\`, extracted to `x\`.

| File | Bytes | sha256 |
| --- | --- | --- |
| `test_data.tar.gz` | 13,922,534 | `1b71efbcd8aa7be92f5f4b99ac666abde80dcc73b10038553bccc74c0429be03` |
| `test_data_lba.tar.gz` | 170,441,441 | `58f86d2f5fec71dbbab20f5cb2f2a6b3de7acfad9b83565ae01829201b881ad6` |
| `results_calibrator.tar.gz` | 303,778 | `496e77bea2480f21c5ce82859cdc3a6ae8e94fdced74ce78f751445013ea2c6d` |

Sky models and LINC's step definitions, from `git.astron.nl/RD/LINC` tag
v5.2.1 via the GitLab files API, kept in `D:\rang\lofar\linc-v5.2.1-files\`.
`3C295-sweijen.skymodel` asks in its header not to be shared without its
author's permission: it is used locally only and never committed.

| File | sha256 |
| --- | --- |
| `skymodels/3C295-sweijen.skymodel` (2178 lines) | `0a17fa655b4e6d7f017eb5264adb7f7f9523ecf696ef4a21916c6408dbbad365` |
| `skymodels/3C196-SH-offringa.skymodel` | `3470ee08075fdb4ab886e1b9127d9c3165599585081fe2056ec67c85da860bb1` |
| `steps/ddecal.cwl` | `e3d649dcd7edbf0f7fff3c36bf523fd8980bb9e63c6db7448764b209d6a80d82` |
| `steps/predict.cwl` | `852cf41624471249fc1ee12066186807a62bc9a8ccaed0b47c5cc3995bcdba45` |
| `workflows/linc_calibrator/predict_calibrate.cwl` | `5157ab72ed348d890f3875017829e754de7349830b1daa9e26b469b067692daf` |
| `test_jobs/HBA_calibrator.json` | `23d93bd4d0c750c761874d0d229535ec11d0308c24c55ac53241457694651c5d` |
| `test_jobs/check_workflow_results.py` (read, not run) | `9e107211c4b16198e951b23d9ced79480effef1516b71fc2f4ac6869066bc414` |

Inspected with python-casacore 3.7.1 in `rang-formats-oracle:20261030`
(`tools/lofar_l0/inspect_ms.py`, read only):

| | HBA `L667520_SB000..019_uv.MS` | LBA `L812566_SB080..099_uv.MS` |
| --- | --- | --- |
| Source, field | 3C295, `BEAM_0` | 3C196, `3C196` |
| Antenna set, filter | `HBA_DUAL_INNER`, `HBA_110_190` | `LBA_SPARSE_EVEN`, `LBA_30_90` |
| Stations | 9: CS001HBA0/1, CS017HBA0/1, CS026HBA0/1, RS205, RS210, DE605 | 37: 24 CS, 13 RS |
| Times | 12 x 1.00139 s | 4 x 4.00556 s |
| Channels | 20 subbands x 16 x 12.207 kHz, 120.22-124.12 MHz | 20 x 8 x 24.414 kHz, 57.92-61.81 MHz |
| Correlations | XX XY YX YY (CORR_TYPE 9-12), one window per MS | same |
| DATA storage | **DyscoStMan** (DATA, WEIGHT_SPECTRUM) | TiledColumnStMan |
| Flags | 20.0 %: the autocorrelation rows (108 of 540) | 10.4 % |

The data manager named `LofarStMan` in both is an IncrementalStMan instance
(scalar columns), not the raw LofarStMan type. `L812568_*` in the LBA set is
the target and is not used. `results_calibrator`: only `cal_solutions.h5`
has content (logs, sky model, `input_parms.json`, plots are empty files);
it holds LINC's processed calibrator products (rotation+diagonal chain,
bandpass, polalign, ion), not a DI diagonal solve on raw DATA.

## 3. Oracle and preparation (DP3 6.6.0, oracle side only)

DP3 6.6.0 PyPI wheel in `rang-formats-oracle:20261030` (WSL Docker, `--network
none`, this user, `HOME=/tmp`, `--tmpfs /tmp`), scratch on WSL ext4
(`~/rang-scratch/20261209-lofar-l0`). Per data set one DP3 preparation run
writes **one plain MS that both solvers read** (DDECal too, not the
originals):

1. `msin=[20 subbands]` concatenated into one window, `msin.datacolumn=DATA`,
   `msout.storagemanager=` (default, so Dysco is decompressed);
2. `uvwflagger.uvlambdamin=300` (LINC's `ddecal.cwl` default, per channel)
   written into FLAG; autocorrelations flagged (already are);
3. `predict` of the LINC sky model (3C295-sweijen for HBA, 3C196-SH-offringa
   for LBA) into `MODEL_DATA` with `predict.usebeammodel=false`. LINC predicts
   with `beammode=array_factor` after `applybeam`; a no-beam model keeps the
   model diagonal and the comparison a solver test (the station beam is V7's
   later piece). If `array_factor` predicts offline it may be run as a side
   arm, no gate.

DDECal then runs on that MS with `ddecal.modeldatacolumns=[MODEL_DATA]`,
`ddecal.uvlambdamin=0`, `propagatesolutions=false`, `flagunconverged=false`,
`minvisratio=0`, `solveralgorithm` default (directionsolve), one direction.
A cross-check run with `uvlambdamin=300` on the same MS without the cut in FLAG
must give identical solutions (else the cut semantics are recorded and the
FLAG route kept).

With a diagonal, no-beam model (XY = YX = 0) the off-diagonal residuals do not
depend on diagonal gains, so whether a solver uses two or four correlations
does not change the minimum.

## 4. rang side

`python/rang/lofar.py` (new boundary module; no change in `core/`): reads the
prepared MS with rang's own reader (`rang.core_ms`), maps DDECal's `solint`
and `nchan` to `time_bin` and `freq_bin`, calls `rang.cal_gain.solve(...,
casa_rules=False)` (QuartiCal's kernel without CASA's rules; not `gaincal`,
which applies CASA semantics DDECal does not) with `calmode='ap'` for
`diagonal` and `'p'` for `diagonalphase`. `scalarphase`: the two hands of a
cell are stacked as one phase-only problem (data, model and weights of XX and
YY both enter one phase per station); if this cannot be done through the
existing kernel without a `core/` change, `scalarphase` is recorded "not
checked". Weights: WEIGHT_SPECTRUM, zero where FLAG. Solutions written as
H5parm by `rang.formats.h5parm`.

**Read probe** (before the solve): (a) the prepared MSs through
`rang.core_ms.open_table`, DATA, MODEL_DATA, FLAG, WEIGHT_SPECTRUM, UVW,
ANTENNA1/2, TIME equal to python-casacore's values bit for bit; (b) an
original LBA MS (TiledColumnStMan DATA) the same; (c) an original HBA MS:
expected a clean refusal naming DyscoStMan (W4 rule), recorded either way. If
(a) fails, the arrays are dumped with casacore so the solve arm can proceed,
and "read" is recorded not met.

## 5. Arms

| Arm | Data | DDECal settings | rang | Gates? |
| --- | --- | --- | --- | --- |
| A | HBA | `solint=1` (1 s), `nchan=16` (one per subband): 12 x 20 cells; tight convergence: `tolerance=1e-9`, `maxiter=2000`, `detectstalling=false`, `stepsize=0.2` | `max_iterations=2000`, `stop_criterion=1e-9`, `stop_fraction=1.0` | yes |
| B | HBA | `solint=12` (whole scan), `nchan=16`: 1 x 20 cells, high SNR; tight as A | as A | yes |
| L | LBA | `solint=1` (4 s), `nchan=8`: 4 x 20 cells; tight as A | as A | yes |
| D | HBA | DP3 defaults (`tolerance=1e-5`, `maxiter=50`, `detectstalling` default) | rang defaults (50, 1e-7) | reported, no gate |
| C | HBA | LINC's values: `solint=1`, `nchan=1`, `tolerance=1e-3`, `maxiter=50`, `propagatesolutions=true` | rang defaults | reported, no gate |

Each of A, B, L runs `diagonal`, `diagonalphase` and `scalarphase`.

## 6. Metrics and tolerances (V7 section 7 values, gauge-free)

All metrics are computed by one independent script (`tools/lofar_l0/
compare.py`) from the two H5parms and the prepared MS's DATA, MODEL_DATA,
WEIGHT_SPECTRUM and FLAG, never from solver logs. Gauge: per cell (interval,
frequency bin) and per hand, the ratio `r_p = g_rang,p / g_ddecal,p` is
aligned in the complex domain by one phase `exp(i phi)`, `phi = arg(sum_p
w_p r_p)` over stations with both solutions unflagged (`w_p` the station's
summed weight); the residual phase `arg(r_p exp(-i phi))` and the amplitude
ratio `|r_p| - 1` are the errors. Cells where either side has no solution
(no unflagged data) are excluded and counted.

| Quantity (per arm A, B, L; per mode) | Bound |
| --- | --- |
| cost: weighted chi^2 = sum w abs(V - g_p M conj(g_q))^2 per cell | rang <= DDECal x (1 + 1e-3) in **every** cell |
| gauge-free phase error, all station-hand-cells | median <= 0.5 deg, p95 <= 2 deg |
| amplitude error (`diagonal` only) | median <= 1e-3 relative |
| apply (format check): DP3 6.6.0 `applycal` of rang's H5parm on DATA, against rang's analytic correction `V / (g_p conj(g_q))` of the same cells (arm A, `diagonal`) | max relative difference <= 1e-6 (DF-IO's bound; 4.0e-7 measured there) |
| read probe (a), (b) | bit-identical |
| time and peak memory, rang against DDECal | recorded; no bound, no claim |

Local minima: a cell where the two costs differ by more than 1e-3 relative in
either direction is listed with both costs. A cell where rang's cost is the
higher fails the cost row; a cell where DDECal's is the higher passes it and is
reported. The phase and amplitude rows count every cell.

**Decision rule.** L0 is **met** if the read probes (a) and (b) pass and every
row above passes in arms A, B and L for `diagonal` and `diagonalphase`.
`scalarphase` is reported met, not met or not checked on its own and does not
block L0. Arms C and D are reported without a gate. LINC's `cal_solutions.h5`
(LINC CI: `np.allclose(rtol=5e-3, atol=0.7)`) is a sanity reference only;
expected "not comparable" (processed rotation+diagonal products, not a DI
solve on raw DATA). Otherwise **not met**, with the failing rows.

## 7. Settings recorded per run

Run root `~/rang-scratch/20261209-lofar-l0` (WSL ext4); compact results
(JSON, H5parms, parsets, logs; no MS) copied to `D:\rang\lofar\l0-results\`
and summarised in section 8. Tools: `tools/lofar_l0/` (inspection, DP3
parsets, comparison). Wall times in `research/tool-timings.md`. Seeds: none
(deterministic solvers, no simulation).

## 8. Outcome

Not yet measured.
