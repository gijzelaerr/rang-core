# Flagging channel-averaged calibrators (cal-avg-flag)

Status: **frozen 2026-12-06**, before the code that tests it is committed.
Later changes are dated and labelled post hoc. Branch `cal-avg-flag`.
Measured 2026-12-06 (section 8): **no pass, recorded as null**. WM restores survival and the
solve on ESO 11 and passes (a) and (b), but fails (c) on antenna-local RFI;
M fails (b) and (c). Default stays `none`; the option is experimental.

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

Measured 2026-12-06 on nash (8 slots each under the heavy lock, nice 19),
extension built at 3ac4994e (`rang.core_flag.subtract_calibrator_model`, the
Rust kernel; the later commit changes tests and comments only). Receipts:
`research/results/cal-avg-flag/measure/<set>-<scan>.json`, the rule applied by
`evaluate.py` into `evaluate.json`. Fractions are of cross cells; "fails" is
the survival proxy of section 2 (antennas failing in some 60 s interval).
N is the native fraction; the N fraction expanded to the 8x grid is in the
JSON (`fraction_on_a8_grid`).

### 8.1 Fraction and survival

| scan | N | T | M | WM | fails N / T / M / WM |
| --- | ---: | ---: | ---: | ---: | --- |
| ESO 137 scan 11 | 90.7 % | 97.1 % | 74.1 % | 63.9 % | 1 / 11 / 1 / 1 |
| E2-N 1 (J0408-6545) | 63.4 % | 60.5 % | 73.8 % | 58.7 % | 0 / 0 / 0 / 0 |
| E2-N 2 (3C286) | 70.6 % | 78.8 % | 75.0 % | 57.4 % | 0 / 0 / 0 / 0 |
| E2-N 3 (gain cal) | 62.0 % | 61.7 % | 80.3 % | 59.2 % | 0 / 0 / 0 / 0 |
| E2-N 4 (gain cal) | 61.0 % | 61.8 % | 81.9 % | 59.1 % | 0 / 0 / 0 / 0 |
| D 2 (UHF) | 82.8 % | 80.7 % | 26.1 % | (= M) | 0 / 0 / 0 |
| D 3 | 60.1 % | 68.1 % | 29.2 % | (= M) | 0 / 0 / 0 |
| D 5 | 52.4 % | 63.0 % | 22.5 % | (= M) | 0 / 0 / 0 |
| D 10 | 32.0 % | 30.4 % | 19.5 % | (= M) | 0 / 0 / 0 |

