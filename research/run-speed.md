# Run speed: a MeerKAT run made faster (proposal, 2026-11-30)

Status: **proposed**, frozen before any code of this branch (`run-speed`).
Changes that only make the run faster are judged by section 4; anything that
changes a result is section 5 and does not ship as a default under this note.

## 1. Profile (UHF gate run D, nash, rang 0.4.0 wheel, read only)

Run root `nash:~/rang-data/outputs/uhf-gate-20261126/D/` (MS `1752418159.ms`,
1,437,408 rows, target ILTJ153010 878,850 rows in scans 4 and 7, 4,096
channels, 63 antennas; config `cfg/uhf-dev.yaml`; `rang-core run` under a
32-slot hold, GeMClean at 32 threads). Stage walls from the run's
`state.json` (total 182,501 s, 50.7 h; `R/chain-steps.log`):

| stage | wall (s) | inside |
| --- | ---: | --- |
| flag | 4,890 | |
| calibrate | 38,991 | K, G, B, Gsec, Asec, F, Gpol, Kcross, Xf, Df; ~1.0 core for hours (`R/chain-guard.jsonl`) |
| apply | 2,991 | |
| image | 28,105 | one GeMClean run on CORRECTED_DATA |
| selfcal | 107,331 | round 1: image 28,587, model 2,650, solve 10,742, apply 1,464; round 2: image 23,298, model 2,544, solve 11,110, apply 1,453; final image 23,741 |

- Solves (calibrate and both selfcal solves) run on about one core for hours.
- Imaging uses 5-14 of 32 cores, falling over a run. Inside one image
  (`selfcal/ILTJ153010/round-1/image-report.json`; 6,144² at 3", 8 channels
  out, multiscale with 8 scales up to 649 px, 472k components, 5 major
  cycles): minor 19,756 s, resync 6,222 s, gridding 891 s. The multiscale
  minor loop and the resync are ~96 % of imaging.
