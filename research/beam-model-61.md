# Beam model #61: a compact frequency-transformed MeerKAT beam

Issue [#61](https://github.com/gijzelaerr/rang-core/issues/61); branch
`beam-model-61`; stub [proposals/compressed-beam-uhf.md](proposals/compressed-beam-uhf.md)
(its DRAFT protocol is superseded by the frozen protocol below).
Status: **measured 2026-12-05. Outcome by the frozen rule: stage 0 failed
(L), UHF PARTIAL.** The scaled-and-shifted base beam beats katbeam's JimBeam on
held-out frequency blocks in both bands (inner MSD 0.31 × JimBeam's, L and UHF;
every L decision channel, 220 of 224 at UHF) at 247:1, but misses the frozen
0.25 × bar, and it never beats plain interpolation of the full cube. Protocol
frozen before any fitting code (d61cec0b); A1 before the held-out read. Claim class (AGENTS.md): an accuracy and storage claim about a beam
model, scored against the holography; no image or calibration claim. Beam and
pointing calibration (B1-3) stays closed.

## 1. Scope: what exists publicly

| Item | What | Size | Licence | Access |
| --- | --- | --- | --- | --- |
| L-band holography, de Villiers (2023), DOI 10.48479/wdb0-h061 | `MeerKAT_L_band_primary_beam.npz`: Jones `beam` (4 pol, 65 = 64 antennas + array average, 1,024 channels 856-1,711 MHz, 128 × 128 at 0.0625°, ±4°) | 34.9 GB (stored npz, range-readable) | CC BY-NC 4.0 | public HTTP, no account |
| UHF holography, same DOI | `MeerKAT_U_band_primary_beam.npz`: same layout, 1,024 channels 544-1,087 MHz, 128 × 128 at **0.09375°, ±6°** (read 2026-12-05 from the npz headers) | 34.9 GB | CC BY-NC 4.0 | public HTTP, no account |
| S-band holography, same DOI | not read | – | CC BY-NC 4.0 | – |
| B1-0 L product (rang, 2026-10-30) | array average at 1,024 native channels + 64 antennas at 95 product channels | 3.72 GB | derived, CC BY-NC | WSL `~/Github/rang/outputs/b1-20261030-05-holography` |
| katbeam 0.1 (`JimBeam`) | `MKAT-AA-L-JIM-2020` (900-1,650 MHz, 16 tables), `MKAT-AA-UHF-JIM-2020` (550-1,050 MHz, 11 tables); diagonal Jones, co-polar | in the wheel | BSD (Modified) | PyPI; rang selects by band through `rang.meerkat.katbeam_model` |
| eidos 1.1.2 | Zernike/DCT coefficients `meerkat_beam_coeffs_ah_zp_dct.npy` (holography) and `..._em_zp_dct.npy` (EM simulation): **L band only**, no UHF | in the wheel | GPL-3.0 | PyPI |
| GAMBIT (Pashapour-Ahmadabadi et al. 2026, arXiv:2611.26713) | `MortezaPasha/GAMBIT-beam-model` @ `main` (pushed 2026-12-04): **L-band array-average Stokes I only**: base beam 128 × 128 power (131 kB), per-channel scale and l/m shift mean/std for channels 0-899 (43 kB), Zernike coefficients of the base (7 kB); rebuild code in JAX. No fitting code, no UHF, no per-antenna model | 181 kB data | **no licence file** | public GitHub |

Reading of the GAMBIT model (its README and `meerkat.py`, `transforms.py`,
not executed): the beam at channel k on the native 128 grid is
`B(s_k (i - 63.5) + Δm_k + 63.5, s_k (j - 63.5) + Δl_k + 63.5)`, bilinear,
zero outside; `s_k` rises from 0.601 at 856 MHz to 1.110 at 1,607 MHz (about
`f / 1,424 MHz`), shifts in native pixels.

Consequences:

- The data gate of the brief is met without the 34.9 GB file: the UHF array
  average is 0.54 GB by HTTP range reads, and 8 antennas at the 94 product
  channels another 0.39 GB. The L data are already on the host.
- No UHF compact model exists upstream (GAMBIT: "can be added later"); katbeam's
  UHF JimBeam is the only published UHF model.
- GAMBIT has no licence: it is scored as an L-band baseline through rang's own
  reimplementation of the documented transform, reading its `.npy` files with
  `allow_pickle=False`; nothing of it is vendored or installed.
- Any coefficients fitted here derive from CC BY-NC data: they stay in ignored
  `outputs/`; shipping them is an owner decision.

## 2. Frozen protocol (2026-12-05, before fitting)

### Hypothesis

A base power pattern under a per-channel scale and shift,
`P_f(x, y) = B(s_f x + a_f, s_f y + b_f)`, fitted to the array-average Stokes I
holography, reproduces held-out frequency blocks better than katbeam's JimBeam
and the pipeline's Gaussian, at ≥ 100:1 against the Stokes I cube.

### Data and quantity

- Run root `D:\rang\outputs\20261205-beam-model-61\` (L copied from the B1-0
  product, SHA256 checked; UHF fetched by range reads, SHA256 per block in
  its `manifest.json`).
- Quantity: Stokes I power `P = ½ Σ |J_ij|²` of the array-average Jones maps,
  divided by its value at (0, 0) (pixel 64, 64). Coordinates as B1-0:
  `x = margin_deg[col]`, `y = +margin_deg[row]` (flip +1).
- Every arm is normalised the same way: divided by its own value at (0, 0).

### Channels

- Usable range: L channels 0-899 (856-1,607 MHz, the paper's set); UHF all
  1,024 channels.
- Quality mask, fixed: per channel σ_k = 1.4826 · MAD over pixels with
  r > 0.8 · grid half-width of `P_k − ½(P_{k−1} + P_{k+1})`, times √(2/3);
  channels with σ_k > 5 × the median σ, or a non-finite map, are dropped from
  fit and score alike (band-end channels use their one neighbour, times √½).
- Split of the usable channels (index n from the bottom of the usable range,
  N channels):
  - **edge held-out**: n < 16 and n ≥ N − 16 (extrapolation);
  - **interior held-out**: blocks of 32, `b = ⌊n / 32⌋`, with b ≡ 2 (mod 4),
    outside the edges (L: 27 MHz gaps, UHF: 17 MHz);
  - **fit**: everything else.
- Tuning (base resolution, regularisation, the parameter interpolation) uses
  the fit channels only, with blocks b ≡ 0 (mod 4) as an internal validation
  set. The held-out channels are read once, after the fitted model files are
  hashed into the note.

### Arms (all scored as shipped, no refit to held-out data)

- **(a) interp:** linear interpolation in frequency between the nearest fit
  channels on either side (edges: the nearest fit channel). The full-cube
  reference; it tells what the test can discriminate.
- **(b) scaled:** the model above. B on a regular grid; s, a, b per fit
  channel; at other frequencies s, a, b linearly interpolated in frequency
  (edges: linear extrapolation from the nearest 32 fit channels). Fitted in
  Python (alternating sparse least squares for B and per-channel
  least squares for s, a, b). Storage counted: B plus all stored parameters,
  float32.
- **(c) gaussian:** the pipeline's beam (`src/lib.rs` `voltage`): power FWHM
  `1.02 λ / 13.5 m`, centred.
- **(d) jimbeam:** katbeam 0.1, the band's model by `katbeam_model`,
  `½ (|HH|² + |VV|²)`, only inside its table (L 900-1,650, UHF 550-1,050 MHz).
- **(e) gambit:** L only, channels 0-899, rang's reimplementation of the
  released transform (mean parameters, bilinear). **In-sample on every
  held-out channel** (it was fitted on all 900). Its pixel and orientation
  convention is checked on fit channels only (identity, transpose, flips; the
  lowest fit-channel MSD wins) before any held-out read.

### Metrics

Per channel, θ_k = λ_k / 13.5 m in degrees; regions by radius r from (0, 0):

- **main lobe:** r ≤ 0.75 θ_k;
- **inner (primary):** r ≤ 2.5 θ_k, clipped to the grid;
- **full:** the whole 128 × 128 grid.

MSD_k = mean over the region of (P_arm − P_data)². Reported per arm and
channel set: mean MSD over channels; main-lobe error e_k = 99th percentile of
|P_arm − P_data| in the main lobe; χ²/dof at noise 5 σ_k (as the paper;
reported, not gated); compression = Stokes I float32 cube (1,024 × 128² × 4 B
= 67 MB) over the model's stored bytes; evaluation time of one 4,096² map at
one frequency on one core (reported, not gated).

The decision set is the **interior held-out channels inside every gated arm's
range** (L: also inside JimBeam's 900-1,650 MHz; UHF: inside 550-1,050 MHz).

### Decision rule

- **Stage 0, L band** (the method reproduced on the paper's data):
  pass if (b)'s mean inner MSD ≤ 3 × GAMBIT's (in-sample) and ≤ 0.25 ×
  JimBeam-L's on the decision set. If stage 0 fails, UHF is still fitted and
  reported, labelled "stage 0 failed", and its outcome cannot be PASS.
- **Stage 2, UHF** (the claim), on the decision set:
  - **PASS:** inner MSD(b) ≤ 0.25 × inner MSD(jimbeam-UHF); median e_k(b) ≤
    0.01; compression ≥ 100:1.
  - **PARTIAL:** inner MSD(b) < inner MSD(jimbeam-UHF), not all of PASS.
  - **NULL:** inner MSD(b) ≥ inner MSD(jimbeam-UHF).
  - **FAILURE:** main-lobe MSD(b) > main-lobe MSD(jimbeam-UHF).
  FAILURE overrides the others.
- Edge held-out, full-grid and (a)-against-(b) numbers are reported, not
  gated.

### Held-out antennas (secondary, reported, not gated)

The array-average fit (b), without refit, against 8 single antennas (m000,
m008, ..., m056) at the product channels (every 11th native channel) that fall
in interior held-out blocks, beside (c), (d), (e) and the array-average
holography itself at the same channel (the floor for any array-average model).
The array average contains each of these antennas at 1/64. If the day runs
out, this arm is recorded as not run.

### Not claimed

Image or calibration gain; per-antenna or polarised accuracy; validity outside
the holography grid or at elevations other than the holography's.

### A1, 2026-12-05: tuning choice and fitted model hashes (before the held-out read)

- Tuning on fit channels only (validation blocks b ≡ 0 mod 4; 4 rounds;
  lowest mean validation inner MSD): base factor 1 or 2 × the data sampling,
  λ ∈ {1e-4, 1e-3, 1e-2}. Chosen: **factor 2, λ 1e-3** in both bands
  (validation inner MSD L 1.729e-6, UHF 2.950e-6; spread over the grid
  1.73-1.87e-6 and 2.95-3.09e-6).
- Quality mask: L drops 18 channels (0, 1, 3, 4, 10, 13, 92-94, 105, 107,
  112, 117, 118, 124-127); UHF drops 42 (0-32, 37-41, 56, 59, 1,021, 1,022),
  so UHF's bottom edge set is empty (its 16 lowest usable channels are all
  dropped) and its edge held-out set is the top 14 channels.
- Split: L fit 635, interior 221, edge 26; UHF fit 712, interior 256, edge 14.
- Final fits on all fit channels (nash, 2 slots): L 100 s, UHF 112 s.
  `L/scaled_beam.npz` sha256 `45112dbb41b98b9f56bf65a36a564a96c677a92054e77e423152121d0e0dd35d`
  (270,268 B stored as float32); `UHF/scaled_beam.npz` sha256
  `5575ce060bf467b487f3134af7d91817e64498f2c6a4eaaec681f70f37d8be84` (271,500 B).
- GAMBIT convention, fit channels only (every 8th, 80 channels): identity
  orientation, full-grid MSD 5.26e-7 (next best, the transpose, 2.8e-5).
  900 × 5.26e-7 = 4.7e-4, the paper's "0.0005 summed over the band": its
  figure is the per-channel full-grid MSD summed over 900 channels.
- Observation: the channel-difference σ_k is 3-4e-7 (median), about 400 ×
  below the paper's σ_MAD 1.57e-4: the released product is smooth across
  channels, so σ_k is not the measurement noise and the χ²/dof at 5σ_k is
  meaningless (reported only, as frozen).

## 3. Results (single held-out read, 2026-12-05, nash)

Archive: [results/beam-model-61/summary.json](results/beam-model-61/summary.json)
(score summaries, fit and tuning records; per-channel rows and the fitted
models stay in `~/rang-data/outputs/20261205-beam-model-61/` on nash, CC
BY-NC-derived). Commands: `tools/beam_compact_measure.py {tune,fit,score}`
(the code at c477bd09, copied to the run root's `code/`).

Mean MSD over channels (Stokes I, 1 at centre); e99 = median over channels of
the main-lobe 99th-percentile |Δ|.

**L band, decision set (221 interior held-out channels, all inside JimBeam's
table):**

| Arm | main | inner (primary) | full | e99 |
| --- | ---: | ---: | ---: | ---: |
| (a) interp of the cube | 2.28e-6 | 3.40e-7 | 1.41e-7 | 0.0022 |
| (b) scaled (rang) | 2.85e-6 | 1.60e-6 | 5.64e-7 | 0.0029 |
| (c) gaussian | 4.62e-3 | 5.83e-4 | 2.19e-4 | 0.100 |
| (d) jimbeam L | 1.08e-5 | 5.15e-6 | 2.00e-6 | 0.0057 |
| (e) gambit (in-sample) | 2.43e-6 | 1.51e-6 | 4.99e-7 | 0.0031 |

**UHF, decision set (224 interior held-out channels inside 550-1,050 MHz):**

| Arm | main | inner (primary) | full | e99 |
| --- | ---: | ---: | ---: | ---: |
| (a) interp of the cube | 8.28e-6 | 1.19e-6 | 5.43e-7 | 0.0040 |
| (b) scaled (rang) | 8.46e-6 | 3.48e-6 | 1.46e-6 | 0.0051 |
| (c) gaussian | 5.53e-3 | 7.31e-4 | 3.17e-4 | 0.106 |
| (d) jimbeam UHF | 1.21e-5 | 1.11e-5 | 5.15e-6 | 0.0071 |

Decision rule, as frozen:

- **Stage 0 (L): failed.** (b)/(e) inner = 1.06 (bar ≤ 3: met; rang's fit
  matches the paper's released model, which saw these channels); (b)/(d) =
  0.31 (bar ≤ 0.25: missed). GAMBIT's own in-sample model reads 0.29, so the
  paper's model would miss this bar too.
- **UHF: PARTIAL.** Inner MSD (b)/(d) = 0.31 (> 0.25, < 1); main-lobe MSD
  (b) 8.46e-6 < (d) 1.21e-5 (no FAILURE); median e99 0.0051 ≤ 0.01;
  compression 247:1 ≥ 100:1. Stage 0's failure alone would also bar PASS.

Reported, not gated:

- Per channel, (b) beats JimBeam's inner MSD on 221 of 221 L channels and
  220 of 224 UHF channels, and beats (a) on 0 and 1.
- Plain linear interpolation of the full cube across 27 MHz (L) or 17 MHz
  (UHF) gaps is 4.7 × (L) and 2.9 × (UHF) better than (b) in the inner region:
  the released holography is smooth in frequency. The compact model's value is
  storage (270 kB against 67 MB Stokes I, 537 MB Jones per antenna), not
  accuracy.
- Edges (extrapolation): L 26 channels, (b) inner 2.5e-6 (interp 2.5e-6,
  JimBeam 4.4e-6 on its 16, GAMBIT in-sample 2.0e-6). UHF top 14 channels
  (1,080-1,087 MHz): (b) fails, main-lobe MSD 5.7e-4 against interp's
  1.3e-5; linear extrapolation of the scale is wrong there.
- UHF 1,050-1,070 MHz (32 interior channels outside JimBeam's table): (b)
  main 3.3e-4, interp 2.9e-4: the beam changes fast near the top of the band
  and neither follows it.
- Held-out antennas (8 antennas × 20 product channels in interior blocks,
  inside JimBeam's table; no refit), inner MSD: L (b) 2.64e-6, JimBeam 6.11e-6,
  GAMBIT 2.51e-6, the array-average holography itself 9.9e-7 (floor);
  UHF (b) 4.49e-6, JimBeam 1.23e-5, floor 9.8e-7 (the single antennas'
  departure from the array average, which no array-average model removes).
  Per-antenna rankings were not read.
- χ²/dof at 5σ_k: 4e5-3e6, meaningless (A1: σ_k is not the noise).
- Evaluation of one 4,096² map at one frequency, one core (scipy order-1
  `map_coordinates`): 2.18 s (the stub's 0.1 s bound would fail; GAMBIT's
  README gives about 2 s at 8k on 6 cores after its build).
- Fit cost: 100 s (L), 112 s (UHF), 0.83 GB peak, 2 threads.
- *Post hoc (2026-12-05, after the held-out read), JimBeam's orientation:*
  scored on fit channels only (every 8th inside its table: L 75, UHF 87) under
  the 8 orientations used for GAMBIT, the frozen one (identity, flip +1) is
  the best by far in both bands (inner MSD L 5.17e-6, next 8.5e-5; UHF
  9.75e-6, next 8.7e-5; `beam_compact_measure.py orient`), so arm (d) as
  scored is JimBeam at its best orientation.
- The nash run selected JimBeam's models through a local table with the same
  two names as `rang.meerkat.katbeam_model` (the run-root copy had no
  `rang.meerkat`); the tool on the branch now calls `katbeam_model`.

### Reading

- The method is reproduced: rang's alternating least-squares fit equals the
  paper's released L model in accuracy (inner 1.60e-6 held-out against its
  1.51e-6 in-sample), and its full-grid MSD summed over 900 channels
  reproduces the paper's 0.0005.
- Against the published UHF model (JimBeam) it is about 3 × better on held-out
  frequencies and antennas, not the 4 × the frozen bar asked for. The
  paper's "more than 10 ×" against JimBeam is not reproduced: here GAMBIT's
  own released model reads 4 × on the full grid ((e)/(d) = 0.25 at L,
  in-sample); the cause (JimBeam version, region, normalisation or channel
  set) is not established.
- It does not beat the full holography cube interpolated in frequency, so for
  any consumer that may read the cube (or its 0.54 GB array average), the
  cube is the better beam; the compact model only buys size.
- Tested range at UHF: about 561-1,050 MHz (the mask dropped channels 0-32,
  544-561 MHz, so nothing below was scored). Not usable at the band top
  (above about 1,050 MHz) without a better frequency model of the scale.

### Owner decisions

1. Ship nothing, or ship the code only (as on this branch: no coefficients):
   coefficients fitted to the CC BY-NC holography would need the owner's
   licence decision before any wheel or download.
2. Whether a consumer (#11 simulator, a primary-beam step) should use (a) the
   0.54 GB array-average cube fetched at run time, (b) this 270 kB model, or
   (d) JimBeam (already wired by `katbeam_model`).
3. Whether to ask GAMBIT's authors for a licence (their repository has none).
   `beam_compact.gambit_power` re-expresses their documented zoom-and-shift
   formula (about 10 lines, read from their `transforms.py`) as a comparison
   control inside the package; move it into the tool or drop it if the owner
   prefers nothing derived from an unlicensed repository in the package.

## Data downloads (this task)

| What | Source | Size |
| --- | --- | ---: |
| UHF array average (1,024 ch) + 8 antennas × 95 product channels, range reads | `archive-gw-1.kat.ac.za/.../wdb0-h061/data/MeerKAT_U_band_primary_beam.npz` | 0.93 GB (twice: glacier and nash) |
| L array average + 8 antennas, range reads (nash; glacier copied from the B1-0 product) | `.../MeerKAT_L_band_primary_beam.npz` | 0.93 GB |
| GAMBIT L data (`beam_mean.npy`, `transformations.npy`, `zernike_coeffs.npz`) at commit in `gambit-data/commit.txt` | `raw.githubusercontent.com/MortezaPasha/GAMBIT-beam-model` | 181 kB |

Array-average SHA256 agree across hosts and with B1-0's manifest (L
`7350498b…`, UHF `31be2156…`).
