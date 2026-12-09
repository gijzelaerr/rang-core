# Gate 3c on E2-N: attributing the GeMClean/WSClean excess

Issue #7 (gate 3c, v0.6.0). Branch `gate3c-attrib`, host nash. Frozen on 2026-12-07 before any
number in sections 3-5 was computed. It follows [gate3c-e2n.md](gate3c-e2n.md) section 7. No
frozen verdict is rescored here: gate 3c on E2-N stays not met as frozen in
[e2n-native.md](e2n-native.md) and [gate3c-e2n.md](gate3c-e2n.md), whatever this note finds.
Everything here is post hoc with respect to the gate's sources: the sources, the arms and their
scores were all seen before this note.

## 0. Seen before this note

- All of [gate3c-e2n.md](gate3c-e2n.md) section 7: G (GeMClean), W1 and W2 (WSClean 3.7, the
  same argv twice) stop on threshold after 7 major cycles; inner 0.7°, s_GW 1.20 % (G/W1 1.13 %,
  G/W2 1.28 %), m_GW 1.0000, s_WW 0.94 % (n 310), excess e 1.00 % (limit 0.5 %); strata E, D1, D2
  and F carry nothing; scatter by SNR bin falls from 2.0-2.6 % (10-15σ) to 0.05 % (> 200σ).
- From that table: a term that scales with the flux (beam, gridder kernel, w-terms, MFS
  weighting, primary beam) is bounded by the > 200σ bin at about 0.05 %. What is left is additive,
  about 0.26σ per source (e_d 0.263σ), flat in SNR.
- V1 of that run: dirty images agree to 1.1e-6 of the peak, so gridding, weighting and the data
  agree. Degridding (the major-cycle predict) was not compared.
- In simulation ([gate3c-averaging.md](gate3c-averaging.md) 5.6, A4): W1/W2 0.00 %, G/W1 0.16 %
  at matched depth, 26,000 components, 4 major cycles, 4 small Gaussians. On E2-N W1/W2 is 0.94 %
  (0.66 % in the two capped archived runs) with 1.0-1.2 million components. Whatever makes
  WSClean unrepeatable on E2-N is absent from the simulation.
- The clean logs (read 2026-12-07). Model flux per multiscale scale, in mJy:

  | Scale (px) | 0 | 10 | 19 | 39 | 77 | 154 | 308 | 616 | Total (Jy) |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
  | G | 2,464.5 | 426.3 | 267.9 | 78.7 | −55.4 | −52.8 | −102.8 | 89.3 | 3.12 |
  | W1 | 2,480 | 450.0 | 285.7 | 50.7 | −71.7 | −2.4 | −94.8 | 120.4 | 3.22 |
  | W2 | 2,470 | 438.2 | 294.6 | 69.7 | −56.9 | 17.7 | −90.8 | 123.4 | 3.26 |

  Scales of 77 px (2.6′) and up hold tens of mJy of either sign, and they differ between W1 and
  W2 as well as between G and W. The scorer fits a beam-fixed Gaussian (amplitude and centre
  free) to a 9 × 9 px cut of residual + model ⊛ beam, with no background term; the cut is smaller
  than the MFS beam's major axis (6.5 px).
- G's residual peak rose between cycles 5 and 6 (92 → 485 µJy); W1 and W2 also start several
  minor rounds on negative peaks of −0.3 to −0.6 mJy late in the run.
- GeMClean prints its scale gains as 0.2/psf-peak, WSClean as 0.1/psf-peak. Both use minor gain
  0.1 and sub-minor gain 0.2 by default (`cli.rs`, `multiscale.rs` read, not edited); the print is
  a convention and the simulation had it too.
- #36 (auto-mask switch one cycle early) closed as null ([automask-cycle.md](automask-cycle.md)).
- The calibrated MS of the 3c run and its venv are removed. The FITS of G, W1 and W2 (dirty,
  PSF, model, residual, image per channel and MFS), the calibration tables and the logs remain in
  `nash:~/rang-data/outputs/20261129-e2n-3c`.

## 1. Hypotheses

Each is a mechanism that E2-N has and the simulation lacked.

- **H-LS (large-scale pedestal).** The excess is a smooth background difference under the
  sources. Multiscale puts poorly constrained flux into scales ≥ 77 px; restored, it is a pedestal
  of a few µJy that differs between arms, and the background-free fit adds it to the source.
  E2-N needs large scales (diffuse emission, negative bowls); the simulation did not.
- **H-RES (residual inconsistency).** An arm's residual is not dirty − PSF ⊛ model for its own
  model (a predict difference or a residual left from before the last model update), so the
  restored images carry a term that is not in the model.
- **H-FIT (scorer amplification).** A 10σ MFS source is about 3.5σ per channel. The free-centre
  fit lets the centre wander with the local noise and model, which may amplify small arm
  differences.
