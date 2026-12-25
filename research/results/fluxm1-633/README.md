# Why RF missed the R0s model-flux bound (#633, #430)

**2026-12-24, post hoc diagnosis from saved outputs.** With `-fast-subminor`
(RF), CLEAN ran out of masked cycles on the final image. Its fifth minor
loop stopped on the peak rule, with a cutoff of **41.336 µJy** against a
**34.168 µJy** target. Both cycles allowed after mask creation had been
used. With the option off (R), CLEAN reached its target. All six WSClean
3.7/3.8 Q-conv runs reached theirs with up to 12 masked cycles allowed.

The evidence points to this difference in depth as the cause of the
`flux_m1` miss. Across 339 matched sources RF agrees to **0.0054%** with
an earlier Q stopped at the same limit. It is **0.408% low** against a
deeper image made from the same calibrated Q data. The reports establish
that RF hit the cap. Only a deeper RF image can measure how much it cost.

## What the stops mean

R is `rW-1` and RF is `rF-1` under
`nash:/home/gijs/rang-data/outputs/20261223-wsc38/q/`. Both used the CI wheel
of `4846ab73`. Their parsed selfcal YAMLs differ only by `-fast-subminor`
on all three images ([RF config](../g7-nash/wsc38/receipts/rang-selfcal-r0s-rf.yaml),
lines 9–60). ILTJ153010, 4096² at 2″, three joined bands, two spectral
terms, single mode, gain 0.1, mgain 0.9, 16 threads. Mask thresholds were
10σ, 6σ, 6σ and the deep target was 0.5σ throughout.

Each row below comes from `<arm>/selfcal/selfcal/ILTJ153010/<stage>/`,
`gemclean.log` lines 1 and 4–16, `image-mask.json` line 1 and
`image-report.json` line 1 (`run.cycles`, `model_flux`, `model_pixels`).
Peaks are absolute **start** peaks in the mask. Levels are µJy. The
last column is the cycle's own `stop`. All six top-level stops say
`Threshold`.

| Image | Arm | Model Jy | Pixels | Components | Peak 4 | Peak 5 | 10% peak 5 | Target 5 | Stop 5 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| round-1 | R | 4.116058 | 3570 | 42513 | 840.45 | 132.25 | 13.22 | 35.58 | Threshold |
| | RF | 4.111549 | 3538 | 39549 | 1348.58 | 371.44 | 37.14 | 35.68 | PeakRule |
| round-2 | R | 4.359494 | 5601 | 48808 | 524.39 | 141.86 | 14.19 | 33.92 | Threshold |
| | RF | 4.352656 | 5571 | 42590 | 685.55 | 143.20 | 14.32 | 34.03 | Threshold |
| final | R | 4.360445 | 5587 | 47611 | 527.11 | 135.55 | 13.55 | 33.87 | Threshold |
| | RF | 4.344292 | 5534 | 41141 | 1198.38 | 413.36 | 41.34 | 34.17 | PeakRule |

Source lines below refer to the wheel commit. The joined loop and mask
files are unchanged at `56ddff3c`.

1. **The paths diverge before any solve.** Image 1 starts at 185.8166 mJy
   with a 2.087817 mJy threshold in both arms. Both pick 318 components in
   cycle 1, but `abs_flux` is 1.138568 / 1.138656 Jy (R / RF) and cycle 2
   starts at 19.524 / 19.455 mJy. At stage entry RF keeps only pixels
   at or above `max(target, (1 − mgain) × peak)`, then picks from that set with
   an image-sized PSF window. R picks from the working map with corrections.
   A pixel that rises above the cutoff later cannot join RF's set until a
   new stage. See `core/src/gemclean/cli.rs` lines 920, 1015, 4212–4229,
   `core/src/gemclean.rs` lines 1269–1359 and
   [joined.rs](../../../core/src/gemclean/joined.rs) lines 797–857, 931–945.
