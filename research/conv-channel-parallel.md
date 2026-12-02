# Channel-parallel convolutions in GeMClean's multiscale loop

Engineering change (AGENTS.md, Claims): a speed-up that must leave every
output bit unchanged. Merges on the tests, the gain-hash gate and
byte-identical outputs; no frozen note. Branch `conv-channel-parallel`,
glacier (Windows, 16 threads, 63 GB), 2026-12-01/02.

## 1. Why

P11's serial thread scaling ([p11-parallel-deconv.md](p11-parallel-deconv.md)
7.3): on S3 cycle 1 (4,096² × 4 channels) minor + resync took 34.5 / 17.1 /
13.1 / 12.4 s at `-j` 1 / 4 / 8 / 16, 2.8× from 16 threads and 5 % from 8
to 16. Every per-channel convolution ran one channel after another, each
spread over all threads at a size where more threads no longer pay.

## 2. Design

In `run_multiscale_masked` (core/src/gemclean/multiscale.rs) the five
per-channel convolution sites now run the channels at once (a rayon
`par_iter` over channels, nested in the run's own pool, so `-j` still bounds
the threads and work stealing splits them between channels and FFT rows):

| site | per channel | before | now |
| --- | --- | --- | --- |
| map convolutions (each sub-minor loop) | shape ∗ map | serial over channels | concurrent |
| twice-convolved PSFs (cache miss) | shape ∗ (shape ∗ PSF) | serial | concurrent |
| default resync | shape ∗ components → model; beam ∗ (model − model at the major cycle) → map | serial, both per channel | two concurrent passes (shapes, then beams) |
| `-multiscale-fourier-resync` | beam (× shape spectrum) ∗ components → map | serial | concurrent |
| Fourier resync, model at the cycle's end | shape ∗ the cycle's components → model, per scale | serial | concurrent |

- **Same arithmetic.** Each channel's convolution is the same FFT pair on the
  same input; its output elements do not depend on which thread computes
  them (no reductions inside a convolution). The element-wise updates
  (`m += d`, `d = m − b`, `w = r − b`, `w −= b`) are the same operations.
  The integrations over channels (`integrate`, the position scan,
  `ordered_dot`) and every reduction are untouched.
- **No locks.** A `Convolver` keeps one work space behind a mutex, and one
  shape convolver serves every channel, while channels may share a `Beam`
  (`beam_of` in the CLI). So each channel gets a *lane* (`Lane`): its own
  `ConvolverBuffers` and an `n × n` image. A lock held across a nested rayon
  loop could deadlock when a stolen task of another channel took the same
  lock; with lanes there is none.
- **Fewer passes over memory.** The components are scattered into the lane's
  image (zero elsewhere), and the convolution's last pass adds its result to
  the model or subtracts it from the map (`Combine::Add` / `Combine::Sub` in
  `Convolver::apply_combine_with`, `Beam::convolve_combine_with`): `m += r`
  and `w −= r` are the same single roundings as a separate output followed
  by the update. Only the scattered pixels are cleared afterwards. The
  default resync's beam pass and the twice-convolved PSFs convolve in place
  (`apply_in_place_with`: the forward pass reads the whole input before the
  last pass writes it). A first version that wrote each result to the lane
  image and then made a separate update and clearing pass spent 4.4 s in the
  Fourier resync against main's 3.9 s (S3 cycle 1, `-j 16`; the `v1` runs of
  section 4.1): those
  2n convolutions are bound by memory bandwidth, and running the channels at
  once does not change that (a diagnostic build of the first version
  with the beam passes one channel after another, a temporary switch not
  committed, gave the same times: 9.6-10.0 s and 8.0-8.3 s at `-j 16`).
- **Work spaces grow, never shrink.** `ConvolverBuffers` is resized only
  upward; a lane serves shape convolvers (compact grids) and the beam (2n
  grid) in turn, and was zero-filled again on every regrowth. Only the first
  `n × keep` values are used and each is written before it is read, so this
  changes no value (and no measured time).
- **Thread budget.** Nested rayon in the run's pool: with `-j 1` everything
  runs on one thread as before; with 16 threads and 4 channels the four
  convolutions' row and column tasks share the 16 workers. No new option and
  no new environment variable.
