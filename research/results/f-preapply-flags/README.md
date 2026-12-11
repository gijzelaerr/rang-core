# F and pre-applied flags (issue #493)

2026-12-11, branch `f-preapply-flags` from origin/main 517f1151. Status: **implemented and
measured on a fixture**; the tester's own MS was not available, so the attribution of their run
is an inference (section 4).

## 1. The report

From the external tester's chat, as copied into #493 (rang-core 0.6.0, GLEAM-X 1696384274, UHF,
fcal J0408 with a 2-dump scan 35, gcal J0616-3456; unverified by us):

- F's bootstrap gaincal on the gcal flagged the same 37 antennas in all 16 intervals, the ones
  flagged in the bad J0408 interval of K and G; F ended 61 % flagged.
- With scan 35 fully flagged, Gsec on J0616 with the same [K, B] pre-apply and `linearvalid`
  interpolated past it, but F's gaincal flagged every antenna at every gcal time and stopped with
  `gaincal wrote no solutions for field 2`.
- Their guess: `bootstrap` builds its own gaincal arguments and loses the interp or field mapping.
- Also: A applied K, B and Gsec with interp hard-coded `linear` in 0.6.0, spreading Gsec's flagged
  intervals (J0616 23 % to 73 % flagged, F then 31.5 %).

## 2. F's pre-apply equals Gsec's (the guess does not hold)

Read on main (`python/rang/cal_chain.py`, `python/rang/cal_fluxscale.py`):

- Gsec: `cal_chain._solve_one` (cal_chain.py 181-226) calls `cal_gain.gaincal(ms, calmode=...,
  gaintable=[tables[n]["table"] for n in term["preapply"]], interp=list(term["interp"]) or
  "linear", field_id=f, ...)`.
- F: the F branch of `run` (cal_chain.py ~1140-1170) builds the same `gaintable` and
  `interp=list(term["interp"]) or "linear"` and `cal_fluxscale.bootstrap` (cal_fluxscale.py
  ~363-400) passes them unchanged to `cal_gain.gaincal(ms, field_id=f, model=smodel_view(...),
  spw=w if nspw > 1 else None, **gaincal_kwargs)`.
- Neither passes a gainfield: both pre-apply through `cal_gain._pre_apply` -> `cal_apply.apply`
  with `field_id` = the solved field, whose rows come from `caltable._series` (the table's rows of
  that field, or every row when it has none of that field, as for K and B solved on the fcal).
  So F and Gsec select, interpolate and flag the pre-applied tables identically.
