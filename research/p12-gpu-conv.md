# P12: GeMClean's multiscale FFT convolutions on the GPU

Branch `p12-gpu-conv` from `origin/main` `7e17b1be`, started 2026-12-01 on
glacier (RTX 4070 Ti 12 GB, 16 threads). Task P12 of
[speed-research.md](speed-research.md) (sections 1.4, 2, 7), after P2's
compact grids ([run-speed.md](run-speed.md) section 7).

**Status: measured, null (2026-12-01).** The go/no-go bench of section 4 stopped the work before any wiring into the minor loop: on this card the GPU is slower per convolution than the CPU at `-j 16` in f64 and in f32, and alongside the CPU it gains at most 8 % of convolution time in f64. Originally: proposed.

An engineering change (AGENTS.md "Claims"): it merges
on the tests plus agreement within the tolerance of section 3, written
here before any GPU-against-CPU number exists. Later changes are dated and
labelled post hoc.

## 1. What moves and what does not

GeMClean's minor loop spends most of its time in FFT convolutions
(speed-research 1.4; on the D imaging cut after P2, 2,158 of 2,552 s of
minor + resync are convolver builds, twice-PSF builds, map convolutions,
`find_maxima` and the two resync convolutions). P12 runs the
convolutions of `core/src/gemclean/multiscale.rs` on the GPU:

- the shape convolutions of `Run::convolve` (the channel maps of each
  sub-minor loop, `find_maxima`, the twice-convolved PSFs and the resync's
  shape convolution), each on the scale's own compact grid (P2);
- the resync's beam convolutions (`Beam::convolve`, the 2n grid).

Not moved: the major cycle (gridding, or in a replay `dirty − B m`), the
PSF and beam builds, the kernel spectra (the CPU `Convolver`'s own half
spectra are uploaded, so both paths multiply by the same f64 values), the
sub-minor inner loop, the position scan.

