# Speed research: faster calibration, imaging and development loop (2026-11-30)

Status: **research note, nothing built.** Branch `speed-research` from `main`
`5191b699`. No production code, no measurement run. Every figure is marked
**[M]** (measured: read from a run's own files) or **[E]** (estimated here
from those figures, code reading or the literature). An estimated saving is not
a result. Each proposal that ships needs its own proposal note, frozen before
the code, as AGENTS.md requires (`propose-and-measure`).

Scope boundary: the branch `run-speed` (its proposal `research/run-speed.md` on
that branch, `41a14529`) already covers three items: H1 (the duplicate image),
H2 (solves on one core) and H3 (multiscale minor-loop and resync thread
scaling). They are cited here and not repeated. Where a finding below falls
inside H2 or H3, it is marked **→ run-speed** for the coordinator to pass on.

## 1. What the profile says

### 1.1 Stage walls, run D

Sources: UHF gate run D, nash, 0.4.0 wheel, read-only, under
`nash:~/rang-data/outputs/uhf-gate-20261126/D/`. The files are
`1752418159.ms.rang-run/state.json`, `selfcal/summary.json`,
`selfcal/ILTJ153010/round-1/{image-report.json,gemclean.log}`,
`calibrate/*` (table mtimes), `R/chain-guard.jsonl` (CPU samples) and
`R/chain-steps.log`.

| stage | wall [M] | what is inside |
| --- | ---: | --- |
| flag | 4,890 s | |
| calibrate | 38,991 s | see 1.3 |
| apply | 2,991 s | |
| image | 28,105 s | the same bytes as selfcal round 1 (run-speed H1) |
| selfcal round 1 | 43,443 s | image 28,587, model 2,650, solve 10,742 (14 iterations, Sp solint 120 s, 878,850 rows), apply 1,464 |
| selfcal round 2 | 38,405 s | image 23,298, model 2,544, solve 11,110 (17 iterations), apply 1,453 |
| final image | 23,741 s | |
| **total** | **182,501 s = 50.7 h** | the brief's "~59 h" counts the final image twice; state.json gives 50.7 h |

The run has four GeMClean images totalling 103.7 ks [M], 57 % of the run.
After H1 there are three, totalling 75.6 ks.

### 1.2 Inside one image (round 1, 6,144² at 3″, 8 channels out from 1,024 read, joined, 2-term fit, auto-mask 5, auto-threshold 3, mgain 0.9)

These are [M], from `image-report.json` and `gemclean.log`:

- **Phases:**
  - read 612 s, weights 94 s, PSF and beams 661 s;
  - minor 19,756 s, resync 6,222 s, major (gridding) 891 s;
  - write 87 s; wall 28,584 s at 32 threads;
  - peak RSS 68.6 GB.
- **Multiscale:**
  - 10 scales, not 8: 0, 10, 20, 40, 81, 162, 323, 646, 1,293 and 2,585 px. The last two take **0 components**.
  - 1,076 sub-minor loops for 472,250 components, so 439 components per loop.
  - **32,821 convolutions**, **3,430 scale convolvers built** and **745 twice-convolved PSF sets built** for 10 scales.
- **Cycle ends** (from the log): 1,973 s, 10,365 s, 16,745 s, 22,380 s and 27,124 s. Cycles 3 to 5, which add 430k of the 472k components, take 16.8 ks of 27.1 ks.

### 1.3 Calibrate: solver time or I/O?

These are [M]: the table mtimes, with the CPU rate from `chain-guard.jsonl`
(tree CPU-s over wall-s, local time):

| window | cores | what (from the code, see below) |
| --- | ---: | --- |
| 19:05-19:30 | 1.0 | MODEL_DATA column set-up (ensure_column fills every row) [E] |
| 19:30-21:50 | **32** | lsm prediction of 1934-638, 7,779 components (brute-force f64 DFT) [E: inferred from timing and code; the stage has no per-step timer] |
| 21:50-22:50 | 1.0 | K |
| -23:50 | 1.1 | G |
| -00:51 | 1.1 | B |
| -01:15 | 1.2 | Gsec |
| -02:03 | 1-9 | F |
| -02:51 | 1.3 | Gpol |
| -03:07 | 1.4 | Kcross |
| -03:26 | 1.6 | Xf |
| -05:55 | 1.6-1.9 | Df (2.5 h) |

**Verdict:** the 10.8 h calibrate is **not solver arithmetic**. It splits
into about 2.3 h of model prediction at 32 cores (≈74 core-hours) and about
8 h of steps at about one core. The steps are bound by serial I/O and NumPy
preparation. The evidence is in the code (traced 2026-11-30):

- **B and Df ran at about one core** although their Rust kernels are
  rayon-parallel over interval × channel (≥4,096 jobs):
  - B: `core/src/cal/diag.rs:777-784`, with `freq_bin = arange(nchan)` in `python/rang/cal_gain.py:985`;
  - Df: `core/src/cal/leakage.rs:388-392`.
  
  A solver-bound B or Df would have used all 32 cores.
