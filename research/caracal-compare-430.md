# rang against CARACal as shipped, continuum: plan for the v0.7.0 comparison (#430)

Issue #430, branch `claude/project-thread-ie2y4l`, 2026-12-12. **Status: protocol with the owner decisions of 2026-12-14 (section 9); frozen except
for the items section 9 leaves open (R3's block id, E2-N's location), which are filled in by
dated amendments before any data they touch is staged. Nothing here is measured, and no
code was changed or job run to write it.** It turns
[cubical-oracle.md](cubical-oracle.md) section 9 and the owner decisions of 2026-12-09
([roadmap.md](roadmap.md)) into rows, arms, measures, compute and steps. With the owner
decisions of section 9, sections 1-6 are the frozen proposal note that
`AGENTS.md` (Claims) asks for, committed before any comparison code or run.

Sources read: issue #430; roadmap.md (v0.7.0, owner decisions 2026-12-09);
cubical-oracle.md (sections 2, 3, 9); native-oracles.md section 8 (CARACal 1.2.2 on nash);
selfcal-caracal-65.md (#65's data, scoring and timing tiers); flux-gap-65-repeat (STATE log);
uhf-gate.md (blocks D and H, the CARACal arm's cost and failures); e2n-native.md;
tool-timings.md; CARACal v1.2.2's `meerkat-continuum-defaults.yml`, `selfcal_schema.yml`,
`flag_schema.yml` and `transform_schema.yml` (GitHub tag).

## 1. Question and decision rule

**Question (v0.7.0's goal):** can a MeerKAT user run their CARACal continuum configuration
through rang instead of CARACal, and get comparable images at lower cost?

**Decision rule (cubical-oracle.md 9.6, unchanged):** rang replaces CARACal on a row when it
is comparable on every quality measure against K (CARACal as shipped) **and** against Q (the
QuartiCal + Tricolour stand-in), and its tier-1 cost is lower than K's. A K-Q disagreement
beyond the floor is reported, and K decides. A row that misses is recorded as a known limit
and can ship as one (roadmap rule).

## 2. Arms

All arms of a row start from the **same visibilities and the same flags** (section 3.2).

| Arm | What runs | Of record? |
| --- | --- | --- |
| **K**, CARACal as shipped | CARACal 1.2.2 (`3838e747`) with its own stimela 1 images on nash (native-oracles.md section 8: CubiCal 1.6.3 at `ff219d07`, AOFlagger 2.13, WSClean 3.6, CASA for crosscal), driven by the shipped `meerkat-continuum-defaults.yml`: transform, prep, flag, crosscal, transform__2, prep__2, flag__2, selfcal (two `Fslope` rounds, `gsols_timeslots 120`, `cal_timeslots_chunk 240`, 4096² images). Only the deviations of section 3.3. | yes |
| **Q**, the stand-in | K's 1GC and K's target flags, then #65's hand-run selfcal sequence: WSClean 3.7 (native build) and QuartiCal 0.2.7 `delay_and_offset` with `mad_flags` (O-ws settings). CARACal 1.2.2's selfcal worker offers only `meqtrees` and `cubical`, so Q's selfcal cannot be CARACal-driven. Tricolour enters only the flagging row (R-F). | reported beside K, gated too |
| **R**, rang | `rang-core run` on a configuration translated from the same CARACal YAML (#353 when it lands; until then a hand translation committed next to it), then `rang-core selfcal` at the CARACal settings (Sd, `solint 120`, madmax `auto`, GeMClean `-padding 1.3` as in flux-gap-65-repeat). Target flags replaced by K's (section 3.2). | the arm under test |

## 3. Data and matching

### 3.1 Rows

Order as the issue says: #65's MS first, then the UHF and L-band gate fields, then one
held-out block read once.

| Row | Data | What it tests | Held out? |
| --- | --- | --- | --- |
| **R0**, selfcal only | #65's cut: `dev-img-3k` on nash (UHF block D 1752418159, target ILTJ153010, one scan, 225 × 8 s, 1,024 channels after rang's 4:1 average, 439,425 rows), base MS as in selfcal-caracal-65.md section 2, **with K's flag__2 applied** instead of D's flags | selfcal + imaging only; the existing floor (Q1 0.1 %, Q2 1.5 %, flux 0.2 %, image difference 0.10σ) was measured here from D's flags and is re-measured from K's | no (development) |
| **R1**, UHF full chain | UHF gate block D, 1752418159 (63 antennas, 4,096 channels, 544-1,088 MHz; 1934-638, 3C 286, CTD93 gain calibrator, target ILTJ153010 scans 17 and 33, 450 × 8 s) from the gate's converted MS (1,437,408 rows, 269 GB) | transform to final image, UHF | no (development) |
| **R2**, L-band full chain | E2-N, 1735268787 (62 antennas, 1,024 channels, 856-1,711 MHz; J0408-6545, 3C 286, J1939-6342, gain J1744-5144, target ASKAP J1745, 7 scans of about 281 dumps) | transform to final image in the band CARACal's defaults are written for | no (development) |
| **R3**, held out | a new public L-band block, never fetched or read, chosen from archive metadata only and pre-registered (capture block id and scan list committed) before it is staged. Fallback without a new fetch: UHF block H 1726220298's reserve target scans 40 and 44 (never read), but H's calibrators were read in the UHF gate | the claim; read once | yes |
| **R-F**, flagging (reported, not gated) | R1's and R2's raw MS | rang's flag stage against AOFlagger 2.13 `firstpass_QUV` (K) and Tricolour (Q): flagged fraction per stage, cell agreement, and each arm's image when it starts from its own flags | – |

### 3.2 Flags (owner decision 2026-12-09: "adopt CARACal flags")

- **Target:** every arm starts selfcal from K's target flags, the FLAG column of K's
  `*-corr.ms` after `flag__2`. R's target rows get it by a row and channel matched copy
  into rang's MS (a small tool, section 6 step 2; checked by a hash of the copied FLAG).
- **Calibrators:** open (decision D2). Recommended: adopt K's calibrator flags (the FLAG of
  K's `*-cal.ms` after `flag`) for the gated rows too, so the gated rows compare calibration,
  selfcal and imaging, and R-F carries every flagging difference. R's own end-to-end run
  from raw (its own flags) is then reported beside each full-chain row.
- Flags raised during the solves stay each arm's own (CubiCal madmax and post-error flags;
  QuartiCal `mad_flags`; rang's `solver_flags`); they are reported per arm.

### 3.3 Deviations from "as shipped" (apply to every arm alike, recorded before the run)

- **UHF (R0, R1):** `img_cell` 2″ for the UHF beam (as section 9.1 lists); `flag_spw`
  keeps the shipped L-band ranges or is emptied for UHF (decision D4; on the smoke the shipped
  ranges flagged 46 UHF channels, 4.5 %, and AOFlagger another 21.5 %).
- **Channel average of the target (R1):** `transform__2.split_field.chan_avg: 4` (1,024
  channels). Without it CubiCal cannot run on nash: at 1,024 channels and chunk 120 it peaked
  at 132 GB on #65's cut, so 4,096 channels would need about 530 GB, above nash's 503 GB.
  R2 is already 1,024 channels. This is the same 4:1 average as `dev-img-3k`.
- **CubiCal chunk:** `--data-time-chunk 120 --dist-max-chunks 1` (cubical-oracle.md 3,
  deviation of 2026-12-09); chunk 120 equals the solution interval.
- **Crystalball memory:** `meerkat_crystalball_memory_fraction: 0.3` (UHF gate H's edit; D
  peaked at 245 GB at the default 0.5).
- **MS shaping and known CARACal failures:** whatever CARACal needs to run, as recorded
  in native-oracles.md section 8 and uhf-gate.md (the `clearcal(addmodel=True)` over all
  fields before crosscal that D's r3 needed; `polcal.otfcal.label_cal: 1gc1`; `flag_mask`
  path). Each edit is a line in a committed `run.yml.diff`, made on a smoke before any row.
- **Threads:** `ncpu 16` for every tool. CubiCal in this image runs one solver thread per
  chunk (no TBB); that is CARACal's cost as shipped. An optional "tuned K" row (TBB build)
  may be added and labelled (section 9.5).
- **Held-out channels for Q1 (R1-R3):** #65's split (channels c mod 8 in {3, 4, 5, 6}
  flagged at the selfcal input, scored on {4, 5}) applied to every arm after the target
  flags, so Q1 exists on every row. This changes what K's selfcal sees in the same way as
  the others'; decision D5 if the owner prefers K strictly as shipped and Q1 on R0 only.

## 4. Measures (fixed before running, cubical-oracle.md 9.3)

Quality, per row, each arm against K and against Q:

| Measure | Definition | Tool on main or in `results/` |
| --- | --- | --- |
| Q1 | held-out channel robust rms, µJy, on the score MS with the shared mask (F and N variants) | #65 `score.py` |
| Q2 | final residual robust rms, ratio to the comparator | #65 `score.py final` |
| Flux, model | flux-gap M1: model flux of matched sources, median ratio and scatter | flux-gap `flux.py` |
| Flux, PyBDSF | PyBDSF 1.14.1 total flux of matched sources (≥ 23 on R0), median ratio, scatter, Theil-Sen slope with 95 % CI | flux-gap `flux.py` |
| Image difference | rms of (arm − comparator) inside 0.95° over the comparator's residual rms; peak ratio | cubical-oracle `imgdiff.py` |
| Calibrator rows (R1-R3) | corrected Stokes I of the secondary and 3C 286 per frequency bin against K (as UHF gate 4) | uhf-gate `rows` scripts |
| Gains (reported) | selfcal phases and delays against K and Q (cubical-oracle `compare.py`); not gated: C-Q already differ by 0.5° median | |
| Flags (reported) | flagged fraction after each stage and each solve | |

Cost, per arm and row: wall time, peak RSS and CPU-hours, **tier 1** (exclusive hold on
nash's lock, pinned, selfcal-caracal-65.md section 4), each arm run three times, median wall
and largest RSS. Tier-2 timings are reported as indicative and decide nothing.

## 5. Tolerances

Frozen per row **after K and Q have run on it and before R runs or anything of R is read**:
the K-Q difference is measured on that row, and the bound for R against K is that difference
per measure. A bound is then neither looser than the issue allows nor tighter than section
9.4 allows ("no bound tighter than the two comparators agree with each other"); see decision
D3, since the two texts can be read as pulling in opposite directions. Where K and Q agree
exactly by construction (shared 1GC on the calibrator rows) the floor is R0's (Q1 0.1 %,
Q2 1.5 %, flux 0.2 %, image difference 0.10σ) re-measured from K's flags. R3's bounds are
R2's, frozen before R3 is staged.

What to expect, from what is already measured: with madmax and `-padding 1.3`, rang matched
Q on #65's cut (Q3 1.0001, Q2 0.9997, Q1 1.0002; flux-gap-65-repeat). Before those fixes rang
was 0.30σ from both comparators where they were 0.10σ apart. GeMClean still differs from
WSClean by about +4 µJy per source. **The image-difference bound is the measure most likely
to miss**, and should be checked on R0 before the full-chain rows are spent.

## 6. Steps

| # | Step | Host, cost (estimates unless marked) | Depends on |
| --- | --- | --- | --- |
| 1 | Owner decisions D1-D6 (section 8): **taken 2026-12-14** (section 9) | none | – |
| 2 | Prerequisites on branches, cuts only: the flag copy tool (K FLAG → rang MS, by TIME, ANTENNA1/2, channel; hash check); the CARACal → rang translation for the defaults file (#353, or a hand translation committed as `caracal-defaults.rang.yaml` with a line-by-line map); one driver per arm (`k.sh` CARACal, `q.sh` the #65 sequence, `r.sh`), each writing receipts and `time.txt`; scorer wiring for the measures of section 4 | agent time; minutes of nash | 1 |
| 3 | **Smoke** of all three arms on #65's smoke cut (300 s) through the full drivers, scores not read; settle the `run.yml.diff` | nash shared, about 2 h (CARACal smoke took 38 min at 42 GB) | 2 |
| 4 | **R0**: K flag__2 on the base, then K, Q, R selfcal; K-Q floor; freeze R0 bounds; read R; tier-1 timing (three runs per arm) | nash; quality pass about 5 h (K 3.5 h at 132-155 GB, Q 45 min at 90 GB, R 35 min at 31 GB); tier 1 about 15 h exclusive | 3 |
| 5 | **R1** (UHF D): K end to end (smoke of crosscal first, it failed three times on D under 8f7bb363), Q selfcal on K's split, K-Q, freeze, R end to end | nash; K about 20-30 h (crosscal 12-18 h, crystalball up to 151 GB at fraction 0.3; selfcal about 7 h at 132-155 GB); Q about 3 h; R about 15-35 h (gate D's full run was 50:41 h shared, before selfcal-fastest and the calibrate speed-ups); disk about 2 TB under the 10 TB user quota | 4 read |
| 6 | **R2** (L band E2-N), as R1 | nash; K about 30-45 h (CubiCal on 1,970 integrations: about 12-13 h a solve at one thread); R about 20-30 h; disk about 1.2 TB. The MS must be found or refetched (D6) | 4 read |
| 7 | **R-F** flagging row on R1's and R2's raw MS: rang flag, AOFlagger (K's step) and Tricolour; agreement and images from own flags | nash shared, about 6-10 h (Tricolour on D needed 192 GB) | 5, 6 |
| 8 | **R3** held out: pre-register, fetch (owner's archive token), convert, run K, Q, R once, read with R2's bounds | about as R2, plus the fetch | 6 read, D1 |
| 9 | Write-up: verdict per row by section 1, timings in tool-timings.md, CHANGELOG known limits, close #430 | agent time | 8 |

Total, if every step runs once: about **5-7 days of nash** for the quality passes (most of it
K's single-threaded CubiCal and crystalball), plus **tier-1 holds** of about 15 h on R0 and,
if wanted on the full-chain rows (decision D5), about 3 × (K + R) per row, roughly
4-6 days exclusive each. Tier 1 on every row is likely not affordable on a shared host;
recommended: tier 1 on R0 and R1, tier 2 on R2 and R3, so the cost claim rests on R0 and R1.

Risk register:
- CARACal crosscal on UHF D failed three times under 8f7bb363 (MODEL_DATA outside fcal
  rows; otfcal label) before a hand `clearcal` made it run. Not checked whether 1.2.2 fixes it.
- CubiCal memory sets the floor: 132-155 GB per solve, and nash's shared lock is capped at
  320 GB; K blocks most other work while it runs.
- E2-N's MS may no longer exist (its follow-up outputs were deleted on 2026-11-19); a refetch
  needs a fresh archive token.
- rang's image difference to WSClean (section 5).
- "Comparable" depends on bounds measured on the same row; if K and Q agree very closely on
  R1, R needs WSClean-level deconvolution to pass.

## 7. Not in scope

Spectral line (gate L-1, #192, its own protocol); DD calibration; polarisation products
(polcal runs in K's crosscal but is not scored); qa against RACS (#394 not built); #65's
v0.8.0 speed claim beyond tier 1 at R0 (it shares R0's runs).

## 8. Owner decisions needed before freezing

- **D1. Held-out block (R3).** Recommended: a new public L-band block chosen from metadata and
  pre-registered, fetched with the owner's archive token (the coordinator asks before any
  SARAO request, 2026-12-09 D1). Alternative: UHF H's reserve scans, no fetch, weaker hold-out.
- **D2. Calibrator flags.** Recommended: adopt K's calibrator flags too in the gated rows;
  rang's own flags in a reported end-to-end row and in R-F.
- **D3. Tolerance direction.** The issue says "at least as tight as the K-Q agreement",
  section 9.4 says "no bound tighter than" it. Recommended: the bound equals the K-Q
  difference measured on the row (with R0's floor as the minimum).
- **D4. UHF `flag_spw`.** Recommended: empty for UHF (the shipped L-band ranges are not what a
  UHF user would keep), recorded as a deviation.
- **D5. Q1 and tier 1 scope.** Recommended: held-out channels on every row (Q1 everywhere);
  tier 1 on R0 and R1 only.
- **D6. E2-N.** Confirm whether its MS still exists (glacier `D:\rang` or nash); if not,
  whether to refetch it or use another L-band development block.

## 9. Owner decisions (2026-12-14)

Verbatim: "Do what you think is best". Every recommendation of section 8 is adopted:

- **D1.** R3 is a new public L-band block, never fetched or read, chosen from archive
  metadata only (1934-638 or J0408-6545 as primary, 3C 286 or 3C 138, a gain calibrator
  bracketing every target scan, 4-6 h, 60 or more antennas, 1,024 channels) and pre-registered
  by a dated amendment (capture block id, scan list, SHA-256 of the scan table) before it is
  staged. The fetch needs the owner's archive token; the coordinator asks for it.
- **D2.** The gated rows adopt K's calibrator flags as well as K's target flags. rang's own
  end-to-end run from raw (its own flags) is reported beside each full-chain row, and R-F
  carries the flagging comparison.
- **D3.** Each bound equals the K-Q difference measured on that row, with R0's re-measured
  floor as the minimum. Read this way, the issue's "at least as tight as the K-Q agreement"
  and cubical-oracle.md 9.4's "no bound tighter than" it are both met.
- **D4.** `flag_spw` is emptied for UHF (R0, R1) in every arm, recorded as a deviation.
- **D5.** Held-out channels (Q1) on every row; tier-1 timing on R0 and R1, tier 2 on R2
  and R3 (reported as indicative). The cost claim rests on R0 and R1.
- **D6.** Before R2, whoever is on nash or glacier checks whether E2-N's converted MS
  (1735268787) still exists and records its path and hash. If it is gone, it is refetched
  with the same scan selection (owner's token) before any other L-band block is considered.

Next: step 2 of section 6 (the flag copy tool, the CARACal translation, the three arm drivers
and the scorer wiring) on cuts, then step 3's smoke.

## Amendment 1 (2026-12-14, step 2 written; not run, nothing read)

The harness is in [results/caracal-compare-430/](results/caracal-compare-430/README.md).
Three details of sections 3-5 are fixed by it, before any data is read:

- **Q1's mask** is the cells whose gain is invalid in K or Q (the comparators), fixed with
  the bounds before R runs; on the full-chain rows each arm is scored on its own selfcal
  input (K and Q on K's flagged target, R on its own), since R's corrected data are its own.
- **Flux sources** come from PyBDSF on K's final image alone (`sources.py`: within 0.95°,
  total flux at least 10 × K's residual robust rms), before R exists.
- **R's 1GC** is a hand translation of the shipped crosscal section
  ([caracal-map.md](results/caracal-compare-430/caracal-map.md)): K1 G1 B1 K2 G2 B2 on the
  primary, K G K F on the secondary, each pre-applying the latest table of every other
  type, as CARACal's `solve()`. CARACal's two tfcrop (`A`) steps have no rang term: their
  flags arrive with K's calibrator flags (D2).

Open, for step 3's smoke: the items listed in the harness README.

## D6 check (2026-12-14, nash and glacier; nothing copied or deleted)

- **E2-N's converted MS exists on nash only:** `~/rang-data/outputs/e2n-20261116/e2n.ms`
  (`du` 105 G; `e2n.ms.flagversions` 5.4 G), built 2026-11-16 by `mvftoms.py` (e2n-native.md).
  It is not as converted: rang's flag, calibrate, apply and selfcal wrote FLAG on 2026-11-17
  (flag versions `rang_flag`, `rang_calibrate`, `rang_apply`, `rang_selfcal`); the native flags
  are kept as `flags.rang_original`. Before R2: restore `rang_original` on a copy and check DATA
  against e2n-native.md's hashes, recorded by a dated amendment with the path.
- **MVF chunks:** removed on nash 2026-12-01 (`MVF-REMOVED.txt`; `fetch.sh` and the chunk
  manifest `mvf-sha256-nash.txt` kept); glacier's `D:\rang\outputs\e2n-20261116\` no longer
  exists. A 15 G five-scan cut (`20261205-cal-avg-flag/e2n-native.ms`) is not R2's input.
- **R3:** the SARAO link on glacier and nash is scoped to 1735268787 alone (read scope,
  expires 2027-01-15); searching and fetching a new block needs the owner's archive login.

## Amendment 2 (2026-12-14, post hoc: after the S0 smoke, whose scores decide nothing; before any row)

- **Model flux (M1) against K is reported, not gated.** On the smoke K's final model held
  2.74 Jy against Q's 2.40 Jy with the same WSClean argv (CARACal's image ships WSClean 3.6,
  Q runs 3.7) while the restored images agreed, so M1 against K measures the imager version.
  M1 stays gated against Q, and its bound is the floor alone (0.2 %), never the K-Q
  difference (which would have been about 0.20). PyBDSF flux, Q1, Q2 and the image
  difference stay gated against both. `bounds.py` (`NOT_GATED`, `FLOOR_ONLY`).
- **R's 1GC memory.** `rang-core config check` refused `rang-r1.yaml` on R1's MS (default
  8 GB; K1/G1 at `solint inf` over 4,096 channels need 218 GiB). Both 1GC files now set
  `data.memory_limit_gb: 128` and `calibrate.average_time` / `average_freq: true`, CASA's own
  pre-averaging and G-type estimator, as the UHF gate and E2-N configurations. To re-check
  with `config check` on R1's MS before R1.
- **Bookings.** K's CubiCal solves need 132-155 GB at chunk 120 on R0 and R1: book 160 GB for
  K's phase D (the smoke's 64 GB is for the smoke only).

## Amendment 3 (2026-12-14): R3 pre-registered, from archive metadata only (nothing fetched)

Searched on archive.sarao.ac.za (owner signed in, 2026-12-14 14:06 SAST; read only): L band,
1K, the target filter for a primary with 3C 286 (`J1331+3030`, `3C286`) or 3C 138
(`J0521+1638`, `3C138`), then each block's katdal listing.

**R3 = capture block 1735872385** (`1735872385_sdp_l0`; proposal SCI-20241101-KR-02, "ASKAP
J1745 epoch 3 (part 1)", 2025-01-03 02:46-08:01 UTC, 5 h 15 min; public, QA good). 62
antennas (m000-m063 without m028, m035), bc856M1k, 1,024 channels, 8 s dumps, 2,362 dumps,
151.2 GB in the archive. Primaries J0408-6545 (start) and J1939-6342 (end), 3C 286, gain
calibrator J1744-5144 before and after every target scan. Its katdal listing is
[r3-1735872385-scans.txt](results/caracal-compare-430/r3-1735872385-scans.txt), SHA-256
`5fa66f459cea82a01d75988b3ef598363706324149934277eebc08acc8b4ff32`.

**Conversion selection** (katdal scan indices, `mvftoms --scans`, as E2-N's section 3):
- calibrators: 1 (J0408-6545), 3 (3C 286), 5, 9, 13, 17, 21, 25, 29, 33 (J1744-5144),
  35 (J1939-6342): 340 dumps;
- the middle three target scans 15, 19, 23 (843 dumps, 1.87 h), bracketed by gain calibrator
  scans and by unused target scans; 1,183 dumps in all;
- reserve, fetched only for one second attempt after a fix: target scans 27 and 31;
- untouched: target scans 7 and 11.

R3's roles in rows.json: fcal/bpcal J1939-6342 (as R2), gcal J1744-5144, target
ASKAPJ1745. R3's bounds are R2's, frozen before R3 is fetched (section 5).

**Same field as R2.** R3 shares R2's proposal, set-up, calibrators and target field
(E2-N is the same programme's 2024-12-08 block); it is a new block, 26 days later, never
fetched or read, so it meets D1, but it tests a new night of data, not a new sky. Other
candidates, and why not:
- 1735614984 (ASKAP J1745 epoch 2, 5 h 15 min, 61 antennas): also meets D1; the same field,
  one antenna fewer.
- 1743335366 and 1743354212 (WD40 epoch 1, parts 1 and 2, about 5 h, J0408-6545, 3C 138,
  gain calibrator J0735-1735 bracketing every target scan, QA good): a new field, but 59
  antennas, below D1's 60. The owner may prefer one of these for a new sky (a post hoc
  relaxation of D1, to be dated).
- 1724423492, 1724856587 (magnetars, 3 h 52-53 min, ten targets), 1758933989, 1756357818
  (3 h 43-46 min), 1694865689, 1694517085 (1 h 35 min): shorter than 4 h. 1745498246,
  1729827600, 1729218718, 1728526090, 1699240676, 1697855052, 1697172887,
  1724855490, 1724773737, 1555538350, 1555447352: under 1.5 h.

## Amendment 4 (2026-12-14): R3 is 1743335366 (WD40, new field); D1 relaxed to 59 antennas for this block

Replaces amendment 3's choice, before any restage request or fetch. The owner, 2026-12-14
14:15 SAST: "but the restaging didn't work untl now right? if it does then do the
recommnded one"; the coordinator read "the recommended one" as the new-field WD40 block.
**D1's antenna rule is relaxed from at least 60 to 59 for this block only** (owner,
2026-12-14); every other D1 rule holds.

**R3 = capture block 1743335366** (`1743335366_sdp_l0`; proposal SCI-20241101-KR-02, "WD40
epoch 1 (part 1)", 2025-03-30 11:50-16:52 UTC, 5 h 01 min; public, QA good). 59 antennas
(m006, m029, m038, m039, m055 absent), bc856M1k, 1,024 channels, 8 s dumps, 2,260 dumps,
131.1 GB in the archive. Primary J0408-6545 (start and scan 32), 3C 138 (J0521+1638), gain
calibrator J0735-1735 before and after every target scan, target WD40 (07:15:31.2
-19:39:54), a field rang has never read. Its katdal listing is
[r3-1743335366-scans.txt](results/caracal-compare-430/r3-1743335366-scans.txt), SHA-256
`aa311bb713ed85d415768caff80e5edc4d8cbf4412b54e84b5922e1ab4032406`.

**Conversion selection** (katdal scan indices, `mvftoms --scans`):
- calibrators: 2 and 32 (J0408-6545), 4 (3C 138), 6, 10, 14, 18, 22, 26, 30, 34, 38, 42
  (J0735-1735): 365 dumps;
- the middle three target scans 16, 20, 24 (672 dumps, 1.49 h), each bracketed by gain
  calibrator scans and by unused target scans (12 and 28); 1,037 dumps in all;
- reserve, fetched only for one second attempt after a fix: target scans 28 and 36;
- untouched: target scans 8, 12 and 40.

R3's roles in rows.json: fcal/bpcal J0408-6545, gcal J0735-1735, target WD40. Its bounds
are R2's, frozen before R3 is fetched (section 5).

**Rejected:** 1735872385 (amendment 3), which meets D1 but shares R2's field, set-up and
calibrators. Its scan table stays in the results as the record of that choice.

## Amendment 5 (2026-12-14): R3 is 1752217944 (ACJ0343M3917), online now; two dated deviations from D1

Replaces amendment 4's choice before any fetch. SARAO answered the 1743335366 restage
request on 2026-12-14: "The turnaround time for restaging is currently around 1 month"
(that request stays open; nothing more is done with it). The owner then chose, on a decision
card (2026-12-14 15:20 SAST), "1752217944, ACJ0343 field" from the online candidates, the
card adding: "New sky, 64 antennas, 5 h. Needs a 4:1 channel average and about 550 GB on
nash (4 s dumps). Pre-registered, then fetched after R0."

**R3 = capture block 1752217944** (`1752217944_sdp_l0`; proposal SCI-20241103-KK-02,
"ACJ0343M3917_setting", observer K. Knowles, 2025-07-11 07:13-12:15 UTC, 5 h 01 min; public,
QA good, AVAILABLE on 2026-12-14). 64 antennas, c856M4k, 4,096 channels of 209 kHz, 4 s
dumps, 4,524 dumps, 1,233 GB in the archive. Primary J0408-6545 (start, middle, end), 3C 138
(J0521+1638) twice, gain calibrator J0440-4333 before and after every target scan, target
ACJ0343M3917 (03:43:25.0 -39:17:10), a field rang has never read. Its katdal listing (from
the archive's GraphQL `details` field, the text its Details panel shows) is
[r3-1752217944-scans.txt](results/caracal-compare-430/r3-1752217944-scans.txt), SHA-256
`ad1f5d8e5d849643bddeb2f1bdd91ff175668dd93757b7d724b95c9924fefed7`.

**Deviations from D1** (owner's choice, dated here, before the fetch):
1. **Channels:** no online 1K imaging block exists (the 92 online 1K L-band blocks on
   2026-12-14 are all MeerTIME pulsar-timing tracks without calibrators). The 4,096 channels
   are averaged 4:1 to 1,024 channels of 836 kHz **at conversion**, by katdal's
   `mvftoms.py --chanbin 4` (no `--flagav`: a bin is flagged only when all its channels
   are). One MS is written and every arm (K, Q, R) reads that same MS, so the average is
   the same for all arms; the 1,024 channels span 856.0-1711.8 MHz, not the 1K product's
   channel centres.
2. **Dumps:** the 4 s dumps are kept (no `--dumptime`). Disk allows it: about 560 GB of
   chunks and an MS of about 230 GB against 2.26 TB free of the nash quota on 2026-12-14.
   The rows' time solution intervals in seconds are unchanged; any interval given in dumps
   or timeslots is doubled in the R3 row so that it spans the same time as at 8 s.

**Conversion selection** (katdal scan indices, `mvftoms.py --scans`):
- calibrators: 1, 27, 50 (J0408-6545), 3, 29 (3C 138), 5, 9, 13, 17, 21, 25, 31, 35, 39, 43,
  48 (J0440-4333): 932 dumps;
- the middle three of the nine full target scans, 19, 23, 33 (1,125 dumps, 1.25 h), each
  bracketed by gain calibrator scans and by unused target scans; 2,057 dumps in all;
- reserve, fetched only for one second attempt after a fix: target scans 15 and 37;
- untouched: target scans 7, 11, 41, 46, and the two-dump fragments 0 (J0408-6545) and 44
  (target).

R3's roles in rows.json: fcal/bpcal J0408-6545, gcal J0440-4333, target ACJ0343M3917. Its
bounds are R2's, frozen before R3 is fetched (section 5).

**Rejected, and why:** 1743335366 (WD40, amendment 4): about a month to restage, request
kept open. 1735872385 (amendment 3): R2's field. 1739503578: its target A3528S is the
S-band gate's field (results/sband-gate/s0-dev.yaml), not a new sky. 1681581675: target
NGC 3557 is extended. 1752992002 (same programme as R3, ACJ0358M2415, 63 antennas): a
fine reserve choice, not needed.

## Amendment 6 (2026-12-15, post hoc: after R3's fetch, before conversion; no visibility read)

**R3 accepts the 202 lost `sdp-l1-flags` chunks** (owner's choice "take a", 2026-12-15
13:43 UTC, between accepting the loss and choosing another block). Two fetch passes, on
2026-12-14 at 20:16 SAST and 2026-12-15 at 14:46 SAST, received HTTP 404 for the same 202
chunks. They are both channel halves (0 and 2048) of 101 dumps, 4.9 % of the 2,057 selected
dumps. Every `sdp-l0` chunk (visibilities and weights) is present. The receipts are
[results/caracal-compare-430/R3/](results/caracal-compare-430/R3/).

Affected dumps by katdal scan. Each entry is the dump's index in the whole block, with its
index inside the scan in parentheses:

| Scan | Field | Dumps | Lost | Dump index (index in scan) |
| --- | --- | ---: | ---: | --- |
| 1 | J0408-6545 | 153 | 6 | 12 (10), 61 (59), 71 (69), 81 (79), 82 (80), 101 (99) |
| 3 | J0521+1638 | 75 | 1 | 182 (5) |
| 9 | J0440-4333 | 30 | 2 | 704 (8), 714 (18) |
| 13 | J0440-4333 | 30 | 1 | 1126 (9) |
| 17 | J0440-4333 | 30 | 3 | 1541 (7), 1551 (17), 1561 (27) |
| 19 | ACJ0343M3917 | 375 | 23 | 1571 (1), 1581 (11), 1591 (21), 1601 (31), 1611 (41), 1621 (51), 1670 (100), 1700 (130), 1710 (140), 1722 (152), 1732 (162), 1752 (182), 1772 (202), 1831 (261), 1841 (271), 1851 (281), 1861 (291), 1871 (301), 1881 (311), 1891 (321), 1901 (331), 1911 (341), 1921 (351) |
| 21 | J0440-4333 | 30 | 4 | 1957 (7), 1967 (17), 1977 (27), 1978 (28) |
| 23 | ACJ0343M3917 | 375 | 20 | 1997 (12), 2007 (22), 2027 (42), 2037 (52), 2057 (72), 2096 (111), 2106 (121), 2116 (131), 2126 (141), 2145 (160), 2155 (170), 2165 (180), 2166 (181), 2175 (190), 2244 (259), 2245 (260), 2264 (279), 2304 (319), 2314 (329), 2324 (339) |
| 25 | J0440-4333 | 30 | 2 | 2373 (8), 2383 (18) |
| 27 | J0408-6545 | 150 | 8 | 2407 (5), 2417 (15), 2418 (16), 2447 (45), 2467 (65), 2496 (94), 2526 (124), 2546 (144) |
| 29 | J0521+1638 | 75 | 4 | 2613 (29), 2614 (30), 2623 (39), 2653 (69) |
| 31 | J0440-4333 | 30 | 2 | 2689 (16), 2699 (26) |
| 33 | ACJ0343M3917 | 375 | 20 | 2709 (0), 2719 (10), 2729 (20), 2749 (40), 2758 (49), 2778 (69), 2788 (79), 2808 (99), 2818 (109), 2828 (119), 2931 (222), 2941 (232), 2951 (242), 2961 (252), 3020 (311), 3030 (321), 3040 (331), 3050 (341), 3060 (351), 3070 (361) |
| 35 | J0440-4333 | 30 | 1 | 3106 (17) |
| 39 | J0440-4333 | 30 | 2 | 3521 (16), 3531 (26) |
| 43 | J0440-4333 | 29 | 1 | 3929 (8) |
| 48 | J0440-4333 | 30 | 1 | 4362 (24) |

Scans 5 and 50 lost nothing. Dump 2709 is the first dump of scan 33, which mvftoms's default
`--quack 1` drops anyway, so 100 of these dumps reach the MS.

**Handling: the dumps are flagged, not excluded.** katdal 0.23 fills a missing `flags` chunk
with `DATA_LOST` (`vis_flags_weights.py`, `errors=DATA_LOST`). The conversion's
`--flags static,cam,data_lost,...` therefore writes FLAG true for every baseline, channel and
correlation of these dumps. With `--chanbin 4` and no `--flagav`, a bin of four fully
flagged channels is also flagged. This is the conversion's own behaviour, already used for D
and H (14 and 24 lost flag chunks), with no extra step. The rows stay in the MS, so every
arm reads the same row and time grid, and flagcopy's row matching is unchanged. Excluding
the dumps would mean a hand-edited MS that differs from what mvftoms writes. Flagging is
also conservative: these dumps' static, cam and ingest RFI flags are unknown, so no arm
calibrates or images on them. Cost: 4.9 % of the selection, the same for every arm.
After conversion, the MS is checked: every row at the 100 dumps' timestamps must be fully
flagged. If any is not, those rows are flagged explicitly and the check is repeated. The
check is recorded in `results/caracal-compare-430/R3/`.

**Fetch bound, raised for this block only:** `fetch.sh` passes `--max-lost 0.0045`. Over
45,322 chunks this allows at most 203 lost chunks, against 45 at the default 0.001. The fetch
script's own rule still applies: `fetch.done` is written only when a pass at least an hour
after the previous one finds the identical lost list. The 202 chunks listed above are the
only loss accepted. A different list, or any failed chunk, stops the conversion.

## Amendment 7 (2026-12-16, post hoc: after R0's tier-2 read and the flux-cause study; before anything it describes is run)

**Owner decision** (Gijs, 2026-12-16, option a of
[flux-cause.md](results/caracal-compare-430/R0/flux-cause.md)): arm Q images with
`-major-iteration-mode single`, so the gate measures calibration and not the imager version;
and a planted-source test checks that the arms recover known point sources. **Post hoc:**
the single-mode image of Q's data has already been read once (flux-cause.md, Q37single:
PyBDSF/K 0.9993, image difference 0.080σ, model 4.3537 Jy). The full single-mode Q arm, its
bounds and the plant test below have not run.

### 7.1 Arm Q in single mode (R0s, R1, R2, R3)

- Every WSClean call of arm Q (all three images, so the selfcal models too, as K's WSClean
  3.6 behaves in all three) adds `-major-iteration-mode single`. Nothing else in `q.sh`'s
  argv changes. The mode is a row key (`rows.json` `q_major_iteration_mode`), set for R0s,
  R1, R2 and later R3; R0's row is unchanged and its run stays the record.
- K is unchanged. R is unchanged: GeMClean implements only `dual` (`core/src/gemclean/cli.rs`);
  a `single` mode is issue #541, not part of this comparison.

### 7.2 Row R0s: R0 read again with Q in single mode

- Run root `nash:~/rang-data/outputs/20261216-caracal-compare-R0s/runs/`. `K` and `R` are
  R0's run directories (symlinks; neither arm is rerun). Q is rerun (`timed.sh R0s Q`), then
  `post.sh R0s kq` freezes `R0s/post/bounds.json` with the default floor as on R0. That file
  is committed before `post.sh R0s r` reads R as run against it.
- R0's bounds (`R0/post/bounds.json`) and R0's reading stay in the record, superseded.
  **R0s's `bounds.json` is the FLOOR for R1-R3**, in place of R0's. Amendment 2's handling of
  M1 is unchanged.
- Expected from flux-cause.md (stated before the run; it decides nothing): K-Q about 0.1 %
  in PyBDSF flux and 0.08σ in image difference, so the bounds near the floors (0.002 and
  0.10σ); R as run (dual) about 1.03 and 0.27σ from K. R is then expected to miss against K,
  and against Q on PyBDSF flux, image difference and M1. Such a miss is the imager mode
  (#541), not R's calibration; 7.3 separates the two.

### 7.3 R's calibration diagnostic (reported, never gated)

R's final selfcal-corrected data (`CORRECTED_DATA`) imaged with WSClean 3.7 `single`
(`plant-img.sh wsc37s`, the flux-cause argv). The image measures of section 4 against K and
against Q (Q2, M1, PyBDSF flux, image difference; Q1 is not re-measured), set beside the
row's bounds by `bounds.py report`. On R0s here, and on R2 and R3 in the same way. Control:
GeMClean rerun on R's unplanted data against R's own final image (image difference).

### 7.4 Planted-source test (R0s), frozen here

- **Where:** into each arm's final selfcal-corrected visibilities, on a copy
  (`plant.py inject`: DATA of the copy = the arm's `CORRECTED_DATA` plus the sources; FLAG and
  weights unchanged; `CORRECTED_DATA` and `MODEL_DATA` dropped from the copy). **Limitation:**
  this tests each arm's final imaging and the flux measurement, not selfcal's response to
  the sources. A plant before selfcal would rerun K's CubiCal (about 4 h at 143 GB per row)
  and is not done.
- **Sources:** 40 points, `plant.py positions` with seed 430 from K's PyBDSF catalogue
  (`R0/post/cat-K.json`): whole-pixel offsets on K's grid (4,096 px of 2", SIN about R0's
  phase centre 232.545708°, +29.015944°), within 0.8° of the centre (0.22-0.79° drawn), at
  least 300" from each other, 120" from every K catalogue source and 600" from every one of
  50 mJy or more. Fluxes 1, 2, 4, 8 and 16 mJy, eight each (14-230 times K's residual rms of
  69 µJy, all above the 6σ auto-mask). The list is
  [R0s/plant-positions.json](results/caracal-compare-430/R0s/plant-positions.json),
  SHA-256 `b8370d2ce4e23766ba57b46a671c1aa5862336e84675e6bc7b5971fb6567c9e5`.
  Flat spectrum, Stokes I (XX and YY += S), apparent flux (no primary beam), added by a
  direct Fourier sum with `rang.core_catalog`'s sign convention (a unit test checks the sum
  against it).
- **Sign check, before any planted image is read:** a dirty image of K's planted copy; the
  median value at the 16 sources of 8 and 16 mJy must be at least 0.5 S and at least five
  times the value at the mirrored positions. If it fails, nothing is imaged and the cause is
  found.
- **Routes**, each imaging the arm's unplanted data (source `CORRECTED_DATA`) and the
  planted copy with the same argv (`plant-img.sh`):
  - gated: **K** = WSClean 3.6 (CARACal's `stimela_wsclean_1.8.0.sif`) on K's data;
    **Q** = WSClean 3.7 `single` on R0s's Q data; **R** = GeMClean (rang 7973a34c, R's
    final-image argv from its selfcal receipt) on R's data;
  - reported: WSClean 3.7 `dual` on R0s's Q data (the control) and WSClean 3.7 `single` on
    R's data.
- **Measures** per planted source (`plant.py measure`), each divided by the planted flux:
  (A) PyBDSF total flux in the planted image (flux.py's settings), matched within one
  restoring-beam bmaj; (B) the sum of (planted − unplanted) restored image within 1.5 bmaj,
  over the clean-beam area; (C) the same for the model; (P) the difference image at the
  planted pixel. (C) and (P) are reported.
- **Rule** (`plant.py read`): a route recovers the planted sources when (i) at least 38 of
  40 are matched, (ii) |median A − 1| ≤ 0.03 and (iii) |median B − 1| ≤ 0.02. Basis: at
  69 µJy a point source's PyBDSF flux scatters by about √2·rms/S, 10 % at 1 mJy to 0.6 % at
  16 mJy, and the median of 40 by about 1 %, so 0.03 is about three times that. B has no
  thermal noise (the same noise is in both images); 0.02 allows for deconvolution
  differences. A source that leaves a fraction f of its flux in the residual reads about
  1 + 0.30 f in B (flux-cause.md: the PSF sums to 1.30 clean-beam areas in the aperture).
- **Discrimination** (`plant.py discriminate`): median B over the 16 sources of 1 and 2 mJy,
  the dual control minus the single route, on the same Q data. If the difference is under
  0.02 in size, the test does not tell the two modes apart, and no mode is called truer.
  Otherwise the mode whose route meets the rule is the one that recovers planted flux.
  Expected (not a rule): dual reads high at the faint end.
- **What it decides:** the plant reading is recorded beside R0s's gated reading and does not
  change it. If K's route fails the rule, K's image is not a sound flux reference on this
  row; that goes to the owner, and no rule changes automatically.

### 7.5 Disk

R0's `post/score-K.ms`, `score-Q.ms` and `score-R.ms` (3 × 48 G; post.sh makes them again
from K's flagged target) are deleted before R0s. R3's `mvf/` chunks (651 G; the MS is
converted and hashed) may be deleted when R2 needs the space (owner, 2026-12-16).

## Amendment 8 (2026-12-16): R2's source MS (decision D6), staged and checked; before any R2 arm

Filled in from the staging receipts, before K starts on R2. It changes no rule: it names the
MS that `rows.json` R2 `source_ms` left as "TBD".

- **Source MS:** `nash:~/rang-data/outputs/20261216-caracal-compare-R2/runs/ms/1735268787.ms`,
  a `cp -a` of E2-N's converted MS `~/rang-data/outputs/e2n-20261116/e2n.ms` (1735268787,
  `--chanbin 4`, 1,024 channels) and its `.flagversions`, with its native flags restored
  from the flag version `rang_original` (CASA `flagmanager`, `merge='replace'`). 105 G,
  2,229,489 rows, fields J0408-6545, J1331+3030, J1744-5144, ASKAPJ1745 and J1939-6342.
  Roles as `rows.json` R2 (E2-N's configuration: fcal and bpcal J1939-6342, gcal
  J1744-5144, target ASKAPJ1745); J0408-6545 and J1331+3030 have no role in any arm.
- **Checks** (`R2/stage.sh`, rc 0, 43:41 wall in a shared 2-slot hold;
  [R2/stage/](results/caracal-compare-430/R2/stage/), `check.json` `"pass": true`):
  - rows 2,229,489, FLAG SHA-256 `50c7ea35…9194e` and FLAG_ROW SHA-256 `f2809997…2ec9`,
    each equal to E2-N gate 2a's reference ([results/e2n/flaghash-input.json](results/e2n/flaghash-input.json));
  - the DATA-state probe equal to `results/e2n/datastate.json` on J1939-6342, J1331+3030
    and J1744-5144;
  - DATA SHA-256 `a0e4bfeb20a6b45a0516976b51aaefe86e5f8eeec1d366f46126c1d5a9a5e233`
    (recorded; no earlier reference exists);
  - `rang-core config check` of `rang-r2.yaml` on the copy: valid for calibrate, apply.
- **How R2 runs** (`R2/chain.sh`, tier 2, shared 16-slot holds, nice 19): `kq` = K
  (CARACal 1.2.2 end to end), Q (WSClean 3.7 `single`, amendment 7), then `post.sh R2 kq`
  with `FLOOR` = R0s's frozen `post/bounds.json`; R2's `bounds.json` is committed before
  `r` = R and `post.sh R2 r` run. `CLEARCAL` is not set: it was needed on UHF D (X0), and
  is not assumed on L band. If K's crosscal fails, the cause is found and any rerun with it
  is a dated deviation.

## Finding (2026-12-16, R2 arm K's crosscal; reported, changes no rule)

K's crosscal on R2 wholly flags 42 of 62 antennas; K's target leaves `flag__2` 95.8 %
flagged (31.5 % on input), and under 3.2 and D2 every gated arm starts selfcal from those
target flags. Cause, read from K's logs, caltables and saved flag versions (nothing rerun;
scripts and logs in [R2/k-crosscal/](results/caracal-compare-430/R2/k-crosscal/), run on
nash under shared 1-slot holds, about a minute each):

1. **Calibrators enter crosscal 77.2 % flagged** (flag worker, CARACal 1.2.2 defaults:
   `flag_spw` 9.3 %, the static `meerkat.rfimask.npy` on baselines 0-1,000 m (443 of 1,024
   channels), AOFlagger `firstpass`). Baselines under 1 km lose the most: core antennas
   0.83 flagged, outer 0.56-0.75.
2. **The reference antenna is m000** (CARACal's default `refant: "0"`), at the array centre,
   so its baselines to the other core antennas are all under 1 km.
3. **Round 0 is fine:** K0, G0 and B0 (solint inf) flag only m001 and m029, the two antennas
   whose baseline to m000 has no unflagged sample on J1939-6342 (0.000).
4. **The primary's `tfcrop` step** (`auto_flagging`, CASA 5.8 flagdata on CORRECTED_DATA,
   timecutoff 4, freqcutoff 3, flagdata's defaults `extendflags`, growtime and growfreq 50)
   takes J1939-6342 from 78.3 % to 85.5 % flagged (applycal In/Out). It is the only
   flag-writing step between round 0 and K1.
5. **K1 (delay, solint 60 s) has no data for 42 antennas**: SNR 0 and delay 0 in all 10
   intervals, with no SNR or minblperant message in the log. CASA's K solve uses only
   baselines to the reference antenna. The 42 are exactly the antennas within 1 km of m000.
   On the flags entering crosscal, with B0 and G0's flags applied as K1 pre-applies them,
   their baseline to m000 is 0.000-0.168 unflagged; the 19 kept, all beyond 1 km, are
   0.263-0.440, a clean split.
6. **The loss propagates:** G1 and B1 pre-apply K1, and the secondary's K0, G0, K1 and F0
   pre-apply B1; all inherit the 42. `applycal` with `applymode="calflag"` then flags those antennas on every
   calibrator (J1939-6342 85.5 % to 96.9 %) and on the target, which `transform` and `flag__2`
   carry into K's `*-corr.ms`.

Not established: which samples `tfcrop` removed on the short m000 baselines, and why. No flag
version is saved between `tfcrop` and K1, and a growfreq-only model on the incoming flags
predicts the wrong set (46-49 antennas, m000 among them;
`k-crosscal-diag2.log`). A rerun of that one step would settle it; none was made.

**For the frozen plan.** No rule in sections 1-5 or the amendments stops a row or makes it
invalid on flag fraction, so R2 kq continues and its bounds freeze as written. What the row
then measures: every gated arm images K's set, 20 antennas (m000 plus the 19 beyond 1 km),
190 of 1,891 baselines (185 with any unflagged J1939-6342 sample) and about 4 % of the
target data, with no core antenna but m000.
R2 then compares calibration, selfcal and imaging on that sub-array, which is what CARACal
as shipped gives on this block; it does not answer section 1's question for a normal L-band
observation. The difference shows in R's own run from raw (D2, reported beside the row) and
in R-F. The owner decides before R2's `r` is run whether R2 stays gated as it is.

## R0s planted-source reading (2026-12-16, nash, rule 7.4 as frozen)

Receipts in [R0s/plant/](results/caracal-compare-430/R0s/plant/) (`*-read.json`,
`*-measure.json`, `chain-p.log`). Sign check passed earlier (`signcheck.json`). 40 of 40
matched on every route. Medians, A = PyBDSF, B = aperture, C = model (reported):

| Route | A | B | C | Recovers |
| --- | --- | --- | --- | --- |
| K, WSClean 3.6 on K's data (gated) | 1.0041 | 1.0002 | 0.9968 | yes |
| R, GeMClean on R's data (gated) | 1.0145 | **1.0284** | 0.8797 | **no**: B outside 0.02 |
| WSClean 3.7 `single` on R's data (reported) | 1.0053 | 0.9996 | 0.9959 | yes |

R's B by flux level, 1, 2, 4, 8, 16 mJy: 1.121, 1.067, 1.033, 1.013, 1.007; C 0.54, 0.76,
0.88, 0.95, 0.97. By 7.4's reading (B about 1 + 0.30 f), GeMClean leaves about 9 % of the
planted flux in the residual overall, and about 40 % at 1 mJy. WSClean 3.7 on the same
visibilities recovers. The shortfall is therefore in GeMClean's deconvolution of R's final
image, not in R's calibrated data. K's route recovers, so K's image is a sound flux reference
on this row. Per 7.4, this reading sits beside R0s's gated reading and does not change it.
Q's routes and the discrimination come with chain b (`post-r`, `diag`, Q `single` and `dual`).

## R0s read for arm R, diagnostic and discrimination (2026-12-17, nash, as frozen)

Chain b (`post.sh R0s r`, `R0s/diag.sh`, Q's plant routes, `plant.py discriminate`), all
rc 0. Receipts in [R0s/post-r/](results/caracal-compare-430/R0s/post-r/),
[R0s/diag/](results/caracal-compare-430/R0s/diag/) and
[R0s/plant/](results/caracal-compare-430/R0s/plant/). Bounds are R0s's frozen
`post/bounds.json`.

**Gated reading: R is not comparable on R0s**, against either comparator:

| Measure (bound) | R / K | R / Q |
| --- | --- | --- |
| Q1 F (0.001) | 1.0346 | 1.0347 |
| Q2 (0.015) | 1.0402 | 1.0438 |
| Flux M1 (0.002; gated only against Q) | 0.7253 | 0.7249 |
| Flux PyBDSF (0.002) | 1.0303 | 1.0328 |
| Image difference (0.10σ) | 0.268σ | 0.266σ |

**Diagnostic 7.3 (reported, never gated).** WSClean 3.7 `single` imaging R's final
calibrated data passes every bound against both comparators:

| Measure | against K | against Q |
| --- | --- | --- |
| Q2 | 0.9962 | 0.9997 |
| M1 | 1.0003 | 1.0003 |
| PyBDSF | 0.9994 | 1.0001 |
| Image difference | 0.081σ | 0.063σ |

A rerun of GeMClean with R's final argv reproduces R's final image exactly (difference 0).

**Plant routes on Q's data:** WSClean 3.7 `single` recovers (A 1.0070, B 0.9992, C 0.9959).
`dual` does not (A 1.0147, B 1.0292, C 0.8790). The discrimination reads faint B 1.0875 for
dual against 1.0082 for single, a difference of 0.079 against a bound of 0.02, so the test
tells the modes apart: single is the mode that recovers planted flux.

**Reading.**
- R's calibration matches K and Q within R0s's floors. The miss is in R's final imaging.
- GeMClean's plant numbers (B 1.0284, C 0.8797) are the same as WSClean `dual`'s (B 1.0292,
  C 0.8790). GeMClean behaves as the mode that leaves faint flux in the residual.
- This is a reading, not a cause. The cause in GeMClean is not established here and goes to
  the owner and an issue.

## R2 kq read and R2's bounds frozen (2026-12-17, nash, as frozen; nothing of R exists)

`R2/chain.sh kq` ended rc 0 at 07:09 SAST: K (CARACal 1.2.2 end to end), Q (WSClean 3.7
`single`, amendment 7), then `post.sh R2 kq` with `FLOOR` = R0s's frozen `post/bounds.json`
(harness `b5830f6a`, an ancestor of this commit; `post.sh`, `bounds.py`, the scorers and
`rows.json` are unchanged since). Receipts in [R2/post/](results/caracal-compare-430/R2/post/).
**This commit is amendment 8's freeze:** `R2/post/bounds.json` is committed before `r` runs.
R3's bounds are R2's (section 5).

All of it is measured on K's flag set: the 20-antenna sub-array and about 4 % of the target
data left by K's crosscal ([Finding 2026-12-16](#finding-2026-12-16-r2-arm-ks-crosscal-reported-changes-no-rule)).

| Measure | Q / K | K-Q deviation | Floor (R0s) | R2 bound |
| --- | --- | --- | --- | --- |
| Q1 F | 1.0016 | 0.16 % | 0.1 % | **0.0016** (K-Q) |
| Q2 | 1.0014 | 0.14 % | 1.5 % | 0.015 (floor) |
| Flux M1 (gated against Q only, floor only, amendment 2) | 0.9979 | 0.21 % | 0.2 % | 0.002 (floor) |
| Flux PyBDSF | 0.9985 | 0.15 % | 0.2 % | 0.002 (floor) |
| Image difference | 0.138σ | 0.138σ | 0.10σ | **0.138σ** (K-Q) |

**K-Q disagreements beyond the floor (section 1: reported, K decides):** Q1 F (0.16 % against
0.1 %), image difference (0.138σ against 0.10σ; R0s's K-Q was 0.070σ) and M1 (0.21 % against
0.2 %). Q itself is therefore just outside the M1 bound that R will be gated on against Q.
No cause for the larger K-Q difference on R2 is established here.

Reported beside it: Q1 robust rms F 467.8 µJy (K) and 468.6 µJy (Q), N 467.6 and 468.1 µJy;
PyBDSF 41 of 52 K sources (≥ 10σ within 0.95°) matched, median 0.9985, one outlier at 1.207;
`score.py final` Q3 median 1.0015 with robust scatter 0.016 over 41; flux.py outcome H1,
Theil-Sen slope -0.0042 (bootstrap 95 % -0.0071 to +0.0028), M0 1.0015; residual robust rms
364.8 µJy (Q) and 364.3 µJy (K); peak ratio 0.9982; model flux Q/K 1.065 (WSClean 3.7
`single` against CARACal's 3.6). The calibrator-row measure is not read at kq: K and Q
share K's 1GC, so `bounds.json` has no key for it; it is read with R. Gains of K and Q are
exported (`post/K.npz`, `Q.npz` on nash, 9 bins × 1,024 channels × 62 antennas) and compared
at R's read.

Cost, tier 2 on a shared host (indicative, decides nothing): K 55,624 s (15 h 27 min,
started 12:36 after 2 h 16 min in the lock queue), peak 154.0 GB, 23.4 CPU-h; Q 5,683 s,
peak 106.1 GB (above its 96 GB booking); `post.sh R2 kq` 1:31:20, 14.8 GB. nash quota after:
9,744 G used; nothing deleted in this step (K/, Q/ and ms/ are R's inputs; `post/score-*.ms`
kept until `post.sh R2 r` is known not to need them).

**Next (owner decision, not started):** whether R2's `r` runs gated as is (on K's 20-antenna
set), with R3 then read against these bounds.

## Amendment 9 (2026-12-17, post hoc: owner decision after R2's kq read; before any of R2's `r`)

**Decision (Gijs, 2026-12-17, on the coordinator's card; run approved 06:47 UTC):** R2's `r`
runs **ungated** and is **reported only**. Every measure is read against K and against Q,
with no pass or fail; `bounds.py read`'s verdicts are not used as a reading of R2.

**Reason:** K's crosscal (refant m000, the static rfimask on baselines under 1 km, the
primary's `tfcrop`) wholly flags 42 of 62 antennas
([Finding 2026-12-16](#finding-2026-12-16-r2-arm-ks-crosscal-reported-changes-no-rule)), so
every gated arm on R2 images a 20-antenna sub-array with about 4 % of the target data. That
does not answer section 1's question for a normal L-band observation.

**Consequence for R3:** R3 does not take R2's bounds (section 5 and the R2 kq read). R3 falls
back to R0s's frozen floors, `R0s/post/bounds.json`. R2's `R2/post/bounds.json` stays
committed as frozen and is read only as a reference.

Nothing else changes: R2's `r` runs `R2/chain.sh r` (`r.sh` and `post.sh R2 r`, harness and
configurations as committed).

## R2 `r` not started: nash quota (2026-12-17, nothing run, nothing deleted)

Before `chain.sh r`, nash's user quota read **9,757 G of 10,240 G** (`quota -s`), with the
task's cap at 9,800 G: about **43 G** free, and shrinking while other jobs write under the
same user. R's footprint on R2, from the sizes of the matching files already on disk, is at
least about **530 G**: the raw copy `R/1735268787.ms` (105 G, plus the columns `rang-core
run` adds), `R/target.ms` (about 74 G, as `K/target-flagged.ms`), `R/run.ms` (about 172 G,
as `Q/run.ms`), `R/selfcal` (about 4 G) and `post/score-R.ms` (about 173 G). The first
step alone, the 105 G copy, does not fit.

**Not read by `r` (grep of `r.sh`, `post.sh` stage `r`, `common.sh`), freeable with the
owner's word**, in `~/rang-data/outputs/20261216-caracal-compare-R2/runs/`:

| Path | Size | What deleting it costs |
| --- | --- | --- |
| `post/score-K.ms`, `post/score-Q.ms` | 2 × 173 G | kq's Q1 rerun (rebuilt by `prep.py score` from `K/target-flagged.ms`) |
| `Q/run.ms` | 172 G | Q rerun (rebuilt by `prep.py arm`) |
| `K/msdir/1735268787-ASKAPJ1745-corr.ms` (+ `.flagversions` 3.9 G) | 202 G | K's target intermediate; the Finding's open `tfcrop` question does not need it |
| `K/msdir/1735268787.ms` | 105 G | K's own raw copy with its saved flag versions: a rerun of K's `tfcrop` step (the Finding's open question) needs it, or a fresh copy of `ms/` |

Older rows (also not read by R2 `r`): R0s `post/score-{K,Q,R}.ms` 3 × 48 G, R0s `plant/`
108 G, R0 `runs/` 177 G, S0 `runs/` 53 G.

**`r` needs, keep:** `ms/`, `K/msdir/1735268787-cal.ms` (+ `.flagversions`),
`K/target-flagged.ms`, `K/output`, `Q/out` (final image and `gains-2.qc`), and `post/`'s
JSON, `K.npz`, `Q.npz` and `bounds.json`. Freeing the first two rows (518 G) leaves about
560 G, enough for R with little margin; the third row too gives about 760 G.

## R2 `r` read, ungated (2026-12-17, nash; amendment 9: reported only, no pass or fail)

`R2/chain.sh r` ran after space was freed on nash (at the read, `post/score-K.ms`,
`post/score-Q.ms`, `Q/run.ms` and K's target `corr.ms` were gone; quota 9,648 G after):
arm R (`r.sh R2`, rang `7973a34c`, the same build as R0s; harness `202da8c1`) 09:09-10:34
SAST, rc 0; `post.sh R2 r` 10:34-11:18, rc 0. Receipts in
[R2/post-r/](results/caracal-compare-430/R2/post-r/) (`read-K.json` and `read-Q.json` carry
`bounds.py read`'s verdicts; under amendment 9 they are not a reading and are not used).
Everything is on K's flag set: the 20-antenna sub-array, about 4 % of the target data.

| Measure | R / K | R / Q | Q / K (R2 kq) | R0s R / K | R0s R / Q |
| --- | --- | --- | --- | --- | --- |
| Q1 F (robust rms, R's gains) | 0.9785 | 0.9770 | 1.0016 | 1.0346 | 1.0347 |
| Q2 (final residual robust rms) | 0.9999 | 0.9985 | 1.0014 | 1.0402 | 1.0438 |
| Flux M1 (median) | 0.6875 | 0.6893 | 0.9979 | 0.7253 | 0.7249 |
| Flux PyBDSF (median, 40 matched) | 1.0105 | 1.0122 | 0.9985 | 1.0303 | 1.0328 |
| Image difference | 0.257σ | 0.269σ | 0.138σ | 0.268σ | 0.266σ |
| Q3 / M0 median (robust scatter, 41 sources) | 0.8908 (0.111) | 0.8942 (0.101) | 1.0015 (0.016) | 1.0565 (0.065) | 1.0630 (0.064) |

Reported beside it:
- Q1 robust rms: F 457.8 µJy and N (no gains) 458.2 µJy for R, against K's F 467.8 and
  N 467.6 µJy and Q's 468.6 and 468.1 µJy. N alone is 0.980 (R/K) and 0.979 (R/Q), so the
  2 % in Q1 F is already in R's score MS without gains (built from R's own selfcal input),
  not in R's gains. F/N: R 0.9991, K 1.0005, Q 1.0011. On R0s the offset was also in N, with
  the opposite sign (N R/K 1.033; F/N R 0.967, K 0.966). No cause for either is established
  here.
- flux.py outcome **H2-scale (model)** against both (Q/K was H1). Theil-Sen slope -0.0041
  (bootstrap 95 % -0.038 to +0.009) against K and -0.0032 (-0.027 to +0.019) against Q,
  both intervals containing 0; median ΔF -1.24 mJy (K) and -1.18 mJy (Q).
- `diff`: peak ratio 1.0082 (K) and 1.0101 (Q); model sum ratio 1.0112 (K) and 0.9498 (Q,
  whose WSClean 3.7 model is 1.065 × K's); residual robust rms ratio 0.9999 and 0.9986;
  dynamic range ratio 1.0083 and 1.0116.
- PyBDSF ratios have three outliers (3.50, 1.54, 1.40 against K; 3.54, 1.27, 1.39 against
  Q); R2 kq had one (1.207). Beam identical to K's within 0.001″.
- Not read by `post.sh r`: no step compares R's gains with `K.npz` and `Q.npz` (only
  `gains-R` exports `R.npz`, delay model 177 intervals fitted, none refused), and the
  calibrator-row measure has no step either (checked in `post.sh`, `r.sh`, `row.py` and
  `rows.json`; `R/out` holds only flag, split and weight receipts). Both stay open; the R2 kq section's "read with
  R" was not carried out by the harness as committed.

**Reading (ungated).**
- On R2, R's final image matches K and Q in noise (Q2 within 0.15 %) where on R0s it was
  4 % higher. The image difference (0.26-0.27σ) is the same as on R0s and about twice K-Q's
  0.138σ.
- The flux picture is mixed and not a clean deficit: PyBDSF reads R 1.1-1.2 % above K and Q
  (R0s: 3.0-3.3 %), M0/Q3 reads 11 % below with six to seven times K-Q's scatter, and M1 stays at
  0.69 (R0s 0.73). With 20 antennas and 4 % of the data, the per-source scatter is large.
- R ran GeMClean at `7973a34c`, where `dual` was the only major-iteration mode, as on R0s.
  The cloud note on why `dual` loses faint flux (radler's auto-mask frozen after iteration
  1's first minor loop) is relevant: `research/dual-mask-430.md` on branch
  `claude/project-thread-fy2x36` (research only, not on main at this commit).
- Under amendment 9 this row answers nothing for a normal L-band observation; R3 is read
  against R0s's floors.

Cost, tier 2 on a shared host (indicative): arm R 5,124 s (1 h 25 min), 4.5 CPU-h, peak
116.0 GB (`rang-core run` 1,097 s at 113.7 GB, `rang-core selfcal` 2,808 s at 32.1 GB; the
105 G copy 428 s); `post.sh R2 r` 2,609 s, 14.8 GB. nash keeps `R/` (446 G) and
`post/score-R.ms` (173 G); nothing deleted in this step.

## Amendment 10 (2026-12-17, post hoc: after R2's `r` read; before R2's rerun of R)

**Decision:** the owner left the choice among #430's dual-mode options to the coordinator.
Option (a) is taken: arm R's GeMClean runs `-major-iteration-mode single`, as arm Q's
WSClean does (amendment 7.1). This supersedes 7.1's "R is unchanged". **Post hoc:** R0s's R,
its plant test and R2's R have been read in `dual`.

**Reason:** the frozen-mask mechanism in
[dual-mask-430.md](https://github.com/gijzelaerr/rang-core/blob/8ceb3fed9443339244130bc3d2c054f07052b73d/research/dual-mask-430.md)
(branch `claude/project-thread-fy2x36`). In `dual`, radler's Högbom auto-mask is built from
the model after iteration 1's first minor loop and never grows. Every source below about
(1 − `mgain`) × peak keeps about 6σ in the residual. GeMClean copies this exactly. R0s's plant
curve (C 0.54 at 1 mJy to 0.97 at 16 mJy) is that signature. WSClean 3.7 `single` on R's own
data passed every bound (7.3 on R0s), and #541's host run gives GeMClean `single` equal to
WSClean `single` and to K on R0's data (major-single-541.md section 9).

**Argv.** `image.extra_args` is the only route to GeMClean's flags in `rang-selfcal-*.yaml`,
and `rang-core selfcal` has no per-image form of it. So all three images change: the round-1
and round-2 models too, and with them R's gains. This matches Q, whose three WSClean calls
all take `single` (7.1). R2's final image, from `R2/post-r/R-selfcal-summary.json` (the
`rang-core selfcal` summary of the run read above):

- before: `-size 4096 4096 -scale 1.3asec -weight briggs 0.0 -niter 1000000 -gain 0.1
  -mgain 0.9 -auto-threshold 0.5 -j 16 -wgridder-accuracy 0.0001 -channels-out 3
  -join-channels -fit-spectral-pol 2 -auto-mask 6.0 -data-column CORRECTED_DATA -field 0
  -no-update-model-required -memory-limit 48 -no-mf-weighting -padding 1.3`
- after: the same, followed by `-major-iteration-mode single`.
- Rounds 1 and 2 differ from the final image only in `-auto-mask 10.0 -data-column DATA`
  (round 1) and `-auto-mask 6.0` (round 2), and gain the same two words.

The change is one line in `rang-selfcal-r2.yaml`. R1's and R3's selfcal configurations take
the same line before they run. Nothing else in r.sh, post.sh or the bounds changes.

**Build (a second change, forced).** rang `7973a34c` (the S0 venv used by R0s's R and R2's
first R) refuses every mode but `dual` (`cli.rs`: "only radler's default, dual"). So R runs
a new venv, built as S0's `setup.sh` builds it, at origin/main `59f73c17`. That commit holds
#541's `single` (`03e56614`) and the opt-in `-radler-residual` (`0fd03da7`, not used here).
`R2/chain.sh` points `RANG_VENV` at it and refuses to start R without that `BUILD_COMMIT`.
The harness Python (`PY`, `BPY`) stays S0's. The whole arm runs on the new build, 1GC
included, so arm R is "rang at `59f73c17`" end to end. The new run is not R2's first R with
only the mode changed: 118 commits between the two builds touch `core_pipeline.py`, the
selfcal code or GeMClean.

**Rows rerun.**

- **R2: arm R, from a clean `R/`,** then `post.sh R2 r`. It is ungated and reported only,
  as amendment 9 says. R2's first R reading above stays as the record of `7973a34c`
  `dual`. Its receipts are in `R2/post-r/`, now with the selfcal summary and receipt.
- **Why a clean `R/` and not selfcal alone:**
  - `R/1735268787.ms` is r.sh's working copy, not a staged input. `cp -a` of `ms/`
    (105 G), then `rang-core run` wrote calibrate and apply into it (241 G, flag versions
    `rang_calibrate_*` and `rang_apply_*`). Left in place, r.sh skips `stage` and calibrates
    already-calibrated data.
  - `R/run.ms` carries selfcal's own flags (flag version `rang_selfcal_*`).
  - The build changes 1GC too.
- **R0: not rerun.** It is superseded by R0s and stays the record (Q `dual`, R `dual`).
- **R0s: arm R must be rerun for the R0 row's verdict to hold.**
  - The decision rule (section 1) is read per row on arm R as defined. The cost claim rests
    on R0 and R1 (D5).
  - R0s's gated R reading ("not comparable") and its plant route R are of `dual` at
    `7973a34c`, an arm that no longer exists.
  - The bounds and floors are K-Q only (section 5, 7.2), so `R0s/post/bounds.json` and R3's
    floors stand without it.
  - The rerun needs its own `R0s/R`, since `R0s/R` today is a symlink into R0's record. It
    also needs a `rang-selfcal-r0s.yaml` (r.sh reads `rang-selfcal-<row>.yaml`), which is
    `rang-selfcal-r0.yaml` plus this line. It is not written here.
  - Cost: R0's R was 39 G and 35 min, and its score MS 48 G.

**Expected (stated before the rerun; decides nothing):** R's faint-source flux moves toward
K's. PyBDSF and M1 against K and Q should come near R0s's 7.3 diagnostic, as WSClean
`single` did on R's data. The image difference is expected to fall from 0.26-0.27σ toward
K-Q's 0.138σ. On R2 the 20-antenna sub-array limits what any of it means (amendment 9).

**Disk.** At the 15:00 read, quota was 9,648 G. R2's `R/` holds 447 G and
`post/score-R.ms` holds 173 G. Both are removed before the rerun, leaving about 9,028 G.
The rerun writes them again to about the same size, so the peak is about 9,650 G. Add about
5-10 G for the build, about 140 G under the 9,800 G cap.

## R2 `r` read with arm R in `single` (2026-12-17, nash; amendment 9: ungated, reported only)

Arm R rerun under amendment 10 from a clean `R/`: `r.sh R2` (harness `ace733e0`) on the
`venv-single` build at rang `59f73c17` (`R/provenance.txt`, `R/out/rang-build.txt`),
15:33-16:45 SAST, rc 0; `post.sh R2 r` 16:45-17:28, rc 0. Checked before reading: all three
GeMClean calls (round 1, round 2, final `image-report.json` argv) end in
`-major-iteration-mode single`, and the selfcal summary names `venv-single`'s Python as
GeMClean. Receipts in [R2/post-r-single/](results/caracal-compare-430/R2/post-r-single/);
the `dual` read's receipts stay in `R2/post-r/`. `read-K.json` and `read-Q.json` carry
`bounds.py read`'s verdicts (R/K misses `q1_f` and `imgdiff`, R/Q misses `q1_f`); under
amendment 9 they are not a reading and are not used. Same footing as the `dual` read: K's
flag set, the 20-antenna sub-array, about 4 % of the target data.

| Measure | R / K single | R / Q single | Q / K (R2 kq) | R / K dual | R / Q dual |
| --- | --- | --- | --- | --- | --- |
| Q1 F (robust rms, R's gains) | 1.0035 | 1.0019 | 1.0016 | 0.9785 | 0.9770 |
| Q2 (final residual robust rms) | 1.0022 | 1.0008 | 1.0014 | 0.9999 | 0.9985 |
| Flux M1 (median) | 0.9979 | 1.0001 | 0.9979 | 0.6875 | 0.6893 |
| Flux PyBDSF (median, matched) | 0.9992 (41) | 1.0018 (41) | 0.9985 | 1.0105 (40) | 1.0122 (40) |
| Image difference | 0.146σ | 0.092σ | 0.138σ | 0.257σ | 0.269σ |
| Q3 / M0 median (robust scatter, 41 sources) | 0.9985 (0.016) | 1.0002 (0.011) | 1.0015 (0.016) | 0.8908 (0.111) | 0.8942 (0.101) |

Reported beside it:
- Q1 robust rms: F 469.4 µJy and N 468.9 µJy for R (K: 467.8, 467.6; Q: 468.6, 468.1).
  N alone is 1.0028 (R/K) and 1.0019 (R/Q); F/N is 1.0011 (K 1.0005, Q 1.0011). The `dual`
  read's 2 % offset in N (0.980) is gone; its cause was not established and is not here
  either.
- flux.py outcome **H1** against both (the `dual` read was H2-scale). Theil-Sen slope
  -0.0016 (K) and +0.0015 (Q); median ΔF -27 µJy (K) and +24 µJy (Q), against -1.24 and
  -1.18 mJy in `dual`.
- `diff`: peak ratio 0.9980 (K) and 0.9998 (Q); model sum ratio 1.095 (K) and 1.028 (Q);
  residual robust rms ratio 1.0023 and 1.0009; dynamic range ratio 0.9957 and 0.9989.
- PyBDSF: 41 matched (40 in `dual`); largest ratios 1.226 and 1.079 against K, 1.078 and
  1.053 against Q (`dual`: 3.50 and 3.54).
- Still not read by `post.sh r`: R's gains against `K.npz`/`Q.npz` and the calibrator-row
  measure (as in the `dual` read).

**Reading (ungated).**
- `single` closes every gap the `dual` read showed. On each measure R/K now lies within
  about 0.002 of Q/K, and R/Q within 0.002 of 1. M1 goes from 0.69 to 1.00, and Q3/M0 from
  0.89 (scatter 0.11) to 1.00 (scatter 0.011-0.016, K-Q's own level). The image difference
  falls from 0.26-0.27σ to 0.146σ against K, about K-Q's 0.138σ, and to 0.092σ against
  Q. That makes R closer to Q than Q is to K, which fits R and Q both running `single`.
- This is what amendment 10 expected: the faint-flux loss of the earlier R2 and R0s arms
  was the `dual` frozen mask, not calibration. It is not a full attribution. The build
  changed too (118 commits touching the pipeline, selfcal or GeMClean between `7973a34c`
  and `59f73c17`), so the mode is not the only difference.
- Under amendment 9 this row answers nothing for a normal L-band observation (20 antennas).
  R0s's R in `single` is the rerun that bears on the decision rule (amendment 10).

Cost, tier 2 on a shared host (indicative): arm R 4,310 s (1 h 12 min), 5.0 CPU-h, peak
107.1 GB, under a 16-slot, 140 GB hold. `rang-core run` took 877 s at 106.1 GB,
`rang-core selfcal` 2,388 s at 25.7 GB, and the 105 G copy 309 s (`R-steps.tsv`). `post.sh
R2 r` took 2,612 s at 14.8 GB. The `dual` arm took 5,124 s.

Against K: R took 4,310 s and K 55,624 s (15 h 27 min), about 1/12.9. K's time comes from
its own earlier run on the same host (nash, 2026-12-16 12:36, the same 36 cores). The load
was not comparable: `measure.json` gives K's other processes a mean of 6.2 cores (p95 21.9),
against R's 0.36 (p95 0.83) and Q's 0.35. K ran on a busier host, so the ratio flatters R
by an amount this run cannot measure. K also used 23.4 CPU-h against R's 5.0 CPU-h (4.7×),
which depends less on load. Q (WSClean 3.7 `single` + QuartiCal on K's corr.ms, no 1GC)
took 5,683 s.

nash keeps `R/` and `post/score-R.ms` from this run; nothing deleted in this step.

## R0s arm R rerun in `single` (2026-12-17, nash; amendment 10; R0s's gate in force)

Setup, committed before the run:

- `rang-selfcal-r0s.yaml` is `rang-selfcal-r0.yaml` plus amendment 10's
  `-major-iteration-mode single` in `image.extra_args`, as `rang-selfcal-r2.yaml`.
- `R0s/chain.sh s` runs arm R (`timed.sh R0s R`, 16 slots, 48 GB; R0's R peaked at 29.9 GB)
  on `venv-single` (rang `59f73c17`), then `post.sh R0s r`. It refuses to start without
  that `BUILD_COMMIT` or while `R/` is still a symlink.
- On nash, nothing deleted, R0's files untouched: `runs/R` (the symlink into R0's `R/`) is
  renamed `runs/R-r0-dual-link`, and a new `runs/R/` is made. The `dual` post r outputs
  (every `*R*` file in `post/` except `score-R.ms`) and a copy of `post/steps.tsv` are moved
  to `post/r-dual-7973a34c/`. Their rows are dropped from the live `steps.tsv`, which
  otherwise skips them. `score-R.ms` is made from K's base on this row (`kind: selfcal`), so
  it does not depend on R and is reused. The `dual` receipts stay in `R0s/post-r/`.
- The read is by R0s's frozen `post/bounds.json` (section 5, amendment 7.2).

### R0s gated read, arm R in `single` (2026-12-17 20:37 SAST, nash, R0s's frozen bounds)

`R0s/chain.sh s` (harness `0dedef2f`): arm R 19:48-20:17 SAST, rc 0; `post.sh R0s r`
20:17-20:37, rc 0. Checked before reading: `R/provenance.txt` and `R/out/rang-build.txt`
name rang `59f73c17`; round 1, round 2 and the final `image-report.json` argv carry
`-major-iteration-mode single`; the selfcal summary names `venv-single`'s Python;
`heldout` flagged the same 512 channels as R0's R. Receipts in
[R0s/post-r-single/](results/caracal-compare-430/R0s/post-r-single/); the `dual` read's
stay in `R0s/post-r/`.

**Gated reading: R is comparable on R0s against both K and Q** (`read-K.json`,
`read-Q.json`: `missed: []`, `comparable: true`). This replaces the `dual` arm's "not
comparable" for the quality leg of the R0 row.

| Measure (bound) | R / K single | R / Q single | Q / K | R / K dual | R / Q dual |
| --- | --- | --- | --- | --- | --- |
| Q1 F (0.001) | 0.9996 | 0.9998 | 0.9998 | 1.0346 | 1.0347 |
| Q2 (0.015) | 0.9958 | 0.9993 | 0.9965 | 1.0402 | 1.0438 |
| Flux M1 (0.002; gated only against Q) | 1.0007 | 1.0007 | 1.0001 | 0.7253 | 0.7249 |
| Flux PyBDSF (0.002) | 0.9996 (336) | 1.0001 (338) | 0.9996 (335) | 1.0303 | 1.0328 |
| Image difference (0.10σ) | 0.083σ | 0.059σ | 0.070σ | 0.268σ | 0.266σ |
| Q3 / M0 median (robust scatter), reported | 0.9993 (0.011) | 1.0000 (0.004) | 0.9990 (0.009) | 1.0565 (0.065) | 1.0630 (0.064) |

Reported beside it:
- Q1 robust rms: F 61.91 µJy, N 64.07 µJy for R (K 61.94, 64.15; Q 61.93, 64.11).
- flux.py: H2-additive against K (Theil-Sen slope -0.0005, median ΔF -6.3 µJy), H1 against
  Q (slope 0.0000, ΔF -0.3 µJy); `dual` was about -1.2 mJy.
- `diff`: peak ratio 0.9995 (K), 1.0003 (Q); model sum ratio 1.0017, 1.0019; residual
  robust rms ratio 0.9958, 0.9994.
- PyBDSF: one matched pair is about 20× in every arm pair that holds R (22.6 vs K, 18.2 vs
  Q, 26.1 in `dual`), a cross-match outlier the median ignores; the next largest are 1.12
  (K) and 1.31 (Q). Not investigated here.
- Not read by `post.sh r`: R's gains against `K.npz`/`Q.npz` and the calibrator-row measure.

**Not covered by this read.**
- The build changed too (`7973a34c` to `59f73c17`), so the mode is not the only difference
  from the `dual` arm. The flip from `dual` to `single` is what amendment 10 expected
  (and 7.3's WSClean `single` diagnostic on R's own data), not a full attribution.
- The plant route `R gem` and `diag` are still of the `dual` arm on R0's `R/`. They were not
  rerun.
- Cost leg of the decision rule: tier 2 on a shared host only, indicative. Arm R 1,735 s
  (heldout 108 s, selfcal 1,626 s), 4.5 CPU-h, peak 28.8 GB, neighbour cores mean 0.33.
  R0's K took 14,481 s and 5.9 CPU-h at 143 GB (neighbour mean 10.9), R0's `dual` R 1,628 s
  and R0s's Q 2,693 s. The wall ratio K/R (about 8.3) compares runs under very different
  load. No tier-1 cost exists for this row, so the cost leg is not established here.
- `post.sh R0s r` took 1,172 s at 4.6 GB.

nash keeps `runs/R/` (39 G) and `post/` (score-R.ms reused); quota 9,721 G after the run.
Nothing deleted.

## R0s tier-1 cost and the PyBDSF outlier (2026-12-17)

**Tier-1 cost: not run, blocked on nash's quota.** Section 4 and 4.3 of
`selfcal-caracal-65.md` define tier 1 as an exclusive hold, pinned (`PIN=20-35`, 16 threads),
three runs per arm, median wall and largest RSS, a run valid at mean neighbour load at most
4 cores. On R0s that is K, Q and R three times each, about 15-16 h of exclusive holds (K about
4 h a run). One run of each arm needs its own fresh root (`k.sh`'s `[ -d ... ] ||` guards
skip staging otherwise), so the disk need is one arm at a time:

| Arm | Peak on disk per run | Fits in 79 G headroom (9,721 G used, ceiling 9,800 G) |
| --- | --- | --- |
| K | 82 G (corr.ms 54 G, `target-flagged.ms` snapshot 21 G, `output/` 6.5 G) plus WSClean and CubiCal temporaries | no |
| Q | 52 G (`run.ms` 48 G, `out/` 3.8 G) | yes |
| R | 39 G (`run.ms` 34 G, `selfcal/` 3.8 G) | yes |

K, the number the speed claim needs, does not fit, so no hold was taken and nothing was
written on nash (`20261217-tier1-430` was not created). R and Q alone were not run: a
partial table would be rerun with K. No staging step was skipped or moved to another disk
to make room (both would change what the wall measures). Space that would unblock it, the
coordinator's call: R0s's plant-test copies `runs/plant/K.ms`, `Q.ms`, `R.ms` (41, 34 and
21 G; the plant test is read). With about 95 G headroom K fits with margin. The cost leg of
R0s stays tier 2 (indicative): R 1,735 s, R0's K 14,481 s under heavier load.

**PyBDSF outlier: a mismatched pair, not a flux difference.** The about 20× ratio (22.64
R/K, 18.20 R/Q) is one row of `post/sources.json` at RA 231.62664, Dec 28.70028. K's
PyBDSF catalogue holds a 0.985 mJy component there (0.0″, it is the row's source) and the
22.92 mJy source 22.5″ away; Q's holds 1.226 mJy at 0.5″ and 22.94 mJy at 22.5″. R's
catalogue has only the bright source (22.31 mJy at 22.5″), so `bdsf_ratio` (nearest
catalogue source within one BMAJ, no one-to-one check) pairs R's bright source with K's
faint one: the beam is 28.6″ × 10.8″, so 22.5″ is inside the tolerance. The images agree
there: pixel 0.963 (R), 0.976 (K), 0.963 (Q) mJy/beam at the position, the bright peak
22.32, 22.33, 22.32 mJy/beam at 22.8″, the profile between them the same to 1 %, and the
aperture flux of the row 24.31 (R), 24.35 (K), 24.34 (Q) mJy. The profile rises
monotonically from the faint position to the bright peak (0.96, 1.07, 2.53, ... 22.32), so
the 1 mJy component is a wing of the bright source that PyBDSF splits off in K's and Q's
images and keeps in one source in R's; why its grouping differs on images that agree to
about 1 % is not known (not traced inside PyBDSF). `dual` has one pair of the same size (26.1),
likely the same row (not checked: its R catalogue is not committed).
The median, which gates, is not affected. Receipts: `results/caracal-compare-430/R0s/outlier/`
(`match.py`/`match.out` from the committed catalogues, `pix.py`/`pix.out` read on nash).

## R0s tier-1 cost per step and per worker (2026-12-19, nash; read of the 2026-12-18 runs)

Asked by Sphe (2026-12-18): where does CARACal 1.2.2 spend its time on #430, and is the
bottleneck crystalball predict or Tricolour? This supersedes the "Tier-1 cost: not run"
status of the 2026-12-17 section: after space was freed, `R0s/tier1.sh` (harness `caa142af`,
rang `59f73c17`) ran three rounds of R, K, Q on 2026-12-18 08:24-23:00, each run in a fresh
root, one exclusive heavy_lock hold per run, pinned to cores 20-35 (16 threads), nice 19,
ionice -c3, all rc 0. Neighbour load 0.24-0.30 cores mean (p95 at most 0.66), inside the
4-core validity rule. Q and R start from R0's K `target-flagged.ms` (as on R0s), so neither
flags; K's total includes its own AOFlagger pass. Run roots were removed after each run;
receipts are on nash in `~/rang-data/outputs/20261217-tier1-430/receipts/rN-{K,Q,R}/`,
compact copies in [R0s/tier1/](results/caracal-compare-430/R0s/tier1/).

This is a tier-1 measurement of one row, read without a frozen rule. It is not a recorded
speed claim (see Claims in `AGENTS.md`).

**Kinds of numbers.** There are three, and each table says which it uses.
- **Tier-1 measured.** Step walls from each run's `steps.tsv`, totals from `measure.json`.
- **Tier-1 inferred.** K's phase D is one Stimela run; the tier-1 receipts hold no cab
  boundaries, so it is split by RSS. A CubiCal solve holds more than 60 GB, WSClean less
  than 25 GB. [seg.py](results/caracal-compare-430/R0s/tier1/seg.py) gives the rule. On
  R0's K run, whose CARACal log has the boundaries, it lands within 12 s of them
  (`seg.json` `R0K_validation`). CPU per step is `measure.py`'s own-core samples (1 s)
  integrated over the step; the step sums match `cpu_s` within 0.4 %.
- **Single run, shared host.** Cab internals come from R0's K (2026-12-14, the same K that
  R0s uses): CubiCal tile times, WSClean's inversion, prediction and deconvolution split,
  argv. R's sub-stages come from the 2026-12-17 R0s R run (unpinned, 1,735 s), which has
  the same config (`rang-selfcal-r0s.yaml`, SHA-256 a94ddfea...) and the same build. These
  numbers are not rescaled to tier 1.
  Extract: [k-cab-log-extract.txt](results/caracal-compare-430/R0s/tier1/k-cab-log-extract.txt).

**Totals (tier-1 measured, median of 3 [range])**

| Arm | Wall s | CPU core-s | Mean cores | Peak RSS |
| --- | --- | --- | --- | --- |
| K (CARACal 1.2.2) | 13,354 [12,995-13,751] | 20,410 [19,783-20,528] | 1.5 | 143 GB |
| Q (QuartiCal 0.2.7 + WSClean 3.7) | 2,313 [2,309-2,331] | 9,409 [9,394-9,416] | 4.1 | 87-95 GB |
| R (rang-core selfcal, GeMClean) | 1,651 [1,632-1,660] | 16,203 [16,140-16,239] | 9.8 | 29 GB |

K/Q 5.8, K/R 8.1, Q/R 1.40. K's selfcal alone (phase D, 13,000 s median) is 5.6× Q and
8.0× R's selfcal stage.

**Arm K: CARACal 1.2.2 (tier 1; phase-D split inferred)**

| Step / worker | Cab | Wall s, median [range] | CPU s | Cores | Share |
| --- | --- | --- | --- | --- | --- |
| harness: stage (copy of the cut) | `cp -a` | 29 [23-56] | 21 | 0.7 | 0.2 % |
| harness: shape | `fixms.sh` | 4 [3-5] | 4 | 1.0 | 0.0 % |
| C: obsconf + flag__2 | casa listobs, elevation plot, casa flagmanager ×2, **AOFlagger** `firstpass_QUV.rfis`, casa flagdata summary | 271 [268-283] | 1,480 | 5.5 | 2.0 % |
| harness: snapshot | `cp -a` | 24 [22-26] | 20 | 0.9 | 0.2 % |
| harness: heldout | `heldout.py` | 26 [26-28] | 28 | 1.1 | 0.2 % |
| D: selfcal image iter 1 (+ flag save) | WSClean (Stimela `wsclean_1.8.0`) | 715 [712-730] | 2,746 | 3.8 | 5.4 % |
| D: selfcal calibrate iter 1 | **CubiCal** (`cubical_1.7.8-dev`) | 5,266 [5,027-5,544] | 5,441 | 1.03 | 39.4 % |
| D: selfcal image iter 2 | WSClean | 622 [616-625] | 2,384 | 3.8 | 4.7 % |
| D: selfcal calibrate iter 2 | **CubiCal** | 5,900 [5,508-6,014] | 6,069 | 1.03 | 44.2 % |
| D: selfcal image iter 3 (+ flag save) | WSClean | 557 [546-620] | 2,050 | 3.7 | 4.2 % |

Shares are of the median total. Medians of the steps sum to 61 s more than the median
total, because each median is taken separately.

Per run, CubiCal takes 11,444, 10,774 and 11,042 s: 83.2 %, 82.9 % and 82.7 % of the run.
WSClean's three images take 1,912 s (median, 14.3 %) and phase C takes 2.0 %.

Single run, shared host (R0's K, 2026-12-14):
- Phase C by cab: listobs 11 s, elevation plot 5 s, flagmanager save 13 + 14 s, AOFlagger
  193 s, flagdata summary 15 s.
- CubiCal iteration 1 took 5,978 s. Its two solver tiles took 2,633 s and 2,845 s;
  the remaining 500 s is MS and MODEL_DATA reads, the BITFLAG fill and the CORRECTED_DATA
  write.
- CubiCal iteration 2 took 6,107 s, with tiles of 2,666 s and 2,964 s. In both
  iterations the solver is 92 % of CubiCal.
- WSClean's own split for images 1, 2 and 3: inversion 365, 314 and 317 s; prediction
  (writing MODEL_DATA, which CubiCal then reads) 249, 196 and 198 s; deconvolution 48,
  61 and 62 s.

**Arm Q: QuartiCal + WSClean (tier 1, measured)**

| Step | Tool | Wall s, median [range] | CPU s | Cores | Share |
| --- | --- | --- | --- | --- | --- |
| image-1 | WSClean 3.7 | 498 [498-522] | 2,004 | 4.0 | 21.6 % |
| solve-1 | QuartiCal 0.2.7 | 371 [369-372] | 1,650 | 4.4 | 16.0 % |
| image-2 | WSClean 3.7 | 518 [517-520] | 2,026 | 3.9 | 22.4 % |
| solve-2 | QuartiCal 0.2.7 | 374 [374-378] | 1,665 | 4.5 | 16.2 % |
| image-3 | WSClean 3.7 | 518 [518-519] | 2,022 | 3.9 | 22.4 % |
| unlogged (`prep.py` copy of the MS) | | 34 | | | 1.5 % |

WSClean takes 1,538 s (66.5 %) and QuartiCal 746 s (32.3 %).

Single run, shared host (R0s Q, 2026-12-16), WSClean's split for images 1, 2 and 3:
inversion 281, 292 and 277 s; prediction 171, 195 and 170 s; deconvolution 38, 58 and
60 s.

**Arm R: rang-core selfcal (totals tier 1; sub-stages from one run)**

| Step | Tier 1: wall s, median [range] | CPU s | Share |
| --- | --- | --- | --- |
| harness: heldout | 28 [26-28] | 30 | 1.7 % |
| `rang-core selfcal` | 1,621 [1,603-1,634] | 16,183 | 98.2 % |

The sub-stages below come from the 2026-12-17 run (`R0s/post-r-single/R-selfcal-summary.json`,
1,611 s in all):

| Sub-stage | Round 1 | Round 2 | Final | Sum | Share of 1,611 s |
| --- | --- | --- | --- | --- | --- |
| GeMClean image | 330 | 347 | 342 | 1,019 | 63 % |
| solve, including the in-memory model predict (88 s and 92 s) | 239 | 244 | | 482 | 30 % |
| apply | 54 | 40 | | 94 | 6 % |

The model predict runs inside the solve (`core_model.ModelRows`, P9), so its 180 s is part
of the solve's 482 s and is not added again.

**Settings as run** (from the configs, argv and logs)

- **K.** `run.yml` is generated by `kconfig.py` from the shipped
  `meerkat-continuum-defaults.yml` (SHA-256 c7657ea7...) with the 17 changes in
  `rows.json` R0s `deviations`. They are the same 17 as R0's `run.yml.diff`:
  - obsconf roles set to the target;
  - transform, prep, flag, crosscal, inspect, transform__2 and prep__2 off, because the
    row is selfcal-only;
  - `flag__2.flag_spw` off on UHF;
  - `selfcal.img_cell` 1.3 → 2.0;
  - `selfcal.ncpu` 16;
  - `cal_timeslots_chunk` 240 → 120 and `cal_cubical.dist_max_chunks` → 1, both for
    CubiCal's memory on nash.

  Settings of each tool:
  - **AOFlagger 2.13.0** runs strategy `firstpass_QUV.rfis` on DATA. The cab sets no
    thread count; it averaged 5.5 cores over phase C.
  - **WSClean** runs `-j 16 -mem 100 -abs-mem 100 -size 4096 4096 -scale 2.0asec -weight
    briggs 0.0 -no-mf-weighting -channels-out 3 -join-channels -fit-spectral-pol 2
    -wstack-nwlayers-factor 3 -padding 1.3 -niter 1000000 -gain 0.1 -mgain 0.9
    -auto-threshold 0.5 -auto-mask 10.0 -parallel-gridding 1 -save-source-list`. The
    auto-mask is 10 in image 1 and 6 after it.
  - **CubiCal** runs `--sol-jones G --g-type f-slope --g-update-type phase-diag
    --g-time-int 120 --g-freq-int 0 --data-time-chunk 120 --data-freq-chunk 0 --dist-ncpu
    16 --dist-max-chunks 1 --sol-term-iters 50 --madmax-enable 1 --madmax-threshold 0,10
    --g-clip-low 0.5 --g-clip-high 2.0 --model-list MODEL_DATA --weight-column WEIGHT`.

    Its log says "Cannot use TBB threading (check your installation). Reverting to
    workqueue parallelization and dropping to 1 thread per worker in solvers" and
    "multi-process mode: 1+1 workers, --dist-nthread 1". It holds 2 tiles of 120 and 105
    timeslots, estimates 113 GiB per solver, and the data is 74 % flagged.

    So the solver runs on one core: 1.03 own cores measured over both CubiCal steps, of
    16 pinned. Shipped chunking (240, `dist_max_chunks` 4) was not run, and its cost is
    not inferred here.
  - **CASA tasks** that ran: listobs, flagmanager save (four times) and the flagdata
    summary. No CASA calibration task ran, because crosscal is off on this row.
  - **crystalball** was not invoked. Shipped `selfcal.transfer_model.enable: false`, and it
    is the only selfcal path that calls `cab/crystalball` (`selfcal_worker.py`). There is
    no crystalball cab log.
  - **Tricolour** was not invoked. Shipped `flag__2.flag_rfi.flagger: aoflagger`, and
    likewise for `flag`. There is no Tricolour cab log.
- **Q** (`q.sh`):
  - **WSClean 3.7** runs `-field 0 -weight briggs 0 -size 4096 4096 -padding 1.3 -scale
    2.0asec -niter 1000000 -gain 0.1 -mgain 0.9 -pol I -channels-out 3 -join-channels
    -auto-threshold 0.5 -auto-mask 10|6 -fit-spectral-pol 2 -save-source-list
    -no-mfs-weighting -nwlayers-factor 3 -j 16 -abs-mem 100 -parallel-gridding 1
    -major-iteration-mode single`, on DATA in image 1 and CORRECTED_DATA after it.
  - **QuartiCal 0.2.7** runs `solver.terms=[G] solver.iter_recipe=[50]
    G.type=delay_and_offset G.time_interval=120 G.freq_interval=0
    input_ms.time_chunk=120 input_ms.freq_chunk=0 input_ms.weight_column=WEIGHT_SPECTRUM
    input_model.recipe=MODEL_DATA mad_flags.enable=true mad_flags.threshold_bl=10
    mad_flags.threshold_global=10 dask.threads=2 solver.threads=8`.
- **R** (`rang-selfcal-r0s.yaml`):
  - Two rounds of `Sd` at solint 120, with `solver_flags` mode quartical (sigma 10, global
    10), `gain_clip` [0.5, 2.0], refant 0, and DATA → CORRECTED_DATA.
  - Imaging is 4096² at 2″, Briggs 0.0, `niter` 1e6, gain 0.1, mgain 0.9, three channels
    joined, `fit_spectral_pol` 2, `threads` 16.
  - Extra args are `-no-mf-weighting -padding 1.3 -major-iteration-mode single`.
  - `cleanmask_thr` is [10, 6], `clean_cutoff` [0.5, 0.5], and `memory_limit_gb` 48.

**Verdict**

- **K's top three time sinks** are CubiCal calibrate iteration 2 (5,900 s, 44 %), CubiCal
  calibrate iteration 1 (5,266 s, 39 %) and WSClean image 1 (715 s, 5 %). Together, the two
  CubiCal solves are 83 % of CARACal's wall. CubiCal runs on one core while 15 of the 16
  pinned cores sit idle: TBB is unavailable in the Stimela image, and there is one solver
  worker.
- **Q's top three** are WSClean images 2 and 3 (518 s each, 22 % each) and image 1 (498 s,
  22 %). The QuartiCal solves are 371 s and 374 s (16 % each).
- **R's top three** (sub-stages from one run) are the GeMClean images: final 342 s, round 2
  347 s, round 1 330 s, 63 % together. The solves follow, at 239 s and 244 s, with the
  model predict inside them.
- **Crystalball or Tricolour? Neither, on this row.** With CARACal 1.2.2's shipped MeerKAT
  continuum defaults, neither is invoked: selfcal's model comes from WSClean's MODEL_DATA,
  and RFI flagging is AOFlagger. AOFlagger is 2 % of K. WSClean's MODEL_DATA predict is
  200-250 s per image, about 5 % of K. The bottleneck is CubiCal's gain solve, at about
  11,000 s on one core. QuartiCal does the same solve (a delay term at 120 integrations,
  two rounds) in 746 s, about 15× less. A configuration that turns on
  `transfer_model`/ddcal (crystalball) or `flagger: tricolour` would need its own run;
  none was made.

**Caveats**
- One field (R0s: the UHF #65 cut, 63 antennas, 225 integrations, 1,024 channels). One
  host (nash, 36 cores), exclusive holds, 16 pinned threads, nice 19.
- Selfcal-only row: CARACal's transform, prep, flag and crosscal (and their CASA tasks) did
  not run, so the full-pipeline split is not measured here.
- K's phase-D split is inferred from RSS, within 12 s on the one logged run.
- R's sub-stages come from one unpinned run.
- The CubiCal chunking is a harness deviation. CubiCal's single solver thread comes from
  TBB being missing in `stimela_cubical_1.7.8-dev.sif`, as its log says. Why the image
  lacks TBB is not traced.

## Amendment 11 (2026-12-19, post hoc: after the tier-1 read; before any threaded K run): why CubiCal ran on one core

Owner (Gijs, 2026-12-19): share the tier-1 report with Sphe and rerun K "with a properly
threaded caracal". Before any rerun, the cause of K's single CubiCal core was traced in the
image, the CubiCal source it holds, the Stimela 1.8.4 cab and CARACal 1.2.2's selfcal
worker (venv `caracal@3838e747`, as run). Probes ran on nash under shared heavy_lock holds
on a 6-baseline copy of R0 K's `target-flagged.ms` (`ANTENNA1<3 AND ANTENNA2<4`, all 225
integrations and 1,024 channels, 156 MB), with K's CubiCal argv (`--out-mode so`) and only
the chunking, TBB and `--dist-nthread` varied. Scripts and log extracts:
[R0s/k-threaded/](results/caracal-compare-430/R0s/k-threaded/).

**Cause: four parts, three upstream and one ours.**

1. **The image has no TBB** (Stimela cab image). `stimela_cubical_1.7.8-dev.sif` (Stimela
   1.8.4) holds CubiCal at `ff219d07` (pip says 1.6.3; master `5686a1dc` has the same
   threading code), numba 0.55.2, Python 3.8, Ubuntu 20.04. `numba -s`: "TBB Threading Layer
   Available: False, Disabled due to Unknown import problem"; importing
   `numba.np.ufunc.tbbpool` fails with `libtbb.so.12: cannot open shared object file`. No
   `tbb` wheel is installed. Stimela-classic's `cargo/base/cubical/Dockerfile` is
   `pip install git+https://github.com/ratt-ru/CubiCal.git` on `stimela/ddfacet:1.7.1`, and
   CubiCal's `setup.py` does not require `tbb`. With the `tbb==2021.6.0` wheel's
   `libtbb.so.12` on `LD_LIBRARY_PATH`, numba 0.55.2 in the same image reports the TBB layer
   available and runs a `parallel=True` function under `THREADING_LAYER="safe"`.
2. **CubiCal threads only when asked, and only with TBB** (CubiCal). `workers.setup_parallelism`
   sets numba's threading layer to `"safe"` (TBB only); if that fails it logs "Cannot use TBB
   threading ... dropping to 1 thread per worker" and forces `nthread=1`. With TBB present
   but `--dist-nthread 0` (the default), `_setup_workers_and_threads` with `--dist-ncpu` set
   returns "N+1 workers, single thread": N = min(ncpu-1, chunks per tile). The f-slope
   kernels are `prange` over antennas, so threads would help only with `--dist-nthread` > 1.
3. **CARACal's selfcal worker passes neither `dist-nthread` nor `dist-nworker`** (CARACal).
   `selfcal_worker.py` (1.2.2, and master at 1.2.3, `6f878247`) passes `dist-ncpu` and
   `dist-max-chunks` only; no selfcal config key reaches the thread count (only `ddcal`
   has `dist_nworker`). So under CARACal, CubiCal's cores = concurrent data chunks, each
   on one thread, whatever the image.
4. **Our chunking halved the possible workers** (our harness). R0s has 225 integrations and
   solves at 120 with the frequency axis whole (f-slope, `chan_chunk` -1 gives 0), so:
   shipped `cal_timeslots_chunk` 240 gives one chunk; our 120 gives two, and our
   `dist_max_chunks` 1 puts them in two tiles, one at a time.

**Probe** (CubiCal's own parallelism line, one run each):

| Setting | TBB | CubiCal log |
| --- | --- | --- |
| harness: chunk 120, max-chunks 1 (tier 1 as run) | no | Cannot use TBB; 1+1 workers, `--dist-nthread 1` |
| shipped: chunk 240, max-chunks 4 | no | Cannot use TBB; 1+1 workers, `--dist-nthread 1` |
| shipped, image with TBB | yes | 1+1 workers, single thread |
| chunk 120, max-chunks 4 | no | Cannot use TBB; 2+1 workers, `--dist-nthread 1` |
| chunk 120, max-chunks 4, image with TBB | yes | 2+1 workers, single thread |
| shipped, image with TBB, `--dist-nthread 15` (not reachable from CARACal's config) | yes | 1+1 workers, `--dist-nthread 15` |

**Real tile, threaded and not** (2026-12-19 07:37-08:47, nash, shared 16-slot 150 G holds, nice
19, unpinned: "single run, shared host"). One CubiCal tile (tile 0 of 2, 120 integrations, K's
tier-1 argv, `--data-single-tile 0`, `--out-mode so`) on a copy of R0 K's final
`base-ILTJ153010-corr.ms` (54 G; MODEL_DATA from K's last WSClean predict, non-zero), in an
apptainer sandbox of the same sif with `pip install tbb==2021.6.0` into `/opt/venv` (no
`LD_LIBRARY_PATH` change: the image's own path holds `/opt/venv/lib`, as Stimela-classic#819
does it). Extract: [tile-extract.txt](results/caracal-compare-430/R0s/k-threaded/tile-extract.txt).

| `--dist-nthread` | CubiCal log | Solver tile (submit to finish) | Process wall | CPU core-s | Peak RSS |
| --- | --- | --- | --- | --- | --- |
| 0 (CARACal today), TBB present | 1+1 workers, single thread | 2,184 s | 2,364 s | 2,365 | 132 GB |
| 15, TBB present | 1+1 workers, `--dist-nthread 15` | 1,401 s | 1,571 s | 3,912 | 132 GB |

- **The threaded tile is 1.56× faster (1.50× for the process), not 15×.** The solver's
  1-minute CPU samples are about 100 % on all but 3 of 24 (1,431 %, 200 %, 1,550 %): most of
  the tile's time is outside the `prange` kernels (data, model and flag handling, and the
  dense antenna-by-antenna arrays CubiCal fills serially).
- **Same result:** chi² 0.434 in both, MadMax 2,610 flags in both, and the G gain, delay and
  phase solutions agree to 6.9e-8 at most (float32 rounding), with equal masks.
- For K, the inferred effect of a threaded CubiCal is CubiCal's ~11,000 s times about 0.64,
  so roughly 7,000 s; K would then be about 9,400 s instead of 13,354 s. **This is an
  inference from one tile, not a K run.** With `dist_max_chunks` ≥ 2 as well, the two tiles
  could also run as two workers at once.

The earlier tiny-cut probes also did not time the solver. Two timed runs on the
cut with `--sel-chan 0~63` (single thread 76 s, 15 threads 84 s wall, 13.8 GB RSS each)
found no solution (6 baselines; "G: 0/126 ints", 99.7 % missing), so they time I/O and
JIT, not the solver; they say nothing about the speed-up. A first full-channel probe was
stopped after 17 min at 181 GB RSS: CubiCal sizes its solver arrays by the ANTENNA table
(64), not by the rows selected. The probes' `--mem` booking (16 G, then 40 G) was below
that first probe's use; the host was otherwise empty.

**Consequences.**
- The tier-1 K figures are not inflated by our chunking relative to CARACal as shipped:
  shipped chunking on R0s also gives one worker on one thread. Shipped chunking would
  hold the whole 225-integration chunk in one solver (CubiCal's own estimate: 113.07 GiB per solver
  at 120, 211.61 GiB at 240), which is why the harness cut it.
- **No documented CARACal 1.2.2 knob and no correctly built image alone threads this solve.**
  A TBB image changes the red log line but not the core count. The most the documented
  knobs give on R0s is two workers (`cal_timeslots_chunk` 120 with `dist_max_chunks` ≥ 2), at most a factor of about 2 on CubiCal's 11,000 s; two 113 GiB solvers at once.
- A "properly threaded" K needs CubiCal's `--dist-nthread` from CARACal, which is a CARACal
  code change (the upstream PR below), plus a TBB image. Under this note's rule (no ad hoc
  patches to CARACal) that run is not made here; the choice is the owner's. Options:
  (a) CARACal at PR #1717 with `dist_nthread: 15` and the TBB sandbox (the only one that is
  "properly threaded"; K about 9,400 s expected from the tile factor);
  (b) documented knobs only, `cal_timeslots_chunk` 120 with `dist_max_chunks` 2 (two
  single-thread workers at once);
  (c) shipped chunking (240/4), as a check that tier 1's single core is what CARACal as
  shipped gives.

**Status: no threaded K run has been made.** Tier 1's K stands as
CARACal 1.2.2 as shipped would run on R0s, one CubiCal core.

**Filed upstream (2026-12-19, as gijzelaerr; owner-approved):**
- [ratt-ru/CubiCal#485](https://github.com/ratt-ru/CubiCal/issues/485): solver threads need TBB, `tbb` is not a requirement.
- [ratt-ru/Stimela-classic#819](https://github.com/ratt-ru/Stimela-classic/pull/819) (PR): `tbb==2021.6.0` in the cubical image's Dockerfile, with a build-time import check. The image was not rebuilt here.
- [caracal-pipeline/caracal#1716](https://github.com/caracal-pipeline/caracal/issues/1716): selfcal never passes `dist-nthread`; with fix PR [#1717](https://github.com/caracal-pipeline/caracal/pull/1717) (`cal_cubical.dist_nthread`, default 0 = unchanged; not run end to end).
- [caracal-pipeline/caracal#1718](https://github.com/caracal-pipeline/caracal/issues/1718): `refant: '0'` with the <1 km static mask drops all core antennas in K1 on L band (R2 measured, R3 predicted; refers to #1711). Retitled the same day to name refant m000 with the flag worker and the tfcrop extension, not the mask alone.

Probe scratch on nash was deleted after the extracts were copied: `~/Build/tmp/20261219-cubical-tbb` (0.2 GB) and `-tbb2` (the 54 G MS copy and the 5.8 G sandbox). The sandbox can be rebuilt in about a minute (`apptainer build --fakeroot --sandbox`, then `pip install tbb==2021.6.0`).

## Amendment 12 (2026-12-19 10:40 SAST, post hoc: after amendment 11's tile test; before any threaded K run): arm K, "CARACal + #1717, threaded"

Owner (Gijs, 2026-12-19, "Do all 3", answering "run threaded CARACal with PR 1717"): run
R0s's arm K with CARACal PR #1717 and `dist_nthread` 15 on a CubiCal image with TBB. This
run is labelled **"CARACal + #1717, threaded"**. It is not CARACal as shipped, and it does
not replace tier 1's K, which stays the as-shipped figure. Scripts:
[R0s/kt/](results/caracal-compare-430/R0s/kt/) (`build.sh`, `chain.sh`, `post.sh`). The row
is `R0s-kt` in `rows.json`.

**What changes against tier-1 K, and nothing else:**
- **CARACal:** PR #1717's head `c2e268b3`
  (`gijzelaerr/caracal@selfcal-dist-nthread`), installed `--no-deps` into a new venv. The
  venv's dependencies are 1.2.2's `venv.freeze.txt` used as the requirement list, so
  Stimela stays 1.8.4 and every other pin is equal (`build.sh` diffs the two freezes). The
  PR sits on master (1.2.3), not on 1.2.2. `v1.2.2..c2e268b3` touches:
  - the PR's two files (schema key `cal_cubical.dist_nthread`; `dist-nthread` passed in
    `calibrate_cubical` and `restore`);
  - `dispatch_crew/noisy.py` (the line worker's noise report; selfcal does not import it);
  - `minitestConfig.yml`, the publish workflow and the version number.

  `meerkat-continuum-defaults.yml` is the same file, and `k.sh` records its SHA-256 again.
- **Image:** `stimela_cubical_1.7.8-dev.sif` (Stimela 1.8.4's) rebuilt with
  `tbb==2021.6.0`, the pin of Stimela-classic#819. The rebuild is the tile test's sandbox
  overlay, not a Docker build of #819's Dockerfile:
  - `apptainer build --fakeroot --sandbox` from the 1.2.2 sif;
  - `pip install tbb==2021.6.0` into `/opt/venv`;
  - `apptainer build` back to a sif of the same name, in the run's own images directory.
    The other 13 sifs are symlinks to 1.2.2's.

  Both sifs' SHA-256 are recorded. `build.sh` checks inside the image that numba's
  threading layer is `tbb` on a `parallel=True` function under `THREADING_LAYER="safe"`
  (CubiCal's setting), and reads `numba -s`.
- **Threads:** `selfcal.cal_cubical.dist_nthread: 15`. With `dist-ncpu` 16 that is CubiCal's
  "1+1 workers, `--dist-nthread 15`" (amendment 11's probe).
- **Chunking: as shipped** (`cal_timeslots_chunk` 240, `dist_max_chunks` 4). R0s-kt drops
  the harness's two chunking deviations.
  - Why: amendment 11 shows threads do not need other chunking. Shipped chunking with TBB
    and `--dist-nthread 15` gives one worker with 15 threads; the 120/1 cut was only
    for memory on a shared lock.
  - Memory: CubiCal estimates 211.61 GiB per solver at 240 (113.07 GiB at 120). Tier 1
    peaked at 143 GB, so a peak of roughly 250-270 GB is expected. Each run is an
    exclusive hold on a 503 GB host.
  - Consequence: K's wall, RSS and result against tier-1 K reflect threads **and**
    chunking together. With 225 integrations and solution interval 120, both chunkings
    give the same two solution intervals (0-119, 120-224), so the solve itself is the
    same. MadMax works per chunk, so its flags may differ.
  - Pre-registered fallback: if round 1 fails on memory (rc ≠ 0 with an OOM or CubiCal
    memory error), that failure is recorded here as a negative result. Then three rounds
    run as row `R0s-kt120` (tier-1 chunking 120 / max-chunks 1, 15 threads), and that
    run's own label says so.

**Cost (as tier 1, `R0s/tier1.sh`):**
- Three rounds of K, each in a fresh root under
  `~/rang-data/outputs/20261219-tier1-K-threaded`.
- Each round takes one exclusive heavy_lock hold, requested only while the lock shows no
  hold at all. Runs are pinned to cores 20-35 (16 threads), at nice 19 and ionice -c3, under
  `timed.sh` and `measure.py`, with the harness at this amendment's commit on nash.
- Quota is checked before each run (used + 100 G ≤ 9,800 G).
- Reported: the median and range of wall, CPU core-s and peak RSS, plus K/R and K/Q against
  tier-1 R (1,651 s) and Q (2,313 s). The neighbour-load validity rule is unchanged.
- The per-step split comes from the CARACal log's cab boundaries ("job started/complete"),
  not from seg.py's RSS rule, together with CubiCal's own tile lines.
- After each round, `chain.sh` checks three things in that round's logs. Rounds 2 and 3 run
  only if round 1 passes:
  - both gocubical command lines carry `--dist-nthread 15`;
  - both CubiCal logs say `multi-process mode: ... --dist-nthread 15`;
  - neither log says "Cannot use TBB".

  The check exists because the PR has not run end to end before.

**Fidelity: rule fixed now, before any threaded result exists.**
- **Reference.** Tier 1 removed its K run roots, so the as-shipped products are R0's K run
  (2026-12-14), which R0s's K links to, and R0s's frozen `post/`.
- **What is copied and what is read.** `post.sh` copies R0s's frozen post files and never
  writes in `20261216-caracal-compare-R0s`:
  - `sources.json`, K and Q gains, the K-and-Q mask, F and N of K and Q, and `bounds.json`.

  It then reads round 3's threaded K as arm `Kt`:
  - Q1, F and N, on a score MS from Kt's own `target-flagged.ms`, with the frozen mask;
  - Q2;
  - M1;
  - the PyBDSF ratio;
  - the image difference.

  Each measure is read against K and against Q.
- **The rule.** Threaded K has the same result as K as shipped when every one of the five
  measures against K lies within R0s's frozen bounds:
  - Q1: 0.1 %;
  - Q2: 1.5 %;
  - M1 and PyBDSF: 0.2 %;
  - image difference: 0.10σ.

  M1 is gated here too, because both arms use the same WSClean.
- **Reported, not gated:**
  - the reading against Q;
  - the gains: the raw f-slope parameters and masks, Kt against K, and compare.py's
    phase and delay differences for Kt, K and Q. The tile test found 6.9e-8.
  - Phase C's flag summary of each round against tier 1's.
- **Round 3's root.** It keeps `output/` and `target-flagged.ms` until the post is read.
  Its `msdir` is removed after its receipts are copied.

**Status: amendment written; nothing built or run.**
