<!-- SPDX-License-Identifier: MIT -->
# A smooth bandpass option across RFI gaps and noisy channels (issue #91)

Status: **measured 2026-12-15, outcome 2** (neither kind passes at both
noise levels; not merged). Proposal frozen 2026-12-15 (5fbdceba) before any
code or measurement of this task. Results go under "Measured result"; nothing above it changes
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
2. (2026-12-15, post hoc, labelled.) The first run's gauge removal used the
   wrong sign of the delay model (errors of about 20, meaningless); fixed
   in `meas91.py` (`exp(+2πiτν)`) and run again. No setting changed. The
   smoother moved from `rang.cal_bandpass` to `smooth91.py` here after the
   reading (outcome 2: not merged); the numbers are identical.

## Measured result

2026-12-15, cloud container (`meas.json`). 64 antennas × 256 channels × 2
hands; 9.7 % of the channels flagged (RFI-mask channels plus one 12-channel
run per antenna and hand), 3,194 interior gap channels.

| σ | Arm | median error | p95 | gap p95 | S1 | S2 | S3 |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| 0.05 | per channel | 0.0414 | 0.0862 | – | | | |
| 0.05 | fillgaps 70 | 0.0414 | 0.0862 | 0.1201 | | | |
| 0.05 | poly 12 | 0.0392 | 0.1067 | 0.1038 | fail | fail | pass |
| 0.05 | median 5 | 0.0320 | 0.0861 | 0.1926 | fail | pass | fail |
| 0.2 | per channel | 0.1648 | 0.3438 | – | | | |
| 0.2 | fillgaps 70 | 0.1648 | 0.3438 | 0.3079 | | | |
| 0.2 | poly 12 | 0.0507 | 0.1389 | 0.1540 | pass | pass | pass |
| 0.2 | median 5 | 0.1007 | 0.2225 | 0.2858 | pass | pass | pass |

**Reading (frozen rule): outcome 2.** Neither kind passes at both noise
levels, so the option is not merged; the smoother stays as research code
(`smooth91.py`).

- **poly** wins at SNR 5 per channel (median error 0.165 → 0.051, gaps
  0.31 → 0.15), but at SNR 20 it reaches a floor near 0.04 set by what a
  degree-12 polynomial cannot follow (the 1-4 % ripple and the band-edge
  roll-off): median 0.039 against 0.041 and a worse p95 (0.107 against
  0.086).
- **median** (5 channels) lowers the median error at both levels but fills
  the RFI blocks worse than linear `fillgaps` at SNR 20 (0.19 against 0.12),
  since its smoothed neighbours at a block's edge carry the noise of a
  few channels each.

What this says for a next attempt (not part of the rule): a smoother whose
degrees of freedom follow the SNR, e.g. a noise-weighted spline with a
smoothing factor from the per-channel error, would keep poly's gain at low
SNR without its floor at high SNR; and the target-level read the issue asks
for decides whether B noise at SNR 20 matters at all.
