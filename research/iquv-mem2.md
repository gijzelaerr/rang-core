# GeMClean joined-IQUV memory: images at their own width, beam spectra out of the heap (#32)

Branch `iquv-mem2-32` from origin/main `83652bae`, 2026-12-05. Engineering change under AGENTS.md
"Claims": no frozen note; the gate is byte-identical FITS to main on fixtures and a cut, plus peak
memory and wall time on a small cut, labelled as such. Earlier phases:
[gemclean-memory.md](gemclean-memory.md), [gemclean-memory2.md](gemclean-memory2.md),
[gemclean-memory3.md](gemclean-memory3.md), [gemclean-mem-32.md](gemclean-mem-32.md),
[gemclean-mem-32b.md](gemclean-mem-32b.md), [iquv-mem.md](iquv-mem.md).

## 1. Where the memory is on main (iquv-mem.md's run `br2D`, the small cut, heap GB)

| Phase | Held at its end | Most |
| --- | ---: | ---: |
| build (32 entries: PSF, beam, plan) | 4.94 | 6.78 |
| first residuals | 6.56 | 6.63 |
| minor cycles | 6.23 | **7.35** |
| major cycles (per residual) | 6.84-6.91 | 6.94 |
| end of the clean (models and residuals returned) | 7.14 | 7.30 |
| write (after the measurements and beams are dropped) | 3.49 | 4.03 |

At the peak: 16 beam exteriors of `(2n−1)²` f64 (2.146), 16 beam spectra of `(n+1) × 2n` complex
f64 (2.149), 78 images of `n²` f64 (2.617: 32 residuals, 32 working maps, 8 PSF crops, 6 single
maps), gridder tables 0.27. Every phase but the write sits within 0.6 GB of the peak, and the
beams (4.3 GB) are in all of them, so a cut has to lower every phase.

## 2. Pieces (each bit-identical by construction)

- **P1, values at their own width.** The single-precision gridder (the default) computes a PSF or
  a residual in f32 and widens it to f64 (`GridMeasurement::psf_image_with`, `residual_kept`:
  `widen(&out)`). The beam's exterior and the joined loop's residuals are copies of such values.
  P1 holds them as f32 and widens where they are read (`core/src/gemclean/narrow.rs`). f32 to f64
  is exact, so every value read has the bits it had. The choice is made from the values: an image
  is narrowed only when every value comes back from f32 with the same bits, so `-double` and PSFs
  from other sources stay f64. The exact correction's gather has f32-table bodies (scalar, AVX2,
  AVX-512) that gather, widen and then do what the f64 body of that level does, in the same
  order. Applies to every path that builds a beam (Stokes I too) and to the joined loop.
  Expected on the cut: exteriors −1.07 GB, residuals −0.54 GB.
- **P2, beam spectra out of the heap** (with `-reorder`, the default with
  `-join-polarizations`). Phase 4's arm A (spectra read back whole per resync, decoded value by
  value) cost 1.14 × wall. P2 writes each spectrum once, as its bytes, to `-reorder`'s temporary
  file and reads it during a convolution; how is in the paragraph below (changed after the first
  measurement, section 4).
- **P3, the end of the clean and the write.** Models returned at their touched pixels, residuals
  and dirty images at their own width, so the phases after the last major cycle stay below the
  minor cycle's peak. The PSF crops kept for the PSF files are narrowed as in P1. The writer makes
  each image dense while it writes it (`PolImages` holds `narrow::Image`s).
- **P4, residuals in a file** (added 2026-12-05 after P1-P3 were coded, before any measurement;
  with `-reorder`). The joined loop reads its residuals in three places, each from first pixel to
  last: the working maps at the start of a cycle, the integrated map, and each resync
  (`r̃_k = r_k − B_k Δm_k`). With P4 each major cycle's residuals go to a temporary file of their
  own beside the dirty-image file (`<name>-dirty-<n>.residual-<cycle>.tmp`), as their f32 (or
  f64) bytes. A cycle's file is removed when its last residual has been replaced. Expected: a
  further −0.54 GB on the cut's minor cycles.

