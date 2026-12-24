<!-- SPDX-License-Identifier: MIT -->
# Which cross-hand phase branch preserves Stokes V? (#608)

**Frozen proposal, 2026-12-22, base `db819203`.** Gijs approved the design and order.
No #608 implementation or measurement yet. Run synthetic calibration and the blind
test **before reading any real block**, then #527, then the outstanding reports.
Run Phase 0 on every block with visibilities before assuming a constant phase.
Test the diagnostic and constant phase first, sub-bands last. Date and label
changes **post hoc** and keep the original verdict.

## Cause and hypotheses

For equal feed angles write `a = parallactic angle + receptor angle`,
`U_f = p I sin 2(χ − a)` and `Z = (XY + conj(YX))/2 = exp(iφ)(U_f + iV)`.
For V = 0 the data admit both (U_f, φ) and (−U_f, φ + π). The alternative
stored gain is **−x** (add 180° to φ). Applying it reverses U_f and V,
leaves Q_f unchanged and reflects sky EVPA to 2a − χ modulo π.

For real model cross hands and symmetric weights the Xf branch follows the sign of
`Σ w U_f(model) U_f(true)` **per channel**. Scans can cancel. A negative projection
can give a strong, smooth, reversed spectrum. [#527 tables](results/xf-flip-527/README.md)
and the [replay](xf-527b.md) implicate the fixed angle. CASA reproduced the flips.
An upper-band constant intrinsic angle plus RM failed the full lower-band prediction.
[#595](parang-flip-595.md) found scan-dependent Faraday rotation in one block.
The cause of each new report remains open.

| Hypothesis | What would falsify it |
| --- | --- |
| After KCROSS one upper-band phase suffices across a block. | A scan exceeds the Phase 0 budget or the scans require incompatible phases. |
| The Perley EVPA curve and scan RM distinguish the two orientations. | On informative data the true branch fails held-out prediction or the reflection wins. Compare arms 1, 3 and 4 to separate the angle and RM effects. |
| The verified constant solution fixes both global reversals and local flips on flat blocks. | Arm 5 or 6 fails the truth or reporter tests below on an applicable block. Judge each separately. |
| Sub-bands recover valid solutions where reproducible instrumental structure rules out a constant. | Arm 7 recovers no independently verified interval on such blocks or introduces a wrong sign. Without such blocks this remains open. |

## Novelty and scope

No novelty is claimed. This is a correctness fix (`kind: correctness`): the
branch ambiguity, the constant-phase-after-delay practice and the use of
model EVPA with ionospheric RM are standard (CASA `polcal` Xf/KCROSS;
Perley et al. 2026). What is new is only the explicit both-branch test with
an `undecided` state, measured against injected truth and C1.

## Inputs and acceptance rows

The visibilities for **W1–W6, J1, C1 and F1–F6 are not on our hosts yet**.
A request to the reporters is being prepared. All these rows remain open.
Missing data mean **not run**, never a pass. Keep one row per block.

| Block | Report | Required observation |
| --- | --- | --- |
| W1, W2, W3 | UHF 3C138, whole band wrong | Detect each original reversal and independently verify each correction. |
| W4, W5 | UHF 3C286, whole band wrong | Same, both blocks. |
| W6 (1684345924) | L band 3C286, whole band wrong | Same, including the L-band sign. |
| J1 | L band 3C138, flip near 940 MHz | Identify both orientations, bracket the transition to valid-data resolution and verify both sides after correction. |
| C1 | L band 3C286, V sign confirmed by two pulsars | Check each pulsar separately. **Any arm that changes C1's V sign fails.** |
| F1–F6 | Earlier reported flips | Locate each reversal and verify V continuity and the unaffected side. F3 is 1696384274. |

Link events privately to observations, Xf and upstream tables, solve-time flags and
weights, configs, models, interpolation masks, check outputs and signed-V references.
Use this manifest to identify two events whose aliases are unconfirmed. Reproduce
the old constant-angle **false pass** and show how frequency dependence separates
the branches. Measure the **30 MHz swing near 630 MHz** cumulatively, establish
its cause and verify the final solution. On apparently good blocks report false
alarms, unintended changes and undecided rates with counts and denominators.

| Public #527 block | Stored MHz | Replay status from #527 |
| --- | ---: | --- |
| 1674958555 | 702.0 | 3C286, one scan |
| 1696384274 | 681.6 | 3C138, tables only, count F3 once |
| 1697172839 | 848.4 | 3C138, one scan |
| 1698562253 | 731.2 | 3C286, two scans, gradual in replay |
| 1700804152 | 746.6 | **Excluded from scoring**, replay shifted by 46.2 MHz |

Repeat the [#527b anchor](xf-527b.md) with original settings. A shift over 10 MHz
excludes a copy. Keep 1700804152 diagnostic only, including in Phase 0. For tables
alone mark Phase 0 and visibility acceptance **not run**. For each scored block
restore V continuity across the transition and preserve the correct side.

## Matched comparison

Check antenna and correlation order, field, source, frequencies, FEED and receptor
override. Rotate per antenna and row before averaging. Match scans, times, baselines,
channels, flags, weights, `xf_calwt`, upstream gains, KCROSS inputs, pivot and
solution intervals across arms. Normally KCROSS is per scan and Xf combines scans
at `solint: inf`. Exclude contamination and filled/interpolated B cells. Retain
masks and coverage by arm. Inspect the flags and B history around GSM-900 for J1.

1. Current `casa`.
2. Current `continuous`.
3. Existing per-channel Xf with Perley intrinsic angles alone.
4. Existing per-channel Xf with Perley angles and scan RM.
5. KCROSS plus constant upper-band phase with fitted RM.
6. KCROSS plus constant upper-band phase with external RM.
7. KCROSS plus sub-band phases with the same branch determination.

First diagnose the original Xf. Score 1–4 as solved, without repairing
them in the diagnostic. Use fitted RM in 4 and 7 to compare with 5.
Arm 6 without an external series is **not run**. For 5–7 compare both
signs of the phase axis. Keep original and final states for all arms.

**Intrinsic electric vector position angle (EVPA).** Perley et al. (2026),
*Correcting Ionospheric Faraday Rotation for the VLA and MeerKAT*,
arXiv:2603.09001v1, pp. 16–17. We read x = log₁₀(ν/GHz). Angles in degrees.

| Source | GHz | Eq. | χ₀ |
| --- | --- | --- | --- |
| 3C286 | [0.5, 1) | 9 | 26.0 + 57.0x + 615x² + 3790x³ |
| 3C286 | [1, 50] | 10 | 26.1 + 17.1x − 16.1x² + 5.75x³ |
| 3C138 | [0.5, 1) | 11 | −21.9 + 71.1x − 1435x² − 11110x³ − 23190x⁴ |
| 3C138 | [1, 4] | 12 | −22.0 + 95.4x − 340x² + 534x³ − 308x⁴ |

Use the upper expression at 1 GHz, retain the 0.1° step and refuse extrapolation.
Keep I including #615 and the existing fractional polarisation p with amplitude
uncertainty. In radians use χ = χ₀ + RM λ², (Q,U) = p I (cos 2χ, sin 2χ), V ≈ 0.
Start from the unsigned axis. Fit **one RM per scan** over the band for each
candidate, exploring both signs and competing minima with no free EVPA intercept.
RM sign alone never decides. For external RM use independent ALBUS G01 (`sutm`
preferred) or RMextract predictions matched in time and direction, with uncertainty
and provenance. Apply no universal offset.

## Phase 0 — can one phase span the usable band?

1. Solve the upstream gains and KCROSS. Record the delay, uncertainty,
   scan agreement, competing FFT peaks and reference antenna. Cross-check
   before removing KCROSS by maximising
   `|Σ w Z² exp(−4πi τ(ν−ν₀))|`. Check the halved alias spacing against
   the channel grid and instrumental delay range. An unresolved peak or
   disagreement outside the joint 95% bounds below blocks a constant solution.
2. After KCROSS measure the axis `θ = arg(Σ w Z²)/2` modulo π per scan
   across the entire usable band. Retain native channels and use bins
   ≤5 MHz to sample a 30 MHz swing at least six times. Fit the doubled
   phases circularly with `θ = a₀ + b(ν−ν₀) + c(ν−ν₀)²`. Report the
   pivot, slope b (°/MHz), curvature 2c (°/MHz²), covariance, confidence
   intervals, fit residuals and peak-to-peak excursion in degrees. Check
   aliases across gaps. Never unwrap by imposing the desired branch.
3. Compare with the axis measured in the upper window. Windows **chosen now**
   between [known interference bands](../python/snel/meerkat.py)
   are 960–1029.7 MHz for UHF and 1626–1658 MHz for L, using only channels
   wholly inside. Do not move a contaminated or insensitive window.
   Check agreement of the two halves in time, sorted baseline order and
   frequency separately, and across scans for a combined solution.

**Two limits, chosen now (coordinator, 2026-12-22, before any run).** #608 is
about the sign; V accuracy is a separate grade. With residual phase δ,
`V_meas = V cos(δ) + U_f sin(δ)` and the signed projection keeps `cos δ` of U_f.

- **Branch gate δ_branch = 30°**: a constant phase is applicable for the
  sign question when the bound below is ≤30° (the signed projection keeps
  ≥87%, far from the 90° where the branch becomes ambiguous). Reason: the
  #527 tables show slopes up to 0.47°/MHz, and a gate of a fraction of a
  degree (about 3 ps across UHF) would make arms 5 and 6 fail by
  construction on every block before any data are read.
- **V grade δ_V = arcsin(0.01) ≈ 0.573°** (1% of |U_f| mixed into V; at 5°
  it is 8.7%). Reported per block as `V-grade` or not; it does not gate the
  branch decision or the #608 fix, and it is not claimed for any arm.

Before any real block, the synthetic calibration must show that a flat,
correct, noisy block on the #527 fixture passes the branch gate; if it
cannot, the gate is reported as unattainable and changed post hoc, dated.

Per scan take the largest absolute departure from the common upper-window axis
over the usable band, including fitted extrema and resolved bins. Track phase
continuously from the window to retain windings. Propagate delay, phase, window
and leakage covariance jointly. Use simultaneous 95% bounds over scans, bins and
subset contrasts (**chosen now** to cover the worst excursion, calibrated below).

- A residual **above δ_branch** in any scan makes **arms 5 and 6 inapplicable
  on the block**. Compare before rounding.
- Proceed only if the upper bound is ≤δ_branch and the scan and subset
  differences are consistent with zero within those bounds. Otherwise
  withhold both arms. Uncertain flatness, competing phase wraps or an
  unusable anchor mean `undecided`. A KCROSS table alone proves no flatness.

## Branch test and final apply

For 5 and 6 solve the common upper-window axis as above. For 7 use that estimator
in eight equal intervals of the nominal band (**chosen now** for several diagnostic
bins per interval, independent of reported transitions). Test the phase budget
locally. Fit signs jointly, including global reversal and disconnected groups.
Link neighbours only with independent instrumental bounds. Keep one RM per scan
across all intervals. Require reproducible Phase 0 structure to justify sub-bands.

Apply each solution and its half-turn alternative through the actual chain on
identical rows. Recover feed and sky Stokes per scan and frequency. Check
parallel-hand Q_f = (XX−YY)/2, signed U_f, residual V and EVPA residuals modulo π.
Use a Gaussian likelihood of measured (Q_f, U_f, V) with full covariance for
thermal noise, channel correlations, model, RM prediction and leakage errors.
Real-data covariance terms, **chosen now**: intrinsic EVPA 0.3° (Perley's
stated fit quality), fully correlated across frequency; fractional
polarisation amplitude 10%, fully correlated; external RM the provider's own
uncertainty, or 0.3 rad m⁻² where none is given (Perley's typical
overcorrection); leakage from the Df solution's own covariance; thermal noise
from the visibility weights after `xf_calwt` matching.
This avoids fitting noisy angles or counting the same data twice.

Hold out alternating 5 MHz intervals from the nominal lower band edge,
then swap (**chosen now** to test prediction throughout λ² coverage).
Fit RM and choose signs on the complement only. Predict the held-out
Stokes without refitting. For this test use even dumps for instrumental
solutions and odd dumps for validation. Require the same winner in both
folds. Retain the full-band fit and both predictive scores.

For applied phase Φ inspect `Z′ = Z exp(−iΦ)` and in each bin
`A = Σ w (Z′)²`, `B = Σ w U_f(predicted) Z′`. Compare native channels,
adjacent and separated bins, and both wider flanks of each transition.

- A reversal changes the sign of Re B with the same phase axis in A on
  the plateaus. Test the whole spectrum against its reflection even with
  no jump. Also test the flanks at each possible bin boundary, requiring
  coherent evidence on both sides. Refine the bracket at native resolution.
- Track cumulative phase and residual V through gradual turns. A rotating
  axis suggests instrumental structure. Loss of signed coherence at a
  projection zero calls for a leakage and V check. Bracket gaps by the
  nearest supported frequencies. Leave the interior unclassified.

**Thresholds chosen now**, common to the comparisons. Calibrate the
numerical critical values as specified below before any real-data read, and
commit them, with their calibration counts, in a dated amendment to this note
before the blind seeds or any real block are opened.

| Gate | Rule and reason |
| --- | --- |
| Information | Count channel widths once where both predictions exclude U_f = 0 at 3σ and the axis signal exceeds 3σ, to suppress noise-dominated signs. Require ≥20 MHz in at least four bins per tested orientation, on each flank of a jump and in the anchor for a constant solve. This spreads support beyond one 5 MHz bin. |
| Absolute fit | Use the largest reduced covariance-weighted χ² over scans, tested intervals and held-out predictions. Require it at or below the 99th percentile of correctly specified synthetic blocks. This limits rejection from searching many intervals. |
| Separation | Δ = 2(log L_best − log L_best opposing sign). Require Δ ≥ 2 ln 99 (99 to 1 likelihood ratio) and above the 99th percentile of the maximum spurious Δ per synthetic block, to account for the branch search. Profile all other signs and RM minima for each comparison. |

Assess each scan, coherent frequency range and combined solution
separately. Use the full selection for bandwidth and likelihood difference.
An isolated channel cannot borrow evidence across a gap. Insufficient
information or an unverified instrumental assumption gives `undecided`
first. With adequate support apply the following rows in order.

| State | Frozen reading |
| --- | --- |
| `model_failure` | Neither candidate passes absolute fit. Investigate delay, leakage, model, RFI and geometry. |
| `passed` | Only the applied branch passes absolute fit and it wins decisively with consistent held-out predictions. |
| `wrong_branch` | The reverse holds. The applied branch fails and its alternative passes all tests. |
| `undecided` | All remaining cases, including two acceptable fits, insufficient separation or conflicting winners. |

Keep a feed-aligned scan `undecided` even if another determines a common solution.
Certify no unsupported interval for V. In corrective mode change x to −x for
the **whole supported solution interval** only for `wrong_branch`. Withhold
unverified replacements. Recompute Df for each changed chain, apply with actual
Jones ordering and parallactic correction, then repeat Phase 0 and the physical
checks with final leakage correction. Record both decisions. A repair requires
final `passed` and independent signed-V agreement.

## Synthetic calibration and kill test

Retain [seed 527](../tests/test_xf_branch_527.py) unchanged for regression only.
Seeds **chosen now** for independent calibration and a single blind read are
**608000–608999** for calibration and **609000–609999** for testing (inclusive).
Use one noisy block and its noiseless twin per case and seed, paired across arms,
independent streams by case and seed. Save generator settings and truth before fitting.

Use the #527 fixture (10 antennas, six dumps, 256 channels, 10 Jy,
noise σ = 0.05 Jy per component, p = 0.5% and 9.8%) on 544–1088 and
856–1712 MHz. Test both source curves and both phase orientations. Vary
feed angle independently of RM (0, ±3 rad m⁻² and the two #595 scan RMs).
Include clean controls, correlated noise (normalised sums of neighbouring
draws), RFI and the [C6](c6-polterms.md) leaking reference antenna.
Give arm 6 exact and biased (±0.3 rad m⁻²) external RM inputs. Keep the
noise weights on noiseless twins. Inject errors in the **candidate Xf**
separately from structure in the **true instrument**. Check recovered
I,Q,U,V after full apply on targets with known positive and negative V.

| Case | Required outcome |
| --- | --- |
| Flat, correct, both orientations | Recover each orientation and preserve both target signs. |
| Whole spectrum displaced by π | Detect without a jump and recover the correct sign. |
| Abrupt half turn inside UHF and near 940 MHz in L | Identify the affected interval and restore V on valid channels. |
| Smooth π turn over 30 MHz centred on 630 MHz | Detect the cumulative error even with small adjacent steps. |
| Low p, high p near feed alignment, exactly zero U_f, RM near zero | Resolve where identifiable, otherwise return `undecided`. Zero U_f throughout must never certify. |
| Different scan RM and parallactic angles, positive and negative RM | Recover a supported common instrumental orientation for either RM sign. |
| Residual delay and real curvature on either side of the Phase 0 limit | Reject an inadequate constant. Measure sub-band recovery separately. |
| RFI in the anchor, missing sub-band | Withhold unsupported estimates. |
| Known leakage and nonzero calibrator V | Measure bias before and after Df and reject cases outside the model. |

On calibration seeds take nearest-rank percentiles of block maxima.
For Phase 0 use the 95th percentile of the largest absolute standardised
error in delay and axis contrasts against truth as the simultaneous
multiplier. Calibrate absolute fit on correctly modelled true branches.
For spurious separation include indistinguishable orientations and wrong
winners (zero if none). Use the largest applicable percentile across
cases and arms for each gate. Check the fixed information cut against
injected nulls. Record all thresholds and calibration counts **before**
opening the blind seeds. No tuning on blind seeds, tables or observations.

- **Noiseless** identifiable cases require the correct branch everywhere.
- **Noisy** false branch certification must be **below 1% per block**.
  Count a block once if any interval certifies the wrong orientation,
  recommends a wrong replacement or certifies an unidentifiable sign.
  Use all blind blocks per arm and case as denominator. Require the exact
  one-sided 95% binomial upper bound below 1% (**chosen now** to allow
  sampling uncertainty, hence 1,000 independent blocks per case).
- **Sensitivity chosen now** is ≥95% of blind identifiable noisy blocks
  per applicable case detected and correctly oriented throughout, to rule
  out always abstaining. Fix identifiability from injected signal,
  coverage and noise using the information gate before scoring. Count
  abstentions there as misses. Report failures, exclusions and abstentions
  separately, including controls. A missed gate kills that proposed remedy.

## Oracles and what counts as a fix

Use CASA 6.7.6.14 with identical model, pre-applied tables, selections and
weights where applicable. For matched per-channel Xf retain the [#527b](xf-527b.md)
median wrapped difference ≤1° on common valid channels and report flags
and tails. CASA tests estimator parity. Injected truth and C1's independent
pulsar signs establish absolute orientation. The reported 0.5° L and 2° UHF
angle residuals are expectations only.

Score each arm separately. A fix requires the synthetic gates, **all six**
W blocks `wrong_branch` before correction and independently verified
`passed` afterwards, the false-pass, J1, gradual, F and scored #527 tests
above, and both C1 signs preserved. Partial recovery, inapplicability or a safe
`undecided` earns no repair credit. Missing evidence leaves the claim
open. A C1 sign change kills the arm immediately.

## Amendment 1 (2026-12-23, before any run)

Dated, recorded before any real or synthetic block has been run. It changes no
limit or rule above.

- **Branch convention.** In private correspondence (2026-12-23), Ben Hugo said
  his "180 + θ" means the same as this note's θ + 180°. The sign convention in
  "Cause and hypotheses" stands.
- **Delay plausibility.** In the same correspondence he warned that residual
  slopes like the #527 tables' 0.47°/MHz most likely mean the KCROSS solve has
  diverged. Read as a cross-hand delay, that slope is about 1.3 ns, while he
  expects the true MeerKAT cross-hand delay to be at most about 10–100 ps.
  This is expert opinion, not measured here. If it is right, the slopes that
  set δ_branch come from a solver fault, not from a real phase swing.
- **Added check (proposed, not implemented).** Phase 0 step 1 also reports each
  block's fitted KCROSS delay against a plausibility limit. A delay over the
  limit marks the block `kcross-suspect`. It is reported next to the branch
  decision, and the arms are still scored. The limit, and how to tell
  divergence from a real delay, are ours to set from the synthetic calibration
  and the receipts. They go in a later dated amendment before the blind seeds.
  Nothing above takes an outside figure as a gate.
- **Open question.** Why KCROSS diverges on these blocks is unknown. Possible
  causes are a bad reference antenna, low polarised signal-to-noise, an alias
  peak, or how the solver starts. Do not change the solver without a cause.

## Amendment 2 (2026-12-23, before any run on the new tables)

Dated, recorded before any of the tables below has been read by us or any
block run. It changes no limit or rule above; it adds a hypothesis test that
comes first.

- **New information (unchecked).** In private correspondence (2026-12-23),
  Killick reported fitted cross-hand delays of 0.02–0.16 ns on every L-band
  block and 0.07–0.36 ns (typically 0.13 ns) on most UHF blocks, but 1.0–1.6 ns
  on eight UHF blocks. Those eight are reported to share a 180° phase step
  somewhere between about 670 and 910 MHz. Killick also reported 3C138 blocks
  whose phase breaks up near 1000 MHz, with the band top 40–125° from the rest.
  These are an outside party's findings, not measured here. Block identities
  stay in the private key.
- **Hypothesis H-step.** The 1.0–1.6 ns delays are not real. A KCROSS fit over
  the whole band fits one slope through a 180° step and so returns a delay far
  from the true one, and the constant Xf phase taken from the band top then
  inherits the error. This is the solver fault that Amendment 1 left open, with
  a named mechanism. It does not say what makes the step.
- **Test 1, synthetic, before any table.** Simulate parallel- and cross-hand
  visibilities for a polarised calibrator with a known cross-hand delay
  (0.13 ns, and 0 and 0.36 ns as controls) plus a 180° cross-hand phase step at
  a known frequency (700, 800 and 900 MHz, and no step as the control) on the
  UHF band and channelisation of the #527 tables, with the noise of the
  existing synthetic calibration. Run snelkat's own KCROSS and Xf solves
  unchanged. H-step predicts fitted delays of about 1.0–1.6 ns with a step and
  the true delay without one. H-step **holds** if every stepped case gives a
  fitted delay more than 0.5 ns from the true one and every unstepped control
  is within 0.05 ns of it; **fails** if any stepped case is within 0.05 ns of
  the true delay; anything else is **undecided** and recorded as such.
- **Test 2, the tables.** Only after test 1 is recorded: read the reported
  KCROSS and Xf tables. For each block, fit the cross-hand phase per side of
  the largest phase jump separately. H-step is supported on a block if each
  side's slope corresponds to under 0.4 ns and the jump is 180° ± 30°. Report
  every block, including those that do not fit.
- **If H-step holds.** Rework the solve before any arm is scored: the delay is
  solved on one side of a step (or on the frequency range chosen below), or
  held at a value set from the unstepped blocks, and the constant Xf phase is
  taken from a range chosen by the model's feed-frame U (largest |U_f| under
  the Perley et al. angles), not from the band top. Those choices, with their
  limits, go in a further dated amendment before any arm is run on real data.
  The `kcross-suspect` limit of Amendment 1 is then set from test 1's control
  spread.
- **Still open.** What makes the step (instrumental, a feed or band-edge
  effect, or the model) stays an open question unless test 2 settles it, and
  is not tested here. The #615 flux-scale report from the same correspondence
  (3C286 high at 578 and 1054 MHz after the reference correction, RFI and
  saturation unchecked) is tracked under #615, not here.

## Amendment 3 (2026-12-23, after test 1, before test 3 and before any arm)

Dated. Test 1 of Amendment 2 is recorded ([xf-step-608](results/xf-step-608/README.md):
H-step holds on synthetic data). Test 2 could not read H-step on real data:
none of the ten tables received is from a block with a large reported delay.
This amendment freezes test 3 and proposes the solve change. No arm runs and
no solver code is written until the coordinator has read it.

### Test 3: does H-step predict each block's reported delay?

Synthetic, glacier only. Inputs are private (per-block reported delays and
binned phase curves from the outside party); results stay private and only
counts and the verdict below enter the repository.

- For every UHF block with a binned phase curve, take the step frequency f_s
  as the centre of the bin pair where the curve's phase changes by the largest
  amount. The bins are 32 MHz wide, so scan f_s over ±16 MHz in 4 MHz steps.
- At each f_s run test 1's simulation (same source, noise, grid, seeds
  608–610) with a 0.13 ns true delay and a 180° step at f_s, and snelkat's
  KCROSS solve unchanged. The block's predicted interval is [min, max] of the
  fitted delays over all f_s and seeds, widened by 0.1 ns on each side.
- A block **matches** if its reported delay lies in its predicted interval.
  The sign of the median fit is reported against the reported sign as a
  secondary reading (test 1 showed noise can flip it).
- **Large-delay blocks** (|reported| ≥ 0.5 ns) and **controls** (a step in the
  curve, |reported| < 0.5 ns) are read separately.
- **Verdict.** H-step **explains the set** if at least 7 of the 8 large-delay
  blocks match and every control matches. H-step is **incomplete** if any
  control's predicted interval lies wholly above 0.5 ns in magnitude (a step
  that should have produced a large delay did not); the missing ingredient
  (channel flags, weights, step width, the step's real size) is then named as
  an open question, not fitted. Anything else is **undecided**.
- A second pass, reported and not part of the verdict, repeats this with each
  block's own channel flags where its tables are available.

### Proposed solve change (not implemented)

If test 3 does not find H-step incomplete, the change below is written as code
behind an option, off by default and byte-identical off, with its own frozen
rule in a further dated amendment before any arm:

1. **Detect a step before KCROSS.** A delay-free cross-hand phase per 32 MHz
   bin; a step is a bin pair whose phase differs by 180° ± 30° with both sides
   flat within a frozen tolerance.
2. **Solve KCROSS on one side.** With a step found, solve the delay on the side
   with more unflagged bandwidth only; without one, the current whole-band
   solve unchanged.
3. **Plausibility hold.** A delay above the Amendment 1 `kcross-suspect`
   limit, set now to 0.5 ns from the unstepped spread (test 1 controls within
   0.0003 ns; reported unstepped blocks at most 0.36 ns), is replaced by the
   median delay of the unstepped blocks of the same band and marked.
4. **Xf range.** The constant Xf phase of the branch test is taken from the
   frequency range where the model's feed-frame |U_f| is largest under the
   Perley et al. angles, not from the band top.

What makes the step stays open and is not tested here. Re-solving KCROSS from
the visibilities of the four large-delay blocks held on nash goes at the back
of the nash queue and is read under the same rule as test 3.

## Amendment 4 (2026-12-23, before test 3 is read and before any arm)

Dated; revises Amendment 3's proposal and freezes the real-data re-solve.

### Changes to the proposed solve

1. **No substituted delay.** Amendment 3 step 3 (hold the delay at the band's
   unstepped median) is withdrawn: it replaces a failed solve with an assumed
   number. A delay above the 0.5 ns `kcross-suspect` limit instead **fails the
   block's QC** with a warning naming the limit and the fitted value; nothing
   downstream uses the delay silently.
2. **Second arm: the squared cross-hand phasor** (suggested by the
   coordinator, untested). Fit the delay on the square of the model-normalised
   cross-hand spectrum: a 180° sign flip vanishes when squared, so the step no
   longer cancels the sum, and the fitted slope is twice the delay slope. Costs
   to measure: higher noise at low polarised signal, per-channel weights for the
   squared term, and half the unambiguous delay range. It needs no step
   detection. It is an arm, not the answer.
3. **Comparison before any real-data arm.** On test 1's grid, seeds 608–610,
   true delays 0, 0.13, 0.36 ns, steps at 700/800/900 MHz and none, and in
   addition polarised S/N lowered to the range of the real blocks (frozen in
   the next amendment from the per-block tables): arm O (one-sided fit after
   step detection) and arm Q (squared phasor) against the current whole-band
   fit. An arm passes if every case is within 0.05 ns of the true delay at the
   test 1 noise and within 0.1 ns at the lowered S/N, and no unstepped case
   moves by more than 0.01 ns from the current solve.

Neither arm removes the step. The fix belongs to the source of the step.

### Model sign or instrumental step?

If the model's feed-frame U_f has the wrong sign over part of the band (an
angle or Faraday-rotation error), the step sits where the model's U_f
crosses zero, which depends on the feed angle and on λ². An instrumental step
does not. The observation that separates them, read per block on scans at
different feed angles:

- **Model sign:** the step frequency moves between scans as the predicted U_f
  zero crossing moves (within one 32 MHz bin of the prediction), and differs
  between calibrators of different EVPA and RM (3C286, 3C138).
- **Instrumental:** the step frequency is the same in every scan of a block
  (within one bin) whatever the feed angle, and does not follow the model's
  zero crossing.

Anything else is undecided. This needs per-scan cross-hand phase, which the
nash re-solve below provides; the outside party's Perley 2026 per-block fits
are read beside it as context, not as a gate.

### Re-solve from our own visibilities (nash, back of the queue)

Frozen now, before it runs. Inputs: the four large-delay blocks with polcal
visibilities and rang's own tables in the #527 bundle, copied into our own
run root. Run snelkat's current KCROSS solve on each:

- (a) whole band, as shipped; (b) restricted to the wider side of the step
  found by Amendment 3 step 1 (bins, 180° ± 30°).
- H-step is **supported** on a block if (a) is within 0.1 ns of the stored
  rang table's delay and above 0.5 ns, and (b) is below 0.4 ns in magnitude;
  **contradicted** if (a) reproduces the large delay and (b) does too, or if (a)
  is below 0.5 ns; otherwise undecided. Overall: supported if at least 3 of 4
  blocks are supported and none contradicted.
- Per-scan cross-hand phase is saved for the model-or-instrument reading above.

## Amendment 5 (2026-12-24, before the nash re-solve runs)

Extra output only; the solve, its inputs, arms (a) and (b), the decision rule
and its queue position are unchanged. For each of the four blocks (1674958555,
1697172839, 1698562253, 1700804152) and each arm, save before the delay fit,
both per scan and for `combine: scan`:

- the solver's normalised cross-hand spectrum (`KcrossSolution.spectrum`,
  complex, time by channel) with its frequency grid;
