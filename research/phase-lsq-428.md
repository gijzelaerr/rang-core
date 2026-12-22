# Least-squares phase-only solves (issue #428): proposal and frozen rule

2026-12-15. Proposed, then implemented behind an option. Frozen before the code (this commit comes
first on branch `phase-lsq-428`). Owner call recorded in research/owner-calls-2026-12-15.md.

## 1. Hypothesis

rang's calmode `p` kernel (QuartiCal's `phase`) does not minimise the weighted least-squares cost
sum w |V - g_p M conj(g_q)|^2 over unit-amplitude gains (research/lofar-l0.md section 8). That cost
depends on the data only through X = sum w V conj(M) per row and frequency bin. On data X/|X|,
model 1 and weight |X| the same kernel's cost is the same function of the gains, so it lands on the
least-squares minimum.

The CASA datum (`calibrate.casa_phase_weights`, task A3) is built in the same way: the data are
divided by the model with weight w|M|^2, averaged (Y = X/W, weight W = sum w|M|^2), then normalised
to Y/|Y| with weight W|Y|^2. The least-squares datum is the same with weight W|Y| = |X|. So the
option is one exponent in `cal_gain.phase_only`. It needs `average_freq`, as the CASA datum does,
because the transform is per frequency bin.

## 2. Option

`calibrate.phase_least_squares` (bool, default false; out of the stage hash at its default;
byte-identical off). It needs `calibrate.average_freq`, and it cannot be combined with
`casa_phase_weights`. It acts on calmode `p` solves only: G with calmode p and Gpol.

## 3. Cut and frozen rule (read at the merge)

Cut: a synthetic phase-only problem in pytest (`tests/test_phase_lsq_428.py`). It has 7 antennas,
one frequency bin of 8 channels, 30 rows per baseline in one interval, and a point-source model of
amplitude 1 with per-baseline amplitude variation 0.5-1.5 (so the weights matter). Random gain
phases have a fixed seed (428). The noise is complex Gaussian at 0, 0.3 and 1 times the model,
with weights 1/sigma^2 varying by baseline by a factor of 4.

Reference: the least-squares minimum, by coordinate descent on the phases (each antenna's phase
is set to the argument of its sum of conj-weighted X products, iterated to 1e-12 rad), referenced
to antenna 0.

Rule:

- **pass:** with the option, the solved phases (antenna 0 referenced) are within 1e-3 deg of the
  reference at every noise level (max over antennas);
- **recorded, no rule:** the default's distance to the reference at each noise level. The
  hypothesis predicts 0 at noise 0 and a growing gap after that.
- The option must also leave the default byte-identical. This is checked by the existing tests of
  calmode p with the key absent.

## 4. Claim at the batch run

The merge makes no claim. A batch-list row `phase-lsq` sets `calibrate.phase_least_squares: true`
and `calibrate.average_freq: true`. It is compared with an arm that sets only
`calibrate.average_freq: true`, because the option needs it. The reading, on the batch set's
target images: the option is **better** if the residual robust rms is lower by at least 1 % on at
least one field and higher by more than 1 % on none; **worse** if higher by more than 1 % on any
field; **null** otherwise. Only "better" takes a default change to the owner.

## 5. Measured on the cut (2026-12-15, after the rule)

`tests/test_phase_lsq_428.py`, cloud container, main d388432d plus this branch. Max over antennas of
the phase distance to the least-squares reference:

| Noise (x model) | `phase_least_squares` | CASA datum (`casa_phase_weights`) | default (QuartiCal's objective, every channel) |
| --- | --- | --- | --- |
| 0 | 3.4e-7° | 3.4e-7° | 6.0e-7° |
| 0.3 | 2.1e-7° | 0.19° | 0.44° |
| 1 | 1.6e-7° | 1.5° | 1.1° |

**Pass** by the rule (1e-3°). The default's gap grows with noise, as section 1 predicts and as
research/lofar-l0.md found on LOFAR data. The chain test checks that K and G (ap) are unchanged in
all three arms and that Gp differs between them, and that the key is refused without
`average_freq` and together with `casa_phase_weights`. Batch-list row `phase-lsq` added; the
claim waits for a batch run.

## Batch run 2026-12-22 (nash, eso137-l): not measurable there

The option's arm is byte-identical to the `average_freq`-only arm (0 of 401 files differ): the entry's calibration has no `calmode p` solve. Section 4's rule could not be read; the row stays on the list for a set with a phase-only term. Archive: [research/results/batch/2026-12-22/README.md](results/batch/2026-12-22/README.md).
