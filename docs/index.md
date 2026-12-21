# snelkat

```{image} logo/logo-256.png
:alt: the snelkat mark, an interferogram with one amber source
:width: 160px
:align: right
```

**Flagging, calibration and imaging for MeerKAT on one Rust core, from one
`pip install` and one command line.**

snelkat takes a MeerKAT Measurement Set from raw visibilities to a
calibrated image. It flags with Tricolour's strategies, solves CARACal's
calibration terms (K, G, B, A, F and polarisation) into CASA tables, applies
them, self-calibrates with QuartiCal's solver and images with GeMClean, a
WSClean-style imager. All of it runs on one Rust core, driven from Python
(`import snel`) and one command, `snel`.

snelkat aims to be a home for agentic radio astronomy, MeerKAT first. The PyPI
distribution is `snelkat`, the Python package and the command are `snel`, and
the imager is `gemclean`. Until version 0.6.0 the project was called rang
(PyPI `rang-core`); {gh}`CHANGELOG.md` says how to switch.

## Why use it

- **One install, no containers.** `pip install snelkat` gives one wheel per
  platform with every CPU kernel, on Linux, macOS and Windows
  ({doc}`installation`). No CASA, casacore, Singularity or Docker is needed to
  run the chain.
- **Your CARACal configuration carries over.** `snel config from-caracal`
  maps a CARACal YAML onto snelkat's configuration and names every key it
  refuses ({doc}`cli`).
- **Each port is checked against the tool it came from**, within a tolerance
  written before the run ({doc}`developer/claims`): QuartiCal's solver to
  1.4e-15, Tricolour's flags cell for cell, the casacore table writer byte for
  byte against casacore 3.8.1 ({gh}`research/e6-table-writer-final.md`), and
  ducc0's wgridder to 1e-12 of the peak away from the field edge
  ({gh}`research/df1-wgridder.md`).
- **Reproducible.** Outputs are bit-identical from 1 to 16 threads and on 1 or
  2 processes ({gh}`research/determinism-matrix.md`), every call writes a
  versioned receipt, and a run resumes where it stopped.
- **It reads and writes what you already use**: CASA calibration tables,
  QuartiCal stores, H5parm, killMS solutions, Tigger, WSClean and BBS sky
  models, CASA flag versions and MeerKAT MVFv4 archives.

## Science grade

```{important}
**Status, December 2026: a tested research tool, not an operational calibrator,
and not yet a validated replacement for CARACal.** No novelty is
claimed: the goal is better calibration and imaging at comparable cost, or
comparable quality at much lower cost, and neither has been shown.
{doc}`limits` lists what is known.
```

**Shown.** The ports reproduce their upstream tools (above).

**Speed against WSClean and CASA, not settled.** The timings on record come
from one Windows desktop with WSL 2 (glacier); a rerun on a Linux host (nash)
is planned after 0.7.0. On the real pilot GeMClean was 1.52 times faster than
WSClean on 16 threads and 1.31 times slower on one; on WSClean's own OS layer
it was level and 1.24 times slower; memory was 2.0–2.4 times WSClean's
(2026-11-10, {gh}`research/g7-defaults.md`; also
{gh}`research/wsclean38-rebaseline.md`). On two small test sets, CASA's chunked
`gaincal` G solve took 75–350 times as long as snelkat's
({gh}`research/l5c-casa-gaincal.md`).

**Acceptance on real data, not passed as frozen.**

- MeerKAT UHF runs end to end but is **not validated**: the gate is not met as
  frozen on either track; gate 4 waits for H's CARACal arm ({gh}`research/uhf-gate.md`).
- S band runs and is **not validated**: both blocks (S0, S1; 1750-2844 MHz)
  read B, three rows not met; S2-S4 not covered ({gh}`research/sband-gate.md`).
- L band on processed data (E2-A, E2-B) misses some gates. Native L-band data
  (E2-N) met 17 of 25 rows as frozen; a corrected CASA rerun, post hoc, puts
  the 3b rows within tolerance ({gh}`research/e2n-followup.md`). Gate 3c
  (GeMClean against WSClean) stays a limitation: a simulation does not
  reproduce the difference ({gh}`research/gate3c-attrib.md`).