How P2 and P4 read (final form, `scratch::TempFile::read_at_into`): a read at an offset (`pread`
on Linux and macOS, `ReadFile` with an offset on Windows) through a read-only handle of the
calling thread's own, into a small buffer the thread keeps: one column of a spectrum (`2n`
complex values, 64 KiB at 2048²) just before the column is multiplied by it, and 128 KiB blocks
of a residual in the resync's subtraction. Nothing is mapped and nothing of image size is
allocated; the pool's threads read side by side. The start of a cycle and the integrated map read
one residual at a time into a vector. The temporary file grows by the spectra, 16 B × (n+1) × 2n
per beam (2.15 GB for the cut's 16 beams); the residual files hold 4 B × n² per entry.

The first form (commits `6126beda`, `17808bf2`; binaries P3 and P4 below) mapped the byte range
read-only for the length of one convolution (`mmap` with `MAP_SHARED | MAP_POPULATE`,
`MapViewOfFile`). It gave the same bits and the same peak, and failed the wall bar on case Q
(section 4), so it was replaced and `mapped.rs` removed.

## 3. Targets and bars (written 2026-12-05, before any measurement of this branch)

- **Identity (gate):** every FITS file and `image-mask.json` byte-identical to main on the cut,
  on G8's tiny-MS sweep (phase 3's `sweep.py`, 21 cases, both legs) and on case Q; the
  `gemclean_memory` tests pass. A failed identity rejects the piece.
- **Memory target:** peak on the cut ≤ **0.50 ×** main's (private bytes and heap), and on case Q
  (E2-N J1331+3030, phase 4's argv, Linux peak RSS, same host and hour) ≤ **3.0 ×** WSClean 3.7's.
  The factor is reported whatever it is.
- **Wall bars:** P1 and P3 add no work: ≤ 1.02 × main on the cut (ABBA, exclusive or the same
  shared hold). P2 ≤ **1.05 ×** main on the cut and on case Q; above that it is recorded and
  left off by default.

## 4. Measured (2026-12-05; small cut and case Q, labelled as such)

Host nash (36 cores of Xeon E5-2695 v4, 503 GB, shared and busy all day: every pair below ran
side by side in one lock hold, `nice 19`, `-j 4`, so the two arms saw the same load; walls are
from `/usr/bin/time -v` and carry that load). Linux peak RSS. WSClean 3.7 from `/usr/bin` with
`-gridder wgridder -wgridder-accuracy 1e-4 -no-small-inversion` and the same imaging options
([q.sh](results/iquv-mem2/q.sh)). Binaries: main `83652bae`; **P3** = `8e8b923d` (P1-P3, spectra
through mapped views); **P4** = `17808bf2` (P1-P4, mapped views); **final** = `26184cf2` (P1-P4,
reads at an offset; the later commits change tests and this note only). Receipts (time, log with
the memory report, report, hashes, per run): [results/iquv-mem2/receipts/](results/iquv-mem2/receipts/),
one line per run in `nash/summary.txt`.

**Identity: met.** The cut: 154 hashes (153 FITS and `image-mask.json`) equal between every main
run and every branch run (P3, P4, final), on nash and on glacier. Case Q: the same, 154 hashes,
main against P3, P4 and final. G8's tiny-MS sweep (21 cases; main against the branch without and
with `-reorder`): all identical for P3, P4 and final on nash, nothing left behind, the two
refusal cases exit 2 in every leg (`nash/sweep*.json`). At the pushed code (`ec4a5ec5`), Linux,
rustc 1.93.1 as CI: the whole `core` suite passes (371 lib tests, 5 `gemclean_memlimit`, 4
`gemclean_memory`; `nash/t8.log`), clippy with warnings as errors and fmt are clean
(`nash/tests.log`). nash's runs took the AVX2 bodies and glacier's the AVX-512 ones (`simd` in
the reports), so both f32 gather bodies ran in an identical run; the scalar one only in the unit
test.

**Memory and time.**

