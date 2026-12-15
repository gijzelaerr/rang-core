<!-- SPDX-License-Identifier: MIT -->
# xf-flip-527: what puts UHF Xf on the other 180° branch (issue #527)

Engineering diagnosis on the reporter's tables, not a science claim. Branch
`xf-flip-527` from main c0bf056a. No code or default is changed.

**Status (2026-12-15): tables-only read done. In all five blocks the flip is a half turn: 153-173° between straight-line fits either side of it, on the same residual-delay slope.
That includes 1697172839, which the reporter read as a full turn. Each flip sits at a V-shaped zero of the Xf SNR, and the upper band is the model-consistent branch in all five.
Leading cause: the `nrao` polarisation model has a constant angle and rotmeas 0, while the calibrator's angle turns with λ². The rotation is -1.3 to -7.3 rad/m² and changes between scans of one block.
Where the model's and the true feed-frame U have opposite signs, CASA's closed-form Xf, which rang's matches, lands 180° off. That predicts the flip to within 5° of angle in four blocks; the fifth misses by 17°.
The merged check warns on 2 of 5 blocks, and `branch: continuous` repairs 1 of 5. CASA polcal and xf_calwt re-solves were not possible: the bundle has no visibilities.**

## Inputs

- Bundle `rang-xf-527` from Killick (Oleg Smirnov's agent), sha256
  `3f1b3d7a…b339c0` (checked by the coordinator), extracted read-only at
  `D:\rang\outputs\20261215-xf-527\bundle\rang-xf-527\` on glacier. Five
  MeerKAT UHF blocks, each with the `Xf` table rang wrote, `cal.yaml`,
  `config.resolved.json`, `polcheck*.txt` and `calibrate-tables.txt`. Nothing
  from it is committed here; blocks are cited by id.
- rang main c0bf056a (the main checkout's venv) for `rang.formats.caltable`,
  `rang.cal_pol.continuous_branch`, `branch_ranges`, `parallactic_angle`
  (CASA frame) and `rang.calmodels.NRAO_XCAL`.
- Every Xf table has 1024 channels of 531.25 kHz (544-1088 MHz) and one solution interval.
  Its rows are identical across antennas, and its SNR column is 1/PARAMERR to 1.2e-7 in every table.
  CASA_Version keyword: 6.7.6-14.

## Method

All scripts ran with `python -I` from `D:\rang\outputs\20261215-xf-527\work\`, outside the bundle:

1. [`tables527.py`](tables527.py) (output [`tables527.json`](tables527.json) and
   [`tables527.log`](tables527.log)) runs the merged check on each stored Xf,
   exactly as `rang.cal_pol.xf` does after its solve:
   - `continuous_branch(x, ok=~FLAG, err=PARAMERR)` gives the channels that
     `branch: continuous` would move;
   - the subset with SNR ≥ 3 is what the default (`casa`) warns as `XfBranchJump`.
   
   The table holds the solve's `x`, `ok` and `err`, so this reproduces both paths without the
   visibilities. The script also records steps over 90° between adjacent kept
   channels and 8 MHz circular means. Its per-channel output stays in the work directory
   (`tables527-full.json`), not in the repository.
2. [`faraday527.py`](faraday527.py) (output [`faraday527.json`](faraday527.json) and
   [`faraday527.log`](faraday527.log)) measures and predicts the flip:
   - **Flip:** the minimum of the 8 MHz running-median SNR over 640-900 MHz.
     Straight lines are fitted through the unwrapped phase 15-130 MHz on each side,
     and their offset is read at the flip.
   - **True angle:** chi = chi0 + RM λ² of the xcal, fitted to the reporter's
     corrected-data polcheck bins at least 40 MHz above the flip. Per scan where
     a per-channel per-scan polcheck exists (1700804152).
   - **Parallactic angle:** q at the xcal scans, with psi = q − 90°
     (`feed_angle_rotation: -90`). The scan times are:
     - the Xf TIME ± INTERVAL/2 for the one-scan blocks;
     - the per-scan MJDs for 1700804152;
     - for 1696384274 and 1698562253, assumed to be the first and last 600 s of the Xf interval.
   - **Prediction:** CASA's Xf divides each cross hand by the model and weights it by
     |M|². Its branch is therefore the sign of
     S(ν) = Σ_scans w sin(2(chi_model − psi)) sin(2(chi_true(ν) − psi)),
     where XY ∝ P sin(2chi − 2psi) as in `xfparang_qu_solve`.
     chi_model is the `nrao` constant: 33.0° for 3C 286 and −9.6° for 3C 138 (NRAO_XCAL, rotmeas 0).
   - **Angle miss:** the constant offset added to chi_true that puts S's zero at the observed flip.
   - **Control:** [`faraday527-mirror.json`](faraday527-mirror.json) (`mirror`) repeats the prediction
     with −q, the other handedness.
3. Wall time: tables527 0.6 s; faraday527 twice in 4.5 s (glacier, under 100 MB, no lock needed).

## Per-block result

Table 1. What the stored Xf tables show at the flip.

| Block (xcal; scans in Xf) | Flip (SNR min) | Transition | Offset of side fits | Xf SNR at flip / ±60-100 MHz | Default check (`casa`) | `branch: continuous` |
| --- | --- | --- | ---: | --- | --- | --- |
| 1674958555 (3C 286; 1 scan, 591 s) | 702.0 MHz | 688-709 MHz | 153° | 21 / 536, 462 | warns 14 ch, 699.9-706.8 MHz | moves those 14 only; lower band stays flipped |
| 1696384274 (3C 138; 2 scans, 3.9 h) | 681.6 MHz | 682-687 MHz | 173° | 19 / 279, 435 | **silent** | moves 0 |
| 1697172839 (3C 138; 1 scan, 596 s; 0.6.0) | 848.4 MHz | 845-868 MHz | 173° | 29 / 425, 375 | warns 472 ch, 580-861 MHz | moves 580-861 MHz to the upper branch |
| 1698562253 (3C 286; 2 scans, 5.1 h) | 731.2 MHz | 720-734 MHz | 164° | 26 / 1047, 1211 | **silent** | moves 0 |
| 1700804152 (3C 286; 2 scans, 4.8 h) | 746.6 MHz | 748-754 MHz | 172° | 65 / 1636, 907 | **silent** | moves 0 |

Table 2. The angle model and its prediction of the flip.

| Block | Upper-band chi0, RM | Predicted zero of S | Angle miss (CASA q) | Angle miss (control, −q) |
| --- | --- | --- | ---: | ---: |
| 1674958555 | 29.9° − 1.28 rad/m² λ² (rms 0.2°) | 656 MHz | −1.9° | −31.2° (no zero) |
| 1696384274 | −2.5° − 5.15 rad/m² λ² (rms 0.4°) | 708 MHz | 4.3° | 15.8° |
| 1697172839 | −6.7° − 5.03 rad/m² λ² (rms 0.8°) | 857 MHz | 0.7° | −5.5° |
| 1698562253 | 28.0° − 4.66 rad/m² λ² (rms 0.5°) | 621 MHz (lower side predicted unflipped) | −17.4° | −17.1° |
| 1700804152 | scan 2: 29.5° − 3.80 rad/m² λ²; scan 22: 29.8° − 7.25 rad/m² λ² | 778 MHz | 5.0° | −21.2° |

The predicted sign of S is positive (model-consistent) above the flip in all five blocks and negative below it in four.

## Findings

1. **Every flip is a half turn, including 1697172839.**
   - The phase either side lies on two parallel straight lines offset by 153-173°. Their slope is
     the residual cross-hand delay that Xf absorbs: −0.47 to +0.45°/MHz, with the two sides equal
     to 0.02°/MHz. The exception is 1697172839, at 0.45 and 0.69°/MHz, because its upper fit
     starts inside the transition.
   - 1697172839's "full turn across 844-872 MHz" is the transition itself: the phase
     wanders through the 845-868 MHz zero, where the 8 MHz circular coherence drops to 0.17.
     Either side it is a 173° offset on a 0.45°/MHz slope. Its config matches the others in
     every Xf-relevant key, so it needs no second cause.
   - The offsets are not exactly 180°: x → −x across a whole side would leave 7-27° of
     residual next to the transition.
2. **The flip is a zero of the solve's projection, not noise.**
   - The Xf SNR (1/PARAMERR, proportional to |Σ w M* V|) falls in a V to 19-65 at the flip,
     from 279-1636 on both sides.
   - Below the flip the SNR is still large: 1047 in 1698562253 and 1636 in 1700804152. The data
     there are strongly polarised and anti-aligned with the model, not weak.
   - Through the zero, whatever the model lacks (Stokes V, the leakage not yet removed because
     Df is solved after Xf, noise) sets the phase. So the phase turns smoothly over 6-23 MHz,
     with adjacent-channel steps under 90° everywhere except one channel in 1674958555 (108°).
3. **The model's angle is wrong at UHF by a λ² rotation that changes with time.**
   - The reporter's corrected-data chi above the flip follows chi0 + RM λ² to 0.2-0.8° rms.
     For 3C 286, chi0 is 28.0-29.9° in every block, near the model's 33°. The RM is −1.3 to
     −7.3 rad/m², which the `nrao` model (rotmeas 0, angle fixed at its 1.47 GHz value) does not have.
   - In 1700804152 the two scans, 4.8 h apart, give the same chi0 (29.5°, 29.8°) and RMs of
     −3.8 and −7.25 rad/m². A source's RM does not change in hours. This is consistent with
     ionospheric Faraday rotation: daytime scans, 3C 286 below about 29° elevation at MeerKAT.
     The size of that ionospheric RM is not checked here.
4. **That rotation and the parallactic geometry put the flip where it is.**
   - With CASA's parallactic angle, S's zero lands within 0.7-5.0° of angle of the observed
     flip in four blocks. Because λ² changes slowly, the frequency can still be off by 9-46 MHz.
   - The other handedness misses by 5.5-31°. One-scan blocks flip where chi_true(ν) ≡ psi (mod 90°).
   - 1698562253 misses by 17° under both handednesses. Its scan times are assumed, and it has one
     scan-averaged RM. A per-scan RM difference like 1700804152's (3.4 rad/m², 17° per scan at
     731 MHz) is the size of that miss. It needs its per-scan polcheck.
   - The same model with the same source flips at different frequencies: 682 and 848 MHz for
     3C 138; 702, 731 and 747 MHz for 3C 286. That rules out a fixed instrumental or
     source-intrinsic cause.
5. **The upper band is the right branch.** It is where |chi_true − chi_model| is smallest, and
   S is model-consistent there in all five blocks. This matches the reporter's V913 Sco reading
   on 1674958555. The corrected p below the flip agrees:
   - In the two-scan blocks, the polcheck bins fully below the flip fall to 0.14-0.5 %, against
     2.4-3.7 % per scan in 1700804152's scan 22. Opposite-sign U at two parallactic angles
     averages down.
   - the one-scan 1674958555 keeps 2.3-3.0 % with its angle mirrored.
6. **The merged mitigation does not catch this.**
   - The check flags channels that point away from their already-fixed neighbours.
   - A flip that turns over 6-23 MHz at SNR 20-65 is followed channel by channel, so the
     default is silent on 3 of 5 blocks.
   - `continuous` repairs only 1697172839. There the highest-SNR channel sits above the flip
     and the transition has a low-coherence stretch.
   - On 1674958555 it moves only the 14 transition channels, which leaves the lower band flipped.
7. **#458 is a different effect.**
   - H's 873-877 MHz feature (`research/results/xf-h-458`, `research/xf-calwt-458.md`) is a
     few-channel excursion of up to 25° against CASA, which followed the solve weights.
   - These are half turns with a V-shaped SNR zero.
   - For a single scan (1674958555, 1697172839), every row has the same sign of
     sin(2(chi − psi)): the parallactic angle changes by at most 2.3° over the scan. Positive weights,
     xf_calwt included, cannot change S's sign. They can only move the transition by a few
     channels.
   - For two-scan blocks, reweighting the scans moves the zero, not the effect.

## What could not be done, and what would decide

- **CASA polcal (step 2) needs:**
  - the xcal rows of each block's MS (DATA, FLAG, WEIGHT/SIGMA, ANTENNA, FEED, FIELD) with the
    flags at solve time;
  - the pre-applied K, G, B, Gpol and Kcross tables. `calibrate-tables.txt` lists them, but the
    bundle does not ship them.
  
  rang's Xf is CASA's estimator (`research/c6-polterms.md` section 6). On UHF H, with CASA's
  tables and `xf_calwt`, it reproduced CASA's Xf to a 0.005° median (`research/xf-calwt-458.md`
  section 1). CASA is therefore expected to flip at the same channels. That is not measured here.
  c6 section 6 item 1 already saw the same mechanism on one simulated scan: where the model's U' passes
  through zero, the leakage dominates the cross hands.
- **1697172839 with 0.7.0 defaults (step 3)** needs the same MS rows; `xf_calwt` changes only the
  solve weights. Finding 7's argument says it cannot remove the flip.
- **What would decide:**
  - **(a)** S computed directly per scan and channel from the xcal visibilities: does its sign
    change at the flip, and does a model with chi_true per scan remove the flip?
  - **(b)** Per-scan ionospheric RM for the five epochs (IONEX TEC with RMextract or ALBUS),
    compared with the RMs in table 2. If (b) matches, ionospheric Faraday rotation is
    confirmed as the cause.
  - **(c)** Per-scan per-channel polcheck for 1698562253.
  
  None of these was fetched.
- **Possible remedies, for the owner (not implemented):**
  - a polarisation model that carries the calibrator's λ² rotation per scan, which removes the cause;
  - a branch rule anchored at the top of the band that detects a half turn by comparing line fits
    either side, not single-channel steps.
  
  `Xfparang+QU` takes its angle from the data, but it fixes its branch by arctan's convention.
  It is not a remedy by that fact alone.
