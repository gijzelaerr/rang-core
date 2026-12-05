# RACS-66: separating spectrum, resolution and the minor cycle in DD16's aperture scatter (#66)

Issue #66, second attempt, after [dd-flux-racs.md](dd-flux-racs.md) ended as a
limit. Branch `racs-66`, coordinator brief 2026-12-05. Sections 1-9 are frozen
2026-12-05, before the script that computes them and before any number below
is computed. Later changes are dated amendments, labelled post hoc where they
follow a reading.

Status: **measured 2026-12-05. Frozen outcome: partly separated.**
- faint: separated. Spectrum null; resolution and the estimator contribute;
  the minor cycle as simulated can account for what is left.
- broad: spectrum excluded, resolution and the estimator null, the minor cycle
  not the remainder; the 0.87 left is not separable without RACS images.
- ext: spectrum and resolution undecided (apertures disagree in sign), the
  estimator excluded, the minor cycle contributes; outside the pin's disc the
  source reads a deficit of 0.29 against RACS's own three-band spectrum (0.15
  with DD4's).

Post hoc (section 10): in faint the twins' error comes from the residual
floor, not the model; in ext the twins reproduce the real R0 to R1 drop.

## 1. Question, and what is not claimed

**Question.** DD16's restored aperture fluxes at M₁₂ depart from the RACS
prediction by −131 % to +22 % in d1 and −75 % to +65 % in d2, in every arm
(rang, QuartiCal + WSClean, DI). The coordinator names three candidate causes:
(S) the catalogue's spectral interpolation to the band, (R) resolution matching
between RACS and the MeerKAT image, (M) how the minor cycle distributes flux in
extended regions. A fourth, the aperture estimator (E, the residual term
Σ R / Ω), is known from dd-flux-racs to act and is carried as a factor so that
it does not hide inside the other three. Which of S, R, M accounts for the
departure, in which kind of aperture?

**What changes against dd-flux-racs.** That note changed one thing at a time
against the baseline and asked whether the mean |ε| over eight unlike
apertures halved; with eight apertures, causes acting together and one
aperture deciding most classes, it could not separate them. Here:
1. **Crossed factors.** S, R and E are crossed (2 × 2 × 2 cells, all
   zero-solve) and each factor's share is its Shapley value over the eight
   cells, so interactions are split evenly and the shares add to the total.
2. **Classes fixed before measuring** (section 4): the three kinds of aperture
   the earlier numbers suggest are read separately.
3. **RACS's own spectral treatment**: a power law per RACS-low source fitted to
   RACS-low, RACS-mid and RACS-high (a third frequency, new here), with RACS's
   own α = −0.8 where a source has one band only.
4. **A stable estimator** at both resolutions (E1), in place of Σ R / Ω, whose
   normalisation has no plateau with radius (dd-flux-racs section 10).
5. **Known truth at unread positions**: copies ("twins") of each aperture's
   catalogued sky injected at blank positions and cleaned by the loop's own
   minor cycle on top of the real residual (section 5 M).
6. **Guards from the start**: no division by a reference below 3 σ.

**Not claimed.** No novelty, no new solve, no change to solver, imager or loop.
No facet-flux claim can come from this note (dd-flux-racs's claim rule is not
reopened). RACS images are not used (section 9). One field, one hour,
1030-1056 MHz.

## 2. Already read (not blind)

- Every number of [dd16-real.md](dd16-real.md) and of dd-flux-racs (sections 10
  and A1-A6): the eight apertures' ε in every earlier arm, sample B (n 9), the
  known-truth arms TP, TF, TR at the A positions, Ω against radius, the
  per-aperture uncertainties u_a (0.09-0.28).
- So the classes of section 4 and every threshold below are set knowing the A
  apertures' numbers. Readings on A are therefore not blind.
- **Blind:** RACS-high (fetched 2026-12-05, section 3; no row has been looked
  at), every twin of section 5 M (positions not drawn), confirmation sample C
  (section 4; no flux or position read), every crossed cell other than
  000 (S0 R0 E0, the baseline) — some single-factor cells resemble earlier arms
  (1a, 2a, 3b) but none is the same computation.

## 3. Data and inputs (read only)