| Case | Arm | Peak RSS (kB) | × main | × WSClean | Wall (s) | × main | Resync (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cut | WSClean 3.7 (`wc1`) | 1,401,100 | | 1 | 553 | | |
| cut | main (`mc1`, `mc2`, `mc3`) | 7,194,688 - 7,196,856 | 1 | 5.14 | 657, 608, 604 | 1 | 27, 26, 25 |
| cut | P3 (`bc1`, with `mc1`) | 3,534,444 | 0.491 | 2.52 | 684 | 1.041 | 34 |
| cut | P4 (`pc2`, with `mc2`) | 3,547,052 | 0.493 | 2.53 | 604 | 0.993 | 34 |
| cut | **final** (`pc3`, with `mc3`) | **3,534,220** | **0.491** | **2.52** | 619 | 1.024 | 27 |
| Q | WSClean 3.7 (`wq1`) | 1,411,228 | | 1 | 1,316 | | |
| Q | main (`mq1`, `mq2`, `mq3`) | 7,276,264 - 7,279,460 | 1 | 5.16 | 1,972, 1,988, 1,966 | 1 | 799, 793, 800 |
| Q | P3 (`bq1`, with `mq1`) | 3,572,952 | 0.491 | 2.53 | 2,288 | **1.160** | 1,099 |
| Q | P4 (`pq2`, with `mq2`) | 3,253,244 | 0.447 | 2.31 | 2,339 | **1.177** | 1,129 |
| Q | **final** (`pq3`, with `mq3`) | **3,254,484** | **0.447** | **2.31** | 2,059 | **1.048** | 877 |

- **Targets.** Peak ≤ 0.50 × main: met on both (0.491 and 0.447). Case Q ≤ 3.0 × WSClean 3.7:
  met, **2.31 ×** (main 5.16 ×; the cut 2.52 × against 5.14 ×).
- **Wall bar (1.05 ×).** The mapped form failed it on Q (1.16 ×, 1.18 ×): 352 resyncs × 32
  entries, and each mapped view cost 24 ms beside a 69 ms convolution (the timing test, nash:
  heap 72.5 and 68.2 ms, a view per convolution 94.0 ms). The final form is **at the bar** on Q:
  **1.048 ×** wall (2,059 against 1,966 s), one pair, with a margin to 1.05 smaller than main's
  own spread over its three runs (1.1 %); 1.024 × on the cut. The timing test puts the
  spectrum's column reads at no cost (68.9 against 67.8-69.3 ms per convolution), but the
  resync seconds of the report are still 1.10 × main on Q (877 against 800 s, 7 ms per entry and
  resync) and the first dirty images and major cycles are 2 % longer. P4 had no bar of its own;
  it is judged by the same 1.05 × on the run with everything on (post hoc, 2026-12-05). The
  P1/P3 bar of 1.02 × cannot be read from these runs: the pieces were not timed apart and a
  shared host does not resolve 2 %.
- **Where the peak is now.** Heap by phase, final form (GB): the cut: build 3.625 (most), minor
  cycles 2.92, end of the clean 2.45, write 1.72; case Q: build 3.31, minor cycles 2.92. The build
  phase sets the peak on both: an entry's `2n` PSF is gridded while the earlier beams are held,
  and the gridder takes four grids of 303.6 MB (its plane group; 1.21 GB) plus the `2n` image and
  the spectrum's work space. So P4 lowers the minor cycles by 0.53 GB on both cases but the
  process peak only on Q (3.57 to 3.25 GB RSS); the cut's 0.49 × is a build-phase number.
  During the minor cycles the heap holds the 16 exteriors as f32 (1.07), 32 working maps (1.07),
  gridder tables (0.27), PSF crops (0.13) and the rest under 0.4.
- **The page cache.** Spectra (2.15 GB) and residuals (0.54 GB per cycle) are now in files and in
  no part of the resident set; the runs above had memory to cache them. On a host without that
  memory every resync reads them from the disk (4.3 GB per resync at this size), which was not
  measured.
- **Memory tests** (512², Linux): the joined clean peaks at 38.27 images of n² f64 (84.35
  before; bound 89 lowered to 44); with `-reorder` the spectra are held at 0 bytes and the
  exteriors at 4 B per value; the `-reorder` clean peaks at 24.2 MB against 95.8 MB without.

Host glacier (Windows, shared hold, `-j 4`; peak private bytes by `memtime.py`):
the cut, main `83652bae` against the P4 build `59f02700` (mapped views; `mainA`, `p4A`, `p4B`,
`mainB`) and against the final form at `0791a375` (`mainC`, `p5A`, `p5B`, `mainD`), each set in
that order in one hold.

| Run | Wall (s) | Peak private (GiB) | Peak working set (GiB) | Heap peak (GB) |
| --- | ---: | ---: | ---: | ---: |
| mainA, mainB, mainC, mainD | 250, 191, 281, 347 | 6.89, 6.88, 6.89, 6.89 | 6.88, 6.87, 6.88, 6.88 | 7.35 |
| p4A, p4B (mapped) | 265, 218 | 3.44, 3.43 | 3.43, 3.42 | 3.62 |
| **p5A, p5B (final)** | 289, 273 | **3.44, 3.44** | 3.43, 3.43 | 3.62 |

Peak private bytes **0.499 ×** main (the build phase, as on nash). All eight runs give the same
154 hashes (`c20dc057...`, the list of [iquv-mem.md](iquv-mem.md) plus the mask record); the sweep
is identical for both builds, both legs; `gemclean` and `wgridder` lib tests (106) and the four
memory tests pass on Windows (`glacier/hold5.log`; its `clippy rc=101` is the host's default
1.99 toolchain on files this branch does not touch, not the pinned 1.93.1). The walls were taken beside other sessions' jobs (main alone spans
191-347 s), so the wall bars are **not judged on glacier**.

