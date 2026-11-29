# DD16: the facet DD solve on a real field, against QuartiCal and WSClean

Issue #15, v0.6.0's done-when: "direction-dependent calibration measured
against its oracle on a real field". Follows [dd15-beam-gate.md](dd15-beam-gate.md)
section 12 (the owner's convention decision) and the DD loop of
[dd11-start.md](dd11-start.md), [dd12-msclean.md](dd12-msclean.md) and
[dd13-absorb.md](dd13-absorb.md). Branch `dd16-real`. Coordinator brief
2026-11-29. Sections 1-9 are frozen 2026-11-29, before the driver that runs
them and before any DD16 measurement or real-data read. Later changes are
dated amendments, committed before the reading they affect, and labelled
post hoc where they follow a reading.

Status: **measured 2026-11-29. Outcome by the frozen table: "at oracle
level".** At M₁₂ the oracle converged (QuartiCal `conv_perc` 0.981, O2000
not called). RW against O reads parity (ρ 0.994, 0.997 in d1, d2), and so
do R against O and R against RW. DD against DI: "DD helps", q = 0.26. Flux
against the catalogue: d1 "agrees" (ε +0.040, a sum over apertures that
scatter from −38 % to +22 %); d2 differs (ε −0.324) in every arm, DI and the
oracle included. No flux-scale claim is made in either facet. d3 (B_nom
0.361) is reported as uncalibrated.

## 1. Question and what is not claimed

**Question.** On the real ESO 137-006 subset, with the convention fixed by
the owner (beam in the model, pins kept, facets below half power labelled
uncalibrated), how does rang's facet DD calibration (its solve plus its facet
imaging) compare with the state-of-the-art path, QuartiCal 0.2.7's
direction-dependent `diag_complex` solve plus WSClean 3.7's facet predict and
facet imaging with `-apply-facet-solutions`, on the same sky model, data and
flags; and does it beat direction-independent calibration?

**Not claimed.** No novelty. QuartiCal's DD solve is the algorithm rang's
kernel ports (DD1); rang's scored solver differs only by the Gauss-Seidel
direction update (DD10). The comparison is at a fixed sky model, so it
measures calibration and imaging, not the self-calibration loop or the
deconvolver. One field, one 64-channel subset, one hour, L band. DDFacet and
killMS are not installed on this host and are not used
([ddfacet-feasibility.md](ddfacet-feasibility.md)).

**Not blind.** Already read on this subset: DD11's R-Q6 (pinned rule Q, 6
cycles) converged fractions 0.999, 0.988, 0.970, 0.961 and residual σ in
d1-d3 0.31 mJy (9.7 × thermal); DD13's R-QP12 (pins released) 0.937 and
0.29 mJy; d1's pin box flux in RM, R-Q6's and R-QP12's models; DD4c's
QuartiCal `phase` DD solve did not converge on this field at cap 500. No
residual has been read against a catalogue or against WSClean on this
subset with the DD10+ loop settings.

## 2. The convention (implemented before this note)

`python/rang/dd_facets.py` (tests `tests/test_dd_facets.py`), the owner's
decision as library code; `solve_dd` is unchanged:
- **Beam in the model:** facet models hold apparent fluxes
  (S_1043 × B_nom, DD4 section 3); the image gains carry no beam factor.
  `mauch_power_beam` gives B_nom 0.918, 0.813, 0.361 at d1-d3 (checked
  against DD4's catalogue selection to 1e-12).
- **Pins kept:** the image gains are rule Q (unit amplitude with the solved
  phase in cycles 0-1, the solved gains after, untrusted cells, flagged or
  amplitude outside [1/3, 3], set to 1), equal bitwise to DD13's `Q` rule;
  the pin boxes are never searched.
- **Low-beam facets** (B_nom < 0.5; here d3): `LowBeamPlan(policy="report")`
  (default) keeps d3 a DD direction and labels its flux "uncalibrated";
  `policy="exclude"` merges d3's model into d0, so d3's visibilities take
  d0's gains. "report" is the default because DD9 measured that merging d3
  (into d1, on O) costs d2 37 %.

## 3. Data and inputs (read only)

- **Data:** DD7's real subset `D:/rang/outputs/dd7-20261125/real/sub.ms`
  (ESO 137-006 pilot `cal2.ms` of [gemclean-heldout.md](gemclean-heldout.md),
  channels 96-159, 1029.98-1056.32 MHz, 823,500 rows, 61 antennas, 450 × 8 s;
  DATA already corrected by the publisher's DI gains; DD4 section 2), with
  DD7's 145 bad baselines flagged (setup gate 65,250 rows, `dd10.base_ctx`).
- **Geometry:** DD7's d0-d3 centres, Voronoi facets, pins and 2880 × 2880 ×
  3″ grid (DD4 section 4).
- **PSFs:** the loop's real PSF rebuilt with `dd10.psf` (145 baselines
  flagged), its peak equal to DD13's `psf-real.json` to 1e-9 relative (gate
  G0); and a second PSF with the 145 and H flagged, used only for Ω (m3).
