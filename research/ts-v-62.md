# TS-V: Stokes V light curves, with the TRON IV burst as a real-data control

Issue #62 (gijzelaerr/rang-core), v0.6.0, done when "frozen and read"
([roadmap.md](roadmap.md)). Builds on #9's light curves
([ts-p1.md](ts-p1.md), met under protocol 3, section 16; dynamic spectra
[ts-p2.md](ts-p2.md); unit weights [ts-p3.md](ts-p3.md),
[ts-p4.md](ts-p4.md)) and on the stub
[proposals/stokes-v-lightcurve-tron4.md](proposals/stokes-v-lightcurve-tron4.md).
Branch `ts-v-62`, host glacier. Written 2026-12-04.

**Status 2026-12-04: step 1 implemented and measured (section 10). As
frozen, step 1 is met on simulation.** Every gate passes on `tsv-held`, read
once, for both arms: WSClean `-pol V` snapshots to 5.6e-7 of the peak, the
WSClean pixels to 4.5e-6 σ_V, the NumPy DFT to 4.5e-12 σ_V, no V bias (at
most 0.094σ against 0.141), and every bright V pulse is recovered with its
sign. Stokes I outputs are byte-identical to main's. **Step 2 (the TRON IV
read) is frozen and not read: the data need a download and a SARAO archive
search (owner), so #62's "frozen and read" is not met.**

Status at freeze (commit 55d9bd0c): proposed, nothing built or measured,
committed before any code that tests it. Later changes are dated amendments
in section 9, labelled post hoc when they could have seen a result.

## 1. Hypothesis and claim

- **Step 1 (simulation).** `rang-core lightcurve --stokes V` gives Stokes V
  light curves and dynamic spectra that agree with WSClean 3.7 `-pol V
  -intervals-out [-channels-out]` and with an independent NumPy DFT within the
  tolerances #9 froze for Stokes I, on an MS with cell flags on single cross
  hands, FLAG_ROW rows, unequal XY and YX weights and V of both signs; the
  injected V is recovered without bias, an unpolarised transient gives no V,
  and the Stokes I outputs do not change.
- **Step 2 (real data, one blind read).** On the SMGPS block that holds the
  TRON IV burst of PM J14111−6155, calibrated by `rang-core run`, the Stokes V
  light curve shows the published burst (section 6).
- **Not claimed:** novelty, speed, or any statement about the star. TRON's
  result is the state of the art and is literature only; no TRON code is
  public.

## 2. Product definition (`--stokes`)

- **Option.** `rang-core lightcurve ... --stokes {I,V}`, default `I`;
  `light_curves(..., polarization="I")` in Python. Any other value is refused.
- **V.** WSClean 3.7's `-pol V` for linear feeds, as gemclean already ports
  it (`core/src/gemclean/stokes.rs`, `cell`, research/g9-stokes.md):
  `V = −i (XY − YX) / 2`, weight `min(4 w_XY, 4 w_YX)`, zero when either hand
  is flagged or not finite, the value zero where it is not finite. FLAG_ROW
  rows weigh zero, as for I. With `--weights unit` each correlation weighs 1
  (so every unflagged V cell weighs 4), as for I.
- **Kernel.** A Rust binding `rang._core.lightcurve_stokes` that forms the
  cells by calling `gemclean::stokes::cell` (no second copy of the rule);
  Python only orchestrates. Every downstream step (the DFT kernels, the
  snapshot, σ_meas, candidates, `--channels-out`, the outputs) is the I path
  unchanged, fed with V cells.
- **Outputs.** As P1/P2; `settings.polarization` is `"V"` (it was always
  written, as `"I"`); FITS snapshots carry `STOKES` = 4 (`CRVAL4`).
- **I unchanged.** With the default, every output is byte-identical to main's
  (gate V0).

## 3. Oracles

- **O-DFT:** float64 NumPy in the scorer (`examples/ts_v_measure.py`), from
  its own V and weights formed from the correlations, FLAG and FLAG_ROW
  (independent of the Rust binding).
