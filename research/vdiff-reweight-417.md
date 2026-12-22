# Re-weighting from time-differenced Stokes V (issue #417): proposal and frozen rule

2026-12-15. Proposed, then implemented behind an option. Frozen before the code (this commit comes
first on branch `vdiff-reweight-417`). Engineering of an existing off-by-default stage plus a
quality hypothesis; the claim is read at a batch run on real data, not here.

## 1. Hypothesis

`apply.reweight: stokes_v` (research/weights-48.md) estimates each block's noise from the variance
of V = (XY - YX)/2i. On real data, baselines under 150 m carry slowly varying V that is not noise:
sky, beam leakage or RFI residue. weights-48 section 8 found ratios of 1.97 and 1.68 there, and a 5 %
flux loss at Briggs -0.5 on the E2-N target, so the stage stayed off.

The difference of adjacent dumps of one baseline and channel, (V(t+1) - V(t))/sqrt(2), has the same
variance as V for white noise and cancels anything that changes slowly between dumps. Estimating
from it should keep the noise tracking of `stokes_v` and drop the short-baseline sky term.

## 2. Option

`apply.reweight.mode: stokes_v_diff`. It uses the same statistic, blocks, `minsamp`, `smooth` and
`fill` as `stokes_v`, and the per-correlation variance is 2 var(V) as for `stokes_v`.

- **Samples:** for each group (baseline and time block, as `stokes_v`), the rows are ordered by
  TIME. Each row after the first gives, per channel, (V(row) - V(previous row))/sqrt(2). A
  difference is valid when both samples are unflagged.
- **Single-dump groups:** a group with one row has no time difference, so it uses channel
  differences (V(c+1) - V(c))/sqrt(2) of that row, the issue's fallback for single-dump scans.
- The mode adds no key, so `stokes_v` and `residual` are byte-identical. The stage stays off by
  default.

## 3. Cut and frozen rule (simulations, read at the merge)

The cut uses weights-48's generator and measures (`research/results/weights-k-scripts/w48_sim.py`:
16 antennas, 3 scans of 8 s dumps, 256 channels, known sigma(p, q, nu)), run by a new script,
`research/results/vdiff-417/w417_sim.py`. It covers weights-48's cases clean, rfi, short and
baseline-excess, plus one new case:

- **vsky:** clean, plus a real V on the 10 shortest baselines (adjacent antennas 0-1 ... 9-10) of
  amplitude 3 sigma of that baseline and channel, varying as cos(2 pi t / 600 s + phi_bl), with phi
  random per baseline (seed `w417-vsky`). This is slowly varying V sky: over a 160 s scan it moves
  by at most 1.7 sigma, and by at most 0.25 sigma between dumps.

Measures as weights-48's T: the median of w sigma^2 over unflagged cells, and e(w) against the
block-ideal floor. In vsky they are also taken over the 10 sky baselines alone.

Rule for `stokes_v_diff` with `clipped` (the stage default):

- **pass:** weights-48's frozen T bounds on clean, rfi, short and baseline-excess:
  - clean: median in [0.98, 1.02], e <= floor + 0.003;
  - rfi: median in [0.98, 1.02], e <= floor + 0.005;
  - short: 0 unflagged cells at weight 0, e <= floor + 0.01;
  - baseline-excess: median in [0.98, 1.02], e <= floor + 0.003.

  On vsky, the median of w sigma^2 over the 10 sky baselines must be in [0.95, 1.05] (`stokes_v`
  is expected far below, about 1/(1 + 4.5) for a 3-sigma sinusoid).
- **recorded, no rule:** `stokes_v` on vsky; e on vsky.

Pass: the option merges, off by default, with a batch-list row. Fail: it does not merge, and the
result is recorded here.

## 4. Claim at the batch run (real data)

The real question is weights-48's A2 diagnostic: the ratio on baselines under 150 m and the
Briggs -0.5 flux on the E2-N target. That needs nash's E2-N MS and is left to the host and the
batch run. On the batch set, `stokes_v_diff` is **better** than `off` if the target's Briggs -0.5
V-image noise falls by at least 2 % and the median compact-source flux changes by at most 1 %.
Otherwise there is no default change.

## 5. Measured on the cut (2026-12-15, after the rule)

`python research/results/vdiff-417/w417_sim.py OUT`, cloud container, main d388432d plus this
branch, 16 s. Scores: `research/results/vdiff-417/score.json`. `clipped`, the stage defaults:

| Case | `stokes_v` median w sigma^2 | `stokes_v_diff` median | `stokes_v` e - floor | `stokes_v_diff` e - floor | `stokes_v_diff` |
| --- | --- | --- | --- | --- | --- |
| clean | 1.0026 | 0.9993 | 0.0016 | 0.0025 | pass |
| rfi | 1.0030 | 0.9992 | 0.0017 | 0.0026 | pass |
| short | 1.0019 | 0.9986 | 0.0021 | 0.0033 (0 cells at weight 0) | pass |
| baseline-excess | 1.0018 | 0.9989 | 0.0017 | 0.0025 | pass |
| vsky, the 10 sky baselines | **0.503** | **1.0012** | 0.0108 (all baselines) | 0.0025 | pass |

**Pass** by the rule. On vsky, `stokes_v` down-weights the sky baselines by half. The section 3
estimate of 1/(1 + 4.5) assumed a whole period per scan, but a 160 s scan sees about a quarter of
the 600 s period. `stokes_v_diff` stays within 0.12 % there. The price is efficiency: e rises by
about 0.001 above `stokes_v` on every case, because differencing correlates adjacent samples.
That is within every frozen bound.

What this does not show: that real short-baseline V on E2-N behaves like a slow sinusoid (weights-48
section 8 suggests so, but RFI residue may vary faster). Section 4's batch-run reading decides.

## Batch run 2026-12-22 (nash, eso137-l): null on dirty images; the pipeline does not see it there

The entry images with unit weights (`data.weights: uniform`), so only the apply summary differs from the defaults. Read on dirty images of each arm's MS with its own weights (Briggs -0.5, the target): V robust rms 19.09 → 18.03 µJy/beam (-5.6 %), but the median compact-source flux changes by 3.3 % (9 sources above 50σ in the dirty I image), above section 4's 1 %: **null**. The row stays on the list for a set with `as_is` weights. Archive: [research/results/batch/2026-12-22/README.md](results/batch/2026-12-22/README.md).