- **Everything around the kernel is serial:**
  - Reads go through rang's Rust reader (`core/src/ms.rs:2158` `read_rows`), which has no rayon and is called once per chunk.
  - Preparation is single-threaded NumPy, per chunk and per pass. `_Field.prepare` (`cal_gain.py:789-837`) and `_kernel` (`cal_gain.py:380-448`) do dtype and contiguous copies, an argsort reorder of all four arrays and the minblperant mask.
- **D's path.** D ran with `calibrate.average_time` and `average_freq` on (`cfg/uhf-dev.yaml`). Each chunk is read at full resolution (4,096 channels) and averaged in serial NumPy (`cal_chunks.py` `load_averaged`, ~279-459; `cal_gain.frequency_averaged`, `:865`), except for per-channel terms (B, Xf, Df), which `average_freq` refuses (`cal_gain.py:977-978`). The kernel then sees averaged rows, which makes the arithmetic even smaller relative to the read.
- **Passes per step** ([E]: the default code path, as traced; not confirmed for D's averaged path, where each step's pass count needs P0-style timers):
  - The chunked replay's pass 1 always runs `max_iterations` (`cal_chunks.py:711`, `STOP_OFF = 2.0` at `:48`). Pass 2 then re-reads every chunk (`:736`).
  - B adds a whole-row weight pass (`cal_chunks.py:184-210`).
  - Df makes three gauge passes, then the solve pass (`cal_chunks.py:789-847`, `cal_pol.py:1463-1482`).
  - Each pass reads about 21 B per cell: DATA, MODEL_DATA, weights and FLAG.
- **K, G and Gsec** are parallel only over solution intervals (`diag.rs:54-57`, `delay.rs:53`). There the kernel may matter too, so one py-spy profile of a chunk decides.
- **The lsm prediction** is a per-component, per-row, per-channel `sin`/`cos` in f64, with no channel recurrence (`core/src/predict.rs:168-217`). It is parallel over blocks of 8 rows.
- **The selfcal solve:**
  - The record [M] gives 14 iterations, `time_bins` 4 (2 per scan), `freq_bins` 1 and 878,850 rows in 10.7 ks. With one chunk, 10.7 ks is about 760 s per iteration. If the replay applied (several chunks), the cost is 50 + 15 sweeps, about 165 s per sweep. Either way it is a data-volume cost, not arithmetic.
  - **Only 4 solution intervals.** The kernel's parallel axis is the interval (`diag.rs:777-784`), so this solve can use at most 4 cores whatever the thread count.
  - The streamed path (`cal_stream.py:151-186`) re-reads a scratch file on every iteration through one `BufReader` (`core/src/cal/diag_stream.rs:158-172`), with per-block parallelism only (`:249`). The solve record has no `streamed` key (checked 2026-11-30), so that path is not shown to have run.
- **Parallel knobs:**
  - The defaults are `data.processes = 1`, `memory_limit_gb = 8` and `chunk_rows = null` (`core_config.py:153-198`).
  - `processes > 1` reaches only the replayed solves and separate fields. It does not reach single-field Df, Xf, Kcross, F or the selfcal solve (`cal_chain.py:676-677`, `cal_chunks.py:646-655`).

All of this is H2 territory **→ run-speed**. Sections 2 and 3 add what H2
does not cover: the model prediction, early averaging and the selfcal data
volume.

### 1.4 Why the minor loop is slow (code reading, `core/src/gemclean/multiscale.rs`, `core/src/gemclean.rs`)

- **Every scale convolution is a real FFT pair on the 2n grid** (12,288² for 6,144²).
  - `Run::convolve` (multiscale.rs:592) uses `Convolver::new(n, embed_kernel(..))` (gemclean.rs:197), which always pads to 2n.
  - A linear convolution with a K-pixel kernel needs only n + K − 1. The useful kernels here are 13 to 649 px, so a grid of about 6,912² would do: **3.2× fewer FFT points** [E].
  - WSClean pads by 1.1 (`-multiscale-convolution-padding`).
- **The per-scale caches hold one item each.**
  - `CACHE_BYTES = 2e9` (multiscale.rs:358). The code budgets a convolver at `3·n·(n+1)·16` B = 1.81 GB and a twice-PSF set at `kc·n²·8` B (multiscale.rs:863-864), so `Cache::new(count, 2e9 / 1.81e9)` keeps 1 convolver.
  - One twice-convolved PSF set is 8 channels × 6,144² × 8 B = 2.4 GB, so capacity is `max(1, 0)` = 1.
  - The loop switches scale between sub-minor loops, so the LRU thrashes: 3,430 convolver builds and 745 twice-PSF builds [M].
  - Each twice-PSF build is 16 scale convolutions. That accounts for **at most** 745 × 16 = 11,920 of the 32,821 convolutions (36 %); the counter skips scale 0, whose twice-PSF is the PSF itself. The 3,430 convolver builds come on top: each is a forward FFT of the kernel on the 2n grid, and none is in the 32,821 count.
  - The code says it outright (multiscale.rs:356-357): "a rebuilt convolver or PSF has the same bits, so the budget changes no image". **A larger budget is byte-identical.**
