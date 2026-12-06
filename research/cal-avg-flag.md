# Flagging channel-averaged calibrators (cal-avg-flag)

Status: **frozen 2026-12-06**, before the code that tests it is committed.
Later changes are dated and labelled post hoc. Branch `cal-avg-flag`.

## 1. Problem

The ESO 137 showcase (research/eso137-showcase.md) and research/calinterp-edge.md
flag 8x channel-averaged calibrator scans with rang's Tricolour port (CARACal's
L-band calibrator first pass) and get 96-97 % flagged where the input was 54 %
(of the averaged cells); antennas fall under `minblperant=4` and lose their
target solutions.

## 2. Exploration (seen data; not a result)

Scripts: `research/results/cal-avg-flag/{extract,calflag,diag}.py`, run on nash
(run root `~/rang-data/outputs/20261205-cal-avg-flag/`). Fractions are of cross
cells; "fails" = antennas with fewer than 4 baselines longer than 150 m holding
an unflagged parallel-hand cell in some 60 s interval (the survival proxy).
The native arm (N) reproduces each data set's stored rang flags to 0 differing
cells (D, E2-N) and the showcase's averaged flags exactly (ESO, 0.963256).

| scan | strategy | N native | A8 | A8 + Ws widths | A8 + model 16 MHz | A8 + Ws + model |
| --- | --- | --- | --- | --- | --- | --- |
| ESO 137 scan 9 (raw phases, pol/I 1.03) | L firstpass | 89.7 % (1 fail) | 98.5 % (11) | 96.3 % (6) | 79.9 % (1) | 64.3 % (1) |
| E2-N scan 14, J1939 (phased, pol/I 0.03), + known RFI | L firstpass | 63.9 % (0) | 87.3 % (1) | 63.6 % (0) | 73.2 % (0) | 56.8 % (0) |
| D scan 1, 1934-638, UHF | UHF firstpass | 29.2 % (0) | 25.7 % (0) | - | 19.3 % (0) | - |
| D scan 1, L strategy | L firstpass | 35.9 % (0) | 44.3 % (0) | 25.4 %* | 29.4 % (0) | - |

\* frequency widths divided by 8 (W), not Ws.

Controls on ESO scan 9: adding noise to restore the native S/N (97.8 %), the
fractional threshold (97.4 %) and the width scaling alone (96.0-96.3 %) do not
fix it. Cause, as far as seen: (1) the strategy's windows are in channels, so
8x averaging makes every window 8x wider in MHz (dominant on phased E2-N data);
(2) on raw-phase calibrators the "polarisation" window holds leaked Stokes I
(|Q|,|U|,|V| about |I|), a bright smooth spectrum whose structure the
uvcontsub and SumThreshold stages read as RFI once 85 % of the band is already
flagged. Removing a smooth rank-1 calibrator model (a(t)S(f) per baseline and
correlation) before thresholding is the lever on (2); scaling widths on (1).

## 3. Hypothesis

On 8x averaged calibrator scans, subtracting a smooth calibrator model before
the flag strategy (`flag.calibrator_model: {mode: smooth, width_mhz: 16}`)
brings the flagged fraction back to or below the native rate, keeps every
antenna above `minblperant`, and does not lose injected RFI relative to the
native run.

## 4. Arms (all on the same averaged data, the same strategy file)

- **N**: native resolution, today's strategy (reference).
- **T**: 8x averaged, today's strategy with the showcase's width scaling (Ws:
  `[1,2,4,8]` time/freq windows kept, frequency windows of 32-128 channels and
  `spike_width_freq` divided by 8, `freq_extend` 1). This is what the showcase
  runs. Where a data set has no Ws file (D, UHF strategy), T is the unscaled
  strategy.
- **M**: T's strategy file without width scaling, plus the model.
- **WM**: T (Ws) plus the model.

The candidate is WM; M is reported and is the fallback if WM fails.

## 5. Data (held out; not used in section 2)

On nash, copies in the run root:

- ESO 137 `ms1_primary.zarr` scan 11 (MAIN_5), built with the showcase's
  build-avg weighting, L firstpass + known RFI (as the showcase).
- E2-N scans 1 (J0408-6545), 2 (3C286), 3 and 4 (gain calibrator), L firstpass +
  known RFI, averaged here (weighted).
- D (UHF gate) scans 2, 3, 5 and 10, UHF firstpass: fraction and survival only
  (no over-flagging seen; a do-no-harm check).

## 6. Measurements

1. Flagged fraction of cross cells, input fraction, and N's fraction expanded
   to the averaged grid (an averaged cell is flagged when all its native cells
   are).
2. Survival proxy (section 2) per scan and arm.
3. Recall: F1's four `inject_mask` morphologies (narrowband, time-burst,
   antenna-local, single-baseline) at 10 sigma_b, occupancy 0.005, seeds 19,
   20, 21, injected at native resolution with an independent phase per
   correlation (the gated convention; F1's shared phasor is reported too).
   N flags the native injected data; T, M and WM flag its 8x average; their
   flags are expanded to native cells. Recall = flagged injected cells / injected
   cells, over cells unflagged in the input, pooled over seeds; and the same
   minus the arm's fraction on the clean data (chance level).
   On ESO 11 and E2-N 1-4.
4. A real solve: `rang.cal_gain.solve` (calmode `ap`, 60 s, `minblperant=4`,
   `casa_rules`, unit model) on ESO scan 11 with T's and WM's flags; antennas
   with a solution in every interval.

## 7. Decision rule (frozen)

WM passes if all hold:

- (a) survival: on every held-out scan its failing antennas are at most N's
  and at most T's; and in the solve (6.4) it keeps at least as many antennas as
  T.
- (b) fraction: on ESO 11 and E2-N 1-4, at most N + 0.05 or at least half of
  the T - N gap closed, whichever is larger; on D scans at most max(N, T) + 0.05.
- (c) recall (pooled over the ESO and E2-N scans): recall minus chance at least
  N's - 0.05 pooled over morphologies and N's - 0.10 per morphology (F1's R1 and
  R1m margins, with N as the reference).

Outcomes:

- WM passes: `calibrator_model: smooth` is recommended for averaged
  calibrators; the **default stays `none`** (the owner decides; the gain-hash
  gate must be unchanged with the default).
- WM fails, M passes: the same with M.
- Both fail on (c) only: report as partial (the model trades recall for
  survival), code stays opt-in and documented as experimental.
- Both fail (a) or (b): null; the code stays off by default and the note says so.
- If T does not lose antennas on ESO 11 (the problem is not reproduced on held
  out data), say so; the outcome is then judged on (b) and (c) only.

## 8. Results

(to be filled from `research/results/cal-avg-flag/measure-*.json`)
