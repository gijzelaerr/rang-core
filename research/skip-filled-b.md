# skip-filled-b: Xf, Df and KCROSS without B's gap-filled channels (issue #92)

Branch `skip-filled-b` from main dfdeffbd. **Status now (2026-12-10):
implemented and measured. D: outcome A (Xf p95 10.7° -> 0.52°, median
0.156°, 88 % of channels kept); held-out H: outcome C (p95 5.33° -> 2.10°,
median 0.587°); Df row met in every arm. dev-cal (section 6): off
byte-identical to main; on changes only the mask's channels (and Df by
float32 rounding); KCROSS on moves Xf by up to 0.86° (descriptive). H's
remainder is issue #458.** The default is unchanged (off).
**Status at freeze (2026-12-10): proposed; nothing new implemented or
measured.** Results go under "Measured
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

2026-12-10, nash. `score.py` ([results/skip-filled-b/](results/skip-filled-b/),
receipts `score-D.json`, `score-H.json`) with the branch's wheel (`venv-branch`,
commit f68b5306; score.py at 1e8c3604, which only moves an import), under the
heavy lock (1 slot, 4 GB), nice 19, ionice -c3. It reads tables only: 15 s
(D) and 7 s (H), peak RSS 0.6 GB.

### D (decides)

| Arm | n | median (°) | p95 (°) | max (°) |
| --- | ---: | ---: | ---: | ---: |
| off (gate as run) | 3,597 | 0.179 | 10.67 | 179.9 |
| **on** (any antenna) | **3,170** | **0.156** | **0.517** | **2.15** |
| control (off on on's channels) | 3,170 | 0.156 | 0.517 | 2.15 |
| on-all (secondary) | 3,368 | 0.166 | 0.625 | 174.6 |

- **Validity:** the off arm reproduces the gate (0.179°, 10.7°, n 3,597
  exactly). The control equals the on arm exactly, so the option changes no
  Xf value.
- **Outcome A** (p95 ≤ 1.0°, median ≤ 0.5°), as predicted: 0.52° against
  the predicted ~0.7°.
- **Cost:** 925 of 4,096 channels in the mask (727 by the all-antennas
  rule); 427 of the 3,597 compared channels removed, so 88.1 % kept, above
  the 75 % bar (not "by excision"). Xf gains 26,901 flagged parameters and
  Df 3,116.
- **What was removed, by band (MHz):** 571-580: 54; 900-925: 23; 925-962:
  193 (all of them); 962-1050: 157. Of the off arm's 224 channels over 2°,
  223 are removed; the one kept is 578.80 MHz (2.15°).
- **On by band:** 580-900 median 0.143°, p95 0.563° (n 2,409, unchanged);
  962-1050 p95 0.343° (n 505); the 11 channels left in 571-580 have median
  1.25°, p95 2.06°.
- **Secondary (all antennas):** p95 0.625° but max 174.6°; it keeps
  channels where some antennas are bridged, including part of the GSM-900
  tail. It decides nothing.
- **Df guard:** met in every arm. Off 2.07e-4 / 7.35e-4 (median / p95),
  on 2.06e-4 / 7.10e-4 (max 0.0120 -> 0.0043), on-all 2.07e-4 / 7.30e-4.

### H (held out, reported, does not decide)

| Arm | n | median (°) | p95 (°) | max (°) |
| --- | ---: | ---: | ---: | ---: |
| off (gate as run) | 3,605 | 0.695 | 5.33 | 46.3 |
| **on** | **3,106** | **0.587** | **2.10** | **22.9** |
| on-all | 3,377 | 0.649 | 2.24 | 22.9 |

- Validity holds (the gate's 0.695°, 5.33°, n 3,605); the control equals
  the on arm.
- **By the same rule H is outcome C:** the median is above 0.5° and the
  p95 above 2°. The p95 more than halves (5.33° -> 2.10°).
- The mask (989 channels; 86.2 % of compared channels kept) removes 231 of
  H's 409 channels over 2°. **The 178 it keeps lie in 853-912 MHz**, which
  have a B solution in H; there the median is 0.47° and the p95 2.27° over
  580-900 MHz.
- H's median is raised across the band: 900-925 MHz 1.25°, 962-1050 MHz
  1.10°, 1050-1088 MHz 1.59°, against 0.18-0.19° on D. That is not a
  gap-fill effect, and its cause is not diagnosed here.
- Df met in every arm on H too (on 2.23e-4 / 7.38e-4).
- Added 2026-12-10: H's remainder (the 853-912 MHz miss and the raised
  median) is filed as issue #458.
- Added 2026-12-15: #458's swap arms ([results/xf-h-458/](results/xf-h-458/README.md))
  show the 853-912 MHz miss is not in the values of B, Kcross or K, G,
  Gpol (CASA's solve on all of rang's tables leaves none of the 178); it
  arises on rang's side of the solve. The raised median comes from the
  tables, mostly Kcross.

### Reading

- On D the filled channels carry the Xf miss: removing them gives the
  predicted p95, and no kept channel changes.
- On H they carry part of it. H has a second miss in channels with a B
  solution (853-912 MHz, and a raised median), which this option cannot
  touch.
- What the option buys is the removal of solutions no B supports. It does
  not make the kept ones agree better with CASA. That is the frozen caveat,
  and the control confirms it.

### dev-cal (section 6)

Written 2026-12-10, after the D and H results above; post hoc only where
labelled. Receipts in [results/skip-filled-b/dev-cal/](results/skip-filled-b/dev-cal/):
the `dev_bench.py` receipts and logs of each run (`bench/`), the stage
summaries, resolved configurations and `B.filled.json` files (no tables, no
MS), and the comparisons (`cmp/`, driver `cmp/run.sh`).

- **Runs.** `nash.sh bench` on nash, each run under the heavy lock (8 slots,
  24 GB), `--threads 8`, nice 19, ionice -c3, nash shared with other jobs.
  main-1 used venv-main (main dfdeffbd); off-1, on-xd-1 (Xf and Df on) and
  on-kxd-1 (KCROSS, Xf and Df on) used venv-branch, built at f68b5306. The
  only code change from f68b5306 to the branch head is the explicit
  `newline="\n"` in `cal_chain._write_filled`: a no-op on Linux, reached
  only with the option on.
- **Comparisons.** `df-core/compare_92.py` (every table of `run/calibrate`:
  FLAG and CPARAM bits per channel, PARAMERR, SNR, TIME, antennas) and
  `kx.py`, both from the branch, with venv-branch, under the heavy lock
  (1 slot, 4 GB), nice 19, ionice -c3: 0.4-7.9 s each, peak RSS 0.05 GB.

**1. Off is byte-identical.** off-1 against main-1: `dev_bench.py --expect`
gives `differences: []` (`bench/off-1/bench.json`, `bench/off-1.out`: every
table and report of the stage, and the MS after it). `compare_92` main-1
against off-1 agrees: no bit differs in any of the 10 tables. Neither off
run writes `B.filled.json`.

**2. Xf and Df on (on-xd-1 against off-1).**
- K, G, B, Gsec, F, F.append, Gpol and Kcross: byte-identical.
- B is interpolated in 230 of 1,024 channels by the any-antenna rule (181
  by the all-antennas rule): 0-64, 712-802, 905-922, 933-937, 973-1023, the
  same 230 as df-core on main.
- Xf: flagged in all 230 (106 of them newly, 6,678 parameters); no flag
  changes outside them, and no Xf value changes in any bit
  (`param_changed_cells` 0). `kx.py` reports a largest Xf phase change of
  1.5e-6° here; that is rounding in its complex division, not a value
  change.
- Df: flagged in all 230 (5,872 parameters newly flagged, 200 channels
  changed). Its flags change only there. Its values change outside them by
  at most 1.67e-8 in |D| (p95 2.3e-10), with PARAMERR and SNR moving with
  them: the float32 rounding through the Xf pre-apply that section 4's Df
  caveat expected (df-core: 1.7e-8).
- Receipts: the summary's `skip_filled_b` steps for Xf and Df, and
  `B.filled.json`, list the same 230 channels as the mask `compare_92`
  computes from B (compared as lists: equal).
- Additional, post hoc: main-1 against on-xd-1 gives the same table-by-table
  result as off-1 against on-xd-1.

**3. KCROSS, Xf and Df on (on-kxd-1 against off-1).** Descriptive; dev-cal
has no CASA arm, and no quality claim is made.
- Kcross delays: 0.1253 / 0.1793 ns off, 0.1315 / 0.1732 ns on (largest
  change 0.0062 ns). Kcross's receipt step lists the same 230 channels.
- Xf, over parameters unflagged in both (n 49,959 cells, rows × channels):
  phase change median 0.244°, p95 0.539°, max 0.861°. Xf is flagged in all
  230 mask channels; 899 channels change in all.
- Df, over cells unflagged in both (n 99,918): |ΔD| median 3.9e-6, p95
  2.6e-5, max 2.3e-4: a solution change, not rounding (arm 2: at most
  1.7e-8), and the p95 two orders below the gate's Df p95 row (5e-3).
- Every table before Kcross is byte-identical (`compare_92`).
- Additional, post hoc: on-kxd-1 against on-xd-1 isolates KCROSS's option
  and gives the same Kcross, Xf and Df changes to the digits above.

**Cut timings** (single runs, shared host; main-1 and on-kxd-1 ran at the
same time): calibrate stage main-1 891.0 s, off-1 893.2 s, on-xd-1
912.7 s, on-kxd-1 893.8 s; peak RSS 5.45-5.47 GB; 239-244 % CPU. The
option adds no measurable time.

**Reading.** The engineering checks hold: off is byte-identical to main,
and with the option on only the mask's channels change (Df's float32
rounding aside), with the channels recorded in the receipt and in
`B.filled.json`. KCROSS's option moves its delay by 6 ps on dev-cal, which
moves every Xf channel by up to 0.86°; whether that helps against CASA is
not measured (section 6.3 leaves a D re-solve as a follow-up).

