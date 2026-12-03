# GeMClean's memory limit for multiscale with several output channels (issue #71)

Engineering note, 2026-12-03, branch `memlimit-71` from `69f9c8de`. Memory work: the bar is byte-identical
FITS, the tests and the gain-hash gate. Host **glacier** (Windows, 16 threads, 63 GB), shared heavy lock, 8 slots,
`-j 8`. Wall times are single runs beside other jobs: **not timings**. Follows
[gemclean-memlimit.md](gemclean-memlimit.md) (section 8) and [p10-fourier-minor.md](p10-fourier-minor.md) (8.1).

## 1. Outcome

- `-memory-limit` is now estimated and checked for `-multiscale` with `-channels-out` above 1, before the first PSF.
  Above the limit the run is refused, as on the single-image path (exit 2, the figure, no image).
- Peak at 6,144², 4 channels, per-loop resync: **24.94 GiB (main, limit 8, extension, `-j 16`) to 18.08 GiB
  (branch, limit 20, binary, `-j 8`)**, the 25 FITS equal. At 3,072² with everything alike: 9.36 to 7.03.
- **6,144² is refused at the default limit 8.** On this 300 s cut the estimate is 18.8 GiB with 4 channels (Fourier resync 19.4) and
  **32.2 GiB with 8** (31.1), which is D's channel count. D images a whole scan, whose visibilities add to that.

## 2. What made up the peak

Measured: main's heap at its highest, 3,072², 4 channels, limit 8, per-loop resync (`-memory-report` of
`gemclean.exe`, the block table; GB = 1e9 bytes). An image is an n² f64 array. The peak was in the **major cycle**,
not the minor loop: the minor loop's arrays were still held.

| part (main) | 3,072² (GB) | 6,144² [E] (GiB) |
| --- | ---: | ---: |
| images: models, models at the cycle's start, residuals, maps, dirty, next residuals, PSFs (4 each, the next ones up to 4), 3 integrated | about 29, 2.19 | 8.4 |
| twice-convolved PSFs, 4 images per scale cached | 24, 1.81 | 1.1 (one scale fits) |
| beams: the part outside the patch, (2n − 1)² f64 per channel, **never read by this loop** | 1.21 | 4.5 |
| beams: half spectrum on the 2n grid | 1.21 | 4.5 |
| the major cycle's work grids (a plane group) | 0.83 | 1.9 |
| visibilities, weights, sorted index, permutation, stored values | 1.51 | 1.4 |
| gridder tables, 0.60 image per channel | 0.18 | 0.7 |
| shape convolvers (spectra and each one's own work space), shapes, lane, scale masks | about 1.1 | about 2 |
| sum | 10.0 | 24.5 (measured 24.94) |

The 3,072² column groups the block table by hand where sizes coincide (29 and 24 are 53 blocks of one
size); the last row is the remainder. The 6,144² column scales the images by the pixels and takes the visibilities from
the cut and the grids from the report. It is an estimate; only its sum was measured.

## 3. The estimate

`memlimit::MultiscaleInputs`, `multiscale_phases`; the caller is `check_memory_multiscale` in `cli.rs`. Its maximum runs
over the phases: read and weights (measured), PSFs and beams (channel by channel), the cycles, the images written. The
terms are buffer sizes, plus:

- the gridder's tables, 5 bytes per pixel and channel (measured 0.60 image at 3,072² and at 512²);
- a pass's screens and tiles, the single-image path's fitted `k_psf` per pixel (measured 2.3-3.2 images in the 2n pass);
- that path's 1.03 margin and its 16 MiB per thread above 8.

**The first version lacked the tables and the passes' term, and the memory test caught it**: with channels one after another it was
1.4 % below the peak (116.6 against 118.2 MB). The terms were then measured on that case and one 3,072² arm. The
other arms of section 4 were not used for them.

The caches and the channels at once are planned from the same figures, so the plan and the check agree.
- Where the 4 GB cache floor does not fit, the caches shrink (one item each at least) before anything is
  refused. A given `-multiscale-cache-gb` is kept, and refused when it does not fit.
- Convolvers are counted at their true size on the compact grid (they were counted at 3n(n + 1) complex), so more of them fit.
- `residual_grid_bytes` returned 0 on a compacted measurement, so the major cycle's reserve was missing. It now reads the plan.

**Linux.** The allocator maps blocks of 4 MiB and more on whole 2 MiB pages, so the estimate rounds the n² images up there
(no effect on Windows). CI's Linux runner, the test at 1,000², three runs: E / M 1.034-1.035 (joined), 1.13 (Fourier) and
1.055-1.056 (separate). **Not valid there for images under about 725²**: their blocks go to glibc, which keeps
freed ones resident. The first pushed test, at 512², failed on it: E 135 MB, M 161 MB, for the heap that Windows had. **No Linux run at a
real size was made** (nash is booked).

**Covered:** joined and separate channels, both resyncs, f32 and f64 gridding, `-auto-mask`, `-fits-mask`,
channel selection and averaging (done before the check). **Not covered, still logged as unchecked:** several polarisations,
single-channel multiscale, `-replay` and `-replay-dump`, `-no-plan-reuse`, `-channels-out` without `-multiscale`. The model-column update
after imaging is not in the estimate (rang always passes `-no-update-model-required`).

## 4. Measurements

The 300 s cut of dev-img-3k (74,214 rows, 1,024 channels, equal to `dsize-cut.json`), the settings of p10 7.2
([run.py](results/multiscale-memlimit/run.py), [records.json](results/multiscale-memlimit/records.json)).
Main is `69f9c8de`'s `gemclean.exe`, the branch that of the commit `c413f0bd`. M is the peak working set, E the estimate, in GiB.

| arm (4 channels, f32, 2 cycles unless stated) | main M | branch M | branch E | E / M | branch at once | FITS | wall main / branch (s, not a timing) |
| --- | ---: | ---: | ---: | ---: | --- | --- | ---: |
| 3,072², limit 8 | 9.36 | 7.03 | 7.85 | 1.117 | 1 of 4 | 25, equal | 223 / 181 |
| 3,072², limit 8, Fourier resync | 10.06 | 7.25 | 7.98 | 1.100 | 2 of 4 | 25, equal | 174 / 159 |
| 3,072², limit 44 | 11.20 | 8.76 | 9.94 | 1.134 | 4 of 4 | 25, equal | 170 / 172 |
| 3,072², limit 44, Fourier resync | 12.18 | 9.76 | 11.25 | 1.152 | 4 of 4 | 25, equal | 142 / 150 |
| 3,072², limit 12, f64 (accuracy 1e-6), 1 cycle | 11.31 | 9.53 | 10.92 | 1.146 | 4 of 4 | 25, equal | 90 / 109 |
| 3,072², limit 14, 8 channels, 1 cycle | 13.66 | 11.91 | 12.61 | 1.058 | 8 of 8 | 45, equal | 120 / 132 |
| 6,144², main at 8, branch at 20 | 24.94 | 18.08 | 19.65 | 1.087 | 1 of 4 | 25, equal | 1022 / 1238 |
| 6,144², main at 8, branch at 20, Fourier resync | 26.36 | 18.10 | 19.80 | 1.094 | 1 of 4 | 25, equal | 900 / 1422 |

- **E is at least M in every arm, and M is under the limit in every arm.** E / M is 1.06-1.15 here and 1.18 on dev-smoke
  (a small image: E is looser where the fixed terms weigh more).
- The last two main rows are p10's archived runs (`dsize-limit8-arms.json`; the extension, `-j 16`,
  exclusive); main was not run again at that size. Their FITS hashes are what the branch's are compared with.