- the summed weights and the flags per channel that went into it.

Saved as `.npz` next to each solve's receipt in the run's own root, hashed in
the receipt. No solver code changes: the arrays are read from the returned
`KcrossSolution` and the inputs the solve already holds. If saving would need a
change inside the solver, the run waits and the change is proposed first.

## Amendment 6 (2026-12-24, before the nash re-solve runs)

Dated, after two independent table-only analyses (private), both pointing to
the same reading: the calibrator's feed-frame U changes sign inside the band,
because its angle turns with frequency (source and ionosphere), while the model
keeps the angle fixed. The model-weighted cross-hand spectrum then has two
opposed parts, and the lag peak moves to one of two displaced maxima. This
amendment freezes what Amendment 5's saved spectra must show. Arms (a) and (b)
and Amendment 4's rule are unchanged and are read as before.

Definitions, per scan s, on the saved normalised spectrum S_s(ν) with summed
weights w_s(ν) and flags, arm (a):

- Sign-blind delay τ_sb(s): the lag peak of S_s(ν)² (8× zero padding, the same
  parabola as the solver), halved. Ordinary delay τ(s): the solver's own peak on
  S_s(ν).
- Sign change in scan s: after removing τ_sb(s), the weighted circular means of
  the phase on two contiguous sides of some split differ by 180° ± 30°, and each
  side holds at least 20 % of the scan's summed weight.

