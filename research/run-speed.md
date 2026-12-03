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

### 6.3 Selfcal on the D imaging cut: where the time goes (measured, main's code)

*2026-12-02: the imgcut on nash is gone (found 2026-12-02, its deletion not
recorded), and `make_imgcut.py` was never committed. The figures stand.*

- **Cut** (`nash:~/rang-data/outputs/20261130-run-speed/imgcut/img.ms`,
  `scripts/make_imgcut.py`): target scan 4, its first 300 s, all 63
  antennas and 4,096 channels; 74,214 rows; DATA = D's CORRECTED_1GC, FLAG
  as D had it before selfcal. Config `imgcut/img.yaml` = D's
  `cfg/uhf-dev.yaml` with image 2,048² and `image.column`,
  `selfcal.input_column` DATA. Run under a 4-slot lent hold, py-spy at 5 Hz
  (`ab-img/prof-selfcal.json`), branch code at H1 (main's solve path).
- **Image stage** 1,024 s (17 min). **Selfcal** 3,641 s:

  | round | image | model | solve | apply |
  | --- | ---: | ---: | ---: | ---: |
  | 1 | 0.8 (H1 reuse) | 266.7 | 479.5 | 256.1 |
  | 2 | 981.7 | 244.9 | 282.7 | 123.3 |
  | final | 951.2 | | | |

- **Profile** (share of the selfcal wall): GeMClean 53.9 %; the solves
  21.5 %, of which `load_averaged` 20.6 % and the solver kernel 0.8 %.
  Inside `load_averaged`, NumPy's weighted sums (`_load_averaged` lines
  414-434, what H2 moves to the core) are about 16 % and reading the
  columns (`Table.getcol`) about 6.5 %. The model is 13.7 %: the predict
  5.1 %, filling MODEL_DATA before it is overwritten
  (`WriteBack.ensure_column` → `write_model_data.init`) 4.7 %, writing 4.2 %.
- So on D the 10.7 ks selfcal solve is the averaging, not the solver: H2
  (and the antenna-parallel kernel, which matters only without
  `average_time`) target it; the unneeded MODEL_DATA initialisation is a
  further candidate.

### 6.4 Calibrate on the D cut: where the time goes (measured, main's code)

- **Cut** (`cut/cut.ms`, `scripts/make_cut.py`): scans 1-5 of D, 195,300
  rows (1934-638 and 3C 286 120 s each, J1609+2641 scans 3 and 5 whole,
  target 300 s), all 4,096 channels, flags before D's flag stage; flagged
  by `rang-core flag` first (1,230 s). Config `cut/cut-cheap.yaml`: D's with
  `calibrate.model: {source: setjy, standard: Stevens-Reynolds 2016}` (a
  point model: the lsm predict is P5, another task's) and image 2,048².
- **Run**: `scripts/cal_prof.sh`, 6-slot hold (`RANG_HEAVY_SLOTS=60`),
  py-spy at 2 Hz; 4,230 s wall at 1.43 cores (`cal-prof/time-calibrate.txt`).
  Tables: K 7.7 min after the start, G 3.4, B 3.5, Gsec 13.0, F 22.1, Gpol
  10.1, Kcross 3.5, Xf 3.3, Df 3.7.
- **Profile** (`cal-prof/prof-calibrate.json`): `load_averaged` 76 % of the
  wall; NumPy's weighted sums in `_load_averaged` about 58 % (self time of
  its lines 412-447), the column reads 7 %, flag writes 7 %, `flag_rows`
  6 %. The replay's counted pass loads 24.6 % and its solve pass 22.7 %
  (the second load is what P8 removes). The solver kernels are under 2 %.
- So calibrate, like the selfcal solve, is the averaging and the second
  pass, not the solvers: H2 and P8 target both.


### 6.5 H2, step 3, P8, H3b and P0 on dev-smoke (measured 2026-11-30, glacier)

