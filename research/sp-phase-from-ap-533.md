# Sp phases from an amplitude-and-phase solve (issue #533): proposal and frozen rule

2026-12-15. Proposed and frozen before the code: this commit is the first on branch
`sp-convergence-533`. Changes after this commit are dated and labelled post hoc.

## 1. What was found

During #121 (research/selfcal-solint-auto-121.md section 6), Sp, the QuartiCal `phase` kernel
(`core/src/cal/diag.rs`, calmode p), behaved as follows. The data is c5pa's MS with new gains, one
solution per scan (16 integrations), and a per-integration antenna SNR s₁. Errors are of the
phase products against truth, median / p95, in degrees:

| starting phase spread | s₁ | Sp (50 iterations) | Sa, same data |
| --- | ---: | --- | --- |
| ±30° | 2 | 5.6 / 16.1, converged 0 % | 5.0 / 14.3, 15 iterations |
| ±90° | 2 | 10.8 / 29.5, converged 0 % | 5.1 / 15.0, 17 iterations |
| ±180° | 2 | 27.1 / 169.8, converged 0 % | 4.9 / 14.0, 19 iterations |
| ±30° to ±180° | 10 | 1.4 / 4.0-4.1, converged 0 % | 1.2 / 3.5, 11-13 iterations |
| ±30°, ±180° | noiseless | 0.7 / 2.3-2.4, 6 and 20 iterations | the same, 11 and 13 |

Halving every other update, as `diag_complex` does, makes Sp worse (15.5° median at ±90°). With
any noise the kernel never meets its stop test, so every Sp solve runs all its iterations. At low
SNR its error grows with the distance of the start from the solution.

## 2. Hypothesis and option

The phases of a `diag_complex` (Sa) solve, with the amplitudes set to 1, are a better Sp than the
`phase` kernel's on noisy data. They converge in 11-19 iterations, are insensitive to the starting
phases, and fit one amplitude per antenna and hand more than Sp does, which costs little at these
SNRs.

Option: an Sp term key `phase_from: ap`. The term is solved by the Sa kernel, and its gains are
divided by their amplitudes. Flags and referencing are as Sa's. It is off by default: an Sp term
without the key is solved as now, byte-identical.

## 3. Cut and frozen rule (synthetic, cloud)

Script: `research/results/sp-phase-from-ap-533/sim533.py`. It uses #121's simulation and score (copied
in, so that it runs on its own) on c5pa's MS, with seeds 533, 534 and 535. The cases are a starting phase spread of ±30°, ±90° and
±180° (each antenna's phase at the first integration scaled into that range) × s₁ 2 and 10, with
0.5° random-walk steps per integration and solint inf. That is 18 cases.

Arms: **D**, Sp as now, and **A**, Sp with `phase_from: ap`. Score: the phase products' median and
p95 against truth (#121's `score`), and the solver's iterations.

- **pass:** in every case, A's p95 is at most 1.05 × D's, and A's p95 is lower than D's by at least
  10 % in at least one case. A's median iterations over the cases are also at most D's.
- **fail:** in any case, A's p95 is above 1.10 × D's.
- otherwise **no difference that matters**.

## 4. Claim at the batch run

The merge makes no claim. A batch-list row `sp-phase-from-ap` sets `phase_from: ap` on the batch
set's Sp terms. It is read by the selfcal image's residual robust rms (better: at least 1 % lower
on one field and not more than 1 % higher on any) and by the selfcal wall time.

## 5. Result (2026-12-15, cloud): pass

Run with this branch's `phase_from` code: `sim533.py OUT 533|534|535` then `OUT score`;
`research/results/sp-phase-from-ap-533/run-*.json` and `score.json`. Phase error of the products
against truth in degrees, median / p95, averaged over the three seeds by hand from score.json
(per-seed rows there):

| start spread | s₁ | D (now) | A (`phase_from: ap`) | A p95 / D p95 |
|---|---|---|---|---|
| ±30° | 2 | 5.6 / 16.5 | 5.1 / 14.6 | 0.87-0.91 |
| ±30° | 10 | 1.4 / 4.1 | 1.2 / 3.6 | 0.87-0.89 |
| ±90° | 2 | 11.9 / 33.5 | 4.8 / 14.0 | 0.39-0.47 |
| ±90° | 10 | 1.3 / 4.0 | 1.2 / 3.5 | 0.86-0.89 |
| ±180° | 2 | 30.7 / 168.1 | 4.9 / 14.2 | 0.08-0.09 |
| ±180° | 10 | 1.5 / 4.8 | 1.2 / 3.5 | 0.66-0.86 |

Worst ratio 0.909 (at most 1.05 needed), best 0.081 (at most 0.90 needed in one case). Median
iterations D 50 (the cap, every case), A 14.5. By the rule this is a **pass**. A is better in every
case, also at small offsets and high SNR, because D never meets its stop test. The batch-list row
`sp-phase-from-ap` reads the claim of section 4. The default stays the phase kernel until then.