Per block:

- **Confirmed:** at least one scan shows a sign change, and |τ_sb(s)| ≤ 0.35 ns
  in every scan with a sign change.
- **Refuted:** any scan without a sign change has |τ(s)| ≥ 0.5 ns; or any scan
  with a sign change has |τ_sb(s)| > 0.6 ns.
- Otherwise not decided.

Overall: **confirmed** if at least 3 of 4 blocks are confirmed and none refuted;
**refuted** if any block is refuted; otherwise not decided. Reported but not
deciding: the split frequency per scan against the Xf turn (expected within
40 MHz); for 1700804152, whether its two scans split at different frequencies
(expected ≥ 20 MHz apart); and `combine: scan` against per-scan results. The
ionosphere values that motivate this reading come from fits to data calibrated
with the same tables; this test uses none of them.

## What is not known

- Equation 9 gives −17.84° at 540 MHz where the prose says near −10°
  (−9.87° at 560 MHz). Keep the coefficients pending clarification.
  Agreement of arXiv v1 with the published ApJS version is unchecked.
- Xf is solved before Df, while leakage lies between KCROSS and Xf in the
  Jones chain. [C6 §6](c6-polterms.md) saw leakage dominate near zero U_f.
  Whether the ordering biases these branches or causes a swing is open.
- Low-elevation ionospheric gradients can bias external RM. Perley §8.1
  excluded a 3C286 overcorrection near −6 rad m⁻². Compare contemporaneous
  predictions with scan estimates. Magnitude alone settles nothing.

## For the coordinator

Use glacier for synthetic and table-only work, nash later for replays. No timing
claim. Keep raw inputs and the alias key private. Save paths, revisions, settings,
exclusions, seeds, covariance, both fits, per-scan spectra and decisions in ignored
outputs. Link anonymised receipts including nulls and failures under `results/xf-branch-608/`.

All new options stay off by default. Test byte identity when off by comparing
fixture outputs, tables, warnings, resolved configs and hashes against the same
#615 baseline. Run #527 and #598 regressions. Follow the [cut and batch rule](eval-ladder.md).
Any default change goes to Gijs.