- **H-PLAY-G (GeMClean's own play).** G ran once, and the frozen excess counts all of G's play
  as excess. If GeMClean diverges under a negligible perturbation as WSClean does, the GeMClean/
  WSClean term is two independent realisations, not a flux error.
- Not tested here, for the reasons in section 0: gridding, weighting and the data (V1),
  flux-proportional terms (bounded at 0.05 %), the restoring beam (the scorer refits the beam from
  each arm's PSF; checked as A0 below).
- Kept for Tier 1 toggles, not frozen yet: auto-mask timing, negative components, the largest
  scales, f32 against f64 multiscale.

## 2. Data, code and run root

- **Inputs.** The 3c run root's FITS for G (`d-clean/rang-run/image/ASKAPJ1745/image-*`), W1
  (`ws-n/ASKAPJ1745-clean-*`) and W2 (`w2/ws-n/ASKAPJ1745-clean-*`), and the scores
  `g3c-w1.json`, `g3c-w2.json`. They are hard-linked into this task's run root
  `nash:~/rang-data/outputs/20261207-gate3c-attrib/in`, so a clean-up of the 3c root cannot remove
  them. Nothing is written to the 3c root.
- **Code.** `research/results/gate3c-attrib/scripts/attrib.py`, written after this note is
  committed. It imports the gate's scorer helpers unchanged (`e1b_score.fit_cut`,
  `fit_psf_beam`, `restored_cut`, `_gauss`, `_open`; `e2_score3c_a.flux_at`), and nash's system
  Python (numpy 1.26.4, scipy 1.11.4, astropy 6.0.0).
- **Sources.** The inner-0.7° sources present in both `g3c-w1.json` and `g3c-w2.json` (section
  7's matched set, n 310), at the scores' candidate pixels.
- **Host.** Under `~/Github/rang/tools/heavy_lock.py`, `nice -n 19 ionice -c3`, normal priority,
  2 slots and 24 GB.

## 3. Tier 0: measures on the existing FITS (frozen)

Per arm X ∈ {G, W1, W2}, channel c and source: the re-restored image R = residual + model ⊛ beam,
with the beam fitted to that arm's channel PSF, exactly as the scorer does. Flux F = Σ_c over the 8
channels. For every variant below the statistics are section 7's, on the same sources:
s1 = scatter(G/W1), s2 = scatter(G/W2), s_GW = (s1 + s2)/2, s_WW = scatter(W2/W1),
e = √max(0, s_GW² − s_WW²/2), with scatter = 1.4826 MAD of the ratio.

**Validity, read first.**

- **V-a (reproduction).** The baseline variant (the scorer's own `flux_at`) must give s1, s2 and
  s_WW within 0.01 points of section 7 (1.13, 1.28, 0.94 %) and e within 0.02 points of 1.00 %.
  If not, no Tier 0 reading is made. e_ref is the reproduced e.
- **A0 (beam).** The per-channel beam fits of G, W1 and W2 are reported; if any channel's major or
  minor axis differs by more than 0.1 % between arms, that is reported beside every reading.

**Variants:**

- **T0-LS.** Before the scorer's fit, each arm's cut has its own local background removed:
  b(X, c) = median of R(X, c) over the annulus 3-8 MFS beam majors (`beam_major_pix` of the
  score) around the candidate pixel. The fit is otherwise the scorer's (free centre). Shared
  background cancels in every ratio; only background that differs between arms changes the scatter.
- **T0-RES.** Each arm's residual is replaced by dirty − PSF ⊛ model of that arm and channel
  (linear FFT convolution, PSF centred on its peak, cropped to the image), then the scorer's fit.
  The image-plane PSF is position-invariant and only 6144 px wide; that approximation applies
  equally to every arm.
- **T0-FIT.** The beam-fixed Gaussian's amplitude at the candidate pixel's centre, by linear
  least squares on the same 9 × 9 cut (A3's `noise_at`, centre fixed), instead of the free-centre
  fit.

**Reading, per variant v with excess e_v:**

| e_v | Reading |
| --- | --- |
| e_v ≤ 0.5 % | **carries**: the variant's mechanism accounts for the excess |
| 0.5 % < e_v ≤ 0.75 e_ref | **partial** |
| otherwise | **does not carry** |

If exactly one variant carries, the excess is attributed to its hypothesis, as a candidate. If
T0-LS and T0-RES both carry, the pedestal is named and placed in the residual or the model by the
decomposition below. If none carries, H-LS, H-RES and H-FIT are rejected as sole causes and Tier 1
decides.

**Reported beside, not gated.**

- For each variant: s1, s2, s_GW, m_GW, s_WW, e_v, and the five SNR bins.
- For T0-LS: the spread of Δb_GW = b(G) − (b(W1) + b(W2))/2 and Δb_WW in σ units (σ is W1's score
  `sigma_jy`), and the Pearson r of Δb_GW against d_GW (section 4 of gate3c-e2n).
- For T0-RES: per arm, the rms of I = dirty − residual − PSF ⊛ model over the inner 0.7°, per
  channel, as a fraction of σ.
- **Decomposition.** With the fixed-centre linear amplitude (linear in the cut), d_GW and d_WW are
  split into a model term (fit to model ⊛ beam alone) and a residual term (fit to the residual
  alone); spreads in σ and their correlation.
- **Large-scale map.** The restored difference images G − W̄ and W1 − W2 low-passed with a
  Gaussian of FWHM 77 px (the first scale whose fluxes differ in section 0), and their rms over
  the inner 0.7° in σ units.

## 4. Tier 1: cuts (frozen gates; the toggles are frozen in an amendment before they run)

Run only if Tier 0 does not attribute the excess, or to confirm one that it does.

- **Cut.** E2-N's target (field 3), a time subset, imaged at 3072² × 2″ (half-width 0.85°, holding
  every inner-0.7° source) with the 3c argv otherwise. Built from `e2n-20261116/e2n.ms` with the
  kept calibration tables, from this branch's wheel under `~/Build/tmp/20261207-gate3c-attrib`.
  A timing pilot fixes the subset so one clean arm takes ≤ 2 h on ≤ 16 slots.
- **C-V (the cut can test).** W1/W2 scatter on the cut ≥ 0.3 % and s_GW > s_WW. If not, the
  cut reads like the simulation; it is reported as a finding about depth and no Tier 1 arm is read.
- **G′ (H-PLAY-G).** GeMClean once more with one negligible change, first `RAYON_NUM_THREADS` 8
  against the cut's G at 12 (the 3c run's count). If the two are byte-identical, `-wgridder-accuracy` 9e-5 instead of 1e-4.
  b² = s_GW² − (s_GG′² + s_WW²)/2.
  - b ≤ 0.5 %: **H-PLAY-G holds**. The GeMClean/WSClean term is two independent clean
    realisations at this depth, not a GeMClean flux error.
  - b > 0.5 %: H-PLAY-G rejected; GeMClean carries a term beyond its own and WSClean's play.

## 5. Simulation mimicking E2-N (frozen in an amendment before it runs)

If T0-LS carries: P3's simulation ([gate3c-averaging.md](gate3c-averaging.md)) with extended
emission large enough that multiscale uses scales ≥ 77 px. The prediction to freeze: s_GW rises
above P3's 0.16 % and T0-LS's correction brings it back.

## 6. Fixes

A fix gets its own frozen note before code. Candidates by outcome:

- **H-LS:** either a compact-source measure with a local background term (a change to the gate's
  measure: the owner's and coordinator's decision, labelled post hoc), or GeMClean's large-scale
  behaviour, which lives in `core/src/gemclean/multiscale.rs` (another session's file: described
  for the coordinator, not edited here).
- **H-RES:** the arm whose residual is inconsistent is fixed in its major-cycle code.
- **H-FIT:** a measure-only change, as for H-LS.
- **H-PLAY-G:** no code fix. The gate's 1 % is then finer than two valid cleans repeat at this
  depth, and its form is the owner's decision.

## 7. Records

Timings in [tool-timings.md](tool-timings.md) (nash, shared). Archive under
`results/gate3c-attrib/`: the Tier 0 json, the script, the run log. No FITS and no MS.

## A0. Clarification, 2026-12-07 (before any Tier 0 number; nothing computed)

- **Source sets.** Section 7 computed s1 over `g3c-w1.json`'s own inner set (n 319), s2 over
  `g3c-w2.json`'s (n 320), and s_WW and the d statistics over the matched 310. Tier 0 does the
  same for every variant, so V-a compares like with like; section 2's "n 310" applies to s_WW,
  the SNR bins and the "reported beside" items. Fluxes are computed at the union of both sets'
  candidate pixels.
- **V-a's targets** are section 7's unrounded values (`reading.json`): s1 1.12552 %, s2 1.28418 %,
  s_WW 0.94235 %, e 1.00382 %. The script also reports the largest relative difference of its
  baseline per-channel fluxes from the stored scores.
- **Booking.** 2 slots and 32 GB (the PSF convolution's FFT buffers), not 24 GB.

## 8. Tier 0 measured (2026-12-07, nash, shared, single read)

Archive [results/gate3c-attrib/archive](results/gate3c-attrib/archive/) (`t0.json`, `t0.sh`,
`logs/`). Run root `nash:~/rang-data/outputs/20261207-gate3c-attrib`. Wall 884 s, peak RSS 8.4 GB,
2 slots. The first launch failed on import (the nash worktree had no `rang._core`, which the
scorer's helpers import but do not use); main's `_core.abi3.so` (SHA-256 `ce12e7d2…`) was copied
into the nash worktree and the job relaunched unchanged (`logs/t0.failed-import.out` on nash).

**Validity.** V-a met: the baseline reproduces section 7 (s1 1.1255 %, s2 1.2842 %, s_WW 0.9423 %,
e 1.0038 %); its 5,264 per-channel fluxes equal the stored scores to 8.7e-7 relative. A0: the arms'
fitted beams agree to 1.0e-6 relative, so the restoring beam is not a term.

| Variant | s1 | s2 | s_GW | m_GW | s_WW | e | Reading |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| base | 1.13 % | 1.28 % | 1.20 % | 1.0000 | 0.94 % | 1.00 % | (e_ref) |
| T0-LS | 0.83 % | 0.93 % | 0.88 % | 1.0002 | 0.67 % | 0.74 % | partial |
| T0-RES | 0.73 % | 0.94 % | 0.83 % | 1.0003 | 0.72 % | 0.65 % | partial |
| T0-FIT | 1.23 % | 1.28 % | 1.26 % | 1.0000 | 0.96 % | 1.06 % | does not carry |

**Reading by section 3: no variant carries.** H-LS, H-RES and H-FIT are rejected as sole causes;
Tier 1 decides. LS's s_GW of 0.88 % is not a rescoring of the row (the gate's measure is the base
one) and is not "met".

**Reported beside.**

- Both partials shrink WSClean's own play about as much as G/W: s_GW/s_WW is 1.28 (base), 1.31
  (LS), 1.15 (RES). They act on the measure, not on what separates GeMClean from WSClean.
- LS: the arm-specific background differences are small, spread 0.090σ (G − W̄) against 0.081σ
  (W1 − W2), and do not correlate with the flux differences (Pearson −0.06 and +0.09). A linear
  pedestal could not give LS's drop; see A1.
- RES: I = dirty − residual − PSF ⊛ model has an inner rms of 6-144σ per channel, equal in the three
  arms to three digits. The image-plane PSF is a poor stand-in for the measurement operator, so
  RES reads the approximation more than any arm's residual; see A1.
- Decomposition (fixed-centre amplitudes, σ units): model term spread 0.37 (G − W̄) and 0.39
  (W1 − W2), residual term 0.33 and 0.34, anticorrelated (r −0.81 and −0.85). G moves flux between
  model and residual as much as one WSClean run moves it against another; its two terms cancel
  slightly less well.
- Large-scale map (FWHM 77 px): rms 0.082σ (G − W̄) against 0.074σ (W1 − W2). GeMClean's
  large-scale differences are about 10 % larger than WSClean's own.
- What this says for H-PLAY-G: if G had the play of one WSClean run, p = 0.230σ/√2 = 0.163σ, the
  spread of d_GW would be √1.5 p = 0.20σ. It is 0.29σ, so G's play would have to be about 1.6 times
  WSClean's for H-PLAY-G to hold.

## A1. Amendment, 2026-12-07 14:05 SAST (post hoc: after section 8 was read)

Section 8 cannot say why LS and RES shrink both pairs. One rerun of the same script, extended,
decides nothing frozen and is labelled post hoc:

- per-source, per-variant, per-arm fluxes written to the json (section 8's json holds only
  aggregates);
- **LS-shared:** the arm-mean background b̄ = (b(G) + b(W1) + b(W2))/3 removed from all three
  arms. If it shrinks the scatters as much as LS, LS's drop comes through the free-centre fit
  acting on shared background, not from an arm-specific pedestal;
- **LS-fixed:** LS with the fixed-centre linear amplitude;
- Spearman ρ of the per-source change (LS − base) of G − W̄ against d_GW;
- **RES differential:** the inner rms of I_G − I_W̄ and I_W1 − I_W2 per channel in σ, and the
  spread of the fixed-centre source fits to them.

## A2. Amendment, 2026-12-07 (Tier 1's cut; before any Tier 1 image)

The calibrated E2-N MS is gone, and rebuilding a cut from the raw MS (copy, flag restore, apply
with the kept tables) is engineering of several hours. STATE records the same compact-row miss on
UHF H (scatter 1.23 %), so the effect is not E2-N's alone. Tier 1 therefore runs first on the
frozen fixture `dev-img-3k` (UHF gate run D, target scan 4, 439,425 rows × 1,024 channels,
CORRECTED_DATA = D's 1GC output; `~/rang-data/dev-fixtures/dev-img-3k`), read only, with no MS
engineering. A Tier 1 result there is about the mechanism; it does not score E2-N.

- **Argv (both imagers):** the 3c argv with the fixture's grid: `-size 3072 3072 -scale 3asec
  -weight briggs 0.5 -niter 10000000 -mgain 0.9 -auto-threshold 3 -auto-mask 5 -multiscale
  -channels-out 8 -join-channels -fit-spectral-pol 2 -wgridder-accuracy 1e-4
  -data-column CORRECTED_DATA -no-update-model-required`, the fixture's target field. Weights are
  the fixture's own (no `-unit-weights`: the fixture is read only and WSClean has no such option);
  V1-cut checks that both see the same data. WSClean 3.7 from the 3c SIF, `-j 8`,
  `-gridder wgridder -no-min-grid-resolution`; GeMClean from this branch's wheel.
- **Order and gates.**
  1. W1 and W2 (WSClean twice). **C-V:** s_WW (W2 against W1, inner 0.7°, the 3c scorer's
     `compact` unchanged) ≥ 0.3 %. If not, stop: the cut reads like the simulation, which is reported
     as a finding about depth, and the decisive full-size run is handed to the coordinator.
  2. G (`RAYON_NUM_THREADS` 12). **V1-cut:** G's dirty against W1's, L∞ ≤ 1e-5 of the peak per
     channel. C-V also needs s_GW > s_WW.
  3. G′: `RAYON_NUM_THREADS` 8. If its FITS are byte-identical to G's, G′ is instead
     `-wgridder-accuracy 9e-5` at 12 threads.
- **Reading (section 4's rule, unchanged):** b² = s_GW² − (s_GG′² + s_WW²)/2 with s_GW the mean of
  G/W1 and G/W2. b ≤ 0.5 %: H-PLAY-G holds on the cut; otherwise rejected. Reported: the cut's own
  e, s_GG′ against s_WW, the SNR bins.
- **Stop rule.** One job at a time, normal priority (GeMClean 12 slots / 40 GB, WSClean 8 / 32 GB).
  An arm still running at 3 h is stopped and the reading is "not measured (wall cap)".

### A1 measured (2026-12-07, nash, shared 2 slots, 694 s, 11.1 GB; post hoc, deciding nothing)

Archive `results/gate3c-attrib/archive/a1.json.gz` (per-source, per-variant, per-arm, per-channel
fluxes and backgrounds).

| Variant | s_GW | s_WW | e | spread d_GW | spread d_WW |
| --- | ---: | ---: | ---: | ---: | ---: |
| base | 1.20 % | 0.94 % | 1.00 % | 0.287σ | 0.230σ |
| LS (own background) | 0.88 % | 0.67 % | 0.74 % | 0.212σ | 0.197σ |
| LS-shared (arm-mean background) | 1.28 % | 1.00 % | 1.07 % | 0.301σ | 0.232σ |
| LS-fixed (own background, fixed centre) | 0.89 % | 0.68 % | 0.75 % | 0.201σ | 0.191σ |
| RES | 0.83 % | 0.72 % | 0.65 % | 0.293σ | 0.268σ |

- **LS's drop is arm-specific.** Removing the shared background does nothing (LS-shared), removing
  each arm's own does; the free-centre fit plays no part (LS-fixed equals LS). The per-source change
  of G − W̄ has spread 0.174σ and Spearman ρ −0.49 against d_GW (Pearson −0.05 is outlier-driven,
  so section 8's "no correlation" overstated it). A local background that differs between any two
  cleans, WSClean's two included, is part of every per-source difference; GeMClean's share of it is
  no larger than a second WSClean run's (spread of d_WW falls 0.230 → 0.197σ, of d_GW 0.287 →
  0.212σ). With it removed the excess is still 0.74 %.
- **RES differential.** I_G − I_W̄ has an inner rms of 0.16-0.94σ per channel, I_W1 − I_W2
  0.15-0.90σ, and the source fits to them spread 0.190σ and 0.170σ. The image-plane operator's error
  scales with the model difference, so this cannot isolate an arm's own inconsistency: RES stays
  "partial by the rule, test too coarse". From the code (read, not run): GeMClean recomputes every
  channel's residual by a full predict and invert after each minor loop, the last included
  (`core/src/gemclean/joined.rs`, `m.residual(&models.dense(k))`), so its written residual belongs
  to its final model, as WSClean's does.
- **Summary of Tier 0 with A1.** G − W̄ and W1 − W2 are not like for like: were G a third
  realisation with WSClean's play, a G − W̄ spread would be √1.5/√2 = 0.87 of the W1 − W2 one. Read
  that way, the per-run term implied for G is 1.1-1.6 times WSClean's on every measure (d itself
  1.6, background 1.4, large-scale map 1.4, residual-consistency fits 1.4, model and residual terms
  1.1-1.2; p_X = √(spread_GW² − spread_WW²/4) against spread_WW/√2), and none alone carries the
  excess.

## A3. Amendment, 2026-12-07 17:05 SAST (before any Tier 1 image; nothing imaged)

W1's first launch failed after 1 s: WSClean 3.7 refuses the fixture ("Table column FLAG_CATEGORY is
unknown"; the fixture keeps only the columns it needs). The fixture is read only. Both imagers now
read a copy of it in this task's run root (`t1/dev-img-3k.ms`, `cp -a`, so also safe from a
clean-up of the fixture directory) with an empty `FLAG_CATEGORY` column (Bool, shape (1, 1024, 4),
no cells written) added by python-casacore. Nothing else changes; the column is not read by either
imager, and V1-cut still checks that both see the same data. The failed log is kept as
`t1/logs/w1.failed-flagcat.out`.
- 17:41: W1's second launch failed in seconds on "Missing CATEGORY keyword in FLAG_CATEGORY"; the
  keyword (`["FLAG_CMD"]`) is added to the copy's column, nothing else changes
  (`t1/logs/w1.failed-category.out`).
- 17:43: the third launch failed on the missing `-temp-dir` (`/p/tmp`); the driver now creates it
  (`t1/logs/w1.failed-tempdir.out`). No image was made by any failed launch.

## 9. Tier 1 on dev-img-3k: C-V met on paper, the cut cannot test (2026-12-07, nash, shared)

Archive `results/gate3c-attrib/archive/t1/` (`cv.json`, steps, `time -v`, the WSClean logs without
iteration lines, the three failed launches). Run root `nash:~/rang-data/outputs/20261207-gate3c-attrib/t1`.
Venv from `45b9ec44` (extension SHA-256 `f0edfdc9…`), field 3.

| Arm | Wall | Peak RSS | Major cycles | Components | Model flux | of which scale 1,293 px |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| W1 | 4,231 s | 7.1 GB | 4 (threshold) | 20,593 | 85.2 Jy | 75.9 Jy (1,032 comps) |
| W2 | 4,200 s | 7.1 GB | 4 (threshold) | 20,771 | 92.3 Jy | 82.2 Jy (1,181 comps) |

- **C-V, W2 against W1, inner 0.7°: n 4, median 0.972, robust scatter 2.83 %.** σ (the scorer's MFS
  residual MAD) is 5.29 mJy, about 30 times WSClean's own noise estimate on this cut (171 µJy):
  WSClean's largest scale ran away, so the residual is dominated by large-scale structure and only
  9 candidates pass 10σ in the whole image. Dirty W1 against W2: 9.5e-7 of the peak.
- **Reading.** C-V's number (≥ 0.3 %) is met, but four sources cannot carry a 1 % statistic, and
  the clean is not a regime E2-N was in. By A2's stop rule the cut is reported, not read: **no G
  or G′ arm was run, and H-PLAY-G is untested.**
- **What the cut shows (post hoc, deciding nothing).** With the 3c argv, WSClean puts 90 % of its
  model into the 1,293 px scale (about 1.1°) and two identical runs differ there by 6 Jy and their
  compact fluxes by 3 % median. That the 5.29 mJy σ comes from this runaway is likely but not
  checked (the 171 µJy is WSClean's estimate at major 2). On E2-N the large-scale map and LS left e
  at 0.74 %, so the scale range is a hypothesis from another dataset, not an attribution.

## A4. Post hoc, 2026-12-07 20:45 SAST: the GeMClean/WSClean difference repeats across runs

Read after section 9, deciding nothing. The capped November run (`results/gate3c-compact-avg/g3c-d.json`,
arm U against one WSClean run; other code, other calibration, both capped at 10⁶ components) gives a
second, independent G/W pair on the same E2-N field. On the 314 inner-0.7° sources at the same pixels:

| Pair | median | robust scatter |
| --- | ---: | ---: |
| G new / G old | 1.0003 | 0.76 % |
| W1 new / W old | 1.0004 | 0.78 % |
| W2 new / W old | 1.0008 | 0.77 % |
| W2 / W1 (same argv) | 1.0005 | 0.93 % |
| G old / W old | 1.0001 | 1.28 % |
| G new / W1, G new / W2 | 1.0002, 0.9998 | 1.09 %, 1.28 % |

- Each imager moves against its own earlier run by the same 0.76-0.78 %; across imagers the scatter is
  1.09-1.28 % in both campaigns.
- **The per-source difference repeats:** Spearman ρ of d_GW (new: G − W̄) against d_GW (old: U − W) is
  **0.55**; WSClean's own play d_WW against the old d_GW is 0.07, and W1 − W_old against W2 − W_old is
  0.33. The part shared by the two campaigns has spread 0.30σ, the part that changes 0.13σ.
- The shared part correlates with the arm-specific local background difference (ρ 0.45) and the
  residual-consistency fit (ρ −0.29), not with SNR (0.04), radius (0.15) or the fit's free centre
  (−0.05).
- **Consequence.** The excess is mostly a reproducible, source-by-source difference between how
  GeMClean and WSClean deconvolve this field, not a random realisation. H-PLAY-G (section 4) is
  disfavoured before any G′ run: a G′ against G would most likely read a small s_GG′, so b would stay
  near the excess.

## 10. Where this leaves #7 (2026-12-07)

- **Ruled out as the cause of E2-N's excess**, on the existing FITS: the restoring beam (equal to
  1e-6), flux-proportional terms (bounded at 0.05 % by the > 200σ bin), the scorer's free-centre fit
  (T0-FIT), and an arm-specific smooth background alone (T0-LS: real and partly shared with the
  persistent difference, but it leaves e at 0.74 %). Residual inconsistency is "partial by the rule,
  test too coarse"; the code recomputes the final residual from the final model.
- **Not attributed, but characterised (post hoc, A4):** a deterministic, per-source GeMClean/WSClean
  difference of about 0.3σ that repeats across two campaigns (ρ 0.55), larger than WSClean's own
  run-to-run play, partly tied to the local background each imager's model leaves under a source.
  It is a deconvolution-choice difference, so its cause lives in the multiscale minor loop
  (`core/src/gemclean/multiscale.rs`, the perf session's file: not edited here).
- **No code fix is proposed**: nothing was found wrong, only different. No frozen fix note.
- **Next, cheapest first, for the coordinator's word** (none started):
  1. **A simulation that reproduces the regime**, which this task did not build (section 5 was
     conditional on T0-LS carrying): P3's sky plus extended emission and negative-bowl structure so
     that multiscale needs scales ≥ 77 px and about 10⁵-10⁶ components; gate C-V there first (W1/W2
     play > 0 and ≥ 100 sources) before any G arm. If it reproduces a persistent G/W term, single
     factors (scale range, scale bias, sub-minor gain, negative components, mask timing) can be
     toggled in hours, not days.
  2. **The bounded-scale rerun on E2-N** in both imagers (`-multiscale-max-scales 6`; both imagers
     take the option, and the scale list must be checked equal in the logs before a reading),
     G once and W twice, three 11-14 h arms after rebuilding the calibrated MS (copy of `e2n.ms`
     105 G to about 320 G with columns, flag restore, `rang-core apply` with the kept tables, 2-4 h).
     Changes the gate's imaging argv: the owner's decision.
  3. Once the MS exists, a **cross-predict** (each imager's predict of the other's final model,
     about 1 h) would settle the degridder, which V1 does not cover.
  4. A full-size **G′** only if 1-3 leave H-PLAY-G open; A4 predicts it reads small.
- **Thread count does not perturb GeMClean.** On `dev-smoke` (field 0, DATA, 1,024² × 4″, 4
  channels joined, multiscale, auto-mask 5 / threshold 3, 10,574 components), `RAYON_NUM_THREADS` 2
  and 8 give 25 of 25 FITS byte-identical (`results/gate3c-attrib/archive/det/`). A G′ must
  therefore use section 4's fallback, `-wgridder-accuracy 9e-5`.

## 11. Simulation S: does bounding the multiscale scales remove the excess? (frozen 2026-12-08 08:10 SAST, before any simulated data was made)

Section 10, item 1 (the cheaper one) is run as the gate on item 2. Branch `gate3c-sim`, host nash, run root
`nash:~/rang-data/outputs/20261208-gate3c-sim`. It decides one thing: whether the full E2-N rerun with
`-multiscale-max-scales 6` (three arms of 11-14 h plus a 320 G MS rebuild) is justified.

**Seen before this section.**

- At the gate argv, GeMClean's and WSClean's scale lists on E2-N are already identical: 10 scales,
  0, 10, 19, 39, 77, 154, 308, 616, 1,233 and 2,465 px, with the same bias factors, PSF peaks and
  kernel peaks to the printed digits (`d-clean-gemclean.out` and `ws-n-clean.out` in the 3c run root).
  Scales 1,233 and 2,465 px got no components in either. There is no scale-count mismatch to "make
  equal". The question is item 2's: does **bounding both imagers** to 6 scales (0-154 px) remove the
  GeMClean/WSClean term?
- E2-N's target (field 3): 62 antennas, 1.95 h span (1.88 h on source), 8 s dumps, 1,024 channels over
  856-1,711 MHz, 1,596,004 rows.
- In P3 ([gate3c-averaging.md](gate3c-averaging.md) 5.6), point sources with four small Gaussians
  gave G/W1 0.16 % and W1/W2 0.00 %, with no scale ≥ 301 px used.

**Sky (the truth).** M_c = (G_c + (W1_c + W2_c)/2)/2 for each of the 8 channels: E2-N's model images
weighted equally between the two imagers, cropped to the central 3072² of the 6144² × 2″ grid
(pixels 1536-4607, half-width 0.853°). This puts E2-N's sources, their resolved structure and the
large-scale structure of either sign (section 0's table) on the pixels where E2-N had them. The FITS
are re-headed to the simulated phase centre (CRPIX 1537, CRVAL the MS's). Limits, stated now: the truth
is a CLEAN model (on grid, sparse in the multiscale basis, with no sky below E2-N's threshold and nothing
outside the crop). A simulation that does not reproduce the excess is therefore weak evidence about
E2-N.

**Data.**

- `examples/gemclean_bench_simulate.py --sky none`: 64 MeerKAT dishes, 2 h at 8 s, dec −50.8639°,
  64 channels over 856-1,712 MHz (each of the 8 output channels holds 8), `--noise-ujy 14.5` (aimed at
  E2-N's 16-17 µJy MFS residual MAD from P3's 12 → 14.1 µJy), noise seed 20261208. This MS is the
  noise twin N.
- The sky MS S is a copy of N with WSClean 3.7's `-predict` of M (`-channels-out 8`, wgridder
  accuracy 1e-6, the 3c SIF `rang-o-casa_6.7.6.14.sif`) added to DATA. N and S carry identical noise
  by construction.
- **P-check (before any clean arm).** A GeMClean dirty image (`-niter 0`, gate weighting) of
  S − N, i.e. S's MODEL_DATA, must put the 20 brightest truth components' peaks within 1 px of
  their truth pixels. Its MFS peak flux must be within 5 % of M ⊛ PSF there. A failure stops the run
  for a fix, recorded here.

**Arms** (3072² × 2″, otherwise the 3c argv: Briggs 0.5, `-niter 10000000 -mgain 0.9
-auto-threshold 3 -auto-mask 5 -multiscale -channels-out 8 -join-channels -fit-spectral-pol 2
-wgridder-accuracy 1e-4`, DATA, GeMClean `-unit-weights`, WSClean `-gridder wgridder
-no-min-grid-resolution -j 8`, GeMClean 8 threads):

| Arm | Imager | Scales |
| --- | --- | --- |
| G, W1, W2 | GeMClean; WSClean twice | automatic (expected 9: 0-1,233 px) |
| G6, W6a, W6b | GeMClean; WSClean twice | `-multiscale-max-scales 6` (expected 0-154 px) |
| D | GeMClean `-niter 0` on N | the twin's dirty image and PSF |

The scale lists must be equal between the imagers in each pair's logs before anything is read. An
arm still running at 4 h is stopped and reads "not measured (wall cap)".

**Measure.**

- Sources: E2-N's own inner-0.7° candidates. These are the union of `g3c-w1.json`'s and
  `g3c-w2.json`'s inner sets (n 329, `a1.json`'s `per_source`), at their pixels less 1536. They are
  kept at ≥ 10σ on the truth, with σ the 1.4826 MAD of W1's MFS residual over the inner two-thirds
  (the scorer's `inner`).
- Arm flux X: `e2_score3c_a.flux_at` per channel, summed over 8, as the gate.
- Truth T: the same `flux_at` on M_c ⊛ beam (zero residual, the beam fitted to D's channel PSF), plus
  `noise_at` (P3's A3) on D's dirty image at that fit's centre, summed over 8 channels.
- Statistics as section 3: scatter = 1.4826 MAD of the ratio. s_GW = (s(G/W1) + s(G/W2))/2,
  s_WW = s(W2/W1), e = √max(0, s_GW² − s_WW²/2). The bounded pair's e6 is computed from its own arms
  (G6 against W6a and W6b; s_WW6 = s(W6b/W6a)).
- Against truth: s(X/T) and median(X/T) for every arm.

**Validity (read first).**

- **V-S1 (sources):** n ≥ 100 sources pass.
- **V-S2 (excess reproduced):** e_base ≥ 0.5 % (half of E2-N's 1.00 %).
- **V-S3 (same sources carry it):** the Spearman ρ of the simulation's per-source d_GW
  (G − W̄)/σ against E2-N's d_GW (from `a1.json`'s base fluxes) is ≥ 0.3, on the sources both have.
- **V-S4 (regime):** the base arms do not put most of their model flux in their largest used scale
  (as on `dev-img-3k`, section 9). Reported beside: component counts, major cycles, flux per scale
  against section 0's table.

**Reading.**

| Outcome | Condition | E2-N max-scales-6 rerun |
| --- | --- | --- |
| **Explains** | V-S1 to V-S4 met; e6 ≤ 0.5 % and e6 ≤ 0.5 e_base; and bounding costs nothing against truth: s(G6/T) ≤ 1.1 s(G/T), s(W6a/T) ≤ 1.1 s(W1/T), and \|median(X6/T) − 1\| ≤ \|median(X/T) − 1\| + 0.2 points for both imagers | **justified** |
| **Agree by a shared error** | as Explains, but the truth clause fails | not justified (bounding swaps one disagreement for a common bias) |
| **Partial** | V-S1 to V-S4 met; 0.5 e_base < e6 ≤ 0.75 e_base | not justified on this alone; reported to the coordinator |
| **Does not explain** | V-S1 to V-S4 met; e6 > 0.75 e_base | not justified |
| **Not reproduced** | V-S1, V-S2 or V-S3 fails, or V-S4 fails | not justified by this simulation; weak evidence about E2-N (the limits above) |
| **Not measured** | an arm hits the 4 h wall cap or P-check fails twice | no decision; rerun not justified |

**Reported beside, not gated.** Which imager is closer to the truth in the base arms: s(G/T) against
s(W1/T) with P3's 1.2 factor. The SNR bins. The same statistics on the third of the sources with the
largest |d_GW| on E2-N. The gate's own `compact` (scorer unchanged, G against W1, G6 against W6a)
on the simulated FITS.

**Host.** Under `~/Github/rang/tools/heavy_lock.py`, `nice -n 19 ionice -c3`, normal priority:
GeMClean 8 slots / 40 GB, WSClean 8 slots / 32 GB, simulation and predict 4 slots / 24 GB. Arms
queue on the lock (six arms × 8 slots exceed the 44 slots). Timings go to
[tool-timings.md](tool-timings.md) (host nash, shared).

### A5. Correction, 2026-12-08 09:58 SAST (post hoc: after the first scoring was read)

The first scoring (`score-v0.json`) divided each source's 8-channel flux sum by σ, so its SNR and d were 8 times the
scorer's MFS units. P3 and the gate use one channel's flux (about the MFS flux) over σ. As a result 329 of 329
sources passed "≥ 10σ" and the SNR bins were wrong. The scorer now uses sum / 8 / σ (commit c3b0bfac). Ratios
are unchanged by this. The v0 reading was the same as the corrected one ("not reproduced": ρ 0.03, e 0.75 %,
e6 0.63 %). Both files are archived. A second run-time fix: the scorer's helpers import `rang._core`
from the nash worktree (as in section 8), so the venv's extension was copied in. The first attempt failed on the import
and is logged as `logs/score.failed-import.out`.

### 11.1 Simulation S measured (2026-12-08, nash, shared, single read after A5)

Archive [results/gate3c-sim/archive](results/gate3c-sim/archive/) (`score.json.gz`, `score-v0.json.gz`,
`pcheck.json`, `truth/truth.json`, `steps.log`, the logs; WSClean logs without iteration lines). Scripts in
`results/gate3c-sim/scripts/`. Venv from 270b8273 (extension SHA-256 `6a9e7be0…`). Run root
`nash:~/rang-data/outputs/20261208-gate3c-sim`.

**Set-up checks.**

- Simulated MS: 1,814,400 rows × 64 channels. Before the add, S equalled N to 0 (identical noise).
- Truth: (G + W̄)/2, cropped. It is non-zero on all 3072² pixels, with 3.38 Jy net and 8.16 Jy positive in
  channel 0, falling to 0.44 Jy net and 5.73 Jy positive in channel 7. The large-scale terms of either sign in
  E2-N's models are part of this truth.
- **P-check met.** In all 8 channels the 20 brightest peaks lie within 1 px, with ratios 0.971-1.035. The
  inner L∞ of dirty − M ⊛ PSF is 4.0-6.3e-3 of the peak.
- **Scale lists equal per pair:** G, W1 and W2 use 9 scales, 0-1,206 px; G6, W6a and W6b use 6 scales,
  0-151 px. Bias factors and PSF peaks agree to the printed digits.

**Regime (V-S4 met, read by hand from the logs).**

- All arms stop on threshold. GeMClean: 204,794 (G) and 202,972 (G6) components, 5 major cycles.
  WSClean: 206,093 / 206,135 (W1/W2) and 204,255 / 202,869 (W6a/W6b) components.
- Model flux is 1.89-1.90 Jy in every arm. G holds 1.13 Jy at scale 0, −25 mJy at 75 px, −9 mJy at
  151 px and +11 mJy at 301 px.
- The largest used scale holds 0.6 mJy (G, 603 px) and −2.6 to −6.7 mJy (W1/W2, 603 px), so no runaway.
  This is the E2-N pattern (section 0): tens of mJy of either sign at ≥ 75 px, about 2 × 10⁵ components.
- σ (W1's MFS residual MAD) is 21.1 µJy, against E2-N's 16.4 µJy.

**Sources.** 255 of E2-N's 329 inner candidates are ≥ 10σ on the truth. Median SNR is 18.0 (E2-N 20.8).

| Pair (n 255) | median | robust scatter | 10-15σ | 15-25σ | 25-50σ | 50-200σ | > 200σ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G / truth | 0.9866 | 2.45 % | 4.66 | 2.59 | 1.97 | 0.79 | 0.39 |
| W1 / truth | 0.9889 | 2.64 % | 4.58 | 2.54 | 2.08 | 0.68 | 0.36 |
| W2 / truth | 0.9898 | 2.57 % | 4.42 | 2.69 | 2.26 | 0.73 | 0.38 |
| G6 / truth | 0.9855 | 2.71 % | 5.18 | 2.96 | 1.90 | 0.68 | 0.37 |
| W6a / truth | 0.9867 | 2.57 % | 4.86 | 3.01 | 1.76 | 0.71 | 0.45 |
| W6b / truth | 0.9852 | 2.78 % | 5.46 | 2.97 | 1.69 | 0.76 | 0.44 |
| G / W1 | 0.9999 | 0.64 % | 1.07 | 0.68 | 0.62 | 0.26 | 0.28 |
| G / W2 | 0.9998 | 0.70 % | 1.05 | 0.81 | 0.47 | 0.24 | 0.31 |
| W1 / W2 | 1.0000 | 0.24 % | 0.45 | 0.37 | 0.16 | 0.08 | 0.03 |
| G6 / W6a | 0.9999 | 0.60 % | 0.81 | 0.65 | 0.54 | 0.33 | 0.25 |
| G6 / W6b | 1.0003 | 0.53 % | 0.86 | 0.67 | 0.47 | 0.23 | 0.32 |
| W6a / W6b | 0.9999 | 0.19 % | 0.34 | 0.24 | 0.10 | 0.05 | 0.04 |
| G / G6 | 1.0006 | 0.55 % | 1.00 | 0.71 | 0.38 | 0.15 | 0.05 |

- **Base:** s_GW 0.67 %, s_WW 0.24 %, **e_base 0.65 %**.
- **Bounded:** s_GW6 0.57 %, s_WW6 0.19 %, **e6 0.55 %** (e6 / e_base 0.85).
- **Validity:** V-S1 met (n 255), V-S2 met (0.65 % ≥ 0.5 %), V-S4 met. **V-S3 not met:** the simulation's
  per-source d_GW does not follow E2-N's (Spearman ρ **0.01**; threshold 0.3; the cross-campaign E2-N value was 0.55).

**Reading by section 11: not reproduced. The E2-N max-scales-6 rerun is not justified by this simulation.**

- **Read as if V-S3 had held, the result would be "does not explain".** e6 is 0.85 of e_base, above the
  0.75 bound. The truth clause also fails narrowly: s(G6/T) is 2.71 % against 1.1 × 2.45 % = 2.69 %.
  Capping the scales at 6 lowers the G/W term by 15 % and costs a little recovery, mostly at 10-15σ.

**Reported beside, not gated.**

- **Equal imagers against the truth:** s(G/T)/s(W1/T) = 0.93, within P3's 1.2.
  - Both recover 1.0-1.1 % low in the median. Both scatter 2.4-2.8 %, flat from G to W and from base to
    bounded, and falling with SNR roughly as 1/SNR.
  - That error is common to both imagers and much larger than their disagreement. The truth is E2-N's
    clean model, which holds about 10⁶ components down to E2-N's 3σ. At 21 µJy, neither imager can
    recover that faint flux.
- **E2-N's third with the largest |d_GW|** (n 85): e_base 0.82 %, e6 0.60 %. Against truth: G 2.80 %,
  W1 3.56 %, W2 3.60 %, G6 3.34 %, W6a 3.17 %, W6b 3.21 %.
- **Size of the term:** spread of d_GW is 0.144σ in the simulation, against d_WW 0.067σ; on E2-N the figures
  were 0.287σ and 0.230σ.
- **Persistence within the simulation:** ρ of d_GW6 against d_GW is 0.32. Capping the scales changes which
  sources carry the difference.
- **What the simulation shows.**
  - A GeMClean/WSClean excess of the gate's kind (e 0.65 %, flat ratio medians at 1.000) appears on a sky with
    E2-N's large-scale structure. P3's compact sky gave 0.16 %.
  - Here, though, it is not carried by E2-N's sources, and capping the scales does not remove it.
  - Neither imager is closer to the truth.

**Timings** (host nash, shared, 8 threads each; WSClean arms ran four at once with G and G6):

- Simulation 97 s; truth 14 s; predict 93 s; add 38 s.
- P dirty 150 s; D dirty 146 s.
- G 799 s (14.8 GB); G6 753 s (13.4 GB).
- W1 4,767 s; W2 4,741 s (6.7 GB each); W6a 4,081 s; W6b 4,121 s (5.2 GB each).
- Score 2-3 min.

### 11.2 Where this leaves #7 (2026-12-08)

- The scale count does not explain the excess in this simulation, and the simulation does not reproduce E2-N's
  per-source pattern. **The full E2-N `-multiscale-max-scales 6` rerun (three 11-14 h arms plus the 320 G
  MS rebuild) is not justified.**
- Section 10's remaining options stand for the coordinator: the cross-predict once a calibrated MS exists
  (item 3), and a G′ (item 4).
- The gate's form is the owner's decision. Against a known truth both imagers are equal (2.4-2.6 %, medians
  within 0.2 points), while they disagree with each other by 0.6-0.7 %.