On D there is no width-scaled strategy, so T is the UHF strategy as it is and
WM is T plus the model, which is the M arm. Solve on ESO 11 (6.4,
`cal_gain.solve`, calmode ap, 60 s, minblperant 4): T keeps 50 of 61 antennas
in every interval (49 antenna-intervals lost), WM 60 of 61 (7 lost, the one
antenna N also loses). T reproduces the problem on held-out data (11 failing
antennas against N's 1).

### 8.2 Recall (6.3), pooled over ESO 11 and E2-N 1-4, gated convention

Recall / chance (the arm's clean-data fraction on the eligible native cells)
and recall minus chance:

| morphology | N | T | WM | M |
| --- | --- | --- | --- | --- |
| narrowband | 0.946 / 0.418 = 0.528 | 0.984 / 0.574 = 0.410 | 0.944 / 0.288 = 0.656 | 0.948 / 0.562 = 0.386 |
| time-burst | 0.882 / 0.417 = 0.465 | 0.988 / 0.561 = 0.427 | 0.999 / 0.292 = 0.706 | 0.999 / 0.569 = 0.430 |
| antenna-local | 0.805 / 0.417 = 0.388 | 0.891 / 0.576 = 0.316 | 0.432 / 0.287 = **0.145** | 0.472 / 0.560 = **-0.089** |
| single-baseline | 1.000 / 0.421 = 0.579 | 0.986 / 0.555 = 0.432 | 0.906 / 0.297 = 0.609 | 0.880 / 0.573 = 0.307 |
| pooled | 0.891 / 0.418 = 0.473 | 0.962 / 0.570 = 0.391 | 0.830 / 0.289 = 0.541 | 0.842 / 0.564 = 0.278 |

F1's shared-phasor convention gives the same picture (WM antenna-local 0.094
against N's 0.319; pooled 0.525 against 0.415); `evaluate.json` has both.

### 8.3 The rule

- **WM**: (a) passes (fails never above N or T; solve 60 against T's 50);
  (b) passes on every scan (tightest E2-N 4, 59.1 % against a bound of 66.0 %
  with N native, 59.6 % with N on the averaged grid); (c) fails on
  antenna-local (0.145 against N's 0.388 - 0.10 = 0.288), passes pooled
  (0.541 against 0.423) and on the other three morphologies.
- **M**: (a) passes; (b) fails on E2-N 1, 3 and 4 (73.8-81.9 % against
  bounds of 66.0-68.4 %, on either N grid); (c) fails pooled (0.278 against
  0.423) and on narrowband, antenna-local and single-baseline.

**Outcome: no pass.** WM fails (c) only, M fails (b) and (c): section 7 does
not name this combination ("both fail on (c) only" is false for M, "both fail
(a) or (b)" is false for WM). Recorded as **null** on the coordinator's
word (2026-12-06); a partial reading would give the same action:
`flag.calibrator_model` stays `none` by default, is not recommended, and is
documented as experimental. With a stock strategy file `mode: smooth` is the M arm, which
on E2-N 1, 3 and 4 flags 74-82 % where native flags 61-63 %.

### 8.4 Observations (post hoc, 2026-12-06; not part of the frozen rule)

- WM restores survival and the gain solve on ESO 11 and lowers the flagged
  fraction below N on every L-band scan, but it loses more than half of the
  antenna-local RFI (recall 0.43 against 0.81). A plausible cause, not tested:
  RFI that persists on all baselines of one antenna has the a(t) S(f) form
  per baseline and goes into the model.
- D (UHF, do-no-harm): M passes (b) by the letter, but it flags 20-29 % where
  N flags 32-83 %; with no recall measured on D that is not evidence of no
  harm. N is 52-83 % on D scans 2, 3 and 5, so section 2's "no over-flagging
  seen" on D scan 1 does not carry over to them.
- Section 2's model columns came from `calflag.smooth_model`, a NumPy model
  that fills flagged and absent cells with `nan + 0j`, so zeros entered its
  imaginary medians; the kernel does not. The kernel on ESO scan 9
  (`measure/eso-9-section2-rerun.json`, no injection): N 89.7 % (1 fail),
  T 96.3 % (6), M 71.0 % (1), WM 60.1 % (1), against section 2's 79.9 % (1)
  and 64.3 % (1) for the model columns. Section 2 is left as written.
- Hole filling (section 2 diagnosis, `diag/eso-9-fill.json`): on ESO 9,
  filling only the cells the averaging left empty with that NumPy model and
  subtracting nothing gives 81.8 % with the unscaled strategy and 71.5 % with
  the width scaling (against 98.5 % and 96.3 % without the fill). The empty
  cells are a large part of the over-flagging; not tested on held-out data.
- Kernel limits found while fixing its tests: the running-median window is
  truncated at the band edges (bias within width/2 channels of each edge),
  and the real and imaginary medians taken apart are exact for a rank-one
  baseline only while the gain phase does not wind (1 rad over a scan leaves
  a few per cent of |V|); raw-phase calibrators such as ESO 137's wind.
- Follow-ups for the owner, none started: a complex-robust rank-one fit
  (phase-aligned or iterated a(t)/S(f)); an antenna-local guard (fit the
  model on baselines without the antenna, or cap a(t) changes); hole filling
  alone as its own proposal; recall on UHF D.

### 8.5 Cost

Wall time per measurement (8 threads, nash): ESO 11 with injection and solve
64.0 min (49.7 GB peak), E2-N 1 and 2 22.6 min (16 GB), E2-N 3 and 4 5.4 min
(3.2 GB), D 3.4-14.7 min (8-38 GB, no injection). The model adds 0-25 % to
a Tricolour pass on the averaged data (ESO 11: T 25.0 s, WM 30.9 s; D 10:
T 55.4 s, M 63.1 s; the native pass N is 7-8x longer). Rows in
`research/tool-timings.md`.
