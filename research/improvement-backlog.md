# Improvement backlog (2026-12-09)

Owner, 2026-12-09: "Emphasise how important speed and quality improvements are. Make issues for all
improvements possible for each release, each step, each method, each algorithm. This needs to be the
highest quality, fastest, easiest to use and correct piece of radio astronomy software. Make
everything great, work toward perfection. Make the planning complete."

Status: **proposed.** Every row is an open issue; nothing here is built or measured unless the issue
says so. Expected gains are the inventories' estimates; a measured number names its note.

## How it is organised

- **Source.** Nine area inventories (calibration, selfcal, imaging, flagging, time series, I/O,
  infrastructure, usability, correctness; 306 entries, brief in `outputs/improvements/BRIEF.md`, ignored)
  and the ranked top 10 of the MeerKAT ecosystem survey (`research/meerkat-absorb-survey.md`, branch
  `meerkat-survey`). 34 duplicates were merged into their survivor with all evidence kept (table below);
  nothing else was dropped. 282 issues filed from them, plus 17 from a review by Antigravity (below):
  299 in all, #78-#424 (other sessions filed in the same range).
- **Labels.** One `kind:` (speed, quality, usability, correctness) and one `area:` per issue, plus `bug`
  where current behaviour breaks a stated contract (26 issues).
- **Milestones.** As filed: v0.7.0 engineering (speed, correctness, usability, parity ports) that merges
  on ordinary checks (`AGENTS.md`, Claims); v0.8.0 needs a comparison claim against the state of the art
  (proposal note, frozen tolerance, oracle); Later is blocked on scope, data or an owner decision.
  **Split 2026-12-09 (owner):** v0.7.0 keeps what the CARACal replacement needs (the first wave, the
  survey items, the UHF/S-band/3c misses, bugs, day-one configuration items); the rest moved to
  **v0.9.0** ("Polish: is rang the fastest, easiest and most correct tool at every step?"). The Release
  column below is after the split; the log is `outputs/improvements/split.tsv` (ignored).
- **Review.** Antigravity (another local agent) reviewed the backlog on 2026-12-09
  (`outputs/agent-mail/from-antigravity.md`): its 17 proposals are filed with credit, its file:line
  claims were checked briefly; its critiques of six items are below.
- **Body.** Each issue carries the entry's evidence, proposal, expected gain, validation, state of the
  art, effort (S under a day, M days, L weeks), release and dependencies as issue numbers.
- **Rule.** A new improvement found during work becomes an issue with the same labels, not a note
  line (`AGENTS.md`, Speed and quality first).

Issues by kind and milestone, after the split of 2026-12-09 (as filed: v0.7.0 259, v0.8.0 22, Later 18):

| Kind | v0.7.0 | v0.9.0 | v0.8.0 | Later | Total |
| --- | --- | --- | --- | --- | --- |
| speed | 13 | 53 | 2 | 6 | 74 |
| quality | 9 | 9 | 18 | 5 | 41 |
| usability | 32 | 78 | 0 | 5 | 115 |
| correctness | 28 | 37 | 2 | 2 | 69 |
| **all** | 82 | 177 | 22 | 18 | 299 |

Issues by area and kind:

| Area | speed | quality | usability | correctness | Total |
| --- | --- | --- | --- | --- | --- |
| calibration | 15 | 11 | 16 | 9 | 51 |
| selfcal | 3 | 5 | 5 | 2 | 15 |
| imaging | 19 | 8 | 18 | 12 | 57 |
| flagging | 8 | 9 | 9 | 3 | 29 |
| time-series | 3 | 8 | 5 | 6 | 22 |
| io | 13 | 0 | 12 | 10 | 35 |
| infrastructure | 13 | 0 | 28 | 27 | 68 |
| docs | 0 | 0 | 22 | 0 | 22 |

## v0.7.0 and the CARACal comparator

v0.7.0 asks "Can I use rang instead of CARACal on my MeerKAT data, continuum and spectral line?"
(owner, 2026-12-09; [roadmap.md](roadmap.md)). Spectral line is in scope from the same date; its
issues come from `research/spectral-line-scope.md`, written separately, and are not in this backlog.

