# Scales at once in GeMClean's find_maxima

Engineering change (AGENTS.md, Claims): a speed-up that must leave every
output bit unchanged. Merges on the tests, the gain-hash gate and
byte-identical outputs; no frozen note. Branch `find-maxima-parallel`,
glacier (Windows, 16 threads, 63 GB), 2026-12-02.

## 1. Why

After the channel-parallel convolutions
([conv-channel-parallel.md](conv-channel-parallel.md) 5), `find_maxima`
(radler's `FindActiveScaleConvolvedMaxima`: each active scale's shape
convolved with the integrated map, then a peak scan) was the largest serial
part of S3's cycle-1 minor loop at 16 threads, about 3 s of 9.8 s. The
scales ran one after another, each convolution and scan spread over all
threads at a size where more threads no longer pay.

## 2. Design

`Run::find_maxima_inner` (core/src/gemclean/multiscale.rs):

- **Groups the cache holds.** The active scales are taken in scale order in
  groups of at most the convolver cache's capacity of shaped scales (scale 0
  needs no convolver). For each group, the convolvers are made and marked
  used one scale after another in scale order, which is the serial loop's
  sequence of cache reservations, so `convolvers_built` and the eviction
  order are unchanged. No convolver of a group is evicted before the group
  has used it: a reservation evicts the least recently used entry, and the
  group fits. With a capacity of one this is the serial loop. With the
  default 2 GB budget at S3 the capacity is two (the cost estimate is a 2n
  convolver's, 0.8 GB); in the pipeline, and with `-multiscale-cache-gb 30`,
  every active scale fits in one group.
- **Then at once.** The group's convolutions and peak scans run as a rayon
  `par_iter` over its scales, nested in the run's pool (`-j` still bounds the
  threads). Each scale has its own `MaximaLane` (FFT rows and an `n × n`
  map, kept for the run). `Combine::Set` writes every pixel, so what a map
  held before changes nothing. Scale 0 scans the integrated map itself
  (main copied it first; the same values).
- **Same picks.** Each scale's convolution is the same FFT pair on the same
  input, and `peak` / `peak_masked` are untouched (a fixed reduction: the
  largest value, the lowest raster index on ties, independent of the work
  split). Values and pixels are written back in scale order after the
  group. `select` and its lowest-scale tie rule are untouched. This matters
  for the automatic mask, whose sub-minor loops end on exact ties that
  rounding decides ([p10-fourier-minor.md](p10-fourier-minor.md) 5).
- **Counters and timers.** `convolutions` counts one per shaped active scale,
  as before. `find_maxima` is the wall time of the step, convolver builds
  included, as before.
- **Memory.** One `n × n` f64 map per scale of the largest group, kept for
  the run (main made and dropped one per scale and call). At S3 (4,096², 7
  shaped scales) that is 7 × 0.13 GB = 0.94 GB [E]; at D (6,144²) 0.30 GB per
  scale [E]. Measured: +1.15 GB on S3, +0.18 GB on dev-smoke (section 4).

## 3. Tests

- `scales_at_once_give_the_serial_loops_bits` (multiscale.rs): the serial
  loop is kept under `#[cfg(test)]` as the reference (a thread-local switch).
  A joined two-channel run (64², scales 0, 4, 8, 16 px, a positive extended
  source, a point and a negative point), up to 4 cycles: without a mask, with
  a FITS mask and with the automatic mask (both phases); with and without
  negative components; a cache of one, two and all convolvers; the
  reference at one thread against the new code at one and four threads. The
  same picks (pixel and peak bits), models, residuals, convolution counts,
  convolvers and twice-convolved PSFs built, and sub-minor loops.
- The existing `gemclean::` tests (now 87) pass.

## 4. Measurements

### 4.1 S3 replay (glacier, exclusive hold, 2026-12-02)

