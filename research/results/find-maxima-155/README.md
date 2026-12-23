<!-- SPDX-License-Identifier: MIT -->
# Multiscale peak searches on shared compact grids (#155)

2026-12-23, `codex/155-find-maxima` from `44ef721b`. Engineering measurements on
glacier (Windows, 16 logical CPUs). All timings are indicative and use shared
holds. [Receipt](receipt.json) gives the commands, executable and input hashes,
cycle counts, peak memory, file manifests and per-run results.

**Survives.** The [three pairs per thread count](#independent-timings-on-the-joined-disc)
gave median paired deconvolution CPU savings of 5.36% at one thread and
2.51% at 16. All 54 H4 and disc products matched byte for byte at four
threads.

## Why the search cost repeats

`find_maxima_inner` already ran the active scales in parallel. After each
sub-minor loop it fed the same integrated residual to an independent
convolution per shaped scale, wrote each result to an f64 image and scanned
that image again. A masked search already skipped empty scales and inverse
row pairs, but the scan still traversed the mask inside the border.

On the joined disc, 350 searches each fit in one cache group. There were
1,316 active scale entries, 17 empty shaped masks, 243 direct scans at
scale zero and 1,056 compact convolutions. Both thread counts gave the same
counts. The following sides come from the actual compact convolvers.

| Scale (px, rounded) | Kernel side | FFT side | Convolutions | Searches using this grid |
| --- | --- | --- | ---: | ---: |
| 11 | 13 | 2,058 | 178 | 178 |
| 22, 45, 89 | 25, 47, 91 | 2,100 | 577 | 292 |
| 179 | 181 | 2,160 | 174 | 174 |
| 357 | 359 | 2,240 | 119 | 119 |
| 714 | 717 | 2,430 | 8 | 8 |

This corrects the “all differ” observation in [#157](../../imaging-profile-157.md).
On side 2,100 there were 104 singles, 91 pairs and 97 triples, so 285
forwards could be shared. For the issue's 6,144² example, tapered scales
10, 20 and 40 px all give side 6,174 by `compact_side`. Their simultaneous
activation and the savings on that field remain unknown.

## Kill test

Use #635 §3's joined [disc](../../imaging-profile-157.md#cut) with the
settings below. The denominator covers `run_multiscale_masked`
from setup through final model integration and scale reporting. Subtract
the initial and major visibility residual calls. Use process user plus
kernel seconds (`host::Probe`, Windows `GetProcessTimes`) across each search.
Adding the scale wall times would count concurrent work repeatedly.

The temporary profiler accumulated `QueryThreadCycleTime` deltas inside
the worker loops, per grid. It split the column pass at the two FFTs and
product. Multiply each bin's cycles by search CPU seconds divided by
`QueryProcessCycleTime` cycles over all searches. The residual includes
allocation, cache setup, scheduling, reductions and probe overhead. Windows
CPU ticks are coarse for individual calls. As a check, the search fractions
by process cycles were 13.78% and 12.21%.

| Measured interval or attributed part | 1 thread CPU s | 16 threads CPU s |
| --- | ---: | ---: |
| Deconvolution | 247.094 | 642.906 |
| All searches | 34.313 (13.89%) | 78.125 (12.15%) |
| Forward rows, gather and forward columns | 17.910 | 36.423 |
| Complex products | 1.360 | 2.442 |
| Inverse columns, scatter and inverse rows including output | 9.419 | 20.984 |
| Scans, unmasked + masked | 2.056 + 2.315 | 7.090 + 7.239 |
| Other search work | 1.252 | 3.947 |

* **(a) Share equal grids.** Credit 285/577 of the side-2,100 forward
  cost (9.756 / 19.798 CPU s), before paying for preserving a block of
  columns. That gives 4.819 / 9.779 CPU s or 1.95% / 1.52% of deconvolution.
  Changing an FFT side would change the rounding path.
* **(b) Scan in the inverse.** Scheduling overlap by itself saves no
  arithmetic. Eliminating all standalone scan work would be worth at most
  1.77% / 2.23%. A fused scan still has to compare values, but it also
  avoids a full f64 output write. The profile includes that write in the
  inverse row time. Of 1,299 scans, 608 used masks.
* **(c) Reuse a component map.** Zero of the 8 channel maps can be supplied
  by the integrated map. The next loop needs separate amplitudes at each
  selected pixel. Moving integration after the FFTs changes operation order,
  and the masks can leave rows uncomputed. A one-channel special case would
  save nothing here. Scale zero already reads the maps directly.

The first two estimates together justified a temporary combined probe.
On every search, after the common cache and mask preparation, run both
group bodies on the same input, original first on even zero-based calls,
trial first on odd calls. Compare every signed peak by `to_bits`, every
index and every absent result. All 1,316 entries agreed at each thread
count. The original picks drove the run. Neither probe is in the shipped code.

| Threads | Original / trial group cycles (billions) | Fewer cycles | Projected deconvolution CPU saved |
| ---: | ---: | ---: | ---: |
| 1 | 154.877 / 119.904 | 22.58% | 3.14% |
| 16 | 349.200 / 213.384 | 38.89% | 4.73% |

**Survives** the 3% screening rule at both thread counts. The projection
multiplies the measured search CPU fraction by the reduction in summed
group cycles. Dividing the cycle difference by the profile's total
deconvolution cycles gives 3.15% / 4.68%. Separating original-first and trial-first calls gave
22.74% / 22.43% and 39.07% / 38.72% fewer group cycles. In the 162 groups without a duplicate grid,
where only the scan and output path could benefit, group cycles fell
12.52% / 30.52%. The activation mix differs between subsets. These
estimates are separate from the independent runs below.

## Implementation and checks

The production path groups adjacent equal grid sides within the original
cache and memory limits. It shares the row FFTs and gathers and transforms
each block of eight columns once. That block stays in worker scratch while
each shape uses its own complex spectrum, normalization, inverse columns
and output rows. A single shape still uses `spectral_pass`. Each scale timer
includes its grid's common pass. The existing counters remain logical
convolution counts.

Scan the inverse pairs in scratch. Unmasked rows compare eight values at
a time and look back in the first winning 128-pixel block for the first
matching index. Masked rows skip empty 32-pixel runs. Return the original
signed value and resolve ties by lowest raster index, including across row
pairs. Search lanes no longer hold f64 output maps. Memory budgeting stays
conservative to preserve the previous grouping.

* `shared_grids_and_inverse_peaks_match_full_maps` uses seed 155, sides
  33, 64, 135 and 256, one and three weighted channels, f32 and f64 FFTs,
  reused buffers, dense and zero-pair inputs, masks on and off and both
  peak sign policies. It checks every convolved pixel, including skipped
  pairs read back for the test, against separate full convolutions by
  `to_bits`, and compares signed peaks and positions with the old scans.
* `peak_blocks_keep_raster_ties_and_signed_zero` checks ties across blocks,
  signed zero, NaNs and infinity. The existing serial-loop comparison
  exercises cache capacities, masking phases and different thread counts.

## Inputs and run protocol

Worktree `C:\Users\gijsm\Worktrees\rang\codex-155-find-maxima`, raw run
root `outputs/fm155/`. Each invocation used the main checkout's
`tools/heavy_lock.py run --slots J --mem 8 --` with J equal to `-j` or
four for builds and simulation. Build both arms with native Rust 1.99.1,
x86-64-v3, `cargo build --release --locked --manifest-path core/Cargo.toml
--bin gemclean`. A (`base`) is the parent and B (`opt`) is the change.
The timing executables add only the same temporary `host::Probe` around
the run and its visibility intervals. The probes do not run per FFT or
per row in these builds.

* **Disc.** Copied `core/examples/disc635.rs` from `276f4027` for generation
  only. Build as above with `--example disc635` in place of the binary and
  run `disc635.exe outputs/fm155/input`. MeerKAT 64, eight discs and 20
  points, seed 7, 90 dumps of 8 s over 6 h, 181,440 rows, RA 0, Dec −40°,
  eight channels from 1.30 GHz at 20 MHz intervals, 0.01 Jy noise.
  Joined uniform weighting at 2,048² and 2″.
* **H4.** Python 3.13.16 and NumPy 2.5.5, `examples/gemclean_bench_simulate.py
  outputs/fm155/input/H4.ms --sky H4 --size 1024 --scale 1.5 --sky-seed
  20261204 --noise-seed 20261214 --catalogue outputs/fm155/input/H4.json`.
  1,814,400 rows, eight channels, 2 h, 8 s, 20 µJy. Relative difference
  from the direct DFT on 2,000 rows was 1.21e-14. One output channel,
  Briggs 0.5 at 1,024² and 1.5″.

Generate each MS once. Run `<arm>.exe -name <dir>/img -j J <options>
outputs/fm155/input/<fixture>.ms` with the receipt's exact options. Use
`j1`, `j16` for the split and `pair1`, `pair16` for the within-search probe.
The separate runs use `<fixture>-j4-<arm>` for direct byte checks and
`disc-j<J>p<1..3>-<arm>` for timing. Each timing directory retains the
command, stdout, stderr, JSON report, wall time and file hashes. Each
manifest digest covers lines of lowercase SHA-256, two spaces, relative
path with forward slashes and LF, in path order, encoded as UTF-8.

## Product checks

At four threads A and B produced exactly the same file sets. Direct byte
comparisons and SHA-256 matched for every FITS file, including the masks,
and `img-mask.json`. The receipt lists each file digest. The run report
itself contains timings. For both inputs the per-scale search, loop and
component counts matched, as did the stop reason and mask finishing cycle.

| Fixture | FITS + mask JSON | Loops | Components | Major cycles | Mask finished | Stop |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| H4 | 6 + 1 | 601 | 39,591 | 6 | 5 | Threshold |
| Joined disc | 46 + 1 | 337 | 100,000 | 6 | 6 | Component cap |

## Independent timings on the joined disc

Three pairs per thread count on the same machine, one process at a time.
Use the median of paired B/A ratios for the percentage change. The
deconvolution column uses process CPU seconds. The existing `find_maxima`
timer measures wall seconds including preparation. Each image still made
350 searches. The [tool timings](../../tool-timings.md) cover whole runs.

| Threads | Pair order | CPU A (s) | CPU B (s) | CPU saved | Search A (wall s) | Search B (wall s) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | A B | 203.141 | 194.781 | 4.12% | 25.403 | 19.871 |
| 1 | B A | 206.391 | 195.328 | 5.36% | 25.758 | 20.040 |
| 1 | A B | 205.203 | 192.906 | 5.99% | 25.169 | 19.716 |
| 16 | A B | 653.609 | 611.406 | 6.46% | 5.317 | 3.403 |
| 16 | B A | 630.234 | 614.422 | 2.51% | 5.549 | 3.419 |
| 16 | A B | 631.281 | 622.266 | 1.43% | 5.586 | 3.339 |

| Threads | Median A → B deconvolution CPU (s) | Median paired CPU saving | Median A → B wall per search (ms) | Median paired search wall saving |
| ---: | --- | ---: | --- | ---: |
| 1 | 205.20 → 194.78 | 5.36% | 72.58 → 56.77 | 21.78% |
| 16 | 631.28 → 614.42 | 2.51% | 15.85 → 9.72 | 38.39% |

All twelve timing runs matched the four-thread disc control on product
names and digests and per-scale counts. **The change survives the 3% rule**
on one thread. The 16-thread paired CPU median missed that mark despite
the higher screening estimate.

The cause of the difference between projections and whole-run savings
is uncertain. At one thread the change in search wall time alone was
5.45–5.72 s. Subtracting it from the deconvolution wall change leaves
another 2.90–6.64 s saved elsewhere. At 16 threads that remainder ranges
from a 1.18 s loss to a 1.84 s saving. The shared host, memory traffic
and worker scheduling could all contribute. The first profile also has
instrumentation overhead. The independent pairs measure the overall change
on this cut. They cannot attribute it all to cheaper searches.

## Verification scope

The Windows quick check passed in 514 s
(`outputs/check/20261223T170139Z-quick.log`). Used
`python tools/check_all.py --quick --linux off` with extras
`test,imaging,formats,msv4`, `--only` for formatting, Ruff, diff, root and
core builds, tests and Clippy, extension build and Clippy, pytest and
output hashes, and `--pytest-paths` for all nine `test_gemclean*.py`
files. Checked Rust 1.100.1 with release LTO off and 16 codegen units
for checks only. Root 23 passed and one ignored, core 537 passed and
six ignored, Python 26 passed. Clippy denied warnings. All eight synthetic
Windows output-hash stages passed. A separate focused run passed all 25
multiscale tests. The system Ruff 0.16.8 initially flagged ten pre-existing
Python diagnostics. CI's pinned 0.17.3 passed lint and formatting on 866
files. No Python source changed.

The full pytest suite, Linux leg, archived gain solves and full local
check were outside this scoped run. No observation or external imager
was run. These measurements establish neither a science result nor a
full-size speed estimate.

## For the coordinator

Claude to review the grouped FFT writes, first-index tie handling and
timings. The committed diff leaves #635's `forward_rows`, `spectral_pass`,
`rows_to_image` and multiscale beam update untouched. The new compact pass
calls the first two, so check their call signatures when combining branches.
The temporary profiling build instrumented those three convolver functions
only for the split. All source changes use existing registered files.
No change to CLI defaults, FFT sides or the component algorithm.

The coordinator owns the remaining merge checks and any nash confirmation.
No push or merge from this worktree.