- **Counters and timers.** `convolutions`, `convolvers_built` and
  `twice_built` count as before (checked equal in the unit test).
  `map_convolutions`, `resync_shape` and `resync_beam` are now the wall time
  of the concurrent region (the shape pass also holds the model update, the
  beam pass the map update).
- **Memory.** Per channel one `n × n` f64 image and the FFT row work space.
  The beams' own work spaces are no longer used by the multiscale path, so
  the row spaces replace them; the images replace the shared scatter image,
  the Fourier path's output image and the per-channel temporaries (`delta`,
  `diff`, `bd`) that were made and dropped one channel at a time. On D
  (6,144² × 8 channels) that is 8 × 0.30 GB = 2.4 GB of images held for the
  run, against about 1.2 GB (one scatter image and up to three temporaries)
  before, so about +1.2 GB [E]. Measured: dev-smoke's image (gridded, 2
  channels) 2.47 → 2.49 GB peak (section 4.2); the S3 replay (3 cycles,
  `-j 16`, peak working set polled every 0.2 s,
  [results/conv-channel-parallel/rss.ps1](results/conv-channel-parallel/rss.ps1)) 13.70 → 15.07 GB on the
  default path and 14.72 → 15.97 GB with the Fourier resync. The replay
  pays more because its major cycle (`dirty − B m`) also fills the beams'
  own work spaces (4 × 0.27 GB at S3), which a gridded run does not.
  `-memory-limit` sizes the multiscale cache from the headroom at the start
  (`with_cache` in cli.rs) with no itemised reserve for the loop's working
  images; the lane images are not in it, as the temporaries they replace
  were not. (2026-12-02: they are now, with the loop's other images:
  [gemclean-memlimit.md](gemclean-memlimit.md) section 8.)

`find_maxima` (per active scale, on the integrated map) is unchanged and is
now the largest serial part of the loop (section 4).

## 3. Tests

- `channels_at_once_give_the_same_bits_on_any_thread_count`
  (multiscale.rs): a joined three-channel multiscale run (64², scales 0, 4,
  8 px; two channels share one beam), both resync paths, one thread against
  four: models and residuals bit-identical, the same components and
  convolution counts.
- `in_place_and_combined_convolutions_are_apply_bit_for_bit` (gemclean.rs):
  the in-place form and the Set / Add / Sub forms give the bits of `apply`
  (and `apply_scaled_into`) followed by the update, on sides 9 and 16, with
  one work space shared by a compact and a 2n convolver.
- The existing `gemclean::` tests (86) pass.

## 4. Measurements

### 4.1 S3 replay (glacier, exclusive hold, 2026-12-01/02)

