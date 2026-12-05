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