- DD16 run root `D:/rang/outputs/20261129-dd16` (not written): M₁₂
  (`loop/R-K12/cycle-11/next_model.npy`), arm R's residual at M₁₂
  (`points/M12/R/residual.npy`), PSFs `psf/real.npy` (loop) and
  `psf/real-H.npy` (Ω, as DD16), `model0.npy` from DD7's `real/` (the loop's
  RACS start).
- Independent imager: WSClean 3.7 `cal3-003-plain` model, residual and PSF
  (`D:/rang/outputs/20261103-gemclean-heldout/real/run`), as dd-flux-racs 3d.
- Catalogues: RACS-low DR1 (Hale et al. 2021, PASA 38 e058; components fitted
  on tiles convolved to a common 25″) and RACS-mid DR1 (Duchesne et al. 2024,
  PASA 41 e003), both in `research/results/dd4-eso137/catalogue/` (SHA-256 in
  its `QUERY.md`); **RACS-high** (Duchesne et al. 2025, PASA 42 e038, 1655.5
  MHz, median PSF 11.8″ × 8.1″, brightness-scale uncertainty 10 %), VizieR
  `J/other/PASA/42.38` (tables `sourcesh`, `gcompsh`), fetched by this task:

  | File | UTC | Bytes | SHA-256 |
  | --- | --- | --- | --- |
  | `racs-high.tsv` | 2026-12-05T10:38:17Z | 337,648 | 07f856ac5630a0fe5e24ffdb5597c0d80935a7f280c65de11286f827c3ce605e |

  URL: `https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=J/other/PASA/42.38&-c=243.80%20-60.91&-c.rd=1.2&-out.all&-out.max=unlimited`
  (the same cone as DD4's queries). Public, no login, a catalogue query, not
  SARAO data. RACS-mid's 25″ fixed-resolution catalogue (described in
  Duchesne et al. 2024) is not a VizieR table (checked 2026-12-05: the
  VizieR resource holds `sourcesm` and `gcompsm` only) and is not used.
- **RACS's own spectral assumption.** RACS-high (section 3.1, 4.5) scales other
  surveys with α = −0.8 and fits per-source power laws to the three RACS bands
  with 7 %, 6 % and 10 % uncertainties (section 5.1; median α −0.85). That is
  what S1 does. DD4's default α = −0.7 is this repository's, not RACS's.
- Beam: Mauch's (`dd4/catalogue.py`), unchanged; dd-flux-racs read katbeam as
  null.
- Seeds: twins drawn with `numpy.random.default_rng(6601)`; nothing else is
  random.
- Run root `D:/rang/outputs/20261205-racs-66/` (under 10 GB); archive
  `research/results/racs-66/`.

## 4. Apertures, classes, samples

16 px (48″) discs, DD16's eight d1-d2 non-pin apertures (A), in three classes
fixed now from what was already read:

| Class | Apertures (y, x) | What they are |
| --- | --- | --- |
| **ext** | d1 1749,1440; 1766,1488; 1795,1537 | parts of RACS-low source RACS_1633-62A_6802 (A2), the extended source whose core is d1's pin; 10″-matched α of −2.98 and −4.91 in the brightest |
| **broad** | d1 1595,1260; d2 1833,1626 | one broad RACS-low Gaussian each (47″ × 32″, 120″ × 53″), no RACS-mid component within 140″ |
| **faint** | d2 1261,2439; 2281,1953; 1813,2580 | isolated compact sources of 25-37 mJy apparent, where the residual term dominates |

d3's aperture is reported, labelled uncalibrated. u_a are dd-flux-racs's
(`research/results/dd-flux-racs/arms.json`); "within noise" means |ε_a| ≤ 2 u_a.

**Source level (ext only).** The footprint of RACS_1633-62A: the union of
24 px discs about all its RACS-low components, minus the 16 px disc about d1's
pin (its flux is held at the catalogue by construction). ε_src is the
footprint's flux over its reference, in each cell. If the minor cycle (or
resolution) only moves flux between discs, ε_src is small while the discs
scatter.

**Confirmation sample C (blind).** RACS-low sources (by source `ID`) with
every component inside the grid, Σ S_app ≥ 10 mJy, 0.10° ≤ ρ ≤ 0.80°, a
footprint (union of 16 px discs about its components) inside one facet's
interior, every footprint pixel ≥ 33 px from A's and B's disc centres and the
pins, and no component of another source within 16 px of the footprint. Split
into **C-compact** (one component, deconvolved major axis ≤ 15″ or none) and
**C-ext** (the rest). Fewer than 5 sources in a split: that split is not read.

