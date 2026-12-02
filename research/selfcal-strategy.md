# Self-calibration strategy on D: shallow, averaged and warm-started rounds (P3, P4, P6)

Branch `selfcal-strategy` from main `e5bda4e3`, 2026-11-30. The proposals are
P3, P4 and P6 of [speed-research.md](speed-research.md) (section 2, section 5).
Owner decision, 2026-11-30: "yes, test all three on D". Each becomes a default
only if it passes the frozen rule below; a default changes only on the
coordinator's merge.

**Status: read once on 2026-12-02; all four arms fail, no default changes
(section 8).** The protocol was frozen before any code that tests it and
before any arm ran. What was read before the freeze: run D's own records (state.json,
selfcal/summary.json, the round-1 report and log; read for speed-research.md),
the names of D's flag versions and the files in D's run tree. No image, gain or
flag value of D was read for this note. Changes after this commit are dated
amendments at the end, labelled post hoc for anything they could have seen.
Sections 1 to 7 hold no measurement.

## 1. Hypotheses

The selfcal stage on D took 105 ks of 182.5 ks: round 1 43.4 ks, round 2
38.4 ks, the final image 23.7 ks (speed-research.md 1.1, [M]). Each proposal
claims a lower selfcal wall at a final image of the same quality:

- **P3, shallow intermediate images.** The images of rounds 1 to `rounds`
  (here 1 and 2) stop after **2 major cycles**; the final image is unchanged
  (deep, to `auto_threshold` 3σ). Mask and threshold are not changed, so only
  the depth changes. (The owner's words allow 2 to 3; 2 is tested as the
  stronger change. A pass at 2 is not a test of 3, and the reverse.)
- **P4, an averaged copy for the rounds.** The target rows of the input column
  are written once, averaged by `image.average_channels` (4: here 1,024 → 256
  channels), to a copy in the run directory. Every round's image, model, solve
  and apply runs on the copy. The last round's solution is then applied to the
  full-resolution input column, and the final image is made from it as now.
- **P6, warm start.** Round 2's image and the final image start from the
  previous image's model (WSClean's `-continue`): the first residual is the
  data minus that model, and new components add to it.

## 2. Arms

| Arm | P3 | P4 | P6 |
| --- | --- | --- | --- |
| **A0 baseline** | off | off | off |
| **A3** | on | off | off |
| **A4** | off | on | off |
| **A6** | off | off | on |
| **Ac combined** | on | on | on |

Each is a config option, default off (section 4). Every arm runs the same
build, the same cut, the same configuration apart from its option keys, and
the same lock booking.

**Build.** One Linux wheel built on nash by `tools/wheel/build.py` from the
branch tip that holds all three options (main `e5bda4e3` plus this branch);
its commit and SHA-256 go in a dated amendment before any arm runs. The
baseline is that build with the options off. If a `run-speed` change lands on
main during the test, the build does not change. An engineering test shows the
options off leave the selfcal argv, the gemclean argv and the stage outputs as
main's (section 4).

## 3. Data: the cut of D

A full D selfcal is about 30 h per arm, so a representative cut of D is used,
made once by `research/results/selfcal-strategy/make_cut.py` (python-casacore,
public PyPI; D read only) into
`nash:~/rang-data/outputs/20261130-selfcal-strategy/cut/`:

- **Rows:** every row of the target ILTJ153010 (FIELD_ID 3; both target scans,
  MS scans 4 and 7, the full time span; all 63 antennas; 878,850 rows, as D's
  solve record).
- **Channels: a native sub-band, not an average**, so P4's 4× average is the
  same factor as on D. 1,024 contiguous native channels (132.8 kHz), the block
  starting at a multiple of 256 with the lowest flagged fraction of the target
  rows in flag version `rang_selfcal_20261128T123304Z`; ties go to the lower
  start. The block is chosen by the script's `blocks` step and recorded in an
  amendment before the cut is used. Flags are data, not an outcome of any arm.
