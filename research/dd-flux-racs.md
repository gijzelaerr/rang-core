# DD facet flux against RACS: which cause makes the aperture scatter (#66)

Issue #66, from [dd16-real.md](dd16-real.md). Branch `dd-flux-racs`, 2026-12-03.
Sections 1-9 are frozen before the script that computes them and before any
number below is computed. Later changes are dated amendments, labelled post
hoc where they follow a reading.

Status: **frozen, nothing measured.**

## 1. Question, and what is not claimed

**Question.** On the ESO 137-006 subset, the restored aperture fluxes of DD16's
M₁₂ depart from the RACS prediction by −75 % to +65 % in d2 and by −131 % to
+22 % in d1, in every arm. Which of these causes it: (1) the catalogue's
spectral interpolation, (2) resolution and uv coverage, (3) the minor cycle and
the residual left in the apertures, (4) the primary beam, (5) the aperture
definition? Several can act at once. They are candidates, not conclusions.

**Not claimed.** No novelty, no change of solver, imager or loop, no new solve.
One field, one hour, 1030-1056 MHz. **RACS images are not on this host**: a
search of `D:/rang` found none, only the VizieR component and source tables
of `results/dd4-eso137/catalogue/`. So RACS is represented by its fitted
Gaussians (a catalogue proxy). Nothing is downloaded.

## 2. Already read (not blind)

- `score-M12.json`: catalogue, model and restored flux of every aperture and
  arm; DD16's post hoc reading; the pins' spectra (d1 α −1.87, d2 −1.22,
  d3 −0.99).
- From those numbers: d2's three faint apertures have **model** ε of about
  +4 to +7 %; their +21 to +65 % is the residual term Σ_disc R / Ω, with
  Ω = 13.41 px in an 804 px disc, where a mean residual of 0.1 mJy/beam gives
  6 mJy. That is a lead, and section 5's 3a-3c were chosen knowing it.
- The thresholds of section 6 are therefore post hoc to the apertures of
  section 4 A. Sample B (section 4) is unread: no flux, count or position of it
  has been looked at, nor any catalogue row other than the pins'.

## 3. Data, settings, seeds

- DD16 run root `D:/rang/outputs/20261129-dd16` (read only): M₆ and M₁₂ models,
  arm residuals R, O, DI at M₁₂, loop models of cycles 6-11, PSFs `real.npy`,
  `real-H.npy`.
- Catalogue: `racs-low.tsv` (`gausscut`, `gaussreg`; 887.5 MHz) and
  `racs-mid.tsv` (`gcompsm`; 1367.5 MHz), SHA-256 in `QUERY.md`; DD4's
  `catalogue-selection.json`.
- **Independent oracle for the image side:** WSClean's plain Cotton-Schwab
  clean of the same observation (`cal3-003-plain`, set B, 1043.15 MHz centre,
  107 MHz, 4096 × 3″, Briggs 0.5, same centre), from
  `D:/rang/outputs/20261103-gemclean-heldout/real/run`
  ([gemclean-heldout.md](gemclean-heldout.md)), with GeMClean's `cal3-003-gem`
  beside it. Both are direction independent, use no RACS start model and hold
  no pins. They share the publisher's DI gains with DD16, so they are
  independent of the model and the minor cycle, not of the DI flux scale.
- **Independent oracle for the minor cycle:** a simulated sky with known flux
  (section 5 T). **There is no independent flux-scale oracle** other than RACS.
- Seeds: no random draws are used.
- Rendering: a component is an elliptical Gaussian of the catalogue's
  deconvolved axes and PA (low `amaj0`, `bmin0`, `PA0`; mid `DCMaj`, `DCMin`,
  `DCPA`), sampled on the 3″ grid at its sub-pixel position, σ at least 0.5 px,
  normalised to its flux. Missing deconvolved axes mean a point.
- The apparent flux is S(1043.15 MHz) × B at the component's own ρ. The
  reference holds RACS-low components of S_app ≥ 5 mJy for the point arms (as
  DD16), and all components in every arm that names "all".

## 4. Apertures and samples

- **A (read):** DD16's non-pin apertures, unchanged: d1 4, d2 4 (the eight that
  decide), d3 1 (reported). 16 px discs.