## 5. Factors and cells

Every cell gives, per aperture a, ε_a = F_a / Ref_a − 1.

**S, spectrum (reference side).**
- **S0:** DD4's per-component interpolation (10″ RACS-low to RACS-mid match,
  α = −0.7 when unmatched), the S_app of `catalogue-selection.json`.
- **S1, RACS's own:** per RACS-low source, band fluxes L (887.5 MHz, Σ of its
  components), D (1367.5) and H (1655.5): each RACS-mid and RACS-high Gaussian
  component is assigned to the RACS-low component nearest its centre if within
  max(30″, that component's deconvolved major axis), and summed per source.
  A power law log S = log A + α log ν is fitted by weighted least squares in
  log space with σ_ln = 0.07, 0.06, 0.10 over the bands present (L always);
  with L alone, α = −0.8. The source's S(1043.15 MHz) is shared among its
  RACS-low components in proportion to their 887.5 MHz flux, times Mauch's
  beam at each component's ρ.
- Reported: each class's source α in S0 and S1, and which bands each source
  has.

**R, resolution matching.**
- **R0:** reference = points at the components' centroids (DD16's rule: the
  component's nearest pixel in the disc; S_app ≥ 5 mJy as DD16); MeerKAT side
  at its own resolution.
- **R1:** common 25″ circular beam, RACS-low DR1's catalogue resolution.
  Reference = all RACS-low components rendered as their deconvolved Gaussians
  (dd-flux-racs section 3's `render`) convolved with G25; MeerKAT model
  convolved with G25; the residual convolved with G_k, the Gaussian that takes
  the restoring beam (`dd4.restoring_beam`, FWHM about 13″) to 25″.

**E, estimator (MeerKAT side).**
- **E0:** DD16's Σ_disc M + Σ_disc R / Ω, Ω = 13.41 px (`real-H.npy`'s disc
  sum). In R1, Σ_disc (M ⊛ G25) + Σ_disc R / Ω.
- **E1:** a restored-image sum: residual over the restoring beam's area
  Ω_b = 2π σ_b² (21.64 px). R0: Σ_disc M + Σ_disc R / Ω_b. R1:
  Σ_disc (M ⊛ G25) + Σ_disc (R ⊛ G_k) / Ω_b.

**Guard.** A cell whose Ref_a is below 3 σ_ref,a is not computed for a; σ_ref,a
is the residual's MAD rms in the 20-40 px annulus times √(N_disc / Ω_b),
converted to Jy. Such an aperture is "unreadable" in that cell, named, and
left out of every mean that needs that cell; a class with fewer than two
readable apertures in any cell is "undecided" for every factor.

**M, the minor cycle (not a crossed factor; it changes the image, not the
measurement).**
- **Twins (injection, blind positions).** For each A aperture, its twin sky is
  every RACS-low component within 32 px of the disc centre, rendered as in R1
  (deconvolved Gaussians, S0's apparent flux), translated as a group. Three
  twins per aperture (24 in all), centres drawn with `default_rng(6601)`
  uniformly over the same facet's interior, accepted if the twin's 48 px
  neighbourhood is ≥ 48 px from every RACS-low component of S_app ≥ 2 mJy,
  every pin and every other twin, and lies in the facet interior; up to 10,000
  draws per twin; fewer than two twins for an aperture: that aperture's twin
  reading is not made.
- **IP (decides):** the loop's situation. Image-domain major cycle as
  dd-flux-racs's `truth` (residual = (T − (M − M₁₂)) ⊛ PSF + R_real, PSF
  `real.npy`), T the twins' sky, the model starting from M₁₂ plus the twins'
  components as points at their S0 apparent flux (as DD7's `model0` starts the
  real loop), 12 Högbom cycles with `dd11.hogbom_fast` and DD16's masks.
  R_real is arm R's residual at M₁₂: noise, calibration artefacts and d0's
  sidelobes as they are.
- **IZ (reported):** the same from M₁₂ with no twin points (no RACS start).
- Twins are scored in all four R × E cells against their own rendered truth
  (S does not apply), ε^inj_a; class means A^inj_c over the class's twins.
- **Independent minor cycle (reported):** WSClean `cal3-003-plain` (no RACS
  start, DI) in each R × E cell against the S1 reference.

## 6. Decision rule

For class c and cell s ∈ {0,1}³ (S, R, E), A_c(s) = mean over c's readable
apertures of |ε_a(s)|. The Shapley share of factor k is

φ_k = Σ over the four pairs of cells that differ only in k, with weights 1/3,
1/6, 1/6, 1/3 (k flipped first, second (two ways), last), of
A_c(k = 0) − A_c(k = 1),

so φ_S + φ_R + φ_E = A_c(000) − A_c(111). With s_k = φ_k / A_c(000):

| Reading of factor k in class c | Condition |
| --- | --- |
| **accounts for it** | s_k ≥ 0.50 |
| **contributes** | 0.20 ≤ s_k < 0.50 |
| **null** | −0.20 < s_k < 0.20 |
| **makes it worse** | s_k ≤ −0.20 |
| **excluded** (stronger than null) | every |Δε_a| between cells differing only in k is < 0.05 |
| **undecided** | the same Shapley computed per aperture on |ε_a| (relative to |ε_a(000)|) gives one aperture ≥ 0.20 and another ≤ −0.20 |

**The minor cycle in class c** compares the known-truth error with what is
left: with A_c(111) the remainder after S, R and E,
- A^inj_c(R1 E1, IP) ≥ 0.5 A_c(111): **the minor cycle can account for the
  remainder**;
- ≤ 0.2 A_c(111): **the minor cycle is not the remainder** (as simulated:
  image-domain major cycle, the real residual as artefact floor, no gain
  errors);
- between: **contributes**.
- If A_c(111) ≤ 0.10, the remainder is within DD15's tolerance and M is
  **not needed**.
- ext only: ε_src(111) within ±0.15 while A_ext(111) ≥ 0.30 reads
  **redistribution inside the source**, which at R1 is the minor cycle's (or
  the estimator's) and not the flux scale; |ε_src(111)| > 0.15 reads **a flux
  deficit or excess of the whole source**, which S, R, E and M within the
  source cannot remove.

**The reference (reported for every A aperture, decides broad).** For each
RACS-low component in a disc with no RACS-mid or RACS-high counterpart
(section 5 S1's assignment), its predicted peak in each of those surveys:
S_low (ν/887.5)^−0.8 × Ω_PSF / Ω_conv, Ω_conv the area of its deconvolved
Gaussian convolved with that survey's catalogued PSF (`PSFMaj`, `PSFMin` of
the nearest row), over 5 × the median `Noise` of that survey's rows within
0.3°. If the predicted ratio is ≥ 2 in both surveys: **RACS-low's component is
not confirmed** at higher frequency (the reference is in doubt there); < 1 in
both: **not testable from catalogues** (resolved out at their resolution);
otherwise undecided.

**Outcome per class, then overall.** A class is **separated** if each of S, R,
M has a decided reading (not "undecided") and either A_c(111) ≤ 0.10 or M's
reading, ext's source-level reading, or the reference reading names what is
left. Overall: **separated** if all three classes are; **partly separated**
otherwise, naming what is undecided. A remainder that no named cause takes is
reported as **not separable without RACS images** for that class.

**Confirmation (C).** The same crossed cells and Shapley readings on C-compact
(against faint) and C-ext (against ext), per source footprint. A reading made
on A is **confirmed** if C's split gives the same class (accounts / contributes
/ null / worse; "excluded" counts as null); otherwise it is **A only**. C
decides no reading on its own.