2. **The same mask schedule produces different peaks.** All six runs stop
   cycles 1–3 on `PeakRule`, `PeakRule`, `Threshold`, freeze their own
   model support after 3 and double the minor gain to 0.2 for 4–5.
   Outside-mask picks are zero. On the final image cycle 3 targets
   473.29 / 473.58 µJy. After major recomputation, cycle 4 opens at
   527 / 1198 µJy, so its peak rule sets 52.71 / 119.84 µJy. It takes
   21,886 / 9,995 components. Cycle 5 takes 11,243 / 16,783. Of the
   final 6,470-pick shortfall, 6,351 are in the masked phase.
   See `joined.rs` lines 736–766, 885–909, 1021–1056 and
   [mask.rs](../../../core/src/gemclean/mask.rs) lines 472–498, 532–535.
3. **The cap hides behind the summary.** The threshold check precedes the
   peak check (`joined.rs` lines 861–867, 885–901). The absolute RF
   candidate peak at the break therefore lies in [34.168, 41.336) µJy
   to rounding. The exact value is unreported. After any picks,
   `PeakRule` requests another cycle (965–980). `AutoState::end_stage` cancels it
   because 5 − 3 = 2 (`mask.rs` lines 512–531, `cli.rs` lines 606, 675,
   905, 1151). The global budgets are 20 cycles and a million picks.
   `joined.rs` lines 739–743 map this cancellation to `StopReason::Threshold`.
   The log's line 14 describes the earlier mask switch.

The record cannot distinguish the first differing pick or separate the
fixed candidate list, PSF window and changed mask as causes of the high
masked peak. The mask schedule, minor gain and nominal stopping rules
are shared. The high peak makes the common two-cycle budget bind.

## Where the flux went

[The pair driver](../g7-nash/wsc38/q38.py) (lines 139–171) calls
[scatter.py](../caracal-compare-430/R0s/scatter/scatter.py) (lines 94–108).
[score.py](../selfcal-caracal-65/score.py) (lines 317–342) selects catalogue
positions whose comparator peak reaches 10 times its residual robust rms.
[flux.py](../flux-gap-65/flux.py) (lines 69–97, 138–164 and 181–201) sums
each MFS model within a radius of 1.5 × its own BMAJ and takes the
**median of the source ratios**. In `pairs/flux-rF-1-R.json`, row keys
`R` and `O` mean RF and R respectively. The R comparator uses amendment
14's `r1-W` scores (`rW-1/result.json` records the 60-file hash check).

For images 1–2 I projected those same 339 positions into each saved
`image-MFS-model.fits` and repeated the aperture sum. These are diagnostic
reads. Image 1 has 44 / 45 empty apertures, so the fixed subset requires
positive flux in both arms at all three stages. The final FITS are absent
from the extract. Its totals come from the reports and its apertures
from the scored rows.

| RF relative to R | Whole plane | Median on positive pairs | Median on fixed 294 | Median difference on positive pairs |
|---|---:|---:|---:|---:|
| Image 1 | −0.1095% | −0.0416% (294) | −0.0416% | −1.92 µJy |
| Image 2 | −0.1569% | −0.0155% (339) | −0.0135% | −0.47 µJy |
| Final | −0.3705% | −0.4689% (339) | −0.4150% | −10.28 µJy |

The aperture deficit shrinks after solve 1, then jumps on the last
image. Image 2 reaches the deep threshold even in RF. Its two models
share only 4,074 nonzero pixels (1,527 R-only, 1,497 RF-only), so a
change in support alone is a poor predictor of this miss.

On the final image 308/339 apertures are lower in RF. Sorting by R model
flux, the faintest 85 have a median deficit of 0.984%, the brightest 84
only 0.125%. This argues against a uniform scale error. In the restored
aperture the median change in convolved model is −10.23 µJy and in
residual +10.34 µJy (`t_C`, `t_R`, pair file lines 17–23). The restored
aperture ratio is 1.00052 and PyBDSF gives 1.00016. These medians are
computed separately. Against the six Q runs RF leaves 7.96–8.15 µJy
less in the median model aperture, with 299–312 lower out of 339–340.
This is a change in how CLEAN divides flux between model and residual.

