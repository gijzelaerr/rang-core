# Per-term scan and time selection; Xf combines scans (issues #74, #75)

Branch `cal-select`, from main `daa6b75f`, 2026-12-07. Engineering change under AGENTS.md "Claims": no
science claim, merged on the test suite, the gain-hash gate and byte-identity on fixtures.
**Status: implemented and measured on two synthetic fixtures (section 4).** First pushed with KCROSS combined by
default too; reverted the same day on the coordinator's decision (section 2): KCROSS stays per scan.

## 1. What CARACal and CASA set

Read 2026-12-07:

- CARACal `master` `0df8c1c7` (`caracal/workers/polcal_worker.py`; the polarisation terms are in the polcal worker,
  not `crosscal_worker.py`, whose `combine` covers K, G, B, A and F only):
  - `xcal_model_fcal_leak` (strategy 1, the one rang ports) and `xcal_model_xcal_leak`: KCROSS
    `gaincal(gaintype='KCROSS', solint=time_solint, combine='', parang=True)`, so **one delay per scan**; Xf
    `polcal(poltype='Xf', solint=time_solint, combine='scan')`, **scans combined**; the optional sub-band Xref
    `combine=''`; Df `combine='scan'`.
  - `xcal_from_pa_xcal_leak`: KCROSS on **one scan**, `scan=str(bestscan)` (the longest), no `combine`; the
    Xfparang+QU and later solves `combine='scan,obs'`.
  - `time_solint`'s schema example is `'inf'`. rang's notes read the same at `8f7bb363`
    ([c6w-polwire.md](c6w-polwire.md) section 1; [c1-calibration-chain.md](c1-calibration-chain.md) rows T9, T10).
- CASA 6.7.6.14 task signatures (`casatasks/gaincal.py`, `polcal.py` in `rang-o-casa:6.7.6.14`):
  `gaincal(combine='', scan='', timerange='')`, `polcal(combine='obs,scan', preavg=300.0, scan='', timerange='')`.

So:

| Term | CARACal strategy 1 | CASA default | rang before | rang now (solint inf, no `combine` given) |
| --- | --- | --- | --- | --- |
| KCROSS | `''` (per scan) | `''` (gaincal) | `''` | `''` (unchanged) |
| Xf | `scan` | `obs,scan` (polcal) | `''` | `scan` |

The Xf default now matches CARACal and CASA's polcal (rang's `obs` axis: one observation, as before). Issue #75
asked for KCROSS too, on the premise that "CARACal's shipped templates combine scans for these terms"; that holds
for Xf only. Combining KCROSS by default would depart from both CARACal and CASA's gaincal and silently move every
gate configuration (section 2), so [c6w-polwire.md](c6w-polwire.md) section 3 decision 4 (per scan) stands
(coordinator, 2026-12-07; a dated line there). The case for combining KCROSS stays as advice in the calibrate
how-to: the cross-hand delay is instrumental and constant over a track, and per scan the UHF RX J1558 tester saw
0.11 ns and 1.37 ns on one block, so `combine: scan` is recommended when the polarisation calibrator's scans are
hours apart (CARACal's third strategy avoids per-scan KCROSS by solving on one scan).

## 2. Issue #75: the default

`rang.core_config`: an Xf term with `solint: inf` and no `combine` key resolves to `combine: scan`; `combine: ''`
written out keeps one solution per scan (the opt-out, and what earlier runs did); any other `combine`, any other
`solint`, KCROSS and every other term type are unchanged. The default is applied at resolution, so only the stage
hash of a configuration whose Xf leaves `combine` out changes.

`git grep` over the repository (YAML, Python, notebooks, Markdown; 2026-12-07): every Xf term but the tests' and
this note's fixture script writes `combine: scan`, and every KCROSS term leaves `combine` out (the UHF and S-band
gate configurations, which `tools/dev_bench.py` also reads, E2-B, E2-N, the calwt and chi-offset studies,
`tests/data/w2/e2b.yaml`, the I8 notebook, the examples and oracle tools). With KCROSS unchanged, every
configuration on record keeps its results and its stage hash (`tests/test_cal_select.py` holds main's hash for
KCROSS without `combine` and Xf with `combine: scan`).

## 3. Issue #74: `scan` and `timerange` on a term

