# Installation

## From the wheel

```sh
pip install snelkat
```

```{note}
`snelkat` is on [PyPI](https://pypi.org/project/snelkat/); the wheels are also attached to each
[GitHub release](https://github.com/gijzelaerr/snelkat/releases). To build it yourself, install
[from source](#from-source).

The current release is **0.7.0** (2026-12-23). Its known
limitations are in the
[changelog](https://github.com/gijzelaerr/snelkat/blob/main/CHANGELOG.md).
0.7.0 renames the project (it was `rang-core`) and adds a spectral-line stage, `snel split` and `snel ingest`
without CASA, and a converter for CARACal configurations; 0.6.0 (2026-12-09) added S-band runs (not validated: outcome B on both blocks, issue #18),
faster multiscale imaging, Stokes V light curves, a Dask executor and an MSv2 ↔
MSv4 converter; 0.5.0 (2026-12-02) added MeerKAT UHF runs (not validated,
issue #11) and calibrate, apply and image on MSv4 stores; 0.4.0
(2026-11-22) added the contract for learned stages ({doc}`learned`), with no
weights shipped; 0.3.0 (2026-11-19) added native-data runs, the MSv4 read path and the MCP server. 0.2.0 (2026-11-14) was the first with the user chain (`snel run`,
`flag`, `calibrate`, `apply`, `image`, `selfcal`, `config`) and `gemclean`;
0.1.0 (2026-11-02) predates the chain. There are no pre-releases.

The wheel carries the compiled core, so no Rust compiler is needed for the
flagging chain, imaging and the tutorials. Every kernel is inside the
extension `snel._core`, including the root crate's (gain TV, phase trend,
anchored response, projector, the pointing simulation), the exact wgridder
(`snel.core_wgridder`), the closure statistic (`snel.core_closure`) and the
Rust path of the flux standards (`snel.fluxstd`). Neither importing `snel`
nor calling a kernel runs Cargo, and the extension releases the GIL around
every kernel.

The archive drivers and comparators read archived inputs from a source
checkout.

{gh}`.github/workflows/publish-pypi.yml` builds and tests one `abi3` wheel per
platform for CPython 3.10 and newer, five platforms in all
({gh}`research/x1-crossplatform.md`):

| Platform | Wheel tag | Built on |
| --- | --- | --- |
| Linux x86_64 | `manylinux_2_28_x86_64` (glibc 2.28 or newer) | `ubuntu-24.04` |
| Linux aarch64 | `manylinux_2_28_aarch64` | `ubuntu-24.04` (cross), tested on `ubuntu-24.04-arm` |
| macOS arm64 | `macosx_*_arm64` | `macos-15` |
| macOS x86_64 | `macosx_*_x86_64` | `macos-15-intel` |
| Windows x86_64 | `win_amd64` | `windows-2022` |

Each wheel is built for the platform's baseline CPU and tested on CPython
3.10 and 3.14 on its own operating system with `cargo` absent from `PATH`.
On GitHub, a `v*` tag that equals the `pyproject.toml` version attaches the
wheels and the sdist to a GitHub release, with the version's
{gh}`CHANGELOG.md` section as its notes, and publishes `snelkat` to PyPI by
trusted publishing ([Releases](#releases)). The macOS and Windows wheels are
newer than the Linux ones; the frozen campaigns' guards still assume POSIX
({gh}`research/x1-crossplatform.md`).

The sdist holds the three Rust crates, the Python package, `tests/` and
`tools/wheel/`: it builds the wheel (Rust 1.89 or newer and a C compiler needed) and
runs the wheel's test subset (`tools/wheel/pytest_wheel.py`). The full test
suite, the examples, the notebooks, the recipes and `research/` are in the
[repository](https://github.com/gijzelaerr/snelkat) only.

## Optional extras

| Extra | Installs | For |
| --- | --- | --- |
| `notebook` | matplotlib, pandas, ipywidgets, ipykernel, jupyterlab, nbformat, nbconvert | the tutorials and `snel.notebook` |
| `imaging` | astropy | nothing since astropy became required (FITS output of the gridders, the parallactic angle); kept so existing install lines work |
| `pointing` | JAX, SciPy | the JAX direct-Fourier reference path of the pointing solver |
| `beam` | katbeam, EIDOS | the beam controls of `snel.beam_holography` |
| `meerkat` | katdal, katsdptelstate | MVFv4 archives through `snel.meerkat` ({gh}`research/mk1-katdal.md`) |
| `formats` | h5py | the H5parm reader and writer ({gh}`research/dfio-formats.md`) |
| `mcp` | mcp 2.x | `snel mcp`, the MCP server for agents ({doc}`mcp`) |
| `msv4` | xarray, zarr 3, numcodecs | MSv4 processing sets read by `snel.msv4` (Python 3.11+; installs nothing on 3.10) ({gh}`research/msv4-interop.md`) |
| `carta` | astropy, requests, simplejson, selenium | CARTA from the notebooks, with CARTA's wrapper from its pinned commit ({gh}`research/nb-carta.md`) |
| `casacure` | casacure 3.8.35 | the second table oracle in the tests ({gh}`research/t1-casacure-ci.md`) |
| `plot` | matplotlib | plots in the examples |
| `test` | pytest | the test suite |
| `docs` | Sphinx, furo, myst-nb, papermill | this site |
| `recipes` | Stimela 2.1.4 | the Stimela2 recipes in `recipes/` (Python 3.13 or older; installs nothing on 3.14): `snel-chain.yaml` runs `snel flag`, `calibrate`, `apply` and `image` on your MS ({doc}`cli`); `core-*.yaml` are research recipes |
| `stimela-ninja` | stimela-ninja 0.2.0b1, dosho 0.2.0b2 | `recipes/snel_ninja.py`, the same chain as a Stimela Ninja (Stimela 3.0) recipe from the same cabs (Python 3.11+, Linux or macOS; installs nothing on Windows or 3.10; below Python 3.14 not in one environment with `recipes`) ({doc}`howto/stimela`) |

```sh
pip install 'snelkat[notebook,imaging]'
```

Install from public PyPI (`--index-url https://pypi.org/simple`). Stimela
2.1.4 needs Python 3.13 or older (the extra installs nothing on 3.14). The chain
recipe calls the `snel` console script, so run it from the environment
that has snelkat installed:

