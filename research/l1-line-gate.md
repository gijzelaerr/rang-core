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

## 5. Decision rule

L-1 passes when every gated row holds on the first real-data MS and on the MIGHTEE COSMOS cut. A row
that fails is reported with its numbers; the step's issue stays open and the chain's defaults do not
change. Nothing in this gate claims better results than CARACal (no novelty claim; section 7 of the
scope note lists the v0.8.0 candidates).

## Measured result

2026-12-14, nash, on the ESO 137 showcase cut (not yet MIGHTEE COSMOS), main 3e1a7a43: **L-1 does not pass.** Pass: L5 (bit-identical), L6 frame (5.25 m/s), L7 (1.8e-5 × rms), L12 at 4,000 km/s (6.4e-6 × rms). Fail: L1 (rang flags the overlapping channel 42 too, CASA only 41), L4 (rel L2 3.7e-2), L6 nearest (WEIGHT_SPECTRUM), L6 linear (DATA 0.35 × rms). Not read: L8 (line image refuses an empty output channel), L12 at 1,000 km/s (contsub 1.0.5 fails on the grid). Not run: L2, L9, T, cost and the COSMOS cut. Table, receipts and leads in [results/l1-line-gate](results/l1-line-gate/README.md).
