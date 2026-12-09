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

Run root `/home/gijs/rang-data/outputs/20261207-native-oracles/` on nash. The
smoke `smoke-base.ms` was cut again there from #65's `base.ms` with #65's
`prep.py smoke ... 300` (74,214 rows, as #65's); every run gets a fresh
`prep.py arm` copy (B channels flagged).

**rang, native against baseline wheel: byte-identical.** `rang-core selfcal`
with `rang-smoke.yaml` (`rang_chain.sh`, runs `rang/r{1,2}-{baseline,native}`):
`compare.py files` finds 150 output files equal between r1-baseline and
r1-native, every FITS image of both rounds and the final, the gain store and
the masks among them, and all 78 files of the self-calibrated MS equal by
SHA-256 (`ms-sha256.txt`). The 9 that differ (gemclean logs, image reports,
summary, state, selfcal log) differ the same way between two runs of one wheel
(wall times, heap counters, paths, timestamps), plus `gemclean` and
`gemclean_sha256` in the summary, which differ between the two wheels and not
between two runs of one wheel, so the two venvs did run different builds. The
rule's first clause holds; no tolerance is needed.

**WSClean, both native images against the KERN build: within the rules by
two orders of magnitude or more.** `wsc_chain.sh`, #65's cut argv for image 1
(4,096², 2″, `-field 3`, DATA, auto-mask 10, 3 joined channels, `-j 16`) on the
smoke, runs `wsc/r1-{kern,native,nfftw}-{ws,wg}`, `compare.py wsclean`
([results.json](results/native-oracles/results.json)):

| native image vs KERN, r1 | dirty and PSF: max abs Δ / max abs ref (rule 1e-4) | cleaned: Δ rms / residual rms (rule 0.1) | model flux, peak (rule 1 %) | components |
| --- | ---: | ---: | ---: | --- |
| native, w-stacking | ≤ 1.6e-5 | ≤ 8.2e-4 | ≤ 1.4e-5, ≤ 2.6e-5 | 1,123 = 1,123 |
| native, wgridder | ≤ 1.6e-5 | ≤ 8.2e-4 | ≤ 1.4e-5, ≤ 2.6e-5 | 1,123 = 1,123 |
| native + FFTW, w-stacking | ≤ 1.6e-5 | ≤ 8.2e-4 | ≤ 1.4e-5, ≤ 2.6e-5 | 1,123 = 1,123 |
| native + FFTW, wgridder | ≤ 1.6e-5 | ≤ 8.2e-4 | ≤ 1.4e-5, ≤ 2.6e-5 | 1,123 = 1,123 |
| KERN r1 vs KERN r2 (run-to-run) | – | ≤ 1.9e-6 | ≤ 1e-8, ≤ 1.1e-7 | 1,123 = 1,123 |

The largest differences are in channel 0000 and the MFS plane, the others
≤ 4.3e-7. **Deviation from section 3 (2026-12-07, before any comparison was read):** the
`-niter 0` runs refused the argv (`-save-source-list` needs cleaning, exit 255)
and gave nothing. The dirty-image rule is applied instead to the `-dirty.fits`
and `-psf.fits` planes the cleaned runs write (the first major cycle's dirty
image and the PSF, the same products).

## 6. Timing on #65's smoke (small cut, shared hold, indicative)

nash, one shared hold of 16 slots per chain, not pinned (cores 20-35 belonged
to another job), `nice -n 19 ionice -c3`, 16 threads, `measure.py` (wall, CPU
time of the process group, neighbour load). Neighbour load mean 6-12 cores in
round 1 and 15-19 in round 2, so round 2 brushes #65's tier-2 bar of 18
(r2-native-ws 18.7). Small cut, decides nothing.

WSClean image 1, order r1 kern, native, nfftw per gridder (wg then ws), r2
reversed:

| build | gridder | wall r1 / r2 (s) | CPU r1 / r2 (s) | inversion + prediction + deconvolution r1 (s) |
| --- | --- | ---: | ---: | --- |
| KERN | wgridder | 169.3 / 181.5 | 583 / 605 | 81 + 47 + 23 |
| native | wgridder | 158.7 / 172.1 | 485 / 513 | 74 + 42 + 23 |
| native + FFTW | wgridder | 168.2 / 171.0 | 510 / 508 | 79 + 44 + 26 |
| KERN | w-stacking | 172.0 / 183.6 | 589 / 611 | 82 + 47 + 24 |
| native | w-stacking | 158.3 / 171.1 | 483 / 495 | 74 + 43 + 23 |
| native + FFTW | w-stacking | 163.6 / 169.9 | 506 / 509 | 78 + 43 + 23 |

- Native WSClean is 5-8 % faster in wall than KERN's in both rounds and both
  gridders, and uses 15-19 % less CPU time.
- FFTW built for the CPU: no measurable difference from the native image with
  Ubuntu's FFTW on the smoke (slower in r1, 1 s faster in r2; one build's
  r1-to-r2 spread is about 13 s). Both images go to the repeat.
