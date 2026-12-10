# Self-calibration against CARACal's selfcal sequence: wall time and memory at matched quality (#65)

Branch `selfcal-caracal-65` from main `7bf6b053`, 2026-12-05. Issue #65 (owner's
question, 2026-11-28): is `rang-core selfcal` faster than CARACal's selfcal worker
(an imager plus a gain solver) at matched quality? This is a published comparison with
a state-of-the-art tool, so the full protocol of AGENTS.md applies: this note is
frozen and committed before any code that measures. Later changes are dated
amendments at the end, labelled post hoc for anything they could have seen.

**Status: proposed. Nothing measured.** Read before this freeze: CARACal
`8f7bb363`'s `selfcal_worker.py`, `selfcal_schema.yml` and sample configurations
(section 3); the dev-img-3k fixture's manifest and metadata (times, channels,
field, flagged fraction of the first 20,000 rows: 0.31); the earlier notes named
below. No image, gain or timing of this comparison exists.

## 1. Question and hypothesis

**Hypothesis.** On a native MeerKAT cut, `rang-core selfcal` with CARACal's shipped
selfcal settings (two rounds of delay-and-offset gains at 120 integrations, three
WSClean-style images) reaches comparable quality to CARACal's sequence run with
WSClean 3.7 and QuartiCal 0.2.7, at a materially lower wall time at equal threads,
without a material rise in peak memory.

**Not claimed.** Nothing about DD calibration, amplitude terms, other bands or other
fields; nothing about CubiCal (section 3.3); nothing about a natively compiled
WSClean (section 4.4). Priors: GeMClean alone was 1.4-3.1x WSClean's speed at
`-j 16` with 3-5x the memory on 2026-11-05 ([speed run](gemclean-speed.md));
rang's Sd solve has never been timed against QuartiCal's `delay_and_offset`.

## 2. Data

- **Cut:** the `dev-img-3k` fixture on nash (`~/rang-data/dev-fixtures/dev-img-3k`,
  read only; [dev-fixtures](../docs/agents/dev-fixtures.md)): UHF gate run D
  (capture block 1752418159, MeerKAT UHF, 63 antennas), target ILTJ153010
  (RA 232.546°, Dec +29.016°), scan 4 only: 225 integrations of 7.99 s
  (1,789 s), 439,425 rows, 1,024 channels of 531.25 kHz over 544.2-1,087.7 MHz,
  four correlations, flags before D's selfcal stage. Its CORRECTED_DATA is D's
  CORRECTED_1GC, the 1GC-corrected data D's selfcal solved.
- **Channel averaging** (4 native channels to 1) is rang's own
  (`tools/dev_fixtures.py`, unit-weight mean, WEIGHT_SPECTRUM = unflagged count).
  Both arms read the same averaged MS, so it applies to both alike.
- **Base MS** (`prep.py base`, into this task's run root
  `~/rang-data/outputs/20261205-selfcal-caracal-65/`): a copy of the fixture in
  CARACal's shape, the split target MS whose DATA is the 1GC data: the raw DATA
  column is removed and CORRECTED_DATA is renamed DATA. Nothing else changes.
  The SHA-256 of DATA, FLAG and WEIGHT_SPECTRUM go in `base-manifest.json`.
- **Held-out channels.** Channel c is in the held-out set B when c mod 8 is 3, 4,
  5 or 6 (512 of 1,024); the scored set S_B is c mod 8 in {4, 5} (256 channels),
  so S_B is at least one channel from any channel the arms used. Each arm runs on a
  fresh copy of the base with B flagged in all four correlations; the arms image
  and solve only on A (c mod 8 in {0, 1, 2, 7}). The base keeps B's data and flags
  for the scorer. The gains are smooth in frequency (a phase offset and a delay per
  antenna, hand and interval), so they apply to S_B by evaluation at its
  frequencies; the noise in S_B was seen by neither the solve nor the CLEAN. The
  split tests noise fitting, not absorption of unmodelled sky (as
  [selfcal-defaults.md](selfcal-defaults.md) section 2).
