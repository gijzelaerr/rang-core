# GeMClean joined-IQUV memory: where the 10-22 × went, what is left, exteriors parked in the build (#32)

Branch `iquv-memory` from origin/main `c0378137`, 2026-12-07, host glacier (Windows). Mostly an
accounting from the code and one memory report. The one code change is engineering under AGENTS.md
"Claims": no frozen note. Its gate is byte-identical FITS on the cut and on the 21-case sweep, plus
the memory tests. Earlier phases: [gemclean-memory.md](gemclean-memory.md),
[gemclean-memory2.md](gemclean-memory2.md), [gemclean-memory3.md](gemclean-memory3.md),
[gemclean-mem-32.md](gemclean-mem-32.md), [gemclean-mem-32b.md](gemclean-mem-32b.md),
[iquv-mem.md](iquv-mem.md), [iquv-mem2.md](iquv-mem2.md).

## 1. The 10-22 × is stale

#32's figures are E2-B arm A5 (2026-11-15, before any memory work): 40.3, 44.9 and 20.2 GB
against WSClean 3.7's 1.4-2.0 GB. Six passes since then, each with FITS byte-identical to the one
before:

| Pass | What left memory | Case | Peak | × WSClean 3.7 |
| --- | --- | --- | ---: | ---: |
| A5 (before) | | J1833−2103 (E2-B) | 20.2 GB | 15 × |
| [phase 1](gemclean-memory.md) | polarisations read and gridded one at a time (14.8 GB of full-band reads), only weighted visibilities kept (5.7), sorted gridder copies freed (5.4), sparse models, dirty images in a file | J1833 | 9.20 GiB | 6.9 × |
| [phases 2-3](gemclean-memory3.md) | `-reorder` (visibilities in a file, default with `-join-polarizations`), shared resync buffer | J1833 | 5.73 GiB | 4.3 × |
| [phase 4](gemclean-mem-32.md) | profile only (arm A, spectra in a file, too slow) | E2-N case Q | 10.43 GB | 7.4 × |
| [iquv-mem](iquv-mem.md) | gridder plans, sorted weights and uvw parked in the file between residuals | the cut | 9.53 → 6.89 GiB | (Q ≈ 5.2 ×) |
| [iquv-mem2](iquv-mem2.md) | exteriors and residuals held as the f32 the gridder made; spectra and each cycle's residuals in files | Q / the cut (nash) | 3.25 / 3.53 GB | **2.31 / 2.52 ×** |
| this note | exteriors parked while the PSFs are gridded | the cut (glacier) | 3.44 → 2.75 GiB | ≈ 2.0 × (estimated, section 3) |

What drove the 10-22 ×: every polarisation's full band in memory at once, dense visibilities and
weights per entry (zero weights included), the gridder's sorted copies, six f64 image sets per
entry, and f64 beams. That is all gone. E2-B's three fields were not run again after phase 1, so
their own factor today is not measured. Section 3 gives an estimated range.

## 2. Accounting on main `c0378137` (the cut, `-memory-report`)

