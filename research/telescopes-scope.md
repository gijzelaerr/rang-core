# Other telescopes: LOFAR, VLA, WSRT/Apertif and comparators, a scoping note

Written 2026-12-09 on branch `telescopes-scope` from `main` `b51bec72`, for the
owner's question "Can we start adding LOFAR support, or other arrays such as the
VLA or Westerbork?". Builds on [v7-lofar-scope.md](v7-lofar-scope.md) (V7,
2026-11-11), [v6-vlbi-scope.md](v6-vlbi-scope.md), [roadmap.md](roadmap.md)
("Later": #16 LOFAR, #17 VLBI, #19 beamformed) and [vision.md](vision.md)
section 2.

**Status: proposed; nothing built, downloaded or measured.** Facts are marked
*(O)* opened and read on 2026-12-09 (page, repository API or an HTTP HEAD for a
file size), *(S)* search summary only, *(R)* from recall, not checked.

## 1. Answer in five lines

1. **Yes, for LOFAR, as a gate behind a sibling module.** AGENTS.md forbids
   generalising before a second telescope's data and oracle are in hand; a gate
   is how they get in hand. `rang.lofar` next to `rang.meerkat`, no change in
   `core/` until the gate passes.
2. **First gate L0:** LINC's own CI data, real HBA calibrator, **13.9 MB**, no
   login *(O)*, with LINC's control results (**0.30 MB**; LINC's CI compares
   its `cal_solutions.h5` soltabs against them *(O: checker script; tarball
   contents not opened)*); oracle DP3 6.6.0 DDECal, already installed for DF-IO.
   L0 (read + DI solve) **S**; the LINC calibrator chain end to end **L**.
