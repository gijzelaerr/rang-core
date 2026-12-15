# Selfcal truth-gate miss: model absorption against model incompleteness (issue #124)

2026-12-15, cloud. Proposal and frozen rule, committed before the harness and before any arm was
run. This is research only. It adds no option and changes no default.

## 1. What is known

- C5 ([c5-selfcal.md](c5-selfcal.md) section 7), C5b ([c5b-selfcal-masks.md](c5b-selfcal-masks.md))
  and the arms note ([selfcal-arms.md](selfcal-arms.md)) found the following. The loop's phase p95
  misses T2 by about 10 times. The solve is at the noise bound on a perfect model (T1). The loop's
  model is wrong on long baselines (MODEL_DATA against MODEL_TRUE: 5.7 % below 500 m, 28 % beyond
  6 km).
- C5 section 7 also ran one post-hoc diagnostic on c5pa, round 2. A model imaged from DATA corrected
  by the *true* gains, with the frozen imaging arguments, gave Sa inside every T2 row. That
  separates "a CLEAN model of this depth" from "a CLEAN model of corrupted data", but on one case
  and one round, with no arm for depth or baseline cuts.
- No arm has yet split the miss into its parts in one protocol (#124): the noise of the solution
  interval, the model's incompleteness (what a CLEAN of this depth leaves out), and absorption (gain
  errors CLEANed into the model).

## 2. Arms

Everything is done at the loop's **first round**, where the imaged data carry the whole gain error,
with C5's imaging arguments (`image` in `examples/check_c5.py`: 2048², 2″, Briggs 0, niter 100000,
auto-threshold 3, wgridder accuracy 1e-4, no mask). Each arm is a model in MODEL_DATA, and two terms
are solved against it on DATA: **Sp** and **Sa**, both at solint 8 (C5's `pa` loop). The arms are:

| arm | model | solve |
| --- | --- | --- |
| **T** | MODEL_TRUE (the sky) | as the loop |
| **U** | gemclean of DATA, predicted (the loop's round-1 model) | as the loop |
| **X** | gemclean of DATA corrected by the true gains (S_p⁻¹ V S_q⁻ᴴ per row and channel), same arguments, predicted | as the loop |
| **C** | U's model | `minuvw_m: 1000` (baselines shorter than 1 km left out) |
| **D** | gemclean of DATA with auto-threshold 1 (deeper), predicted | as the loop |

T is the noise part of the solution interval. X has U's depth and imaging but no corrupted data, so
X − T is incompleteness and U − X is absorption. C and D are the issue's two candidate remedies.

The prediction is `rang.core_model.write_model_data` with the stage's settings (accuracy 1e-4,
single precision, w-gridding). The stage keeps its model in memory rather than in MODEL_DATA, which
is the same prediction. Cases: c5pa, c5pa-held and c5pa-held2 (C5's and C5b's phase-and-amplitude
truth; `examples/c5_selfcal_sim.py`).

## 3. Scores

- The primary score is the **Sa phase p95** of the gain products against truth, from
  `examples/check_c5.py` `prod_stats`. The phase medians, the Sp phase scores and the Sa amplitude
  scores are reported beside it. Sa is primary because the Sp kernel does not meet its stop test on
  noisy data (#533), which would mix a solver effect into the split.
- The model error is the relative rms of MODEL_DATA − MODEL_TRUE (XX) in C5's baseline bins (below
  0.5, 0.5-1, 1-2, 2-4, 4-6 and above 6 km), reported for U, X and D.

## 4. Frozen rule

Per case, with p95(arm) the primary score: the miss is m = p95(U) − p95(T), and the absorption share
is a = (p95(U) − p95(X)) / m.

- **Absorption dominates** if a ≥ 0.67 in every case. **Incompleteness dominates** if a ≤ 0.33 in
  every case. Otherwise **mixed**. If m ≤ 0.1° in any case, that case reads "no miss to split".
- For C and D, the ratio is p95(arm) / p95(U). The arm **helps** if the ratio is ≤ 0.8 in every
  case, **hurts** if it is ≥ 1.2 in any case, and is **null** otherwise.

**What the outcome picks** (the issue's "picks which of the quality entries can work"):

- Absorption dominates: work goes to keeping the corruption out of the model. Examples are CARACal's
  per-round CLEAN cut-offs, joint gain-and-image solving, and longer first intervals (arms note
  `r`). Deeper or more complete models are not worked first.
- Incompleteness dominates: work goes to model depth and completeness (multiscale, deeper CLEAN,
  external sky models).
- Mixed: both, in the order of the two shares.

## 5. Not claimed

This is a diagnostic on synthetic data. It makes no novelty or performance claim, and no default
changes.

## 6. Result (2026-12-15, cloud): absorption dominates; C and D null

Run: `python research/results/selfcal-absorption-124/arms124.py OUT CASE` for each case, then
`score`, on the cloud container at main `c0bf056a` plus this note (outputs `arms-c5pa*.json`,
`score.json` in that directory). Sa phase p95 (deg) of the gain products against truth:

| case | T | U | X | C | D | miss m | absorption share a | C / U | D / U |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| c5pa | 0.057 | 16.51 | 0.082 | 16.27 | 17.65 | 16.46 | 0.998 | 0.985 | 1.069 |
| c5pa-held | 0.053 | 14.88 | 0.088 | 14.76 | 16.57 | 14.83 | 0.998 | 0.992 | 1.113 |
| c5pa-held2 | 0.059 | 14.87 | 0.125 | 15.04 | 15.92 | 14.81 | 0.996 | 1.012 | 1.071 |

Model error (relative rms of MODEL_DATA − MODEL_TRUE, XX) per baseline bin: U 14-34 %, rising with
baseline length (0.15-0.17 below 500 m, 0.31-0.34 beyond 6 km); D the same within 2 points; X 0.2-4 %
(1.6 % below 500 m, 0.2-0.3 % at 0.5-4 km, 3.5-4 % beyond 6 km).

By section 4's rule: **absorption dominates** (a ≥ 0.996 in every case). **C null** (ratios
0.985-1.012). **D null** (1.07-1.11, worse but under the 1.2 bound).

What it shows:

- The same imaging (depth, weighting, no mask) on data free of the gain error gives a model within
  0.2-4 % of the sky, and Sa against it lands within 0.03-0.07° of the true-model floor. So the
  CLEAN's depth and incompleteness are not what misses T2 at round 1. The gain error that CLEAN
  turns into sky structure is.
- Cutting short baselines (C) does not help, because the absorbed error is on every baseline bin,
  not only the short ones. CLEANing deeper (D) makes it slightly worse: more of the corrupted flux
  goes into the model.
- This is round 1 only. Whether later rounds remove the absorbed structure is outside this protocol.
  C5's loop results say they do not, within its rounds.

Per section 4, the work this picks is keeping the corruption out of the model: per-round CLEAN
cut-offs (CARACal), joint gain-and-image solving, and longer first intervals. Deeper or more complete
models are not worked first.

Root cause, stated plainly: the round-1 model is made from data that carry the whole gain error, and
about 15-34 % of the model (relative rms) is that error. It is not known here which of the remedies
above removes it at what cost. Each needs its own frozen cut.