- **Duplicate work.** `image/ILTJ153010/` and `selfcal/ILTJ153010/round-1/`
  hold the same 45 FITS files, every SHA-256 equal (only `image-report.json`
  differs: it records the argv). The argv differ only in `-name` and
  `-data-column` (CORRECTED_DATA against CORRECTED_1GC, the copy of
  CORRECTED_DATA that selfcal makes from this run's apply). That is 28.1 ks
  (15 % of the run) with no effect on any product. There is no second
  `image` stage after selfcal in this configuration; selfcal's final image
  is the run's last image.

## 2. Hypotheses

- **H1 (duplicate image).** When the `image` stage of the same run imaged the
  same data with the same GeMClean binary and the same arguments (up to
  `-name`, and a column that holds the same values), selfcal round 1 can
  take that image instead of running GeMClean. Expected saving: one image,
  28 ks on D.
- **H2 (solves on one core).** The calibrate and selfcal solves spend their
  time outside the multithreaded Rust kernels: serial reading of the MS
  columns, Python-side averaging and preparation, and the replayed stop
  test reading each chunk twice. A profile on a cut decides which; the fix
  parallelises or removes that work with a fixed reduction order.
  Expected: selfcal solve 10.7 ks → under 2 ks, calibrate 39 ks → under
  10 ks (to be revised from the profile before code, as a dated amendment).
- **H3 (multiscale scaling).** The minor loop and the resync of
  `core/src/gemclean/multiscale.rs` scale poorly past ~10 threads because of
  serial sections (peak search reductions, per-component subtractions on
  small regions, allocation per iteration) between parallel parts.
  Expected: a measured speed-up of the minor loop and resync at 32 threads
  on a D-like cut; size set from the profile.

## 3. Data and settings

- Cuts made on nash under `~/rang-data/outputs/20261130-run-speed/` from
  D's MS (read only): a subset of scans and times, all antennas and
  channels; the exact TaQL selection and row counts are recorded in
  section 6 when made. Windows and glacier fixtures for Rust profiling.
- Every comparison: the same cut, the same config, `origin/main` at the
  branch point (`5191b699`) against this branch, built the same way.
- Jobs under `nice -n 19 ionice -c3` and `tools/heavy_lock.py run` with
  honest slots; exclusive timing runs only after H has released its
  28-slot booking. Runs made under shared holds are labelled so.

## 4. Decision rule for pure-speed changes (frozen)

A change ships as a default when, on the cut and on the test fixtures:

1. **Identity:** every FITS product and every gain table/store it touches is
   byte-identical to `origin/main` on the same inputs (SHA-256 of each file;
   for a gain store, every array equal bit for bit). JSON reports may differ
   only in timing, path and the new provenance keys.
2. **Speed:** the stage it targets is at least 10 % faster in wall time,
   median of the runs made (at least two per arm when under shared holds).

Where a parallel reduction has to change the order of floating-point sums,
the change does **not** ship under rule 1; it needs an amendment to this
note, dated before its measurement, with its tolerance (for gains: max
|Δg| / |g| and for images: max |Δ| / peak) and its oracle.

Oracle for how fast is fast: WSClean wall time on matched settings
(`D/R/time-ws3c-clean.txt`, the post chain's WSClean run) and the CARACal
arm (`D/caracal`, QuartiCal and CASA) for the calibration and selfcal
stages. These are reported next to rang's figures; no novelty is claimed
from a speed-up of rang against itself.

## 5. Changes that alter results (separate proposals, not defaults)

Listed only; each needs its own frozen measurement before it ships:

- shallower intermediate selfcal images (a higher threshold or fewer major
  cycles in rounds before the last);
- fewer or smaller multiscale scales;
- a cheaper solver convergence test.

## 6. Measurements

### 6.1 H1, the duplicate image (implemented; measured on D's own products)

- **Change** (`python/rang/core_pipeline.py`): the `image` stage records
  `selfcal_attempts_before`; selfcal round 1 copies the image stage's files
  (`_image_stage_reuse`) when that stage finished after every other stage
  that writes the MS, before any selfcal attempt, with the same GeMClean
  binary and the same argv up to `-name` and `-data-column`, on the column
  round 1 reads or the one selfcal's input column was copied from after this
  run's apply, without a FITS mask or a written model, and every file still
  has the SHA-256 the image stage recorded. Otherwise GeMClean runs as before.
  The round's record gains `reused_from` and `reused_column`.
- **Identity (rule 1).** On run D, `image/ILTJ153010/` and
  `selfcal/ILTJ153010/round-1/` hold the same 45 FITS files and
  `image-mask.json`, every SHA-256 equal (`image/summary.json` against
  `selfcal/summary.json`, read 2026-11-30); only `image-report.json` differs
  (its argv). The copy is those bytes, so round 1's products, and everything
  after them, are those of main. `tests/test_run_speed_image_reuse.py`
  (stand-in GeMClean; POSIX): reused on the first selfcal and on a rerun
  (fused copy and complete copy), every file equal to the image stage's;
  not reused after `--force image` following selfcal, with a different
  round-1 threshold, an edited image file, or an apply finished after the
  image stage. 43 selfcal tests pass on nash; CI green.
- **Saving on D (rule 2).** One GeMClean run less: round 1's image was
  28,587 s of selfcal's 107,331 s (the image stage itself, 28,105 s, stays).
  The copy is 46 files, about 7 GB. Run total 182.5 ks → about 154 ks (-15.7 %).

### 6.2 H3a, the multiscale cache sized to memory (implemented; measured on S3)

- **Change** (`core/src/gemclean/multiscale.rs`, `cli.rs`): the shape
  convolvers and the twice-convolved PSF sets may hold
  `-multiscale-cache-gb`, else the memory `-memory-limit` leaves above the
  resident memory, else half the available physical memory (Linux
  `MemAvailable`, Windows `GlobalMemoryStatusEx`), never under the old
  2 + 2 GB; half each. A rebuilt convolver has the same bits (the code's
  own note), so only the rebuild count changes. `cache_bytes` in the
  report is now a measured key (`test_gemclean_report_determinism`).
- **Why.** D's round-1 image (6,144², 8 channels, 10 scales) built 3,430
  convolvers and 745 twice-PSF sets for 1,076 sub-minor loops: one
  convolver is 1.81 GB and one twice-PSF set 2.4 GB, so the old budget held
  one convolver and one set.
- **Identity (rule 1).** S3 of the GeMClean benchmark
  (`D:/rang/data/20261102-gemclean-bench-sims/s3.ms`), 4,096² at 1″,
  4 channels out joined, 2-term fit, multiscale, auto-mask 5, auto-threshold
  3, mgain 0.9, `-nmiter 3`, `-j 6`: all 25 FITS byte-identical between
  main (`5191b699`), the branch at its default budget (4 GB on that host)
  and the branch with `-multiscale-cache-gb 30`.
- **Speed (rule 2)**, Windows host, shared 6-slot hold, one run each:

  | arm | convolvers built | twice-PSF sets | minor (s) | resync (s) | clean total (s) | wall (s) |
  | --- | ---: | ---: | ---: | ---: | ---: | ---: |
  | main | 172 | 7 | 127.7 | 92.1 | 253.1 | 284.1 |
  | branch, 30 GB | 7 | 4 | 69.7 | 95.8 | 193.9 | 222.0 |
  | branch, 30 GB (repeat) | 7 | 4 | 69.1 | 97.3 | 193.4 | 221.4 |

  Minor loop -45 %, wall -22 %. The resync (beam convolutions) is
  unchanged. D-like 6,144² images rebuilt far more (3,430 builds); their
  saving is not measured yet.

## 7. Amendment, 2026-11-30, before any P2 measurement: the P2 tolerance

P2 (speed-research P2): each multiscale shape is convolved on the smallest
grid of 2, 3, 5 and 7 factors from `n + side/2 + 1` up to `2n`
(`Convolver::compact`) instead of `2n`. Mathematically the same linear
convolution; the FFT rounding differs (unit test: within 1e-12 of the
peak on a 96² image), and a rounding change can flip a component pick, so
it is judged by a tolerance, not rule 1. Frozen now, for every image of
the measurement (S3 on glacier; the D imaging cut on nash), against
`origin/main` built the same way and run with the same arguments:

1. restored MFS image: max |Δ| at most one residual MAD sigma (the main
   run's `residual_mad_sigma` of its report);
2. MFS model: total flux within 0.1 % of main's;
3. components and major cycles: within 2 % and equal;
4. speed: the minor loop plus resync at least 10 % faster (rule 2).

Oracle: main's 2n-grid convolution (the same code path, `Convolver::new`).

### 7.1 P2 on S3 (glacier, shared 6-slot hold, one run each)

S3, 4,096² at 1″, 4 channels out joined, 2-term fit, multiscale, auto-mask
5, auto-threshold 3, mgain 0.9, `-nmiter 3 -j 6 -multiscale-cache-gb 30`;
reference: the branch before P2 (H3a, H3b; its FITS equal main's,
section 6.2). `D:/rang/tmp/20261130-run-speed/s3-p2/`.

| criterion | reference | P2 | frozen bound | |
| --- | ---: | ---: | --- | --- |
| restored MFS max \|Δ\| (Jy) | | 7.5e-9 | ≤ 2.41e-5 (σ_MAD) | pass |
| MFS model flux (Jy) | 7.8572175675 | 7.8572175651 | ±0.1 % | pass (3e-10) |
| components, major cycles | 22,900, 3 | 22,900, 3 | ±2 %, equal | pass |
| minor + resync (s) | 174.0 | 134.9 | ≤ 156.6 | pass (-22 %) |
| minor (s) | 72.7 | 45.3 | | -38 % |
| wall (s) | 235.6 | 188.2 | | -20 % |

The FITS are not byte-identical (as expected: rounding); the largest image
difference is 3e-4 of the residual noise. The D imaging cut at 6,144² is
the second measurement (pending).

