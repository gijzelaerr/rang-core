# Rang: selfcal images that start from the previous round's model

Status, 2026-12-06: **proposed; protocol and tolerances frozen before the code.** Branch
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