3. **VLA second:** data and oracle are in hand (3C391, 3.27 GB, no login, CASA
   as installed), but it forces the one real core change: the circular basis
   (RR/LL), now refused in `inspect_ms`. V0 (3C391 calibrators through the
   CASA guide's chain, one spw) **M**; the `hifv` pipeline end to end **L**. The
   same work serves uGMRT bands 2-4 and V6's VLBI.
4. **Westerbork/Apertif: no.** Surveys planned to end at the end of 2021 *(S)*;
   visibilities are on tape, by helpdesk request, best effort *(S)*; Apercal last
   released 2021-05-26 (v2.7) *(O)*. No data in hand, small and shrinking user
   base.
5. **ASKAP, uGMRT, MWA: comparators**, not gates now (section 5).

## 2. The boundary today (where MeerKAT specifics live)

| Where | What is MeerKAT-specific | What a second telescope hits |
| --- | --- | --- |
| `python/rang/meerkat.py` (838 lines) | MVF/katdal loader (`MvfLoader`, `open_mvf`), `BANDS_HZ` (L, UHF, S), `band()`, `katbeam_model()`, known-RFI lists (`KNOWN_RFI_L_*`), native flag bits, synthetic MVF writer, array reference position | nothing: it is only called for MeerKAT data; a sibling `rang.lofar` / `rang.vla` holds the equivalent tables |
| `core_pipeline.scope_warnings` | warns when `OBSERVATION.TELESCOPE_NAME` does not start with `MEERKAT` and when channels fall outside L band; **warns, does not refuse** ("so that other telescopes (LOFAR) can be tried") | every LOFAR, VLA, MWA MS gets two warnings; runs proceed |
| `core_pipeline.inspect_ms` (W4 refusals) | refuses circular correlations (CORR_TYPE 5-8, "MeerKAT's linear feeds only"); refuses more than one data description; refuses a single correlation | **VLA, uGMRT bands 2-4, VLBI**: refused (circular). **VLA**: 16-64 spectral windows refused. **LOFAR**: one MS per subband, each single-window, so not refused, but 20-244 MSs per observation and no multi-MS input |
| `core/src/ms.rs` | reads Standard, Incremental, TiledShape, TiledColumn storage managers; refuses others, Dysco named | **LOFAR LTA after 2018: Dysco refused** (V7); raw correlator output in LofarStMan also refused *(R: LofarStMan is the raw format)* |
| `cal_pol.py` (line 233) | polarisation terms (Xf, Df, KCROSS) for linear feeds only | circular needs R-L phase and leakage in the circular basis |
| `core_flag.py`, `python/rang/data/` | Tricolour 0.2.1 static masks `4k_lband_meerkat`, `4k_uhfband_meerkat`; `flag.known_rfi: meerkat_l` | LOFAR needs AOFlagger's LOFAR strategy (V7: not yet run); VLA its own RFI list |
| `beams.py` | katbeam (JimBeam) only; `beam_compact`, `beam_holography` MeerKAT holography | LOFAR station beam (EveryBeam), VLA/ASKAP/MWA beams |
| `core_config.py` | `feed_angle_rotation` (MeerKAT: -90 deg), refant rules from CARACal | per-telescope defaults |
| `fluxstd.py` | Perley-Butler 2010 (3C48, 3C138, 3C147, 3C196, 3C286, 3C295), Perley-Butler 2017, Baars, Stevens-Reynolds 2016; Reynolds 1934-638; CARACal 0408-65 | **VLA covered** (PB2017 is the VLA standard). LOFAR's Scaife & Heald 2012 not found by grep |
| `core/src/gemclean/` | one field per image (`input.rs` field selection); simulated arrays use 13.5 m dishes and `data/meerkat.itrf.txt` | **VLA 3C391 is a 7-field mosaic**: image one pointing or the calibrators; LOFAR wide field needs the station beam for science, not for a calibrator gate |

## 3. Comparison

### 3.1 What differs from MeerKAT

| | LOFAR (LBA 10-90 MHz, HBA 110-240 MHz) *(R)* | VLA/JVLA (1-50 GHz; P band 230-470 MHz) *(R)* | WSRT/Apertif (DR2 images 1292.5-1430 MHz *(S)*) |
| --- | --- | --- | --- |
| Feeds | linear dipoles (XX..YY), as MeerKAT | **circular** (RR, RL, LR, LL) *(O: 3C391 guide)* | linear, phased-array feed, 12 dishes, 40 compound beams *(R)* |
| Beam | station beam = element (Hamaker, OSKAR, LOBEs for LBA) x array factor, time-variable on the sky; EveryBeam 0.9.1 *(O tag)* | 25 m dish, Airy-like PB, CASA `vlapb` / AW-projection for VLASS *(R)* | PAF compound beams, measured by drift scans *(R)* |
| Ionosphere, DD | dominant: TEC (phase ~ 1/nu), differential Faraday rotation, DD screens; A-team demixing (V7) | minor above L band; P band and VLASS wide fields need DD/AW-projection *(R)* | minor at L band |
| Data | one MS per 0.195 MHz subband; Dysco since 2018; LofarStMan raw; LTA staging needs an account (V7) | SDM/BDF in the archive, MS on request; online flags, switched power, antenna-position corrections *(S, R)* | MS per compound beam (ALTA) *(S)* |
| Changes in rang | `rang.lofar` (tables, refant CS-stations, flux standard); multi-MS input or DP3 concatenation on the oracle side; TEC and rotation terms, H5parm soltabs (V7 section 3); later Dysco reader, EveryBeam, demixing | **circular basis** across `inspect_ms`, `cal_pol`, flagger polarised intensity, Stokes I from RR+LL, apply, GeMClean; multi-spw (lift one-DDID refusal); `rang.vla` (online flags, gencal antpos, requantizer gains); SDM import stays on the oracle side (`importasdm`) | multi-beam per observation; Apercal semantics |

### 3.2 Data, oracle, effort, users, licence

| | Smallest public data for a first gate | Oracle; runs where | Gate effort | Users | Reference code licence |
| --- | --- | --- | --- | --- | --- |
| **LOFAR** | **LINC CI set**: `test_data.tar.gz` 13,922,534 B (HBA; LINC's calibrator job names 20 subband MSs of L667520, plus target), `test_data_lba.tar.gz` 170,441,441 B (L812566), `results_calibrator.tar.gz` 303,778 B, all last modified 2026-11-06, no login *(O)*; stations, times and channels per MS not checked (about 0.7 MB per MS compressed, so heavily cut). Fallback real data: AWS `s3://lofar-elais-n1` (LC2_024, 11 x 8 h ELAIS-N1 runs with calibrators; files `*_uv.MS.tar` of 0.57-0.61 GB and `*_uv.MS.dppp.tar` of 5.05 GB per subband; which observation IDs are calibrators not checked; anonymous, "LOFAR data in the public domain", ILT acknowledgement) *(O)*. Simulated with truth: Edler et al. HBA calibrator 3.1 GB, CC BY 4.0 (V7) | DP3 6.6 (2026-05-07) DDECal and LINC v5.2.1 (2026-10-08) *(O tags)*; Linux only; DP3 in `rang-formats-oracle:20261030`; LINC ships a Dockerfile *(O)*; WSL or nash | **L0: S** (2-3 sessions). V7 piece 1 (TEC, rotation, Edler truth): M (4-6). LINC calibrator chain end to end: L. Target with DD imaging (Rapthor, ddf-pipeline): L | large: LoTSS, LOFAR-VLBI, LBA surveys, cosmic dawn; LOFAR 2.0 large programmes nominally 2026-2030 *(S)*; owner's own LOFAR history and ASTRON contacts | LINC **Apache-2.0**; DP3, EveryBeam, IDG **GPL-3.0**; Rapthor GPL-3.0-or-later (v2.2 2026-10-19, v3.0b1 2026-11-16); DDFacet, killMS, ddf-pipeline **GPL-2.0**; Dysco GPL-3.0; facetselfcal no licence *(O, repo APIs)* |
| **VLA** | **3C391 CASA guide MS**: `3c391_ctm_mosaic_10s_spw0.ms.tgz` 3,271,507,505 B, no login *(O)*; C band spw 0, 4599 MHz, 64 x 2 MHz, 10 s, D config 2010-04-24, 3C286 flux/bandpass, J1822-0938 gain, 3C84 pol (unused), 7 mosaic fields; already split to one spw and shadow-flagged *(O)*. Archive: non-proprietary data downloadable anonymously; proprietary 12 months (24 from 26A) *(S)* | CASA 6.7.6.14 as pinned (`rang-o-casa`, [o-casa.md](o-casa.md)) running the guide's manual steps (`gencal`, `gaincal`, `bandpass`, `fluxscale`, `applycal`, `tclean`); the `hifv` pipeline (2025.1.0.32 with CASA 6.6.6-17 per NRAO's history page *(S)*) only for a later gate; Linux | **V0: M** (circular basis is the work; data and oracle ready). Multi-spw: +M. `hifv` parity, VLASS: L | large US community; VLASS; the most used cm-wave array. Owner rule: CASA and NRAO archive as oracle and data only, never reports or contributions | CASA: the files rang's ports read are GPL-2.0-or-later (`Calibrater.cc`) or LGPL-2.0/2.1-or-later (the VisCal family, casatools, casatasks), compatible with rang's GPL-3.0-or-later ([e5-final.md](e5-final.md) F-05); for an MIT aim, behaviour and documentation only ([mit-relicense-audit.md](mit-relicense-audit.md)) |
| **WSRT/Apertif** | Apertif DR1/DR2 calibrated and raw visibilities **on tape**, "access can be requested via the helpdesk", best effort *(S)*; images and cubes online, DR2 CC BY 3.0 *(S)*. No small file found | Apercal (CASA + Miriad + Python) *(R)*; v2.7 2021-05-26, last push 2023-06-15 *(O)*; no container found | L, and no data in hand | small: surveys planned to wrap up at the end of 2021 *(S: ASTRON "Apertif survey wraps up at end of 2021")*; WSRT continues in the EVN with RT0/RT1 *(O)*; no announcement after 2021 found | Apercal **GPL-3.0** *(O)* |

## 4. Recommended order

The order rests on feeds, data in hand, user base and the vision's order, not
on effort: the end-to-end gates are L for both LOFAR and the VLA.

| Rank | Telescope | Why |
| --- | --- | --- |
| 1 | **LOFAR** | linear feeds (no basis change); data with reference solutions in 14 MB and no account; oracle installed; V7 already scoped the physics; largest user base of the three and the owner's network; LINC is Apache-2.0, so its recipe can be read and followed freely |
| 2 | **VLA** | data and oracle in hand today; the circular basis is a once-only generalisation that also opens uGMRT bands 2-4 and V6's VLBI; start only after L0 so that the second boundary module copies a working first one |
| 3 | MWA or ASKAP, as comparators | MWA: MPL-2.0 Rust tools (hyperdrive, Birli, hyperbeam) and a 12.9 MB uvfits in hyperdrive's repo; ASKAP: rang already uses RACS catalogues ([dd-flux-racs.md](dd-flux-racs.md), [racs-66.md](racs-66.md)), but its visibilities need an OPAL or CSIRO account |
| 4 | uGMRT band 5 | linear, MeerKAT-like frequencies; archive needs a NAPS login |
| - | WSRT/Apertif | not recommended (section 1, item 4) |

This keeps the vision's order (LOFAR before VLBI) and puts the VLA between
them; VLBI (#17) then reuses the circular basis.

## 5. Comparators

| | ASKAP | uGMRT | MWA |
| --- | --- | --- | --- |
| Differs from MeerKAT | 36-beam PAF, linear; third-axis (roll) mount *(R)*; CASDA MSs carry per-beam direction and correlation conventions that flint/arrakis fix before use (`fix_ms_dir`, `fix_ms_corrs`) *(R)* | bands 2-4 **circular** through a quadrature hybrid, band 5 **linear** *(S)*; band edges 120-950 and 1000-1460 MHz *(R)*; 45 m dishes; ionosphere at band 2-3 | 128 or 256 tiles of 16 dipoles, linear, 70-300 MHz *(R)*; FEE tile beam (hyperbeam); raw gpubox/MWAX + metafits, converted by Birli to MS or uvfits *(O docs)* |
| Data | RACS calibrated visibilities per beam on CASDA (project AS110), **login needed** (OPAL or CSIRO Nexus) *(S)* | GMRT online archive via NAPS, password login *(S)*; proprietary period not found | hyperdrive repo `test_files/1090008640/`: uvfits 12,870,720 B, gpubox 8,461,440 B, metafits *(O)*; ASVO: 18-month proprietary period, account needed *(S)* |
| Oracle | ASKAPsoft/yandasoft v1.5.0 (GitHub mirror archived 2022-12) *(O)*; flint (BSD-3-Clause, pushed 2026-12-08) *(O)* | CAPTURE-CASA6 v2.0.0 (2022-05-25), CASA-based *(O)*; SPAM (AIPS-based, Intema 2014) *(S)* | hyperdrive v0.10.0 (2026-11-18), Birli v0.22.0 (2026-11-17) *(O)* |
| Licence | yandasoft: CSIRO open-source licence, "variation of the BSD / MIT License" *(O)*; flint BSD-3 | CAPTURE-CASA6 GPL-3.0 *(O)*; SPAM not found | hyperdrive, Birli, hyperbeam **MPL-2.0** *(O)*: file-level copyleft, usable from an MIT project if files stay MPL |
| Why not first | data behind an account; PAF and mount quirks before any science | circular for most bands; login | uvfits reader or Birli conversion; EoR-specific community; hyperdrive is a strong Rust state of the art for DI calibration, useful later as a cost comparator |

## 6. First step: gate L0 (proposed outline, to freeze in its own note)

**Question.** Does rang-core read real LOFAR HBA calibrator data and solve the
DI diagonal and scalar-phase gains to DDECal's solution on the same model
column?

**Data.** LINC CI `test_data.tar.gz` (HBA calibrator L667520, 20 subbands) and
`results_calibrator.tar.gz` as the second reference (LINC's own CI accepts its
`cal_solutions.h5` at `np.allclose(rtol=5e-3, atol=0.7)` *(O)*, far looser than
L0's bounds, so it is a sanity reference, not the gate). Before freezing, check
*(not checked)*: stations, timeslots and channels per MS (if too few for a
meaningful p95, use one ELAIS-N1 calibrator subband instead); whether the MSs are Dysco-compressed or LofarStMan (refused by
`ms.rs`; then DP3 writes plain copies on the oracle side, as V7 proposes for
Dysco); calibrator source and LINC's model; the data's licence (the file
redirects to a personal ASTRON user directory, `users.astron.nl/dijkema/...`,
so archive a SHA-256 manifest and ask ASTRON for a stable location).

**Steps.** (1) DP3 concatenates the 20 subbands into one MS (one window), and
predicts the calibrator model into `MODEL_DATA` (with EveryBeam on the oracle
side). (2) DDECal `diagonal` and `scalarphase` with LINC's `solint`, `nchan`,
`uvlambdamin`. (3) rang-core's G solve (C2a) on the same columns, solutions out
as H5parm. (4) Compare gauge-free; apply both with DP3 `applycal`.
(5) `rang-core flag` with SumThreshold against AOFlagger's LOFAR strategy as a
side arm, no gate.

**Proposed tolerances** (V7 section 7 values): cost at convergence rang <=
DDECal x (1 + 1e-3); gauge-free phase median <= 0.5 deg, p95 <= 2 deg;
amplitude median <= 1e-3 relative; DP3 `applycal` with rang's H5parm against
DDECal's within DF-IO's 4.0e-7 bound. Engineering gate (parity, no science
claim), so it merges on these checks without a full-size run.

**Code.** `python/rang/lofar.py` (subband list, refant rules for CS stations,
TELESCOPE_NAME check, LINC parameter names); a `scope_warnings` branch that
names LOFAR and the gate instead of the generic warning; nothing in `core/`.
About 300-500 lines and 2-3 agent sessions; heavy-lock time minutes.

**After L0.** V7 piece 1 (TEC, rotation+diagonal, Edler truth), then the LINC
calibrator chain (polalign, Faraday rotation, bandpass, clock/TEC separation in
losoto), then the station beam (EveryBeam decision, V7 decision 3).

## 7. Owner decisions

1. **Start L0 now** as research on shared slots, with shipping left on
   "Later" (#16); or pull LOFAR into a release (v0.7.0 has formats in scope).
2. **Downloads:** LINC CI sets, 14 MB HBA (+170 MB LBA, +1 MB results), into
   `D:\rang\lofar`; later Edler HBA calibrator 3.1 GB (V7). VLA 3C391 3.27 GB
   when the VLA starts.
3. **ASTRON:** ask for a stable home and licence statement for LINC's CI data
   and which DDECal settings LINC v5.2.1 pins (adds to V7 decision 4). No LTA
   account needed for L0.
4. **VLA after L0:** accept the circular-basis generalisation in `core/` (the
   first change outside a boundary module), gated on 3C391 against CASA.
5. **Apertif:** confirm not pursued; ASKAP, uGMRT and MWA as comparators only,
   no accounts requested now.

## 8. Sources (read 2026-12-09)

- LINC: `git.astron.nl/RD/LINC` via GitLab API (licence Apache-2.0, tags v5.2.1 2026-10-08, v5.2 2026-09-23; `test_jobs/HBA_calibrator.json`, `.gitlab-ci.yml` download URLs `https://support.astron.nl/software/ci_data/linc/*.tar.gz`, sizes by HTTP HEAD); docs https://linc.readthedocs.io/en/stable/.
- DP3, EveryBeam, Rapthor, IDG: GitLab API on git.astron.nl (licences, tags).
- LOFAR on AWS: https://aws.amazon.com/marketplace/pp/prodview-xd7hfwxal2gwc, `awslabs/open-data-registry` `datasets/lofar-elais-n1.yaml`, bucket listing (keys and sizes only).
- LOFAR 2.0 timing: LOFAR Family Meeting 2025 observatory slides (van Haarlem), https://indico.lofar.eu/event/24/ (search summary).
- VLA: https://casaguides.nrao.edu/index.php/VLA_Continuum_Tutorial_3C391-CASA6.4.1; dataset HEAD at https://casa.nrao.edu/Data/EVLA/3C391/; https://science.nrao.edu/facilities/vla/data-processing/pipeline/pipeline-version-history and NRAO proprietary-period policy page (search summaries).
- Apertif: https://www.astron.nl/apertif-survey-wraps-up-at-end-of-2021/, https://www.astron.nl/telescopes/wsrt-apertif/, https://vo.astron.nl/browse/apertif_dr2/q, https://vo.astron.nl/apertif_dr1/q/apertif_dr1_calibrated_visibilities/form (search summaries); `github.com/apertif/apercal` (API).
- ASKAP: `github.com/ATNF/yandasoft` (LICENSE.txt, version.txt), `github.com/flint-crew/flint`; https://research.csiro.au/casda/casda-user-guide, RACS-high paper arXiv:2501.04978 (search summaries).
- uGMRT: Kale & Ishwara-Chandra 2021, CAPTURE, arXiv:2010.00196; uGMRT band 4 polarimetry arXiv:2305.04420 and arXiv:2604.06399 (feeds; search summaries); `github.com/ruta-k/CAPTURE-CASA6` (API); SPAM arXiv:1402.4889; NAPS https://naps.ncra.tifr.res.in/goa/.
- MWA: `github.com/MWATelescope/mwa_hyperdrive`, `Birli`, `mwa_hyperbeam` (API, test files); https://mwatelescope.github.io/mwa_hyperdrive/user/di_cal/tutorial.html; MWA Data Access Policy v1.3 (search summary).
- rang code: `python/rang/meerkat.py`, `core_pipeline.py` (`scope_warnings`, `inspect_ms`), `core/src/ms.rs` header, `cal_pol.py`, `core_flag.py`, `beams.py`, `fluxstd.py`, `core/src/gemclean/input.rs` at `b51bec72`.

## 9. For the coordinator

- Deliverable only; no code, data or runs. No downloads; sizes by HTTP HEAD.
- New since V7: LINC's CI data is public and tiny (V7 said "download location
  not found"), and an anonymous real-LOFAR bucket exists on AWS.
- If the owner says yes to L0: open it under #16, freeze an L0 note from section
  6 before code, fetch the 14 MB set into `D:\rang\lofar` with a SHA-256
  manifest, run DP3 in WSL or on nash.