- **Per sub-minor loop:**
  - 8 scale convolutions of the channel maps;
  - a serial n² × channels scan for the positions (multiscale.rs ~1010);
  - the inner loop, where each component does a rayon update over all positions per channel and a serial `sub_max` over positions × channels (~439 components per loop);
  - the resync: per channel one scale convolution plus one 2n beam convolution;
  - `find_maxima`: one scale convolution per active scale, scales 1,293 and 2,585 px included.
  - Mean cost per convolution is at most (19,756 + 6,222) / 32,821 = **0.79 s** [M upper bound]. The split between convolutions and the serial inner loop is not instrumented, which is proposal P0.

## 2. Ranked proposals

Scoring is **saving on D** (after H1, 3 images; [E] unless marked) divided by
**effort**. **Validation:**

- **B** is byte-identical (run-speed rule 1, SHA-256 of FITS and gain stores);
- **T** is a frozen tolerance with an oracle (for images, max |Δ|/peak; for gains, max |Δg|/|g|);
- **G** is a new gate, meaning a quality comparison on D, then H read once.

**Risk** is risk to results.

| # | Proposal | Saving on D [E] | Effort | Risk | Validate | Release |
| --- | --- | ---: | --- | --- | --- | --- |
| P0 | Split timers in the multiscale report: twice-PSF builds, convolver builds, position scan, inner loop, resync convolutions, beam convolutions | 0 (it sizes P1-P4) | ½ day | none | B (report keys only) | v0.6.0 |
| **P1** | **Size the multiscale cache to memory, not 2 GB**: hold all scale spectra and twice-PSF sets (+~36 GB in f64 on D, against 68.6 GB peak; nash has 503 GB). Budget from `memory_limit` or free RAM, and refuse below the old figure | 11-26 ks (15-35 % of minor + resync; 36 % of convolutions are twice-PSF rebuilds) | ½-1 day | none | **B** | v0.6.0 **→ run-speed** (H3) |
| **P2** | **Scale convolutions on an n + K grid** (an FFT-friendly size, or WSClean's 1.1 padding), keeping the 2n grid only for the beam. Keep the scale spectrum as real f64 (the shapes are even and real), so 4× less cache | 20-35 ks (about 75 % of convolutions are scale convolutions, at 3.2× fewer points) | 2-3 days | rounding only (linear convolution is unchanged; ~1e-15 relative per convolution) | **T**: max \|Δ\|/peak against main, the bound frozen from a pilot on dev-img-replay (a rounding change can flip a pick, so 1e-6 is only a starting guess); the first divergent component reported | v0.6.0 |
| **P3** | **Shallow intermediate selfcal images.** Rounds before the last stop at cycle 2-3, using a higher auto-threshold (5-6σ) and auto-mask (8-10σ), as CARACal (cleanmask 10, 6σ) and MIGHTEE (6σ mask) do. Only the final image goes to 3σ | 20-34 ks (round-1 cycles 3-5 are 16.8 ks [M]) | 1 day (config) plus the gate | medium: a shallower model, so more unmodelled flux in the solve (phase-only at 120 s, 63 antennas: low) | **G**: final image of shallow-arm against deep-arm on D (flux of the 3c and target rows, residual rms, the uhf-gate rows), then H once | v0.6.0 |
| **P4** | **Selfcal on an averaged target copy.** After 1GC apply, write the target once at the imaging channel width (4,096 → 1,024, the `average_channels 4` the imager already applies), with the time average selfcal already uses. Solve, model, apply and image then read 4× less | 15-22 ks (solve 21.9 ks → ~6 ks; model 5.2 → 1.4; apply 2.9 → 0.8; reads 0.6 × 3 → 0.5) | 3-5 days | low (the imager averages the same channels; the solve sees averaged channels; gate3c-rerun showed averaging is a config difference against oracles) | **T** for the solve (gains within 1e-4 rad of the unaveraged solve on D); **G** for the selfcal rows | v0.6.0 |
| **P5** | **lsm prediction by channel recurrence**: e^{iφ(ν+Δν)} = e^{iφ(ν)}·e^{iφΔν}, re-anchored every 64 channels. Alternatively, image-plane prediction through `wgridder::dirty2vis` (already used by `gemclean/predict.rs:291-333`) for catalogues above ~1,000 components | 7-8 ks wall (2.3 h at 32 cores → ~15 min) and ~70 core-hours freed | 1-2 days | none (recurrence) to low (degridding, ε 1e-6) | **T**: MODEL_DATA within 1e-9 relative of the DFT (recurrence); the gate's model row (uhf-gate 3) for dirty2vis | v0.6.0 |
| P6 | Warm start of later selfcal rounds: round 2 and the final image start from the previous model, so the residual is dirty minus model, as WSClean `-continue` does | 10-20 ks (cycles 1-2 of round 1 are 10.4 ks [M]) | 3-5 days | medium: a wrong early component persists. Mitigated by keeping the mask | **G** | v0.7.0 |
| P7 | Drop empty large scales: cap the automatic scales at the largest one that can matter (here 646 px) by `-multiscale-max-scales 8` in the UHF/L configs, or by a rule (scale ≤ n/8) | 2-5 ks (2 of ≤10 maxima convolutions per loop while active) | hours (config) | low (countdown max(8, 3·S/2) changes 15 → 12) | **T**/G-lite: D image within the frozen 3c rows | v0.6.0 |
| P8 | Remove the replay's double pass: pass 1 stops at the measured stop iteration, prepared chunks are cached between passes (`AverageCache` exists), Df's gauge passes fold into its solve, and `prepare`/`_kernel` move to Rust with the GIL released | part of 8 h → ~1-1.5 h of chain steps | 1-2 weeks | none where order is kept | **B** | v0.6.0 **→ run-speed** (H2) |
| P9 | No MODEL_DATA or CORRECTED_DATA writes in selfcal: degrid the model per chunk in memory inside the solve, and apply diagonal gains during GeMClean's read (WSClean `-apply-facet-solutions` style) | 6-9 ks (model 5.2, apply 2.9, the re-reads) | 1-2 weeks | none if cast to complex64 as the column is | **B** possible (same casts), else T | v0.7.0 |
| P10 | Fourier-domain sub-minor bookkeeping: keep each channel's residual spectrum; the resync becomes R̂ − B̂·Ŝ_sel·Ĉ, and the maxima are one inverse FFT per active scale of the integrated spectrum, which merges the 8 shape + 8 beam convolutions per loop | a further 20-30 % of minor + resync after P1-P2: 5-10 ks | 1-2 weeks | rounding | **T** | v0.7.0 |
| P11 | Parallel deconvolution in subimages (WSClean `-parallel-deconvolution 2048-3072`, Dijkstra cut paths recomputed each major cycle): 9 subimages of 2,048², with FFTs of ~2,300² run concurrently | 3-6× on minor + resync [E]; 25-40 ks if done before P1-P2, less after | 2-4 weeks | medium: seams, and components near cuts | **G**, plus a matched WSClean `-parallel-deconvolution` arm as oracle. 2026-12-01: stage 0 null as frozen, 1.86× at best on S3 cycle 1 ([p11-parallel-deconv.md](p11-parallel-deconv.md); re-tested 2026-12-03 on the new defaults, null again, 1.21× at best) | v0.7.0 |
| P12 | GPU FFT convolutions for the minor loop on glacier (RTX 4070 Ti; f64 12,288² arrays are 2.4 GB, so 4 fit in 12 GB), with a CPU path within a frozen tolerance | 2-5× on what remains of the convolutions after P1-P2 [E]; host-dependent | 2-4 weeks | low in f64; f32 needs its own tolerance study (f32 gridding failed parity in #12) | **T** (GPU against CPU, as [gpu-grid.md](gpu-grid.md)) | v0.7.0 |
| P13 | Major-cycle and minor-loop acceleration (Nesterov or conjugate gradients on CLEAN, Müller, Hsieh & Bhatnagar 2025) | unknown; targets fewer components and cycles | research | medium | **G** | after v0.7.0 |

Not proposed now, with the reason:

- **GPU gridding** is 891 s of 28.6 ks (3 %) [M]. On this card #12 measured it as *not faster* than the CPU at `-j 16`.
  - It starts to matter once major cycle plus read exceed about 20 % of an image.
  - After P1 + P2 + P7, minor + resync fall from ~26 ks to an estimated 8-12 ks per image. Gridding plus read (1.5 ks) would then be 11-16 %; after P11 or P12 it would be 25-40 %. That is the point to reopen IDG-style GPU gridding (Veenboer & Romein), or BDA for gridding (WSClean reports 4-8× gridding on LOFAR/MWA).
- **GPU calibration solvers:** the solves are I/O and preparation bound (1.3). QuartiCal measures K solves as I/O-bound with no gain from 32 to 64 cores. A GPU would idle.
- **Learned imagers (R2D2, AIRI, uSARA)** are not speed wins today. uSARA costs about 20× WSClean's CPU hours on ASKAP 5,500², and R2D2 is validated on the VLA only.

**Combined, indicative [E]:** H1 + H2 (run-speed) + P1 + P2 + P3 + P4 + P5 take D
from 50.7 h to roughly 15-20 h. Adding P6, P9, P10 and P11 would bring it to
8-12 h. These ranges compound uncertain factors; each step is measured on its own.

### 2.1 Order of work

1. **P0, P1** and **P7**: hours of work, byte-identical or config-only. Pass P0 and P1 to `run-speed` H3 now, since its cut will show them.
2. **P5**, then **P2**: small code with a tolerance gate.
3. **P3** and **P4** together in one selfcal-strategy proposal with one gate on D and H. They change results, so they need the owner's decision on the quality rows.
4. **P8** within run-speed H2; then **P9**, **P10**, **P11** and **P12** for v0.7.0, each re-ranked on the profile that P0 gives after steps 1-3.

## 2.2 How the others make deconvolution fast, and what fits GeMClean

| Method | Where its speed comes from | Fits GeMClean? |
| --- | --- | --- |
| **WSClean/radler multiscale** (Offringa & Smirnov 2017) | a Clark-style sub-minor loop on the pixel set within (1 − g) of the peak, with one PSF subtraction per sub-minor loop; cost O(N_i·N_p + N_m·N_s·N_p·log N_p). The paper reports 223 s against CASA's 3,480 s for 100k iterations at 2,048². Scale convolutions are padded by 1.1, not 2 | GeMClean already follows radler's loop. It departs on two costs: the 2n padding (P2), and an exact 2n beam resync per sub-minor loop where radler subtracts with the n × n PSF. Keep the exact resync and cut its cost (P10) |
| **WSClean parallel deconvolution** | subimages of 1,024-4,096 px deconvolved concurrently and joined along Dijkstra minimum-flux paths recomputed every major cycle; made for 15k² LOFAR images once IDG moved the bottleneck to deconvolution. The docs give no speed-up figure | yes (P11): GeMClean's sub-minor loop is per image, so subimages are a driver around it; the exact resync stays global per major cycle |
| **DDFacet SSD / SSD2** (Tasse et al. 2018) | islands deconvolved independently with local operators, in parallel; SSDGA (a genetic algorithm) per island | the island idea is P11 with another cut; GA per island is a method change, not a speed fix |
| **DDFacet HMP** | a Hogbom-like multiscale with a basis; its minor loop is serial | no gain for GeMClean |
| **pfb-imaging** (Bester et al. 2024) | gridding (ducc0) separated from deconvolution in image space; bands in parallel (`--nworkers`) × threads; cost scales with image size, not data volume | the image-space split is dev-img-replay's idea. Bands in parallel fits GeMClean's per-channel convolutions (8 channels, now run one after another inside each convolution's threads) |
| **uSARA / AIRI / R2D2** | few major cycles; R2D2 is a learned series of networks | not a speed win now: uSARA costs 210-481 CPU-h against WSClean's 7-58 on ASKAP 5,500², and R2D2 has no MeerKAT runtime |
| **GPU CLEAN** | no GPU minor loop in WSClean or radler; ska-sdp-func runs Hogbom and multiscale on cupy (no figures) | P12: GeMClean's cost is large dense FFTs, the best case for a GPU |

**When gridding starts to matter (Q2).** Gridding is 891 s of a 28.6 ks image (3 %) [M], so even a free gridder saves 3 % now, and #12 found GPU gridding no faster on this card. Estimated [E]: after P1 + P2 + P7, minor plus resync fall to about 8-12 ks per image, and gridding plus read (1.5 ks) become 11-16 %. After P11 or P12 they become 25-40 %. That is the point to revisit wgridder ε and threads, BDA, and IDG-style GPU gridding.

## 3. Calibration: what near all-core speed needs

What the other solvers do:

- **QuartiCal** splits the data into time × frequency chunks. Each chunk is read, prepared and solved by its own worker, which is a dask task with numba kernels and no GIL. Chunks are independent because solution intervals do not cross them. Its paper measures K-only solves as I/O-bound, and finds zarr faster than casacore tables because it does not hold the GIL.
- **CubiCal** does the same with multiprocessing and shared memory.
- **DP3 DDECal** parallelises over solution intervals and channels inside one streaming pass. Its `usegpu` covers only the iterative diagonal solver.

What rang needs is in the same shape:

1. Read, prepare and solve **per chunk in parallel**, not only the kernel. That is `processes > 1` for every term, Df, Xf, Kcross, F and the selfcal solve included, or an in-process rayon pipeline over chunks with the reads in Rust and the GIL released. **→ run-speed H2**
2. **One pass per step** (P8).
3. **Less data per pass:**
   - a frequency average for terms that do not resolve frequency (K is the exception);
   - G and Gsec on calibrators averaged in channels before the solve, with a T gate;
   - P4 for selfcal.
4. **A model that does not take 74 core-hours** (P5).

## 4. I/O

- **Scale:** D's MS holds 1.44M rows × 4,096 channels × 4 correlations. One complex64 column is 188 GB [E from the shape], and the run carries DATA, MODEL_DATA, CORRECTED_DATA and CORRECTED_1GC, so about 750 GB.
- **What I/O costs now:**
  - stages that are mostly column I/O: apply 3.0 ks, selfcal models 5.2 ks, selfcal applies 2.9 ks, image reads 4 × 0.6 ks;
  - total about 13 ks [M], 7 % of the run;
  - the chain steps' reads (1.3) are inside the 8 h and are the larger share.
- **Early averaging (P4)** is the biggest I/O lever: every target pass after 1GC shrinks 4×.
- **Not writing columns (P9)** removes the model and corrected-data writes entirely, as WSClean's facet solutions and QuartiCal's `output.products` choice do.
- **BDA:** gridding is 3 %, so BDA in the imager would win little now. Its gain is in data volume, and it cannot coexist with writing MODEL_DATA (WSClean requires `-no-update-model-required` with BDA). Revisit with GPU gridding.
- **MSv4/zarr chunking:** v0.7.0 already reads stores (msv4-image, msv4-stages). Zarr chunks in (time, channel) let parallel readers skip casacore's per-table locking, which is QuartiCal's measured advantage. Measure this as part of P8: the same solve from MSv2 and from a store, at the same chunking.

## 5. Selfcal strategy (P3, P4, P6) and its risks

| Practice | Source | What rang would copy | Quality risk |
| --- | --- | --- | --- |
| CARACal: 2 rounds; WSClean auto-mask 10σ then 6σ; mgain 0.9; image 1,800² | CARACal selfcal worker docs | per-round mask and threshold ladder (P3) | a shallow early model leaves faint flux unmodelled. The phase-only solve can absorb it into gains (flux suppression of faint sources, worse for short solints) |
| MIGHTEE: one DI round on 10,240², masked to 6σ, predicted from clean components | Heywood et al. 2022 | 6σ intermediate depth (P3); predict from components | as above; MIGHTEE accepted it at 64 s phase solints |
| Rapthor: 2 phase cycles, then up to 6 amplitude cycles, solutions seeding the next cycle | Rapthor strategy docs | seed each solve from the previous round's gains. Rang's solver starts at identity (DL0): a free, byte-changing but convergence-only change | none to results beyond convergence tolerance |
| WSClean `-continue` | WSClean docs | warm start (P6) | a component placed wrongly in round 1 persists |

A gate for P3, P4 and P6 together: the uhf-gate target and 3c rows on D's final
image, deep against shallow arm, with frozen bounds on flux scatter and residual
rms; then H once. A shallow arm that fails is a recorded null.

## 6. The development loop

**Goal:** a code change is answered in under 1-2 h, and several arms run at
once. Today one D run is 50.7 h, and one image alone is 7.8 h.

### 6.1 Fixtures (all derived from D on nash, read-only source, written under `~/rang-data/fixtures/dev-uhf/`)

| Fixture | Content | Size [E] | Wall today [E] | Wall after P1, P2, P5, H2 [E] | Use |
| --- | --- | ---: | ---: | ---: | --- |
| **dev-cal** | D's calibrator scans only (1934 2 scans, 3C 286, gain cal all scans), 1,024 channels averaged, **with a frozen MODEL_DATA** written once (the DFT alone would take ~2.3 h at 8 slots) | ~560k rows × 1,024 ch, ~18 GB/column | ~3-4 h at 8 slots (I/O-bound chain) | 20-40 min at 8 slots | every calibrate change: K…Df tables, B for pure speed |
| **dev-img-replay** | Round 1's 8 dirty images and 2n PSFs (~12 GB f64; the run wrote only n × n `-psf.fits`, so a one-off GeMClean run with a dump option makes them), deconvolved with the image-domain beam as the major cycle (gridding out of the loop; it is 3 %) | 12 GB | 1 cycle ≈ 33 min (cycle 1 = 1,973 s [M]) | 1 cycle ≈ 10-15 min | every minor-loop change (P0-P2, P7, P10-P12): component list and model, B or T |
| **dev-img-3k** | target scan 4 only, 1,024 ch, image 3,072² at 3″ (2.56°, beyond UHF FWHM ~1.7°), D's multiscale settings | ~440k rows, ~14 GB/column | ~2-3 h (n² log n per convolution ~4.5× smaller, fewer components) | 30-45 min | end-to-end image and selfcal changes |
| **dev-smoke** | 1934 one scan, gain cal 2 scans, target 20 min; 256 channels; image 1,536² at 6″; 1 selfcal round | ~150k rows × 256 ch, ~1.2 GB/column | 15-30 min | 5-10 min | before every push; full pipeline incl. pol chain |
| **D**, **H** | the gate blocks | 750 GB | 50.7 h | 15-20 h | the final measurement, read once for H |

Rules:

- **Frozen expected outputs.** For each fixture, keep the SHA-256 of every FITS and gain table from `main` at a tagged commit, in `research/results/dev-uhf/`, with sizes and run times.
  - A pure-speed change must reproduce them (B).
  - A result-changing change reports its differences against them, then goes to D.
- **Making the fixtures** (one-off): TaQL selection and a channel average written once with rang's own averaging, so the fixtures are rang products. Record the exact selection, row counts and SHA-256 of the MS columns.
  - The averaged fixtures are not oracle-comparable to the unaveraged D (gate3c-rerun); they are regression fixtures.
- **In parallel on nash** (36 cores, 503 GB): dev-smoke at 4 slots, dev-cal at 8, dev-img-3k at 12 and dev-img-replay at 8, all under the heavy lock, with nice 19 and ionice -c3. That is four arms in about 1 h after the fixes.
- **On glacier:** dev-img-replay is the GPU fixture for P12. Exclusive timing runs only from 21:00.
- **Timing comparisons** use the same fixture, two arms (main and branch), at least two runs each under shared holds (run-speed rule 2). The runs are labelled with their host and recorded in `tool-timings.md`.

### 6.2 Supporting tools (small, worth doing first)

- **`dev-img-replay` needs a GeMClean entry that starts from FITS dirty and PSF images.** It needs no visibilities: the measurement trait already has the image-domain beam (`Beam::convolve`), so a `Measurement` whose residual is `dirty − B m` is exact for that beam. Effort: 1-2 days.
- **P0 counters**, so that every fixture run shows where its time went.

### 6.3 First end-to-end runs on nash (2026-11-30, measured)

- **Runs.**
  - Host: nash, a 4-slot 16 GB shared hold, `--threads 4`, nice 19 and
    ionice -c3.
  - Build: origin/main e74c2919 plus the dev_bench changes of branch
    `dev-bench` (extension unchanged).
  - Arms, in order: main-1, direct-1, main-2, direct-2. "direct" is
    `RANG_PREDICT_METHOD=direct`; main uses P5's recurrence.
  - Records: `results/dev-fixtures/dev-smoke-nash/<arm>.json`, with the
    configuration (`dev-smoke.yaml`). The first attempt, stopped at Df,
    is in `attempt1-*.json`.
- **dev-smoke as merged did not run.**
  - It failed first on the config check (two selfcal terms for one round),
    then at Df ("no solutions" on 240 s of 1934-638).
  - The run-speed task hit the same failures, and its config fix is taken
    here unchanged: one selfcal term, Df dropped, the target applied
    without F, Kcross and Xf, and 2 channels out.
  - Df's failure is a real fault, not a short-cut artefact: under
    `average_time`, unequal XX and YY weights defeat Df's gauge test.
    Branch `df-gauge`, `research/df-gauge.md`. With that fix, dev-smoke
    solves Df on D's own configuration.
- **dev_bench now hashes what it should** (branch `dev-bench`):
  - every file of the MS copy after each stage (about 30 s per stage at
    this size);
  - JSON reports without wall times, dates, hosts, measured memory, the
    arm's own directory or other reports' hashes;
  - the `RANG_*` environment and the build's commit, recorded with the
    hashes.
  - Before these changes, main against main differed in `flag/summary.json`
    alone, and the apply and selfcal outputs in the MS were not compared.
- **Identity.**
  - main-1 against main-2, and direct-1 against direct-2: **no
    difference**. Every table, FITS, report and MS file is the same. These
    comparisons were re-hashed with the final `dev_bench`, on run
    directories since deleted. The `differences` inside each arm's JSON came
    from an earlier normalisation that still counted paths and timings in
    the JSON reports. The committed JSONs confirm the result for every
    non-JSON file and every MS file: 603 entries per arm, equal within each
    method. Between methods only `table.f17_TSM1` differs, inferred to be
    MODEL_DATA's storage; the run did not map it to a column.
  - direct against main: only one MS storage file (`table.f17_TSM1`,
    MODEL_DATA's by inference) differs. Every calibration table, every FITS
    (image and selfcal), every gains.qc file and every report is
    byte-identical. P5's differences of about 1e-15 do not reach any
    product on this cut.
- **Stage walls**, seconds, main-1 / main-2 against direct-1 / direct-2:

  | stage | main (recurrence) | direct | |
  | --- | --- | --- | ---: |
  | flag | 169.4 / 170.5 | 176.6 / 172.4 | |
  | calibrate (lsm predict of 1934-638, 7,779 components, 256 ch) | 339.2 / 349.4 | 1,207.8 / 1,229.2 | -72 % |
  | apply | 57.5 / 60.3 | 60.4 / 64.1 | |
  | image | 236.0 / 234.0 | 238.0 / 246.9 | |
  | selfcal | 312.4 / 347.9 | 317.7 / 313.5 | |
  | whole bench (with copy and hashing) | 1,256 / 1,332 | 2,196 / 2,214 | |

  Calibrate's difference is the predict: about 870 s of 4-thread predict
  removed per run on 240 s of 1934-638.
- **P5 on D's own rows** (`results/predict-recurrence/p5-check-D-2000rows.json`;
  nash, 8 threads):
  - 2,000 rows × 4,096 channels × 7,779 components;
  - scaled error 9.2e-15, against the frozen 1e-9;
  - predict 242.4 s direct against 25.9 s recurrence (9.4×).
- **Not done (nash's quota is held for the UHF gate until the release):**
  - The dev-cal predict timing. `results/predict-recurrence/p5_time_devcal.py`
    is ready; dev-smoke's calibrate above is the labelled stand-in.
  - D's 2n replay dump. The recipe is in `docs/agents/dev-fixtures.md`
    section 4 (branch `psf-dump`).

## 7. Hardware: what glacier's GPU could take over

| Work | On GPU? | Why | CPU-path tolerance |
| --- | --- | --- | --- |
| Minor-loop FFT convolutions (P12) | **yes, first** | 73 % + 23 % of each image, dense large FFTs, data stays on the card between sub-minor loops | f64: within 1e-12 of peak (as #12's f64 gridder, 7.4e-12); f32: own study |
| lsm DFT prediction | maybe | embarrassingly parallel (SAGECal reports ~10× GPU over CPU); P5 on CPU likely suffices | 1e-9 relative |
| Model predict from images (degridding) | later | gridding/degridding are 3 % now; #12 measured no gain | #12's bounds |
| Calibration solvers | no | I/O-bound (1.3; QuartiCal) | n/a |
| Sub-minor inner loop (positions × components) | no, not before P10 | small irregular updates; P10 and the H3 parallel fixes first | n/a |

Every GPU path keeps the CPU path as the reference, with the result within a
written tolerance (AGENTS.md).

## 8. Reading list

Deconvolution:
- Offringa & Smirnov 2017, multiscale CLEAN in WSClean (sub-minor loop, costs, auto-masking): https://arxiv.org/abs/1706.06786
- WSClean docs:
  - parallel deconvolution: https://wsclean.readthedocs.io/en/latest/parallel_deconvolution.html
  - multiscale: https://wsclean.readthedocs.io/en/latest/multiscale_cleaning.html
  - masking: https://wsclean.readthedocs.io/en/latest/masking.html
  - option defaults (`-multiscale-convolution-padding` 1.1, `-multiscale-gain` 0.2): https://gitlab.com/aroffringa/wsclean/-/raw/master/main/commandline.cpp
- Tasse et al. 2018, DDFacet (SSD, HMP): https://arxiv.org/abs/1712.02078
- Bester et al. 2024, pfb-imaging (Africanus III): https://arxiv.org/abs/2412.10073; https://github.com/ratt-ru/pfb-imaging
- Wilber et al. 2023, uSARA and AIRI on ASKAP (runtimes against WSClean): https://arxiv.org/abs/2302.14148
- Terris et al., AIRI: https://arxiv.org/abs/2312.07137
- R2D2: https://arxiv.org/abs/2309.03291 and https://arxiv.org/abs/2403.05452
- Müller, Hsieh & Bhatnagar 2025, accelerated CLEAN: https://arxiv.org/abs/2511.17410
- ska-sdp-func CLEAN on cupy: https://developer.skao.int/projects/ska-sdp-func/en/latest/module_clean/deconvolution.html

Gridding:
- Arras et al. 2021, ducc0 wgridder: https://arxiv.org/abs/2010.10122
- Ye et al. 2022, improved w-stacking: https://arxiv.org/abs/2101.11172
- Veenboer & Romein, IDG on GPUs: https://users.astron.nl/romein/papers/ASCOM-20/paper.pdf
- WSClean BDA: https://wsclean.readthedocs.io/en/latest/baseline_dependent_averaging.html
- Wijnholds et al. 2018: https://arxiv.org/abs/1802.09321
- Atemkeng et al. 2018: https://arxiv.org/abs/1803.02569

Calibration:
- Salvini & Wijnholds 2014, StEFCal: https://arxiv.org/abs/1410.2101
- Smirnov & Tasse 2015: https://arxiv.org/abs/1502.06974
- Kenyon et al. 2018, CubiCal: https://arxiv.org/abs/1805.03410
- QuartiCal (Africanus II): https://arxiv.org/abs/2412.10072
- QuartiCal docs, parallelism: https://quartical.readthedocs.io/en/latest/parallelism.html
- DP3 DDECal: https://dp3.readthedocs.io/en/latest/steps/DDECal.html
- SAGECal GPU: https://arxiv.org/abs/2010.15661

I/O:
- xradio MSv4: https://xradio.readthedocs.io/en/latest/measurement_set/overview.html
- dask-ms (Africanus I): https://arxiv.org/abs/2412.12052
- WSClean facet solutions: https://wsclean.readthedocs.io/en/latest/facet_based_imaging.html

Selfcal:
- CARACal selfcal worker: https://caracal.readthedocs.io/en/latest/manual/workers/selfcal/index.html
- Heywood et al. 2022, MIGHTEE: https://arxiv.org/abs/2110.00347
- Rapthor strategy: https://rapthor.readthedocs.io/en/latest/strategy.html
- van Weeren et al. 2021, facetselfcal: https://arxiv.org/abs/2011.02387

Test data practice:
- WSClean CI data: https://gitlab.com/aroffringa/wsclean/-/raw/master/tests/python/config_vars.py.in
- QuartiCal test fixtures: https://github.com/ratt-ru/QuartiCal/blob/main/testing/conftest.py
- None of these projects ships a MeerKAT fixture; section 6 would be the first.

## 9. Open checks (cheap, before the proposals are frozen)

- **The chain steps' pass counts on D's averaged path**: needs per-step timers (the calibrate part of P0).
- **The convolution versus inner-loop split** (P0). The P1 and P2 savings are ranges until then.
- **One py-spy profile of a K and a G chunk on dev-cal**, which settles solver against preparation for the interval-parallel terms.

## 10. For the coordinator

- **Pass to `run-speed` now:**
  - P0 (split timers);
  - P1 (cache budget): the cache holds one convolver and one twice-PSF set, the code says a larger budget is byte-identical, and this may be the largest single share of H3;
  - P8 (replay pass 1 at `max_iterations`, full-resolution reads before NumPy averaging, Df's extra passes);
  - the 4-interval ceiling of the selfcal solve.
- **The profile in the brief, corrected:**
  - D's total is 50.7 h (state.json); the "59 h" counts the final image twice;
  - multiscale ran 10 scales up to 2,585 px, not 8 up to 649, and the two largest took 0 components (P7);
  - the 32-core window in calibrate is the lsm DFT by inference [E].
- **Owner decisions:** P3 (shallow intermediate selfcal), P4 (selfcal on a 1,024-channel copy) and P6 (warm start) change results. Each needs the owner's yes on the quality rows, then one gate on D and then H.
- **Next, with no owner decision needed:**
  - make the dev fixtures (6.1), with a frozen MODEL_DATA for dev-cal and a 2n-PSF dump for dev-img-replay;
  - P5 (channel recurrence for the lsm predict);
  - P2 (n + K padding).
- **Nothing was run**, so there is no tool-timings row. Every read on nash was read-only.