- v0.6.0 has the same F path (`git diff v0.6.0 HEAD` on the F branch, `bootstrap`, `_pre_apply`,
  `_series`: code moved, no change in arguments; `core/src/cal/apply.rs` changed only to add
  `nearestvalid`, #446).

## 3. Where the flags come from: the A step between Gsec and F

The shipped secondary section (`research/results/uhf-gate/uhf-dev.yaml`, as CARACal) is Gsec,
`{type: A, name: Asec}`, F. A applies K, B and Gsec to the gcal (`cal_chain.a_tables`) with
`applymode calflag`, so it **writes into FLAG** every cell whose interpolated solution is flagged,
and F (after A) solves on that FLAG; Gsec (before A) does not. Until now an A term without `interp`
applied with `linear` whatever the solves used (`mode = term.get("interp") or "linear"`,
cal_chain.py 1180; 0.6.0 had `interp=["linear"] * len(applied)` hard-coded). CASA's `linear`
flags a time where either bracketing slot is flagged and holds the edge slot beyond the ends
(`research/calinterp-edge.md` section 1), so a flagged fcal interval that brackets or ends the
gcal times flags that antenna at those gcal times in FLAG.

Fixture (`repro.py`, built on `tests/test_c2e_calibrate.calibrator_ms`): 4 antennas, 16
channels, CAL scans 1 and 3 and TGT scans 2 and 4 (10 integrations each, TGT at 0.6 of CAL),
CAL scan 3 flagged: every row (`all`) or antenna 2's rows (`2`). Terms K, G, B on CAL; Gsec and F
pre-applying K, B with the given mode, `minblperant` 2 (with 3 and 4 antennas one bad antenna
leaves no solution). `cal_chain.run` called directly (A's `interp` explicit). Solution flags of
the TGT rows (scan 2, scan 4; antenna 2 shown, the others unflagged in every arm):

| CAL scan 3 flagged | solves' mode | A | Gsec ant 2 | F ant 2 | A's applycal on TGT, FLAG before -> after |
| --- | --- | --- | --- | --- | --- |
| antenna 2 | linear | none | flagged, flagged | flagged, flagged | - |
| antenna 2 | linear | linear, between | flagged, flagged | flagged, flagged | 9.8 % -> 55.0 % |
| antenna 2 | linearvalid | none | ok, ok | ok, ok | - |
| antenna 2 | linearvalid | **linear, between** (the issue) | ok, ok | **flagged, flagged** | 9.8 % -> 55.0 % |
| antenna 2 | linearvalid | linear, before Gsec | **flagged, flagged** | flagged, flagged | 9.8 % -> 55.0 % |
| antenna 2 | linearvalid | linearvalid, between | ok, ok | ok, ok | 9.8 % -> 9.8 % |
| all | linearvalid | none | ok | ok | - |
| all | linearvalid | **linear, between** | ok | **no solutions** (`NoSolutions`, field 1) | - |
| all | linearvalid | linearvalid, between | ok | ok | 9.8 % -> 9.8 % |
| all | linear | none | no solutions | - | - |

Both reported symptoms reproduce exactly when, and only when, an A step applying with `linear`
sits before the solve; moving A before Gsec gives Gsec F's flags, so the position relative to A
is the only difference. (A's Tricolour pass adds further flags after the apply, the same in every
arm on this fixture; they are not used above.) The A report's numbers (J0616 23 % -> 73 %) are the
same mechanism on Gsec's own flagged 2-dump intervals.

## 4. The fix and the decision

`core_pipeline.section_interp` (used by `chain_terms`): an A term **without** `interp` applies
with the section's own mode: when every table pre-applied by the terms before it in the same
section has one `interp` (compared parsed, so `linearvalid` and `linearvalid,linear` agree; an
empty `interp` counts as `linear` per table, as the solves read it), A uses it and its step records
`interp_from: section`; with mixed modes, nothing pre-applied, or all `linear`, A uses `linear`
and its resolved term is unchanged (no key). An explicit A `interp` (#446) still wins.

Reasons:

- A's flags are input to the section's later solves. Its interpolation should be the one those
  solves use for the same tables; otherwise a user who opted into `linearvalid` on every
  pre-apply still gets `linear`'s flags through A, which is the reported behaviour.
- One mode for every table matches A's existing key (#446: one entry for every table it applies)
  and covers Gsec itself, which no term before A pre-applies: per-table inheritance would leave
  Gsec on `linear` and keep the A report's 23 % -> 73 %.
- Owner decision on #446 (2026-12-10): CASA's `linear` stays the default. The rule keeps it: a
  configuration that never names a non-`linear` mode resolves to exactly the terms it did.
- F's own default (`interp: []` -> `linear` per table) is already Gsec's rule and is unchanged;
  F is not given the section's mode: its pre-applies are explicit, like every other solve term's.
- The library (`cal_chain.run`) keeps A's default `linear` when its term dict has no `interp`; the
  rule lives where sections are known (`rang-core calibrate` / `run`).

**Behaviour change**: results change for a section whose pre-applies all use one non-`linear` mode
and whose A term sets no `interp` (CHANGELOG, "Behaviour changes"). No shipped example, gate or
fixture configuration uses `linearvalid` or `nearestvalid` (grep over `*.yaml`), so no reference
moves. The resumed-run staleness table (`core_config.BEHAVIOUR_CHANGES`) gets its 0.7.0
`calibrate` row at the release, as for #468.

## 5. CASA

No new CASA run. What is recorded:

- `linear` with flagged solutions: rang's apply equals CASA 6.7.6.14 `applycal`, FLAG exact, in
  every arm of `research/results/interp-flagged/score.json` (`tests/test_interp_flagged.py`,
  `research/interp-flagged.md`). So A with `linear` flags what CASA's applycal would: CARACal's
  own auto-flagging step, run with CASA and `linear`, would flag the same gcal cells.
- `linearvalid` is rang's mode, not CASA's; its oracle is calinterp-edge O2: it equals CASA
  `linear` on the table with the flagged rows deleted (`research/calinterp-edge.md`,
  `tests/test_interp_valid.py::test_whole_slots_flagged_equal_rows_deleted`).
- There is no recorded CASA gaincal with a pre-applied table holding a flagged interval;
  `research/results/interp-flagged/preapply.json` is rang's gaincal only. None is claimed here.

## 6. Tests and checks

`tests/test_f_preapply_flags.py` (through `rang-core calibrate`, i.e. the resolved terms):

- `test_f_flags_as_gsec_under_linearvalid[all]`, `[2]`: Gsec, A, F with `linearvalid`, A without
  `interp`. Before the fix: `[all]` fails with `gaincal wrote no solutions for field 1`, `[2]` with
  F's antenna 2 flagged at both TGT scans where Gsec's is not. After: F's TGT solution flags equal
  Gsec's, none flagged, and A applied with `linearvalid`.
- `test_section_interp_rule`, `test_resolved_a_term`: the rule (fail before: no function).
- `test_linear_section_is_unchanged`: guard, passes before and after (A `linear`; Gsec and F both
  lose antenna 2 at scans 2 and 4, as CASA's `linear`).

Checks: `python tools/check_all.py --quick` on cdadc0cb (glacier, 4 slots): PASS in 1,575 s;
pytest 2517 passed, 152 skipped; gain-hash gate PASS (every hash ok); output-hash gate PASS
(reference 079b840a, every stage ok, no reference changed); Linux leg 136 passed. The table in
section 3 was re-run on the extension that check built (same flags). Full local check (CASA,
QuartiCal, WSClean oracles) not run: left to the coordinator's merge check.

## 7. For the coordinator

- Cause: the secondary A step's `linear` apply writes flags F then solves on; F's pre-apply path
  was correct. Fixed by giving A without `interp` the section's single mode. Behaviour change for
  opt-in `linearvalid`/`nearestvalid` sections only; defaults and every shipped config unchanged.
- Owner decision to confirm: A inheriting the section's mode (rather than staying `linear` and
  telling users to set `interp: [linearvalid]` on A too).
- The tester's workaround (scan 35 left out of K, G, B) is no longer needed with `linearvalid` on
  the pre-applies; setting `interp: [linearvalid]` on A did the same before this change.
