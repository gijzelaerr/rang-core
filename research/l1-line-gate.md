# L-1: rang's spectral-line chain against CASA + WSClean (gate note, #192)

2026-12-14, branch `line-subtract-202` from `main` `e6ee1ab9`, cloud thread (batch H). **Status at
freeze: proposed; nothing run.** This note freezes the tolerances of gate L-1 and pre-gate L-0 before
the code of L5-L7 (#202, #206, #204), as [spectral-line-scope.md](spectral-line-scope.md) section 6
asks. The tolerances are section 6's, unchanged; the owner can still change them before the first
oracle run, by a dated amendment. Results go under "Measured result"; nothing above it changes
except by dated, labelled amendment.

## 1. Question

From one continuum-selfcalibrated MS with one shared MODEL_DATA, does rang's line chain (L5 model
subtraction, L7 uv polynomial, L6 Doppler regrid, L8 cube with L9 masks, L10 assembly, L12 image-plane
contsub) give the same cube as the oracle chain O (CASA 6.7.6 `mstransform`/`uvcontsub` + WSClean
3.7) with CARACal 1.2.2's default settings and an explicit output grid?

Owner decisions D1-D5 of the scope note (2026-12-09) hold: gated on O, CARACal 1.2.2 as shipped (arm
C) read only; masks from SoFiA-2 2.7.1 given to both imagers; MIGHTEE COSMOS as the real-data set,
after a first run on an MS already on disk with injected lines.

## 2. Order of work (the dependency map of #192)

| Step | Issue | Needs | Where | Order |
| --- | --- | --- | --- | --- |
| L5 model subtraction | #202 | – | cloud (code, L-0 test) | 1 |
| L7 uv polynomial | #206 | L5 | cloud (code, L-0 test); CASA parity local | 2 |
| L6 Doppler regrid | #204 | L7 (order: fit before regrid, as CARACal) | cloud (code, L-0 test); CASA parity local | 3 |
| L-0 in CI | #192 | L5, L6, L7 | cloud | with each step |
| L10 cube FITS | #171 | – | cloud | 4 |
| L8 3-D FITS masks | #210 | – | cloud (Rust); WSClean parity local | 5 |
| L9 smooth+clip masks | #212 | L10 | cloud (Rust); SoFiA-2 parity local | 6 |
| L8 channel batches | #208 | #210 | cloud (code); memory on 500/5,000 channels local | 7 |
| L12 image-plane contsub | #214 | L10 | cloud (port of MIT contsub) | 8 |
| L13 cube QA | #216 | L10 | cloud | 9 |
| L4 model at native channels | #200 | – | code cloud; WSClean `-predict` parity local | 10 |
| L1, L2 line-safe flagging | #196 | – | code cloud; CASA `flagdata` parity local | 11 |
| line stage in `run` | #218 | all above | cloud, then the gate MS local | 12 |
| L0 MVF channel cut | #194 | MVF token | local | – |
| L3 u=0 flagger | #198 | a cut with the stripe, CARACal oracle | local | – |
| L-1 arms R, O, T, C | #192 | everything above | local (nash, WSL) | last |

## 3. Pre-gate L-0 (CI, zero download): frozen rules