**Independent depth control.** [Amendment 16](../../caracal-compare-430.md)
lines 2721–2745 describe re-imaging `r1-Q` with its calibration fixed (`iC`, limit
12). [Its log](../caracal-compare-430/R0s/scatter/receipts/iC/out/image-3.log)
(lines 275–278 and 324–327) shows cycle 5's 41.71 µJy cutoff followed by
4,671 more picks in cycle 6 to 33.83 µJy. Joining
[its rows](../caracal-compare-430/R0s/scatter/receipts/pairs/flux-iC-r1.json)
to RF by exact RA and Dec gives all 339 matches. The median ratios are
`iC/r1-Q = 1.004095`, `RF/r1-Q = 0.999946`, `RF/iC = 0.995922`.
Those are direct per-source comparisons. This control isolates final
depth on Q. The original RF comparison still fails.

## Gains and held-out residuals

Each solve predicts from three model planes and fits Sd (phase and delay,
120 integrations) to `DATA`. Each apply corrects `DATA` afresh. The next
image sees `CORRECTED_DATA` and accumulated flags
(`python/snel/core_pipeline.py` lines 5036–5046, 5168–5198, 5224–5237,
5260–5268, `cal_selfcal.py` lines 15–18). There is no amplitude solve
to absorb and compound a flux-scale error.

| Solve | Iterations R / RF | Common valid cells | Phase rms / abs p95 | Delay rms | Solver flags added R / RF |
|---|---|---:|---|---:|---|
| 1 | 35 / 35 | 48,868 | 0.0418° / 0.0809° | 0.697 ps | 24,917 / 24,873 |
| 2 | 36 / 36 | 48,866 | 0.0409° / 0.0887° | 0.624 ps | 1,262 / 1,195 |

Compared XX and YY over valid time × frequency × antenna cells in
`round-*/gains.qc/Sd/Sd_0`, phase of RF times conjugate R, and delays
from `gains.qc.delays.npz` over both intervals, 63 antennas and both hands.
Zero validity mismatches, zero clipped, maximum amplitude departure from
unity 2.23 × 10⁻¹⁶ or less. Visibility flag counts differ
(`selfcal/selfcal/summary.json`, R lines 216–242, 390–416, RF 218–244,
393–419). Small phase and flag changes could still shift a later peak.

`q1_f` divides robust rms values (1.4826 MAD, central 1°) of dirty
Stokes I residuals on held-out channels 4 and 5 modulo 8, with the
fixed K and r1-Q validity mask. F corrects the visibilities with the
last Sd phase and delay fitted on training channels and evaluated on
held-out channels, then subtracts the final model predicted in 64 groups.
N omits the gain correction.
See [post-rf.sh](../g7-nash/wsc38/post-rf.sh) lines 3–6, 17–21,
[post.sh](../caracal-compare-430/post.sh) lines 48–68, `score.py`
lines 111–150, 195–255, 277–281, 360–388 and
[bounds.py](../caracal-compare-430/bounds.py) lines 53–72.

From `pairs/{F,N}-{R,rF-1}.json`, F rises from 61.9133 to 61.9791 µJy
(+0.1062%, bound 0.1%). N rises from 64.0726 to 64.1619 (+0.1394%).
The difference persists with the scoring gain correction removed.
In amendment 16's [saved scores](../caracal-compare-430/R0s/scatter/receipts/pairs/),
`F-r1.json` gives 61.9807 and `F-iC.json` 61.9492 µJy with gains held
fixed. Depth can move F, though the separate contributions in RF remain
unknown. Against the six Q-conv runs RF is 0.0422–0.0940% higher.

## Why step 1 passed