- **Catalogue:** RACS-low/mid interpolated apparent fluxes, DD4's
  `research/results/dd4-eso137/catalogue-selection.json`.
- **Models:** M₆ = DD11's R-Q6 `cycle-5/next_model.npy`; M₁₂ = this note's
  loop R-K12's `cycle-11/next_model.npy` (section 4).
- **Held-out baselines H (frozen):** 168 of the 1,685 non-bad baselines
  (10 %), `numpy.random.default_rng(1601).choice(1685, 168, replace=False)`
  over the non-bad antenna pairs in (ANTENNA1, ANTENNA2) order, sorted.
- Every reused file is recorded with its SHA-256 in the run root's
  `reuse.json`. Run root `D:/rang/outputs/20261129-dd16/`.

## 4. The loop to M₁₂ and the arms

**R-K12, the convention loop (12 cycles).** R-Q6's rules unchanged (Högbom,
rule Q with `dd_facets.pinned_image_gains`, pins kept, the scored GS solve
at 4 × 8 s, all non-bad baselines, d0 free, nothing pinned, cap 500), run on
to 12 cycles: R-Q6's cycles 0-5 and its cycle-6 solve are reused (gate G1),
cycles 6-11 run here (6 Högbom cycles, 5 new solves). This is DD12's working
loop length.

**Arms at a scored point P (P = M₆, stage 1; P = M₁₂, deciding).** One model,
the same data and flags (145 bad baselines and H flagged in every solve and
every scored image), 4 × 8 s intervals, one frequency interval, cap 500,
stop 1e-7, fraction 0.99, nothing pinned, d0 free.

