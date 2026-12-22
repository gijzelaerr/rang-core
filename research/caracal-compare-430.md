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
Settled by model on 2026-12-18 (section "R2 arm K's crosscal: cause" below): the extension
runs with growfreq 80, not 50.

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

## R2 arm K's crosscal: cause (2026-12-18, nash; diagnosis only, nothing rerun, changes no rule)

Follows the finding of 2026-12-16 above and corrects two details of it. Read on K's R2 run
(`20261216-caracal-compare-R2/runs/K/`): logs, caltables, the cal MS's saved flag versions,
under shared 1-slot holds. Scripts, logs and JSON are in
[R2/k-crosscal/](results/caracal-compare-430/R2/k-crosscal/) (`k-crosscal-diag3.py`,
`-diag4.py` with SHA-256 in `k-crosscal-diag34.sha256`, `k-crosscal-caltabs.py`). Field
J1939-6342, scan 14, 139,934 rows, 1,024 channels; flags taken over any correlation.

**Cause.** CARACal 1.2.2 as shipped, on this block's flag load, through four of its own
settings and one CASA semantic; nothing of ours:

1. **The refant is m000, from CARACal's shipped file, not from us.** `meerkat-continuum-defaults.yml`
   has `obsconf.refant: '0'` (as do all seven of its MeerKAT sample configurations; the schema's
   default would be `auto`); `run.yml.diff` changes no obsconf key but the four roles. K1's
   CASA log resolves it: `refant='m000'`, `refantmode='flex'`.