On synthetic MSs written by the tests (W1's writer) with known lines and continua, Linux and Windows:

| Step | Truth | Tolerance |
| --- | --- | --- |
| L5 | CORRECTED_DATA − MODEL_DATA in NumPy on the same complex64 columns | bit-identical; a second subtraction refused; `--add` restores the original bits where the subtraction was exact |
| L7 | a polynomial continuum of order ≤ fitorder (per row and correlation, real and imaginary) plus a line in excluded channels | continuum removed to max \|residual\| ≤ 1e-6 × max \|continuum\| on line-free channels (float32 storage); the line left unchanged within the same bound |
| L6 frame | TOPO→BARY and TOPO→LSRK factor from astropy's `SpectralCoord` (an independent path in the same library) | within 10 m/s per row |
| L6 nearest | a line at a known rest-frame frequency, each row shifted by its own factor | output channel equals the input channel whose frame frequency is nearest (exact copy of DATA, FLAG, WEIGHT_SPECTRUM); channels outside the input span flagged |
| L6 linear | a signal linear in frequency | within 1e-5 relative (float32) of the analytic value; FLAG the OR of the two inputs |
| L2 protect (added 2026-12-14, before the code) | the strategy's FLAG from the same kernel call (`core_flag.flag_rows`, as `tests/test_w2_commands.expected_flags`) with the protected channels set back to the FLAG before the strategy, then CASA's `extend` rule restricted to them: per row and correlation, more than `growfreq` % of the unprotected channels flagged flags every protected channel | FLAG exact; `flag.line_safe` at its default leaves FLAG and every stage hash unchanged |
| L1 Galactic HI (added 2026-12-14, before the code) | every channel overlapping 1419.8-1421.3 MHz flagged on the calibrator rows before the strategy, none on the target | FLAG exact |
| L9 masks (added 2026-12-14, before the measurement) | a NumPy reference of the same smooth+clip (SoFiA-2's boxcar Gaussian, replacement, noise about 0) on a synthetic cube with noise and Gaussian sources | masks identical except voxels whose smoothed value is within 1e-4 relative of the threshold; every voxel of a 10σ source above 3σ of its own peak detected |
| L4 model transfer (added 2026-12-14, before the measurement) | `groups`: `rang.core_model.write_model_data` on the same MS and images; `polynomial`: a point source with S(ν) a parabola in ν, three model images | `groups` bit-identical; `polynomial` \|V\| within 1e-5 × max S of S(ν) at every native channel, phase linear in ν (phase/ν equal across channels within 1e-4 rad), and within 1e-5 × max \|V\| of a one-image predict of the polynomial evaluated at the channel |

## 4. Gate L-1 (local, oracle): frozen rules

Copied from scope section 6 without change.

| Stage | Metric | Tolerance |
| --- | --- | --- |
| L5 | CORRECTED − MODEL | bit-identical to NumPy on the same columns |
| L6 frame | per-row TOPO→BARY factor, rang (astropy) against casacore | within 100 m/s |
| L6 nearest | regridded DATA, FLAG, WEIGHT_SPECTRUM, CHAN_FREQ against CASA | CHAN_FREQ within 1 Hz (explicit grid); values exact where both pick the same input channel; differing picks counted and ≤ 5 % |
| L6 linear | same | DATA within 0.05 × channel rms; FLAG exact |
| L7 | residual after the fit against `uvcontsub` fitorder 1 | max \|Δ\| ≤ 1e-4 × per-channel rms |
| L4 (added 2026-12-14, before any run) | MODEL_DATA of `line transfer-model` (`groups`) against WSClean 3.7 `-predict` with the same model images on the line MS | G6's bounds (`research/g6-predict.md`): ‖ΔV‖/‖V‖ ≤ 1e-5, max \|ΔV\| ≤ 1e-4 · max \|V\| |
| L8 dirty, PSF | per-channel dirty cube and PSF against WSClean 3.7 | within 3e-7 (G3 class B) |
| L8 clean | per-channel residual and restored cube | G3 class D |
| L12 | line cube against contsub (seed fixed) | max \|Δ\| ≤ 1e-3 × rms |
| L9 (added 2026-12-14, before any run) | `rang-core line mask` against SoFiA-2 2.7.1 `scfind` + `linker` with the same kernels, threshold, replacement and statistic, reliability off, on the L-1 cube | voxel Jaccard index ≥ 0.95; sources matched one to one for ≥ 95 % of SoFiA-2's |
| T | integrated flux of 20 injected sources, R and O against truth | median R/O 1 ± 0.05; centroid within 0.25 channel |
| cost | wall time and peak memory, R and O, same host, heavy lock | recorded; no claim |

Order in both arms: uv fit on the topocentric input channels, then the regrid (CARACal's order).
WEIGHT_SPECTRUM after a linear regrid is not gated (rang propagates the variance of the two-channel
combination; CASA's rule is to be read at the oracle run and recorded).

### L6 weights and fields, read after the first L-1 run (added 2026-12-14, post hoc)

The first L-1 run on nash (#192, branch `l1-oracle-192`) failed L6 nearest on WEIGHT_SPECTRUM only and
L6 linear on DATA (0.35 × rms). CASA 6.7.6.14 (the oracle's lock) was then run in a cloud container on
synthetic MSs (6 antennas, 96 × 1.67 MHz TOPO channels at 1.35 GHz, random DATA, WEIGHT_SPECTRUM,
SIGMA_SPECTRUM, FLAG and zero weights; `mstransform(datacolumn='corrected', regridms=True,
mode='frequency', outframe='BARY')`, nearest and linear). What it writes, without channel averaging:

- WEIGHT_SPECTRUM: the picked input weight (nearest), or (1 − t) w_a + t w_b with the data's t (linear,
  zero weights included, not the propagated variance), times the output channel width over the input
  channel width in the output frame, the frame factor taken once at the first row (not per row);
- SIGMA_SPECTRUM: 1/√WEIGHT_SPECTRUM, and −1 where the weight is 0; WEIGHT and SIGMA: the means of the
  new spectra over each row's unflagged channels;
- one Doppler direction for every row: on a two-field MS the second field's rows are corrected close to
  the first field's direction (not exactly; not read further), and with `field` selecting one field its
  own direction is used. rang uses each row's own field. On the ESO137 cut (fields 0 and 1) the two
  frame factors differ by 2.8e-5 (0.02 channel), which moves linear DATA on field 1 rows by up to
  0.11 × rms on the synthetic set; the nash run's 0.35 is consistent with that. Single-field rows agree
  to 1e-4 × rms, nearest picks agree everywhere.

`line regrid` takes CASA's weight rule as its default (`--weights casa`; the old rule is `--weights
propagated`); on the synthetic sets its WEIGHT_SPECTRUM is within 1.2e-7 relative of CASA's in nearest
mode and within 7e-5 in linear mode, SIGMA_SPECTRUM, WEIGHT and SIGMA within 1e-5. Bit equality is not
reachable: the width ratio carries the frame factor, which the L6 frame row allows to differ from
casacore's by 100 m/s (3.3e-7 relative; 5 m/s measured, which leaves about half the float32 weights one
ulp apart).

For the re-run, **adopted 2026-12-14 (owner "do what you think is best")**, post hoc: (1) L6 nearest compares WEIGHT_SPECTRUM
within 1e-6 relative instead of exactly (DATA and FLAG stay exact); (2) both L6 rows compare one field at
a time, as CARACal regrids the split target MS: CASA with `field='1'`, rang's rows of field 1 (rang's rows
do not depend on the other field); (3) L6 linear gates WEIGHT_SPECTRUM within 1e-4 relative.

Re-run at 42439a86 (#192 comment 7711181287): rang's weights were CASA's × 1.0000285 on field 1, the ratio of
the two fields' frame factors: rang took the width ratio's factor from the MS's first row (field 0), CASA with
`field='1'` from field 1's first row. Fixed in code (each row's field's first row); the 1e-6 and 1e-4 rules
stand.

Third run at 8b1ec134 (#192 comment 7714366460): L6 nearest and L8 pass; L6 linear fails on 13 WEIGHT_SPECTRUM
cells (max 1.09e-4 relative, median ratio 1.0000001). **Rule changed 2026-12-14, post hoc (owner left the gate
calls to the thread's judgment): L6 linear WEIGHT_SPECTRUM within 1e-3 relative.** Reason: a linear weight
(1 − t) w_a + t w_b moves by Δt (w_b − w_a), and t carries the row's frame factor, which the L6 frame row lets
rang (astropy) and CASA (casacore) differ by 100 m/s: Δt ≤ (100 m/s / c) · f / Δf = 3.0e-4 channel at 1.51 GHz
and 1.67 MHz. The relative change is Δt · |w_b − w_a| / w, so a fixed 1e-4 fails wherever neighbouring weights
differ by more than about a third of the weight; 1e-3 covers neighbours up to a factor of 3 apart at the
allowed frame difference (5 m/s measured, Δt 1.6e-5, |w_b − w_a| / w ≈ 7 at the worst cell). Matching
casacore's t bit for bit would mean taking casacore's measures as a dependency, which the frame row exists to
avoid. DATA (0.05 × rms) and FLAG (exact) are unchanged.

### L1 and L2 after the first L-1 run (added 2026-12-14, post hoc, owner: "do what you think is best")

- **L1 Galactic HI:** rang's frozen rule stays: every channel that *overlaps* 1419.8-1421.3 MHz is flagged. On the
  cut that is channels 41 and 42; CASA `flagdata(spw='0:1419.8~1421.3MHz')` flags only 41, although channel 42
  (1420.99-1422.66 MHz) holds part of the window. Flagging it is the safe choice for a calibrator's HI absorption.
  The difference is recorded, not a failure. For the re-run, the CASA arm takes rang's channel list
  (`spw='0:41~42'`), so the row checks that the same cells are flagged, rows and correlations included: FLAG exact.
- **L2 protect:** no CASA call reproduces "extend restricted to the protected channels", so L2 has no oracle row
  in L-1. Its check is the L-0 row above (the kernel's FLAG with the rule applied by a NumPy reference, exact, in
  CI), plus on real data: `flag.line_safe` at its default leaves FLAG and every stage hash unchanged.

## 5. Decision rule

L-1 passes when every gated row holds on the first real-data MS and on the MIGHTEE COSMOS cut. A row
that fails is reported with its numbers; the step's issue stays open and the chain's defaults do not
change. Nothing in this gate claims better results than CARACal (no novelty claim; section 7 of the
scope note lists the v0.8.0 candidates).

## Measured result

2026-12-14, nash, on the ESO 137 showcase cut (not yet MIGHTEE COSMOS), main 3e1a7a43: **L-1 does not pass.** Pass: L5 (bit-identical), L6 frame (5.25 m/s), L7 (1.8e-5 × rms), L12 at 4,000 km/s (6.4e-6 × rms). Fail: L1 (rang flags the overlapping channel 42 too, CASA only 41), L4 (rel L2 3.7e-2), L6 nearest (WEIGHT_SPECTRUM), L6 linear (DATA 0.35 × rms). Not read: L8 (line image refuses an empty output channel), L12 at 1,000 km/s (contsub 1.0.5 fails on the grid). Not run: L2, L9, T, cost and the COSMOS cut. Table, receipts and leads in [results/l1-line-gate](results/l1-line-gate/README.md).

Rerun, 2026-12-14, nash, main 42439a86 (after #200, #204, #208; rules of #192 comment 7709510890): **L-1 still does not pass.** Pass now: L4 (rel L2 3.8e-7), L1 (CASA on spw 0:41~42, FLAG exact). Fail: L6 nearest and linear on WEIGHT_SPECTRUM only (rang = CASA × 1.0000285, max rel 2.86e-5 and 1.37e-4 against 1e-6 and 1e-4; DATA and FLAG agree), L8 (read now; dirty 4.5e-6, PSF 1.5e-6 against 3e-7). Table in [results/l1-line-gate](results/l1-line-gate/README.md) section 4.

Second rerun of L6 and L8, 2026-12-14, nash, main 8b1ec134 (after #204b; rang's L8 arm at `-wgridder-accuracy 1e-6`, as WSClean's): L6 nearest **passes** (WEIGHT_SPECTRUM max rel 1.28e-7), L8 **passes** (dirty 2.4e-7, PSF 1.2e-7 against 3e-7), L6 linear **fails** in 13 cells (WEIGHT_SPECTRUM max rel 1.09e-4 against 1e-4; median ratio 1.0000001). Gate L-1 does not pass on that row; L12 at 1,000 km/s is unread. Section 5 of [results/l1-line-gate](results/l1-line-gate/README.md).

## Batch run 2026-12-22 (nash, eso137-l): not measurable there

`flag.line_safe.galactic_hi: calibrators` added 0 cells: the entry's flag stage covers the target only (`flag.fields: [target]`). No batch-run rule is frozen in this note; the row stays on the list. Archive: [research/results/batch/2026-12-22/README.md](results/batch/2026-12-22/README.md).
