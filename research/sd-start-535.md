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

## 5. Result (2026-12-15, cloud): fail by the frozen rule

Run: `python research/results/sd-start-535/sim535.py OUT SEED` for 548, 549 and 550, then `score`,
on the cloud container at branch `sd-start-535` (extension built from 30d30b13's Rust). Outputs:
`research/results/sd-start-535/sd-548.json` … `sd-550.json` and `score.json`.

Post hoc scoring fix, made before the score was read: seed 550's ±180° s₁ 10 case crashed the
scorer. D's delay solutions were all flagged there (97 % of D's solutions flagged), which left no
delay product to take a percentile of. An arm with nothing to score now scores worst (inf). The
rule is unchanged. Seeds 548 and 549 were re-run with the fixed scorer, and their numbers did not change.

Phase p95 (deg), delay p95 (ns) and captured antenna-hands, D then Z, over the three seeds:

| spread | s1 | phase p95 D / Z | delay p95 D / Z | captured D / Z |
| --- | --- | --- | --- | --- |
| ±30 | 2 | 36.6-37.7 / 55.7-66.8 | 0.30-0.32 / 0.35-0.39 | 0 / 0 |
| ±30 | 10 | 5.4-5.5 / 5.4 | 0.037-0.039 / 0.037-0.039 | 0 / 0 |
| ±90 | 2 | 67.7-73.6 / 65.5-71.5 | 0.39-0.46 / 0.36-0.45 | 0 / 0 |
| ±90 | 10 | 5.5-5.8 / 5.2-5.3 | 0.037-0.038 / 0.035-0.038 | 0 / 0 |
| ±180 | 2 | 170.9-171.4 / 61.4-68.7 | 0.64-0.67 / 0.35-0.40 | 0 / 0 |
| ±180 | 10 | 15.2-153.1 / 5.4 | 0.08-inf / 0.037-0.039 | 0-1 / 0 |
| noiseless ±30 | | 0.0 / 0.0 | 0 / 0 | 0 / 0 |
| noiseless ±180 | | 135.7 / 0.0 | 1.671 / 0.000 | 147 / 0 |

Noiseless: Z matches the truth to 1.1e-5° at ±180° with nothing captured, where D captures 147
antenna-hand-bins at 1.671 ns. At ±30°, D and Z agree to 7.5e-6°. Every noisy case keeps Z's
captured count at or below D's.

By the rule: **fail**. At ±30° and s₁ 2, Z's phase p95 is 1.48-1.83 × D's and its delay p95 is
1.18-1.25 × D's, above the 1.10 bound. Every other case is equal or better: at ±180°, Z's phase p95
is 61-69° against 171° at s₁ 2, and 5.4° against 15-153° at s₁ 10. No batch-list row; the option is
not proposed for merge as it stands.

### Cause of the ±30° s₁ 2 cases (post hoc)

`research/results/sd-start-535/iters535.py 30 2 1,5,20,50,200 OUT` (seed 548) gives the scores
after N iterations, phase median / p95 (deg) and the flagged fraction:

| N | D | Z |
| ---: | --- | --- |
| 1 | 24.4 / 77.5, 0.000 | 40.8 / 135.7, 0.000 |
| 5 | 22.5 / 71.6, 0.020 | 31.4 / 99.8, 0.206 |
| 50 | 11.2 / 36.6, 0.011 | 19.4 / 66.8, 0.119 |
| 200 | 7.6 / 24.3, 0.000 | 8.2 / 28.0, 0.013 |