- At a limit that binds, the caches are smaller and rebuild more: Fourier resync, limit 8, 139 twice-convolved sets built against 19.
  That is the price of holding the limit; raising it gives the time back. At limit 44 both build 8.
- Refusals at 6,144², limit 8, about 6 s in, no FITS: 4 channels 18.80 GiB (per-loop) and 19.37 (Fourier); 8 channels 32.16 and 31.11.
- **Wall times:** the table's limit 44 Fourier and f64 rows have the branch 6 % and 21 % slower. Two more pairs each, alternating main and
  branch, gave 141/140 and 174/171 s (Fourier), 88/92 and 109/108 s (f64): the host's load. At 6,144², limit 20, the Fourier arm is the slower of
  the two branch arms, the reverse of p10's result: the caches are at about 2.5 GiB, near the minimum. No arm with a roomy limit was run at that size.
- **The other paths this touches**, main against the final binary, 1,536², limit 8, the same cut: single-channel multiscale (also limit 3;
  3.09 to 2.84 GiB, 5 FITS equal), three channels not joined (3.16 to 2.78 GiB, E 3.05, 20 FITS equal), and a `-replay` of a dump made by main, both
  resyncs (8 FITS each equal). Single-channel multiscale stays unestimated. Its major cycle is now reserved for, so under a binding limit its caches can sit nearer the floor.

**dev-smoke** (1,536², 2 channels, the whole chain through the extensions, default limit 8, `--threads 8`; main's
extension `547df307…`, the branch's `e7e077ca…`; [main](results/multiscale-memlimit/dev-smoke-main.json),
[branch](results/multiscale-memlimit/dev-smoke-branch.json)): 635 hashes, of which 5 differ, all JSON reports: the three
`image-report.json` (the new `memory_estimate`, timings, peaks, paths) and the two `summary.json` (their hashes, the binary's
hash, paths). Every FITS, gain store, table and MS column is equal. The images peak at 2.28 / 1.90 GiB (main / branch; E 2.25) and the
final image at 2.20 / 1.82 (E 2.14), with both channels at once. Limit 44 was not run there: at 8 the limit does not bind.