**docs/limits.md** changes only to name the causes decided here; the limit
stays a limit (no flux claim).

## 7. Stages and stop rules

1. Commit and push this note with its index line. Then the script
   `tools/oracles/racs66/racs66.py` (MIT), importing dd-flux-racs's and DD16's
   drivers; no Rust and no library change.
2. **Gate G (blocking):** cell 000 reproduces `score-M12.json`'s restored
   per-aperture flux and catalogue flux to 1e-9 Jy, and its ε equals
   dd-flux-racs's `base` to 1e-12.
3. Crossed cells, S1, the reference reading and sample C in one run.
4. Twin positions drawn and written before IP starts; then IP, then IZ.
5. Score by section 6. No cell or arm is added after a reading except as a
   labelled post hoc amendment; IP and IZ are not repeated with other settings
   or seeds.

## 8. Host and cost

glacier, native Windows, under the main checkout's `tools/heavy_lock.py`:
the zero-solve run `--slots 2 --mem 10`; IP and IZ each `--slots 2 --mem 12`
in sequence (dd-flux-racs's TR, the same machinery: 2,552 s). No GPU, no WSL,
no nash, no MS read, nothing written into the DD16 run root. Expected: minutes
plus about 1.5 h. Wall times are shared-host walls, not timings.

## 9. Not tested by design

RACS images (the HiPS cutouts in `D:/rang/data/racs-eso137` stay blind,
dd-flux-racs A6; CASDA tiles need an account, not this task's), the publisher's
DI flux scale (shared by every MeerKAT path), DD gain errors and the visibility
domain in the twins, spectral curvature beyond three points, epoch
variability, RACS-mid's 25″ catalogue.

## 10. Measured result

Run root `D:/rang/outputs/20261205-racs-66/` (132 MB: the twins' models and
residuals). Archive [results/racs-66/](results/racs-66/): `gate.json`,
`cells.json`, `twins.json`, `twins-IP.json`, `twins-IZ.json`, the Högbom logs,
`score.json`, `racs-high.tsv` with `QUERY.md`. Script
`tools/oracles/racs66/racs66.py`. **Gate G passes**: cell 000 reproduces
`score-M12.json`'s flux and catalogue flux and dd-flux-racs's `base` ε with
zero difference. Ω 13.41 px, Ω_b 21.64 px (σ_b 1.86 px, FWHM 13.1″), G_k σ
3.01 px. No aperture is unreadable in any cell. 24 twins placed (3 per
aperture, 3-9 draws each).

**Crossed cells, ε per aperture (class order of section 4), S R E:**

| Cell | ext | broad | faint |
| --- | --- | --- | --- |
| 000 (baseline) | +0.22 +0.13 −0.38 | −1.32 −0.75 | +0.64 +0.22 +0.41 |
| 001 | +0.22 +0.12 −0.40 | −1.17 −0.79 | +0.42 +0.15 +0.27 |
| 010 | +0.16 −0.09 −0.11 | −1.29 −0.59 | +0.48 +0.22 +0.29 |
| 011 | +0.16 −0.10 −0.14 | −1.09 −0.66 | +0.27 +0.13 +0.16 |
| 100 | −0.08 +0.01 −0.31 | −1.32 −0.75 | +0.71 +0.23 +0.46 |
| 101 | −0.07 −0.00 −0.33 | −1.18 −0.78 | +0.48 +0.16 +0.32 |
| 110 | −0.11 −0.28 −0.01 | −1.30 −0.58 | +0.54 +0.23 +0.34 |
| 111 | −0.10 −0.29 −0.05 | −1.09 −0.65 | +0.33 +0.14 +0.20 |
| A(000) → A(111) | 0.242 → 0.146 | 1.033 → 0.871 | 0.424 → 0.224 |

**Readings (frozen rule).**

| Class | S, spectrum | R, resolution | E, estimator | M, minor cycle (IP twins) | What is left |
| --- | --- | --- | --- | --- | --- |
| **ext** | s 0.21, **undecided** (per aperture +0.45, −0.24, +0.22) | s 0.23, **undecided** (+0.07, −0.94, +0.73) | **excluded** (max Δε 0.035) | A_inj 0.070 against 0.146: **contributes** | source level: **a deficit of the whole source**, ε_src(111) −0.29 |
| **broad** | **excluded** (max Δε 0.009) | s 0.10, **null** | s 0.06, **null** | A_inj 0.166 against 0.871: **not the remainder** | reference "not testable from catalogues": **not separable without RACS images** |
| **faint** | s −0.09, **null** | s 0.22, **contributes** | s 0.34, **contributes** | A_inj 0.200 against 0.224: **can account for the remainder** | named (M) |

Overall by section 6: **partly separated**. ext's S and R are undecided.

**ext, source level** (footprint of RACS_1633-62A_6802 outside d1's pin disc; 13 % of its pixels lie in d2 and 2 % outside the facet interiors, A2):
ε_src 000 −0.11, 010 −0.15, 100 −0.26, 110 −0.28, 111 −0.29. The departure over
the footprint does not cancel (the pin's disc, 1.60 of the source's 4.32 Jy
apparent, is outside it and held at the catalogue), so the discs' scatter is not only flux moved
between discs. Its size depends on the spectrum: DD4's per-component α (mostly
the −0.7 default; matched components from −4.91 to +9.05) gives −0.11 to −0.15;
the source's own three-band fit, α −1.18 (L 6.74, D 3.70, H 3.54 Jy, the whole
source with its pin), gives −0.26 to −0.29.

**Spectra (S1).** Every A aperture's source has all three bands except the two
broad Gaussians' sources (RACS-low only, α −0.8). The faint sources (A order): α −1.02,
−0.03, −0.99; S1 moves them by ≤ 0.07.

**The reference.** In the faint discs and ext's first two discs the RACS-low
components that carry the flux have RACS-mid and RACS-high counterparts; ext's
third disc is carried by _8025, which has none (below). The two broad components
(RACS_1633-62A_7922, 54 mJy apparent, 47″ × 32″; _11374, 169 mJy, 120″ × 53″)
have none, and at their size their predicted peaks would be 0.56 / 0.61 and
0.51 / 0.54 of five times the local noise of RACS-mid / RACS-high: **not
testable from catalogues**. The third component without counterparts that
matters, ext's _8025 (295 mJy, 131″ × 24″), is "undecided" (1.59, 1.69).

**Twins (24, at blind positions; IP decides, IZ reported).** A_inj over the R×E
cells 00, 01, 10, 11: ext 0.233, 0.226, 0.085, 0.070; broad 0.159, 0.352, 0.255,
0.166; faint 0.399, 0.275, 0.315, 0.200. IZ (no RACS start) is within 0.04 of IP
in every class and cell. Both found no new component after cycle 8.

**WSClean `cal3-003-plain` (reported, S1 reference)** at 111: ext +0.05, +0.11,
+0.47; broad −0.92, −0.46; faint +0.46, +0.21, −0.42. It misses the broad discs
as DD16 does.

**d3 (reported, uncalibrated: B_nom 0.361).** ε 000 −0.01, 001 +0.05, 010
−0.00, 011 +0.11, 100 −0.01, 101 +0.05, 110 −0.01, 111 +0.11; WSClean at 111
+0.95.

**Confirmation sample C.** 10 sources pass section 4: C-compact has 2 (not
read), C-ext 8 (7 readable): S null (0.05), R null (0.06), E contributes (0.25),
A(000) 0.80 → A(111) 0.51. Against ext's readings: **A only** for all three
(ext reads S, R undecided and E excluded). Two of C-ext's sources read −2 to −3
in every cell (RACS-low 12 and 17 mJy, near or below what the residual floor
allows).

### Reading the result (post hoc; changes no frozen reading)

- **faint: the minor cycle "can account for it" through the residual, not the
  model.** The twins' model alone at 25″ is within −0.05 to +0.03 of the
  truth in all nine faint twins (IP); their restored ε (−0.13 to +0.70) comes
  from the real residual R_real at the twin positions, which is the floor of
  noise and d0 artefacts that every disc sum carries. For compact 25-37 mJy
  sources at 16 px, the scatter is the disc estimator on that floor (E and R
  reduce it, nothing removes it). dd-flux-racs's 3a (model only, +0.07, +0.04,
  +0.06) agrees.
