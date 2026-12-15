# Spectral line (HI and other lines): scope for v0.7.0

2026-12-09, branch `spectral-line-scope` from `main` `b51bec72`. Desk study: nothing built, run or
downloaded. **Status: proposed.** Every step mark, size, tolerance and ranking below is a proposal
until the owner accepts it; the gate's tolerances are frozen in their own proposal note before code.

Owner, 2026-12-09: spectral line is in scope again (out since 2026-11-12, [v8-open-casa.md](v8-open-casa.md)
decision 7, and decision O1 of the `meerkat-survey` note). v0.7.0's goal becomes **"Can I use rang
instead of CARACal on my MeerKAT data, continuum and spectral line?"** Priority: fastest,
highest quality, easiest, most correct.

## 1. Numbers first

- **CARACal 1.2.2's `line` worker has 14 sub-steps**; `meerkat-defaults.yml` (lines 234-245) runs 4:
  model subtraction, Doppler regrid + uv polynomial (one `mstransform` call), a WSClean cube, a
  SoFiA-2-masked second cube pass. Against rang: **0 covered, 4 partial, 10 missing** (table 2a).
- Counting the whole HI chain (ingest to mosaics, L0-L17 in table 3): **1 covered, 6 partial, 11 missing**. CARACal's 4 partial sub-steps: flag versions, AOFlagger after mstransform, the cube, the pb cube.
- **What CARACal actually executes** (Stimela-classic 1.8.4 cab defaults; CARACal pins no versions):
  CASA **5.8.0** (mstransform), WSClean **3.6**, SoFiA-2 **2.5.0**, contsub 1.0.5. rang's oracle
  container has CASA 6.7.6 and WSClean 3.7.
- **Data volume.** 32k mode, 64 antennas, 4 products, complex64, 8 s dumps: 2.2 GB per dump, about
  1 TB/h, **about 8 TB per 8 h track**. MHONGOOSE keeps 5,000 channels HH+VV (about 0.4 TB per 5.5 h
  track). A gate cut of 500 channels HH+VV over 8 h is **about 60 GB**.
- **Cube imaging cost** dominates: MIGHTEE-HI DR1 made about 5×10^5 single-channel images; SDP's GPU
  imager takes about 5 h for 32k channels of an 8 h track. MHONGOOSE: continuum model subtraction
  (Crystalball) took 1/3 to 1/2 of all processing time.
- **rang today against WSClean** ([v5-obit.md](v5-obit.md)): faster at `-j16` (S1 158 s against
  224 s), **2.0-2.5 × slower at `-j1` and 6.7-8.4 × the peak memory**. A cube runs thousands of
  independent channels, where `-j1`-per-channel throughput and memory per channel decide. Those two
  numbers are the first thing to fix, before any speed claim.
- **Licences:** of the 11 upstreams in table 4, 2 are permissive (contsub MIT, katdal BSD-3), 7 are
  GPL (CARACal, WSClean, SoFiA-2, sunblocker, sharpener, AOFlagger, `flag_Uzeros` as part of CARACal),
  CASA is LGPL/GPL and msutils is unverified. Ports are clean-room from documentation and behaviour;
  contsub may be reused with its notice.

## 2. What rang already has that applies

