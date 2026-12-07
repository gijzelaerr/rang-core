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