- **The twins reproduce the real per-cell scatter with a known truth and no
  catalogue spectrum.** Mean |ε| over the R × E cells 00, 01, 10, 11, IP twins
  against the real discs at S0: faint 0.399, 0.275, 0.315, 0.200 against 0.424,
  0.284, 0.330, 0.190; ext 0.233, 0.226, 0.085, 0.070 against 0.242, 0.246,
  0.120, 0.134. In ext, R0 to R1 removes about two thirds in both: with a known
  truth, the 16 px point-reference comparison at MeerKAT's resolution makes
  most of ext's disc scatter, which reads resolution (and the point reference
  of R0) as the main per-disc cause where the frozen per-aperture rule says
  "undecided". The ext twins are isolated fragments, with no pin and no
  neighbouring discs; dd-flux-racs's TP (in place, pin held, model only
  started from RACS points) gave −0.03, −0.05, +0.11 in these three discs, the
  complement.
- **broad: the uv coverage is not the reason either.** The twins are injected
  through the real PSF, so missing short spacings act on them; Gaussians of the
  catalogued shape and flux come back at −0.33 to +0.12 (restored, 111). The
  MeerKAT data hold far less than RACS-low's fit in both discs (at 111, 35 % of
the 25″ reference in d2's and none net in d1's), in rang's DD
  loop and in WSClean's independent clean. What is left: RACS-low's broad fits
  are spurious or blended, or the emission is real and absent here (variability,
  a scale this MeerKAT subset and both RACS higher bands do not see). Only RACS
  images decide between them.
