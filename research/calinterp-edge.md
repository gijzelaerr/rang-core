# Time interpolation across flagged calibration solutions (calinterp-edge)

Frozen 2026-12-05 before any code that tests it (a9dd8016); sections 4-5 added after the measurement. Branch `calinterp-edge`. Host glacier.
Follow-up of the ESO 137-006 showcase ([eso137-showcase.md](eso137-showcase.md), attempt A and
section 4): with K1/G1 at 60 s, apply flagged 15 of 61 antennas on the target, and with K1/G1 at
`inf` 9 antennas, because a flagged calibrator solution next to the target flags every target
sample under `linear` time interpolation.

## 1. The rule today, and CASA's

**rang** (`core/src/cal/apply.rs`, `interpolate_time`; the Python reference
`rang.formats.caltable._interpolate`): per antenna and window, the table's slots sorted by time;
`linear` takes the bracketing pair `i, i + 1` around the data time, interpolates amplitude and
pair-tracked phase in float32 (times relative to `floor(t_0 - 1)`), and **flags the result where
either slot is flagged**, per solution channel and parameter. Outside the slot range, and at an
exact slot time, the one slot is used with its flag. `nearest` takes the nearest slot with its
flag. Frequency resampling then bridges flagged solution channels (the `flag` suffix is not
supported). A flagged parameter flags the receptor's correlations (`calflag`). `wt_scale`
(calwt) and every pre-apply inside a solve use the same function.

**CASA 6.7.6.14**:
- `CTTimeInterp1::interpolate` (CASA source, read in the LibRA copy of
  `synthesis/CalTables/CTTimeInterp1.cc`): `rflag_ = flaglist_(newIdx) || flaglist_(newIdx+1)`
  for `linear`; `nearest` and exact times take one row with its flag. The constructor carries the
  comment "TBD: handle flagged times". `CTPatchedInterp::sliceTable` slices the table per
  antenna, window, field and observation without removing flagged rows.
- The `applycal` docstring in the 6.7.6.14 image: time types are `nearest` and `linear` (with
  `perobs`, `perscan`, `PD` modifiers); "Freq-dependent interp options can have 'flag'
  appended", so `linearflag` is a frequency-axis option. There is no time fallback to the
  nearest unflagged solution.
- Measured before: C4b's `s-G-flags` case (a flagged middle slot and a flagged first slot,
  `linear`) gave FLAG exact against CASA applycal ([c4b-apply-ms.md](c4b-apply-ms.md));
  [run-speed.md](run-speed.md) recorded the same loss (62 of 63 antennas) on E2-N.

So the brief's premise, that CASA's `linear` falls back to the nearest unflagged solution in
time, does not hold for 6.7.6.14 as read: **rang's `linear` already equals CASA's.** O1 below
re-measures it on this task's case.

## 2. What is proposed

A new rang-only time interpolation mode **`linearvalid`** (interp string `linearvalid`, or
`linearvalid,linear` / `linearvalid,nearest` with the frequency part as today). Per antenna,
window, solution channel and parameter, independently:

- the flagged slots are ignored;
- between two unflagged slots: CASA's `linear` on the nearest unflagged slot on each side
  (same float32 formula, same pair-wise phase tracking), unflagged;
- before the first or after the last unflagged slot, or exactly at an unflagged slot's time:
  that slot's value, unflagged;
- no unflagged slot for that element: flagged (value as `linear` would give).
- Times are relative to `floor(t_r - 1)`, `t_r` the time of the antenna's first slot that has
  at least one unflagged element (the first slot otherwise), so that where whole slots are
  flagged the result equals CASA `linear` on the same table with those rows deleted (CASA takes
  its reference from the first row of its slice).

This is the bridge, not "hold the nearest valid solution": it has an exact CASA oracle (rows
deleted) and is the frequency axis's rule applied to time. `linear` and `nearest` do not
change. Calwt (`wt_scale`, `applycal._b_scale`) and pre-applies follow the mode they are given.

Hypothesis: `linearvalid` equals CASA `linear` on the table with the flagged rows deleted, and
recovers every antenna that has at least one unflagged solution in the table, where `linear`
loses the antennas whose bracketing solution is flagged.

## 3. Protocol

Data: a copy of `D:/rang/outputs/c6w-20261106-01/prepared.ms` (C6's simulated MS, 16 antennas,
256 channels, four fields: J1939-6342, 3C286-SIM, SIM-GCAL in 2-dump scans between SIM-TARGET's
8-dump scans; 8.7 % flagged) in `D:/rang/tmp/20261205-calinterp-edge/`. Tables written by
`caltable.from_gains`, seed 20261205:

