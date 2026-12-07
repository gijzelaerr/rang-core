# Rang: selfcal images that start from the previous round's model

Status, 2026-12-07: **measured, null (section 4): 0.67 times the selfcal stage, but the deepest
negative 5.9σ deeper against a limit of 1σ; `selfcal.warm_start` removed.** Protocol and
tolerances were frozen before the code (2026-12-06). Branch
`selfcal-speed`. A speed claim that changes results, so it carries a tolerance
(coordinator, 2026-12-06: image rms, peak flux of the bright sources, gain difference).

## 1. What and why

A selfcal run of three rounds makes four images, each cleaned from an empty model: 614, 700, 735
and 865 s on ESO 137-006 with the f32 minor loop (glacier, 8 shared slots;
[speed-research-2.md](speed-research-2.md) 4d), 2,914 of the stage's 3,351 s. The sky is the same
in every round; only the gains change, by less each round. Proposed: image `k` starts from image
`k − 1`'s model. GeMClean predicts that model once, cleans the residual to the round's threshold
and writes the sum. WSClean's `-continue` and CASA's `tclean` with an existing model do the same;
no novelty.

- `gemclean -start-model <prefix>`: reads `<prefix>-NNNN-model.fits` per output channel (same
  grid, refused otherwise); the measurement's residual is taken against start + increment, the
  written model is the sum, everything else is unchanged. Without the flag: same bytes.
- `selfcal.warm_start: true` (default false): images 2.. get `-start-model` of the image before.

Post hoc, 2026-12-06, before any full-size run: the automatic masks are carried between images
(`-save-masks`), because a start model's positions were otherwise outside phase 2's masks
(section 3).

Known risk: a component placed wrongly in round 1 (on a calibration artefact) is never removed by
a restart; it can only be cancelled by negative components. The tolerance below is what decides.

Related, not built: the config already cleans early rounds shallower (`clean_cutoff: [3, 2, 1.5,
1]`), so "shallower early rounds" (item e of the plan) has little left; it is recorded here as
already in place and gets no arm unless warm start fails.

## 2. Protocol (frozen)

Host nash (label on every timing), one job of 8 slots at a time, the MS and the crosscal tables
copied into `~/rang-data/outputs/20261206-imager-next/`. One build of this branch. Both arms run
`rang-core run --force apply --force selfcal` with the configuration of `run-single`
(`D:/rang/outputs/20261205-eso137-masked/config-single.yaml`), back to back:

- **B**, baseline: as is.
- **W**: `selfcal.warm_start: true`.

**Yardstick, computed before W is read.** Two existing runs that differ only in the minor loop's
precision (the f64 showcase run and `run-single`, f32) give the size of differences that mean
nothing: Y_img (rms of the final-image difference off and on source, in σ), Y_peak (largest
relative difference of the peak fluxes of the 20 brightest compact sources), Y_gain (rms and
largest difference of the final gains, amplitude in % and phase in degrees, unflagged solutions).
If B on nash against `run-single` gives larger figures, those are the yardstick.

**Tolerance.** W against B:

1. final image: ring rms (12-25′) at most 1.02 times B's; peak / rms at least 0.98 times;
   deepest negative not deeper by more than 1σ; peaks above 5σ off source not more than B's + 10 %;
2. peak fluxes of the 20 brightest compact sources: every relative difference at most
   max(1 %, 2 Y_peak);
3. gains of every round's table: rms and largest difference at most 2 times Y_gain;
4. image difference W − B: off and on source at most 2 times Y_img.

**Speed.** The selfcal stage's wall time, same host, back to back: W at most 0.75 times B's for a
"go"; between 0.75 and 0.9 "small"; above 0.9 "no gain".

**Outcomes.** Tolerance met and go: proposed to the owner as the default for selfcal. Tolerance
met, small or no gain: stays an option, numbers recorded. Tolerance not met: null, the option is
removed unless a term fails only against a yardstick that B itself fails.

