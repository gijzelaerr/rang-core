# skip-filled-b: Xf, Df and KCROSS without B's gap-filled channels (issue #92)

Branch `skip-filled-b` from main dfdeffbd. **Status at freeze (2026-12-10):
proposed; nothing new implemented or measured.** Results go under "Measured
result"; nothing above it changes except by dated, labelled amendment.

Owner decision, 2026-12-10: `skip_filled_b` stays opt-in, off by default and
byte-identical when off. Measure UHF Xf on and off against CASA on the
unfilled channels. If the p95 lands near the predicted ~0.7°, the coordinator
makes it the default in a later step. This task does not flip the default.

## 1. What exists and what this task adds

- **On main (df-core, 98172f21).** `skip_filled_b: true` on Xf and Df flags
  their solutions after the solve, in the channels where a pre-applied B is
  interpolated (`rang.cal_bandpass.filled_channels`: a flagged solution of a
  receptor that has an unflagged one in some channel, any antenna, or a
  channel B's `fillgaps` filled). The step records the channels.
  - On dev-cal it flagged 230 of 1,024 channels in Xf and Df.
  - No Xf value changed. Df changed by at most 1.7e-8 in |D| outside the
    mask (float32 rounding through the Xf pre-apply).
  - Every other table was byte-identical.
  - No CASA comparison was run, and KCROSS was not covered
    (`research/results/df-core/README.md`).
- **Added here.**
  1. `skip_filled_b` on KCROSS. Unlike Xf and Df, the mask enters the fit:
     the filled channels are flagged in KCROSS's data before the FFT. A
     changed delay moves every Xf channel.
  2. B writes its filled mask beside its table (`<B>.filled.json`, outside
     the table directory), and only when a later term has
     `skip_filled_b` on. Off, the run directory is unchanged.
  3. Rust and Python tests, the option's documentation, and `docs/cli.md`.
  4. The UHF measurement below.

## 2. Hypothesis

D's Xf p95 against CASA (10.7°, gate row ≤ 2°) comes from channels where
1934-638 has no B solution and the chain Xf is solved through is gap-filled:
925-962 MHz and 571-580 MHz (`research/uhf-3b-diag.md` section 2). Neither
arm's value there is supported by a B solution.
- **Prediction (uhf-3b-diag):** without 925-962 MHz the p95 is 0.73°.
- **Expectation here:** with Xf's solutions flagged in rang's own B-filled
  channels, the p95 over channels unflagged in both arms falls to about
  0.7°, and the median stays at or below the gate's 0.5°.

This is a selection, not a better solve: Xf's values do not change with the
option (section 1). The question is whether the channels it removes are the
ones that carry the miss, and how much band it costs.

## 3. Data

- **Primary: UHF gate run D** on nash, read only:
  `~/rang-data/outputs/uhf-gate-20261126/D/R`. Rang's tables are in
  `rang-run/calibrate/` (wheel 5ea3a37d) and CASA's in `casa/tables/`.
  The channel frequencies come from `D/1752418159.ms/SPECTRAL_WINDOW`.
  - 4,096 channels of 132.8 kHz.
  - B solved per 1934-638 scan (2 slots × 63 antennas) with `fillgaps` 0.
  - Xf pre-applies K, G, B, Gpol, Kcross; Df pre-applies K, G, B, Kcross, Xf.
- **Held out: UHF gate run H**, the same files under `H/R`. It is scored by
  the same rule but does not decide. Gate reading: Xf median 0.695°, p95
  5.33°, n 3,605.
- **dev-cal** (`~/rang-data/dev-fixtures/dev-cal`, 1,024 channels, D's
  calibrators) for the engineering checks and the KCROSS arm (section 6).
  It has no CASA arm.

## 4. Arms (D and H)

| Arm | What | How |
| --- | --- | --- |
| off | rang's Xf (and Df) as run in the gate | the stored table |
| **on** | `Xf.skip_filled_b` and `Df.skip_filled_b` on, KCROSS off | the branch's `cal_chain._skip_filled_b` (the function the run calls after the solve) applied to the stored Xf and Df tables, with the stored B and `fillgaps` 0 (`b_filled` empty) |
| on-all (secondary) | as on, with the all-antennas rule: a channel counts when every live receptor is interpolated | table level; declared secondary, decides nothing |
| control | off, scored only on the channels the on arm keeps | must equal on exactly |

- **Why table level, not a re-solve.** For Xf the option is a flag after
  the solve, and the solve does not read its own flags. So the on table is
  the off table with the mask's channels flagged. Main's df-core run showed
  exactly that on dev-cal. Checked again here on dev-cal (section 6).
- **Off-arm caveat.** The off arm was made by wheel 5ea3a37d, not by this
  branch. Xf code between them changes no Xf value on dev-cal (df-core;
  section 6 re-checks the branch against main).
- **Df caveat.** Its on arm here ignores the ≤ 1.7e-8 rounding that the
  Xf pre-apply's new flags cause; that is three orders below Df's limits.
- **KCROSS's option is not in the on arm.** It changes the delay and
  therefore every Xf channel, and would confound the selection with a solve
  change. Section 6 measures it separately.

## 5. Oracle, metric, frozen tolerance and decision rule

- **Oracle.** CASA 6.7.6.14's Xf and Df from the gate's CASA 3b arm
  (`casa/tables/Xf`, `casa/tables/Df`, made by `e2n_casa3b.py`), the
  reference path `uhf-3b-diag.md` used.
- **Metric (the gate's 3b Xf row).** Xf holds one value per channel, equal
  on every antenna. Take |arg(x_rang / x_CASA)| in degrees over the channels
  unflagged in both arms (row 0, receptor 0, as
  `results/uhf-3b-diag/xb.py`); report n, median, p95 and max. The Df guard
  is the gate's 3b Df row: |D_rang − D_CASA| over cells unflagged in both,
  median and p95.
- **Validity.** The off arm through this scorer must reproduce the gate's
  D reading: median 0.179°, p95 10.7° (3 significant figures), n 3,597
  exactly. Otherwise the measurement is void and reported as such. The
  control must equal the on arm exactly.
- **Mask rule.** Any antenna, as merged on main, decides. All-antennas is
  the secondary arm only.

**Decision rule (D, the on arm):**

| Outcome | Condition | Meaning |
| --- | --- | --- |
| **A, as predicted** | p95 ≤ 1.0° and median ≤ 0.5° | lands near the predicted ~0.7°; the coordinator may make it the default |
| **B, meets the gate row only** | 1.0° < p95 ≤ 2.0° and median ≤ 0.5° | meets 3b Xf but not the prediction |
| **C, not met** | p95 > 2.0° or median > 0.5° | the filled channels do not carry the miss |

**Frozen side conditions, reported with the outcome:**
- **Cost.** n_on / n_off (n_off = 3,597). If the on arm keeps fewer than
  75 % of the off arm's compared channels, the outcome is labelled "by
  excision" whatever its letter. The cost is then the coordinator's call.
- **Df guard.** Df on stays within the gate's 3b Df row (median ≤ 1e-3,
  p95 ≤ 5e-3). If Df met the row off and misses it on, that is reported as
  a regression beside the outcome.
- **Held-out H.** H is scored by the same rule and reported. It does not
  change D's outcome.
- **What was removed.** The table lists how many of the off arm's channels
  over 2° the mask removes, and how many it keeps, by band.

**What this does not claim.** CASA's value in the removed channels also
comes from a gap-filled chain, so the comparison there says nothing about
truth. Flagging them removes solutions no B supports; it does not make the
kept ones more accurate. No visibilities are read and nothing is imaged.

## 6. Engineering checks and the KCROSS arm (dev-cal, CLI)

These use `tools/dev_bench.py dev-cal` through `rang-core calibrate`, on
nash under the heavy lock (8 slots, `--threads 8`, nice 19, ionice -c3).
Venvs are built from main dfdeffbd and from the branch in the run root
`~/rang-data/outputs/20261210-skip-filled-b`.

1. **Off is byte-identical.** The branch against main gives
   `differences: []`.
2. **Xf and Df on.** Flags change only in the mask's channels, and no Xf
   value changes. Every table before Xf, and Kcross, is byte-identical to
   off. The receipt lists the channels, and `B.filled.json` holds the same
   ones.
3. **KCROSS on, plus Xf and Df on.** Reported: the KCROSS delay on and off
   (ns), the change in Xf (degrees, median, p95, max over channels unflagged
   in both), and the change in Df.
   - This is descriptive. dev-cal has no CASA arm, and its averaging is
     `tools/dev_fixtures.py`'s, not CASA's, so no quality claim is made for
     KCROSS.
   - A KCROSS re-solve on D against CASA's Kcross is not in this protocol.
     No CLI path re-solves a subset of terms, and D's MS has passed
     calibrate (apply, selfcal, restored flags). It is left as a follow-up
     if the coordinator wants KCROSS's option in a default.

## Measured result

Not yet measured.