- **T** (G, one slot per SIM-GCAL dump, so every gcal scan has a first and a last slot,
  amplitudes 1 ± 0.2, phases uniform): whole slots flagged (both receptors) for antennas 1-4 at
  the last slot of a scan before a target scan, antennas 5-6 at the first slot of the following
  scan, antenna 7 at both, antenna 8 at every slot of one gcal scan, antenna 9 at the table's
  first slot, antenna 10 at every slot; antennas 0, 11-15 unflagged.
- **T_del**: T with every flagged row deleted.
- **T_rec**: T with, in addition, single-receptor flags (antenna 11 X at one last slot,
  antenna 12 Y at one first slot); no CASA form exists for it.

Arms, `applycal` on all fields, gainfield `''`, `calwt=False`, `applymode='calflag'`:

| Arm | rang | CASA 6.7.6.14 (`rang-o-casa:6.7.6.14`) |
| --- | --- | --- |
| O1 | T, `linear` | T, `linear` |
| O2 | T, `linearvalid` | T_del, `linear` |
| R | T, `linear` and T, `linearvalid`: per antenna, the fraction of SIM-TARGET cells the apply flags beyond the input FLAG | |
| U | T_rec, `linearvalid` against the Python reference (`caltable._interpolate`) in unit tests | |

Tolerance, frozen (C4b's class C): per correlation of every cell of the applied rows,
`|r - c| <= 1e-6 |c|` or `<= 11 eps32 max_k |c_k|`; FLAG exact on every cell; FLAG_ROW equal.
Identity: `linear` and `nearest` byte-identical to main on the Rust and Python apply tests and the
gain-hash gate (which does not use this path; reported anyway).

Decision rule:
- O1 pass: the premise correction stands (rang's `linear` = CASA's). O1 fail: stop and report.
- O2 pass, and in R `linearvalid` adds flags on SIM-TARGET for antenna 10 only (no unflagged
  slot) while `linear` adds them for antennas 1-8 on the target scans their flagged slots
  bracket: `linearvalid` ships as an option.
- **The default stays `linear`.** rang's apply is defined as CASA applycal's, and the E2 gates
  compare chains against CASA; making `linearvalid` the default is a result-changing choice for
  the owner (section 5). No gain-hash or gate archive is updated by this task.

Also measured, report only (no gate): from the showcase's saved flag versions (the averaged MS
itself was deleted after the showcase), why the edge solutions were flagged (per 60 s interval
and antenna, baselines left for `minblperant = 4`), and why Tricolour flagged 96-97 % of the
8x-averaged calibrators.

## 4. Results

Measured 2026-12-05 on glacier, branch `calinterp-edge` (code after the frozen note a9dd8016),
CASA 6.7.6.14 (`rang-o-casa:6.7.6.14`, WSL docker). Run root
`D:/rang/tmp/20261205-calinterp-edge/`; archive [results/calinterp-edge/](results/calinterp-edge/)
(scripts, `score.json`, `prep.json`, `edge_diag.json`, `tc_scan9.json`, timings).

### 4.1 O1, O2, R (the frozen protocol)

T has 320 rows (20 slots x 16 antennas), T_del 289.

| Arm | Cells | Class C failing | Worst (eps32 of the cell max) | FLAG | FLAG_ROW | Verdict |
| --- | ---: | ---: | ---: | --- | --- | --- |
| O1: rang `linear` vs CASA `linear`, T | 12,779,520 | 0 | 5.75 | equal (0 differ) | equal | **pass** |
| O2: rang `linearvalid` on T vs CASA `linear` on T_del | 12,779,520 | 0 | 5.75 | equal (0 differ) | equal | **pass** |

Flagged fraction after apply (all fields): O1 28.8 %, O2 20.0 %.

O1 confirms the premise correction: rang's `linear` equals CASA's, flags included, with
flagged slots that bracket data. O2: `linearvalid` equals CASA on the table with the flagged
rows deleted.

**R, as frozen** (per antenna, the fraction of SIM-TARGET cells the apply flags beyond the
input FLAG): under both modes every antenna shows added flags, because every antenna has a
baseline to antenna 10 (no unflagged slot): 0.057-0.067 per antenna under `linearvalid`,
0.90 for antenna 10. Read literally, the frozen R condition ("adds flags for antenna 10 only")
is **not met as worded**; the wording did not exclude baselines to antenna 10. Antenna 10 is
the only antenna with every target cell flagged in both modes.

**R, post hoc** (labelled; defined after reading the frozen R): the same fraction over
baselines that do not include antenna 10. `linearvalid`: 0 for every antenna. `linear`:
antennas 1-8 lose 0.177-0.194 of their target cells (the target scans next to their flagged
slots); antennas 0, 9, 11-15 lose 0.071-0.081 (their baselines to 1-8). Antenna 9 (its flagged
slot is the table's first, before any target scan) is not hit, as expected.

Identity: the Rust apply tests (15, including `bit_identical_across_thread_counts`) and the
Python apply tests pass unchanged for `linear` and `nearest`; the gain-hash gate passes
(slice_original, fixture_D, luno_*); no gate archive was touched. New kernel tests:
`linearvalid` equals `linear` bit for bit without flags, and `linear` on the table with whole
slots deleted bit for bit (first, middle, last, adjacent and long runs of flagged slots, G and
B, 1-7 threads); per receptor, the flagged hand is bridged on its own and the other equals
`linear`. Arm U (single-receptor flags against the Python reference) passes in
`tests/test_calinterp_edge.py`.

**Outcome:** by the frozen rule's substance `linearvalid` ships as an option (O1, O2 pass;
the R wording miss is the measure's, not the method's). The default stays `linear`.