Z's start is worse than D's from the first iteration. The start uses only each antenna's baseline
to the refant, 1 of its 31 baselines. With solint inf there are 7 bins (one per scan) of 16
integrations, so the start sees about 2/√31·√16 ≈ 1.4 in SNR. Its error is larger than the ±30°
spread that D's zero start begins from. QuartiCal's Sd step shrinks with the per-visibility SNR
and halves every update (#534), so 50 iterations do not remove the start's noise. At 200
iterations the arms nearly meet. At ±90° and ±180°, the zero start is further off than the noisy
start, so Z wins.

So the start fixes the sidelobe capture (section 2's cause, shown noiseless and at s₁ 10). But a
start taken from one baseline per antenna is too noisy at low SNR for a step that does not converge.

### Next (needs the owner's OK; not run)

An amendment would take the start offsets from **all** baselines, not the refant's alone. That is
a phase-only solve at zero delay before Sd (the issue's candidate 1), with #533's least-squares
Sp step (`solver_step: least_squares`, merged), which converges on noisy data. Its SNR is the full
s₁, about √31 better. The re-cut would use fresh seeds 551-553 and this section 4's rule unchanged.
#534's least-squares Sd step is independent of this, and its re-cut can stack on whichever start
passes.

## 6. Amendment 1 (2026-12-15 18:44 UTC, owner's OK on the decision card; frozen before its code)

Gijs chose "Yes, re-cut on seeds 551-553" to: "Re-cut #535 with the start offsets taken from all
baselines?".

- **Option:** a third value of the Sd key, `start: phase`. Before Sd, a phase-only solve over all
  baselines runs: Sp's QuartiCal kernel with #533's least-squares step (`calmode p_ls`), the same
  solint, freqint inf, refant, solver settings and rows. Its phases (zero where it flags a solution)
  are the start offsets. Sd then solves against the model corrupted by those phases, from zero
  delay and zero offset. The returned gains are the product, the offsets the sum, and the delays
  Sd's. That is the same as starting Sd's offsets at the phase solve's, with every other Sd rule
  unchanged. `start: offset` (section 3) stays as it is.
- **Cut:** section 4 unchanged except for the arms and seeds. The arms are **D** (as now) and
  **P** (`start: phase`). The seeds are **551, 552 and 553**, and the noiseless cases (±30° and ±180°,
  constant gains) use seed 551. The script is `sim535.py` with `ARMS` and `SEEDS` set by an
  `--amendment 1` switch. Section 4's rule is applied to P as written for Z, including the post hoc
  scorer fix of section 5.
- If it passes, the batch-list row is `sd-start-phase` (`start: phase`).

## 7. Amendment 1 result (2026-12-15, cloud): pass

Run: `python research/results/sd-start-535/sim535.py OUT SEED --amendment 1` for 551, 552 and
553, then `score --amendment 1`, at branch `sd-start-535` 5195ebcf (extension built from
30d30b13's Rust; the amendment changes Python only). Outputs: `research/results/sd-start-535/`
`sd-551.json` … `sd-553.json` and `score-amendment1.json`. In the outputs, arm Z is `start: phase`.

| spread | s1 | phase p95 D / P | delay p95 D / P | captured D / P |
| --- | --- | --- | --- | --- |
| ±30 | 2 | 37.0-39.8 / 33.3-36.3 | 0.30-0.32 / 0.29-0.31 | 0 / 0 |
| ±30 | 10 | 5.06-5.49 / 5.06-5.50 | 0.036-0.038 / 0.036-0.038 | 0 / 0 |
| ±90 | 2 | 69.3-74.2 / 33.1-36.8 | 0.37-0.43 / 0.29-0.32 | 0 / 0 |
| ±90 | 10 | 5.86-5.95 / 5.15-5.37 | 0.039-0.040 / 0.036-0.038 | 0 / 0 |
| ±180 | 2 | 168.9-171.9 / 34.2-35.8 | 0.62-0.72 / 0.30-0.31 | 0 / 0 |
| ±180 | 10 | 23.5-133.9 / 5.29-5.48 | 0.13-1.41 / 0.037-0.039 | 0 / 0 |
| noiseless ±30 | | 0 / 0 | 0 / 0 | 0 / 0 |
| noiseless ±180 | | 103.8 / 0 | 1.671 / 0 | 49 / 0 |

- Noiseless ±180°: P matches the truth to 9.1e-6°, with nothing captured. D captures 49
  antenna-hand-bins at 1.671 ns. At ±30°, D and P agree to 5.5e-6°.
- Noisy cases: the worst P/D ratios are 1.002 (phase) and 1.001 (delay), both at ±30° s1 10, where
  both starts are already in the truth's basin. The best ratio at ±180° is 0.028 (delay). P's
  captured count is never above D's.
- Iterations: both arms stop at 50 with noise, because QuartiCal's Sd step does not meet its stop
  test (#534). That is unchanged by the start.

By section 4's rule: **pass**. The cause found in section 5 (a start from one baseline per antenna
is too noisy at low SNR) is gone: at ±30° s1 2, P's phase p95 is 0.84-0.91 × D's, where Z's was
1.48-1.83 ×.

**Batch list.** The option sets `selfcal.terms`, as `sp-phase-least-squares` (#533) does, so the
two cannot wait together (batch-list.md). The row waits for that option's reading, and will read:
`id: sd-start-phase`, `stage: selfcal`, `set: {selfcal.terms: [{type: Sd, start: phase}, ...]}`
with the configuration's other terms unchanged.

Unmeasured on real data. How often selfcal meets offsets beyond ±90° after crosscal is not known
(section 3), so no default change is proposed. #534's least-squares Sd step can now be re-cut on
this start. The ±180° cases of #534's cut measured the start, and this amendment removes that.