2. **The flag worker brings every core baseline to m000 over 80 % in every integration.**
   On m000's 42 baselines to the antennas within 1 km (table: "m000 bl"), the input flags
   (the archive's `static,cam,data_lost,ingest_rfi,predicted_rfi`, restored as staged) are
   0.44-0.45; `flag_spw` (95 channels) and the static mask (443 channels, projected uv
   0-1,000 m) take them to 0.55-0.56, with no integration over 80 %. AOFlagger
   `firstpass_QUV.rfis` then takes them to 0.83-1.00, with every integration over 80 %.
   On the 19 kept antennas' m000 baselines the same steps end at 0.55-0.74, with 0-12 %
   of integrations over 80 %. AOFlagger is the step that crosses the line; on the long
   baselines outside the mask it also adds 0.33-0.47 (all J1939-6342: 0.337 in, 0.772 out).
3. **tfcrop's flag extension wipes those baselines.** The primary's `A` step is CASA 5.8
   `flagdata(mode='tfcrop', extendflags=True, extendpols=True, ntime='scan')`. Its log
   prints the extension agent's parameters as `growtime is 50` and **`growfreq is 80`**
   (the task's `growfreq=50` argument is not what the tfcrop extension uses; the 2026-12-16
   finding's growfreq-50 model was therefore wrong, which is why it predicted 46-49
   antennas). A model of that extension alone (no tfcrop flags of its own) on the flags
   entering the step (`crosscal_before` plus round 0's calflag from K0, G0, B0: 0.7844
   against applycal's logged 0.7833) gives 0.8426 flagged (applycal logs 0.855 entering K1;
   tfcrop's own flags are the difference) and leaves **no unflagged sample on m000's
   baseline for exactly K1's 42 antennas** (`equals_K1: true`, none missing, none extra).
   The 42 are exactly the antennas within 1 km of m000 by position. With growfreq 50 the
   model would leave every antenna without a refant baseline (61). This is a model of the
   step, not a replay of it.
4. **K solves on refant baselines only.** The 40 of the 42 not already flagged in round 0
   (m001, m029: K0, G0, B0) keep unflagged data on 4-29 other baselines in the model state,
   all at least `minblperant` 4, so `minblperant` does not explain K1; the absence of any
   refant-baseline sample does (CASA's K estimator: [k-casa-fft-100.md](k-casa-fft-100.md),
   identified on 6.7.6.14; this run is 5.8.0, and the exact model match is the evidence
   for 5.8). K1 writes SNR 0 for the 42 in all 10 intervals.
5. **Propagation** (caltables, `k-crosscal-caltabs.log`): K0, G0, B0 flag m001 and m029;
   K1, G1, B1, the appended G1 and the secondary's K0, G0, K1, F0 all flag the same 42.
   `applycal(applymode='calflag')` takes J1939-6342 to 0.9695 (all short baselines 1.0),
   and the target to K's 95.8 % (finding above).

**A different refant would not have been enough under CARACal's own `auto` rule.** In the
model state, the antennas that would lose their refant baseline are 39-45 for the core
antennas as refant (57 for m010; 61 for m001 and m029, flagged in round 0), 32 for m054, 9-20 for m033, m044, m051-m053, m055, and
2-4 for the outer antennas (`lost_per_refant`). CARACal's `auto` rule keeps antennas within
`maxdist` 1,000 m of the centre with baselines over `minbase` 150 m (E0, o-casa.md), so it
picks a core antenna and loses about the same set.

**Classification: expected behaviour of CARACal 1.2.2 as shipped on this observation.**
- Not a configuration error of ours: no deviation touches obsconf.refant, flag or crosscal
  (the 4 role keys only). The staged flags are E2-N's archive flags, SHA-256 equal to E2-N
  gate 2a's reference (amendment 8).
- Not a data defect: m000 and every antenna are healthy (the long baselines solve; the 19
  kept antennas have 19-59 live baselines). What the data supplies is its flag load:
  ingest flags of 0.44 on the core baselines and what AOFlagger's QUV strategy finds on top.
- Whether AOFlagger's 0.3-0.45 on short and long baselines alike is RFI in this block or
  the QUV strategy's response to uncalibrated data is **not established**; it does not
  change the classification, since both are CARACal as shipped acting on this block.
- Correction to amendment 8: E2-N's `mvftoms.py` command has no `--chanbin`; 1735268787 is a
  native 1K block (836 kHz channels in K's listobs). The staged MS is as described otherwise.

**What it means for R2.** R2 is not invalid under the frozen rules (none tests flag fraction),
and its K row is what CARACal as shipped gives here. It is not a normal-L-band control:
K's target keeps a 20-antenna sub-array, no core antenna but m000, about 4 % of the data,
and under 3.2 and D2 every gated arm starts selfcal from those flags. The owner's choice
before R2's `r` (finding above, amendment 9) stands as written.

**R3 (1752217944, held out): likely, not established.** The data-independent part is the
same: R3's J0408-6545 m000 baselines (FLAG as converted, 28,539 rows, `r3-m000-static.log`)
carry input flags 0.44 on the core (R2: 0.44-0.45), 0.57 after `flag_spw` (94 channels) and
the mask (451), with 3.5 % of integrations over 80 % (the 100 lost-flag dumps, amendment 6);
the outer antennas 0.17-0.20. Same shipped `refant: '0'`, same tfcrop step. Whether R3 then
loses its core depends on whether AOFlagger adds about 0.25 or more on R3's core baselines in
every integration, as it did on R2 (0.27-0.45). Not measured: AOFlagger was not run on R3
data. A replay of the flag worker's AOFlagger step on a copy of R3's J0408-6545 m000
baselines (about 1 GB) would settle it before K runs.

Per antenna, J1939-6342 (all baselines: input = `caracal_legacy`, flag worker =
`flag_after` = `crosscal_before`, round 0 calflag, tfcrop model = the growfreq-80 extension
model, `crosscal_after`; m000 bl = the antenna's baseline to m000, flagged share, and for the
flag worker also the share of integrations over 80 %):

| Antenna | m000 dist (m) | input | flag worker | round 0 calflag | tfcrop model | crosscal_after | m000 bl: input+spw+mask | m000 bl: flag worker | m000 bl: tfcrop model | K0/G0/B0 | K1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| m000 | 0 | 0.38 | 0.83 | 0.83 | 0.90 | 0.91 | - | - | - | ok | refant |
| m001 | 37 | 0.38 | 0.83 | 1.00 | 1.00 | 1.00 | 0.55 | 1.00 / 1.00 | 1.00 | flagged | flagged |
| m002 | 29 | 0.38 | 0.83 | 0.84 | 0.91 | 1.00 | 0.55 | 0.94 / 1.00 | 1.00 | ok | flagged |
| m003 | 58 | 0.38 | 0.83 | 0.83 | 0.90 | 1.00 | 0.56 | 1.00 / 1.00 | 1.00 | ok | flagged |
| m004 | 124 | 0.38 | 0.84 | 0.84 | 0.91 | 1.00 | 0.55 | 0.96 / 1.00 | 1.00 | ok | flagged |
| m005 | 121 | 0.39 | 0.84 | 0.84 | 0.91 | 1.00 | 0.56 | 0.96 / 1.00 | 1.00 | ok | flagged |
| m006 | 89 | 0.38 | 0.84 | 0.84 | 0.90 | 1.00 | 0.55 | 0.99 / 1.00 | 1.00 | ok | flagged |
| m007 | 212 | 0.39 | 0.82 | 0.83 | 0.91 | 1.00 | 0.56 | 0.92 / 1.00 | 1.00 | ok | flagged |
| m008 | 339 | 0.39 | 0.82 | 0.82 | 0.91 | 1.00 | 0.56 | 0.92 / 1.00 | 1.00 | ok | flagged |
| m009 | 169 | 0.39 | 0.83 | 0.84 | 0.91 | 1.00 | 0.56 | 0.90 / 1.00 | 1.00 | ok | flagged |
| m010 | 320 | 0.39 | 0.92 | 0.92 | 0.98 | 1.00 | 0.56 | 0.96 / 1.00 | 1.00 | ok | flagged |
| m011 | 172 | 0.38 | 0.84 | 0.84 | 0.91 | 1.00 | 0.56 | 0.93 / 1.00 | 1.00 | ok | flagged |
| m012 | 219 | 0.38 | 0.82 | 0.83 | 0.90 | 1.00 | 0.56 | 0.90 / 1.00 | 1.00 | ok | flagged |
| m013 | 308 | 0.38 | 0.82 | 0.82 | 0.90 | 1.00 | 0.56 | 0.90 / 1.00 | 1.00 | ok | flagged |
| m014 | 299 | 0.38 | 0.82 | 0.83 | 0.90 | 1.00 | 0.56 | 0.93 / 1.00 | 1.00 | ok | flagged |
| m015 | 219 | 0.38 | 0.83 | 0.83 | 0.90 | 1.00 | 0.56 | 1.00 / 1.00 | 1.00 | ok | flagged |
| m016 | 297 | 0.38 | 0.82 | 0.83 | 0.90 | 1.00 | 0.56 | 0.88 / 1.00 | 1.00 | ok | flagged |
| m017 | 229 | 0.38 | 0.83 | 0.83 | 0.90 | 1.00 | 0.56 | 0.87 / 1.00 | 1.00 | ok | flagged |
| m018 | 120 | 0.38 | 0.83 | 0.84 | 0.90 | 1.00 | 0.56 | 0.94 / 1.00 | 1.00 | ok | flagged |
| m019 | 195 | 0.38 | 0.83 | 0.84 | 0.90 | 1.00 | 0.56 | 0.93 / 1.00 | 1.00 | ok | flagged |
| m020 | 140 | 0.38 | 0.83 | 0.84 | 0.90 | 1.00 | 0.56 | 1.00 / 1.00 | 1.00 | ok | flagged |
| m021 | 312 | 0.38 | 0.81 | 0.81 | 0.90 | 1.00 | 0.56 | 0.88 / 1.00 | 1.00 | ok | flagged |
| m022 | 420 | 0.38 | 0.81 | 0.81 | 0.90 | 1.00 | 0.56 | 0.86 / 1.00 | 1.00 | ok | flagged |
| m023 | 321 | 0.38 | 0.82 | 0.82 | 0.91 | 1.00 | 0.56 | 0.94 / 1.00 | 1.00 | ok | flagged |
| m024 | 495 | 0.38 | 0.80 | 0.81 | 0.90 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m025 | 466 | 0.38 | 0.81 | 0.82 | 0.91 | 1.00 | 0.56 | 0.86 / 1.00 | 1.00 | ok | flagged |
| m026 | 242 | 0.38 | 0.82 | 0.82 | 0.90 | 1.00 | 0.56 | 0.90 / 1.00 | 1.00 | ok | flagged |
| m027 | 190 | 0.38 | 0.82 | 0.82 | 0.90 | 1.00 | 0.56 | 0.96 / 1.00 | 1.00 | ok | flagged |
| m029 | 116 | 0.38 | 0.83 | 1.00 | 1.00 | 1.00 | 0.56 | 1.00 / 1.00 | 1.00 | flagged | flagged |
| m030 | 368 | 0.38 | 0.81 | 0.82 | 0.90 | 1.00 | 0.56 | 0.86 / 1.00 | 1.00 | ok | flagged |
| m031 | 394 | 0.38 | 0.81 | 0.81 | 0.90 | 1.00 | 0.56 | 0.87 / 1.00 | 1.00 | ok | flagged |
| m032 | 606 | 0.37 | 0.79 | 0.80 | 0.89 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m033 | 1222 | 0.27 | 0.72 | 0.73 | 0.76 | 0.91 | 0.27 | 0.73 / 0.00 | 0.74 | ok | ok |
| m034 | 408 | 0.38 | 0.81 | 0.82 | 0.91 | 1.00 | 0.56 | 0.86 / 1.00 | 1.00 | ok | flagged |
| m036 | 405 | 0.38 | 0.81 | 0.82 | 0.90 | 1.00 | 0.56 | 0.89 / 1.00 | 1.00 | ok | flagged |
| m037 | 463 | 0.38 | 0.82 | 0.82 | 0.90 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m038 | 424 | 0.39 | 0.81 | 0.81 | 0.90 | 1.00 | 0.56 | 0.90 / 1.00 | 1.00 | ok | flagged |
| m039 | 466 | 0.38 | 0.81 | 0.82 | 0.91 | 1.00 | 0.56 | 0.86 / 1.00 | 1.00 | ok | flagged |
| m040 | 505 | 0.39 | 0.84 | 0.84 | 0.92 | 1.00 | 0.56 | 0.89 / 1.00 | 1.00 | ok | flagged |
| m041 | 533 | 0.38 | 0.81 | 0.81 | 0.90 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m042 | 435 | 0.38 | 0.81 | 0.82 | 0.90 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m043 | 627 | 0.37 | 0.79 | 0.79 | 0.89 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m044 | 1200 | 0.27 | 0.72 | 0.73 | 0.76 | 0.91 | 0.55 | 0.72 / 0.00 | 0.73 | ok | ok |
| m045 | 1885 | 0.24 | 0.69 | 0.70 | 0.71 | 0.93 | 0.26 | 0.71 / 0.10 | 0.72 | ok | ok |
| m046 | 2443 | 0.23 | 0.64 | 0.65 | 0.67 | 0.92 | 0.24 | 0.63 / 0.10 | 0.65 | ok | ok |
| m047 | 649 | 0.37 | 0.79 | 0.79 | 0.89 | 1.00 | 0.56 | 0.85 / 1.00 | 1.00 | ok | flagged |
| m048 | 4025 | 0.20 | 0.56 | 0.58 | 0.59 | 0.89 | 0.22 | 0.56 / 0.00 | 0.57 | ok | ok |
| m049 | 3655 | 0.21 | 0.58 | 0.60 | 0.61 | 0.89 | 0.22 | 0.55 / 0.00 | 0.57 | ok | ok |
| m050 | 2141 | 0.23 | 0.64 | 0.66 | 0.67 | 0.90 | 0.24 | 0.67 / 0.00 | 0.68 | ok | ok |
| m051 | 1012 | 0.30 | 0.74 | 0.75 | 0.79 | 0.91 | 0.27 | 0.73 / 0.08 | 0.75 | ok | ok |
| m052 | 1108 | 0.28 | 0.74 | 0.75 | 0.78 | 0.92 | 0.27 | 0.73 / 0.00 | 0.74 | ok | ok |
| m053 | 1097 | 0.29 | 0.75 | 0.76 | 0.80 | 0.91 | 0.55 | 0.74 / 0.00 | 0.74 | ok | ok |
| m054 | 928 | 0.34 | 0.76 | 0.77 | 0.85 | 1.00 | 0.56 | 0.83 / 1.00 | 1.00 | ok | flagged |
| m055 | 1248 | 0.27 | 0.72 | 0.73 | 0.76 | 0.92 | 0.26 | 0.71 / 0.00 | 0.71 | ok | ok |
| m056 | 1742 | 0.24 | 0.67 | 0.68 | 0.69 | 0.90 | 0.25 | 0.65 / 0.00 | 0.66 | ok | ok |
| m057 | 3480 | 0.23 | 0.68 | 0.69 | 0.70 | 0.90 | 0.25 | 0.68 / 0.00 | 0.68 | ok | ok |
| m058 | 4037 | 0.21 | 0.60 | 0.62 | 0.64 | 0.89 | 0.22 | 0.59 / 0.04 | 0.62 | ok | ok |
| m059 | 3819 | 0.20 | 0.57 | 0.59 | 0.61 | 0.90 | 0.22 | 0.61 / 0.10 | 0.63 | ok | ok |
| m060 | 3797 | 0.20 | 0.58 | 0.60 | 0.61 | 0.88 | 0.23 | 0.57 / 0.00 | 0.57 | ok | ok |
| m061 | 2116 | 0.24 | 0.70 | 0.71 | 0.72 | 0.91 | 0.26 | 0.72 / 0.00 | 0.73 | ok | ok |
| m062 | 2707 | 0.23 | 0.71 | 0.72 | 0.73 | 0.93 | 0.24 | 0.71 / 0.12 | 0.72 | ok | ok |
| m063 | 3782 | 0.21 | 0.58 | 0.60 | 0.61 | 0.89 | 0.22 | 0.57 / 0.00 | 0.59 | ok | ok |

## R0s tier-1 cost (2026-12-19, nash, rule 4 as frozen; read of the 2026-12-18 holds)

Chain `R0s/tier1.sh` at harness `caa142af` (rang `59f73c17` for R, CARACal 1.2.2 for K,
WSClean 3.7 `single` + QuartiCal 0.2.7 for Q), run root
`nash:~/rang-data/outputs/20261217-tier1-430/`: three rounds of R, K, Q, each run under its
own exclusive hold on nash's lock, pinned to cores 20-35 (16 threads), nice 19, every run rc 0,
2026-12-18 08:24-23:00 SAST. Neighbour load (other processes, `measure.json`) was 0.24-0.30
cores mean (p95 0.37-0.66) in all nine runs, under section 4's limit of 4 cores, so all nine
are valid. The R3 pre-check's shared holds (below) fell between runs, not in one: 13:52:42-13:55:54
(after r2-R ended 13:52:33, before r2-K started 13:56:04) and 17:32:42-17:32:47 (after r2-K
ended 17:32:39, before r2-Q started 17:32:55).

| Run | K wall (s) | K CPU-h | K peak RSS (GB) | Q wall (s) | Q CPU-h | Q peak RSS (GB) | R wall (s) | R CPU-h | R peak RSS (GB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 13,751 | 5.70 | 143.3 | 2,331 | 2.62 | 87.4 | 1,660 | 4.50 | 29.3 |
| 2 | 12,995 | 5.50 | 143.3 | 2,309 | 2.61 | 95.1 | 1,632 | 4.48 | 29.5 |
| 3 | 13,354 | 5.67 | 143.3 | 2,313 | 2.61 | 87.7 | 1,651 | 4.51 | 29.7 |
| **Tier 1** (median wall and CPU-h, largest RSS) | **13,354** | **5.67** | **143.3** | **2,313** | **2.61** | **95.1** | **1,651** | **4.50** | **29.7** |

What each wall covers (`steps.tsv`): K is CARACal's phase C (`transform__2` to `flag__2`,
268-283 s) and phase D (`selfcal`, 12,648-13,356 s, median 13,000 s) plus staging, shape,
snapshot and held-out channels (about 110-140 s); R is the held-out step (26-28 s) and
`rang-core selfcal` (1,603-1,634 s, median 1,621 s) on K's target flags; Q is three WSClean
images (498-522 s each) and two QuartiCal solves (369-378 s each). Selfcal alone, K/R is
13,000/1,621 = 8.0.

*Dated note, 2026-12-21: Q's and R's figures here are superseded by the [fair
rerun](#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured). Q ran without
AVX2, and the Q and R rounds shared one MS. K's are not affected.*

**Verdict (cost leg, section 1's rule on R0s): R's tier-1 cost is lower than K's on all three
measures.** Wall 1,651 s against 13,354 s (K/R 8.1), peak RSS 29.7 GB against 143.3 GB (4.8),
CPU 4.50 against 5.67 CPU-h (1.26). With the quality leg's gated read of 2026-12-17 (R
comparable against K and Q on R0s, `single`), R0s meets both legs of the decision rule. Against
Q (which decides nothing on cost): R's wall is 0.71 of Q's and its RSS 0.31, but R uses 1.72×
Q's CPU-hours (4.50 against 2.61).

**The tier-2 CPU ratio of 4.7× does not hold at tier 1.** That ratio (K 23.4 CPU-h against
R 5.0) was measured on R2 at tier 2, a different row; R2 has no tier-1 run. On R0s the CPU
ratio was already about 1.3× at tier 2 (K 5.9, R 4.5 CPU-h) and is 1.26× at tier 1. R's
advantage on R0s is wall time and memory, not CPU: K averages 1.5 busy cores of the 16 (5.67
CPU-h in 3.7 h; CubiCal and crystalball largely single-threaded), R 9.8 (4.50 CPU-h in
0.46 h), Q 4.1.

Receipts: [R0s/tier1/](results/caracal-compare-430/R0s/tier1/): `tier1.log`,
`measure-summary.json` (each run's `measure.json` without its 1 s `samples`, with its
`provenance.txt` and `steps.tsv`), `receipts.sha256` (SHA-256 of the originals). nash keeps
the run root (`20261217-tier1-430`, runs and receipts); nothing deleted.

## R3 pre-check: K1 on R3 as shipped (2026-12-19, nash; supersedes "R3: likely, not established" above)

Replay of CARACal 1.2.2's flag worker on copies of the m000 baselines of R3's calibrators
(1752217944: J0408-6545, J0521+1638) and of R2's J1939-6342 as a check, run root
`nash:~/rang-data/outputs/20261218-r3-precheck/` (2.5 G), `R3/precheck/chain.sh` in one shared
4-slot, 16 GB hold (4:19 wall with the lock wait, 1.6 GB peak), 2026-12-18 13:52-13:56 SAST:
`flag_spw` (CASA 5.8 `flagdata`, the shipped channel ranges), the static mask (`mask_ms.py`,
`meerkat.rfimask.npy`, uv 0-1,000 m, `or`), AOFlagger 2.13 with K's own
`firstpass_QUV.rfis` (SHA-256 `edcb4131…`), a FLAG snapshot after each. Inputs: R3's FLAG
as converted; R2's `flag_before` from K's run.

**Provenance gap, recorded.** As committed, `chain.sh` ran R2's AOFlagger with `-fields 0`,
which in `r2.ms` is J1744-5144: a no-op (0 baselines). The step was run again by hand with
`-fields 1` at 17:32:42-17:32:47 under a shared hold (61 baselines) and its snapshot retaken;
that command line was not logged (`chain-r2-fields1.log` is empty). `chain.sh` carries a dated
note. The result is checked below.

Then `analyse.py` and `per_scan.py` (shared 1-slot holds, 6 s and a few seconds): flagged
share per m000 baseline (any correlation, as tfcrop's `extendpols`) after each step, and the
growfreq-80 extension model of the R2 diagnosis (integrations over 80 % flagged in full, then
channels over 50 % of the scan flagged in full, per baseline and scan), and K1's loss: an
antenna is lost in a 60 s interval when its baseline to m000 (the shipped refant) keeps no
unflagged sample there.

**Validation on R2.** The replayed AOFlagger flags equal K's saved
`mypipelinerun_flag_after` bit for bit (equal share 1.0, 0 replay-only, 0 saved-only). The
model on the replay then gives K1's flags antenna by antenna: the 42 antennas within 1 km of
m000 in all 10 intervals, m045, m046, m059 and m062 in 1 of 10 (K1's `per_ant` 0.1 for exactly
these four), the other 15 in none: all 61 match `k-crosscal-caltabs.json`.

**R3, J0408-6545 (28,539 rows, scans 1, 11, 19; 31 K1 intervals).** Through the mask R3's m000
baselines look like R2's: core 0.44 (m006 0.53) to 0.57 (m006 0.64), outer 0.15-0.19 input and 0.17-0.20 after the mask,
with 3.5 % of integrations over 80 % on every baseline (18.8 % on m006). AOFlagger takes the
core to 0.90-0.99 with every integration over 80 %, and the outer 19 to 0.63-0.89 with 15-100 %
of integrations over 80 % (R2's outer: 0.55-0.74, 0-12 %). Whole calibrators: 0.358 input,
0.454 after the mask, 0.904 after AOFlagger, 0.955 after the extension model.

**Prediction: K1 loses 46 of R3's 63 antennas in all 31 intervals** (all 44 within 1 km of
m000, and m044 and m053 at 1.1-1.2 km), and every one of the other 17 in at least one
interval. Per scan, m000's baselines left in each interval: scan 1, 9-10 (the 11th, a short
tail, 0); scan 11, 2-4; scan 19, 16-17. No antenna keeps a K1 solution throughout; most of the
17 lose all of scan 1 or all of scan 11 or both. This is worse than R2 (42 lost, 15 untouched).

**R3 is not a usable control as shipped.** K's calibration would again rest on a sub-array of
at most 17 outer antennas, fewer in two of the three primary scans, so a K-R comparison on R3
would test CARACal's refant and flag interaction, as on R2, not the calibration and imaging
it is there to compare. The owner's choice for R2 (amendment 9) is the precedent; R3's is the
coordinator's and the owner's to make.

Limits: a model of tfcrop's extension, not a replay of tfcrop (no tfcrop flags of its own, no
round 0 calflag from K0, G0, B0), so the loss is a lower bound; on R2 the same model was exact.
The secondary J0440-4333 (K's secondary K0, G0, K1, F0) was not replayed; J0521+1638 was
flagged in the replay but not analysed. Interval edges are taken as 60 s from each scan's
first sample.

Per antenna, J0408-6545 (flagged share of the antenna's baseline to m000 after each step; for
AOFlagger also the share of integrations over 80 %; K1 intervals lost, total and per scan):

| Antenna | m000 dist (m) | input | + flag_spw | + mask | + AOFlagger (share / ints > 80 %) | growfreq-80 model | K1 intervals lost (scan 1 / 11 / 19; of 11 / 10 / 10) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| m002 | 29 | 0.44 | 0.45 | 0.57 | 0.98 / 1.00 | 1.00 | all |
| m001 | 37 | 0.44 | 0.45 | 0.57 | 0.99 / 1.00 | 1.00 | all |
| m003 | 58 | 0.44 | 0.45 | 0.57 | 0.97 / 1.00 | 1.00 | all |
| m006 | 89 | 0.53 | 0.54 | 0.64 | 0.96 / 1.00 | 1.00 | all |
| m029 | 116 | 0.44 | 0.45 | 0.57 | 0.99 / 1.00 | 1.00 | all |
| m018 | 120 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m005 | 121 | 0.44 | 0.45 | 0.57 | 0.98 / 1.00 | 1.00 | all |
| m004 | 124 | 0.44 | 0.45 | 0.57 | 0.99 / 1.00 | 1.00 | all |
| m028 | 128 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m020 | 140 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m009 | 169 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m011 | 172 | 0.44 | 0.45 | 0.57 | 0.98 / 1.00 | 1.00 | all |
| m027 | 190 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m019 | 195 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m007 | 212 | 0.44 | 0.45 | 0.57 | 0.97 / 1.00 | 1.00 | all |
| m012 | 219 | 0.44 | 0.45 | 0.57 | 0.97 / 1.00 | 1.00 | all |
| m015 | 219 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m017 | 229 | 0.44 | 0.45 | 0.57 | 0.91 / 1.00 | 1.00 | all |
| m026 | 242 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m016 | 297 | 0.44 | 0.45 | 0.57 | 0.97 / 1.00 | 1.00 | all |
| m014 | 299 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m013 | 308 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m021 | 312 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m010 | 320 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m023 | 321 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m008 | 339 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m030 | 368 | 0.44 | 0.45 | 0.57 | 0.92 / 1.00 | 1.00 | all |
| m031 | 394 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m035 | 395 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m036 | 405 | 0.44 | 0.45 | 0.57 | 0.92 / 1.00 | 1.00 | all |
| m034 | 408 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m022 | 420 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m038 | 424 | 0.44 | 0.45 | 0.57 | 0.96 / 1.00 | 1.00 | all |
| m042 | 435 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m037 | 463 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m039 | 466 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m025 | 466 | 0.44 | 0.45 | 0.57 | 0.97 / 1.00 | 1.00 | all |
| m024 | 495 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m040 | 505 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m041 | 533 | 0.44 | 0.45 | 0.57 | 0.93 / 1.00 | 1.00 | all |
| m032 | 606 | 0.44 | 0.45 | 0.57 | 0.90 / 1.00 | 1.00 | all |
| m043 | 627 | 0.44 | 0.45 | 0.57 | 0.93 / 1.00 | 1.00 | all |
| m047 | 649 | 0.44 | 0.45 | 0.57 | 0.94 / 1.00 | 1.00 | all |
| m054 | 928 | 0.44 | 0.45 | 0.57 | 0.95 / 1.00 | 1.00 | all |
| m051 | 1,012 | 0.18 | 0.19 | 0.19 | 0.78 / 0.33 | 0.82 | 11 (1 / 10 / 0) |
| m053 | 1,097 | 0.18 | 0.20 | 0.20 | 0.89 / 0.95 | 1.00 | all |
| m052 | 1,108 | 0.18 | 0.19 | 0.19 | 0.86 / 0.68 | 0.93 | 21 (11 / 10 / 0) |
| m044 | 1,200 | 0.19 | 0.20 | 0.20 | 0.89 / 1.00 | 1.00 | all |
| m033 | 1,222 | 0.18 | 0.19 | 0.19 | 0.85 / 0.68 | 0.92 | 21 (11 / 10 / 0) |
| m055 | 1,248 | 0.18 | 0.20 | 0.20 | 0.78 / 0.36 | 0.84 | 12 (2 / 10 / 0) |
| m056 | 1,742 | 0.18 | 0.19 | 0.19 | 0.85 / 0.49 | 0.88 | 12 (1 / 10 / 1) |
| m045 | 1,885 | 0.18 | 0.19 | 0.19 | 0.85 / 0.71 | 0.93 | 21 (11 / 10 / 0) |
| m061 | 2,116 | 0.17 | 0.19 | 0.19 | 0.86 / 0.69 | 0.94 | 21 (11 / 10 / 0) |
| m050 | 2,141 | 0.17 | 0.18 | 0.18 | 0.86 / 0.73 | 0.93 | 21 (11 / 10 / 0) |
| m046 | 2,443 | 0.17 | 0.18 | 0.18 | 0.69 / 0.15 | 0.71 | 1 (1 / 0 / 0) |
| m062 | 2,707 | 0.16 | 0.17 | 0.17 | 0.69 / 0.28 | 0.73 | 11 (1 / 10 / 0) |
| m057 | 3,480 | 0.17 | 0.18 | 0.18 | 0.81 / 0.44 | 0.90 | 21 (11 / 10 / 0) |
| m049 | 3,655 | 0.16 | 0.17 | 0.17 | 0.77 / 0.53 | 0.87 | 21 (11 / 10 / 0) |
| m063 | 3,782 | 0.16 | 0.17 | 0.17 | 0.74 / 0.32 | 0.78 | 11 (1 / 10 / 0) |
| m060 | 3,797 | 0.16 | 0.17 | 0.17 | 0.72 / 0.24 | 0.77 | 2 (1 / 1 / 0) |
| m059 | 3,819 | 0.16 | 0.17 | 0.17 | 0.63 / 0.15 | 0.65 | 2 (1 / 1 / 0) |
| m048 | 4,025 | 0.16 | 0.17 | 0.17 | 0.75 / 0.24 | 0.79 | 2 (1 / 1 / 0) |
| m058 | 4,037 | 0.15 | 0.17 | 0.17 | 0.70 / 0.26 | 0.78 | 11 (1 / 10 / 0) |

Receipts in [R3/precheck/](results/caracal-compare-430/R3/precheck/): scripts (`chain.sh`,
`make_copies.py`, `snap.py`, `flag_spw.py`, `analyse.py`, `per_scan.py`; `analyse.py` ran at
SHA-256 `847240ec…` and was then reformatted for ruff, no logic changed), `chain.log`, the
CASA, mask and AOFlagger logs, `analyse.log`/`precheck.json`, `per_scan.log`/`per_scan.json`,
`snapshots.sha256` (the FLAG snapshots and scripts on nash). After the commit, the run root
`nash:~/rang-data/outputs/20261218-r3-precheck` (2.5 G: the two MS copies and the snapshots)
was deleted at 2026-12-19 05:49 SAST after the push of `489a4636` (`rm -rf` of that exact path; quota
9,656 G before, 9,654 G after). The tier-1 run root stays.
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

K/Q 5.8, K/R 8.1, Q/R 1.40. *(Q and R superseded on 2026-12-21 by the
[fair rerun](#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured): Q/R 1.07.)* K's selfcal alone (phase D, 13,000 s median) is 5.6× Q and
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

## Amendment 13 (2026-12-19, post hoc: after the R3 pre-check; before anything of R3 is run): R3 without arm K

Numbered 13 because 10 is on main and 11 and 12 are taken on branch `caracal-430-k-threaded`
(K's threading). **Post hoc** in the sense of the plan: written after R0s, R2 and the R3
pre-check were read. Nothing of R3's visibilities has been calibrated or imaged by any arm;
only the pre-check's m000-baseline flag replay has touched R3's calibrators.

**Owner decision** (Gijs, 2026-12-19, verbatim: "Run #430 r3 with option b"). Option (b):
R3 stays the held-out row; arm K (CARACal 1.2.2 as shipped) is dropped from it; R (rang, the
`59f73c17` build of R2 and R0s, amendment 10) is gated against Q alone; CARACal's antenna
loss on R3 is reported as a finding.

### 13.1 The finding that replaces arm K

The pre-check (section "R3 pre-check" above) **predicts** that CARACal 1.2.2 as shipped
loses 46 of R3's 63 antennas in every K1 interval, and that each of the other 17 loses at
least one. It is a prediction from a replay of the flag worker and the growfreq-80 extension
model, a lower bound, and exact on R2. K was not run on R3, so the loss is not measured on R3.
It is reported as that prediction, with caracal-pipeline/caracal#1718 as the upstream issue.

### 13.2 What Q and R start from (choice, not in the plan; confirmed by the owner 2026-12-19)

**Confirmed** (Gijs, 2026-12-19, verbatim: "confirm R3 amendment 13.2"). Both arms start
from R's own 1GC and flags; `sources.json` and the Q1 mask come from Q alone; R3 gates
selfcal and imaging only; the verdict can say at most "R comparable against Q on R3".

Every arm of the frozen harness starts from K's outputs: `q.sh` from `K/target-flagged.ms`
(K's 1GC and K's `flag__2`), `r.sh` copies K's calibrator flags (`K/msdir/<id>-cal.ms`) and
K's target flags, and `post.sh` takes `sources.json` from K's PyBDSF catalogue, the Q1
mask from `K.npz` and `Q.npz`, and the Q1 base from `K/target-flagged.ms`. Running K's 1GC
for these inputs alone would carry the predicted 46-antenna loss into Q and R, which is
what option (b) avoids. The plan has no fallback for a row without K, so the choice with
the fewest new free parameters is written here, labelled as a choice:

- **Shared upstream: R's own 1GC and flags.** D2's reported end-to-end route ("rang's own
  end-to-end run from raw, its own flags") becomes the row's upstream: `rang-core run`
  (calibrate, apply) on a copy of R3's MS with `rang-r3.yaml` (the CARACal translation, as
  `rang-r2.yaml`), then the target split and `initweights` as `r.sh` does now, with no K
  flag copy. That target MS, `R/target.ms`, is both arms' selfcal input: Q's `run.ms` is
  made from it by `prep.py arm` in place of `K/target-flagged.ms`, and R's as now.
  Section 2's "same visibilities and same flags" holds for Q and R.
- **Comparator-side inputs from Q alone:** `sources.json` from Q's PyBDSF catalogue (cat-Q),
  the Q1 mask from `Q.npz` alone (cells whose gain is invalid in Q; fixed before R's selfcal
  exists), and the Q1 base `R/target.ms` for both arms.
- **Order:** R's 1GC (stage, run, split, weights, held-out channels) first; then Q; then
  `post` for Q alone; then R's selfcal and `post r` against Q. No measure is read before R's
  selfcal runs except Q's own.

**What R3 then tests, and what it does not.** With a shared upstream, R3 gates selfcal and
imaging only (as R0 does, on a new sky and a 64-antenna L-band block). rang's 1GC and
flagging are not gated on R3: the calibrator-row measure (section 4, defined against K, and
identical for Q and R by construction here) is **not read**, and R-F's flagging comparison
has no K or Tricolour arm on R3. The alternative of an independent 1GC for Q (CASA crosscal
by hand, or CARACal with a non-core refant) would be a new, tuned arm with its own free
parameters, and is not taken.

### 13.3 How each frozen bound reads with K absent

Amendment 9 already fixed R3's bounds: **R3 takes R0s's frozen floors,
`R0s/post/bounds.json`** (SHA-256
`d70f8520710cf473464188afe67ffd652a68f5cc331a77da39dd48adb8987e26`), not R2's and not a
K-Q spread measured on R3. No bound is therefore derived from a K-Q spread on R3, and K's
absence changes no bound value. R2's K-Q bounds (Q1 F 0.0016, image difference 0.138σ) are
looser and stay excluded, as amendment 9 says.

| Measure | Gated against | R3 bound (from `R0s/post/bounds.json`) |
| --- | --- | --- |
| Q1 F | Q | 0.001 |
| Q2 | Q | 0.015 |
| Flux M1 | Q only (amendment 2, floor only) | 0.002 |
| Flux PyBDSF | Q | 0.002 |
| Image difference | Q | 0.10σ |
| Calibrator rows | – | not read (13.2) |
| Gains, flags | – | reported, R against Q |

`bounds.py read` against Q is used as is; the read against K is not made. Amendment 7.3's
diagnostic (R's final `CORRECTED_DATA` imaged with WSClean 3.7 `single`) is reported against
Q only.

### 13.4 What the verdict can and cannot say

- Section 1's rule has two quality halves ("against K and against Q") and a cost leg against
  K. On R3 the K half, "K decides" for a K-Q disagreement, and the cost leg are **not read**,
  not passed. D5 already puts R3's cost at tier 2, indicative; the cost claim rests on R0s's
  tier 1.
- R3's verdict is therefore at most "**R comparable against Q on R3**" (every gated measure
  within its bound) or "R not comparable against Q on R3" (the measures that miss). It is
  not "rang replaces CARACal on R3".

### 13.5 Row settings (amendment 5, unchanged)

The 1,024-channel MS as converted (no further channel average, `chan_avg` 1); 4 s dumps, so
any interval given in dumps or timeslots is doubled against the 8 s rows and intervals in
seconds are unchanged; Q in `single` (amendment 7.1); R's three images in `single`
(amendment 10); R on the `59f73c17` build (`BUILD_COMMIT` checked by the chain, as R2's);
held-out channels as every row. Roles: fcal and bpcal J0408-6545, gcal J0440-4333, target
ACJ0343M3917 (amendment 5). `rows.json` R3, `rang-r3.yaml`, `rang-selfcal-r3.yaml` and the
K-absent edits to `q.sh`, `r.sh` and `post.sh` are committed after this amendment and
before any R3 run, and are tried on fixtures or R2's existing files only, never on R3.

### 13.6 Disk: R3 does not fit now (2026-12-19, nothing run, nothing deleted)

nash's quota read 9,719 G of 10,240 G (`quota -s`), against the 9,800 G cap: about 81 G
free. R3's converted MS is 195 G
(`~/rang-data/outputs/20261214-caracal-compare-R3/ms/1752217944.ms`). Scaled from R2's run
root (source MS 110 G; R 480 G, of it the working copy 241 G, `run.ms` 123 G, `target.ms`
74 G; each score MS 173 G; Q's `run.ms` about 172 G when present), R3 needs about 195 G for
its own copy, about 890 G for R, about 320 G for Q's `run.ms` and about 650 G for two score
MSs: **about 2.0 TB**. Even the first copy does not fit. Largest holders under the same
user, none deleted here: `20261216-caracal-compare-R2` 1,004 G, `20261216-caracal-compare-R0s`
245 G, `20261214-caracal-compare-S0` 57 G (its venvs are the harness Python),
`20261219-tier1-K-threaded` 66 G (kept for after the release, owner).

**Disk freed (2026-12-19, owner: "delete the R2, R0 and F8 MSs on nash").** Quota 9,719 G
before, 8,606 G after (1,113 G freed). Deleted, each listed with `du` first and logged in its
run root's `logs/coordinator.log`: R2 (933 G) `runs/ms/1735268787.ms` 105 G, `runs/R/run.ms`
123 G, `runs/R/target.ms` 74 G, `runs/R/1735268787.ms` 241 G, `runs/post/score-R.ms` 173 G,
`runs/K/msdir/1735268787-cal.ms` 38 G, `runs/K/msdir/1735268787.ms` 105 G,
`runs/K/target-flagged.ms` 74 G; R0 (184 G) `runs/Q/run.ms` 48 G, `runs/R/run.ms` 34 G,
`runs/K/msdir/base-ILTJ153010-corr.ms` 54 G, `runs/K/target-flagged.ms` 48 G. Logs,
caltables, images, json and venvs (R2's `venv-single`, arm R's 59f73c17 build) kept.
`f8-20261128` holds no Measurement Set: its only `*.ms` is a symlink into `dl2-data-20261119`
(kept); its 917 G are shards and training outputs, not touched (F8's receipts are in
`results/f8/`). Consequences: rows.json R2's `source_ms` no longer exists (R2/stage.sh
restages it); R0s's `runs/K` and `R-r0-dual-link` symlinks now point at MS-less R0
directories; R0's `K/msdir/base.ms` link dangles.

### 13.7 Harness for R3 and R's flags (2026-12-19, before any R3 run)

Written after 13.2's confirmation, before anything of R3 is run. Rows R0-R2 are unchanged:
every edit branches on `rows.json`'s new `upstream` key (default K).

- **R's flags (a clarification of 13.2, recorded as a choice).** `rang-r2.yaml` has no flag
  stage because K's flags stood in for it; taken literally, R3 would enter calibration with
  only the converted MS's flags. "R's own 1GC and flags" needs a flag stage, so
  `rang-r3.yaml` runs `[flag, calibrate, apply]`, and its flag section is the frozen E2-N
  configuration's (`results/e2n-scripts/e2n.yaml`: CARACal's Tricolour calibrator strategy
  `mk_rfi_flagging_calibrator_fields_firstpass.yaml`, SHA-256 `ce9ac66a…1774`, on DATA,
  every field), not chosen or tuned on R3. calibrate and apply are `rang-r2.yaml`'s with
  R3's roles and PKS 0408-65's flux model (`standard: caracal`, CARACal's own 2016 cubic,
  as `caracal_config.SETJY` maps CARACal's set_model). refant stays CARACal's shipped `0`
  (m000): the pre-check's m000 loss is CARACal's flag and refant interaction, and on R3 it
  is upstream of both arms alike. CARACal's A (tfcrop) steps have no term, as on R2.
- **Intervals (amendment 5):** selfcal's solution interval and Q's `solint` are 240 × 4 s
  (the shipped 120 × 8 s); `cal_timeslots_chunk` 240.
- **Drivers.** `r.sh` with `R_PHASE=1gc` stops after the held-out channels; `timed.sh`'s
  `TAG=-1gc` keeps that phase's `measure-1gc.json` apart; `q.sh` makes Q's `run.ms` from
  `R/target.ms`; `post.sh` stages `q` (cat-Q, sources from cat-Q, Q1 of Q with the mask of
  `Q.npz` alone, base `R/target.ms`) and `rq` (cat-R, Q1 of R, the R-Q pair, `bounds.py
  read` against Q); `R3/chain.sh` copies `R0s/post/bounds.json` and checks its SHA-256;
  `R3/diag.sh` is 7.3's diagnostic against Q only (`plant-img.sh` with `PLANT_ROW=R3`).
- **Disk.** Headroom 1,194 G against 13.6's 2.0 TB, so the chain keeps one copy of the input
  (r.sh's stage copy is the run root's own copy), removes R's working copy once
  `target.ms` and `run.ms` exist (its calibrator rows are not read, 13.2), and removes each
  score MS once its Q1 files exist; estimated peak about 1.0 TB. A quota guard stops the
  chain before a step that would pass 9,800 G.
- **Tried before R3** (13.5: on fixtures or R2's surviving files only): see the R3 run
  section below.

## R3 harness tries (2026-12-19, nash, nothing of R3 read)

- Driver trace with every `step` stubbed (scratch root, removed): `r.sh R3` with
  `R_PHASE=1gc` runs stage, run, split, weights, held-out and stops; the second call runs
  only selfcal; no flag copy on R3. `q.sh R3` makes Q's `run.ms` from `R/target.ms`.
  `r.sh R2` still runs both flag copies (K path unchanged).
- `post.sh R3 ROOT q` on R2's surviving Q images (shared 4-slot hold): cat-Q and sources
  pass (53 sources from cat-Q against R2's 52 from cat-K; `sources.py`'s rule string still
  reads "on K", cosmetic), gains-Q stops where expected (no `R/target.ms`).
- `bounds.py read R0s/post/bounds.json` on R2's `post-r-single` files against Q runs
  (R2's R-Q read under R0s's floors: q1_f 0.0019 over 0.001; that row's bounds are R2's own).
- `rang-core config check` (main): `rang-r3.yaml` valid for flag, calibrate, apply;
  `rang-selfcal-r3.yaml` valid for selfcal. The chain checks both again with the
  59f73c17 build before it starts.

**2026-12-21, engineering setting (results unchanged).** R's selfcal stopped on 2026-12-19
18:45 SAST after 11 min (rc 1, before any solve): `MemoryLimitError: selfcal Sd field 0: one
solution interval holds 1,981,808,640 visibility cells of 2,268,000 rows and needs 84.290
GiB, above data.memory_limit_gb 48` (R3's target, 64 antennas, a 240 × 4 s interval solved
whole). `rang-selfcal-r3.yaml`'s `data.memory_limit_gb` is raised to 110 and the hold to 16
slots, 160 GB. The limit only refuses a plan and sizes chunks: `core_chunks` (W3, "chunking
changes no arithmetic", bit-identical at any chunk size, research/w3-chunking.md 3), the
solver's chunks are whole solution intervals (`solve_chunks`), and GeMClean's
`-memory-limit` is a check before the PSF pass (`memlimit.rs`: "Nothing here changes what
the run computes"; its multiscale cache sizing is not reached, no `-multiscale` here). The
failed run directory is kept as `R/selfcal-fail-20261219`; R-1gc, Q and post q are kept and
not rerun.

## R3 read (2026-12-21, nash, amendment 13; R0s's frozen bounds in force)

**Verdict: R comparable against Q on R3.** Every gated measure is within its bound
(`missed: []`). Arm K (CARACal) was dropped from this row (amendment 13), so R3 makes **no
claim about CARACal**: not on quality, not on cost, and not "rang replaces CARACal". R's own
1GC and flags are the upstream of both arms, so the row tests selfcal and imaging only;
rang's 1GC and flagging were compared with nothing here.

Run root `nash:~/rang-data/outputs/20261219-caracal-compare-R3/`, `R3/chain.sh`, R at rang
`59f73c17`, no random seeds set. Receipts in
[R3/run/](results/caracal-compare-430/R3/run/).

| Measure (R / Q) | Value | Deviation | Bound | Within |
| --- | --- | --- | --- | --- |
| Q1 F (robust rms, held-out channels) | 0.99967 | 0.00033 | 0.001 | yes |
| Q2 (final residual robust rms) | 0.99982 | 0.00018 | 0.015 | yes |
| Flux M1 (median, 541 sources) | 1.00006 | 0.00006 | 0.002 | yes |
| Flux PyBDSF (median, 537 matched) | 1.0000016 | 0.0000016 | 0.002 | yes |
| Image difference | 0.0334σ | 0.0334σ | 0.10σ | yes |
| Calibrator rows; anything against K; cost leg | not read (13.2-13.4) | | | |

**Reported, not gated.**
- Diagnostic 7.3 (R's final `CORRECTED_DATA` imaged with WSClean 3.7 `single`, against Q):
  Q2 1.00010, M1 1.000007, PyBDSF 1.0000009 (538 matched), image difference 0.0245σ.
- Q1 robust rms: F 23.156 (R) and 23.164 µJy (Q); N 23.279 and 23.284 µJy. F/N is 0.9947
  and 0.9948: selfcal lowers the held-out rms by 0.5 % in both arms.
- Final images: residual robust rms 22.83 µJy in both; peak ratio 0.99985; model sum ratio
  1.00038; Q3/M0 median 0.99993 (scatter 0.0020); flux.py outcome H1.
- Gains and flags (`R3/gainflag.py`, written after the gated read): the valid cells are the
  same in both arms (86.4 %); phase R - Q median 0.017°, p99 0.18°, maximum 0.31°; flags
  after selfcal Jaccard 0.9999966.

**What limits the row.**
- Flags: rang's flag stage took the MS from 31.3 % to 63.1 % flagged (target scans 59-61 %).
  It warned that the strategy was written for 209 kHz channels and this MS has 836 kHz, so
  its frequency windows span four times more MHz than tuned. Both arms carry the same flags,
  so R/Q does not see this; the images are not evidence for the flagging.
- No antenna was wholly flagged in K1, B2, Ks2 or F. rang warned of delays within a quarter
  period of the ±1/(2 dν) ambiguity on J0440-4333 (m005, two intervals); not followed up.
- R's two Sd solves stopped at 50 iterations with `converged_fraction` 0.12 (the stop is
  0.99). Q's converged share was not read.

**Runs, failures included.**
1. 2026-12-19 13:24-18:33 SAST: R's 1GC, Q and post q, rc 0 (harness `cde76bfc`).
2. 18:34-18:45: R's selfcal stopped, rc 1, after 670 s: `MemoryLimitError`, one Sd interval
   needs 84.29 GiB against `memory_limit_gb` 48. Cause and fix above (110 GiB, hold 160 GB).
3. 2026-12-21 01:05: a restart with the chain's stdout sent to `/dev/null` by mistake was
   killed after about 40 s (rc 143 in `R-steps.tsv`) and its 32 K run directory removed.
4. 01:06-04:03: R's selfcal, post rq and the diagnostic, rc 0 (harness `7062023d`). It
   used the `run.ms` that runs 2 and 3 had opened; neither reached a solve, and the final
   flags agree with Q's as above.

**Cost (tier 2, indicative; not read against anything).** Host nash, shared 16-slot holds,
nice 19 / ionice -c3, neighbours on average 0.3-1.3 cores:

| Arm | Wall | CPU | Peak RSS |
| --- | --- | --- | --- |
| R, 1GC phase (copy 592 s, `rang-core run` 3,093 s, split, weights, held-out) | 4,470 s | 5.07 CPU-h | 98.4 GB |
| R, selfcal | 4,540 s | 9.87 CPU-h | 66.3 GB |
| Q (three WSClean images, two QuartiCal solves; starts from R's 1GC) | 10,469 s | 12.80 CPU-h | 198.6 GB |

Q's hold was booked at 96 GB and used 198.6 GB: a booking error (R2's Q had already used
106 GB), harmless only because nothing else ran.

## Correction: host and builds of the timed arms (2026-12-21, read-only check on nash)

Asked by Gijs (2026-12-21): is the comparison with upstream fair, compile flags included?
**On cost, not fully: arm R was built for AVX2 and FMA, arms K and Q ran WSClean builds
without them.** The plan's table says Q uses "WSClean 3.7 (native build)". That is wrong for
every Q run made: `q.sh` takes `$CASA` from `common.sh`, `rang-o-casa_6.7.6.14.sif`, and
`R0s/tier1.sh` does not override it. No result is rerun or withdrawn here.

**Host.** 2 × Intel Xeon E5-2695 v4 (Broadwell, 2.10 GHz, 3.3 GHz maximum), 18 cores per
socket, 36 cores, one thread per core, 45 MiB L3 per socket, 2 NUMA nodes, 528 GB (504 GiB)
RAM; AVX2 and FMA, no AVX-512. Ubuntu 24.04.5 LTS, kernel 6.8.0-149-generic (as of today),
glibc 2.39, `schedutil` governor, turbo on. Run roots: ext4 on LVM on a Dell PERC H730 Mini
volume that the kernel reports as rotational; RAID level and drives not read. `PIN=20-35`
is eight cores on each socket.

| Arm | Tool | Build | AVX (`ymm`) / FMA instructions in the binary |
| --- | --- | --- | --- |
| R | rang `59f73c17` | native, `maturin develop --release`: rustc 1.100.0, `target-cpu=x86-64-v3`, thin LTO, one codegen unit | 173,198 / 15,601 |
| Q | WSClean 3.7 | KERN-10 package 3.7-1kern1, Apptainer | 0 / 0 |
| K | WSClean 3.6 | Stimela image `wsclean:1.8.0`, GCC 13.3.0, Singularity | 0 / 0 |
| not used | WSClean 3.7 | built on nash, GCC 13.3.0, `-O3 -march=native` (`PORTABLE=OFF`) | 64,219 / 19,788 |
| Q | QuartiCal 0.2.7 | numba 0.68.1, compiled at run time for Broadwell | – |
| K | CubiCal 1.6.3 | numba 0.55.2, Python 3.8, no TBB in the image | – |

The counts are of the main executable or extension (`objdump`), not of its libraries. All
three WSClean builds link Ubuntu's FFTW 3.3.10 (SSE2 and AVX codelets, no AVX2) and
reference BLAS.

**Other limits on the cost comparison.**
- Q's `-parallel-gridding 1` and w-stacking gridder are CARACal's settings, not a search for
  WSClean's fastest ones.
- K's CubiCal solves on one thread, as shipped.
- The rounds always ran in the order R, K, Q, and the page cache was not dropped between runs.

**Size of the build effect.** Not measured on this row. On #65's smoke cut the nash build was
5-8 % faster in wall than KERN's (native-oracles.md section 6: shared host, two rounds). The
quality measures are not in question: there the two builds agreed far inside their tolerance.

**Fair rerun (as proposed here; done the same day, amendment 14 and its result below).** Q with the nash build (and the one with
FFTW built for the CPU), after a short search over gridder and parallel settings; R as the
published wheel as well as the local build; arm order alternated; the same exclusive pinned
holds.

## Amendment 14 (2026-12-21, frozen before any run of it): fair cost rerun of R0s, arms Q and R

The owner approved the rerun of the section above on 2026-12-21. It is post hoc with
respect to every R0s result, and frozen before its own first run. It gives a new cost
table for Q and R on R0s; K is not rerun, and nothing here is a new statement about CARACal.
Whatever comes out is reported, a smaller lead or none included. Code:
[R0s/fair/](results/caracal-compare-430/R0s/fair/); run root
`nash:~/rang-data/outputs/20261221-fair-430/`.

### 14.1 Two corrections found while preparing it

- **Q's gridder was WSClean's wgridder, not w-stacking.** The section above repeats an error
  that selfcal-caracal-65.md corrected on 2026-12-10: WSClean 3.7's default gridder is
  `wgridder`, `q.sh` passes no `-gridder`, and `-nwlayers-factor 3` acts on `wstacking` only.
  `Q/out/image-1.log` has no w-layer lines. So `-parallel-gridding 1` is CARACal's setting
  that Q kept, and the gridder is not.
- **The 2026-12-18 tier-1 rounds of Q and R did not work on fresh copies.** `R0s/tier1.sh`
  gave each run a symlink to R0's `K/target-flagged.ms`, and `prep.py arm` copies with
  `cp -r`, which copies a symlink as a symlink (tested on nash, 2026-12-21). All six runs
  therefore wrote FLAG, MODEL_DATA and CORRECTED_DATA into the one shared MS. Evidence: its
  `.flagversions` holds three `rang_selfcal_20261218T…` backups at the times of r1-R, r2-R
  and r3-R, and `heldout` took 26-28 s there against 108 s with a real copy. Each run after
  r1-R thus started from flags the earlier runs had added, r1-R alone had no
  CORRECTED_DATA to overwrite, and no copy was in the timed span. The size of the effect is not known;
  the three rounds agree within 2 %. K staged its own copy and is not affected. The quality
  reads of 2026-12-16 and 2026-12-17 are not affected either: there `K` itself was the
  link, `target-flagged.ms` inside it a real directory, and `run.ms` is a real copy.
  `prep.py` now resolves its source.

### 14.2 Input

- `20261219-tier1-K-threaded/r1-K/K/target-flagged.ms` (same step, same base.ms, same shipped
  file; its `run.yml` differs from R0's only in CubiCal's chunking and threads, which act
  after the snapshot), copied to the run root; the original is only read.
- **It is used only if equivalent to R0's deleted original.** R0s's own R copy of that
  original (`20261216-caracal-compare-R0s/runs/R/run.ms`, a real copy) is the reference:
  SHA-256 equal for the storage files of UVW, DATA, WEIGHT_SPECTRUM, WEIGHT and SIGMA; every
  scalar column, CHAN_FREQ, PHASE_DIR and POSITION equal; FLAG with the held-out channels
  set equal, cell for cell, to the reference's `rang_original` flags, and FLAG_ROW too.
  Otherwise the chain stops and the input is rebuilt with `k.sh`'s phase C.

### 14.3 Arms

| Arm | What | Build |
| --- | --- | --- |
| Q | WSClean 3.7 and QuartiCal 0.2.7, `q.sh`'s five steps, with the settings of 14.4 | WSClean `-march=native` on nash (SHA-256 `d6b77253…91a6`) or that plus FFTW for the CPU (`022dd7f9…67bd`), both as in native-oracles.md; QuartiCal's numba compiles for the host |
| R-wheel (W) | `snel selfcal`, `rang-selfcal-r0s.yaml` unchanged (SHA-256 `a94ddfea…f293`) | CI artifact of main `4846ab73` (run 50750790406), `target-cpu=x86-64` with run-time dispatch, wheel SHA-256 `612d7c6e…b84e`, rustc 1.100.1 |
| R-v3 (V) | the same | the same commit built on nash, `target-cpu=x86-64-v3`, rustc 1.100.1 |

R is **not tuned** beyond R0s's configuration. `target-cpu=native` is not repeated: a
measured null (native-oracles.md 6). nash's CPU has no AVX-512, so it plays no part.

Accuracy. R's logged settings on R0s are `-wgridder-accuracy 0.0001` and single-precision
gridding (`gridder_single`); WSClean's help gives the same default, 1e-4, and Q does not
change it. Both are read again from the new runs' logs, and any difference is stated.

One change to Q's sequence is made without a search: image 3 adds
`-no-update-model-required`, as R's own final image does. It skips writing a model that no
step reads.

### 14.4 Search for Q's settings

One exclusive hold, one MS copy with MODEL_DATA and CORRECTED_DATA already filled, FLAG
restored after every solve. Candidates are single steps: image 1 (DATA, auto-mask 10) or
solve 1. The rule is greedy, in this order; a candidate replaces the current best when it is
eligible and its wall is lower, by any amount.

1. `-parallel-gridding` 1 (the reference), 3 (one per joined channel), 2, all with `-j 16`;
   how the threads split is read from the busy cores.
2. `-gridder wstacking` (with `-wstack-nwlayers-factor 3`).
3. QuartiCal `dask.threads` × `solver.threads`: 2×8 (the reference) and 1×16. The job has
   two time chunks, so more than two dask threads cannot run.
4. The core mask, for both arms (14.5).
5. `-parallel-deconvolution 2048`; `-parallel-reordering 16` (default 4; the job reorders
   into three parts); the SIF with FFTW built for the CPU; `-gridder tuned-wgridder`.

No candidate of item 5 starts more than 2 h 15 min after the search began; those left are
reported as dropped, from the bottom of the list. Every candidate is reported.

**Eligible** means: neighbour load within 14.6's rule, and the product equivalent to the
reference candidate's. For images this is native-oracles.md section 3's cleaned rule, on the MFS
and each channel plane: rms of the restored-image difference at most 0.1 × the rms of the
reference's residual, summed model flux and restored peak each within 1 %. For solves: the same
valid gains, and max |Δg|/|g| at most 1e-3.

Not tried, and why:
- `-abs-mem` stays 100 GB: WSClean logs that it loads the visibilities in memory.
- **BLAS.** `perf` is closed to users on nash, so there is no profile. By its import table
  the WSClean binary calls no BLAS routine directly, only LAPACK's `zheev_` and GSL's small
  fits (beam and spectral polynomial). FFTW and the wgridder use neither. What can reach BLAS is
  thus inside deconvolution and beam fitting; deconvolution was 38-62 s of about 500 s per
  image. No OpenBLAS build is made.
- **IDG** is not in the native build, and this job has no a-terms.
- `-mgain`, `-nmiter` and other options that change the algorithm.
- `-model-storage-manager` (3.7 can write a smaller model column): QuartiCal's image
  would have to read it, which is not tested.

### 14.5 Core mask

Cores 20-35 are eight on each socket. The alternative is 16 cores of node 1 (odd cores 5-35)
with memory bound to it (264 GB; Q's peak was 95 GB). Q: the best image and the best solve
on both masks, weighted as 3 images + 2 solves. R: the wheel, `snel selfcal` with
the configuration cut to one round, on both masks. An arm prefers a mask when it is at least 3 %
faster there. All final arms use one mask: the preferred one; the old one if neither
arm has a preference; **Q's if they disagree**, and then both arms' times on both masks are
reported beside the result.

### 14.6 Timed rounds

- Three rounds, orders Q W V, W V Q, V Q W, so each arm is once first, second and last. One
  exclusive hold per run, 16 threads, the mask of 14.5, nice 19, ionice -c3, fresh run root.
- **Timed span:** the arm's own steps only. Staging (a real copy, then the held-out
  channels flagged) and `sync` happen before it, under the same mask, for every arm alike.
- **Page cache, every arm:** after staging, `run.ms` and the arm's program files (SIFs or
  venv) are read in full, then the clock starts. The cache is not dropped (no root).
- QuartiCal's numba cache is warm (a copy of the one the 2026-12-18 runs used, kept
  through the search), as R is compiled ahead.
- Recorded per run: wall, CPU, peak RSS and neighbour load (`measure.py`), step walls,
  `numastat` before and after, the binding.
- **Valid** at a mean neighbour load of at most 4 cores (selfcal-caracal-65.md 4.3). An
  invalid run is kept in the record and repeated; if a lasting load breaks the rule, the
  chain waits.

### 14.7 Quality

`post.sh` on round 1, with the harness as it is: R-wheel against the new Q, gated by R0s's
frozen `post/bounds.json`. The source list, K's catalogue and K's gain mask are R0s's
committed ones (K is not re-scored). R-wheel and R-v3 are compared by SHA-256 of every FITS
file; if they differ, both are read against Q. The new Q's image 3 is also compared with
R0s's Q (`imgdiff.py`, bound 0.10σ). If R misses a bound, the times are reported as not
comparing equal products.

### 14.8 Reading

Per arm: median and range of wall, CPU-hours and peak RSS. The ratio Q/R is the ratio of medians, with the range
from min Q / max R to max Q / min R. "Faster" is written only when the
ranges of the two arms do not overlap. The KERN numbers of 2026-12-18 stand beside them, labelled
as such and with 14.1's caveat. For like-for-like spans their step sums are used:
the five steps for Q, `selfcal` for R.

This is one field on one host. It is a cost comparison at equal products, not a novelty claim.

### 14.9 Post hoc change to the search (2026-12-21 13:19 SAST; after eight of Q's candidates, before R's mask probes were read and before any timed round)

The search showed two faults in 14.4's equivalence test. As frozen it would have barred the
one-socket mask for Q, the faster one, for reasons that have nothing to do with the mask.

- **WSClean's reference argv has two CLEAN outcomes.** `i-pg3` (cores 20-35) and `n-image`
  (node 1) ran the same argv, SIF and data. The first follows the reference `i-pg1` (3,529
  components), the second ends at 3,532; the paths part in the second major iteration, by
  three iterations of about 3,670. `i-pg2` also ends at 3,532 and agrees with `n-image` to
  0.002-0.008 of the residual rms. Between the two outcomes the difference is 0.031 (MFS) and
  0.101-0.102 (channel 2), just over the frozen 0.1. The reference held only one of them.
- **The two masks' solves read different models.** A solve reads the model of the last
  image: the w-stacking one for `s-2x8` and `s-1x16`, `n-image`'s for `n-solve`. Their gain
  difference (1.1e-2) and part of their time difference can come from that. The two layouts
  read the same model and agree to 5e-16.

Changes, for every candidate alike, earlier ones included:

1. An image candidate is equivalent when it passes the unchanged rule against either
   outcome, `i-pg1` or `n-image`. `i-pg2` becomes eligible, and stays slower than `i-pg3`;
   `i-wstacking` fails against both (0.15-0.20) and is twice as slow.
2. A core mask changes no setting, so item 4 asks only for a valid neighbour load, for Q as it
   already did for R.
3. The old mask's image and solve are repeated (`i-pg3-b`, `s-2x8-b`), so that both masks'
   solves read a wgridder model. The old mask counts with the mean of its two images and
   the repeated solve. The 3 % preference and the rule for disagreeing arms stand.

The change can only make Q faster, or leave it as it was. 14.7's quality gate is unchanged.

## Result of amendment 14: fair cost rerun of R0s (2026-12-21, nash; measured)

**The quality gate is missed, on two of five measures, so by 14.7 these times do not compare equal
products.** R's model flux is 0.49 % above the new Q's (bound 0.2 %) and its held-out rms 0.11 %
below (bound 0.1 %). R's images did not change; the new Q's did (below).

**The times: snelkat's CI wheel 1,517 s, WSClean 3.7 + QuartiCal 0.2.7 with the fastest settings found
1,627 s, a wall ratio Q/R of 1.07 (x86-64-v3 build: 1.08).** R uses twice the CPU time and a third of the peak
memory. The 2026-12-18 wall ratio was 1.40.

| Arm | Wall s: r1 / r2 / r3 | **Median** | CPU s: r1 / r2 / r3 | **Median (CPU-h)** | Mean cores | Peak RSS GB: r1 / r2 / r3 | **Median** | Neighbour cores, mean (largest p95) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Q | 1,626.8 / 1,626.7 / 1,616.2 | **1,626.7** | 7,619 / 7,614 / 7,602 | **7,614 (2.11)** | 4.7 | 88.2 / 88.3 / 87.5 | **88.2** | 0.29-0.31 (0.66) |
| R-wheel (W) | 1,512.6 / 1,516.8 / 1,517.9 | **1,516.8** | 15,545 / 15,545 / 15,511 | **15,545 (4.32)** | 10.2 | 29.6 / 29.0 / 28.9 | **29.0** | 0.24-0.28 (0.60) |
| R-v3 (V) | 1,498.9 / 1,506.1 / 1,508.8 | **1,506.1** | 15,443 / 15,507 / 15,485 | **15,485 (4.30)** | 10.3 | 29.0 / 28.0 / 28.4 | **28.4** | 0.24-0.26 (0.49) |

| Ratio of medians [min Q / max R, max Q / min R] | Wall | CPU | Peak RSS |
| --- | --- | --- | --- |
| Q / R-wheel | **1.072** [1.065, 1.075] | 0.490 [0.489, 0.491] | 3.04 [2.95, 3.05] |
| Q / R-v3 | **1.080** [1.071, 1.085] | 0.492 [0.490, 0.493] | 3.10 [3.01, 3.15] |

The wall ranges of Q and R do not overlap, which is 14.8's condition for "faster"; with 14.7 missed, it is
not claimed at equal quality. W and V do not overlap either (V
0.7 % faster). All nine runs ended rc 0 and are valid under 14.6; none was repeated.

**Where the time goes (round 1).** The lead is all in calibration. Imaging alone, R is the slower one.

| Part | Q | R-wheel |
| --- | --- | --- |
| Three images | 906 s (307 / 309 / 290) | 952 s (306 / 325 / 322) |
| Two calibrations | 721 s (371 / 350) | 530 s (solve 216 / 216, of which 85 s each predicts the model; apply 52 / 42; model 1 / 1) |
| Rest | 0 | 30 s |

The split is not exactly like for like: Q's images 1 and 2 also write MODEL_DATA, which R's solve
predicts instead, and QuartiCal's solve step writes CORRECTED_DATA. Q's peak memory is
QuartiCal's (88 GB; 70 GB with one time chunk at a time, at 1.5 times the solve time). In imaging the order
is reversed: 7 GB for WSClean (search, image 1), 13.5 GB for GeMClean (final image).

**Beside the 2026-12-18 numbers (KERN WSClean without AVX2, cores 20-35 over two sockets, all Q
and R rounds on one shared MS, 14.1).** Step sums, as 14.8 asks: Q's five steps, R's `selfcal`.

| Arm | 2026-12-18, wall median [range]; CPU; RSS | 2026-12-21, wall median [range]; CPU; RSS |
| --- | --- | --- |
| Q | five steps 2,284 s [2,281-2,301]; 9,409 s; 87-95 GB | 1,627 s [1,616-1,627]; 7,614 s; 87-88 GB |
| R | `selfcal` 1,621 s [1,603-1,634]; 16,203 s (with `heldout`); 29 GB | wheel 1,517 s [1,513-1,518]; 15,545 s; 29-30 GB |

The full walls were 2,313 s and 1,651 s, ratio 1.40; the step sums give 1.41. Q's wall fell by 29 %, R's by
6 %. R's mask probe gave 6 % for one socket; its commit, rustc and build changed too. Q's comes from three things together: gridding the three channels at once (417 to 292 s
for image 1), one socket (6 %) and the native build, whose own share was not measured here.

**CARACal.** K was not rerun. Its 13,354 s was taken on eight cores of each socket and with its staging in
the clock, so no ratio to the new R times is given. The K/R 8.1 above stands for 2026-12-18 only.

### Builds, settings, host

- **Host:** nash, 2 × Xeon E5-2695 v4 (2.10 GHz, 36 cores, no SMT, AVX2 and FMA, no AVX-512), 528 GB,
  as in the Correction section. Every arm: `numactl --physcpubind=5,7,…,35 --membind=1` (16 cores
  of node 1, its own memory), 16 threads, nice 19, ionice -c3, exclusive hold, `schedutil`, turbo on.
  `numa_miss` rose by at most 1,065 pages host-wide during a run.
- **Q:** WSClean 3.7 (2026-02-16), GCC 13.3.0, `-O3 -march=native`, SIF SHA-256 `d6b77253…91a6`;
  QuartiCal 0.2.7, numba 0.68.1, warm cache. `-j 16 -parallel-gridding 3`, gridder `wgridder`,
  `dask.threads 2`, `solver.threads 8`; the rest is `q.sh`'s, with `-no-update-model-required` on image 3.
- **R-wheel:** the manylinux_2_28 wheel CI built from main `4846ab73` (version string 0.6.0),
  rustc 1.100.1, `target-cpu=x86-64` with run-time dispatch, SHA-256 `612d7c6e…b84e`.
  **R-v3:** the same commit built on nash with maturin 1.16.0 and `target-cpu=x86-64-v3`, SHA-256
  `6ed49e0c…ea2f`. Both report `avx2` for every kernel. `rang-selfcal-r0s.yaml` unchanged.
- **Accuracy, from the new logs:** R `-wgridder-accuracy 0.0001`, single-precision gridding. Q passes no
  accuracy; WSClean's help gives 1e-4 as the default and its log does not print it.
- **Input:** 14.2's check passed: storage files equal by SHA-256, scalar columns equal, 0 of
  1,799,884,800 FLAG cells and no FLAG_ROW different.

### Search for Q's settings (7,122 s of measured search, one run per candidate, nothing dropped)

| Candidate | Cores | Wall s | CPU s | RSS GB | Outcome |
| --- | --- | --- | --- | --- | --- |
| image, `-parallel-gridding 1` | 20-35 | 416.7 | 1,508 | 2.9 | reference |
| image, `-parallel-gridding 3` | 20-35 | 291.5; again 288.0 | 1,500; 1,489 | 7.3; 7.0 | **kept** |
| image, `-parallel-gridding 2` | 20-35 | 317.4 | 1,503 | 5.7 | slower; failed the frozen equivalence, passes 14.9's |
| image, `-gridder wstacking` | 20-35 | 605.6 | 4,406 | 27.0 | slower, and not equivalent (0.15-0.20) |
| solve, dask 2 × solver 8 | 20-35 | 386.2; again 385.1 | 1,665; 1,668 | 89.2; 94.1 | **kept** |
| solve, dask 1 × solver 16 | 20-35 | 576.1 | 1,666 | 70.5 | slower; gains equal to 5e-16 |
| image, best settings | node 1 | 282.0 | 1,455 | 7.0 | **kept** |
| solve, best settings | node 1 | 347.4 | 1,583 | 88.1 | **kept** |
| image, `-parallel-deconvolution 2048` | node 1 | 298.7 | 1,485 | 8.8 | slower |
| image, `-parallel-reordering 16` | node 1 | 283.0 | 1,456 | 6.7 | slower by 0.3 % |
| image, SIF with FFTW built for the CPU | node 1 | 285.2 | 1,468 | 7.1 | slower by 1.1 % |
| image, `-gridder tuned-wgridder` | node 1 | – | – | – | does not run: ducc0 stops with "no appropriate kernel found" |

Mask (14.5): Q 1,639.7 s on cores 20-35 against 1,540.8 s on node 1 (weighted 3 images + 2
solves); R, one round, 967.3 against 907.6 s. Both prefer node 1, by 6 %.

### Quality read of round 1 (14.7): not comparable

R-wheel against the new Q, R0s's frozen bounds, `post-fair.sh W`. R-wheel and R-v3 are byte-identical in all 60
FITS files and over all six runs, so one read covers both.

| Measure, R / Q | 2026-12-17 (old Q) | **2026-12-21 (new Q)** | Bound | Within |
| --- | --- | --- | --- | --- |
| Q1, held-out rms (F) | 0.99981 | **0.99891** | 0.001 | **no** (0.00109) |
| Q2, residual rms | 0.99931 | 0.99798 | 0.015 | yes |
| M1, model flux of the sources | 1.00065 | **1.00489** | 0.002 | **no** (0.00489) |
| PyBDSF flux | 1.00009 | 0.99973 | 0.002 | yes |
| Image difference, σ | 0.0590 | 0.0613 | 0.10 | yes |

**R did not move, Q did.** All 60 of R's FITS images have the same pixels as on 2026-12-17; only the
`ORIGIN` header differs. Its scores equal those of 2026-12-17 (F rms 61.9133 µJy both times, model
sum 4.360445 Jy both times). The new Q against the old Q: image difference 0.027σ (bound 0.10σ,
within), model sum 0.9982, held-out rms 61.981 against 61.925 µJy.

**Why (post hoc, read from the logs; no run was made to test it).** The new Q's last image is cleaned less deeply.

| Q, image 3 | 2026-12-16 | 2026-12-21 |
| --- | --- | --- |
| Level set for the last major iteration | 34.18 µJy, the final threshold (0.5σ) | 41.73 µJy, by `-mgain` |
| Components | 47,481 | 40,636 |
| Major iterations | 5 | 5 |

WSClean stopped after five major iterations in both, but the new run had not reached its final threshold. The paths
part early (4,120 against 4,118 components after the second iteration) and give different levels for the
fourth (122.8 and 119.6 µJy). That fits the lower model flux, and is the
sensitivity to small numerical changes that 14.9 saw. It was not separated which change set it off
(SIF, `-parallel-gridding`, mask) and whether rounds 2 and 3 ended the same way is not known: their
images and logs were deleted. Whether it also explains Q1 was not tested. The number of major iterations is
the same, so the effect on Q's time should be small; not measured.

*Corrected the same day (16.1): what stopped image 3 is `-auto-mask-nmiter`, at its default 2.*

The settings were not changed and nothing was rerun after this read. The reading of 2026-12-17, R
comparable with K and with the old Q, stands for those products.

### What went wrong, and what is post hoc

- **14.9 is post hoc**, written after eight of Q's candidates. Under the frozen equivalence test Q would have stayed
  on cores 20-35. It favours Q.
- `chain-1` failed in the preparation (a wrong path in `fair.py`, nothing timed). `chain-2` failed in the search
  (a wrong file name in the comparison); its finished candidates were kept. `chain-3` did not fail: it was
  stopped after the mask probes to put 14.9 in. `chain-4` ended when `tuned-wgridder` could not
  run, which is now recorded as a failed candidate. No timed round was affected. Logs:
  [R0s/fair/logs/](results/caracal-compare-430/R0s/fair/logs/).

### What is still unfair, or not known

- The products are not equal by the frozen rule (above). The gate is two-sided: R has the lower held-out rms and the
  higher model flux, and that is a miss all the same.
- Q was tuned for two hours, R not at all beyond R0s's configuration. That favours Q.
- The search is one run per candidate, on image 1 and solve 1 only. The last three image options differ by 0.3-6 %, so
  their order below about 1 % is not established.
- Not tried for Q: `-model-storage-manager`, a RAM disk for temporary files, more than two time chunks in
  QuartiCal, an OpenBLAS build (14.4). BLAS use was judged from the import table, not a profile.
- One field, one host, one socket, 16 threads. R keeps about 10 cores busy and Q about 5, so other thread
  counts can change the ratio, in either direction. Nice 19 on an otherwise idle host.
- R0s is a development row: snelkat was developed on this cut.
- R needs `-major-iteration-mode single` here, which is not GeMClean's default (`dual`).

Receipts: [R0s/fair/](results/caracal-compare-430/R0s/fair/) (`runs.json`, `search.json`, `input-check.json`,
`BUILD-*.json`, `r1-split/`, `post/`). Harness for the timed rounds: `d012ad7c`.
## Amendment 15 (2026-12-21, frozen before any timed run of it): threaded K on amendment 14's cores

The owner asked for a fair, threaded CARACal time for R0s, to stand beside amendment 14's Q
and R. Amendment 12's three runs were stopped on 2026-12-19 during round 1's first solve, on
the owner's request. All that was read of them is image 1's time (692 s) and CubiCal's line
"1+1 workers, --dist-nthread 15". This amendment replaces amendment
12's cost protocol. Its software, row and fidelity rule stand. It is post hoc with respect to
tier 1 and to amendment 14's costs, which were known when it was written (medians: Q 1,627 s,
snelkat 1,517 s). Whatever comes out is reported. Code:
[R0s/kt-fair/](results/caracal-compare-430/R0s/kt-fair/); run root
`nash:~/rang-data/outputs/20261221-tier1-K-fair/`.

### 15.1 What runs

- Row `R0s-kt`, as amendment 12 froze it: CARACal at PR #1717's `c2e268b3`,
  `selfcal.cal_cubical.dist_nthread: 15`, and the CubiCal image with `tbb==2021.6.0` (SHA-256
  `4597d151…36a0`), both as built on 2026-12-19 (`build.log` ends in BUILD-OK).
- **Every other setting is the shipped `meerkat-continuum-defaults.yml`** with the row's
  deviations, which fit the pipeline to this cut and do not tune it. Chunking is as shipped
  (`cal_timeslots_chunk` 240, `dist_max_chunks` 4). Images are CARACal's own (WSClean 3.6
  from its container, not a build for this CPU), and `-parallel-gridding 1` is CARACal's.
  K is not searched for faster settings, as R was not; Q was (14.4).
- **Label: "CARACal + #1717, threaded".** It is not CARACal as shipped. On 2026-12-21 the
  PR is open and Stimela-classic#819 (TBB in the image) is closed, neither merged.
- **What a user of the shipped release gets:** CARACal 1.2.2 has no option that reaches
  CubiCal's thread count, and its CubiCal image has no TBB, so each CubiCal worker runs on
  one thread (amendment 11), and shipped chunking gives one worker on R0s. The figure for that
  is tier 1's 13,354 s. It was taken on other cores (20-35, eight on each socket), with
  chunking 120/1, and it includes staging and phase C. It is not rerun here.

### 15.2 Input and timed span

- Each run makes its own input with `k.sh`: `cp -a` of `base.ms`, a real copy, never a
  symlink (checked); shape; phase C; the snapshot; the held-out channels flagged. Phase C
  has to run in place, because CARACal's selfcal worker needs its flag versions.
- **Check, every run:** the snapshot `target-flagged.ms` against amendment 14's
  `input-check.json`: SHA-256 equal for the files of UVW, DATA, WEIGHT_SPECTRUM, WEIGHT and
  SIGMA, and FLAG equal by file, or else cell for cell. Otherwise the chain stops.
- **Timed span: phase D only**, CARACal's selfcal worker from start to exit. The headline is
  `measure.py`'s wall of the second `k.sh` call, the same instrument as for Q and R. It holds
  about a second of `k.sh`'s own start-up; phase D's wall from `steps.tsv` stands beside it. It starts from the same flagged MS as amendment 14's Q and R, whose staging
  is not timed either. It includes what CARACal does around the five steps (two flag-version
  saves, start-up, plots). The untimed steps' walls are reported from `steps.tsv`, and the sum of
  all steps is given beside tier 1's 13,354 s, which had that span.
- **Page cache:** before the clock starts, the MS, CARACal's venv and its CASA, CubiCal and
  WSClean images are read in full, as in 14.6. CubiCal compiles its numba kernels in every
  process (`use_cache = False` in its source), so that time is in the span.

### 15.3 Cores and memory

- The 16 cores of amendment 14: node 1's 5-35, odd (`numactl --physcpubind`), nice 19,
  ionice -c3, one exclusive heavy_lock hold per run.
- **One difference: `--preferred=1` instead of `--membind=1`.** CubiCal estimates 211.61 GiB
  for its solver arrays at the shipped chunking, before its I/O worker and shared arrays.
  Node 1 has 258 GB, and a bound run could be killed or swap. Preferred memory uses node 1
  first and then node 0, which can only cost K remote accesses, not cores. How much went to
  node 0 is recorded every 10 s per node (`node-memory.tsv`, with the page cache) and reported.
- Quota: each run starts only if used + 100 G stays under 9,800 G. One run's MS exists at a
  time.

### 15.4 Runs, validity, gates

- **Three valid runs; median and range** of wall, CPU time and peak RSS. Peak RSS is the summed
  VmRSS as for Q and R; it counts CubiCal's shared arrays once per process, so the
  per-node peak of anonymous plus shared memory is reported beside it.
- **Valid** at a mean neighbour load of at most 4 cores (14.6). An invalid run keeps its
  receipts and is repeated by the chain as `rNb`, then `rNc`; after that the chain stops.
- **Thread gate, each run:** both gocubical argvs and both CubiCal logs show
  `--dist-nthread 15`, and no log says "Cannot use TBB". If it fails, the chain stops, the
  run is recorded, and no time is called threaded.
- **Thread evidence, each run and cab:** mean and 95th-percentile busy cores and the share of
  seconds above 2 and above 8 cores (`evidence.json`, from `measure.py`'s 1 s samples cut at
  CARACal's job lines).
- **If CubiCal passes the gate and still keeps about one core busy** (mean under 2 in the
  calibrate cabs), the time stands and is reported as "15 threads allowed, N cores used on
  average". Nothing is changed to get more. Amendment 11's tile (1.56×) says this is likely.
- Any other failure stops the chain. If the cause is memory, that is recorded as a negative
  result, and three runs of `R0s-kt120` (amendment 12's fallback) are started by hand under this
  protocol, named `rN-120` and labelled so.
- No setting changes after a timed run has been read.

### 15.5 Reading

- K/R and K/Q are ratios of medians against amendment 14's (R-wheel, and Q as tuned), with the
  range from min K / max other to max K / min other. "Slower" is written only when the ranges do
  not overlap.
- Tier 1's as-shipped K stands beside it, labelled with its cores, chunking and span.
- The three arms ran on the same host, cores and day or the next, not interleaved.
- **Quality:** amendment 12's rule, unchanged, on round 3 (`kt/post.sh`): five measures
  against K as shipped within R0s's frozen bounds. If one misses, the time is reported as
  not from an equal product.
- One field, one host. It is a cost figure at the tested settings, not a novelty claim.

### 15.6 Before the first timed run

- **Smoke** (2026-12-21 20:03-20:34 SAST, nash, shared 16-slot hold on the cores of 15.3): row
  `S0-kt`, #65's 300 s cut with S0's own chunking and `dist_nthread` 15. It tests the harness
  and the thread gate, and its times are not used. The gate passes: 2 of 2 argvs, 2 of 2 logs
  ("1+1 workers, --dist-nthread 15"), no "Cannot use TBB".
- **CubiCal does use several threads, for a small part of its time.** In the two calibrate cabs
  the busy cores are 1.86 and 1.90 on average and 9.6 and 9.7 at the 95th percentile; 12 % of
  the seconds are above 2 cores and 6 % above 8. The low average is therefore expected on
  R0s too, and is reported as 15.4 says.
- **Input check, read only:** `r1-K/K/target-flagged.ms` of 2026-12-19 equals amendment 14's
  input in all nine files compared, FLAG included.

**Status: frozen; no timed run made.**

## Amendment 15 result: threaded K on R0s (2026-12-21/22, nash, rule 15 as frozen)

Chain `R0s/kt-fair/chain.sh` at 81f9dc50, run root `nash:~/rang-data/outputs/20261221-tier1-K-fair/`,
started 20:35 SAST, CHAIN-DONE 03:49. Three timed runs in a row, each in one exclusive hold on node 1's
cores 5-35 (odd), memory preferred on node 1. All three are valid: rc 0, thread gate passed (2/2 argvs,
2/2 logs "1+1 workers, --dist-nthread 15", no "Cannot use TBB"), neighbour load 0.25-0.28 cores
mean, and the input check passed (the nine files equal amendment 14's input; only `HISTORY/table.f0`
differs, which is not compared). Receipts, `runs.json` and the post's JSON:
[R0s/kt-fair/](results/caracal-compare-430/R0s/kt-fair/).

**Runs (phase D, CARACal's selfcal worker; `measure.py`)**

| Run | Start (SAST) | Wall s | CPU core-s | Mean cores | Peak summed RSS | CubiCal cabs s | WSClean cabs s | Untimed steps s |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| r1 | 12-21 20:42 | 7,902 | 22,620 | 2.86 | 261.3 GB | 3,090 + 2,960 | 1,821 | 367 |
| r2 | 12-21 23:03 | 7,864 | 23,759 | 3.02 | 261.3 GB | 3,023 + 3,007 | 1,807 | 372 |
| r3 | 12-22 01:21 | 7,817 | 23,224 | 2.97 | 261.3 GB | 3,013 + 2,966 | 1,811 | 336 |
| **median [range]** | | **7,864 [7,817-7,902]** | **23,224** (6.45 CPU-h) | | **261.3 GB** | **6,030** | **1,811** | |

Untimed steps are stage, shape, phase C (258-262 s), snapshot and held-out flags. The sum of all
steps, the span of tier 1's 13,354 s, is 8,235 s median [8,153-8,268].

**Against amendment 14 (same cores and host, the evening before; ratio of medians, range as 15.5)**

| | Wall s, median [range] | K / arm |
| --- | --- | --- |
| K, CARACal + #1717, threaded | 7,864 [7,817-7,902] | |
| Q, WSClean 3.7 native + QuartiCal 0.2.7, tuned | 1,627 [1,616-1,627] | 4.83 [4.81-4.89] |
| snelkat 0.6.0 CI wheel (R-wheel) | 1,517 [1,513-1,518] | 5.18 [5.15-5.22] |
| snelkat, x86-64-v3 build (R-v3) | 1,506 [1,499-1,509] | 5.22 [5.18-5.27] |

The ranges do not overlap: threaded K is slower than Q and R on R0s. CPU: K 6.45 h, Q 2.11 h,
R 4.32 h. Peak summed RSS: K 261 GB, Q 88 GB, R 29 GB.

**Threads (15.4: "15 threads allowed, N cores used on average").** In the CubiCal cabs the busy cores
are 2.57-2.86 on average, 15.0 at the 95th percentile, and 12-14 % of the seconds use more than
8 cores. Each solve is about 4.8 min of reading, 40.5-41.6 min in the solver tile, about 1 min of
writing and 3-4 min of plots. The WSClean cabs (CARACal's `-j 16`, `-parallel-gridding 1`) average
3.7-3.9 cores. So 15 threads are granted and used in short bursts. CubiCal's serial parts set
its time, as amendment 11's tile test showed (1.56×).

**Against tier 1's as-shipped K (not like for like).** Tier 1 ran on cores 20-35 with chunking 120/1
and one thread, and took 13,354 s for all steps; here all steps take 8,235 s, 1.62× less. Its
CubiCal took about 11,000 s against 6,030 s here (1.8×). That factor mixes the threads with the
shipped chunking (one 225-integration tile here, two 120-integration tiles there) and with the
cores. A user of CARACal 1.2.2 as released gets the single-thread case: tier 1's 13,354 s is the
figure for that, measured on other cores.

**Memory.** Peak summed RSS 261.3 GB in every run. That sum counts CubiCal's 37 GB shared
arrays more than once. By the node counters (sum of the per-node peaks), the solver held about 300 GB of anonymous plus shared memory
in r1 (108 GB of it on node 0) and the same in r2 and r3 (133-150 GB on node 0). With
`--membind=1`, 258 GB, the run would not have fit. Between a third and a half of K's solver memory was
therefore remote. K's time includes that cost; Q (88 GB) and R (29 GB) were bound to node 1.

**Quality (amendment 12's rule, on r3; `kt/post.sh`, 18 min, 4.6 GB).** Threaded K equals K as
shipped within R0s's frozen bounds on all five measures:

| Measure | Kt / K | Bound | Kt / Q |
| --- | --- | --- | --- |
| Q1 (F) | 0.99993 | 0.1 % | 1.00011 |
| Q2 | 1.00028 | 1.5 % | 1.00380 |
| M1 | 0.99979 | 0.2 % | 0.99977 |
| PyBDSF | 1.00009 | 0.2 % | 1.00048 |
| image difference | 0.027σ | 0.10σ | 0.070σ |

Gains: raw f-slope parameters with equal masks (0 cells differ); delay up to 3.2e-3, gain up to
2.0e-3. By compare.py, Kt-K phase median 0.009°, max 0.13°, delay median 0.12 ps, max 1.0 ps;
Kt-Q phase median 0.39°, as K-Q. So threading and the shipped chunking change K's products only
at the level of rounding and MadMax. The time is a cost at an equal product.

**Reading.** On R0s, on the same 16 cores, CARACal with CubiCal threaded (PR #1717, TBB image,
chunking as shipped) takes 7,864 s for its selfcal worker: 4.8× tuned WSClean + QuartiCal and 5.2×
snelkat, with the same result as unthreaded CARACal. This is a cost figure for one field on one
host, not a novelty claim. Not measured: CARACal 1.2.2 as shipped on these cores (tier 1's figure
stands for that), and a bound-memory K (it does not fit one node).

Scratch removed after the post (exact paths): `20261221-tier1-K-fair/r3` (27 G) and
`post/score-Kt.ms`; rounds 1 and 2 by the chain; the smoke after its receipts. Kept on nash:
`receipts/`, `post/` JSON and logs, `chain.log`.

## Amendment 16 (2026-12-21, post hoc: after amendment 14's gate was read as missed; frozen before any run of it): arm Q's own scatter on R0s

Amendment 15, the threaded CARACal run, is on branch `caracal-430-k-threaded`. Amendment 14's gate
**stays missed whatever comes out here**, and no bound changes. The question is only how R's distance from Q
compares with Q's distance from itself. Code: [R0s/scatter/](results/caracal-compare-430/R0s/scatter/);
run root `nash:~/rang-data/outputs/20261221-q-scatter-430/`.

### 16.1 Why image 3 stopped above its threshold (existing logs only)

**An iteration limit: `-auto-mask-nmiter`, default 2.** WSClean's help: "Limit for the number of major iterations after having
reached the auto-mask threshold". No arm sets it. The log of the new image 3 ends with "Performed 2 major iterations after
reaching the auto-mask threshold. The stopping criterion is 2: not continuing deconvolution". `-nmiter` (default 12)
was not reached.

In `single` mode a major iteration cleans to the larger of the final threshold (0.5σ) and 0.1 of its starting peak
(`-mgain 0.9`). After the mask there are two of them, so the final threshold is reached only if the second starts from a
residual peak below ten times that threshold, about 342 µJy here.

| Q, image | Start of the second iteration after the mask | Cleaned to | Ended by |
| --- | --- | --- | --- |
| 1, 2026-12-16 / 12-21 | 389.9 / 378.3 µJy | 39.0 / 37.8 µJy | the limit, both |
| 2, 2026-12-16 / 12-21 | 266.9 / 265.7 µJy | 34.1 / 34.1 µJy | the threshold, both |
| 3, 2026-12-16 | 295.1 µJy, at pixel 940,2447 | 34.2 µJy | the threshold |
| 3, 2026-12-21 | 417.3 µJy, at the same pixel | 41.7 µJy | **the limit** |

So image 3's depth hangs on one residual peak on either side of 342 µJy. This corrects the result section above, which
named five major iterations as what stopped it. What moved the peak (build, `-parallel-gridding`, mask, or chance) is not known.

### 16.2 Runs

- **Q (s1-s3):** amendment 14's arm Q exactly: input, staging, page cache, SIFs, settings, node 1's 16 cores, exclusive
  hold, nice 19, the five steps. Images and logs are kept.
- **Q-conv (c1-c3):** the same with `-auto-mask-nmiter 12` on image 3 only (images 1 and 2 feed the solves
  and keep their settings), so that `-nmiter`'s own default 12 is
  the first limit left. It is timed too. It is post hoc, chosen after the miss, and replaces no arm of amendment 14.
- **Order:** s1 c1 s2 c2 s3 c3.
- **Image 3 alone, on r1-Q's calibrated data:** `iD` with r1-Q's argv (does the step repeat?), `iC` with the limit at 12.
  `iC` against r1-Q separates the clean depth from the calibration. It is scored with r1-Q's gains. Diagnostic, not timed as a result.
- **R is not rerun:** its images were byte-identical over six runs. Its scores are amendment 14's.
- `q-fair.sh` gained two optional switches for this (`-auto-mask-nmiter`, and `-temp-dir` for `iD` and `iC`); without them
  its argv is amendment 14's.
- The chain starts after amendment 15's chain has ended with CHAIN-DONE. Before any pair is read, its pair code must reproduce
  amendment 14's R-Q reading to 1e-9. A copy that could take the quota over 9,800 G is refused. One MS
  of this chain exists at a time; the chain deletes only those.
- An invalid run (neighbour load over 4 cores) stops the chain; it is kept on record and repeated.

### 16.3 Scores

`post.sh`'s Q scores for every run, as in 14.7: R0s's source list, K's catalogue and gain mask. Q1's cell mask is K's and
that run's own invalid gains; R's Q1 uses r1-Q's. R's Q1 came out equal to seven digits under the old and the new Q's mask, so the mask matters
little; it is not made common.

### 16.4 Pairs

The five measures, as |ratio − 1| (image difference: the level). **Primary:** R against s1, s2, s3, and s2-s1,
s3-s1, s3-s2. r1-Q is left out of the primary set, because it raised the question; it and the Q of 2026-12-16 (other build and
settings) are reported beside it. The same six pairs for Q-conv. Also `iC` and `iD` against r1-Q, `iC` against R, and c against s
round by round.

### 16.5 Names of the outcomes

Per measure, with D(R,Q) the three R-Q deviations and D(Q,Q) the three Q-Q ones; the first that holds:

| Name | Condition |
| --- | --- |
| not reproduced | every D(R,Q) inside R0s's frozen bound |
| within Q's scatter | median D(R,Q) ≤ largest D(Q,Q) |
| beyond Q's scatter | smallest D(R,Q) > largest D(Q,Q) |
| unclear | neither |

Overall, from the two missed measures (M1, Q1): both not reproduced: **"the miss did not recur"**, with
s1-s3 against r1-Q beside it; both within: **"the miss is no larger than Q's own scatter"**; both
beyond: **"the miss is larger than Q's own scatter"**; otherwise **"mixed"**, with each measure's name. The rule leans
towards "within": a Q-Q pair carries two runs' scatter, an R-Q pair one.

Also reported, gating nothing: how many of the R-Q and Q-Q pairs are inside R0s's frozen bounds; for each Q image
whether the limit or the threshold ended it; Q-conv's names by the same rule. If a Q-conv image 3 does not
reach its threshold, that is said and the arm is not called converged.

**Clean depth explains the M1 miss** is written only if `iC` reaches its threshold and R against `iC` is inside the
M1 bound (0.002). The same sentence for Q1 needs R against `iC` inside 0.001.

Times: medians and ranges of s and c, with amendment 14's Q beside s. R against Q-conv is a ratio over different
days and is labelled so.

**What three runs can show:** scatter that is there, not its full size. "Beyond" does not exclude a rarer Q outcome, and "within"
does not make R comparable.

## Result of amendment 16 (2026-12-22, nash; measured)

**The miss came from Q's CLEAN depth, not from R. Primary reading, as frozen: "mixed".** M1 is within Q's scatter
and Q1 is not reproduced. Amendment 14's gate stays missed. Of the three new Q runs, s1's image 3 stopped at
`-auto-mask-nmiter` 2 like r1-Q's did, and R against s1 misses M1 (1.00475). s2 and s3 reached the threshold, and R
is within all five bounds against both. **Q-conv: "the miss did not recur".** All three image 3s reached the threshold, and R is
within all five bounds against c1, c2 and c3. By 16.5, **clean depth explains both the M1 and the Q1 miss**: on r1-Q's own
calibrated data, `iC` (limit 12) reached its threshold, and R against `iC` gives M1 1.00035 and Q1 0.99942. `iD` repeats r1-Q's
image 3 to 0.005σ. The chain's pair code reproduced amendment 14's reading exactly before reading any pair.

| R against | Q1 | Q2 | M1 | PyBDSF | Image diff σ | Image 3 ended by | Missed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| r1-Q (amendment 14) | 0.99891 | 0.99798 | 1.00489 | 0.99973 | 0.0613 | limit | Q1, M1 |
| s1 | 0.99914 | 0.99825 | 1.00475 | 0.99975 | 0.0611 | limit | M1 |
| s2 | 0.99978 | 0.99962 | 1.00069 | 1.00007 | 0.0613 | threshold | – |
| s3 | 0.99995 | 0.99962 | 1.00048 | 1.00003 | 0.0611 | threshold | – |
| c1 | 0.99949 | 0.99920 | 1.00024 | 0.99992 | 0.0577 | threshold (6 major iterations) | – |
| c2 | 0.99939 | 0.99917 | 1.00039 | 1.00007 | 0.0597 | threshold (6) | – |
| c3 | 0.99985 | 0.99943 | 1.00047 | 1.00019 | 0.0604 | threshold (5) | – |
| iC (r1-Q's data, limit 12) | 0.99942 | 0.99905 | 1.00035 | 1.00003 | 0.0580 | threshold (6) | – |
| Q of 2026-12-16 | 0.99981 | 0.99931 | 1.00065 | 1.00009 | 0.0590 | threshold | – |
| Bound | 0.001 | 0.015 | 0.002 | 0.002 | 0.10 | | |

Q against Q, M1: s2/s1 1.00427, s3/s1 1.00429, s3/s2 0.99999 (one Q run against another misses M1 by the same bound
when only one of them hit the limit); c pairs 0.9999-1.0000, all five bounds met. Per-measure names (16.5), primary:
Q1, Q2, PyBDSF and image difference "not reproduced", M1 "within Q's scatter". Q-conv: all five "not reproduced". Receipts:
[R0s/scatter/receipts/](results/caracal-compare-430/R0s/scatter/receipts/) (`scatter.json`, every pair, each run's result,
provenance, steps and image-3 log).

### Cost (nash, node 1's 16 cores, exclusive, nice 19; Q and Q-conv 2026-12-22, R amendment 14's of 2026-12-21)

| Arm | Wall s, median [range] | CPU s, median [range] (CPU-h) | Peak RSS GB, median [range] |
| --- | --- | --- | --- |
| Q, s1-s3 | 1,608.3 [1,601.7-1,610.3] | 7,581 [7,575-7,603] (2.11) | 88.2 [87.8-94.1] |
| **Q-conv, c1-c3** | **1,636.3 [1,609.7-1,637.9]** | **7,829 [7,605-7,837] (2.17)** | **88.6 [87.9-95.1]** |
| Q, amendment 14 (r1-r3) | 1,626.7 [1,616.2-1,626.8] | 7,614 [7,602-7,619] (2.11) | 88.2 [87.5-88.3] |
| R, CI wheel | 1,516.8 [1,512.6-1,517.9] | 15,545 [15,511-15,545] (4.32) | 29.0 [28.9-29.6] |
| R, x86-64-v3 | 1,506.1 [1,498.9-1,508.8] | 15,485 [15,443-15,507] (4.30) | 28.4 [28.0-29.0] |

| Ratio of medians [min/max, max/min] | Wall | CPU | Peak RSS |
| --- | --- | --- | --- |
| Q-conv / R-wheel | **1.079 [1.061, 1.083]** | 0.504 | 3.06 |
| Q-conv / R-v3 | 1.086 [1.067, 1.093] | 0.506 | 3.12 |
| Q / R-wheel | 1.060 [1.055, 1.065] | 0.488 | 3.04 |
| Q / R-v3 | 1.068 [1.062, 1.074] | 0.490 | 3.10 |
| R-wheel / Q-conv | 0.927 | | |
| R-wheel / Q | 0.943 | | |

The wall ranges of R and of Q-conv do not overlap. The Q-conv image 3 that needed a sixth major iteration took
326 s against 286-288 s. c3 needed none and took as long as s. **The ratios to R cross two days** (R ran on 2026-12-21, the Q
arms on 2026-12-22, same host, mask and harness): amendment 14's Q was 1.1 % slower than today's s runs. Q-conv is post hoc
(chosen after the miss). R is not tuned; Q's settings come from amendment 14's search. One field, one host.