## 5. Not done

- **The build phase** is the peak now. The four plane-group grids of the `2n` PSF pass are 1.2 GB
  of it; `RANG_WGRIDDER_PLANE_GROUP=1` would take 0.9 GB off, but the gridder's results are not
  independent of the group in every layout (research/g7-defaults.md), so it is not an identity
  change. The measurements' uvw copies held until a channel's last polarisation (0.5 GB on the
  cut) are the other part.
- **The resync's remaining 10 %** on Q (reads of residual blocks and spectrum columns under
  load) was not profiled further.
- E2-B's three fields at full size; a host with less memory than the temporary files; macOS
  (the `pread` path is the Linux one; not run).
- `-memory-limit`'s estimate (single-image and multiscale paths) still sizes a beam's exterior at
  8 B per value: it now over-estimates by 16 B per pixel of the image in single precision, on
  the safe side. Refit at the next release gate.
- The issue's own cases (E2-B's three calibrator runs, 10-22 × WSClean) were not run again: the
  factors here are case Q's and the cut's own before and after, with WSClean on the same host.

## For the coordinator

- #32, second pass. Joined IQUV at 2048² × 8 channels, peak RSS on nash: case Q (E2-N
  J1331+3030) 7.28 → 3.25 GB, **2.31 × WSClean 3.7** (was 5.16 ×); the small cut 7.20 → 3.53 GB,
  2.52 × (was 5.14 ×). FITS byte-identical on the cut, Q and the 21-case sweep. Wall 1.048 × on
  Q and 1.024 × on the cut, side by side on a loaded host (bar 1.05 ×: at the bar on Q, one
  pair; the first, mapped form was 1.16 × and is recorded as rejected).
- What changed: beam exteriors and residuals held as the f32 the single-precision gridder
  produced (every path with a beam, Stokes I too; `-double` stays f64, decided per image from
  the values); with `-reorder`, beam spectra and each cycle's residuals in temporary files, read
  at an offset; models returned sparse. No new dependency, no new option, no new `RANG_*`.
- Temporary files grow by 16 B × (n+1) × 2n per beam (2.15 GB at this size) and 4 B × n² per
  entry and cycle (`<name>-dirty-<n>.residual-<cycle>.tmp`, removed as the cycle ends).
- Owner decision, if wanted: whether 1.05 × on Q is an acceptable price by default; `-no-reorder`
  remains the switch that keeps everything in memory.
- Next lever: the build phase (section 5).
