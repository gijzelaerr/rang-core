<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/gijzelaerr/snelkat/main/docs/logo/lockup-on-dark.svg"><img src="https://raw.githubusercontent.com/gijzelaerr/snelkat/main/docs/logo/lockup.svg" alt="snelkat" width="520"></picture></p>

<p align="center"><b>Flagging, calibration and imaging for MeerKAT on one Rust core, from one <code>pip install</code> and one command line.</b></p>

<p align="center"><a href="https://github.com/gijzelaerr/snelkat/actions/workflows/publish-pypi.yml"><img src="https://github.com/gijzelaerr/snelkat/actions/workflows/publish-pypi.yml/badge.svg?branch=main" alt="wheels"></a> <a href="https://github.com/gijzelaerr/snelkat/actions/workflows/docs.yml"><img src="https://github.com/gijzelaerr/snelkat/actions/workflows/docs.yml/badge.svg?branch=main" alt="docs"></a></p>

<p align="center"><a href="https://snelkat.github.io/docs/">Documentation</a> · <a href="https://snelkat.github.io/docs/tutorials/index.html">Tutorials</a> · <a href="https://snelkat.github.io/docs/limits.html">Known limits</a> · <a href="https://github.com/gijzelaerr/snelkat/blob/main/research/README.md">Research index</a> · <a href="https://github.com/gijzelaerr/snelkat/blob/main/CHANGELOG.md">Changelog</a></p>

## What it is

