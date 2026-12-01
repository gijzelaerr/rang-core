# P12: GeMClean's multiscale FFT convolutions on the GPU

Branch `p12-gpu-conv` from `origin/main` `7e17b1be`, started 2026-12-01 on
glacier (RTX 4070 Ti 12 GB, 16 threads). Task P12 of
[speed-research.md](speed-research.md) (sections 1.4, 2, 7), after P2's
compact grids ([run-speed.md](run-speed.md) section 7).

**Status: proposed.** An engineering change (AGENTS.md "Claims"): it merges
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

(none yet)

## 5. For the coordinator

(open)