- **B (blind, compact):** RACS-low components with `Mult` = S, deconvolved
  major axis ≤ 15″ (or missing), matched within 10″ to a RACS-mid component
  with `SCode` = S, S_app ≥ 5 mJy (DD4's S_app), no other RACS-low component
  within 90″, ρ between 0.15° and 0.8°, 16 px disc inside one facet's
  interior, and not within 33 px of an A aperture or a pin. d0 is included.
  Fewer than 8 sources: every reading of B is "undecided".
- **Uncertainty per aperture** u_a (relative to its catalogue flux), in
  quadrature: the summed `s_Fgauss` of the disc's low components; RACS-mid's
  `e_FluxScale` (median over the field); and σ_R √(N_disc / Ω_b) / cat, with σ_R
  the MAD rms of the residual 20-40 px from the centre and Ω_b the area of a
  Gaussian of the PSF's half-power area (`dd4.restoring_beam`).

**Baseline ε_a⁰** = F_a / cat_a − 1 with F_a = Σ_disc M₁₂ + Σ_disc R / Ω, arm R.
**Gate G (blocking):** it equals `score-M12.json` per aperture to 1e-9 Jy.

## 5. Arms, each changing one thing against the baseline

**1, spectrum** (reference only; points at centroids)
- 1a: α = −0.7 for every low component.
- 1b: RACS-mid components only, α = −0.7.
- 1c: per disc, low flux L and mid flux D summed separately and interpolated:
  L^(1−t) D^t, t = ln(1043.15/887.5) / ln(1367.5/887.5). No component match.
  If D or L is 0 the aperture is "no interpolation" and keeps the baseline.
- Also reported: how many low components share one mid match, and each disc's
  aperture α.

**2, resolution and uv coverage**
- 2a: reference Gaussians and M₁₂ both convolved with a 25″ circular Gaussian,
  summed in the disc, the residual term as the baseline.
- 2b (uv coverage, no deconvolution): δ_a = Σ_disc[(M₁₂ ⊛ PSF + R) − (Ref ⊛ PSF)]
  / Ω / cat_a, with Ref the rendered Gaussians (all components, low flux at
  DD4's α) in d1-d3 and M₁₂ in d0. PSF is `real-H.npy` and the convolution is
  shift invariant. This applies the MeerKAT uv coverage to the reference, so
  missing short spacings enter both sides. |δ_a| replaces |ε_a|.

**3, minor cycle and residual**
- 3a: model only. 3b: residual term Σ R / Ω_b instead of Σ R / Ω.
  3c: residual minus its mean in the 20-32 px annulus, over Ω.
- 3d: `cal3-003-plain` model plus residual over its own PSF's disc sum;
  3e: `cal3-003-gem` the same; 3f, 3g: their models alone.
- Reported: model flux and R / Ω against radius (8, 12, 16, 20, 24 px), the
  aperture model flux at M₆ and each of cycles 6-11, negative model flux in
  the disc.
- **T, known truth.** Sky T = the rendered Gaussians (all low components, DD4's
  α and beam) in d1-d3, zero in d0. Image-domain major cycle: residual =
  (T − M) ⊛ PSF (`real.npy`); minor cycle `dd11.hogbom_fast`, 12 cycles, DD16's
  masks. Unit gains, no noise. **TP:** start from `real/model0.npy` in d1-d3, pins
  held (as DD16's loop). **TF:** start from zero, pin boxes searched. **TR:** TP
  with DD16 arm R's residual image added to the data, as a realistic artefact
  floor. Measure ε^T_a = (Σ M + Σ residual / Ω) / Σ_disc T − 1 over A
  (Ω from `real.npy`).

**4, primary beam**
- 4: katbeam (`MKAT-AA-L-JIM-2020`, installed version recorded), Stokes I power
  mean of H and V, azimuthal mean at each component's ρ, in place of Mauch's
  beam.

**5, aperture definition**
- 5a: each low component's baseline flux rendered as a Gaussian, summed in the
  disc, instead of counted as a point at its centroid (S_app ≥ 5 mJy set).
- 5b: the same with all low components.
- 5c, RACS against itself, no MeerKAT: per disc, rendered low flux scaled to
  1367.5 MHz with α = −0.7 against rendered mid flux; the ratio minus 1, and
  its scatter over A and over B. A catalogue proxy, not an image comparison.

**All together, frozen choice:** reference 5b with 1c (low and mid both
rendered, all components, interpolated per disc) and the katbeam beam; image
side 3c.

**Image arms not run, they need the owner's yes for a download:** RACS-low and
RACS-mid Stokes I images from the CSIRO ASKAP archive (CASDA), centre
243.80° −60.91°, 2.4° square, about 50-80 MB each (estimate): image against
image at a common 25″ beam; RACS-low against RACS-mid images in the discs; the
real RACS image through the MeerKAT PSF; a third frequency (RACS-high) for
curvature.

## 6. Decision rule

A = the eight d1-d2 apertures. A(t) = mean |ε_a^t|; v_t = 1 − A(t) / A(0).

| Reading of arm t | Condition |
| --- | --- |
| **accounts for the scatter** | v_t ≥ 0.50 |
| **contributes** | 0.20 ≤ v_t < 0.50 |
| **null** | −0.20 < v_t < 0.20 |
| **makes it worse** | v_t ≤ −0.20 |
| **excluded** (stronger than null) | max_a of the change in ε_a is < 0.05 |

A(t) can be carried by one aperture, so v_t is also computed with each
aperture left out in turn. If the reading changes class in any of the eight,
it is **undecided (one aperture decides)** and that aperture is named. Arm t
**explains aperture a** if |ε_a⁰| > max(0.10, 2 u_a) and |ε_a^t| ≤ that limit;
counts are reported. An aperture with |ε_a⁰| ≤ 2 u_a is "within its noise".

**Per cause:** the strongest reading among its arms decides, with every arm
reported; a cause whose arms disagree in sign (one ≥ 0.20, one ≤ −0.20) is
**undecided**. In addition:
- **3:** "the minor cycle can produce it" if mean |ε^T| over A in TP is ≥ 0.5 A(0);
  "cannot" if ≤ 0.1 A(0); between, undecided. TP against TF reads the held
  point pins; TR against TP the artefact floor. 3d-3g: if WSClean's per-aperture
  ε agrees with the baseline within 0.10 in at least 6 of 8, the loop's own
  minor cycle is **not** the cause; if A(3d) ≤ 0.5 A(0), it is.
- **4:** a smooth beam cannot change sign between apertures at the same ρ, so
  if arm 4 changes every ε_a by < 0.05 the beam is excluded.
- **5c:** if the scatter (1.4826 MAD) of RACS against RACS over A is ≥ 0.5 A(0),
  the reference itself does not hold at this aperture size in this field.

**Blind sample B** reads the flux scale on compact sources with two estimators,
the baseline and 3c, and with WSClean (3d): median ε and 1.4826 MAD. "Compact
scale good" if |median| ≤ 0.10 and MAD ≤ 0.15 (3c); then the scatter in A
belongs to extended emission, noise or the estimator, and causes 1 and 4 in
their global form are out. "Compact scale off" if |median| > 0.10; "scattered"
if MAD > 0.15.

**Claim or limit.** The facet-flux reading is **claimed** (as "against the RACS
catalogue proxy") only if, in the all-together arm, both |ε_f| ≤ 0.10 (sum over
the facet's non-pin apertures, d1 and d2), every one of the eight has
|ε_a| ≤ max(0.20, 2 u_a) with u_a ≤ 0.15, and B reads "compact scale good".
Otherwise it is **recorded as a limit**, with the causes found, in
`docs/limits.md` line 57. A cause found after the freeze by looking at the
numbers is post hoc and cannot turn a limit into a claim.

## 7. Stages and stop rules

1. Commit and push this note. Then the script
   `tools/oracles/dd_flux_racs/ddflux.py` (MIT), no Rust and no library change.
2. Gate G; stop if it fails.
3. All zero-solve arms and sample B in one run. Then T (TP, TF, TR).
4. Score by section 6. No arm is added after a reading, except as labelled
   post hoc. T is not repeated with other settings.

## 8. Host and cost

glacier, native Windows, `heavy_lock.py run --slots 2 --mem 10` for the zero-solve
run and one T arm at a time with `--slots 2 --mem 10`. No GPU, no nash, no
WSL, no MS is read. Expected: minutes, plus about 1 h per T arm (DD16's Högbom
took 200-300 s per cycle). Scratch `D:/rang/tmp/20261203-dd-flux-racs`, deleted
at the end; archive `research/results/dd-flux-racs/`.

## 9. Not tested by design

Real RACS images, spectral curvature, variability between the epochs, leakage
of d0's 60 Jy into the discs through PSF errors, and the publisher's DI flux
scale, which every MeerKAT arm shares.

## Amendments

**A1, 2026-12-03, post hoc** (after the zero-solve arms and sample B were read,
before any T arm finished and before the numbers below were computed). Section
5's "all together" arm divides by a reference that is a neighbour's Gaussian
tail in one d1 disc (RACS-mid's rendered flux there is not zero, so the "D = 0"
guard does not act). The frozen arm is reported as it is. Beside it:
- **P1:** the same arm, with "no interpolation" (rendered RACS-low at α = −0.7)
  wherever the disc's rendered RACS-mid flux is below 5 % of its rendered
  RACS-low flux.
- **P2:** M₁₂ model only (3a) against the rendered reference 5b.
- **P3:** WSClean's model only (3f) against 5b.
- **P4:** P3 against P1's reference.

They are read with section 6's numbers, labelled post hoc. Section 6's claim
rule is not read on them: they cannot turn a limit into a claim. P2's model
descends from a start that holds RACS fluxes as points, so its agreement with
RACS is partly circular; P3 and P4 do not have that start.
