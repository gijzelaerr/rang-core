# g7-nash: GeMClean against WSClean on nash, G7's pilot comparison redone (paper section 5.2)

Status, 2026-12-22: **measured** (section 8). Sections 1-7 were frozen in `63ece223`, committed
2026-12-22 11:53:48 SAST. The first timed run started at 13:22:42 SAST and the last ended at
19:27:04 SAST. No change was made to sections 1-7 after the freeze.

**Result.** Both pairs pass the frozen image rule (restored difference 0.024 σ, largest 1.9-2.1
mJy), so the times compare the same image.
- **At `-j 16` GeMClean is faster:** 1.49× (GD-WN, accuracy 1e-6) and 1.60× (GC-WM, 1e-4, the
  defaults). The ranges do not overlap.
- **At `-j 1` WSClean is faster in the default pair:** GeMClean takes 1.31× WSClean's wall. In the
  1e-6 pair the two are level (0.997, one run each).
- **Memory:** GeMClean's peak RSS is 2.2× (GD) and 1.7× (GC) WSClean's.
- **CPU time:** equal in the 1e-6 pair. In the default pair GeMClean uses 1.37× WSClean's CPU time.
  Its `-j 16` lead comes from using 12.7-13.1 of the 16 cores, where WSClean uses 5.8-8.9.
- **Amendment 1 (section 9, post hoc, 2026-12-23): WSClean tuned.** Of six threading and I/O
  settings tried against the reference, only `-temp-dir` on `/dev/shm` was faster (2-3 %, for 8.5 GB of tmpfs). With it,
  GeMClean is still faster at `-j 16`, with ranges apart: **1.47× (1e-6) and 1.56× (1e-4)**, same
  image. Side-by-side pairs (9.5) give **1.46× and 1.55×**, with GeMClean's memory 1.09× and
  0.81× WSClean's when its /dev/shm files are counted. These are the paper's figures. The one
  GD run 2.6 % slow (cause unknown) was a one-off.

GeMClean stops after 3 major cycles, WSClean after 5. WSClean stops above the threshold (inner peak
3.47-3.51 mJy against 3.00), so two of G7's class B measures differ as G7 had found (ΔQ/Q 3e-3,
Δ peak 0.47-0.51 mJy). No novelty claim.

