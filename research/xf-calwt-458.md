<!-- SPDX-License-Identifier: MIT -->
# Xf with `calwt` by default? (issue #458)

Status: **proposal, frozen 2026-12-15** before the smoothness read of
section 3. No pipeline code changes on this branch: `calibrate.xf_calwt`
exists since task xf-gap (default false, off byte-identical). Results go
under "Measured result"; nothing above it changes except by a dated,
labelled amendment.

## 1. What is known

- **xf-gap (2026-11-17, simulated, noiseless 3C 286).** `xf_calwt` brings
  rang's Xf to CASA's (0.054° → 0.012° held out). Against the simulated truth
  it is slightly worse (fit residual 0.102° → 0.108°, held4 0.114° → 0.119°),
  so the owner kept the default off: "the default should follow the truth,
  not the oracle" (`research/xf-gap.md` section 9).
- **#458 (2026-12-15, real data, held-out UHF run H).** The 873-877 MHz Xf
  step of H against CASA is the weighting: with `xf_calwt` the step against
  CASA's polcal on the same tables goes from 24.9° to 0.91° (max), the
  853-913 MHz channels over 2° from 153 to 0, and on CASA's tables rang
  reproduces the stored CASA Xf to 0.005° median. `average_time` and the
  model move nothing (`results/xf-h-458/README.md`, "4b measured";
  `rscore.json`).
- **Shape.** `rang-calwt − stored rang` is +2 to +4° up to 875 MHz, then
  −2.6, −4.5, −10.4, −10.9, **−25.2** (876.30 MHz), −10.4, −5.7° and back to
  ≈ −1° by 878 MHz (`rsigned.json`). A one-channel 25° feature is not a feed
  property; it reads as a few noisy cells (interference, or a dish with a low
  gain there) that the unweighted solve counts as much as good ones.
- **Why the simulation could not see it.** xf-gap's data were noiseless with
  near-unit gains, so the weights only moved the bias from model errors.
  `calwt` is the noise weighting of the corrected data (weight × |G|²·⟨|B|²⟩
  per antenna and hand); its benefit appears only with noise that differs
  between antennas, which real data has and the simulation did not.

## 2. The question

Should `calibrate.xf_calwt` become the default? The truth on real data is
not known, but Xf is smooth in frequency (feed cross-hand phase plus a
residual delay), so a narrow excursion in one arm's Xf alone is an error
of that arm. Section 3 reads which arm has it.

## 3. Rule (frozen before the read)

Script `results/xf-calwt-458/smooth458.py GATE_R RUN MS` on H's stored tables and the
xf-h-458 arms (`rarms/<arm>/Xf`, still in the nash run root). For each Xf
table, first unflagged row: the adjacent-channel phase step |arg(x[j+1] /
x[j])| over pairs of kept channels (score458's kept set). R = the maximum
step in 873-877 MHz divided by the 99th percentile of the steps in
580-853 MHz (the same table's own channel-to-channel scatter).

- **S1:** `rang-calwt` R ≤ 2 (no feature in the window with calwt).
- **S2:** `rang-gate` R > 2 (the feature is in the off arm's own Xf, not
  in CASA's).
- **S3:** stored CASA R ≤ 2.

Outcomes:
1. S1, S2, S3: the off arm carries the feature. Propose the default flip
   to the owner, with the xf-gap truth cost (0.006° residual on noiseless
   simulation) stated next to it.
2. S1 and S3 but not S2: the feature is in CASA's Xf and rang-calwt alike or
   in neither; no evidence on smoothness either way. Keep the default off;
   the option waits on the batch list.
3. Otherwise (S1 or S3 fails): both weightings leave a feature; open a
   follow-up on the 876 MHz cells before any default change.

The 2 is chosen before any read: a channel step twice the band's own 99th
percentile is a feature; this is not tuned on data.

## 4. Batch list

The option gets a row in `batch-list.yaml` (`xf-calwt`, stage calibrate),
so the next batch run carries it. The batch scorers read images, not Xf,
so the batch run checks "not worse" on the images; the Xf claim itself is
read by section 3 on H.

## Measured result

(not yet read; the read needs the nash run root, about a minute.)
