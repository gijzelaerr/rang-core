# Rang: the exact best scale in every sub-minor loop (`-multiscale-exact-scale`)

Status, 2026-12-06: **measured: null as frozen.** The exact choice lowers the compact-source
offset (−33 % on D, −19 % on H) and the residual rms (−1.7 %, −2.5 %) on both fields, but not by
the frozen 25 % on H, and the worst A1 ratio rises on both. By the rule the flag is removed
(code in `7b217bf0`, reverted on the branch). Branch `scale-choice`.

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

## 3. Measured (2026-12-06, glacier, 4 shared slots)

Binary of `3ce46990` (the same tree as `7b217bf0` before a rebase, + an index-only commit), runs in `D:/rang/outputs/20261206-scale-choice`,
measure files in `research/results/scale-choice/`, scored with the test bed's `decide.summary`.
The control reproduces the archive: `gc-multiscale-64` gives +16.0 µJy and 1.4447 µJy on D and
+18.1 µJy on H, the archived `gc-multiscale` figures.

| field | arm | A1 failures | worst A1 ratio | median point ΔS, µJy | inner rms, µJy | wall, s |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| D | gc-multiscale-64 | p23 | 1.03 | +16.0 | 1.4447 | 139 |
| D | gc-multiscale (f32) | p16, p26 | 1.01 | +17.8 | 1.4448 | 108 |
| D | gc-exact | p23, p26 | 1.02 | +12.0 | 1.4207 | 126 |
| H | gc-multiscale-64 | – | 0.71 | +18.1 | 1.4681 | 152 |
| H | gc-multiscale (f32) | – | 0.71 | +18.0 | 1.4669 | 117 |
| H | gc-exact | – | 0.79 | +14.6 | 1.4302 | 130 |

Model per scale 0, 24, 48, 96, 192 px, mJy. D: default 77.4, 24.5, 9.2, −13.2, 1.8; exact 82.6,
16.5, 4.0, −7.3, 3.8. H: default 106.2, 25.5, 15.9, −20.8, 1.9; exact 111.9, 15.8, 13.9, −18.2,
5.3. The exact choice moves flux from the 24 px scale to scale 0 and roughly halves the negative
flux at 96 px on D; scale 0 takes 23-25 % fewer components. A2 passes everywhere; total flux
ratios 0.9996-1.0004.

**By the rule.**

- *Fix:* no. D still fails A1 on two sources (worst ratio 1.02), and the offset is not halved
  (+12.0 against a limit of +8.9 on D; +14.6 against +9.0 on H).
- *Better:* no. The offset falls 33 % on D and 19 % on H (25 % needed on both), and the worst A1
  ratio rises on both (1.01 to 1.02, 0.71 to 0.79). The inner rms is within the bounds and lower
  than the default's on both fields (−1.7 %, −2.5 %).
- **Null.** The flag is not "at least as good on every recorded figure" (worst ratio; wall +12 to
  +17 % with every scale searched), so it is removed. ESO 137-006 was not run: the rule asks for it
  only after "better".

What it does show: radler's activation rule is not neutral. Leaving the best scale inactive puts
about 8 mJy more in the 24 px scale and costs 2 % in residual rms on these fields. One run per arm;
the f64 and f32 defaults differ by 1.8 µJy in the offset on D, which is the size of rounding-level
scatter here, so the −3.4 µJy on H is about two such steps. A follow-up would need repeats or more
fields before any claim; it is not proposed here.

## 4. For the coordinator

Branch `scale-choice` (on `mask-scales`): this note, six measure files, the index line; the
option's code is in `7b217bf0` and reverted in the next commit, so the merge adds no code. Runs in
`D:/rang/outputs/20261206-scale-choice` (can go after the merge).