- **ext: the spectrum decides the whole-source flux, resolution the split
  between discs.** S1 lowers ε in the brightest two discs and raises the source
  reference; R1 moves flux between the second and third disc (−0.94 and +0.73
  per-aperture shares). They act in opposite directions in different discs, so
  the frozen per-aperture rule calls both undecided. The source's own α −1.18
  comes from D ≈ H (3.70, 3.54 Jy), which could be curvature or flux resolved
  out at RACS-mid and RACS-high's finer resolution; a catalogue cannot tell.
  ext's third disc rests on _8025 (131″ × 24″, no RACS-mid or RACS-high
  counterpart, "undecided" in the reference reading).
- **The baseline estimator was not the cause in ext** (excluded), but it is in
  faint (0.34) and C-ext (0.25): the residual term matters where the source is
  faint against the floor.

### Cost

Shared glacier, 2 slots under `heavy_lock.py`, walls not timings: cells 71 s,
twins IP 866 s, IZ 694 s (12 image-domain Högbom cycles on 2880², 5760² PSF).
Incidents: the first cells run stopped on a source-ID lookup (the note's
"RACS_1633-62A" is the component prefix; the source ID is found from d1's pin
component, `RACS_1633-62A_8018`, as the note defines it) and the second on a
numpy bool in JSON, both before any cell was written; one `bash -c` wrapper
under the lock ran WSL's bash and found no Python, before any computation.

