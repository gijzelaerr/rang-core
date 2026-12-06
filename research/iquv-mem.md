# GeMClean joined-IQUV memory: gridder plans parked between major cycles (#32)

Branch `iquv-mem` from origin/main `850df5c7`, 2026-12-04, host glacier. Engineering change
under AGENTS.md "Claims": no frozen note; the gate is byte-identical FITS to main on
fixtures and a cut, plus peak memory and wall time on a small cut, labelled as such.
Earlier phases: [gemclean-memory.md](gemclean-memory.md), [gemclean-memory2.md](gemclean-memory2.md),
[gemclean-memory3.md](gemclean-memory3.md), [gemclean-mem-32.md](gemclean-mem-32.md),
[gemclean-mem-32b.md](gemclean-mem-32b.md).

## 1. Where the memory was

Phase 4's trace of case Q (E2-N, joined IQUV, 2048², 8 channels) put the minor-cycle peak at
10.6 GB: beams 4.3 (exteriors and resync spectra), images 2.6, and about 3.2 GB of gridder plans,
sorted weights and uvw. The minor cycles never grid; the plans are read once per entry per major
cycle (3 on Q), not per resync (352 on Q), which is what made phase 4's arm A (spectra in a file)
too slow.

## 2. The change

With `-reorder` (the default with `-join-polarizations`), each compacted measurement parks, in
`-reorder`'s temporary file, its plan's sorted visibility index, visibility-order permutation and
row coordinates, and its sorted weights:

- written once, when the entry is built (a later polarisation of the channel that may share the
  plan reads the earlier one back for the comparison, then both are parked again);
- read back, raw bytes, at the start of every residual, and freed again after it
  (`Measurement::release`), so one entry's plan is held at a time during a major cycle;
- the measurement's own uvw copy is freed once its channel's last polarisation is in (only the
  build's plan-sharing comparison reads it).

The values come back with the bits they were written with, so the arithmetic is the same. Paths
without `-reorder` (and the Stokes I paths) are unchanged: nothing has a file, `release` does
nothing. Code: `core/src/gemclean/scratch.rs` (`Plain`, `Home`, `Parked`, raw append/read),
`core/src/wgridder.rs` (`Prepared::park`/`restore`, its arrays behind one `RwLock`),
`core/src/gemclean/measure.rs` (`park`, `unpark`, `release`, weights behind a `RwLock`),
`core/src/gemclean/joined.rs` (release after each residual), `core/src/gemclean/cli.rs`
(`PolBuild::add`). Beams in the major cycle were not parked: after this change the peak is the
minor cycle (beams plus images), so parking beams during the major cycle would not lower it.

## 3. Small cut

Own copy of gate3c-averaging's `p3.ms` (907,200 rows, 64 channels, XX XY YX YY, simulated), with
the cross hands' WEIGHT_SPECTRUM scaled by a per-row factor in [0.5, 1.5] and 5 % of cross-hand and
3 % of parallel-hand cells flagged ([make_cut.py](results/iquv-mem/make_cut.py), seed 20261204), so
each output channel has two beams (16 beams), as E2-B's runs have. Arm A5's options at 2048², 2″,
Briggs 0, `-pol IQUV -join-polarizations -channels-out 8 -join-channels -auto-mask 5
-auto-threshold 3 -mgain 0.9 -niter 1e6 -j 4` ([cut.sh](results/iquv-mem/cut.sh)). Three major
cycles. This cut is not shaped like case Q: 907k rows × 8 channels per entry against Q's 140k ×
128, so row-sized buffers (uvw, coordinates) weigh about 6× more and visibility-sized ones about
0.4× as much.

## 4. Measured (2026-12-04, glacier; small cut, labelled as such)

Binaries: main `850df5c7` (`cargo build --release --bin gemclean`), the branch at its first commit
`3be55f21` (runs `br0`, `brA`, `brB`) and at its second, which keeps a shared plan resident for the
next entry and reads and writes the parked arrays as raw bytes (runs `br2C`, `br2D`). Peak memory
by [memtime.py](results/iquv-mem/memtime.py) (Windows peak private bytes and peak working set of the
process) and the binary's own heap count. Receipts (hashes, `time.json`, logs with the memory
report, `-report.json`): [results/iquv-mem/receipts/](results/iquv-mem/receipts/).

**Identity: met.**