**Design.** `core/src/gpu/convolve.rs`, behind the cargo feature `gpu`
(wgpu, Vulkan on this card, the gridder's Stockham FFT passes of task X2).
Two real images travel as one complex grid `a + i b`; with one kernel
`conv(a + i b) = conv(a) + i conv(b)` exactly (a real kernel), with two
kernels (two channels' beams) the spectra are separated by Hermitian
symmetry before the multiply. Per image that is the CPU's real-input work.
Opt-in by an environment variable; the CPU path is the default and is not
changed.

**Precision.** f64 first (`SHADER_F64` on Vulkan). The card runs f64 at
1/64 of its f32 rate (gpu-grid.md), so f64 may not pay; f32 is then a
separate study with its own bound (#12's f32 gridder failed its parity
bound because rounding scaled with the data, gpu-grid.md 8.2).

## 2. Data

- **S3** of the GeMClean benchmark (`D:/rang/data/20261102-gemclean-bench-sims/s3.ms`),
  4,096² at 1″, 4 channels out joined, 2-term fit, multiscale, auto-mask 5,
  auto-threshold 3, mgain 0.9 (run-speed 7.1's settings): a full gemclean
  run and a `-replay-dump` of it, made on glacier.
- **A D-size replay**: 6,144², 8 channels, D's round-1 clean settings. The
  2n dump of D on nash does not exist yet (dev-fixtures.md section 4) and
  nash's quota is kept for the gate, so it is made where the data allow
  (section 5 records which).

## 3. Tolerance (frozen 2026-12-01, before any measurement)

Oracle: the CPU path (`Convolver::apply`, `Beam::convolve`) of the same
build, same arguments, `-j 16`.

1. **Operator parity**, f64: every GPU convolution within 1e-12 of the
   CPU output's peak (max |Δ| / max |CPU|), as speed-research 7 asks and
   #12's f64 gridder met (7.4e-12 of the peak). Unit tests on small grids
   and the bench at 4,096² and 6,144² (compact shapes of 13, 89 and 649 px
   and the 2n beam). f32: measured and reported, no pass bound set here;
   an f32 path gets its own frozen bound before it is scored end to end.
2. **End to end** (P2's criteria, run-speed 7), GPU arm against CPU arm:
   - (a) restored MFS image: max |Δ| at most one residual MAD σ of the CPU
     run (full gemclean run on S3). A replay writes no restored image; its
     analogue is the per-channel residual, max |Δ| at most that channel's
     residual MAD σ of the CPU replay;
   - (b) MFS model total flux within 0.1 % (replay: `model_sum`);
   - (c) components within 2 %, major cycles equal.
3. **CPU path unchanged**: replay models and residuals byte-identical
   (SHA-256) between `origin/main`, the branch built without the feature,
   and the branch built with the feature but the GPU not selected.
4. **Speed**: minor + resync at least 10 % faster with the GPU than the CPU
   at `-j 16`, exclusive hold on glacier, at least two runs per arm, on the
   S3 replay and on the D-size replay. Below that the outcome is a null,
   recorded with its numbers.

## 4. Measurements

### 4.1 The go/no-go bench (per convolution, before any wiring)

`gpu_conv_bench <n> <reps> <f64|f32>` (`core/src/bin/gpu_conv_bench.rs`,
feature `gpu`): one image (uniform noise) convolved by `Convolver::apply`
(CPU, `RAYON_NUM_THREADS=16`) and by `gpu::convolve` with the same half
spectrum, for three shapes on their P2 compact grids (sides 13, 89 and
649 px) and a 2n beam (a Gaussian plus 1e-3 noise). Means over 3 reps
(2 at 6,144²) after one warm-up call. "one" is one image per GPU call,
"pair" two images per call (one complex grid), with the time per image;
the GPU time of a single call is split into upload, compute (all passes,
submitted together and waited for) and download. Glacier, heavy lock
exclusive, GPU booking (owner rang). Outputs
`D:/rang/tmp/20261201-p12/bench{2,3,4}.txt` (deleted with the scratch;
the figures are copied here).

**Two kernels.** Run 1 used the gridder's FFT pass (`shader::FFT`, a
naive radix DFT of `r²` products, radices 4, 2 and odd primes). Runs 2-4
used the convolver's own pass (`FFT_FAST` in `convolve.rs`, commit
429988ba: radix 16 and 8 in registers, symmetric odd radices joined up to
15). The beam's f64 compute went from 0.183 s to 0.153-0.184 s; the
compact shapes' from 0.061-0.073 s to 0.058-0.086 s: no real gain.

**Contaminated runs (kept, not used).** At the start of runs 2 and 3 the
local AI app (Ollama) held 10.4 GB of the card's 12 GB despite the
booking and yielded some 40 s later (`nvidia-smi` in bench3.txt); the f64
calls in that window took 1.0-1.9 s (the grids spilled to host memory).
Run 4 waited for the card's memory to fall below 2 GB first; the 4,096²
f64 figures below are run 4's (its two passes agree within 10 %).

**4,096²** (S3's size), seconds per convolution:

| convolution (grid m) | CPU `-j 16` | GPU f64, one (up / compute / down) | f64 pair, per image | GPU f32, one (compute) | f32 pair, per image |
| --- | ---: | ---: | ---: | ---: | ---: |
| shape 13 px (4,116) | 0.041 | 0.132 (0.025 / 0.080 / 0.023) | 0.111-0.114 | 0.069 (0.018) | 0.095 |
| shape 89 px (4,200) | 0.041-0.043 | 0.117-0.120 (0.025 / 0.058 / 0.030) | 0.105-0.107 | 0.080 (0.028) | 0.093 |
| shape 649 px (4,480) | 0.041-0.042 | 0.107-0.113 (0.023 / 0.063-0.073 / 0.017) | 0.103-0.116 | 0.083 (0.031) | 0.093 |
| beam 2n (8,192) | 0.081-0.082 | 0.194-0.223 (0.024 / 0.156-0.184 / 0.013) | 0.154-0.167 | 0.132 (0.078) | 0.115 |

**6,144²** (D's size, run 3, after the card was free):

| convolution (grid m) | CPU `-j 16` | GPU f64, one (up / compute / down) | f64 pair, per image | GPU f32, one (up / compute / down) | f32 pair, per image |
| --- | ---: | ---: | ---: | ---: | ---: |
| shape 13 px (6,174) | 0.092 | 0.288 (0.057 / 0.177 / 0.050) | 0.252 | 0.226 (0.093 / 0.093 / 0.037) | 0.214 |
| shape 89 px (6,250) | 0.097-0.102 | 0.339 (0.055 / 0.210 / 0.066) | 0.272 | 0.230 (0.098 / 0.090 / 0.037) | 0.220 |
| shape 649 px (6,480) | 0.099-0.103 | 0.260 (0.054 / 0.134 / 0.063) | 0.231 | 0.206 (0.088 / 0.076 / 0.037) | 0.214 |
| beam 2n (12,288) | 0.216 | refused: a 12,288² complex f64 grid is 2.4 GB, the adapter's storage binding 2 GiB | | 0.235 (0.095 / 0.096 / 0.039) | 0.219 |

**Operator parity (criterion 3.1).** f64: every GPU convolution within
2.2e-15 of the CPU output's peak (bound 1e-12): **pass**, for one-image,
pair and two-kernel calls; also in the unit tests
(`gpu::convolve::tests`, n = 48-78, grids with radices 2 to 16, 11 and
13 included; all 10 GPU-module tests pass on the card, release build with
the feature, 2026-12-01; `core-clippy-gpu` clean under rustc 1.93). f32:
2.5e-7 to 4.3e-7 of the peak, reported only.

**The GPU alongside the CPU.** A design where the GPU does not replace
the CPU but takes one channel of a group while the CPU does the rest (a
fixed split, so runs stay deterministic), timed in the same bench: all
`g` channels on the CPU against `g − 1` on the CPU plus one concurrent
GPU call (positive = saving):

| size, group | f64 shapes | f64 beam | f32 shapes | f32 beam |
| --- | --- | --- | --- | --- |
| 4,096², g = 4 (f64 run 4, f32 run 3) | −50 % to +2.6 % | +7.9 %, +15.4 % | −3.9 % to +4.6 % | +19.8 % |
| 6,144², g = 8 (run 3) | +7.5 % to +8.3 % | not possible (2 GiB binding) | +4.6 % to +5.9 % | +8.0 % |

### 4.2 Reading

- **f64 does not pay on this card.** Per convolution the GPU is 2.4-3.4×
  slower than the CPU at `-j 16`, transfers included; its compute alone
  (0.058-0.210 s) is longer than the CPU's whole convolution (0.041-0.103
  s). The beam's passes are memory-bound, not flop-bound: at m = 8,192 the
  f64 and f32 compute times are 0.156-0.184 s and 0.078 s, the ratio of
  the bytes moved, and better butterflies did not move them (run 1 to run
  2). The compact shapes (radices 7 and 9) are partly flop-bound (f64/f32
  about 3), and f64 runs at 1/64 of the f32 rate on this card.
- **f32 as a drop-in does not pay either.** 1.6-2.0× slower at 4,096² and
  1.1-2.4× at 6,144²: the transfers alone (f32 upload with the conversion,
  plus download: 50 ms at 4,096², 125-135 ms at 6,144²) take as long as
  the CPU's whole convolution (41 ms; 92-103 ms). wgpu's path moves 67 MB
  up in about 33 ms and down in 17 ms (2-4 GB/s).
- **Alongside the CPU** the best f64 figure that can run at D's size is
  +8 % of the shape-convolution time (6,144², eight channels); the f64
  beam, the largest P0 term (694 of 2,552 s of minor + resync on the D
  cut, run-speed 7.2), cannot run there. With convolutions about 85 % of
  minor + resync (2,158 of 2,552 s), that is at most about 7 % of minor +
  resync in f64, under criterion 3.4's 10 %. At 4,096² the f64 shapes lose
  and the f64 beam gains 8-15 % of beam time, 3-5 % of S3's minor +
  resync (beam 45.8 of 135 s, run-speed 7.1's split).
- **What it would take** (not attempted; weeks, and f32 only): the maps,
  models and residuals resident on the card across sub-minor loops (no
  per-call transfers), a shared-memory FFT several times faster than these
  global-memory Stockham passes, grids split across bindings beyond 2 GiB
  for D's 2n beam, and an f32 tolerance study (3e-7 of the peak per
  convolution, accumulated across resyncs). Even so the f32 beam at 4,096²
  computes in 78 ms against the CPU's 82 ms for the whole convolution: the
  gain would have to come from the FFT rewrite.

**Outcome: null.** Criterion 3.1 (f64 parity) passes; criterion 3.4 is
out of reach of every design measured here, so the work stopped at the
bench, as the brief allows, within the first day.

### 4.3 Amendment (2026-12-01, post hoc: written after the bench)

- Criteria 3.2 and 3.4 were not evaluated end to end: nothing was wired
  into `multiscale.rs`, so there is no GPU replay or S3 run to score. No
  replay dump was made (the nash `dev-img-replay` fixture holds only the
  n × n f32 images; the 2n dump of dev-fixtures.md section 4 does not
  exist).
- Criterion 3.3 is argued, not measured: the branch adds two read-only
  accessors (`Convolver::half_spectrum`, `Beam::convolver`) to
  `core/src/gemclean.rs` and changes no CPU code path; the CPU tests pass
  (`check_all --quick`).
- The f64 2n beam at 6,144² was not measurable (2 GiB binding), so
  criterion 3.1 covers the beam at 4,096² (8,192 grid) only.

## 5. For the coordinator

- **P12 is a null on glacier's RTX 4070 Ti.** f64 parity holds (2e-15 of
  the peak) but every convolution is 2.4-3.4× slower than the CPU at
  `-j 16`; f32 is slower too (transfers); alongside the CPU at most +8 % of
  convolution time in f64, and D's 2n beam does not fit a 2 GiB binding in
  f64. Re-rank P12 below P10 and P11; reopen only on a card with real f64
  throughput, or as the f32 resident-data project of 4.2.
- **The branch.** `core/src/gpu/convolve.rs` (the engine, opt-in nowhere:
  no flag, no environment variable), `gpu_conv_bench`, GPU tests that skip
  without an adapter, two read-only accessors in `core/src/gemclean.rs`
  (`Convolver::half_spectrum`, `Beam::convolver`). The research commit
  (this note, the README entry, the tool-timings rows) stands alone; the
  code commit is for the record and need not be merged.
- **Licence.** `convolve.rs` is headed MIT; its FFT pass reimplements the
  index scheme documented in the MIT `fft.rs`, not the fdlibm or WSClean
  parts of the GPL/SunPro `shader.rs`.
- **Glacier's GPU booking does not free the card at once.** Ollama held
  10.4 GB at the start of two bookings and yielded about 40 s later; f64
  work in that window ran 10-20× slow. GPU timing runs should wait for
  free memory first (as run 4 did).
