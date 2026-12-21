# Roadmap: releases after v0.2.0

Restructured 2026-11-28 at the owner's request ("restructure the release plan, make clear goals per
release"). The plan approved on 2026-11-13 is kept below as history. Every item is an issue on
[gijzelaerr/rang-core](https://github.com/gijzelaerr/rang-core/issues), with one GitHub milestone per release.

## Rules

- **No pre-releases, no point releases, no fixed dates** (owner, 2026-11-11 and 2026-11-21). A release
  ships when its goal is met. What would take weeks more ships as a known limitation and moves to the
  next release.
- **One goal per release.** It is stated as the question it answers for users, with one "done when".
  An item that does not serve the goal is not on that release's milestone.
- **Every claim follows `AGENTS.md`:** a proposal note, a frozen tolerance, an oracle and a
  measurement. A null or failed result is recorded and can ship as a documented limit.
- **Research runs ahead of releases.** Measurements can run at any time on shared slots. A release
  only decides when their outcome ships.
- **Speed and quality first** (owner, 2026-12-09). Every step should become the fastest, most accurate,
  easiest to use and correct at its task. Every possible improvement is an issue on a release milestone,
  labelled `kind:` and `area:`; the backlog and its first wave are in
  [improvement-backlog.md](improvement-backlog.md). Idle hosts take first-wave items.

## Releases at a glance

| Release | Goal: the question it answers | Done when |
| --- | --- | --- |
| v0.2.0, v0.3.0, v0.4.0 | Parity; science grade on real data; deep learning | Released 2026-11-14, 2026-11-19, 2026-11-23 |
| **v0.5.0** | **Can I calibrate and image a MeerKAT UHF track with rang, and how does it compare with CARACal and CASA?** | The UHF gate (#11) is read on D and H |
| v0.6.0 | **Does rang handle all of MeerKAT: L, UHF and S band, wide fields, and time-domain products?** | S band is read; DD facets are measured on a real field; light curves pass their oracles; F8 is read |
| v0.7.0 | **Can I use rang instead of CARACal on my MeerKAT data, continuum and spectral line?** | A CARACal config runs through rang against CARACal as shipped (of record) and QuartiCal + Tricolour, from CARACal's target flags, with frozen tolerances; spectral-line gate L-1 is read; the UHF, S-band and gate-3c misses are fixed or attributed; #65 is read at tier 1; the improvement backlog's first wave is in (115 issues after the 2026-12-09 split) |
| v0.8.0 | **Is any part of rang better than the state of the art at matched cost?** | Every comparison has a measured outcome; winners ship behind an option, the rest are recorded null; the imaging speed items below are measured |
| MIT rewrite (own track, no release) | Every part of snelkat MIT-licensed | Every unit of #326 has landed under the rule in its section, then the switch #308 |
| v0.9.0 | **Polish: is rang the fastest, easiest and most correct tool at every step?** | The improvement issues moved off v0.7.0 on 2026-12-09 have each merged or been closed with a reason; cluster and MSv4 (#4, #5) measured |
| Later | Other telescopes and instruments | Each needs its own data, oracle and owner decision |

## v0.5.0: UHF (milestone v0.5.0)

**Goal.** A public MeerKAT UHF track goes through `rang-core run` end to end, with frozen tolerances
against CARACal and CASA. Owner, 2026-11-26: the release waits for the UHF gate result, and the owner
confirms before the tag and the PyPI upload.

**Must have:**

| Issue | Item | State, 2026-11-28 |
| --- | --- | --- |
| #11 | UHF gate on blocks D and H (research/uhf-gate.md) | D in self-calibration on nash; H after D; CARACal D arm, retry 3 running |

**Already on main for v0.5.0:**

| Issue | Item |
| --- | --- |
| #3 | Chunk tasks, multi-process on one node |
| #5 | MSv4 reading, weights included (M5) |
| #15 | Direction-dependent calibration, DD1-DD15, and the convention decision |
| #58, #60 | Flagging inside the solver; the K solve fallback |
| #48 | Noise-tracking weights for native data (opt-in) |
| #34 | Self-calibration within 8 GB; GeMClean respects the memory limit |
| #49, #50 | Self-calibration I/O, 4-16 % faster |
| — | Parallel model prediction: 2.8 h for D's model step on nash, against about 77 h projected before |

**Ships if ready before the gate result:**

- #7 gate 3c, the flux loss from channel averaging (running on glacier);
- the Galactic Centre tutorial with one RCW 41 mosaic.

**Moves to v0.6.0 as known limitations:** everything else on the milestone, listed in the v0.6.0 table.

## v0.6.0: all of MeerKAT (milestone v0.6.0)

**Goal.** rang covers MeerKAT's three bands, wide fields and time-domain products on native data, each
against its oracle.

| Issue | Item | Done when |
| --- | --- | --- |
| #18 | S band (research/sband-gate.md, frozen) | S0, S1 and the CARACal S arm read |
| #15 | Direction-dependent calibration: facets below half power, then a real field | **Met 2026-11-30** (DD16, research/dd16-real.md): at oracle level on ESO 137-006 |
| #9 | Light curves from residual snapshots | **Met 2026-11-29 under protocol 3** (research/ts-p1.md section 16); real-data control with a known variable moves to #62 |
| #62 | Stokes V light curves (TRON IV burst as a real-data control) | Frozen and read |
| #7 | Native data: gate 3c, if not met in v0.5.0 | Scatter within 1 % or a recorded limit |
| #57 | GeMClean crash on a 10.6 h track | Reproduced and fixed, or a recorded limit |
| #59 | MeerKAT known-RFI preset (LCP's bands) | Shipped, off by default |
| #49 | Self-calibration copy share on E2-N | Measured on nash |
| #61 | A compact UHF beam model | Owner decision on the CC BY-NC licence of derived products, then measured |
| #64, #1 | F8 flagger (Landman) | Held-out data read once; ships only if it passes |

## v0.7.0: instead of CARACal (milestone v0.7.0)

Reframed by the owner on 2026-12-09 (was "scale and formats"). Spectral line is in scope from the same
date, reversing 2026-11-12 ([spectral-line-scope.md](spectral-line-scope.md)). Split the same day
(owner decisions 2026-12-09, below): the milestone keeps only what the goal needs; 192 issues moved to
v0.9.0 (log `outputs/improvements/split.tsv`, ignored).

**Goal.** A MeerKAT user replaces CARACal with rang for continuum and spectral-line work on their own data.

**Done when:**
- a CARACal configuration runs through rang (config import, field roles from intents) and is compared
  with **CARACal as shipped** (CARACal 1.2.2, CubiCal + AOFlagger; comparator of record) and with
  **QuartiCal + Tricolour** (reported beside it), gated on both, with frozen tolerances
  (`research/cubical-oracle.md` section 9, branch `cubical-oracle`). Both sides start from CARACal's
  own target flags; flagging is compared separately (#187). The run has no issue of its own yet;
- spectral-line gate L-1 (#192) is read against the CASA 6.7.6 + WSClean 3.7 chain; CARACal's line
  arm is read, not gated;
- the UHF (#11), S-band (#18) and gate-3c (#408, #409; #7 closed) misses are fixed or attributed;
- #65 is read at tier 1 (#65 stays on the v0.8.0 milestone, which the owner kept as it is);
- the first wave of [improvement-backlog.md](improvement-backlog.md) has merged.

**Kept issues (115; 99 without the MIT units):**

| Group | Issues |
| --- | --- |
| Gates and misses (7) | #11 UHF, #18 S band, #408 and #409 gate 3c, #100 UHF 3b K, #109 UHF 3b B combine, #57 long-track crash |
| Survey top 10, items 1-8 and 10 (9) | #363 split, #353 CARACal config import, #394 qa, #168 pbcor and mosaic, #395 SDP solutions, #262 MVF ingest, #97 polcal, #187 AOFlagger `firstpass_QUV`, #342 inspect plots and report |
| Spectral line (17) | #192 gate L-1, #194, #196, #198, #200, #202, #204, #206, #208, #210, #212, #214, #216, #218; labelled: #135, #166, #171 (#168 above) |
| Backlog first wave (24) | #367, #390, #423, #312, #173, #146, #251, #289, #78, #79, #80, #85, #82, #414, #131, #412, #130, #421, #272, #274, #323, #322, #213, #92 (row 19, #408, is under gates) |
| Bugs (20) | #101, #105, #164, #193, #217, #280, #329, #333, #340, #344, #368, #373, #379, #381, #382, #386, #387, #389, #402, #410 |
| What the CARACal default run hits (15) | #95 UHF flux models, #96 auto refant, #126 selfcal solve keys, #127 breizorro mask in round 1, #182 UHF RFI preset, #183 S-band mask, #184 target flag pass, #185 S-band Tricolour cells, #197 CARACal strategies, #199 strategy per field role, #201 flagdata pre-steps, #205 flagversions, #399 calibrators flagged before averaging, #163 FITS headers, #407 release timings |
| Day one for a CARACal user (7) | #324, #327, #328 config check; #388 refusals before writing; #316 pip quickstart; #362 default stages without selfcal; #341 band in the scope warning |
| MIT S/M units that touch v0.7.0 work (16) | M3 #257, M6 #263, M8 #267, M9 #269, M10 #271, M11 #273, M12 #275, M13 #277, M15 #281, M16 #283, M17 #285, M18 #287, M21 #292, M22 #294, M26 #302, M27 #304 ([mit-rewrite-plan.md](mit-rewrite-plan.md) section 9) |

"What the CARACal default run hits" means a step of CARACal's shipped `meerkat-continuum-defaults.yml`
(transform, prep, flag, crosscal, flag target, selfcal) or the gate's measurement needs it. An MIT unit
"touches v0.7.0 work" when a kept issue edits one of its files (the clean-room rule allows only bug fixes
in a file under rewrite) or a kept unit depends on it (M11 after M9 after M6; M13, M15-M17 after M12).

## v0.9.0: polish (milestone v0.9.0)

Created by the owner on 2026-12-09 with the split of v0.7.0.

**Goal.** "Polish: is rang the fastest, easiest and most correct tool at every step?" Every step, method
and algorithm becomes the fastest, most accurate, easiest to use and correct at its task.

**Done when:** each issue on the milestone has merged on ordinary checks (`AGENTS.md`, Claims) or been
closed with a recorded reason; a claim of better results goes to v0.8.0 instead.

**Contents (192 issues, moved from v0.7.0):**
- the improvement backlog's entries v0.7.0 does not need: 177, by area in
  [improvement-backlog.md](improvement-backlog.md) (Release column);
- the cluster and MSv4 secondaries #4 (multi-node executor), #5 (MSv4 stores), #8 (open CASA tasks,
  tfcrop) and #27 (agent benchmark), with #32 (joined-IQUV memory), #62 (Stokes V light curves) and
  #70 (Stimela Ninja recipe);
- MIT S/M units that touch no v0.7.0 work: M5 #261 (w-stacking, to drop), M14 #279, M19 #288, M20 #290,
  M23 #296 (lsm.html writer and Crystalball/DDFacet/killMS readers to drop), M24 #298, M25 #300 (EIDOS
  control, to drop), M28 #306 (oracle tools, not rewritten).

Order within v0.9.0: the first wave's profiles (#173, #146, #312, on v0.7.0) rank the speed entries;
#242 (reader LRU) is the first v0.9.0 item the backlog names after the wave.

## v0.8.0: beyond the state of the art (milestone v0.8.0)

**Goal.** A measured answer, at matched cost, to whether any part of rang beats WSClean, QuartiCal or
CARACal. Nothing is promised.

| Issue | Item | Done when |
| --- | --- | --- |
| #65 | Self-calibration against CARACal (QuartiCal plus WSClean): wall time and memory at matched quality | Read once, frozen first (tier 1 is part of v0.7.0's done-when) |
| #24 | CLEAN against regularised and learned imagers on MeerKAT truth skies | Measured |
| #20 | Method proposals from the literature digest | Each measured, or declined by the owner |
| #396 | DD in the pipeline against DDFacet + killMS and QuartiCal + WSClean facets (survey item 9) | Read once, frozen first |
| #44, #45, #46 | Learned stages: screenings, the learned selfcal loop, retraining for agents (#46 needs a passed stage, so it waits on F8) | Each measured or recorded null |
| #605 | The rows of the CARACal comparison that v0.7.0 shipped without | Each row read under its frozen rule, or recorded as not possible |
| #133, #134, #411 | Imaging speed: CPU time per image, scaling above 16 threads, faster FFTs | Each merged with a timing on nash, or recorded null |
| #155 | Multiscale CLEAN: cost of finding the maxima | The same |
| #157, #32 | Imaging memory: joined-channel Stokes I, joined IQUV | Peak memory measured against WSClean |
| #406 | Nightly dev fixtures on main, with the v0.7.0 tag as the reference | A history exists and a regression is reported |

Changed 2026-12-21: #133, #134, #411, #155, #157, #32 and #406 came from v0.9.0; #479 closed (measured null
after #552: the shipped wheel is within 1 % of an AVX2 build on nash); the MIT units left for a track of their own (next section).

**Hosts** (2026-12-21): nash's exclusive hold is for timings, one window per merge batch. Correctness runs
(the untimed rows of #605, the gates of the MIT units) go to glacier where the data fits.

**Weekly batch run** (2026-12-21, reversible): the set is the ESO 137-006 L-band entry only; the full UHF
entry is left out because it takes about 50 h per chain. See [batch-run.md](batch-run.md) section 9.

## MIT rewrite (milestone MIT rewrite)

Owner, 2026-12-21: the rewrite is a track of its own and holds up no release. #326 and its 29 issues, the
switch #308 included, moved there from v0.8.0 and v0.9.0.

**Rule for landing a unit** (owner, 2026-12-21; keeps the plan's tolerances of 2026-12-09 and adds to them):

- its output is bit-equal with the current code wherever that is possible;
- where it is not, a written tolerance well below the image noise, with the cause of the difference shown
  (for example another summation order). An unexplained difference does not land;
- the table writer's files read back exactly;
- it is no slower on nash.

Bit-equality is not demanded everywhere because a clean rewrite sums in its own order: matching the last bit would
mean copying the old code's structure, which the clean-room protocol exists to avoid.

Order: [mit-rewrite-plan.md](mit-rewrite-plan.md) section 6. The switch #308 comes after the last unit, which
settles the open point of 2026-12-09.

## Later: other telescopes (milestone Later)

| Issue | Item | Note |
| --- | --- | --- |
| #16 | LOFAR: DI ionospheric solve against DP3 DDECal | [v7-lofar-scope.md](v7-lofar-scope.md) |
| #17 | VLBI: fringe fitting against CASA `fringefit` and AIPS FRING | [v6-vlbi-scope.md](v6-vlbi-scope.md) |
| #19 | Beamformed time series: dedispersion, single pulse, folding | [bf-timeseries-scope.md](bf-timeseries-scope.md) (scope, 2026-12-05); [v1-timeseries-scope.md](v1-timeseries-scope.md) |

The rule stays: don't generalise beyond MeerKAT until a second telescope's data and oracle are in hand.

## Why this order

1. **Finish MeerKAT before scaling it.** v0.5.0 and v0.6.0 close the bands, the wide-field calibration
   and the time-domain products that MeerKAT users ask for. The testers' requests (#57, #59) belong here.
2. **Replace CARACal next** (owner, 2026-12-09). A user switches when their CARACal configuration runs
   through rang with known differences, faster and with better diagnostics. Polish beyond that goal,
   the cluster path and native MSv4 moved to v0.9.0 with the split of 2026-12-09.
3. **Claims last, measured early.** The record so far (gain-TV flagging, pointing, the learned flagger
   F2-F7) is that promising ideas were null. v0.8.0's comparisons can start earlier on shared slots;
   only measured winners ship.

## History: the plan of 2026-11-13

Kept for the record. Its v0.5.0 and v0.6.0 sections are replaced by the sections above.

#### v0.2.0: parity (tracking issue #2), released 2026-11-14

The owner released 0.2.0 with the finish line met in part (finish-plan.md, decision 25).
- The known limitations are in `CHANGELOG.md` under 0.2.0.
- What was not finished moves to v0.3.0, in the first rows of its table.

#### v0.3.0: science grade on real data

| Issue | Item | Size | Depends on |
| --- | --- | --- | --- |
| #2 | From v0.2.0: E2-B's misses diagnosed and fixed, or kept as stated limits (Gpol, the K G B composites, CASA applycal, 3c, 1830−211 χ, transfer χ, leakage) | M | the diagnosis note `e2b-misses.md` |
| #2 | From v0.2.0: E2-A scored; E3 against CARACal (timed); the E5 review | M (host time) | — |
| #7 | Native MeerKAT data (E2-N), frozen E2 protocol unseen | M (fetch + one E2 run) | the data source (owner) |
| #14 | Absolute polarisation angle χ | M | chi-offset's result |
| #6 | Self-calibration beyond model absorption: arms 1-2 (rounds and intervals, phase-only first round) | M | — |
| #22 | GeMClean: join polarisations on the squared sum | S | upstream check (WSClean !1068, radler !238) |
| #23 | Multiscale flux miss on compact sources (DF5-O A1) | S to measure, M to fix | — |
| #13 | The imaging floor, 40-60 × thermal: attribute or reject each cause | M | — |
| #8 | Open CASA tasks: tfcrop parity, FLAG_ROW on a fresh split, the next tasks | M | V8b merged |
| #10 | Trained flagger F4 (calibrators; targets need a label decision) | M | owner: target labels |
| #27 | Agentic tooling, piece 1: an MCP server over rang-core | S | — |

**Done when:**

- #7 has run, and v0.2.0's "native data not tested" is gone or replaced by measured limits.
- χ is gated or stated as a limit.
- #6, #22, #23 and #13 each end in a recorded outcome (fixed, or a documented limit).
- tfcrop is at parity or still refused.
- An agent can run the chain through MCP.

#### v0.3.1: carry-overs from v0.3.0 (released 2026-11-19)

**Cancelled on the owner's word, 2026-11-19: there is no v0.3.1.** The GitHub milestone is deleted; #7 and
#34 are on the v0.4.0 milestone, F5 is #40 there. The table is kept as the resume state of the stopped
runs; none of them is scheduled, and restarting one is an owner decision.

Stopped at the 0.3.0 tag on the owner's word (2026-11-19, "focus on 0.3.0, move the long runs to 0.3.1").
Nothing was scored from the stopped runs.

| Issue | Item | State at the stop | Resume |
| --- | --- | --- | --- |
| #7 | E3-A: CARACal against rang on E2-A, timed (branch `e3-caracal`) | rang's timed pass stopped in its image stage after 9.7 h exclusive on nash (pinned to 16 cores: flag 5,340 s, calibrate 16,898 s, apply 2,152 s, about 3.8 × the 15-16 Nov full-host rerun); CARACal's timed pass never started; partial MS deleted | rerun both timed passes from the start in one night window; decide first whether pinning to 16 cores is the matched-cost setting |
| #7 | E2-N follow-up: CASA with the flag-state split (branch `e2n-followup`, `2e512d81`) | K flags 0 of 62 in the seen rerun; the K-downstream CASA steps were queued, not run | rerun from the start: `~/rang-data/outputs/e2n-followup-20261118` (201 GB) was found absent on nash on 2026-11-19, so `fu_launch.sh` cannot resume; then `fu_kcompare.py`, `fu_compare.py`, section 2.2 |
| — | e2a-kzero: `calibrate.k_zero_start` as default | arm 3B done; zs and zsd stopped in self-calibration round 2; off after flag and calibrate | rerun zs and zsd from the start: `~/rang-data/outputs/e2a-kzero-20261117` (1.8 TB) was found absent on nash on 2026-11-19; score; owner decides the default |
| #40 | F5 flagger (Landman's review) | moved to v0.4.0 on the owner's word, 2026-11-19 (first task of [dl-plan.md](dl-plan.md)) | there |
| — | The flag-state split in E2-A's and E2-B's 3b oracle scripts | not started | as in `research/e2n-followup.md` |
| #34 | GeMClean's 9.3 GiB peak above the 8 GiB default | open | — |

#### v0.4.0: deep learning

Owner, 2026-11-19: "I want 0.4.0 to be focussed on deep learning"; and on the Scale items: "Move #3, #4, #5
to v0.5.0 [...] #4 sounds potentially useful for 0.4.0 though, so include that there." The plan, its tasks
(DL0-DL6, Landman's F5 first) and its "done when" are in [dl-plan.md](dl-plan.md); its remaining owner
decisions are open. #3 and #5 moved to v0.5.0; #4 stays here, to run the training-data factory's teacher
jobs over many observations. #12 and #28 are closed (measured). Issues: #37-#46 (DL0-DL6), with #1, #4 and #24 (from v0.6.0); joint
gain-and-image solving is a maybe, re-evaluated at #45. The table below is the Scale table as
approved on 2026-11-13, kept for the record.

| Issue | Item | Size | Depends on |
| --- | --- | --- | --- |
| #3 | Multi-node stage 1: chunk task API, multi-process on one node | M | — |
| #5 | MSv4 / xarray-ms interoperability (stage 3 of the scoping note) | L | #3's ChunkSpec |
| #4 | Multi-node stage 2: a multi-node executor (Slurm/PBS job arrays or Dask, chosen by a short comparison; Simon Perkins, 2026-11-13: Dask's maintenance and task-scaling limits) | L | #3 |
| #12 | GPU gridding in GeMClean, CPU path the reference | L | — |
| #28 | Close-to-threshold stop rule (fewer major cycles at the same false flux) | M | — |

**Done when:**

- Outputs are bit-identical across executors.
- Strong scaling over 1-8 nodes is measured against QuartiCal and `wsclean-mp` at matched accuracy.
- Data round-trips through MSv4 against xradio and xarray-ms.
- GPU images are within tolerance of the CPU path.

Scoping note: [multi-node-scope.md](multi-node-scope.md).

#### v0.5.0: scale, and more of MeerKAT

| Issue | Item | Size | Depends on |
| --- | --- | --- | --- |
| #3 | Multi-node stage 1: chunk task API, multi-process on one node (from v0.4.0, 2026-11-19) | M | — |
| #5 | MSv4 / xarray-ms interoperability (from v0.4.0, 2026-11-19) | L | #3's ChunkSpec |
| #11 | UHF band | M | UHF data |
| #18 | S band | M | #11's pattern |
| #9 | Time series P1: residual snapshot light curves, then dynamic spectra | M | owner approves P1 |
| #15 | Direction-dependent calibration and facets, first piece | L | a scoping note; #4 helps |
| #57 | GeMClean segfault on long tracks (3.6e9 visibilities), first of the testers' list | S-M | — |
| #58 | Flagging inside the solver (QuartiCal-style MAD flags per solve) with a mild raw strategy | M | #51 |
| #48 | Weights that track the noise: empirical weights from the residuals | M | — |
| #59 | MeerKAT known-RFI preset (LCP's bands) | S | — |
| #60 | K solve fallback when the baseline to the reference antenna is flagged | S-M | — |

**Done when:**

- Each band passes CARACal's strategy and CASA on a public track, with tolerances frozen first.
- P1 is within tolerance of WSClean `-intervals-out` and an exact DFT.
- The first DD piece has been measured against its oracle.

#### v0.6.0: beyond the state of the art

| Issue | Item | Size | Depends on |
| --- | --- | --- | --- |
| #24 | Gap between CLEAN and RML/learned imagers (step 1 is a comparison and can run early) | M, then L | — |
| #6 | Self-calibration arm 3: gains and image as one regularised problem | L | #6 arms 1-2, #24's outcome |
| #20 | Digest proposals: RFI mixture inside the gain solve, sidereal averaging, provenance checks | M each | owner approval per proposal |
| #27 | Agentic tooling, piece 2: an agent benchmark from the frozen gates | M | #27 piece 1 |

**Done when:**

- Each proposal has a measured outcome against the state of the art at matched cost.
- What wins ships behind an option.
- What does not win is recorded as null.

This is the release where a novelty claim can be made. Nothing is promised.

#### Later: other telescopes

| Issue | Item | Note |
| --- | --- | --- |
| #16 | LOFAR: DI ionospheric solve against DP3 DDECal | [v7-lofar-scope.md](v7-lofar-scope.md) |
| #17 | VLBI: fringe fitting against CASA `fringefit` and AIPS FRING | [v6-vlbi-scope.md](v6-vlbi-scope.md) |
| #19 | Beamformed time series: dedispersion, single pulse, folding | [bf-timeseries-scope.md](bf-timeseries-scope.md) (scope, 2026-12-05); [v1-timeseries-scope.md](v1-timeseries-scope.md) |

The rule stays: don't generalise beyond MeerKAT until a second telescope's data
and oracle are in hand.

#### Why this order (2026-11-13)

1. **Trust before speed.** v0.2.0's own records list the known misses: native data untested, χ not claimed, selfcal model absorption, the polarisation join, the multiscale flux miss and the floor. A user hits those before they hit the limits of one node.
2. **Scale before breadth.** UHF, S band and DD calibration multiply data volume, and DD calibration needs the cluster path. The multi-node and MSv4 work (Simon Perkins' question) also opens collaboration with the RATT tools.
3. **Methods last, measured early.** The record (gain-TV flagging, pointing, F2, F3) is that promising ideas were null, so v0.6.0's comparisons start on shared slots long before it, and only measured winners ship.
4. **Other telescopes after MeerKAT is complete.** Each needs its own data, oracle and owner decision.

#### Sizes

- **S:** a day or two of agent time.
- **M:** under a week.
- **L:** weeks.

These are estimates, not measurements. The weekly API limit and the shared host bound the pace.

#### Notes and links

- Opportunities filed on 2026-11-13 by another session at the owner's request: #22, #23, #24, #27, #28, plus plans as comments on #6, #9, #10 and #13 ([opportunities-2026-11-13.md](opportunities-2026-11-13.md)). Its #21, #25 and #26 were closed as duplicates.
- Issue #1 is the F2 flagger discussion with Landman. F4's target labels are an open owner decision, with three options:
  - a target-calibrated threshold for `s`;
  - labels without `s`;
  - Landman's expert labels.


## Owner decisions (2026-11-13)

The owner approved the plan as a whole ("i approve all of it"). The three items
left open are resolved by the coordinator's choice under that approval:

1. **#7, native data:**
   - Source: the SARAO archive through katdal (MVF), an L-band block with 1934−638 and 3C 286 or 3C 138 (for example from MIGHTEE-pol).
   - Data goes to `D:
ang`.
   - **Owner action:** register at the archive and provide the per-user token. Until then #7 waits.
2. **#9, time series:** P1 (residual snapshot light curves) is the first product, and P2 (dynamic spectra) follows.
3. **#10, F4's target labels:**
   - Primary arm: a threshold for `s` calibrated on target fields.
   - Second arm, pre-registered with it: labels without `s`.
   - Landman's expert labels are asked for as an independent held-out check, not as a dependency.

## Owner decisions (2026-11-23, v0.5.0)

- F7's R3 stays as frozen (against Tricolour). The calibrator model passes only if the extra LUNO training data brings LUNO MAIN_7 to R3 <= 1.5; otherwise calibrators are F, and a targets-only stage may ship.
- #11 UHF: the owner fetches the SARAO archive links for public UHF tracks.
- #9 P1 (residual snapshot light curves) approved for v0.5.0.
- #15's first direction-dependent piece: faceted imaging with per-facet gain solutions.
- 2026-11-25: the testers' list for 0.5.0 (Killick for Oleg Smirnov, after RCW57 and rho Oph), worst first: #57, #58, #48, #59, #60. All five join v0.5.0.

## Owner decisions (2026-12-09)

Verbatim: "Yes split v0.7.0, adopt CARACal flags, follow your recommendations".

1. **Split v0.7.0.** v0.7.0 keeps only what "Can I use rang instead of CARACal on my MeerKAT data,
   continuum and spectral line?" needs, plus the backlog's first wave of 25: the CARACal-replacement run
   and its gates, the UHF/S-band/gate-3c misses, #65 tier 1, the survey's top-10 items, the
   spectral-line parity issues, the configuration and usability items a CARACal user hits on day one,
   and bugs. Everything else moved to the new milestone **v0.9.0**, "Polish: is rang the fastest,
   easiest and most correct tool at every step?" The cluster and MSv4 secondaries (#4, #5, #27, #8) went
   to v0.9.0. MIT: the CARACal goal first, the MIT L units in parallel at lower priority; S/M units that
   touch no v0.7.0 work moved to v0.9.0; the four L units and the switch stay on v0.8.0. v0.8.0
   otherwise unchanged. Result: v0.7.0 115 open (99 plus 16 MIT units), v0.9.0 192.
2. **CARACal comparison.** The gated v0.7.0 comparison adopts CARACal's own target flags (both sides
   start from the same flags); flagging is compared separately. CARACal as shipped (CubiCal +
   AOFlagger) is the comparator of record, QuartiCal + Tricolour is reported beside it, and the gate is
   read on both (`research/cubical-oracle.md` section 9).
3. **Spectral line** ([spectral-line-scope.md](spectral-line-scope.md) section 8). D2: clean-room
   smooth+clip masking in Rust, SoFiA-2 kept as catalogue tool and oracle. D3: gate on the modern CASA
   6.7.6 + WSClean 3.7 chain; the CARACal-as-shipped arm is read, not gated. D5: MIGHTEE DR1 cubes are
   oracle-only, not in the repository. D1: the coordinator asks the owner before any SARAO archive
   request.
4. **MIT** ([mit-rewrite-plan.md](mit-rewrite-plan.md) section 9). Rewrite only the derived pieces and
   the rule-bearing functions, not all 68 files. Written tables are accepted on exact read-back by
   casacore and CASA where byte identity is impossible. The training-data caveat is stated, and a
   licensing expert's review is wanted before the first L unit and before the switch; the coordinator
   asks the owner before contacting anyone. End state: MIT, keeping the BSD and SunPro notices. The
   items of the plan's decision 4 are dropped rather than rewritten.

## For the coordinator

- One milestone per release on GitHub.
- New roadmap items (goals, gates, scope) join a release only on the owner's word, or go to "Later" with the label `roadmap`. Improvements (speed, quality, usability, correctness) are filed on the milestone their kind fits, as the rule "Speed and quality first" says (owner, 2026-12-09).
- **Agent-heavy and CPU-heavy work are split** (owner, 2026-11-13: "a lot of AI heavy work we can already do while waiting on CPU and GPU").
  - Agent-heavy work on later releases may proceed now on branches: design, proposal notes frozen before code, implementation, and unit tests on the public fixture.
  - Its CPU and GPU runs (measurements, timing, campaigns) queue in `tools/heavy_lock.py` at normal priority. v0.2.0's critical path keeps `--priority critical` and the timed exclusive holds.
  - Lifted 2026-11-14 with the 0.2.0 release: branches that change what E2, E3 or E5 measure merge on a full check; the E2 and E3 runs that follow are rerun on the merged code.
  - Notes, docs and code that the chain does not call can merge earlier.