**Void or superseded runs.** An earlier branch build (b1), before the two missing terms: limit 8, 25 FITS equal, M 7.30 and 7.45.
Its b2 rebuild's arms were withdrawn when the test failed (the binary was moved away and the runs failed at
once); its one finished run has no record. No arm is left out of the table otherwise.

## 5. What was reduced, all byte-identical

1. The beam's outside part is not kept for multiscale (`Beam::convolving`): 4 images per channel. `f` is taken from the PSF.
2. The maps and the models at the cycle's start are dropped before the major cycle: 8 images at 4 channels.
3. The dirty images wait in f32 where every value survives it bit for bit (the single-precision gridder's do), else in f64.
4. With the Fourier resync the models at the cycle's start are copied at its end, not before the minor loop.
5. Cached convolvers hold their spectrum only; `find_maxima` works in the first lane.
6. A shape's spectrum is made from the rows its kernel reaches, not from the whole 2n grid.

**Stopped here.** What is left at D's size is the beams' spectra (4.5 GiB), about 24 images (6.8 GiB) and the caches. The next steps
change bytes or cost time:

- a band-limited beam (`-beam-band`): other bytes;
- the spectra or the dirty images on disk: reads and writes in every resync, or at the run's ends;
- rebuilding the twice-convolved PSFs every loop: time;
- residuals and PSFs held in f32 (about 2 GiB at 4 channels, f32 gridding only): the same bytes, but it touches every loop that
  reads them. Not done.

**The memory test** (`core/tests/gemclean_memlimit.rs`): three channels of 1,000², joined, joined with the Fourier resync, and one after another.
Images equal those without a limit, E is at least the peak working set, and the heap peak is under a fixed number of
images, for the beams' phase and for the cycles (measured 52.95 in the beams' phase; 54.76, 54.76 and 51.75 in the cycles; 3 %
more allowed, so one more image per channel in the cycles fails). Checked by mutation (at the first size, 512²): with the maps and the
starting models kept over the major cycle the heap was 61.47 images against a bound of 57.1, and the test failed. A separate test checks the refusal.

## 6. For the coordinator

- **Behaviour change at merge.** These configurations set `channels_out` above 1 and `multiscale: true` with no
  `memory_limit_gb`, so they run at 8 and will be refused where the estimate is above it. The 6,144² × 8 ones need over 32 GiB
  by the cut's estimate, and more for their own data; none was run:
  - UHF run D's `uhf-dev.yaml` (6,144², 8 channels);
  - `research/results/sband-gate/s0-dev.yaml`, `s0-dev-3c.yaml`, `s1-dev.yaml`, `s1-dev-3c.yaml` (6,144², 8 channels): **the S-band gate is ready and not started;
    set the limit before it runs on this code**;
  - `examples/gc-mosaic/config.yaml` (6,144², 8 channels).

  `tools/dev_bench.py dev-img-3k` (3,072², 8 channels, whole scan) needs more than the cut's 12.6 GiB, so it needs
  `--set data.memory_limit_gb=...` too. `rcw41.yaml` sets 90. The default itself was not touched.
- **`p10-default` (`fd8aa4ce`)**: `git merge-tree` of the two gives **three conflicts**, all small, none in
  `research/`, `docs/` or `python/`:
  - `cli.rs`, `with_cache`: take this branch's `cache_within` call;
  - `multiscale.rs`, `cache_hold`: this branch's line under `if ms.uses_fourier()`;
  - `multiscale.rs`, before `twice_bytes`: p10's `resolved` settings, then this branch's convolver bytes.

  Then two lines that git does not flag and that do not compile otherwise: `ms.fourier_resync` in `check_memory_multiscale` and in
  `cache_within` becomes `ms.uses_fourier()`. Resolved so in a throwaway worktree: `cargo check --tests` passes; no test was run there.
- **Not run:** 8 channels at 6,144² (refusals only); limit 44 at 6,144²; more than 8 threads on the branch (the pipeline's default is every core; the
  estimate's thread term is unmeasured there); Linux at a real size; `-fits-mask` and `-average-channels` against the estimate; the full
  check (left to the merge check); tests on the trial merge with p10.
- **Fragile:** the Linux resident-memory assertion has 3.4 % of slack in its tightest case.
- **Incidents:** two red CI runs (the 512² test on Linux; a Linux-only clippy error in a diagnostic line); 12 slots held in two
  jobs for a few minutes, another ticket queued; the withdrawn b2 build; the first dev-smoke attempt (a relative interpreter path)
  and the first quick check (a stale `docs/cli.md`) failed, and two replay attempts failed on their arguments; a cleanup of
  `%TEMP%/gemclean-memlimit-*` was wider than this task's own folders.
