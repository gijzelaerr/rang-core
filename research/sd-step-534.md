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