- **Two solution intervals.** 225 integrations at `gsols_timeslots` 120 give one
  interval of 120 and one of 105 integrations, in both tools (CARACal's timeslots
  from the scan start; rang's `solint: 120` the same).
- **Smoke cut** (engineering only, never scored for the decision): the base's first
  300 s (37 integrations, 74,214 rows, all 1,024 channels), solution interval 16
  integrations, images 1,024² at 6″, otherwise as the cut.

## 3. The two arms

### 3.1 What CARACal's worker does (read in `8f7bb363`)

`selfcal_worker.py` with `cal_niter` N: image 1 of DATA, solve round 1 on DATA
against MODEL_DATA (WSClean's model of image 1) and write CORRECTED_DATA, image 2
of CORRECTED_DATA, solve round 2 on DATA again (not cumulative), image 3 of
CORRECTED_DATA. Per-image lists (`clean_cutoff`, `cleanmask_thr`, ...) are indexed
by image number, the last entry repeating. The shipped
`meerkat-continuum-defaults.yml` (and `meerkat-defaults.yml`) selfcal section with
the schema's defaults:

| Setting | Value |
| --- | --- |
| `cal_niter` | 2 |
| `gain_matrix_type` | Fslope, Fslope (CubiCal `f-slope`, `phase-diag`: a phase offset and a delay per antenna and hand) |
| `gsols_timeslots`, `gsols_chan` | 120, 0 (the whole band) |
| `cal_timeslots_chunk` | 240 |
| `cal_gain_cliplow/high` | 0.5, 2.0 (no effect on phase-only terms) |
| `cal_cubical` | `flag_madmax` true, `madmax_flag_thr` [0, 10], `max_prior_error`/`max_post_error` 0.3, `weight_col` WEIGHT, `solterm_niter` 50 |
| `img_npix`, `img_cell` | 4096, 1.3″ (L band) |
| `img_weight`, `img_robust` | briggs, 0 |
| `img_nchans`, `img_joinchans`, `img_specfit_nrcoeff` | 3, true, 2 |
| `img_niter`, `img_nmiter`, `img_gain`, `img_mgain` | 1,000,000, 0 (not passed), 0.1, 0.9 |
| `img_padding`, `img_nwlayers_factor` | 1.3, 3 |
| `img_mfs_weighting` | false (`-no-mfs-weighting`) |
| `image.cleanmask_method`, `cleanmask_thr` | wsclean, wsclean; 10, 6 (`-auto-mask`) |
| `image.clean_cutoff` | 0.5, 0.5 (`-auto-threshold`) |
| `image.use_wgridder`, `absmem`, `nr_parallel_grid` | false (w-stacking), 100, 1 |
| `img_multiscale` | false |
| `ncpu` | 0 (all cores) |
| WSClean extras | `-save-source-list` (with a spectral fit), MODEL_DATA updated (no `-no-update-model-required`) |

**Pixel scale for UHF (deviation 1).** 1.3″ is set for L band. The cut is UHF
(centre 816 MHz against L band's 1,284 MHz), so the cell is scaled by the ratio of
band centres: 1.3″ × 1,284 / 816 = 2.05″, rounded to **2″** (the schema's own
default `img_cell`). 4,096² × 2″ is 2.28°, 1.4 times the primary-beam FWHM at
816 MHz. D's own 3″ was chosen with Briggs 0.5 and multiscale, not CARACal's
settings, so it is not used.

### 3.2 Arm R: `rang-core selfcal`

*Post hoc pointer, 2026-12-07:* arm R did not apply CARACal's `flag_madmax` (QuartiCal `mad_flags`, 0.19 % of cells on the cut); this accounts for about 0.4 % of the Q3 gap. See [flux-gap-65.md](flux-gap-65.md), amendment 1, and the proposed [selfcal-madflags.md](selfcal-madflags.md).

`rang-core run` with `run.stages: [selfcal]` on the arm's copy
(`rang-cut.yaml`), a wheel built on nash from `7bf6b053` (commit and SHA-256 in
an amendment before any cut run). Settings, CARACal's translated:

- `selfcal`: `rounds: 2`, `terms: [{type: Sd, solint: 120}, {type: Sd, solint:
  120}]`, `input_column: DATA`, `output_column: CORRECTED_DATA`, `clean_cutoff:
  [0.5, 0.5]`, `cleanmask_method: [wsclean, wsclean]`, `cleanmask_thr: [10, 6]`,
  `gain_clip: [0.5, 2.0]`, `minuvw_m: 0`, refant 0; everything else main's
  default (`write_model: false`, `apply_in_imager: false`, `average_time:
  false`, so every sample is solved as CubiCal and QuartiCal do).
- `image`: `size: [4096, 4096]`, `scale: 2asec`, `weight: briggs`, `robust: 0`,
  `niter: 1000000`, `gain: 0.1`, `mgain: 0.9`, `channels_out: 3`,
  `join_channels: true`, `fit_spectral_pol: 2`, `average_channels: 1`,
  `threads: 16`, `extra_args: [-no-mf-weighting]`, `multiscale: false`,
  `wgridder_accuracy` main's default 1e-4.
- `data`: `weights: as_is` (WEIGHT_SPECTRUM), `memory_limit_gb` set to the
  booking (48).
- GeMClean has no `-padding`, `-nwlayers-factor` or `-save-source-list`; its
  gridder is exact (DF1). Not translated.

### 3.3 Arm O: CARACal's sequence, run by hand with WSClean 3.7 and QuartiCal 0.2.7

*Post hoc correction, 2026-12-10:* the O-ws arm did not use w-stacking. WSClean
3.7's default gridder is wgridder (`wsclean --help`: "Default: wgridder"), and
`-nwlayers-factor 3` acts only with `-gridder wstacking`, so the argv below
(no gridder flag) ran ducc's wgridder at accuracy 1e-4, as O-wg did. Read
"w-stacking" in the table of section 3.1 (`image.use_wgridder` false), in O-ws
below and in the result table as "wgridder (WSClean 3.7's default)". This is
why O-ws and O-wg gave the same images (Q2 1.0000, Q3 1.0000). Found in
[flux-gap-65.md](flux-gap-65.md), follow-up 2 (finding 1); the matched repeat
is [flux-gap-65-repeat.md](flux-gap-65-repeat.md).

`oracle_arm.sh` runs CARACal's five steps in its order with its argv, without
Stimela and CARACal's Python around them. **This is not CARACal's worker as
shipped**, and is named so in every result:

- **Solver: QuartiCal 0.2.7 instead of CubiCal (deviation 2).** CARACal `8f7bb363`
  offers only `meqtrees` and `cubical`; QuartiCal is CubiCal's successor and the
  oracle the issue names (and C5's substitute). Settings: `G.type
  delay_and_offset`, `G.time_interval 120`, `G.freq_interval 0`,
  `solver.iter_recipe [50]`, `input_model.recipe MODEL_DATA`,
  `input_ms.data_column DATA`, `input_ms.weight_column WEIGHT_SPECTRUM`
  (deviation 3: CARACal gives CubiCal WEIGHT; both arms and both imagers use
  WEIGHT_SPECTRUM here), `output.products [corrected_data]`, `output.columns
  [CORRECTED_DATA]`, `output.flags true`, `mad_flags.enable true`,
  `threshold_bl 10`, `threshold_global 10` (the nearest equivalent of
  CubiCal's madmax [0, 10]; CubiCal's prior and posterior error flags have no
  QuartiCal equivalent and are dropped, deviation 4). Other options are
  QuartiCal's defaults.
- **QuartiCal's layout (tuned, not a strawman):** `input_ms.time_chunk 120`,
  `freq_chunk 0` (a delay over the whole band needs the whole band in a chunk),
  `dask.threads 2`, `solver.threads 8` (16 threads). Alternative layout L2:
  `time_chunk 0`, `dask.threads 1`, `solver.threads 16`. Whichever is faster on
  the smoke cut (one run each, after a warm-up run) is used for every cut run; it
  is recorded by amendment before any cut run. The numba cache
  (`NUMBA_CACHE_DIR` in the run root) is warm in every timed run: it is filled by
  the smoke and kept; the cold compile time of the first smoke run is reported.
- **Imager: WSClean 3.7** (the KERN build in `rang-o-casa_6.7.6.14.sif`; the
  native image does not run on nash's Xeon, E2-N amendment 2), with CARACal's
  argv per image k: `-data-column` (DATA, then CORRECTED_DATA), `-weight briggs 0
  -size 4096 4096 -padding 1.3 -scale 2asec -niter 1000000 -gain 0.1 -mgain 0.9
  -pol I -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask {10, 6, 6}
  -fit-spectral-pol 2 -save-source-list -no-mfs-weighting -nwlayers-factor 3
  -j 16 -abs-mem 100 -parallel-gridding 1`, two configurations:
  - **O-ws:** as shipped (w-stacking);
  - **O-wg:** with `-use-wgridder` (CARACal's `image.use_wgridder: true`), the
    faster choice a knowledgeable user makes.
- Not run: Stimela's container start per step, CARACal's flag-version saves,
  CubiCal's plots (`out-plots`), the HTML report. Each would add time to a real
  CARACal run, so leaving them out favours arm O.

**O\*** is the configuration rang is compared with: the faster of O-ws and O-wg
(median wall), unless its quality is "worse" (section 5) than the other's by the
frozen words, in which case the other. Both are scored and reported.

## 4. Cost measurement

### 4.1 What is timed

One instrument for every arm, `measure.py`: it starts the arm's command in its
own process group, samples every second the summed RSS (`/proc/<pid>/status`
VmRSS) of every process in the group and the CPU time of the group and of the
whole host (`/proc/stat`), and writes `measure.json` with the wall time (start to
exit, monotonic clock), the peak summed RSS, the exit code and the neighbour load
(host busy cores minus the group's, per sample). For arm O the group holds the
apptainer processes of every step. The timed span is the selfcal itself: arm R's
`rang-core run`, arm O's five steps; the MS copy and the B flagging before it are
not timed. Per-step walls are recorded for both (arm R from its stage summary).

### 4.2 Conditions

- nash, 16 threads per arm: `RAYON_NUM_THREADS`/`image.threads` 16 (R); WSClean
  `-j 16`, QuartiCal 16 threads (O); `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`,
  `MKL_NUM_THREADS` and `NUMBA_NUM_THREADS` set to 16 in both; both pinned with
  `taskset -c 20-35`; `nice -n 19 ionice -c3`.
- A fresh copy of the base per run, made just before it, so the page cache is
  warm for both alike (nash has over 200 GB of cache).
- Order per round: R, O-wg, O-ws; two rounds. A run whose wall exceeds 3x the
  first R run's wall is stopped and recorded as censored (">" that time).

### 4.3 Tiers

- **Tier 1, the timing that can decide:** an exclusive hold on nash's lock
  (`heavy_lock.py run -- ...`). A run is valid when the mean neighbour load over
  the run is at most 4 cores. At least two valid runs of R and of O\*; the median
  is used.
- **Tier 2, indicative:** a shared hold (`--slots 16 --mem 96`), valid when the
  mean neighbour load is at most 18 cores (36 − 16 − 2: no oversubscription of the
  host). Tier 2 timings are reported as indicative and **decide nothing**: no
  win, loss or null is read from them, only "indicative".
- The S-band S0 run, #57's reproduction, F8, the ESO 137 showcase and pinpoint-dd
  are left alone; if an exclusive hold does not come within the task, the result
  is tier 2 only and says so.

### 4.4 Builds

WSClean is the generic KERN build and the rang wheel is a manylinux build; neither
is compiled for nash's CPU. A tier-1 win against this WSClean is reported as "faster
than CARACal's sequence as run on nash", **not as novelty**: the speed run of
2026-11-05 showed that a WSClean built for the CPU is faster. A novelty claim needs
the same comparison against a natively built WSClean 3.7 (glacier's WSL, an owner
decision on the glacier timing window).

## 5. Quality measures (frozen)

All by one scorer, `score.py`, the same code for every arm, from the arm's own
files and the base MS. "Comparable", "better" and "worse" use E3's frozen words
([a0-acceptance.md](a0-acceptance.md) section 6.3): a quality measure within
20 % of the oracle's is comparable, flux within 2 %; outside, better or worse in
the stated direction.

**Q1, held-out residual excess (gated).**

1. The arm's round-2 gains per time interval, channel, antenna and hand are read
   from its store (R: `selfcal/<field>/round-2/gains.qc` and its `.delays.npz`;
   O: QuartiCal's gain directory of round 2) and evaluated at S_B's frequencies.
   **Check C1:** on 20,000 rows spread over the cut, the scorer's correction of
   DATA on channels of A reproduces the arm's own CORRECTED_DATA to a median
   relative difference ≤ 1e-4 (unflagged cells). If C1 fails for an arm, Q1 is
   "not checked" for it.
2. Corrected S_B data V' = V / (g_p g_q\*) per hand (XX, YY), cells whose gain is
   flagged in either arm dropped from every arm's score (one common cell set; its
   fraction reported).
3. The arm's final-image model (the three model planes) is predicted onto the
   score MS by one predictor for every arm, WSClean 3.7 `-predict` with the arm's
   `-channels-out 3` grid.
4. Residual r = V' − M on S_B, written to a column of the score MS (a copy of the
   base with every channel outside S_B flagged); a dirty Stokes I image of r by
   WSClean 3.7, the same argv for every arm (4,096², 2″, Briggs 0, `-niter 0`,
   one output channel). F_X = the standard deviation of that image within 1.0° of
   the phase centre.
5. Thermal floor T: the standard deviation within 1.0° of a dirty Stokes V image
   of the uncorrected S_B data (the same argv). E_X = sqrt(max(F_X² − T², 0)).
6. The 1GC reference for each arm, E_N,X: steps 2-5 without gains (V' = V)
   against the same arm's final model.

**Validity of Q1:** selfcal must help on held-out data in both arms, E_X <
E_N,X. If not for either, the comparison is "not informative on this cut" and no
quality reading is made.

**Gate Q1:** E_R ≤ 1.20 E_O\* comparable; E_R < 0.80 E_O\* better; E_R > 1.20
E_O\* worse.

**Q2, final image noise (gated).** The robust rms (1.4826 MAD) of each arm's
final MFS residual image within 1.0°; ratio R / O\*: ≤ 1.20 comparable, < 0.80
better, > 1.20 worse.

**Q3, flux of listed sources (gated).** The source list is the frozen
`research/results/selfcal-strategy/runs/sources.json` (30 isolated sources within
1.0° from D's final image, written before any arm there). A source is used when its
peak in O\*'s final MFS image is ≥ 10 times O\*'s Q2 rms; with fewer than 10 used,
Q3 is "not checked". Flux: in each final MFS restored image, the sum within a
radius of 1.5 restoring-beam majors about the listed position, minus the median of
the annulus 3 to 4 majors times the aperture's pixel count, divided by the beam
area in pixels. **Gate Q3:** the median of R / O\* within 2 % of 1 is comparable.
There is no flux truth here, so Q3 cannot be "better": outside 2 % it is
"different", read as worse for the decision. The robust scatter and the ratio
of each arm to D's listed fluxes are reported only (D's image is another band
selection, depth and imager).

**Catalogue gap.** No external catalogue is on disk for this field, and none is
fetched. Flux "against the catalogue" (the issue's words) is therefore relative:
the source list is D's, the reference is arm O\*. This is a gap, written down.

**Reported, not gated:** dynamic range (peak / Q2 rms within 1.0°); per-round
gains of R against O (phase-difference of the gauge-free products g_p g_q\* per
interval, median and p95, as C5's comparison); components and major cycles per
image; flagged fraction added by each solver; E_X on the smoke.

**Scorer checks before any cut run (engineering, recorded by amendment):** on the
smoke outputs, (a) the scorer run on arm R against itself gives Q1 to Q3 ratios
of exactly 1; (b) planted errors: a 10° random phase per antenna (seed 65) added
to arm R's gains raises E_R by at least a factor 1.2; a 5 % scale on one restored
image moves Q3's median by 5 % ± 0.5 %. If a check fails, the scorer is fixed
and the checks rerun before any cut run.

## 6. Decision rule (frozen)

Read once, after every planned cut run has ended or failed. W = median selfcal wall
of the valid tier-1 runs; M = the largest peak RSS over those runs.

1. **Not run / invalid:** an arm failed (rc ≠ 0), C1 failed for the oracle, or Q1's
   validity failed: no reading; the reason is reported.
2. **Quality:** "matched" when Q1, Q2 and Q3 are all comparable (or better);
   "better" when Q1 is better and Q2, Q3 comparable or better; "worse" otherwise.
3. **Cost** against O\*:
   - **WIN, speed:** quality matched, W_R ≤ W_O\* / 1.5 and M_R ≤ 1.5 M_O\*.
   - **WIN, quality:** quality better, W_R ≤ 1.5 W_O\* and M_R ≤ 1.5 M_O\*.
   - **TRADE-OFF (not a win):** quality matched or better, W_R ≤ W_O\* / 1.5 and
     M_R > 1.5 M_O\*: "faster at more memory", with both factors.
   - **NULL (comparable):** quality matched, W_R within a factor 1.5 of W_O\*
     either way and M_R ≤ 1.5 M_O\*.
   - **LOSS:** quality matched and W_R > 1.5 W_O\*, or quality worse.
   - Any other combination is reported as its numbers with the nearest of these
     words and the reason it does not fit.
4. **Tier 2 only:** the same arithmetic is reported, labelled "indicative", and the
   outcome is "timing not decided".
5. **Novelty:** none from this test alone (section 4.4). A WIN is the input for a
   repeat against a native WSClean build.
6. Wall and memory are reported per step for both arms, whatever the outcome.

## 7. Stages and stop rules

1. Commit this note (frozen). 2. Commit the harness (`prep.py`, `rang_arm.sh`,
`oracle_arm.sh`, `measure.py`, `score.py`, the configurations) under
`research/results/selfcal-caracal-65/`. 3. Build the wheel and venvs on nash;
make the base and the smoke base. 4. Smoke: R, O-wg (QuartiCal L1 and L2),
O-ws on the smoke cut; scorer checks (section 5); amendment with the build, the
layout choice and the checks. 5. Cut runs, tier 1 if a hold comes, else tier 2.
6. Single read; result section; tool-timings rows (host nash).

Stop rules: disk under 300 GB for the run root (base about 23 GB, a run copy with
its written columns about 50 GB; at most three copies at once; each copy deleted
after its scorer inputs are extracted: the store, the images, the CORRECTED_DATA
sample of check C1). Scope about two days: if the full set does not finish, the
note, the harness and the runs done are shipped with what is missing named.

## Amendment 1 (2026-12-06 16:38 SAST, after the smoke, before any cut run; not post hoc for the cut)

Engineering on the 300 s smoke cut only. No cut run has started. Section 2 says
smoke results are never scored for the decision. Its walls were still seen
and are given here, so that nothing seen goes unrecorded.

- **Build:** wheel `rang_core-0.5.0-cp310-abi3-manylinux_2_35_x86_64.whl` from
  main `7bf6b053` (`tools/wheel/build.py` on nash, `RUSTFLAGS=-C
  target-cpu=x86-64`, 366 s), SHA-256
  `2d9cd475de993916de9301a35f77b8d9be30260d25cfb28f1a5272bc532c863f`; venv
  `~/Build/tmp/20261205-selfcal-caracal-65/venv` (the wheel, python-casacore,
  astropy, scipy from public PyPI). QuartiCal 0.2.7 (`rang-formats-oracle_20261030.sif`),
  WSClean 3.7 (`rang-o-casa_6.7.6.14.sif`).
- **Base:** `base.ms` 21 GB (manifest `base.ms.manifest.json` beside it), smoke
  base 74,214 rows.
- **Fixes, found by the smoke, the same for every arm:**
  1. the fixture has no FLAG_CATEGORY column, which WSClean needs: the base
     gets an empty one (`prep.py base`);
  2. the cut keeps D's FIELD table and its rows are field 3, while WSClean
     images field 0 by default ("Gridded visibility count: 0"). Every WSClean
     call in arm O and in the scorer gets `-field 3`. CARACal's split would
     renumber the field 0, so this is the same selection;
  3. **held-out gains:** both stores flag their gains on the flagged B channels,
     and the values stored there are not on the delay line: 0.09 rad median and
     0.25-0.27 rad maximum from a linear fit to the valid A channels, in both tools
     alike. On A the gains are exactly a phase offset plus a delay: fit
     residual ≤ 5e-16 rad and amplitudes 1 within 2e-16, in both tools. The scorer
     therefore rebuilds each interval's offset and delay from its valid A
     channels and evaluates them on B. On the smoke this applied to 189 of 189
     intervals per arm, none refused. Check C1 passes: median relative
     difference 2.2e-8 for R, O-wg and O-ws;
  4. **predictor:** the final model's three planes are linear in frequency per
     pixel (fit residual ≤ 1.5e-8 Jy). For the Q1 predict they are evaluated on
     64 equal channel groups (`score.py expand`), not 3, so the model follows
     the spectrum across the 2:1 band. This moved F by 1 % on the smoke.
- **QuartiCal layout (section 3.3 rule):** warm runs on the smoke: L1 376 s
  (solves 96 + 93 s), L2 500 s (159 + 153 s). **L1 is used** in every cut run.
  The cold first L1 run took 500 s (round-1 solve 214 s, numba compile); the
  cache is kept warm from now on.
- **Smoke walls and peaks** (shared 16-slot hold, pinned 20-35, neighbour load
  2.5-3.2 cores; engineering): R 520 s, 14.2 GB (each image 41-43 s, Sd solves
  143 + 144 s, applies 65 + 36 s); O-wg 376 s, 14.2 GB (images 61-65 s); O-ws
  385 s, 14.2 GB.
- **Scorer checks (section 5):** (a) R against itself: Q2, DR and Q3 ratios
  exactly 1, and Q1 equal. (b) A planted 5 % flux scale moves Q3's median from
  0.9557 to 1.0035, a factor of 1.050: **passes**. A planted 10° random phase
  per antenna and hand (seed 65) raises E_R by a factor of only about 1.08
  (F 2.88e-4 to 3.10e-4 Jy/beam, T 4.71e-5): **fails** the 1.2 bar. On the
  smoke the held-out residual sits about 6 times above thermal and hardly
  depends on the gains. E_N/E is about 1.02 for every arm, so selfcal itself
  moves it little. The floor does not depend on the gains; sky outside the
  1.7° smoke image (UHF's primary beam is wider) is the likely source, not
  verified.
- **Rule for Q1 (fixed now, before any cut run):** the planted-phase check is
  repeated once on cut round 1 (`score/cut1-plant`, R's gains with the same
  plant). If E_R rises by at least a factor of 1.2 there, Q1 is gated as in
  section 5. If not, **Q1 is reported and not gated**: quality is then
  "matched" on Q2 and Q3 alone, and the result says that the held-out test was
  insensitive on this cut.
- **Q3's sources need care:** on the smoke, 11 sources were used and R / O-wg
  gave a median of 0.956 with a robust scatter of 0.11. The 34″ × 11″ smoke
  beam and 300 s depth make that engineering only. On the cut the rule
  stands as frozen.
- **Q2/Q3 pair:** `score_all.sh` scores R against O-wg; R against O-ws is
  computed with the same `score.py final` once O\* is known.
- **Timing tier:** S-band S0 and S1 hold 24 of nash's 44 slots, so no exclusive
  hold is expected. The cut runs start as tier 2 (indicative, `cut_chain.sh`,
  each run in its own 16-slot hold, `--mem 96`), and a censor at 3 times the
  first R run's wall is set.

## Measured result: cut round 1 (2026-12-07, tier 2 on nash; partial set)

**Planned set not complete.** One round of the three cut runs ran and was
scored. No exclusive hold came while other jobs shared nash (neighbour load
during the runs: mean 10-12 cores), so every timing is tier 2. Round 2
(`c2-*`) was queued, waiting for the lock. **It was stopped at 02:03 on 12-07,
after round 1's scores had been read** (dated here as a deviation from
section 6's "read once, after every planned cut run"). The reason was the
task's scope (section 7). Another tier-2 round could not have changed rule
4's "timing not decided". The quality measures come from the same
deterministic pipeline, so it would most likely have repeated them as well;
that was not verified. What is missing: tier-1 timings (at least two valid
runs per arm) and a second round.

**Runs** (cut, 439,425 rows, B flagged; host nash, pinned to cores 20-35,
16 threads, shared 16-slot hold; receipts in
`results/selfcal-caracal-65/runs/runs/c1-*/` (`measure.json`, `out/steps.tsv`,
`out/run/selfcal/summary.json`), the chain log `runs/cut_chain.out`):

| Arm | Wall (s) | Peak RSS (GB) | CPU (s) | Neighbour cores, mean / p95 | Steps (s) |
| --- | ---: | ---: | ---: | --- | --- |
| R (`rang-core selfcal`) | 9,844 | 44.0 | 19,456 | 10.0 / 18.4 | images 378, 378, 381; Sd solves 4,033, 4,124; applies 336, 181; predicts 122 |
| O-wg (WSClean `-use-wgridder` + QuartiCal L1) | 2,713 | 88.9 | 11,734 | 11.2 | images 578, 595, 580; solves 493, 466 |
| O-ws (WSClean w-stacking as shipped + QuartiCal L1) | 2,712 | 90.5 | 11,754 | 12.1 | images 573, 588, 585; solves 507, 459 |

All three runs are valid at tier 2 (mean neighbour load ≤ 18). **O\* = O-ws**
(faster by 0.6 s, a tie; it is CARACal's shipped gridder). O-ws and O-wg give
the same images: Q2 ratio 1.0000, Q3 median 1.0000 (scatter 5e-4).

**Quality, R against O\*** (`results/selfcal-caracal-65/runs/score/cut1/`:
`final-vs-Ows.json` for R against O-ws, `final.json` for R against O-wg,
`final-Ows-vs-Owg.json`; the plant in `runs/score/cut1-plant/`):

- C1 passes for every arm (median relative difference 2.2e-8); 126 of 126
  intervals per arm rebuilt from A, none refused; no common cell was dropped
  for flagged gains (fraction 0).
- **Planted-phase check on the cut (amendment 1 rule):** R's gains with the 10°
  plant raise E_R from 8.21e-5 to 1.161e-4 Jy/beam, a factor of 1.41 ≥ 1.2:
  **passes, so Q1 is gated.** The planted 5 % flux check passes again
  (1.0896 / 1.0377 = 1.050).
- **Q1:** T = 1.920e-5; F_R 8.428e-5, F_O\* 8.397e-5; E_R 8.206e-5, E_O\*
  8.174e-5, **ratio 1.004: comparable.** Valid: E < E_N in every arm (E_N R
  8.691e-5, O-ws 8.672e-5, O-wg 8.672e-5).
- **Q2:** robust rms R 8.142e-5, O\* 7.882e-5 Jy/beam, **ratio 1.033:
  comparable.** Dynamic range ratio 0.970 (reported only).
- **Q3:** 23 sources used, median R / O\* **1.0376**, robust scatter 0.057:
  **outside 2 %, "different", read as worse** under section 5.

**Reading under section 6, on round 1 only:** Q1 and Q2 are comparable, Q3 is
worse, so **quality is "worse"**, and that alone makes the outcome **LOSS**. The
timing does not decide (rule 4, tier 2). The indicative timings: R is **3.63
times slower** than O\* (9,844 s against 2,712 s) at **0.49 times the
memory** (44.0 against 90.5 GB). At tier 2 that is no reading. Even so,
the gap is far outside the 1.5 band. **No novelty claim.**

**Where the time goes (reported, section 6.6):** R's two Sd solves take 4,033
and 4,124 s, 83 % of its wall. The process's own CPU use during the solves was
about 1.0-1.5 cores of 16 (from `measure.json`'s samples). **Cause, read in
the code (`core/src/cal/delay_offset.rs`, the `into_par_iter` over
`ntime_bins * nfreq_bins` and the `par_iter_mut` over intervals):** the Sd
kernel parallelises over solution intervals only. CARACal's `gsols_timeslots
120` is 120 integrations, so the 225-integration cut has **2 time bins**
(`summary.json`: `time_bins 2`, 1 frequency bin, 63 antennas). The kernel can
use at most 2 cores, and one bin is shorter. The harness is not the cause
(`RAYON_NUM_THREADS=16` is set in `rang_arm.sh`). The solve's wall includes the
in-memory predict (122 s per round). On the smoke (solint 16, 3 bins of about
25,000 rows) a solve took 143 s; on the cut each bin has about 220,000 rows,
which accounts for most of the 28 times longer solve. QuartiCal's solves take
459-507 s each with the same 2 intervals (L1: 2 dask workers × 8 solver
threads). GeMClean's three images (378-381 s) are **1.5 times faster**
than WSClean 3.7's (573-595 s, both gridders) with the same argv equivalents.
R's peak is half of O's. A parallel Sd solve at QuartiCal's speed would bring
R to about 2,650 s (9,844 − 8,157 + 2 × 483; estimated, not measured), which would still be inside the
1.5 band. So the timing does not show a speed win to chase without changing
the imager share as well.

**Post hoc, not used for the reading (2026-12-07; computed inline on nash, no
receipt; the final images and stores were deleted afterwards, so it can be
reproduced only by rerunning round 1, about 4.5 h plus scoring):** the 3.8 % in Q3 does not
show in other flux measures of the same images and sources:
- the median ratio of the peaks within ±3 px is 1.002;
- the median ratio of the clean-model sums in 51 × 51 px boxes is 0.998;
- the restoring beams agree to 0.1 %;
- the median of the mean MFS residual in those boxes is 3.9e-5 for R
  against 3.6e-5 Jy/beam for O\*.
The per-source aperture ratios run from 0.90 to 1.14, with one at 1.45. The
aperture-minus-annulus estimate of section 5 likely picks up the arms'
different low-level residual structure around the sources, not a flux-scale
difference. This is a hypothesis, not tested. Q3's frozen rule stands, and
the reading stays LOSS. Before that rerun, a new note should fix a model-based
flux measure as well.

**Next steps (owner decisions):** (1) parallelise rang's Sd solve inside an
interval (over baselines or antennas, not only intervals; an engineering
change, byte-identical or tolerance-checked gains as the check), then repeat this cut
at tier 1 in a quiet window; (2) a native WSClean build for O, if a WIN ever
appears (section 4.4); (3) Q3's measure, as above; (4) an external
catalogue for flux (the section 5 gap).
