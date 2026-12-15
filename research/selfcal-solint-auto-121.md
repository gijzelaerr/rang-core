# Selfcal solution interval from the antenna SNR (issue #121): proposal and frozen rule

2026-12-15. Status: **measured on the cut 2026-12-15: fail (section 6).** Proposed and frozen before the code: this commit is the first on branch
`selfcal-solint-auto-121`. Changes after this commit are dated and labelled post hoc.

## 1. Hypothesis

Selfcal intervals are fixed per round by hand (`selfcal.terms[].solint`, CARACal's timeslots). On
C5's truths the T2 phase gate was missed (p95 9-17° against 1.5-3°; research/c5b-selfcal-masks.md).
An interval that is too short leaves noise in the gains, and one that is too long smears gain
changes. ALMA's rule of thumb (Memo 620, arXiv 2207.05591, and its auto-selfcal) picks the
shortest interval whose antenna-based SNR reaches a target: about 3 for phase and about 10 for
amplitude. That SNR can be predicted from the model and the weights before solving, so the choice
costs one sampled read.

## 2. Option

`solint: auto` on Sp and Sa terms (Sd, complex and CASA terms refuse it), with an optional term key
`auto_snr` (default 3 for Sp, 10 for Sa). Off by default, because every term keeps its own solint
unless it says `auto`.

The rule, per term and field, before the solve:

1. Sample up to 64 integrations of the field, evenly over its time-ordered unique times.
2. For each sampled integration, antenna a and hand h (XX/RR, YY/LL): P[a, h] = Σ w |M|² over a's
   unflagged cross baselines and the channels of one frequency solution bin. With `freqint: inf`
   that is every channel; with N channels per bin it is the sum over all channels × N / nchan.
3. p = the median over (a, h), taken over the antennas with P > 0, of the median over the sampled
   integrations of P[a, h]. The predicted antenna SNR of an interval of n integrations is √(n p).
4. The interval is the smallest n in 1, 2, 4, 8, ... with √(n p) ≥ `auto_snr`. When that n is at
   least the longest scan's number of integrations, or p is 0, the interval is `inf` (the scan).

The choice, p and the predicted SNR are written to the solution's settings, and so to the round's
record in the run report.

## 3. Cut and frozen rule (stage 0, synthetic, cloud)

Script: `research/results/selfcal-solint-auto-121/sim121.py`. Data: C5's `c5pa` MS
(`examples/c5_selfcal_sim.py c5pa`; 32 antennas, 64 channels, seven target scans of 16
integrations), field 3. MODEL_TRUE is the model, and DATA is rewritten as
V = g_p(t) M g_q(t)^H + n with new truths:

- gains per integration: the phase is a random walk with a step of δ per integration (seed 121)
  from a uniform start; the log amplitude is a random walk from 0 with a step of δ/10 (δ in
  radians: 0.087 % per integration at δ = 0.5°, 0.52 % at 3°). Both are Gaussian steps,
  independent per antenna and hand.
- noise n: complex Gaussian with σ set so that the predicted per-integration median antenna SNR
  √p₁ (section 2's rule, unit-weight scale) is s₁. WEIGHT_SPECTRUM = 1/σ².
- cases: s₁ in {10, 2, 0.5} × δ in {0.5°, 3°}, six cases.

Arms per case, for Sp (solved on DATA against MODEL_TRUE, `freqint: inf`, refant 0) and for Sa
(the same): `auto`, and fixed n = 1, 2, 4, 8 and `inf` (16).

Score: per integration, the gauge-free baseline products of the solved gains of the integration's
bin against the true gains of that integration (C5's `prod_stats`). For Sp, the phase error p95
over products and integrations. For Sa, the amplitude error p95 (|ratio| − 1).

Per case and term, B is the best fixed arm (smallest p95).

- **pass:** in every case, auto's p95 is at most 1.25 × B for Sp and for Sa;
- **fail:** in any case, auto's p95 is above 1.5 × B;
- otherwise **no difference that matters**.

Recorded, no rule: the fixed-8 arm (C5's and CARACal's interval) against auto, the chosen n, and
the predicted SNR against the measured one.

A pass sends section 4 to a host. A fail or a null closes the proposal with this note, and the
option stays only if the coordinator wants it.

## 4. Real-data stage (not run here)

C5's loops on its truths (`check_c5.py loop`, L-pa with `solint: auto` on both rounds) against the
frozen T2 table, and E2-N's selfcal against fixed intervals, read by the final image's residual
robust rms. A default change needs the owner.

## 5. Claim at the batch run

The merge makes no claim. A batch-list row `selfcal-solint-auto` sets `solint: auto` on the batch
set's Sp and Sa terms, read by section 4's image rule.


## 6. Measured on the cut (2026-12-15, after the rule): fail

`python sim121.py OUT` in the cloud container, branch `selfcal-solint-auto-121` on main b9612fc8,
seed 121. Archive: `research/results/selfcal-solint-auto-121/` (`sim121.py`, `score.json`). The
unit-weight power p₁ is 750.4. In every case the predicted SNR at the chosen interval
matches the rule: for example √(4 × 4.0) = 4.0 for Sp at s₁ 2.

p95 per integration against the true gains (Sp: phase of the products; Sa: |ratio| − 1). "Best" is
the best fixed arm of 1, 2, 4, 8 and inf.

| δ | s₁ | term | auto chose | auto | best fixed | fixed 8 | auto / best |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| 0.5° | 10 | Sp | 1 | 13.8° | 4.5° | 5.5° | **3.06** |
| 0.5° | 10 | Sa | 1 | 0.195 | 0.047 | 0.069 | **4.14** |
| 0.5° | 2 | Sp | 4 | 159.7° | 61.9° | 157.4° | **2.58** |
| 0.5° | 2 | Sa | inf | 0.256 | 0.256 | 0.351 | 1.00 |
| 0.5° | 0.5 | Sp | inf | 171.0° | 170.7° | 171.0° | 1.00 |
| 0.5° | 0.5 | Sa | inf | 1.148 | 1.148 | 1.569 | 1.00 |
| 3.0° | 10 | Sp | 1 | 14.6° | 9.9° | 11.1° | **1.47** |
| 3.0° | 10 | Sa | 1 | 0.200 | 0.055 | 0.071 | **3.67** |
| 3.0° | 2 | Sp | 4 | 160.4° | 159.9° | 159.9° | 1.00 |
| 3.0° | 2 | Sa | inf | 0.246 | 0.246 | 0.357 | 1.00 |
| 3.0° | 0.5 | Sp | inf | 170.8° | 170.6° | 170.7° | 1.00 |
| 3.0° | 0.5 | Sa | inf | 1.116 | 1.116 | 1.469 | 1.00 |

**Verdict by section 3: fail.** The worst ratio is 4.14 (the rule allows 1.25,
and above 1.5 is a fail).

**Reading (post hoc).**

- The SNR floor picks the shortest interval that is good enough, and not the one with the smallest
  error. At s₁ 10 it chooses one integration for both terms. When the gains drift slowly, longer
  intervals keep halving the noise for longer (the best arm is inf at δ 0.5°, and 4 integrations
  for Sp at δ 3°). So auto is 1.5 to 4.1 times the best, and worse than C5's fixed 8.
- At s₁ 2 and 0.5, Sa's auto matches the best arm (inf) in every case, because the SNR floor of 10
  forces the longest interval.
- Sp at s₁ 2 and 0.5 is dominated by a convergence problem, not by the interval. From phases
  spread over ±180°, Sp's phase-only solve stops at its 50 iterations with converged fraction 0
  (`sp_iterations.py` and `.log`). Sa converges in 15 to 19 iterations on the same data. With
  phases referred to the first integration, Sp's median falls from 21.2° to 5.0°. This is filed as
  issue #533, so Sp's low-SNR rows here measure that problem as much as the interval.
- A rule that minimises error needs the gains' variation as well as the noise. One way: solve at a
  few intervals and pick the one where the change between neighbouring solutions stops falling
  faster than the noise, as ALMA's auto-selfcal does by stepping down from inf and checking the
  image. That is a new proposal, not this one.

By section 3, the fail closes the proposal at stage 0, and no host stage is asked for. The code
(`solint: auto`, off unless a term asks for it) is on the branch in its own commit, so the
coordinator can merge the note and archive without it. No batch-list row is added.
