# Native oracles on nash: WSClean 3.7 and rang built for the host's CPU

Task `native-oracles`, 2026-12-07. Engineering, not a science claim: it builds
the oracle and the rang side for nash's CPU so that the tier-1 repeat of #65
([selfcal-caracal-65.md](selfcal-caracal-65.md) section 4.4) can compare native
with native. It does not run that repeat. Timings here are on a small cut,
a shared hold, and indicative.

## 1. Why

#65 ran WSClean 3.7 from the KERN package (`rang-o-casa_6.7.6.14.sif`, a portable
build) and rang from a manylinux wheel built with `-C target-cpu=x86-64`; neither
is compiled for nash's Xeon E5-2695 v4 (Broadwell: AVX2, FMA, no AVX-512). The
speed run of 2026-11-05 ([gemclean-speed.md](gemclean-speed.md)) showed a WSClean
built for the CPU is faster than the package. The existing native image
`rang-wsclean-native:3.7` was built on the Windows host's Ryzen and stops with
`Illegal instruction` on nash ([e2n-native.md](e2n-native.md) amendment 2).

## 2. Builds (what is built, and what is not)

- **WSClean 3.7** from source (`v3.7` tag), `-DPORTABLE=OFF` (WSClean's switch for
  `-march=native`), built on nash with rootless podman from
  [tools/oracles/wsclean-native/Dockerfile](../tools/oracles/wsclean-native/Dockerfile)
  (`--build-arg JOBS=6` to fit the lock booking), then an apptainer SIF.
  No IDG and no EveryBeam: #65's argv uses only w-stacking and `-use-wgridder`
  and no beam. casacore 3.7.1 (KERN) and FFTW 3.3.10 (Ubuntu) come from packages
  as in the KERN build itself. Added during the task, after the first build showed
  Ubuntu's FFTW has no AVX2 codelets: a second image with FFTW rebuilt for the
  CPU (section 4); both are checked and timed.