Reported, not gated: components, sub-minor loops and major cycles per image, model flux per round,
negative model flux, wall time per image.

## 2a. Yardstick, measured 2026-12-06 before any warm-start run

`research/results/selfcal-warm-start-scripts/compare_runs.py` on the f64 showcase run
(`D:/rang/outputs/20261205-eso137-showcase/lband/run`) against `run-single` (f32), both on
glacier. On source is |I| > 5σ of the first run's final image; compact sources are the 20
brightest maxima above 50σ whose 5 x 5 box holds more than half of the 15 x 15 box's flux
(faintest 6.7 mJy/beam).

| | f64 showcase | `run-single` (f32) |
| --- | ---: | ---: |
| ring rms, µJy | 19.83 | 19.77 |
| peak / rms | 12,150 | 12,187 |
| deepest negative, mJy | −0.727 | −0.736 |
| residual peaks above 5σ within 55′ | 25 | 19 |

- **Y_img:** 0.135σ off source, 2.32σ on source, largest 44σ.
- **Y_peak:** 0.20 % (median 0.04 %).
- **Y_gain:** phase rms 0.027°, 0.045°, 0.021° (rounds 1 to 3), largest 0.21°; amplitude (round
  3, Sa) rms 0.027 %, largest 0.17 %.

So the tolerance of section 2 reads: peaks within 1 %; gains within 0.09° rms and 0.43° at most
in phase, 0.054 % rms and 0.33 % at most in amplitude; image difference within 0.27σ off source
and 4.6σ on source, unless B on nash against `run-single` moves the yardstick up.

## 3. Implementation notes (2026-12-06; built and tested, not measured)

**Design.** `gemclean::measure::Started` wraps a `Measurement` and adds the channel's start model to
the model in `residual`; `gram_apply`, `release` and `shares_parked` are the inner one's. Every
deconvolution is generic over `Measurement`, so the loops are untouched: they work on the increment,
their first residual is that of the start model, and each major cycle's residual is taken against
start + increment. `cli.rs` adds the start model to the models before anything is written, so the
per-channel and MFS model images, the restored images, the report's `run.model_flux` and the model
column (predicted from the files just written) are the sum. Without the flag the wrapper holds no
start model and forwards every call. The images are read with `predict::read_model` at
`predict::model_paths(prefix, channels_out)`: `<prefix>-model.fits` for one channel,
`<prefix>-NNNN-model.fits` otherwise; a missing file, another size, pixel scale (1e-9 relative) or
phase centre (1e-9 rad) is refused before anything is written. The channel frequencies of the
start images are not compared with this run's.

**Paths.** Run in the tests: Stokes I; multiscale with two joined channels and
`-fit-spectral-pol 2` (also with `-auto-mask`); Högbom with one channel; Högbom with two channels
cleaned one by one and `-single`; the selfcal stage's own images (Högbom, one channel). Taken by
construction, not run: multiscale with one channel or channels not joined, joined Högbom, a FITS
mask, and the model column written after imaging (it is predicted from the model files, which
hold the sum; every test passes `-no-update-model-required`, as the pipeline's selfcal images
do not need the column). Without the flag the bytes are the same by construction (the wrapper
forwards); the suite's byte and hash tests pass, no comparison against a build without the
change was made. Refused with a message:
`-predict`, `-replay`, `-replay-dump`, any `-pol` other than I (so also several polarisations),
`-stop-rule certified`, `-gram-operator`, `-floor-iterations`, `-audit`.