snelkat takes a MeerKAT Measurement Set from raw visibilities to a calibrated image. It flags with
Tricolour's strategies, solves CARACal's calibration terms (K, G, B, A, F and polarisation) into CASA
tables, applies them, self-calibrates with QuartiCal's solver and images with GeMClean, a WSClean-style
imager. All of it runs on one Rust core, driven from Python (`import snel`) and one command,
`snel`. The project aims to be a home for agentic radio astronomy. Until version 0.6.0 it was called
rang (PyPI `rang-core`); the [changelog](https://github.com/gijzelaerr/snelkat/blob/main/CHANGELOG.md)
says how to switch.

## Why use it

- **One install, no containers.** `pip install snelkat` gives one wheel per platform with every CPU
  kernel: Linux, macOS and Windows. No CASA, casacore, Singularity or Docker is needed to run the chain.
- **Your CARACal configuration carries over.** `snel config from-caracal` maps a CARACal YAML onto
  snelkat's configuration and names every key it refuses.
- **Each port is checked against the tool it came from.** QuartiCal's solver reproduces to 1.4e-15,
  Tricolour's flags are identical, the casacore table writer is byte-identical to casacore 3.8.1, and
  ducc0's wgridder agrees to 1e-12 of the peak away from the field edge. The oracles and their frozen tolerances are listed in the
  [claims rules](https://snelkat.github.io/docs/developer/claims.html).
- **Reproducible.** Outputs are bit-identical from 1 to 16 threads and on 1 or 2 processes
  ([determinism matrix](https://github.com/gijzelaerr/snelkat/blob/main/research/determinism-matrix.md)),
  every call writes a receipt, and a run resumes where it stopped.
- **It reads and writes what you already use.** CASA calibration tables, QuartiCal stores, H5parm,
  killMS solutions, Tigger, WSClean and BBS sky models, CASA flag versions and MVFv4 archives.

## Science grade

**snelkat is a tested research tool, not yet a validated replacement for CARACal.** What is and is
not shown, December 2026:

- **Shown:** the ports reproduce their upstream tools (above).
- **Real data, not passed as frozen:** L band misses some acceptance gates; UHF and S band run end to
  end but are not validated ([known limits](https://snelkat.github.io/docs/limits.html)).
- **Against CARACal 1.2.2 as shipped ([#430](https://github.com/gijzelaerr/snelkat/issues/430)), in
  part.** On one UHF self-calibration and imaging cut, a development row, snelkat's images are within every
  frozen bound of CARACal's and of a WSClean + QuartiCal stand-in, with GeMClean's opt-in
  `-major-iteration-mode single`. With the default `dual` they are not: faint flux stays in the residual, as
  with WSClean 3.7's default. Cost on that cut against the stand-in tuned for the
  host (nash, Linux, 16 cores of one socket, medians of 3): snelkat 1,517 s, the stand-in 1,627 s (ratio
  1.07), with 2.0 times the CPU time and a third of the peak memory. This is not a comparison at equal quality: against
  the tuned stand-in snelkat missed two of the five frozen bounds (model flux +0.49 %, bound 0.2 %; held-out rms
  −0.11 %, bound 0.1 %); snelkat's images are the same as before, the stand-in's changed
  ([fair rerun](https://github.com/gijzelaerr/snelkat/blob/main/research/caracal-compare-430.md#result-of-amendment-14-fair-cost-rerun-of-r0s-2026-12-21-nash-measured)). CARACal was not rerun with it. On a held-out L-band
  block snelkat's selfcal and imaging are comparable with the stand-in; CARACal was not run there. The full UHF
  chain was not run, and snelkat's calibration and flagging were not gated against CARACal's: the missing
  rows are [#605](https://github.com/gijzelaerr/snelkat/issues/605), for v0.8.0. snelkat is not claimed to replace CARACal
  ([report](https://github.com/gijzelaerr/snelkat/blob/main/research/caracal-compare-430.md)).
- **Speed against WSClean and CASA, not settled.** The timings on record come from one Windows desktop with
  WSL 2 and are to be rerun on a Linux host (nash) after this release. There, on the real pilot, GeMClean was
  1.52 times faster than WSClean on 16 threads and 1.31 times slower on one, level and 1.24 times slower on
  WSClean's own OS layer, at 2.0–2.4 times the memory ([G7](https://github.com/gijzelaerr/snelkat/blob/main/research/g7-defaults.md)). On two small test sets CASA's
  chunked `gaincal` G solve took 75–350 times as long as snelkat's ([L5c](https://github.com/gijzelaerr/snelkat/blob/main/research/l5c-casa-gaincal.md)).
- **Closed as null, as tested:** a gain-TV-guided flagging policy, and beam and pointing correction.
  No learned flagger ships. No novelty is claimed.

## Install

```sh
pip install snelkat
```

One `abi3` wheel per platform serves CPython 3.10 and newer and needs no Rust compiler: Linux x86_64
and aarch64 (glibc 2.28 or newer), macOS arm64 and x86_64, Windows x86_64. GPU paths need a source
build. Extras (`notebook`, `mcp`, `meerkat`, `beam`, `recipes`, ...) and building from source are in
the [installation guide](https://snelkat.github.io/docs/installation.html).

## Quick start

```sh
snel config defaults > config.yaml     # every key, with its default
snel run config.yaml my.ms             # flag, calibrate, apply, image, selfcal
```

[The first tutorial](https://snelkat.github.io/docs/tutorials/notebooks/00-ms-to-image.html) takes a
simulated MeerKAT MS to an image in under a minute. `snel -h` lists the commands (`flag`,
`calibrate`, `apply`, `image`, `selfcal`, `run`, `formats`, `line`, `mcp`); `gemclean -h` the imager's
options.

## Documentation

- [The site](https://snelkat.github.io/docs/): installation, a quick start, how-tos for your own MS,
  concepts, and [notes for CASA users](https://snelkat.github.io/docs/casa-users.html).
- [Tutorials](https://snelkat.github.io/docs/tutorials/index.html), from a first look at radio data to
  the chain on real MeerKAT data, executed on public fixtures.
- [Known limits](https://snelkat.github.io/docs/limits.html), the
  [research index](https://github.com/gijzelaerr/snelkat/blob/main/research/README.md) (negative
  results included) and the latest [STATE](https://github.com/gijzelaerr/snelkat/blob/main/research/STATE.md).

## Credits and papers

snelkat ports, translates or follows the work below. If snelkat helps your research, please cite these
papers as well as snelkat ([full list and licences](https://snelkat.github.io/docs/licence.html)).

| Upstream | What snelkat takes from it | Cite |
| --- | --- | --- |
| [QuartiCal](https://github.com/ratt-ru/QuartiCal), J. S. Kenyon et al. | the full-Jones and delay solvers, `mad_flags` | Kenyon et al. ([arXiv:2412.10072](https://arxiv.org/abs/2412.10072)); CubiCal, Kenyon et al. 2018 ([arXiv:1805.03410](https://arxiv.org/abs/1805.03410)); Smirnov & Tasse 2015 ([arXiv:1502.06974](https://arxiv.org/abs/1502.06974)) |
| [Tricolour](https://github.com/ratt-ru/tricolour), B. V. Hugo et al.; katsdpsigproc (SARAO) | the SumThreshold strategies and static masks | Hugo et al. 2022 ([arXiv:2206.09179](https://arxiv.org/abs/2206.09179)); SumThreshold, Offringa et al. 2010 ([arXiv:1002.1957](https://arxiv.org/abs/1002.1957)) |
| [AOFlagger](https://gitlab.com/aroffringa/aoflagger), A. R. Offringa | the rule behind the `input_flags: missing` option (flagged samples left out of SumThreshold's windows, as in its masked kernel; written to the rule, no AOFlagger code); an oracle for the flagger | Offringa et al. 2012 ([arXiv:1201.3364](https://arxiv.org/abs/1201.3364)) |
| [WSClean](https://gitlab.com/aroffringa/wsclean) and radler, A. R. Offringa et al. | imaging weights, the w-stacking gridder, the automatic mask, multiscale and joined CLEAN in GeMClean | Offringa et al. 2014 ([arXiv:1407.1943](https://arxiv.org/abs/1407.1943)); Offringa & Smirnov 2017 ([arXiv:1706.06786](https://arxiv.org/abs/1706.06786)) |
| [ducc0](https://gitlab.mpcdf.mpg.de/mtr/ducc), M. Reinecke | the wgridder | Arras et al. 2021 ([arXiv:2010.10122](https://arxiv.org/abs/2010.10122)); the ES kernel, Barnett et al. 2019 ([arXiv:1808.06736](https://arxiv.org/abs/1808.06736)) |
| [codex-africanus](https://github.com/ratt-ru/codex-africanus), S. J. Perkins et al. | the component predictor | Perkins et al. ([arXiv:2412.12052](https://arxiv.org/abs/2412.12052)) |
| [CARACal](https://github.com/caracal-pipeline/caracal), G. I. G. Józsa et al. | the recipe, configuration keys and reference-antenna rule; the baseline of the v0.7.0 gate | Józsa et al. 2020 ([arXiv:2006.02955](https://arxiv.org/abs/2006.02955)) |
| [Stimela](https://github.com/caracal-pipeline/stimela), O. M. Smirnov, S. Makhathini et al. | the Stimela2 and Stimela Ninja recipes | Smirnov et al. ([arXiv:2412.10080](https://arxiv.org/abs/2412.10080)) |
| [casacore](https://github.com/casacore/casacore) and [CASA](https://casa.nrao.edu/) | the table storage managers and MS format; the calibration solves, applycal and flux standards | van Diepen 2015 ([doi:10.1016/j.ascom.2015.06.002](https://doi.org/10.1016/j.ascom.2015.06.002)); CASA Team 2022 ([arXiv:2210.02276](https://arxiv.org/abs/2210.02276)) |
| [breizorro](https://github.com/ratt-ru/breizorro), I. Heywood | the noise map and mask steps | the software |
| [DDFacet](https://github.com/saopicc/DDFacet) and [killMS](https://github.com/saopicc/killMS), C. Tasse et al. | the minimum-filter noise map of DDFacet's `MakeMask.py`, through breizorro; the DicoModel, ClusterCat and killMS solution formats | Tasse et al. 2018 ([arXiv:1712.02078](https://arxiv.org/abs/1712.02078)) |
| [LoSoTo](https://github.com/revoltek/losoto), F. de Gasperin et al. | the H5parm layout, read and written | de Gasperin et al. 2019 ([arXiv:1811.07954](https://arxiv.org/abs/1811.07954)) |
| [katdal](https://github.com/ska-sa/katdal) (SARAO) | MVFv4 archives; test helpers adapted for the synthetic MVF writer | the software |
| [EIDOS](https://github.com/ratt-ru/eidos), K. M. B. Asad et al. | the Zernike reconstruction of the MeerKAT beam (`recon_par`), a comparison beam | Asad et al. 2021 ([arXiv:1904.07155](https://arxiv.org/abs/1904.07155)) |
| [Tigger](https://github.com/ratt-ru/tigger-lsm) (The MeqTree Foundation, ASTRON) | the `.lsm.html` writer and the Tigger sky-model formats | the software |
| [oxkat](https://github.com/IanHeywood/oxkat), I. Heywood | the MeerKAT known-RFI frequency lists | Heywood 2020 ([ascl:2009.003](https://ascl.net/2009.003)) |
| [msutils](https://github.com/SpheMakh/msutils) (SKA South Africa) | the antenna flag statistics and the WGS84 conversion behind `refant: auto` | the software |
| [c-blosc](https://github.com/Blosc/c-blosc), F. Alted and the Blosc Development Team | Blosc-1 chunk decoding for Zarr ingest | the software |
| [ska-sdp-wflow-pointing-offset](https://gitlab.com/ska-telescope/sdp/science-pipeline-workflows/ska-sdp-wflow-pointing-offset) (SKAO) | the Gaussian pointing-offset fit, the baseline of snelkat's pointing study; the tutorial fixture | the software |
| [casacore-data](https://tracker.debian.org/pkg/casacore-data) | the observatory positions behind `refant: auto` | the data |

Also used or checked against: katbeam, DP3 and xradio. Ported code keeps its upstream notices
([THIRD-PARTY-NOTICES.txt](https://github.com/gijzelaerr/snelkat/blob/main/THIRD-PARTY-NOTICES.txt)).

## Licence and data acknowledgements

snelkat as distributed is under the [GNU General Public License, version 3](https://github.com/gijzelaerr/snelkat/blob/main/LICENSE).
snelkat's own code is [MIT](https://github.com/gijzelaerr/snelkat/blob/main/LICENSES/MIT.txt), file by
file; the parts translated from GPL or LGPL upstreams keep those licences. No raw visibilities or beam
maps are redistributed.

- **MeerKAT data.** The MeerKAT telescope is operated by the South African Radio Astronomy Observatory,
  which is a facility of the National Research Foundation, an agency of the Department of Science and
  Innovation.
- **L-band holography beams** (de Villiers 2023, DOI 10.48479/wdb0-h061): CC BY-NC 4.0.
- **ESO137 field** (Ramatsoku et al. 2020): CC BY 4.0.

## Citation and contributing

Cite the software through [CITATION.cff](https://github.com/gijzelaerr/snelkat/blob/main/CITATION.cff)
(GitHub's "Cite this repository"), together with the papers above for the parts you use.
[CONTRIBUTING.md](https://github.com/gijzelaerr/snelkat/blob/main/CONTRIBUTING.md) has the local
checks, the pull-request route and the reporting rules.
