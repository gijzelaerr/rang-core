# MeerKAT ecosystem: what rang can absorb, replace or improve

2026-12-09, branch `meerkat-survey` from `main` `b51bec72`. Desk survey: nothing built, run or
downloaded. **Status: proposed.** Every rating, size and ranking below is a proposal. The owner asked:
"What else MeerKAT-related can we absorb, replace or improve?"

This note gives deltas only. Licences, formats and PORT/DEPEND/ORACLE verdicts for KERN-10, CASA and
CARTA are in [ecosystem-survey.md](ecosystem-survey.md) (2026-10-30). The CASA-task inventory is in
[v8-open-casa.md](v8-open-casa.md) (2026-11-12). Time series is scoped in
[bf-timeseries-scope.md](bf-timeseries-scope.md) and [v1-timeseries-scope.md](v1-timeseries-scope.md).

## 1. Answer in numbers

- **CARACal 1.2.2 has 14 workers** (2026-11-26). Against rang, 3 are covered (getdata, crosscal,
  mask), 8 partial (obsconf, prep, flag, polcal, polimg, selfcal, ddcal as a library, mosaic as an
  example script) and 3 missing (transform, line, inspect).
  - In the shipped `meerkat-defaults.yml`, three enabled workers have no rang equivalent: `transform`
    (split with calibration on the fly), `inspect` and `line`.
  - The full-Stokes config adds the `polimg` products and the polcal strategies to the gaps.
- **CARACal 1.2.2's selfcal solver is CubiCal or MeqTrees, not QuartiCal.** The schema enum is
  `["meqtrees", "cubical"]`, and no worker or schema mentions QuartiCal.
  - #65's arm O ran CARACal's settings by hand with QuartiCal 0.2.7 ([selfcal-caracal-65.md](selfcal-caracal-65.md)
    section 3.3). That is a fair DI comparator, but it is not "CARACal as shipped".
  - CubiCal 1.6.4 (GPL-2.0, last release 2023-06-06) has never been run against rang: QuartiCal
    `delay_and_offset` has stood in for it since C1 owner decision 1 ([a0-acceptance.md](a0-acceptance.md),
    [c5-selfcal.md](c5-selfcal.md)), and E3's CARACal arm was never measured.
- **Largest missing science area: spectral line (HI).** Its parts are Doppler regridding,
  `uvcontsub`/`imcontsub`, cubes, SoFiA-2 and `sunblocker`.
  - `meerkat-defaults.yml` enables it, and three MeerKAT LSPs (MHONGOOSE, MIGHTEE-HI, LADUMA) rely on it.
  - The owner ruled it out on 2026-11-12 ([v8-open-casa.md](v8-open-casa.md) section 8.1, decision 7:
    "out for now"). Section 8 lists it as decision O1.
- **Licences of the upstreams in sections 2-4:**
  - 18 are permissive (MIT, BSD-3, BSD-2 or Caltech BSD-style), so code may be reused with its notice;
  - 20 are GPL or AFL, so a port is clean-room, or a GPL module like `rang/mask.py` (breizorro).
- **Where rang could plausibly beat the state of the art at matched cost** (section 7): one new
  candidate, DD solve and imaging against DDFacet + killMS (item 9, research, L). It sits beside the
  roadmap's existing v0.8.0 comparisons (#65, #24). Nothing in rang's record so far shows a
  matched-cost win:
  - #65 is a LOSS at tier 2;
  - GeMClean is faster than WSClean at `-j16` (S1 158 against 224 s, pilot 823 against 1,032 s), but
    takes 2.0-2.5 × its wall time at `-j1` and 6.7-8.4 × its peak memory ([v5-obit.md](v5-obit.md));
  - F2-F8 are outcome F.

## 2. CARACal 1.2.2 workers against rang