### For the coordinator

- #66: the three causes are now separated per aperture class where catalogues
  can do it (frozen readings; post hoc in brackets). **faint** (compact
  25-37 mJy): spectrum null, resolution and estimator contribute, the minor
  cycle as simulated accounts for the rest [through the residual floor, not the
  model]. **broad**: not spectrum, resolution, estimator or minor cycle [nor uv
  coverage]; the RACS-low fits are not testable from catalogues; RACS images
  would decide. **ext**: spectrum and resolution undecided per disc, minor
  cycle contributes, outside the pin's disc the source is 11-29 % low
  depending on its spectrum [twins: resolution and the point reference make
  most of the per-disc scatter].
- `docs/limits.md` names the causes; the flux limit stays a limit.
- Still open: RACS-low and RACS-mid archive tiles with unit and beam (an OPAL
  account, the owner's) would decide broad and ext's spectrum against
  resolved-out flux.

## Amendments

**A1, 2026-12-05, correction after the reading.** Section 2 says no crossed cell
other than 000 had been computed before. Two had: cell 001 is dd-flux-racs's
3b and cell 010 its 2a, identical to 0 in every aperture (checked against
`results/dd-flux-racs/arms.json`). Those two cells were read before the freeze;
the other five were not.

**A2, 2026-12-05, deviations of the script from the frozen text, recorded after
the reading.**
- Section 4 names the ext source "RACS_1633-62A", which is the field prefix of
  almost every component here. The script takes the RACS-low source of d1's pin
  component `RACS_1633-62A_8018`, which is `RACS_1633-62A_6802`, as section 4's
  description ("whose core is d1's pin") defines it. Its footprint outside the
  pin's disc lies 87 % in d1 and 13 % in d2, 98 % inside the facet interiors.
- Sample C's σ_ref is the MAD rms of the residual in the 16 px ring around the
  source's footprint, not the 20-40 px annulus of a disc (a footprint has no
  centre).
- Of C's ten sources six are in d0, three in d2 and one in d3, so C-ext against
  ext (d1) is not like for like; its "A only" is weak evidence either way.
- Twins are scored without the 3σ guard (their references are 25-956 mJy,
  noise-free truths).
- d3's aperture, promised as reported in section 4, is in section 10 above.
- RACS-high is read from the run root; the archived copy in
  `results/racs-66/` is byte-identical (same SHA-256) and the script now
  points there.