| rang piece | Use in a line chain | Gap for line work |
| --- | --- | --- |
| GeMClean `-channels-out n` without `-join-channels`, `-channel-range`, `-auto-mask`, `-auto-threshold`, `-no-mf-weighting` | per-channel cube imaging, as CARACal passes to WSClean | `-fits-mask` takes **one plane** (no 3-D mask); all channels held at once (#71: multiscale with several channels peaks 25 GiB at an 8 GiB limit); `-j1` speed and memory above |
| GeMClean `-predict`, `-start-model`, `-model-column` (research/g6-predict.md) | continuum model into MODEL_DATA | predicts `n` output-channel images; a 32k line MS needs the wideband model evaluated per native channel |
| `rang-core selfcal`, `write_model` | continuum selfcal on the averaged copy | no `transfer_model` step to an unaveraged MS |
| calibration K, G, B, F, apply ([c1-calibration-chain.md](c1-calibration-chain.md)) | 1GC on 4k or 32k | B at 32k: no channel smoothing (#91 is v0.8.0); no Galactic HI exclusion preset on calibrators |
| Tricolour port, `flagdata` fixed modes, `flag_extend` | flagging | no line-protected channel ranges; no u=0 stripe flagger |
| `calmodels.lsrk_over_topo` (astropy, per row TIME, ITRF position) | the frequency-frame factor needed for Doppler regridding | used only for setjy models; no regridding and no write of a new spectral axis |
| `core_writeback` (column add and write), MSv2 ↔ MSv4 converter (#5) | writing subtracted or regridded data | no command that writes a new MS with a new spectral window (G1 split is absent) |
| `rang.meerkat.open_mvf` (MK1, katdal) | MVF ingest | no channel-range cut to an MS |
| `rang/notebook/carta.py` | open cubes in CARTA | – |
| katbeam (JimBeam) L and UHF, holography reader | per-channel primary beam | no `pbcor` command (G4 of the `meerkat-survey` note) |

### 2a. CARACal 1.2.2 `line` sub-steps against rang

Source: `caracal/workers/line_worker.py` and `caracal/schema/line_schema.yml` at tag v1.2.2
(<https://github.com/caracal-pipeline/caracal/tree/v1.2.2/caracal>); schema `example:` values are the
defaults (`config_parser.py` lines 309, 318). D = on in `meerkat-defaults.yml`.

| Sub-step | Default | rang | Step in table 3 |
| --- | --- | --- | --- |
| rewind_flags | on | partial (flag backups, no named versions per worker) | – |
| subtractmodelcol | **on** | missing | L5 |
| mstransform (Doppler, nearest; uvlin fitorder 1) | **D** | missing | L6, L7 |
| flag_mst_errors (AOFlagger `postmst.rfis`) | off | partial (SumThreshold kernel only) | L2 |
| flag_u_zeros | off | missing | L3 |
| sunblocker | off | missing | L18 |
| predict_noise | off | missing | L13 |
| make_cube (WSClean, SoFiA-2 loop) | **D** | partial | L8, L9, L10 |
| pb_cube | off | partial | L11 |
| remove_stokes_axis | off | missing | L10 |
| freq_to_vel | off | missing | L10 |
| do_sourcefinding | off | missing | L14 |
| imcontsub | off | missing | L12 |
| sharpener | off | missing | L18 |

## 3. The MeerKAT line chain mapped to rang

Steps in CARACal order, plus what the HI surveys add (MHONGOOSE de Blok+ 2024 arXiv:2404.01774;
MIGHTEE-HI DR1 Heywood+ 2024 arXiv:2409.17713; Fornax Serra+ 2023 arXiv:2302.11895; LADUMA DR1
Kazemi-Moridani+ arXiv:2412.11426). "CARACal" column: D = on in `meerkat-defaults.yml`, off = in the
worker but off by default, – = not in the worker. Size: S under 2 days, M under a week, L weeks.

| # | Step | CARACal | Survey practice | rang | Size | Oracle (where) |
| --- | --- | --- | --- | --- | --- | --- |
| L0 | MVF to MS with a channel range (32k), HH+VV | – (getdata) | MIGHTEE starts from SDP L1 calibrated data; LADUMA runs processMeerKAT (CASA) per track | partial (`open_mvf`, no channel cut) | S-M | katdal 0.24 `mvftoms.py -C -p --applycal` (pip + casacore; Linux, WSL, nash) |
| L1 | 1GC on the line data; Galactic HI 1419.8-1421.3 MHz flagged on calibrators; B smoothed (MHONGOOSE: 9 channels, baselines > 150 m) | crosscal | all | covered except the HI exclusion preset and B smoothing (#91) | S | CASA 6.7.6 `bandpass` (sif; WSL, nash) |
| L2 | Line-safe flagging: flag on line-free ranges, extend to all channels; never SumThreshold over Galactic or target HI | flag | Fornax, MHONGOOSE | partial (Tricolour, `flag_extend`; no protected ranges) | S | CASA `flagdata` 6.7.6 manual + extend (sif) |
| L3 | u=0 stripe flagger (FFT + MAD; MHONGOOSE: about 0.3 % flagged against about 10 %) | off (`flag_u_zeros`) | MHONGOOSE | missing | M | CARACal 1.2.2 `flag_Uzeros` (ctr on nash) |
| L4 | Continuum selfcal on an averaged copy, model transferred to the line MS at native channels | selfcal + `transfer_model` | MHONGOOSE Crystalball, MIGHTEE WSClean predict | partial (selfcal yes; per-native-channel transfer no) | M | WSClean 3.7 `-predict` (sif), Crystalball |
| L5 | uv model subtraction CORRECTED −= MODEL, guarded against doing it twice | D (`subtractmodelcol`) | all | missing (no command; the writer exists) | S | msutils `sumcols` arithmetic; exact equality |
| L6 | Doppler regrid to BARY or LSRK on a common grid over all MSs, radio convention, rest 1.420405752 GHz | D (`mstransform`, nearest, auto grid from the start date's barycentric velocity) | all | missing (frame factor only) | M | CASA 6.7.6 `mstransform regridms` (sif); CARACal arm uses 5.8.0 |
| L7 | uv polynomial continuum fit per baseline, time and correlation over line-free channels | D (`douvcontsub`, fitorder 1, all channels) | MHONGOOSE 1st-2nd order, line-free from a catalogue | missing | S-M | CASA 6.7.6 `uvcontsub` (new task) and `mstransform douvcontsub` if still present (sif) |
| L8 | Cube imaging (#71, #32 memory), every channel deconvolved alone, auto-mask then FITS mask, auto-threshold 0.5, briggs 0, 1800² × 2″ | D (`make_cube`) | WSClean in MHONGOOSE, MIGHTEE, Fornax (LADUMA's imager not stated); MIGHTEE one major cycle per 384-channel block | partial (channels yes; memory, 3-D mask, batching no) | M | WSClean 3.7 per channel (sif) |
| L9 | 3-D masks: SoFiA-2 smooth+clip, iterated until rms ratio ≤ 1.1 | D (`wscl_sofia_niter` 2) | MHONGOOSE masks seed the next resolution; MIGHTEE pony3d | missing | S-M | SoFiA-2 2.7.1 (build; WSL, nash) |
| L10 | Cube assembly: stack channels, SPECSYS/RESTFRQ, VRAD axis, drop Stokes axis, blank empty channels | D (stack, blank), off (`freq_to_vel`, `remove_stokes_axis`) | all | missing | S | astropy header equality against CARACal's output |
| L11 | Primary-beam correction per channel (gauss, Mauch, katbeam) | off (`pb_cube`) | MIGHTEE katbeam | partial (beams yes, command no) | S | katbeam 0.1; CARACal formula 17.52/(f_GHz·D) |
| L12 | Image-plane continuum subtraction | off (`imcontsub`, contsub B-spline order 3, 1000 km/s knots) | MIGHTEE Savitzky-Golay; LADUMA spline | missing | S | contsub 1.0.5 / mowjsub 2.1.0 (pip; any host), with a fixed seed |
| L13 | Cube QA: per-channel rms against the radiometer prediction, flag fraction and continuum residual per channel | partial (one global rms; `predict_noise` off) | MIGHTEE per-channel rms against the SARAO calculator | missing | S | radiometer equation (no binary) |
| L14 | Source finding and catalogue | off (`do_sourcefinding`) | SoFiA-2 in MHONGOOSE, Fornax, LADUMA; MIGHTEE DR1 compares PyBDSF, ProFound, SoFiA and LESHI (arXiv:2605.28731) | missing | – (depend) | SoFiA-2 2.7.1 |
| L15 | Common resolution per channel | – | MIGHTEE (pypher, 0.7 factor) | missing | S-M | spimple 0.0.5 (MIT), CASA `imsmooth` |
| L16 | Cube mosaics | `mosaic` worker | MIGHTEE Montage, PB² weights | partial (`examples/gc-mosaic`) | M | MosaicQueen 2.0.2 |
| L17 | Multi-track joint cubes on one Doppler grid | via L6's common grid | MHONGOOSE 10 tracks | missing (follows L6) | S after L6 | WSClean with several MSs |
| L18 | Absorption spectra (sharpener), Sun check (sunblocker) | off | rare | missing | – | later |

Marks counted over L0-L17 (L18 left out): covered 1 (L1, less a preset), partial 6 (L0, L2, L4, L8,
L11, L16), missing 11.

**Parity set for v0.7.0** (what `meerkat-defaults.yml` runs, plus what every survey needs): L0, L1
preset, L2, L4, L5, L6, L7, L8, L9, L10, L11, L12, L13. L3 too, because CARACal now ships it. L14
by depending on SoFiA-2 (decision D2). L15-L18 go to Later unless a user asks.

Order inside the chain matters for parity. In CASA's iterator stack the UVContSub layer sits beneath
the regridding, so CARACal's uv fit runs on the **topocentric input channels** before the Doppler
regrid, and `fitspw` indexes input channels (inferred from the LibRA `MSTransformManager.cc` source,
lines 5623-5655; unverified for 5.8.0). rang's L6+L7 must reproduce that order, or label the
difference.

**Other lines.** OH (1612, 1665, 1667, 1720 MHz), radio recombination lines and HI absorption use the
same chain: L6 takes the rest frequency as a parameter (CARACal's `restfreq`), L7/L12 are unchanged,
and absorption needs spectra towards continuum sources (L18, sharpener) and no continuum subtraction
near the absorber in L12's mask. RRL stacking across many lines in one band (several rest frequencies
on one velocity grid) is new scope and not in this note.

**Formats.** The line steps write MSv2 first, as CARACal's tools need. MSv4 (#5) follows by the same
rule as the rest of the chain: each stage identical to the MSv2 path. A Doppler-regridded MSv4
partition carries the BARY/LSRK frame in its frequency coordinate; xradio 4.0.1's schema is the check.

## 4. Reference code and licence route

| Upstream | Version, licence | Route for rang (MIT aim) |
| --- | --- | --- |
| CARACal `line_worker.py` (github.com/caracal-pipeline/caracal, tag v1.2.2) | 1.2.2, 2026-11-26; GPL-2.0 | clean-room: read the config keys and behaviour, write no code from it |
| CASA `mstransform`, `uvcontsub` (6.7.6; LibRA sources; <https://casadocs.readthedocs.io/en/stable/api/tt/casatasks.manipulation.uvcontsub.html>) | LGPL-2.1+ / GPL | clean-room from casadocs and behaviour; oracle binary only |
| WSClean | 3.7 (sif), 3.6 in CARACal; GPL-3.0+ | oracle binary only |
| SoFiA-2 (gitlab.com/SoFiA-Admin/SoFiA-2) | 2.7.1, 2026-07-20; GPL-3.0+ | external binary through a subprocess (licence-safe), or a clean-room smooth+clip for masks (Serra+ 2012 algorithm); D2 |
| contsub / mowjsub (github.com/laduma-dev/mowjsub) | 1.0.5 in CARACal, 2.1.0 latest; MIT | reuse allowed with the notice; its knot jitter uses an unseeded RNG, so fix the seed |
| katdal `mvftoms.py` | 0.24, 2026-11-13; BSD-3 | reuse allowed |
| sunblocker (gigjozsa) | 1.0.1; GPL-2.0 | later; clean-room |
| sharpener (Fil8/SHARPener) | PyPI 1.0.8; GPL-3.0 | later; clean-room |
| CARACal `flag_Uzeros` | in 1.2.2; GPL-2.0 | clean-room from the MHONGOOSE paper (section on the u=0 flagger) |
| AOFlagger (`flag_mst_errors`) | 3.5.0; GPL-3.0 (from the `meerkat-survey` note) | SumThreshold kernel already clean-room in rang |
| msutils `sumcols` | 1.0.1; licence unverified | not needed: CORRECTED − MODEL is one line |

## 5. Data for the first line gate (identified, not fetched)

Access rules (SARAO "Accessing and examining your data"; SARAO knowledge base, read through the desk search, URL not recorded): a free SARAO account is needed even for
public data; MS links last 1-2 months; a katdal token allows remote slicing; **blocks older than about
6 months are on tape, and a restage is manual and takes weeks** (GC23; [uhf-s-fetch.md](uhf-s-fetch.md)
amendment 2 found four tape blocks with no objects in the store).

| Candidate | Public | Mode, size | Oracle products | Fit |
| --- | --- | --- | --- | --- |
| **MIGHTEE-HI COSMOS**, one of 15 capture blocks: 1585413022, 1585498873, 1585671638, 1585844155, 1585928757, 1586016787, 1586188138, 1586274966, 1586705155, 1586791316, 1587911796, 1617809470, 1619963656, 1621083675, 1622376680 | yes (DR1, DOI 10.48479/jkc0-g916, <https://archive-gw-1.kat.ac.za/public/repository/10.48479/jkc0-g916/index.html>; CC BY-NC 4.0) | 32k L band, 8 s, SDP L1 calibration; full track about 8 TB; a 500-channel HH+VV cut about 60 GB | DR1 dirty, conv, clean and contsub cubes, L2 1290-1520 MHz at 26.1 kHz, so it can be compared step by step | **recommended**: verified public, oracle cubes for each stage; HI is faint (5σ about 10^8.5 M☉ at z 0.07), released cubes are a 15-pointing mosaic |
| MHONGOOSE galaxy (30 targets, 10 × 5.5 h each) | cubes yes (<https://mhongoose.astron.nl/Public-Data-Release.html>, Zenodo 10.5281/zenodo.10907079); visibilities unverified | 32k narrowband, channels 16384-26383 binned × 2 (5,000 at 6.53 kHz) | deep cubes at 6 resolutions, 1.4 km/s | bright, resolved HI; needs an archive search for a public capture block |
| ESO 302-G014 commissioning (arXiv:2009.09766): 2020-01-07, 32k, 59 dishes, 258 min | probably (commissioning); unverified | 32k, 26.1 kHz | MHONGOOSE cube of the same galaxy; paper rms 255 µJy/beam at robust 1 | bright and short; capture block not found |
| Fornax Survey, Hickson groups (arXiv:2502.09691) | cubes only | – | oracle cubes | no visibility IDs found |

No public MeerKAT HI tutorial MS was found (Zenodo, CARACal docs).

Gate cut, proposed: MIGHTEE COSMOS block, `mvftoms.py -C` to 500 channels at 26.1 kHz covering about
1408-1421 MHz, straddling Galactic HI at 1420.4 MHz so that L1 and L2 see line emission, HH+VV, SDP L1
calibration applied. **COSMOS is expected to hold few or no HI sources at cz below about 2,500 km/s** (to check against the DR1 catalogue), so arm T
(injected sources) carries the science check and the real cut checks parity and noise. Development and held-out blocks are picked by the same rule as
[uhf-s-fetch.md](uhf-s-fetch.md): the first block found online is development, the next held out.

## 6. First gate L-1, frozen-able ("done when")

**Question.** From the same continuum-selfcalibrated MS, does rang's line chain (L5, L6, L7, L8 with
L9 masks, L10, L12) give the same cube as the oracle chain built from CASA 6.7.6 `mstransform` +
`uvcontsub` and WSClean 3.7, with CARACal's default settings?

Starting after selfcal isolates the line steps; the continuum chain has its own gates (#7, #65).
**One MODEL_DATA, written once** (rang's selfcal model predicted at native channels, L4) is copied
to both arms, so L5 onward compares line steps, not models.

**Order in arm O** (as CARACal): uv fit on the topocentric input channels, then the Doppler regrid.
CASA 6.7.6 path: `mstransform(douvcontsub=True, regridms=True, ...)` if 6.7.6 still accepts it
(deprecated in 6.5.2), else `uvcontsub` (new task, fitorder 1) then `mstransform(regridms=True)`.
Checked in the container before the note is frozen. **Both arms get an explicit output grid**
(`nchan, start, width`), not CARACal's auto grid, so the channel grid itself is not a difference.

Arms:
- **R:** rang.
- **O:** the oracle chain by hand (sif; WSL or nash). Masks: the same SoFiA-2 2.7.1 mask cube passed to
  both imagers, so imaging is compared, not mask making.
- **C:** CARACal 1.2.2 as shipped (CASA 5.8.0, WSClean 3.6, SoFiA-2 2.5.0). Read, not gated: it
  answers "instead of CARACal" and shows what the version difference alone does (decision D3).
- **T:** truth. 20 synthetic HI sources (Gaussian or busy-function profiles, 50-300 km/s wide, peak
  S/N 3-30, seeded) added to the visibilities before L5, with rang's predictor and checked against
  an exact DFT.

Proposed tolerances (freeze in the proposal note before any code):

| Stage | Metric | Tolerance |
| --- | --- | --- |
| L5 | CORRECTED − MODEL | bit-identical to NumPy on the same columns |
| L6 frame | per-row TOPO→BARY factor, rang (astropy) against casacore | within 100 m/s (C7a measured 40 m/s TOPO→LSRK, [c7a-polmodels.md](c7a-polmodels.md) section 9; 100 m/s is 0.018 of a 26.1 kHz channel) |
| L6 nearest | regridded DATA, FLAG, WEIGHT_SPECTRUM, CHAN_FREQ against CASA | CHAN_FREQ within 1 Hz (explicit grid); values exact on every row-channel where both pick the same input channel; picks that differ (expected near half-channel boundaries, about 2 × 0.018 ≈ 4 % at most) counted and ≤ 5 % |
| L6 linear | same | DATA within 0.05 × channel rms (a 0.018-channel shift on noise-like data); FLAG exact |
| L7 | residual after the fit against `uvcontsub` fitorder 1 | max \|Δ\| ≤ 1e-4 × per-channel rms |
| L8 dirty, PSF | per-channel dirty cube and PSF against WSClean 3.7 | within 3e-7 (G3 class B, [g3-spectral.md](g3-spectral.md)) |
| L8 clean | per-channel residual and restored cube | G3 class D: difference within the bound set by the single-channel GeMClean-WSClean gap |
| L12 | line cube against contsub (seed fixed) | max \|Δ\| ≤ 1e-3 × rms |
| T | integrated flux of injected sources (R against truth, O against truth) | median R/O ratio 1 ± 0.05; centroid within 0.25 channel |
| cost | wall time and peak memory, R and O, on the same host under the heavy lock | recorded; no claim at this gate |

Also read, not gated: the MIGHTEE DR1 L2 cube inside the pointing's primary beam (per-channel rms
ratio, flux of DR1 sources); a different reduction, so a cross-check only.

**Pre-gate L-0, zero download, runs in CI:** on the public fixture with simulated lines
(`rang.simtruth_ms`), L5-L7 against analytic truth (a regrid of a known line by a known velocity,
a polynomial continuum removed to 1e-6) on Windows and Linux. CASA parity on the fixture in the full
local check.

Not waiting on tape: arms R, O and T need no real HI, so L-1 can first run on a calibrated MS
already on disk (E2-N or ESO 137-006, 4k channels) with injected lines, and the MIGHTEE 32k cut then
confirms on real 32k data.

## 7. Where rang could beat the state of the art (v0.8.0, each a propose-and-measure)

| Candidate | Comparator | Matched-cost metric | Why plausible | Why it may fail |
| --- | --- | --- | --- | --- |
| S1. One pass for L5+L7+L6: subtract, fit and regrid in one read, no intermediate `_mst.ms` | CARACal's `sumcols` + `mstransform` (writes a full MS copy) | wall time and bytes written on the gate cut, labelled as an engineering speed-up; output equal to R's step-by-step path | removes one full read and write of a 32k MS; per-row work is small | I/O may not dominate once Crystalball-style prediction is counted |
| S2. Cube imaging throughput and memory | WSClean 3.7 `-channels-out` per channel, `-j` matched | channels per core-hour and peak memory at equal per-channel rms (L8 tolerance) | channel-batched gridding shares row reads and uvw; GeMClean already beats WSClean at `-j16` | GeMClean is 2.0-2.5 × slower at `-j1` and 6.7-8.4 × the memory today ([v5-obit.md](v5-obit.md)); must close that first |
| Q1. Continuum subtraction quality | uv model + uvlin + imcontsub (CARACal, MHONGOOSE); image-plane filters (MIGHTEE, LADUMA) | residual continuum rms in line-free channels within 5′ of the 10 brightest sources; injected HI flux recovery | no published matched comparison on MeerKAT; uvlin is only exact at the phase centre (casadocs); CHILES (arXiv:2504.02100) finds uvcontsub artefacts beyond the first null | the surveys' three-stage recipe may already reach the noise |
| Q2. Doppler correction in the gridder (each row gridded at its exact barycentric frequency; no resampled MS) | CARACal's nearest-neighbour regrid (up to ±½ channel jitter over a track) | injected line profile fidelity (centroid, width) and noise per channel | removes resampling; tclean does on-the-fly regridding, so this is parity with tclean and a gain over the WSClean chain | gain may be below the noise at 26 kHz channels |

Not claimed as novelty: the ports L0-L13 (parity), source finding (SoFiA-2 plus an ML vetter is the
state of the art: WALLABY arXiv:2409.11668, SDC2 arXiv:2303.07943), u=0 flagging (MHONGOOSE has it).

## 8. Owner decisions

1. **D1, data.** MIGHTEE COSMOS (verified public, oracle cubes, faint HI) as the gate set, with an
   archive search for a public MHONGOOSE or ESO 302-G014 block as a bright second set. **Owner action:**
   log in to the SARAO archive, check which COSMOS block is online, and request a restage if none is
   (weeks).
2. **D2, SoFiA-2.** (a) call it as an external binary (GPL-safe; Linux and WSL only, not native
   Windows), (b) clean-room smooth+clip masks in Rust (MIT, Windows) and SoFiA-2 for catalogues and as
   oracle, or (c) both. Recommended: (b).
3. **D3, the CARACal comparator.** Arm C as shipped (CASA 5.8.0, WSClean 3.6) or only the modern
   oracle chain O. Recommended: gate on O, read C (ties to O4 of the `meerkat-survey` note).
4. **D4, roadmap.** v0.7.0's goal is now "instead of CARACal, continuum and line". Keep multi-node
   (#4) and MSv4 (#5) on v0.7.0 or move them to a later milestone.
5. **D5, licence of derived products.** MIGHTEE DR1 cubes are CC BY-NC 4.0: fine as an oracle, not to
   be redistributed in the repository.

### Decided 2026-12-09 (owner: "follow your recommendations")

- **D1:** data as recommended (MIGHTEE COSMOS as the gate set, a bright second set searched for). The
  coordinator asks the owner before any SARAO archive request or restage; none has been made.
- **D2:** option (b). Clean-room smooth+clip 3-D masking in Rust (MIT, Windows; #212); SoFiA-2 kept as
  the catalogue tool and as the oracle for the masks.
- **D3:** gate L-1 (#192) on the modern chain O (CASA 6.7.6 + WSClean 3.7); CARACal as shipped (arm C)
  is read, not gated. (For continuum the gated comparison is against CARACal as shipped; see
  [roadmap.md](roadmap.md), owner decisions 2026-12-09.)
- **D4:** v0.7.0 split; multi-node (#4) and MSv4 (#5) moved to v0.9.0. All 14 line issues filed on
  v0.7.0 and the four labelled ones (#135, #166, #168, #171) stay on v0.7.0; #221, #222, #224, #226
  stay on v0.8.0.
- **D5:** MIGHTEE DR1 cubes are oracle-only and are not put in the repository.

## 9. Issues

Filed 2026-12-09, all with `area: spectral-line`, an area and a kind.

| Issue | Step | Milestone | Labels |
| --- | --- | --- | --- |
| #192 | gate L-1 and pre-gate L-0 | v0.7.0 | imaging, correctness |
| #194 | L0 MVF with a channel range | v0.7.0 | io, usability |
| #196 | L1, L2 line-safe flagging, Galactic HI on calibrators | v0.7.0 | flagging, quality |
| #198 | L3 u=0 flagger | v0.7.0 | flagging, quality |
| #200 | L4 model at native channels | v0.7.0 | imaging, correctness |
| #202 | L5 uv model subtraction | v0.7.0 | calibration, usability |
| #204 | L6 Doppler regrid | v0.7.0 | io, correctness |
| #206 | L7 uv polynomial | v0.7.0 | calibration, correctness |
| #208 | L8 cubes within the memory limit | v0.7.0 | imaging, usability |
| #210 | L8 3-D FITS masks | v0.7.0 | imaging, correctness |
| #212 | L9, L14 smooth+clip masks, SoFiA-2 | v0.7.0 | imaging, usability |
| #214 | L12 image-plane contsub | v0.7.0 | imaging, quality |
| #216 | L13 cube QA | v0.7.0 | imaging, usability |
| #218 | line stage in `rang-core run` | v0.7.0 | imaging, usability |
| #221 | S1 one pass (code 2026-12-15: `line.doppler.one_pass`, off by default, output MS equal to the step-by-step path in tests; not timed) | v0.8.0 | io, speed |
| #222 | S2 cube throughput | v0.8.0 | imaging, speed |
| #224 | Q1 continuum subtraction quality | v0.8.0 | imaging, quality |
| #226 | Q2 Doppler in the gridder | v0.8.0 | imaging, quality |

Existing issues given the label and a comment, not refiled: #171 (L10 cube FITS), #166 (L11 pb),
#135 (L17 several MSs), #168 (L16 mosaics). Linked from #208: #32, #71, #133, #157. Bandpass
smoothing stays #91. L15 and L18 are not filed (Later).

## 10. For the coordinator

- First gate: L-1 (#192), pre-gate L-0 in CI; it can start on an MS already on disk with injected
  lines, then the MIGHTEE COSMOS 32k cut.
- Owner decisions D1-D5 taken 2026-12-09 (section 8). D1 still needs an archive login and probably a
  restage (weeks): ask the owner first.
- The roadmap's v0.7.0 section carries the new goal and these issues (2026-12-09).
- Nothing runs; no host time booked.
