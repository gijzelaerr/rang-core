# pinpoint as the bright-source model of the facet DD solve (ESO 137-006)

Issue #15 (direction-dependent work), after [dd16-real.md](dd16-real.md)
(DD16), [dd7-cause.md](dd7-cause.md) (DD7) and [dd4-eso137.md](dd4-eso137.md)
(DD4). Branch `pinpoint-dd`. Coordinator brief 2026-12-05; the owner approved
the evaluation. Sections 1-9 are frozen 2026-12-05, before the driver that
runs them and before any arm, gate or fit on the data. Later changes are dated
amendments, committed before the reading they affect, and labelled post hoc
where they follow a reading.

## 1. Question and what is not claimed

**Hypothesis (one sentence).** On DD16's real ESO 137-006 subset at its model
M₁₂, replacing the pixel-locked model of the bright sources at and near the DD
directions' centres (the pinned catalogue delta and the CLEAN components around
it) by pinpoint's fitted parametric model (one sub-pixel position shared over
sub-bands, point or Gaussian, a log-polynomial spectrum, DFT-predicted) lowers
the residual rms near those sources after the same facet DD solve, in rang's
path and in the oracle's (QuartiCal 0.2.7 + WSClean 3.7).

**Tool.** pinpoint (`pinpoint-radio` 0.1.0, Ian Heywood, MIT,
<https://github.com/IanHeywood/pinpoint-radio>), commit
`ea38297c16ea2c8ae87731637388a0da485adcc5` (2026-11, "fit: skip fully flagged
sub-bands instead of failing"). It is not on PyPI and is **not** a rang
dependency: it is cloned at that commit into
`~/Build/tmp/20261205-pinpoint/src` (WSL on glacier) and installed into its own
venv there (Python 3.12, `uv`, public PyPI only: numpy, scipy, astropy, pyyaml,
python-casacore, numba 0.68.1, matplotlib, pytest, codex-africanus 0.4.5;
`freeze.txt` beside it). Its own suite (`pytest -rs -s`): 104 passed, none
skipped (all four `test_optional_*` files ran, including the africanus
cross-check), 30 s.

**Why this can matter here (read before freezing, from the model and the
catalogue only).** In M₁₂ each DD direction's centre holds the RACS component
as one delta at the nearest pixel at the catalogue's apparent flux (pins kept,
DD16 section 2), and the ±2 px box around it is never searched. The catalogue
positions are 0.4-0.6 px (1.2-1.8″) off those pixels. On the subset's longest
baselines (7.68 km, 26,700 λ at 1043 MHz) a 0.5 px shift is a 1.2 rad phase.
d1's pin delta (0.965 Jy) is surrounded in M₁₂ by 87 CLEAN components within
6 px of both signs (−0.40 to +0.18 Jy; net over the 13 × 13 box 0.556 Jy); d2's
and d3's pins hold 0.098 and 0.083 Jy with little around them.

**Not claimed.**
- No novelty for rang: pinpoint is Heywood's method, and the solve is the one
  DD16 measured. A gain would be the parametric model's, read on rang's and the
  oracle's paths; rang would adopt it, not have invented it.
- Not the self-calibration loop: one fixed model point (M₁₂), one solve per arm.
- Not DD7's "off-axis model incompleteness" as such. DD7's finding concerns
  flux missing from the model (5.25 Jy outside d0 in the deep model); pinpoint
  adds no new sources, it re-models the bright ones already in the model.
- d1 is not a compact source: its pin is one knot of an extended radio galaxy
  (RACS components 8019, 8018, 8021, 8020, 8017, 8023, 8022, 8025, 8029, from
  −21 to +169 px from the pin). pinpoint's parametric model fits compact
  components; d2 (isolated, 0.098 Jy) is the clean test of the hypothesis and
  d1 tests how far it carries. d3 (B_nom 0.361) stays "uncalibrated" (DD16).
- One field, one 64-channel subset (1029.98-1056.32 MHz), one hour, L band.
- Already read before freezing (so this test is not blind): every DD16 number
  (its section 10), the smearing factors of section 4 (from UVW, EXPOSURE and
  channel widths only), the M₁₂ model values within 6 px of the pins and of the
  three d1 neighbours (sums 0.90, 0.47, 0.29 Jy for 8021, 8020, 8019), and the
  104 pinpoint tests. No residual, image or visibility of the data has been
  read for this note.

## 2. Data and inputs (read only; copies in this run root)

- DD16's data and geometry unchanged: DD7's `D:/rang/outputs/dd7-20261125/real/sub.ms`
  (823,500 rows, 61 antennas, 64 channels of 0.418 MHz, 450 × 8 s, DATA
  corrected by the publisher's DI gains), DD7's 145 bad baselines flagged, the
  d0-d3 centres, Voronoi facets, pins and the 2880 × 2880 × 3″ grid.
- DD16's held-out baselines H (168 pairs, seed 1601) are flagged in every solve,
  in every scored image **and in the images pinpoint fits**; m5 (section 6) is
  read on them only.
- Model point: M₁₂ = DD16's `loop/R-K12/cycle-11/next_model.npy` (SHA-256
  recorded in `reuse.json`).
- Oracle inputs reused from DD16 (read only): QuartiCal's M₁₂ gains
  `points/M12/O/qc-gains.npz` and its `qc.json`; DD16's `points/M12/R` and
  `points/M12/O` residuals for gates GC and GR.
- Catalogue: DD4's `research/results/dd4-eso137/catalogue-selection.json`.
- Run root `D:/rang/outputs/20261205-pinpoint-dd/` (Windows, glacier); WSL
  scratch `~/rang-scratch/20261205-pinpoint-dd` (ext4); MS copies are made
  there, never in DD7's or DD16's roots. pinpoint writes only into those copies.

## 3. The pinpoint model (every free choice fixed here)

**Regions (from the catalogue geometry, not from any image).** One DS9 circle
of radius 6 px (18″) about the catalogue position of each of:
- each DD direction's pin component: d1 RACS_1633-62A_8018 (0.965 Jy apparent),
  d2 _8326 (0.098), d3 _7234 (0.083);
- every other catalogue component with S_app ≥ 0.10 Jy within 40 px (the
  annulus's outer edge) of a pin: _8021 (0.603, 13.6 px from d1's pin), _8019
  (0.238, 21.5 px), _8020 (0.928, 35.3 px).

Six regions; the closest pair is 13.6 px apart, so none overlap. The radius
covers d1's ring of CLEAN components about its pin (to 6 px). No exclusion
regions. Each region's tag sets `col=MODEL_D<f>` (its facet) and
`name=<RACS id>`.

**Images fitted.** pinpoint's documented workflow: sub-band images of the DI
data. GeMClean (this branch's build) on DATA of the run root's MS copy with the
145 + H baselines flagged: `-size 2880 2880 -scale 3asec -weight briggs 0
-channels-out 4 -join-channels -fit-spectral-pol 2 -niter 1000000 -mgain 0.8
-auto-threshold 1 -auto-mask 4 -multiscale -nmiter 20 -j 8`, name `fit`. Four
sub-bands of 16 channels. Before any fit, a set-up check: pinpoint's loader
reads `fit-000N-image.fits` (FREQ axis, BMAJ/BMIN/BPA, noise from the
`-residual`); a failure is fixed as a dated set-up amendment.

**Fit.** `pinpoint fit --images fit --regions <file> --spectral logpol
--nterms 2` (flux and spectral index; the band is 2.5 % wide, so no curvature
and no AIC choice), background on (the default), `--per-band-positions`.
Component type per region, frozen rule: fit with tag `gauss`; keep `gauss` if
its fitted FWHM major axis is at least 3 × its 1σ error and at least 0.25 × the
mean restoring beam's major axis, else refit the region as `point`. The chosen
types are recorded before any arm runs.

**Rest-of-field model.** M₁₂ with every pixel inside the six regions set to 0
(pinpoint's region mask, `pinpoint mask` on M₁₂ written as FITS with DD7's
header); the flux removed per region is recorded. This masked image is the
facet model everywhere else, unchanged.

**Predict.** `pinpoint predict` (DFT, numba backend) of the fitted model into
`MODEL_D1`-`MODEL_D3` of the run root's WSL copy, **with both smearing factors
off** (`--no-freq-smearing --no-time-smearing`), because M₁₂'s pixel model,
rang's predict and WSClean's carry none (section 4 gives the size of what is
left out). For rang's arms the columns are exported as arrays (XX; XX = YY
checked) and added to `dd4.facet_models` of the masked M₁₂, facet by facet.

## 4. Smearing, and why fit-uv does not run as a deciding arm

pinpoint's own rule (README, VALIDATION.md 3b): run `fit-uv` when the
long-baseline smearing factors are well below about 0.9. Measured before
freezing with pinpoint's DFT (1 Jy point, smearing on over off, 60,000 random
cross-correlation rows of `sub.ms`, EXPOSURE 8.00 s, channel 0.418 MHz):

