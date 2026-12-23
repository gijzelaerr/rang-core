# Single-core performance for v0.8.0: how the other tools do it

Status: **proposed, not measured** (2026-12-23). Analysis only; no code changed.
Owner, 2026-12-23: single-core performance may be the biggest win for v0.8.0; see
how other implementations do it, write it down, ask Codex for its view.

## Why

On #430 R0s (caracal-compare-430.md, amendments 14 and 16) snelkat (R) uses
15,545 CPU-s (4.32 CPU-h) against 7,829 CPU-s (2.17) for WSClean 3.7 + QuartiCal
0.2.7 (Q-conv), and is 1.08x faster in wall only by keeping about 10 cores busy to
Q-conv's 5. On G7 (g7-nash.md section 8) GeMClean is 1.31x slower than WSClean at
-j1 under the defaults and level on the accurate pair. The per-component CPU
breakdown of R0s (branch `cpu-430`, research/cpu-attribution-430.md, with -j1 arms
per component) is running on nash; the ranking below is rescored against it.

## Sources read

| Tool | Revision | Licence (LICENSE file) |
|---|---|---|
| QuartiCal | 71c3e8f (0.2.7) | MIT |
| WSClean | 039d637 (3.8; #430 timed 3.7) | GPL-3 |
| radler | 0f52098 (1.2.0) | GPL-3 (algorithm files LGPL-3.0-only headers) |
| ducc0 | 638c9f3 (0.42.0) | GPL-2 (fftnd_impl.h BSD-3-Clause OR GPL-2.0-or-later) |

radiomesh and work derived from it are excluded at Simon Perkins's request
(2026-12-18) until he has merged his own work; the gridder comparison is with
ducc0 only.

**Licence marks.** Every idea marked "from GPL source: <file>" came from reading
GPL code. For the MIT rewrite it is clean-room input: an implementation must be
written from the idea and the published literature (Arras et al. 2021 for the
gridder, Offringa et al. 2014 and Offringa & Smirnov 2017 for WSClean and its
deconvolution), never from that code. Ideas from QuartiCal (MIT) or papers carry
no mark.

## Coordinator's check of the claims (2026-12-23)

Read against the code and receipts on main 000d234f:
- **Rank 1:** confirmed. `ModelRows` keeps only the last block (core_model.py
  line 317). `gemclean_predict` builds `Predictor::from_files` on every call, which
  rereads the model FITS. The R0s round-1 receipt has blocks 4, blocks_predicted 6,
  predict_seconds 84.68 (round 2: 6, 84.49).
- **Rank 5:** confirmed. GeMClean builds a 2n PSF (gemclean/cli.rs line 3354).
  Q-conv's image-3 log gives minimal inversion sizes 1921/2404/2789, using 1944,
  2500 and 2800 against R's 4096.
- **Not checked line by line:** the remaining line references. The CPU shares in
  the table are Codex's estimates, not measurements.

## Codex Astra's review (advice, read only, 2026-12-23)

**I would make single-core efficiency a priority for v0.8.0, with imaging and model prediction first.** The strongest opportunity is reducing the amount of Fourier-transform work and memory traffic per image. There is also a particularly concrete opportunity to eliminate repeated model prediction during calibration.

I would pursue two tracks.

- **Engineering track.** Preserve numerical results, eliminate repeated work, improve FFT data movement, and specialise the gridder's hot loops.
- **Science track.** Investigate smaller inversion grids and a more complete separation between the sub-minor and major CLEAN loops. These have the largest potential savings, alongside meaningful risks to the images.

My preliminary estimate is **12–25% less total CPU time from the engineering track** if the main opportunities survive measurement. Getting all the way to Q-conv's CPU consumption probably requires algorithmic changes as well.

This is an advisory review. I changed no files, ran no data and started no jobs.

### 1. What the measurements establish

### The #430 comparison

From [caracal-compare-430.md, amendments 14 and 16](caracal-compare-430.md#result-of-amendment-16-2026-12-22-nash-measured) and [STATE.md, line 14](STATE.md#L14).

| Measurement | R | Q-conv |
|---|---:|---:|
| Median wall time | 1,516.8 s | 1,636.3 s |
| Median CPU time | 15,545 s | 7,829 s |
| CPU-hours | 4.32 | 2.17 |
| Average occupied cores, derived | 10.25 | 4.78 |
| Median peak RSS | 29.0 GB | 88.6 GB |

R meets the five quality bounds against all three Q-conv runs. The earlier amendment 14 quality miss remains recorded. Amendment 16 attributes it to Q's CLEAN depth.

Closing the CPU gap requires removing **7,716 CPU-seconds, or 49.6% of R's work**. R currently compensates through greater concurrent core utilisation.

The round-one breakdown in [amendment 14, lines 2314–2325](caracal-compare-430.md#L2314) gives a useful starting point.

| R component | Measured wall seconds | Share of wall |
|---|---:|---:|
| Three images | 952 | 62.9% |
| Selfcal model prediction | 169 | 11.2% |
| Remaining solve, including residual flagging | 264 | 17.4% |
| Apply | 94 | 6.2% |
| Model setup and other work | ~32 | 2.1% |

The prediction time is already included in the reported solve times. Q accounts for its corresponding model prediction in WSClean's imaging steps.

### The most relevant existing single-core measurement

The recent [G7 nash comparison, sections 8.1–8.2](g7-nash.md#L237) is particularly important for this question.

| One-thread measurement | GeMClean | WSClean 3.7 |
|---|---:|---:|
| Default/coarse CPU seconds | 2,076 | 1,576 |
| Accurate, full-resolution CPU seconds | 3,127 | 3,115 |
| Default/coarse major cycles | 3 | 5 |

On that pilot, GeMClean is 31% slower in wall time at one thread under the defaults. The accurate comparison is essentially level, although it has only one repeat per arm.

GeMClean's one-thread coarse phase timings were 518 seconds for PSF construction, 218 for the initial dirty image, 1,094 for major cycles and 184 for resyncs. Minor-loop component work took just 2.9 seconds.

**This is evidence that the grid sizes and amount of work matter enormously.** It also cautions against assuming that Rust arithmetic itself is twice as slow as C++.

### Estimated allocation of R's CPU

The pending breakdown is needed to replace these estimates. I would use the following working budget for prioritisation.

| Component | Estimated share of R CPU | Central estimate, CPU-s |
|---|---:|---:|
| Major-cycle inversion, prediction and initial dirty | 25–35% | 4,508 |
| PSFs, beams and imaging plan construction | 10–18% | 2,021 |
| Högbom resync convolutions | 15–28% | 3,264 |
| Other imaging, weighting, minor loop and output | 5–12% | 1,244 |
| Selfcal model prediction | 9–16% | 2,021 |
| Sd numerical solve | 8–16% | 1,710 |
| Apply, MAD, preparation and remainder | 3–9% | 777 |

The central estimates sum to the measured 15,545 CPU-seconds. **These are my estimates, not measured component CPU times.**

I used three additional pieces of evidence.

- The [#65 repeat imaging receipts](results/flux-gap-65-repeat/runs/runs/c1-Rp/out/run/selfcal/ILTJ153010/) report approximately 51–52 seconds of PSF/beam construction, 85–86 seconds of major cycles, 57–62 seconds of resyncs and 6–7 seconds of minor work per image. That was an earlier four-cycle configuration. R0s ran five cycles.
- The [#414 cut profile](results/cal-kernel-fast/runs/cut-branch/profile.json) records 914 CPU-seconds for prediction over 113 wall seconds and about 1,402 CPU-seconds for the two Sd kernel phases over 119 wall seconds. Those ratios help estimate utilisation, although the flags and code differ.
- [Imaging profile #157](imaging-profile-157.md#L20) found roughly two-thirds of single-thread CPU in convolution on a multiscale cut. Its 41% resync-beam wall share must not be transferred directly to R0s. The [actual R0s configuration](results/caracal-compare-430/rang-selfcal-r0s.yaml#L14) uses joined Högbom.

### 2. Sources and limitations

I inspected these checkouts directly.

| Source | Revision inspected | Qualification |
|---|---|---|
| snelkat | `000d234f` | Current checkout. The timed R wheel was `4846ab73`. |
| QuartiCal | `71c3e8fe` | 0.2.7, MIT |
| WSClean | `039d637a` | **3.8**, whereas #430 used 3.7 |
| radler | `0f52098f` | 1.2.0 |
| ducc0 | `638c9f3b` | Reports 0.42.0 |

Where possible I checked the upstream source interpretation against the archived 3.7 logs. The supplied WSClean checkout cannot establish every detail of the timed binary.

Two licence details are worth preserving for the rewrite. The inspected radler algorithm files carry `LGPL-3.0-only` headers. ducc0's `fftnd_impl.h` offers `BSD-3-Clause OR GPL-2.0-or-later`. I retain the requested GPL provenance marks for both, conservatively.

GitHub access through `gh` was blocked by the sandbox, and the escalation request failed. I used the local records for #133, #134, #620, #622 and #623. I could find no substantive local issue record for **#621 or #624**, so overlap with those two remains unverified. I excluded the prohibited material.

All upstream paths below are relative to the supplied `20261223-upstream-src` directory.

### 3. Calibration solver

### QuartiCal accumulates directly into small normal equations

**Upstream**

- `QuartiCal/quartical/gains/delay_and_offset/kernel.py:115–202` — `nb_delay_and_offset_solver_impl`
- Same file, `252–489` — `nb_compute_jhj_jhr`
- Same file, `645–739` — `compute_jhwj_jhwr_elem_factory`
- `QuartiCal/quartical/gains/general/generics.py:749–819` — `resample_solints`, `downsample_jhj_jhr`

QuartiCal constructs parameter-space normal equations over solution intervals. When there are too few intervals for the requested threads, it subdivides them, accumulates into separate small matrices and reduces those matrices afterwards.

Its inner loop walks rows and frequencies, skips flagged cells, computes one residual and updates both antennas. The four-correlation implementation retains substantially more general Jones-chain machinery than snelkat needs on R0s.

**snelkat**

- [delay_offset.rs:269–346](../core/src/cal/delay_offset.rs#L269) — `intervals`
- [delay_offset.rs:415–450](../core/src/cal/delay_offset.rs#L415) — `elem_terms_par`, `elem_add`
- [delay_offset.rs:595–646](../core/src/cal/delay_offset.rs#L595) — `cell_terms_par`
- [delay_offset.rs:760–829](../core/src/cal/delay_offset.rs#L760) — `accumulate_serial_cells_body`, `accumulate`
- [delay_offset.rs:834–900](../core/src/cal/delay_offset.rs#L834) — `accumulate_blocked`

R already has a good one-thread algorithm. It preselects active cells, specialises bounded inputs to parallel-hand arithmetic and updates both antennas directly.

The multithreaded path materialises 64 bytes of terms per active cell in blocks of 131,072 cells, then performs an antenna-ordered reduction. QuartiCal's local normal equations avoid that intermediate traffic, although changing the reduction order would jeopardise R's deterministic outputs.

**Recommendation.** Concentrate on the serial cell stream. Represent runs of consecutive active channels of a row compactly, keep the antenna indices and row offsets live across the run, and evaluate independent cells in SIMD lanes before accumulating in the original order.

This removes repeated indexing, division/remainder and metadata loads. It can also improve arithmetic throughput without altering the summation order.

This builds on [#414](cal-kernel-fast.md#L176). It differs from [#622](sd-pack-622.md#L23), which copied the data into denser arrays and retained the same arithmetic. Packed f32 saved only 4.35%, and f64 lost 7.51%.

I would leave phasor recurrences alone. The #414 measurement already explains why they are unlikely to matter.

**Estimate:** 5–15% of the Sd kernel, approximately 0.5–2% of R overall. Confidence is low until the one-thread cell loop is profiled.

The numerical background is [Smirnov & Tasse (2015)](https://arxiv.org/abs/1502.06974) and [Kenyon et al. (2018)](https://arxiv.org/abs/1805.03410).

### A larger solver opportunity is the work done before convergence

QuartiCal tests convergence during the ordinary iteration loop. R's memory-bounded solve sometimes needs additional computation to reproduce the globally defined stopping iteration.

See [cal_chunks.py:1049–1112](../python/snel/cal_chunks.py#L1049), `replayed_kept`, and [cal_delay.py:777–831](../python/snel/cal_delay.py#L777), `_solve_field`.

With two chunks, R traces the first to the configured maximum, solves the second with the accumulated convergence counts, then reloads the first to finish from its stored state.

The [actual R0s receipt](results/caracal-compare-430/R0s/fair/r1-split/W-selfcal-summary.json#L216) reports a maximum of 50 iterations and convergence at 35 and 36.

If the two intervals have comparable active-cell counts, keeping them both resident would reduce approximately 85 interval-iterations to 70 in round one, and 86 to 72 in round two.

**Recommendation.** Investigate a bounded, parallel-hand representation that replaces the dense solve inputs early enough to fit both intervals simultaneously. Include flags, row weights, error estimates and the MAD callback in the memory accounting. Retain the current replay path when the representation does not fit.

The distinction from #622 is important. The objective is eliminating a reload and unnecessary iterations through a smaller live working set. Faster access to a second copy of the same data was already tested.

**Estimate:** 12–20% of the numerical solver plus some preparation work, conditional on fitting both intervals. Prediction savings overlap with the next recommendation.

### 4. Selfcal model prediction

### Eliminate repeated prediction blocks

This is my first implementation choice.

**Upstream**

- `QuartiCal/quartical/data_handling/model_handler.py:35–45,87–100` — `add_model_graph`
- `QuartiCal/quartical/data_handling/predict.py:361–455` — `predict`
- `wsclean/wgridder/wgriddingmsgridder.cpp:374–428` — `PredictRegularMeasurementSet`
- `wsclean/wgridder/wgridder_implementation.h:359–396` — `InitializePrediction`, `PredictVisibilities`

**from GPL source: `wsclean/wgridder/wgriddingmsgridder.cpp`**  
**from GPL source: `wsclean/wgridder/wgridder_implementation.h`**

The [Q recipe](results/caracal-compare-430/q.sh#L27) explicitly requests `MODEL_DATA`. QuartiCal reads that column. Its separate fused sky-model predictor is not the predictor being benchmarked here.

WSClean prepares the model image and predicts batches of rows, writing the model that QuartiCal subsequently uses.

**snelkat**

- [core_model.py:162–200](../python/snel/core_model.py#L162) — `_predictor`
- [core_model.py:309–417](../python/snel/core_model.py#L309) — `ModelRows`
- [gemclean_predict.rs:49–89](../core/py/src/gemclean_predict.rs#L49) — `gemclean_predict`
- [predict.rs:300–315,338–383](../core/src/gemclean/predict.rs#L300) — `Predictor::from_files`, `predict_in`

R's P9 in-memory design saves a model-column round trip. However, it caches only the last predicted block. The binding also constructs a predictor from the FITS files on each call, and `predict_in` allocates converted image and visibility buffers.

The R0s receipt establishes the following directly.

| Per solve | Round 1 | Round 2 |
|---|---:|---:|
| Distinct prediction blocks | 4 | 4 |
| Blocks actually predicted | 6 | 6 |
| Prediction seconds | 84.68 | 84.49 |
| Rows per full block | 131,072 | 131,072 |

**Recommendation.** Give `ModelRows` a replay-aware cache. Retain the original complex64 Stokes-I block outputs for blocks that a later solve pass will request. Construct the native predictor once per immutable model generation and reuse its image buffers.

A full block is exactly 1 GiB at 1,024 channels. Pinning two additional full blocks therefore costs up to 2 GiB, subject to the existing solve budget. Preserve the original prediction block boundaries because they affect the numerical plan.

This extends [P9](p9-selfcal-io.md#L20) and [selfcal-fastest](selfcal-fastest.md#L106). It does not reorder chunks or assume that the imaging residual's predictions are interchangeable with the calibration predictor.

**Estimate:** 25–35% less prediction CPU, approximately 3–5% of R overall. Six calls to four gives a first-order saving of one third. Block size variation, copying and FITS setup affect the actual result.

### Predict only cells that the solve can use

**from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h`**

ducc0's `scanData` at lines 1646–1696 and `countRanges` at 708–914 exclude inactive samples from gridding work.

R has the machinery in [wgridder.rs:1030–1086](../core/src/wgridder.rs#L1030), `Activity::active` and `scan`. Its standalone model predictor calls `dirty2vis` with no mask at [predict.rs:369–373](../core/src/gemclean/predict.rs#L369).

The R0s first solve reports **332,872,092 excluded cells out of 449,971,200**, approximately 74%. The second is similar.

Some of these exclusions depend on the resulting model or gains, so 74% is an upper bound on the immediately avoidable samples.

**Recommendation.** Supply the exclusions known before prediction, beginning with existing input flags and invalid rows, to a solve-specific predictor. Preserve the original unmasked geometry, kernel selection and w-plane positions. Apply the exclusion only when building the work list.

Simply passing a mask to the existing public entry point could change the numerical plan. [dirty2vis_multi:3116–3136](../core/src/wgridder.rs#L3116) derives its visibility count and w-range from the active cells.

Check that all consumers agree on the exclusion, including [data_flags](../core/src/solve.rs#L485), non-finite input reporting and [folded MAD](../python/snel/cal_selfcal.py#L542).

This complements #620, which exploits sparsity in the **image**. Here the savings come from sparsity in the **requested output visibilities**.

**Estimate:** 15–40% of prediction CPU before the cache improvement. The gain depends on how much prediction time is spent in visibility interpolation versus FFTs and screens.

### 5. Deconvolution and the major cycle

### Reduce Högbom resync memory traffic

**from GPL source: `radler/cpp/algorithms/generic_clean.cc`**  
**from GPL source: `radler/cpp/algorithms/subminor_loop.cc`**

`GenericClean::ExecuteMajorIteration` at lines 114–154 delegates repeated component selection to a compact sub-minor loop. `SubMinorLoop::Run` at lines 72–150 updates the selected pixels. `CorrectResidualDirty` at lines 229–252 reconstructs the residual through a padded convolution.

R's ordinary joined Högbom path has a different cost structure.

- [joined.rs:404–427](../core/src/gemclean/joined.rs#L404) — `State::resync`
- [joined.rs:90–99](../core/src/gemclean/joined.rs#L90) — `integrate`
- [joined.rs:820–879](../core/src/gemclean/joined.rs#L820) — component selection and certificate
- [gemclean.rs:991–1006](../core/src/gemclean.rs#L991) — `Working::refresh_all`
- [convolver_body.rs:638–727](../core/src/gemclean/convolver_body.rs#L638) — `spectral_pass`

Each full resync convolves each channel's model delta, writes a separate dense convolution result, subtracts it from the residual, builds a new integrated image and refreshes the tile maxima.

At 4,096², one f64 image occupies 128 MiB. Merely writing and rereading the intermediate convolution image for three channels accounts for 768 MiB of logical memory traffic per resync.

The earlier #65 repeat recorded 213, 216 and 218 resyncs per image, almost all triggered by the tau certificate. The current R0s resync counts remain unknown.

**Recommendation.** Fuse the inverse-row output with residual subtraction. Reuse the integrated image allocation and calculate its tile maxima while the output is still hot. Preserve channel order, rounding and tie-breaking. Extend the existing `apply_combine_with` machinery at [convolver_body.rs:594–614](../core/src/gemclean/convolver_body.rs#L594).

A second exact optimisation is extending #412's masked inverse-row skipping to intermediate joined resyncs when the mask permits it. Ensure every required diagnostic and final full-image resync remains correct.

This builds on #487's measured patch and delta improvements and #157's memory-traffic finding. It changes how many complete image passes occur, addressing a different cause from #157's unsuccessful whole-column zeroing experiment.

**Estimate:** 8–18% of resync CPU, around 1–5% overall.

### Make the existing sub-minor path substantially cheaper

**from GPL source: `radler/cpp/algorithms/generic_clean.cc`**  
**from GPL source: `radler/cpp/algorithms/subminor_loop.cc`**

R already implements the main radler candidate-set idea.

See [gemclean.rs:1352–1431](../core/src/gemclean.rs#L1352), `SubMinor`, and [joined.rs:920–963](../core/src/gemclean/joined.rs#L920). Even with `-fast-subminor`, R maintains the ordinary working maps and performs patch updates alongside the candidate residuals.

The [#541 host comparison](major-single-541.md#L368) is encouraging. `single` with `-fast-subminor` gave a model ratio of 1.0002 and an image difference of 0.019σ against WSClean single. The corresponding ordinary single arm gave 1.0014 and 0.058σ.

The [timing log](tool-timings.md#L3589) has 337 seconds for Gsf against 369 and 399 seconds for Gs, on a shared host. Those are indicative single runs.

**Recommendation.** Give the candidate-set mode its own execution path. Maintain compact residuals and model increments during the sub-minor loop. Reconstruct the necessary full working state at stage transitions and diagnostics. Avoid ordinary patch maintenance wherever it can be proved unused.

Do not remove the final exact residual computation. [joined.rs:1039–1067](../core/src/gemclean/joined.rs#L1039) uses it for stale-error diagnostics and subsequent decisions.

This is an extension of #541. It does not repeat P11's subimage-parallel experiment or #158's multiscale PSF-window experiment.

**Estimate:** 30–65% of current Högbom minor-plus-resync CPU if the candidate sets remain small, potentially 5–18% overall. The estimate includes changing from the current R0s path. Making that change requires the science route.

Relevant literature includes Clark (1980), *An efficient implementation of the algorithm CLEAN*, and [Offringa & Smirnov (2017)](https://academic.oup.com/mnras/article/471/1/301/3873955).

### Investigate smaller inversion grids, with explicit edge protection

**from GPL source: `wsclean/gridding/msgridder.cpp`**  
**from GPL source: `wsclean/wgridder/wgriddingmsgridder.cpp`**

This is the largest structural difference I found between the imaging workloads.

`MsGridder::CalculateOverallMetaData` at lines 25–60 chooses a smaller inversion size based on the theoretical beam. `WGriddingMSGridder::FinishInversion` and `StartPredict` at lines 551–614 resample between that representation and the requested image.

The [actual Q-conv image-three log](results/caracal-compare-430/R0s/scatter/receipts/c1/out/image-3.log#L18) records these sizes.

| Band | WSClean selected inversion side | Area relative to 4,096² |
|---|---:|---:|
| Low | 1,944 | 22.5% |
| Middle | 2,500 | 37.3% |
| High | 2,800 | 46.7% |

These are the logged inversion sizes, before accounting for further internal trimming, FFT oversampling and kernel selection.

R uses the requested image side in [measure.rs:432–458](../core/src/gemclean/measure.rs#L432), `GridMeasurement::build`, and constructs a **2n PSF** in [cli.rs:3342–3377](../core/src/gemclean/cli.rs#L3342), `deconvolve_channels`.

R's [Prepared::residual_at](../core/src/wgridder.rs#L3671) already reuses the imaging plan, predicts into sorted visibility storage, calculates the misfit and grids the residual. WSClean's corresponding predict/invert sequence is in `wsclean/main/wsclean.cpp:1093–1204`, `runMajorIterations`.

The difference in work is therefore considerable even before comparing equivalent kernels.

**The accuracy problem is already measured.** [#408, gate 3c](g3c-small-inversion.md#L113) found that WSClean's small inversion alone produced full-image dirty differences of 1.72e-3 on the UHF proxy and 1.01e-1 on the S-band proxy. The inner regions were much better.

**Recommendation.** Test a conservatively oversampled reduced-resolution operator that preserves the field of view, uses mutually consistent forward and adjoint resampling, and has an explicit edge-error acceptance test. Start with the major cycle while keeping the existing full beam and final reference calculation.

This differs from adopting WSClean's minimum grid directly. The investigation must establish how much resolution can be removed before edge errors become unacceptable.

**Estimate:** 20–45% of the major-cycle and initial-dirty CPU, potentially 5–16% overall. Further savings might become available in the PSF path, which I have excluded from that estimate.

This is a science option. The published method is described in [Offringa et al. (2014), section 3.5](https://academic.oup.com/mnras/article/444/1/606/1010067).

### 6. Gridder, degridder and FFT

### Interleave independent FFTs and improve the column layout

**from GPL source: `ducc/src/ducc0/fft/fftnd_impl.h`**

ducc0's `copy_input` and `copy_output`, lines 469–572, transform groups of independent lines into a SIMD-friendly representation. `general_nd`, lines 720–778, selects the number of simultaneous transforms using stride, vector width and cache capacity. A separate `c2c_fourstep` path begins at line 1061.

R uses RustFFT, already vectorised within individual transforms. It gathers groups of eight columns, but executes those transforms individually.

- [wgridder.rs:2356–2434](../core/src/wgridder.rs#L2356) — `grid_to_image`
- [wgridder.rs:2998–3088](../core/src/wgridder.rs#L2998) — `image_to_grid`
- [convolver_body.rs:638–727](../core/src/gemclean/convolver_body.rs#L638) — `spectral_pass`

R currently pays for the layout conversion around the FFT as well as the butterflies. The #157 one-thread profile attributed 20.5% to `spectral_pass`, about 25% to RustFFT butterflies and transposes across operators, and another 18.1% to forward/inverse row work.

**Recommendation.** Split #411 into two independently measured experiments.

1. Retain RustFFT and change only the row/column layout, so that groups of columns can be read and written contiguously with cache-sized blocking.
2. Evaluate an FFT implementation with vector lanes spanning independent transforms. Compare complete gather-transform-scatter time against the first experiment.

Test both the f32 gridder and the f64 Högbom convolver. The latter still uses double transforms through [Beam::from_double_band](../core/src/gemclean.rs#L602), even when visibility gridding is single precision.

This differs from #157's null FFT-size experiment, which changed transform lengths without solving the surrounding memory-traffic problem.

**Estimate:** 10–25% of the affected FFT/data-movement work, approximately 2–8% overall. The first experiment can target byte identity. A different FFT implementation needs a written tolerance.

### Vectorise the degridder's inner products

**from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h`**

Compare ducc0's `x2grid_c_helper` at lines 1177–1269 and `grid2x_c_helper` at 1282–1382 with R's [accumulate](../core/src/wgridder.rs#L2037), [grid_task_body](../core/src/wgridder.rs#L2127) and [degrid_task_body](../core/src/wgridder.rs#L2852).

R's gridding accumulation already separates real and imaginary updates, monomorphises support sizes and uses FMA. Its degridding inner product at lines 2936–2950 expresses dependent scalar reductions over the support.

ducc0 uses explicit vector accumulators over kernel taps and a horizontal reduction.

**Recommendation.** First inspect generated AVX2 assembly for the supports actually selected on R0s. If the dependency chains survive compilation, calculate multiple independent kernel rows or visibilities concurrently, retaining the original reduction order within each visibility.

Allow a reassociated version only as a separately evaluated tolerance-based alternative.

The existing [DF2a result](df2-wgridder-speed.md#L324) substantially limits what I would promise. At one thread, R's whole-array gridder was already within 6% of ducc0. The FFT-heavy small f32 workload was 30% slower.

**Estimate:** 10–30% of the interpolation kernel, approximately 0.5–4% overall. Most plausible in degridding.

### Compress the visibility index into channel runs

**from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h`**

ducc0's `RowchanRange`, lines 206–215, and `countRanges`, lines 708–914, exploit consecutive channels belonging to the same indexing region. The gridding helpers reuse the row's baseline coordinates across those channels.

R stores an eight-byte `VisRef` per active visibility. [layout:1277–1359](../core/src/wgridder.rs#L1277) visits the active cells to count tiles, visits them again to populate the array, then computes first-plane keys and runs. [uvw_of:1153–1156](../core/src/wgridder.rs#L1153) reconstructs the wavelength coordinates per visibility.

**Recommendation.** Measure the distribution of consecutive channels with the same row, tile and initial plane. Compress those runs while retaining R's stable ordering and deterministic task boundaries. Use individual references for fragmented regions.

This saves index traffic and repeated coordinate preparation. It could also reduce peak memory. It complements R's existing active-visibility compaction and prepared plans, which should remain.

**Estimate:** 10–25% of layout and index-processing CPU where runs are sufficiently long. Approximately 0.5–2.5% overall.

### Improve w-screen generation and eliminate unnecessary phase work

**from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h`**

ducc0's `expi`, lines 94–112, evaluates phases in native SIMD batches. `grid2dirty_post2` and `dirty2grid_pre2`, lines 452–509 and 590–637, combine phase handling with image conversion.

R's [screen_par:2332–2350](../core/src/wgridder.rs#L2332) generates a separate complex screen through `sin_cos` on every plane. [shift_phase:1411–1424](../core/src/wgridder.rs#L1411) performs additional per-visibility phase calculations.

R already uses symmetry and cached geometry tables. Those are not opportunities to rediscover.

**Recommendation.** Measure transcendental CPU time separately. For fixed prepared geometries, evaluate bounded reuse of phase factors across major cycles. For prediction, test evaluating screen values only for nonzero model pixels, retaining the existing dense FFT when the occupied-column count is high.

That last proposal addresses the deep-model case where #620 found hardly any empty columns. A model can occupy almost every column while having very few populated pixels.

A vectorised transcendental library is a secondary experiment because its rounding may differ.

**Estimate:** 20–50% of the phase-generation portion, approximately 0.5–4% overall. This estimate has particularly high uncertainty.

### 7. Residual flags and apply

QuartiCal obtains residuals and corrected data through its calibration graph, then applies MAD statistics over selected correlations.

- `QuartiCal/quartical/calibration/calibrate.py:227–375` — `make_visibility_output`
- `QuartiCal/quartical/flagging/flagging.py:124–161` — `add_mad_graph`
- `QuartiCal/quartical/flagging/flagging_kernels.py:31–91` — baseline and global median/MAD calculations

R already folds the flagger into the Sd solve through [cal_selfcal.py:542–606](../python/snel/cal_selfcal.py#L542). Its [flags_quartical](../core/src/flag_residual.rs#L465) implementation now benefits from [#623](results/mad-buffers-623/README.md), which reduced median kernel wall time by 51.4% and peak Rust allocation by 71.6% on the synthetic cut.

The remaining opportunity is earlier in the pipeline. [diag_residual:800–872](../core/src/flag_residual.rs#L800) generates a residual array, and [diag_excluded:881–914](../core/src/flag_residual.rs#L881) separately walks the inputs. [solver_flags.py:121–145](../python/snel/solver_flags.py#L121) combines their results.

**Recommendation.** Fuse exclusion and residual preparation, skipping arithmetic for cells proved excluded and preserving the current statistics exactly.

I would leave apply behind this. [cal_selfcal.py:704–831](../python/snel/cal_selfcal.py#L704) already avoids unnecessary output-column reads and several copies. The older profiles show that much of apply is serial column I/O. Its wall time overstates the potential CPU saving.

**Estimate:** 10–25% of residual preparation and MAD combined, likely below 0.5% of R overall.

### 8. Work I would keep closed

| Earlier work | Decision for v0.8.0 |
|---|---|
| [#134](improvement-backlog.md#L346) | Keep the above-16-thread scaling investigation separate. It answers a different question. |
| [P11 parallel deconvolution](p11-parallel-deconv.md#L479) | Closed. Retest achieved 1.21× and 0.89× against a 2× requirement. |
| [P12 GPU convolution](p12-gpu-conv.md#L202) | Closed on the tested hardware and transfer design. |
| [GPU gridder](gpu-grid.md#L595) | Closed. f64 lost 18–52%. f32 failed parity and gave no speed advantage. |
| [#131 beam band](beam-band-131.md#L120) | Keep opt-in. Its 4.5% median image saving missed the 5% rule. |
| [#158 image-sized multiscale PSF](minor-psf-158.md#L102) | Already implemented opt-in. Frozen speed result narrowly missed. R0s is Högbom. |
| [#157](imaging-profile-157.md#L88) | Do not repeat zero-fill rewrites or FFT-size rounding. Investigate layout and actual data movement. |
| [#620](sparse-predict-620.md#L196) | Keep the one-third occupancy cutoff. The successful 3 mJy results do not establish a deep-model gain. |
| [#622](sd-pack-622.md#L3) | Do not repeat parallel-hand copying as a standalone improvement. |
| [#623](results/mad-buffers-623/README.md) | Already implemented. Measure the current code before further MAD work. |
| [#479 and amendment 14](caracal-compare-430.md#L2299) | A general native-CPU rebuild is a poor candidate. The v3 build reduced median CPU time by only 0.4%. |

The gridder research should retain the independent mathematical reference in [Arras et al. (2021), *Efficient wide-field radio interferometry response*](https://arxiv.org/abs/2010.10122). For the MIT rewrite I would keep the source-derived observations below explicitly separated from any independent implementation specification.

### 9. Ranked recommendations

Ranked by expected release value, confidence, implementation cost and numerical risk. The CPU shares are estimated fractions of the measured 15,545 CPU-seconds. Gains are estimated **one-core time reductions**, with the corresponding whole-R CPU reduction in parentheses. Several rows overlap and must not be added directly.

| Rank | Idea | Part | R CPU touched | Expected gain | Risk | Cheapest test | Source and licence mark |
|---:|---|---|---:|---|---|---|---|
| **1** | Cache replayed prediction blocks and retain the native predictor | Model prediction | 9–16% | 25–35% (3–5%) | Byte-identical | `test_p9_selfcal_model.py`, forced multiblock replay | P9, #65, #430 receipts. from GPL source: `wsclean/wgridder/wgriddingmsgridder.cpp` |
| **2** | Fuse convolution output, residual subtraction and integrated-map maintenance | Högbom resync | 15–28% | 8–18% (1–5%) | Byte-identical | 2048² sparse resync microbenchmark, joined fixture | #157, #487. from GPL source: `radler/cpp/algorithms/subminor_loop.cc` |
| **3** | Blocked FFT layouts and SIMD across independent transforms | Gridder and convolution FFT | 20–35% | 10–25% (2–8%) | Byte-identical layout first, tolerance for new FFT | One-thread 2048² and 4096² transform microbenchmarks | #411, #157. from GPL source: `ducc/src/ducc0/fft/fftnd_impl.h` |
| **4** | Skip solve-excluded visibility interpolation with frozen prediction geometry | Model prediction | 9–16% | 15–40% (1–6%) | Byte-identical retained cells and solve outputs | #620 prediction fixture with 25–75% flags | P9, #620. from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h` |
| **5** | Reduced-resolution inversion and prediction with protected edges | Major cycle | 25–35% | 20–45% (5–16%) | Changes results, science route | #408 dirty-image fixtures, then `dev-img-3k` | #408, G7. from GPL source: `wsclean/gridding/msgridder.cpp`, `wsclean/wgridder/wgriddingmsgridder.cpp` |
| **6** | Dedicated compact sub-minor execution without redundant working-map updates | Högbom CLEAN | 17–30% | 30–65% (5–18%) | Science route relative to R0s, byte identity target within existing fast mode | #541 simulated fixtures and joined replay | #541. from GPL source: `radler/cpp/algorithms/generic_clean.cc`, `radler/cpp/algorithms/subminor_loop.cc` |
| **7** | Smaller resident Sd representation to avoid extra iterations and chunk reloads | Calibration | 8–16% plus preparation | 12–20% (1–3%) | Byte-identical | `dev-smoke-sky-sd` with forced two-chunk budget | QuartiCal MIT, `gains/delay_and_offset/kernel.py`, selfcal-fastest, #622 |
| **8** | SIMD across independent degrid computations | Degridder | 5–13% | 10–30% (0.5–4%) | Byte-identical if reduction order retained | #620 kernel timing and adjointness tests | DF2a. from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h` |
| **9** | Phase reuse and sparse model w-screen evaluation | Gridder and predictor | 3–8% | 20–50% (0.5–4%) | Byte identity for exact reuse, tolerance for new vector maths | Single-plane sparse/dense screen microbenchmark | DF2a, #620. from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h` |
| **10** | Compact contiguous channel-run indexing | Gridder layout | 4–10% | 10–25% (0.5–2.5%) | Byte-identical | DF2 fixture with contiguous and fragmented flags | DF2a, #500. from GPL source: `ducc/src/ducc0/wgridder/wgridder_impl.h` |
| **11** | Row-oriented active-cell traversal and independent-cell SIMD | Sd kernel | 8–16% | 5–15% (0.5–2%) | Byte-identical | #414/#622 solver microbenchmark at one thread | QuartiCal MIT, `gains/delay_and_offset/kernel.py` |
| **12** | Fuse exclusion and residual construction | MAD preparation | 1–2.6% | 10–25% (<0.5% likely) | Byte-identical | #623 synthetic fixture | QuartiCal MIT, `flagging/flagging_kernels.py`, #435, #623 |

### What the breakdown must confirm

1. **The imaging share.** I expect approximately 70–75% of R's CPU in the three images. A substantially smaller share would promote the calibration work.
2. **The PSF and major-cycle split.** Separate layout construction, gridding, degridding, FFTs, screens and image conversion. Record actual grid dimensions, support and plane counts.
3. **The resync bill.** Count resyncs by cause, including tau, threshold and periodic triggers. If they consume over 25% of R's CPU, move the dedicated sub-minor path up.
4. **Prediction replay.** Confirm the six predictions of four distinct blocks, their individual CPU costs and the amount of memory available to retain them.
5. **Sd iteration work.** Measure active cells, trace iterations, finishing iterations, reduction time and reload cost independently.
6. **Single-core versus parallel overhead.** Compare identical work at one and sixteen threads, including CPU time per visibility and per resync. Separate the extra work inherent in the algorithm from memory contention, allocation, synchronisation and idle-worker overhead.

**My decision for the coordinator:** start ranks 1 and 2 as byte-identity engineering investigations, make rank 3 the main #133/#411 project, and prepare the science proposals for ranks 5 and 6. The pending breakdown should determine which of those two larger algorithmic investigations goes first.