### After merging main (#82 concurrent calibrate, #436, #446, #453)

2026-12-10, nash, run root `~/rang-data/outputs/20261210-skip-filled-b-2`
(driver [results/skip-filled-b/merge-2/nash.sh](results/skip-filled-b/merge-2/nash.sh),
receipts beside it). Wheels from main 2813d0fc and the merged branch
f4804ad4 (sources from a bundle), `tools/dev_bench.py dev-cal` under the heavy
lock (shared 10 slots, 16 GB, `--threads 8`, nice 19, ionice -c3). B runs in
the primary section in the parent; the B a `skip_filled_b` term pre-applies
always precedes `concurrent_plan`'s block, so `b_filled` and `B.filled.json`
exist before the child spawns and before the polarisation solves.

- **Off is byte-identical:** off-1 against main-1 `differences: []`. Both
  arms' calibrate logs show the secondary block in a child process (the
  concurrent path), not "run here".
- **On, concurrent against serial:** KCROSS, Xf and Df on; on-c-1 (child
  process) against on-s-1 (`RANG_CAL_CONCURRENT=0`, no child)
  `differences: []`; `B.filled.json` 230 of 1,024 channels in both.
- **Against the pre-merge receipts:** main-1 here equals `dev-cal/bench/main-1`
  (main dfdeffbd) and on-c-1 equals `dev-cal/bench/on-kxd-1` file for file
  (0 differing hashes), so the merge changes no dev-cal output.
- Calibrate wall (cut timings, shared host): main-1 715.7 s, off-1 677.1 s,
  on-c-1 703.7 s, on-s-1 900.2 s; peak RSS 5.3-5.4 GB.
- Tests: `tests/test_cal_concurrent.py::test_skip_filled_b_is_the_same_serial_and_concurrent`
  (POSIX) checks the same on the synthetic chain; it and
  `tests/test_skip_filled_b.py` pass on Linux (WSL) and Windows.