`6f397604:research/compact-subminor-633.md` lines 160–185, 219–242
(`20261223-compact-subminor-633/`) tested image 1 alone against WSClean
3.7, with the two-cycle cap on both. Its 1% whole-plane test gave F/W
1.00028 and R/W 1.00138. The mask switch was 3, major count 5 and
restored difference 0.024σ for F. There was no final aperture or
held-out gate. Even that F run configuration shows `PeakRule` at cycle 5
in the [two-build check](../g7-nash/wsc38/receipts/rfcheck.json)
lines 46–47, 267–276 and 504–513. Image 1's peak-rule cutoff exceeded
target by only 1.46 µJy, versus 7.17 µJy in RF's final image.

Q-conv alone gets `-auto-mask-nmiter 12` on image 3
([q-fair.sh](../caracal-compare-430/R0s/fair/q-fair.sh) lines 16, 49–53).
Two Q runs took five cycles and four took six. In the
[frozen pairs](../g7-nash/wsc38/receipts/pairs.json), R/Q gives M1
1.000285–1.000583. RF/Q gives **0.995768–0.995971**, outside
[0.998, 1.002] in all 18 pairs, with only M1 failing. These are three
repeats against six comparators on one field.

## Reproduction

On glacier, with the supplied extract and NumPy 2.5.5, Astropy 8.0.3,
PyYAML and numcodecs 0.18.0, run from the worktree root

```powershell
python research/results/fluxm1-633/compare.py C:\Users\gijsm\Build\tmp\20261224-fluxm1\d
```

[compare.py](compare.py) verified the config difference, four FITS hashes,
model sums (within 10⁻⁷ Jy of the reports) and the archived pair summary.
It reproduced M1 and Q1 from the rows and robust rms for all 21 RF pairs.
Ruff 0.17.3, Rust formatting and Clippy, four mask and sub-minor tests
and five index and licence tests passed. No new pipeline run, random
draw or change to the scorer. The #633 note was available in local Git
history. The GitHub issue itself was inaccessible.

## For the coordinator

**RF as run is killed by [§10.4](../../g7-nash.md) on M1.** The separate
#633 compact implementation remains undecided. Step 1 tested the existing
option only.

**Proposed confirmation on nash, 16 threads.** Hold RF's calibrated data
and flags fixed. Replay `rF-1/.../final/gemclean.log` line 1 to a fresh
prefix, changing only `-auto-mask-nmiter 2` (implicit) to 12. Check the
first five cycles against RF, then require a genuine `Threshold` minor
stop. Reuse the same Q apertures and R comparison, and rescore F with
unchanged gains. If M1 still misses any Q bound after reaching target,
depth alone is insufficient. Then compare both minor paths on the same
RF data and record the peak pixels and mask support.