- On this cut WSClean averages only about 3.5 busy cores of the 16 (CPU / wall);
  the gridding is not what bounds the wall, so the gap on #65's full cut
  (6x the rows, 573-595 s per image in #65) may differ. The tier-1 repeat
  measures that.

rang `rang-core selfcal` (`rang-smoke.yaml`, 2 rounds of Sd and GeMClean at
1,024², 16 threads), order baseline, native, native, baseline:

| wheel | wall r1 / r2 (s) | CPU r1 / r2 (s) | peak RSS (GB) |
| --- | ---: | ---: | ---: |
| baseline (`x86-64`) | 371.6 / 359.7 | 1,854 / 1,798 | 14.2 |
| native | 378.1 / 373.5 | 1,894 / 1,868 | 14.1-14.2 |

- **Null for rang:** the native wheel is not faster (+2-4 % wall, within the
  spread of the two runs of one wheel) and its outputs are byte-identical. The
  GeMClean image reports of both wheels record `"simd": "avx2"`: the baseline
  wheel already selects AVX2 kernels at run time, which likely accounts for
  the null. The distributable wheel is as fast as a native build here.

## 7. For the tier-1 #65 repeat

- Oracle arm O: WSClean from
  `/home/gijs/rang-data/oracles/wsclean-native-nash/rang-wsclean-native-nash_3.7.sif`
  (SHA-256 `d6b77253...91a6`) and `rang-wsclean-native-nash-fftw_3.7.sif`
  (`022dd7f9...67bd`) in place of `rang-o-casa_6.7.6.14.sif`, the same argv;
  the repeat takes the faster of the two as #65 takes the faster gridder.
  QuartiCal unchanged (numba compiles for broadwell).
- Arm R: either venv in `/home/gijs/rang-data/oracles/rang-nash/` (same outputs);
  `venv-native` names the claim more plainly. Both are at `17a5646b`, which has
  sd-parallel; a repeat at a later main needs a rebuild with `build_rang.sh`.
- Both SIFs bind to nash's CPU family (broadwell); do not run them elsewhere.

## 8. CARACal 1.2.2 and CubiCal as shipped (task cubical-oracle, 2026-12-09)

Owner decision 2026-12-09: the v0.7.0 comparison runs against CARACal as
shipped (CubiCal self-calibration, AOFlagger) as well as the QuartiCal +
Tricolour stand-in. Installed on nash under `/home/gijs/rang-data/oracles/caracal-1.2.2/`;
what it was used for is in [cubical-oracle.md](cubical-oracle.md).

**CARACal 1.2.2** (GitHub tag `v1.2.2`, commit `3838e747`, 2026-11-26; PyPI
stops at 1.2.1). uv venv on nash's own Python 3.12.3 (CARACal needs < 3.13;
nash's uv default is 3.14, so the interpreter is named), 32 s:

```bash
cd ~/rang-data/oracles/caracal-1.2.2
uv venv -p /usr/bin/python3.12 venv
uv pip install --python venv/bin/python --index-url https://pypi.org/simple \
  "caracal @ git+https://github.com/caracal-pipeline/caracal@v1.2.2"
uv pip freeze --python venv/bin/python > venv.freeze.txt
```

Resolved: stimela 1.8.4, numpy 2.5.5, python-casacore 3.8.1, astropy 7.2.4
(`venv.freeze.txt`). Against `8f7bb363` (read by C1 and #65) the selfcal and
flag workers, their schemas, `meerkat-continuum-defaults.yml` and
`firstpass_QUV.rfis` are unchanged except one line of the selfcal worker's
aimfast catalogue check.

**Images.** CARACal runs every step in a stimela 1 container; stimela 1.8.4
takes the last tag of each cab, all from quay.io. `stimela pull -cb` fails in
1.8.4 (`TypeError` in `main.py` line 305), so the images are named
(`pull.sh`, under a shared 2-slot hold; served from the apptainer cache in
`~/Build/cache/apptainer`, under a minute):

```bash
venv/bin/stimela pull -s -pf images -im stimela/cubical:1.7.8-dev \
  stimela/aoflagger:1.2.0 stimela/wsclean:1.8.0 stimela/casa:1.7.1 \
  stimela/owlcat:1.2.5-1 stimela/msutils:1.4.6 stimela/pybdsf:1.6.9
```

| Image | Content | SHA-256 (SIF) |
| --- | --- | --- |
| `stimela_cubical_1.7.8-dev.sif` | CubiCal 1.6.3 at git `ff219d07` (2023-04-13; one commit behind tag v1.6.4, solver files identical to master), Python 3.8.10, numba 0.55.2, numpy 1.19.5, python-casacore 3.4.0, SharedArray 3.2.1, DDFacet | in `pull.log` |
| `stimela_aoflagger_1.2.0.sif` | AOFlagger 2.13.0 (2018-11-07) | in `pull.log` |
| `stimela_wsclean_1.8.0.sif` | WSClean 3.6 | `845225ca…27deccb0` |
| `stimela_casa_1.7.1.sif`, `owlcat_1.2.5-1`, `msutils_1.4.6`, `pybdsf_1.6.9` | flag versions, flag summaries, listobs, source finding | in `pull.log` |

CubiCal in this image prints "Cannot use TBB threading ... dropping to 1
thread per worker in solvers": every CubiCal solve CARACal runs here is one
solver process with one thread per data chunk, and CARACal's selfcal chunk is
the whole band and 240 integrations.

**Smoke run of CARACal itself** (`outputs/20261209-cubical/caracal-smoke/` on
nash; `smoke.yml`, `run.log`, `fix_ms.txt`): #65's smoke cut (the base's first
300 s, 37 integrations, 1,024 channels), with the shipped
`meerkat-continuum-defaults.yml` sections `flag__2` (as `flag`: field target,
`flag_spw`, AOFlagger `firstpass_QUV.rfis` on DATA) and `selfcal` (image size
1024 at 6″, `gsols_timeslots [16]`, `cal_timeslots_chunk 48`, `ncpu 16`, as
#65's smoke; everything else shipped). Command, under a shared 16-slot hold:

```bash
caracal -b -nr -c smoke.yml -ct singularity -sid ~/rang-data/oracles/caracal-1.2.2/images -sw flag
```

CARACal wants the target MS as its own transform worker leaves it, so the copy
was made split-shaped (`fix_ms.txt`): FIELD and SOURCE rows of the three
calibrators (no rows in the cut) removed and the target renumbered to 0, the
MS named `smoke-ILTJ153010-corr.ms` (label `corr`, as shipped) with its
summary JSON, and `obsconf` given the target name for target, gcal, bpcal and
fcal (obsconf refuses an MS without calibrator intents; only target workers
ran). Without these CARACal stops in `obsconf` (`IndexError`, `KeyError '3'`,
missing gcal) before any flagging or calibration.

Result (2026-12-09, nash, shared 16-slot hold, not pinned): **CARACal ran
both workers to the end, exit 0, 38 min 15 s wall, 42.2 GB peak RSS**
(`time.txt`). Steps (stimela job walls): flag versions 10-18 s each,
`flag_spw` 11 s, AOFlagger 38 s, flag summary 8 s; WSClean images 66-68 s
each; CubiCal solves 985 and 994 s (750 and 772 s of `SolveAndCorrect`; the
solver alone 675 s, one thread, 32.6 GB; CARACal's `--out-plots 1` BBC plots
add about 3.5 min per solve). The generated `gocubical` argv (run.log line
2852) equals [cubical_solve.sh](results/cubical-oracle/cubical_solve.sh)'s
apart from the plots and `--sel-field` (the split MS has the target as field
0); the WSClean argv equals #65's oracle argv apart from WSClean 3.6's
`-wstack-nwlayers-factor` spelling and `-mem 100`. Between the solves CARACal
saves flag versions but restores none, as `arm_c.sh` assumes.

Flags (FLAG of the MS before the flag worker and after the selfcal worker,
all correlations): 25.66 % → 51.56 %. CubiCal's madmax raised 326 and 306
cells (0.00 %). **The shipped target flagging doubled the flagged fraction on a
cut that already carries D's flags:** `flag_spw` with the schema's default
`chans` (`*:856~880MHz, *:1658~1800MHz, *:1419.8~1421.3MHz`, set for L band)
flags 856-880 MHz, which is inside UHF (46 channels, 4.5 %), and AOFlagger
2.13 with `firstpass_QUV.rfis` flags a further 21.5 % outside those channels.
Neither is applied in #65's arms (both start from D's flags), so arm C below
does not apply them either; a v0.7.0 comparison against CARACal as shipped
would (section 9 of [cubical-oracle.md](cubical-oracle.md)).

Timings are in [tool-timings.md](tool-timings.md) (host nash).
