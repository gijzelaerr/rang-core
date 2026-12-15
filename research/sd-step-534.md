# Sd (delay and offset): the step shrinks with per-visibility SNR (issue #534): proposal and frozen rule

2026-12-15, cloud. Branch `sd-step-534`, stacked on `sp-convergence-533` (#533, whose
`solver_step` key it extends). Frozen before the code; later changes are dated and labelled.

## 1. What was found

During #533 (research/sp-phase-from-ap-533.md section 10), on the c5pa simulation with seed 539,
solint inf and no delays injected, Sd (`delay_and_offset`, `core/src/cal/delay_offset.rs`, a port
of QuartiCal 0.2.7) never met its stop test with any noise (50 iterations, converged 0 %). It gave
phase p95 7.0° at ±30° and s₁ 10, and 173° at ±180° and s₁ 10. Noiseless, it gave 2.3° in 22-33
iterations.

## 2. Cause (from the code)

Per antenna and hand, Sd has two parameters, an offset φ and a delay term p₁, with
g = exp(i(φ + 2π(ν/ν_mid − 1)·p₁)) and channel coefficient c = 2π(ν/ν_mid − 1). Its elements are
`elem_terms`: the residual rescaled to the model amplitude (d·|v|/|d| − v) and multiplied, with the
weight, by 1/|rop|², exactly as in the `phase` kernel. So per visibility, with |g| = 1,

  J^H r = Σ w sin(φ_d − φ_v)·[1, c],   J^H J = Σ w [[1, c], [c, c²]]