Budget about 4 min for one extra image with a retained MS (205 s for
five cycles in RF's log, line 16, plus roughly one cycle).
[inner2.sh](../g7-nash/wsc38/inner2.sh) line 51 calls
[clean.sh](../g7-nash/wsc38/clean.sh) line 20 to remove `rF-1/run.ms`.
Without a checkpoint, allow about 25 min for a staged RF chain (1,177 s
plus staging) and the extra image. Read M1 first from the new model at
the archived positions. Budget another 13 min for RF postprocessing if
rescoring Q1, plus pairing time ([chain.log](../g7-nash/wsc38/receipts/chain.log)
lines 129–134, 256–260). These are estimates from the old receipts.

## Confirmation replay: frozen reading (2026-12-24, before the run)

Proposed, not yet run. Queued on nash after R3 and the #608 re-solve.

- **Data.** RF's calibrated data and flags, held fixed: rF-1, restaged with the #430 build. Replay RF's final image with exactly the same command, changing only `-auto-mask-nmiter 12` (it was implicitly 2). If it fits the same slot, also replay R's final image (rW-1) with the same single change, so both arms are compared at one setting.
- **Validity.** The replayed RF image must end on a genuine `Threshold` minor stop. If it does not, the run is void and decides nothing.
- **Reading.** Rescore M1 against the same six Q comparators and apertures, with the unchanged 0.2% bound.
  - If M1 passes in every pair: the early cycle-budget stop is confirmed as the cause of the flux miss.
  - If it reaches Threshold and still misses any pair: the early stop is not the whole cause.
- **Not a speed result.** RF's 26–29% was measured with the early stop. Any later speed claim needs new full-pipeline timings at the corrected depth.
- **Still open.** Why RF's masked peak is higher stays open: the fixed candidate list, the PSF window and the mask are not separated.
- **Related.** The misleading `Threshold` label is issue #642.

## Confirmation replay: result (2026-12-25, nash, measured)

Run under the frozen reading above, which is unchanged. Run root
`nash:/home/gijs/rang-data/outputs/20261225-chain/fluxm1/` (31 GB; the staged MSs were deleted after
use). Code: [replay/replay.py](replay/replay.py) and [replay/extra.py](replay/extra.py). Receipts:
[replay/receipts/](replay/receipts/).

**Reading: M1 passes in all six Q pairs. The early cycle-budget stop is confirmed as the cause of RF's
flux miss.**

**How it ran.**
- **Input.** wsc38's `K/target-flagged.ms` was copied into the run root. Its tree SHA-256 equals
  amendment 14's `input-check.json` (63 files).
- **Restage.** Each arm's selfcal was re-run with `venv-W`, its archived `selfcal.yaml`, amendment 14's
  staging and `r-fair.sh`, shared slots and no core binding. Both reproduced their archived FITS byte
  for byte: RF 60/60 against `rF-1/result.json`, in 1,406 s; R 60/60 against `rW-1`, in 1,657 s. So the
  replays see the arms' own calibrated data and flags.
- **Replay.** Each arm's archived final `gemclean.log` line 1 was run again. Three things differ: the
  `-name` prefix (`<arm>/replay/image`), the MS path (the restaged copy), and `-auto-mask-nmiter 12`
  added before the MS. Nothing else changed.
- **Scoring.** The rows of `q/pairs/flux-{rF-1,R}-q3{8,7}-{1,2,3}.json` were rescored. M1 is
  `flux-gap-65/flux.py`'s `terms` at the same 339–340 positions, against the same Q-conv M1 values. Its
  median ratio is read against the unchanged 0.2 % bound.
  - Before the run, `selftest` reproduced all 12 archived ratios (six RF, six R) and every row's M1
    exactly (`selftest.json`).
  - A trial of the whole chain on a 512² cut ran first (`trial-rF/`).

**RF replay** (`rF/replay/image-report.json`; levels in µJy).
- **Cycles 1–5** equal rF-1's exactly in start peak, target, components and stop.
- **Cycle 6** starts at 155.49 against a 33.83 target and takes 5,642 components. It stops on its own
  `Threshold`, so the stop is genuine and the run is valid.
- **Totals:** 46,783 components, model 4.352996 Jy (rF-1: 4.344292 Jy), 5,534 model pixels, 254 s.

| Q comparator | M1 replay | M1 rF-1 (archived) | Within 0.2 % |
| --- | ---: | ---: | --- |
| q38-1 | 0.999937 | 0.995799 | yes |
| q38-2 | 0.999995 | 0.995887 | yes |
| q38-3 | 0.999925 | 0.995872 | yes |
| q37-1 | 0.999972 | 0.995971 | yes |
| q37-2 | 0.999929 | 0.995838 | yes |
| q37-3 | 0.999939 | 0.995768 | yes |

**R replay.** R's final image already ended on a genuine `Threshold` in cycle 5, so 12 masked cycles
change nothing. All 20 final FITS are byte-identical to rW-1's. R's M1 is unchanged, 1.000285–1.000583.

**Beside the reading** (not gated, `extra.json`):
- RF replay against R gives M1 0.999575, against 0.995311 for rF-1 against R.
- RF replay against R replay gives the same 0.999575, since R's replay is R.

**Not measured here.**
- The other four R0s measures (q1_f, q2, flux_bdsf, imgdiff) were not rescored. The reading is M1 only.
- RF's held-out q1_f miss against R (0.106 %) is open.
- As the frozen reading says, this is not a speed result. RF's replayed final image took 254 s
  against 205 s, and a full RF chain at this depth has not been timed.
- Why RF's masked peak is higher stays open.
