# Issue #97: polcal strategies for a calibrator of unknown polarisation (Dflls, Xfparang+QU)

Issue #97, v0.7.0. Branch `polcal-strategies-97`, from main `caa8ee3a`, cloud thread, 2026-12-14.
**Status: implemented and measured on the `poldx` simulation (noisy and noise-free twin) against CASA 6.7.6.14.
Every row of section 3 is met. The tolerances are C6's frozen gates, except Q and U, which have no C6 row; their
tolerance was set after the first noise-free comparison (post hoc, labelled).** The terms are new options, off by
default. A configuration without them resolves, hashes and runs as before.

## 1. What CARACal runs and what rang lacked

CARACal's polcal worker (`caracal/workers/polcal_worker.py` at 8f7bb363) has three strategies. rang ran only
strategy 1 (`xcal_model_fcal_leak`, C6/C6w): Xf on a calibrator with a known model, Df on an unpolarised
calibrator. Strategies 2 and 3 need two CASA solves that rang did not have:

- `xcal_model_xcal_leak` (strategy 2): `polcal(poltype='Dflls', refant='', smodel=S)`, the leakages on the
  polarised calibrator itself.
- `xcal_from_pa_xcal_leak` (strategy 3): `polcal(poltype='Xfparang+QU')`, the cross-hand phase and the
  calibrator's fractional Q, U from its parallactic-angle coverage. Then gaincal and Dflls run with
  `smodel=[1, Q, U, 0]`.

CARACal's strategy 3 also starts from `polfromgain`, which is ported as a table tool (section 3b).

## 2. Findings that set the design (measured, CASA 6.7.6.14)

1. **rang's Df solve is CASA's Dflls.** rang's Df (`leakage.rs`, a linear least-squares solve with CASA's
   subtractive reference) agrees with CASA `Dflls` to 1.1e-7 median, 3.1e-6 max (noisy `poldx`). With
   `solve_calwt`, it agrees with CASA's iterative `Df` to 7.5e-5 (noise-free) and 1.6e-3 (noisy), which is inside
   C6's Df gate, as C6 found. So `poltype: Dflls` reuses the solve. It differs only in the table it writes,
   `DfLLS Jones`.
2. **A DfLLS table is applied by its full inverse.** CASA `applycal` of a `DfLLS Jones` table equals
   `J_p^-1 V J_q^-H` with `J = [[1, d_x], [d_y, 1]]` to 2.6e-7 relative (float32). The linear approximation that
   CASA uses for `Df Jones` misses by 8e-3 on the same table. The reverse also holds: a `Df Jones` table matches
   the linear form to 1.2e-8 and the full inverse only to 8e-3.
3. **How flags work in a DfLLS apply.** A flagged leakage does not flag data under `interp='nearest'`: it is
   bridged in frequency, as for every table (amplitude and phase interpolated over the unflagged channels,
   matched to 2e-7). An input flag on one correlation flags all four, which is the general-Jones rule. rang's
   kernel uses that rule. An antenna with no solution at all flags all four correlations, and its side is the
   identity.
4. **Dflls with `refant=''` gives absolute leakages.** On a polarised calibrator with parallactic coverage, Dflls
   with no reference recovers the simulation's raw leakages: median error 6.3e-4 (noisy) and 1.2e-6
   (noise-free), against 1.8e-2 for the referenced solution, which instead matches the gauge-0 truth. rang's
   unreferenced solve agrees with CASA's to 1.8e-6 median (noisy) and 4.9e-8 (noise-free). Without a reference,
   an unpolarised calibrator leaves a free complex number, so rang refuses that case.
   - Earlier, a run on the noise-free twin had given an apparently ill-conditioned result. That run is
     **rejected**: a `clearcal` in an earlier apply experiment had reset the MS's MODEL_DATA to unpolarised, so
     the leakages were undetermined. The run was repeated on a fresh copy, which gave the numbers above.