| Check | Result |
| --- | --- |
| The cut: 153 FITS and `image-mask.json`, every main run (`main0`, `mainA`-`mainD`) against every branch run (`br0`, `brA`, `brB`, `br2C`, `br2D`) | byte-identical (SHA-256 of the sorted hash list `c20dc057...` for all) |
| G8's tiny-MS sweep (phase 3's `sweep.py`, 21 cases; per-correlation flags and weights, so plans are both shared and not), main's binary against each branch binary, default leg and `-reorder -temp-dir` leg | all identical, both binaries, both legs; nothing left behind; the two refusal cases exit 2 in every leg ([sweep.json](results/iquv-mem/sweep.json), second binary) |
| `core/tests/gemclean_memory.rs` (4 tests; the `-reorder` case's FITS equal the `-no-reorder` case's, and now also: with `-reorder` the weights and the sorted index are held at 0 bytes and the parked bytes are nonzero; the `-reorder` clean peaks at most 0.45 × the `-no-reorder` clean, Windows 29.65 MB against 98.15 MB, where main's binary on the same MS gives 60.01 MB, 0.61 ×, and the same FITS) | pass |
| Unit tests: parked measurements give the dense residuals' bits over three rounds, f32 and f64, a shared plan is written once; raw `Plain` round trip and `Parked` | pass (`gemclean` and `wgridder` lib tests, 99) |

**Memory and time on the cut** (`-j 4` as A5; wall from `time.json`):

| Run | Mode | Wall (s) | Peak private (GiB) | Peak working set (GiB) | Heap peak (GB) |
| --- | --- | ---: | ---: | ---: | ---: |
| main0 | shared 4 slots | 244.7 | 9.53 | 9.52 | 10.17 |
| br0 (first commit) | shared 4 slots | 259.0 | 6.89 | 6.88 | 7.35 |
| mainA, brA, brB, mainB (first commit) | exclusive, in that order | 238.0, 248.0, 238.0, 227.9 | 9.53, 6.89, 6.89, 9.54 | | 10.21, 7.38, 7.39, 10.22 |
| mainC, br2C, br2D, mainD (second commit) | exclusive, in that order | 232.0, 231.9, 232.1, 229.9 | 9.53, 6.89, 6.89, 9.52 | 9.51, 6.88, 6.88, 9.50 | 10.21, 7.39, 7.39, 10.20 |

- **Peak memory 0.723 × main** (private bytes 6.89 against 9.53 GiB; heap 7.39 against 10.21 GB).
  The peak stays in the minor cycle; what left it is the gridder's sorted index (0.89 GB), visibility
  order (0.45), row coordinates (0.35), the sorted weights (0.45) and the measurements' uvw (0.70).
  The build phase now peaks at 6.8 GB, below the minor cycle.
- **Time.** Main alone spans 227.9-238.0 s across its four exclusive runs (4.4 %), so the wall ratios
  (first commit 1.043 ×, 243.0 against 233.0 s; second commit 1.005 ×, 232.0 against 230.95 s) are
  within run-to-run spread. The cost shows in the major-cycle seconds of the report, against the
  main run of the same pair: first commit +6.6 and +5.5 s (of 114-116), since every shared plan was
  read twice per major cycle; second commit, which keeps a shared plan for the next entry,
  +2.5 and +1.4 s, about 1-2 % of the major cycles and under 1 % of the run.
- What is held at the peak now (heap 7.35 GB): beams 4.30 (16 exteriors and 16 resync spectra of
  134 MB), 78 images of 2048² f64 2.62 (residuals, working maps, PSF crops), gridder tables 0.27.
  Parking the beams during the major cycle would not lower this peak (the minor cycle needs them);
  the images and the beams in the minor cycle are the floor of bit-identical arithmetic named in
  phases 1 and 4.

Expected on case Q (not run; nash not used): its trace had about 3.2 GB of plans, weights and uvw
(the gridder tables, which stay, included) beside 4.3 GB of beams and 2.6 GB of images, so about
10.4 → 7.5 GB, about 5.3 × WSClean 3.7's 1.41 GB instead of 7.4 ×. An estimate from the buffer
sizes, not a measurement.

## 5. Not done

- Case Q and E2-B's three fields at full size (nash, or the next release gate).
- Linux: the `HugePageAlloc` path is the same code; CI runs the memory tests on Linux.
- Beams (exterior and spectrum) and the images: the remaining 6.9 GB at this size; f32 storage or
  per-resync reads change bits or cost time (phase 4's arm A).

## For the coordinator

- #32: gridder plans, sorted weights and uvw parked in `-reorder`'s file between residuals
  (default with `-join-polarizations`). Small cut (2048², IQUV × 8 joined, 16 beams): peak
  private 9.53 → 6.89 GiB (0.723 ×), major cycles +1-2 % (wall within run spread, exclusive ABBA), all FITS byte-identical; G8
  sweep and memory tests pass. Not measured on case Q or E2-B at full size.
- Scratch `D:/rang/tmp/20261204-iquv-mem` removed at hand-back; receipts are in the branch.