- Against CARACal's shipped strategy (E3), E2-B is measured: 6,926 s for
  CARACal, 6,195 s for snelkat. E2-A has no recorded result.

**Against CARACal as shipped (the v0.7.0 gate,
[#430](https://github.com/gijzelaerr/snelkat/issues/430)): read in part.**
The protocol and every reading are in {gh}`research/caracal-compare-430.md`.
0.7.0 ships with this comparison partial and does not claim to replace CARACal;
the missing rows are
[#605](https://github.com/gijzelaerr/snelkat/issues/605), for v0.8.0.
Each row compares snelkat with CARACal 1.2.2 and with a WSClean 3.7 + QuartiCal
0.2.7 stand-in, within bounds frozen before snelkat's result.

| Row | Reading |
| --- | --- |
| R0s, a UHF selfcal and imaging cut (development row) | Comparable with CARACal and with the stand-in on every measure, with GeMClean's opt-in `-major-iteration-mode single` (WSClean 3.6's behaviour, which CARACal ships): residual rms 0.996, flux 1.001, image difference 0.083σ against CARACal. With the default `dual`, **not comparable**: residual rms 1.040, flux 0.725; faint flux stays in the residual, as with WSClean 3.7's default. `single` was read after `dual` (post hoc); the planted-source test failed in `dual` and was not rerun. |
| Cost, on R0s | snelkat against the stand-in, exclusive runs on nash (Linux), 16 cores of one socket, medians of 3 (2026-12-21): the CI wheel **1,517 s** [1,513-1,518], stand-in **1,627 s** [1,616-1,627], ratio 1.07; CPU time 4.32 against 2.11 CPU-hours; peak memory 29 against 88 GB. The stand-in ran WSClean and QuartiCal built or compiled for the host, with the fastest settings a two-hour search found; snelkat was not tuned. **Not at equal quality:** against this tuned stand-in snelkat missed two of the five frozen bounds (model flux 1.0049, bound 0.002; held-out rms 0.9989, bound 0.001). snelkat's images are those of the row above; the stand-in's last CLEAN stopped less deep than before. CARACal was not rerun: its 13,354 s (2026-12-18, its CubiCal on one thread, as shipped) was taken on other cores and with staging in the clock, so no ratio to the new time is given. |
| R1, the UHF full chain | not run |
| R2, the L-band full chain | reported, not gated: CARACal's own calibration flagged 42 of the 62 antennas, so every arm images a 20-antenna sub-array |
| R3, a held-out L-band block | Comparable with the stand-in (selfcal and imaging, `single`): residual rms 0.9998, flux 1.0001, image difference 0.033σ. CARACal was not run, so this row says nothing about it. |
| Flagging | not run; snelkat's calibration and flagging were not gated against CARACal's on any row |

**Null results.** Two questions are closed as null, as tested: a
gain-TV-guided threshold flagging policy
({gh}`research/flagging-verdict.md`), and beam and pointing
({gh}`research/b1-3-pointing-selfcal.md`). Eight learned flaggers (F1-F8)
stopped or failed as frozen; none ships weights ({doc}`research/index`,
section 7).

## Where to start

::::{list-table}
:header-rows: 1
:widths: 18 42 40

* - You are
  - Start with
  - Then
* - **New to radio astronomy**
  - {doc}`learn/index`: the introductory notebooks I1–I9, from the radio sky
    to a CLEANed image, polarisation and pulsars, each under a minute on a
    laptop
  - {doc}`concepts/basics`, the {doc}`glossary`, and an agent in a checkout
    that answers from the notebooks and reports ({doc}`agents/answer-a-question`)
* - **An astronomer with a MeerKAT MS**
  - {doc}`installation` (`pip install snelkat`), then {doc}`quickstart`:
    A1 small to a calibrated image with `snel run` in under a minute
  - {doc}`howto/index`: your own L-band MS, calibration, flagging,
    checking the result, and the {doc}`limits`; {doc}`casa-users`
* - **An algorithm scientist or developer**
  - {doc}`developer/index`: the Rust core and the Python layer, building,
    testing
  - {doc}`developer/claims`: the claims rule, oracles and frozen tolerances;
    {doc}`contributing` for the pull-request route
::::

## What is in it

- **A Rust core**, reached through the compiled extension `snel._core`: a
  Measurement Set reader and casacore table writer, zarr ingest with HTTP range
  fetch, QuartiCal's full-Jones solver, CASA's K, G, B, F and polarisation
  solves and applycal, Tricolour's SumThreshold strategies, WSClean's imaging
  weights and w-stacking gridder (CPU, and GPU in a source build), ducc0's
  wgridder, CASA's flux standards and a component predictor.
- **GeMClean**, a reference imager: `gemclean` takes a Measurement Set to FITS
  with WSClean-style options, using the exact image-domain value at each
  minor-cycle step ({gh}`research/gemclean.md`).
- **One command line** ({doc}`cli`): `snel flag`, `calibrate`, `apply`,
  `image`, `selfcal` and `run` take a `config.yaml` and your Measurement Set,
  write back into it and resume where a run stopped; `snel research STAGE
  VERB` replays each research chain.
- **An MCP server** ({doc}`mcp`), so an agent can inspect, configure and run
  the chain on your data with your confirmation.
- **Notebooks**: nine introductory ones, the MS-to-image tutorial, five on the
  chain on real data and two on the research questions ({doc}`tutorials/index`);
  [the research story](research/index.md) keeps the negative results.

## Credits and papers

snelkat ports, translates or follows the work below, and is checked against
it. If snelkat helps your research, please cite these papers as well as snelkat
(`CITATION.cff`). Licences and the per-file provenance are in {doc}`licence`.

| Upstream | What snelkat takes from it | Cite |
| --- | --- | --- |
| [QuartiCal](https://github.com/ratt-ru/QuartiCal), J. S. Kenyon et al. | the full-Jones and delay solvers, `mad_flags` | Kenyon et al., Africanus II ([arXiv:2412.10072](https://arxiv.org/abs/2412.10072)); CubiCal, Kenyon et al. 2018, MNRAS 478, 2399 ([arXiv:1805.03410](https://arxiv.org/abs/1805.03410)); Smirnov & Tasse 2015, MNRAS 449, 2668 ([arXiv:1502.06974](https://arxiv.org/abs/1502.06974)) |
| [Tricolour](https://github.com/ratt-ru/tricolour), B. V. Hugo et al.; katsdpsigproc (SARAO) | the SumThreshold strategies and static masks | Hugo et al. 2022 ([arXiv:2206.09179](https://arxiv.org/abs/2206.09179)); SumThreshold, Offringa et al. 2010, MNRAS 405, 155 ([arXiv:1002.1957](https://arxiv.org/abs/1002.1957)) |
| [AOFlagger](https://gitlab.com/aroffringa/aoflagger), A. R. Offringa | the rule behind the `input_flags: missing` option (flagged samples left out of SumThreshold's windows, as in its masked kernel; written to the rule, no AOFlagger code); an oracle for the flagger | Offringa et al. 2012, A&A 539, A95 ([arXiv:1201.3364](https://arxiv.org/abs/1201.3364)) |
| [WSClean](https://gitlab.com/aroffringa/wsclean) and radler, A. R. Offringa et al. | imaging weights, the w-stacking gridder, the automatic mask, multiscale and joined CLEAN, beam fitting in GeMClean | Offringa et al. 2014, MNRAS 444, 606 ([arXiv:1407.1943](https://arxiv.org/abs/1407.1943)); Offringa & Smirnov 2017, MNRAS 471, 301 ([arXiv:1706.06786](https://arxiv.org/abs/1706.06786)) |
| [ducc0](https://gitlab.mpcdf.mpg.de/mtr/ducc), M. Reinecke | the wgridder | Arras et al. 2021, A&A 646, A58 ([arXiv:2010.10122](https://arxiv.org/abs/2010.10122)); the ES kernel, Barnett et al. 2019 ([arXiv:1808.06736](https://arxiv.org/abs/1808.06736)) |
| [codex-africanus](https://github.com/ratt-ru/codex-africanus), S. J. Perkins et al. | the component predictor | Perkins et al., Africanus I ([arXiv:2412.12052](https://arxiv.org/abs/2412.12052)) |
| [CARACal](https://github.com/caracal-pipeline/caracal), G. I. G. Józsa et al. | the recipe, configuration keys and reference-antenna rule; the baseline of the v0.7.0 gate | Józsa et al. 2020 ([arXiv:2006.02955](https://arxiv.org/abs/2006.02955)) |
| [Stimela](https://github.com/caracal-pipeline/stimela), O. M. Smirnov, S. Makhathini et al. | the Stimela2 and Stimela Ninja recipes | Smirnov et al., Africanus IV ([arXiv:2412.10080](https://arxiv.org/abs/2412.10080)) |
| [casacore](https://github.com/casacore/casacore) | the table storage managers and the MS format | van Diepen 2015, Astronomy and Computing 12, 174 ([doi:10.1016/j.ascom.2015.06.002](https://doi.org/10.1016/j.ascom.2015.06.002)) |
| [CASA](https://casa.nrao.edu/) | the calibration solves, applycal, flag extension and flux standards | CASA Team 2022, PASP 134, 114501 ([arXiv:2210.02276](https://arxiv.org/abs/2210.02276)) |
| [breizorro](https://github.com/ratt-ru/breizorro), I. Heywood | the noise map and mask steps | the software |
| [DDFacet](https://github.com/saopicc/DDFacet) and [killMS](https://github.com/saopicc/killMS), C. Tasse et al. | the minimum-filter noise map of DDFacet's `MakeMask.py`, through breizorro; the DicoModel, ClusterCat and killMS solution formats | Tasse et al. 2018, A&A 611, A87 ([arXiv:1712.02078](https://arxiv.org/abs/1712.02078)) |
| [LoSoTo](https://github.com/revoltek/losoto), F. de Gasperin et al. | the H5parm layout, read and written | de Gasperin et al. 2019, A&A 622, A5 ([arXiv:1811.07954](https://arxiv.org/abs/1811.07954)) |
| [katdal](https://github.com/ska-sa/katdal) (SARAO) | MVFv4 archives; test helpers adapted for the synthetic MVF writer | the software |
| [EIDOS](https://github.com/ratt-ru/eidos), K. M. B. Asad et al. | the Zernike reconstruction of the MeerKAT beam (`recon_par`), a comparison beam | Asad et al. 2021, MNRAS 502, 2970 ([arXiv:1904.07155](https://arxiv.org/abs/1904.07155)) |
| [Tigger](https://github.com/ratt-ru/tigger-lsm) (The MeqTree Foundation, ASTRON) | the `.lsm.html` writer and the Tigger sky-model formats | the software |
| [oxkat](https://github.com/IanHeywood/oxkat), I. Heywood | the MeerKAT known-RFI frequency lists | Heywood 2020, ASCL 2009.003 ([ascl:2009.003](https://ascl.net/2009.003)) |
| [msutils](https://github.com/SpheMakh/msutils) (SKA South Africa) | the antenna flag statistics and the WGS84 conversion behind `refant: auto` | the software |
| [c-blosc](https://github.com/Blosc/c-blosc), F. Alted and the Blosc Development Team | Blosc-1 chunk decoding for Zarr ingest (`blosc_d`, the SSE2 shuffle) | the software |
| [ska-sdp-wflow-pointing-offset](https://gitlab.com/ska-telescope/sdp/science-pipeline-workflows/ska-sdp-wflow-pointing-offset) (SKAO) | the Gaussian pointing-offset fit, the baseline of snelkat's pointing study; the tutorial fixture `outer_scans.zip` | the software |
| [casacore-data](https://tracker.debian.org/pkg/casacore-data) (the casacore measures data, Debian/Ubuntu package) | the observatory positions (`casacore_observatories.json`, from 20250826) | the data |

Also used or checked against: katbeam, DP3 and xradio.

```{toctree}
:hidden:
:caption: Start

installation
quickstart
```

```{toctree}
:hidden:
:caption: Learn

learn/index
concepts/basics
tutorials/index
glossary
```

```{toctree}
:hidden:
:caption: Astronomers

howto/index
casa-users
limits
```

```{toctree}
:hidden:
:caption: Developers

developer/index
developer/claims
contributing
```

```{toctree}
:hidden:
:caption: Reference

cli
mcp
learned
concepts/index
api/index
```

```{toctree}
:hidden:
:caption: Project

research/index
licence
```
