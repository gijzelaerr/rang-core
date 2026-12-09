# CubiCal f-slope against QuartiCal delay_and_offset and rang's Sd (cubical-oracle)

Branch `cubical-oracle`, 2026-12-09. Owner decision 2026-12-09: the v0.7.0
comparison ("use rang instead of CARACal") runs against CARACal as shipped
(CubiCal self-calibration, AOFlagger) as well as the QuartiCal + Tricolour
stand-in used so far. This note asks whether the stand-in matters for the
self-calibration solve. **It is a post hoc diagnostic, not a frozen test:** no
claim of better quality is made or decided here, and nothing below changes
#65's or flux-gap-65's frozen readings. The installation is in
[native-oracles.md](native-oracles.md) section 8.

**Status: in progress.**

## 1. Sources read

- CubiCal at commit `ff219d07` (2023-04-13), the commit installed in the image
  CARACal 1.2.2 pulls (`quay.io/stimela/cubical:1.7.8-dev`): its
  `machines/slope_machine.py`, `kernels/f_slope.py`,
  `machines/interval_gain_machine.py`, `madmax/flagger.py`, `solver.py` and
  `DefaultParset.cfg` are byte-identical (SHA-256) to CubiCal master (`5686a1dc`,
  2024-02-12), which differs from the v1.6.4 tag only in plots and the stimela
  schema.
- CARACal v1.2.2 (`3838e747`, 2026-11-26; GitHub only, PyPI stops at 1.2.1):
  `selfcal_worker.py` `calibrate_cubical`, `selfcal_schema.yml`,
  `flag_worker.py`, `meerkat-continuum-defaults.yml`. Against `8f7bb363` (read
  by #65 and C1) the only change in these files is one line of the aimfast
  catalogue check, so #65's reading of the settings holds for 1.2.2.
- QuartiCal 0.2.7 in `rang-formats-oracle_20261030.sif`
  (`config/argument_schema.yaml`, `config/gain_schema.yaml`,
  `gains/delay_and_offset/`), and rang's `core/src/cal/delay_offset.rs` and
  `python/rang/cal_selfcal.py` (Sd), which port QuartiCal's kernel.

## 2. The three solvers side by side

CARACal's `gain_matrix_type: Fslope` becomes `--g-type f-slope
--g-update-type phase-diag` (worker `CUBICAL_MT`). The table is for the
settings CARACal ships (section 3.1 of [selfcal-caracal-65.md](selfcal-caracal-65.md)).

| | CubiCal `f-slope` (CARACal) | QuartiCal `delay_and_offset` (#65 arm O) | rang Sd (#65 arm R) |
| --- | --- | --- | --- |
| Gain per antenna p, hand h, channel ν | `exp(i(p0 + p1·x))`, x = (ν − ν_lo)/(ν_hi − ν_lo) over the chunk's channels | `exp(i(p0 + 2π (ν/ν_mid − 1)·p1))`, p1 = τ·ν_mid | as QuartiCal (a port) |
| Delay | τ = p1 / (2π (ν_hi − ν_lo)) | τ = p1/ν_mid | as QuartiCal |
| Reference frequency of the phase offset | ν_lo of the chunk (lowest channel, flagged or not) | ν_mid = (ν_lo + ν_hi)/2 | as QuartiCal |
| Model family | phase affine in ν, per antenna, hand, interval | same | same |
| Reference antenna | none (CARACal passes no `--g-ref-ant`; CubiCal's default `None`): X and Y phases unreferenced | antenna 0, zero phase on both hands (`solver.reference_antenna` 0) | antenna 0 (`refantmode` flex) |
| Data used | 2×2 (`--sel-diag 0`, CARACal's fix for 4-correlation MSs); with a Stokes I model the cross-hand model is 0, so they add nothing to JᴴJ or JᴴR | parallel hands | parallel hands |
| Update | Gauss-Newton, JᴴJ from the model only (unit-modulus gains), fixed over iterations; every update halved | Gauss-Newton, every update halved | as QuartiCal (CG on the 4×4 system, halved) |
| Start | zero (`estimate-delays` 0) | zero (`initial_estimate` false) | zero (`initial_estimate=False`) |
| Iterations | `--sol-term-iters 50` | `iter_recipe [50]` | 50 |
| Convergence | per interval ‖Δg‖²/‖g‖² ≤ ε², ε = 1e-6; stop at 99 % converged (`conv-quorum`), or 99 % stalled (relative χ² change ≤ 1e-6, checked every 5 iterations) | change ≤ 1e-6, 99 % (`convergence_criteria`, `convergence_fraction`) | stop criterion 1e-7, fraction 0.99 |
| Precision | complex64 data and model, float32 parameters (CubiCal's default) | float64 | float64 |
| Weights | `--weight-column WEIGHT` (schema default) | WEIGHT_SPECTRUM (#65 deviation 3) | WEIGHT_SPECTRUM |
| Flags during the solve | madmax at 10σ per baseline and correlation (`madmax-threshold 0,10`: none before the solve, 10 from iteration 1, every 5 iterations and at the end) and **12σ global (CubiCal's default; CARACal does not set it), already before the solve**, on residuals with the current gains | none | none |
| Flags after the solve | madmax final pass; intervals with posterior gain error > 0.3 flagged (`max-post-error`), and prior error > 0.3 (`max-prior-error`); gain flags propagate to the data (`prop-flags default`); all written to FLAG and BITFLAG `cubical` | `mad_flags` 10 per baseline, 10 global, after the solve, written to FLAG (`output.flags true`) | none (issue #58; [selfcal-madflags.md](selfcal-madflags.md) proposed) |
| Clip | 0.5-2.0 on |g| (no effect on phase-only gains) | none | 0.5-2.0 |
| Chunking | one chunk of 240 integrations × the whole band (`cal_timeslots_chunk 240`, `chan_chunk -1` → 0); one solver process, one thread (the image's numba has no TBB, CubiCal drops to one thread per worker) | `time_chunk 120`, whole band (#65 layout L1), 16 threads | per interval, 16 threads |

**What follows from the equations.** The three parametrise the same model, and
the maps between them are linear: QuartiCal's (p0, p1) and CubiCal's differ by
p1_C = 2π p1_Q (ν_hi − ν_lo)/ν_mid and p0_C = p0_Q − π p1_Q (ν_hi − ν_lo)/ν_mid.
A Gauss-Newton step is invariant under a linear change of parameters, and all
three halve every update from a zero start, so in exact arithmetic the iterates
are the same up to the reference-antenna gauge, which cancels in every
corrected parallel-hand visibility. Differences must therefore come from (a)
the flags each solver raises during the solve (only CubiCal), (b) where each
stops, (c) float32 against float64, and (d) the weight column. Whether
"f-slope equals delay_and_offset" (C1's working assumption, section 9) holds is
then a measurement of (a)-(d), below.