### 4.2 Why the showcase lost antennas (report only)

From the showcase's flag versions (the averaged MS was deleted after the showcase; row
metadata re-read from the three zarr groups in build order): `rang_apply_20261205T103426Z`
is the calibrator state K1 and G1 were solved on in attempt A (after Tricolour and A0).

- **Not a short edge interval.** The 60 s intervals of both 408 s calibrator scans hold
  8, 8, 7, 8, 7, 8, 6 dumps; the last one is 6.
- **Too few baselines left** (CASA's `minblperant = 4`, baselines with uv > 150 m holding an
  unflagged parallel-hand cell). Antennas below 4 per interval: scan 9: 3, 3, 3, 5, 9, 8, 10
  (after Tricolour alone 3, 3, 3, 4, 4, 2, 4: A0 adds the late ones); scan 11: 11, 10, 8, 9,
  8, 7, 7. The target (scan 10) sits between scan 9's last and scan 11's first interval:
  **13 antennas** fail `minblperant` in one of the two (3, 7, 19, 21, 34, 35, 42, 48, 50, 55,
  57, 58, 60), against the 15 lost (the other 2 presumably `minsnr`, not computed here). At
  `inf`: scan 9 loses 19, 21, 55, scan 11 loses 3, 7, 21, 35, 42, 58, 60: exactly the **9**
  antennas the showcase lost at `inf`.
- With `linearvalid` only antenna 21 (dead: no interval passes in either scan, either hand)
  would have stayed flagged, at 60 s and at `inf` (a prediction from `minblperant` alone; the
  tables were overwritten, so not re-applied).

### 4.3 Tricolour on the 8x-averaged calibrators (report only, no fix)

`tc_steps.py` rebuilt scan 9 in memory exactly as `build-avg` wrote it and ran the Tricolour
port from the received flags plus `meerkat_l` known RFI: final 96.33 %, equal to the showcase's
flag version (96.33 %), so the reproduction is exact. Window fractions after each step (autos
included; scaled widths / CARACal's widths):

| Step | avg8 widths | original widths |
| --- | ---: | ---: |
| input: received 44.4 % (cross), + known RFI 52.4 % | 53.9 | 53.9 |
| static mask | 69.0 | 69.0 |
| sum_threshold (background) | 86.3 | 75.9 |
| uvcontsub_flagger (ORs from cycle 1: earlier flags dropped) | 8.9 | 8.4 |
| NaN reflag, uv 0-550 m static mask | 53.5 | 52.9 |
| sum_threshold very broad / broad / narrow | 89.2 / 94.1 / 95.8 | 92.0 / 96.5 / 98.3 |
| uvcontsub_flagger final, autos, combine with input | 96.4 | 98.6 |

The flags are spread evenly: per timestamp 95.7-97.3 %, no time fully flagged; 161 channels
fully flagged and 448 of 512 above 90 %. So the 96-97 % is not RFI in time or frequency: after
the input (54 %), the final three SumThreshold passes add 42 points on a 14 Jy calibrator
whose per-channel S/N is √8 higher after averaging, so spectral structure of the uncalibrated
data exceeds the noise-relative thresholds. Rescaling the widths (CARACal's 98.6 % → 96.4 %)
does not change that. Candidate fixes (not tested): thresholds scaled with the averaging, or
Tricolour on calibrators after a first bandpass (as on the target, which ends at 64 %). E2-A
at full resolution was 89 %.

## 5. For the coordinator

- The premise was wrong: CASA 6.7.6.14 `linear` flags where either bracketing solution is
  flagged (source, docstring, O1 0 flag differences). rang already matched; nothing to fix for
  CASA parity.
- `linearvalid` (opt-in, `apply.targets[].interp` and pre-apply `interp`) bridges flagged
  slots; equals CASA on the table with flagged rows deleted (O2). Default unchanged.
- **Owner decision:** make `linearvalid` the default for the target apply? By `minblperant` alone it
  would have kept 12 of the 13 antennas explained there (all but dead antenna 21; prediction,
  the tables are gone), at the cost of CASA parity for `linear`
  and of extrapolating a gain across a whole target scan from one side. Alternative: default
  K1/G1 `solint: inf` (still lost 9 here).
- The showcase's root cause is calibrator over-flagging (4.2, 4.3), not interpolation.
