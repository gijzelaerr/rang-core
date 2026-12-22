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

## 6. Root cause (post hoc, 2026-12-15)

Section 2 proposed an option without the cause of section 1's behaviour. The owner asked for the
cause. This section was written after section 5's result and changes the outcome.

**The phase kernel's step.** `elem_phase` and `par_elem_phase` (`core/src/cal/diag.rs`, QuartiCal's
`phase` kernel) do two things:

- They take the residual with the data rescaled to the model's amplitude, r = d·|v|/|d| − v.
- They divide each visibility's contribution by |rop|² (`absdivsq`).

With v = g_p rop* and |g| = 1, J^H r becomes Σ w sin(φ_d − φ_v) and J^H J becomes Σ w. So the
Gauss-Newton update is

  Δφ = Σ w sin(φ_d − φ_v) / Σ w.

Every visibility counts the same, whatever |v|. For a visibility of amplitude signal-to-noise ρ, the
mean of sin(φ_d − φ_v) is shrunk by a factor of about (√π/2)·ρ when ρ is small, but Σ w is not. So
each step covers about that fraction of the distance to the solution. On this cut, ρ per visibility
is about 0.05 (s₁ 2) to 0.2 (s₁ 10). Three things follow:

- the stop test is never met in 50 iterations;
- what is left after 50 iterations grows with the starting offset;
- halving the step (section 1) makes it worse.

Noiseless (ρ → ∞), the factor is 1, and the kernel converges in 6-20 iterations, as observed. The
fixed point is the same in expectation; only the rate is wrong. This is QuartiCal's behaviour, which
rang reproduces exactly (G2).

**Two experiments** (`exp-kernel.patch`, `sim533_experiments.py`, seeds 533-535 as section 3; mean
over seeds, median / p95 in degrees, iterations per seed):

| spread, s₁ | now (D) | raw residual only (R) | least squares (M) |
|---|---|---|---|
| ±30°, 2 | 5.6 / 16.5, 50 | 13.5 / 46.7, 50 | 5.0 / 14.6, 14 |
| ±90°, 2 | 11.9 / 33.5, 50 | 13.1 / 44.9, 50 | 4.8 / 13.9, 14-15 |
| ±180°, 2 | 30.7 / 168.1, 50 | 13.8 / 44.0, 50 | 4.8 / 14.1, 23-28 |
| ±30°, 10 | 1.4 / 4.1, 50 | 2.6 / 8.3, 46-50 | 1.2 / 3.6, 8 |
| ±90°, 10 | 1.3 / 4.0, 50 | 2.7 / 8.4, 49-50 | 1.2 / 3.5, 9-10 |
| ±180°, 10 | 1.5 / 4.8, 50 | 2.7 / 8.9, 22-50 | 1.2 / 3.5, 18-21 |

- **R** drops only the rescaling. The dependence on the start is gone, which isolates the
  mechanism. It is still slow and noisier, because the 1/|rop|² normalisation turns the step into an
  unweighted mean of Im(d/v), which amplifies the noise of faint-model visibilities.
