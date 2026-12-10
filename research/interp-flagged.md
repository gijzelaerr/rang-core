# Flagged calibration solutions in time interpolation, re-measured against CASA (issue #446)

2026-12-09, host glacier, branch `interp-flagged` from main `df6261c4`. Measured, null for the
reported premise. Archive [results/interp-flagged/](results/interp-flagged/) (scripts,
`tables.json`, `score.json`, `preapply.json`).

## Report and premise

Killick (rang-core 0.5.0, UHF, gcal J0616-3456): K, G, B at `solint inf` give four intervals; in
one (a 4 s fcal scan mid-track) 37 of 59 antennas are flagged. Gsec pre-applies K and B with
`linear`; those antennas come out flagged over the gcal range, Gsec does not solve them, and the
target goes from 24 % to 97 % flagged. The report's premise: CASA applycal skips a flagged
solution per antenna, channel and correlation and interpolates between (or extrapolates from) the
nearest unflagged ones.

[calinterp-edge.md](calinterp-edge.md) (2026-12-05) measured the opposite on C6's MS (O1: rang
`linear` = CASA `linear`, FLAG exact). This note re-measures it on the report's shape, adding
`nearest`, B, a G+B chain, a single receptor and the first and last interval flagged.

## Case and protocol

- MS (`casa_side.py build`, CASA's simulator, seed 446): 6 antennas, 4 channels at 1.30 GHz,
  XX XY YX YY, 8 s dumps; calibrator (field 0) in four 2-dump scans between 3-dump target
  (field 1) scans, the target also before the first and after the last calibrator scan;
  345 rows. DATA seeded random.
- Tables (`oracle.py tables`, `caltable.from_gains`): G and B with four slots (the calibrator
  scans' mean times, as `solint inf`), seeded random gains. G flags: antenna 1 interval 1;
  antenna 2 intervals 0 and 3 (first and last); antenna 3 interval 3; antenna 4 intervals 1-2;
  antenna 5 every interval; antenna 0 receptor Y at interval 2. B flags: per channel and receptor
  (`oracle.py` `B_FLAGS`), antenna 3 all channels at interval 3, antenna 5 channel 0 everywhere.
- Arms, `applycal` on every field, gainfield `''`, `calwt=False`, `applymode='calflag'`:
  G `linear`, G `nearest`, B `linear`, B `nearest,linear`, G+B `linear`. CASA 6.7.6.14
  (`rang-o-casa:6.7.6.14`, WSL docker) against rang main.
- Tolerance (C4b's class C, written before the run): per correlation, `|r - c| <= 1e-6 |c|` or
  `<= 11 eps32 max_k |c_k|`; FLAG exact on every cell; FLAG_ROW equal.

## Result

| Arm | Cells | Class C failing | Worst (eps32) | FLAG differ | Flagged (both) |
| --- | ---: | ---: | ---: | ---: | ---: |
| G linear | 5,520 | 0 | 2.5 | 0 | 84.5 % |
| G nearest | 5,520 | 0 | 2.8 | 0 | 71.7 % |
| B linear | 5,520 | 0 | 6.2 | 0 | 13.0 % |
| B nearest | 5,520 | 0 | 3.9 | 0 | 8.7 % |
| G+B linear | 5,520 | 0 | 5.9 | 0 | 84.5 % |

rang main equals CASA in every arm, flags included. **CASA does not skip flagged solutions in
time:** under `linear` it flags where either bracketing solution is flagged, under `nearest` where
the nearest is, and before the first or after the last solution it uses that one with its flag.
Per antenna (G linear, CASA): antenna 2 (first and last flagged) 93.5 % of its cells flagged,
antenna 4 82.6 %, antenna 1 80.4 %, antenna 3 78.7 %, antenna 0 71.7 % (its baselines to the
others), antenna 5 100 %. In B a flagged solution channel in one interval (antenna 1, channel 0)
adds no flags in either tool: the time step flags that channel, and the frequency resampling
(`linear` without `flag`) bridges it from the neighbouring channels.

So the report's 37 lost antennas are what CASA would also give with the same tables and
`linear`. Nothing in `linear` or `nearest` is changed (no code change, no output change).

**The pre-apply path** (`oracle.py preapply`): a G solve per target scan (`solint inf`, minsnr 0,
minblperant 2) pre-applying T.G. Unflagged solutions per antenna (of 5): `linear` 2, 2, 0, 1, 2,
0; `linearvalid` 5, 5, 5, 5, 5, 0. rang's opt-in `linearvalid` (calinterp-edge, in v0.6.0, not in
0.5.0) is the report's wanted behaviour for linear: per antenna, solution channel and parameter it
interpolates between the nearest unflagged solutions, holds the nearest unflagged one at the
ends, and flags only where there is none; it equals CASA `linear` on the table with the flagged
rows deleted (calinterp-edge O2). It is set per pre-applied term (`calibrate.<primary|secondary>.terms[].interp`)
and per applied table (`apply.targets[].interp`). The in-chain apply term (`type: A`) applies
with `linear` and has no `interp` key.

Timings: CASA build and five applies 14.3 s wall (incl. container starts), rang five applies 1.5 s
([tool-timings.md](tool-timings.md)).

## For the coordinator

- The premise is false for CASA 6.7.6.14; rang 0.5.0, 0.6.0 and main match CASA. Ask the
  reporter which CASA version and command showed the skip.
- Workaround now (v0.6.0+): `interp: [linearvalid, ...]` on the Gsec pre-apply and on the target
  apply. 0.5.0 lacks it.
- Owner decisions, not taken here: (1) `linearvalid` as rang's default for pre-applies and/or the
  target apply: result-changing, and it breaks CASA parity for `linear` (C4b's `s-G-flags` case,
  the E2 chain comparisons against CASA would need the flag-skipping arm); (2) a valid-only
  `nearest` (`nearestvalid`), which does not exist; (3) an `interp` key on the `type: A` term.
- 2026-12-10, implemented (owner: keep the CASA defaults; add (2) and (3)): `nearestvalid` (time
  mode, code 3 in `core/src/cal/apply.rs`; Python reference `caltable._interpolate`) and an
  `interp` key on the `type: A` term (one entry for every table the step applies; absent: `linear`,
  and the calibrate hash is unchanged). Opt-in, defaults unchanged, no quality claim; tests in
  `tests/test_interp_valid.py` and the kernel's `nearest_valid_*`. (1) stays open.
