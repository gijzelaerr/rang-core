# g7-nash: GeMClean against WSClean on nash, G7's pilot comparison redone (paper section 5.2)

Status, 2026-12-22: **protocol frozen; not yet run.** Sections 1-7 are written and committed before
the first timed run. Any later change is dated and labelled post hoc.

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