(2026-12-08: the grammar below is superseded by section 7, the clean-room rewrite from public documents.)

Every K, G, B, F, Gpol, KCROSS, Xf and Df term takes optional `scan:` and `timerange:` (CASA gaincal's), selecting
the rows that term solves on; the table it writes is applied as before. They act within the run's own scan list
(`data.scans`), are refused on `complex`, and a selection that keeps no row of a field the term
solves on is an error naming the term.

Grammar: casacore's MSSelection (`ms/MSSel/MSScanGram.yy`, `MSTimeGram.yy`, `MSTimeParse.cc`, read 2026-12-07), in
the subset `rang.cal_select` documents; other forms are configuration errors that list the forms taken.

- Scan: `N`; `N~M` (inclusive, M > N, as casacore requires); `<N`, `<=N`, `>N`, `>=N`; `>=N&<=M`, `>N&<M`;
  clauses joined by commas. YAML integers and lists of integers are written as that string.
- Timerange: times `YYYY/MM/DD/hh:mm:ss[.f]` or `hh:mm:ss[.f]` (the date of the MS's first row); `T0~T1`
  (inclusive; T1 without a date takes T0's), `T0+hh:mm:ss`, `>T` and `<T` (both include the bound, as casacore's
  `selectTimeGT`/`LT` do), a single `T` (within half the first row's EXPOSURE); seconds cut to milliseconds as
  casacore's `splitSec` cuts them. Refused: `hh:mm` (casacore reads it as minutes and seconds), a bare number
  (seconds), a date alone, `*` wildcards and `[...]` edge buffers.

Implementation: the term's keys reach `rang.cal_chain`, which passes a `cal_select.RowSelection` as the solvers'
`scan`; `rang.cal_gain._scan_keep`, where every solve already selects its rows, calls it. No solver changes
otherwise (two lines in `cal_gain.py`, one in `cal_pol.py` for the recorded settings). A term without the keys
passes the run's scan list exactly as before. The keys are left out of the resolved term when not given, so the
stage hash of a configuration without them is unchanged (`tests/test_cal_select.py` holds main's hash).

Departures from CASA: a term with several fields whose selection leaves one of them without rows stops the stage
(CASA would solve the fields that have rows). In YAML both keys must be quoted: unquoted, `17,21~23` splits in a
flow mapping (an unknown-key error), `>` and `<` start a block scalar (a YAML error), `20:10:00` is YAML 1.1's
sexagesimal integer 72600 (refused as not a string) and `021` is octal 17 (accepted: scan 17, which no check can
catch).

## 4. Measured on fixtures

`research/results/cal-select/fixtures.py`, Windows workstation, heavy lock shared 2 slots, 18 s for both arms
(rerun after the KCROSS revert; the first run, with KCROSS combined, moved Kc from 9.94 and 39.97 ns to 31.87 ns):
two synthetic fixtures built from C2e's calibrator MS (field 1 the polarisation calibrator, 10 ns cross-hand delay,
0.7 rad cross-hand phase; fixture `two` adds a second scan 3 h later with 40 ns), the chain K, G, Gpol, KCROSS,
Xf, Df resolved by `core_config` and `core_pipeline.chain_terms`, run by `cal_chain.run` with main's Python
(`origin/main` `daa6b75f`, `git archive`) and the branch's. Both arms used the main checkout's extension
(`_core.pyd`, built from an earlier main whose Rust differs from `daa6b75f` in GeMClean only), as did the
local test runs; the quick check and CI build the branch's own. SHA-256 of every file of every written table (162 files per arm):

| Fixture | Arm (KCROSS, Xf `combine`) | Same bytes as main | Moves |
| --- | --- | --- | --- |
| one (1 xcal scan) | not given | K, G, Gpol, Kc, Xf, Df | – |
| one | `''` written | all | – |
| two (2 xcal scans) | not given | K, G, Gpol, Kc (9.94 and 39.97 ns) | Xf, Df |
| two | `''` written | all | – |

On a single polarisation-calibrator scan the Xf default changes no byte (table cells, keywords and subtables).
Archives: [results/cal-select/main.json](results/cal-select/main.json),
[results/cal-select/branch.json](results/cal-select/branch.json).

The gain-hash gate replays `complex` solves only (`tools/gain_hash_gate.py`) and does not move.

Tests (`tests/test_cal_select.py`): the grammar against casacore's rules; the configuration keys, their errors, the
unchanged stage hash without them and for the gate configurations' `combine`; the Xf default and KCROSS's per-scan one; and on a synthetic field with two
scans whose KCROSS delay differs (10 and 40 ns), KCROSS per scan gives both, `combine: scan` one, `scan: "9"` the
second scan's and a timerange over the first scan's times the first's, through the whole solve and through the
chunked, time-averaged one.

## 5. Not done

- The dev fixtures (`dev-smoke`, `dev-cal`, on nash) were not run: this task ran nothing on nash. `dev-smoke` has
  one 3C 286 scan (120 s of scan 2), so by section 4 its tables should keep their bytes; how many 3C 286 scans
  `dev-cal` holds was not checked. Both to be read at the next dev-fixture run.
- The F path with a selection is wired (`cal_fluxscale.bootstrap` selects through the same `_scan_keep`) but not
  tested on its own.
- casacore's selection forms outside the subset (section 3), and `scan`/`timerange` on the apply targets.

## 6. Licence of `rang.cal_select`

casacore's `MSScanGram.yy` (and the other MSSelection sources read) carry the GNU Library General Public License,
version 2 or later (LGPL-2.0-or-later), per their headers. Under the audit's classes
([mit-relicense-audit.md](mit-relicense-audit.md)), own code written to rules read in GPL or LGPL **source** is
class c-src ("not clean-room ... for the expert to judge"), and `spdx.py` keeps the GPL line for every class but a,
b-permissive and c. So `cal_select.py` is c-src, `GPL-3.0-or-later`, as registered. Class c ("reimplemented from
papers, documentation or black-box behaviour only. Fine under MIT") would apply to a clean-room rewrite from the
MSSelection documentation by someone who has not read the source; this session has, so it cannot write it. Whether
the documentation states every rule kept here (for example `hh:mm` read as minutes and seconds, the millisecond cut,
the inclusive `>`/`<`) is not checked: rules found only in the source would have to be dropped or confirmed black-box
against CASA. Owner's decision.

## 7. Clean-room rewrite, 2026-12-08

Branch `cal-select-mit`, from main `6667e921`. Owner decision 2026-12-08: replace `python/rang/cal_select.py`
(c-src, GPL-3.0-or-later; its author read casacore's MSSelection source) by a rewrite written only from public
documentation, so that it can be class c (MIT) under [mit-relicense-audit.md](mit-relicense-audit.md).
**This section supersedes section 6, which the rewriting session did not read.**

**What the rewriting session read.** The public documents below; sections 1-5 of this note,
`docs/howto/calibrate.md`, the CHANGELOG entry, the register row of the old file, the subjects of its two
commits and the full message of `e73406c2` (these summarise rules the old author took from casacore's source, so they are not clean: the rules
below were checked against the documents and follow the documents where the two differ); the call sites
(`cal_chain.py`, `cal_gain._scan_keep`, `cal_pol.py`, `core_config.py`) for the interface, and the `cal_pol.py`
and `cal_gain.py` hunks of commit `e73406c2` (to keep `scan_setting` of a plain scan list byte-equal). It did not
open the old module, its history, section 6, any casacore or CASA source, the casacore doxygen pages (they carry
source listings) or `tests/test_cal_select.py` before the module was written. Whether a language model that may
have seen casacore in training counts as clean is the open question of the audit's section 7.

**Documents** (fetched 2026-12-08):
- [N263] casacore note 263, S. Bhatnagar, "MeasurementSet Selection Syntax" (2007, updated 2015-04-06):
  <https://casacore.github.io/casacore-notes/263.html> (and its railroad diagrams `263.dir/TIME-EXPR.png`,
  `TIME-RANGE.png`).
- [CDS] casadocs "Visibility Data Selection", stable (notebook at casadocs `6e142b6`):
  <https://casadocs.readthedocs.io/en/stable/notebooks/visibility_data_selection.html>.
- [CDG] casadocs gaincal task page, stable:
  <https://casadocs.readthedocs.io/en/stable/api/tt/casatasks.calibration.gaincal.html>.

**Rules and the sentence each rests on.** "Own" marks a decision where the documents are silent.

| # | Rule implemented | Source |
| --- | --- | --- |
| G1 | A blank string selects every row (the term then gets the run's own scan list, unchanged) | N263 §1: "A blank selection expression is interpreted as 'no selection to be applied to the MS'" |
| G2 | Blanks anywhere are removed before parsing | N263 §1.5: "insertion of blanks anywhere in the expression has no effect" |
| G3 | Comma-separated clauses; a row taken by any clause is kept | N263 §2: "a comma separated list of time specifications"; §9: "Full expression is a comma-separated list"; CDS `scan = '1,2,4,6'` |
| G4 | `scan` and `timerange` both given: a row must satisfy both, and lie in `data.scans` | Own (each key restricts the rows; CDS: "the same parameters mean the same thing ... in any task") |
| S1 | `N` selects scan N | N263 §9: "a single integer (INT)"; CDS `scan = '3'` |
| S2 | `N~M` selects N..M, both ends included | N263 §1.2: "from N0 (inclusive) to N1 (inclusive)"; CDS "'1~8' scan numbers 1 through 8, inclusive" |
| S3 | `N~M` with N > M is an error; `N~N` is accepted | N263 App. A: "illegal range ... N0 ∼ N1 where N0 > N1" is an error; only that case is named |
| S4 | `<N`, `<=N`, `>N`, `>=N`; `<` and `>` strict | N263 §9 lists the four; "scan= >5 selects all scans greater than 5"; CDS "'<9' scans <9 (1-8)" |
| S5 | Floats and negative numbers refused | Own (N263 §1.1 truncates floats given as indices; not taken, a likely typo) |
| S6 | `&` between scan clauses (`>=N&<=M`) refused with a configuration error listing the forms | Own: neither N263 §9 nor CDS has `&` for scans. Kept refused by the coordinator 2026-12-08 |
| S7 | A YAML integer N is the string "N", a list of integers "N1,N2,..." | Own (rang's configuration interface, as before) |
| T1 | A time is `YYYY/MM/DD/hh:mm:ss[.f]` or `hh:mm:ss[.f]`; a field may have one digit | N263 §2: "the format YYYY/MM/DD/HH:MM:SS.FF"; examples `25/22:40:0` (N263 App. C), `'09:14:0~09:54:0'` (CDG) |
| T2 | A time without a date takes the date of the first row of the MS (row 0 of the main table) | N263 §2: "Fields missing in T0 are replaced by the fields in the time stamp of the first valid selected row in the MS"; CDG "if YYYY/MM/DD is missing date defaults to first day in data set". Row 0 for "first valid": own |
| T3 | Hours of 24 or more run into the next days; minutes and seconds are added the same way | CDG "'25:00:00~27:30:00' picks 1 hr to 3 hr 30min on NEXT day"; minutes and seconds: own, by the same arithmetic |
| T4 | `T0~T1`: T0 <= TIME <= T1 | N263 §2.1: "(TimeStamp >= T0) and (TimeStamp <= T1)" |
| T5 | T1 without a date takes T0's (after T0's default) | N263 §2: "Fields missing in T1 are replaced by the corresponding fields of T0 (after its defaults are set)" |
| T6 | A range that ends before it starts is an error | Own, by analogy with N263 App. A's illegal range. CDS's example `'2007/10/09/22:40:00 ~ 03:30:00'`, said to do "the same thing as above", contradicts T5 (T1 would be 03:30 on 10/09) and is not followed |
| T7 | `T0+dT`: T0 <= TIME <= T0 + dT, dT a duration `hh:mm:ss[.f]` | N263 §2.1: "starting from T0 and ending with time value given by T0+dT"; "dT is an specification of length of time". Both ends included: own, as T4 |
| T8 | `>T`: TIME > T; `<T`: TIME < T (strict) | N263 §2.1: "Selects all times greater than T0"; "All rows with time stamp less than T0"; CDS the same |
| T9 | A single `T`: abs(TIME - T) < the EXPOSURE of row 0 | N263 §2.1: "within an integration time of T0 ... Integration time is determined from the first valid selected row"; CDG "within one integration of time". EXPOSURE (the MS's integration time, not INTERVAL), the full width and the strict `<`: own; both sentences also fit half the width. **Decided by the coordinator 2026-12-08: the whole EXPOSURE**, so a time typed between two timestamps takes both neighbours (half would take the nearer one) |
| T10 | Fractions of a second are used as written (no cut to milliseconds) | Own: N263 §2 gives `SS.FF` and no rounding |
| T11 | TIME (MJD seconds, the MS's own scale) is compared with the calendar date as MJD days × 86400 | Own |
| T13 | Dates before MJD 0 (1858-11-17) are accepted | Own: no document refuses them |
| T12 | Refused: `hh:mm` (two fields), a bare number, a date alone, `DD/hh:mm:ss` and `MM/DD/hh:mm:ss`, `>=`/`<=` on times, `[T0~T1]`, `FLOAT[T0~T1]`, `(T0~T1)`, wildcards | Own (a subset). `hh:mm`: N263 §2 "Fields ... starting from left to right, can be omitted", so two fields would read as minutes and seconds; refused as a trap, rang's choice |

**The three rules the old author left unchecked against the documents, decided:**
- `hh:mm`: the documents imply minutes:seconds (T12); refused, with a message saying so.
- Millisecond cut: no document states it; not done (T10).
- Inclusive bounds: `~` and `+` include both ends (T4, T7); `>` and `<` are **strict** (T8, S4), where section 3
  said both include the bound.

**Interface taken from the tests after the module was written** (step 3; only the failing assertions were read):
`scan_mask(scan, numbers)` and `time_mask(timerange, times, first_time, exposure)` take the string first;
`parse_scan` returns `(lo, hi)` bounds with both ends included (None for an open end); `RowSelection.setting()` is
`{"within": scans, "scan": ..., "timerange": ...}` and is also `scan_setting`'s form; `parse_scan("")` and
`parse_timerange("")` are errors (blank means "no selection" one level up: `scan_text("")` and `for_term` give
None or the run's list, G1); the error text "minutes and seconds". The test's "lower bound > upper bound" was not adopted (own wording: "ends before it starts"; it would be a further difference in `test_timerange_forms_are_casacores`, already xfailed). None of these
changes which rows are taken. The module header and the register say the same: rules from the documents, shapes from the call sites and tests.

**Test differences** found at step 3 (`tests/test_cal_select.py`). First marked `xfail(strict=True)`; on the coordinator's word (2026-12-08) each is now a test of the documented behaviour citing its sentence (strict `>`/`<`, `N~N`, `1800/01/01`, the new error text, the whole-EXPOSURE single time, `&` as a configuration error), and the two wiring tests use `scan: "2~9"` in their YAML. No xfail is left:

| Test | The test expects | The rewrite, and the document | Rule |
| --- | --- | --- | --- |
| `test_scan_forms_are_casacores`, `test_quoted_yaml_values_are_read_and_unquoted_ones_are_errors`, `test_chain_terms_carry_the_selection` | `>=5&<=7`, `>10&<13`, `>=2&<=9` accepted (the last two only use `>=2&<=9` in their YAML) | Refused: no document has `&` for scans | S6, open |
| `test_scan_forms_outside_the_grammar_are_errors[21~21]` | `21~21` an error | Accepted: N263 App. A names only N0 > N1 illegal | S3 |
| `test_timerange_forms_are_casacores` | `>T`, `<T` include the bound; a single T within half the EXPOSURE | Strict (N263 §2.1 "greater than", "less than"); within one EXPOSURE (N263 §2.1 "within an integration time of T0") | T8, T9 |
| `test_timerange_forms_outside_the_subset_are_errors[1800/01/01/00:00:00]` | an error | Accepted: no document refuses it | T13 |

The test of seconds cut to milliseconds (`19:59:59.9999~20:00:00`) passes either way on its grid; T10 stands.
Checked once with an untracked copy of the test file in which only the `&` forms and the three timerange lines were
changed (`--runxfail`): every hidden assertion passed apart from the error text above, so the table is complete.
The stage-hash tests (`test_without_the_keys_the_terms_and_the_hash_are_unchanged`,
`test_kcross_and_xf_with_combine_written_hash_as_before`) pass unchanged. New tests of the document rules:
`test_clean_room_rules_from_the_documents`, `test_clean_room_single_time_reads_the_first_rows_exposure`.

**Decided (coordinator, 2026-12-08):** the width of a single time (T9) is the whole EXPOSURE; `&` in scan strings (S6), documented in the how-to before this rewrite, has no
document behind it; it is refused until a public document is found. The test differences are listed above.