| Arm | Solve | Predict and residual image | Role |
| --- | --- | --- | --- |
| **R** | rang `solve_dd`, Gauss-Seidel, `low_beam="report"` | rang (`dd10.residual_image`, flat-gain facets, the loop's) | rang's DD path |
| **O** | QuartiCal 0.2.7, `G.type=diag_complex`, DD, `iter_recipe=[500]`, `pinned_directions=[]` | WSClean 3.7: per-facet `-predict` into MODEL_D0..3 for QuartiCal; `-facet-regions -apply-facet-solutions` predict and `-feather-size 0` residual image on DD4 A5's matched four-correlation copy | the oracle |
| **RW** | R's gains (h5) | O's WSClean predict and image | same imager as O: isolates the solve |
| **Rj** | rang `solve_dd`, Jacobi (QuartiCal's update) | rang | bridge: update rule against port |
| **DI** | rang `solve_dd`, Gauss-Seidel, one direction (whole model) | rang, one facet | the baseline |
| **Rx** (M₁₂ only, reported) | as R with `low_beam="exclude"` (d3 into d0) | rang | the other low-beam option |

QuartiCal runs single-threaded (as DD4c), with `reference_antenna=0`,
`robust=false`, `mad_flags.enable=false`; the residuals do not depend on the
reference.

**Scored gains (one rule for every arm).** Each arm's solved gains pass
through rule Q's final form before anything uses them: an untrusted cell
(flagged, or either hand's amplitude outside [1/3, 3]) is set to 1
(`dd_facets.pinned_image_gains` at cycle ≥ 2). These clipped gains feed the
predict, the residual image, the h5 for WSClean (`dd2.write_h5`, O and RW)
and m5. Each arm's untrusted share per direction is reported.

**Conditional oracle arm O2000 (M₁₂ only).** If O at M₁₂ is unconverged
(section 7), QuartiCal is run once more at `iter_recipe=[2000]`, otherwise
as O, with its WSClean step (O2000). It then replaces O in every reading.

## 5. Gates (blocking, zero solves, before any arm reads at M₆)

- **G1 (loop):** from R-Q6's M₅ (`cycle-4/next_model.npy`) and cycle-5
  gains, `dd_facets.pinned_image_gains`, rang's residual image and Högbom
  give R-Q6's M₆ bitwise.
- **G2 (flags):** both MS copies' FLAG equal rang's in-memory flags (145 + H
  baselines and the received flags) cell for cell on the two-correlation
  copy; on the matched copy, its XX|YY rule applied to rang's.
- **G3 (predict):** per facet, WSClean's `-predict` of M₆'s facet model
  against `dd4.facet_models`: ‖V_W − V_R‖ / ‖V_R‖ ≤ 1e-3 over unflagged cells.
- **G4 (facet imaging):** with R-Q6's cycle-6 gains (all flags as section 3),
  WSClean's facet image of DATA on the matched copy against
  `dd4.facet_image`: max interior |difference| ≤ 1e-3 of the peak (DD4 A5's
  C2m); and WSClean's residual (its corrupted predict of M₆, then its facet
  image) against rang's: in each of d1-d3's annuli (section 6) the rms of
  the difference ≤ 0.10 × rang's residual rms there. **G4's residual clause
  is not blocking:** a miss labels the cross-imager readings (R against O,
  R against RW) "imagers differ" and leaves RW against O, which uses one
  imager, unaffected.
- **G0 (PSF)** as in section 3.
- **G5 (h5):** `dd2.write_h5` round trip of every arm's gains is exact.
- A failed blocking gate (G0, G1, G2, G3, G4's image clause, G5) stops DD16
  before any arm; the failure is recorded and a dated amendment, if any,
  comes before a rerun.

## 6. Measures (frozen)

Per arm at P, on its residual image:
- **m1, off-axis rms:** rms_f = 1.4826 × MAD of the residual in the 5-40 px
  annulus about facet f's pin, facet-interior pixels (DD4 section 5), f =
  d1, d2, d3.
- **m2:** DD4's field rms and dynamic range (reported).
- **m3, restored aperture flux against the catalogue:** DD15 section 7's
  apertures (16 px discs at catalogue components with S_app ≥ 20 mJy in the
  facet interiors, merged within 33 px; catalogue flux the sum of S_app in
  the disc; non-pin apertures only: d1 4, d2 4, d3 1, counted from the
  geometry before freezing). Per aperture, F = Σ_disc M_P + Σ_disc R / Ω,
  with Ω the PSF with 145 + H flagged, summed over the same 16 px disc about
  its peak. ε_f = Σ F / Σ cat − 1 over facet f's non-pin apertures; every
  aperture's F and catalogue flux are also reported.
  - **d1's apertures (checked from the geometry before freezing):** 1.62 of
    the 1.67 Jy in d1's four non-pin apertures sit 35, 86 and 143 px from
    the pin, on components of the same extended RACS source as the pin
    (RACS_1633-62A_8020-8025; the pin aperture itself holds 1.60 Jy from
    four components). A d1 miss therefore reads how the loop's model splits
    that source's extended emission between discs as well as the
    calibration. d2's apertures are isolated sources.
- **m4, the model statistic:** DD15 section 7's ε^real (Σ_disc M_P only)
  for M₆, M₁₂ and RM (code check ε = 0 to 1e-9). The same for every arm at
  P; it reads the loop, not the calibration.
- **m5, held-out (reported only):** on H's unflagged cells, the weighted
  mean |DATA − Σ_f G_p,f M_f G_q,f^H|² per hand with rang's facet predict of
  M_P and each arm's gains (O's from QuartiCal), as a ratio to DI's. DD8
  (V3 indistinct) and DD9 (rewards absorption) found this score does not
  read gain accuracy, so it decides nothing.
- **Convergence (reported):** each rang solve's converged fraction per
  direction (DD10's records, from the one-longer solve) and global; for
  QuartiCal its own global `conv_perc`, which is all it reports; d3's |g|
  p99 and max for every arm.
- d3's numbers are reported under the label "uncalibrated: B_nom 0.361 < 0.5".

## 7. Readings (frozen; read at M₁₂)

With ρ_f = rms_f(A) / rms_f(B) for the high facets f = d1, d2:
- **Pair reading A against B:** "parity" if both ρ_f ∈ [0.95, 1.05];
  "better" if both ρ_f ≤ 1.05 and one ≤ 0.95; "worse" if both ≥ 0.95 and one
  ≥ 1.05; "mixed" otherwise. Tolerance 5 %: the residual is about 10 × the
  thermal noise (R-Q6: 0.31 against 0.032 mJy) and each annulus holds up to 4,900 interior pixels, so the
  MAD's own spread is under 2 %.
- **The solve against the oracle (deciding): RW against O.** Same predict
  and imager; only the gains differ.
- **The full path against the oracle (reported beside it): R against O.**
  R against RW reads the imager.
- **DD against DI (deciding):** q = median over d1, d2 of rms_f(R) /
  rms_f(DI): "DD helps" if q ≤ 0.90, "null" if 0.90 < q < 1.05, "DD worse"
  if q ≥ 1.05 (DD4 section 5, without its DR clause).
- **Flux against the catalogue (its own line, d1-d2 read, d3 reported):** R
  "agrees with the catalogue" in f if |ε_f(R)| ≤ 0.10 (DD15 section 7's
  tolerance); otherwise "the facet flux differs from the catalogue" in f,
  with d1's caveat (section 6). It does not enter the oracle outcome.
- **Flux against the oracle (reported only):** |ε_f(R) − ε_f(O)|. At a fixed
  model the arms differ only in the residual term, so a 0.05 difference
  needs about 84 mJy of residual flux in d1's apertures and 13 mJy in d2's;
  the clause is nearly vacuous, and the rms pair reading carries the
  comparison.
- **The oracle's state:** O is "unconverged" if QuartiCal's `conv_perc` is
  below 90 %. Then O2000 runs (section 4) and replaces O. If O2000 is also
  below 90 %, every reading against the oracle is labelled "against an
  unconverged oracle". Rj against R then says whether a difference is the
  update rule (Rj near O) or the port (Rj near R).

**Outcome against the oracle (named before any result; the first row that
matches is the outcome):**

| Outcome | Condition at M₁₂ |
| --- | --- |
| **Setup** | a blocking gate fails, a tool refuses an input, or memory runs out; recorded, amendment before any rerun |
| **Oracle does not converge** | O (and O2000) below 90 %. The pair readings are reported; no claim of oracle level is made |
| **Below the oracle** | RW against O "worse" |
| **At oracle level** | RW against O "parity" or "better" |
| **Mixed** | RW against O "mixed" |

Each is reported with the DD-against-DI reading, the catalogue line and
R against O. Any outcome but "Setup" meets #15's done-when ("measured
against its oracle on a real field"). Only "at oracle level" supports
saying that rang's DD solve matches the state of the art on this field,
and only with "agrees with the catalogue" in d2 (d1 with its caveat) does
it say the facet flux is right. M₆'s readings (stage 1) are reported and
decide nothing.

## 8. Stages and stop rules

1. Freeze this note; commit the driver after it.
2. Build the run root, the MS copies on WSL's ext4 (`~/rang-scratch/20261129-dd16`),
   and gates G0-G5. Stop on a failure.
3. Stage 1 at M₆: R, Rj, DI, O, RW. A crash is resumed, not rerun.
4. The loop R-K12 cycles 6-11 (5 solves).
5. Stage 2 at M₁₂: R, Rj, DI, Rx, O, RW, then the reading.
- No other seed, interval, cap, threshold or held-out draw is run. No arm is
  added after a reading, except as a labelled post hoc amendment.
- Solve cap: rang 5 (loop) + 3 (M₆) + 4 (M₁₂) = 12; QuartiCal 2, plus
  O2000 if called; one spare each.

## 9. Implementation, host and cost

- `tools/oracles/dd16/dd16.py` (new, MIT), with WSL steps reusing DD4's
  `step4_o*.sh` pattern (a DD16 copy that also writes the 145 + H flags).
  It imports DD15's, DD14's, DD13's, DD11's, DD10's and DD4's drivers and
  `rang.dd_facets`. No solver change.
- glacier, shared with another task, under the main checkout's
  `tools/heavy_lock.py`, at most 8 slots and 24 GB booked at once: rang
  solves, loop and gates 6 slots, 15 GB (DD4c: 11.4 GB resident); QuartiCal
  2 slots, 9 GB (it uses one core; DD4c 8.4 GB); WSClean 6 slots, 8 GB
  (`-j 6`), never beside a rang job. A QuartiCal solve may run beside a rang
  job. Wall times reported in tool-timings.md come from `--no-lend` runs.
- Python: this worktree's own `.venv` with its extension. Oracle scratch on
  WSL's ext4 (`~/rang-scratch/20261129-dd16`), never on `/mnt/d`.
- Expected: GS solve 600-900 s, Högbom 200-300 s per cycle, QuartiCal
  about 2,500 s per solve (DD4c), WSClean predict and image some minutes;
  about 6 h in all.
- At the end the MS copies on WSL are deleted; the records stay in the run
  root, and a compact archive goes in `research/results/dd16-real/`.

## 10. Measured result

Run root `D:/rang/outputs/20261129-dd16/` (1.7 GB kept: models, gains and
residuals per arm). Host glacier, shared with another task, under the main
checkout's `heavy_lock.py`, every step `--no-lend`. Archive
[results/dd16-real/](results/dd16-real/): `score-M6.json`, `score-M12.json`,
the gates, `heldout.json`, `reuse.json`, per-cycle loop records, every arm's
`info.json` and QuartiCal's `qc.json`, `times.log`, `tool-versions.txt`
(WSClean 3.7 commit `4f395b28`, QuartiCal 0.2.7). The WSL copies were
deleted at the end.

**Gates, all pass.**
- G0: the rebuilt loop PSF's peak equals DD13's; Ω = 13.41 px (145 + H
  flagged).
- G1: R-Q6's M₆ reproduced bitwise from its M₅ and cycle-5 gains with
  `dd_facets.pinned_image_gains` (3,139 components).
- G2: FLAG on both WSL copies equals rang's cell for cell (49.8 % of cells
  flagged on the two-correlation copy: received flags, the 145 and H).
- G3: WSClean's per-facet predict against rang's, 2.2-2.8e-7 relative.
- G4: the facet image of DATA within 1.0e-7 of the peak; residual clause:
  the rms of the difference is 0.09-0.12 % of rang's residual rms in d1-d3's
  annuli.
- G5: every h5 round trip exact. A1 (a setup fix) came before any arm read.

**The loop R-K12.** Cycles 6-11 ran as frozen (the cycle-6 solve reused;
five GS solves of 400-440 s, all at 500 iterations, global fraction
0.969-0.985). The facet σ in d1-d3 fell from R-Q6's 0.31 mJy to 0.27 mJy.

**Readings at M₁₂ (deciding).** rms in the 5-40 px annuli and field rms
(mJy), dynamic range, restored-aperture ε over the non-pin apertures,
held-out m5 against DI, convergence:

| Arm | rms d1, d2, d3 | field rms | DR | ε_rest d1, d2, d3 | m5 / DI | convergence |
| --- | --- | --- | --- | --- | --- | --- |
| **R** (rang GS) | 1.594, 0.518, 0.472 | 0.282 | 4450 | +0.040, −0.324, −0.006 | 0.693 | 500 it., 0.974 (d0-d3 0.997, 0.978, 0.967, 0.956) |
| **O** (QuartiCal + WSClean) | 1.604, 0.520, 0.472 | 0.282 | 4451 | +0.040, −0.324, −0.003 | 0.693 | 500 it., conv_perc 0.981 |
| **RW** (R's gains, WSClean) | 1.594, 0.518, 0.473 | 0.282 | 4450 | +0.039, −0.324, −0.006 | 0.693 | - |
| Rj (rang Jacobi) | 1.596, 0.519, 0.473 | 0.282 | 4450 | +0.040, −0.324, −0.007 | 0.693 | 500 it., 0.981 |
| DI (one direction) | 9.175, 1.497, 0.758 | 0.433 | 3034 | +0.194, −0.366, −0.001 | 1 | 81 it., 0.991 |
| Rx (d3 into d0; reported) | 1.612, 0.549, 0.603 | 0.260 | 4824 | +0.041, −0.318, +0.184 | 0.691 | 148 it., 0.992 |

- **RW against O: parity** (ρ 0.994, 0.997). R against O: parity (0.994,
  0.996). R against RW: parity (1.000, 0.999), so the two imagers agree.
- **The oracle is above the frozen 0.90 bar** (0.981, cap-limited: QuartiCal,
  R and Rj all stopped at 500 iterations short of 0.99), so O2000 did not run.
- **DD against DI: "DD helps"**, q = 0.260 (d1 0.17, d2 0.35). q is
  residual-based near the DD sources, where extra per-direction freedom
  lowers the residual by construction; it is not an accuracy measure. The
  out-of-sample number is m5: 0.69 × DI's held-out residual.
- **Catalogue:** d1 agrees (+0.040); **d2 differs** (−0.324); d3 is
  uncalibrated and reported (−0.006).
- **Outcome (frozen table): "At oracle level".** The claim is about the
  solve and the imager against the oracle. With the catalogue line, d1
  "agrees" only as a sum, d2 does not, so no facet flux scale is claimed.
- The m4 code check (A2) on `model0.npy`: ε = 0 in d1-d3. M₁₂'s model ε:
  +0.040, −0.522, +0.146.

**Stage 1 at M₆ (reported, decides nothing).** The same readings: RW
against O parity (1.003, 0.993), R against O parity, q = 0.344 "DD helps",
ε_rest d1 +0.033, d2 −0.261, d3 +0.156. QuartiCal converged at 398
iterations (0.990); rang's GS did not reach 0.99 in 500 (0.973).

### Reading the result (post hoc; changes no frozen reading)

- **Rang's Jacobi stops where QuartiCal does (count parity).** Rj's
  converged fraction equals QuartiCal's `conv_perc` to every digit at both
  points: 0.9900811209439528 at 398 iterations (M₆) and
  0.9809713463878748 at 500 (M₁₂), so the iteration and converged-cell
  counts agree. The gains were not diffed; d3's amplitude tails differ at
  1e-6.
- **On this model GS buys nothing.** GS and Jacobi residuals differ by
  0.1-0.3 %. Jacobi converges further here (0.981 against 0.974 at 500
  iterations) and its solve takes 115 s against GS's 361 s. DD10's case for
  GS was d3's runaway under a poor model (DD9); with M₁₂ every arm is tame
  (d3 |g| max 2.76).
- **The per-aperture fluxes scatter widely in both facets, in every arm.**
  R's restored ε per non-pin aperture: d1 +22 %, +13 %, −38 % and −131 %
  (the 54 mJy aperture is negative); d2 −75 %, +65 %, +21 %, +40 %. d1's
  +0.040 is therefore a cancellation, and d2's −0.324 is set by its
  brightest non-pin aperture (RACS, 0.169 Jy apparent, pixel 1833, 1626:
  0.026 Jy in M₁₂, 0.034-0.042 Jy restored in every arm, DI and the oracle
  included; RM held 0.02 Jy there); without it d2 reads about +43 %, which
  also fails the 0.10 bar. The arms agree with each other aperture by
  aperture, so the scatter is the model's and the catalogue's, not the
  calibration's. DD16 does not say whether the catalogue interpolation, the
  resolution matching or the loop's minor cycle causes it.
- **"exclude" (Rx) against "report" (R).** Merging d3 into d0 raises the
  d1-d2 rms by 1.1 % and 6.0 % and d3's by 28 %, and lowers the field rms
  (0.260 against 0.282 mJy) and raises the dynamic range (4,824 against
  4,450). It converges further (0.992 at 148 iterations). The evidence is
  mixed; the default stays "report".
- **m5 (reported only):** every DD arm's held-out residual is 0.69 × DI's,
  and the DD arms do not differ, as DD8 and DD9 found for this score.
- **Host note:** this run's rang solves used about 14 cores while booked 6
  slots (`heavy_lock.py status`): DD16 overused the host during its solves,
  because the solver or gridder does not take its thread count from the
  booking.

**Cost** (walls, lock waits excluded; glacier, shared):
- setup (G0, G1) 351 s; WSL copies and G2 74 s; gates G3-G5 374 s.
- Loop cycles 6-11: 478, 877, 901, 737, 629, 555 s (solves 400-440 s).
- rang arms at M₁₂: R 818 s (solve 361 s, plus the one-longer solve), Rj
  286 s (solve 115 s), DI 50 s, Rx 186 s. At M₆: R 765 s, Rj 239 s, DI 51 s.
- QuartiCal, single-threaded: 2,491 s (M₆, 398 iterations, 8.3 GB peak)
  and 2,751 s (M₁₂, 500 iterations, 8.4 GB). WSClean predicts 144 s and
  254 s (2 threads), residual images 82-94 s (6 threads).
- The thread counts are unmatched (QuartiCal one core, rang 6-14), so no
  speed comparison is made.

## 11. For the coordinator

- **#15's v0.6.0 done-when is met.** The facet DD path is measured against
  QuartiCal 0.2.7 + WSClean 3.7 on a real field (ESO 137-006), and every
  gate passes. Frozen outcome **"at oracle level"**: through WSClean's
  imager, rang's solve is within 0.6 % of the oracle's in d1-d2's annuli;
  rang's own imager is within 0.12 % of WSClean's. DD lowers the residual
  near the DD sources against DI (q = 0.26) and the held-out residual to
  0.69 × DI's. Recommended: record #15's done-when as met.
- **Convention in the library:** `rang.dd_facets` (beam in the model,
  rule Q with the pins kept, `LowBeamPlan` "report" by default, "exclude" as
  an option; 8 tests). `solve_dd` is unchanged. No pipeline stage calls it
  yet.
- **Not settled:** the facet flux against RACS. d1 "agrees" (+4 %) only as
  a sum of apertures between −38 % and +22 % (one negative); d2 differs
  (−32 %), and its apertures range from −75 % to +65 %. Every arm, DI and
  the oracle included, gives the same per-aperture numbers.
- **Suggested:** an issue for the aperture-flux scatter against RACS
  (catalogue interpolation, resolution matching or the minor cycle); a decision on whether GS stays the DD loop's solver
  (Jacobi gives exact QuartiCal parity, is 3 × cheaper here and equal in
  quality); heavy_lock thread accounting for rang solves (about 14 cores on
  6 slots).

## Amendments

**A1, 2026-11-29, setup fix, before any arm was read.** The first `gates`
run stopped in G4 b with a shape error: the matched copy `sub4.ms` kept the
source subset's two-correlation `MODEL_DATA` (and the `MODEL_D*` columns),
so WSClean's four-correlation predict could not be differenced against
DATA. `step16_setup.sh` now removes every `MODEL_*` column from `sub4.ms`
(WSClean creates its own); the existing copy was fixed the same way and
`gates` rerun. G3 had already passed (relative predict differences
2.2-2.8e-7). No measure, arm or reading changes.

**A2, 2026-11-29, post hoc (after stage 1 at M₆ was scored, before M₁₂).**
Section 6's m4 code check named the wrong model. DD7's `RM` is not the
catalogue model: it is DD6's deep d0 clean composed over M₀ᶜ, DI0's cleaned
model (DD4c), so its aperture ε is −0.381, −0.544, 0.000 in d1-d3. The
catalogue model itself, DD7's `real/model0.npy`, gives ε = 0 exactly in
every facet, so the aperture code is right. The check is read on
`model0.npy`; RM's ε is reported. No measure or reading changes.

**A3, 2026-11-29, post hoc record of deviations from sections 8-9 (no
reading changes).**
- Order: the loop R-K12 (G1 passed) and the M₆ QuartiCal predict and solve
  ran before G3-G5 and before stage 1, in parallel lanes. Nothing was scored
  before every gate had passed.
- WSClean's per-facet predicts ran at `-j 2` (2 slots booked) beside the
  rang loop, against section 9's "never beside a rang job".
- Bookings were rang 16 GB (not 15) and QuartiCal 8 GB (not 9); QuartiCal
  peaked at 8.3-8.4 GB, just over its booking.
- The first two `gates` attempts crashed (A1's model columns, then an h5 file
  left by the first attempt); the driver now rewrites a step's h5.