5. **Xfparang+QU is not a closed form that rang could port exactly.** CASA's log and table give per-channel X,
   plus one Q, U per window in the table keyword `QU = {"QU": [[Q], [U]]}`. Several estimators were tried on
   noise-free data, all on the data corrected by K, B, G and Kcross with CASA's calwt weights:
   - per time against per row;
   - PCA against regression;
   - hands separate against hands joined;
   - data I against model I.

   The method that came closest is rang's method:
   - Per channel, the weighted mean over baselines of `(XY + conj(YX))/2` per time.
   - The least-squares slope of Im on Re, with an intercept, gives `x = exp(i arctan slope)`.
   - The cross hands turned by `-x`, over model I, are fitted over all channels as `-Q sin 2ψ + U cos 2ψ` plus an
     offset per channel. ψ is the per-time mean of P's angle over baselines.

   It is not bit parity, so it is gated by tolerance (section 3).

## 3. Gates and results

Oracle: CASA 6.7.6.14 `polcal` and `applycal`. Data: `python -m rang.simtruth_ms generate poldx DIR --workers 4`
plus `--noiseless` for the twin (A1's seeds). The truth tables come from `examples/a1_simtruth_casa.py`
`make_tables`. CASA pre-applies the truth K, B, G and Kcross (and Xf for the Dflls rows), `interp='nearest'`,
`solint='inf'`, `combine='scan,obs'`, `minsnr=0`, `minblperant=1`, on field 1 (the polarised calibrator). rang
runs with the same tables and `solve_calwt` (CASA's calwt weights).

Scripts: [results/polcal-97/casa_polcal.py](results/polcal-97/casa_polcal.py) (CASA side) and
[results/polcal-97/rang_compare.py](results/polcal-97/rang_compare.py) (rang side). Results:
[noisy.json](results/polcal-97/noisy.json) and [clean.json](results/polcal-97/clean.json). The runs were made in
the cloud container on 2026-12-14.

| Row | Quantity | Tolerance (source) | Noisy | Noise-free | Met |
| --- | --- | --- | --- | --- | --- |
| X | per channel `|Δ arg x|` against CASA | median ≤ 0.5°, p95 ≤ 2° (C6 4.1 Xf) | 0.0007°, 0.012° (max 0.18°) | 7.8e-6°, 0.0063° (max 0.0065°) | yes |
| X flags | equal | exact (C6) | equal | equal | yes |
| Q, U | `|ΔQ|`, `|ΔU|` against CASA | ≤ 1e-3 each (**post hoc**, set after the first noise-free comparison) | 5.9e-5, 3.0e-5 | 5.6e-5, 2.6e-5 | yes |
| Q, U | distance from the truth (0.03864, 0.08679), against CASA's | reported | rang 1.6e-4, CASA 2.2e-4 | rang 1.8e-4, CASA 2.4e-4 | n/a |
| Dflls | `|Δd|` against CASA, with the refant | median ≤ 1e-3, p95 ≤ 5e-3 (C6 4.1 Df) | 1.1e-7, 2.9e-7 | 2.5e-8, 8.3e-8 | yes |
| Dflls | the same with no refant (`refant=''`) | the same | 1.8e-6, 4.5e-6 | 4.9e-8, 9.0e-8 | yes |
| Dflls | flags and `ANTENNA2` | exact | equal; 0 and -1 | equal; 0 and -1 | yes |
| DfLLS apply | CASA's own Dflls table, some leakages and one correlation flagged, `|ΔV| / max|V|` per cell | median ≤ 7e-4, p95 ≤ 3e-3 (C6 4.2); flags exact | 7.2e-9, 1.1e-7; flags equal | 7.1e-9, 1.1e-7; flags equal | yes |

Each solve takes a few seconds per MS in both tools. The runs were not timed under the heavy lock, so no
tool-timings row was added.

## 3b. polfromgain (added 2026-12-15)

CASA's `polfromgain` (casatasks 6.7.6 `task_polfromgain.py`) fits, per antenna, `|gx/gy|^2` of a G table solved
against `smodel=[1, 0, 0, 0]` with `parang=False` as `c0 + c1 cos 2a + c2 sin 2a`, with `q = c1/c0/2`,
`u = c2/c0/2`. Q and U are the mean over the antennas that pass. An antenna passes with 3 or more unflagged
samples, at least `minpacov` (30°) of coverage, and `c0 >= 0`. Its angle is not the `parang=True` angle: it is
the J2000 hour-angle formula with casacore's apparent sidereal time and the WGS84 latitude, plus FEED's
`RECEPTOR_ANGLE`. With an output table, each passing antenna's gains are divided by `sqrt(1 +- Qpsi)`; the
other antennas get the mean.

`cal_pol.polfromgain` ports it line by line, as does the CLI `rang-core polfromgain`. Oracle: CASA's own
`gaincal` table (CARACal's `gain_xcal_1`, K and B pre-applied, field 1), then CASA's `polfromgain` against
rang's on the same table. Scripts:
[casa_polfromgain.py](results/polcal-97/casa_polfromgain.py),
[rang_polfromgain.py](results/polcal-97/rang_polfromgain.py). Results:
[polfromgain.json](results/polcal-97/polfromgain.json). Tolerances (**post hoc**, written after the first run): Q and U
within 1e-6 and the corrected gains within 1e-6 relative, since it is the same arithmetic on the same table.

| Data, solint | `|ΔQ|`, `|ΔU|` | corrected gains, max relative | flags | antennas used | Met |
| --- | --- | --- | --- | --- | --- |
| noise-free, `int` | 7.6e-10, 4.1e-10 | 1.5e-8 | equal | 16 of 16 | yes |
| noisy, `int` | 7.6e-10, 4.1e-10 | 7.1e-8 | equal | 16 of 16 | yes |
| noise-free, `inf` (per scan) | 7.6e-10, 4.1e-10 | 5.6e-8 | equal | 16 of 16 | yes |

Both tools give Q, U = (0.0462, 0.0854) against the truth's (0.0386, 0.0868). Leakage enters the gain ratio, so
this is an estimator's bias, not a port error. That is why CARACal refines it with Xfparang+QU. rang's Xfparang+QU
fit needs no starting model, so the calibrate chain does not call `polfromgain`. It is a tool for checks and for
CARACal parity.

## 4. What changed

- `rang.cal_pol`:
  - `df(poltype='Dflls')` writes `DfLLS Jones`. `refant=None` gives no reference (`ANTENNA2 -1`) and is refused
    on an unpolarised calibrator.
  - `xfparang_qu(...)` and `xfparang_qu_solve(...)` write `Xfparang Jones` with the `QU` keyword.
- `core/src/cal/apply.rs`: `Kind::DfLls` (code 8), the full inverse and the general-Jones flag rule.
  `rang.formats.caltable.correct` does the same in NumPy. `rang.cal_apply` applies `Xfparang` as Xf.
- Configuration (`calibrate.polcal.terms`), all keys absent by default:
  - `poltype` (Xf: `Xfparang+QU`; Df: `Dflls`).
  - `reference: none` (Dflls only).
  - `qu_from` (Gpol, Df), which uses the point model `[1, Q, U, 0]` from an earlier Xfparang+QU term (CARACal's
    S2).
  - A Dflls term solves on its own fields against the polcal model, not on the primary.
- Fixed on the way: Xf's `branch` key (issue #527) was resolved, but `polcal_terms` did not pass it to the solve.
  It does now.

## 5. Not done

- A CARACal config mapper entry for strategies 2 and 3 (`caracal_config.py` still maps only strategy 1).
- A run of the whole strategy-3 chain against CASA's chain (C6 4.2's composite). This is the next measurement
  for a host or a later cloud session.
- `budget` chunking for Xfparang+QU: the fit spans channels, so the field is loaded whole.

## For the coordinator

The branch is ready to merge on ordinary checks. The options are off by default and a configuration without them
is unchanged. Before strategies 2 or 3 are offered in a CARACal mapping, the chain row in section 5 needs a run.