which is #533's step with the channel coefficient. The mean of sin(φ_d − φ_v) is shrunk by about
(√π/2)·ρ for per-visibility SNR ρ ≪ 1, and J^H J is not. On top of that, Sd **halves every update**
(QuartiCal's rule for this kernel). Each iteration therefore covers about (√π/4)·ρ of the distance.

## 3. Option

The Sd term takes `solver_step: least_squares` (the key #533 adds for Sp). The residual is d − v
with no rescaling, and there is no 1/|rop|² normalisation. That gives the least-squares
Gauss-Newton system J^H r = Σ w Im(v*·r)·[1, c], J^H J = Σ w |v|² [[1, c], [c, c²]]. QuartiCal's
every-update halving, the initial estimate, flags, referencing and the stop test are unchanged:
only the part that section 2 blames is changed. Off by default: an Sd term without the key, or with
`quartical`, is solved as now, byte-identical.

## 4. Cut and frozen rule (synthetic, cloud)

Script `research/results/sd-step-534/sim534.py`. It uses c5pa's MS (32 antennas, 64 channels of
13.4 MHz from 856 MHz, 8 s integrations, field 3) with model MODEL_TRUE. Gains per integration,
channel, antenna and hand are g = exp(i(φ₀ + w(t) + 2π τ (ν − ν₀))), where:

- τ = ±U(0.05, 0.4) ns per antenna and hand (C5's delay truth);
- φ₀ is spread over ±30°, ±90° or ±180°;
- w(t) is a 0.5° per-integration random walk;
- s₁ is 2 or 10 (per-integration antenna SNR, #121's definition);
- seeds are 545, 546 and 547, and solint is inf. That is 18 cases.

There are also two noiseless cases (seed 545, ±30° and ±180°) with constant gains (no walk).

Arms: **D** (Sd as now) and **L** (`solver_step: least_squares`). Scores:

- the phase error of the gain products against truth over every channel, product and integration
  (median, p95);
- |Δ(τ_p − τ_q)| against truth (median, p95, ns);
- the iterations.

The rule:

- **pass:** in every noisy case, L's phase p95 ≤ 1.05 × D's and L's delay p95 ≤ 1.05 × D's, and in
  at least one case L's phase p95 ≤ 0.90 × D's. L's median iterations are ≤ D's. In the noiseless
  cases, L's and D's products agree to 1e-3°, and each matches the truth to 1e-3°.
- **fail:** any noisy case with L's phase or delay p95 > 1.10 × D's, or a noiseless criterion
  missed.
- otherwise **no difference that matters**.

If it passes, a batch-list row `sd-least-squares` sets `solver_step: least_squares` on Sd terms. The
claim is #533's section 4 claim, read on a delay schedule.

Not in scope: `delay.rs` (K in calibrate), which has the same element structure, and the other
QuartiCal kernels the bug report lists.

## 5. Result (2026-12-15, cloud): fail by the frozen rule

Run: `python research/results/sd-step-534/sim534.py OUT SEED` for 545, 546 and 547, then
`score`, on the cloud container at branch `sd-step-534` (extension built from it). Outputs:
`research/results/sd-step-534/sd-545.json` … `sd-547.json` and `score.json`. Phase p95 (deg),
delay p95 (ns) and iterations, D then L:

| spread | s1 | phase p95 D / L | delay p95 D / L | iterations D / L |
| --- | --- | --- | --- | --- |
| ±30 | 2 | 35.9-38.4 / 20.2-21.0 | 0.30-0.32 / 0.16-0.17 | 50 / 38-40 |
| ±30 | 10 | 5.1-5.4 / 4.3-4.6 | 0.037-0.039 / 0.028-0.032 | 50 / 26-27 |
| ±90 | 2 | 68.7-74.9 / 19.3-20.3 | 0.40-0.42 / 0.15-0.16 | 50 / 41-43 |
| ±90 | 10 | 5.7-6.0 / 4.5-4.8 | 0.037-0.041 / 0.030-0.032 | 50 / 29 |
| ±180 | 2 | 162-170 / 104-129 | 0.64-0.69 / 1.71-1.73 | 50 / 50 |
| ±180 | 10 | 23.1-56.5 / 57.1-80.1 | 0.19-0.45 / 1.66-1.68 | 50 / 50 |
| noiseless ±30 | | 0.0 / 0.0 | 0 / 0 | 23 / 25 |
| noiseless ±180 | | 57.6 / 64.0 | 1.671 / 1.671 | 50 / 50 |

Phase ratio L/D worst 2.88, best 0.27; delay ratio worst 8.88, best 0.37; median iterations D 50,
L 40.5. The noiseless ±180 case misses the truth in both arms (max 179.9°). By section 4's rule:
**fail**. No batch-list row; the option is not proposed for merge.

### Cause of the ±180 cases (post hoc diagnostic)

`research/results/sd-step-534/diag534.py` (seed 545) lists, per antenna and hand, the delay error
against truth and the starting phase relative to the refant:

- Noiseless ±180: both arms put the same three antenna-hands (start phases 123°, 166°, −167°)
  at a delay error of ±1.67 ns. That is 1.43 / bandwidth (bandwidth 0.856 GHz), the first sidelobe of
  the delay response that `research/c2c-bandpass.md` section 6 describes. It is a local minimum of
  the delay-and-offset problem. Both arms reach it from the zero start that selfcal Sd uses
  (`initial_estimate=False`, `cal_selfcal.solve`). So D misses too. The frozen noiseless criterion
  assumed ±180 starts converge to the truth; they do not, with either step.
- s1 10 ±180: L puts six antenna-hands at 1.66-1.75 ns, the same sidelobe. D has five of the same
  antennas at 0.65-1.30 ns: part way to it, stopped at 50 iterations (D never converges in these
  cases). D's smaller delay p95 is an unconverged solution between the truth and the sidelobe. It
  is not a better one.
- ±30 and ±90 (every start within ±90° of the refant): no sidelobe captures. L is better in every
  case and converges in fewer iterations.

So the least-squares step is not what fails at ±180. The zero start of selfcal Sd is a local-minimum
problem shared by both steps. L reaches the wrong minimum; D stalls on the way to it. That start
is a separate issue, filed (#535 below). A re-cut of this option waits for that issue, with an
amended rule that needs the owner's OK: either the cases only where the start is in the truth's
basin, or the start fixed first.

The code (`Settings::least_squares`, `solver_step` on Sd) stays on this branch, not for merge.
