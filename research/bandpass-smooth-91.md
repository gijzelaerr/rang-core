<!-- SPDX-License-Identifier: MIT -->
# A smooth bandpass option across RFI gaps and noisy channels (issue #91)

Status: **proposal, frozen 2026-12-15** before any code or measurement of
this task. Results go under "Measured result"; nothing above it changes
except by a dated, labelled amendment.

## 1. Question

rang's B is solved per channel (CASA `bandtype='B'`), and gaps are either
left flagged or bridged linearly by `fillgaps` (CASA's `fillChanGapArray`).
Per-channel B noise transfers to the target, and on UHF run D 727 channels
have no B solution (`uhf-3b-diag.md`). Does a smooth fit of B after the
per-channel solve, with gaps filled from the fit, bring B closer to the
truth?

## 2. Change

B term key `smooth` (absent by default, so configurations hash and run as
before), applied to each solution interval, antenna and hand after the
per-channel solve and after `fillgaps`:

- `smooth: poly`: Legendre polynomials in channel index (scaled to
  [−1, 1] over the unflagged span) fitted by least squares to the amplitude
  and to the unwrapped phase of the unflagged channels, degree
  `smooth_degree` (default 12) for both; as CASA's `BPOLY` (amplitude and
  phase polynomials), without its weighting.
- `smooth: median`: the amplitude and the unwrapped phase each replaced by
  the median of the unflagged channels within `smooth_window` channels
  (default 5, centred).

The smoothed value replaces every unflagged channel. A flagged channel
between the first and last unflagged channel of its row gets the fit's
value (`poly`) or the linear interpolation of its smoothed neighbours
(`median`) and is unflagged, recorded in the solution's `filled` mask as
`fillgaps` does. Channels outside that span stay flagged. A row with fewer
than `smooth_degree + 1` unflagged channels (`poly`) is left unsmoothed.

## 3. Rule (frozen)

**Solution-level measurement.** This measures the smoother on B itself, not
the whole chain: the truth bandpass of a held-out A1 full geometry
(`simtruth_ms generate full --seeds 20261911,20261912,20261913,20261914
--scans 1 --max-per-scan 1`: `truth.npz` `raw_bandpass`, 64 antennas, 256
channels of 3.34 MHz, two hands), times a per-antenna, per-hand random
complex constant and delay (|τ| ≤ 10 ns, the gauge a solve leaves), plus
complex Gaussian noise of standard deviation σ per channel relative to
|B|, for σ = 0.05 and σ = 0.2 (SNR 20 and 5 per channel), with
`default_rng(91)`. Gaps: each antenna's channels flagged where the same MS's
`rfi_mask.npz` `above_5sigma` is set in more than half of that antenna's
rows, plus one random 12-channel run per antenna and hand. The edge
roll-off stays in.

Arms: per-channel (none), `fillgaps: 70` (linear), `smooth: poly`
(degree 12), `smooth: median` (window 5). Error per channel: |B_arm / B_true
− 1| after removing, per antenna and hand, the least-squares complex
constant and delay of B_arm / B_true over the channels unflagged in the
per-channel arm (the same removal for every arm).

| Gate | Limit |
| --- | --- |
| S1 noise | median error on channels unflagged in the per-channel arm: smooth ≤ 0.7 × per-channel, at both σ |
| S2 bias | p95 error on those channels: smooth ≤ per-channel, at both σ |
| S3 gaps | p95 error on the interior gap channels: smooth ≤ `fillgaps` linear, at both σ |

A smooth kind passes if S1-S3 all pass. Outcomes: 1. a kind passes: it
merges off by default (absent key); a target-level read (image noise and
gain error on a truth simulation, then real data) comes before any default.
2. no kind passes: the option is not merged; the note records which gate
failed and why. The truth bandpass has 25-60 MHz ripple (7-18 channels per
period here), so a degree-12 polynomial is expected to miss it on S2: that
is part of the question, not a reason to tune the degree. The degree and
window are fixed here, not tuned on the data.

## Amendments

1. (2026-12-15, before any measurement.) `simtruth_ms generate` writes no
   `truth.npz` when `--scans` is given, so the truth bandpass is taken from
   `simtruth.jones` on the same design and seeds; B is drawn from the jones
   seed before any time-dependent draw, so it is the same quantity. The
   script checks the MS's channels equal the design's. Read while writing
   the script: the truth's amplitude ripple is 1-4 % with a 25-60 MHz
   period and the phase ripple 1-4° with a 15-40 MHz period (4.5-18
   channels).

## Measured result

(not yet run)
