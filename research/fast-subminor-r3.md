# `-fast-subminor` on the held-out L-band field (#430 R3)

2026-12-23. **Frozen plan, before any run with the option on R3.** Owner Claude
(glacier); reviewer Codex. This is a second dataset for a possible change of
default; it decides no default. The default, and #633 arm C, are Gijs's.

> **Provisional (added 2026-12-25, after the result).** #674: with `-fast-subminor` a fresh, deep, unmasked image on the gemclean
> fixtures diverged to −7.41 Jy of model flux (3.44 Jy without the option), and the residual audit disagreed with the fast picks
> by up to 0.85 Jy. Until that cause is known, the `-fast-subminor` speed figures (0.980 on R3 here, RF/R wall 0.792 on R0s in
> [fast-subminor-depth.md](fast-subminor-depth.md)) are provisional. The nash records show no start model, no FITS mask and no
> zero continued gain (#675) in any RF image of R3's RF arms, of the R0s depth run or of the 3.8 check's rF runs, and total model flux
> (flux_m1, flux_bdsf) was within its bounds here; an audit disagreement inside a run whose bounds passed cannot be ruled out
> from these records.

## Why

[#633 step 1](compact-subminor-633.md) on R0s image 1 (nash, main `000d234f`):
`-fast-subminor` (F) cut deconvolution CPU to 0.144x and whole-image CPU to
0.527x of R, with every T2 image bound against WSClean 3.7 met (model flux
1.00028, restored-difference rms 0.024 σ_W). That is one image of one field.
R3 is the held-out L-band block of [caracal-compare-430](caracal-compare-430.md)
(capture block 1743335366, WD40 field, Amendment 4 there), the paper's held-out
row. Its selfcal imaging ([rang-selfcal-r3.yaml](results/caracal-compare-430/rang-selfcal-r3.yaml))
is Högbom, `mgain 0.9`, `-major-iteration-mode single`, as R0s, so the option
applies (core/src/gemclean/cli.rs refuses it only with `-multiscale` or without
`-mgain`/`-minor-to-threshold`).

## Arms

All on nash, exclusive lock, one process at a time, inputs copied into this
plan's own run root.

- **R**: snelkat 0.7.0 as released, `rang-selfcal-r3.yaml` unchanged (the
  #430 R arm).
- **RF**: R plus `-fast-subminor` appended to `image.extra_args`, same build.
- **Q(3.8)**: #430's Q arm (QuartiCal + WSClean) with WSClean 3.8 from the
  SIF of [g7-nash §10](g7-nash.md) (SHA-256 recorded there).
- **Q(3.7)**: only if the 3.8 check (g7-nash §10.1–10.2) shows WSClean 3.7 and
  3.8 give different images or ratios on R0s; then the same reading is repeated
  against it.

One run per arm for the image bounds (the pipeline is deterministic at fixed
thread count; the R arm is checked byte-identical against #430's archived R3 R
products where they exist). Then R, RF in the order R RF, RF R, R RF for cost.

## Frozen bounds

RF must meet all of these on R3's final image:

1. **The five #430 image bounds** (Table 4's), read by
   [bounds.py](results/caracal-compare-430/bounds.py) `read` with R3's frozen
   `bounds.json`, RF against Q(3.8): q1_f, q2, flux_m1, flux_bdsf, imgdiff.
2. **The six T2 bounds** of [#633 §4.2](compact-subminor-633.md) against the
   Q(3.8) WSClean image: mask-finishing iteration equal, major cycles within
   one, total model flux within 1 %, restored-difference rms ≤ 0.10 σ_W within
   0.95°, σ and restored peak within 1 %.

The same readings are reported for R against Q(3.8), and for RF against R.

## Cost (reported, not gated)

Deconvolution CPU, whole-image CPU, selfcal-chain CPU, wall and peak RSS,
RF/R medians and ranges over the three pairs, and against Q(3.8); resyncs by
cause and full rebuilds from the run reports.

## Decision

- **Pass**: RF meets every bound in 1 and 2. Recorded as the second dataset
  for `-fast-subminor`; the default question goes to Gijs with both datasets.
- **Fail**: any bound missed. Recorded here with the measures; the option stays
  off and the default question does not go forward on this evidence.
- A failed or non-finite run is a fail, not a rerun. Anything missing is
  "not decided".

## Order

After the WSClean 3.8 check and the private test now queued on nash. Results,
run root, commands and hashes are appended below under a dated heading.

## Amendment 1 (2026-12-24, before any run of this plan): R3's identity, inputs and harness

Written on glacier at about 07:25 SAST, before anything of this plan has run on nash. No
bound, arm or decision rule above changes. Items 1 and 2 correct references; items 3-5 fix
choices the plan leaves open, labelled as choices.

1. **Identifier correction.** "Capture block 1743335366, WD40 field, Amendment 4" above is
   wrong. #430 amendment 5 replaced 1743335366 before any fetch (a month to restage), and
   R3 as run is **capture block 1752217944** (`1752217944_sdp_l0`, target ACJ0343M3917,
   J0408-6545 and J0440-4333; #430 amendment 5, 13.5, `rows.json` R3). The plan's
   `rang-selfcal-r3.yaml` is that block's configuration, so the arms are unchanged.
2. **R3's frozen `bounds.json`** is `R0s/post/bounds.json` (SHA-256 `d70f8520…7e26`,
   #430 amendment 9 and 13.3): Q1 F 0.001, Q2 0.015, flux M1 0.002, flux PyBDSF 0.002,
   image difference 0.10σ. It is copied into the run root and checked by SHA-256.
3. **R3's selfcal inputs no longer exist** (choice). The #430 R3 run root
   (`20261219-caracal-compare-R3`, 12 G) keeps no `R/target.ms`, `R/run.ms` or
   `Q/run.ms`; only the converted MS (`20261214-caracal-compare-R3/ms/1752217944.ms`,
   195 G) is left. The shared upstream is therefore replayed exactly as #430 made it:
   `onegc.sh` runs r.sh's R3 steps (stage copy, `rang-core run` with `rang-r3.yaml` and
   the e2n flag strategy, CASA split, CASA initweights) with #430 R3's build `59f73c17`
   (a copy of R2's `venv-single`, `BUILD_COMMIT` checked). Checked against #430's
   receipts: the flag summary's `flag_sha256` (`28acc7c1…644c`) and the caltables' file
   hashes (read from #430's run root during preparation). The working copy is removed
   once `R/target.ms` exists; then every arm makes its own `run.ms` from `R/target.ms`
   with `prep.py arm`, the command r.sh and q.sh use (held-out channels flagged), so Q
   and R start from the same visibilities. The tree hashes of R's and Q's `run.ms` are
   recorded.

   **3a. Check of the replayed `R/target.ms` before any arm (added 2026-12-24 08:10 SAST
   at the coordinator's request, before any run; replaces the earlier sentence that a
   difference would be reported and the run continued).** #430's receipts record no hash
   of `R/target.ms` and no DATA checksum. What they record: the FLAG cells of
   `R/target.ms` and their flagged fraction (`R3/run/post/gainflag.json`: 9,289,728,000
   cells, 0.6268068955302029), the flag stage's `flag_sha256` on the full MS
   (`R-flag-summary.json`), and, in #430's run root, the caltables that make
   `CORRECTED_DATA`, from which the split's DATA is taken. `fingerprint.py` reads
   `R/target.ms`'s FLAG as gainflag.py does (rows, cells, the flagged count exactly);
   the flag hash and every caltable file hash are compared too. **All must be equal; any
   difference stops the chain before any arm** (`onegc-differs.json`) and writes DONE
   with the reason, because the frozen `bounds.json` and #430's archived products would
   then not be comparable. As a stand-in for the missing DATA checksum the replay's file
   hashes of `R/target.ms` are recorded for later replays (no reference to compare with).
   The selfcal receipt's `run.ms` listing (91 files, 112,794,734,681 B) is size and mtime
   based and was taken after two aborted attempts had opened that MS, so it is reported,
   not compared.
4. **Disk.** From #430 R3's quota log, the upstream peaks at about +585 G (working copy
   448 G plus `target.ms` about 137 G), each arm's `run.ms` about 145 G plus 75-100 G of
   columns, each score MS 246 G. With the 9,500 G cap the chain waits up to 2 h after the
   WSClean 3.8 marker for 600 G of headroom, else it writes DONE and stops with nothing
   run. Every removal is of this root's own scratch, by exact path, logged in
   `logs/removed.log`.
5. **Harness** (`results/fast-subminor-r3/`: `r3rf.py`, `onegc.sh`, `arm-r.sh`, `rfr.sh`,
   `chain.sh`):
   - **Builds.** R and RF: snelkat 0.7.0, the public PyPI wheel (SHA-256 `7b007ed7…9bc0`),
     fresh uv venv with cpu-430's pins, `snel selfcal`; RF's configuration is R's with
     `"-fast-subminor"` appended to `image.extra_args` (all three images). Q(3.8):
     caracal-compare-430 `q.sh` unchanged, its WSClean taken from the 3.8 SIF
     (SHA-256 `37924c26…7877`) by setting `CASA`; QuartiCal from the formats SIF as #430.
     Scoring: `post.sh` stages `q` (Q(3.8): cat-Q, sources, Q1 with Q's mask) and `rq`
     (R, RF), with #430's scoring images (WSClean 3.7 in the CASA SIF for the Q1
     predictions), all copied into the run root.
   - **Binding.** Node 1's 16 cores, `numactl --membind=1` for R and RF (as #633 step 1);
     `--preferred=1` for Q, whose #430 peak RSS on R3 (198.6 GB) is close to node 1's
     252 GB. 16 threads everywhere, as #430 R3. Each run: own `run.ms`, then the MS and
     the arm's program files read in full (cpu-430), then measured by cpu-430's
     `sampler.py` on core 0 inside one exclusive hold. R and RF run with
     `SNEL_GEMCLEAN_TRACE` and `SNEL_WGRIDDER_TIMING` (as #633 step 1).
   - **Final image** is selfcal's `final` image (R, RF) and Q's image 3.
   - **The five #430 bounds**: `bounds.py read` on post.sh's files, RF against Q(3.8) and
     R against Q(3.8); RF against R by post.sh's `pair()` with RF in R's file names and R
     in Q's, the Q1 F files of the two arms, `bounds.py read` (reported only).
   - **T2 bounds**: #633 step 1's parse (GeMClean's `auto-mask: threshold reached in major
     iteration`, the report's `major_cycles`; WSClean's `Auto-masking threshold reached`
     and `major iterations were performed`) and post.sh's `imgdiff` (0.95°).
   - **Cost**: deconvolution CPU is attrib.py's `gemclean: deconvolution (minor+resync)`
     summed over the three images; whole-image CPU all `gemclean:` components of the
     three images; selfcal-chain CPU the sampler's CPU of the whole run; wall and peak RSS
     the sampler's. Q's WSClean log is not line-buffered in q.sh, so Q's split by
     component is approximate; its totals are not. Resyncs by cause and full rebuilds
     (`work.full_scans`) from each image's report.
   - **Validity** (cpu-430's rule): a run with mean neighbour load over 4 cores is kept,
     marked invalid for cost and repeated (at most three tries). A failed run is a result,
     not repeated.
   - **Byte identity** (reported, not a bound): R's FITS against #430 R3's R summary. R
     here is 0.7.0 and #430's was `59f73c17`, so a difference is expected to be possible
     and is not a fail. The cost runs' FITS against the image runs'.
   - **Q(3.7)** is not in the chain; it runs only if the WSClean 3.8 check shows that the
     versions differ, on the coordinator's word.
   - **Order**: R, RF, Q(3.8) (image runs, which give Q's cost too), the posts, then
     R RF, RF R, R RF.

## Run of 2026-12-24 (nash): stopped at the upstream check, nothing of the arms run

**Not decided.** The chain stopped at amendment 1's item 3a before any arm ran. No R, RF
or Q(3.8) run exists, and no bound or cost is measured.

- The WSClean 3.8 check's DONE was seen at 13:00:08 SAST. Preparation passed (receipt
  `results/fast-subminor-r3/receipts/prep.json`): build `59f73c17` copied; CASA, formats and
  3.8 SIFs SHA-256-checked (3.8 `37924c26…7877`); 0.7.0 wheel `7b007ed7…9bc0`; both
  0.7.0 configurations valid; `bounds.json` `d70f8520…7e26`.
- Upstream replay 13:00:36-14:23:08 (4,652 s; stage 514 s, `rang-core run` 3,396 s,
  split 659 s, initweights 83 s; peak RSS 101.8 GiB; shared 16-slot hold). Quota peaked at
  9,483 G (the working copy's `.flagversions`, 72 G, was not in amendment 1's ledger).
- **Checks against #430 R3:** `R/target.ms` 2,268,000 rows, 9,289,728,000 FLAG cells,
  5,822,865,568 flagged (0.6268068955302029): **equal**. Flag stage `flag_sha256`:
  **equal** (flagged after 0.631497052288923 in both). Caltables: every CASA table file
  **equal**; the one differing file is the calibrate stage's `summary.json`, whose
  differences are only step timings, the time-stamped flag-version names
  (`rang_calibrate_20261219T115254Z` against `…20261224T112755Z`) and run-root paths.
- **Why it stopped (harness fault, post hoc diagnosis):** `onegc()` hashed the whole
  `run/calibrate` directory, so the stage's own `summary.json` (timings, timestamps,
  paths) was compared as if it were a caltable. By the rule as written the chain stopped,
  wrote `nash:~/rang-data/outputs/20261224-r3rf/DONE` ("STOPPED at onegc") and ran
  nothing further. Per the coordinator, the mismatch is reported before anything else is
  tried; resuming (comparing caltable files only, and starting from the kept
  `R/target.ms`) needs a dated amendment and the coordinator's word.
- Kept on nash: `R/target.ms` (replayed, checked), `ref/target-tree-sha256.json`,
  `env/`; `R/1752217944.ms.flagversions` (72 G, scratch of the removed working copy) is
  still there. Quota after: 9,045-9,051 G.

## Amendment 2 (2026-12-24, post hoc: after the stop above, before any arm): item 3a on the table files, resume on the kept replay

Post hoc: written after the stop at item 3a was read, on the coordinator's word
(2026-12-24, after the 14:23 stop). No bound, arm or decision rule changes.

- **Item 3a, changed.** The caltable comparison covers the calibration tables' own files
  (every file inside the tables `B1 B2 F F.append G1 G2 Gs1 K1 K2 Ks1 Ks2`) by SHA-256.
  The calibrate stage's `summary.json` beside them is compared field by field instead
  (`summary_diff` in `r3rf.py`, written to `ref/calibrate-summary-diff.json` and the
  receipts); each differing field is classed as a timing, a time-stamped flag-version name
  (`rang_calibrate_YYYYMMDDTHHMMSSZ`), a run-root path (equal once #430's and this root
  are substituted), or other. **Any "other" field stops the chain** and is reported. The
  `R/target.ms` fingerprint and the flag hash are compared again as before.
- **What the stop already showed** (`onegc-differs.json`, kept as the record of the stop):
  `R/target.ms` rows, FLAG cells and flagged count equal; `flag_sha256` equal; flagged
  after 0.631497052288923 in both; every caltable file equal; `summary.json` differing
  only in step timings, flag-version names and paths. The data result is unchanged.
- **Resume.** `chain2.sh` runs `r3rf.py recheck` (item 3a as changed, on the kept
  `R/target.ms`; no replay, no wait) and then the arms exactly as `chain.sh`, queued
  normally under heavy_lock. Q(3.7) is not run (the 3.8 check's own 3.7 arms are read by
  the coordinator).
- **Disk.** Peaks before each step: an arm's `run.ms` about 145 G plus columns, under
  260 G (`need(260)`); a score MS 246 G; from about 9,024 G. Under the 9,500 G cap, so
  `R/1752217944.ms.flagversions` (72 G, created 2026-12-24 14:00:50 by this run's
  `rang-core run` on the removed working copy) is not needed for room and is kept. No arm
  can restore flags from it: every arm's `run.ms` is a `prep.py arm` copy of `R/target.ms`,
  which does not carry it.

## Run of 2026-12-24/25 (nash): resumed under amendment 2. **Pass**

**Pass** under the frozen rule. RF meets all five #430 bounds and all six T2 bounds
against Q(3.8) on R3's final image. R meets them too. This is the second dataset for
`-fast-subminor`; the default question goes to Gijs with both datasets.

- **Run root** `nash:~/rang-data/outputs/20261224-r3rf/`, harness `9c43d539`, chain
  `chain2.sh`. Recheck passed at 17:06 SAST. Every run rc 0, each on its first try. Mean
  neighbour load 0.28-0.36 cores, p95 at most 0.89, so every run is valid for cost.
  `DONE` ends with `CHAIN-DONE` (08:28:55 on 2026-12-25). Receipts are in
  [receipts/](results/fast-subminor-r3/receipts/): `score.json`, `score.out`,
  `score-image.out`, `chain.log`, `DONE`, `onegc.json`, `calibrate-summary-diff.json`,
  the selfcal configs, and `run-20261224-receipts.tar.gz` (every arm's
  result/provenance/attrib and the posts' JSON).
- **Upstream replay (1GC), separate from the arms.** 4,652 s on 2026-12-24 13:00-14:23
  (stage 514, run 3,396, split 659, weights 83), peak 101.8 GiB. The 2026-12-24
  section above gives the details.

### Bounds against Q(3.8) (final image)

| | q1_f (±0.001) | q2 (±0.015) | flux_m1 (±0.002) | flux_bdsf (±0.002) | imgdiff (≤0.10) |
| --- | --- | --- | --- | --- | --- |
| RF | 0.999764 | 0.999840 | 1.000002 | 0.999996 | 0.0340 |
| R | 0.999563 | 0.999658 | 1.000155 | 1.000103 | 0.0418 |
| RF vs R (reported) | 1.000201 | 1.000182 | 0.999851 | 0.999927 | 0.0320 |

| T2 | mask iter. | majors | model flux ratio | diff rms / σ_W (0.95°) | σ ratio | peak ratio |
| --- | --- | --- | --- | --- | --- | --- |
| RF | 3 = 3 | 5 = 5 | 1.00062 | 0.0340 | 0.99984 | 0.99995 |
| R | 3 = 3 | 5 = 5 | 1.00050 | 0.0418 | 0.99967 | 0.99990 |
| RF vs R (reported) | 3 = 3 | 5 = 5 | 1.00012 | 0.0320 | 1.00018 | 1.00005 |

### Cost (reported, not gated)

Three pairs, run in the order R-c1, RF-c1, RF-c2, R-c2, R-c3, RF-c3. Each ran exclusive
on nash node1 (16 cores).

| | RF/R median | RF/R range | R median (s, GB) | RF median (s, GB) | RF/Q(3.8) | R/Q(3.8) |
| --- | --- | --- | --- | --- | --- | --- |
| deconvolution CPU | 0.470 | 0.468-0.474 | 2,433.9 | 1,146.9 | 4.33* | 9.20* |
| whole-image CPU | 0.908 | 0.902-0.909 | 14,043.4 | 12,754.8 | 0.667 | 0.734 |
| selfcal-chain CPU | 0.960 | 0.958-0.960 | 32,560.4 | 31,261.0 | 0.812 | 0.846 |
| wall | 0.980 | 0.980-0.981 | 4,167.3 | 4,085.7 | 0.517 | 0.527 |
| peak RSS | 0.994 | 0.992-1.008 | 66.85 | 66.36 | 0.334 | 0.337 |

Q(3.8) is one run (the image run): CPU 38,489.8 s, image CPU 19,133 s, deconvolution
264.6 s (*approximate: its log is not line-buffered), wall 7,903 s, peak 198.5 GB.

- **Resyncs by cause and full rebuilds** (`work.full_scans`, final image; the same in
  every run of an arm):
  - R: 187 resyncs (tau 183, threshold 4), 197 rebuilds.
  - RF: 28 resyncs (every 26, threshold 2), 43 rebuilds.
  - Rounds 1 and 2: R 171/181 and 185/195; RF 23/38 and 27/42.
- **Byte identity** (reported, not a bound): no FITS is byte-identical across runs.
  - R's FITS differ from #430 R3's (0.7.0 against `59f73c17`).
  - Repeated runs of the same arm are byte-identical (corrected 2026-12-25, post hoc,
    from the receipts in `chain.log` and `sha256sum` on nash). R-img and R-c1..c3 have
    the same FITS: final image-MFS-image `bae9b7e80d32...`, final dirty `beac73f5e508...`,
    round-1 dirty `be9d5b4c69b2...`. RF-img and RF-c1..c3 likewise: `29dba18b557f...`,
    `4898fd25adc4...`, `acc2e6bf4a3e...`. An earlier version of this note said that
    repeated runs differ. That came from the harness's `fits_equal` flag, which compared
    the whole output set, including the timing-bearing `image-report.json`, and not
    from a pixel or header difference.
- **Disk.** Quota at most 9,226 G during the arms. `R/1752217944.ms.flagversions`
  (72 G) was not needed and is kept.

## Amendment 3 (2026-12-26, before any run of it): the row again on merged main `9a7c0288`

The run above used snelkat 0.7.0, whose `-fast-subminor` subtracts only the image-sized part of the
PSF (#674). Its cost row (0.980 wall) is replaced by a run of the same plan on merged main
`9a7c0288`, which has the whole-PSF fix (coordinator, 2026-12-26). Its bounds and pass are kept as
the 0.7.0 record.

- **Build.** R and RF both use `venv-M9a7`: `9a7c0288` built on nash with speed-main-vs-070's
  `speed.build` (fast-subminor-674 amendment 1, same build), in place of the 0.7.0 PyPI wheel.
  `build.json` records the commit. R's configuration is unchanged. RF is R plus `-fast-subminor`, as
  before.
- **Run root** `nash:~/rang-data/outputs/20261226-r3m/l/`.
  - `R/target.ms` is hard-linked (`cp -al`) from the kept replay in `20261224-r3rf`. Nothing writes
    to it: each arm stages its own copy. Its fingerprint is checked against
    `ref/target-fingerprint-recheck.json` before the arms and after the last one.
  - `env/` (SIFs, venv-py, venv-bdsf), `ref/`, `post-base/`, `arms/Q38/` and `score-q/` are copied
    into the run root. The 1GC recheck (amendment 2) is replaced by that fingerprint check.
- **Q(3.8) is not run again.** WSClean does not depend on the snelkat build. Its run and posts from
  2026-12-24 are the reference, copied into the run root.
- **Arms and order.** R-img and RF-img, their posts, rfr and the image score; then the cost pairs
  R RF, RF R, R RF. The frozen bounds, decision rule, neighbour-load rule and harness (`r3rf.py`,
  wrapped by `r3m.py`, which only replaces its paths and venv) are unchanged.
- **Reported in addition, not gated:** whether repeated runs of an arm are byte-identical (as on
  2026-12-24); the per-stage CPU of RF against R, to see whether the slower degrid, grid and image
  (other) stages of fast-subminor-674 repeat here.
