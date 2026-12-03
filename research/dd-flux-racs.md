# DD facet flux against RACS: which cause makes the aperture scatter (#66)

Issue #66, from [dd16-real.md](dd16-real.md). Branch `dd-flux-racs`, 2026-12-03.
Sections 1-9 are frozen before the script that computes them and before any
number below is computed. Later changes are dated amendments, labelled post
hoc where they follow a reading.

Status: **measured 2026-12-03. Frozen outcome: a limit, no facet-flux claim.**
No single cause accounts for the scatter (no arm reaches v = 0.5). The
estimator's residual term contributes (v 0.33 without it), the minor cycle
itself is undecided (known truth 0.26 of the scatter), resolution and the
aperture definition are undecided, spectrum and beam are null but not
excluded. In the catalogue proxy RACS-low against RACS-mid scatters by 0.66 in
the same discs, partly because RACS-mid has no fitted component in three of
them. Section 10 (corrected by A2).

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

## 10. Measured result

Archive [results/dd-flux-racs/](results/dd-flux-racs/) (`arms.json`,
`score.json`, `truth-*.json`, `gate.json`; `score-before-A1.json` is the score
before the post hoc arms, whose frozen numbers are identical). Gate G: 0 Jy
difference from `score-M12.json`. Ω 13.41 px, Ω_b 21.64 px, u_a 0.09-0.28;
one of the eight apertures is within its noise. A(0) = 0.508.

**Per-aperture ε, A order** (d1: 1749,1440; 1766,1488; 1795,1537; 1595,1260;
d2: 1833,1626; 1261,2439; 2281,1953; 1813,2580):

| Arm | ε | A | v | Frozen reading |
| --- | --- | --- | --- | --- |
| base | +0.22 +0.13 −0.38 −1.32 −0.75 +0.64 +0.22 +0.41 | 0.508 | 0 | |
| 1a α −0.7 | −0.17 −0.09 −0.38 −1.32 −0.75 +0.62 +0.39 +0.39 | 0.513 | −0.01 | null |
| 1b mid only | −0.23 +0.11 none none none +0.67 −0.01 +0.43 | | | not readable: no RACS-mid component in 3 discs |
| 1c α per disc | −0.19 −0.02 −0.38 −1.32 −0.75 +0.64 +0.22 +0.41 | 0.491 | 0.03 | null |
| 2a common 25″ | +0.16 −0.09 −0.11 −1.30 −0.59 +0.48 +0.23 +0.29 | 0.404 | 0.20 | contributes; undecided (apertures 2, 5, 7) |
| 2b same uv coverage | +0.34 +0.21 −0.08 −1.00 −0.58 +0.77 −0.01 +0.44 | 0.427 | 0.16 | null; undecided (5) |
| 3a model only | +0.23 +0.10 −0.43 −0.94 −0.85 +0.07 +0.04 +0.06 | 0.338 | 0.33 | contributes |
| 3b Ω_b | +0.22 +0.12 −0.40 −1.17 −0.79 +0.42 +0.15 +0.27 | 0.444 | 0.13 | null |
| 3c ring subtracted | +0.21 +0.13 −0.41 −1.57 −0.69 +0.63 +0.24 +0.35 | 0.526 | −0.04 | null |
| 3d WSClean plain | +0.36 +0.67 −0.22 −0.86 −0.74 +0.43 +0.17 −0.27 | 0.464 | 0.09 | null; undecided (1) |
| 3e GeMClean | +0.36 +0.68 −0.22 −0.87 −0.74 +0.43 +0.16 −0.27 | 0.465 | 0.08 | null; undecided (1) |
| 3f WSClean model only | +0.32 +0.45 −0.44 −0.90 −0.90 +0.11 +0.08 +0.03 | 0.403 | 0.21 | contributes; undecided (3, 5, 6, 7) |
| 3g GeMClean model only | +0.32 +0.46 −0.43 −0.90 −0.90 +0.11 +0.08 +0.03 | 0.403 | 0.21 | contributes; undecided (3, 5, 6, 7) |
| 4 katbeam | +0.21 +0.13 −0.38 −1.32 −0.75 +0.56 +0.17 +0.30 | 0.477 | 0.06 | null |
| 5a Gaussians | +0.22 −0.11 −0.06 −1.32 −0.59 +0.64 +0.22 +0.41 | 0.446 | 0.12 | null |
| 5b Gaussians, all | +0.21 −0.11 −0.06 −1.32 −0.59 +0.47 +0.22 +0.28 | 0.409 | 0.19 | null; undecided (0, 3, 6) |
| all together | −0.12 −0.19 (6e4) −1.58 −0.49 +0.45 +0.18 +0.18 | 7830 | −15411 | makes it worse; a defect of the frozen rule in aperture 2 (A1) |
| TP, known truth | −0.03 −0.05 +0.11 −0.28 +0.23 +0.28 −0.05 −0.02 | 0.131 | | 0.26 A(0): undecided |
| TF | −0.02 +0.00 +0.08 +0.01 +0.14 +0.30 −0.10 −0.14 | 0.099 | | reported |
| TR | +0.04 −0.08 +0.14 −0.71 +0.22 +0.80 +0.16 +0.18 | 0.289 | | reported |