- **O-WSC:** WSClean 3.7 (`rang-wsclean-native:3.7`, Docker in glacier's
  WSL, ext4 copy, no network), `-gridder wgridder -wgridder-accuracy 1e-6
  -no-min-grid-resolution -weight natural -pol V -niter 0 -intervals-out 450
  [-channels-out 16] -data-column RESIDUAL_DATA`, 1024² at 2″ (positions lie
  within 0.25°). Two runs per arm: `-channels-out 1` (V1, V2c) and
  `-channels-out 16` (D2). Script `tools/oracles/ts-v/wsclean_v.sh`.
- **FLAG_ROW fold (#62's comment, ts-p1.md 16.2, 16.9).** WSClean 3.7 reads
  only FLAG, so its copy has `FLAG[r, :, :] |= FLAG_ROW[r]`, written by
  `tools/oracles/ts-p1/fold_flagrow.sh` (python-casacore in
  `rang-o-casa:6.7.6.14`), with `unit` for arm U (WEIGHT_SPECTRUM := 1).
  **Fact registered before any image:** the folded count is above zero and
  equals the unflagged cells in FLAG_ROW rows counted on D:
  (`research/results/ts-p1/frcount_flagrow.py`); otherwise the run stops.

## 4. Data, step 1

`examples/ts_v_sim.py`, built on `ts_p2_sim.py` (ts-p2.md 4.1): 64
antennas, 64 channels over 856-1712 MHz, 450 × 8 s on SIM-TARGET, static sky
(I and linear polarisation) in DATA and exactly in MODEL_DATA,
CORRECTED_DATA = sky + transients + noise, DATA = CORRECTED_DATA × 2e^{0.7i},
RESIDUAL_DATA = CORRECTED_DATA − MODEL_DATA for WSClean only, the last 4
channels flagged in every row (an empty group at M = 16), positions on pixel
centres of the 2″ grid within 0.25°. Changed from tsp2, each to give V teeth:

- **V injections.** Each transient has Stokes I `a(t) f(ν)` as tsp2 and
  `V = p · I`, written as XX += I, YY += I, XY += iV, YX −= iV
  (`simtruth.stokes_coherency`'s convention). Amplitudes a(t) are in units of
  the frozen σ_snap (I) as tsp2, so V is in the same Jy.
- **Fractions p.** Dev: A +1.0, B −1.0, C +0.6, D −0.6, E 0 (unpolarised:
  the I→V leakage control), F none. Held-out: from the layout seed after
  tsp2's draws, |p| uniform in [0.3, 1.0] with a random sign for A-D; E 0.
- **Unequal cross-hand weights.** w_XX, w_YY as tsp2; w_XY ∝ g_X(a1) g_Y(a2),
  w_YX ∝ g_Y(a1) g_X(a2) with tsp2's per-antenna, per-hand factors, so
  min(4 w_XY, 4 w_YX) differs from the I rule. Noise per correlation as
  1/√w.
- **Cell flags on the cross hands.** As tsp2 (3 % all, 2 % XX, 2 % YY,
  channel 10) and 2 % XY only, 2 % YX only.
- **FLAG_ROW** on 2 % of rows with their cells left unflagged (tsp1-held2's
  rule).
- **σ per cell, per arm.** σ_V,k,g = √(Σ w_V² var_V) / Σ w_V over the cells of
  interval k and group g actually used, var_V = (1/w_XY + 1/w_YX)/4, with the
  arm's weights (M: MS weights; U: unit). σ_V,k likewise over the band.
  Written to the truth for both arms.
- **Seeds** (`rang.simtruth.SEEDS`, keys jones (unused), sky, noise, layout,
  rfi (unused), flags, weights): `tsv-dev` 20266201-07, `tsv-held`
  20266211-17. `tsv-held` is generated after the code freeze and read once.

## 5. Arms, gates and frozen tolerances, step 1

Each run: `rang-core lightcurve MS --field 3 --positions <case>.positions.csv
--size 1024 --scale 2asec --channels-out 16 --stokes V --fits --out ...`.

| Arm | rang | WSClean copy |
| --- | --- | --- |
| M | `--weights ms` | folded |
| U | default (`unit`) | folded, WEIGHT_SPECTRUM := 1 |

σ below is the truth's σ_V of the arm (section 4). Every gate applies to both
arms.

| ID | Quantity | Bound |
| --- | --- | --- |
| V0 | `rang-core lightcurve` default (I), this branch against main's code, on `tsv-dev` (arm U settings, with `--channels-out 16`) | `lightcurve.csv`, `dynspec.csv` byte-identical; `lightcurve.json` identical except `seconds` and `ms` |
| V1 | rang V snapshot against WSClean `-pol V -intervals-out 450`, every interval | L∞ ≤ 1e-5 × max \|WSClean\| |
| V2a | band DFT flux against O-DFT | \|Δ\| ≤ 1e-3 σ_V,k |
| V2b | snapshot pixel against band DFT (pixel centres) | \|Δ\| ≤ 1e-3 σ_V,k |
| V2c | band DFT against the WSClean pixel (V1 run) | \|Δ\| ≤ 1e-3 σ_V,k |
| D1 | DFT cell (k, g, s) against O-DFT | \|Δ\| ≤ 1e-3 σ_V,k,g |
| D2 | DFT cell against the WSClean `-channels-out 16` pixel | \|Δ\| ≤ 1e-3 σ_V,k,g |
| D4 | weighted mean over groups against the band flux | \|Δ\| ≤ 1e-6 σ_V,k |
| D5 | the empty group | NaN in CSV, null in JSON |
| V3 | per source A-F, band: mean over 450 intervals of (flux − expected)/σ_V,k; expected = Σ_Y V_Y(t) B_t(X, Y) with V weights | \|·\| ≤ 3/√450 (0.141) |
| V3b | reduced χ² of the same | within 1 ± 3√(2/450) |
| D3 | per source, mean over its finite cells of (flux − expected)/σ_V,k,g | \|·\| ≤ 3/√N_cells |
| V3d | every injected pulse with peak \|V\| ≥ 7 σ_V (median over k): at each interval with \|V\| ≥ 7σ, flux/σ_V,k ≥ 4 with the truth's sign | all pass |
| V3e | leakage: E (I only, mean I 5-20 σ) | covered by V3, V3b with expected 0 |

**Teeth checks** (each must show the difference it is meant to show, or the
reading is void; reported for dev and held-out, arm M):

- **FLAG_ROW:** rang with FLAG_ROW ignored against the folded WSClean V1/V2c
  run is above the V2c bound.
- **Sign:** the scorer's V with the opposite sign, +i (XY − YX)/2, against
  the WSClean pixels fails D2 (above its bound).
- **Weights:** V cells weighted by the I rule, min(4 w_XX, 4 w_YY), against
  O-DFT fail V2a (arm M only; on arm U both rules give 4).

**Cost (reported, not gated).** V run wall time against the I run on the same
MS and settings, shared host; the stub's 2× bound is reported against.

## 6. Step 2: the TRON IV burst (frozen here, not read)

**Published facts** (Ramaila, Smirnov et al. 2026, MNRAS Letters accepted,
[arXiv:2611.23447](https://arxiv.org/abs/2611.23447), read 2026-12-04 from
the HTML full text):

- SMGPS, proposal ID **SSV-20180721-FC-01**, L band 856-1712 MHz, 4k
  channels, 8 s dumps; shallow mosaics of about 3 min per pointing in a
  9-pointing hexagon, about 7 h per block; tile 16.
- The burst is in **scan 74, 2018-12-01 07:11:23-07:14:19 UTC**, peak
  midpoint **07:14:11 UTC**; scan 75 follows about 24 s later with the star
  far off-axis (no detection). The paper also calls the burst ≳ 20 min
  long, against "minute-long" in the abstract and in the stub.
- Stokes I peak **7.7 ± 0.1 mJy** in TRON's 8 s images (whether primary-beam
  corrected is not stated); up to 100 % **right-handed** circular
  polarisation (IAU); linear polarisation < 10 % (3σ) at the peak.
- Dynamic spectrum: emission about 300 MHz wide centred near 1.3 GHz, upper
  cut-off drifting from about 1.65 to about 1.50 GHz, lower edge near
  1.35 GHz.
- Calibration by CARACal, including polarisation calibration; calibrators
  not named.
- Data availability: raw data public in the SARAO archive under the proposal
  ID. **Capture block ID: not stated.** Position: not given as coordinates;
  the 2MASS name J14110874−6155469 gives 14:11:08.74 −61:55:46.9 (J2000,
  2MASS epoch).

**Data need (owner).** The block is not on glacier or D:. Fetching it is a
new download (owner approval) and finding its capture block ID needs the
SARAO archive search (the owner's token). Size not checked: the full block
at 4k channels and 8 s is of order 1 TB (64 antennas, 4 products, about 7 h,
an estimate); a glacier-sized cut is scans 74 and 75, the block's flux,
gain and polarisation calibrator scans, all 4,096 channels (or 1,024 by
averaging 4, set before the read), of order 50-100 GB (estimate). Nothing is
sent to SARAO, CASA or NRAO by this task.

**Settings, frozen now.** Calibration: `rang-core run` with the
polarisation chain as the UHF gate's 3b uses it (KCROSS and Xf from the
block's polarisation calibrator, Df from its unpolarised calibrator), on the
cut; then `rang-core image` writes MODEL_DATA. Position: Gaia DR3's position
of the star propagated to 2018-12-01 if it has proper motion, else the 2MASS
position; recorded before the read. `rang-core lightcurve --stokes V` and
`--stokes I`, both `--channels-out 16`, at that position and at a control
position 60″ north, on scans 74 and 75, `--size 2048 --scale 2asec`, default
weights. σ_V,k is the V snapshot's σ_meas,k (1.4826 MAD of the image).

**Outcomes (named before any read).**

- **Not readable:** the block cannot be fetched; or it has no scan of a
  polarisation calibrator with which KCROSS/Xf solve; or at the brightest V
  interval |U| > |V| at the position (V rotated into U by an unsolved
  cross-hand phase; a U run is made only for this check). Step 2 is then
  recorded as not read, and #62's "read" is not met.
- **Null:** readable, and no interval of scan 74 has |V| ≥ 5 σ_V,k at the
  position.
- **Met:** all of R1-R4.
  - R1: some interval of scan 74 has |V| ≥ 5 σ_V,k at the position.
  - R2: the interval of largest |V| lies within ±2 intervals (16 s) of
    07:14:11 UTC.
  - R3: at that interval |V| / I ≥ 0.7, I from the `--stokes I` run.
  - R4: at that interval the highest group with |V| ≥ 3 σ (σ the group's
    1.4826 MAD over scan 74 at the control position) has its centre within
    1.40-1.75 GHz.
- **Not met:** R1 passes and any of R2-R4 fails; the failing gate and its
  number are recorded.
- **Reported, not gated:** peak V and I in mJy against 7.7 mJy (PB
  convention unstated); the sign of V (right-handed is V > 0 in IAU; whether
  the archive MS and rang's chain follow IAU for MeerKAT's feeds is not
  verified here, so the sign does not gate); scan 75; V1/V2c parity against
  WSClean `-pol V` on the calibrated cut (step 1's bounds with σ_meas); the
  dynamic spectrum.
- Step 1 does not test the calibration chain's cross-hand phase; R1-R4 do,
  together with the product.

## 7. Decision rule, step 1 (named before any result)

- **Met on simulation:** every gate of section 5 passes on `tsv-held` for
  both arms, after passing on `tsv-dev`, with the fold fact of section 3 and
  the three teeth checks as registered.
- **Fails on dev:** a fault in the oracle scripts, the scorer or the new
  product code is fixed and dev is rerun; each attempt is logged in section 10.
  The held-out set is generated only after the last dev pass, from the code
  freeze commit.
- **Not met:** any gate fails on `tsv-held`. The gate and its numbers are
  recorded; no bound changes; a retry needs new seeds and a dated amendment.
- **Oracle mismatch:** if V1, V2c or D2 fail because WSClean's V convention
  (sign, weight or FLAG handling) differs from section 2's, it is recorded as
  not met (oracle mismatch) with the measured difference.
- #62 is "frozen and read" only when step 2 is read; step 1 alone is
  reported as such.

## 8. Order, bookings, cost

1. This note (commit).
2. Code: the binding, `--stokes`, `ts_v_sim.py`, `ts_v_measure.py`,
   `tools/oracles/ts-v/wsclean_v.sh`, SEEDS, tests; quick check PASS; commit
   = the code freeze (a dev fix moves the freeze; recorded).
3. Dev (`tsv-dev`): generate; V0; fold and count; arms M and U (rang, two
   WSClean runs each); scoring with teeth.
4. `tsv-held` once: generate, fold and count, arms M and U, scoring.

Bookings under the main checkout's `tools/heavy_lock.py`, shared: simulation
4 slots 8 GB; each lightcurve 4 slots 8 GB; each WSClean `-j 4` 4 slots 8 GB
(Docker in WSL, run from Windows inside the Windows lock); copies and folds
2 slots 8 GB; scoring 4 slots 8 GB. MSes in `D:\rang\tmp\20261204-ts-v-62`;
WSClean copies and images on WSL ext4 under `~/Build/tmp/20261204-ts-v-62`,
one set at a time (about 8.5 GB per copy, 32 GB per `-channels-out 16` run,
the images deleted after scoring); D: kept above 150 GB free. Both scratch
trees are removed at the end; compact scores go to
`research/results/ts-v-62/`. Wall times in [tool-timings.md](tool-timings.md),
host glacier, shared.

## 9. Amendments

None.

## 10. Measured result

### 10.1 Code, order and run paths

- Note frozen at `55d9bd0c`; code freeze `cc159dc8` (quick check PASS;
  branch CI `tests` and `docs` green on `cc159dc8`). The first quick check
  failed on formatting (cargo fmt, ruff) and on four new tests: three where
  the scorer's V3d met no pulse in a shortened test simulation (a guard was
  added) and one NaN-unsafe list comparison in a test. All were fixed before
  the freeze commit.
- Before the freeze, a 20-interval smoke simulation (16 antennas, 16
  channels) checked the oracle scripts end to end against WSClean. It read
  `all_pass: false` only because V3d had no pulse within 20 intervals
  (V1 2.8e-7, V2c 2.1e-7σ, D2 3.3e-7σ, all teeth shown). It was deleted and
  is not a gated reading.
- **Extension.** The `tsv-dev` light-curve runs and the first V0 branch run
  (16:25-16:30Z) ran on the extension of the first quick check, built from
  the same Rust and Python logic as `cc159dc8`. The source changed only by
  formatting and by test and scorer fixes; `python/rang/lightcurve.py` and
  the binding's logic is the same. The V0 branch run was repeated on the
  freeze's extension after the held-out read (`V0-branch-freeze`), with
  byte-identical CSVs. Every `tsv-held` output used the freeze's extension.
- Dev passed on its first full attempt (no dev fix, no amendment). Its
  scores were committed (`3bf320c5`) before `tsv-held` was generated, and
  `tsv-held` was read once.
- The fold fact of section 3 was checked by reading the receipts after the
  runs; the driver had no automatic stop on it. It holds on both sets
  (10.2).
- The FLAG_ROW teeth check compares WSClean with the scorer's NumPy V with
  FLAG_ROW ignored, not with the product run with FLAG_ROW ignored as section
  5 words it. V2a shows the two agree to 3.5e-12σ.
- Run paths: `D:\rang\tmp\20261204-ts-v-62\` (MSes, light-curve outputs,
  scores, logs); WSClean copies and images on WSL ext4 under
  `~/Build/tmp/20261204-ts-v-62`. Both removed after archiving. Driver
  `research/results/ts-v-62/run_case.sh`; compact archive
  [results/ts-v-62/](results/ts-v-62/) (scores, truths, positions,
  provenance, fold and count receipts, WSClean timings, `summary.txt`).
- Recorded departures: the dev WSL copies' `fold.txt` and WSClean
  `timing.txt` were deleted by a shell-quoting slip before they were copied;
  their contents (fold counts) had been printed and are in
  `tsv-dev.fold.txt`, and the WSClean wall times are in
  `tsv-dev.timings.txt` (peak memory of the four dev WSClean runs is lost).
  The held-out receipts were copied by a separate script after the driver's
  copy step failed on the same quoting; nothing else was affected.

### 10.2 Facts and teeth

| Check | tsv-dev | tsv-held |
| --- | --- | --- |
| FLAG_ROW rows | 18,162 | 18,244 |
| entries folded by `fold_flagrow.sh` (both arms) / counted on D: | 4,071,011 / 4,071,011 | 4,090,049 / 4,090,049 |
| teeth, FLAG_ROW ignored against folded WSClean (V2c form), M / U | 0.48σ / 0.59σ | 0.48σ / 0.51σ |
| teeth, opposite sign against WSClean groups (D2 form), M / U | 24.8σ / 23.4σ | 33.4σ / 32.1σ |
| teeth, I weight rule against O-DFT (V2a form), M | 1.39σ | 1.45σ |

Every teeth check exceeds its 1e-3σ bound by a factor of at least 480, so
the readings stand. Held-out fractions p: A −0.88, B −0.81, C +0.54,
D +0.97, E 0.

### 10.3 Gates (σ = the truth's σ_V of the arm; V1 relative to the WSClean peak)

| Gate | Dev M | Dev U | **Held-out M** | **Held-out U** | Bound |
| --- | --- | --- | --- | --- | --- |
| V0 | byte-identical | (same run) | – | – | identical |
| V1 | 5.5e-7 | 5.4e-7 | **5.6e-7** | **5.6e-7** | 1e-5 |
| V2a | 1.9e-12 σ | 1.8e-12 σ | **2.8e-12 σ** | **3.5e-12 σ** | 1e-3 σ |
| V2b | 2.2e-6 σ | 1.9e-6 σ | **4.6e-6 σ** | **4.0e-6 σ** | 1e-3 σ |
| V2c | 1.1e-6 σ; pixels equal | 1.4e-6 σ | **4.5e-6 σ; pixels equal** | **2.1e-6 σ; pixels equal** | 1e-3 σ |
| D1 | 3.0e-12 σ | 3.0e-12 σ | **4.5e-12 σ** | **4.4e-12 σ** | 1e-3 σ |
| D2 | 9.5e-7 σ | 9.5e-7 σ | **1.9e-6 σ** | **2.2e-6 σ** | 1e-3 σ |
| D4 | 8.2e-15 σ | 8.9e-15 σ | **8.8e-15 σ** | **7.5e-15 σ** | 1e-6 σ |
| D5 | group 15 null/nan | same | **same** | **same** | null/nan |
| V3, max \|bias\| | 0.084σ (D) | 0.104σ (D) | **0.070σ (B)** | **0.094σ (B)** | 0.141σ |
| V3b, range over A-F | 0.90-1.11 | 0.90-1.09 | **0.89-0.93** | **0.87-0.97** | [0.80, 1.20] |
| D3, max \|bias\| | 0.026σ (D) | 0.026σ (D) | **0.019σ (B)** | **0.023σ (B)** | 0.037σ |
| V3d | 6 pulses, lowest signed S/N 7.9 | 6, 7.1 | **6 pulses, lowest 5.9** | **5 pulses, lowest 7.2** | ≥ 4, truth's sign |

- V0 (dev, `--channels-out 16`): with `--no-images`, branch against main,
  `lightcurve.csv` and `dynspec.csv` byte-identical, `lightcurve.json` equal
  but for `seconds` and `ms`; with images and `--fits` at the default (unit)
  weights, the same, and all 450 FITS snapshots byte-identical
  (`tsv-dev-V0.sha256`).
- E, the unpolarised transient (I mean 10σ on dev, held-out amplitude from the
  seed), gives V within noise: V3 0.001-0.069σ, V3b 0.93-1.01. No I→V leak.
- V3d counts differ between arms because σ_V,U is larger (unit weights;
  median σ_V 6.8e-5 Jy for M, 7.6e-5 Jy for U on `tsv-held`), so held-out B
  (peak 7.5σ_M) falls below 7σ_U.
- WSClean's V images carry `CRVAL4` = 4, as rang's FITS snapshots now do.

### 10.4 Cost (reported, shared host, glacier, 4 slots)

`rang-core lightcurve` wall time (`seconds.total`), V against I on the same
MS and settings (`--size 1024 --scale 2asec --channels-out 16 --fits`): dev
70.3/62.0 s (M, 1.13×), 69.9/66.0 s (U, 1.06×); held-out 60.4/60.2 s (1.00×),
62.9/62.4 s (1.01×). Within the stub's 2× bound. WSClean 3.7 `-pol V -j 4`:
66-79 s per `-intervals-out 450` run and 501-609 s per `-channels-out 16`
run.

### 10.5 Outcome (section 7)

- **Step 1: met on simulation.** Every gate of section 5 passes on
  `tsv-held` for both arms, after passing on `tsv-dev`, with the fold fact
  and all three teeth checks as registered. `tsv-held` is now spent.
- **Step 2: frozen, not read** (section 6). The SMGPS block with scan 74 of
  2018-12-01 (proposal SSV-20180721-FC-01) is not on glacier, D: or any
  other local disk, and its capture block ID is not public. Fetching it
  needs the owner's approval, and finding it needs the owner's SARAO
  archive search. Under section 7, #62's "frozen and read" is **not met**
  until step 2 is read.
- What step 1 shows: rang's Stokes V light curves, snapshots and dynamic
  spectra equal WSClean 3.7's `-pol V` and the exact DFT on an MS with
  single-hand cross flags, unequal cross-hand weights, FLAG_ROW folded into
  the oracle's FLAG, and V of both signs. What it does not show: anything
  about real cross-hand calibration (leakage, X-Y phase), which step 2
  tests; a real MS whose FLAG_ROW rows are not also flagged per cell still
  differs from WSClean, as for I (ts-p1.md 16.11).

## 11. For the coordinator

- Owner item: approve the TRON IV fetch and find the capture block (SARAO
  archive search under SSV-20180721-FC-01, the block holding scan 74 of
  2018-12-01, 07:11:23-07:14:19 UTC). Size not checked: about 1 TB for the
  whole block at 4k channels (estimate); a glacier-sized cut of scans 74-75
  plus the block's calibrator scans is about 50-100 GB (estimate). Step 2
  then runs as frozen in section 6.
- Section 6, R3, open before the read: `rang-core image` may clean the star
  into MODEL_DATA during the burst. I is then partly subtracted from the
  residual while V is not (the model is Stokes I), so |V|/I from residual
  light curves would overstate the fraction. Before step 2 is read, a dated
  amendment should fix how I is read: with `--no-model` on a
  CORRECTED_DATA cut, or with the star masked out of the model.
- `--stokes V` ships with `I` as the default (V0: outputs unchanged). The
  full local check and `wheels` are left to the merge check.