- **M** also drops the normalisation, which gives the least-squares (maximum-likelihood, Gaussian
  noise) phase-only step: Δφ = Σ w Im(v*·r) / Σ w |v|². Its gradient is linear in d, so its mean is
  not shrunk. It converges in 8-28 iterations, does not depend on the start, and is at or slightly
  below the phases of the Sa solve (section 5's A) in every case.

**Consequence.** `phase_from: ap` (sections 2-5) is **withdrawn**. It passed its rule, but it works
around the kernel instead of fixing it, and it fits one amplitude per antenna and hand more than
needed. The code that comes after this section replaces it.

Delay kernels: `core/src/cal/delay.rs` (K, `delay`) and `delay_offset.rs` (Sd, `delay_and_offset`)
use the same rescaling. They are checked separately (section 8).

## 7. Option and frozen rule for the least-squares phase kernel

Frozen before its code. **Option:** the Sp term key `phase_solver: least_squares` uses step M
(residual d − v, no 1/|rop|² normalisation). Without the key (`quartical`, QuartiCal's step), Sp is
solved as now, byte-identical. Flags, referencing, the stop test and the iteration cap are
unchanged.

**Cut:** `sim533.py` with arms D (now) and L (`phase_solver: least_squares`), on **fresh seeds 536,
537 and 538**, so the cases are not the ones that suggested M. Otherwise the cases are section 3's
(18 cases). Also two noiseless cases (±30° and ±180°, seed 536), where both kernels reach a zero
residual.

- **pass:** in every case, L's p95 ≤ 1.05 × D's, and in at least one case it is ≤ 0.90 × D's. L's
  median iterations are ≤ D's. In the noiseless cases, L's and D's phase products differ by at most
  1e-3° (the same fixed point).
- **fail:** any case with L's p95 > 1.10 × D's, or a noiseless difference above 1e-3°.
- otherwise **no difference that matters**.

The batch-list row becomes `sp-phase-least-squares`, with section 4's claim. A default change waits
for that claim.

## 8. Result of section 7 (2026-12-15, cloud): fail, by the noiseless criterion

`sim533ls.py OUT 536|537|538` then `OUT score`; `ls-*.json`, `score-ls.json`. Fresh seeds, mean
over seeds, median / p95 in degrees:

| spread, s₁ | D (now) | L (least squares) | L p95 / D p95 | iterations D, L |
|---|---|---|---|---|
| ±30°, 2 | 5.7 / 16.8 | 4.8 / 14.1 | 0.82-0.88 | 50, 14-15 |
| ±90°, 2 | 13.3 / 36.7 | 4.8 / 13.9 | 0.36-0.42 | 50, 14-17 |
| ±180°, 2 | 38.9 / 163.3 | 4.7 / 13.8 | 0.08-0.09 | 50, 22-27 |
| ±30°, 10 | 1.4 / 4.1 | 1.2 / 3.6 | 0.87-0.89 | 50, 8 |
| ±90°, 10 | 1.4 / 4.1 | 1.2 / 3.6 | 0.89 | 50, 9-10 |
| ±180°, 10 | 1.6 / 5.1 | 1.2 / 3.6 | 0.57-0.82 | 50, 19-21 |

The noisy criteria pass: the worst ratio is 0.895 and the best 0.08, and the median iterations are
14.5 against 50. **The noiseless criterion fails.** The two arms' phase products differ by 0.045°
(±30°) and 0.033° (±180°), against 1e-3°. Both arms score the same against truth (0.76 / 2.40 and
0.75 / 2.38). By the rule, the outcome is **fail**.

**Why the criterion failed (post hoc).** Section 7 assumed that noiseless, both kernels reach a zero
residual. They cannot. The gains drift 0.5° per integration, and solint inf fits one phase to 16
integrations. The residual is then not zero, and the two steps weight it differently: QuartiCal's
weights every visibility equally, least squares by |v||d|. So their fixed points differ by a few
hundredths of a degree. The same holds with the truth amplitudes set to 1 (0.044° and 0.032°, a
check outside the rule), so it is the in-interval drift and not the amplitude errors. The criterion
was mis-specified. It is not changed here: a corrected one (for example, each arm's products
against the interval-mean truth, or a noiseless case with gains constant within the interval) and a
re-run on new seeds need the owner's or coordinator's agreement.

**A second finding (post hoc, the unit-test fixture).** On `tests/test_c5_selfcal.py`'s fixture
(6 antennas, 3 integrations per interval, per-visibility SNR about 0.28), one interval converges
slowly under least squares: about 400 iterations to 1e-7, while QuartiCal's step meets its stop test
in about 20. A NumPy model of both steps reproduces it exactly. The cause is the per-antenna
(Jacobi) form of the step. Each antenna's update ignores the others' (as QuartiCal's does), and on
that interval the true curvature Σ w Re(v*·d) has baselines below zero (down to −0.85 of Σ w |v|²),
so the problem is poorly conditioned. QuartiCal's step is shrunk on every interval, so it is slow
everywhere. Least squares is slow only on intervals this poorly conditioned, and there its answer is
uncertain anyway. This was not seen on the cut's 32 antennas (at most 28 iterations). A full
Gauss-Newton step (the N×N system per interval and hand) or a damped one would remove it, and is
not built.

No batch-list row is added and nothing is merged for #533 until this is settled.

## 9. Amendment 1 to section 7's rule (2026-12-15, approved by the owner before the re-run)

Section 8's noiseless criterion was mis-specified: with gains drifting inside the interval, the two
kernels have no common fixed point. The owner approved correcting it and re-running on fresh data
(Gijs, 12:36 UTC, "its ok"). The amended rule, frozen before the re-run:

- Noisy cases: as section 7 (18 cases), on **new seeds 539, 540 and 541**.
- Noiseless criterion: two noiseless cases (seed 539, ±30° and ±180°) **with the gains held
  constant over each interval** (no random walk, `DELTA_DEG` 0). The true gains then fit the data
  exactly, so both kernels must reach them. L's and D's phase products must differ by at most 1e-3°,
  and each arm's products must match the truth to 1e-3°.
- pass / fail / no difference that matters: as section 7, with this noiseless criterion.

Section 8's result stays as recorded: a fail under the original rule.

## 10. Result under amendment 1 (2026-12-15, cloud): pass

`sim533ls.py OUT 539|540|541` then `OUT score-amended`; `ls-539.json` to `ls-541.json`,
`score-ls-amended.json`. The noisy cases repeat section 8's picture: worst L/D p95 ratio 0.895,
best 0.084 (±180°, s₁ 2: D 170-175° against L 14.6-15.2°), median iterations 50 against 14.5.
Noiseless with interval-constant gains, the arms' products differ by at most 1.4e-6°, and each
arm matches the truth to 1.3e-6°. By the amended rule this is a **pass**.

Still open (section 8): the per-antenna step converges slowly on poorly conditioned intervals of
small arrays. The option stays off by default. The batch-list row `sp-phase-least-squares` reads
section 4's claim.

**Sd (post hoc, same session).** `delay_and_offset` (`core/src/cal/delay_offset.rs`, Sd) uses the
same rescaling and 1/|rop|² normalisation. On the same simulation (seed 539, solint inf, no delays
injected) it never converges with noise (50 iterations, converged 0 %). It gives p95 7.0° at ±30°
and s₁ 10, and 173° at ±180° and s₁ 10, where noiseless it gives 2.3° in 22-33 iterations. This
is filed as its own issue and is not fixed here.

## 11. The 6-antenna slow case explained (2026-12-15, post hoc)

`rates533.py` models the three steps in NumPy on the unit-test fixture (6 antennas, noise 5) and
compares each interval's observed rate with the spectral radius of the step's iteration matrix at
its fixed point. The matrix is I − D⁻¹H, with the referencing to antenna 0 included; H is the true
curvature (a Laplacian with edge weights Σ w Re(v*·d), or Σ cos(φ_d − φ_v) for QuartiCal's step)
and D is the step's own divisor. Predicted and observed rates agree in every interval (within 0.06):

| interval | QuartiCal: λ, iterations | least squares, per antenna: λ, iterations | full Gauss-Newton: λ, iterations |
|---|---|---|---|
| 0 | +0.891, 107 | −0.776, 55 | +0.734, 45 |
| 1 | +0.745, 41 | **−0.976, 642** | −0.647, 37 |
| 2 | +0.756, 52 | −0.594, 26 | −0.328, 13 |
| 3 | +0.760, 52 | −0.728, 43 | −0.440, 17 |

(λ is the leading eigenvalue; iterations are to a 1e-7 change.)

- **QuartiCal's slowness is a positive eigenvalue**, a step that is too short (section 6's shrink).
- **The per-antenna least-squares slowness is a negative eigenvalue**, an overshoot. Each antenna
  takes its full Gauss-Newton step as if the others stood still. All of them move at once, so the
  joint step overshoots, and in interval 1 it overshoots by almost a factor of 2 (λ −0.976). That
  is the known weakness of a simultaneous (Jacobi) per-antenna update. It is why QuartiCal's
  `diag_complex` halves every other update. The `phase` kernel does not halve, because its own step
  is already short.
- **Halving every other update** of the least-squares step (`halving533.py`) brings the four
  intervals to 48, 16, 16 and 15 iterations (from 55, 642, 26 and 43). A full Gauss-Newton step
  also fixes it, but needs an N×N solve per interval.

## 12. Amendment 2: the option halves every other update (frozen before the code)

Section 11 is the cause of the open case, so the option is changed to match: `phase_solver:
least_squares` takes the least-squares step of section 7 **and halves it on every other iteration,
as `diag_complex` does** (`loop_idx` even, the same rule). That changes the option, so the cut is
run again under amendment 1's rule on **new seeds 542, 543 and 544**, with the same noiseless
cases (seed 542). Added: the 6-antenna fixture at noise 5 must converge (converged fraction ≥ 0.99)
within the 50-iteration cap. The outcome replaces section 10's.

## 13. Result under amendment 2 (2026-12-15, cloud): pass

`sim533ls.py OUT 542|543|544` then `OUT score-amended2`; `ls-542.json` to `ls-544.json`,
`score-ls-amended2.json`. The worst L/D p95 ratio is 0.900 and the best 0.085 (±180°, s₁ 2: D
151-171° against L 13.1-14.7°). The median iterations are 18 against D's 50. Halving costs a few
iterations on 32 antennas, which section 10's run (14.5) did not have. Noiseless with constant
gains, the arms' products differ by at most 5.8e-6°. On the 6-antenna fixture at noise 5, L now
converges in 47 iterations with every gain converged, where QuartiCal's step stops at 50 with half
converged. By the amended rule this is a **pass**, and it replaces section 10's outcome. Section 8's
open case is closed by section 11.

**Rename (2026-12-15, after section 13, no change in behaviour).** The key `phase_solver` is renamed
`solver_step` (values `quartical`, `least_squares`), so that #534's Sd term can take the same key.
Sections 7-13 and the `ls-*.json` archives were produced under the old name; `sim533ls.py` now
passes the new one.

## Batch run 2026-12-22 (nash, eso137-l): null

First batch run, `main` 00030d25, the row fitted to the entry (`solver_step: least_squares` on its two Sp terms, schedule Sp, Sp, Sa at 60 s kept). Section 4's rule: the selfcal residual robust rms is +0.07 % against the defaults (17.889 against 17.877 µJy/beam), so **null**; selfcal 6,889 s against 6,661 s, on a shared host beside other jobs, not comparable. The runner reads the arm as changed (a compact peak 1.04 % off), not worse. The row leaves the list; the option stays off. Archive: [research/results/batch/2026-12-22/README.md](results/batch/2026-12-22/README.md).