Data: S3 (4,096² × 4 channels, `D:/rang/data/20261102-gemclean-bench-sims/s3.ms`)
dumped once with main's build (`s3.sh dump`, 42.2 s, 4.1 GB), then replayed
with p11 7.3's settings (`-mgain 0.9 -auto-threshold 3 -join-channels
-fit-spectral-pol 2 -multiscale -multiscale-cache-gb 30`, the frozen scale
list of 8 scales), `-nmiter 1` (cycle 1, 2,057 components) and `-nmiter 3`
(the whole run, 44,259 components), default resync (`def`) and
`-multiscale-fourier-resync` (`fou`); and the masked path, `-auto-mask 5`
with 3 cycles (11,887 components). Main = `3c39e073`
(`~/Worktrees/rang/findmax-base`), branch = `7af4d631`, each `gemclean.exe`
built `--release` in its own checkout; the arms interleaved run by run in
one exclusive hold
([results/find-maxima-parallel/s3.sh](results/find-maxima-parallel/s3.sh)
`time`, `ident`, `mask`). Per run the timings, the multiscale split, counts
and the SHA-256 of each FITS:
[results/find-maxima-parallel/s3-runs.json](results/find-maxima-parallel/s3-runs.json)
(`collect.py`).

**Byte-identity: all 22 pairs equal main** (44 runs): for each resync path,
`-j` 1, 4, 8 and 16 (16 twice), 1 and 3 cycles, and `-auto-mask 5` at
`-j 16` with 3 cycles, the eight FITS of the branch have the SHA-256 of
main's, and the components, model sum, convolutions and convolvers built are
equal.

At 16 threads (s; two runs each, ratio of the means):

| path | cycles | main minor + resync | branch | ratio | main `find_maxima` | branch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| def | 1 | 10.81 / 9.27 | 9.28 / 9.37 | 0.93 | 3.34 / 2.95 | 2.26 / 2.32 |
| fou | 1 | 7.44 / 7.30 | 7.28 / 7.59 | 1.01 | 3.01 / 3.04 | 2.25 / 2.38 |
| def | 3 | 70.69 / 68.90 | 66.17 / 66.76 | 0.95 | 9.81 / 9.34 | 6.43 / 6.49 |
| fou | 3 | 54.49 / 54.42 | 52.26 / 52.39 | 0.96 | 9.22 / 9.11 | 6.33 / 6.38 |
| def, auto-mask | 3 | 61.28 | 59.04 | 0.96 | 11.01 | 7.72 |
| fou, auto-mask | 3 | 42.92 | 41.79 | 0.97 | 10.96 | 7.75 |

Other thread counts (one run each, cycle 1 / 3 cycles, minor + resync;
`find_maxima` main → branch):

| path | `-j` | main | branch | `find_maxima` cycle 1 | 3 cycles |
| --- | ---: | ---: | ---: | ---: | ---: |
| def | 8 | 10.05 / 72.77 | 9.93 / 70.76 | 3.29 → 2.54 | 9.74 → 6.93 |
| def | 4 | 13.40 / 99.01 | 12.91 / 97.03 | 4.31 → 3.54 | 12.65 → 10.03 |
| def | 1 | 29.88 / 224.68 | 29.10 / 220.91 | 9.54 → 8.60 | 28.54 → 25.89 |
| fou | 8 | 7.85 / 58.65 | 8.20 / 55.61 | 3.24 → 2.64 | 9.52 → 6.77 |
| fou | 4 | 11.61 / 83.75 | 11.15 / 81.66 | 4.38 → 3.45 | 12.79 → 9.96 |
| fou | 1 | 26.53 / 191.65 | 25.84 / 190.92 | 9.60 → 8.57 | 29.23 → 26.04 |

- `find_maxima` falls 25-30 % in cycle 1 and about 31 % over 3 cycles at 16
  threads (9.1-9.8 → 6.3-6.5 s), 28 % with the automatic mask. Even at one
  thread it is 10 % faster: no copy of the integrated map for scale 0, and the
  maps are reused instead of allocated (and page-faulted) on every call.
- Minor + resync: −4 to −5 % over the whole 3-cycle run on both paths, −3 to
  −4 % with the automatic mask; cycle 1 alone −7 % on the default path and
  within the run-to-run spread with the Fourier resync (main's cycle-1
  `def` runs spread 9.3-10.8 s).
- What is left (2.3 s in cycle 1, 14 calls) is bound by memory bandwidth,
  not threads: each call convolves the 33.5 M-pixel integrated map with up
  to 7 shapes and scans 7 maps of 0.13 GB. A scan fused into the
  convolution's last pass would save one pass per scale; it was not tried
  here.

Peak working set (3 cycles, `-j 16`, polled every 0.2 s,
[results/find-maxima-parallel/rss.ps1](results/find-maxima-parallel/rss.ps1)):
main 15.08 → branch 16.23 GB on the default path, 15.97 → 17.12 GB with the
Fourier resync: +1.15 GB each, the seven maps (0.94 GB) and their FFT row
work spaces.

### 4.2 dev-smoke (glacier, exclusive hold, `--threads 16`, 2026-12-02)

`tools/dev_bench.py dev-smoke` on glacier's copy of the fixture
(`D:/rang/tmp/20261130-run-speed/fixtures`, D's `cfg/` beside it, which
images with `-auto-mask 5` and multiscale), the whole fixture (flag,
calibrate, apply, image, selfcal), each arm from its own checkout's venv
(`maturin develop --release`), in the order main-1, branch-1, main-2,
branch-2, main-fou, branch-fou; `fou` with
`--set image.extra_args='["-multiscale-fourier-resync"]'`
([results/find-maxima-parallel/smoke.sh](results/find-maxima-parallel/smoke.sh);
[results/find-maxima-parallel/dev-smoke.json](results/find-maxima-parallel/dev-smoke.json)).

- **Byte-identity:** branch-1 and branch-2 against main-1, and branch-fou
  against main-fou: 2 differences each, `image/summary.json` and
  `selfcal/summary.json`. Their differing fields are the ones main-2 against
  main-1 also differs in (the output paths in `argv`, the hash of
  `image-report.json`, which holds timings, wall times, and selfcal's
  time-stamped names), plus the GeMClean binary's path and SHA-256. Every
  table, gain store, MS column and FITS is byte-identical, on both resync
  paths.
- **Image stage** (1,536², 2 channels out): GeMClean's report, s:

  | arm | stage wall | components | `find_maxima` | peak memory (report) |
  | --- | ---: | ---: | ---: | ---: |
  | main-1 / main-2 | 41.1 / 38.7 | 21.71 / 20.05 | 1.24 / 1.25 | 2.49 GB |
  | branch-1 / branch-2 | 39.4 / 48.1 | 20.85 / 29.48 | 0.90 / 0.95 | 2.67 GB |
  | main-fou | 36.7 | 19.70 | 1.21 | 2.57 GB |
  | branch-fou | 41.5 | 24.82 | 0.92 | 2.76 GB |

  `find_maxima` falls 25 %. The stage time is set by the sub-minor
  components (unchanged code), whose time spread 19.7-29.5 s across these
  six runs; branch-2's and branch-fou's slow components are that spread,
  not this change (the S3 3-cycle runs, where the components dominate
  cycles 2-3, show the branch's minor loop 2-3 s faster, not slower). Peak
  memory +0.18 GB (the maps kept per scale). Whole bench 236.5 / 222.3 s
  main, 223.9 / 229.9 s branch, 218.7 / 223.1 s with the Fourier resync.

## 5. Outcome and for the coordinator

- **Merge on the ordinary checks:** byte-identical on S3 (22 main/branch
  pairs: both resync paths, `-j` 1-16, 1 and 3 cycles, and `-auto-mask 5`)
  and on dev-smoke (only the two `summary.json` files differ, as for any
  build change); a new unit test against the serial loop (masks, negative
  components, cache of 1, 2 and all, 1 and 4 threads). Default on, no
  option, no environment variable.
- **Speed (cuts, glacier, 16 threads):** `find_maxima` −25-31 % (S3 cycle 1
  3.0-3.3 → 2.3 s, 3 cycles 9.1-9.8 → 6.3-6.5 s; dev-smoke 1.24 → 0.92 s);
  S3 minor + resync over 3 cycles 0.95× (default) and 0.96× (Fourier
  resync); cycle 1 0.93× and 1.01× (within spread). A small step: the rest of
  `find_maxima` is memory-bound.
- **Memory:** one `n × n` map per active scale kept for the run: +0.18 GB
  on dev-smoke, +1.15 GB on S3 (4.1), about +2.5 GB at D [E] (7 shaped scales
  of 0.30 GB and their work spaces).
  If that matters at D, the maps could be dropped after each call (main's
  allocation pattern) at the cost of the allocation time.
- **Not done here:** a peak scan fused into the convolution's last pass
  (one memory pass less per scale); the 2n beam convolutions and the
  sub-minor components remain the larger parts (conv-channel-parallel.md 5).
- **D:** not measured (nash is held for the UHF gate).

## 6. Redone on the memory budget (2026-12-02, after gemclean-mem)

The branch now contains `gemclean-mem` (gemclean-memlimit.md, section 8: with `-memory-limit` the loop's
working images are reserved before the caches and the channels at once are capped). Added here: under
`-memory-limit` the scales at once are at most what the caches and the channels' lanes leave
(`maxima_at_once`, at least one), and their maps are dropped after each `find_maxima` call. Without a limit
nothing changes: the group is the convolver cache's capacity and the maps are kept for the run.

**S3 replays** (3 cycles, `-j 16`, exclusive hold on glacier; fix = `c31f4d8b`, this branch = `e1c1d360`;
scripts and raw output in the run root `D:/rang/tmp/20261202-gemmem`, deleted at the hand-back). All 7 runs of
this branch have the FITS of main (hash of the eight FITS), on both resync paths.

Without a limit (`-multiscale-cache-gb 30`), two interleaved runs each, minor + resync (s):

| path | fix | this branch | ratio of means | `find_maxima` fix | branch | peak GiB fix | branch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| default | 68.6 / 64.9 | 63.9 / 63.7 | 0.956 | 9.54 / 8.63 | 6.19 / 6.14 | 15.08 | 16.23 |
| Fourier resync | 51.9 / 52.5 | 50.2 / 50.5 | 0.965 | 8.66 / 8.82 | 6.22 / 6.17 | 15.97 | 17.12 |

The gain is that of section 4.1 (`find_maxima` about 30 % faster, 4 % of minor + resync), and so is the
memory: +1.15 GiB without a limit.

With a limit (one run each; the fix's figures are in gemclean-memlimit.md 8.4; GiB, minor + resync in s):

| path, limit | fix peak / minor + resync | branch peak / minor + resync | channels at once |
| --- | ---: | ---: | --- |
| default, 14.5 | 12.38 / 73.5 | 12.16 / 71.6 | 2 of 4 |
| default, 16 | 13.91 / 67.6 | 13.55 / 66.8 | 4 of 4 |
| Fourier, 18 | 14.53 / 57.0 | 14.27 / 56.4 | 4 of 4 |

Under a limit the peak is not above the fix's: the maps are released after each call.

**Where the gain applies.** In all three runs with a limit above, the budget left one scale at once
(`-memory-limit` gives the caches what is left first), so those rows show the kept-map and copy savings
only (1-3 % of minor + resync, one run each). rang always passes `-memory-limit`, so the 0.96x needs a budget
that exceeds the caches' real need, as in dev-smoke (budget 6.7 GiB, caches up to 1.6 GiB), where the
stage time is set by the sub-minor components. At D with the default 8 GiB no gain is expected [E].
**Verdict: safe to merge (byte-identical, no more memory under a limit), but a small gain in few runs;
not urgent, and not for the release.** Giving the scales a share of the budget before the caches was not tried.

## 7. Rebased on the f32 minor loop, 2026-12-06

Main gained the f32 minor loop (the convolver compiled for f64 and f32 behind one `Convolver`, f32 the
command line's default since `4c3365c4`, `-multiscale-double` for f64), the Fourier resync as the default
(`-no-multiscale-fourier-resync` for the per-loop resync), per-scale timers, and `-fits-mask-scales`
(per-scale eroded masks behind `mask_of`). The branch was merged with `origin/main` three times, no rebase:
`435e6fbb` (on `2cc71fe4`), `6ca3c590` (on `0333a671`, mask-scales and scale-choice) and `effd70f2` (on
`18eb2519`, notes only; `core/` and `python/` as at `0333a671`).

**What changed in the code.**

- **One path for both precisions.** `Convolver::apply_into_with` takes and returns f64 images for either
  precision and writes every pixel (`Combine::Set`); its work space (`ConvolverBuffers`) holds both
  precisions' FFT rows and serves convolvers of several grids, as main's channel lanes already do. So a
  `MaximaLane` (work space and an `n × n` f64 map) serves either precision unchanged, and the bits of each
  scale's map are main's for that precision. The convolver is made by main's `ensure_convolver`
  (`compact_in(.., single)`), in the serial loop's order.
- **Masks through `mask_of`.** The branch had copied `mask_of`'s body so the lanes could be borrowed beside
  it. That copy would have merged cleanly with mask-scales and ignored the per-scale masks. The lanes are
  now taken out of the run for a group and each scale asks `mask_of(s)`, as the serial loop does.
- **Per-scale timers.** `work[s].maxima` counts as on main. `maxima_seconds` is measured inside each
  scale's task, so the scales of a group overlap and their sum exceeds `Split::find_maxima` (the wall time
  of the step, unchanged in meaning). `-multiscale-trace` and the per-scale report print it; nothing reads
  it back.
- **Unit test** `scales_at_once_give_the_serial_loops_bits`: now also `single` false and true, the Fourier
  resync automatic and off, and a FITS mask with `mask_bounds_scales`; the cache sizes come from
  `convolver_bytes` of the widest scale and the test asserts through `cache_capacities` that the cache
  holds one, two and all convolvers (the old sizes assumed a 2n convolver). 8 mask and sign arms × 2
  precisions × 2 resyncs × 5 cache and budget cases, the serial reference at one thread against the new
  code at one and four threads. `cargo test --lib gemclean::multiscale`: 22 passed.

**S3 replays** (4096², 4 channels, the settings of 4.1; `s3-f32.sh`, `collect-f32.py`, `mask.py` and the
receipt `s3-f32-runs.json` in `research/results/find-maxima-parallel/`; glacier, shared slots of the heavy
lock, not exclusive). Main = `0333a671`, branch = `6ca3c590`, both `cargo +1.93 build --release` (rustc
1.93.1, the toolchain of the check), run from copies of the two `gemclean.exe`
(SHA-256 `7931ccb8…` and `f13a433e…`). The dump is from `2cc71fe4`'s binary (PSF and dirty images only).
"Default" is the Fourier resync, "per-loop" is `-no-multiscale-fourier-resync`; f32 is the default,
f64 is `-multiscale-double`.

**36 of 36 main/branch pairs identical**: the eight FITS (model and residual per channel) byte for byte,
and the components, model sum, convolution and convolver-build counts. The digest is `fits_set` in the
receipt (SHA-256 of the eight FITS digests in file-name order), first 12 hex digits; it is the same at
every thread count of a row.

| options | cycles | `-j` | f32, default | f32, per-loop | f64, default | f64, per-loop |
| --- | ---: | --- | --- | --- | --- | --- |
| – | 1 | 1, 8, 16 | `bc7210cef965` | `e1422f468382` | `1a1d2fa70283` | `4b7c7b9b1cc9` |
| – | 3 | 1, 8, 16 | `bb5436fb86c4` | `faacb05fed3f` | `4f9daa74fd73` | `5cfd0f388cfd` |
| `-auto-mask 5` | 3 | 16 | `671c623d039d` | `17515f34a627` | `11c209f046f5` | `b06bdaf6ab85` |
| `-fits-mask` (disc of 1,000 px) | 3 | 16 | `edd2f62bf0bb` | – | `7a72a5b17502` | – |
| `-fits-mask` and `-fits-mask-scales` | 3 | 16 | `998b96e0e4bc` | – | `5b4c6d0fd931` | – |
| `-memory-limit 14.5` | 3 | 16 | `bb5436fb86c4` | – | `4f9daa74fd73` | – |
| `-memory-limit 20` | 3 | 16 | `bb5436fb86c4` | – | `4f9daa74fd73` | – |

Each cell is one main run and one branch run (24 pairs in the first two rows, 12 below). The options are
not no-ops: on main, f32 and f64 differ and the two resyncs differ in all 32 comparisons the collector
makes; 3 cycles place 44,215 to 44,259 components, 15 of the first 2,057 at a shaped scale;
with `-fits-mask-scales` the log lists eight different per-scale masks (3,141,521 pixels at scale 0 down
to 296,185 at 1,383 px). Under `-memory-limit 14.5` the budget leaves one scale at once, under 20 all of
them (computed with `maxima_at_once` from the f32 log's budget of 7.58 and 13.08 GiB, caches up to
5.37 GiB and lanes of 0.38 GiB; the run does not print it); both give the bytes of the run
without a limit.

**Timing**, rough: one main/branch pair per cell, same session, `-j 16` under a shared 16-slot hold (not
exclusive: the hold books all 16 slots), 3 cycles, `find_maxima` seconds:

| | f32, default | f32, per-loop | f64, default | f64, per-loop |
| --- | ---: | ---: | ---: | ---: |
| main | 6.67 | 6.73 | 8.68 | 8.63 |
| branch | 3.90 | 4.12 | 6.16 | 6.16 |
| ratio | 0.58 | 0.61 | 0.71 | 0.71 |
| wall, main → branch (s) | 38.0 → 35.6 | 49.9 → 48.2 | 50.0 → 47.3 | 63.7 → 62.3 |

With `-auto-mask 5`: 9.40 → 4.82 s (f32) and 10.64 → 7.42 s (f64); under `-memory-limit 20`
6.54 → 5.31 s (f32) and 8.69 → 8.31 s (f64), and under 14.5 6.63 → 5.51 s and 8.63 → 8.37 s: a
smaller gain under a limit, where the maps are dropped after each call (the cause was not measured).
Single runs: the
`-j 8` and `-j 1` phases shared the host with other jobs and their times are in the receipt only. No claim
beyond these pairs; the verdict of section 6 stands (a small gain where the budget leaves room).

**Not done.** dev-smoke: the fixture copy and D's cfg of 4.2 (`D:/rang/tmp/20261130-run-speed`) are no
longer on glacier and the dev fixtures live on nash, so the pipeline comparison was not repeated. Peak
memory was not measured again. An exclusive timing was not taken.

**Dropped.** A first pass against `2cc71fe4` with rustc 1.99.1 builds (8 pairs at `-j 8`, all identical)
was discarded when main moved; during it the quick check rebuilt the branch's `gemclean.exe` under the
runs with rustc 1.93.1, which is why the runs above use copies built with one toolchain.