- **rang**: two wheels from one commit on nash with `tools/wheel/build.py`,
  the distributable baseline (`-C target-cpu=x86-64`, as #65's wheel) and
  `--target-cpu native`, each in its own uv venv with #65's packages
  (python-casacore, astropy, scipy; public PyPI).
- **QuartiCal 0.2.7** is not rebuilt: its kernels are numba, compiled at run
  time for the host. Its version and numba settings are recorded (section 4).

## 3. Correctness rules (written before any comparison)

WSClean, native SIF against the KERN SIF, the same argv on the same MS copy:

- **Dirty (`-niter 0`) image and PSF:** max |native − KERN| ≤ 1e-4 × max |KERN|
  per plane (float32 gridding with another instruction set and summation order,
  and FFTW plans measured per run, are not expected to be bit-equal).
- **Cleaned (#65's image-1 argv, auto-mask):** rms of the restored-image
  difference ≤ 0.1 × the rms of KERN's residual image, and summed model flux and
  restored peak each within 1 %.

rang, native wheel against baseline wheel, `rang-core selfcal` on the smoke with
#65's `rang-smoke.yaml`:

- **byte-identical** output files (images, gain store) by SHA-256 first;
- if not: the same image rule as WSClean's cleaned case on every final image,
  and gains within max |Δg| / |g| ≤ 1e-3.

A build that fails its rule is not used by the tier-1 repeat; the failure is
recorded here.

## 4. Builds (measured, 2026-12-07, nash)

Scripts: [results/native-oracles/](results/native-oracles/) (`build_wsclean.sh`,
`build_fftw.sh`, `build_rang.sh`, run each inside a shared lock hold of 6 slots,
`nice -n 19 ionice -c3`). Everything below is on nash under
`/home/gijs/rang-data/oracles/`.

**WSClean 3.7, `wsclean-native-nash/rang-wsclean-native-nash_3.7.sif`**

- `JOBS=6 ./build_wsclean.sh`: `podman build --build-arg JOBS=6 -t
  localhost/rang-wsclean-native-nash:3.7 .` with the Dockerfile of this branch
  (rootless podman 4.9.3), `podman save --format docker-archive`, `apptainer build`
  (1.5.5). 6 min 21 s wall (podman 236 s, SIF 139 s), 1.6 GB peak.
- WSClean commit `4f395b28abb5eb0ceacfa05f61e3ee49d154d001` (tag v3.7, the same
  commit as glacier's image); compile flags `-O3 ... -DNDEBUG -march=native`
  (`PORTABLE=OFF`), gcc 13.3.0, which resolves `-march=native` on nash to
  `broadwell` (`-mavx2 -mfma` on, `-mavx512f` off; `wsclean-march.txt`, taken
  with the image's gcc after the build because the Dockerfile line meant for it
  was not in the built file). `wsclean -version`: WGridder available, no IDG,
  no EveryBeam. casacore-dev 3.7.1-1kern1 (KERN-10), FFTW 3.3.10-1ubuntu3.
- SIF SHA-256 `d6b7725359a4648a763f7d5f2bca2dbc83626c025f2a9bdae84c0e7709c191a6`;
  `wsclean-cmakecache.txt`, `wsclean-commit.txt` beside it.

**FFTW for the CPU, `wsclean-native-nash/rang-wsclean-native-nash-fftw_3.7.sif`**

Ubuntu's FFTW (in both the KERN image and the image above) reports
`fftw-3.3.10-sse2-avx`: no AVX2 or FMA codelets. A layer on the image above
([Dockerfile.fftw](../tools/oracles/wsclean-native/Dockerfile.fftw), `JOBS=6
./build_fftw.sh`) builds FFTW 3.3.10 from fftw.org (tarball SHA-256
`56c932549852cddcfafdab3820b0200c7742675be92179e59e6215b340e26467`), double and
single, `CFLAGS="-O3 -march=native" --enable-threads --enable-openmp
--enable-sse2 --enable-avx --enable-avx2 --enable-fma`, into `/usr/local`; the
same wsclean binary then loads it (`ldd`: `/usr/local/lib/libfftw3f.so.3`),
version string `fftw-3.3.10-sse2-avx-avx2-avx2_128`. SIF SHA-256
`022dd7f9bb8eef8bd92a11ce29de5d0c486d5637555d1676de3a093771ea67bd`.
casacore stays KERN's package: WSClean's gridding, FFT and deconvolution do not
run in casacore, which only reads and writes the MS.

**rang, `rang-nash/`**

- `COMMIT=17a5646b CARGO_BUILD_JOBS=6 ./build_rang.sh` in the nash worktree
  `/home/gijs/Worktrees/rang/native-oracles`: `python3 tools/wheel/build.py
  wheel-baseline` (`RUSTFLAGS=-C target-cpu=x86-64`, the #65 wheel's flags) and
  `python3 tools/wheel/build.py wheel-native --target-cpu native`; rust 1.93.1,
  maturin 1.16.0, Python 3.12.3. Walls 6 min 52 s and 6 min 44 s, 2.0 GB peak.
- Source `17a5646b570a1819d219c36957f320562dfc7f57` (main `26f1d0fb`, with
  sd-parallel, plus this branch's build.py option), clean tree for both.
- `wheel-baseline/dist/rang_core-0.5.0-cp310-abi3-manylinux_2_35_x86_64.whl`
  SHA-256 `ed4865d5a01049b314ddd687ea03c257b04a3f56d5b96e9c48ac79e61ef5355c`;
  `wheel-native/...` SHA-256
  `89d55e2869027c526e62a6c3a86b9ccc10a5ade8d63aa6bc18ef1aee06433011`.
- rustc's `native` on nash adds avx, avx2, bmi1/2, fma, f16c, lzcnt, movbe and
  sse3-4.2 to x86-64 (`native-target-features.txt`), close to the x86-64-v3 of
  local builds (`.cargo/config.toml`). The baseline wheel already selects its
  hot imaging kernels at run time (`RANG_WGRIDDER_SIMD`, `RANG_GEMCLEAN_SIMD`).
- venvs `venv-baseline`, `venv-native` (uv, Python 3.12, the wheel plus
  python-casacore, astropy, scipy from public PyPI; `venv-*.freeze.txt`).

**QuartiCal 0.2.7** (`rang-formats-oracle_20261030.sif`, not rebuilt): numba
0.68.1, llvmlite 0.50.0, numpy 2.5.4, dask 2024.10.0; `NUMBA_CPU_NAME` and
`NUMBA_CPU_FEATURES` unset, so numba compiles for the host, which llvmlite names
`broadwell` on nash; `NUMBA_OPT` 3. #65 sets `NUMBA_CACHE_DIR` in its run root
(warm cache), which stays right for the repeat as long as the cache was filled
on nash.

## 5. Correctness (measured)

(Filled in when the runs finish.)

## 6. Timing on #65's smoke (small cut, shared hold, indicative)

(Filled in when the runs finish.)
