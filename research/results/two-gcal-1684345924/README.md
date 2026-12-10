# Two gain calibrators on one track: rang against CASA on SARAO 1684345924

2026-12-10, branch `two-gcal-1684345924` from main `564b4ba8`. Hosts: nash (fetch,
conversion, rang, CASA in `rang-o-casa_6.7.6.14.sif` under apptainer).

**Status: protocol, frozen 2026-12-10 before any visibility of this block was read and before
any CASA run. Nothing fetched or run yet** (blocked on the archive link, section 8). Sections 1
to 6 change only by dated, labelled post-hoc amendments below them.

Kind of work: a correctness check of an existing feature (several fields in `fields.gcal`,
`gainfield ''` on the flux-scaled table, `fluxscale` with `transfer=''`), not a novelty or
quality claim (AGENTS.md "Claims"). A tester's team will run the same calibration on their side
and compare tables later; this note produces ours only.

## 1. Data

| Item | Value |
| --- | --- |
| Capture block | **1684345924** (`1684345924_sdp_l0`), SBID 20230501-0013 |
| Proposal | SCI-20220822-BD-01 (PI B. Das), "Observation of HD 142990 at L band part 1 re-observation"; public, QA good, AVAILABLE (online) on 2026-12-10 |
| Band, mode | L, 4k (4,096 channels, 856-1,712 MHz), 8 s dumps (0.125 Hz) |
| Antennas | 30: m000-m006, m012-m018, m025, m026, m029, m036, m038, m039, m045, m046, m048, m051, m053, m055, m058, m060, m061, m063 |
| Length, size | 9 h 00 m 42 s (2023-05-17 17:52 to 2023-05-18 02:53 UTC); 247.27 GB in the archive (the archive's own total, all scans) |
| Licence | public SARAO data; acknowledge "The MeerKAT telescope is operated by the South African Radio Astronomy Observatory, which is a facility of the National Research Foundation, an agency of the Department of Science and Innovation." and the proposal ID |

The archive page shows the start as 19:52, which is SAST (UTC+2); every time here is UTC, from
the observation's script log.

**Schedule** (script log; tags from its "calibrators are" lines):

| UTC | Field | Role (observatory tags) | Track |
| --- | --- | --- | ---: |
| 05-17 17:52-18:02 | J0408-6545 | flux, bandpass, delay | 600 s |
| 18:04-18:14 | J1331+3030 (3C 286) | polarisation | 600 s |
| 18:14 to 00:30, every ~33 min | J1517-2422 | gain | 120 s each, 13 scans (18:14, 18:47, 19:19, 19:52, 20:24, 20:57, 21:30, 21:43, 22:16, 22:50, 23:23, 23:55, 00:28) |
| 18:16 to 00:30 | HD142990 | target | 1,800 s each, between the J1517-2422 scans |
| 21:32-21:42 | J1939-6342 | flux, bandpass, delay | 600 s |
| 05-18 00:30:43-01:00:43 | HD142990 | target | 1,800 s (**T-before**) |
| 01:01:00-01:03:00 | J1517-2422 | gain, its last scan | 120 s (**S1**) |
| 01:03:18-01:05:18 | J1605-1734 | gain, its first scan | 120 s (**S2**) |
| 01:05:33-01:33:03 | HD142990 | target | 1,650 s (**T-after**) |
| 01:33, 02:03, 02:21, 02:40 | J1605-1734 | gain | 120 s each |
| 01:35, 02:05, 02:23 | HD142990 | target | 1,650, 960, 960 s |
| 02:42-02:53 | J1939-6342 | flux, bandpass, delay | 600 s |

So J1517-2422 is the gain calibrator to 01:03 and J1605-1734 from 01:03; S1 and S2 are back to
back. With linear interpolation in time over both fields pooled (`gainfield ''`), T-before lies
between two J1517-2422 solutions and T-after between two J1605-1734 solutions; the only rows
interpolated between solutions of different fields are those between S1's and S2's solution
times, that is the second half of S1 and the first half of S2. Those rows are the test of the
pooled interpolation; they are in the apply comparison (section 5) as gain-calibrator rows.

## 2. Selection, fetch and conversion

- **Selection:** every track scan on J0408-6545, J1331+3030, J1939-6342, J1517-2422 and
  J1605-1734, and the two target scans T-before and T-after. katdal's scan indices are read
  from the RDB and recorded in `fetch.json` before the conversion. Estimated 1,016 dumps, about
  65-80 GB of MVF chunks (visibilities, weights, flags); the other 13 target scans are not
  fetched.
- **Fetch:** `research/results/uhf-s-fetch/scripts/uhfs_fetch.py` unchanged (DL2/E2-N method,
  token in memory only, SHA-256 per chunk, 404s recorded as lost), into
  `~/rang-data/outputs/20261210-two-gcal-1684345924/mvf/` on nash, under
  `heavy_lock.py run --slots 4 --mem 8`, `nice -n 19 ionice -c3`, nohup, a DONE marker.
  Driver [scripts/tg_fetch.sh](scripts/tg_fetch.sh); the scan list and the selection rule are
  applied by [scripts/tg_scans.py](scripts/tg_scans.py) (`scans.json`, which must hold exactly
  two target scans).
- **Conversion:** E2-N's (`e2n-native.md` section 3): `mvftoms.py -f -a --flags
  static,cam,data_lost,ingest_rfi,predicted_rfi`, default `--quack 1`, no `--applycal`, no
  `--chanbin` (native 4,096 channels, as E2-N; rcw41's `--chanbin 8` was an imaging tutorial),
  full polarisation, no autocorrelations. Then E2-N's prep (`e2n_prep_ms.py`: token search of
  every subtable and keyword, SIGMA_SPECTRUM removed, SHA-256 of FLAG and FLAG_ROW). Every log is
  searched for `token=` and JWT strings.
- **Quota rule:** `quota -s` before the fetch and before each step that writes more than
  50 GB; stop if the projected peak (MVF + MS + MODEL_DATA, CORRECTED_DATA + the CASA copy,
  about 0.4 TB) would take the account above 9,500 G.

## 3. rang (the arm under test)

rang-core from main at the run's commit, built as a wheel on nash
(`oracles/build_rang.sh`'s method, target-cpu x86-64). Configuration
[two-gcal.yaml](two-gcal.yaml) with E2-N's strategy file beside it (`rang-core config check
two-gcal.yaml` without the MS, main checkout's venv, 2026-12-10: "valid for flag, calibrate,
apply"; checked again against the MS before the run), Stokes I only:

```yaml
fields:
  fcal: [J1939-6342]
  bpcal: [J1939-6342]
  gcal: [J1517-2422, J1605-1734]
  target: [HD142990]
data: {weights: uniform}
flag: {strategy: mk_rfi_flagging_calibrator_fields_firstpass.yaml}   # E2-N's copy
calibrate:
  model: {source: setjy, standard: Stevens-Reynolds 2016}
  refant: auto
  uvrange: ">150"
  average_time: true
  average_freq: true
  primary:
    field: [fcal]
    terms:
      - {type: K, name: K, solint: inf}
      - {type: G, name: G, solint: inf, calmode: ap, preapply: [K], interp: [linear]}
      - {type: B, name: B, solint: inf, preapply: [K, G], interp: [linear, linear]}
  secondary:
    field: [gcal]
    terms:
      - {type: G, name: Gsec, solint: inf, calmode: ap, preapply: [K, B], interp: [linear, linear]}
      - {type: F, name: F, solint: inf, calmode: ap, smodel: [1, 0, 0, 0],
         preapply: [K, B], interp: [linear, linear]}
apply:
  calwt: false
  targets:
    - field: [fcal]
      tables: [K, G, B]
      interp: [linear, linear, linear]
    - field: [gcal, target]
      tables: [K, F, B]
      gainfield: [J1939-6342, "", J1939-6342]
      interp: [linear, linear, linear]
run:
  stages: [flag, calibrate, apply]
```

Choices, each from E2-N's `e2n.yaml` unless stated: J1939-6342 as the only flux and bandpass
calibrator (two scans; SR2016 is its verified model; J0408-6545 is fetched but in no solve, as
E2-N); `average_time` and `average_freq` on (E2-N; the class B limits below were met with
them); no `A` term (Asec), so calibrate does not change FLAG and both tools solve on the same
flags; no polcal (J1331+3030 is fetched but not used: Stokes I check); `gainfield ''` on F as
asked; K and B from J1939-6342 by name. rang's F is CASA's `fluxscale(reference=<primary
fields>, transfer='')` on the gain-calibrator solves (`cal_fluxscale.py`).

## 4. CASA (the oracle)

CASA 6.7.6.14 (`rang-o-casa_6.7.6.14.sif`, apptainer on nash, as E2-N amendment 2). E2-N's
calls (`e2n_casa3b.py` `casa_calls`) without the polarisation terms, on a copy of the MS whose
FLAG is rang's after calibrate (the flag version rang's apply saved), MODEL_DATA from CASA's
`setjy` (usescratch true). Without polcal (`extendflags`) and the A term, FLAG after rang's
calibrate equals FLAG after its flag stage, so every CASA solve sees the flags rang solved on
(the lesson of `e2n-followup.md`: CASA's K lost 19 antennas on flags rang had extended after its
own K solve). The calls:

1. `setjy(field='J1939-6342', standard='Stevens-Reynolds 2016', scalebychan=True)`;
2. `gaincal` K, `gaincal` G (ap), `bandpass` B (`combine='scan'`, `fillgaps=0`) on J1939-6342;
3. `gaincal(field='J1517-2422,J1605-1734', caltable=Gsec, gaintype='G', calmode='ap',
   solint='inf', combine='', gaintable=[K, B], gainfield=['J1939-6342', 'J1939-6342'],
   interp=['linear', 'linear'])`;
4. G copied to Gapp, the same gaincal appended to it with `smodel=[1,0,0,0]`, then
   `fluxscale(caltable=Gapp, fluxtable=F, reference='J1939-6342', transfer='')` (both gain
   calibrators are the transfer fields);
5. `applycal` per rang entry: J1939-6342 with [K, G, B]; `field='J1517-2422,J1605-1734,HD142990'`
   with [K, F, B], `interp=['linear','linear','linear']`, `gainfield=['J1939-6342', '',
   'J1939-6342']`, `calwt=False`, `applymode='calflag'`.

Common: `refant` = rang's `refant_auto` names from its calibrate receipt, `refantmode='flex'`,
`minsnr=3`, `minblperant=4`, `uvrange='>150'`, `parang=False`, as E2-N.

Two oracle arms:
- **O1, CASA applies rang's tables** (K, F, B from rang's run) with step 5's entries, against
  rang's own CORRECTED_DATA. This isolates rang's apply: pooled `gainfield ''` and linear
  interpolation across the switch.
- **O2, CASA's own chain** (steps 1-5) against rang's chain.

## 5. Compared quantities and tolerances (cited, not new)

| # | Quantity | Metric | Tolerance | Source |
| --- | --- | --- | --- | --- |
| Q1 | Gsec, per field (J1517-2422, J1605-1734) | parallel-hand baseline products `g_p conj(g_q)`, relative difference rang vs CASA (O2) over matched solution intervals | median ≤ 7e-4, p95 ≤ 3e-3; flags reported | C2a class B (`a0-acceptance.md` 6.2, `c2a-gain.md`) |
| Q1r | Gsec amplitude and phase per antenna at S1 and S2 and the step S2 − S1 | `|g|` ratio and `arg` difference per antenna and correlation | reported, not gated (phase depends on the reference antenna's handling) | – |
| Q2 | fluxscale, per transfer field and spw | `fluxd` relative; `spidx[1]` absolute; `numSol` equal | `fluxd` ≤ 1e-3, `fitFluxd` ≤ 1e-3, `spidx[1]` ≤ 5e-3, `numSol` equal | C2d class B (`c2d-fluxscale.md` section 4); A0's F limit (≤ 1e-3) |
| Q3 | F table on the transfer rows | parallel-hand baseline products, relative | median ≤ 7e-4, p95 ≤ 3e-3 | C2d class B (C2a's) |
| Q4 | CORRECTED_DATA, O1 (CASA applies rang's tables) on T-before, S1, S2, T-after | per cell and correlation `|r − c| ≤ 1e-6 |c|` or `≤ 11 ε32 max_k |c_k|` | every cell; FLAG exact; FLAG_ROW equal | A0 class C (`a0-acceptance.md` 6.2; `c4b-apply-ms.md`; `interp-flagged.md`) |
| Q5 | CORRECTED_DATA, O2 (each tool's own tables) on T-before, S1, S2, T-after | `|V_rang − V_casa| / max_k |V_casa,k|` per cell and correlation, cells both leave unflagged | median ≤ 7e-4, p95 ≤ 3e-3; flags reported | C6W 4.2's CORRECTED_DATA class B (`c6w-polwire.md`) |
| Qk | K, G, B of the primary (O2) | K `|Δτ|`; fcal K G B composite products | reported: K median ≤ 0.01 ns, p95 ≤ 0.03 ns; composite median ≤ 7e-4, p95 ≤ 3e-3 | A0 6.2 term limits (context, not part of the verdict) |

Q4 and Q5 are also reported separately for the switch rows (between S1's and S2's solution
times). Expected before the run, from E2-N (`e2n-native.md` section 9, development data only):
E2-N's gcal K F B composite sat near the class B median bound (about 1.1e-3 on E2-B), so Q3 and
Q5 may miss on estimator differences that are not specific to two gain calibrators; that would
be reported as such, with Q4 as the feature's direct test.

**Verdict rule.** The two-gcal path is **consistent with CASA** if Q4 is met (rang's apply of
pooled F across the switch equals CASA's) and Q2 is met for both transfer fields. Q1, Q3 and Q5
are met or not met per field and are reported with the verdict; a miss on Q1, Q3 or Q5 that
also appears on the single-gcal field alone (S1's field before the switch) is attributed to the
estimator, not to the two-field path.

## 6. Receipts committed

`fetch.json` (scrubbed), the MS map (scan, field, dumps), rang's `config.resolved.json` and
calibrate/apply summaries, CASA's task spec and results, `scores.json` (Q1-Q5 and Qk), per-antenna
`gsec_switch.csv` (Q1r), `fluxscale.json` (both tools); no MS, table or chunk. Run paths and
timings in section 7 and `research/tool-timings.md`.

## 7. Results

Not run.

## 8. Blocker (2026-12-10)

SARAO archive links are per block (`gc-mosaic-tutorial.md`, 2026-11-28: "tokens are per
block"). No link for 1684345924 exists on nash (checked: `sarao-link.txt`,
`sarao-links-dl.txt`, `uhf-s/sarao-links.txt`, `gc-mosaic/links/`). The block is online and the
link is issued by the archive's observation list (right-click the row's Transfer status cell,
"Copy link to RDB file"). Moving it from that page to nash through the agent was refused (the
token would pass through the transcript). The fetch needs the owner to put one line,
`1684345924 L <url>`, in `~/rang-data/outputs/20261210-two-gcal-1684345924/sarao-link.txt` on
nash, mode 600 (the format `uhfs_fetch.py` reads).
