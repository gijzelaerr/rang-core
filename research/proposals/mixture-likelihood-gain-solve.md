# Proposal: RFI as a latent mixture inside the gain solve

Status: **proposed, 2026-11-11 (digest [2026-11-11](../digests/2026-11-11.md), rank 2);
DRAFT protocol added 2026-12-05 (last section), not frozen.
Stage 0 (owner-approved) measured 2026-12-06 in [robust-solve-s0.md](../robust-solve-s0.md):
**go** (headroom 7.1 x the truth mask on the LUNO injections; QuartiCal robust does not take it on
real data). The method is not built; stages 1-2 need a new frozen note and an unread calibrator scan.**

## Hypothesis

A gain solve whose likelihood is a two-component mixture per visibility (clean
noise, or contaminated with a broad component and a per-antenna, per-interval
prior weight π) gives lower gain error against truth than (a) flagging first
with Tricolour and then solving, and (b) QuartiCal's robust (Student-t
reweighting) mode, on data with known RFI. The E step is a posterior weight per
visibility; the M step is the existing weighted QuartiCal update.

Source: Leeney et al. 2026 ([arXiv:2606.16525](https://arxiv.org/abs/2606.16525)),
curation inside the likelihood; Ducharme et al. 2026
([arXiv:2609.26904](https://arxiv.org/abs/2609.26904)); QuartiCal robust mode
(Mbou Sob et al. 2019, cited in [literature-2024-2026.md](../literature-2024-2026.md) 1.1).

## Why this is not a reopened flagger

Gain-TV flagging, F1, F2 and F3 tried to produce better **flags**. This changes
the **solve**: no flag is written, and the gain error against truth is the only
gated quantity. It is a likely null against arm R (a mixture weight and a
Student-t weight are both reweighting schemes); the stub is ranked second
because the test is cheap and the truth exists.

## Oracle and data

- **Truth:** F-SIM (`python/rang/f2flag_sim.py`, `examples/f2_simulate.py`):
  simulated MeerKAT L-band calibrator observations from `rang.simtruth` with
  known RFI masks and known gains; F2's Q3 metric (gain-product error, ratio to
  T) is the measure ([f2-flagger.md](../f2-flagger.md)).
- **Held out:** F2's held-out drifting carrier and F2/F3's LUNO 1934−638
  injections (real data, injected RFI with known masks); seeds registered
  before any run.
- **Oracles:** QuartiCal 0.2.7 with `solver.robust` true and false; Tricolour
  0.2.1 through rang's port. rang's solver has no robust reweighting
  (`core/src/solve.rs`: "no robust reweighting, no MAD flags"), so arms R and
  TR run upstream QuartiCal (Numba, in WSL), and rang's port equals QuartiCal
  only with robust off.

## Arms

| Arm | Flags | Solve |
| --- | --- | --- |
| T | Tricolour 0.2.1 | QuartiCal, robust off (rang's default chain) |
| R | none | QuartiCal robust (Student-t) |
| TR | Tricolour | QuartiCal robust |
| M | none | mixture (method) |
| TM | Tricolour | mixture |
| O | truth mask | QuartiCal, robust off (upper bound) |

## Tolerance to freeze (proposed)

- **Success:** M or TM has a held-out gain-product error ≤ 0.90 × the best of
  T, R and TR (median over antennas and intervals), with p95 no worse, at a
  solve time ≤ 1.5 × rang's own non-robust solve on the same data (both Rust,
  -j1 and -j16, heavy lock). QuartiCal's robust solve time is reported, not
  gated: comparing Rust with Numba would measure the language, not the method.
- **Null:** within ±5 % of the best of T, R and TR. Recorded as "equivalent to
  existing reweighting".
- **Signal check:** the calibrator flux after F bootstrap within C2d's class B
  of truth, so down-weighting does not bias the scale.

## Expected cost

Small to medium. A weight hook in the solver's per-interval update
(`core/src/solve.rs`) and an E-step kernel; F-SIM and the LUNO injections
exist. Runs are minutes per case; the full grid is a few hours under the
heavy lock.

## Owner decisions

1. Approve, given the flagging line is closed.
2. Whether π is per antenna and interval (proposed) or per baseline.

## Homework and draft protocol, 2026-12-05 (DRAFT, not frozen)

Task proposals-20 (#20). Desk work only: nothing built, run or measured.
Freezing is the owner's or coordinator's call; a frozen note would be
`research/<id>-<name>.md`, not this file. Ranking:
[ranking-2026-12-05.md](ranking-2026-12-05.md). Tags: [full] full text read,
[abs] abstract only, [src] source code read, [search] search summary only.

### What the cited papers are

- Leeney et al. 2026, 2606.16525 [full]: REACH total-power spectra (one
  antenna, 4,655 observations, 50-130 MHz). Per-datum likelihood
  `(1 − p)·L_i + p/Δ` (clean Gaussian plus a uniform anomaly branch),
  nested slice sampling in BlackJAX on a GPU. No visibilities, no gain
  solve, no code link. The formalism is Leeney et al. 2023 (PRD 108,
  062006).
- Ducharme et al. 2026, 2609.26904 v2 [full, first 100 k characters]: MWA
  2014 SSINS incoherent spectra as 1-D time series; Gaussian clean
  component, skewed-Cauchy RFI component, Beta(2, 10) weight; NUTS in
  numpyro, 48 chains per fit. Agreement with SSINS is qualitative (no rate
  given in the part read). Code: `jade-ducharme/bayesian-rfi` v1.0.0, MIT.
  No visibilities, no gain solve.
- So neither source tests the hypothesis here, and neither is an oracle.
  Both infer with samplers; the stub's EM inside a gain solve is this
  project's own construction.

### Novelty check: the idea is robust calibration, published since 2013

- Kazemi & Yatawatta 2013 (1307.5040) [search]: Student-t noise, ECME,
  SAGECal. Ollier et al. 2016 (1603.01070) [search]: a scale-mixture (SIRP)
  noise model per antenna pair. Mbou Sob et al. 2019 (1910.08136) [abs]:
  complex Student-t with Wirtinger derivatives in CubiCal, "mitigates some
  of the biases" from incomplete sky models and RFI on simulated and real
  data. 2202.07297 [search; authors not verified]: RFI as a low-rank term
  in the calibration likelihood, SAGE.
- QuartiCal 0.2.7 `solver.robust` [src: `config/argument_schema.yaml`,
  `weights/robust.py` at tag v0.2.7]: default off; reweights once per
  traversal of the chain, so `iter_recipe` must loop the chain more than
  once; weight `η = (ν + n) / (ν + Σ_c r_c² / σ_c²)`, ν by bisection on
  [1, 30], diagonal covariance from the weighted residuals; a code comment
  says the η update is "Not correct for diagonal terms". `mad_flags.whitening:
  robust` reuses these weights.
- A two-component Gaussian mixture's E step gives a weight
  `r/σ² + (1 − r)/σ_b²`: like Student-t, a monotone down-weighting of χ²
  (the contaminated-normal model of the robust-statistics literature). The
  difference is a sharper transition and a prior weight π. That is a
  different weight function, not a new method. **The novelty rule would not
  be met by a pass**; a pass would justify an off-by-default solver option.

### What rang's own record says (read on main, 83652bae)

- `core/src/solve.rs:34` still reads "no robust reweighting, no MAD flags"
  for the base solver; `calibrate.solver_flags` (#58) added QuartiCal's
  `mad_flags` rule per solve and was **null twice** on E2-N
  ([solver-flags.md](../solver-flags.md), [solver-flags-2.md](../solver-flags-2.md)).
- QuartiCal's robust mode has been run once here, as a weight estimator
  (arm Q of [weights-48.md](../weights-48.md) 8.1: e 1.0509 clean and
  1.0964 with RFI, against 1.0087 and 1.0088 for the clipped statistic,
  47 s). It has not been scored on gain error under RFI.
- F-SIM has headroom, and Tricolour is not the bar to beat there: on
  f2sim-v calibrators the gain-product error is T 0.0318, no flags 0.0232,
  residual flags from a solve 0.0163, truth mask 0.0038
  ([f2-flagger.md](../f2-flagger.md), the f2sim-v arm table and amendment 2). F2's
  network reached 0.0043 on the same set and still failed on real data.
  **A win on F-SIM alone therefore predicts nothing**; the gate must be on
  real data.
- The stub's held-out sets are spent: F2's drifting carrier and the LUNO
  1934−638 injections were read by F2 and F3, and later flagger notes used
  LUNO and ESO137 again (F7: "Every held-out target set is now used").

### Oracle, data, cost

- **Oracle:** QuartiCal 0.2.7 (WSL venv, uv) with `solver.robust` on and
  off, Tricolour 0.2.1 through rang's port. No newer QuartiCal release
  (GitHub, 2026-12-05).
- **Data for stage 0 (nothing is tuned, so read sets may be used):**
  F2's F-SIM observations (f2sim-1 to -3 are under `D:/rang/outputs`,
  12 GB each, checked today; f2sim-v and the test observations not
  checked, regenerated from their seeds if gone), and F2/F3's LUNO
  1934−638 injections (from their seeds), scored against the solve on
  the same scan before injection. No new data set.
- **Data for stage 2, to be registered before stage 1:** one new F-SIM
  observation (`f2flag_sim`, seeds outside `simtruth.SEEDS` and outside
  F2-F8's lists; 6 min 24 s and 4.3 GB peak at 2 threads on glacier,
  [tool-timings.md](../tool-timings.md) 2026-11-06; about 12 GB on disk,
  above glacier's 10 GB rule, so with the coordinator's word or on nash),
  and one real calibrator scan that no flagger note has read, with
  injections of known mask. #64 (F8) is acquiring new held-out data: ask
  the coordinator, do not take F8's.
- **Cost:** stage 0 about 1 agent-day, under 2 h of shared slots on glacier
  (`--slots 4 --mem 12`; QuartiCal solves took 28-71 s each on C5's size),
  outputs under 1 GB. Stages 1-2 add 3-4 agent-days (E step, a Student-t arm in
  Rust for an equal-language time, parity against QuartiCal). No GPU, no
  nash.
- **Claim class (AGENTS.md):** a calibration-quality claim, so the full
  route: frozen note before code, frozen tolerance, oracle, measurement.

### Draft protocol

- **Hypothesis.** On data with known RFI, a mixture-weighted gain solve
  has a gain-product error at most 0.90 × the best of {Tricolour then
  solve, QuartiCal robust, both}, on a real calibrator scan with injected
  RFI, at ≤ 1.5 × the plain solve's time.
- **Not claimed:** better flags, better images, novelty, anything on
  targets or on UHF/S band.
- **Stage 0, upstream tools only (no rang code): the headroom test.** Its
  own short note, with the three rules below, is frozen before it runs
  (as [rml-gap.md](../rml-gap.md) was, with no rang code). Arms N (no
  flags), T, R, TR, O as in the stub's table, on the stage 0 data above.
  Measure: gain-product error, median and p95 over antennas and intervals.
  - **Stop, no headroom:** best of {R, TR} ≤ 1.10 × O on the LUNO
    injections. Recorded as "QuartiCal's robust mode already takes the gain";
    follow-up is an engineering port of `solver.robust` to
    `core/src/solve.rs` with QuartiCal parity, not this method.
  - **Stop, no signal:** O > 0.90 × N on the LUNO injections (removing the
    true RFI barely moves the gains): the measure has no power; recorded.
  - **Go:** otherwise, and only then is a second note frozen for stages
    1-2, with the unread sets.
- **Stage 1.** Mixture E step and a Student-t arm in Rust; parity of the
  Student-t arm with QuartiCal robust (products within 1e-6 where the
  iteration recipes can be matched, else a tolerance written at freeze).
  π per antenna and interval; σ_b and π chosen on f2sim-v only.
- **Stage 2, one read of the held-out sets.** Outcomes, all named:
  - **Gain:** M or TM ≤ 0.90 × best of {T, R, TR}, p95 no worse, on the
    real-scan set and on the new F-SIM set; flux check (C2d class B) met;
    solve time ≤ 1.5 × the plain Rust solve at -j1 and -j16, exclusive
    hold, glacier after 21:00.
  - **Null:** within ± 5 % of the best baseline: "equivalent to existing
    reweighting".
  - **Simulation only:** gain on F-SIM, not on the real scan: recorded as
    a failure to transfer (F2's pattern); nothing ships.
  - **Failure:** worse than the best baseline by more than 5 %, or the
    flux check fails.
- **Tolerances to freeze:** the 0.90, ± 5 %, 1.10 and 1.5 above; the real
  scan and injection seeds; σ_b's and π's search ranges.
- **Owner decisions:** approve stage 0 (touches the closed flagging line
  only through the solver). The real held-out calibrator scan is needed
  only if stage 0 says go.

### Assessment

P(gain under this rule) about 0.1: the project's quality claims have all
failed their own rule so far, F-SIM wins have not transferred, and the
method differs from the published robust solvers by a weight function.
Stage 0 is worth its day whatever the method's fate: it measures whether
`solver.robust` should be ported. **Recommendation: approve stage 0 only.**