- **Arms.** `origin/main` e74c2919 (worktree `run-speed-base`) against this
  branch at 1df0782d (main merged, 4aecf1ae), each extension built
  `maturin develop --release` in its own venv. `tools/dev_bench.py dev-smoke`
  from this branch for both arms, on glacier (Windows, 16 threads) under a
  shared 6-slot hold, `--threads 6`, in the order branch-1, main-1, main-2,
  branch-2. Fixture copied from nash (`column_sha256` as its manifest; the
  manifest's `ms` pointed at the copy, D's `cfg/` and lsm catalogue copied to
  `D:/rang/tmp/20261130-run-speed/Dcfg`). Results:
  [results/run-speed/dev-smoke-glacier/](results/run-speed/dev-smoke-glacier/).
- **dev-smoke as merged did not run, on main either**, so `dev_bench` changed
  its smoke config (a16ffe21, 1df0782d; the fixture's purpose, not the code
  under test): one selfcal term for its one round (D has two: refused by the
  config check); Df dropped (no solutions on 240 s of 1934-638); the target
  applied without F, Kcross and Xf (with them apply flagged 98.6 % of the
  target, because the secondary's flagging left J1609+2641 87 % flagged) and
  imaged at 2 joined channels out (at 4 and 2, with F, output channel 0 had no
  weighted visibilities). A first pass that stopped at Df still gave K..Xf
  byte-identical between main ×2 and the branch.
- **Identity (rule 1): pass.** Every table file (189 under `calibrate/`) and
  every FITS (15 from `image`, 30 from `selfcal`) has the same SHA-256 in all
  four runs. The files that differ, between the two main runs as much as
  between main and branch, are the JSON reports with timings: `summary.json`
  of each stage and `image-report.json` (P0 adds keys to it). Net of
  timing, path and version keys, main-1 and branch-1 reports agree except
  `gemclean` and `gemclean_sha256` (each arm's own binary).
- **Speed (rule 2)**, seconds, main-1 / main-2 against branch-1 / branch-2:

  | stage | main | branch | |
  | --- | --- | --- | ---: |
  | calibrate | 103.3 / 103.3 | 91.5 / 84.7 | -15 % |
  | selfcal solve (round 1) | 10.9 / 11.0 | 3.6 / 3.5 | -68 % |
  | image (GeMClean wall) | 59.7 / 60.8 | 50.9 / 50.9 | -16 % |
  | selfcal stage | 91.1 / 90.4 | 80.7 / 79.5 | -12 % |
  | flag + apply | 86.8 / 86.0 | 87.7 / 87.3 | (unchanged code) |
  | whole bench | 346.0 / 344.1 | 315.7 / 306.0 | -10 % |

- **What this covers.** H2 (the core's averaging sums: `cal_average_accumulate`
  present in the branch's extension, absent from main's; both calibrate and
  selfcal average in time), H3b and P0
  (GeMClean multiscale on a joined 2-channel image). **Step 3** (antenna-
  parallel sums) switches on for intervals of at least 65,536 cells (an
  averaged interval of 1,953 baselines × 256 channels has 0.5 M); which of
  dev-smoke's solves took it is not logged, so its share of the timing is not
  separated; identity holds either way, and its unit test compares 1 and 4
  threads bit for bit. **P8 is not exercised by dev-smoke:** every one of its
  24 solve plans is one chunk (counted by wrapping `cal_chunks.plan`), also at
  `data.memory_limit_gb` 1.5 (1.0 refuses: an interval needs 1.03 GiB), and a
  `PassCache` is made only for a replay in more than one chunk. Its evidence is
  `tests/test_run_speed_pass_cache.py`: a gain solve in one chunk per
  solution interval, averaged and not, gives the same gains, flags, row
  weights and iterations bit for bit with the cache as when every pass reads
  its chunk, with cache hits counted. P8 keeps the first pass's arrays in
  `.npy` files beside the MS (removed after the solve), so a D-size
  calibrate needs that disk beside the MS, not memory. Peak RSS is not
  reported on Windows.
- **Not measured here.** Linux (nash): the user quota left no room for the
  dev-cal (43 GB) and dev-img-3k (34 GB) copies before the release; the H2
  identity against NumPy on Linux rests on `tests/test_run_speed_average.py`
  in CI. Small cut, 256 channels: D's 4,096-channel solves average 16 times
  more cells per row, so the shares in 6.3 and 6.4 are the guide to the saving
  there, not these percentages.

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
the second measurement (7.2).

### 7.2 P2 on the D imaging cut (nash, 8-slot lent hold, one run each)

*2026-12-02: the imgcut on nash is gone (found 2026-12-02, its deletion not
recorded), and `make_imgcut.py` was never committed. The figures stand.*

The imaging cut of 6.3 (`imgcut/img.ms`, 74,214 rows, 1,024 channels read),
D's image settings: 6,144² at 3″, 8 channels out from 1,024 (4 averaged),
joined, 2-term fit, multiscale, briggs 0.5, auto-mask 5, auto-threshold 3,
mgain 0.9, `-nmiter 2 -j 8 -multiscale-cache-gb 16`
(`scripts/p2_nash.sh`; `-j 16` in the first version, lowered to 8 so the
job fitted the lock's lent slots). Reference: the branch before P2
(`run-speed-gem`, d49144cc: H3a, H3b, P0), against `run-speed-p2` 791a580d.
Scored by `p2_score.py` against section 7, frozen before this run;
[results/run-speed/p2-dcut/](results/run-speed/p2-dcut/).

| criterion | reference | P2 | frozen bound | |
| --- | ---: | ---: | --- | --- |
| restored MFS max \|Δ\| (Jy) | | 7.5e-9 | ≤ 9.71e-5 (σ_MAD) | pass |
| MFS model flux (Jy) | 5.0342452316 | 5.0342452313 | ±0.1 % | pass (6e-11) |
| components, major cycles | 7,715, 2 | 7,715, 2 | ±2 %, equal | pass |
| minor + resync (s) | 3,761 | 2,552 | ≤ 3,385 | pass (-32 %) |
| minor (s) | 2,148 | 1,172 | | -45 % |
| resync (s) | 1,613 | 1,379 | | -14 % |
| wall (s) | 5,578 | 4,210 | | -25 % |
| peak RSS (GB) | 60.9 | 56.2 | | |

Both criteria sets pass on both images (S3 and the D cut): P2 meets its
frozen tolerance. Peak RSS ran 0.9 GB over the 60 GB booked for the
reference arm; the next D-size GeMClean booking should ask for 64 GB.

## 8. v0.4.0 against main on dev-smoke, and Df back in dev-smoke (measured 2026-11-30, glacier)

These are timings on a small cut (dev-smoke, 298,809 rows, 256 channels),
not a full-size figure.

- Archive: [results/run-speed/bench-040-vs-main/](results/run-speed/bench-040-vs-main/).
- Scratch: `D:/rang/tmp/20261130-bench-040/`, removed after the hand-back.

### 8.1 Df back in dev-smoke (`tools/dev_bench.py`, branch `dev-smoke-df`)

- The smoke configuration now runs the whole calibrate chain, Df included
  (df-gauge fixed its gauge). The target is applied with K, B, Kcross, Xf
  and Df. F stays out (8.2).
- Main 2dcc8e0b plus this tools-only change (c9ec2425), two runs on glacier
  under a shared 6-slot hold, `--threads 6`:
  - 248.2 s and 243.8 s; calibrate 79.0 s and 75.6 s;
  - 0 differences between the runs over 635 hashed files.
- Df flags 10.4 % of its solutions.
- Applying K, B, Kcross, Xf and Df flags no further cells of J1609+2641 or
  the target: 37.8 % before and after.
- Kcross and Xf were never the problem. Both are pooled from J1331+3030 and
  flag nothing new.

### 8.2 F in the target apply: an open fault, not a fixture quirk

With F in the target apply (gainfield J1609+2641), apply still flags 98.5 %
of the target: main with Df in, against 98.6 % before the Df fix. The chain
below comes from the kept MS and tables (`fprobe.py`,
`fprobe-fullapply.txt`, `fullapply-*.json`).

1. After the flag stage, J1609+2641 is 59.2 % flagged in scan 3 and 54.1 %
   in scan 5.
2. **Gsec does not converge on scan 3.** Its `converged_fraction` is 0.5
   over the two intervals, after 50 iterations.
   - Scan 3: 11 of 63 antennas flagged in both polarisations, 31 in at
     least one.
   - Scan 5: none flagged.
3. K, B and Gsec are applied in calflag mode before Asec. Asec then takes
   the secondary from 74.3 % to 87.2 % flagged:
   - scan 3: 81.1 % → 94.5 %;
   - scan 5: 67.4 % → 79.9 %.
4. F is solved on what is left.
   - Scan 3: it flags 57 of 63 antennas (62 in at least one
     polarisation). The unflagged amplitudes have a median of 8.2.
   - Scan 5: it flags 1 antenna, with a median amplitude of 1.47.
5. Scans 3 and 5 bracket the target scan 4. Linear interpolation ORs the
   flags of the two brackets (`caltable._interpolate`, after CASA's
   CTTimeInterp1). So 62 of 63 antennas are flagged on the target, and so
   are 98.5 % of its cells.

Scan 3's data do not explain step 2:

- **Amplitudes**, with the flag-stage flags: the XX median is 2.231 in
  scan 3 and 2.210 in scan 5. The per-antenna medians span 1.85-2.70 and
  1.81-2.71.
- **Time coherence** per baseline, |Σ V| / Σ |V| over each 112 s scan:
  median 0.999 in both scans; 10th percentile 0.998 and 0.997.
- **Model:** MODEL_DATA is 1 + 0j in both scans.
- **Averaging:** `calibrate.average_time: false` gives the same failure
  (`main-noavg.json`), so this is not the Df gauge fault's averaging path:
  - Gsec flags 42 antennas in at least one polarisation in scan 3 and 0 in
    scan 5;
  - F flags 58 and 1;
  - the target is 98.5 % flagged.

**Resolved 2026-11-30 (post hoc, [gsec-scan3.md](gsec-scan3.md)).** Not a
rang fault: residual GSM-900 RFI (931-959 MHz) on baselines over 700 m,
which dev-smoke's flag stage on 16x-averaged channels leaves and D's
full-resolution flag stage removes. The "as clean as scan 5" checks below
missed it (time coherence only). D is not affected. The text below is the
status as first written.

**Status (as first written).** This is a second fault, localised to Gsec's solve on J1609+2641
scan 3. Its cause is not found.

- The scan-3 data look as clean as scan 5's.
- The fault shows on main and on v0.4.0 alike: v0.4.0's calibrate tables
  are byte-identical to main's (8.3).
- Whether D itself has it is unknown, because nash was off limits. To find
  out:
  - check D's `calibrate/summary.json` for Gsec's `converged_fraction` and
    F's per-scan flags;
  - solve Gsec on scan 3 alone, which separates a cold-start or
    convergence fault from a data property.
- Until then, dev-smoke applies the target without F.

### 8.3 Release figure: v0.4.0 against main, whole pipeline on dev-smoke

**Arms.**

- v0.4.0 (6d6396ee), in a detached worktree.
- Main 2dcc8e0b with the tools-only change c9ec2425.
- Each arm's extension was built with `maturin develop --release` in its
  own uv venv (Python 3.13.16). The two `uv pip freeze` lists differ only in
  the editable path.

**Configuration.** One configuration for both arms (`dev-smoke-nodf.yaml`);
the YAML files the two arms wrote are identical.

- It is 2dcc8e0b's dev-smoke configuration: Df dropped, and the target
  applied without F, Kcross and Xf.
- Both versions accept every option in it.
- The 8.1 configuration cannot be used here. v0.4.0 has the Df gauge fault:
  its calibrate failed with "Df wrote no solutions for field 0" after
  1,096 s (`v040-dfprobe.json`).

**Runs.**

- Every run used one `tools/dev_bench.py` (2dcc8e0b's), on glacier, under
  an **exclusive** heavy-lock hold, with `--threads 16`.
- Order: v0.4.0, main, main, v0.4.0, from 22:00 to 22:37 local time.
- The owner was away, so the daytime gate was lifted.

Seconds, run 1 / run 2, and the change in the means:

| stage | v0.4.0 | main | change |
| --- | --- | --- | ---: |
| flag | 35.2 / 35.0 | 34.4 / 34.8 | -1 % |
| calibrate | 983.0 / 993.5 | 59.3 / 57.6 | -94 % (16.9×) |
| apply | 20.7 / 20.6 | 25.3 / 21.1 | +12 % |
| image | 62.5 / 64.8 | 52.7 / 38.6 | -28 % |
| selfcal | 153.3 / 154.1 | 63.1 / 57.5 | -61 % |
| stages | 1,254.7 / 1,268.0 | 234.8 / 209.6 | -82 % (5.7×) |
| bench total (copy and hashing included) | 1,280.9 / 1,294.1 | 260.8 / 234.5 | -81 % (5.2×) |

**Calibrate.**

- The calibrate time is the lsm predict of 1934-638 (7,779 components).
  v0.4.0 predicts directly; main uses P5's recurrence.
- This is inferred, not profiled here. On nash,
  `RANG_PREDICT_METHOD=direct` gave calibrate 1,208 s against 339 s
  (`speed-research.md` section 6).
- H2 and the antenna-parallel solve add to the saving.
- Without calibrate, the other four stages take 273.1 s against 163.8 s
  (1.67×).

**Selfcal** (means of the two runs, v0.4.0 → main):

| step | v0.4.0 (s) | main (s) | why |
| --- | ---: | ---: | --- |
| round-1 image | 64.4 | 0.06 | H1 reuses the image stage |
| solve | 10.7 | 3.0 | |
| model | 5.4 | 5.3 | |
| apply | **4.6** | **12.0** | the copy's write moved into it (8.4) |
| final image | 58.5 | 38.6 | H3b, P0, P2 |

- **Selfcal apply is 2.6× slower on main**: 7.4 s more per round on this
  cut. The cause is not explained here and needs a look before a D-size run.
  *Post hoc, 2026-11-30: explained in 8.4. The copy pass moved into this
  apply (#49); it is not a regression.*
- **Image** run 1 on main (52.7 s) is slower than run 2 (38.6 s), with
  byte-identical outputs.
- **Repeatability.**
  - Main × 2: 0 differences.
  - v0.4.0 × 2: every FITS is equal. Only the two `image-report.json`
    files differ, because v0.4.0's report keeps timing keys that `VOLATILE`
    does not strip.

**What differs, v0.4.0 against main.** 47 files differ (`t-main-1.json`;
scores in `score-v040-vs-main.json`).

- **Flag, calibrate and apply.** Every flag, every calibration table and
  CORRECTED_DATA are byte-identical. Only MODEL_DATA (`table.f17_TSM1`)
  differs, at P5's rounding level (the D check gave 9.2e-15). The JSON
  reports differ in new keys.
- **Image stage.** It reads identical data and stays within section 7's
  tolerance:
  - restored MFS max |Δ| is 4.1e-8 Jy, which is 3.9e-6 σ_MAD
    (σ = 0.0107 Jy);
  - MFS model flux is 9.31284011 against 9.31284009 Jy (2e-9);
  - components are 313,354 in both, with 2 major cycles in both;
  - the dirty images and PSFs are identical.
- **Selfcal round 1.** H1 reuses the image stage, so its products are the
  image stage's.
  - The Sp gains differ by at most 7.8e-7 relative (median 9e-8, over 126
    cells).
  - The difference comes from P2's model rounding and P5's predict.
- **Selfcal final image: outside section 7's tolerance.**
  - The final dirty image differs by 9e-6 σ.
  - The deconvolution amplifies this to a restored MFS max |Δ| of
    0.082 Jy = 7.1 σ (bound 1 σ).
  - Model flux: 5.345 against 4.958 Jy, -7.2 % (bound 0.1 %).
  - Components: 294,321 against 288,663, -1.9 % (bound 2 %).
  - Major cycles: 2 in both.
- **Why the final image moves.** The clean runs into the noise:
  `q_final/q0` is 0.978, with about 290k components. A 1e-6 change in its
  input then moves which components it picks.
  - The input change comes from P2 and P5. The 7 σ comes from a
    deconvolution this sensitive.
  - At these settings, a tolerance on the final image of a dev-smoke
    selfcal is not meaningful. A smoke run that compares images across
    versions needs a threshold above the noise.

### 8.4 Selfcal apply on main: the copy moved into it (measured 2026-11-30, glacier)

**Question.** Section 8.3 has selfcal apply at 4.6 s in v0.4.0 and 12.0 s on
main. Is that a regression?

**Cause.** No: #49 (`research/selfcal-io.md`) moved the input-column copy
into round 1's apply.

- dev-smoke runs `selfcal.rounds: 1`, so 8.3's "per round" figure is round 1.
  Round 1 is the round that carries the copy.
- v0.4.0 copied CORRECTED_DATA to CORRECTED_1GC in a separate pass before
  round 1. That pass was outside every step timing.
- 8.3's arithmetic already pointed this way. The stage time not covered by
  the steps is about 10.1 s in v0.4.0 (153.7 s against 143.6 s) and about
  1.3 s on main (60.3 s against 59.0 s).
- `git diff v0.4.0 origin/main` on the apply path (`cal_selfcal.apply`,
  `cal_apply`, `core_writeback`): the only change in the apply loop is the
  fused copy (`copy_to`) and the in-place output.

**Probe.** One switch on main c7dcb0fd, local and not committed
(`probe.diff`): `RANG_PROBE_SEPARATE_COPY=1` restores the separate copy pass.

- Both arms ran from the same worktree sources, the same extension and
  `tools/dev_bench.py dev-smoke` (c7dcb0fd's, so Df is back).
- Every run was exclusive, with `--threads 16`, in the order fused, separate,
  fused, separate, from 23:20 to 23:37.

| arm | copy (s) | apply (s) | copy + apply (s) | selfcal stage (s) |
| --- | ---: | ---: | ---: | ---: |
| fused (main) | in apply | 13.3 / 12.3 | 13.3 / 12.3 | 40.8 / 39.2 |
| separate (v0.4.0's order) | 9.3 / 9.1 | 4.9 / 4.7 | 14.2 / 13.8 | 41.2 / 40.3 |

- **Separate apply.** At 4.8 s it is v0.4.0's 4.6 s.
- **Fused apply.** At 12.8 s it is 8.3's 12.0 s.
- **Copy plus apply.** Fused is 1.2 s (9 %) shorter than separate.
- **Identity.** The two arms give byte-identical MS columns, tables, gain
  stores and FITS. The only file that differs is `selfcal/summary.json`,
  through `input.copy` and `copied_to`. Fused × 2 gives 0 differences.

**Side note, not acted on.** The fused copy's write adds about 8 s to an
apply that reads, corrects and writes the same 1.2 GB in place in 4.8 s.

- The copy writes a column the apply has just added to the MS (CORRECTED_1GC).
- Writing a fresh column on glacier's D: seems to cost more than
  overwriting one in place.
- A pre-sized column could save some of those 8 s. This is untested.

Archive: `research/results/run-speed/selfcal-apply/` (`summary.json`,
`fused-1.json`, `sep-1.json`, `drive.sh`, `probe.diff`, `steps.log`).