**Comparator, decided by the owner 2026-12-09:** CARACal as shipped (CARACal 1.2.2: CubiCal for
selfcal, AOFlagger `firstpass_QUV` for flagging) is the comparator of record; QuartiCal + Tricolour
(the stand-in of C1 and #65) is reported beside it, and the gate is read on both
(`research/cubical-oracle.md` section 9, branch `cubical-oracle`). Both sides start from CARACal's own
target flags; flagging is compared separately (#187, survey item 8). "As shipped" needs CubiCal as an
oracle arm (survey gap G16).

Survey top 10 (items 1-8 and 10 on v0.7.0, item 9 on v0.8.0), as filed:

- 1 `rang-core split`: #363
- 2 CARACal config import, field roles: #353
- 3 `rang-core qa`: #394
- 4 `pbcor` and `mosaic`: #168
- 5 SDP calibration solutions: #395
- 6 MVF to MS without casacore: #262
- 7 polcal strategies: #97
- 8 AOFlagger `firstpass_QUV`: #187
- 9 DD in the pipeline against DDFacet + killMS (v0.8.0): #396
- 10 `inspect` plots in the report: #342

## First wave

The 25 entries with the highest gain per effort: size S or M, engineering (v0.7.0), validated by
byte-identity or a written tolerance. Agents take them in this order when a host is idle (gates and
profiles first, so each speed change is checked and ranked; the field cache before what shares it;
the two `selfcal-fastest` dependents after that branch merges). #412 (row 16) and #410 (the `heavy_lock` bug) are being implemented by Antigravity on branches
`multiscale-mask-rows` and `heavy-lock-winfix`: skip them. Next after the wave: #329 (column check), #164 (gemclean help), #163 (FITS headers), #316 (pip quickstart), #242 (reader LRU, v0.9.0 since the split).

| # | Issue | Title | Kind | Effort | Why now |
| --- | --- | --- | --- | --- | --- |
| 1 | #367 | gates: extend the gain-hash gate into an output-hash gate for every stage on A1 small | correctness | S | guards every byte-identical speed change below |
| 2 | #390 | reproducibility: a thread and process determinism matrix for every stage | correctness | S | guards the parallel changes below |
| 3 | #423 | tests: metamorphic gates for adjointness, RIME gauge, feed angle and shift equivariance | correctness | S | convention regressions caught in CI without oracles |
| 4 | #312 | profile: time read, prepare, solve and write per calibrate term | usability | S | tells read from prepare from solve; gates the calibrate and reader work |
| 5 | #173 | flag: profile the flag stage at full size before any speed change | speed | S | ranks the flag speed entries |
| 6 | #146 | major cycle: Profile one full-size image of current main on nash | speed | S | ranks the imaging speed entries |
| 7 | #251 | data: accept `memory_limit_gb: auto` from the booking, cgroup or batch job | usability | S | prerequisite of processes auto |
| 8 | #289 | executor: accept `processes` and `threads: auto` from the booking or batch job | usability | S | up to 0.6x calibrate, 0.72x apply where solves chunk; flag several scans at once |
| 9 | #78 | calibrate: read each calibrator field once per stage, not once per term | speed | M | 0.75-0.8x calibrate on dev-cal |
| 10 | #79 | calibrate: write FLAG once per field and section instead of after each step | speed | M | 200-320 s of ~1,500 s calibrate; shares the field cache |
| 11 | #80 | Df: move the unpolarised-gauge averages from NumPy reduceat to the core | speed | S | ~10 % of calibrate (Df); after the `selfcal-fastest` merge |
| 12 | #85 | apply: drop the DATA pre-fill of a new CORRECTED_DATA and the read of rows that are overwritten | speed | S | part of #65's 3,537 -> 2,196 s cut; after the `selfcal-fastest` merge |
| 13 | #82 | calibrate: solve the secondary and polarisation sections concurrently | speed | M | 0.75-0.8x calibrate on dev-cal |
| 14 | #414 | calibration kernels: drop the 2x2 zero arithmetic of parallel-hand terms and use a phasor … | speed | M | step 1 byte-identical; Sd is #65's largest kernel |
| 15 | #131 | gridding: Re-time `-beam-band` on the f32 path and make it the default if it pays | speed | S | 5-15 % of every multiscale image |
| 16 | #412 | multiscale: skip inverse row FFTs of mask-empty row pairs in find_maxima (byte-identical) | speed | S | byte-identical; masked find_maxima 2-3x (Antigravity, branch `multiscale-mask-rows`) |
| 17 | #130 | gridding: Grid the resync beam and the 2n PSF on a 1.5n cyclic grid | speed | M | about -14 % of a 4,800^2 image |
| 18 | #421 | build: fat LTO and PGO for the shipped wheels | speed | S | 6-12 % on every shipped kernel, byte-identical |
| 19 | #408 | gate 3c: attribute the UHF and S-band dirty L-infinity misses against WSClean (small inversion, … | correctness | S | attributes the #11/#18 3c misses (v0.7.0 done-when) |
| 20 | #272 | run: mark a finished stage stale when the code that made it changed | correctness | S | stale stages skipped silently across versions (bug) |
| 21 | #274 | run: include the contents of referenced files in the stage hash | correctness | S | edited catalogues and masks skipped silently (bug) |
| 22 | #323 | config check: check that strategy, LSM and mask files exist | usability | S | configs that pass check and fail at run time (bug) |
| 23 | #322 | config check: validate explicit reference antenna names against ANTENNA | usability | S | refant typo writes FLAG then tracebacks (bug) |
| 24 | #213 | lightcurve: subtract the model that matches the data after selfcal | correctness | M | wrong model subtracted after selfcal (bug) |
| 25 | #92 | Xf, Df: flag polarisation solutions in channels where B was gap-filled | correctness | S | UHF D Xf p95 10.7 -> ~0.7 deg predicted |

## Review by Antigravity, 2026-12-09: critiques applied

Comments with the critique are on each issue.
- #88 (Anderson or over-relaxation of `diag_dd`): holds. `dd9-solver.md` found spectral radius up to
  1.17 in 56 of 113 intervals; over-relaxation amplifies those modes. Moved to Later, superseded by
  the joint block solve #420.
- #145 (CG or momentum major loop): holds. Major cycles are about 8 % of image time and 7 -> 3 cycles
  saves at most 5 %; momentum risks negative overshoot. Moved to Later; #411 and #130 first.
- #90 (predict catalogues by degridding): holds as a constraint. Per-channel degridding of a
  4,096-channel calibrator scan can be slower than the DFT; do it with or after the Chebyshev
  frequency nodes of #415.
- #132 (port WSClean 3.8's ducc0 recentering): holds. Do not read ducc0 source (GPL-2.0-or-later);
  derive from Arras et al. 2021. Stays on v0.7.0 with that constraint.
- #180 (GPU SumThreshold) and the learned stages (#190, #44-#46): hold. Flag is 2.5-3.7 % of a run
  and I/O-bound; learned stages wait until the speed work resets the cost bar. Unchanged milestones
  (Later, v0.8.0), last in their areas' order.
- #307 and #384 (Windows-Linux identity): holds as a constraint: a portable SIMD minimax `sin_cos`,
  never scalar software libm.

Antigravity is implementing #410 (`heavy_lock` on Windows, branch `heavy-lock-winfix`) and #412
(mask-empty row skip, branch `multiscale-mask-rows`).


## Overlaps with issues filed by other sessions the same day

Not merged (closing is the coordinator's call): the spectral-line issues (#192-#226) and the MIT
clean-room issues (#252-#326) were filed alongside. Overlaps: #204 Doppler regrid into a new MS and
#363 `rang-core split`; #194 MVF ingest with a channel range and #262 MVF without casacore; #208
cubes within the memory limit and #171 spectral cubes in one FITS; #259 (MIT M4, ducc0 gridder)
and #422 (clean-room gridder from the ES kernel); #294 (MIT M22, automatic refant) and #96.

## Milestone size

Resolved 2026-12-09: the owner split v0.7.0. 82 backlog issues stay on v0.7.0 (first wave, survey
items, misses, bugs, CARACal-run and day-one items); 177 moved to v0.9.0. The full kept list, with the
spectral-line and MIT issues, is in [roadmap.md](roadmap.md), v0.7.0.

## Owner decisions the backlog raised

Decided 2026-12-09:
- **v0.7.0 reframed** around replacing CARACal (above). Split the same day: #4, #5, #8 and #27 moved
  to v0.9.0 with everything else v0.7.0's goal does not need.
- **CARACal comparator:** as shipped (CubiCal + AOFlagger) of record, QuartiCal + Tricolour beside it,
  gate on both; both sides start from CARACal's target flags, flagging compared separately (#353, #187).
- **Spectral line in scope**, reversing V8 decision 7 of 2026-11-12 (`research/vision.md`,
  `research/meerkat-scope.md`).

Open:
- **`-deconvolution-channels`:** reverse g3-spectral decision 4 so joined-channel runs deconvolve on fewer channels than imaged (#150).
- **f32 multiscale dynamic range:** close the f32 DR question (speed-research-2 section 7) with an extended source above 1e5, or keep f64 there (#154).
- **Data-centre GPU:** access to one before GPU gridding reopens for the 2n w-stack (#161).
- **Holography coefficients, CC BY-NC:** #61's open licence decision; blocks shipping coefficients for full-Stokes PB correction and holography `pbcor` (#169, #168).
- **AOFlagger upstream reports:** file the two AOFlagger 3.5.0 kernel bugs on its GitLab (the no-report rule is CASA's only) (#195).
- **Container image and cult-cargo:** publish an OCI image of the wheels; offer rang's cabs to cult-cargo (#317, #360).
- **conda-forge and KERN:** ask the KERN maintainers about a package (#320).
- **Default `run.stages`:** drop selfcal from the default stage list (a behaviour change for configs without `run.stages`) (#362).
- **SARAO archive access:** a real-data light-curve control with a known variable or pulsar (#234).
- **Public dev fixture:** data licence of the block to publish for contributors and CI (#309).
- **Learned flagger data factory:** disk for keeping autocorrelations in the factory (#191).

## Duplicates merged

| Survivor | Merged into it |
| --- | --- |
| #78 calibrate: read each calibrator field once per stage, not once per term | io: calibrate: read each calibrator field once per stage, not once per term |
| #79 calibrate: write FLAG once per field and section instead of after each step | io: writer: keep FLAG from the solve's read instead of re-reading it to OR flags |
| #80 Df: move the unpolarised-gauge averages from NumPy reduceat to the core | io: calibrate: move Df's gauge averages and row_weights out of NumPy |
| #83 calibrate: prefetch the next chunk's columns while the current one solves | io: reader: read a chunk's columns concurrently and prefetch the next chunk |
| #85 apply: drop the DATA pre-fill of a new CORRECTED_DATA and the read of rows that … | io: apply and setjy: write a new column in one pass, not init-then-overwrite |
| #97 Polarisation: port CASA strategies Dflls and Xfparang+QU (unknown-polarisation … | survey: polcal: `Dflls`, `Xfparang+QU` and `polfromgain` against CASA |
| #114 Stream Sd and CASA-rule solve intervals larger than the memory budget | io: selfcal: stream Sd and the CASA-rule solves when an interval exceeds memory |
| #115 calibrate: several spectral windows in one MS | io: ms: run stages on Measurement Sets with several data descriptions; usability: io: accept MSs with several data descriptions (spectral windows) |
| #117 selfcal: retest the channel-averaged target copy (P4) with a corrected measure | io: selfcal: retest the solve on a channel-averaged copy (P4) |
| #160 memory: Clean up `-reorder` temp files after a killed run and check disk space … | io: gemclean: make temporary files that a killed run cannot leave behind; usability: defaults: clean up GeMClean temporary files after a killed run, and say where … |
| #168 primary beam: A linear mosaic tool in the package (from the Galactic Centre … | survey: mosaic: `rang-core pbcor` and `rang-core mosaic` commands |
| #187 flag: run AOFlagger-style strategies on the port's kernels | survey: flag: AOFlagger `firstpass_QUV` strategy at parity |
| #197 flag: ship ready-to-use strategies, or fetch CARACal's by name and hash | usability: install: ship CARACal's MeerKAT Tricolour strategies, or name them as presets |
| #205 flag: a `rang-core flagversions` command (list, save, restore, delete) | usability: flags: `rang-core flags list \| save \| restore` (docs audit L2, still open) |
| #251 data: accept `memory_limit_gb: auto` from the booking, cgroup or batch job | usability: defaults: scale `data.memory_limit_gb` to the host when it is not set |
| #262 meerkat: add `rang-core ingest` from an MVF archive to an MS with rang's writer | survey: meerkat: write MVF archives to MSv2 and MSv4 without casacore |
| #278 run: resume calibrate by term and selfcal by round after a kill | selfcal: selfcal: resume an interrupted selfcal at the last finished round |
| #286 executor: send KCROSS, Xf, Df, F and the selfcal solve through the executor | flagging: calibrate: run solver_flags with data.processes above 1 |
| #289 executor: accept `processes` and `threads: auto` from the booking or batch job | calibration: calibrate: make data.processes default to the booked slots (chunk tasks); flagging: flag: choose data.processes for flag automatically on large hosts |
| #307 ci: freeze a Windows-Linux tolerance for images and check it in CI | imaging: correctness: A measured Windows-Linux image tolerance in CI |
| #323 config check: check that strategy, LSM and mask files exist | flagging: flag: parse and encode the strategy in `rang-core check`, with readable errors |
| #331 config check: range-check every number (correctness audit row 13, still open) | calibration: config: range-check calibration and selfcal term numbers |
| #342 reports: an HTML and JSON QA report per run (`rang-core report RUN`) | survey: report: CARACal `inspect` plots in the run report |
| #353 migration: `rang-core config from-caracal` for CARACal YAML | survey: config: import CARACal configurations and derive field roles from scan intents |
| #363 io: `rang-core split`/`average` for MeerKAT 4k/32k data before the chain | survey: split: `rang-core split` to a new MS (field, scan, SPW, averaging, apply on the … |
| #366 CI: a nightly oracle job (CASA, WSClean, QuartiCal, casacore) on public runners | infrastructure: ci: run the full check with the oracles nightly on a self-hosted runner; calibration: Oracles: a scheduled oracle job for calibration parity (CASA, QuartiCal) on … |
| #391 reproducibility: a receipt-replay command (`rang-core replay RECEIPT`) | infrastructure: receipts: add `rang-core reproduce RECEIPT` to check and rerun a command |
| #402 writer: take casacore's fcntl lock on macOS too | correctness: parity: the table lock on macOS (fcntl, as Linux) |
| #404 executor: run independent fields' image and selfcal as parallel tasks | selfcal: selfcal: image and solve the fields of a mosaic concurrently |
| #405 ci: schedule a GPU parity job on glacier | correctness: GPU: a scheduled parity run on the GPU host with archived results |

Related but kept apart (cross-linked in their bodies): kept-state replay for calibrate and for selfcal;
the stage-specific thread-count tests (imaging, selfcal, light curves) and the chain-wide determinism
matrix; the memory estimates of GeMClean paths, MSv4 stores and `config check`; byte-identical
Windows-Linux images (portable maths) and the measured image tolerance in CI.

Release conflicts resolved in merging (for the coordinator to overrule):
- P4 retest (selfcal: v0.8.0, io: v0.7.0) filed on v0.7.0: the option is byte-identical when off;
  a default change still needs its frozen retest.
- Several spectral windows in one MS (calibration and usability: Later, io: v0.7.0) filed on Later:
  MeerKAT data have one SPW.
- AOFlagger-style strategies (flagging: Later) filed on v0.7.0 because survey item 8 (`firstpass_QUV`)
  merged into it.

Existing issues: no backlog entry duplicated an open issue (the inventories had already named what
#4, #5, #8, #11, #15, #18, #20, #27, #44-#46, #61, #65 and #70 cover). Comments with new evidence went
to #15, #32 and #57.

## Not inventoried yet

From the calibration inventory: fluxscale itself, KCROSS and Gpol beyond their parity rows; the
short-baseline cost of `apply.reweight` (5 % rms); the `minsnr` and `minblperant` defaults (None
against CASA's 3 and 4); calibration notebooks and MCP use; `research/w4-unsupported.md` and
`rang-core config check --all`. Spectral line is inventoried by its own scope note.

## Quickstart probes (2026-12-09)

Measured on glacier (Windows, main checkout `.venv`, 2 shared slots); cited by the configuration
issues. A1 small generation 4.7 s; `config check` 0.6 s, valid; `rang-core run` 11.1 s (flag 2.5,
calibrate 2.3, apply 2.1, image 3.1 s), exit 0; rerun 0.75 s, every stage skipped.

Three bad configurations, each on a fresh copy of the MS, each passing `config check` first:

| Probe | Exit | Fails at | Wall time | Written first | Message |
| --- | --- | --- | --- | --- | --- |
| `refant: m999` | 1 | calibrate | 5 s | FLAG; versions `rang_original`, `rang_flag_*`, `rang_calibrate_*` | Python traceback, `ValueError: list.index(x): x not in list` (`cal_delay.py:465`) |
| `flag.strategy: nothere.yaml` | 1 | flag (start) | 1 s | nothing | "flag.strategy: ... not found" |
| `image.column: NOPE_DATA` | 1 | image | 8 s | FLAG, CORRECTED_DATA; versions for flag, calibrate, apply | "image.column: ... has no NOPE_DATA" |

Two of three write the MS before failing, and one ends in a traceback: the "refused before anything
is written" contract (W4) is broken (#322, #323, #329, #388).

## Issues by area

Expected gain as the inventory states it, shortened; the issue holds the full text.


### calibration (51)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #78 | calibrate: read each calibrator field once per stage, not once per term | speed | M | v0.7.0 | up to about 340-390 s of ~1,500 s on dev-cal (0.75-0.8x stage), more on S band (4,096 channels, S0 calibrate 11,023 s) |
| #79 | calibrate: write FLAG once per field and section instead of after each step | speed | M | v0.7.0 | up to about 200-320 s of ~1,500 s on dev-cal |
| #80 | Df: move the unpolarised-gauge averages from NumPy reduceat to the core | speed | S | v0.7.0 | Df 0.4-0.6x of its segment; about 150 s of dev-cal (~10 %) |
| #81 | Asec + F: fuse the corrected-data build and the Asec flag kernel | speed | M | v0.9.0 | not measured; bound ~100-200 s of dev-cal (step 1: the per-leaf profile of the Asec segment) |
| #82 | calibrate: solve the secondary and polarisation sections concurrently | speed | M | v0.7.0 | about 300-360 s of ~1,500 s on dev-cal (0.75-0.8x stage) (cut, to measure) |
| #83 | calibrate: prefetch the next chunk's columns while the current one solves | speed | M | v0.9.0 | up to the overlap of read and compute, 10-25 % of a multi-chunk solve (not measured; step 1 counts multi-chunk plans on S0 and D) |
| #84 | calibrate: kept-state replay for chunked gain solves (G, B, Gpol, F, CASA rules) | speed | M | v0.9.0 | the iteration share of chunked G, B, Gpol, F roughly halves; on D/S-band calibrate about 10-20 % (not measured; dev-cal may be one chunk per solve, so time it on a … |
| #85 | apply: drop the DATA pre-fill of a new CORRECTED_DATA and the read of rows that are overwritten | speed | S | v0.7.0 | apply 0.7-0.85x (S0 apply 2,432 s; E2-N 1,328-1,660 s) |
| #86 | apply: profile the apply stage at size and remove its largest non-kernel cost | speed | S | v0.9.0 | not measured; step 1 measures it |
| #87 | calibrate: matched timing against CASA and QuartiCal on dev-cal and S0 | speed | S | v0.9.0 | none by itself; ranks the speed entries |
| #90 | calibrate: predict large calibrator catalogues by degridding a model image | speed | M | v0.9.0 | the model step's cost independent of the component count; on D from hours to minutes (not measured; step 1 times both on dev-smoke's lsm model) |
| #414 | calibration kernels: drop the 2x2 zero arithmetic of parallel-hand terms and use a phasor recurrence in … | speed | M | v0.7.0 | 2.5-4x faster Sd, diag and diag_dd kernels (estimate); #65's Sd solve from about 1,000 s to 250-350 s. |
| #415 | predict: evaluate wideband catalogues at Chebyshev frequency nodes and interpolate to all channels | speed | M | v0.9.0 | 20-40x faster wideband catalogue prediction (2.8 h -> about 5 min on UHF D/H; estimate). |
| #95 | Flux models: wideband PKS 0408-65 and calibrator-field models for UHF | quality | M | v0.7.0 | removes the manual model step at UHF; flux transfer at 544-843 MHz from an extrapolated cubic to a fitted model (size not measured) |
| #96 | refant: an automatic reference antenna chosen by data quality | quality | S | v0.7.0 | fewer fallback intervals and flagged K/G; X-Y drift not measured |
| #97 | Polarisation: port CASA strategies Dflls and Xfparang+QU (unknown-polarisation calibrators) | quality | L | v0.7.0 | polarisation calibration for tracks without 3C 286/3C 138 (new capability) |
| #89 | DD: solve within data.memory_limit_gb (chunks of whole intervals) | usability | M | v0.9.0 | DD on full-size data within 8 GiB (today it is refused by memory or needs a big host) |
| #107 | calibrate: a CASA-parity preset bundling the opt-in CASA estimators | usability | S | v0.9.0 | one key for a CASA-matching run; fewer configuration mistakes in gates and for users |
| #108 | apply: warn or fail when interpolated calibrator flags would flag most of a target | usability | S | v0.9.0 | no silent 98 %-flagged targets |
| #109 | config check: warn on a per-scan B with several bandpass-calibrator scans | usability | S | v0.7.0 | fewer accidental strategy differences against CASA/CARACal |
| #110 | calibrate: allow solnorm for B and calmode a for G | usability | S | v0.9.0 | CASA recipes that use them run unchanged |
| #111 | calibrate: gainfield on pre-applied tables and complex-gain transfer to targets | usability | M | v0.9.0 | CASA chains with field-specific pre-applies run as written |
| #112 | Interpolation: CASA's remaining time and frequency modes (cubic, spline, *flag) | usability | M | v0.9.0 | CASA recipes with those modes run unchanged |
| #113 | K: write the delay offsets into a companion table, or say plainly that K alone lacks them | usability | S | v0.9.0 | no silent phase offset from a K-only apply |
| #114 | Stream Sd and CASA-rule solve intervals larger than the memory budget | usability | M | v0.9.0 | long-scan K/Sd/G at `solint: inf` within 8 GiB instead of a refusal |
| #116 | calibrate: per-term diagnostics in the receipt and the watch page | usability | S | v0.9.0 | faster diagnosis for users and agents; profiles without a profiler |
| #322 | config check: validate explicit reference antenna names against ANTENNA | usability (bug) | S | v0.7.0 | `refant: m999` is accepted by config check, then `rang-core run` writes FLAG (flag versions `rang_flag_*` and `rang_calibrate_*` saved). It dies in calibrate with a … |
| #327 | config check: suppress cascaded errors from one bad term | usability | S | v0.7.0 | 10 lines become 1. |
| #334 | config: a starter configuration generated from the MS | usability | M | v0.9.0 | the first working configuration in seconds instead of an hour of reading the calibrate how-to. |
| #353 | migration: `rang-core config from-caracal` for CARACal YAML | usability | M | v0.7.0 | CARACal users get a starting configuration in seconds; they are the main audience (vision.md). |
| #395 | calibrate: read and apply SDP calibration solutions (`sdp.cal` K, B, G) | usability | M | v0.7.0 | users can start from SARAO's solutions, and every block gets an independent check of rang's 1GC. |
| #92 | Xf, Df: flag polarisation solutions in channels where B was gap-filled | correctness (bug) | S | v0.7.0 | UHF D Xf p95 10.7 -> about 0.7 deg (predicted by uhf-3b-diag, not re-solved) |
| #100 | K: an opt-in CASA FFT delay estimator for parity | correctness | S | v0.7.0 | UHF 3b K row met against CASA (predicted); no truth gain |
| #101 | K: fix the delay error estimate (low by 1.5-2x) | correctness (bug) | S | v0.7.0 | honest K errors (used by `minsnr` and diagnostics) |
| #102 | Solution TIME: port CASA's centroid weighting | correctness | S | v0.9.0 | TIME equal to CASA's; interpolation identical when tables are mixed with CASA's |
| #103 | Polarisation: an option to write FEED's receptor angle when feed_angle_rotation is set | correctness | S | v0.9.0 | CASA and WSClean see the same P as rang |
| #104 | Gain-hash gate: cover every solve type, not only the complex solve | correctness | S | v0.9.0 | catches result changes in every term in CI (today only on a full local check) |
| #105 | bandpass: replace FFI asserts and cryptic errors with checked errors | correctness (bug) | S | v0.7.0 | clear errors on odd data |
| #106 | Platforms: measure calibration tables Windows against Linux and write a tolerance | correctness | S | v0.9.0 | a stated reproducibility claim for calibration |
| #380 | property: invariants of the solvers and gridders as property tests | correctness | M | v0.9.0 | edge-case bugs found before users do. |
| #420 | DD: a joint per-antenna direction block solve with Levenberg-Marquardt damping | speed | M | v0.8.0 | 3-10x fewer DD iterations (500-2,000 -> 30-60; estimate) and stable weak-facet gains. |
| #91 | Bandpass: a smooth bandpass option across RFI gaps and noisy channels | quality | M | v0.8.0 | not measured; a truth simulation measures the target noise and gain error from B at 4,096 channels |
| #93 | Interpolation: decide the default for calibrator scan-edge flags (linear against linearvalid) | quality | M | v0.8.0 | up to 15 of 61 antennas kept on ESO 137-006 |
| #94 | calibrate: decide the defaults of k_zero_start and bandpass_model_divided | quality | M | v0.8.0 | K outliers on sparse intervals removed (not measured at full size) |
| #98 | DD: spectral smoothness constraint for weak off-axis directions | quality | L | v0.8.0 | not measured; facet rms and off-axis gain noise on DD16's field at fixed model (step 1: off-axis gain scatter against the noise prediction on DD16's run root) |
| #99 | DD: facet flux against RACS with RACS image tiles for broad sources | quality | M | v0.8.0 | a facet-flux claim, or a measured limit |
| #396 | DD: pipeline DD stage against DDFacet + killMS and QuartiCal + WSClean facets at matched cost | quality | L | v0.8.0 | the one candidate in the survey where rang could beat the state of the art at matched cost: rms and DR in annuli around off-axis sources, injected-source flux, … |
| #417 | apply.reweight: estimate the noise from time-differenced Stokes V to stop short-baseline flux loss (#48) | quality | S | v0.8.0 | the noise gains kept with short-baseline flux bias from 5 % to under 0.2 % (estimate); a candidate quality win over CARACal. |
| #418 | Df: an exact 2x2 leakage solve and apply beyond CASA's linear approximation | quality | S | v0.8.0 | 3-10x lower on-axis instrumental polarisation where \|d\| >= 0.05 (estimate). |
| #88 | DD: accelerate the diag_dd fixed-point iteration (Anderson or over-relaxation) | speed | M | Later | not measured; step 1 counts iterations to 0.99 converged cells on DD16's run root (an Anderson-type gain of 3-10x in iterations is typical in the literature; citation to … |
| #115 | calibrate: several spectral windows in one MS | usability | M | Later | MSs split or concatenated into windows (mstransform outputs, other telescopes) calibrate without a split step |

### selfcal (15)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #117 | selfcal: retest the channel-averaged target copy (P4) with a corrected measure | speed | M | v0.9.0 | selfcal 0.8-0.85x on D-size runs (estimate from speed-research P4, not measured) |
| #118 | selfcal: kept-state replay for chunked Sp and Sa solves | speed | M | v0.9.0 | chunked Sp/Sa solves 0.5-0.7x (by analogy with Sd's 1,957 -> 772 s; not measured for diag) |
| #119 | selfcal: use GeMClean's last major-cycle model visibilities for the round's solve | speed | M | v0.9.0 | at most 5-8 % of selfcal (the dl4s bound) |
| #120 | selfcal: per-round quality report and an opt-in keep-or-revert rule | quality | M | v0.9.0 | no regressions from a bad round; fewer wasted rounds (not measured) |
| #122 | selfcal: chained terms in one round (Sd+Sa, short Sp with long Sa) | quality | M | v0.9.0 | not measured; residual rms and truth-gate phase error against the one-term rounds |
| #123 | selfcal: an opt-in amplitude normalisation for Sa that keeps the flux scale | quality | S | v0.9.0 | flux-scale drift from amplitude rounds removed (not measured) |
| #126 | selfcal: per-term solve keys (uvrange, gain_clip, minsnr) and a freqint for Sd | usability | S | v0.7.0 | CARACal-style ladders written directly |
| #127 | masks: allow the breizorro mask in round 1 from the image stage's image | usability | S | v0.7.0 | a mask on every selfcal image without a manual FITS step |
| #128 | selfcal: gain and image diagnostics on the watch page | usability | S | v0.9.0 | users and agents see a failing round without opening FITS or stores |
| #362 | defaults: `run.stages` without selfcal, and selfcal as an explicit choice | usability | S | v0.7.0 | a first run takes minutes, not hours, and gives the 1GC image to check first. |
| #125 | selfcal: thread-count and chunking identity tests in CI on the public fixture | correctness | S | v0.9.0 | regressions in the chunked and parallel paths caught in CI |
| #397 | selfcal: QuartiCal parity of Sp, Sa, Sd as a scheduled oracle check | correctness | S | v0.9.0 | oracle drift (QuartiCal releases, rang kernels) caught weekly |
| #121 | selfcal: solution interval chosen per round from the antenna-based SNR | quality | M | v0.8.0 | not measured; truth-gate phase p95 and image rms on held-out sims and D |
| #124 | selfcal: attribute the truth-gate miss (model absorption) before more loop features | quality | M | v0.8.0 | none directly; picks which of the quality entries can work |
| #129 | selfcal: polarisation self-calibration (Stokes Q, U, V models and Df on the target) | usability | L | Later | new capability for polarisation science on bright fields |

### imaging (57)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #130 | gridding: Grid the resync beam and the 2n PSF on a 1.5n cyclic grid | speed | M | v0.7.0 | resync 287 s to about 160 s (−14 % of the image) at 4,800². The PSF build at about 1/3 on wide fields (307 to about 100 s on the 5° cut, −25 % of that run). |
| #131 | gridding: Re-time `-beam-band` on the f32 path and make it the default if it pays | speed | S | v0.7.0 | 5-15 % of the image stage on dev-img-3k. |
| #132 | gridding: Port the ducc0 wgridder updates WSClean 3.8 ships (recentering) | speed | M | v0.9.0 | 10-30 % of gridding and PSF build time [E]; most where the field is wide (UHF, 5°). |
| #133 | gridding: Bring CPU time per image to WSClean's at one thread | speed | M | v0.9.0 | target ≤ 1.2 × WSClean CPU at `-j1` on S1. Ceiling unknown until profiled. |
| #134 | gridding: Measure and fix strong scaling above 16 threads (nash, 36 cores) | speed | M | v0.9.0 | unknown; useful if the 16 → 32 step is under 1.3 ×. |
| #141 | PSF: Reuse the previous selfcal round's 2n beams (tolerance form) | speed | M | v0.9.0 | 3-4 % of selfcal on the 2° L-band scan; 2 of 3 beam builds (up to about 25-35 % of selfcal images) on 5° UHF fields [E]. |
| #143 | major cycle: Allow `-stop-tolerance` with `-auto-mask`, `-multiscale` and the joins | speed | M | v0.9.0 | −1 cycle of 4-7 (about 2-3 % of an image at 4,800²; 10-20 % where gridding dominates: full tracks, IQUV, facets). |
| #144 | major cycle: Higher or boosted `-mgain` in early cycles; the measured rule with `-auto-mask` | speed | S | v0.9.0 | 1-5 % of an image at 4,800²; more on full tracks and IQUV, where gridding is above 25 %. |
| #146 | major cycle: Profile one full-size image of current main on nash | speed | S | v0.7.0 | decides between the gridding-side entries (recentering, CG, subsets) and the minor-loop entries. |
| #150 | joined channels: `-deconvolution-channels` (deconvolve on fewer channels than imaged) | speed | M | v0.9.0 | minor-loop time and twice-convolved memory by about channels_out/deconvolution_channels (8 × at 64 → 8) [E]. |
| #155 | multiscale: Reduce find-maxima cost (136 s, 15 % of the f32 image) | speed | M | v0.9.0 | 30-50 % of the 221 s (find maxima + map convolutions) [E], 7-12 % of the image. |
| #157 | memory: Joined-channel Stokes I memory from 8.4 × WSClean toward 2 × | speed | M | v0.9.0 | 30-50 % of peak memory on S1 and the pilot [E]; selfcal of a full L-band image within the 8 GB default. |
| #158 | memory: An image-size PSF minor cycle as an option (`-minor-psf n`) | speed | M | v0.9.0 | the 2n build (up to 40 % of wall on wide fields), about 0.8 GB per beam set at 2,048², and the 2n half of the resync [E]. |
| #411 | imaging: faster FFTs in the convolver and gridder (8-column SIMD-interleaved transforms, BSD-3 pocketfft … | speed | M | v0.9.0 | 1.4-1.8x faster 2D convolutions, 25-35 % lower gemclean wall and `-j1` CPU time on dev-img-3k, ESO 137-006 and UHF (estimate). |
| #412 | multiscale: skip inverse row FFTs of mask-empty row pairs in find_maxima (byte-identical) | speed | S | v0.7.0 | masked find_maxima 2-3x faster (estimate); find_maxima is 15 % of the f32 image. |
| #413 | multiscale: carry the integrated residual spectrum in Fourier space across sub-minor loops | speed | M | v0.9.0 | 8-12 % of image wall time (estimate). |
| #147 | multiscale: Local-RMS thresholding and masking (`-local-rms`) | quality | M | v0.9.0 | parity first. Then, on ESO 137-006, fewer deep negatives at equal ring rms [E]. |
| #151 | joined channels: Logarithmic spectral fit (`-fit-spectral-log-pol`) | quality | M | v0.9.0 | parity; physically interpretable α maps. |
| #152 | joined polarisations: Squared-sum joining (`-squared-channel-joining`) against WSClean 3.8 | quality | M | v0.9.0 | cleans Faraday-rotated polarised emission that the linear join misses. |
| #394 | qa: `rang-core qa` for astrometry and flux against RACS, NVSS and SUMSS | quality | M | v0.7.0 | a quantitative image check per run, as CARACal users have. |
| #135 | gridding: Accept several Measurement Sets (and fields of one mosaic) in one gemclean run | usability | M | v0.7.0 | removes a CASA `concat` (hours of I/O on full tracks); enables deep multi-track images. |
| #136 | gridding: Rectangular images (`-size W H`, W ≠ H) | usability | M | v0.9.0 | up to 2 × fewer pixels on elongated fields. |
| #137 | gridding: Phase-centre shift (`-shift RA DEC`) | usability | S | v0.9.0 | no MS rewrite; a prerequisite for cheap facet or cutout images. |
| #138 | weighting: Expose `-weighting-rank-filter` and `-super-weight` on the command line | usability | S | v0.9.0 | parity; super-uniform weighting for sidelobe control. |
| #140 | restore: Restoring-beam options (`-beam-size`, `-beam-shape`, `-circular-beam`, `-beam-fitting-size`) | usability | S | v0.9.0 | no external convolution step for common-resolution products. |
| #142 | PSF: `-reuse-psf`, `-reuse-dirty` and `-continue` for users | usability | M | v0.9.0 | the first dirty image and PSF pass (5-40 % of an image) on reruns. |
| #148 | multiscale: Per-scale FITS masks (`-multiscale-fits-mask`, WSClean 3.8) | usability | M | v0.9.0 | parity, and an untested route for the extended-emission and negative-component problem. |
| #149 | masks: CASA region and ds9 region masks, `-casa-mask` and `-horizon-mask` | usability | S | v0.9.0 | removes a FITS conversion step for the user. |
| #153 | joined polarisations: `-link-polarizations`, and XY/YX/circular products | usability | M | v0.9.0 | parity for polarisation users. |
| #159 | memory: A memory estimate on every path, and a refusal message that says what to change | usability | M | v0.9.0 | no swap thrash on shared hosts; a self-service fix for users. |
| #160 | memory: Clean up `-reorder` temp files after a killed run and check disk space first | usability | S | v0.9.0 | no lost disk and no late EDQUOT failures. |
| #165 | usability: `image.size: auto` and `image.scale: auto` from the MS | usability | S | v0.9.0 | one less expert decision; correct sampling by default. |
| #166 | primary beam: Write PB and PB-corrected images from `gemclean` and `rang-core image` | usability | M | v0.7.0 | the product every astronomer needs, without a separate script. |
| #168 | primary beam: A linear mosaic tool in the package (from the Galactic Centre example) | usability | M | v0.7.0 | mosaics such as the GC RCW 41 tutorial from one command. |
| #170 | products: Component source list (`-save-source-list`) | usability | M | v0.9.0 | interop with DP3, killMS and the DD library without re-fitting images. |
| #171 | products: Spectral cubes in one FITS file, with per-plane beams | usability | S | v0.7.0 | no external stacking step for spectral and polarisation users. |
| #172 | products: An image quality report per image (rms map, DR, negative model, ring statistics) | usability | S | v0.9.0 | comparable numbers across runs and notes; agents can judge an image without custom code. |
| #328 | config check: parse angles, sizes and units the way gemclean will | usability | S | v0.7.0 | catches unit mistakes that today produce a valid but useless image after hours. |
| #154 | multiscale: Close the f32 dynamic-range question with an extended source above 1e5 | correctness | S | v0.9.0 | a settled default; no silent sub-σ errors on bright extended fields. |
| #162 | correctness: Byte-identical images across thread counts, as a test | correctness | S | v0.9.0 | reproducible images across hosts with different core counts. |
| #163 | correctness: FITS headers with DATE-OBS, TELESCOP, OBJECT, RADESYS and the observation's centre | correctness | S | v0.7.0 | images that downstream tools read without manual header edits. |
| #376 | oracles: the restore and beam-fit gate, recorded as "not met on any cleaned run" | correctness | S | v0.9.0 | the restoring beam, which every flux measurement depends on, gets a standing gate. |
| #384 | parity: byte-identical images across Windows and Linux (portable maths in gridding) | correctness | M | v0.9.0 | one golden hash table for all OSes; Windows development is then valid evidence for Linux runs. Also removes a confounder in every Windows/WSL comparison. |
| #389 | GPU: align the test bound with the note's frozen tolerance | correctness (bug) | S | v0.7.0 | tests and notes say the same thing. |
| #393 | formal: test the theorems' hypotheses in the code at runtime | correctness | S | v0.9.0 | the proofs bind to the shipped code, not only to the model. |
| #408 | gate 3c: attribute the UHF and S-band dirty L-infinity misses against WSClean (small inversion, kernel choice) | correctness | S | v0.7.0 | the #11 and #18 3c dirty misses attributed (and closed under matched settings). |
| #409 | gate 3c: test the 2n-PSF linear minor loop against radler's n-PSF circular update on an uncropped sky (#7) | correctness | S | v0.7.0 | #7 attributed; possibly a v0.8.0 quality result if the exact 2n loop is closer to truth on wide fields. |
| #156 | multiscale: Compare deconvolution against WSClean 3.8 + radler at matched accuracy | speed | M | v0.8.0 | a current answer to "is GeMClean's minor cycle competitive", and which radler changes to borrow. |
| #167 | primary beam: Beam-corrected spectral index for joined channels | quality | M | v0.8.0 | unbiased α to the half-power point (bias of order 1 in α at the half-power point uncorrected [E]). |
| #419 | multiscale: scale-selective positivity (`-no-negative-from-scale`) against deep negative bowls | quality | S | v0.8.0 | no negative bowls on extended fields; may re-enable warm-start selfcal (0.67x selfcal time). |
| #377 | oracles: a CASA `tclean` cross-check for dirty and PSF images | correctness | M | v0.8.0 | a third independent imaging oracle for the users who come from CASA (vision: "an open better CASA"). |
| #383 | numerics: a stability measure for CLEAN into noise (selfcal's 13 % model flux from 7.6e-7) | correctness | M | v0.8.0 | image tolerances based on measured chaos, not guessed. Explains apparent regressions. |
| #145 | major cycle: Conjugate-gradient or momentum update of the major loop | speed | L | Later | 2-3 × fewer cycles where gridding dominates [E]; nothing at today's 8 %. |
| #161 | GPU: Re-open GPU gridding only for the 2n w-stack on a data-centre GPU | speed | S | Later | unknown; up to the 40 % PSF-build share on wide fields if the bench passes. |
| #169 | primary beam: Full-Stokes beam correction (Mueller leakage) for IQUV images | quality | L | Later | off-axis leakage reduced from the beam's few-percent level to the model's error [E]. |
| #398 | polarisation: RM deconvolution and RM-synthesis products | quality | L | Later | new product. |
| #392 | formal: cover the multiscale minor loop the default path runs | correctness | L | Later | the default deconvolver gets the same machine-checked basis as Högbom. |

### flagging (29)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #173 | flag: profile the flag stage at full size before any speed change | speed | S | v0.7.0 | none by itself; it ranks the entries below. Upper bound for the stage: reaching Tricolour's 119 MB/s would take D from 4,890 s to about 1,600 s (derived). |
| #174 | flag: overlap MS read, kernel and FLAG write across blocks | speed | M | v0.9.0 | stage wall from read + kernel + write to about max of them; 0.5-0.8x on the stage if the profile shows I/O at 30-50 % (to be confirmed by the profile). |
| #175 | flag: read baseline blocks as time-ordered slabs, not scattered rows | speed | M | v0.9.0 | to be sized by the profile; reads of strided rows in casacore tiled storage commonly cost several times a contiguous read of the same bytes. |
| #176 | flag: build the polarised-intensity window in the reader | speed | M | v0.9.0 | peak memory per block about 0.3x (derived from the byte counts); stage time depends on the profile's copy share. |
| #177 | flag: fold the known-RFI passes and hash read-back into the block writes | speed | S | v0.9.0 | two to three fewer whole-FLAG passes; on D an estimated 5-15 % of the stage (to confirm). |
| #178 | flag: vectorise the per-row baseline lookups in Python | speed | S | v0.9.0 | seconds per block; small but free. |
| #179 | flag: vectorise SumThreshold and box filters with SIMD at equal flags | speed | M | v0.9.0 | 1.3-2x on the kernel's step time (estimate from AOFlagger's single-thread lead). |
| #182 | flag: add a MeerKAT UHF known-RFI preset applied on every baseline | quality | S | v0.7.0 | on averaged UHF data, target flagging 98.5 % -> 22.1 % on dev-smoke (the measured workaround); none at full resolution. |
| #183 | flag: add an S-band static mask, known-RFI preset and strategy defaults | quality | M | v0.7.0 | fewer cells left to SumThreshold on S0/S1 (to measure in the S gate). |
| #184 | flag: add a target flag pass on corrected data after apply | quality | M | v0.7.0 | to measure (no isolated number exists; the reporter's chain needs it to reach 10.8 sigma). |
| #187 | flag: run AOFlagger-style strategies on the port's kernels | quality | L | v0.7.0 | one flagger for MeerKAT and LOFAR; no MeerKAT gain claimed. |
| #399 | flag: flag calibrators at native resolution before averaging them | quality | S | v0.7.0 | antennas lost on the ESO target from 15 of 61 to the native arm's 1 (cal-avg-flag's survival proxy; to confirm with a solve). |
| #188 | calibrate: default solver_flags terms to the terms solved after the bandpass | usability | S | v0.9.0 | no band-edge over-flagging for users who switch the option on; no change at `mode: off`. |
| #189 | flag: merge flag.residual and calibrate.solver_flags into one option | usability | S | v0.9.0 | one documented option instead of two overlapping nulls. |
| #197 | flag: ship ready-to-use strategies, or fetch CARACal's by name and hash | usability | M | v0.7.0 | no external file to find; the most common MeerKAT config becomes one line. |
| #199 | flag: accept one strategy per field role in a single flag stage | usability | S | v0.7.0 | one run instead of two configs; matches CARACal's recipe. |
| #201 | flag: run flagdata pre-steps (shadow, quack, elevation, manual) in the stage | usability | M | v0.7.0 | CARACal's and LCP's whole flagging in one stage and one flag version. |
| #203 | flag: warn when a native-resolution strategy runs on averaged channels | usability | S | v0.9.0 | avoids the showcase's 15-of-61-antenna loss by telling the user before the run. |
| #205 | flag: a `rang-core flagversions` command (list, save, restore, delete) | usability | S | v0.7.0 | no Python needed to undo a flag stage; agents can undo safely. |
| #207 | flag: write an occupancy report per antenna, baseline length, channel, time | usability | M | v0.9.0 | the first diagnostics an astronomer asks for, without CASA `flagdata summary` passes. |
| #323 | config check: check that strategy, LSM and mask files exist | usability (bug) | S | v0.7.0 | today `run` fails at the flag stage start, with exit 1 instead of 2 and a clear "not found" message; nothing is written. The fix moves it to config check (an agent or … |
| #185 | flag: diagnose and close the S-band and A1 cell differences to Tricolour | correctness | M | v0.7.0 | gate 3a met on S band (0 cells) and an exact Tricolour mode. |
| #193 | flag: carry FLAG_ROW into the flag variable on MSv4 stores | correctness (bug) | S | v0.7.0 | no silently unflagged rows on stores converted by rang. |
| #195 | flag: report the two AOFlagger 3.5.0 bugs upstream (owner's say) | correctness | S | v0.9.0 | a correct second oracle for the masked entry above. |
| #181 | flag: add an option to treat input flags as missing in SumThreshold | quality | M | v0.8.0 | if the growth is the main excess, calibrators keep 5-20 points more data (to measure). |
| #186 | flag: detect scan-long antenna-local RFI per antenna (classical task) | quality | M | v0.8.0 | recall of antenna-local RFI at equal false-flag rate (to measure); the port already reaches 0.907 on injections, so the case is real-data occupancy and data kept. |
| #190 | learned: reopen a learned flagger only with new labels and a downstream gate | quality | L | v0.8.0 | none promised; avoids spending another F-cycle on a design that failed seven times. |
| #180 | flag: add a GPU SumThreshold path with flags equal to the CPU path | speed | L | Later | unknown; ships only if it beats the tuned CPU path. |
| #191 | learned: keep autocorrelations in the learned-stage data factory | quality | M | Later | enables an exactly invariant antenna input for any later learned or classical antenna arm. |

### time-series (22)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #223 | lightcurve: image several intervals at once | speed | M | v0.9.0 | 0.3-0.6x lightcurve wall on a 16-thread host (estimate; small snapshots scale poorly within one call); would move T6 from 1.04x to below WSClean. |
| #225 | lightcurve: read blocks of intervals at once, not six getcols per interval | speed | S | v0.9.0 | the read share of the run (to be timed with the existing `seconds["read"]` counter). |
| #227 | lightcurve: estimate sigma from off-source DFT controls without snapshots | speed | S | v0.9.0 | 5-10x for forced-photometry use (measured ratio of `--no-images` to images). |
| #230 | lightcurve: add primary-beam-corrected flux as an option | quality | S | v0.9.0 | fluxes comparable across positions and with catalogues; spectral index not distorted by the beam in dynamic spectra. |
| #231 | lightcurve: report per-point uncertainties beyond the image MAD | quality | M | v0.9.0 | honest error bars where the floor varies over the field (the local rms) and on quiet fields (thermal). |
| #232 | lightcurve: compute variability statistics (V, eta, xi_max) per position | quality | S | v0.9.0 | the first numbers a transient astronomer reads; a false-alarm rate from the controls. |
| #219 | lightcurve: accept several spectral windows and uneven channel groups | usability | M | v0.9.0 | runs on mstransform-split or S-band sub-band data without a re-split. |
| #237 | lightcurve: add a `rang-core run` stage and an MCP tool | usability | M | v0.9.0 | one config from raw MS to light curve; agents can produce light curves for users. |
| #238 | lightcurve: take positions from the model image or a catalogue file | usability | S | v0.9.0 | light curves of every source in a field in one call (the TRON style use). |
| #239 | lightcurve: write plots and tables with units | usability | S | v0.9.0 | readable output without writing a script. |
| #213 | lightcurve: subtract the model that matches the data after selfcal | correctness (bug) | M | v0.7.0 | removes a silent model mismatch from the default chain (size not measured; P1's run arm shows model errors reach several sigma). |
| #215 | lightcurve: choose snapshot size and scale from the data, not 1024 x 4 arcsec | correctness | S | v0.9.0 | no samples dropped at the default; snapshot fluxes at the parity of protocol 3. |
| #217 | lightcurve: refuse or fix the w-stacking snapshot path at the image edges | correctness (bug) | S | v0.7.0 | no 30-40 %-of-peak errors from a documented option. |
| #220 | lightcurve: test thread-count and chunking invariance of snapshots | correctness | S | v0.9.0 | protects the parallel-interval speed-up. |
| #234 | lightcurve: read a real-data control with a known variable or pulsar | correctness | M | v0.9.0 | the first real-data check of the light curve chain; closes T4 and T7 or records them null. |
| #400 | lightcurve: pad GPU snapshots to supported FFT sizes instead of refusing | correctness | S | v0.9.0 | 2.4x per snapshot (6.0 to 2.5 s), usable at protocol-3 accuracy only once the w-stacking edge error is fixed. |
| #228 | lightcurve: report background-referenced flux on real data | quality | M | v0.8.0 | T3a within 0.141 sigma on the real track (to measure). |
| #229 | lightcurve: lower the 16x-thermal residual floor with DD-corrected residuals | quality | L | v0.8.0 | sigma_meas toward a few x thermal; positive/negative ratio from 52 toward 1 (to measure). |
| #233 | lightcurve: build a blind snapshot transient search (scope note first) | quality | L | v0.8.0 | a usable commensal transient search; numbers set by the scope note's gates. |
| #235 | lightcurve: add Stokes Q, U and linear polarisation light curves | quality | M | Later | polarised-burst and pulsar science; no gain claimed before the note. |
| #236 | lightcurve: defer image-plane dedispersion until sub-second dumps are in scope | quality | L | Later | none at today's dumps; recorded so it is not proposed early. |
| #241 | filterbank: read 1, 2 and 4-bit SIGPROC files and PSRFITS search mode | usability | M | Later | the public test data the scope note could not find in SIGPROC become usable. |

### io (35)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #242 | reader: replace the tiled reader's clear-all cache with a sized LRU | speed | S | v0.9.0 | none on today's tile shapes; on a channel-split MS above 64 tiles per row band (e.g. `[4, 32, 64]` tiles on 4,096 channels: 128 tiles per band) each tile is read once … |
| #243 | reader: hint sequential access to the OS (fadvise, FILE_FLAG_SEQUENTIAL_SCAN) | speed | S | v0.9.0 | 0-30 % on cold reads of a chunk (to be measured on dev-cal, nash and glacier); zero on warm reads. |
| #244 | calibrate: read rows in solve order instead of argsort-copying four arrays | speed | M | v0.9.0 | one copy of every large array per chunk less (peak memory of a chunk about 2 x lower in preparation); wall share inside the about 460 s of NumPy preparation on dev-cal, … |
| #245 | selfcal: time GeMClean's apply-on-read at D size, then decide its default | speed | S | v0.9.0 | 0.15-0.7 ks per run on D [E, the note's]; zero for two-round runs. Small; listed because the decision is open, not because the gain is large. |
| #246 | writer: write disjoint tiles from several threads in one process | speed | M | v0.9.0 | apply 1.5-3 x where storage bandwidth allows (to be measured on dev-cal and the w3 cut on nash's disks and glacier's NVMe); also lifts the spool/Dask apply scaling above … |
| #247 | writer: measure and batch the per-chunk flush and fsync | speed | S | v0.9.0 | unknown locally; on network storage possibly 10-30 % of apply and flag write time with small chunks (to be measured on a cluster filesystem when #4's allocation exists). |
| #248 | writer: offer channel-splitting tile shapes for the columns rang adds | speed | M | v0.9.0 | channel-chunked solves read 1/k of the column per chunk (k chunks); 0 for row-wise reads; to be measured. |
| #249 | writer: save a flag version with one read of the MS's FLAG, not two | speed | S | v0.9.0 | one full read of FLAG and FLAG_ROW, and all per-chunk reopenings, per flag-writing stage (flag, calibrate's A steps, apply, selfcal); size to be measured once the time … |
| #253 | msv4: open each partition once per worker instead of per chunk task | speed | S | v0.9.0 | c6x at `chunk_rows: 7` from 402 s towards the 25 s of one-chunk reads; real stores with chunks of a few hundred rows, several x on flag, calibrate and apply. |
| #260 | msv4: measure zarr chunk shape and codec for visibilities and flags | speed | M | v0.9.0 | flags 4-8 x smaller with bitshuffle [E, from the 0/1 bytes], visibilities 10-30 % smaller [E] (noise-like floats compress little); faster cold reads where storage is the … |
| #401 | reader: coalesce tile reads and precompute strides per hypercube | speed | M | v0.9.0 | unknown until (1); if the read is CPU-bound, 1.5-3 x on `read_rows`, so 10-20 % of calibrate on dev-cal (bounded by its 342 s). |
| #416 | calibrate: read MS tiles straight into solve problems in Rust (memory-mapped, fused selection and weights) | speed | M | v0.9.0 | 3-5x faster calibrate (about 1,500 s -> 350-450 s on dev-cal) and over 50 % lower peak RSS (estimate; overlaps the field cache and Df entries). |
| #250 | data: add one scratch directory setting for every temporary file of a run | usability | S | v0.9.0 | no scratch on the MS's filesystem when a fast local disk exists; fewer quota failures. |
| #251 | data: accept `memory_limit_gb: auto` from the booking, cgroup or batch job | usability | S | v0.7.0 | fewer chunk passes on large hosts without editing configs; fewer OOM kills in jobs. |
| #256 | msv4: add a `rang-core convert` command for MSv2 <-> MSv4 | usability | S | v0.9.0 | the round trip (bit-identical on 13 of 13 cases) usable without Python. |
| #258 | msv4: convert the POINTING, SOURCE and STATE subtables | usability | M | v0.9.0 | a converted MS keeps its pointing and source tables, so round trips are complete. |
| #262 | meerkat: add `rang-core ingest` from an MVF archive to an MS with rang's writer | usability | L | v0.7.0 | native Windows and macOS conversion; one pass from the archive into an averaged MS instead of mvftoms then a split (2 x less disk at 4 x channel averaging). |
| #266 | meerkat: make the `[meerkat]` extra install without a C compiler | usability | M | v0.9.0 | `pip install rang-core[meerkat]` on a machine without compilers. |
| #329 | config check: check that the column exists (`image.column`, `flag.column`, `calibrate.model.column`) | usability (bug) | S | v0.7.0 | today flag, calibrate and apply all write the MS (three flag versions saved, CORRECTED_DATA written) before image fails with "has no NOPE_DATA", exit 1, after 8 s. On a … |
| #339 | errors: one wording for a missing path | usability | S | v0.9.0 | clearer first-run errors. |
| #340 | errors: no Python tracebacks for I/O faults in pipeline commands (audit row 12) | usability (bug) | S | v0.7.0 | no tracebacks for data problems. |
| #363 | io: `rang-core split`/`average` for MeerKAT 4k/32k data before the chain | usability | M | v0.7.0 | no CASA needed before rang; this is the first step every user runs. |
| #403 | io: report bytes read and written per stage and per term | usability | S | v0.9.0 | every profile answers "I/O or compute" without py-spy; feeds the reader entries. |
| #254 | msv4: check GeMClean's memory estimate and limit on a store | correctness | S | v0.9.0 | a store image is refused with the figure instead of being killed by the OOM killer. |
| #270 | ms: test reader and writer on tables past 4 GiB files and 2^31 cells | correctness | S | v0.9.0 | no silent offset overflow on long tracks (a 10.6 h full-resolution track is about 4e10 cells). |
| #375 | oracles: archive-free MS reader error tests (audit row 24) | correctness | S | v0.9.0 | reader error paths tested on every push. |
| #378 | fuzz: the binary table readers (aipsio, ISM, tiled, multifile, blosc) | correctness | M | v0.9.0 | no panics or UB on corrupt data; clean refusals. |
| #379 | fuzz: catch panics in `MsTable` methods (audit row 20, re-verified open) | correctness (bug) | S | v0.7.0 | a corrupt table gives a clean error, not a crashed pipeline. |
| #381 | numerics: reject NaN and Inf in uvw, visibilities and weights at ingest (audit row 17, partly open) | correctness (bug) | S | v0.7.0 | no silent DC spikes or NaN images from a bad row. |
| #382 | numerics: WEIGHT_SPECTRUM presence checked on row 0 only (audit row 16) | correctness (bug) | S | v0.7.0 | weights are never silently dropped. |
| #386 | parity: flag-version names that differ only in case (audit row 21) | correctness (bug) | S | v0.7.0 | no silent overwrite of a backup. |
| #387 | parity: read text files as `utf-8-sig` (audit row 22, re-verified open) | correctness (bug) | S | v0.7.0 | Windows-edited inputs work. |
| #402 | writer: take casacore's fcntl lock on macOS too | correctness (bug) | S | v0.7.0 | data safety on macOS (no measured speed effect). |
| #264 | meerkat: run the flag stage straight from the MVF chunk store | speed | L | Later | one full read of the raw data saved per track when flagging precedes averaging on ingest; to be measured on a public block. |
| #268 | ms: read Dysco-compressed columns | usability | M | Later | LOFAR MSs readable without conversion; no effect on MeerKAT. |

### infrastructure (68)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #286 | executor: send KCROSS, Xf, Df, F and the selfcal solve through the executor | speed | M | v0.9.0 | calibrate on dev-cal at `processes 4` towards the 1.65 x that `chunk-api-3` measured for the replayed terms (S(8) 1.65 on calibrate), applied to the remaining about … |
| #291 | executor: keep spool and Dask workers' extension and opened tables warm | speed | M | v0.9.0 | one-worker overhead from 1.17 towards 1.05; flag from 1.44 towards 1.1 (on the multinode-2 fixture). |
| #295 | heavy_lock: let a hold shrink its memory booking after its peak phase | speed | M | v0.9.0 | on the lock-lend example, 125 GB released by H once its peak phase had passed; the head would also need H to rebook its slots (H lent 24 at about 1.8 cores sustained), … |
| #297 | heavy_lock: backfill on declared durations instead of a drain timer | speed | M | v0.9.0 | short jobs no longer wait behind wide heads; the head's start not delayed. |
| #299 | check: compile rang-core once per check, with a fast profile for test builds | speed | S | v0.9.0 | cold quick check 919-1,500 s to about 500-700 s [E] (one optimised compile of rang-core less, parallel codegen); warm checks unchanged; measured with the existing … |
| #305 | ci: build the extension once per push and share it between jobs | speed | S | v0.9.0 | one extension compile less per push on Linux (about 3-5 min of runner time); docs starts its notebooks earlier. |
| #310 | bench: reuse one working copy per fixture instead of a full copy per arm | speed | S | v0.9.0 | per arm, the copy of DATA and weights saved (about two thirds of dev-cal's 43 GB [E]) and most of the per-stage hashing; minutes per arm on nash. |
| #311 | bench: mirror the dev fixtures to the Windows host | speed | S | v0.9.0 | Windows regressions and Windows-only I/O costs measured; same-host pairs during the day. |
| #404 | executor: run independent fields' image and selfcal as parallel tasks | speed | M | v0.9.0 | near-linear in the number of fields up to the host's memory (two fields at 8 threads each on a 16-core host rather than one at 16); to be measured on a two-field cut. |
| #406 | bench: run the dev fixtures on main nightly and keep a history | speed | M | v0.9.0 | regressions found within a day; a measured trend for the release notes instead of one paired run. |
| #407 | bench: script the full-size release timings that 0.5.0 promised | speed | M | v0.7.0 | the release notes state measured full-size times for the first time since 0.4.0; the cut-to-full extrapolations (e.g. "D from 50.7 h to 15-20 h [E]") get checked. |
| #421 | build: fat LTO and PGO for the shipped wheels | speed | S | v0.7.0 | 6-12 % across Rust kernels in shipped wheels (estimate). |
| #278 | run: resume calibrate by term and selfcal by round after a kill | usability | M | v0.9.0 | a kill late in calibrate or in selfcal round 2 costs only the unfinished item (on D's 0.4.0 walls up to about 10 h saved per incident). |
| #282 | run: refuse a stage that will not fit the disk or quota before it writes | usability | S | v0.9.0 | no gate run lost hours into a stage to a full disk. |
| #284 | run: add `rang-core clean RUN` for intermediate columns, versions and scratch | usability | M | v0.9.0 | hundreds of GB back per finished track without hand work; safe defaults. |
| #289 | executor: accept `processes` and `threads: auto` from the booking or batch job | usability | S | v0.7.0 | the 1.65-4.26 x of the chunk and Dask executors (chunk-api-3, multinode-4) without config edits. |
| #309 | bench: publish a dev fixture that contributors and CI can run | usability | M | v0.9.0 | any contributor or agent gets the byte-identity answer in 10-20 min on a laptop. |
| #312 | profile: time read, prepare, solve and write per calibrate term | usability | S | v0.7.0 | every calibrate run answers where its time went; no py-spy needed for the common case. |
| #313 | profile: write one trace for a whole run (Rust spans and Python stages) | usability | M | v0.9.0 | parallel-efficiency questions (idle threads, serial sections, I/O waits) answered from one file; feeds the lock utilisation and executor entries. |
| #317 | install: publish an OCI container image beside the Apptainer definition | usability | S | v0.9.0 | one command for cluster users, and the precondition for a cult-cargo cab. |
| #324 | config check: report every problem at once, not only the first class | usability | S | v0.7.0 | users fix their configuration in fewer passes; the claim in the docs becomes true. |
| #325 | config check: suggest the nearest key or value instead of listing all of them | usability | S | v0.9.0 | the typo fix is on the first line of output. |
| #330 | config check: estimate memory, disk and time for the whole run | usability | M | v0.9.0 | no hours lost to OOM or quota kills; the user sees cost before running. |
| #331 | config check: range-check every number (correctness audit row 13, still open) | usability | S | v0.9.0 | refuses out-of-range values that run and fail late, or quietly give odd images. |
| #332 | config check: machine-readable output (`--json`) with structured refusals | usability | M | v0.9.0 | agents and the MCP server can fix configurations without parsing; consistent CLI output. |
| #336 | CLI: override a key from the command line (`--set image.niter=1000`) and pick stages | usability | S | v0.9.0 | quick experiments and agent runs without file edits. |
| #337 | CLI: `--dry-run` for `run` prints the plan without writing | usability | S | v0.9.0 | users see what a resume will do before it runs. |
| #338 | CLI: progress, ETA and a one-line summary at the end of each stage | usability | S | v0.9.0 | an astronomer knows within a minute whether a stage is sane. |
| #342 | reports: an HTML and JSON QA report per run (`rang-core report RUN`) | usability | M | v0.7.0 | replaces CARACal's diagnostic plots and reports for a first look; the most requested thing after an image. |
| #343 | reports: put a science summary into the receipt's `verdict` | usability | S | v0.9.0 | an agent or a tester sees whether a run is plausible from one file. |
| #345 | live view: write the event record (`events.jsonl` plus snapshots) proposed in live-view-scope | usability | M | v0.9.0 | progress, not only liveness, for every reader; the basis of the report and the browser view. |
| #346 | live view: `rang-core view`, a local web page over the record | usability | M | v0.9.0 | follow a 2-hour selfcal from a browser. |
| #347 | watch: MCP tools for events and snapshots | usability | S | v0.9.0 | agents can judge a run while it is running. |
| #356 | MCP: job cancel, image preview and table summaries | usability | S | v0.9.0 | an agent can stop a bad run and judge images and solutions. |
| #357 | MCP: stages and overrides on the `run` tool; a configuration-writing tool | usability | S | v0.9.0 | an agent can drive the chain end to end with MCP alone. |
| #360 | Stimela: selfcal, lightcurve, mask and gemclean cabs, and contribute them to cult-cargo | usability | S | v0.9.0 | rang drops into existing Stimela recipes. |
| #361 | Stimela: run the Stimela 2 recipe test in CI (Ninja already runs there) | usability | S | v0.9.0 | the recipes don't rot between releases. |
| #364 | run: name the changed keys when a finished stage is refused | usability | S | v0.9.0 | the user sees what changed. |
| #424 | run: `rang-core auto <ms>` data probe and a calibration health check before apply | usability | M | v0.9.0 | multi-hour apply/image/selfcal runs on broken solutions avoided; agent fault-recovery tasks pass. |
| #272 | run: mark a finished stage stale when the code that made it changed | correctness (bug) | S | v0.7.0 | no mixed-version run directories without a warning. |
| #274 | run: include the contents of referenced files in the stage hash | correctness (bug) | S | v0.7.0 | edited catalogues, masks and strategies are never silently ignored. |
| #276 | run: detect an MS changed outside rang between stages | correctness | M | v0.9.0 | external edits reported before they mix into results. |
| #280 | run: keep one receipt per stage across a resumed run | correctness (bug) | S | v0.7.0 | resumed runs score as uninterrupted ones when their outputs are the same. |
| #293 | executor: test apply's recovery after a worker is killed mid-task | correctness | S | v0.9.0 | the recovery claim covers every stage. |
| #303 | ci: run the full matrix weekly against the latest dependencies | correctness | S | v0.9.0 | dependency breakage found before a user hits it. |
| #307 | ci: freeze a Windows-Linux tolerance for images and check it in CI | correctness | M | v0.9.0 | a stated cross-platform bound instead of "differs in every file". |
| #314 | receipts: count child processes' CPU and memory | correctness | S | v0.9.0 | receipts and tool-timings rows that state the real CPU and memory of a stage. |
| #315 | receipts: record dependency versions, IERS data and CPU features | correctness | S | v0.9.0 | a receipt names everything that can change a polarisation result. |
| #365 | CI: run the tests workflow on pushes to main (no full pytest on merge commits) | correctness | S | v0.9.0 | catches Linux-only and merge-interaction failures within ~15 min of a push. Today they surface at the next branch push or at release. |
| #366 | CI: a nightly oracle job (CASA, WSClean, QuartiCal, casacore) on public runners | correctness | M | v0.9.0 | oracle regressions found within a day instead of at the next coordinator full check. Contributors' pull requests get oracle coverage. |
| #367 | gates: extend the gain-hash gate into an output-hash gate for every stage on A1 small | correctness | S | v0.7.0 | every behaviour change is caught in CI on every push, not only on the owner's host. |
| #368 | gates: make GPU parity unable to pass silently (audit section 4 item 1, still open) | correctness (bug) | S | v0.7.0 | the AGENTS.md rule that every GPU path has a CPU path with the same result within a written tolerance becomes checked, not assumed. |
| #369 | gates: put the Lean proofs in CI | correctness | S | v0.9.0 | the proofs stay checked. |
| #370 | gates: macOS in the tests matrix (docs audit L8, still open) | correctness | S | v0.9.0 | platform bugs on the third supported OS are found (the table-lock gap below is one). |
| #371 | gates: list which tests skip, and why, in every full check, and fail on new skips | correctness | S | v0.9.0 | coverage cannot drop silently; 161 skips become a reviewed list. |
| #372 | gates: measure line coverage (Python and Rust) and publish it per module | correctness | S | v0.9.0 | test effort goes where coverage is lowest; row 25-style gaps are found mechanically. |
| #373 | tools: `heavy_lock.py run` on Windows resolves `bash` to WSL and fails on relative executables | correctness (bug) | S | v0.7.0 | no lost lock waits. |
| #374 | oracles: extend the audit's stage map to the stages added since 2026-11-13 | correctness | S | v0.9.0 | a reviewer sees which stages are oracle-gated in CI, locally or only by note. |
| #385 | parity: compare the five wheels' e2e outputs against each other | correctness | S | v0.9.0 | platform drift in a release is caught at build time. |
| #388 | config: a test that every refusal is raised before anything is written | correctness | S | v0.7.0 | the "refused before writing" promise is enforced for every class. |
| #390 | reproducibility: a thread and process determinism matrix for every stage | correctness | S | v0.7.0 | parallelism changes cannot change results unseen. This guards the speed work (k-parallel, sd-parallel, conv-channel-parallel). |
| #391 | reproducibility: a receipt-replay command (`rang-core replay RECEIPT`) | correctness | M | v0.9.0 | anyone can verify a published result from its receipt; the basis of science claims. |
| #405 | ci: schedule a GPU parity job on glacier | correctness | S | v0.9.0 | the GPU path stays within its written tolerance between releases (AGENTS.md: every GPU path has a CPU path with the same result within a written tolerance). |
| #410 | heavy_lock: treat ERROR_ACCESS_DENIED as alive on Windows and make `status` read-only | correctness (bug) | S | v0.7.0 | no silent lock destruction by concurrent agents on Windows. |
| #423 | tests: metamorphic gates for adjointness, RIME gauge, feed angle and shift equivariance | correctness | S | v0.7.0 | convention regressions caught on every pull request without oracles. |
| #301 | check: split rang-core into crates that compile in parallel | speed | L | Later | incremental release builds after a one-module edit 2-4 x faster (to be confirmed by `--timings`); cold builds faster through crate-level parallelism. |
| #320 | install: conda-forge recipe and a KERN package | usability | M | Later | install beside the existing radio stack without pip in a conda environment. |
| #422 | licence: clean-room MIT gridder from the analytic ES kernel, and a two-agent protocol for the table writer | correctness | L | Later | roughly halves the MIT clean-room schedule (estimate). |

### docs (22)

| Issue | Title | Kind | Effort | Release | Expected gain |
| --- | --- | --- | --- | --- | --- |
| #139 | weighting: Document robust conventions across imagers (Briggs, Obit, CASA) in the how-to | usability | S | v0.9.0 | avoids mismatched comparisons. |
| #164 | usability: Fix the gemclean help text (garbled `-reorder`/`-temp-dir` block, a broken message) | usability (bug) | S | v0.7.0 | correct help for users and agents (MCP reads it). |
| #209 | docs: update the flagging how-to for F6-F8, MSv4 and averaged data | usability | S | v0.9.0 | fewer wrong configs; agents answering from docs give current facts. |
| #211 | docs: add a real-data flagging notebook with before/after occupancy | usability | M | v0.9.0 | astronomers see what rang's flagging does on their kind of data. |
| #240 | docs: add a how-to page for light curves and dynamic spectra | usability | S | v0.9.0 | fewer biased light curves from misuse. |
| #316 | install: make the quickstart work from `pip install rang-core` with no Rust | usability | S | v0.7.0 | a new user is running in about 1 minute (the quickstart's own run was 4.7 s generate plus 11.1 s run, measured below). Today they need a Rust toolchain install first, … |
| #318 | install: a troubleshooting section and a doctor command | usability | S | v0.9.0 | bug reports carry the build in one paste. Testers (Killick) currently report without it. |
| #319 | install: drop the no-op `imaging` extra from the recommended install lines | usability | S | v0.9.0 | fewer questions; a one-line install for a full user set-up. |
| #321 | install: a "verify the install" step runs a 10 s self-test, not only `--version` | usability | S | v0.9.0 | install faults surface before the user's first real MS. |
| #333 | config: `--help` text for `config check --all` is wrong | usability (bug) | S | v0.7.0 | the documented feature exists. |
| #335 | config: drop `research/…` paths from user-facing key comments | usability | S | v0.9.0 | a readable starter file (241 lines today). |
| #341 | defaults: name the band and the decision in the scope warning | usability | S | v0.7.0 | users with UHF data (the testers' RCW57 and rho Oph) are not turned away by a stale sentence. |
| #344 | docs: fix `check-results.md` (stale E3 line, a FLAG read that runs out of memory) | usability (bug) | S | v0.7.0 | correct docs; no OOM from following them. |
| #348 | concepts: pages for calibration terms, polarisation, self-calibration and weighting (docs audit L6) | usability | M | v0.9.0 | astronomers new to MeerKAT can read the "why" without the research notes. |
| #349 | tutorials: a real-data end-to-end tutorial on a public MeerKAT block, including selfcal | usability | M | v0.9.0 | the path testers ask for, on public data. |
| #350 | tutorials: notebooks for light curves, UHF and full polarisation through `rang-core` | usability | M | v0.9.0 | shipped features are findable. |
| #351 | examples: separate user examples from ~350 research scripts | usability | M | v0.9.0 | a newcomer finds the two examples. |
| #352 | docs: a "for WSClean users" page on gemclean option coverage | usability | S | v0.9.0 | WSClean users move with no trial and error. |
| #354 | migration: a "for oxkat users" page mapping 1GC, 2GC and 3GC steps | usability | S | v0.9.0 | oxkat users can migrate. |
| #355 | docs: installation page split into user install and developer build | usability | S | v0.9.0 | a two-screen install page. |
| #358 | MCP: resources and prompts (docs and skills served over MCP) | usability | S | v0.9.0 | any MCP client gets rang's procedures and limits; this is the "agentic radio astronomy" aim (vision.md). |
| #359 | skills: test that each skill's commands still run | usability | S | v0.9.0 | skills don't drift from the CLI. |

## For the coordinator

- Filing log: `outputs/improvements/filed.tsv` (entry key to issue number).
- Merged duplicates and resolved release conflicts are listed above; overrule by moving the milestone.
- The open owner decisions above are the only blockers named by the backlog (the comparator was
  decided 2026-12-09).