| source | ρ (deg) | median | median, longest 1/8 | 1st percentile | min |
| --- | --- | --- | --- | --- | --- |
| 8018 (d1 pin) | 0.248 | 0.99994 | 0.9989 | 0.9979 | 0.9957 |
| 8021, 8019, 8020 | 0.244-0.258 | 0.9999 | 0.9988-0.9990 | 0.9975-0.9980 | 0.9951-0.9960 |
| 8326 (d2 pin) | 0.383 | 0.99982 | 0.9964 | 0.9928 | 0.9856 |
| 7234 (d3 pin) | 0.826 | 0.99942 | 0.9874 | 0.9752 | 0.9437 |

The sources are not smeared by that rule, so arm (c) (fit-uv) is **not run**.

## 5. Gates (blocking unless marked; before any arm is read)

**K: conventions (task step 1). A failure stops the study before any arm.**
- **K1 (suite):** pinpoint's tests pass with nothing skipped (met before
  freezing: 104 passed).
- **K2 (predictors):** on 2,000 evenly spaced rows × 64 channels of `sub.ms`
  (cross-correlations), pinpoint's `predict_stokes_i` (sign +1, no smearing)
  against rang's own DFT `rang.core.predict_components`, for six fixed test
  components: points at the three pins' catalogue positions (off-grid), a 1 Jy
  point with α = −0.7 at d2's pin, and Gaussians (FWHM 20″ × 8″ at PA 30° and
  120°) at d1's pin (pinpoint's base-10 log-polynomial converted to rang's
  natural-log terms): max |Δ| / peak ≤ 1e-6. And against the loop's predict
  `dd4.facet_models` (wgridder, `flip_v`, `flip_w`) of one-pixel models at
  each pin pixel, with pinpoint fed those pixel centres' RA/Dec (the grid's SIN
  WCS from DD7's header): max |Δ| / peak ≤ 1e-4 (wgridder ε = 1e-6 plus the
  float32 model). A mirrored source (Δ about 2 × peak) or one flipped axis is a
  convention disagreement.
