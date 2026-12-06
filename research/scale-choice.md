# Rang: the exact best scale in every sub-minor loop (`-multiscale-exact-scale`)

Status, 2026-12-06: **proposed; protocol frozen before the code.** Branch `scale-choice`.

## 1. What and why

GeMClean copies radler's `ActivateScales`: after a sub-minor loop at scale `s`, a scale stays
active only while its stored maximum times its bias is above `(1 − gain)` of `s`'s; an inactive
scale keeps a stale maximum and is not searched until the next major cycle. Stage 0 of
[speed-research-2.md](speed-research-2.md) (4a) replayed the trace of the ESO 137-006 image: in
**125 of 816** scale choices the scale picked was not the one with the largest `|peak · bias|`,
each time because the best scale was inactive, and searching exactly costs nothing (3,652
searches against 3,650 with the bound of N4).

Hypothesis: choosing the true best scale every time, which is what the algorithm states, changes
where the flux goes between scales. The known defect it could touch is the compact-source
over-estimate of multiscale (+16 µJy median on DF5-O's field, in WSClean 3.7 and GeMClean alike;
[multiscale-flux-fix.md](multiscale-flux-fix.md), null). No direction is predicted with
confidence: an inactive large scale that should have been picked leaves extended flux to scale 0,
and the reverse.

Option: `-multiscale-exact-scale` keeps every scale active (all are searched after every
sub-minor loop; the bound that makes this free comes later, only if the option wins). Default
unchanged; without the flag the same bytes.

Novelty: none claimed. It removes a heuristic of radler's; WSClean 3.7 is the reference arm.

## 2. Protocol (frozen)

The test bed, fields, argv, scorer and tolerances of
[multiscale-flux-fix.md](multiscale-flux-fix.md) sections 4-6, unchanged
(`research/results/multiscale-flux-fix-scripts`): field D (`D:/rang/outputs/u23-20261113-01/field`)
and the held-out field H (`msfix-20261116-01/fields/h-20261118`, the third seed pair), truth from
the simulation, RMS bounds 1.4753 µJy (D) and 1.4887 µJy (H) from WSClean 3.7's repeats.

Arms, one binary from this branch, `-j 4`, glacier, 4 shared slots:

- `gc-multiscale-64`: the test bed's default argv with `-multiscale-double` (reproduces the
  archived `gc-multiscale` within rounding; the control that the test bed still reads the same);
- `gc-multiscale`: today's default (f32 minor loop);
- `gc-exact`: `gc-multiscale` with `-multiscale-exact-scale`.

**Rule.** `gc-exact` against `gc-multiscale` of this binary, on D and on H:

- **Fix:** it passes the five clauses of multiscale-flux-fix section 6 on both fields (A1, A2,
  residual within the bound, margin 0.9, median point offset at most half the default's).
- **Better, not a fix:** on both fields the median point offset falls by at least 25 % of the
  default's and the worst A1 ratio does not rise, with the inner RMS within the bound. Then one
  full-size image of ESO 137-006 with and without the flag (settings of speed-research-2 4c) must
  hold the image rule there (ring rms and peak / rms within 2 %, deepest negative not deeper by
  more than 1σ) before any default is proposed to the owner.
- **Null:** anything else. The flag is removed again unless it is at least as good on every
  recorded figure, in which case it stays as an option with the numbers.

Reported, not gated: per-scale components and flux, sub-minor loops, searches, wall time, the
count of choices that differ from the heuristic's on the same residual.
