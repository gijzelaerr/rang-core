# Df's gauge test under `calibrate.average_time` (2026-11-30)

Status: **implemented and measured** on dev-smoke and on a read-only
sample of UHF gate run D. Branch `df-gauge`. Correctness fix, found while
running the dev fixtures for the first time (`research/speed-research.md`
section 6).

## The fault

For an unpolarised leakage calibrator, Df's normal equations have one free
complex number, because `M_YY / M_XX` is the same constant in every cell.
`cal_pol.unpolarised_gauge` (and `cal_chunks.gauge`, its chunked form)
detects this case and holds the reference antenna's `d_x` at 0 (`gauge_fixed`).
With `calibrate.average_time: true` (task E2), the test reads the model
**after** the time averaging in `cal_chunks._load_averaged`. That averaging
weights each correlation with its own weight. When the XX and YY weights
differ and the model changes within the averaging interval, the averaged
`M_YY / M_XX` is no longer one value. The test (tolerance 1e-6) then says
"not degenerate", and the solve runs ungauged on a near-singular system.
The parameter variances blow up, `SNR = 1/err` collapses, and `minsnr`
flags the solutions.

## Evidence

- **dev-smoke, D's configuration** (`average_time: true`, Df on 240 s of
  J1939-6342, 256 channels; nash, main e74c2919; logs under
  `~/Build/tmp/20261130-dev-fixtures/dfdebug/`):
  - gauge degenerate = False, npar 252 (4 × 63);
  - median SNR 0.24, maximum 0.46;
  - every solution flagged, so calibrate stops at "Df wrote no solutions
    for field 0".
  - The run-speed task hit the same failure and dropped Df from dev-smoke's
    configuration (`tools/dev_bench.py`).
- **The same MS and flags with `average_time: false`:**
  - degenerate = True, npar 250;
  - median SNR 3,115 (10-90 %: 2,015-4,468), 11 % flagged.
- **D itself** (`calibrate/summary.json`, `calibrate/Df`):
  - `gauge_fixed: false`;
  - median SNR 11.5 (10-90 %: 5.3-23.4), 22.7 % flagged, median |d| 1.2 %.
  - With comparable data per solution, an SNR that is about 100× too low
    suggests D's Df solved ungauged as well. Whether that moved the gate's
    results is for the gate's row 3b on D and H; the gate stays frozen on
    its own build.
- **Mechanism, on D's native data** (read only; `results/df-gauge/d_weights.py`,
  output `results/df-gauge/d-weights.json`):
  - Sample: J1939-6342, scan 1, 148,428 rows, every 16th channel; D's lsm
    model predicted with XX = YY = I, since D's MS no longer has MODEL_DATA.
  - WEIGHT_SPECTRUM differs between XX and YY in 99.99998 % of cells: YY/XX
    is 0.27, 0.96 and 3.49 at the 1st, 50th and 99th percentiles. FLAG does
    not differ.
  - Per-baseline time average with each correlation's own weight: the
    largest deviation of `M_YY / M_XX` from its median is 0.0117 (99th
    percentile 1.2e-3), so the test says not degenerate.
  - The same average with one weight shared by the correlations: largest
    deviation 1.2e-16, so the test says degenerate.
  - Wall time 300 s, 13.1 GB peak (nash, 8 slots).
  - The sample averages each baseline over the whole scan. Calibrate's
    averaging is per interval and P-angle group, which is shorter, but
    the effect has the same cause.

The Df lines behind the dev-smoke numbers (gauge, npar, SNR percentiles)
are in `results/df-gauge/dev-smoke-df-debug.txt`. They were printed by
`results/df-gauge/df_debug.py`, a wrapper around `cal_pol._df_finish`.

## The fix

`cal_chunks.load_averaged(..., gauge_model=True)` also accumulates the
model with one weight per (row, channel), shared by the four correlations:
the mean of the XX and YY weights where both are used, else 0. It returns
that as `gauge_model` and `gauge_flag`. For an unpolarised model
(XX = YY in every row), this average keeps XX = YY exactly. For a
polarised model with P coverage, the ratio still varies.

Only Df asks for it: `cal_pol.df` passes `gauge_model=average_time`, and its
gauge pass (`cal_chunks.gauge`) reads those arrays. The data, the model and
the weights that the solve uses are unchanged, as is every other term. The
`AverageCache` path (selfcal) refuses `gauge_model`; Df never uses it.

## Checks

- **Regression test** `test_df_gauge_with_unequal_xx_yy_weights`
  (`tests/test_e2_average_time.py`):
  - Setup: an unpolarised model that varies in time, on the E2 polarisation
    MS whose WEIGHT differs between XX and YY.
  - It asserts that the per-correlation average is not degenerate, and that
    Df with `average_time` fixes the gauge, unchunked and chunked.
  - It fails on main and passes on this branch.
- **Related suites pass:** `test_e2_average_time.py`, `test_cal_pol.py`,
  `test_w3b_chainchunks.py`, `test_xf_avg_fix.py` and `test_calwt_terms.py`
  (61 passed, 2 skipped), including E2's NumPy-reference check of Df.
- **dev-smoke with D's configuration on this branch** (`average_time: true`,
  Df kept):
  - Run: nash, 4 slots, the main e74c2919 extension with this branch's
    Python; `~/Build/tmp/20261130-dev-fixtures/dfgauge/`.
  - Gauge degenerate = True, npar 250.
  - Median SNR 2,556 (10-90 %: 1,100-4,048), 10.4 % of solutions flagged.
  - Calibrate passes: 391 s wall, 4.7 GB peak, against main's 366 s,
    which stopped at Df.
  - All 189 K..Xf table files under `calibrate/` have the same SHA-256 as
    main's run on the same copy and configuration (`smoke/main-1`).
    Only Df is new.
- **Quick check** (Windows host): PASS in 939 s, gain-hash gate PASS.

## For the gate

D's and H's Df rows (the gate's 3b) were solved with this fault whenever
`gauge_fixed` is false in their `calibrate/summary.json`. D's is false. The
gate stays on its frozen build. A rerun of D's or H's calibrate on this
branch would show how much Df, and what follows from it, moves.
