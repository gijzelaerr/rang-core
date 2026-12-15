# Per-antenna detection of scan-long antenna-local RFI (issue #186): proposal and frozen rule

2026-12-15. Proposed and frozen before the code: this commit is the first on branch
`antenna-outliers-186`. Changes after this commit are dated and labelled post hoc.

## 1. Hypothesis

Every learned flagger missed scan-long antenna-local RFI (F3 recall 0.024 against the port's 0.907,
research/f3-flagger.md). The post hoc reading there: F1's antenna-local events are 178-322 channels
wide on every dump of a scan, on the 52 baselines of one antenna, so a running median over time or
frequency on one baseline cannot see them. The Tricolour port finds most of them because 10 σ_b is
bright on one baseline. Fainter or wider events should still stand out when one antenna's
baselines are compared with the array's: the antenna's baselines all rise together, and nothing
else does that. Ravi 2026 (arXiv:2611.01308) makes the same argument.

## 2. Task

A strategy task `antenna_outliers` (code 7 in the step table) in the Rust flagging core. It acts on
the strategy's window (one product per baseline, time and channel; the polarised intensity in the
`polarisation` strategy) with the flags at that step:

1. s[b, c]: the median over the unflagged dumps of |w[b, t, c]|, for each cross baseline b and
   channel c with at least 3 unflagged dumps.
2. r[b, c] = s[b, c] / (the median of s[b, ·] over b's channels), so that baselines with more
   sky or noise compare on the same scale.
3. z[b, c] = (r[b, c] − median_b r[·, c]) / (1.4826 MAD_b r[·, c]) for each channel with at least 6
   baselines and a MAD above 0.
4. Z[a, c]: the median of z[b, c] over antenna a's cross baselines, with at least `min_baselines`
   of them (default 3).
5. Where Z[a, c] > `nsigma` (default 5), every dump of every baseline of antenna a is flagged at
   channel c, and at `freq_extend` channels either side (default 0). The new flags are OR-ed in.

Autocorrelations are not used (DL2's MSs have none; a later step may add them). The task runs only
when a strategy lists it, so no shipped strategy and no default changes.

## 3. Cut and frozen rule (stage 0, synthetic, cloud)

Script: `research/results/antenna-outliers-186/sim186.py`, through `rang.core_flag.flag_rows` on
in-memory arrays, with no static masks. Three seeds (186, 187, 188), each:

- 64 antennas, 2016 cross baselines and no autocorrelations, 120 dumps, 512 channels from 1300 to
  1400 MHz, linear feeds (XX XY YX YY). An unpolarised 5 Jy point source at the phase centre, plus
  complex Gaussian noise σ_b = 1 Jy per correlation.
- Antenna-local events, on all of one antenna's baselines, in XX only, as complex Gaussian power of
  amplitude A σ_b:
  - **wide**: 2 events, 20-80 channels, every dump;
  - **narrow**: 2 events, 1-8 channels, every dump;
  - **burst** (recorded only): 1 event, 1-8 channels, a run of 2-16 dumps.
- Each event is drawn at two levels, A = 10 (F1's level) and A = 2, in separate data sets of the same
  seed.
- Controls, recorded and not targeted: 2 narrowband carriers on every baseline (1-4 channels, every
  dump, A = 10), and 2 single-baseline events (1-8 channels, every dump, A = 10).

Arms: **T**, the shipped `tricolour-default.yaml`, and **T+A**, the same with `antenna_outliers` at its
defaults inserted before `flag_autos`.

Terms, pooled over seeds:

- R10 and R2: recall of the wide and narrow event cells (the antenna's baselines, the event's
  channels and dumps) at A = 10 and A = 2.
- C: the share of clean cells flagged. Clean cells are on no event's baselines and more than 3
  channels from any event's channels. The term is the T+A share minus the T share.
- Recorded: recall of bursts and controls, and the wall time of the task.

T+A **passes** when C ≤ 0.002 and either R10 ≥ T's R10 + 0.05 or R2 ≥ T's R2 + 0.10. It **fails**
when C > 0.01. Otherwise the result is **no difference that matters**.

A pass sends the real-data stage, section 4, to a host. A null or fail closes the proposal with this
note.

## 4. Real-data stage (not run here)

On E2-N's target scans (nash), T against T+A: the flag occupancy per antenna, the data kept, and the
target image's residual robust rms (Briggs −0.5) with each arm's flags. The option is **better** if
the rms is lower by at least 1 % at no more than 2 % extra data flagged. A default change needs the
owner.

## 5. Claim at the batch run

The merge makes no claim. A batch-list row `antenna-outliers` runs the shipped strategy with the task
inserted before `flag_autos`, read with section 4's rule.