- **Columns:** DATA (D's DATA, the slice), CORRECTED_1GC (D's CORRECTED_1GC,
  the slice: the 1GC-corrected data D's selfcal solved), FLAG and FLAG_ROW from
  `rang_selfcal_20261128T123304Z` (the flags before D's selfcal stage),
  WEIGHT_SPECTRUM, WEIGHT and SIGMA as D has them (unused: `weights: uniform`);
  every subtable, with SPECTRAL_WINDOW cut to the block. The SHA-256 of each
  written column goes in the cut's manifest.
- **Each arm runs on its own copy** of the cut, since selfcal writes columns.

**Configuration** (`research/results/selfcal-strategy/arm-*.yaml`): D's frozen
`uhf-dev.yaml` with `run.stages: [selfcal]` (the cut already holds
CORRECTED_1GC; selfcal's input column is used as it is), its `fields`, `data`,
`image` and `selfcal` sections, and one change for cost: **`image.size`
3,072² at 3″** (2.56°, 1.6 times the primary-beam FWHM at 816 MHz; the
scorer's 1.0° radius is inside it). Everything else is D's: Briggs 0.5,
`average_channels` 4, 8 joined output channels, 2-term fit, `mgain` 0.9,
auto-mask 5σ, auto-threshold 3σ, multiscale, two rounds (Sp then Sa, solint
120 s, `average_time`).

**What the cut does not represent.** Fewer channels mean lower S/N per image
and fewer components; the smaller image leaves sources beyond 1.28° out of the
model in every arm alike. Wall times on the cut are not D's; they are reported
with the saving fraction, which is what transfers. The decision is relative to
A0 on the same cut.

## 4. Implementation (default off, engineering tests only)

- **P3:** `selfcal.intermediate_nmiter` (int or null, default null): the
  images of rounds 1 to `rounds` get gemclean's `-nmiter` at this value (the
  image section's own `nmiter` when null); the final image keeps the image
  section's. Arms A3 and Ac set 2.
- **P4:** `selfcal.average_copy` (bool, default false): the copy of section 1,
  written by rang's own table writer: per correlation the unit-weight mean of
  the unflagged channels in each group of `image.average_channels` (a group
  with none unflagged is flagged and holds the plain mean), WEIGHT_SPECTRUM the
  number of unflagged channels, WEIGHT its channel mean, SIGMA 1/√WEIGHT, the
  frequency the group mean and the width the group sum (the dev-fixtures
  convention, `tools/dev_fixtures.py`). The rounds image the copy with
  `average_channels` 1 and its WEIGHT_SPECTRUM (not `-unit-weights`), and the
  solve weighs by it, so the averaged cells weigh as gemclean's own average of
  unit weights does. Refused unless every term's `freqint` is `inf` (the
  gains must apply to the full channels unchanged).
- **P6:** `selfcal.warm_start` (bool, default false): round 2 and the final
  image pass gemclean a new `-start-model <prefix>` (the previous image's
  model FITS, one per output channel, the same grid checked). In gemclean the
  start model is the initial model of the multiscale loop, so the first
  residual is computed from it; the automatic mask is built afresh from that
  residual (the start model's pixels are not added to it), and the `dirty`
  images written are that first residual. Refused without `image.multiscale`.
  In Ac, the final image starts from round 2's model made on the copy (same
  grid and output channels).
- Tests: each option off gives the argv and records of main; each option on
  gives its argv; the averaged copy matches the numpy average of the same
  rows; gemclean with a zero start model equals a run without one; a start
  model equal to a previous run's model gives a first residual equal to that
  run's final residual within the gridder's accuracy.

## 5. Metrics

All on the cut, each arm against **A0**, from the arms' own files, by
`research/results/selfcal-strategy/score.py` (committed before any arm is
read; it reuses `e2_score3c_a.py`'s `mad`, `inner`, `radius_deg`, `flux_at`
and `e2_rows_a.py`'s `offsource`).

**Source list, fixed before any arm exists.** From D's own final selfcal image
(`selfcal/ILTJ153010/final/image-MFS-image.fits`, 6,144², full band): peaks of
the MFS image at ≥ 10σ (σ = 1.4826 MAD of its MFS residual over the inner
two-thirds), local maxima over 2 beam widths, isolated (no other candidate
within 5 beam majors), within 1.0° of the phase centre; the **brightest 30**.
The list (RA, Dec, D's flux) is written to `sources.json` before any arm runs.
D's image sets positions and the list only; its full-band fluxes are not
compared with the sub-band arms. A listed source below 10σ in A0's final MFS
image (σ as above, A0's residual) is dropped from every arm's comparison; if
fewer than 10 remain, the flux and position rows are "not checked".

Per arm, the final image against A0's final image:

| # | Measure | Tolerance | Gated |
| --- | --- | --- | --- |
| M1 | off-source rms of the final MFS restored image within 1.0° (`offsource`: sources above 5σ of the mean of the two images, dilated 2 beams, excluded) | arm ≤ **1.05 ×** A0 | yes |
| M2 | dynamic range: peak within 1.0° / M1's rms | arm ≥ **0.95 ×** A0 | yes |
| M3 | flux of the listed sources, the sum over the 8 output channels of `flux_at` (restored-cut fit), ratio arm / A0 | median within **1 %** of 1, robust scatter (1.4826 MAD) ≤ **1 %** | yes |
| M4 | position of the listed sources: the flux-weighted centroid of the restored MFS image in the 3 × 3 pixels about the peak; offset arm − A0 | median ≤ **0.1 pixel** (0.3″), every source ≤ **0.5 pixel** | yes |
| M5 | gains of the last round (Sa, `round-2/gains.qc`), arm against A0, every antenna and solution interval both arms solved | phase: median \|Δφ\| ≤ **1°**, p95 ≤ **3°**; amplitude: median \|Δ\|g\|\|/\|g\| ≤ **1 %**, p95 ≤ **3 %** | yes |
| M6 | wall time per part: each image, model, solve, apply, the copy (P4) and the stage total, from summary.json and the stage receipt | – | reported |
| M7 | selfcal's own row of the UHF gate: the final image's off-source rms over image 1's | – | reported |
| M8 | round 1's gains (Sp) arm against A0, as M5 | – | reported (for A4 it is the averaging's own effect: same image settings) |
| M9 | the listed sources' positions in A0's final image against D's WSClean 3.7 image of CORRECTED_1GC (`R/ws3c/`, if complete) and D's final image | – | reported (the oracle sanity row) |
| M10 | components and major cycles per image | – | reported |

## 6. Decision rule

- **Validity first.** P3 (A3, Ac) is **not tested** if A0's intermediate
  images (rounds 1 and 2) stop at 2 major cycles or fewer on the cut. P4 is not
  tested if the copy's factor is not 4. P6 is not tested if gemclean did not
  load the start model (its report says so). A failed run is "not run" with
  its reason, never a pass.
- **Quality.** An arm **passes** when M1 to M5 are all met. Any miss is a
  **fail**, recorded with the rows.
- **Saving.** A passing single arm is proposed as a default only when its
  selfcal stage wall (M6) is at least **10 %** below A0's. A pass without that
  saving is "pass, no measured saving" and is not proposed. Wall times on a
  shared host are indicative (equal bookings, one run each).
- **Single against combined.** Each single option is decided by its own arm.
  Ac decides only whether the passing options may be on together: if Ac
  passes, the passing singles are proposed together; if Ac fails, each passing
  single is proposed alone, with the note that the combination failed. Ac's
  pass never rescues a failed single.
- **Read once.** The arms are scored once, after every arm has finished or
  failed. There is no retuning against these results; a changed option (for
  example `intermediate_nmiter` 3) is a new protocol by amendment and a new
  arm, labelled post hoc.
- The oracle rows (M9) and D's CARACal arm under `D/caracal/` (no selfcal) are
  read only, as a check that A0 sits at oracle level; they decide nothing.

## 7. Runs

On nash (36 cores, 503 GB), each arm one shared hold through the main
checkout's `tools/heavy_lock.py run --slots 8 --mem 48 -- nice -n 19 ionice
-c3 ...`, `RAYON_NUM_THREADS` 8 from the hold; the same booking for every
arm. The UHF gate's H run holds 28 slots until about 2 December, so the arms
queue for what is free. Nothing under `uhf-gate-20261126` is written, and the
gate's jobs are not touched. Run root
`~/rang-data/outputs/20261130-selfcal-strategy/`; the build and venvs in
`~/Build/tmp/20261130-selfcal-strategy/`. Timings go to
[tool-timings.md](tool-timings.md) with the host.

## Amendment 1 (2026-11-30 11:55 SAST, before any arm ran; not post hoc)

The block of section 3, from `make_cut.py blocks` (nash, 3 min 18 s, flag
values only; `outputs/20261130-selfcal-strategy/blocks.json`): flagged
fraction per 256-channel block, channel 0 up,
0.985, 0.072, 0.010, 0.010, 0.010, 0.009, 0.009, 0.039, 0.010, 0.008, 0.196,
0.912, 0.526, 0.011, 0.275, 0.828. The window with the lowest fraction is
**channels 768 to 1,791 (646.0 to 781.9 MHz), 0.97 % flagged**. The cut is
made from it; nothing else changes.

## Amendment 2 (2026-11-30 13:40 SAST, before any arm ran; not post hoc)

- **Build:** branch commit `f630776f` (main `e5bda4e3` plus the options,
  tests and docs). A first wheel at `90751014` was not used: CI found that
  the P4 copy dropped the subtables' `table.lock`, which rang's writer opens;
  fixed in `f630776f`. The later commit `b033b28e` is `cargo fmt` of a test
  only. The wheel's SHA-256 is written to each arm's `provenance.txt` and
  copied here before the read.
- **The cut** (`cut/manifest.json`): 878,850 rows, channels 768 to 1,791,
  58.2 GB. D no longer has WEIGHT_SPECTRUM (its post chain's `target-unit-on`
  step renamed it away), so the cut has none; the arms use `weights:
  uniform`, so nothing reads it.
- **`data.memory_limit_gb: 32`** in every arm (the frozen file has the
  default 8). Main's gemclean refuses an image whose estimated peak is above
  it, which D's 0.4.0 build did not check; 32 GB is the lock booking.
- **Booking:** `--slots 6 --mem 32` per arm, not 8 and 48, so the five arms
  fit beside the UHF gate's jobs at once (coordinator, 2026-11-30: nash jobs
  launch with `RANG_HEAVY_SLOTS=60`; memory honest). The arms also launch
  with `RANG_HEAVY_MEM_GB=400`: the host has 503 GB and about 470 GB free,
  while H books 128 GB and holds about 4. Each arm runs
  `research/results/selfcal-strategy/arm.sh`, which records the provenance
  and the configuration check before `rang-core run`.
- **Source list:** written by `score.py sources` from D's final image before
  any arm ran (`sources.json`).

## Amendment 3 (2026-11-30 14:20 SAST, before any arm ran; not post hoc)

- **P3's validity rule, made exact.** Section 6's "stop at 2 major cycles or
  fewer" means: P3 is **not tested** only when **both** of A0's round images
  stop within 2 major cycles (then `intermediate_nmiter` 2 changes nothing).
  If either ran longer, P3 changed that image and is tested. `score.py` now
  reads it so (it had required both).
- **Smoke before the arms** (engineering, not read): the build chain runs A0
  and Ac on the first 10 minutes of each target scan of the cut at 512² and
  then `score.py` on them, before it marks the build ready for the arms. A
  failure stops the arms before they start.

## Amendment 4 (2026-11-30 13:40 SAST, before any arm ran; not post hoc)

- **Times.** Amendment 3's "14:20" and the status file's "14:45" and
  "15:25" were not SAST: amendment 3 was committed at 11:44 SAST (a02992aa).
  The git commit times are the record; times from here on are nash's `date`.
- **The build chain stopped at its help check.** `build_chain.sh` built the
  wheel from `f630776f` (`wheel/source-commit.txt`; SHA-256
  `d4b7c2307df2967c5b2a2ea77a41f16ab9dac6b271b27e35be9dc7310c2d5636`,
  `rang_core-0.4.0-cp310-abi3-manylinux_2_35_x86_64.whl`, 12:46) and made
  venv-run. It then stopped at `gemclean -h | grep -q start-model`, because
  gemclean prints its help to stderr. The smoke did not run and no arm was
  queued. The wheel and venv-run are kept as built, so the build is unchanged.
  `resume_chain.sh` does the remaining steps under one hold: the source list,
  the smoke, `venv-run.ready`, then the five arms queued.
- **Correction to amendment 2: `sources.json` was not written.** `score.py
  sources` failed on import: `e1b_score.py` puts the tree's `python/` first on
  the path, and on nash that copy has no built `_core`. The fix is to the
  environment only, with no code change. The wheel's `_core.abi3.so` is copied
  into the nash tree's `python/rang/`, where it is git-ignored; the tree's
  `python/` equals `f630776f`'s. `resume_chain.sh` writes `sources.json` from
  D's final image before the smoke and before any arm, with its time and
  SHA-256 in `sources.sha256`; both are copied here before the read.
- **Lock environment:** `RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
  RANG_HEAVY_LEND_MAX=0.6` (coordinator, 2026-11-30). This replaces
  amendment 2's 60 and 400. The booking stays `--slots 6 --mem 32` per arm.

## Amendment 5 (2026-11-30 13:56 SAST, before any arm ran; not post hoc)

- **The scorer had not run before today.** The resume chain stopped at `score.py
  sources`. The reused `_open` returns (data, header, WCS), and `score.py`
  unpacked two. Fix: `mfs` returns the first two, and M9's `_open` unpacks
  three. No rule, tolerance or measure changes. The smoke now passes
  `--d-final` and `--wsclean`, so the M9 path also runs before any arm.
- **Disk (coordinator, 2026-11-30).** nash reached gijs's 10 TB quota today,
  and the UHF gate has the 1.58 TB left. This run root (326 G: the cut and
  five 55 G copies) may grow by at most about 100 G, so the cap is 426 G.
  - **Shared inputs.** Each arm's DATA and CORRECTED_1GC data files
    (`table.f12_TSM0`, `table.f13_TSM0`, 27 G each; TiledColumnStMan, one
    column each) are hard links to the cut's (`share_inputs.py link`). No arm
    writes them: selfcal reads CORRECTED_1GC and writes MODEL_DATA and
    CORRECTED_DATA. DATA stays because the build's writer reads its layout.
    FLAG, WEIGHT, SIGMA and the subtables stay each arm's own.
  - **Guard against a stray write.** The SHA-256 of both files is taken
    before the arms (`shared-before.json`) and again before the read. If they
    differ, every arm is "not run". The smoke runs the same layout and checks
    its base's hashes after its two runs.
  - **Effect on wall times.** The arms read the same inode, so concurrent
    arms may share page cache. This applies to every arm alike; M6 is
    indicative, as section 6 says.
  - **How many arms run.** The smoke's growth per arm (the larger of A0 and
    Ac), scaled by rows to the cut, gives a projected growth per arm.
    `resume_chain.sh` queues as many arms as fit under the cap, in the order
    A0, A3, A4, A6, Ac, and records this in `budget.txt`. Any arm held back is
    queued after Thursday, and the single read waits for every arm. The
    smoke's MS copies are deleted after the smoke; its records are kept in
    `smoke-kept/`.

- **Run log (engineering, 14:51 SAST).** The links were made at 14:40; the
  run root is now 57 G. The second resume attempt failed in `import scipy`:
  one corrupt bytecode cache in venv-run (`scipy/__pycache__/__init__.cpython-312.pyc`,
  probably written while the quota was full). Every installed file of
  venv-run and venv-tools still matches its wheel RECORD hash, and no other
  `.pyc` was corrupt. That one cache was deleted. `sources.json` was written
  at 14:41 with SHA-256
  `cca14a9112a68086724c6408fb1fe41a2a00de71088a830359d2b75f59b8f1ee`: 30
  sources out of 67 isolated within 1°, σ 21.7 µJy, the lowest at 28σ.

## Amendment 6 (2026-11-30 16:30 SAST, before any arm ran; not post hoc)

- **A build defect, found by the smoke.** In gemclean at `f630776f`, the
  `-start-model` check (`cli.rs`) read `a.multiscale` before the parser had
  set it, so every real `-start-model` call was refused. Smoke Ac failed in
  round 2 with "-start-model needs -multiscale". Section 4's tests never went
  through the parser. Fix `6a5fe95f`: the check reads the `-multiscale` flag,
  and a test now goes through the parser. Quick check PASS; CI green.
  **P6 (A6, Ac) cannot run on `f630776f`.** No arm has run, so the build
  changes to a wheel at the fix (or later) before any arm, as section 2
  allows. The old wheel stays on nash as the fallback.
- **A second scorer bug.** `world_to_pixel_values` returns 0-d arrays, so
  `round()` failed. They are now cast to float. Whether the scorer runs end
  to end on the smoke output (A0 scored against itself) is still pending.
- **Smoke: what was seen.** Run logs, `du` and hashes only; no image or
  score of any arm was read. Smoke A0 ran its selfcal in 1,516 s. The shared
  inputs' SHA-256 was unchanged after both smoke arms. Smoke A0 grew 19.4 G
  for 296,856 rows, which projects to about 58 G per arm and about 330 G for
  the root with five arms, under the 426 G cap.

## Amendment 7 (2026-11-30 16:45 SAST, before any arm ran; not post hoc)

- **Build (coordinator, 2026-11-30: option a).** All five arms run on one
  new wheel, built by `rebuild_chain.sh` from the nash tree's HEAD: this
  amendment's commit, which descends from the `-start-model` fix `6a5fe95f`
  and from `b3e7bd80`. Its commit and SHA-256 are written to each arm's
  `provenance.txt`, and copied here before the read. The f630776f wheel and
  venv are kept as `wheel-f630776f` and `venv-run-f630776f`. The source list
  is written again from the same D image by the same rule; it is
  deterministic, and its hash is compared with cca14a91. Then come the
  smoke, the budget and the arms (`resume_chain.sh`, amendment 5).
- **Not on main:** main's gemclean has no `-start-model` (P6 is on this
  branch only), so the parser fix has no separate branch.

## Amendment 8 (2026-12-02 15:37 SAST, after the arms ran, before any arm was scored)

No arm's image, gain, wall or clean record has been read for this amendment,
apart from the totals in each `time-run.txt` and `run.out`. No rule, tolerance
or measure changes.

- **The launch of 30 November failed.** `rebuild_chain.sh` queued the arms at
  18:37; `arm.sh` was not executable, so nothing ran (`lock-20261130-noexec.out`
  in each arm). The coordinator started the five arms on 2 December at 10:56
  with `bash arm.sh`. All ended with exit status 0.
- **Build of all five arms:** commit `830383c2`, wheel
  `rang_core-0.4.0-cp310-abi3-manylinux_2_35_x86_64.whl`, SHA-256
  `d8c345b69e78d17d84c0078daed042bc74ac7d76d8b5133e09168ca59a6f7ab4`.
- **Wall times are not clean timings.** The arms ran at the same time on a
  shared host, with other jobs starting and ending beside them, and the first
  hours had more arms running than the last. Peak RSS was 27.9 GB (A0, A3, A6)
  and 33.7 GB (A4, Ac), so A4 and Ac were above the 32 GB booked.
- **Checks before the read: pass** (`precheck.py`, `precheck.json`): the same
  tree, wheel, threads and cut inodes in every arm; the resolved configurations
  equal A0's apart from the arm's option keys; the configuration check, one
  receipt, the flag versions and every image and gain product present; the
  same flagged count as the cut's in every arm; DATA and CORRECTED_1GC hashes
  unchanged (`shared-before.json`, `shared-after.json`). The flags are compared
  by count, not bit by bit.
- **The scorer's M3 and M4 had never run:** the smoke kept 1 source, so its
  rows and the smoke A0 self-test were "not checked". `score.py` was therefore
  run on D's own run against itself (no arm): 30 sources kept, M1 to M3 ratios
  exactly 1, M4 0, M5 at rounding (`d-self.json`). `score.py` is unchanged.
- **D's run directory moved** after the freeze, to `D/R/rang-run`. Its final
  MFS image gives the frozen `sources.json` again, entry for entry, so M9's
  `--d-final` uses that path (image SHA-256 `6d0c1b8b...`; a second copy,
  `rang-run-moved`, has the same hashes).

## 8. Result (single read, 2026-12-02 15:37 SAST)

`score.py` (unchanged since `b3e7bd80`, SHA-256 `5d5b4b99...`) ran once, after
every arm had ended and amendment 8 was committed (`162a659c`). 24 of the 30
listed sources are above 10σ in A0 and are used. Archive:
`research/results/selfcal-strategy/runs/` (`score.json`, the arms' summaries,
receipts, provenance and times, `precheck.json`, `d-self.json`).

**All four arms fail. No default changes.** Validity holds: both of A0's
round images ran 4 major cycles (P3 is tested), and A6 and Ac loaded the start
models; the scorer found the copy's factor 4 in A4 and Ac.

| Row (limit) | A3 (P3) | A4 (P4) | A6 (P6) | Ac (all) |
| --- | --- | --- | --- | --- |
| M1 rms ratio (≤ 1.05) | 1.0060 | 0.9994 | 0.9632 | 0.9804 |
| M2 dynamic range ratio (≥ 0.95) | 0.9673 | 1.0012 | 1.0365 | 1.0206 |
| M3 flux, median (1 ± 0.01) | **0.9791 miss** | 0.9987 | 0.9960 | 0.9984 |
| M3 flux, robust scatter (≤ 0.01) | 0.0058 | 0.0075 | **0.0118 miss** | **0.0109 miss** |
| M4 offset, median (≤ 0.1 pixel) | 0.0024 | 0.0010 | 0.0013 | 0.0015 |
| M4 offset, every source (≤ 0.5 pixel) | **0.982 miss** | **0.985 miss** | **0.984 miss** | **0.981 miss** |
| M5 phase, median / p95 (≤ 1° / 3°) | 0.34 / 1.29 | 0.04 / 0.13 | 0.20 / 0.50 | 0.09 / 0.50 |
| M5 amplitude, median / p95 (≤ 1 % / 3 %) | **1.17 / 6.68 % miss** | 0.06 / 0.24 % | 0.17 / 0.48 % | 0.11 / 0.41 % |
| **Decision** | **fail** | **fail** | **fail** | **fail** |
| M6 stage wall (A0 15,411 s) | 10,583 s | 13,531 s | 9,957 s | 7,417 s |
| M6 saving, not a clean timing | 31 % | 12 % | 35 % | 52 % |
| M7 final / image 1 rms (A0 0.983) | 0.764 | 0.983 | 0.947 | 0.747 |
| M8 round-1 phase, median / p95 | 0.36° / 1.04° | 0.05° / 0.17° | 0 | 0.38° / 1.06° |
| M10 major cycles, images 1, 2, final (A0 4, 4, 4) | 2, 2, 4 | 4, 4, 4 | 4, 2, 2 | 2, 2, 2 |
| M10 components, thousands (A0 53, 54, 53) | 6, 6, 52 | 53, 54, 53 | 53, 22, 12 | 6, 40, 23 |

- M6 per part is in `score.json`. The copy cost 655 s (A4) and 668 s (Ac).
  M7 of A3 and Ac is low because image 1 itself is shallow.
- **Wall times are indicative only** (amendment 8). The arms ran together on a
  shared host with changing neighbours, one run each. A4's 12 % is close to
  the 10 % limit and would need a clean timing.
- **M9:** A0 against D's final image: median 0.031″, maximum 2.97″. A0 against
  WSClean: 0.031″ and 2.97″. The maxima are about 1 pixel and were not traced
  to a source.
- **Wording error:** section 3 says "solint 120 s". The configuration is D's
  own `solint: 120`, which is 120 integrations; every arm ran the same.

### Post hoc (decides nothing)

- **M4's per-source limit is a poor test of position.** Its 3 × 3 centroid is
  taken about the brightest pixel and stays within about 0.05 pixel of it on
  these broad beams. When two neighbouring pixels nearly tie, a change of
  under 1 % in brightness moves the estimate by a whole pixel. Each arm has 3
  of 24 sources above 0.5 pixel, and the set differs by arm (8 sources in
  all; `posthoc-m4.json`). The same property makes the passing medians weak
  evidence. This is a fault in the frozen measure, found after the read.
- One other estimator was tried, once: a quadratic fit to the log of the same
  3 × 3 pixels, on those 8 sources only (`posthoc_fit.py`). Largest offsets:
  A3 0.12, A4 0.08, A6 0.13, Ac 0.12 pixel. The other 16 sources were not
  fitted.
- With M4 set aside, A3, A6 and Ac still fail (M3, and M5 for A3). **A4 misses
  nothing else.** This does not make A4 a pass.

## For the coordinator

- Propose no default change. P3, P6 and the combination are recorded as failed
  at these settings. All three options stay default off; they can be merged as
  off-by-default options or dropped.
- P4 is the only one worth another test. It needs a new protocol: a position
  estimator frozen and tried on fake shifts first, data not used here (another
  block of D, or H), and an exclusive timing. Its baseline must be current
  main: `selfcal.write_model` is now false there, so A0's model writes (1,221 s
  of its 15,411 s) are no longer in the baseline as measured, and P4's saving
  may be smaller than 12 %.
- The branch has main `eca87884` merged (`e9967927`). Conflicts were in the
  selfcal stage, and P4 and P6 now go through the in-memory model and
  `apply_in_imager`. That combination was not measured: the arms ran at
  `830383c2`. `-start-model` is now refused with `-replay`.