Sources:
- the workers at tag v1.2.2 (<https://github.com/caracal-pipeline/caracal/tree/v1.2.2/caracal/workers>);
- the schemas and sample configurations at the same tag, read 2026-12-09.

Cab counts are `cab/<name>` occurrences per worker file. "Shipped" means enabled in
`meerkat-defaults.yml` (D), `meerkat-continuum-defaults.yml` (C), `meerkat-fullStokes-continuum-defaults.yml`
(S) or `meerkat-polcal-strategies.yml` (P).

| Worker | What it runs (cab × count) | Shipped | rang, 2026-12-09 | Mark |
| --- | --- | --- | --- | --- |
| getdata | locate MS | D C S P | `data.ms` | covered |
| obsconf | `casa_listobs`, `msutils`; field roles from scan intents (`utils.categorize_fields`, `obsconf_worker.py` line 219), `owlcat_plotelev`, `casa_plotms`, `sunblocker` (Sun distance) | D C S P | `rang-core listobs` (V8a, CASA parity). Field roles are written by hand in the config: there is no detection from `STATE.OBS_MODE` intents, and no elevation plot | partial |
| transform | `casa_mstransform` × 4, `casa_applycal` × 2, `casa_fixvis`, `casa_concat`, `casa_listobs` | D C S P | in-memory selection and averaging only; MSv2 ↔ MSv4 converter; **no split or average to a new MS, no on-the-fly calibration into a new MS, no concat or phaseshift** | **missing** |
| prep | `casa_script` (initweights) × 2, `casa_fixvis` × 2, `casa_clearcal`, `msutils` | D C S P | `data.write_weights` (bit-identical to CASA `initweights`, #48). No `clearcal` or `fixvis` command | partial |
| flag | `casa_flagdata` × 11, `autoflagger` (AOFlagger), `tricolour`, `rfimasker`, `politsiyakat_autocorr_amp`, `rfinder`, `flagstats` | D C S P | Tricolour 0.2.1 port; fixed `flagdata` modes at CASA parity (V8b); `flag.known_rfi: meerkat_l` (off by default); tfcrop refused (V8d null). **D and C use AOFlagger `firstpass_QUV.rfis`, not Tricolour**: rang has the SumThreshold kernel only ([a-flag-aoflagger.md](a-flag-aoflagger.md)) | partial |
| crosscal | `casa_gaincal` × 3, `casa_bandpass`, `casa_fluxscale`, `casa_setjy`, `casa_applycal`, `casa_flagdata`, `casa_fringefit`, `crystalball`, `simulator`, `ragavi`, `wsclean` | D C S P | K, G, B, F, setjy (SR2016, PB2010, Baars, manual, lsm via the predictor), apply. Orders `KGBAKGB`/`KGAKF`: the `A` step is CASA tfcrop, replaced by Tricolour (C1 O1). `fringefit` is not MeerKAT | covered (A step differs by design) |
| polcal | `casa_polcal` × 10, `casa_flagdata` × 10, `casa_gaincal` × 8, `casa_setjy` × 4, `casa_applycal` × 4, `casa_polfromgain` | S P | KCROSS, Xf, Df, Gpol; `extendflags`. **Missing: `Dflls`, `Xfparang+QU` and `polfromgain`** ([cal_pol.py](../python/rang/cal_pol.py) line 49; no `Df+QU` found in `python/rang` or `core/src` either). P's two `leakage_calib: xcal` blocks need them; its `fcal` block is covered | partial |
| polimg | `wsclean`, `spimple_imconv` × 3, `fitstool` × 2, `casa_flagdata` | S | GeMClean IQUV and joined polarisations. **No common-resolution convolution, no pb-corrected QU cubes, no RM synthesis** | partial |
| selfcal | `aimfast` × 5, `tigger_convert` × 4, `fitstool` × 4, `wsclean` × 2, `mProject` × 2, `cubical` × 2, `breizorro` × 2, `crystalball`, `pybdsm`, `sofia`, `flagms`, `calibrator` (MeqTrees) | D C S | `rang-core selfcal` (Sp, Sa, Sd; breizorro masks; `write_model`). #65 is a LOSS at tier 2, and its flux gap has been diagnosed but not closed. **Missing: `transfer_model` (predict to the unaveraged MS) as a step, and aimfast fidelity checks** | partial |
| ddcal | `ddfacet` × 4, `cleanmask` × 2, `cubical_ddf`, `catdagger`, `eidos`, `crystalball`, `msutils`, `wsclean` | none (off) | `rang.dd_facets` is library-only; DD16 is at oracle level against QuartiCal + WSClean on ESO 137-006. No config key, no direction finder (catdagger), no DDFacet/killMS comparison | partial (library) |
| mask | `casa_importfits` × 4, `casa_imregrid` × 2, `casa_exportfits` × 2, `sofia`, `montage` | none (off) | `rang.mask` (breizorro 0.2.0, pixel for pixel); FITS masks in GeMClean | covered for what is used |
| line | `msutils` × 3, `sofia2` × 2, `sharpener` × 2, `imcontsub` × 2, `sunblocker`, `mProjectCube`, `casa_mstransform` (Doppler, UVLIN), `autoflagger`, `wsclean` (cubes), `casa_clean`, `fitstool` | D | nothing: no uvsub command, Doppler regridding, `uvcontsub`, cubes, `flag_u_zeros`, `imcontsub` or SoFiA | **missing** (out of scope since 2026-11-12) |
| mosaic | MosaicQueen 2.0.2 (`stimela/mosaic_queen`): Gaussian or Mauch 2020 primary beams, `beam_cutoff` 0.1, noise cutoff 0.2, cubes | own config | `examples/gc-mosaic/gc_mosaic.py` (pbcor, Σ B I / Σ B², two synthetic tests, [gc-mosaic-tutorial.md](gc-mosaic-tutorial.md)). Not a command, not compared with MosaicQueen | partial |
| inspect | `shadems` × 2, `ragavi_vis`, `casa_plotms` | D C S P | notebook plots, `rang-core watch`. No standard diagnostic plot set in a run's report | **missing** |

Net for "use rang instead of CARACal on my MeerKAT data" (C config, Stokes I continuum):
- the blocking gaps are `transform`, AOFlagger strategy parity (or the accepted Tricolour difference),
  `inspect` and the field roles;
- for S, add the `polimg` products;
- for D, add `line`.

## 3. Other MeerKAT pipelines

| Pipeline | Version, licence | What it does | Overlap with rang | What rang lacks from it |
| --- | --- | --- | --- | --- |
| oxkat (<https://github.com/IanHeywood/oxkat>) | v0.4 2023-08-21, push 2026-11-26; GPL-3.0 | Setups `1GC` (CASA refcal, rephase the primary), `FLAG` (Tricolour or CASA), `2GC` (WSClean + CubiCal/QuartiCal), `3GC_facet` (DDFacet + killMS), `3GC_peel` (WSClean + CubiCal/QuartiCal); tools `pbcor_katbeam.py`, `identify_dE_directions.py`, `PRE_casa_average_to_1k_add_wtspec.py` | 1GC, FLAG, 2GC | peeling; dE-direction finding; 3GC in the pipeline; pbcor as a step; average-to-1k as a split. Never used as a matched baseline |
| IDIA processMeerKAT (<https://github.com/idia-astro/pipelines>) | V2.0 2022-08-16, push 2026-04-09; GPL-3.0 | CASA with MPI on Slurm (ilifu): `partition`, `flag_round_1/2` (tfcrop, rflag), `setjy`, `xx_yy_solve`, `xy_yx_solve` (polarisation), `split`, `quick_tclean`, `selfcal_part1/2`, `science_image`; ships `RACS.fits.gz` as a sky model | chain, Slurm (`rang-core spool`, Dask experimental) | `rflag`, `partition` (MMS) as split by SPW, a RACS sky model as a start model |
| polkat (<https://github.com/AKHughes1994/polkat>) | no release, push 2026-12-07; **MIT** | oxkat derivative: full-polarisation calibration and second-scale snapshot imaging; CASA, WSClean, QuartiCal in Apptainer; Slurm | full-pol calibration, light curves incl. Stokes V (#62) | nothing large; the closest comparator for #62 and P1 light curves, and MIT, so its scripts may be reused |
| SARAO SDP calibration, katsdpcal (<https://github.com/ska-sa/katsdpcal>) | no releases, push 2026-12-01; BSD-3 | real-time K, B, G on calibrator scans, plus cross-hand terms from the noise diode (`KCROSS_DIODE`, `BCROSS_DIODE`, `BCROSS_DIODE_SKY` in `pipelineprocs.py`); solutions in telstate, archived as `sdp.cal` streams; its own RFI flagging (`sdp_l1_flags`) | rang solves K, B, G and KCROSS from a calibrator | **reading the SDP solutions** (see katdal); noise-diode cross-hand phase, which rang does not have |
| katdal (<https://github.com/ska-sa/katdal>) | 0.24, 2026-11-13; BSD-3 | MVFv4 reader; `applycal.py` (products `K`, `B`, `G`, `GPHASE`, `GAMP_PHASE`); `van_vleck.py`; `mvftoms.py`. **0.24 removed mvftoms' caltable export, described as broken (#395)**, so SDP solutions reach an MS user only applied on the fly ("Default Calibrated" L1); katdal's API still reads them | `[meerkat]` extra, `rang.meerkat.open_mvf` (MK1; `van_vleck` passed through, off by default; no applycal) | SDP K/B/G as rang caltables or as a start; MVF to MS without casacore (Windows) |
| SDP continuum, katsdpcontim (<https://github.com/ska-sa/katsdpcontim>) | no releases, push 2026-12-04; BSD-3 wrapper around Obit (GPL-2.0-or-later) | Obit MFImage continuum images for every compatible observation since 2019-11; in the archive | V5: Obit MFImage is an oracle only with the settings of [v5-obit.md](v5-obit.md) section 12 | a QA comparison of a rang image against the archived SDP image of the same block |
| SDP spectral line, katsdpimager (<https://github.com/ska-sa/katsdpimager>) | PyPI 1.5, 2021-04-21; BSD-3 (GitHub NOASSERTION) | CUDA spectral-line imager; reads MS or katdal; one FITS per channel | none | line (out of scope); a BSD-3 GPU gridding reference |
| katsdpmodels (<https://github.com/ska-sa/katsdpmodels>) | 0.2, push 2024-09-16; BSD-3 | SDP model files: band masks, RFI masks, primary beams | `flag.known_rfi: meerkat_l` (LCP's bands, not SDP's mask) | reading SDP's RFI and band masks (small) |
| MeerKAT Extension correlator, katgpucbf (<https://github.com/ska-sa/katgpucbf>) | push 2026-12-08 | GPU correlator for MeerKAT+ | – | **watch:** mixed 13.5 m and 15 m dishes need per-antenna beams and refuse-or-handle logic in `rang.meerkat` |

## 4. Tools, by stage

Versions are from GitHub or PyPI on 2026-12-09. Licences flagged NOASSERTION by GitHub are taken from
[ecosystem-survey.md](ecosystem-survey.md) or from the LICENSE file.

| Tool | Version, licence | rang | Mark | Verdict |
| --- | --- | --- | --- | --- |
| Tricolour | 0.2.1 2026-04-01; BSD-3 (LICENSE) | ported, flag for flag | covered | – |
| AOFlagger | 3.5.0; GPL-3.0 | SumThreshold kernel only; `firstpass_QUV` strategy not at parity | partial | absorb, clean-room |
| QuartiCal | 0.2.7 2026-06-12; MIT | oracle; DI, `mad_flags` and DD at parity or oracle level | covered | – |
| CubiCal | 1.6.4 2023-06-06; GPL-2.0 | never compared; CARACal 1.2.2's actual solver | – | oracle only (stale; Python ceiling) |
| DDFacet | 1.0.0.0 2026-06-23; GPL-2.0 | `rang.formats.killms` reads solutions; [ddfacet-feasibility.md](ddfacet-feasibility.md) | partial | oracle for item 9 |
| killMS | 3.3.0 2026-01-29; GPL-2.0 | as DDFacet | partial | oracle |
| pfb-imaging | PyPI 0.0.11 2026-07-28; MIT | #24 comparator (RML gap) | – | oracle; code reusable |
| Crystalball | 0.4.3 2025-01-29; GPL-2.0 | predictor ported in substance | covered | – |
| breizorro | 0.2.0 2025-04-24; GPL-3.0 | `rang.mask`, pixel for pixel (GPL module) | covered | – |
| PyBDSF (`bdsf`) | 1.14.1 2026-06-12; GPL-3.0 | used as an oracle ([flux-gap-65.md](flux-gap-65.md)); no finder in rang | missing in rang | oracle; port only if a gate needs a finder in the loop |
| Aegean (`aegeantools`) | 2.3.5 2025-07-28; AFL-3.0 | – | – | oracle only (AFL is GPL-incompatible) |
| aimfast (<https://github.com/Athanaseus/aimfast>) | push 2026-11-26; GPL-3.0 | – | missing | absorb, clean-room (item 3) |
| shadeMS | 0.5.5 2026-08-04; GPL-2.0-only | – | missing | absorb the plot set, clean-room (item 10) |
| ragavi | 0.5.2 2020-10-21; MIT | – | missing | reuse allowed |
| spimple (<https://github.com/landmanbester/spimple>) | 0.0.5 2025-08-11; MIT | – | missing | absorb, reuse allowed: common-beam convolution, spectral index maps |
| RM-Tools (<https://github.com/CIRADA-Tools/RM-Tools>) | 1.5.0 2026-10-21; MIT | – | missing | absorb or optional extra; oracle |
| katbeam | 0.1; BSD-3 | JimBeam default, refused at S band | covered L, UHF | – |
| EIDOS | 1.1.2 2024-01-24; GPL-3 (setup.py) | – | – | oracle (stale) |
| SARAO holography (de Villiers 2023) | data, CC BY-NC | `rang.beam_holography`, `rang.beam_compact` (#61 PARTIAL: 0.31 × JimBeam's MSD, bar 0.25) | partial | #61's open licence decision |
| EveryBeam (<https://git.astron.nl/RD/EveryBeam>) | GPL-3.0; README lists MeerKAT (model not checked) | – | – | possible oracle via WSClean `-apply-primary-beam` |
| MosaicQueen (<https://github.com/caracal-pipeline/MosaicQueen>) | 2.0.2 2025-06-23 (not on PyPI); GPL-3.0 | example script | partial | oracle; absorb clean-room (item 4) |
| Montage (<https://github.com/Caltech-IPAC/Montage>) | 8.0 2026-12-08; Caltech BSD-style | – | – | oracle for reprojection |
| SoFiA-2 | 2.7.1 2026-07-20 (GitLab tags); GPL-3.0-or-later | – | missing | line, O1 |
| sunblocker (<https://github.com/gigjozsa/sunblocker>) | push 2021-01-21; GPL-2.0 | – | missing | line, O1 |
| TraP (`tkp`, <https://github.com/transientskp/tkp>) | r6.0 2024-03-21; BSD-2 | per-source light curves only | partial | oracle for a blind image-plane search |
| codex-africanus, dask-ms, xarray-ms | 0.4.6, 0.3.0, 0.5.15; BSD-3 | predictor ported; MSv4 interop (#5) | covered | – |
| Stimela 2, cult-cargo | 2.1.4, 0.2.1; GPL-2.0, MIT | Stimela recipes, Ninja (#70) | covered | – |

Transients, kept brief (scoped in [bf-timeseries-scope.md](bf-timeseries-scope.md)):
- PTUSE (DSPSR/PSRCHIVE folding), TRAPUM (GPU FFT and acceleration search) and MeerTRAP (GPU
  single-pulse search on the TUSE cluster) all work on beamformed data, outside rang's interferometric path.
- In-repo facts are in the scope note; any version or GPU detail beyond it is **unverified** here.
- Image-plane: ThunderKAT uses TraP on snapshot images. Rang has per-source residual light curves
  (P1, Stokes V) but no blind association or variability search over an image series.

## 5. Gaps rated

Value means value for MeerKAT astronomers: H (most users, most tracks), M (a large group), L (few).
Effort follows the roadmap: S under 2 days, M under a week, L weeks.

Oracle placement:
- **sif** means the existing `rang-o-casa_6.7.6.14.sif` on WSL or nash (CASA 6.7.6, WSClean 3.7, KERN).
- **pip** means installable from PyPI or a git clone without a new container; Windows not checked except for katdal.
- **ctr** means a new Linux container on nash or WSL.

Licence route:
- **reuse** is allowed with its notice under MIT;
- **clean-room** means written from documentation and behaviour, as `cal_select.py` was;
- **GPL mod** means a translation kept in a GPL-marked module ([mit-relicense-audit.md](mit-relicense-audit.md)).

| # | Gap | Value | Effort | Oracle (where) | Upstream licence, route | Kind |
| --- | --- | --- | --- | --- | --- | --- |
| G1 | split/mstransform to a new MS: field, scan and SPW selection, channel and time averaging, `datacolumn`, apply on the fly; `concat`; `phaseshift`. rang's own chain runs without it; the written MS is for everything after rang (WSClean, DDFacet, line work, a collaborator) and cuts 4k/32k-channel volume once instead of per stage | H | M | CASA `mstransform` 6.7.6 (sif) | CASA LGPL; clean-room | absorb |
| G2 | CARACal config import and field roles from intents (`obsconf`) | H | S-M | CARACal 1.2.2 itself (ctr; Python < 3.13) | GPL-2.0; clean-room (reads YAML) | absorb |
| G3 | image QA: astrometric offsets and flux ratios against RACS, NVSS and SUMSS; residual statistics; DR; written into receipts | H | S-M | aimfast + PyBDSF 1.14.1 (ctr/pip) | GPL-3.0; clean-room | absorb |
| G4 | `pbcor` and `mosaic` commands (katbeam, Mauch 2020, holography; noise-weighted; beam and noise cutoffs; cubes later) | H | S-M | MosaicQueen 2.0.2 (git clone; not on PyPI), oxkat `pbcor_katbeam.py`, WSClean + EveryBeam (ctr) | GPL-3.0; clean-room (the maths is Σ B I w / Σ B² w) | absorb |
| G5 | SDP calibration solutions: read `sdp.cal` K/B/G into rang caltables, apply, compare with rang's own | M-H | S-M | katdal 0.24 `applycal` (pip, Windows) | BSD-3; reuse | absorb |
| G6 | MVF to MSv2/MSv4 without casacore (rang's table writer) | M | M | katdal `mvftoms.py` 0.24 (pip + casacore, Linux) | BSD-3; reuse | replace (engineering: byte identity, then a timing) |
| G7 | polcal `Dflls`, `Xfparang+QU`, `polfromgain`; noise-diode cross-hand phase as katsdpcal does (comparator only) | M | M | CASA `polcal` 6.7.6 (sif) | CASA LGPL; clean-room | absorb |
| G8 | AOFlagger `firstpass_QUV` strategy | M | M | AOFlagger 3.5.0 (sif, KERN) | GPL-3.0; clean-room or GPL mod | absorb; record a null if aoflagger#45 blocks parity |
| G9 | DD in the pipeline: config key, direction finder (catdagger-like), peeling (oxkat `3GC_peel`) | H for wide fields | L | DDFacet 1.0 + killMS 3.3 (ctr, nash), QuartiCal + WSClean facets (installed) | GPL-2.0; clean-room | absorb, then improve (section 7) |
| G10 | `inspect`: amplitude and phase against frequency, time and uv distance per field; caltable plots; in the run report | M | S-M | none needed (plots of arrays rang already gates); values spot-checked against shadeMS 0.5.5 binning | GPL-2.0-only; clean-room | absorb |
| G11 | polarisation products: common-beam convolution, RM synthesis and QU fitting, pb-corrected QU | M | S-M | spimple 0.0.5, RM-Tools 1.5.0 (pip) | MIT; reuse | absorb |
| G12 | selfcal `transfer_model`: predict the final model into the unaveraged MS | M | S | WSClean `-predict` 3.7 (sif), Crystalball | GPL; rang's predictor exists | absorb |
| G13 | blind image-plane transient search over snapshot images (η, V; association) | M (ThunderKAT) | M | TraP r6.0 (ctr: PostgreSQL) | BSD-2; reuse | absorb |
| G14 | spectral line: uvsub, Doppler regridding, `uvcontsub`, cubes, `imcontsub`, `flag_u_zeros`, sunblocker, SoFiA-2 | H for HI | L | CASA (sif), WSClean cubes (sif), SoFiA-2 2.7.1 (ctr) | mixed GPL; clean-room | absorb (owner decision O1) |
| G15 | SDP RFI and band masks (katsdpmodels) as a `known_rfi` option | L-M | S | katsdpmodels 0.2 files (pip) | BSD-3; reuse | absorb |
| G16 | CubiCal as an oracle arm for selfcal (the solver CARACal ships) | M (for the claim) | S-M | CubiCal 1.6.4 (ctr; old Python) | GPL-2.0; oracle only | oracle |
| G17 | archived SDP continuum image as a QA comparator per block | M | S | katsdpcontim products (archive; owner token) | BSD-3/GPL; no code needed | absorb (QA) |
| G18 | MeerKAT+ mixed dishes | L now | M | none until data exist | – | watch |

## 6. Already covered: do not redo

- **Flagging:** Tricolour; the fixed `flagdata` modes; `extend`. tfcrop is null and stays refused.
- **Calibration:**
  - K, G, B, F, KCROSS, Xf, Df, Gpol, setjy, apply, `initweights`, `listobs`;
  - per-term `scan`/`timerange` selection;
  - `calibrate.model.extrapolate` (#77).
- **Imaging:**
  - GeMClean against WSClean 3.7;
  - joined IQUV;
  - breizorro masks;
  - Stokes V light curves;
  - MSv4 conversion;
  - the Dask, Slurm and PBS executor (experimental);
  - Stimela Ninja;
  - the MCP server.
- **Beams:** katbeam (L, UHF); holography reader; compact beam (PARTIAL, code only).
- **Closed nulls not to reopen by this list:** gain-TV flagging, pointing, F2-F8, tfcrop,
  warm start, wide masks, the lattice, pinpoint.

## 7. Where rang could beat the state of the art at matched cost

The default verdict is **no demonstrable edge**:
- a port against CASA is parity, not novelty;
- G6 (MVF ingest) is an engineering speed-up against `mvftoms.py`, labelled as such.

One new candidate is plausible enough to scope with propose-and-measure. It joins the roadmap's
v0.8.0 comparisons, which stay as they are: #65 (selfcal against CARACal), #24 (CLEAN against
regularised and learned imagers, pfb-imaging as comparator), #20 and #44-#46.

| Candidate | Comparator (SOTA) | Matched-cost metric | Why plausible | Why it may fail |
| --- | --- | --- | --- | --- |
| I1. DD solve and imaging in one process, beam in the facet model (G9 after absorb) | DDFacet 1.0 + killMS 3.3 (oxkat `3GC_facet`), QuartiCal 0.2.7 + WSClean 3.7 facets | rms and DR in annuli around off-axis sources; flux of injected sources; core-hours and peak memory at equal settings | DD16 already reads parity with QuartiCal + WSClean (ρ 0.994, 0.997); no MS round trip between solve and image | DD4-DD15: off-axis solves do not converge at short intervals; GeMClean is 2.0-2.5 × WSClean at `-j1`; #65 LOSS |

Considered and demoted to absorb: primary-beam correction from interpolated holography (G4).
- #61 found full-cube interpolation 3-5 × better in MSD than either compact model on held-out blocks.
- But interpolating beam cubes is existing practice: codex-africanus `beam_cube_dde`, and the FITS
  beam cubes of DDFacet and Cattery ([ecosystem-survey.md](ecosystem-survey.md)). EIDOS 1.1.2 and the
  GAMBIT model (arXiv:2611.26713, no code released) are the strong baselines.
- So it is parity work under G4 unless a new element is named. Shipping coefficients waits on #61's
  open licence decision.

Not proposed as novelty:
- visibility-plane joint mosaicking: Trehaeven et al. 2025 (arXiv:2512.16440) already did it on
  MeerKAT, and no code was found;
- spectral-line continuum subtraction;
- an in-rang source finder.

## 8. Owner decisions

Settled already, so not asked again:
- **GPL upstreams** (AOFlagger, aimfast, MosaicQueen, shadeMS, DDFacet, killMS) are ported
  clean-room by default, as `cal_select.py` was on 2026-12-08, in line with the MIT aim.
- **CC BY-NC holography coefficients** are #61's open decision.

Open:
1. **O1, spectral line.** Out since 2026-11-12 (V8 decision 7, "out for now"). The `line` worker is
   enabled in CARACal's default MeerKAT config, and HI LSPs depend on it.
   - Reopen as a scoped note for v0.9.0 or later, or keep it out and say so in `docs/limits.md`.
2. **O4, the CARACal comparator for v0.7.0.** Choose one:
   - CARACal 1.2.2 as shipped (CubiCal, AOFlagger `firstpass_QUV`), which needs G16;
   - the QuartiCal stand-in that C1 and #65 use.

   "Use rang instead of CARACal" reads differently against each.
3. **O5, roadmap.** Reframe v0.7.0 around items 1-8 below, with multi-node #4 and MSv4 #5 kept, or
   move G1-G8 to their own release.

## 9. Ranked top 10

| Rank | Piece (gap) | Done when | Release goal |
| --- | --- | --- | --- |
| 1 | `rang-core split` (G1) | CARACal `transform`'s shipped uses (calibrator and target split, average, apply on the fly) write an MS that equals CASA `mstransform` 6.7.6: FLAG exact, DATA and WEIGHT_SPECTRUM within a frozen tolerance on S1-S3 and a LUNO cut | v0.7.0 (instead of CARACal) |
| 2 | CARACal config import and field roles from intents (G2) | every key enabled in the four shipped MeerKAT configs is mapped or refused by name, field roles equal `utils.categorize_fields` on E2-N, ESO 137-006 and the UHF and S blocks, and `meerkat-continuum-defaults.yml` on E2-N reads against CARACal under O4's comparator with frozen tolerances | v0.7.0 |
| 3 | `rang-core qa` (G3) | on ESO 137-006 and E2-N, astrometric offsets and flux ratios against RACS equal aimfast and PyBDSF 1.14.1 numbers within a frozen tolerance; the JSON goes into receipts and MCP | v0.7.0 |
| 4 | `rang-core pbcor` and `mosaic` (G4) | on the Galactic Centre tutorial pointings, output equals MosaicQueen 2.0.2 for the same beam within 1e-5 relative, and `pbcor` equals oxkat `pbcor_katbeam.py` | v0.7.0 |
| 5 | SDP calibration solutions (G5) | rang's applied DATA equals katdal 0.24 `applycal` on an archive cut within 1e-6; rang's K/B/G against SDP's recorded per block | v0.7.0 |
| 6 | MVF to MS/MSv4 natively (G6) | output byte-identical to `mvftoms.py` 0.24 on the MK1 synthetic archive and a real cut, also on Windows; a timing on a cut, labelled as such | v0.7.0 (MSv4) |
| 7 | polcal strategies (G7) | `Dflls`, `Xfparang+QU` and `polfromgain` at C6's classes against CASA 6.7.6 on P's two `leakage_calib: xcal` blocks | v0.7.0 |
| 8 | AOFlagger `firstpass_QUV` (G8) | FLAG agreement with AOFlagger 3.5.0 at a frozen tolerance on a dev cut, or a recorded null | v0.7.0 |
| 9 | DD in the pipeline, then I1 (G9) | `selfcal.dd` runs from the config with a direction finder; the frozen comparison against DDFacet 1.0 + killMS 3.3 and QuartiCal + WSClean facets is read once | v0.8.0 (beat SOTA) |
| 10 | `inspect` report (G10) | every plot CARACal's `inspect` makes by default has a rang equivalent in the run report, from core arrays | v0.7.0 |

Next after these: G11 (polarisation products), G12, G13, G16 (needed for O4 if "as shipped"), G17,
G15, G14 (after O1).

## 10. For the coordinator

- Desk survey only, no host time. Sources: CARACal v1.2.2 worker, schema and sample files fetched raw
  on 2026-12-09, plus the GitHub and PyPI APIs and the GitLab tags API (SoFiA-2).
- Unverified, from memory or secondary sources:
  - the internals of TRAPUM, MeerTRAP and PTUSE;
  - EveryBeam's MeerKAT model (only the README entry was read);
  - the CARACal cab counts (a grep of `cab/<name>` strings, so each conditional branch counts once);
  - which SDP image products survive an archive restage.
- Items 1-8 are engineering or parity (ordinary checks, `AGENTS.md`); item 9 (I1) needs the
  propose-and-measure route.
