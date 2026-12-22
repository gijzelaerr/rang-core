# Per-antenna detection of scan-long antenna-local RFI (issue #186): proposal and frozen rule

2026-12-15. Status: **stage 0 passed on the synthetic cut, 2026-12-15 (section 6); real data not measured.** Proposed and frozen before the code: this commit is the first on branch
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

## 6. Measured on the cut (2026-12-15, after the rule): pass

`python sim186.py OUT SEED LEVEL` for each seed and level, then `python sim186.py OUT` to pool, in
the cloud container (4 cores), branch `antenna-outliers-186` on main ddd7f216. Archive:
`research/results/antenna-outliers-186/` (`sim186.py`, `run-*.json`, `score.json`, and
`strategy.yaml`, the shipped strategy with the task inserted).

Recall pooled over seeds 186, 187 and 188 (wide and narrow are the targets; the rest are recorded):

| | T @ 10 σ_b | T+A @ 10 σ_b | T @ 2 σ_b | T+A @ 2 σ_b |
| --- | ---: | ---: | ---: | ---: |
| wide (20-80 channels, every dump) | 0.714 | **0.990** | 0.005 | **0.958** |
| narrow (1-8 channels, every dump) | 0.997 | 0.999 | 0.632 | **1.000** |
| R10 / R2 (wide and narrow together) | 0.731 | **0.990** | 0.044 | **0.961** |
| burst (2-16 dumps; recorded) | 0.748 | 0.748 | 0.006 | 0.006 |
| carriers, every baseline (recorded) | 0.997 | 0.997 | 0.576 | 0.576 |
| single baseline (recorded) | 1.000 | 1.000 | 0.862 | 0.862 |
| clean cells flagged | 0.0354 | 0.0354 | 0.00001 | 0.00001 |

**Verdict by section 3: pass.** C = 0: T+A flags not one clean cell that T leaves, in any seed or
level. R10 rises by 0.259 (the rule asks for 0.05) and R2 by 0.917 (the rule asks for 0.10). The
task adds about 2 % to the strategy's wall time (785 s against 771 s over the six runs, with
122-138 s per run).

**Post hoc, dated 2026-12-15.**

- Clarification of the clean-cell term. The carriers are on every baseline, so "on no event's
  baselines" would leave no clean cell. The script leaves out the carriers' channels (±3), but not
  their baselines. The baselines of the antenna and single-baseline events are left out.
- T's 3.5 % of clean cells flagged at 10 σ_b comes from seed 186 (8.4 %; 1.8 % and 0.03 % for 187
  and 188). It is the same in both arms, so it does not enter C. It is the shipped strategy's
  reaction to that seed's bright carriers (its flag-all-time and flag-all-frequency fractions),
  not this task's.
- The task, as designed, does not find bursts: they are not scan-long, so the time median does
  not move.
- The first run of the script was stopped by the container after seed 186. The script was then
  split into one run per seed and level, and every seed was run again. Seed 186 gave the same
  counts both times.

The pass sends section 4 (E2-N target scans) to a host. Batch-list row: `antenna-outliers`.

## Batch run 2026-12-22 (nash, eso137-l): not measurable there

Run with the entry's own strategy (`firstpass-avg8.yaml`) plus the task, by absolute path (the row's repository path is not found from an arm). The task ran and added 0 cells: the input carries the flags of an earlier run of the same strategy (64.4 % flagged). Section 4's rule could not be read; the row stays on the list for a set with received flags. Archive: [research/results/batch/2026-12-22/README.md](results/batch/2026-12-22/README.md).
