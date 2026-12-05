# Proposal: self-calibration as one regularised problem (gains and image together)

Status: **proposed, 2026-11-11 (digest [2026-11-11](../digests/2026-11-11.md), rank 1);
DRAFT protocol added 2026-12-05 (last section), not frozen.
Nothing built or measured. Owner approval needed before any work.**

## Problem it targets (measured)

`rang-core selfcal` ports CARACal's loop: image, then solve, then apply, repeated
([c5-selfcal.md](../c5-selfcal.md)). Against simulated truth it fails C5's frozen
T2 gate on development and held-out cases: round-1 phase median 2.0-2.5° against
1.0°, p95 10-17° against 1.5-3°, errors on the outer antennas. C5 shows
post hoc that the unmasked CLEAN model absorbs the gain errors on long
baselines; a model imaged from data corrected by the true gains meets every
limit (0.03° / 0.08°). CARACal's masks
([c5b-selfcal-masks.md](../c5b-selfcal-masks.md)) and an oracle mask from the
true sky do not fix it (phase p95 9.3-16.8°).

**Timing (owner, 2026-11-10, finish-plan item 29):** C5's model-absorption
limit is accepted for v0.2.0 and "rounds work after the release". This
proposal is that post-release follow-up. C5b's own suggestion (more rounds,
longer first intervals, a phase-only first round) is arm L+ below, the tuned
state of the art the method must beat; it is not replaced.

## Hypothesis

Solving gains and image as **one** objective, with a sparsity or positivity prior
on the image and a smoothness prior on the gains in time, stops the image
absorbing antenna-factorable errors that the loop's alternating steps let
through. On C5's held-out truths it meets C5's T2 gate where the loop does not.