- **K3 (round trip through GeMClean, VALIDATION.md step 2):** fit1 = section 3's
  fit; `pinpoint predict` of fit1 (smearing off) into `PINPOINT_TEST` of a run
  root copy; GeMClean of that column with section 3's settings except
  `-niter 1000 -auto-threshold 1` and no `-auto-mask`, name `rt`; fit2 =
  `pinpoint fit` of `rt` with fit1's regions and types; `pinpoint compare`.
  Expected (pinpoint's own bar): every offset < 0.01 px in each axis, every
  flux ratio within 1e-3, every Gaussian PA within 1°. **Stop** (convention
  disagreement) if any position is mirrored about the phase centre or about one
  axis (offset > 0.5 px) or any flux ratio is off by more than 5 %. A miss
  between pinpoint's bar and those stop bounds is recorded as a precision miss
  and does not stop the study.

**GC (rang's arm C reproduces DD16's R):** C's rms_f (section 6) within 0.5 %
of DD16's R at M₁₂ in d1-d3.

**GR (the oracle's residual route):** O-C (section 5b below) against DD16's O
residual at M₁₂: in each of d1-d3's annuli the rms of the difference
≤ 0.02 × DD16 O's rms there.

**GF (flags):** the WSL copies' FLAG equal rang's in-memory flags (145 + H and
the received flags) cell for cell (DD16's G2 rule, two- and four-correlation
copies).

A failed gate stops the study before any arm is read; a dated amendment comes
before a rerun.

### 5b. Arms (all at M₁₂, DD16's arm R settings unless stated)

One solve per arm: rang's `solve_dd` Gauss-Seidel, `diag_complex`, 4 × 8 s, one
frequency interval, cap 500, stop 1e-7, fraction 0.99, nothing pinned, d0 free,
`low_beam="report"`, the 145 + H baselines flagged, plus DD16's one-longer
solve for per-direction convergence. Scored gains through rule Q's final form
(`dd_facets.pinned_image_gains`, cycle ≥ 2); rang's flat-gain facet residual
image (`dd10.residual_image`).

| Arm | Facet models | Path | Role |
| --- | --- | --- | --- |
| **C** | M₁₂ (`dd4.facet_models`) | rang | (a) the current model; DD16's R rerun |
| **P** | masked M₁₂ + pinpoint fit (section 3) | rang | (b) the hypothesis |
| **O-C** | M₁₂: WSClean 3.7 per-facet predicts in MODEL_D0-3 | QuartiCal gains reused from DD16; residual route below | the oracle, current model |
| **O-P** | masked M₁₂ by WSClean per facet, plus `pinpoint predict --mode add` into MODEL_D1-3 | QuartiCal 0.2.7 (DD16's `step16_qc.sh` settings, single-threaded, cap 500); residual route below | the oracle with pinpoint's model |
| Ps (reported) | as P with every fitted component moved to its nearest pixel centre | rang | pinpoint's control (VALIDATION.md 4): position precision |
| Pk (reported) | as P with each pin region's fitted flux scaled, at 1043.15 MHz, to the catalogue's S_app | rang | the owner's "pins kept" flux convention |

**The oracle's residual route (O-C and O-P alike).** WSClean's
`-apply-facet-solutions` predict cannot carry a parametric term, so the
residual is formed on the two-correlation WSL copy as DATA −
Σ_f g_p,f MODEL_D_f g_q,f^* with the oracle's clipped gains (rule Q's final
form, per hand), written as (XX, 0, 0, YY) into CORRECTED_DATA of the matched
four-correlation copy (DD4 A5), and imaged by WSClean 3.7 with
`-facet-regions -apply-facet-solutions <h5> amplitude000,phase000
-feather-size 0 -weight natural -niter 0` (DD16's `step16_image.sh` grid). GR
checks this route against DD16's O.

## 6. Measures (frozen; DD16 section 6's code)

Per arm, on its residual image:
- **m1, near-source rms:** rms_f = 1.4826 × MAD in the 5-40 px annulus about
  facet f's pin, facet-interior pixels (`dd16.offaxis_rms`), f = d1, d2, d3.
  The annulus holds the fitted neighbours of d1.
- **m2:** field rms and dynamic range (`dd16.field`; model peak from M₁₂),
  reported.
- **m3, flux:** DD16's restored-aperture ε per facet against the catalogue
  (`dd16.aperture_flux`, Ω from DD16's G0), with the arm's model image: for the
  pinpoint arms the masked M₁₂ plus each component's flux at 1043.15 MHz at its
  nearest pixel (aperture sums only). Reported, with |ε_f(P) − ε_f(O-P)|.
- **m5, held-out:** DD16's `heldout_score` on H with each arm's own facet
  models and clipped gains, as P / C (and O-P / O-C).
- **Convergence (reported):** rang's global and per-direction converged
  fractions and iterations; QuartiCal's `conv_perc`.
- **pinpoint's own records:** fitted positions and errors, offsets from the
  catalogue and from the pin pixel, fluxes, α, types, χ²_red, per-band
  positions, flux removed by the mask.

## 7. Readings and decision rule (frozen; the first matching row is the outcome)

DD16's pair reading of A against B on ρ_f = rms_f(A) / rms_f(B), f = d1, d2:
"parity" if both ρ ∈ [0.95, 1.05]; "better" if both ≤ 1.05 and one ≤ 0.95;
"worse" if both ≥ 0.95 and one ≥ 1.05; "mixed" otherwise (tolerance 5 %, DD16
section 7). The held-out guard: m5(P) / m5(C) ≤ 1.01.

| Outcome | Condition |
| --- | --- |
| **Setup / stop** | a K gate fails (conventions disagree), or GC, GR or GF fails, or a tool refuses an input |
| **Gain** | P against C "better", O-P against O-C "better", and the held-out guard met |
| **Rang only** | P against C "better" and O-P against O-C not "better": no claim |
| **Mixed (held-out)** | P against C "better", O-P against O-C "better", held-out guard missed: no claim |
| **Null** | P against C "parity" |
| **Worse** | P against C "worse" |
| **Mixed** | anything else |

Reported beside the outcome, deciding nothing: P against O-P (rang's path at
oracle level with pinpoint's model, DD16's pair rule); per-facet ρ including
d3 (labelled "uncalibrated"); P against Ps ("position precision matters" if
Ps against P reads "worse"); Pk against P (the pins-kept convention); m3 and
convergence. A Gain says nothing about the facet flux scale, which stays as
DD16 and [dd-flux-racs.md](dd-flux-racs.md) left it.

## 8. Dev and held-out

The data allow no second field or time range that DD16 has not read, and the
annulus rms needs the whole hour (a half-hour split would change its noise by
√2 and DD16's tolerance with it). So no choice is tuned on a DD outcome: every
pinpoint choice (regions, radius, sub-bands, `nterms`, the type rule, imaging
settings) is fixed in section 3 from the catalogue and the image-plane fit
alone, before any arm runs, and the arms are read once. Out of sample: the
held-out baselines H, excluded from the fitted images and from every solve;
m5 is read on them and enters the decision as the guard.

## 9. Stages, host, cost and stop rules

1. Freeze this note (with its README line); commit the driver after it.
2. K2 (in memory, no MS writes).
3. WSL copies on ext4 with the 145 + H flags; GF. A Windows copy on D: for
   GeMClean (`img.ms`, the same flags).
4. GeMClean `fit`; pinpoint fit (types by the rule); K3 (`PINPOINT_TEST` in
   `img.ms`, GeMClean `rt`, refit, compare). Stop on a convention failure.
5. Masked model; pinpoint predicts into the WSL copy (P, Ps, Pk columns);
   arrays exported.
6. Arm C, GC; arms P, Ps, Pk.
7. O-C (WSClean predicts of M₁₂, DD16's gains, the route), GR; O-P (WSClean
   predicts of the masked model, pinpoint add, QuartiCal, the route).
8. Score; read the table; write section 10.

- Host: glacier, which alone has the DD16 oracle (QuartiCal 0.2.7 venv and the
  WSClean 3.7 image in WSL); nash's lock was full (44 of 44 slots, a 96-minute
  queue) and has no QuartiCal. Every step under the main checkout's
  `tools/heavy_lock.py`: rang arms 8 slots, 18 GB, `RAYON_NUM_THREADS=8`;
  GeMClean 8 slots, 16 GB (`-j 8`); QuartiCal 2 slots, 9 GB (one core); WSClean
  6 slots, 8 GB; pinpoint 4 slots, 8 GB (`NUMBA_NUM_THREADS=4`). New files on D:
  under 30 GB.
- Solve budget: rang 4 arms (+ their one-longer solves); QuartiCal 1 (O-P),
  one spare. No other seed, interval, cap, region rule or arm is run, except as
  a labelled post hoc amendment.
- Cost reported (walls, lock waits excluded): pinpoint fit, predict (read,
  compute, write), GeMClean, rang arms, QuartiCal, WSClean. No speed claim.
- At the end the WSL copies and `img.ms` are deleted; models, gains, residuals,
  pinpoint YAMLs and records stay in the run root; a compact archive goes to
  `research/results/pinpoint-dd/`.

**If it helps (not done here).** The route into rang would be a port of
pinpoint's DFT predict (point and Gaussian, log-polynomial spectra, optional
smearing) into the Rust core with attribution under MIT, beside
`core.predict_components`, which already has the same formula except smearing;
no port is made in this study.

## 10. Measured result

Written 2026-12-06 from stage 3 (glacier, 2026-12-05 18:30-22:04), after
A1-A3. Receipts: `results/pinpoint-dd/` (`score.json`, the gate files, the
K3a comparisons, every arm's `info.json` under `arms/`, the model YAMLs and
records under `model/`, the stage scripts and logs under `logs/`, `times.log`,
pinpoint's `pinpoint-freeze.txt`). Every step returned rc 0 except the frozen
K3 stage (`logs/stage2.out`: rc 1 on K3's stop clause); stage 3: K3a, model,
O-C, arms C, P, Pc, Pcs, Ps, Pk, O-P and score all rc 0; O-Pc not run (Pc
against C did not read "better", A3).

### 10.1 Outcome

**Frozen outcome (sections 5-7 as frozen at cdc18ecf): Setup / stop.** K3 as
frozen fired its stop clause (largest offset 8.83 px, flux ratio off by up to
5.57; `K3-first.json`, `K3-rows.json`). By the frozen rule no arm should be
read. `score.json` records `gates_pass: false` and `outcome: "Setup / stop"`.

**Under A3 (post hoc).** A3 replaced K3 by K3a after the K3 failure and before
any arm. Read with K3a in K3's place:

- Gates: K2 pass (A1, A2). K3a: no stop, pinpoint's bar **not met** (a
  precision miss by section 5's wording): all offsets ≤ 0.0084 px, but 7234's
  flux ratio 0.980 (2.0 %, bar 1e-3) and its PA −1.23° (bar 1°); 8019's minor
  axis ratio 1.087. The other five sources: flux ratios 0.994-1.001, |ΔPA|
  ≤ 0.07°. GC pass (arm C equals DD16's R to rel. dev. 0.0 in d1-d3). GR pass
  (rms of O-C minus DD16's O over DD16 O's rms 0.0011, 0.0016, 0.0009 against
  the 0.02 bound). GF pass.
- **Section 7's table, first matching row: Worse (post hoc, A3).** P against
  C: ρ_d1 = 11.28, ρ_d2 = 3.04 ("worse"). The oracle agrees: O-P against O-C
  11.18, 3.01 ("worse"). Held-out m5(P)/m5(C) = 2.001, m5(O-P)/m5(O-C) =
  2.004 (guard missed on both paths).
- P against O-P (reported): 1.004, 1.004 "parity"; C against O-C: 0.995,
  0.995 "parity". rang's path tracks the oracle with both models.

### 10.2 Arms (rms in mJy/beam, annulus 5-40 px; d3 "uncalibrated")

| Arm | rms d1 | rms d2 | rms d3 | field rms | DR | m5 held-out | m5 / C | rang converged (global) | per direction d0-d3 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| C | 1.594 | 0.517 | 0.472 | 0.282 | 4,450 | 0.1744 | 1 | 0.974 | 0.997, 0.978, 0.967, 0.956 |
| P | 17.98 | 1.572 | 0.795 | 0.444 | 2,825 | 0.3490 | 2.001 | 0.743 | 0.818, 0.746, 0.726, 0.684 |
| Pc (A2) | 1.587 | 0.698 | 0.446 | 0.276 | 4,544 | 0.1759 | 1.008 | 0.937 | 0.985, 0.942, 0.916, 0.906 |
| Pcs (A3) | 1.583 | 0.634 | 0.502 | 0.279 | 4,500 | 0.1757 | 1.007 | 0.946 | 0.985, 0.948, 0.932, 0.921 |
| Ps | 18.30 | 1.560 | 0.851 | 0.445 | 2,817 | 0.3477 | 1.993 | 0.727 | 0.827, 0.721, 0.696, 0.664 |
| Pk | 16.68 | 1.521 | 2.200 | 0.479 | 2,618 | 0.3850 | 2.207 | 0.297 | 0.443, 0.286, 0.253, 0.209 |
| O-C | 1.602 | 0.520 | 0.472 | 0.282 | 4,451 | 0.1745 | (O) 1 | QuartiCal 0.981 (DD16's gains) | |
| O-P | 17.90 | 1.566 | 0.823 | 0.444 | 2,828 | 0.3497 | (O) 2.004 | QuartiCal 0.824 | |

Every rang solve and both QuartiCal solves stopped at the 500-iteration cap.
Flagged solution cells per direction (d0-d3): C 113, 113, 113, 118; P 113,
113, 120, 130; Pk 113, 113, 138, 201.

Reported pair readings (DD16's rule on d1, d2; d3 in brackets, deciding
nothing):
- **Pc against C: "worse"** (0.996, 1.349; d3 0.944). The case pinpoint is
  made for (d2, an isolated 0.098 Jy point) did not lower the residual: d2's
  annulus rms rose by 35 %. O-Pc was therefore not run, as pre-committed, and
  Pc supports no statement beyond this reading.
- **Pcs against Pc: "better"** (0.998, 0.909; d3 1.126): the same two
  components snapped to the pixel centre gave a lower d2 rms than at their
  fitted sub-pixel positions. Pcs against C (derived after scoring, not a
  pre-registered pair): 0.993, 1.226, "worse".
- **Ps against P: "parity"** (1.018, 0.992; d3 1.070): position precision
  does not show through P's d1 model.
- **Pk against P: "better" by the pair rule** (0.928, 0.968), but its d3 rms
  is 2.77 × P's, global convergence 0.297, held-out 0.385 (P 0.349) and 201
  d3 cells flagged: not a better arm. Pk against C: 10.46, 2.94, "worse".
- m3, flux (restored-aperture ε against the catalogue, d1-d3): C 0.040,
  −0.324, −0.006; P 1.069, −0.446, 0.890; O-P 1.069, −0.444, 0.779;
  |ε(P) − ε(O-P)| = 0.0002, 0.0017, 0.111.

### 10.3 Model records

- Flux the mask removed and pinpoint added, per facet (`model/net-flux.json`):
  d1 removed 2.388 Jy (four regions, 246 pixels), added 5.488 Jy; d2 removed
  0.1030 Jy (4 pixels), added 0.0983 Jy; d3 removed 0.0958 Jy (9 pixels),
  added 0.0812 Jy. P's d1 thus carries about 3.1 Jy more than M₁₂ in that
  facet, as A3 foresaw (18″ circles on an extended source whose fitted
  Gaussians are 55-114″).
- Sub-pixel offsets of the fitted components from the pixel centre
  (`model/variants.json`): 8326 (+0.33, +0.13) px, 7234 (−0.48, +0.37) px.
  Pins-kept scales (Pk): 8326 0.999, 8018 0.533, 7234 1.017.
- Types (`types.json`): 8326 point; 8018, 8019, 8020, 8021, 7234 Gaussian.

### 10.4 Deviations recorded at scoring (2026-12-06)

- **K3a's GeMClean runs did not reach their threshold.** A3 says each source
  is imaged "cleaned to its threshold". All six `rt` runs stopped on the
  component cap ("stop Components", 1,000,000 components, 7-11 major cycles;
  `k3a/rt*-tail.txt`, `rt*-report.json`). For five sources the remaining
  residual peak is 3e-7-2.2e-5 Jy (Q/Q0 1.0e-7-1.9e-5), far below anything
  that moves a fit. For 7234 it is 0.0152 Jy on a 0.081 Jy source (Q/Q0
  19.0): that run was not converged, and 7234 is the source whose flux and PA
  missed pinpoint's bar. K3a's stop decision (offsets ≤ 0.0084 px, flux within
  5 %) does not change; its precision miss on 7234 may be the imaging and not
  the round trip.
  *Note, 2026-12-26 (post hoc; the verdict above is unchanged).* rt5 (source
  7234) did not merely stop short: its Q rose from 1.6e-7 after cycle 4 to
  3.9e-6 and then 0.037 in cycles 5 and 6, all of it on point components
  (`rt5-report.json`; the signed model flux stays 0.0833 Jy, and the
  7.92 Jy in cycle 6 is the sum of absolute picks). 7234's flux and PA miss
  may therefore come from this divergence rather than from the round trip.
  A stand-in on main (issue #681, measured on synthetic data) shows the
  shifted-beam mechanism of #678 at this field size. The run itself cannot
  be repeated (img.ms was deleted, see below), so its cause is not
  established.
- **Run root reduced beyond section 9.** Section 9 keeps models, gains and
  residuals in the run root. On the coordinator's instruction (D: nearly
  full) the run root was reduced to `logs/` and `score.json` after the
  archive was made, and the WSL copies, `img.ms` and pinpoint's venv were
  deleted. The arms cannot be re-scored without rerunning them; the scored
  numbers and each arm's records are in the archive.

### 10.5 Cost (glacier, lock waits excluded; `times.log`, arm records)

pinpoint fit 17.4 s; pinpoint predict 2.7-4.9 s per variant (rang arms) and
9.5 s (O-P, `--mode add`, 2,470,500 rows); GeMClean `fit` 251 s, `rt` 68 s;
K3a 5,376 s (six GeMClean runs 165-1,756 s, each to the component cap); rang
arms 984-1,357 s each (solve 463-609 s, one-longer solve 453-656 s, image
32-56 s); WSClean predicts 54 s (O-C) and 71 s (O-P); QuartiCal O-P 1,660 s,
peak RSS 8.4 GB, run concurrently with arms C and P. No speed claim.

### 10.6 Reading

Measured: with pinpoint's fitted model in place of the pixel model, the facet
DD solve's near-source residual got worse in d1 (11×) and d2 (3×) in rang's
path and in the oracle's, and the held-out residual doubled. The compact-only
arm (Pc), which avoids the d1 region problem, also read worse in d2 (+35 %),
and the pixel-snapped control (Pcs) was better than Pc. Interpretation, not
measured: P's d1 result is dominated by the region rule (double-counted flux),
as A3 said; why the compact d2 fit raises the d2 annulus rms was not
investigated here. Nothing is adopted; no port of pinpoint's predict is
proposed on this result.

## Amendments

**A1, 2026-12-05, set-up fix of gate K2's harness, before any fit, image or
arm.** The first K2 run (`results/pinpoint-dd/K2-first.json`) failed its DFT
bound: pinpoint against `core.predict_components` differed by 8.6-8.7e-4 of the
peak for the points (7.7e-5 and 1.9e-4 for the Gaussians), while every
mirrored comparison gave 2.0 (so no sign flip) and the grid comparison, where
both predictors get the position from one WCS, agreed to 2.5e-10-9.9e-9. The
harness fed the two predictors different positions: rang got DD4's stored
catalogue (l, m), pinpoint the catalogue's RA/Dec, which the selection file
rounds to 1e-6 deg (up to 3.6 mas), about a 1e-3 rad phase on the longest
baselines. K2 now gives both predictors the (l, m) of pinpoint's
`radec_to_lmn` of the same RA/Dec, and records the stored-minus-recomputed
offsets in mas. Bounds, cases and rows are unchanged. Also corrected: section
5 gives the wgridder ε as 1e-6; the loop's `dd4.EPS` is 1e-7 (the 1e-4 bound
is unchanged). GF passed (FLAG equal on both copies, 49.8 % of the
two-correlation cells flagged, as DD16's G2).

**A2, 2026-12-05, post hoc to the image-plane fit, before any arm or oracle
step: one reported arm added; nothing frozen changes.** The section 3 fit
(`results/pinpoint-dd/fit.json`; GeMClean `fit`, 251 s, restoring beams
11.3″ × 6.1-6.3″, sub-band noise 149-176 µJy) chose `point` for d2's pin
(8326: 0.0983 Jy at 1043.15 MHz, α −1.16, position error 0.02″) and `gauss`
for the five others. The three d1 regions on the extended source fitted
Gaussians far larger than their 18″ circles: 8018 88.6″ × 11.0″ (1.81 Jy),
8021 54.5″ × 17.4″ (1.48 Jy), 8020 114″ × 23.6″ (1.95 Jy), with χ²_red 120-620
and α +0.99, +0.64, −2.75; 8019 8.4″ × 0.6″ (0.25 Jy, χ²_red 7,055); d3's pin
7234 7.2″ × 2.0″ (0.081 Jy). By section 3 these d1 models also overlap the
CLEAN components that M₁₂ keeps outside the circles, so arm P will carry
d1's flux twice in places. The frozen arms and rule run as they are. Added,
as a **reported arm that decides nothing**: **Pc**, the compact pin sources
only: M₁₂ with only d2's and d3's circles masked, plus pinpoint's fits of 8326
and 7234; d1 as in C. It reads the hypothesis on the case pinpoint is made
for (Pc against C, DD16's pair rule, with d2 the facet that carries it).
K2 passed after A1: pinpoint against `core.predict_components` at most
6.6e-12 of the peak, against the loop's wgridder at most 9.9e-9 (mirrored
2.0 everywhere). The stored catalogue (l, m) differ from pinpoint's
recomputation by a constant 0.44 and 0.96 mas in every direction (a
phase-centre difference of about 1 mas, not the rounding A1 supposed).

**A3, 2026-12-05, post hoc (after K3 failed as frozen; before any arm).**
K3 as frozen (`results/pinpoint-dd/K3-first.json`) fired its stop clause:
largest offset 8.8 px, flux ratio up to 6.6. Diagnosis, from the rows: the
two compact sources round-trip as pinpoint expects in position and PA (8326
−0.34 / +0.25 mas, i.e. 1e-4 px; 7234 −7.0 / −4.2 mas, 2e-3 px, ΔPA −0.68°),
with flux ratios 1.0039 and 1.0051 (a precision miss against 1e-3, inside the
5 % stop bound). The failing rows are d1's extended Gaussians (55-114″ in
18″ circles): `pinpoint compare` pairs by nearest component, and it paired
8020 with 8018 and 8018 with 8021, so those rows compare different sources;
GeMClean `rt` stopped on `-niter 1000` ("stop Components"), not on its
threshold, so 55-114″ Gaussians were under-cleaned. A sign flip would move
d1's sources by about 1,785″ (2ρ) and a one-axis flip by about 200″ or
1,774″; the largest row is 26″. With K2 (sign, axes and units to 1e-8 against
the loop's own predict), this is an ill-posed refit, **not a convention
disagreement**, so the study is not stopped for conventions. It is not
continued under the frozen K3 either: K3 is rerun as **K3a**, which can fail:
each source predicted alone into its own test column (`PPT_i`, smearing off),
imaged alone by GeMClean with section 3's settings cleaned to its threshold
(`-niter 1000000 -auto-threshold 1`, no auto-mask), refitted in a circle of
radius max(18″, its fitted FWHM major axis) with its recorded type, compared by
name, with section 5's bounds and stop rule unchanged. A K3a stop ends the
study before any arm.

Also fixed and added before any arm (no reading changes):
- `model()`'s check compared the float32 masked FITS against M₁₂ in float64;
  it now compares against M₁₂ rounded to float32 (the masked model used is M₁₂
  itself, float64, outside the regions).
- The fitted images' grid equals DD7's header (CRPIX 1441, CRVAL, CDELT), so
  Ps and Pcs snap to the loop's grid.
- Per facet the flux the mask removes and the flux pinpoint adds are recorded
  (`model/net-flux.json`) before any arm.
- What the d1 reading of the frozen P means: with 18″ circles on an extended
  source, P's d1 tests the region rule as much as pinpoint; its d1 fits total
  about 5.5 Jy against 2.8 Jy catalogued in those components, on top of the
  CLEAN components M₁₂ keeps outside the circles. Ps and Pk carry d1 the same
  way.
- Reported arm **Pcs**: Pc with its two components snapped to the nearest
  pixel centre (Pc's position control).
- **Oracle repeat for Pc, pre-committed:** the spare QuartiCal solve
  (section 9) runs **O-Pc** (masked-c model by WSClean plus pinpoint's 8326
  and 7234 added, QuartiCal, the residual route) **only if Pc against C reads
  "better"**. Without O-Pc a Pc result supports no statement; with it, Pc is
  read like section 7's Gain row (Pc against C and O-Pc against O-C both
  "better", m5(Pc)/m5(C) ≤ 1.01), still as a reported, post hoc reading.
