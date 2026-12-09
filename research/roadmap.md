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
| v0.7.0 | **Can I use rang instead of CARACal on my MeerKAT data, continuum and spectral line?** | A CARACal config runs through rang against CARACal as shipped, with frozen tolerances; the UHF, S-band and gate-3c misses are fixed or attributed; #65 is read at tier 1; the improvement backlog's first wave is in |
| v0.8.0 | **Is any part of rang better than the state of the art at matched cost?** | Every comparison has a measured outcome; winners ship behind an option, the rest are recorded null |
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

Reframed by the owner on 2026-12-09 (was "scale and formats"; the cluster and MSv4 items stay as
secondary). Spectral line is in scope from the same date, reversing 2026-11-12
([spectral-line-scope.md](spectral-line-scope.md), written separately; its issues are filed from there).

**Goal.** A MeerKAT user replaces CARACal with rang for continuum and spectral-line work on their own data.

**Done when:**
- a CARACal configuration runs through rang (config import, field roles from intents) and is compared
  with CARACal as shipped (CubiCal + AOFlagger) and with the QuartiCal stand-in of C1 and #65, with
  frozen tolerances (comparator pending the owner's confirmation; [improvement-backlog.md](improvement-backlog.md));
- the UHF (#11), S-band (#18) and gate-3c (#7) misses are fixed or attributed;
- #65 is read at tier 1;
- the first wave of [improvement-backlog.md](improvement-backlog.md) (speed, quality, usability,
  correctness) has merged.

**Primary** (the MeerKAT ecosystem survey's top 10, `research/meerkat-absorb-survey.md` on branch
`meerkat-survey`, items 1-8 and 10):

| Item | Done when |
| --- | --- |
| #363 `rang-core split` (CARACal `transform`) | equals CASA `mstransform` 6.7.6: FLAG exact, DATA and WEIGHT_SPECTRUM within a frozen tolerance |
| #353 CARACal config import, field roles from intents | every key of the four shipped MeerKAT configs mapped or refused by name; roles equal `categorize_fields` |
| #394 `rang-core qa` (astrometry and flux against RACS, NVSS, SUMSS) | equals aimfast + PyBDSF within a frozen tolerance |
| #168 `pbcor` and `mosaic` commands | equal MosaicQueen 2.0.2 within 1e-5 relative, `pbcor` equals oxkat's |
| #395 SDP calibration solutions (`sdp.cal`) | applied DATA equals katdal `applycal` within 1e-6 |
| #262 MVF to MSv2/MSv4 without casacore | byte-identical to `mvftoms.py` 0.24, also on Windows |
| #97 polcal `Dflls`, `Xfparang+QU`, `polfromgain` | C6's classes against CASA 6.7.6 |
| #187 AOFlagger `firstpass_QUV` | FLAG agreement at a frozen tolerance, or a recorded null |
| #342 `inspect` plots in the run report | every default CARACal `inspect` plot has a rang equivalent |
| Spectral line | as [spectral-line-scope.md](spectral-line-scope.md) decides |
| #11, #18, #7 | misses fixed or attributed |
| #65 | read at tier 1 |
| Backlog first wave | merged ([improvement-backlog.md](improvement-backlog.md)) |

**Secondary** (kept from the earlier v0.7.0):

| Issue | Item | Done when |
| --- | --- | --- |
| #4 | Multi-node executor on a real site, with scaling | Output identical to one node; strong scaling over 1-8 nodes measured against QuartiCal and `wsclean-mp` |
| #5 | MSv4 stores; the Rust zarrs reader if it pays | Each stage identical to the MSv2 path, with its own gate |
| #8 | Open CASA tasks: tfcrop parity, the rang.tasks layer | Parity with CASA, or still refused |
| #27 | Agentic tooling, piece 2: an agent benchmark from the frozen gates | The benchmark runs in CI or on a schedule |

## v0.8.0: beyond the state of the art (milestone v0.8.0)

**Goal.** A measured answer, at matched cost, to whether any part of rang beats WSClean, QuartiCal or
CARACal. Nothing is promised.

| Issue | Item | Done when |
| --- | --- | --- |
| #65 | Self-calibration against CARACal (QuartiCal plus WSClean): wall time and memory at matched quality | Read once, frozen first |
| #24 | CLEAN against regularised and learned imagers on MeerKAT truth skies | Measured |
| #20 | Method proposals from the literature digest | Each measured, or declined by the owner |
| #396 | DD in the pipeline against DDFacet + killMS and QuartiCal + WSClean facets (survey item 9) | Read once, frozen first |
| #44, #45, #46 | Learned stages: screenings, the learned selfcal loop, retraining for agents (#46 needs a passed stage, so it waits on F8) | Each measured or recorded null |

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
   through rang with known differences, faster and with better diagnostics. The cluster path and native
   MSv4 follow as secondary items, since S band and DD calibration multiply data volume.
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

## For the coordinator

- One milestone per release on GitHub.
- New roadmap items (goals, gates, scope) join a release only on the owner's word, or go to "Later" with the label `roadmap`. Improvements (speed, quality, usability, correctness) are filed on the milestone their kind fits, as the rule "Speed and quality first" says (owner, 2026-12-09).
- **Agent-heavy and CPU-heavy work are split** (owner, 2026-11-13: "a lot of AI heavy work we can already do while waiting on CPU and GPU").
  - Agent-heavy work on later releases may proceed now on branches: design, proposal notes frozen before code, implementation, and unit tests on the public fixture.
  - Its CPU and GPU runs (measurements, timing, campaigns) queue in `tools/heavy_lock.py` at normal priority. v0.2.0's critical path keeps `--priority critical` and the timed exclusive holds.
  - Lifted 2026-11-14 with the 0.2.0 release: branches that change what E2, E3 or E5 measure merge on a full check; the E2 and E3 runs that follow are rerun on the merged code.
  - Notes, docs and code that the chain does not call can merge earlier.
