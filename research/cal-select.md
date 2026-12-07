# Per-term scan and time selection; KCROSS and Xf combine scans (issues #74, #75)

Branch `cal-select`, from main `daa6b75f`, 2026-12-07. Engineering change under AGENTS.md "Claims": no
science claim, merged on the test suite, the gain-hash gate and byte-identity on fixtures.
**Status: implemented and measured on two synthetic fixtures (section 4).** The KCROSS half of #75 reverses a
provisional C6w default (section 2); the coordinator decides whether it stands.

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
| KCROSS | `''` (per scan) | `''` (gaincal) | `''` | `scan` |
| Xf | `scan` | `obs,scan` (polcal) | `''` | `scan` |

The Xf default now matches CARACal and CASA's polcal (rang's `obs` axis: one observation, as before). **The KCROSS
default departs from both**: issue #75's premise that "CARACal's shipped templates combine scans for these terms"
holds for Xf only. The case for it is the issue's: the cross-hand delay is instrumental and constant over a track,
and per scan the UHF RX J1558 tester saw 0.11 ns and 1.37 ns on one block; CARACal's own third strategy avoids
per-scan KCROSS by solving on a single scan. [c6w-polwire.md](c6w-polwire.md) section 3 decision 4 (per scan,
CARACal's, provisional) is the decision reversed; a dated line there points here.

## 2. Issue #75: the default

`rang.core_config`: a KCROSS or Xf term with `solint: inf` and no `combine` key resolves to `combine: scan`;
`combine: ''` written out keeps one solution per scan (the opt-out, and what earlier runs did); any other
`combine`, any other `solint`, and every other term type are unchanged. The default is applied at resolution, so
the stage hash of a configuration that leaves `combine` out changes (its results change) and that of one that
writes it does not.

This changes results on every block whose polarisation calibrator has more than one scan in the solve, for
configurations that leave `combine` out of KCROSS or Xf. `git grep` over the repository (YAML, Python, notebooks,
Markdown; 2026-12-07): **every KCROSS term leaves `combine` out**, and every Xf term but the tests' writes
`combine: scan`. So the KCROSS of every configuration on record changes meaning where its polarisation
calibrator has two scans or more, among them the release-gate configurations (`research/results/uhf-gate/uhf-dev*.yaml`,
`uhf-heldout*.yaml`, `sband-gate/s*-dev*.yaml`, which `tools/dev_bench.py` also reads for the dev fixtures),
E2-B and E2-N (`e2-acceptance-scripts/`, `e2n-scripts/`), the calwt and chi-offset studies, `tests/data/w2/e2b.yaml`,
the I8 notebook, `examples/check_c6w.py`, `check_e0.py`, `tools/oracles/chunk_tasks/run.py`, `tools/oracles/w3b/compare.py`
and the calibrate how-to's example. None is edited: to reproduce a run made before this change, add `combine: ''`
to its KCROSS term.

Memory: KCROSS is solved in chunks of whole solution intervals and not by channel (`cal_pol.kcross`,
`per_channel=False`), so with scans combined its one interval holds every polarisation-calibrator scan, as Xf's
already did with `combine: scan`. A configuration whose per-scan KCROSS fitted `data.memory_limit_gb` can now be
refused for KCROSS unless `calibrate.average_time` is on (not measured here).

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

`research/results/cal-select/fixtures.py`, Windows workstation, heavy lock shared 2 slots, 13 s for both arms:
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
| two (2 xcal scans) | not given | K, G, Gpol | Kc (9.94 and 39.97 ns per scan → 31.87 ns), Xf, Df |
| two | `''` written | all | – |

On a single polarisation-calibrator scan the default changes no byte (table cells, keywords and subtables).
Archives: [results/cal-select/main.json](results/cal-select/main.json),
[results/cal-select/branch.json](results/cal-select/branch.json).

The gain-hash gate replays `complex` solves only (`tools/gain_hash_gate.py`) and does not move.

Tests (`tests/test_cal_select.py`): the grammar against casacore's rules; the configuration keys, their errors, the
unchanged stage hash without them and with `combine` written; the #75 default; and on a synthetic field with two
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