G7 ([g7-defaults.md](g7-defaults.md) sections 10-11) timed GeMClean against WSClean 3.7 at
matched gridder accuracy on the ESO 137-006 pilot. It ran on a Windows workstation, with WSClean
in Docker under WSL. Native GeMClean was 1.55× (default form before G7) and 1.52× (coarse)
faster at `-j 16`. GeMClean built in WSL, on the same OS layer as WSClean, was level at `-j 16`
(0.96× of WSClean's wall) and 1.24× slower at `-j 1`. It used 2.0-2.4× WSClean's memory. The
paper (`snelkat-paper`, section 5.2 and the Limitations list) keeps these figures out until a
Linux run replaces them; the owner's rule is speed comparisons only on nash (2026-12-19). This
note is that run. It is a cost comparison at matched accuracy on one field and one host, not a
novelty claim.

## 1. Question and hypothesis

On nash, with both tools built for Linux, are GeMClean's wall time, CPU time and peak memory on
G7's pilot, at G7's settings and matched gridder accuracy, below or above WSClean 3.7's?

Hypothesis, from G7's same-OS figures: at `-j 16` the two are close, between level and 1.5×
in GeMClean's favour; at `-j 1` WSClean's default (WM) is faster than coarse GeMClean (GC);
GeMClean's peak memory is about twice WSClean's. Any outcome is reported, a reversed one
included.

## 2. Data

- **G7's pilot**: ESO 137-006, 512 channels (989.75-1096.54 MHz), 823,500 rows, XX and YY,
  field 0, `DATA`. G7's copy (`D:\rang\outputs\20261103-gemclean-heldout\real\cal.ms`) was lost
  in the 2026-12-10 D: wipe, and no copy is left on nash. It was **rebuilt on nash** on
  2026-12-22. The recipe is G7's: `gainload` and `calibrate` of `examples/gemclean_heldout_real.py`
  at `4eea9dff`, in cal2-rebuild's venv. The inputs are cal2-rebuild's SHA-256-checked pilot store
  (hard links) and gains ([results/cal2-rebuild/README.md](results/cal2-rebuild/README.md)). Run
  root `nash:~/rang-data/outputs/20261222-g7-nash/`, the MS at `inputs/cal.ms`, read-only.
- **Checks, done before freezing:**
  - `calibrate` reports 823,500 rows, a flag fraction of 0.281415 (28.14 %, as cal2-rebuild) and
    101,308 new gain-flag cells.
  - Size: 10,354,016,545 bytes, equal to the copy taken from the workstation on 2026-12-07
    ([v5-obit checks](results/v5-obit/checks/cal.ms.copied)).
  - Main table against that copy's recorded hashes
    ([`cal.ms-sha256.txt`](results/v5-obit/checks/cal.ms-sha256.txt)): 6 of 8 files are equal.
    `table.f0_TSM0` and `table.f1_TSM0`, the tiled data columns, differ. cal2-rebuild found the
    same for DATA and left its cause open. **The input therefore equals G7's in layout, rows,
    flags and size, but not bit for bit in its data.**
- **Smoke run** ([`smoke.sh`](results/g7-nash/smoke.sh), 2026-12-22 11:37-11:52, shared
  4-slot holds, not timed): each arm's command line on a 512 × 512 cut, 100 iterations, 4 threads.
  All four ended with rc 0, in 283 s (GD), 192 s (GC), 283 s (WN) and 163 s (WM). GeMClean's
  reports show f64 at 1e-6 (GD) and f32 at 1e-4 (GC). WSClean loaded the data in memory.
- Both tools read the same rebuilt MS, so the comparison is fair whatever the difference. Its size
  is read in section 4: GD's exact Q/Q0 against G7's `2.649969e-2`. It is reported, not a gate.

## 3. Arms and commands

G7's settings (section 1 of g7-defaults.md), unchanged:

`-size 4096 4096 -scale 3asec -weight briggs 0.5 -niter 1000000 -gain 0.1 -nmiter 1000
-abs-threshold 0.003 -data-column DATA -field 0`

| Arm | Tool | Arm's own flags | Pairs with |
| --- | --- | --- | --- |
| GD | GeMClean, snelkat 0.7.0 | `-double -wgridder-accuracy 1e-6 -no-update-model-required` | WN |
| GC | GeMClean, snelkat 0.7.0 | `-single -wgridder-accuracy 1e-4 -no-update-model-required` (0.7.0's default form) | WM |
| WN | WSClean 3.7 | `-gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required -mgain 0.8` | GD |
| WM | WSClean 3.7 | `-gridder wgridder -pol I -no-update-model-required -mgain 0.8` (its default grid, accuracy 1e-4) | GC |

- Every arm adds `-j <threads>` and `-name <run dir>/<g or w>`.
- WSClean also gets `-temp-dir <run dir>/tmp`. At `-j 1` it gets `-parallel-reordering 1` too,
  as in G7.
- **Neither tool is tuned beyond G7's arguments.**
- GeMClean's major-cycle rule is its own: no `-mgain`, as in G7. `-major-iteration-mode` acts
  only with auto-masking, which is not used here.
- **Not G7's binary.** snelkat 0.7.0 ships defaults that G7's `c7ca268` lacked. They are kept as
  shipped and stated here:
  - `-stop-tolerance 0.02`: stop when the exact peak after a major cycle is below 1.02 × the
    threshold (stop28-default.md);
  - `-stale-floor 0.01`;
  - single-precision multiscale transforms, which play no part here.
- **snelkat**: `snelkat==0.7.0`, the manylinux_2_28 x86_64 wheel from public PyPI. Its SHA-256
  is `7b007ed7…bc0` (checked). It is installed fresh in its own venv (`venv-070`, CPython 3.12.3,
  uv) and run through its `gemclean` console script. The wheel is built for `x86-64` with
  run-time dispatch, as CI builds it.
- **WSClean**: 3.7 (`4f395b2`), the native nash build
  `~/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif`. It is built with
  `-O3 -march=native` for this CPU, SIF SHA-256 `d6b77253…91a6`, the build #430 amendment 14
  used. It runs with `apptainer exec --cleanenv --env OMP_NUM_THREADS=<j>`, binding only the run
  directory.
- Exact command lines: [`g7_nash.py`](results/g7-nash/g7_nash.py) (`command()`); each run
  writes its own `cmd.txt`.

## 4. Matched accuracy

**Definition (G7's, section 3 of g7-defaults.md):** the pairs GD-WN, both at gridder accuracy
1e-6 with no coarser grid, and GC-WM, both at 1e-4 with WSClean's default grid. "Accuracy
matched" in the result means:

1. **Settings, a gate.** GeMClean's own `-report.json` must show its pair's precision and
   accuracy: `gridder_single` false and `wgridder_accuracy` 1e-6 for GD, true and 1e-4 for GC.
   A run that shows otherwise stops the chain. WSClean's log does not print its gridder accuracy
   or grid choice (checked in the smoke run), so its record is the command line in each run's
   `cmd.txt`.
2. **Products, reported beside the times.** G7's exact scoring (section 4 of g7-defaults.md) runs
   on the `-j 16` round-1 models of all four arms, unchanged: [`g7_score.py`](results/g7-nash/g7_score.py)
   and [`compare.py`](results/g7-nash/compare.py), copied with only their imports and paths
   changed. The block check (the exact dirty image against GD's `dirty.fits` to 1e-5 of the peak)
   must pass, or no score is used.
   - Reported per pair: restored rms / σ, largest restored difference, ΔQ/Q, Δ inner peak and
     ΔS/S, with G7's class B bounds beside them.
   - **Known before running:** in G7 the oracle pairs already exceeded two class B bounds.
     ΔQ/Q was −3.1e-3 and −3.3e-3 (bound 1e-3), and the inner peak moved 0.47 and 0.59 mJy
     (bound 0.3), because WSClean stops above the threshold. GC−WM's ΔS/S sat on the 1e-3 bound.
     These measures are therefore not a gate.
   - **The image is held to two bounds:** a common-beam restored-image difference of at most
     0.1 σ in rms and at most 3 mJy in its largest value, on the inner field. G7 had 0.024 σ and
     2.07-2.26 mJy. A pair inside both is written "matched accuracy, the same image". A pair
     outside either is written "matched settings, different products", and its time ratio is
     not quoted as a like-for-like speed figure.
3. **Determinism, reported.** The SHA-256 of every run's model FITS. G7 found GeMClean's models
   identical across repeats and thread counts, and WSClean `minres` different in every run.

## 5. Timing method

- **Host:** nash, 2 × Xeon E5-2695 v4 (36 cores, no SMT, AVX2 and FMA, no AVX-512), Ubuntu,
  `schedutil` governor, as in #430 amendment 14.
- **Pinning (amendment 14's):**
  - `-j 16`: `numactl --physcpubind=5,7,…,35 --membind=1`, 16 cores of node 1 and its memory.
  - `-j 1`: `numactl --physcpubind=35 --membind=1`, one core of node 1.
  - Both tools get the same mask. Everything a run does is under it: staging, pre-read and the
    timed command. Every run is under nice 19 and ionice -c3.
- **Threads:** `-j 16` and `-j 1`, with `OMP_NUM_THREADS`, `RAYON_NUM_THREADS` and
  `OPENBLAS_NUM_THREADS` set to the same number.
- **One exclusive `heavy_lock.py` hold per run.** `run --` waits for an otherwise idle host. Inside
  the hold, in this order:
  1. a real copy of `cal.ms` into the run directory (`cp -a`, checked not to be a link);
  2. `sync`;
  3. the copy and the arm's program files (the venv or the SIF) read in full, so the page cache
     is treated alike for both arms (amendment 14.6; no root, so the cache is not dropped);
  4. the timed command.

  The copy is deleted after the run.
- **Measures, per run:**
  - [`measure.py`](results/g7-nash/measure.py), #430's instrument, copied unchanged: wall
    (monotonic, start to exit), the process group's CPU time, peak summed RSS sampled every
    second, and the neighbour load (host busy cores minus the run's own, mean and p95);
  - GNU `time -v` inside it: user and system time, maximum RSS;
  - phase times and major cycles as each tool already reports them (section 5.1);
  - `numastat` before and after, the hold's lock status, and the quota.
- **Valid** when rc is 0, the mean neighbour load is at most **4 cores** (amendment 14.6), and
  the log shows the pair's accuracy (section 4.1). An invalid run is kept in the record and
  repeated, at most twice.
- **Repeats and order:**
  - `-j 16`: three rounds, in the orders GD GC WN WM / WM WN GC GD / GD GC WN WM.
  - Then `-j 1`: three rounds in the same orders.
- **Budget contingency (written now):** if the four `-j 1` round-1 runs take more than 5,400 s
  together, `-j 1` rounds 2 and 3 run only GC and WM, 0.7.0's default pair. GD and WN at `-j 1`
  then have one run each, reported as such.
- Driver: [`chain.sh`](results/g7-nash/chain.sh). It ends with `EXCLUSIVE-DONE`; then
  [`post.sh`](results/g7-nash/post.sh) runs the scoring under a shared hold.

### 5.1 Phase breakdown (from the normal outputs only)

No flag, instrumentation or profiler is added to a timed run. The breakdown uses what each tool
writes anyway. The logs of every timed run stay in its run directory on nash (`log.txt`,
`time.txt`, `measure.json`, and GeMClean's `g-report.json`).

- **GeMClean** (`g-report.json`, `seconds` and `run.seconds`): read, weights, PSF (2N), initial
  dirty image, major cycles, minor cycles, resyncs, restore and write. The number of major cycles
  and components is also given. Gridding and FFT inside a major cycle are not reported apart in
  the normal output, so they are not split here.
- **WSClean** (its log): the closing `Inversion: …, prediction: …, deconvolution: …` line, the
  number of major iterations, and whether it loaded the data in memory. Reordering and PSF are
  inside these, or not reported apart.

The note reports the medians per arm and thread count.

## 6. Reading (decision rule)

- **Per arm and thread count:** the median and range of the valid runs' wall time, CPU time
  (user + system) and peak RSS.
- **Per pair** (GD-WN and GC-WM, at `-j 16` and at `-j 1`): the ratio WSClean / GeMClean of the
  medians, for wall, CPU and peak RSS. Its range runs from min W / max G to max W / min G.
- **Wording of a pair's wall:**
  - "GeMClean faster" when the two arms' wall ranges do not overlap and GeMClean's lies lower;
  - "WSClean faster" when they do not overlap the other way;
  - "level" when they overlap.

  Like-for-like speed is quoted only for a pair that holds section 4.2's two image bounds.
- **The paper:** each statement in section 5.2's bracket, and the Limitations line on memory,
  is set against the matching measured figure. The figures for 5.2 are GD-WN and GC-WM at
  `-j 16` and `-j 1`. Ranges overlapping, or one pair one way and the other pair the other way,
  are reported as they come.

## 7. Tolerances (frozen)

| What | Tolerance |
| --- | --- |
| Valid run | rc 0, mean neighbour load ≤ 4 cores, the pair's accuracy in the log |
| Scorer block check | exact dirty image vs GD's `dirty.fits` ≤ 1e-5 of the peak |
| "The same image" (per pair) | restored-difference rms ≤ 0.1 σ and largest ≤ 3 mJy, inner field |
| "Faster" | wall ranges of the two arms do not overlap |
| Quota | each run stops before starting if quota + 30 G > 9,500 G |

Scripts: [`results/g7-nash/`](results/g7-nash/) (setup, smoke, driver, instrument, scorer,
chain). Run root `nash:~/rang-data/outputs/20261222-g7-nash/` (`runs/<arm>-j<j>-r<rep>/`,
`scores/`). Raw outputs stay on nash. Compact receipts are committed under `results/g7-nash/`.

## 8. Result (2026-12-22, nash; measured)

All 20 timed runs ended with rc 0 and are valid. Neighbour load was at most 0.28 cores mean and
0.68 cores p95. GeMClean's reports show f64 and 1e-6 (GD) and f32 and 1e-4 (GC) in every run.

The budget contingency of section 5 applied. The four `-j 1` round-1 runs took 10,224 s against
the 5,400 s limit, so `-j 1` rounds 2 and 3 ran GC and WM only; GD and WN at `-j 1` have one run
each. The chain took 13:22:42-19:27:04 SAST. Then the scoring ran under a shared 8-slot hold:
24.5 min, 13.6 GB.

### 8.1 Times, CPU, memory, major cycles

Wall and peak RSS are from `measure.py`. CPU is the process group's user plus system time, and
CPU/wall is that over the wall. Values are medians, with the range in brackets.

| Arm | `-j` | Runs | Wall s | CPU s | CPU/wall | Peak RSS GB | Major cycles |
| --- | ---: | ---: | --- | ---: | ---: | --- | ---: |
| GD (GeMClean, f64, 1e-6) | 16 | 3 | **260.0** [259.8-262.0] | 3,416 | 13.1 | 18.37 [18.36-18.37] | 3 |
| WN (WSClean, 1e-6, no min. grid) | 16 | 3 | **388.4** [385.8-389.4] | 3,436 | 8.8 | 8.35 [8.35-8.38] | 5 |
| GC (GeMClean, f32, 1e-4, default) | 16 | 3 | **174.1** [174.0-174.5] | 2,216 | 12.7 | 13.13 [13.12-13.13] | 3 |
| WM (WSClean, defaults) | 16 | 3 | **278.9** [277.0-278.9] | 1,621 | 5.8 | 7.77 [7.77-7.78] | 5 |
| GD | 1 | 1 | **3,226.7** | 3,127 | 0.97 | 18.27 | 3 |
| WN | 1 | 1 | **3,215.9** | 3,115 | 0.97 | 8.33 | 5 |
| GC | 1 | 3 | **2,143.3** [2,141.7-2,145.4] | 2,076 | 0.97 | 12.87 | 3 |
| WM | 1 | 3 | **1,630.6** [1,627.7-1,640.2] | 1,576 | 0.97 | 7.75 | 5 |

Each ratio is WSClean / GeMClean of the medians, with [min W / max G, max W / min G]. Above 1,
GeMClean is ahead.

| Pair | `-j` | Wall | Section 6 wording | CPU | Peak RSS |
| --- | ---: | --- | --- | --- | --- |
| WN / GD | 16 | **1.494** [1.472, 1.499] | GeMClean faster | 1.006 [0.989, 1.009] | 0.454 [0.454, 0.456] |
| WM / GC | 16 | **1.602** [1.588, 1.603] | GeMClean faster | 0.731 [0.725, 0.733] | 0.592 [0.592, 0.593] |
| WN / GD | 1 | **0.997** (one run each) | see below | 0.996 | 0.456 |
| WM / GC | 1 | **0.761** [0.759, 0.766] | WSClean faster | 0.759 [0.758, 0.765] | 0.602 |

**WN / GD at `-j 1`.** This pair has one run per arm. Section 6's rule, applied to single points,
reads "WSClean faster" by 11 s (0.3 %). One run cannot show a range, and the `-j 1` spreads of the
other arms were up to 0.8 %. We read it as **level** and give the literal wording beside it.

### 8.2 Phases (medians, s; from the normal outputs, section 5.1)

| Arm | `-j` | Read + weights | PSF | Initial dirty | Major cycles | Minor | Resync | Restore + write |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| GD | 16 | 2.2 + 6.6 | 68.4 | 28.6 | 120.1 | 2.7 | 14.6 | 3.1 |
| GC | 16 | 2.2 + 6.6 | 39.5 | 19.1 | 72.9 | 2.7 | 14.1 | 3.1 |
| GD | 1 | 17.3 + 28.5 | 774.3 | 320.1 | 1,823.3 | 2.9 | 181.0 | 6.7 |
| GC | 1 | 17.3 + 28.5 | 517.8 | 217.6 | 1,093.7 | 2.9 | 184.1 | 6.6 |

| Arm | `-j` | Inversion | Prediction | Deconvolution |
| --- | ---: | ---: | ---: | ---: |
| WN | 16 | 214.7 | 110.5 | 42.8 |
| WM | 16 | 148.3 | 69.2 | 42.0 |
| WN | 1 | 1,825.0 | 1,308.6 | 62.8 |
| WM | 1 | 880.7 | 666.7 | 62.1 |

- GeMClean's normal output does not split gridding from FFT inside a major cycle. WSClean's does not
  give reordering or the PSF apart; both are inside its inversion.
- WSClean loaded the data in memory in every run.
- At `-j 1` GeMClean's major cycles and PSF cost more than WSClean's inversion and prediction
  together in the default pair: 1,094 + 518 s against 881 + 667 s. That holds although GeMClean
  runs 3 major cycles to WSClean's 5.

### 8.3 Accuracy (section 4)

- **Settings (4.1):** met in all 20 runs.
- **Products (4.2):** scored on the `-j 16` round-1 models with G7's exact scorer. The block check
  gives the exact dirty image within 6.9e-8 of the peak of GD's `dirty.fits` (bound 1e-5).
  σ = 0.959 mJy, and the common beam is GD's.

| Pair | Restored rms / σ | Largest, mJy | ΔQ/Q | Δ inner peak, mJy | ΔS/S | Frozen image rule |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| GD − WN | 0.0237 | 2.071 | −3.05e-3 | −0.465 | 6.5e-4 | **the same image** |
| GC − WM | 0.0237 | 1.892 | −3.06e-3 | −0.509 | 7.2e-4 | **the same image** |
| GC − GD | 0.0189 | 1.648 | 1.3e-5 | 0.000 | 6.4e-5 | (class B pass) |
| bound | 0.1 | 3 | (1e-3, reported) | (0.3, reported) | (1e-3, reported) | |

| Arm | Q/Q0 | Inner rms, mJy | Inner peak, mJy | Model flux, Jy | Negative, Jy | Pixels |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GD | 2.650117e-2 | 1.0926 | 3.004 | 83.7621 | −7.3984 | 43,369 |
| GC | 2.650150e-2 | 1.0927 | 3.004 | 83.7675 | −7.3888 | 43,473 |
| WN | 2.658221e-2 | 1.0969 | 3.469 | 83.7079 | −7.2522 | 42,558 |
| WM | 2.658279e-2 | 1.0969 | 3.513 | 83.7069 | −7.2496 | 42,623 |

- **Both pairs are inside the frozen image rule.** The times therefore compare the same image at
  matched accuracy.
- As G7 found, WSClean stops above the threshold. Its misfit is 0.3 % higher, so ΔQ/Q and the inner
  peak are outside G7's class B bounds. These were reported, not gated, as frozen in 4.2.
- **Input check.** The rebuilt MS gives GD's Q/Q0 2.650117e-2 against G7's 2.649969e-2 (5.6e-5
  relative, from a different binary). WN's Q/Q0 is 2.658221e-2, equal to G7's WN to the printed
  digits. The data difference of section 2 is therefore too small to show in the scores.
- **Determinism.** GeMClean's model is byte-identical over all repeats and both thread counts: GD's
  in 4 runs, GC's in 6. WSClean's model differs in every run: 4 runs of WN, 6 of WM. This is G7's
  finding for WM, and now for WN too.

### 8.4 Against G7 (Windows/WSL) and the paper

| Pair | G7, Windows native GeMClean | G7, GeMClean in WSL | nash, both native Linux |
| --- | --- | --- | --- |
| 1e-6, `-j 16` | 1.55 | – | **1.49** |
| 1e-4, `-j 16` | 1.52 | 1.04 (LX/WM) | **1.60** |
| 1e-6, `-j 1` | 1.13 | – | **1.00** (level, one run each) |
| 1e-4, `-j 1` | 0.76 | 0.81 | **0.76** |
| Peak memory, GeMClean / WSClean | 2.0-2.4 | 2.0 | **2.2 (GD), 1.7 (GC)** |

**Statements in snelkat-paper section 5.2 that change.** The paper is not edited here.

- The bracketed "to re-measure on nash" text can be replaced. On a Linux host with both tools built
  for Linux (snelkat 0.7.0's PyPI wheel; WSClean 3.7 `-march=native`), at matched accuracy and on
  the same image, GeMClean is 1.49× (1e-6) and 1.60× (1e-4, the defaults) faster at 16 threads.
- **"Level (0.96) at 16 threads", the WSL figure, does not hold on Linux.** That figure came from
  GeMClean's read through 9p in WSL.
- At one thread GeMClean is 1.31× slower with the defaults (as in G7: 1.24× through WSL, 1.31×
  native) and level at 1e-6.
- The Limitations line "2.0 to 2.4 times WSClean's memory … (to be confirmed on Linux)" becomes
  confirmed on Linux at **1.7× (default) to 2.2× (1e-6)**.
- Worth saying with the speed figure: GeMClean's `-j 16` advantage is parallel efficiency
  (12.7-13.1 of 16 cores busy, WSClean 5.8-8.9). With the defaults GeMClean uses 1.37× WSClean's
  CPU time.

### 8.5 Receipts, not checked, cleanup

- **Receipts** ([`results/g7-nash/receipts/`](results/g7-nash/receipts/)):
  - per run: `result.json`, `cmd.txt` and GeMClean's `g-report.json`;
  - `summary.json`/`.md` (from [`collect.py`](results/g7-nash/collect.py)) and `scores/`;
  - `chain.log`, `setup.log`;
  - the rebuilt MS's hashes, the WSClean SIF's provenance and the venv's package list.
- **On nash** (`~/rang-data/outputs/20261222-g7-nash/`, 452 MB): every run's `log.txt`,
  `time.txt`, `measure.json` (per-second samples) and `provenance.json`. Deleted after scoring: the
  MS copies (each right after its run), the rebuilt `cal.ms`, the input links, the FITS files, the
  exact residuals and the venv. Quota was 9,046 G at the end.
- **Not checked:**
  - one field, one host and one image size;
  - no multiscale, masks or channel joins;
  - `-j 1` for the 1e-6 pair has one run each (contingency);
  - WSClean was not tuned (as frozen), and neither was GeMClean;
  - the page cache was warmed, not dropped (no root).

## 9. Amendment 1, 2026-12-22, post hoc: WSClean threading search

**Status: measured** (9.4). Sections 9.1-9.3 were pushed in `bbad6f62` before any of their runs
and are unchanged. Sections 1-8 are unchanged; everything here is post hoc.

**Why.** Section 3 froze "neither tool is tuned beyond G7's arguments", and section 8.4 found
GeMClean's `-j 16` lead to be parallel efficiency (12.7-13.1 of 16 cores busy, WSClean 5.8-8.9).
Before the paper quotes 1.49× and 1.60×, WSClean gets its best threading and I/O settings on this
exact case. The per-second samples of the section 8 runs (`measure.json`, 10 s bins) show WSClean
at 1-2 cores for long stretches: the reordering pass at the start, then "Loading data in memory"
and the prediction's writes in every major cycle. Its log shows it reorders into one part (one
imaging-table entry: Stokes I, one channel), into `-temp-dir`, on nash's home disk.

### 9.1 Prior art in the repository

- caracal-compare-430 section 14.4 (nash, node 1, WSClean 3.7 native): `-parallel-gridding 3`
  saved 30 % there because that job had three joined channels; `-parallel-deconvolution 2048`
  (+6 %) and `-parallel-reordering 16` (+0.3 %) were slower; `-gridder tuned-wgridder` does not
  run ("no appropriate kernel found"); FFTW built for the CPU, 1.1 % slower.
- gemclean.md 5.6: `-parallel-deconvolution 1024` at `-j 8` on small simulated skies, faster on
  two of three, under load (not a claim).
- p11-parallel-deconv.md: WSClean's `-parallel-deconvolution 2048` as an oracle arm (WSL).

### 9.2 Plan, frozen here

- **Unchanged:** the input (the cal.ms recipe of section 2, rebuilt in a new run root and checked
  against [`receipts/cal.ms.sha256`](results/g7-nash/receipts/cal.ms.sha256)), the WSClean 3.7 SIF,
  every argument of section 3, `-j 16`, the node-1 mask, nice 19 / ionice -c3, one exclusive hold
  per run with copy, sync and pre-read, `measure.py`, and section 7's validity rule.
- **Candidates** (only options that change threading or I/O, not the method; each added to the
  arm's section 3 command line):

  | Label | Extra WSClean flags | Expectation from 9.1 / the log |
  | --- | --- | --- |
  | T0 | none (section 3's command, the reference) | the bar; also a same-day check against 8.1 |
  | T1 | `-parallel-reordering 16` (default 4) | likely null: reordering is one pass |
  | T2 | `-parallel-gridding 4` | likely null: one imaging-table entry |
  | T3 | `-no-reorder` | reads the MS directly every cycle instead of the reordered file |
  | T4 | `-temp-dir` on `/dev/shm` (tmpfs, bound into the container) | the reordered and predicted files in memory; tmpfs use is sampled and reported as memory |
  | T5 | `-parallel-deconvolution 2048` | deconvolution is ~42 s of 279-388 s; changes the deconvolution, so the image rule gates it |
  | T6 | `-parallel-deconvolution 1024` | as T5 |
  | T7 | per arm, every single T1-T6 with a lower wall than that arm's T0, combined (the faster of T5/T6 if both) | run only for an arm with two or more such singles |

  Not screened: `-deconvolution-threads` (its default is `-j`, so 16 already); `-j` other than
  16 (fixed by the comparison); `-gridder tuned-wgridder` (does not run, 9.1); `-channels-out`,
  `-no-min-grid-resolution` for WM, `-mgain` and the like (they change the image or the accuracy).
- **Screen** ([`wsc-tune/screen.sh`](results/g7-nash/wsc-tune/screen.sh), driver
  [`wsc-tune/tune.py`](results/g7-nash/wsc-tune/tune.py), which calls `g7_nash.py`'s `run`
  unchanged): first GD and GC once each (a same-day drift check of section 8.1, and the models the
  scorer needs, since section 8's FITS were deleted), then each candidate once on WM and on WN,
  alternating the order per candidate. About 95 min. A candidate that fails is recorded as "does
  not run" and the screen goes on. The screen runs are not counted in the rounds.
- **Selection, per arm:** the candidate with the lowest screen wall, by any amount (this errs in
  WSClean's favour), among valid runs whose product passes section 4.2's image rule against its
  GeMClean pair (WN against GD, WM against GC; G7's scorer and `compare.py`, unchanged, on this
  amendment's GD and GC models, [`wsc-tune/score.sh`](results/g7-nash/wsc-tune/score.sh)).
  Products are scored in ascending order of wall, under a shared hold after the screen, never
  between timed runs, and the first that passes is the winner.
- **Null outcome:** if T0 is the winner of an arm, that arm gets no new rounds and section 8's
  figure for it stands.
- **Determinism check:** this amendment's GD and GC models against the SHA-256 in section 8's
  receipts. Equal models show that the rebuilt input and the scored GeMClean products are the
  same as section 8's.

### 9.3 Rounds and reading, frozen here

- **Rounds** ([`wsc-tune/rounds.sh`](results/g7-nash/wsc-tune/rounds.sh)): three fresh `-j 16`
  runs of each arm with its winner, in the orders WM WN / WN WM / WM WN, under the same protocol.
- **Image check reported with the result:** the winners' round-1 models, scored as in section 4.2
  (WSClean's models differ per run). If a round-1 model fails the image rule, that pair's tuned
  ratio is not quoted as a like-for-like speed figure.
- **Reading:** section 6's rule, unchanged: the ratio WSClean / GeMClean of the medians, with the
  range min W / max G to max W / min G, against section 8.1's three GD and GC runs; "faster" when
  the ranges do not overlap. Peak RSS is reported the same way (with T4's tmpfs use added if T4
  wins). Wall, CPU, CPU/wall and peak RSS are reported for every candidate.
- **Drift:** if this amendment's T0 or GD/GC walls lie more than 1 % outside section 8.1's ranges,
  the ratios are also given against the same-day runs, and both are reported.
- **The paper:** the 1.49× and 1.60× figures stand, or are replaced by the tuned ratios, as read
  by this rule.

Run root `nash:~/rang-data/outputs/20261222-g7-wsc-tune/`. MS copies and FITS are deleted after
scoring; logs, `measure.json` and `result.json` stay.

### 9.4 Result (2026-12-22/23, nash; measured)

Sections 9.1-9.3 were committed in `bbad6f62` at 2026-12-22 22:28:20 SAST; the first timed run started at 22:35:10. The screen ran 22:35-00:25 SAST, the rounds 00:52-01:27. Every run ended with rc 0 and is valid
(neighbour load at most 0.28 cores mean). The rebuilt `cal.ms` is equal to section 8's by SHA-256
over every file, and this amendment's GD and GC models are byte-identical to section 8's.

**Screen** (one run each, `-j 16`, node 1; wall from `measure.py`; CPU is user + system):

| Label | Flags | WM wall s | WM CPU s | WM CPU/wall | WM RSS GB | WN wall s | WN CPU s | WN CPU/wall | WN RSS GB | Read |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| T0 | none | 281.0 | 1,632 | 5.81 | 7.75 | 388.9 | 3,429 | 8.82 | 8.35 | reference |
| T1 | `-parallel-reordering 16` | 282.1 | 1,628 | 5.77 | 7.77 | 390.2 | 3,436 | 8.81 | 8.35 | null (+0.4 %, +0.3 %) |
| T2 | `-parallel-gridding 4` | 533.4 | 1,585 | 2.97 | 7.83 | 924.7 | 3,164 | 3.42 | 8.45 | 1.9-2.4× slower; ~3 cores busy, consistent with one gridding job's threads split four ways |
| T3 | `-no-reorder` | 433.2 | 1,860 | 4.29 | 4.37 | 538.2 | 3,668 | 6.81 | 5.01 | 1.4-1.5× slower: reads the MS every cycle; less memory |
| **T4** | `-temp-dir` on `/dev/shm` | **271.8** | 1,617 | 5.95 | 7.68 (+8.46 tmpfs) | **381.0** | 3,434 | 9.01 | 8.36 (+8.46 tmpfs) | **faster by 3.3 % and 2.0 %** |
| T5 | `-parallel-deconvolution 2048` | 307.1 | 1,678 | 5.46 | 9.05 | 416.5 | 3,503 | 8.41 | 9.52 | slower: deconvolution 68 s instead of 42 s |
| T6 | `-parallel-deconvolution 1024` | 284.2 | 1,663 | 5.85 | 8.52 | 394.3 | 3,484 | 8.83 | 9.06 | slower: deconvolution 46 s |
| T7 | – | – | – | – | – | – | – | – | – | not run: only T4 beat T0 in either arm |

- **T4's gain is in the prediction**, the writes of the model visibilities to the temporary
  files: 62.8 s instead of 70.1 s (WM) and 104.1 s instead of 112.0 s (WN). Inversion and
  deconvolution do not change. Its tmpfs held 8.46 GB at its peak (sampled every 2 s), memory
  that `measure.py`'s RSS does not count.
- **What stays serial.** Even with T4, WSClean keeps 5.9 (WM) and 9.0 (WN) of 16 cores busy.
  The reordering pass and the "Loading data in memory" step of every major cycle run on one or
  two cores, and no option screened here parallelises them.
- **Drift check.** T0 lies within 1 % of section 8.1's ranges (WM 281.0 s against 277.0-278.9;
  WN 388.9 s inside 385.8-389.4). GC (173.9 s) is 0.1 s below its range (174.0-174.5), within 1 %. **GD (268.8 s) lies 2.6 %
  above section 8.1's 259.8-262.0 s**, more than 1 % outside, so section 9.3's drift rule
  applies and the WN ratio is also given against this run. GD's model is byte-identical to
  section 8's, so the input and the work done are the same.

**Selection.** T4 has the lowest wall in both arms. Its screen products pass the image rule
(scored first, as frozen): GD − WN 0.0237 σ and 2.071 mJy; GC − WM 0.0234 σ and 2.401 mJy
(bounds 0.1 σ and 3 mJy). The scorer's block check gives 6.9e-8 of the peak. **The winner is
T4 for both arms.**

**Rounds** (three fresh runs per arm with T4):

| Arm | Wall s | CPU s | CPU/wall | Peak RSS GB | + tmpfs GB | Major cycles |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| WN + T4 | **381.2** [381.2-382.8] | 3,422 | 8.98 | 8.35 [8.35-8.35] | 8.46 | 5 |
| WM + T4 | **271.7** [270.4-271.8] | 1,612 | 5.93 | 7.74 [7.68-7.77] | 8.46 | 5 |

**Ratios** (section 6's rule; WSClean with T4 over section 8.1's GeMClean runs):

| Pair | Wall | Section 6 wording | CPU | Peak RSS | Peak RSS + tmpfs (at most) |
| --- | --- | --- | ---: | ---: | ---: |
| WN+T4 / GD | **1.466** [1.455, 1.473] | GeMClean faster | 1.002 | 0.455 | 0.915 |
| WM+T4 / GC | **1.561** [1.550, 1.562] | GeMClean faster | 0.727 | 0.589 | 1.234 |
| WN+T4 / GD, same-day GD (drift rule) | 1.418 [1.418, 1.424] | (one GD run) | 0.964 | 0.454 | 0.914 |

**Image check of the rounds (section 9.3)**, round-1 models with G7's scorer: GD − WN+T4 0.0237 σ
and 2.071 mJy; GC − WM+T4 0.0235 σ and 1.948 mJy (bounds 0.1 σ and 3 mJy). **Both pairs are the
same image**, so the tuned ratios are like-for-like. As in section 8.3, WSClean stops above the
threshold (inner peak 0.47-0.51 mJy above GeMClean's, ΔQ/Q −3.0e-3); these are reported, not
gated. WSClean's models differ in every run, as before.

**What changes for the paper.**
- With WSClean's fastest threading and I/O setting found here, GeMClean stays faster at 16
  threads, with ranges that do not overlap: **1.47× at 1e-6 and 1.56× at 1e-4 (the defaults)**,
  in place of 1.49× and 1.60×. Against the same-day GD run, the 1e-6 figure is 1.42×.
- The tuning is worth 2-3 % to WSClean on this case, and it costs 8.5 GB of RAM as tmpfs. Counted
  with that, WSClean's memory is at most 16.2-16.8 GB (the two peaks need not coincide), level
  with GeMClean's (GeMClean 1.09× at 1e-6, 0.81× at 1e-4). Two pairings are possible for the
  paper: the tuned speed with the tuned memory (1.47×/1.56× faster, memory 1.09×/0.81×), or
  WSClean's defaults for both (section 8: 1.49×/1.60×, memory 2.2×/1.7×). This note does not
  choose; it is the coordinator's call.
- The tuning does not change the reason for the lead: WSClean's serial reading and reordering
  steps keep it at 6-9 of 16 cores busy, against GeMClean's 12.7-13.1.

**Not checked:** other WSClean options that change the method or the accuracy (out of scope by
9.2); `-j` above 16 for WSClean; a tuned GeMClean; a dropped page cache (no root).

Receipts: [`results/g7-nash/receipts/wsc-tune/`](results/g7-nash/receipts/wsc-tune/) (each run's
`result.json`, `cmd.txt` and `tmpfs.json`, the screen and rounds logs, the scores, and in `glue/` the
nash-side `go.sh` and `next.sh` that chained setup, screen, the T4 image-rule test, rounds and
scoring, with `tab.py` (as `tab.py.txt`) and the winners' flag files). On nash
(`~/rang-data/outputs/20261222-g7-wsc-tune/`) every run's `log.txt`, `time.txt`, `measure.json`
and `provenance.json` stay. Deleted after scoring: the rebuilt `cal.ms`, the input links and
gains, the venv and wheel, and all 90 FITS files (each MS copy went right after its run). The run
root is 1.5 MB; quota 8,831 G at the end.

### 9.5 Addition, 2026-12-23, post hoc: side-by-side pairs (plan, written before the runs)

The coordinator asked for this, to settle the 1e-6 figure after 9.4's drift. The single same-day
GD run of 9.4 (268.8 s, 2.6 % above section 8.1's 259.8-262.0 s) stays in the record.

- **Input:** `cal.ms` and the venv are rebuilt in the same run root with the same recipe
  (`wsc-tune/setup.sh`). The rebuild is checked against section 8's SHA-256 list, and each
  GeMClean model against section 8's SHA-256.
- **Runs** ([`wsc-tune/pairs.sh`](results/g7-nash/wsc-tune/pairs.sh)): section 5's protocol
  (exclusive, node 1, copy, sync, pre-read, `measure.py`), `-j 16`, in this order:
  - GD, WN+T4, alternating: three pairs;
  - then GC, WM+T4, alternating: three pairs, if the host has room.
- **Reading, frozen here:**
  - Per pair: section 6's ratio of the medians of these runs alone, with the range min W / max G
    to max W / min G; "faster" when the ranges do not overlap.
  - Memory is WSClean's peak RSS plus its peak tmpfs use, at most (the two peaks need not
    coincide), against GeMClean's peak RSS. This is the pairing the paper uses for both speed
    and memory. Section 8's default-settings pair is kept apart.
  - GD's spread is given over every GD run: section 8's three, 9.4's one and these three.
  - If the cause of 9.4's 2.6 % stays unknown, this note says so. A cause is named only if one
    is found.

#### 9.5 Result (2026-12-23 03:03-04:13 SAST, nash; measured)

All 12 runs ended with rc 0 and are valid, with neighbour load 0.23-0.24 cores. The rebuilt
`cal.ms` equals section 8's by SHA-256. Every GD and GC model is byte-identical to section 8's.
The pairs ran in this order: GD, WN, GD, WN, GD, WN, then GC, WM, GC, WM, GC, WM. The chain's
own log was lost: a launch error sent its stdout to /dev/null. Each run's `result.json`,
`log.txt` and `measure.json` are complete.

| Arm | Walls s (pair 1, 2, 3) | Median | CPU s | Peak RSS GB | + tmpfs GB |
| --- | --- | ---: | ---: | ---: | ---: |
| GD | 261.4, 261.8, 261.4 | **261.4** | 3,427 | 18.38 | – |
| WN+T4 | 382.0, 383.9, 381.0 | **382.0** | 3,444 | 8.35 | 8.46 |
| GC | 174.1, 174.8, 174.2 | **174.2** | 2,211 | 13.13 | – |
| WM+T4 | 270.4, 270.3, 271.8 | **270.4** | 1,613 | 7.74 | 8.46 |

The paper's single pairing is tuned WSClean, with its /dev/shm files counted as memory. Under
section 6's rule, using these side-by-side runs only:

| Pair | Wall, W/G | Wording | CPU, W/G | Memory, GeMClean / (WSClean RSS + tmpfs, at most) |
| --- | --- | --- | ---: | ---: |
| WN+T4 / GD (1e-6) | **1.461 [1.455, 1.469]** | GeMClean faster | 1.005 | **1.09** (18.38 / 16.81 GB) |
| WM+T4 / GC (1e-4, defaults) | **1.552 [1.546, 1.561]** | GeMClean faster | 0.730 | **0.81** (13.13 / 16.20 GB) |

- **The 268.8 s GD run of 9.4 was a one-off.** These three GD runs (261.4-261.8 s) lie inside
  9.3's 1 % band. Over all seven GD runs at `-j 16` the spread is 259.8-268.8 s: section 8's
  259.8, 260.0 and 262.0; 9.4's 268.8; and 261.4, 261.8, 261.4 here. Without 9.4's run it is
  259.8-262.0 s. The cause of the 2.6 % is unknown. That run was the first after `calibrate` in
  the setup, with the same model, more CPU time (3,549 s against 3,425-3,446 s) and the same
  neighbour load, but nothing found explains it.
- **The figures for the paper**, tuned WSClean with tmpfs counted:
  - GeMClean is 1.46× faster at 1e-6 and 1.55× faster at 1e-4, with ranges apart, on the same
    image (9.4's image check).
  - GeMClean's memory is 1.09× and 0.81× WSClean's.
  - 9.4's figures from separate rounds (1.466 and 1.561) agree to within 0.6 %.
- **Kept apart, the default-settings pair** (section 8): 1.49× and 1.60× faster, and GeMClean's
  memory 2.2× and 1.7× WSClean's.
- Receipts: [`receipts/wsc-tune/pair/`](results/g7-nash/receipts/wsc-tune/pair/), `tab2.txt` and
  `setup2.log`. Deleted on nash: the rebuilt `cal.ms`, the input links and gains, the venv, the
  wheel and the 20 FITS files. The run root is 2.1 MB, and the quota was 8,831 G at the end.

## 10. Amendment 2, 2026-12-23: WSClean 3.8 against 3.7 (plan and rule, written before any 3.8 run)

**Why.** There was no particular reason for the paper to use 3.7 rather than 3.8 (owner,
2026-12-23). [#47](https://github.com/gijzelaerr/snelkat/issues/47) found 3.8 level with 3.7 at
16 threads and 6–23 % slower at one thread with minres, on glacier (WSL). This amendment is a
check, not a redo. Its purpose is to decide which version the paper's WSClean tables use.

**Build.** WSClean 3.8 (tag `v3.8`, commit recorded), built exactly as the 3.7 SIF of section 3:
the same definition file with only the WSClean revision changed, `-O3 -march=native`, the same
compiler, base image, EveryBeam, IDG and library versions. Record the SIF SHA-256. A library that
3.8 forces to change is recorded by name and version, and the build is still used.

**Runs.** Section 5's protocol (exclusive hold, node 1, copied input, sync, pre-read,
`measure.py`), on section 9.5's rebuilt input, checked against section 8's SHA-256 list:
1. `-j 16`, tuned (T4, `-temp-dir` on /dev/shm): WN+T4 on 3.7 and on 3.8 alternating, three
   pairs, then WM+T4 the same way.
2. `-j 1`, WM (the default settings, without T4): one run of each version, if the host is still
   free after step 3. Otherwise it is left out and reported as not run.
3. #430 R0s, arm Q-conv with the settings of
   [caracal-compare-430 amendment 16](caracal-compare-430.md): three 3.8 rounds alternating with
   at least one 3.7 round as the anchor (3.7, 3.8, 3.8, 3.8 if only one fits; 3.7 and 3.8
   alternating if two fit), on amendment 16's inputs and checks.

The order is 1, 3, 2. The whole check is expected to take about 3–3.5 h, plus about 1.5 h for
step 2. It runs on nash after the cpu-430 chain and before #633 step 1.

**Reading, frozen here.**
- For each pair (step 1) and each round against the anchor (step 3), report the 3.8/3.7 ratio of
  wall, CPU (user + system) and peak memory. Memory uses section 9.5's pairing (RSS plus peak
  tmpfs).
- Image agreement, 3.8 against 3.7, by section 7's "the same image" (restored-difference rms
  ≤ 0.1 σ and largest ≤ 3 mJy, inner field) for step 1. For step 3, use amendment 16's own image
  checks. A miss is reported as is, and is not rerun.
- **Rule.** If 3.8 is within 5 % of 3.7 in wall on every step 1 pair and every step 3 round, the
  paper keeps its 3.7 tables and says that 3.8 was checked and how it differed. Otherwise the
  paper's WSClean numbers move to 3.8, with GeMClean rounds run alongside under a later dated
  amendment.
- 3.8 is run with 3.7's tuned settings. 3.8's own threading options were not searched, so the
  result is stated for those settings only. It is not claimed that 3.7's tuning winner is also
  3.8's.
- A failed run counts as a failure and is not dropped.

### 10.1 Post hoc, 2026-12-23 (written before any 3.8 run; nothing above is changed)

Choices the plan left open, fixed here before the first timed run. Scripts:
[`results/g7-nash/wsc38/`](results/g7-nash/wsc38/), run root
`nash:~/rang-data/outputs/20261223-wsc38/`.

- **Build.** `wsc38/build38.sh` is the 3.7 recipe (`native-oracles/build_wsclean.sh`) with
  `--build-arg WSCLEAN_TAG=v3.8`, in its own directory
  (`~/rang-data/oracles/wsclean-native-nash-3.8/`), so nothing next to the 3.7 SIF is
  overwritten. The definition file is the same one (SHA-256 checked against 3.7's
  `cefa2ae2…`), but for v3.8 it takes its own `else` branch: the full build with
  `cmake --install`, which fetches radler, schaapcommon and aocommon through CMake's
  FetchContent and links them as shared libraries. That is more than "only the WSClean revision
  changed". Their commits are kept as `wsclean-deps.txt`. The podman layer cache is kept, so the
  base and apt layers are 3.7's if they are still cached; the installed packages of the two SIFs
  are listed and compared (`pkgs.diff`).
- **Smoke.** Before the hold, 3.8 runs each timed flag set on a 512-pixel cut of cal.ms
  (`smoke38.sh`, shared hold, untimed, not read).
- **One GD run** (`ref`), the first in the hold, is untimed for the rule. Step 1's image check needs
  GD's beam, σ and dirty image (compare.py's measure), and no GD products are left on nash. Its
  model is checked against section 8's SHA-256.
- **Step 1's image check** uses pair 1's models, which are kept by g7_nash.py's rule (round 1 keeps
  its FITS), as 9.3 did. It uses G7's scorer unchanged and compare.py's measure for WN38−WN37 and
  WM38−WM37 (`compare38.py`), with each against GD beside.
- **Step 3: one anchor.** The plan's 3-3.5 h estimate counts one anchor, so the order is 3.7, 3.8,
  3.8, 3.8 (`q37-1`, `q38-1`, `q38-2`, `q38-3`), all Q-conv. Each 3.8 round is divided by `q37-1`.
- **Step 3's image checks**, amendment 16's measures and R0s's frozen bounds:
  - R against every round;
  - each 3.8 round against the anchor, and the 3.8 rounds against each other;
  - the anchor against amendment 16's c1-c3 (also 3.7), beside;
  - for every image 3, whether it ended at its threshold or at a limit.

  `scatter.py check`, amendment 14's R-Q reading to 1e-9, runs before any pair is read.
- **Step 2's "host still free":** after step 3, no other job waits in heavy_lock's queue, and the
  hold has lasted at most 4.5 h.
- **One exclusive hold** for ref, step 1, step 3 and step 2 (`inner.sh`, with no nested lock).
  `DONE` is written when it ends. All scoring then runs in one shared hold (`score.sh`), so no
  scoring falls between timed runs.
- **A failed run** is logged in `failed.txt` and counted, and the chain goes on to the next run.
- **Inputs are this run root's own.** cal.ms is rebuilt and checked against section 8's list.
  Amendment 14's R0s input is a real copy, checked file by file against `input-check.json`. The
  quota cap is 9,500 G (fair.py's own is 9,800 G).

### 10.1 Change to amendment 2, 2026-12-23, before any 3.8 timing run (owner: "keep it fair and complete")

The 5 % rule was too loose: snelkat's wall lead on #430 is only about 7 %, so a 4 % change in
WSClean would matter. Section 10 changes as follows, and this replaces its rule and step list.

- **Reported whatever it shows.** The paper reports 3.8 for both comparisons (5.2 and #430), in
  wall, CPU and memory. No threshold decides whether it is mentioned.
- **Settings search first.** Compare `wsclean --help` of 3.7 and 3.8, and the 3.8 changelog, for
  new or changed options that affect speed (threading, gridding, reordering, temp files). If
  there are any, 3.8 gets a short search on the 5.2 job at `-j 16`, like section 9.2 (one run per
  candidate, and a candidate is kept only if it is ≥ 2 % faster with the same image). The winner
  is used in the timed rounds. If there are none, 3.7's tuned settings (T4) are used, and the
  note says so.
- **Timed rounds, in one exclusive session, each a triple of snelkat, 3.8 and 3.7, in rotating
  order:**
  1. 5.2, `-j 16`: GD/WN and GC/WM, three triples each.
  2. #430 R0s: R (snelkat) and Q-conv (amendment 16 settings) on 3.8 and 3.7, three triples.
  3. 5.2, `-j 1`, required: GC/WM three triples and GD/WN one triple, matching section 8's counts.
- **Reading.**
  - Per triple: snelkat/3.8, snelkat/3.7 and 3.8/3.7 ratios of wall, CPU (user + system) and
    peak memory, with section 9.5's memory pairing.
  - Per comparison: the median ratio and range, and "faster" by section 6 when the ranges do not
    overlap.
  - Image bounds as before, reported pass or fail. A failed run counts and is not rerun.
- **Paper.** The paper states, for both comparisons, both versions' numbers and which version
  its headline uses. If 3.8 changes snelkat's ratio against WSClean, by any amount, the headline
  moves to 3.8.
- **Estimate.** About 13–15 h of exclusive time: ~1.75 h for step 1, ~4 h for step 2, ~7 h for
  step 3, and up to ~1.5 h for the search. It still runs after the cpu-430 chain and before
  #633 step 1.

### 10.2 How the changed plan is run, 2026-12-23 (written before any 3.8 timing run)

The first "10.1" above (the post hoc choices) stays in force where the change does not replace it.
Its one-anchor order, its step 2 test, its single-GD reference run and the 5 % rule are gone.
The chain of the first plan was stopped before it took the exclusive lock: SIGKILL, so that no
`DONE` was written, and nothing was timed. The 3.8 SIF and the inputs were already made then
(10.3 gives their provenance). The scripts were reworked as follows (`wsc38/`).

- **Settings search.** The `--help` diff of 3.7 and 3.8 (`search/help.diff` in the receipts) and
  the 3.8 changelog list two new options that touch I/O on this job:
  - `-in-memory` ("Read entire data into memory at the start of the run");
  - `-node-local-temp-dir`. Its default is the `-temp-dir`, which T4 already puts on /dev/shm, so
    it cannot do better than T4 here and is not run.

  Excluded, as in 9.2:
  - options that change the method or the data: `-sort-ms`, sisco compression, `-rm-deconvolution`
    and `-multiscale-fits-mask`;
  - facet, BDA and multiscale items, which this job does not use;
  - `-compound-jobs`, which is a rename;
  - `tuned-wgridder`, which is removed in 3.8.

  The changelog's gridder changes ("wgridder recentering", the updated ducc0 wgridder, vectorised
  image-weight gridding) have no option; they are in 3.8 itself. The search runs GD and GC once,
  then 3.8 with T4 and with T4 + `-in-memory` on WM and WN (`-j 16`, one run each). A candidate is
  scored (G7's scorer, compare.py's measure against its GeMClean pair) only if it is at least 2 %
  faster than T4. `select38.py` keeps it only if it is ≥ 2 % faster and the same image. Otherwise
  3.8 uses T4.
- **Triples**, rotating snelkat, 3.8, 3.7 / 3.8, 3.7, snelkat / 3.7, snelkat, 3.8:
  - 5.2 at `-j 16`: GD/WN, then GC/WM. snelkat is 0.7.0 as in section 3. 3.7 uses T4; 3.8 uses
    the search's winner.
  - #430 R0s: R is amendment 14's arm R as it ran there (the CI wheel, `venv-W`, `r-fair.sh`; the
    arm amendment 16's Q-conv ratio is quoted against). Q-conv is amendment 16's on 3.8 and on
    3.7. R's FITS are compared with amendment 14's r1-W by SHA-256. R's quality pairs use
    amendment 14's R scores, which is valid only if its images are byte-identical, and this is
    reported. Each Q-conv run is scored as in amendment 16. Pairs:
    - R against every run;
    - 3.8 against 3.7 within each triple, and each version against itself;
    - 3.7 against amendment 16's c1-c3.
  - 5.2 at `-j 1`: GC/WM three triples, then GD/WN one triple, with section 8's commands
    (`-parallel-reordering 1`, no T4, as section 8 compared them).
- **Image checks for 5.2:** triple 1's `-j 16` models (rep 1 keeps its FITS). The pairs are
  WN38−WN37 and WM38−WM37, and each WSClean model against its GeMClean pair. Results are reported
  pass or fail.
- **Order.** The coordinator moved #633 step 1 ahead of this check, so the exclusive hold now waits
  for the cpu-430 `CHAIN-DONE` and then for `~/rang-data/outputs/20261223-633s1/DONE`. There is
  still one hold for the search and steps 1-3, and `DONE` is written when it ends. Scoring follows
  in one shared hold. `tab38.py` writes `summary.json`, with every ratio of 10.1 and no rule.

### 10.3 Build provenance (2026-12-23, nash)

- The SIF was built in 5 min 49 s, in a shared hold of 8 slots and 16 GB (`build38.sh`).
- WSClean 3.8 is `386ba535d72fca77b141ecac95c06462f7a8da9d` (tag `v3.8`, "WSClean version 3.8
  (2026-11-10)"). The SIF's SHA-256 is
  `37924c2608873120824c7a7e74403d76ab5caa7608eaea4b19f045182fee7877`.
- The fetched dependencies are aocommon `dbee2ed9`, radler `703c1bd7`, schaapcommon `35f91f80`,
  xtensor `f115228a` and xtl `c52350e2`. `libschaapthreading.so` is the one shared library outside
  the system's.
- The definition file's SHA-256 equals 3.7's. Podman reused 3.7's base and apt layers from its
  cache (`b1b5a127`, `4f322aa2`). Both SIFs have the same package list, gcc 13.3.0
  (`pkgs.diff` empty), and `PORTABLE=OFF`.
- A first launch ran an empty copy of the script, because the ssh pipe did not carry it. It did
  nothing and exited 0, and is kept as `build38-empty-script.log`. The build was then run from the
  checkout.

### 10.4 Amendment, 2026-12-23 22:50 SAST: an RF arm (`-fast-subminor`), post hoc

**This arm was added after the coordinator saw #633 step 1's result** (compact-subminor-633.md,
"Step 1 result"). There, F (R plus `-fast-subminor`) met every T2 bound against WSClean 3.7. It
used 0.144× R's deconvolution CPU and 0.527× its whole-image CPU, on image 1 alone, built from
main `000d234f`. The arm is post hoc. It is written and pushed before any timed round that
includes it. At the time of writing, only the settings search had run (GD, GC, then 3.8 T4 WM;
the rest of the search was running). No triple had started. Nothing else in the protocol
changes.

1. **#430 R0s: arm RF.** RF is R's build, amendment 14's arm R as it ran there (`venv-W`), plus
   `-fast-subminor` appended to `image.extra_args` of R0s's selfcal config
   (`q/rang-selfcal-r0s-rf.yaml`, made by `q38.py`).
   - **A correction to the brief:** R is not the released 0.7.0 wheel. It is amendment 14's CI
     wheel of `4846ab73` (2026-12-21 09:23). That commit is an ancestor of `v0.7.0` (`3e354051`),
     and no commit between them touches `core/src`. So R and RF run the 0.7.0 code, but not the
     0.7.0 PyPI wheel file.
   - **Four arms in three rounds**, rotating R, RF, Q(3.8), Q(3.7) / RF, Q(3.8), Q(3.7), R /
     Q(3.8), Q(3.7), R, RF.
   - **Scoring.** Each RF run gets post.sh's R scores (PyBDSF catalogue, gains, Q1 with
     amendment 14's K and r1-Q cell mask; `post-rf.sh`).
   - **Image bounds.** All five of R0s's frozen bounds apply to RF against each Q-conv run. RF
     against R is reported beside them.
   - **R stays** and is still reported.
2. **5.2 jobs: no RF arm.** The 5.2 job is Högbom, but GD and GC run with GeMClean's own
   major-cycle rule (no `-mgain`, section 3). `cli.rs` at v0.7.0 refuses `-fast-subminor` without
   `-mgain` or `-minor-to-threshold` ("radler's candidate set is defined on the peak fraction").
   An RF arm there would need a second flag that changes the arm's major-cycle rule, so RF is left
   out of 5.2, at `-j 16` and at `-j 1`. GD+`-mgain 0.8`+`-fast-subminor` would be a new arm and
   would need its own amendment.
3. **Post hoc:** RF is post hoc, as stated above.
4. **Build check.** After the timed hold, in the shared scoring hold (`rfcheck.py`), step 1's F
   argv is run once with R's build (`4846ab73`) and once with a fresh release wheel of main
   `000d234f` (step 1's venv was deleted from nash), on one staged copy of the input, untimed.
   - The FITS are compared byte for byte. If they are not identical, `imgdiff.py` gives the
     difference against the T2 bounds.
   - `git log v0.7.0..000d234f -- core/src` lists 6 commits. Those that touch `core/src/gemclean`
     are `0f3894ab` (`-minor-psf n`, the multiscale resync's PSF window) and `21fdee9f`
     (multiscale shape spectra in f32). Both are multiscale only and do not touch the Högbom loop.
     If the images differ anyway, the cause will be named.
5. **How WSClean runs its minor and sub-minor loops here** (from the command lines, `--help` and
   the logs only):
   - **5.2 (WN, WM), 3.7 and 3.8 alike.** The loop is Högbom (no `-multiscale`), with
     `-gain 0.1`, `-mgain 0.8`, `-nmiter 1000` and `-abs-threshold 0.003`. There is no mask and no
     `-parallel-deconvolution`.
     - The sub-minor optimisation is WSClean's default. `-no-fast-subminor` is not given; its help
       reads "Do not use the subminor loop optimization during cleaning. Default: use the
       optimization." 3.7's help adds "(non-multiscale)".
     - The logs of both versions say "… in this major iteration with sub-minor optimization".
       There were 5 major iterations in the 3.8 T4 search runs and in 9.5's 3.7 runs.
   - **#430 Q-conv, 3.7 and 3.8 alike.** The loop is Högbom, with `-gain 0.1`, `-mgain 0.9`,
     `-auto-threshold 0.5`, `-auto-mask 10`/`6`, `-channels-out 3 -join-channels
     -fit-spectral-pol 2` and `-major-iteration-mode single`. `-auto-mask-nmiter 12` applies to
     image 3 only. There is no `-parallel-deconvolution`.
     - The sub-minor optimisation is the default. Amendment 16's c1 image-3 log says "6081 in
       this major iteration with sub-minor optimization".

     No WSClean, radler or ducc0 source was read.
   - GeMClean's own help describes `-fast-subminor` as radler's candidate set: "WSClean's default
     Högbom".
6. **Hours.** RF adds three R0s runs, about 25 min each with staging, and three scoring passes
   of about 12 min each. The build check adds about 30-40 min. So the exclusive time grows by
   about 1.3 h, to about 14.5-16.5 h, and the scoring by about 1.2 h.
   - The settings search ran in its own exclusive hold (`inner.sh`, from 22:20). Its step
     markers were set beforehand so that it ends after the search.
   - The steps then run in one further exclusive hold (`inner2.sh`), which `chain.sh` takes as
     soon as the first one ends. `DONE` is written when it ends.

### 10.5 Note, 2026-12-23 23:05 SAST: a neighbour's delete inside the search hold

At about 22:32 SAST another agent on nash deleted about 70 GB without `ionice`. That was inside
the search hold (`inner.sh`, exclusive from 22:20). Hold 2 (the timed triples) started at
22:51:53, after the delete, so no timed triple was in that window.

The search runs in the window, from their `measure.json` (neighbour cores = host cores minus
the run's own, once a second; I/O is not sampled):

| Run | Start | Wall (s) | Neighbour mean | Neighbour max (at) |
| --- | --- | --- | --- | --- |
| s-T4-WM (3.8) | 22:28:52 | 271.68 | 0.30 | 1.45 (t = 228 s, 22:32:40) |
| s-T4-WN (3.8) | 22:33:45 | 373.24 | 0.25 | 1.33 (t = 247 s) |
| s-IM-WM (3.8), for comparison | 22:46:56 | 273.64 | 0.23 | 1.12 (t = 1 s) |

- s-T4-WM has the only rise that fits the delete: about 1.3-1.45 cores for about 12 s
  (t = 218-230 s). That is far below the validity limit of 4 cores. Its wall is 0.5 % above 9.5's
  3.7 T4 figure (270.4 s), which is within run-to-run spread.
- The search decision does not depend on it. A disturbance can only have slowed s-T4-WM, and
  `-in-memory` was already 0.7 % slower than it (the rule asks for ≥2 % faster). So 3.8 uses T4
  either way.
- Decision: nothing is rerun. The search is one run per candidate and not a triple. The runs
  stay in the record as they are.

### 10.6 Result, 2026-12-24 (nash, measured)

Run root `nash:~/rang-data/outputs/20261223-wsc38/`. Compact receipts are in
[`results/g7-nash/wsc38/receipts/`](results/g7-nash/wsc38/receipts/):
- `tab.md` and `summary.json`, with every ratio and every triple;
- `runs.json`, with each run's `measure.json` (samples dropped), `result.json` and `tmpfs.json`;
- `compare.md`/`.json`, the 5.2 image check;
- `pairs.json`, the #430 pairs against R0s's bounds;
- `rfcheck.json`, `search.json`, `help.diff`, `chain.log`, and the 3.8 build files in `build/`.

**How the runs went.**
- The settings search ran in its own exclusive hold, 22:20-22:51.
- Hold 2 (`inner2.sh`) held the host exclusively from 22:51:53 to 12:58:55, 14 h 07 min. It ran
  36 timed runs (step 1 18, step 2 12, step 3 12), all with rc 0 and all valid.
  - The neighbour load was 0.22-0.31 cores mean in every run.
  - `failed.txt` is empty.
- Scoring ran in one shared hold and ended 16:25 (`CHAIN-END rc=0`).
- No timed run fell in the window of the 22:32 delete (10.5).

**Settings search (10.2).** 3.8 with T4 + `-in-memory` against T4: WN 0.998×, WM 1.007×.
Neither is ≥ 2 % faster, so 3.8 ran with T4, the same settings as 3.7.

In the tables below, ratios are the median of the per-triple ratios, with their range. "Faster"
and "level" follow section 6: faster when the ranges of the two versions' times do not overlap.

**5.2, `-j 16`** (snelkat is 0.7.0; three triples each)

| Job | Wall s: snelkat / 3.8 / 3.7 | snelkat/3.8 | snelkat/3.7 | 3.8/3.7 wall | 3.8/3.7 CPU | 3.8/3.7 memory |
| --- | --- | --- | --- | --- | --- | --- |
| GD/WN | 262.0 / 372.4 / 383.3 | 0.703 [0.702-0.724] | 0.682 [0.680-0.703] | 0.971 [0.967-0.972], 3.8 faster | 0.956 | 1.020 |
| GC/WM | 175.0 / 274.0 / 273.8 | 0.638 [0.637-0.643] | 0.642 [0.637-0.643] | 0.999 [0.998-1.008], level | 1.023 | 1.021 |

**5.2, `-j 1`** (section 8's commands)

| Job | Wall s: snelkat / 3.8 / 3.7 | snelkat/3.8 | snelkat/3.7 | 3.8/3.7 wall | 3.8/3.7 memory |
| --- | --- | --- | --- | --- | --- |
| GC/WM, 3 triples | 2140.6 / 1667.4 / 1638.5 | 1.284 [1.283-1.284] | 1.307 [1.301-1.309] | 1.018 [1.014-1.019], 3.8 slower | 1.044 |
| GD/WN, 1 triple | 3220.2 / 3216.2 / 3276.5 | 1.001 | 0.983 | 0.982 | 1.040 |

GD/WN at `-j 1` has one triple, as section 8 had. Its ranges are single points, so section 6
cannot decide it. `tab38.py`'s "faster" wording on that row is not a section 6 verdict.

**#430 R0s** (three rounds of four arms)

| Arm | Wall s, median [range] | CPU s | Memory GB |
| --- | --- | --- | --- |
| R (`4846ab73` CI wheel) | 1524.2 [1523.5-1526.2] | 15522 | 28.6 |
| RF (R + `-fast-subminor`) | 1178.6 [1176.6-1185.5] | 10029 | 28.6 |
| Q-conv, 3.8 | 1610.6 [1581.9-1615.5] | 7855 | 88.2 |
| Q-conv, 3.7 | 1673.5 [1630.7-1684.1] | 7843 | 88.4 |

| Ratio | Wall | CPU | Memory |
| --- | --- | --- | --- |
| R/Q3.8 | 0.948 [0.943-0.964] | 1.98 | 0.327 |
| R/Q3.7 | 0.912 [0.905-0.934] | 1.98 | 0.324 |
| Q3.8/Q3.7 | 0.962 [0.939-0.991], 3.8 faster | 1.00 | 0.998 |
| RF/Q3.8 | 0.736 [0.728-0.745] | 1.28 | 0.325 |
| RF/Q3.7 | 0.708 [0.700-0.722] | 1.28 | 0.322 |
| RF/R | 0.773 [0.772-0.777] | 0.646 | 0.99 |

**Image checks.**
- **5.2 (section 7's "the same image", triple 1's `-j 16` models, σ 0.959 mJy): all six pairs
  pass.**

  | Pair | rms/σ | Largest |
  | --- | --- | --- |
  | WN38−WN37 | 0.0135 | 0.34 mJy |
  | WM38−WM37 | 0.0155 | 0.64 mJy |
  | WN38−GD, WN37−GD, WM38−GC, WM37−GC | 0.023-0.024 | 2.07-2.45 mJy |

- **#430, R0s's frozen bounds** (q1_f 0.001, q2 0.015, flux_m1 0.002, flux_bdsf 0.002, imgdiff
  0.1). `scatter.py check` passed. R's FITS are byte-identical to amendment 14's r1-W in all
  three rounds, so R's scores are amendment 14's. Every Q-conv image 3 ended at its threshold,
  not at a limit, after 5-6 major iterations.
  - R against each of the six Q-conv runs: comparable, all five measures within bounds.
  - R against amendment 16's c1-c3: comparable.
  - 3.8 against 3.7 within each triple: comparable.
  - Each version against itself: comparable.
  - The 3.7 anchor against c1-c3: comparable.
  - **RF against each Q-conv run (10.4's rule): fail, 18 of 18 pairs.**
    - flux_m1 is off by 0.40-0.42 %, against a bound of 0.2 %.
    - The other four measures are within bounds: q1_f ≤ 0.094 %, q2 ≤ 0.16 %, flux_bdsf
      ≤ 0.041 %, imgdiff 0.030-0.037.
  - RF against R, reported beside: it misses on q1_f (0.106 %) and flux_m1 (0.47 %).
  - RF's 60 FITS are byte-identical across its three runs.
- **10.4 item 4, the build check: pass.** Step 1's F argv gives byte-identical FITS, 20 of 20,
  with R's build (`4846ab73`) and with main `000d234f`. imgdiff's difference is 0.

**Reading.**
- **Section 10.1's paper rule.** 3.8 changes snelkat's ratio against WSClean in every
  comparison:
  - #430 R/Q goes from 0.912 to 0.948;
  - 5.2 `-j 16` GD/WN goes from 0.682 to 0.703;
  - 5.2 `-j 1` GC/WM goes from 1.307 to 1.284;
  - 5.2 `-j 16` GC/WM barely moves, from 0.642 to 0.638.

  By the rule, the paper's headline WSClean numbers move to 3.8, and both versions' numbers are
  stated.
- **3.8 against 3.7.**
  - 3.8 is faster on 5.2 GD/WN at `-j 16` (−2.9 %) and on #430 Q-conv (−3.8 %).
  - It is level on GC/WM at `-j 16`.
  - It is slower on GC/WM at `-j 1` (+1.8 %).
  - It uses about 2-4 % more memory on 5.2.
  - Its images are the same as 3.7's.
- **RF is about 26-29 % faster in wall than Q-conv, and about 23 % faster than R, but it is not
  comparable by the frozen bounds.** Its flux_m1 misses in every pair, so the arm fails 10.4's
  rule. Its speed is not a claim.
  - #633 step 1 met T2 on image 1 alone. The full five-step selfcal chain shifts flux_m1 by
    about 0.4 %.
  - Why it does so is not established here. No further run was made.
- **WSClean 3.8's log format.** 3.8 no longer prints the "Inversion: …, prediction: …" line, so
  `runs.json` has no inversion, prediction or deconvolution split for 3.8. Only wall, CPU and
  memory are compared.
- **What R is.** R and RF run the 0.7.0 code through the `4846ab73` CI wheel, not the PyPI wheel
  file (10.4).
