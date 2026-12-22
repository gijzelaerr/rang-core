# Imaging CPU and memory profile on a container cut (#133, #155, #157)

2026-12-21. Engineering measurement, no science claim. **Container timings,
indicative only**: a 4-core cloud VM (Xeon 2.1 GHz, AVX-512, 15 GB, no other
load, run-to-run spread about ±5 % on wall). Timings that count are made on
nash.

## Cut

- MS: `gemclean::sim::simulate` (MeerKAT 64 antennas), sky `disc` (eight
  uniform discs plus 20 points), 2048 side, 2.0" cells, 90 dumps of 8 s over
  6 h, 8 channels from 1.30 GHz by 20 MHz, dec −40°, noise 0.01 Jy, seed 7;
  181,440 rows. Made by a scratch example (`SimSpec` filled with these values,
  then `simulate(path, &spec)`), not committed.
- Imaging: `gemclean -size 2048 2048 -scale 2asec -niter 100000 -mgain 0.8
  -auto-threshold 1 -auto-mask 5 -multiscale -channels-out 8 -join-channels
  -j 4` (f32 multiscale, Fourier resync: the defaults). 8 scales, 342
  sub-minor loops, 6 major cycles, stop at 100,000 components.

## Where the time goes

GeMClean's timers at `-j 4` (main 97acf148): run 168.7 s of 195.4 s wall;
resync 75.9 s, of which the resync beam 69.6 s (41 % of the run); minor
61.5 s (map convolutions 24.2, components 17.7, find maxima 17.1); major
cycles 26.2 s; PSFs and beams 18.2 s.

`perf record -e cpu-clock` at `-j 1` (`-niter 30000`, 403 s wall), self time
by function:

| part | share of CPU |
| --- | ---: |
| `Convolver::spectral_pass` closure (gather into columns, spectrum multiply, write-back) | 20.5 % |
| rustfft butterflies and transposes (all FFTs, convolver and gridder) | about 25 % |
| `Convolver::rows_to_image` closure (row inverse, combine) | 10.0 % |
| `Convolver::forward_rows` closure | 8.1 % |
| wgridder `grid_to_image`, `image_to_grid`, kernels, `sincos` | about 15 % |
| `integrate`, peak scans, `subtract_and_max` | about 4 % |
| kernel page clearing (`clear_page_erms`) | 2.1 % |

So about two thirds of the CPU is the 2n FFT convolver, and within it the
data movement around the FFTs costs as much as the FFTs themselves. A
micro-benchmark of one resync-shaped convolution (n = 2048, 2n grid, all
2,049 half-spectrum columns, f32 transforms, 100 components) takes about
100 ms at one thread and 28 ms at four (3.6×).

## Measured arms

1. **Gather by whole-column zeroing (null).** The column pass wrote a zero
   per column for every zero row, one scattered store each; perf put about
   11 % of the convolution on that loop. Rewritten to zero each column as one
   run and put in only the non-zero rows: same bits, and no change in an
   interleaved A/B (3 pairs, sparse and dense inputs, 100-125 ms either way).
   The perf attribution was memory stalls charged to that loop, not the stores.
   Dropped, not committed.
2. **Shape spectra in f32 under f32 transforms (adopted, branch
   `claude/project-thread-ohvlc5`).** The Fourier resync multiplies each
   beam's half spectrum by the scale shape's real spectrum, which was kept in
   f64 (`16 n (n + 1)` bytes a scale) and rounded to f32 in the multiply. It is
   now rounded once when stored, when the beams' transforms are f32, so every
   product keeps its bits at half the bytes held and read.
   - All 45 FITS byte-identical to main, twice (`cmp`).
   - Peak heap 5.073 → 4.871 GB (−4.0 %), the same in both pairs.
   - Resync beam 70.2 → 64.5 s in the first pair, 65.2 → 66.6 s in the
     second: **no speed claim**, the difference is inside the spread.
   - At D's size (6,144², 7 shaped scales) the cached spectra drop from up
     to 4.2 GB to 2.1 GB when all are cached (derived from `shape2n_bytes`, not
     measured).

## Ranked next steps (root causes, not yet measured)

- **2n linear grid against radler's n circular update.** Every beam and resync
  convolution transforms a 2n × 2n grid: 4× the area of WSClean's image-size
  PSF update. This is the design choice behind #409 and #158
  (`-minor-psf n`), a science-output change, so opt-in only. It is the largest
  single lever for #133 (resync beam 41 % here, 16 % on D).
- **Convolver memory traffic.** Per resync convolution at n = 2048 the column
  pass streams the beam spectrum (67 MB in f32) and the shape factor
  (now 34 MB), and the `n × keep` row buffer (33 MB) is written, read and
  written again. A fused beam-times-shape spectrum per channel and scale
  would halve the stream at the cost of memory; a blocked row layout would
  remove the 16 KB-stride write-back. Both are byte-identical candidates.
- **Find maxima (#155 a).** One forward transform per scale today; sharing it
  is byte-identical only between scales on the same compact grid, and at n =
  2048 the compact grids all differ, so (a) as written needs a common grid and
  a tolerance.
- **Thread scaling (#134)** cannot be measured on four cores; nash only.

## Later arms (2026-12-22)

3. **`-minor-psf n` (#158).** Measured under its own note,
   `research/minor-psf-158.md`; merged opt-in (PR 614).
4. **Fast FFT sizes for the scale convolvers (null).** In the cache,
   rustfft 6.4.1's cost per point varies by up to 1.8× (f32) between 7-smooth
   sizes: 2058, 2100, 2250, 2268 and 2430 are slow, and 2160, 2304 and 2560
   are fast (one thread, best of 150 passes over 32 transforms). The compact
   grids at n = 2048 (scale kernel sides 13 to 717) are 2058, 2100, 2160,
   2240 and 2430. Taking the smallest size of the form 2^a 3^b 5^c 7^d with
   a ≥ 3, c ≤ 1 and d ≤ 1 costs on average 1.06× the best size in reach
   (f32; 1.34× for the smallest 7-smooth size), over needs from 1,100 to
   4,000. Rounding changes only, because each grid still holds the whole
   linear convolution. On the cut above, in interleaved pairs (base, new,
   new, base), map convolutions plus find maxima went from 32.4 and 32.8 s
   to 31.1 and 31.7 s, about 3.5 % of those steps and under 1 % of the run.
   The new rounding also changed the path (342 to 347 sub-minor loops), so
   run totals cannot be compared. The cause is that the scale convolutions
   are bound by memory traffic, and the butterflies are a small share of
   their time. Dropped, not committed.
5. **WSClean beside snelkat in the container (not possible).** radler's
   source host is not reachable from the cloud container. Ubuntu's wsclean
   3.4 package lacks `libradler.so`, and conda-forge has no wsclean. A
   per-phase comparison with WSClean on the same cut needs nash.