Data: S3 (4,096² × 4 channels, `D:/rang/data/20261102-gemclean-bench-sims/s3.ms`)
dumped once with main's build (`s3.sh dump`, 43.8 s, 4.1 GB), then replayed
with p11 7.3's settings (`-mgain 0.9 -auto-threshold 3 -join-channels
-fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30`, the frozen scale
list), `-nmiter 1` (cycle 1, 2,057 components) and `-nmiter 3` (the whole
run, 44,259 components), default resync (`def`) and
`-multiscale-fourier-resync` (`fou`). Main = `bb247d68`
(`~/Worktrees/rang/convpar-base`), branch = `8b9f0dea`, each `gemclean.exe`
built `--release` in its own checkout; the arms interleaved run by run in
one exclusive hold ([results/conv-channel-parallel/s3.sh](results/conv-channel-parallel/s3.sh) `time`).
Every run's FITS (per channel model and residual, f64) and timings:
[results/conv-channel-parallel/s3-runs.json](results/conv-channel-parallel/s3-runs.json).

**Byte-identity: all 32 runs equal main**, run by run: for each path, every
`-j` (1, 4, 8, 16) and both cycle counts, the eight FITS of the branch have
the SHA-256 of main's, and the components and model sums are equal. The
first version (`84f69900`, `v1` in the JSON) was byte-identical in the same
32 runs.

Minor + resync (s; two runs at 4, 8 and 16 threads, one at 1 thread and for
3 cycles; ratio of the means):

| path | cycles | `-j` | main | branch | ratio | main minor / resync | branch minor / resync |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| def | 1 | 16 | 12.43 / 16.02 | 9.82 / 10.49 | 0.71 | 5.55 / 8.68 | 4.14 / 6.02 |
| def | 1 | 8 | 13.04 / 13.43 | 10.49 / 10.49 | 0.79 | 4.97 / 8.27 | 4.04 / 6.45 |
| def | 1 | 4 | 16.65 / 16.95 | 14.10 / 14.18 | 0.84 | 5.94 / 10.86 | 5.09 / 9.05 |
| def | 1 | 1 | 32.55 | 29.97 | 0.92 | 10.84 / 21.71 | 10.75 / 19.22 |
| def | 3 | 16 | 79.18 | 66.72 | 0.84 | 37.13 / 42.05 | 34.56 / 32.16 |
| fou | 1 | 16 | 8.73 / 8.96 | 7.72 / 7.69 | 0.87 | 4.89 / 3.96 | 3.89 / 3.82 |
| fou | 1 | 8 | 9.45 / 9.49 | 8.45 / 8.52 | 0.90 | 4.94 / 4.53 | 4.07 / 4.42 |
| fou | 1 | 4 | 12.88 / 12.78 | 12.43 / 12.13 | 0.96 | 5.98 / 6.85 | 5.06 / 7.22 |
| fou | 1 | 1 | 26.38 | 26.05 | 0.99 | 10.93 / 15.45 | 10.43 / 15.62 |
| fou | 3 | 16 | 58.99 | 53.00 | 0.90 | 37.70 / 21.29 | 33.98 / 19.02 |

Main's second `def -j 16` run (16.02 s) is an outlier; its other four
`def -j 16` cycle-1 runs in this session (the `v1` table and the diagnostic
pairs) took 12.5-13.6 s, which puts the ratio near 0.75.

- **Where it went** (cycle 1, `def`, `-j 16`, main → branch, s): map
  convolutions 1.5 → 0.9, twice-convolved PSFs 0.8 → 0.35, resync shape
  convolutions 1.4 → 0.55, the sub-minor components 1.25 → 1.0 (the same
  code; less allocation and page-fault traffic around it), and the resync's
  element passes and temporaries. The beam convolutions on the 2n grid did
  not get faster from running the channels at once (they are memory-bound):
  the branch's beam pass, which also holds the `m − b` and `r − b` passes,
  takes 4.9-5.3 s, against main's 3.25 s of beam convolutions plus about
  3.1 s of other resync passes (main run 1).
- **Thread scaling.** Main's minor + resync gains 2.6× from 1 to 16 threads
  (32.6 → 12.4-16.0 s), the branch 3.1× (30.0 → 9.8-10.5 s). Most of what
  is left at 16 threads is `find_maxima` (about 3.0 s, per scale on the
  integrated map, unchanged) and the 2n beam convolutions (memory-bound).
- **The whole run** (3 cycles, `-j 16`): −16 % on the default path, −10 %
  with the Fourier resync. Cycles 2-3 spend most of their minor loop in the
  sub-minor components (about 20 s of 34-38 s), which this change does not
  touch.
- At one thread the branch does the same work; its 8 % gain on `def` is the
  passes and allocations saved.

### 4.2 dev-smoke (glacier, exclusive hold, `--threads 16`, 2026-12-02)

`tools/dev_bench.py dev-smoke` on glacier's copy of the fixture
(`D:/rang/tmp/20261130-run-speed/fixtures`, D's `cfg/` beside it), the whole
fixture (flag, calibrate, apply, image, selfcal), each arm from its own
checkout's venv (`maturin develop --release`), in the order main-1,
branch-1, main-2, branch-2, main-fou, branch-fou; `fou` with
`--set image.extra_args='["-multiscale-fourier-resync"]'`, which the image
stage and selfcal's images both pass to GeMClean
([results/conv-channel-parallel/smoke.sh](results/conv-channel-parallel/smoke.sh);
stage times, image-report timings and differences in
[results/conv-channel-parallel/dev-smoke.json](results/conv-channel-parallel/dev-smoke.json)).

- **Byte-identity:** branch-1 and branch-2 against main-1, and branch-fou
  against main-fou: 2 differences each, `image/summary.json` and
  `selfcal/summary.json`, which hold the checkout's paths, the GeMClean
  binary's SHA-256, the SHA-256 of `image-report.json` (its timings) and wall
  times. Every table, gain store, MS column and FITS is byte-identical, on
  both resync paths. main-2 against main-1: no differences.
- **Image stage** (1,536², 2 channels out, 315,684 components): minor +
  resync from GeMClean's report, s:

  | arm | stage wall | minor | resync | peak memory (report) |
  | --- | ---: | ---: | ---: | ---: |
  | main-1 / main-2 | 39.4 / 39.8 | 22.05 / 22.07 | 4.54 / 4.61 | 2.47 GB |
  | branch-1 / branch-2 | 38.0 / 40.1 | 21.54 / 23.51 | 3.63 / 3.64 | 2.49 GB |
  | main-fou | 37.9 | 22.87 | 2.30 | 2.57 GB |
  | branch-fou | 36.2 | 21.29 | 2.03 | 2.57 GB |

  The resync falls 20 % (default) and 12 % (Fourier); the stage time does
  not move outside the run-to-run spread, because this image spends its
  minor loop in the sub-minor components (the same code), with two channels
  only. Whole bench 222.3 / 222.6 s main, 216.9 / 220.0 s branch.

### 4.3 The joined Högbom path (shared convolver code)

The convolver changes (the split of `apply_core`, work spaces that only
grow) are shared with the non-multiscale joined path, whose resync passes
one `conv_work` to convolvers in turn. One main/branch pair on the S3 dump
without `-multiscale` (`-niter 20000 -nmiter 2 -mgain 0.9 -auto-threshold 3
-join-channels -fit-spectral-pol 2 -j 8`, shared hold,
[results/conv-channel-parallel/hogbom.sh](results/conv-channel-parallel/hogbom.sh)):
7,702 components, 2 cycles, 8.8 s of resync in each; the eight FITS
byte-identical (SHA-256 of the concatenation `7605d7f9726702d3…` in both).

## 5. Outcome and for the coordinator

- **Merge on the ordinary checks:** byte-identical on S3 (32 replays, both
  resync paths, `-j` 1-16, 1 and 3 cycles) and on dev-smoke (only the two
  `summary.json` files differ, as for any build change); new unit tests for
  thread-count invariance and the combined convolution forms. Default on, no
  option.
- **Speed (cuts, glacier):** S3 cycle-1 minor + resync at `-j 16` about
  0.75× on the default path (0.71× over the two recorded pairs, one with
  main's 16.0 s outlier; the three pairs of the final build give 0.65, 0.71
  and 0.79×; 12.4-16.0 → 9.3-10.5 s) and 0.87× with
  `-multiscale-fourier-resync` (8.7-9.0 → 7.7 s); 0.79× / 0.90× at `-j 8`,
  0.84× / 0.96× at `-j 4`; whole 3-cycle S3 run 0.84× / 0.90×. dev-smoke's
  image stage: resync −20 % / −12 %, stage time within spread.
- **Memory:** about +1.2 GB on D [E] (8 lane images of 0.30 GB, less the
  temporaries they replace); +0.02 GB on dev-smoke, +1.3 GB on the S3 replay.
- **Not done here, ranked:** (1) `find_maxima` is now the largest part of
  the cycle-1 loop at 16 threads (about 3 s of 9.8 s): its per-scale
  convolutions of the integrated map could run at once in the same way
  (each scale has its own convolver), also byte-identical, at one `n × n`
  image per active scale. (2) The 2n beam convolutions are memory-bound;
  concurrency does not help them, a smaller grid (P2 for the beam) or f32
  would. (3) The sub-minor components dominate cycles 2-3 and dev-smoke's
  minor loop; untouched. (4) P11 can be re-tested on top of this under a
  dated amendment; this change takes part of what subimages would take, so
  P11's headroom is smaller than in p11 7.3.
- **D:** not measured (nash is held for the UHF gate). D's 8 channels give
  more concurrent work per convolution site than S3's 4.