**What a user sees.** `<name>-dirty.fits` (per channel and MFS) is the residual of the start
model, not the dirty image. `<name>-report.json` gets `start_model` (`prefix`, `flux`: the MFS
model's sum of the start, `channel_flux`), only with the flag. The log has a line `start model:`.

**Limits found while testing** (for the measurement's reading):

- `-auto-threshold` is computed on the residual each major cycle. Continuing a converged
  `-auto-threshold` run with the same sigma is therefore not a no-op where the residual's robust
  sigma still falls as sidelobes go (small simulated MS: one run to 1σ ends at a peak of 2.3σ of
  its own final residual; continued, 1,057 more components). With an absolute `-threshold` the
  continued run adds 0 components and returns the same model and residual.
- `-auto-mask`: the mask's second phase covers the components of this run only, not the start
  model's. Flux left at the start model's positions below the automatic mask's sigma is then not
  cleaned to the automatic threshold. A FITS mask (`cleanmask_method: breizorro` or a path) does
  not have this limit. The protocol's configuration has `cleanmask_method: [wsclean]`
  (`cleanmask_thr` 6, 5, 4, 4 against `clean_cutoff` 3, 2, 1.5, 1), so arm W meets exactly this:
  in images 2 to 4 the residual at the start model's positions between the cutoff and the mask
  threshold stays. Seeding the automatic mask with the start model's nonzero pixels would lift
  it; that is a change to the mask, not made. Not changed here (section 1: the masks are computed on the residual as
  before).
- The start images (one n² f64 image per channel) are read before the `-memory-limit` estimate is
  made, so they are in its measured resident part; the one n² sum made during each residual is
  not. (An earlier version of this line said the images were not in the estimate; wrong.)

**Pipeline.** `selfcal.warm_start` (bool, default false, out of the stage hash at its default):
`_selfcal_image` puts `-start-model <prefix of the image before>` before `-name` for images 2, ...,
rounds + 1; the image's record gets `start_model`. The selfcal stage directory is made fresh on
every run and every image is made again, so there is no resumed round whose prefix could be
missing; image 1 copied from the `image` stage keeps the round-1 prefix.

**Tests** (`tests/test_gemclean_start_model.py`, a 128² simulated MS with two point sources and
a Gaussian, off centre; multiscale, two joined channels, `-fit-spectral-pol 2`):

- `test_a_shallow_run_continued_equals_one_run_to_the_threshold`: `-threshold 0.05` continued to
  0.002 Jy against one run to 0.002 Jy. Measured: model flux 3.9955 against 3.9872 Jy (+0.21 %),
  residual difference 0.076 rms and 0.39 at most in units of the residual's robust sigma, sigma
  ratio 0.982 (asserted: 1 %, 0.10, 0.5, 3 %). Högbom, one channel: +0.07 % flux, 0.051 rms.
  The residual here is sidelobe-limited, not thermal; "a few per cent of the noise" was the aim
  and 5 to 8 % is what the test image gives.
- `test_a_converged_model_continued_adds_nothing`: 0 components, the same model and residual
  (also with `-auto-mask 5`).
- `test_other_paths_take_a_start_model`, `test_a_start_model_on_another_grid_or_missing_is_refused`
  (size, scale, channel count, single-channel name, phase centre moved by 1″),
  `test_warm_start_is_off_by_default_and_out_of_the_hash`,
  `test_the_stage_starts_images_2_on_from_the_image_before` (the real stage, both settings).
- Rust: `start_model_is_refused_where_it_is_not_implemented` (`cli.rs`).

### 3a. The automatic masks are carried (2026-12-06, post hoc, before any full-size run)

The second limit above made arm W unreadable under the protocol's `cleanmask_method: [wsclean]`,
so the masks are carried:

- `gemclean -save-masks` (with `-auto-mask` or `-abs-auto-mask`) writes `<name>-masks.fits`:
  BITPIX 8, one n x n plane per scale with `-multiscale` (the per-scale masks `Run.masks`, the
  component centres cleaned while the masks were tracked), one plane of scale 0 for Högbom (the
  nonzero pixels of what the run added, with the masks it continued). The header has the image's
  CRVAL, CRPIX and CDELT, `NSCALES` and `SCALEnnn` in pixels. A run that ended before its masked
  phase writes what that phase would have used (multiscale tracks from the first component), so
  the planes can be empty only when nothing was cleaned.
- `-start-model <prefix>` with an automatic mask reads `<prefix>-masks.fits` when it exists.
  Where the seed is OR-ed in: multiscale, at the one place the per-scale masks are made
  (`run.masks` in `run_multiscale_masked`, before the loop), so phase 1 tracks into the seeded
  planes and phase 2 (`use_masks`) cleans inside seed OR this run's marks; Högbom and joined
  Högbom, where radler's mask is made at its first use (`mask::seeded(from_models(..), seed)` in
  `gemclean::run_masked` and `joined::joined`, two places each). The FITS mask and
  `-fits-mask-scales` paths are untouched (`clean_scales` is read only while the scale masks are
  not in use, as before).
- Refused: masks of another size, pixel scale or phase centre; another scale list (count, or a
  scale differing by more than 1 %: the automatic scales follow the theoretic beam, which moves
  a little with the flags between rounds, so exact equality would refuse the pipeline's own
  rounds; the 1 % is a choice, not measured); `-save-masks` without an automatic mask, with
  several polarisations, with `-predict` or `-replay`, or with `-channels-out` above 1 not
  joined. No file: one warning line and empty masks, as before. Channels cleaned one by one
  never carry masks (a warning).
- Also added: start images whose `CRVAL3` differs from the run's output channel by more than
  1 kHz are refused (images without a frequency axis are not checked).
- Pipeline: with `selfcal.warm_start` every image whose argv has `-auto-mask` or
  `-abs-auto-mask` gets `-save-masks`. Image 1 is then not copied from the `image` stage
  (`_image_stage_reuse` compares argv), so it is made again; the protocol forces selfcal only,
  where this plays no part.
- Tests (same file): `test_the_continued_run_cleans_inside_the_earlier_masks` (first run to
  0.05 Jy in its masks; continued to 0.002 Jy with a mask level its own phase 1 does not reach:
  largest |residual| inside the first run's masks 0.0466 Jy before, 0.0018 Jy with the masks
  carried, 0.0472 Jy with the masks file absent; the masks only grow),
  `test_start_masks_of_another_grid_or_scale_list_are_refused`,
  `test_without_the_flags_nothing_is_added` (no masks file, report without `start_model`, and
  `-save-masks` leaves the images' bytes as they are), `test_a_plain_run_carries_its_mask`
  (joined Högbom), and the stage test now with `cleanmask_method: [wsclean]`. Not run:
  single-channel multiscale and single-channel Högbom with masks saved.
- The `-auto-threshold` limit (first bullet of the limits) stands: the threshold is still
  computed on each run's own residual.

## 4. Measured, 2026-12-07 (host nash, shared and loaded): null

**Verdict by section 2: tolerance not met, so null; `selfcal.warm_start` is removed** (the schema
key, its pipeline plumbing and the two stage tests). The stage is 0.67 times the baseline's, a
"go" on speed alone, but the deepest negative is 5.9σ deeper against a limit of 1σ, a fixed term
that no yardstick moves. `gemclean -start-model` and `-save-masks` stay as research flags, off by
default (not what the rule names; the coordinator may overrule).

Run root `nash:~/rang-data/outputs/20261206-imager-next/` (`run-B`, `run-W`), binary of commit
5684f5ad, 8 slots under the heavy lock, nice 19. Compact archive:
`research/results/selfcal-warm-start/` (both comparisons, per-image counts, configurations,
receipts, logs, `/usr/bin/time`).

**Deviations from section 2, dated 2026-12-07, post hoc.** B was a full run (flag, calibrate,
apply, selfcal) and not `--force apply --force selfcal`: the run state copied from glacier names
Windows paths. W was seeded with B's `flag`, `calibrate` and `apply` directories and forced apply
and selfcal on the same MS. That the inputs are equal shows in round 1: the same 178,833
components, 6 major cycles and model flux 65.194 Jy, and round-1 gains equal to 5e-16°.

**Speed (selfcal stage, back to back).**

| | B | W | W / B |
| --- | ---: | ---: | ---: |
| selfcal stage, s | 8,688.4 | 5,782.8 | 0.67 |
| the four images, s | 7,112 | 4,265 | 0.60 |
| major cycles, images 1 to 4 | 6, 7, 7, 7 | 6, 3, 3, 3 | 27 → 15 |
| components per run | 178,833; 298,378; 411,453; 469,638 | 178,833; 88,531; 135,918; 107,321 | |
| image wall, s | 1,498; 1,713; 1,834; 2,068 | 1,483; 969; 871; 943 | |
| apply stage, s (same work, load only) | 314.9 | 390.5 | |
| whole run, wall and peak RSS | 2:46:45, 22.3 GiB (with flag 417 s, calibrate 523 s) | 1:43:00, 22.7 GiB | |

Sub-minor loops were not read.

**Yardstick.** B on nash against `run-single` on glacier gives larger figures than section 2a, so
by section 2 these are the yardstick (`compare-runsingle-B.json`; the pair also differs in host,
binary and the crosscal run): Y_img 0.275σ off source, 6.16σ on source, largest 270σ; Y_peak
1.13 %; Y_gain phase rms 0.071°, 0.069°, 0.046°, largest 0.27°; amplitude rms 0.061 %, largest
0.29 %.

**Tolerance, W against B** (`compare-B-W.json`):

| term | B | W | limit | section 2a's limit | |
| --- | ---: | ---: | --- | --- | --- |
| ring rms, µJy | 19.84 | 19.50 | ≤ 1.02 × | | pass (0.983) |
| peak / rms | 12,183 | 12,337 | ≥ 0.98 × | | pass (1.013) |
| deepest negative, µJy | −745.0 | −861.9 | ≤ 1σ deeper | | **fail: 5.9σ deeper** |
| residual peaks above 5σ | 21 | 1 | ≤ B + 10 % | | pass |
| compact peaks, largest difference | | 0.66 % | 2.27 % | 1 % | pass |
| gains round 2 (Sp), phase rms / largest | | 0.104° / 0.38° | 0.138° / 0.54° | 0.09° / 0.43° | pass (2a: fail) |
| gains round 3 (Sa), phase rms / largest | | 0.122° / 0.42° | 0.092° / 0.54° | 0.042° / 0.43° | **fail** |
| gains round 3 (Sa), amplitude rms / largest | | 0.082 % / 0.31 % | 0.122 % / 0.58 % | 0.054 % / 0.33 % | pass (2a: fail) |
| image difference off / on source, σ | | 0.50 / 4.23 | 0.55 / 12.3 | 0.27 / 4.6 | pass (2a: off fails) |

Two terms fail under either yardstick. Read per round as in 2a, round 3's phase rms limit is
2 × 0.046°; with the largest of the three rounds (2 × 0.071° = 0.14°) it would pass, and the
deepest negative alone decides.

**Reported, not gated.** Model flux per image, Jy: B 65.19, 66.43, 66.30, 66.34; W 65.19, 65.57,
65.59, 65.70 (final −1.0 %). Negative model flux, Jy: B −10.95, −6.39, −7.85, −8.22; W −10.95,
−9.88, −10.61, −11.10. The deepest negative is the same pixel in both arms, 14.7′ from the centre,
the negative-component artefact of `research/dr-limit.md`. The largest image difference is at the
core (−3.2 mJy on 217 mJy/beam, 162σ).

**Reading (post hoc).** A warm start never takes a component back, so round 1's negative
components (−10.9 Jy, the first image's errors before any selfcal) stay in every later model,
where the baseline's later images hold −6.4 to −8.2 Jy. The image is otherwise not worse: lower
rms, one residual peak above 5σ against 21. Not claimed as better: the rule is not met.

**If reopened.** A new frozen note on a new branch, after `research/wide-mask.md`'s arm M4 shows
whether `-no-negative` removes the artefact: a warm start without negative components, or one
that starts from round 2's model on.