Prior art (digest sections 2 and 7): Ikeda et al. 2024 (ALMA, PRIISM,
[arXiv:2412.03183](https://arxiv.org/abs/2412.03183)); Kim et al. 2024 and 2025
(resolve, VLBI, [arXiv:2407.14873](https://arxiv.org/abs/2407.14873),
[arXiv:2511.16556](https://arxiv.org/abs/2511.16556)); Comrade.jl (EHT). None is
tested on MeerKAT L band with a truth gate. Novelty is not claimed by porting
any of them; it would come only from meeting a gate the state-of-the-art loop
fails, at comparable cost.

## Oracle and data

- **Truth:** C5's simulated sets (`examples/c5_selfcal_sim.py`: 32 antennas,
  64 channels, seven scans of 16 integrations, `pa` and `delay` truths, gains
  constant over 8-integration blocks), development and held-out seeds as
  registered in C5 and C5b. Gate code: `examples/check_c5.py` (`check_c5.T2`),
  unchanged.
- **Held out, new:** two fresh seeds drawn and registered before any run, with a
  different sky (more extended flux) so the method is not tuned to C5's skies.

## Arms (matched effort)

| Arm | What | Role |
| --- | --- | --- |
| L | CARACal's loop, C5b's gated arm `m` (multiscale, CARACal masks) | state of the art as shipped |
| L+ | the loop with the best settings found in an equal tuning budget: C5b decision 1's more rounds, longer first intervals and a phase-only first round, plus masks and `niter`; chosen on development cases only | tuned state of the art; guards against a weak baseline |
| J | joint objective (method), hyperparameters chosen on development cases only, same budget as L+ | the method |
| T | model from truly corrected data (C5 section 7) | upper bound, reported |

## Tolerance to freeze (proposed)

- **Success:** J meets every row of C5's T2 table on all held-out cases, and L+
  does not; or both meet it and J costs ≤ 0.5 × L+'s wall time.
- **Null:** J's phase p95 within 20 % of L+'s on held-out cases. Recorded as a
  negative result.
- **Image check:** J's restored image within G3's flux bounds of the truth
  sky, so the gains are not bought with a wrong sky.
- **Cost:** J's wall time ≤ 2 × L+'s at -j1 and -j16 on an idle host
  (heavy lock), else "quality at higher cost" and not a novelty claim.

## Expected cost

Medium-large. A JAX reference (the AGENTS.md JAX allowance covers the pointing
solver only; this needs an owner decision) or a Rust implementation over the
existing predict (`core/src/predict.rs`) and gain Jacobians (`core/src/solve.rs`,
`core/src/prox_solver.rs`). C5's sets are small (32 antennas, 64 channels), so
runs take minutes; tuning L+ is the largest cost.

## Owner decisions

1. Approve for after v0.2.0, and say whether a JAX reference path is allowed here.
2. Whether L+'s tuning budget is "N runs" or "N hours".

## Homework and draft protocol, 2026-12-05 (DRAFT, not frozen)

Task proposals-20 (#20). Desk work only: nothing built, run or measured.
Ranking: [ranking-2026-12-05.md](ranking-2026-12-05.md). Tags: [full] full
text read, [abs] abstract only, [search] search summary only, [digest] not
read again today. Issue state: #21 was closed as a duplicate of #6; #6 is
closed (arms 1-2 measured); arm 3, this proposal, has no open issue of its
own. [roadmap.md](../roadmap.md) lists it under #6 ("depends on #6 arms
1-2, #24's outcome") and calls joint gain-and-image solving "a maybe,
re-evaluated at #45". #24's step 1 has since come out against the
regularised imager.

### What the cited paper is (Ikeda et al. 2024, 2412.03183 [full])

- Objective: weighted visibility misfit + λ₁‖x‖₁ + λ₂ TSV(x) + a gain
  term penalising differences between adjacent times, with x ≥ 0 and a
  gain-norm constraint.
- **It is solved by alternating an image step (MFISTA) and a gain step
  (after Repetti et al. 2017), up to 10 times.** Non-convex; "converges to
  a local minimum", no proof. That is a self-calibration loop with a
  regularised imager and a regularised gain solve, not a simultaneous
  solve.
- Data: three ALMA targets in fields of 4.5-8″ (HL Tau, SDP.81,
  HD 142527), gains per station and integration.
- **No simulation with known gains ("we do not know the true gains"), no
  quantitative comparison with CASA self-calibration and CLEAN, no run
  time.** Hyperparameters by Bayesian optimisation, 30 trials.
- Code: PRIISM is public (GPL-3.0, v0.16.3 of 2026-09-08); the
  self-calibration part "will soon" be provided. On 2026-12-05 the main
  branch's file list has no path with "self", "gain" or "calib" in it,
  the README does not mention self-calibration, and no branch is named
  for it (GitHub API; files not opened). So the published method is not a
  runnable arm, unlike pfb `sara` in rml-gap.

### Prior art the stub missed

- Repetti, Birdi, Dabbech & Wiaux 2017 (1701.03689) [search]: joint
  calibration and imaging by block-coordinate forward-backward with
  convergence guarantees, direction-dependent terms included. Dabbech,
  Repetti, Perley, Smirnov & Wiaux 2021 (2102.00065) [search]: the same on
  VLA Cygnus A. Birdi et al. 2019 [search]: full polarisation.
- Arras et al. 2019 (1903.11169) [search]: resolve unifies
  cross-calibration, self-calibration and imaging with uncertainties.
  Roth et al. 2023 (2305.05489) [search]: direction-dependent. fast-resolve
  (2406.09144) [search]: imaging of MeerKAT ESO 137-006; whether it solves
  gains there was not confirmed. resolve is public (GPLv3,
  gitlab.mpcdf.mpg.de/ift/resolve; current state not verified).
- Kim et al. 2024, 2025; Park & Tiede 2026 (2611.35550) [digest]: VLBI.
- **So the method exists for connected arrays since 2017, with Smirnov a
  co-author of the VLA application.** None was found gated against known
  gains on a MeerKAT-like wide field (two searches, not exhaustive).
  Novelty could only come from the gate, as the stub says.

### What rang's own record says since the stub (main, 83652bae)

- [selfcal-arms.md](../selfcal-arms.md): five rounds with long first
  intervals reach 0.62-0.69 × the 2-round phase p95 at 2.0 × the cost; T2
  is still missed by a factor of 4 or more (p95 6.2-13.6° against
  1.5-3°). More alternations of the same steps do not get there.
- [c5b-selfcal-masks.md](../c5b-selfcal-masks.md): an oracle mask from the
  true sky is no better. A support prior on the image does not fix it.
- [rml-gap.md](../rml-gap.md) (#24 step 1): pfb `sara` is worse than
  GeMClean on 4 of 4 gated MeerKAT truth skies;
  [gram-solver.md](../gram-solver.md): rang's SARA-style prior did not
  converge. The image half of J has no working candidate in this record.
- C5's true gains are constant over 8-integration blocks and the loop
  solves at `solint 8`: a time-smoothness prior cannot beat the true
  parameterisation on these sets.
- A model imaged from truly corrected data passes every limit. So the
  good solution exists and the loop does not reach it from the first
  model, which is imaged from uncorrected data. A local method on a
  non-convex joint objective starts from the same point.
- [selfcal-strategy.md](../selfcal-strategy.md) (run D): all four arms
  fail; [selfcal-defaults.md](../selfcal-defaults.md): default unchanged.

### Oracle, data, cost

- **Oracle:** the loop itself as shipped by CARACal (QuartiCal 0.2.7 and
  WSClean 3.8), tuned in an equal budget (arm L+); C5's gate code
  `examples/check_c5.py` unchanged; resolve as a published-method arm if
  it installs in WSL (not checked).
- **Data:** C5's held-out cases (`c5pa-held`, `c5delay-held`) have been
  read by C5, C5b and selfcal-arms. New held-out seeds are to be
  registered, with the more extended sky the stub asks for. One case is
  55,552 rows × 64 channels, generated in 5-7 s; a 2-round loop takes
  54-63 s natively (tool-timings, 2026-11-09).
- **Cost:** stage 0 half an agent-day, minutes of host time. The method
  (stages 1-3): 1-2 agent-weeks at the strongest model level (#6's own
  advice), tens of host-hours of tuning on shared slots, an owner decision
  on a JAX reference path. No GPU needed at C5's size.
- **Claim class (AGENTS.md):** a calibration-quality claim: the full
  route.

### Draft protocol

- **Hypothesis.** On new held-out C5-type truths, a joint objective J
  meets every row of C5's T2 table where the tuned loop L+ does not, with
  the restored image inside G3's flux bounds, at ≤ 2 × L+'s wall time.
- **Not claimed:** anything on real data, direction-dependent terms,
  polarisation, or that a pass on 32 antennas and 64 channels carries to a
  full track.
- **Stage 0, existing code only: is the good solution a fixed point?**
  Its two rules are frozen in a short note before it runs. Start the
  shipped loop from arm T's model (imaged from truly corrected
  data) and run 5 rounds on the development cases.
  - **Stays inside T2:** the loop's limit is its starting model. Then the
    cheap candidate is a better start (a catalogue model, or the long
    phase-only first round already measured), and J is unnecessary:
    **stop, record, do not build J.**
  - **Drifts out of T2:** the alternating steps themselves lose the
    solution; only then is J motivated, and the note may be frozen.
- **Stage 1.** Tune L+ on development cases (budget in runs, fixed at
  freeze). **Stage 2.** Build and tune J on the same budget; monotone
  descent checked. **Stage 3.** One held-out read, all arms.
- **Decision rule (held-out):**
  - **Gain:** J meets every T2 row on all cases and L+ does not, image
    check met, wall ≤ 2 × L+ (-j1 and -j16, exclusive).
  - **Quality at higher cost:** as above but > 2 ×: recorded, no novelty.
  - **Null:** J's phase p95 within 20 % of L+'s.
  - **Failure:** J worse than L+ by more than 20 %, or the image check
    fails (gains bought with a wrong sky).
- **Owner decisions:** approve stage 0; JAX reference or Rust only; L+'s
  budget; whether missing T2 on a 32-antenna simulation limits any real
  image (one phase-only round fixed most of the pilot's floor, #13), since
  that sets the value of a pass.

### Assessment

P(gain) about 0.05. The published method alternates as the loop does; its
three levers (image prior, gain smoothness, more rounds) each have a
measured or structural negative here; and the cost is the highest of the
five. **Recommendation: do not build J. Stage 0 is half a day and would
let #6's arm 3 be closed on a measurement.**
