# Time interpolation across flagged calibration solutions (calinterp-edge)

Frozen 2026-12-05 before any code that tests it. Branch `calinterp-edge`. Host glacier.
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

Not yet measured.

## 5. For the coordinator

Not yet written.
