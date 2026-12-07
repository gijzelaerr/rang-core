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
  as in the KERN build itself; they are not rebuilt for the CPU (section 4).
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

## 4. Measured

(To be filled in by this task: build commands, versions, hashes, paths;
correctness; timings.)