```sh
stimela run recipes/snel-chain.yaml config=config.yaml ms=my.ms
```

The Stimela Ninja recipe, from the `stimela-ninja` extra and a clone of the
repository (the recipes are not in the wheel):
`ninja run recipes/snel_ninja.py:chain --config config.yaml --ms my.ms`
({doc}`howto/stimela`).

The frozen
campaigns in `history/` ran on QuartiCal 0.2.7, Stimela 2.1.4 and
python-casacore 3.8.1; there is no extra for that stack since 0.1.0, and
{gh}`history/tools/flagging/requirements.lock` keeps its pins.

## From source

Building needs Rust 1.89 or newer (edition 2024; 1.90 with the core crate's
`gpu` feature) on `PATH` and Python 3.10 or newer; CI and the checks use 1.100.1.
`pip install -e .` builds the PyO3 extension through
[maturin](https://www.maturin.rs/), so `cargo` must be on `PATH` at install
time; `RUSTUP_TOOLCHAIN=1.100.1` selects the checks' toolchain when another
default is installed.

```sh
git clone https://github.com/gijzelaerr/snelkat
cd snelkat
python3 -m venv .venv   # or: uv venv -p 3.14 .venv
.venv/bin/python -m pip install --index-url https://pypi.org/simple \
    -e '.[pointing,beam,test,imaging,notebook]' ruff maturin
```

On Windows (PowerShell), the same with the venv's `Scripts` folder:

```powershell
git clone https://github.com/gijzelaerr/snelkat
cd snelkat
py -3.14 -m venv .venv   # or: uv venv -p 3.14 .venv
.venv\Scripts\python -m pip install --index-url https://pypi.org/simple `
    -e ".[pointing,beam,test,imaging,notebook]" ruff maturin
```

On x86_64, a build from a checkout targets x86-64-v3 (AVX2 and FMA;
`.cargo/config.toml`), which is faster but crashes with an illegal
instruction on older CPUs. Set `RUSTFLAGS="-C target-cpu=x86-64"`, as the
wheels do, to build for any x86_64 CPU.

After a Rust change, rebuild the extension with
`.venv/bin/maturin develop --release`; Python never runs Cargo itself.
`bash tools/wheel/build.sh outputs/wheel-<date>-NN` builds the manylinux
wheel in docker, and `python tools/wheel/build.py` builds the native wheel
without docker ({gh}`research/wheel.md`).

## Check the install

```sh
snel --version                                           # snelkat 0.7.0
python -c "import snel; print(snel.__version__)"
python -c "import snel.core as c; print(c.backend_name())"   # extension
snel -h
```

Development and the full local check run natively on Windows and Linux;
macOS is built and tested in CI (the wheels). Only the Linux-only oracles (CASA, WSClean, QuartiCal, CARACal) and the
frozen campaigns in `history/` need Linux; on Windows use a WSL2 checkout on the
Linux filesystem for them ({doc}`contributing`).

## Releases

The version is written once, in `pyproject.toml`; the three `Cargo.toml`s
and their `Cargo.lock` entries, `snel.__version__`, `snel --version`
and this site follow it, and {gh}`tests/test_w4_5_release.py` fails when they
disagree. A release bumps the version (and the three lock files, or
`maturin build --locked` fails; {doc}`contributing` has the commands),
adds the version's section to {gh}`CHANGELOG.md`, and is tagged
`v<version>` on `main`. The `wheels` workflow then builds and tests the five wheels and
the sdist, checks that the tag equals the version of every file and of
`pyproject.toml` before any upload, creates the GitHub release with the
changelog section as notes and publishes to PyPI.