**By cause (frozen rule).**
- **1, spectrum: null, not excluded.** 1a and 1c change single apertures by up
  to 0.41 (d1's bright two go from +0.22 and +0.13 to −0.19 and −0.02 in 1c)
  without reducing the mean.
- **2, resolution and uv coverage: undecided.** 2a contributes (0.20) but three
  apertures each decide the class; 2b is null.
- **3, minor cycle and residual: contributes**, in two parts: the estimator's
  residual term contributes; the minor cycle itself is undecided. 3a is the only frozen arm whose
  "contributes" survives every leave-one-out. The known-truth test is between
  its bars ("undecided"), WSClean agrees with the baseline within 0.10 in 2 of
  8 (neither clause of section 6 is met). The baseline's own residual term
  Σ R / Ω is the part that 3a removes, mainly in d2's three faint discs.
- **4, beam: null, not excluded.** The largest change is 0.10 (the last d2
  aperture).
- **5, aperture definition: undecided** (5a null, 5b's class flips with one of
  three apertures left out; A2 corrects "null")**; the reference does not hold.**
  RACS against RACS (5c, rendered low at α −0.7 against rendered mid) scatters
  by 0.66 (MAD) over A, above the 0.25 bar, with median −0.31: three of the
  eight values are −1.0 only because RACS-mid has no fitted component in the
  disc, which a catalogue proxy cannot tell from missing flux. On sample B it is −0.05, MAD 0.15.

**Sample B (blind, n = 9).** 3c: median +0.05, MAD 0.72, "scattered".
Baseline: +0.47, 0.97; WSClean (3d): +0.63, 1.28: "compact scale off" and
"scattered". 3a (reported): +0.11, 0.22. The disc estimator with the residual
term does not measure 7-24 mJy compact sources in either path.

**Claim rule.** Facet sums in the all-together arm are d1 −0.078 and d2 −0.098,
but d1's divides by the defective aperture, the aperture clause fails, u_a
exceeds 0.15 in two apertures and B is not "good". **No claim; a limit.**

### Reported diagnostics (section 5)

- **Ω against radius** (8, 12, 16, 20, 24 px): 28.1, 21.8, 13.4, 9.1, 19.0 px.
  It is not monotonic and has no plateau, so Σ_disc R / Ω has no stable
  normalisation, and at 16 px it divides by 13.4 px in a 797 px disc. This
  fits 3a's gain and sample B's scatter; no arm tested it alone.
- **R / Ω in the disc, 16 px** (A order, mJy): −7, +10, +16, −20, +16, +21,
  +6, +9.
- **Model flux over the rendered catalogue** (5b) at 8, 16, 24 px: d1 1.56,
  1.22, 1.10; 0.96, 0.87, 0.83; 0.75, 0.87, 0.66; 0.23, 0.06, 0.33; d2 0.54,
  0.25, 0.15; 0.98, 0.97, 0.97; 1.04, 1.04, 1.04; 1.01, 0.96, 0.96.
- **Trajectory, model Jy at M₆ then cycle 11:** 1.156 to 1.172, 0.383 to
  0.384, 0.172 to 0.180, 0.005 to 0.003, 0.022 to 0.026, 0.041 to 0.040,
  0.035 to 0.034, 0.026 to 0.026. The loop has stopped moving flux there; more
  cycles are not the cure.
- **Negative model flux in the disc** (mJy): −323, −24, −14, −15, −1, −1, −7,
  0. d1's brightest disc holds 0.32 Jy of negative components.
- **d3 (reported, uncalibrated):** base −0.01, 3a +0.15, 3c +0.45, 3d +0.68,
  3f −0.08, all together +0.40.
- One RACS-mid component is the nearest match of more than one RACS-low
  component (257 matched). katbeam is version 0.1.

### Post hoc readings (change no frozen reading)

- **A2, WSClean model only on B (n 9):** median −0.104, MAD 0.079 (GeMClean
  −0.104, 0.087); per source −0.33, −0.32, −0.17, +0.11, −0.16, −0.06, −0.08,
  −0.10, −0.09. The MAD is inside section 6's 0.15 and the median just outside
  its 0.10, so it does not read "good" either. With the pins (1.472, 0.101,
  0.085 Jy against 1.596, 0.098, 0.083) and 3f on d2's three faint discs, an
  imager with no RACS start puts matched compact sources near RACS, which
  speaks against causes 1 and 4 as a global error. It also shares the DI flux
  scale and a 3 mJy clean threshold, which costs the faintest sources.

- **P1-P4 (A1):** v 0.19, 0.44, 0.39, 0.48, all "undecided", one or two
  apertures deciding. P4, WSClean's model against the rendered, interpolated
  reference, is the fully RACS-start-free pairing: |ε| ≤ 0.16 in six
  apertures, −0.90 and −0.83 in the other two. P1's facet sums are −0.17
  (d1) and −0.10 (d2).
- **Two discs that carry most of the rest in both imagers** (d1 1595,1260 and d2 1833,1626) hold one broad
  RACS-low Gaussian each (47″ × 32″, 120″ × 53″ deconvolved) with no RACS-mid
  component within 140″; neither MeerKAT path finds the flux. TP and TF
  recover Gaussians of that shape and flux to between −28 % and +23 %, so the
  minor cycle and uv coverage of the simulated chain would not hide them if
  they were as catalogued. Whether RACS-low's fit, resolved-out emission
  or a real deficit explains them needs a RACS image. It is a candidate, not a
  finding.
- **The 10″ match gives spectra that are not source spectra.** d1's two
  components in the brightest disc have α −2.98 and −4.91, where one
  RACS-low fit of an extended source is paired with a fragment in RACS-mid.
- **3a is partly circular.** M₁₂ descends from a start model with RACS fluxes
  as points; WSClean's model-only 3f, which does not, agrees with the RACS
  points by +0.11, +0.08 and +0.03 in d2's three faint discs.
- **TP against TF differs in the start as well as the pins**, so the frozen
  text's "reads the held pins" is too strong. **TR adds the real residual**, so
  its 0.74 correlation with the real ε is built in and is not evidence.
- **In TP with no noise and no gains**, the model alone recovers 0.34 and
  0.59 of the two broad Gaussians.

### Not tested

RACS images (common-beam comparison, image against image, uv coverage on the
real image, a third frequency): none on the host, none fetched. Short spacings
below MeerKAT's own, beyond 2b; direction-dependent gains or d0 sidelobes in
T; the publisher's DI flux scale, shared by every MeerKAT arm; epoch
variability.

### Cost and incidents

Walls, shared host, not timings: zero-solve run 31 s; TP 2,880 s, TF 307 s, TR
2,552 s, in sequence (section 8) at 2 slots. Incidents: the first push was
refused because the new worktree had no `.venv` (the hook found the Windows
Store stub); one zero-solve run with a relative venv path never started; the
first CI run of the frozen note failed twice, on `test_booked_job_measured_cores_within_slots`
(0.99 and 1.02 cores measured on the runner, 1.05 needed), and passed on the next
push; the sequence's shell ended with exit 1 from its last `tail`, after all
three arms had written their results.

### For the coordinator

- #66's done-when is met as **a limit**: the causes are separated where the
  existing files allow, and `docs/limits.md` records it.
- A decision is open: RACS-low and RACS-mid cutouts (section 5, about 50-80 MB
  each, estimated) would decide the two broad discs, 2 and the reference
  question. Nothing is requested.
- DD16's aperture estimator (disc model plus Σ R / Ω) should not be used for
  compact sources fainter than about 25 mJy.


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

**A2, 2026-12-03, post hoc** (after all arms were read; committed before the
number below was computed). One supplementary reading: **3f on sample B**,
WSClean's `cal3-003-plain` and GeMClean's model flux alone in B's discs against
the catalogue flux. Reason: 3f has no RACS start, and B's other estimators carry
the residual term. Already read and not new: WSClean's model at the three
pins (1.472, 0.101, 0.085 Jy against the catalogue's 1.596, 0.098, 0.083) and 3f
on A. It decides nothing and changes no frozen reading. The corrections to
section 10 that this amendment also makes are listed there.

**A3, 2026-12-03, frozen before any RACS image was downloaded or read.** It adds the
image arms of section 5 that were "not run". Labelled post hoc for section 4's
apertures (below); no earlier frozen reading changes.

*Already seen, not blind:* every number of section 10, A1 and A2, the per-disc
fluxes, the two broad discs (d1 1595,1260; d2 1833,1626) with RACS-low
catalogue flux 0.054 and 0.169 Jy and nothing in RACS-mid, and sample B.
*Blind:* every RACS image pixel. Thresholds below are set knowing the above.

*Data (proposed; nothing is downloaded at the time of this commit).*
CDS `hips2fits` (`https://alasky.cds.unistra.fr/hips-image-services/hips2fits`),
no login, FITS, SIN, ICRS, 2880 × 2880, 2.4°, centre 243.795833 −60.905833 (the
MeerKAT grid's CRVAL, 20″ from the field's 243.80 −60.91):
- `CSIRO/P/RACS/low/I`, epoch 1, 887.5 MHz, HiPS released 2021-06-15;
- `CSIRO/P/RACS/mid/I`, epoch 1, 1367.5 MHz, HiPS released 2023-06-14.
About 33 MB each (2880² float32). CASDA's own cutouts need an account and are
not used. A cutout is resampled HiPS, not the archive tile. URL, time, bytes,
SHA-256 and the HiPS `properties` file's beam, unit and release go in an
amendment before the first pixel is used. If unit or beam is not stated
there, the arm is **not readable**, not guessed.
*Units and scale:* Jy/beam divided by the beam's area in pixels. Beam: the
stated one; for RACS-mid, if per-field, `PSFMaj`/`PSFMin` of the nearest
`gcompsm` rows. RACS-mid is convolved to 25″; RACS-low is used at its own
25″. Scale error 6 % low and the catalogue's `e_FluxScale` mid. Epoch: the
images and catalogues are the same survey epoch, so variability is not tested.
*Positions:* sampled through the WCS (order 1), as hips2fits centres half a
pixel off.

*Gate H (blocking, before any disc is read):* on compact components
(`Mult` S or `SCode` S, deconvolved ≤ 15″, no neighbour within 90″, outside
every A disc and pin), the image peak over the catalogue peak, median, is
within 0.10 of 1 in each band with at least 8 sources, else that band is
"not readable".

*Reference per disc (the guard that failed is replaced):* L and D are the
disc sums (low; mid scaled with the band's beam) and σ_d = MAD rms at 20-40 px
× √(N_disc / Ω_beam). Interpolate (section 5, 1c) only if L ≥ 3 σ_d,low
**and** D ≥ 3 σ_d,mid. One band only: that band with α −0.7. Neither: the
aperture is **unreadable** and is left out of A(t), counted and named; fewer
than 6 readable apertures makes every A reading "undecided". Nothing is
divided by a sum below 3 σ_d. Each component's nominal beam is applied per
pixel (Mauch's).
*MeerKAT side at 25″:* E1 = M₁₂ ⊛ G25 + (R ⊛ G_k) / Ω_b (G_k takes the PSF's main
lobe to 25″); E2 = `cal3-003-plain` model ⊛ G25 (no RACS start).

*Decision rule.* A(t) and v_t as section 6, over the readable apertures of the eight
(baseline recomputed on the same ones), with leave-one-out.

| Undecided cause | Arm | Reads |
| --- | --- | --- |
| **reference itself** | 5c-img: L at 1367.5 MHz (α −0.7) over D, minus 1, MAD over A; and I-cat: L over rendered low catalogue, both at 25″ | "does not hold" if MAD ≥ 0.25; "proxy holds" if abs(L/L_cat − 1) ≤ 0.15 in ≥ 6 of the readable, "proxy fails" in ≤ 3; between, undecided |
| **resolution** | 2a-img: E1 / reference − 1 | section 6's classes; "accounts for" at v ≥ 0.5 |
| **uv coverage** | 2b-img: disc[(M₁₂ ⊛ PSF + R) ⊛ G25 − Ref(25″) ⊛ PSF] / Ω / cat, d0 on both sides from M₁₂ (its reference smoothed) | as 2b |
| **aperture definition** | 5-img: baseline F against the image disc sum at 25″ | section 6's classes |
| **minor cycle** | the two broad discs and E2 | below |

*The two broad discs, one reading each:* with L ≥ 5 σ_d the flux is there in RACS-low;
L < 3 σ_d or L < 0.5 of the catalogue flux: **the RACS-low fit is spurious**. If
there: the disc's (M₁₂ ⊛ PSF + R) against Ref ⊛ PSF within 0.20: **the MeerKAT
data hold it and the minor cycle loses it**; below −0.50 in both that and E2:
**missing from the MeerKAT data** (uv coverage or scale); anything else:
undecided. A minor-cycle reading is made only if both discs agree.
*Claim:* section 6's claim rule is unchanged; it is not read on A3, so A3 can
sharpen the limit but cannot make a claim. `docs/limits.md` changes only if a
cause is decided.
*Not tested even then:* true RACS tiles, a third frequency, spectral
curvature, the DI flux scale.

**A4, 2026-12-03, written before any RACS pixel or FITS header was read by this task.
Outcome of A3 by its own rule: every image arm is "not readable".**

*The files* (`D:/rang/data/racs-eso137/`), downloaded by the coordinator, who
reports the owner's direct yes and no pixel read; this task recomputed the hashes
and opened neither file:

| File | UTC | Bytes | SHA-256 |
| --- | --- | --- | --- |
| `racs-low.fits` | 2026-12-03T08:59:03Z | 33,180,480 | 9b20425ee1cbb6f620deb2fac2b07f0eb106d236115a3e3806531bab1938c610 |
| `racs-mid.fits` | 2026-12-03T08:59:24Z | 33,180,480 | 697aee906ce6b355252f72d2946ea0bfe91e99ff5357edd99bbaf938dc336771 |

URL (mid with `mid` for `low`):

    https://alasky.cds.unistra.fr/hips-image-services/hips2fits?hips=CSIRO%2FP%2FRACS%2Flow%2FI&width=2880&height=2880&fov=2.4&projection=SIN&coordsys=icrs&ra=243.795833&dec=-60.905833&format=fits

*The HiPS `properties` files* (`https://alasky.cds.unistra.fr/CASDA/CSIRO_P_RACS_low_I/properties`
and `..._mid_I/properties`, read 2026-12-03 through a page-to-text tool, and for
low also the MocServer record beside the file):

| Key | low | mid |
| --- | --- | --- |
| `hips_release_date` | 2021-06-15T21:43Z | 2023-06-14T06:00Z |
| `hipsgen_date` | 2020-12-02T03:24Z | 2023-03-05T10:51Z |
| input (`hipsgen_params`) | `I0_mosaic_1.0` | `I0_racsmid_1.0` |
| `prov_progenitor` | doi 10.25919/hb3c-p376 | a placeholder |
| data unit | **no key** | **no key** |
| beam or resolution | **no key** (only pixel scales) | **no key** |

A3: "If unit or beam is not stated there, the arm is not readable, not
guessed." Neither is stated, in either band. Gate H, 5c-img, I-cat, 2a-img,
2b-img, 5-img and the two-disc reading are therefore **not run**. The causes
keep section 10's readings and `docs/limits.md` does not change.

*A3's beam assumption is unsupported.* It took RACS-low "at its own 25″". The
RACS-low DR1 page (`https://research.csiro.au/racs/home/data-2/racs-low-dr1-data/`)
gives 25″ for the tile images and lists the HiPS without its input or beam. The
paper the HiPS cites (McConnell et al. 2020, abstract, arXiv 2012.00747) gives
about 15″. Which beam this HiPS has is not established. The RACS-mid release page
gives a declination-dependent 8.1-47.5″ and does not mention the HiPS.

*What would make it readable:* (a) the Stokes I images themselves with their
unit and beam, from CASDA, whose downloads the RACS pages tie to an OPAL
account; or (b) a statement by the HiPS's makers of its unit, input images and
beam. A relaxation (unit and beam from the cutouts' FITS headers, or a beam
fitted to compact sources) would be a new amendment before any pixel is read,
with the coordinator's go. Not asked of CSIRO or CDS by this task.

**A5, 2026-12-03, frozen before either FITS header was opened by this task, with the
coordinator's go.** It relaxes A3's source of unit and beam by one step and
nothing else. No pixel has been read. The coordinator looked at the first 30
bytes of each file only.

*Source:* the keywords `BUNIT`, `BMAJ`, `BMIN`, `BPA` in the primary header of
`racs-low.fits` and `racs-mid.fits`. Headers only: the reader stops at the `END` card.

*Rule, per band:* all four present and `BUNIT` is Jy/beam (any letter case):
the band is **readable**, with that beam, and A3 continues from gate H, which can
still fail it. Any of the four missing, or another unit: the band is **not
readable**. No beam is fitted to pixels, no unit or beam is taken from a paper
or a web page, and there is no further relaxation. A3's fallback to the
catalogue's `PSFMaj`/`PSFMin` for RACS-mid is withdrawn.
- A HiPS can mix tiles with different beams, so a stated beam may still be wrong
  in this field. Gate H is the check on it.
- One band readable: A3's one-band clause applies (per disc, that band with
  α −0.7) to 2a-img, 2b-img and 5-img. 5c-img needs both bands and is not
  readable. I-cat and the two-disc reading need RACS-low; without it they are
  not readable.
- No band readable: the image arms are closed.

*Correction of A3's 25″ for RACS-low.* The HiPS's stated source is
`I0_mosaic_1.0` (generated 2020-12-02), and the paper it cites gives about 15″ in
its abstract. The 25″ was the DR1 tile images' and was assumed, not known. What
it changes: RACS-low is not used "at its own 25″". Each readable band is
convolved from its header beam to one circular target, which must be at least
the actual beam: 25″ if every readable band's `BMAJ` ≤ 25″, otherwise the largest
`BMAJ` rounded up to the next arcsecond, with G25 in every arm replaced by that
target.

**A6, 2026-12-03, outcome of A5: no band is readable; the image arms are closed.**
Both primary headers were read at 09:02 UTC, after A5 was pushed (76f977b7), card
by card up to `END`; no pixel was read.

| Keyword | `racs-low.fits` | `racs-mid.fits` |
| --- | --- | --- |
| `BUNIT` | absent | absent |
| `BMAJ`, `BMIN`, `BPA` | absent | absent |

The headers hold the grid (2880 × 2880, SIN, ICRS, 3.0″), the copyright and the
HiPS's name. `CRPIX` is 1440.0 on both axes, where the MeerKAT grid has 1441.

- **Not run, not readable:** gate H, 5c-img, I-cat, 2a-img, 2b-img, 5-img, the
  two-disc reading. No value of either image is known to this task, so the
  pixels stay blind for a later amendment.
- **Unchanged:** section 10's readings. Resolution and uv coverage, the aperture
  definition, the minor cycle itself and the two broad RACS-low discs stay
  undecided; the reference does not hold at this aperture size in the catalogue
  proxy. The result stays a limit and `docs/limits.md` is not edited.
- **What would be needed:** the RACS-low and RACS-mid Stokes I archive tiles
  covering 243.80 −60.91, with stated unit and beam. The RACS pages tie CASDA
  downloads to an OPAL account; that is the owner's to do. A new amendment would
  then fix the files and beams before a pixel is read.
- The two cutouts stay in `D:/rang/data/racs-eso137`; nothing uses them.
