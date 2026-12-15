# Selfcal Sd from a zero start falls into the delay sidelobe (issue #535): cause, proposal and frozen rule

2026-12-15, cloud. Branch `sd-start-535`, off main 6c771bbe. Frozen before the code; later
changes are dated and labelled.

## 1. What was found

In the #534 cut (`research/sd-step-534.md` section 5, branch `sd-step-534`), on the c5pa
simulation with starting phases spread over ±180° relative to the refant, selfcal Sd put some
antenna-hands at a delay error of ±1.67 ns. That is 1.43 / bandwidth (0.856 GHz), the first
sidelobe of the delay response. It happened with no noise and with both QuartiCal's step and the
least-squares step. Selfcal Sd starts from zero delay and zero offset (`initial_estimate=False` in
`rang.cal_selfcal.solve`). That start was chosen in `research/c5-selfcal.md` because the K FFT
estimate picked the wrong peak on 59 % of antenna intervals on a structured sky model.

## 2. Cause (shown on the simulation)

Per antenna and hand, Sd has an offset φ and a delay term p, with g = exp(i(φ + c·p)) and
c = 2π(ν/ν_mid − 1). Noiseless, with |g| = 1, a Gauss-Newton step solves
J^H r = Σ w sin(Δφ + c·Δp)·[1, c] against J^H J = Σ w [[1, c], [c, c²]], where Δφ and Δp are the
errors still to remove. Linearised in Δp, the right-hand side is
sin Δφ·Σ w[1, c] + cos Δφ·Δp·Σ w[c, c²]. The band is symmetric about ν_mid, so Σ w c ≈ 0, which gives:

- the offset step ≈ sin Δφ. It is small when Δφ is near ±180°;
- the delay step ≈ cos Δφ·Δp. When |Δφ| > 90° it has the **wrong sign**, and the delay walks away
  from the truth.

The delay keeps walking while the offset is still beyond ±90°. Once it passes the first null of the
delay response (1/bandwidth = 1.17 ns from the truth), it is in the basin of the first sidelobe.
There the response is negative (sinc(1.43) ≈ −0.22), so an offset error of 180° together with a
delay error of 1.43/bandwidth is a local minimum of the delay-and-offset problem. The solve
converges there.

The trace on the simulation (`research/results/sd-start-535/trace535.py`, seed 545, noiseless, ±180°,
QuartiCal's step, main's extension) shows exactly this. The delay error is listed after N
iterations, for the three captured antenna-hands and two with small start phases:

| ant, hand (true Δτ ns, start phase) | 1 | 4 | 8 | 12 | 20 | 50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 12, X (0.674, 165.9°) | −0.697 | −0.867 | −1.309 | −1.552 | −1.660 | −1.671 |
| 14, Y (−0.543, 123.3°) | 0.615 | 0.944 | 1.301 | 1.402 | 1.627 | 1.671 |
| 31, X (0.614, −167.2°) | −0.629 | −0.776 | −1.322 | −1.603 | −1.666 | −1.671 |
| 5, X (0.634, −56.6°) | −0.576 | −0.340 | −0.058 | −0.004 | 0.000 | 0.000 |
| 20, Y (−0.314, −27.5°) | 0.294 | 0.209 | 0.080 | 0.012 | 0.000 | 0.000 |

The delay error starts at −Δτ (the zero start). It grows away from zero when the start phase is
beyond ±90° and shrinks to zero when it is within ±90°. This is the sign of cos Δφ.

## 3. Proposal

Remove the offset before the first delay step. The Sd term takes `start: offset`. Each antenna and
hand starts from the offset of its refant baselines at zero delay:
φ_start = arg Σ_c V_c·conj(M_c), summed over channels. This is `delay_offset::offset_estimate` (rang's
offset start for the K solve, `research/c2c-bandpass.md` section 6) evaluated at zero delay. The
delay still starts from zero.

For a symmetric band, Σ_c exp(i·c·p) is real. So φ_start equals the true offset whenever that sum is
positive, which holds for |Δτ| < 1/bandwidth (1.17 ns here). The residual offset is then near zero,
cos Δφ > 0, and the delay step has the right sign. Delays beyond 1/bandwidth are not helped: the
start is then off by 180°. Those need a different start, such as the FFT estimate with the wrong-peak
problem that `c5-selfcal.md` found. After the crosscal chain's K, selfcal's residual delays are
expected to be well inside that range, but this is not measured on real data.

`start: zero` (the default) is today's start, byte-identical. Nothing else changes: the step, the
halving, flags, referencing and the stop test are the same.

## 4. Cut and frozen rule (synthetic, cloud)

Script `research/results/sd-start-535/sim535.py`. It is #534's `sim534.py` design with fresh seeds
and the arms changed:

- c5pa's MS: 32 antennas, 64 channels of 13.4 MHz from 856 MHz, 8 s integrations, field 3,
  MODEL_TRUE.
- Gains g = exp(i(φ₀ + w(t) + 2π τ (ν − ν₀))), with τ = ±U(0.05, 0.4) ns, φ₀ spread over ±30°, ±90° or
  ±180°, w(t) a 0.5° per-integration random walk, and s₁ 2 or 10.
- Seeds **548, 549 and 550**, solint inf: 18 cases. Two noiseless cases (seed 548, ±30° and ±180°)
  with constant gains.

Arms, both with QuartiCal's step (main has no other Sd step):

- **D**: Sd as now (`start: zero`).
- **Z**: Sd `start: offset`.

Scores, as #534's:

- the phase error of the gain products against truth (median, p95, degrees);
- |Δ(τ_p − τ_q)| against truth (median, p95, ns);
- iterations;
- and **captured**: the antenna-hands whose referenced delay error is above 1.0 ns. That is beyond
  the 1.17 ns null's midpoint to the 1.67 ns sidelobe, and above D's p95 at ±30° and s₁ 2 (0.32 ns in #534).

The rule:

- **pass:** all of the following.
  - Noiseless ±180°: Z has no captured antenna-hand, and its products match the truth to 1e-3°.
  - Noiseless ±30°: Z's and D's products agree to 1e-3°.
  - In every noisy case, Z's captured count is at most D's, Z's phase p95 is at most 1.05 × D's,
    and Z's delay p95 is at most 1.05 × D's.
  - In at least one ±180° case, Z's delay p95 is at most 0.90 × D's.
- **fail:** any noisy case where Z's phase or delay p95 is above 1.10 × D's, or a noiseless
  criterion missed.
- otherwise **no difference that matters**.

If it passes, a batch-list row `sd-start-offset` sets `start: offset` on Sd terms, read on a delay
schedule at the next batch run. A default flip is the owner's call after that read.

Expected but not part of the rule: with noise, QuartiCal's Sd step never meets its stop test (#534),
so both arms stop at 50 iterations and the noisy scores are of unconverged solutions. That is #534's
business, and #534's re-cut can stack on this start.

Not in scope: K in calibrate (`delay.rs`), which starts from the FFT estimate.