**The cut.** This is iquv-mem's cut, made again the same way: own copy of gate3c-averaging's
`p3.ms` (907,200 rows, 64 channels), with cross hands reweighted and flagged by
[make_cut.py](results/iquv-memory/make_cut.py), seed 20261204. That gives two beams per channel, as
in E2-B. The argv is arm A5's ([cut.sh](results/iquv-memory/cut.sh)): 2048², `-pol IQUV
-join-polarizations -channels-out 8 -join-channels -auto-mask 5`, `-j 4`, so n = 2048, kout = 8,
npol = 4, ne = 32 entries and nb = 16 beams. Three major cycles. Main's 154 hashes (153 FITS files
and `image-mask.json`) give the sorted-list SHA-256 `c20dc057...`, the same as iquv-mem's and
iquv-mem2's runs. So this is the same cut, and main has not changed its images since.

**Peak private bytes: 3.44 GiB (main1, main2).** Heap at its highest: 3.625 GB, in the **build**
phase, at entry 30's `2n` PSF.

| Buffer | Shape, element | Count | Lifetime | Bytes on the cut |
| --- | --- | --- | --- | ---: |
| `2n` PSF pass grids | nu × nv complex f32 (nu = nv ≈ 1.5 × 2n = 6,160 here; 303.6 MB) | 4 (the plane group) | one PSF pass | 1.214 GB |
| beam exterior | (2n−1)², f32 (f64 with `-double`) | nb | built → end of clean | 1.073 GB (15 at the build peak: 1.006) |
| beam resync spectrum | (n+1) × 2n complex f64 | nb | build → end of clean; **in the `-reorder` file** | 0 held (2.149 GB in the file) |
| beam patch and rings | (2P+1)² f64 | nb | as the beam | 0.002 GB |
| working maps | n², f64 | ne | one minor cycle | 1.074 GB |
| other n² f64 (integrated residual, its `Working` copy, the dirty integrated image, two resync buffers, one more) | n², f64 | 6 | the clean | 0.201 GB |
| residuals | n², f32 | ne | one major cycle; **in a file per cycle under `-reorder`** | 0 held (0.537 GB per cycle in the file) |
| models | touched pixels × ne f64 | 1 | the clean | ≈ 0 (sparse) |
| PSF crops | n², f32 | kout | build → write | 0.134 GB |
| `2n` PSF image | (2n)², f32 or f64 | 1 | one PSF pass | 0.067 GB |
| gridder tables (kernel coefficients, row and column tables, corrections) | ≈ 8.4 MB per entry here | ne | built → end of clean | 0.269 GB |
| gridder plans: sorted index, permutation, row coordinates; sorted weights | per weighted cell | ne | **in the `-reorder` file**, one entry's held during its residual | 0 held (1.240 + 0.446 GB in the file) |
| visibilities | weighted cells, complex f32 | ne | **in the `-reorder` file** | 0 held (1.784 GB in the file) |
| uvw per entry | rows × 3 f64 (21.8 MB) | up to 25 in the build (until a channel's last polarisation) | build | 0.544 GB at the build peak |
| residual pass grids (n image) | nu × nv complex f32, plane group 4 | 4 | one residual | ≈ 0.08 GB above the held level |

**Phases on main** (heap GB, most during the phase): read 0.18; build 1.70 → **3.625** (it grows by
one exterior per beam and peaks at the last beam with a PSF of its own); first residuals 2.24;
minor cycles **2.916**; major-cycle residuals 2.52; end of the clean 2.45; write 1.72.

**At the build peak:** 4 PSF grids 1.214, 15 exteriors 1.006, 25 uvw copies 0.544, 30 gridder
tables 0.252, PSF crops 0.134, the rest 0.47. **At the minor peak** (2.920 GB, cycle 3): 38 n² f64
images 1.275 (32 working maps and 6 others), 16 exteriors 1.073, 32 gridder tables 0.269, 9 blocks of
n² × 4 B 0.151 (8 PSF crops; the ninth is the size of `Models::slot`, an n² `u32` table, not traced), one resync work space 0.067, smaller 0.085.

**Not in the resident set.** The `-reorder` file holds the spectra (2.15 GB), plans and weights
(1.69 GB) and visibilities (1.78 GB). Each major cycle adds a 0.54 GB residual file, and the read
leaves 2.8 + 4.9 GB of reorder files. These sit in the page cache when the host has room. WSClean's
reordering also keeps visibilities in temporary part files, and its models and residuals in
temporary images between major cycles (inferred, see below), so both programs lean on the disk.
GeMClean simply keeps more there.

**Not on this path:** the multiscale caches (twice-convolved PSFs, convolved maps, scale masks)
belong to `-multiscale`, which A5's argv does not set. The joined Högbom loop allocates none of
them. The Python driver (`python/rang/gemclean.py`) is a thin wrapper that runs the same Rust
command line in `rang._core` and holds no image-sized buffer.

### `memory_estimate` does not cover this path

`unestimated()` (`core/src/gemclean/cli.rs`) returns "several polarisations" for any `-pol` with
more than one polarisation. With `-memory-limit`, a joined-IQUV run prints "no estimate for this
path" and is not checked, and the report's `memory_estimate` is `null`. So step 2 of the brief was
checked against the memory report's per-phase heap and its block table, not against an estimate.
An estimate for this path is a gap (section 5, R9). From the table it would be:

    build   ≈ 4·G(2n) + nb·(2n−1)²·r + U + ne·T + kout·n²·4 + (2n)²·r + W(2n)
    minor   ≈ (ne + 6)·n²·8 + nb·(2n−1)²·r + ne·T + (kout + 1)·n²·4 + S
    peak    = max(build, minor, first residuals)   (this branch: build without the nb exteriors)

Here G(2n) is one plane of the `2n` PSF pass, r the bytes per exterior value (4 single, 8
`-double`), U the uvw copies held, T one entry's gridder tables, S one resync work space and
W(2n) the PSF pass's other work arrays. On the cut the named terms give build 3.23 GB (15
exteriors) and minor 2.84 GB, against measured 3.625 and 2.920. The minor cycle is within 3 %
(small blocks). The build's remaining 0.40 GB is W(2n): blocks of 55, 58, 31, 29 and 24 MB and
three n² f64 images, live only during a PSF pass. Their owners were not traced one by one.

### WSClean 3.7 for the same run (inferred from its documentation and radler's source, not traced)

Measured peak RSS on nash (iquv-mem2, `/usr/bin/time -v`): **1.40 GB** on the cut, 1.41 GB on Q.
What radler holds for a joined Högbom clean with `-join-polarizations -join-channels`:

- residual images: ne × n² f32 = 0.537 GB (radler's `ImageSet`, `float`);
- model images: ne × n² f32 = 0.537 GB;
- PSFs: one n × n f32 per output channel, 8 × 16.8 MB = 0.134 GB. WSClean grids the PSF once per
  channel, not per polarisation, so the cross hands' different weights do not get a PSF of their
  own;
- a few n² scratch images (the integrated image, the peak search), ≈ 0.05 GB.

That sums to ≈ 1.26 GB, plus the process, FFTW plans and one entry's gridding at a time. This
matches the measured 1.40 GB closely, so the inferred model is enough to explain the difference.
Between major cycles WSClean writes models and residuals to temporary images, and it streams the
reordered visibilities from part files (`-mem`, `-abs-mem` bound the chunk).

**The difference that is left is algorithmic, not bookkeeping.** Radler subtracts a component with
the n × n PSF, shifted and clipped, so offsets beyond n/2 are left to the major cycle. GeMClean's
step is exact over the whole image, so each beam keeps a (2n−1)² exterior, 4 × the area. It also
keeps one per distinct set of rows and weights: 16 beams here, against WSClean's 8 PSFs. That is
**64 n² against 8 n² values** of beam: 1.07 GB against 0.13 GB. GeMClean also keeps per-entry
working maps in f64 (1.07 GB against radler's 0.54 GB of f32 residuals), and its sparse models
cost almost nothing where radler's dense ones cost 0.54 GB.

## 3. The change on this branch: exteriors parked during the build

Under `-reorder`, `PolBuild::add` writes each new beam's exterior to `-reorder`'s temporary file as
its bytes (`Beam::park_exterior`, which uses `narrow::Image::filed`). `deconvolve_pols` reads all of
them back before the clean (`Beam::unpark_exterior`, `Image::resident`). Nothing reads an exterior
between those two points: only the steps gather from it. So the values come back with their bits,
and the arithmetic does not change. Without `-reorder` (Stokes I, `-no-reorder`) nothing changes.
Cost: one write and one read of nb × (2n−1)² × 4 B (1.07 GB on the cut).

**Expected:** the build drops by the exteriors (1.0 GB), and the peak moves to the minor cycles
(2.92 GB heap, unchanged).

**Measured (glacier, small cut, labelled as such; shared 4-slot hold, run in the order main1,
br1, main2, br2):**

| Run | Binary | Peak private (GiB) | Peak working set (GiB) | Heap peak (GB), phase | Wall (s) | Hashes |
| --- | --- | ---: | ---: | --- | ---: | --- |
| main1 | main `c0378137` | 3.44 | 3.43 | 3.625, build (entry 30) | 241.5 | `c20dc057...` |
| br1 | branch | **2.75** | 2.75 | 2.920, cycle 3 minor | 253.9 | `c20dc057...` |
| main2 | main | 3.44 | 3.43 | 3.624, build (entry 30) | 274.1 | `c20dc057...` |
| br2 | branch | **2.76** | 2.75 | 2.920, cycle 3 minor | 269.8 | `c20dc057...` |

- **Peak private 0.80 × main** (2.75-2.76 against 3.44 GiB). On the branch the build reaches 2.618 GB
  and the peak is now the minor cycle, as expected.
- **Identity: met.** All 154 hashes are equal across every run. G8's 21-case tiny-MS sweep (phase
  3's `sweep.py`), with main's binary against the branch's without and with `-reorder`: all
  identical, nothing left behind, the two refusal cases exit 2 in every leg
  ([sweep.json](results/iquv-memory/sweep.json)). `core/tests/gemclean_memory.rs` (4 tests) passes
  on Windows. A unit test (`parked_exterior_comes_back_with_its_bits`) checks every `Beam::at` bit
  after a round trip, for a wide and a narrow exterior.
- **Wall.** Main alone spans 241.5-274.1 s on this shared host. The branch adds 1.07 GB of
  sequential I/O against a run of about 250 s, and the wall difference is within main's own spread,
  so no wall claim is made.
- **Against WSClean (estimated, not measured).** No WSClean on glacier. Scaling iquv-mem2's nash
  ratio by this run's 0.80 × gives about **2.0 ×** on the cut (3.53 × 0.80 / 1.40). On Q the build
  was also the peak (3.31 GB heap; minor 2.92), so Q should fall to its minor-cycle peak: about
  2.9-3.0 GB RSS, **≈ 2.1 ×**. E2-B's fields have the same n and ne, but 8 or 16 beams (one per
  channel when all four hands share rows and weights, as phase 1 found on J1833−2103; two when
  the cross hands' weights differ). Their minor peak is therefore 2.4-2.9 GB against WSClean's
  1.34-2.0 GB: **about 1.2-2.2 ×** (estimated). Rows: J1833 has 33,880, so its uvw copies are
  negligible. The build is the peak again only above about 1.4 M rows per entry: 25 uvw copies at
  24 B a row have to add more than the 0.85 GB between the build without uvw (2.07 GB) and the
  minor cycle (2.92). The cut has 0.9 M rows and Q 0.14 M.

## 4. What is left, ranked

The peak is now the minor cycle: working maps 1.27 GB (with the 6 other f64 images), exteriors
1.07, gridder tables 0.27, PSF crops 0.15. Savings are from the cut's 2.92 GB heap peak.

| # | Reduction | Saving at the peak (cut) | Results | Effort |
| --- | --- | ---: | --- | --- |
| R1 | **(done here)** exteriors parked during the build | −0.69 GiB private (the build peak 3.62 → 2.62 GB) | byte-identical by construction; shown | small |
| R2 | gridder tables parked with the plans during the minor cycles (iquv-mem's mechanism), **proposed**: their readers were not checked, only that the minor-cycle steps and resyncs do not grid | −0.27 GB (9 %) | byte-identical by construction if only the residuals read them | small |
| R3 | working maps in f32 | −0.54 GB (18 %) | changes bits: every patch subtraction rounds to f32. Needs a tolerance (the f32 multiscale rule of speed-research-2 section 4b is a model) | medium |
| R4 | no per-entry working maps: an entry's value at the pick taken from its residual and the components since the last resync, by the gather the exact correction already does | −1.07 GB (37 %) | sums in a different order, so a tolerance; per-step cost grows with the components since the resync | large |
| R5 | exteriors at half size by point symmetry, b(−Δ) = b(Δ), checked per beam bit by bit as `narrow` does | up to −0.54 GB (18 %) | byte-identical where the check passes; whether the gridded PSF is bitwise symmetric is **not checked** (FFT rounding may break it, and then nothing is saved) | medium |
| R6 | one beam per channel when the cross hands' weights differ (WSClean's choice) | −0.54 GB (16 → 8 exteriors) | changes results: the cross hands' PSF is no longer their own. A science change with an oracle and a proposal | small code, a proposal |
| R7 | exterior truncated to the n × n PSF (radler's subtraction), the rest left to the major cycle | −0.80 GB | changes the minor step's exactness, GeMClean's defining property; a proposal | medium |
| R8 | the 6 other n² f64 images narrowed or reused | ≈ −0.1 GB | the dirty integrated image could be byte-identical (it is read only); the others change bits | small |
| R9 | a `memory_estimate` for joined polarisations (section 2's formulas) | 0 | none; lets `-memory-limit` refuse instead of the host thrashing | small-medium |

Not ranked, because the build is no longer the peak on the cut, Q or E2-B (below about 1.4 M rows
per entry): plane group 1 for the `2n` PSF pass (−0.9 GB
on the build; not bit-neutral, [g7-defaults.md](g7-defaults.md)), and dropping the uvw copies
earlier (0.54 GB on the build). Either matters again once R2-R4 bring the minor cycle below the
build's 2.62 GB, or at more than about 1.4 M rows per entry (then uvw first: it is row-sized).

R2 would be small and byte-identical: about 2.92 → 2.65 GB heap, **≈ 1.8 ×** WSClean on the cut.
After that, no byte-identical lever has been found below the exteriors plus the f64 working maps,
about 2.4 GB at this size, **≈ 1.7 ×**. R5 could go lower if the PSFs turn out bitwise symmetric.
Earlier passes of this issue named floors that later fell, so this is a statement of what is known,
not a bound. Below it, R3/R4 trade bits for memory, and R6/R7 change what is
computed. The issue's "bring peak memory within a written factor of WSClean's at identical
output" therefore sits at about 1.7-1.8 × at 2048² × 32 entries × 16 beams with the levers known
today.

## 5. Not done

- No WSClean run on glacier. The × WSClean figures for this branch are estimates scaled from
  iquv-mem2's nash pairs.
- Case Q and E2-B's fields at full size (nash not used, as briefed).
- The 154-hash identity holds on one small cut and the tiny-MS sweep. The change copies bytes, so
  identity on other cases follows from construction.
- R2's tables were not checked for being per-entry distinct. If they are equal across a channel's
  polarisations, sharing them is another byte-identical route.

## For the coordinator

- Main `c0378137` on the remade cut (2048², IQUV × 8 joined, 16 beams, `-j 4`): peak private
  3.44 GiB at the `2n` PSF build. This branch parks beam exteriors in `-reorder`'s file during the
  build: **2.75 GiB, 0.80 ×**, peak now the minor cycle; 154 hashes byte-identical, sweep 21/21
  both legs, memory tests pass.
- #32's 10-22 × is E2-B before six passes. Today it is 2.31 × on Q (iquv-mem2, measured), and with
  this branch ≈ 2.0-2.1 × (estimated). E2-B was not re-measured.
- The rest is algorithmic: GeMClean's exact step keeps (2n−1)² exteriors per beam (64 n² values
  against WSClean's 8 n²) and f64 working maps. No byte-identical lever is known below ≈ 1.7-1.8 ×
  (after R2, which is proposed). E2-B is estimated at 1.2-2.2 ×.
- No test fails if the parking is reverted. `gemclean_memory.rs`'s `-reorder` bound was not lowered.
  Lowering it is a small follow-up if wanted.
- Joined polarisations have no `memory_estimate` (`unestimated`: "several polarisations").
- Scratch `D:/rang/tmp/20261207-iquv-memory` removed at hand-back.
