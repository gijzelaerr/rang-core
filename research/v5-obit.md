# ra-ng: Obit MFImage as a second imaging oracle (task V5)

Status, 2026-11-12: **protocol frozen** (sections 1-6, at the commit that adds section 8's
plumbing record; no timed or CLEAN comparison run existed then). Timing runs queue behind E2. Task V5 of [vision.md](vision.md): Obit (W. D.
Cotton, NRAO), whose wideband imager MFImage is used for MeerKAT, next to WSClean 3.7 as an
oracle for GeMClean. No novelty claim is sought or will be made: this is an oracle comparison.

## 1. Obit: version, build, data path

- **Source.** `https://github.com/bill-cotton/Obit`, commit `dc2669429fdb5bfde2910f7f55e46e55df3ee204`
  (2026-10-09, "Bug fixes, ObitView enhancements"; MFImage.TDF copyright 2010-2025). Newer than the
  KERN-10 package (`obit 27JUL20a-1kern4`), which is not used.
- **Build.** [`tools/oracles/obit/Dockerfile`](../tools/oracles/obit/Dockerfile), image
  `rang-obit:dc26694`: Ubuntu 24.04, Ubuntu's cfitsio, FFTW3, GSL, GLib, zlib and xmlrpc-c;
  `ObitSystem/Obit` only (library, 100 tasks, Python module); no ObitView, ObitTalk, ObitSD,
  plplot or X. Built under the heavy lock (shared slots); nothing installed on the host. Log
  "Obit ver. 681"; MFImage binary 11,917,040 bytes; 455 compiler warnings; full build about 230 s.
  Deviations from Obit's own recipe, all in [`build.sh`](../tools/oracles/obit/build.sh) and
  [`build_py.sh`](../tools/oracles/obit/build_py.sh):
  - configure ignores `CFLAGS` and writes `-g -O3 -fPIC -msse` into every Makefile; `-msse` is
    replaced there by `-march=native` (as for `rang-wsclean-native:3.7`), keeping each Makefile's
    own flags (the tasks' `-DFASTOBITMEM`), which a `CFLAGS=` on the make line would drop;
  - the top-level make targets do not depend on each other, so they are run in order
    (`versionupdate cfitsioupdate xmlrpcupdate srcupdate libupdate taskupdate`), parallel inside each;
  - the bundled `six.py` 1.12.0 fails on Python 3.12 and is removed (Ubuntu's python3-six 1.16 is
    used); the Python module is built in place (`setup.py build_ext --inplace`);
  - python-casacore 3.7.1 and astropy 6.1.7 from PyPI, for the converter and the checks.
- **Data path.** Obit reads only its own UV FITS table form (an `AIPS UV` binary table with AIPS
  SU, FQ, AN tables), not random-groups UVFITS from CASA's `exportuvfits`, and AIPS is not
  installed. [`ms_to_obit.py`](results/v5-obit-scripts/ms_to_obit.py) writes one MS field in that
  form through Obit's own Python module, following Obit's MeerKAT writer
  (`python/MeerKATH5toAIPS.py`) and its `MKATTemplate.uvtab.gz`: rows of the field, cross
  correlations only (WSClean and GeMClean drop autocorrelations too), XX and YY only (Stokes I is
  all that is imaged), the MS's UVW and visibilities unchanged, u, v, w in wavelengths at the first
  channel, WEIGHT_SPECTRUM (else WEIGHT) with FLAG or FLAG_ROW as a negative weight (AIPS's flag).
  The conversion is timed and reported apart from imaging. Obit's Python `UV.Write(firstVis=k)`
  stores k − 1 in the descriptor and the FITS writer treats that as the 1-based row, and `Open`
  leaves the buffer count at 0: row r is written with `firstVis = r + 1, numVis = 1` (the first
  attempt wrote one row, caught by check (a)).
- **MFImage changes its input.** It opens the uvtab read-write (`ObitUVUtilWhichSources`) and its
  first run on each file grew it by 8,640 bytes (S1 and the pilot alike, before this protocol was
  frozen). Each run therefore works on a copy (section 2), and the sha256 of the `D:` copy and of the
  run's copy after the run are logged (`input-sha.txt`).
- **MFImage input files.** MFImage takes defaults from no TDF: a key missing from the `.inp` is
  absent (a missing `nx` segfaults in `BeamOne`, NULL pointer, gdb backtrace in the outputs). The
  `.inp` is therefore every parameter of [`MFImage.TDF`](results/v5-obit-scripts/MFImage.TDF) at
  its TDF default (0, F or blank where none) with the settings of section 3 over them, written with
  LF line ends (Obit reads a CR into the value).
- **Conversion check (plumbing, before the freeze).** (a) Rows written equal the MS rows of the
  field without autocorrelations; unflagged XX and YY visibilities and their weight sums equal the
  MS's to 1e-6 (float32). (b) A dirty image (MFImage `Niter 0`) of S1 puts the 10 sources of
  section 4 within 0.3 pixel of their true positions (a sign or conjugation error mirrors them).
  (c) MFImage's coarse frequency planes are counted and their centre frequencies read, to set
  `maxFBW` (section 3). The results are in section 8.

## 2. Data and the three imagers

| | S1 | pilot-512 |
| --- | --- | --- |
| MS | `D:\rang\outputs\20261102-gemclean\bench\data\s1.ms` | `D:\rang\outputs\20261103-gemclean-heldout\real\cal.ms` |
| content | simulated: 64 dishes, 2 h, 8 × 25 MHz (1312.5-1487.5 MHz), 50 points 10 mJy-1 Jy, flat spectra, no primary beam ([gemclean-benchmark.md](gemclean-benchmark.md)) | ESO 137-006, 512 channels, 989.6-1096.6 MHz, 823,500 rows, XX YY, 28 % flagged ([g7-defaults.md](g7-defaults.md)) |
| image | 2048² × 1.5″ | 4096² × 3″ |
| threshold | 100 µJy | 3 mJy |

- **GeMClean** `gemclean-sb-ed836ec.exe` (G8's source build of main `ed836ec`, sha256
  `9dad1c78…3ff`; no GeMClean code changed on main since, `git log ed836ec..c2fe7cc -- core/src`
  touches the flagger only), native Windows, its defaults (coarse gridding, G7).
- **WSClean 3.7** `4f395b2` in `rang-wsclean-native:3.7` (Docker in WSL), its defaults
  (`minres`, G7's WM arm).
- **MFImage** in `rang-obit:dc26694` (Docker in WSL), reading the converted file.

GeMClean and WSClean read the MS (`D:` natively and through 9p respectively; WSClean's
`-temp-dir` is on the WSL ext4 disk). MFImage reads its uvtab many times and writes its own
selected copy of the data (`out2File`) and scratch images; on `D:` through drvfs that made it I/O
bound (pilot `Niter 0` at 8 threads, before the freeze: 14,143 s wall, 7,982 s CPU; S1 904 s wall,
190 s CPU). Each MFImage run therefore copies the uvtab to the WSL ext4 disk
(`~/Build/tmp/20261111-v5-obit/<run>`), runs there, and copies its outputs back; the copies are
outside the timed command, the timed command is MFImage alone. On S1 `Niter 0` this gave 15.6 s
wall instead of 904 s, with bit-identical images (all 10 planes).

## 3. Settings, matched where they can be

Common to GeMClean and WSClean (S1 / pilot): `-size N N -scale C -weight briggs 0.5 -niter 1000000
-gain 0.1 -nmiter 1000 -abs-threshold T -data-column DATA -field 0 -channels-out 8 -join-channels
-fit-spectral-pol 2 -j J`; WSClean also `-gridder wgridder -pol I -mgain 0.8`, at `-j 1`
`-parallel-reordering 1` and `OMP_NUM_THREADS=1`. The 8 output channels give spectral indices
(G7's runs were single-channel). GeMClean uses its own major-cycle rule.

MFImage (full input in [`v5_run.py`](results/v5-obit-scripts/v5_run.py), `inp`):

| setting | MFImage | matches |
| --- | --- | --- |
| field | `FOV` = N·C/2 (0.4267°, 1.7067°), Obit's own facets on one tangent plane (`do3D F`), flattened (`doFull T`): 7 fly's-eye facets for S1, 215 for the pilot | the circle inscribed in the square field; Obit corrects w by faceting, GeMClean and WSClean by w-stacking (**not matched**) |
| cell | `xCells = yCells = C` | yes |
| weighting | `Robust 0.5`, `WtBox 0` | Briggs 0.5 on Obit's own uv grid (**not identical**: its grid follows the facet size) |
| frequency | `maxFBW` set so that MFImage makes 8 coarse planes of equal channel count. A bin is `maxFBW` × (lowest frequency) wide, breaks at the nearest channel (`ObitImageMF.c` 904-951). S1: 0.0195, 1.02 channels, one per channel. Pilot: 0.013521, 64.03 channels, 8 × 64 (0.0128 gave 9 planes, the last of 28 channels; section 8). Also `norder 1`, `doFit T`, `MFTaper -1` (no frequency-dependent taper), `doComRes F` | 8 joined channels, as WSClean's and GeMClean's `-channels-out 8`, spectral fit. MFImage fits a spectral index; WSClean and GeMClean fit a 2-term polynomial |
| target beam | `targBeam 1 1 0`. Any value > 0 skips `BeamOne`, an extra image of the first IF (49 min of the pilot `Niter 0` run). The target beam is read only when `MFTaper` > 0 (`ObitUVGridMF.c` 412-418). | S1 `Niter 0` images are bit-identical with and without it |
| CLEAN | `Niter 1000000`, `Gain 0.1`, `minFlux T`, `ccfLim 0.2` (= 1 − mgain), `autoWindow F`, `SDIGain 0`, `CCFilter 0 0`, `minPatch` and `maxPixel` at their defaults (100, 200000) | niter, gain, threshold, no mask; major-cycle depth as WSClean's `-mgain 0.8` |
| model | `Cmethod DFT` (MFImage's only wideband method) | GeMClean and WSClean degrid (**not matched**) |
| off | `maxPSCLoop 0`, `maxASCLoop 0`, `PeelFlux 1e20`, `autoCen 1e20`, `Catalog None`, `PBCor F`, `BLFact 1.0`, `nTaper 0`, `doCalib −1`, `doBand −1`, `flagVer −1` | no self-calibration, peeling, recentring, outliers, primary-beam correction or averaging |
| restoring beam | `Beam 0 0 0` (Obit fits its own) | each imager fits its own |
| threads | `nThreads` 16 and 1 | `-j 16`, `-j 1` |

TDF defaults left in force that act with these settings:
- `Reuse 10`: components above 10 σ are kept between cycles;
- `noNeg T`: negative summed components are excluded;
- `minPatch 100` and `maxPixel 200000`;
- `WtUV 0.01`, which has no effect without `UVRange`.

These are MFImage's normal behaviour and are not matched by the other two imagers. The rest act
only on features that are off here: self-calibration, outliers, peeling, polarisation and GPU.
There are 127 keys in all, listed in each run's `mfimage.inp`.

Not part of this comparison: MFImage's recommended MeerKAT settings (frequency taper, autoWindow,
self-calibration), multiscale, masks, polarisation.

## 4. Measures (frozen with the sources before any MFImage output existed)

[`select_sources.py`](results/v5-obit-scripts/select_sources.py) wrote
[`results/v5-obit-sources.json`](results/v5-obit-sources.json) from S1's truth and from G7's
WSClean pilot run (`g7-20261109-01/runs/WM-j16-r1`) only:

- **S1:** the 10 brightest truth points with no other source within 60″ (0.35-0.99 Jy).
- **pilot-512:** local maxima above 20 σ (σ = 1.4826 MAD of the inner residual) in the inner field,
  compact (restored peak over aperture flux 0.8-1.25) and isolated (no candidate above 10 % of its
  peak within 6 BMAJ): 6 of 58 candidates pass (20-167 mJy), so the pilot has 6, not 10.
- **Noise regions:** S1, the inner field (central 2N/3) farther than 72 px (10 beams) from every
  truth source (1.20 M px); pilot, the inner field outside the ≥ 5 σ pixels of that WSClean image
  dilated by 5 BMAJ (7.14 M px). Masks on the WSClean grids, placed by world coordinates.

All positions are in world coordinates; each image's own WCS places them. Per imager, from its
restored images:

1. **Flux (aperture):** S = Σ over a circle of radius 2 BMAJ of the restored image / beam area
   (π BMAJ BMIN / 4 ln 2, the image's own header beam), in each of the 8 sub-band images.
2. **Spectral index:** least-squares fit of ln S against ln ν over the 8 sub-bands (S > 0 only,
   equal weights), giving α and S(ν₀) at ν₀ = 1400 MHz (S1) and 1043 MHz (pilot). Reported too:
   MFImage's own α plane and WSClean's and GeMClean's fitted terms at the source peak (not used for
   the tolerances).
3. **rms:** 1.4826 MAD and the standard deviation over the noise region, on the MFS image
   (GeMClean, WSClean `-MFS-image`, MFImage plane 1), and the median over the 8 sub-band images.
4. **Restoring beam:** BMAJ, BMIN, BPA of the MFS image header (MFImage: its CLEAN beam).
5. **Time and memory:** wall time from process start to exit; GeMClean user + kernel time and peak
   working set (`GetProcessTimes`, `GetProcessMemoryInfo`), WSClean and MFImage GNU `time -v` in the
   container (wall, user, system, maximum RSS); CPU/wall; phase times from the logs. The conversion
   to Obit's format is timed apart.

## 5. Timing method

As G7 (section 5 there): one host (16 threads, Windows 11, WSL 2), every run under
`tools/heavy_lock.py`, a load probe before and after; a run is spoiled if a process other than the
probe's and the VM host's is above half a core before it; the driver waits up to 10 minutes for a
clean probe. Order: S1 at `-j 16`, two repeats, imagers interleaved (G, W, O; reversed on repeat 2),
then S1 at `-j 1` once each; then the pilot likewise (`p16`, `p1`). **Contingency (written now):**
if MFImage's first pilot run at `-j 16` takes more than 4 h or hits the cap, its second `-j 16`
repeat and its `-j 1` run are not made and are reported as not measured. Any MFImage run is
stopped at 8 h (`timeout`, rc 124) and reported as not finished, with its log's last phase and
the `Niter 0` figures of section 8. The driver applies both rules
([`v5_run.py`](results/v5-obit-scripts/v5_run.py), `plan`). For scale, the pilot's MFImage
`Niter 0` at 8 threads (shared slots, staged) took 1,340 s; CLEAN with the DFT model on 0.6 G
visibilities is the unknown part. Different OS
layers (GeMClean native, the others in a Linux VM through 9p) are mixed in the times, as in G7; no
same-OS figure is made here.

## 6. Tolerances (frozen)

These classify agreement; they are not gates on any code. "Pair" is MFImage against WSClean,
MFImage against GeMClean, and GeMClean against WSClean (the last as the reference scale: G3 found
median |ΔS/S| 0.2-0.4 % and |Δα| 0.011-0.017 between them).

| measure | agree if | also reported |
| --- | --- | --- |
| flux S(ν₀), pair | median \|ΔS/S\| ≤ 1 % and largest ≤ 3 % | per source |
| flux, S1 against truth | median \|S/S_true − 1\| ≤ 1 % | largest |
| α, pair | S1: median \|Δα\| ≤ 0.03, largest ≤ 0.1; pilot: \|Δα\| ≤ 0.1 for sources ≥ 50 mJy (3 sources; fainter ones reported only: their sub-band SNR is about 7) | MFImage's α plane |
| α, S1 against truth (0) | median \|α\| ≤ 0.03 | largest |
| rms (MAD), pair | ratio within 0.9-1.1 | standard deviation, sub-band median |
| restoring beam, against WSClean | BMAJ and BMIN within 5 %, BPA within 5° | |
| time, memory | reported as ratios, no tolerance | phases |

An outcome is reported whichever way it falls; a disagreement is described, not explained away,
and causes are labelled as established or not.

## 7. Where things go

Outputs `D:\rang\outputs\v5-20261111-01` (`uv/` converted data and conversion logs, `select/`,
`runs/<arm>-<ds>-j<j>-r<rep>/` with command, log, `time.txt` or Windows counters, load probes,
`timing.json`, `runs.tsv`). Scripts in [`results/v5-obit-scripts/`](results/v5-obit-scripts/);
compact archive `results/v5-obit.json`; timings in [tool-timings.md](tool-timings.md). Status
`C:\Users\gijsm\Github\rang\outputs\status\v5-obit.md`.

## 8. Freeze record

Plumbing runs before the freeze. All are untimed, in shared lock slots, with outputs under `uv/`
and `runs/*-niter0*`.

**Conversion**, timed apart from imaging:

| | S1 | pilot |
| --- | --- | --- |
| wall | 3 min 24 s | 1 h 48 min |
| peak RSS | 142 MB | 288 MB |
| uvtab | 392 MB | 10.1 GB |

**Check (a): passes on both.**

| | S1 | pilot |
| --- | --- | --- |
| rows, MS = uvtab | 1,814,400 | 823,500 |
| unflagged XX and YY, equal on both sides | 14,515,200 each | 302,978,293 each |

The relative differences of the weight, real and imaginary sums are at most 3e-14 for both
(limit 1e-6).

**Check (b): the written criterion fails; the cause is the estimator.**
- *MFImage dirty image of S1* (flux-weighted 5 × 5 centroid): offsets from the truth have median
  0.244 px and largest 0.500 px, and 3 of 10 sources are over 0.3 px.
- *WSClean dirty image of the same MS* (`W-S1-j8-r1-niter0`): median 0.237 px, largest 0.488 px.
- *MFImage minus WSClean*, per source: centroid median 0.008 px, largest 0.012 px; peaks within
  0.43 %.

So the conversion places the sources as WSClean does from the MS: no mirror, no shift. The 0.3 px
limit was too tight for a 5 × 5 centroid on a 1.5″ grid. This deviation from the written check is
recorded, not repaired by changing the limit.

**Check (c): passes.**

| | S1 | pilot |
| --- | --- | --- |
| cube | 2048² × 10 planes | 4096² × 10 planes |
| `NSPEC` | 8 | 8 |
| `NTERM` | 2 | 2 |
| sub-bands | the 8 channel frequencies | 8 × 13.375 MHz, 996.33-1089.96 MHz (`maxFBW` 0.013521) |

The first pilot run with `maxFBW` 0.0128 gave `NSPEC` 9, the last plane at 1093.82 MHz.

**MFImage `Niter 0`, 8 threads, untimed**

| run | layout | wall | CPU | peak RSS | facets |
| --- | --- | --- | --- | --- | --- |
| S1 | `D:` drvfs, BeamOne on | 904 s | 190 s | | 7 |
| S1 | ext4 staged, BeamOne off | 15.6 s | 39 s | 1.13 GB | 7 |
| pilot | `D:` drvfs, BeamOne on | 14,143 s | 7,982 s | 4.95 GB | 215 |
| pilot | ext4 staged, BeamOne off | 1,340 s | 7,167 s | 4.46 GB | 215 |

The two S1 images are bit-identical.

Phases of the first pilot run, from its log:

| phase | duration |
| --- | --- |
| scratch copy | 14 min |
| BeamOne | 49 min |
| data copy and facet set-up to weighting | 1 h 31 min |
| imaging | 29 min |
| flatten | 2 min |
| pixel spectra, single-threaded | 44 min |

In the staged run the pixel-spectrum fit took 36 s.

**Input bytes.** The staged pilot copy's sha256 changed during the run, at the same size, while
the S1 copy did not change. The `D:` copies have not been opened by MFImage since staging began.

Frozen at commit `426c431` (protocol sections 1-6 and this record).

## 9. After the freeze

**Changes to how the timing runs are scheduled** (2026-11-12, at the coordinator's request, to
keep the host busy and E2/E3 first):

- *One hold per plan.* G-S1-j16-r1 and W-S1-j16-r1 ran with one exclusive ticket each. All later
  timed runs run inside one exclusive hold per plan (`V5_PLAN_HELD=1`), and the lock status is
  logged before each run in `plan-<name>.log`.
- *Plans regrouped.* The S1 `-j1` runs moved from `s1` to `p1`, which waits for E2's and E3's
  timed runs.
- *s1 deferred (2026-11-12).* The queued `s1` hold was withdrawn on the coordinator's word: it
  sat first in the lock queue behind a shared E2 job, blocking seven shared jobs. `s1`, `p16`
  and `p1` all wait for the coordinator's go after E2's and E3's timed passes.

Neither change touches the measures, the settings or the tolerances.

**MFImage CLEAN crash, fixed (Obit bug).** The first timed CLEAN run, `O-S1-j16-r1` on
`rang-obit:dc26694`, died with SIGSEGV (rc 139) after 14.8 s, right after "SkyModel with 30
components". Under gdb (`debug-gdb/gdb-clean.txt`, the same `.inp`, ext4 staged) the same point
aborts instead: `g_malloc0` is asked for 18446744071959779253 bytes from `ObitInfoListAlwaysPut
("Stokes")` in `MFMakeResiduals`.

The cause is in `src/ObitDConCleanVisMF.c`, lines 1088 and 1115:
`dim[1] = dim[2] = dim[3] = dim[5];` reads past the end of `gint32 dim[MAXINFOELEMDIM]`
(`MAXINFOELEMDIM` is 5, `ObitInfoElem.h:46`), so the element count is stack garbage. That
code runs only when residuals are made, which is why the `Niter 0` runs never reached it.

The fix is in [`build.sh`](../tools/oracles/obit/build.sh): the trailing dimensions are set to 1, as
the array's initialiser `{4,1,1,1,1}` intends, with a count check before and after. The patched
image is `rang-obit:dc26694-p1`: MFImage 11,917,144 bytes, 453 warnings. The crashed run is kept as
`runs/O-S1-j16-r1-crash-dc26694`; the timed run is repeated on the patched image.

Patch note for the Obit maintainers (W. D. Cotton), not posted. File `ObitSystem/Obit/src/ObitDConCleanVisMF.c`
at commit `dc2669429fdb5bfde2910f7f55e46e55df3ee204`, function `MFMakeResiduals`, lines 1088
and 1115, each `dim[0] = 4; dim[1] = dim[2] = dim[3] = dim[5];`, where `dim` is
`gint32 dim[MAXINFOELEMDIM]` and `MAXINFOELEMDIM` is 5, so `dim[5]` is read past the end;
patched to `dim[1] = dim[2] = dim[3] = dim[4] = 1;`. Issue text:

> MFImage (dc26694) segfaults or aborts at the first residual of any CLEAN. In `MFMakeResiduals`,
> `src/ObitDConCleanVisMF.c` lines 1088 and 1115, `dim[1] = dim[2] = dim[3] = dim[5]` reads past
> `dim[MAXINFOELEMDIM]` (= 5); `g_malloc0` then gets a garbage size (gdb: 18446744071959779253
> bytes) via `ObitInfoListAlwaysPut(..., "Stokes", ...)`. `dim[4]` (or 1) was presumably meant.
> Ubuntu 24.04, GCC 13, -O3 -march=native.

**Untimed S1 CLEAN, patched image** (`O-S1-j8-r1-clean`, 8 threads, shared slots; not a timing
run): rc 0, 1,222 s wall, 8,173 s CPU, 1.13 GB RSS, 236,158 iterations. Against the frozen
tolerances of section 6:

| measure | MFImage | reference | tolerance | verdict |
| --- | --- | --- | --- | --- |
| flux against truth, \|S/S_true − 1\| | median 0.0001, largest 0.0002 | | ≤ 1 % | agrees |
| flux, pair \|ΔS/S\| | median 0.0001, largest 0.0003 (both against WSClean and against GeMClean) | | median ≤ 1 %, largest ≤ 3 % | agrees |
| α, pair \|Δα\| | against WSClean median 0.0029, largest 0.0071; against GeMClean 0.0030, 0.0077 | | median ≤ 0.03, largest ≤ 0.1 | agrees |
| α against truth (0) | median \|α\| 0.0039, largest 0.0068; α plane largest 0.006 | | median ≤ 0.03 | agrees |
| restoring beam | 14.28″ × 12.77″, −43.5° | WSClean 13.88″ × 8.35″, −29.8° (150.2°) | BMAJ, BMIN within 5 %, BPA within 5° | **does not agree**: BMAJ +2.9 %, BMIN +52.9 %, BPA 13.7° |
| rms (MAD), MFS | 43.6 µJy | WSClean 24.9, GeMClean 24.8 µJy | ratio 0.9-1.1 | **does not agree**: ratio 1.75 (standard deviation 46.1 against 24.9 µJy) |

GeMClean against WSClean on the same S1 runs (`-j 16`), the reference scale:

| measure | result |
| --- | --- |
| \|ΔS/S\| | median 1.6e-5, largest 4.5e-5 |
| \|Δα\| | median 0.0002, largest 0.0008 |
| beam | 13.88″ × 8.35″ for both |
| rms | 24.8 µJy and 24.9 µJy |

**Beam and rms: settings checked against section 3** (2026-11-12, at the coordinator's request,
after the result above). The two measured fails are kept as measured. Section 3 matches what
was run (`Robust 0.5`, `WtBox 0`, `UVTaper 0`, `MFTaper −1`), and its "not identical: its grid
follows the facet size" names the one known difference. Without `nuGrid`/`nvGrid`, Obit sizes
its weighting grid from `nx`, the facet (`ObitUVWeight.c` 451-476). `MFImage.c` accepts both keys
(line 1578), although the TDF does not list them.

Untimed `Niter 0` S1 runs (8 threads, shared slots): `niter0beamdef` with the frozen settings,
`niter0beam` with the weighting grid as large as the image, as WSClean's. MFImage's beam image
(`saveBeam T`) was fitted with the PSFs of WSClean and GeMClean by one estimator,
[`psf_halfpower.py`](results/v5-obit-scripts/psf_halfpower.py): a least-squares Gaussian with
peak 1 over the connected pixels ≥ 35 % of the peak.

| PSF | header (imager's own fit) | one estimator for all |
| --- | --- | --- |
| WSClean (`W-S1-j16-r1`) | 13.88″ × 8.34″, −29.8° | 10.18″ × 8.03″, −11.8° |
| GeMClean (`G-S1-j16-r1`) | 13.88″ × 8.35″, −29.8° | 10.18″ × 8.03″, −11.8° |
| MFImage, frozen weighting grid (facet) | 14.28″ × 12.77″, −43.5° | 10.85″ × 8.45″, −13.8° (+6.6 %, +5.2 %) |
| MFImage, weighting grid = N (`nuGrid` 2048) | 13.75″ × 12.46″, −30.8° | 10.91″ × 8.49″, −13.9° (+7.2 %, +5.7 %) |

The PSFs differ by 5-7 % and 2°. The weighting grid moves MFImage's PSF by under 1 %.

The 53 % BMIN difference of the restoring beams comes from Obit's own beam fitter, which is fitted
to a different part of the main lobe. The PSF is not the cause (established on S1). No deviation
is made and `nuGrid` stays unset: the setting is as the protocol intended, and setting it would
not change the PSF materially.

The rms ratio of 1.75 is not a restoring-beam effect. The noise of a restored image is the
residual's, and the expected Briggs 0.5 noise on S1 is 23.2 µJy
([gemclean-benchmark.md](gemclean-benchmark.md)). Obit reports its weighting raising the natural
noise (19.8 µJy) by 1.12, about 22 µJy. MFImage's final facet residuals peak at 0.69-1.17 mJy.
WSClean's MFS residual peaks at 0.167 mJy, with a MAD of 24.7 µJy, against a threshold of 0.1 mJy.

MFImage's CLEAN therefore stopped with residual flux left: 236,158 iterations of the 1,000,000
allowed, and peaks 7-12 times the threshold. Its log (`prtLv 1`) does not say why. Not
established: which stopping rule ended it. Candidates are `minPatch`, `maxPixel`, the major-cycle
rule with `ccfLim 0.2`, and the TDF defaults of section 3 (`Reuse`, `noNeg`).

## 10. Resume state (2026-11-13, stopped on the owner's order)

- Done and committed at 5b1e3f3:
  - Obit build, patched as `rang-obit:dc26694-p1`;
  - checks (a) to (c);
  - the untimed S1 CLEAN run at -j8 (section 9) and its beam and rms analysis;
  - the timed runs G-S1-j16-r1 and W-S1-j16-r1.
  The outputs are in `D:\rang\outputs\v5-20261111-01\runs`.
- Pending, in this order and each as one exclusive hold, after E2's and E3's timed passes:
  1. `s1`: the O-S1-j16-r1 run and the r2 repeats of G, W and O;
  2. `p16`;
  3. `p1`: S1 and the pilot at -j1, with the 4 h drop rule.
  Command, from `research/results/v5-obit-scripts`:
  `V5_PLAN_HELD=1 python tools/heavy_lock.py run -- python v5_run.py plan NAME`.
- After the timed runs:
  - score each run with `v5_measure.py`;
  - add the ratios to section 9;
  - add rows to `research/tool-timings.md`;
  - write `research/results/v5-obit.json`;
  - remove `~/Build/tmp/20261111-v5-wsctmp` and `~/Build/tmp/20261111-v5-obit`.
- No heavy_lock ticket is queued.

## 11. Post hoc, 2026-12-06: the timed runs on nash

Everything in this section is **post hoc, dated 2026-12-06**, written before any timed or CLEAN
run of this section. Sections 1-6 (settings, measures, tolerances, the 4 h and 8 h rules) stand
unchanged; section 9's fails are kept as measured. The work moved to branch `v5-obit` (from
`main` 0333a671); the V5 files were brought over unchanged from `c8adbbc`, except that
`MFImage.TDF` (Obit's own GPL-2.0+ file) is no longer in the repository: the driver reads it
from the built image, and its sha256 is logged.

**Why the departures.** The owner approved finishing V5 on 2026-12-06. On glacier the inputs of
sections 7-10 are gone (`D:\rang\outputs\v5-20261111-01`, S1's MS, G7's pilot run and the
`select/` masks were cleaned to free `D:`), glacier's GPU and timing windows belong to F8, and an
exclusive hold on nash would wait for S band (#18) and #65, which run for days.

| what | frozen | post hoc (2026-12-06) |
| --- | --- | --- |
| host | glacier, 16 threads, Windows 11 + WSL 2 | nash, 36 cores (Xeon E5-2695 v4), 503 GB, Linux; every job `nice -n 19 ionice -c3` |
| lock | one exclusive hold per plan, load probe spoils a run | **shared** slots (`--slots j`, honest memory), one ticket per run; load average, lock status and `top` logged before and after each run, no spoil rule (it cannot hold on a shared host). Times are therefore upper bounds under foreign load and are reported with their spread over repeats |
| repeats | S1 and pilot `-j16` twice, `-j1` once | S1 `-j16` **three** times (G W O, O W G, G W O); the pilot and `-j1` as frozen, with the 4 h contingency and the 8 h cap |
| GeMClean | `gemclean-sb-ed836ec.exe`, native Windows | `gemclean` built from this branch (main 0333a671; `.cargo/config.toml`'s x86-64-v3, `cargo build --release --locked`), Linux, under GNU `time -v` like the others. Since `ed836ec`: Fourier resync is the multiscale default (2026-12-03) and the f32 multiscale minor loop the default (2026-12-06, `-multiscale-double` for f64); **neither applies here**, since the frozen settings have no `-multiscale` |
| WSClean | `rang-wsclean-native:3.7` (`4f395b2`), Docker in WSL | the same recipe built on nash 2026-11-18 (`PORTABLE=OFF`), run under Apptainer |
| MFImage | `rang-obit:dc26694-p1`, Docker in WSL, ext4 staging | the same Dockerfile and patch rebuilt on nash (`-march=native`) with rootless podman, run under Apptainer; each run still works on its own copy of the uvtab (MFImage opens it read-write), copied outside the timed command. All three imagers now share one OS and file system, so the times are same-OS figures, which section 5 did not have |
| S1 | `D:\rang\outputs\20261102-gemclean\bench\data\s1.ms` | regenerated with `examples/gemclean_bench_simulate.py --sky S1` (seeds unchanged); its DATA file must hash to `e40c8801b5cf85c1…` (gemclean-benchmark.md section 2) |
| pilot | `D:\rang\outputs\20261103-gemclean-heldout\real\cal.ms` | the same directory copied to nash (tar over ssh); check (a) must again give 823,500 rows and 302,978,293 unflagged values |
| noise masks | `select/` from G7's WM-j16 run and S1's truth | remade by the frozen `select_sources.py` (unchanged) from G7's WM command rerun on nash and S1's regenerated catalogue; the frozen `v5-obit-sources.json` is kept, and the remade sources and mask pixel counts are compared with it (S1 1,203,665 px; pilot 6 sources, 7,138,477 px) |
| outputs | `D:\rang\outputs\v5-20261111-01` | nash `~/rang-data/outputs/20261206-v5-obit`; driver [`nash/v5_nash.py`](results/v5-obit-scripts/nash/v5_nash.py), which imports the frozen `inp`, `common`, `DS` and plans from `v5_run.py` |

### 11.1 Inputs and checks re-established (measured, 2026-12-07)

| check | result |
| --- | --- |
| S1 regenerated | sky (50 points, the 10 frozen sources at 0.0″), noise file `20d7a0ed…` and every main-table file equal the frozen hashes except the DATA file (`0a2ebe53…` against `e40c8801…`): the DFT differs in the last bits on this host; the simulator's DFT check is 8.7e-14 as before |
| pilot `cal.ms` copied | 65 files, 10,354,016,545 bytes, sha256 of all 8 main-table files equal glacier's |
| conversion | S1 316 s, pilot 560 s (1 h 48 min on glacier) |
| check (a) | passes on both: S1 1,814,400 rows, 14,515,200 unflagged XX and YY; pilot 823,500 rows, 302,978,293; sums equal to ≤ 2.4e-15 |
| check (b), S1 dirty | MFImage centroid offsets median 0.244 px, largest 0.500 px: the frozen figures again |
| check (c) | 10 planes, `NSPEC` 8, `NTERM` 2, the 8 S1 channel frequencies; pilot sub-bands 996.33-1089.96 MHz |
| masks remade | S1: the same 10 sources, 1,203,665 px (frozen 1,203,665); pilot: G7's WM run redone (5 min 8 s), the same 6 sources at 0.0″, 7,138,939 px (frozen 7,138,477, +0.006 %) |

The frozen `v5-obit-sources.json` was used for every measure; the remade masks for the noise.

### 11.2 Runs

All 22 timed runs ended with rc 0 (`runs.tsv` in the archive). MFImage's first pilot run at
`-j16` took 18,180 s, over section 5's 4 h, so `O-P-j16-r2` and `O-P-j1` were **not made**, by
the frozen contingency; the 8 h cap was not reached. Builds: GeMClean `a8e0c630` (this branch,
`gemclean` sha256 `9d44b0d1…`), WSClean 3.7 `4f395b28`, Obit `dc26694` with the dim[5] patch
(MFImage sha256 `9c26a4ca…`, 456 warnings, `MFImage.TDF` `e039c91d…`).

### 11.3 Section 6 verdicts (frozen tolerances, measured on the r1 runs at `-j16`)

**S1** (as the untimed run of section 9, now at `-j16` on nash):

| measure | MFImage–WSClean | MFImage–GeMClean | GeMClean–WSClean | tolerance | verdict |
| --- | --- | --- | --- | --- | --- |
| flux \|ΔS/S\| median, largest | 0.011 %, 0.029 % | 0.009 %, 0.026 % | 0.001 %, 0.004 % | 1 %, 3 % | agree (all pairs) |
| α \|Δα\| median, largest | 0.0034, 0.0067 | 0.0032, 0.0073 | 0.0003, 0.0010 | 0.03, 0.1 | agree (all pairs) |
| rms MAD ratio (std, sub-band median) | 1.743 (1.84, 1.96) | 1.748 (1.84, 1.97) | 0.997 (0.997, 0.997) | 0.9-1.1 | **MFImage does not agree**; GeMClean–WSClean agree |

| against truth | MFImage | WSClean | GeMClean | tolerance | verdict |
| --- | --- | --- | --- | --- | --- |
| \|S/S_true − 1\| median (largest) | 0.006 % (0.021 %) | 0.008 % (0.016 %) | 0.007 % (0.016 %) | 1 % | agree |
| \|α\| median (largest) | 0.0039 (0.0076) | 0.0014 (0.0027) | 0.0018 (0.0033) | 0.03 | agree |

| restoring beam | BMAJ × BMIN, BPA | against WSClean | verdict |
| --- | --- | --- | --- |
| WSClean | 13.88″ × 8.34″, 150.2° | | |
| GeMClean | 13.88″ × 8.34″, −29.8° | 0.0 %, 0.0 %, 0.0° | agrees |
| MFImage | 14.28″ × 12.77″, −43.5° | +2.9 %, **+53.0 %**, **13.7°** | **does not agree** |

The S1 result of section 9 repeats on another host and build: flux and α agree to 0.03 % and
0.007, the rms (1.74×) and the restoring beam (BMIN +53 %) do not. The one-estimator PSF fit gives
WSClean and GeMClean 10.18″ × 8.03″, −11.8°, as in section 9.

**Pilot** (ESO 137-006, 512 channels):

| measure | MFImage–WSClean | MFImage–GeMClean | GeMClean–WSClean | tolerance | verdict |
| --- | --- | --- | --- | --- | --- |
| flux \|ΔS/S\| median, largest | **18.6 %, 46.9 %** | **19.0 %, 46.6 %** | 0.18 %, 0.51 % | 1 %, 3 % | **MFImage does not agree**; GeMClean–WSClean agree |
| \|Δα\|, the 3 sources ≥ 50 mJy | **4.85, 1.85, 7.08** | **4.81, 1.89, 6.99** | 0.045, 0.035, 0.085 | ≤ 0.1 each | **MFImage does not agree**; GeMClean–WSClean agree |
| \|Δα\| all 6, median (largest), reported only | 5.32 (11.7) | 5.29 (11.6) | 0.065 (0.094) | – | – |
| rms MAD ratio (std, sub-band median) | **0.600** (0.862, 1.695) | **0.601** (0.864, 1.700) | 0.998 (0.997, 0.997) | 0.9-1.1 | **MFImage does not agree**; GeMClean–WSClean agree |

| restoring beam | BMAJ × BMIN, BPA | against WSClean | verdict |
| --- | --- | --- | --- |
| WSClean | 16.86″ × 9.62″, 128.6° | | |
| GeMClean | 16.86″ × 9.62″, −51.4° | 0.0 %, 0.0 %, 0.0° | agrees |
| MFImage | 20.03″ × 10.74″, −56.0° | **+18.8 %**, **+11.6 %**, 4.6° | **does not agree** |

On the pilot every MFImage measure is outside its tolerance. What is seen, not explained: the
pilot's sub-band images are noisy for all three imagers (sub-band MAD 0.37-3.5 mJy for WSClean,
0.68-6.2 mJy for MFImage, with the bands at 996-1010 and 1063-1077 MHz the worst), so per-band
aperture fluxes and the fitted α scatter; even WSClean's own α for the six sources ranges from
−17 to +10. GeMClean and WSClean scatter together (|Δα| ≤ 0.094), MFImage differently. MFImage's
MFS image has the lower MAD (0.54 against 0.90 mJy) but a std of 0.92 against 1.06 mJy, a 19 %
larger beam, and MFS aperture fluxes 3-82 % off WSClean's (four of six by more than 25 %); its own α plane reads −0.2 to −4.9 at
the six sources. Its CLEAN ended normally (log: "MFImage Ends", last major cycle 1 component), so
unlike S1 it is not a stop with flux left. Not established: whether this is MFImage's
facet-based weighting and CLEAN on 215 facets, its per-band restoration, its spectral-index-only
model (`norder 1`) against heavily flagged bands, or the Obit conversion of a 28 %-flagged MS
(check (a) only proves the data and weights are carried over exactly).

### 11.4 Time and memory (nash, shared slots, nice 19; not exclusive)

Load average (1 min) before the timed runs ranged 5.9-29.7 on 36 cores. Wall, median over the
repeats (range), CPU (user + system, median), peak RSS:

| run | GeMClean | WSClean | MFImage |
| --- | --- | --- | --- |
| S1 `-j16` (3 repeats) | 158 s (157-162), CPU 1,254 s, 3.96 GB | 224 s (221-250), CPU 693 s, 0.59 GB | 1,571 s (1,444-1,634), CPU 17,705 s, 1.11 GB |
| S1 `-j1` | 917 s, 3.88 GB | 467 s, 0.57 GB | 15,115 s, 1.09 GB |
| pilot `-j16` (2 repeats; MFImage 1) | 823 s (798-848), CPU 8,838 s, 18.5 GB | 1,032 s (980-1,083), CPU 4,004 s, 2.20 GB | 18,180 s, CPU 223,416 s, 4.26 GB |
| pilot `-j1` | 8,111 s, 18.2 GB | 3,294 s, 2.18 GB | not made (section 5 contingency) |

Ratios (wall; CPU; memory): MFImage against WSClean S1 `-j16` 7.0×; 25.6×; 1.9×, pilot `-j16`
17.6×; 55.8×; 1.9×, S1 `-j1` 32×; MFImage against GeMClean S1 `-j16` 9.9×, pilot `-j16` 22×,
S1 `-j1` 16.5×. GeMClean against WSClean: wall 0.70× (S1 `-j16`) and 0.80× (pilot `-j16`), but
2.0× (S1 `-j1`) and 2.5× (pilot `-j1`); CPU 1.8× and 2.2× at `-j16`; memory 6.7× and 8.4×.
These are shared-host figures, upper bounds under foreign load, and on one OS for all three.

### 11.5 Outcome

- **S1 (simulated, flat spectra, no beam):** MFImage agrees with the truth and with both imagers
  on flux (≤ 0.03 %) and α (≤ 0.008); it does not agree on rms (1.74×, residual flux left at the
  stop, section 9) or the restoring beam (BMIN +53 %, its own beam fitter). Reproduced on a
  second host and build.
- **Pilot (real, ESO 137-006 cut):** MFImage disagrees with WSClean and GeMClean on every frozen
  measure (flux 19 % median, α 1.9-7.1 for the 50 mJy sources, rms 0.60×, beam +19 %). Cause not
  established.
- **GeMClean against WSClean:** agrees on every measure on both data sets (flux ≤ 0.51 %, α ≤
  0.094, rms 0.997-0.998, beams equal), as G3 and G7 found.
- **Use as an oracle:** with these settings MFImage is a valid second oracle for compact-source
  flux and spectral index on clean simulated data only; on the real pilot it is not, until its
  disagreement is understood. It is 7-32× slower than WSClean and 10-22× slower than GeMClean
  here. No claim about GeMClean follows from MFImage beyond S1's flux and α.
- **Not measured:** MFImage's second pilot `-j16` repeat and its pilot `-j1` run (contingency);
  exclusive-host times; MFImage's recommended MeerKAT settings (out of scope, section 3).
- Archive: [`results/v5-obit/`](results/v5-obit/) (`v5-obit.json` verdicts and ratios,
  `measures/`, `timing/`, `checks/`; 371 kB). Run root on nash
  `~/rang-data/outputs/20261206-v5-obit` (inputs and images removed after scoring; the archive keeps the measures, timings and checks).
- **Step 4 of the brief (full ESO 137-006 showcase field, post hoc):** not run; MFImage took 5 h on the 512-channel pilot cut and disagrees there, so a full-field arm would first need the pilot disagreement understood.

## 12. Post hoc, 2026-12-08: why MFImage disagrees on the pilot (diagnostic)

Everything in this section is **post hoc and diagnostic**, dated 2026-12-08. It explains the
section 11 disagreements; it does not change sections 1-11, their verdicts or their tolerances,
and it makes no claim about rang's or GeMClean's quality. Brief: the owner (2026-12-08) thought
MFImage uses different algorithms and asked for the source to be read. Obit is GPL-2.0+ and an
oracle only: it was read at commit `dc26694` (the V5 build) in a scratch clone, and is described
below by file and line in our own words; no Obit code is in this repository.

### 12.1 What MFImage does, from the source (`ObitSystem/Obit`, `dc26694`)

| point | MFImage (file:line) | WSClean / GeMClean in V5 |
| --- | --- | --- |
| sub-bands | `maxFBW` bins of whole channels (`src/ObitImageMF.c` 904-951); each bin is gridded, weighted and imaged as its own plane with its own dirty beam (`src/ObitUVGridMF.c` 900-950, 1290-1330) | 8 output channels, likewise one image and PSF each |
| combining for CLEAN | the residual planes are averaged with weights **1/rms** of each whole plane (a histogram rms, `src/ObitFArray.c` 1018ff), plus, inside CLEAN, a term from each plane's most discrepant >5σ pixels convolved with the dirty beam (`src/ObitImageMF.c` 1236-1385; called with the extrema term from `src/ObitDConCleanVisMF.c` 1501). The combined dirty beam is formed by the same rule (`src/ObitUVGridMF.c` 947-948, 1318-1319) | peak search on the channel images summed with their visibility weights |
| CLEAN component spectrum | the peak is found on the combined residual; the component's value in each sub-band is the loop gain times **that sub-band's own residual at the peak** (`src/ObitDConCleanPxListMF.c` 2315-2400, written to the CC table at 1040-1050). No spectral constraint during the minor cycle | `-fit-spectral-pol 2`: each component's channel values are replaced by a 2-term polynomial fit |
| model and major cycle | DFT only (`Cmethod DFT`) with the full l, m, n and w phase; in each channel a component has its sub-band's tabulated flux times (ν/ν_sub)^α_c, where α_c is a power-law fit to that component's sub-band values, set to 0 when \|α_c\| > 2 (`src/ObitSkyModelMF.c` 1445-1455, 1496-1498, 2104-2165) | degridding (w-gridder / GeMClean's gridder) of the model images |
| restoring | **one** restoring beam, the image header's, for the combined plane and every sub-band plane (`src/ObitDConCleanVisMF.c` 523-628, `ConvlCC` 1704-1740); with `doComRes F` the sub-band residuals keep their own resolution | WSClean and GeMClean restore each channel image with that channel's fitted PSF (V5's pilot: 20.25″ × 11.28″ at 996 MHz to 14.54″ × 8.85″ at 1050 MHz) |
| restoring beam fit | a Gaussian with peak fixed at 1 and centre fixed on the peak, least squares over **every pixel of a 51 × 51 pixel box** (half-width 25 px, sidelobes included) of plane 1 of the beam, i.e. the 1/rms-combined beam (`src/ObitImageUtil.c` 5750-5903); facet 1's fit is used for all facets (`src/ObitImageUtil.c` 817-835). The log's "plane 2" is the loop counter after its increment, the fitted plane is 1 | a fit to the main lobe of the MFS PSF |
| plane 1 of the output (`doFit T`) | after restoring, a per-pixel fit of the sub-band planes with weights 1/σ_k² (σ_k the rms of each restored sub-band plane); where any sub-band value of the pixel is negative, or the mean SNR is ≤ 1, plane 1 is the **1/σ²-weighted mean** of the sub-bands, not a fit (`src/ObitImageMF.c` 1410-1648, 2559-2669; `src/ObitSpectrumFit.c` 2044-2240) | the MFS image: channels combined with their visibility weights |
| weighting | one Briggs weighting for all channels (one `Robust`), on a uv grid whose size is `nuGrid`, else the **facet's** `nx` (`src/ObitUVWeight.c` 451-476; `nx` is the mosaic's facet size, `src/ObitImageMosaic.c` 1261). Facet size = twice the undistorted radius + 20 px, made FFT-friendly (`src/ObitImageMosaicMF.c` 870-905); the pilot log gives a 171.65-cell radius, so the weighting grid is ~10× coarser than the 4096² image's | Briggs 0.5 on the full image's uv grid |
| wide field | 215 flat facets on one tangent plane, each with the linear w correction u − (l/n)w, v − (m/n)w (`src/ObitUVDesc.c` 1022-1085); the facets cover only the circle of radius `FOV` = 1.7067° (`src/ObitImageMosaicMF.c` 890-905) | w-stacking over the whole 4096² square (corners to 2.41°) |
| averaging | baseline-dependent time averaging only when `BLFact` > 1.00 (`tasks/MFImage.c` 3010-3045); V5's `BLFact 1.0` means **none** | none |
| primary beam | none with `PBCor F` (`antSize` forced to 0, `tasks/MFImage.c` 973-984; the fit's beam correction is off) | none (apparent sky) |
| stopping | each major cycle loads the ≤ `maxPixel` (200,000) brightest combined pixels and stops its minor cycle at that level (`src/ObitDConCleanPxListMF.c` 960-1095, `src/ObitDConCleanVis.c` 2986-3061); CLEAN ends when a minor cycle reaches `minFlux` on the combined residual and every facet's recorded peak is below it (`src/ObitDConCleanVis.c` 811-830) | `-abs-threshold` on the summed image, `-mgain 0.8` |
| `Reuse`, `noNeg` | act only in self-calibration (`tasks/MFImage.c` 2119-2135, 2339-2407); CLEAN's sky model has `noNeg` off (`src/ObitSkyModel.c` 5024). **Section 3's list of TDF defaults that act was wrong on these two**; they did nothing in V5 | – |

### 12.2 Runs and inputs (nash, shared slots, nice 19 / ionice -c3, one lock ticket each)

Run root `~/rang-data/outputs/20261208-mfimage-diag` (own copies of every input); driver
[`diag.py`](results/mfimage-diag-scripts/diag.py), which reuses V5's nash layer and frozen
MFImage input and overrides one key per arm. Obit image rebuilt from the same Dockerfile and
patch: MFImage sha256 `9c26a4ca…`, `MFImage.TDF` `e039c91d…`, both equal to V5's. The pilot
`cal.ms` copied from glacier (the 8 main-table sha256 equal V5's record), converted again
(438 s), check (a) passes again (823,500 rows, 302,978,293 unflagged values, sums equal to
≤ 3e-14). The WSClean CLEAN of V5 rerun here (`W-c`) gives V5's measures again (sub-band MAD
equal to 0.001 mJy, S(ν₀) to ≤ 0.3 %). New measures, beam-independent, in
[`diag_measure.py`](results/mfimage-diag-scripts/diag_measure.py) (sub-band peaks, α from peaks,
1/σ² and plain combinations of the sub-bands); two beam estimators in
[`beamfit.py`](results/mfimage-diag-scripts/beamfit.py); V5's `v5_measure.py` is unchanged and
also run. Compact archive (every measure JSON, beam fits, position and ring checks, per-run
`timing.json`, `runs.tsv`): [`results/mfimage-diag/`](results/mfimage-diag/).

### 12.3 Conversion: not the cause

V5 converted the MS with Obit's own Python module into Obit's AIPS UV table form (not
random-groups UVFITS), following Obit's MeerKAT writer (section 1). Rows, unflagged counts,
weights and visibility sums are equal (check (a), again today). The frequency axis and uvw
scale: centroids of the six pilot sources in MFImage's and WSClean's **dirty** sub-band images
(`O-n0` against `W-n0`, [`posdiff.py`](results/mfimage-diag-scripts/posdiff.py)) differ by a
median 0.14-0.26″ per sub-band (0.05-0.09 px), with no radial trend out to 0.84° and none across
sub-bands; a frequency or uvw scale error of one channel width (2e-4) would move the 0.84°
source radially by 0.6″. No sign or conjugation error (as S1's check (b)). Weights, flags,
frequency axis and uvw are carried over correctly, so the disagreement is not a conversion
artefact.

### 12.4 Weighting: Obit's `Robust` is not WSClean's `briggs` (established)

Read in `src/ObitUVWeight.c` 1095-1118 and 1284: the robust divisor is (cell weight + T) with
T = (mean cell weight) × 10^R / 5. Briggs's form, as WSClean uses it, is the same with
T = (mean cell weight) × (10^R / 5)². So Obit's `Robust R` is Briggs (R + log10 5) / 2: V5's
`Robust 0.5` is Briggs ≈ 0.60, and Briggs 0.5 is Obit `Robust` ≈ 0.30. Measured, `Niter 0` on
the pilot:

| arm | weighting | PSF main lobe (one estimator) | box fit (51 × 51 px) | MFImage's own fit | dirty sub-band MAD, mJy (0-7) |
| --- | --- | --- | --- | --- | --- |
| `W-n0` / `W-n0p` | WSClean briggs 0.5 | 15.33″ × 9.45″ | 16.97″ × 9.41″ | (WSClean's: 16.86″ × 9.62″) | 20.7 15.4 9.9 4.0 5.0 15.0 14.5 3.1 |
| `W-n0p-b0.6` | WSClean briggs 0.6 | 15.95″ × 9.82″ | 18.69″ × 10.11″ | | 25.5 19.0 11.9 4.7 5.9 18.5 17.8 3.4 |
| `W-n0p-b1.0` | WSClean briggs 1.0 | 18.86″ × 11.28″ | 27.46″ × 14.18″ | | 55.9 43.3 22.8 9.5 11.5 40.1 39.3 4.1 |
| `O-n0` | V5: `Robust 0.5`, facet grid | 16.00″ × 9.78″ | 18.77″ × 10.13″ | 20.03″ × 10.74″ | 50.8 42.1 15.2 5.8 6.9 30.4 30.2 3.6 |
| `O-n0-grid` | `Robust 0.5`, `nuGrid` 4095 | 16.19″ × 9.88″ | 19.32″ × 10.27″ | 20.59″ × 10.22″ | 29.5 22.5 13.1 5.2 6.4 21.6 21.5 3.6 |
| `O-n0-r0` | `Robust 0.0`, facet grid | 14.40″ × 8.87″ | 15.02″ × 8.58″ | 14.96″ × 8.59″ | 31.5 26.4 9.0 3.8 4.4 17.7 17.2 3.1 |
| `O-n0-match` | `Robust 0.3`, `nuGrid` 4095 | 15.60″ × 9.53″ | 17.59″ × 9.57″ | 18.18″ × 9.37″ | 23.9 18.1 11.1 4.4 5.4 17.6 17.5 3.3 |

- V5's MFImage PSF equals WSClean's briggs 0.6 PSF (main lobe 16.00″ × 9.78″ against
  15.95″ × 9.82″; box fit 18.77″ × 10.13″ against 18.69″ × 10.11″), as the formula predicts.
- The facet-sized weighting grid (384-px facets, so a 383-cell grid instead of 4095) barely
  moves the PSF (≤ 1.2 %) but doubles the dirty sidelobe noise of the four noisy sub-bands
  (0, 1, 5, 6: 50.8 → 29.5 mJy in sub-band 0); the facet beams of sub-bands 0 and 1 also reach
  −0.53 in their corners with the facet grid (−0.10 with `nuGrid` 4095; WSClean's PSF ≥ −0.21).
- With both matched (`O-n0-match`), MFImage's PSF is within 1.8 % / 0.8 % of WSClean's and its
  dirty sub-band noise within 6-21 % (from 1.2-2.8× in V5's settings).

### 12.5 Restoring beam: weighting plus fitter (BMAJ +18.8 % explained)

V5's MFImage header beam is 20.03″ × 10.74″ against WSClean's 16.86″ × 9.62″ (+18.8 % /
+11.6 %). Two factors, measured separately:

1. **Weighting** (12.4): the PSF itself is broader. Same estimator, MFImage PSF against
   WSClean briggs 0.5 PSF: box fit +10.6 % / +7.7 %, main lobe +4.4 % / +3.5 %.
2. **The fitter**: MFImage fits a Gaussian with peak 1 and fixed centre to every pixel of a
   51 × 51 box of the 1/rms-combined beam (`src/ObitImageMF.c` beam fit, section 12.1) and
   uses facet 1's fit for every facet and plane. Our implementation of that method on the
   frozen PSF gives 18.77″ × 10.13″; MFImage writes 20.03″ × 10.74″ (+6.7 % / +6.0 %). The
   remaining step is in Obit's fitting details (pixel weighting, the facet-1 beam's own
   sampling); not chased further. WSClean's fitter, on its own PSF, is close to the box
   fit (16.86″ × 9.62″ against 16.97″ × 9.41″, −0.6 % / +2.2 %), so only MFImage's fitter adds a step.

Product: 1.106 × 1.067 = 1.180 against 1.188 measured for BMAJ, 1.077 × 1.060 = 1.142 against
1.116 for BMIN. With matched weighting (`O-n0-match`) MFImage's header beam is 18.18″ × 9.37″,
+7.8 % / −2.6 % from WSClean's; with `Robust 0` it is 14.96″ × 8.59″. A fixed restoring beam
(`Beam` = 16.86, 9.62, −51.4) removes the difference by construction (arm `O-c10-mb`, 12.8).

S1's BMIN +53 % (sections 9, 11) uses the same fitter on a PSF with the same weighting
convention, so the same two factors are the likely cause; S1 was not rerun here, so that is
not established.

### 12.6 MFS rms: a combination rule, not a noise level (0.60× explained)

MFImage's plane 1 is not an MFS image made from all visibilities: where a pixel's spectrum has
low SNR or a negative value it is the **1/σ²-weighted mean of the sub-band images**
(`src/ObitImageMF.c` spectrum fit and `ObitImageMFFitSpec`, section 12.1). WSClean's MFS image
is a single weighted gridding of all channels (with `-join-channels`, the MFS weighting of the
channel images). The two are different estimators:

| quantity (mJy) | V5 archive, restored at 3 mJy | `O-n0`, dirty |
| --- | --- | --- |
| MFImage plane 1 MAD, measured | 0.539 | 2.54 |
| 1/σ² combination of MFImage's own sub-band MADs | 0.574 | 2.73 |
| same, recombined from the sub-band images pixel by pixel | – | 2.92 |
| WSClean MFS MAD (`W-n0`, `W-c`) | 0.90 | 4.49 |
| 1/σ² combination of WSClean's own sub-band images | 0.246 (restored) | – |

Plane 1 follows the 1/σ² rule to 6 % (restored) and 7-15 % (dirty). Combined by the same rule,
WSClean's sub-bands give 0.246 mJy, 0.46× MFImage's. The 0.60× ratio is therefore the
combination rule, and like for like MFImage's sub-bands are noisier, not quieter: restored
sub-band MAD MFImage / WSClean median 1.7× in V5's settings, of which the dirty images
already show 1.2-2.8× (12.4: weighting convention and facet-sized weighting grid). The
1/σ² image also downweights the sub-bands with sidelobe-limited noise (0, 1, 5, 6) almost to
nothing, so its effective frequency is not the band centre.

### 12.7 The frozen flux and α measure is not stable (19 % and α 1.9-7.1 largely explained)

V5's `v5_measure.py` sums each sub-band image in a disc of radius 2 BMAJ (each image's own
header beam) and divides by that beam's area; α is a log-log fit over the eight sub-bands.
Two properties of that measure, both measured here:

- **It scales with the header beam and picks up residual structure.** A disc of 2 BMAJ with a
  19 % larger BMAJ holds 41 % more area of residual and sidelobe structure, normalised by an
  area 33 % larger. In the V5 archive the MFS **peaks** of the six sources agree between
  MFImage and WSClean to a median 3 %, while the 2-BMAJ sums differ by the 19 % reported.
- **It is unstable within one imager.** WSClean against itself, the pilot CLEANed to 3 mJy
  (`W-c`) and to 10 mJy (`W-c10`), six sources ordered by flux:

| measure | `W-c` (3 mJy) | `W-c10` (10 mJy) |
| --- | --- | --- |
| frozen 2-BMAJ S(ν₀), mJy | 167.8 86.5 58.3 50.8 45.0 35.4 | 167.4 83.0 70.5 49.0 55.1 40.4 |
| frozen α | 1.12 9.77 −2.29 −6.99 −6.14 −17.19 | 1.61 12.28 −6.41 −11.44 2.99 −17.08 |
| sub-band peaks S(ν₀), mJy | 166.5 97.8 61.3 46.7 41.5 18.6 | 167.2 97.8 63.3 46.9 42.1 18.8 |
| α from sub-band peaks | −0.52 −0.78 −0.94 −3.07 −3.55 −9.98 | −0.54 −0.71 −1.34 −3.27 −2.91 −10.02 |

  Changing only the CLEAN depth moves WSClean's frozen S(ν₀) by up to 22 % and its α by up to
  9; the peak-based values move by ≤ 3 % (α ≤ 0.6, except the faintest source near the noise
  of sub-bands 0, 1, 5 and 6). The large and source-dependent α of section 7 for both imagers
  come from the noisy sub-bands inside the 2-BMAJ disc: with 15-50 mJy sidelobe noise per
  sub-band (12.4) a disc sum over ~20 beam areas is not a flux measurement for sources of
  20-170 mJy. The α values of the peak measure for the faint sources (−3 to −10) still
  reflect the band edges' noise and the pilot's narrow 107 MHz; they are not physical.

So the "median flux 19 %, α 1.9-7.1" headline of section 7 is mostly the measure: the beam
term (12.5) and noisy sub-bands (12.4) multiplied through a disc sum. The CLEAN comparison
at equal depth with the peak measure is in 12.8.

### 12.8 CLEAN to 10 mJy, equal depth

Four CLEANs to an absolute 10 mJy (V5 stopped at 3 mJy, 5 h for MFImage; 10 mJy keeps each
arm near 2 h), everything else as V5: MFImage frozen (`O-c10`); `Robust 0.3` and
`nuGrid`/`nvGrid` 4095 (`O-c10-match`); the same with the restoring beam fixed to WSClean's
(`O-c10-mb`, `Beam` 16.86, 9.62, −51.4); WSClean as V5 (`W-c10`, which joins the 8 channels
with `-fit-spectral-pol 2`); and WSClean without the spectral polynomial (`W-c10-nofit`, the
same per-channel component values MFImage uses: section 12.1, component spectrum). Restored
sub-band MAD in the frozen noise mask, mJy, and source measures against `W-c10` (six pilot
sources):

| arm | sub-band MAD 0-7 | MFS MAD | 1/σ² comb. | S(ν₀) peaks: median, largest \|ΔS/S\| | \|Δα\| peaks | frozen S(ν₀) median, largest |
| --- | --- | --- | --- | --- | --- | --- |
| `W-c10` | 4.12 2.96 1.53 0.57 0.70 2.79 2.53 0.43 | 1.05 | 0.30 | – | – | – |
| `W-c10-nofit` | 4.12 3.00 2.05 2.07 2.34 2.62 2.24 1.00 | 1.12 | 0.75 | 1.1 %, 2.5 % | 0.01-0.89 | 11 %, 30 % |
| `O-c10` | 8.23 6.28 3.21 3.21 3.62 4.63 4.04 1.13 | 0.89 | 1.07 | 2.1 %, 3.9 % | 0.01-2.17 | 24.4 %, 59.2 % |
| `O-c10-match` | 4.94 3.57 2.27 2.31 2.60 3.10 2.74 1.04 | 0.70 | 0.84 | 0.5 %, 2.3 % | 0.03-1.17 | 16.0 %, 31.5 % |
| `O-c10-mb` | as `O-c10-match` | 0.70 | 0.84 | 0.6 %, 2.2 % | 0.06-1.21 | 16.3 %, 33.4 % |

(`W-c10-nofit` frozen median and largest computed the same way; its peak S(ν₀) are 165.2,
97.1, 64.9, 47.4, 42.0, 18.6 mJy against `W-c10`'s 167.2, 97.8, 63.3, 46.9, 42.1, 18.8.)

- **Flux and α agree once the measure is beam-independent.** Even with V5's settings the
  sub-band peaks give S(ν₀) within 2.1 % median (3.9 % largest) of WSClean's; matched
  weighting brings it to 0.5 % (2.3 %). |Δα| from the peaks is ≤ 0.2 for the sources of 47-98 mJy,
  0.63 for the brightest (WSClean without the polynomial moves that one by 0.20 itself), and
  1.1-1.2 for the two faintest (42 and 19 mJy), where the band-edge sub-bands are at SNR ≲ 10.
  The frozen 2-BMAJ measure still differs by 16 % median with matched weighting **and** an
  identical restoring beam (`O-c10-mb`), and by 11 % median between WSClean with and without the
  polynomial: it is the measure (12.7), not the imagers.
- **The quiet sub-bands' noise (3, 4, 7) is WSClean's spectral polynomial.** With V5's
  settings MFImage's restored sub-bands 3 and 4 are 5-6× WSClean's. WSClean without
  `-fit-spectral-pol` has 2.07 and 2.34 mJy there, within 12 % of `O-c10-match`; over all eight
  sub-bands `O-c10-match` / `W-c10-nofit` is 1.04-1.22 (median 1.15). The noise in both is
  residual sidelobe structure of ESO 137-006 (33 Jy CLEANed in facet 1): in rings around it
  ([`radial_noise.py`](results/mfimage-diag-scripts/radial_noise.py)) sub-band 3 falls from
  7.7 to 1.2 mJy (`W-c10-nofit`) and from 8.1 to 1.3 mJy (`O-c10-match`), against 3.1 to
  0.30 mJy for `W-c10`. A smooth spectral model removes much more of the bright source's
  sidelobes from the sub-bands with the least noise of their own; MFImage has no such option
  (its `norder` applies to the restored images, not to the CLEAN components).
- **The restoring beam** is fixed by `Beam` (`O-c10-mb`: 16.86″ × 9.62″, as WSClean); noise
  and peaks do not change (≤ 0.4 %), so the fitted beam alters only beam-dependent measures.
- **MFS rms** follows the combination rule of 12.6 in every arm: MFImage's plane 1 is
  0.63-0.85× WSClean's MFS although its sub-bands are equal or noisier.

### 12.11 Outcome (post hoc, diagnostic)

| V5 pilot difference | explained by | residual |
| --- | --- | --- |
| BMAJ +19 %, BMIN +12 % | weighting convention (Obit `Robust` 0.5 = Briggs ≈ 0.60; +10.6 % / +7.7 % in a box fit) × MFImage's beam fitter (+6.7 % / +6.0 %); 12.4, 12.5 | fitter step not traced to a line; S1's BMIN +53 % not rerun |
| rms 0.60× | plane 1 is the 1/σ² mean of the sub-bands, WSClean's MFS a joint gridding; 12.6, 12.8 | none: like for like MFImage's sub-bands are 1.04-1.22× (matched) |
| flux median 19 %, largest 47 % | the 2-BMAJ disc measure: scales with the header beam and sums sidelobe noise; peaks agree to 2.1 % (V5 settings), 0.5 % (matched); 12.7, 12.8 | none beyond 2.3 % |
| α 1.9-7.1 | the same measure over noisy sub-bands; WSClean against itself at another depth moves α by up to 9; from peaks, matched: \|Δα\| 0.63, 0.19, 0.03 for the three sources ≥ 50 mJy | still above V5's 0.1 for two of the three (WSClean with and without its polynomial differ by 0.20 on the brightest); 1.1-1.2 for the two faintest (SNR ≲ 10 at the band edges) |
| sub-band noise 1.2-6× | weighting convention and facet-sized weighting grid (dirty, 12.4); WSClean's `-fit-spectral-pol 2` (restored, 12.8) | 4-22 % with matched weighting and no polynomial |
| conversion | not the cause: positions agree to 0.14-0.26″ with no radial or sub-band trend; sums equal (12.3) | – |

Recommendation: MFImage can serve as a real-data imaging oracle **only** with matched settings
and beam-independent measures: `Robust` = 2 × (Briggs robust) − 0.70 (0.30 for Briggs 0.5),
`nuGrid` = `nvGrid` = the full image size, a fixed `Beam` equal to the other imagers', the
WSClean arm run without `-fit-spectral-pol` (or MFImage compared on peak flux and peak α
only), and MFImage's plane 1 compared with a 1/σ² combination of the other imagers' sub-bands,
never with their MFS image. With these, flux agrees to 0.5 % median and noise to 4-22 %;
without them, keep MFImage to simulated data (S1), as V5 concluded. Not tested: whether the
remaining 4-22 % sub-band noise is facet-edge structure (2-D facets against w-gridding) or
CLEAN detail, and S1's beam. MFBeam (12.9) is a different imager and was not run.

### 12.9 Richard Armstrong's `feat/mfbeam-portable` branch (public GitHub, read only)

`richarms/Obit` branch `feat/mfbeam-portable`, fetched 2026-12-08 into scratch and diffed
against upstream: its merge base is exactly `dc26694`, the commit V5 built. The diff:

- build and portability (CUDA and GPU build options, compiler flags, configure scripts);
- the same `dim[5]` array-bounds fix V5 carries as its own patch (section 1);
- a three-line Stokes header fix in `MFBeam.c` (MFBeam itself is in upstream: MFImage with a
  correction for the antenna beam shape per sub-band);
- a fix in the SIMD `ObitSinVec` / `ObitCosVec` (a discarded return value). Nothing in Obit at
  `dc26694` calls either function; the DFT model calculation uses `ObitSinCosVec`, which the
  fix does not touch.

No change to MFImage's weighting, sub-band combination, CLEAN, restoring or beam fit, so
upstream MFImage built from the branch would give the same pilot images.

**MFBeam is a separate imager and is kept apart here.** Richard describes it as the beam-aware
imager for MeerKAT+ (per-antenna, heterogeneous primary beams); in Obit it is its own task
(`tasks/MFBeam.c`, "correcting for antenna beamshape"), whose sky model is
`ObitSkyModelVMBeamMF` (the antenna beam applied in the model prediction) rather than
MFImage's. V5 and this diagnosis ran upstream **MFImage** only, with no primary-beam
correction in any of the three imagers, and every pilot difference measured in 12.4-12.8 is
accounted for (or not) without a beam term. MFBeam's beam handling could matter for
wide-field flux on real data (sources at 0.5-0.8° sit well down the L-band beam), but that is
an untested question about another imager, not part of this diagnosis; testing it would need
MFBeam run against a WSClean or GeMClean image with the same beam model (an A-projection or
image-plane correction), which rang does not have yet.

### 12.10 katacomb's route and `wide_L.yaml` against V5's settings

katsdpcontim (`katacomb`, public repository at `5764e66`) reads the MVF with katdal, applies the
SDP calibration on the fly (`--applycal default`), writes visibilities and weights into an Obit
AIPS UV table in memory with flags carried as negative weights (`katacomb/katdal_adapter.py`
420-433, `uv_export.py`), then runs `UVBlAvg` and `MFImage` (or MFBeam) through Obit's Python
tasks (`continuum_pipeline.py` 176-181). It ends up in the same Obit UV form that V5's converter
writes (section 1, check (a) and 12.3), so the format route is not the difference; the data
are (raw MVF with SDP calibration against rang's calibrated, flagged pilot cut).

`conf/parameters/wide_L.yaml` (offline L band) against V5's frozen input:

| key | V5 | `wide_L` | bears on |
| --- | --- | --- | --- |
| `Robust` | 0.5 (Briggs ≈ 0.60) | −1.5 (Briggs ≈ −0.40) | beam and noise (12.4, 12.5): a much narrower PSF than either V5 imager |
| `maxFBW` | 0.0135 (8 sub-bands of 64 channels) | 0.05 (2-3 sub-bands over the pilot's 107 MHz) | wider sub-bands: higher SNR per sub-band, which tames the sub-band noise of 12.4 and 12.7; not comparable with WSClean's 8 channels out |
| `FOV` | 1.7067° (V5's grid) | 1.25° | facet count; V5 matched WSClean's 4096 × 3″ grid |
| `xCells` | 3″ | 0 (automatic) | grid |
| `Catalog`, `OutlierDist` | none, 0 | AllSkyVZ.FIT, 2.5° (≥ 2 mJy) | outlier facets for sources beyond the field; WSClean has none in V5 |
| `minFlux`, `Niter` | 3 mJy, frozen | 5 mJy, 100,000 | depth |
| `maxPSCLoop`, `minFList`, `Reuse` | 0, –, – | 2 phase self-cal loops (0.5, 0.08 mJy), Reuse 20 | self-calibration: a different calibration, not an imaging comparison |
| `doGPU` | F | T | speed only |
| `PBCor`, `antSize` | F, 0 | F, 13.5 | no change (no correction applied) |
| `UVBlAvg` | not run (`BLFact` 1) | FOV 1.25°, `maxInt` 0.5 min, `maxFact` 1.01, `chAvg` 4 | baseline-dependent time and 4× channel averaging; small smearing, but different visibilities |
| no `nuGrid` | facet-sized grid | facet-sized grid | the doubling of sub-band noise of 12.4 also in `wide_L` |

None of these differences is a bug in V5's input: V5 matched MFImage to WSClean's grid,
channels, depth and no-self-cal setting, which is what an oracle comparison needs. The one
mismatch V5 did not know about is the weighting convention (12.4): V5's `Robust 0.5` was meant
as Briggs 0.5 and is Briggs ≈ 0.60; `wide_L`'s −1.5 is Briggs ≈ −0.40. A `wide_L` arm on V5's
inputs was not run: with two self-calibration loops it is three CLEANs (about 3 × the 10 mJy
arm's wall), it needs the outlier catalog, and it changes the comparison (other weighting,
sub-bands, calibration) instead of explaining it.

A katacomb or katdal-direct arm on the pilot's MVF is not worth running now: the conversion is
verified (12.3), and the pilot `cal.ms` is a rang-calibrated and flagged cut, so the MVF with
SDP calibration is different data and would not separate imager from data. It would need the
MVF (or archive access through a token), the SDP calibration products and the katsdpcontim
container, and a matching WSClean run on katdal's export; no downloads were made. It would be
worth it later as a check of katacomb's own pipeline against rang's on one observation, with
both calibrations kept apart.
