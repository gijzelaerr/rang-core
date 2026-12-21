"""Write docs/cli.md from the `snel` help texts (task D1).

    python docs/gen_cli.py          # rewrite docs/cli.md
    python docs/gen_cli.py --check  # exit 1 if docs/cli.md is out of date

Every help text comes from running the command line in a subprocess with a
fixed width and no colour, so the page shows exactly what a user sees;
`tests/test_d1_docs.py` runs the check.
"""

import os
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
PAGE = DOCS / "cli.md"

INTRO = """\
# Command line

`snel` (also `python -m snel.core_cli`) has two parts.

**Your own Measurement Set** ({gh}`research/w2-commands.md`):
`snel flag | calibrate | apply | image | selfcal | run CONFIG MS`. One
YAML configuration (schema `snel-config`, version 1; every key and default
is listed under `config` below) drives every stage. The commands validate
the whole configuration first and refuse what is not implemented yet
(`snel config check --all CONFIG` checks the configuration for every stage). Today `flag` runs the Tricolour port and
writes FLAG, `calibrate` writes calibrator models (setjy, manual, lsm) to
MODEL_DATA and either solves the `complex` term into a QuartiCal gain store
or runs CARACal's K, G, B, A and F terms in order into CASA tables, its A
steps flagging the corrected calibrators ({gh}`research/c2e-calibrate.md`),
then the polcal section's Gpol, KCROSS, Xf and Df
({gh}`research/c6w-polwire.md`), `apply` applies those solutions to
CORRECTED_DATA, with the parallactic angle when `apply.parang` is set, and `image` runs
`gemclean`; `selfcal` runs CARACal's self-calibration rounds (image, model
into MODEL_DATA, an Sp, Sa or Sd solve, apply; {gh}`research/c5-selfcal.md`).
State and outputs go into a run directory (default `<ms>.snel-run`):
`snel run` skips finished stages and resumes at a failed one. Before
the first write to an MS its flags are saved as the CASA flag version
`snel_original`, and before each stage writes flags as
`snel_<stage>_<UTC time>` (the MODEL_DATA that image and selfcal write
leaves FLAG alone and saves none).
The Stimela2 recipe `recipes/snel-chain.yaml` runs `flag`, `calibrate`,
`apply` and `image` in order, each as the command above
(`stimela run recipes/snel-chain.yaml config=config.yaml ms=my.ms`; the cabs
are in `recipes/snel-cabs.yaml`, {gh}`research/w5-stimela.md`), and so does
the Stimela Ninja recipe `recipes/snel_ninja.py` ({doc}`howto/stimela`). The tutorial
{doc}`tutorials/notebooks/00-ms-to-image` runs `snel run` and `gemclean`
on a simulated MS and explains each section of the configuration and each
output ({gh}`examples/ms-to-image/config.yaml`).

**The research chains:** `snel research STAGE VERB ARGS...`
({gh}`research/p9-cli.md`). Each stage has `run` (the driver), `compare`
(one comparator engine: the verdict and counts against an archive) and
`archive` (a versioned `snel.archive` file). Most stages replay a frozen
campaign and need its archived inputs under `outputs/`; the stage help and
the linked reports say which. The research recipes `recipes/core-*.yaml`
(Stimela2, each marked `# snel-recipe: research`) call the same functions;
they replay frozen campaigns and are not recipes for your own MS.

**CASA's tasks** ({gh}`research/v8-open-casa.md`): `snel listobs MS`
summarises a Measurement Set as CASA's `listobs` does, read-only, as text or
`--json` ({gh}`research/v8a-listobs.md`); `snel.tasks.listobs(vis=...)` is
the same in Python under CASA's keyword names. {doc}`casa-users` maps CASA's
tasks to snelkat's. `snel flagversions MS list | save | restore | delete`
is CASA's `flagmanager` on an MS or an MSv4 store.

**Time series** ({gh}`research/ts-p1.md`): `snel lightcurve MS
--position NAME=RA,DEC --out DIR` gives light curves at given positions from
the residual (data column minus MODEL_DATA) after `snel run`, one point
per integration by default: the exact DFT flux, the nearest pixel of the
snapshot dirty image and its robust rms. It reads the MS only.

**Spectral line** ({gh}`research/spectral-line-scope.md`,
{gh}`research/l1-line-gate.md`): `snel line subtract MS` subtracts
MODEL_DATA from CORRECTED_DATA once (a column keyword refuses a second
subtraction; `--add` puts the model back); `snel line uvcontsub MS
--exclude SEL` subtracts a polynomial continuum fitted per row and
correlation over the line-free channels, before the regrid as CARACal runs
it; `snel line regrid MS OUT --outframe BARY --nchan N --start F --width
W` writes a new MS Doppler-regridded per row to BARY or LSRK (nearest or
linear), as CASA `mstransform` regridms; `snel line doppler-factors MS
OUT` writes every row's frame factor for gemclean's `-doppler-factors` (each
visibility gridded at its own frame frequency, no resampled MS; equal to a
nearest regrid at the input width, issue #226); `snel line cube NAME` stacks
gemclean's per-channel files into one FITS cube with per-plane beams, and
`snel line imcontsub CUBE --mask MASK` subtracts contsub's per-pixel
B-spline continuum; `snel line qa CUBE --ms MS` writes the per-channel
rms against the predicted natural noise, flag fraction and continuum
residual; `snel line image MS --name NAME --batch K -- OPTIONS` makes
the cube with gemclean in channel batches (each channel as a one-channel
run, `--mask` a mask cube); `snel line mask CUBE` makes that mask by
smooth+clip (SoFiA-2's algorithm in Rust, CARACal's kernels) and `snel
line sofia CUBE --outdir DIR` runs an installed SoFiA-2 for the catalogue; `snel
line transfer-model MS --name NAME --channels-out N [--spectral-pol K]` predicts
the continuum model of the averaged selfcal copy into MODEL_DATA at the line
MS's native channels; `snel line caracal FILE` maps a CARACal line
section onto the `line` stage of `snel run`.

**Agents** ({doc}`mcp`): `snel mcp` serves `listobs`, `config check`,
run status, receipts and FITS statistics to an agent over the Model Context
Protocol (stdio, extra `snelkat[mcp]`); `--allow-write` adds `run` and
`gemclean`, each confirmed by a token and preceded by a flag-version backup.

`snel check` runs the full local checks on any platform. Every call
writes a receipt (schema `snel.receipt` version 6: the command, its inputs,
the environment with every recorded `SNEL_*` variable, the versions of
NumPy, astropy, its IERS tables and the optional libraries the command
imported, the CPU model and the SIMD level each kernel family chose, the
working directory, and the commit, null outside a source checkout; a Measurement Set it modified is recorded by a
hash of its file sizes and mtimes; the stage summaries hash the flags, gain
solutions and images written, and name the tables and settings behind a
written column), unless `--no-receipt` is given: a research
stage beside its output as `<output>.<verb>.snel-receipt.json`, a command
on a Measurement Set in `<run>/receipts/`. The OpenBLAS, OpenMP, MKL and
XLA thread pools are capped at one thread where their variables are unset,
unless `--no-pin-threads` is given or `SNEL_PIN_THREADS=0` is set;
`RAYON_NUM_THREADS` sets the core's own threads.

`gemclean`, the imager the `image` stage runs, is its own command with
WSClean-style options; its usage is at the end of this page
({gh}`research/gemclean.md`, {gh}`research/g8-wheel.md`).

This page is generated by `docs/gen_cli.py` from the help texts below and
checked against them by the test suite.
"""


def _help(*args):
    return _run(*args, "-h")


def _run(*args):
    env = {
        **os.environ,
        "COLUMNS": "80",
        "NO_COLOR": "1",
        "PYTHON_COLORS": "0",
        "TERM": "dumb",
        "PYTHONUTF8": "1",
    }
    done = subprocess.run(
        [sys.executable, "-m", "snel.core_cli", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=True,
    )
    return done.stdout.rstrip()


def _gemclean_help():
    """`gemclean -h`: the usage on stderr, exit 2, as the binary."""
    done = subprocess.run(
        [sys.executable, "-m", "snel.gemclean", "-h"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "NO_COLOR": "1", "PYTHONUTF8": "1"},
    )
    if done.returncode != 2 or "usage: gemclean" not in done.stderr:
        raise SystemExit(f"gemclean -h: exit {done.returncode}: {done.stderr}")
    return done.stderr.rstrip()


def _block(title, command, text):
    return f"## {title}\n\n```text\n$ {command}\n{text}\n```\n"


def page():
    from snel.core_cli import STAGES, USER_COMMANDS

    parts = [INTRO, _block("Overview", "snel -h", _help())]
    for command in USER_COMMANDS:
        parts.append(_block(f"`{command}`", f"snel {command} -h", _help(command)))
    parts.append(_block("`config`", "snel config -h", _help("config")))
    parts.append(
        "The configuration, every key at its default:\n\n"
        f"```text\n$ snel config defaults\n{_run('config', 'defaults')}\n```\n"
    )
    # E5-29: the subcommands a user runs before a stage.
    parts.append(
        f"```text\n$ snel config check -h\n{_help('config', 'check')}\n```\n"
    )
    parts.append(_block("`formats`", "snel formats -h", _help("formats")))
    for verb in ("check", "convert"):
        parts.append(
            f"```text\n$ snel formats {verb} -h\n{_help('formats', verb)}\n```\n"
        )
    parts.append(_block("`listobs`", "snel listobs -h", _help("listobs")))
    parts.append(_block("`flagdata`", "snel flagdata -h", _help("flagdata")))
    parts.append(
        _block("`flagversions`", "snel flagversions -h", _help("flagversions"))
    )
    parts.append(_block("`lightcurve`", "snel lightcurve -h", _help("lightcurve")))
    from snel.line import VERBS as LINE_VERBS

    parts.append(_block("`line`", "snel line -h", _help("line")))
    for verb in LINE_VERBS:
        parts.append(
            f"```text\n$ snel line {verb} -h\n{_help('line', verb)}\n```\n"
        )
    parts.append(_block("`mcp`", "snel mcp -h", _help("mcp")))
    parts.append(_block("`watch`", "snel watch -h", _help("watch")))
    parts.append(_block("`spool`", "snel spool -h", _help("spool")))
    for verb in ("submit", "status", "stop"):
        parts.append(
            f"```text\n$ snel spool {verb} -h\n{_help('spool', verb)}\n```\n"
        )
    parts.append(_block("`research`", "snel research -h", _help("research")))
    for stage, entry in STAGES.items():
        parts.append(
            _block(
                f"`research {stage}`",
                f"snel research {stage} -h",
                _help("research", stage),
            )
        )
        for verb, spec in entry.items():
            if verb != "help" and spec["kind"] == "function":
                text = _help("research", stage, verb)
                parts.append(
                    f"```text\n$ snel research {stage} {verb} -h\n{text}\n```\n"
                )
    parts.append(
        _block(
            "`research environment`",
            "snel research environment -h",
            _help("research", "environment"),
        )
    )
    parts.append(_block("`check`", "snel check -h", _help("check")))
    parts.append(_block("`gemclean`", "gemclean -h", _gemclean_help()))
    parts.append(environment_section())
    return "\n".join(parts)


def environment_section():
    """The `SNEL_*` variables, from the one registry `snel.core.ENVIRONMENT`
    that the receipts record too (task W4-1, research/w4-1-receipts.md)."""
    from snel.core import KINDS, environment_markdown

    kinds = "\n".join(f"- **{kind}**: {text}" for kind, text in KINDS.items())
    return (
        "## Environment variables\n\n"
        "Every `SNEL_*` variable that the package or the Rust core reads. "
        "Each receipt records the current value of every variable of the "
        "kinds result, input, speed, output, process and refused, null when "
        "unset (`environment.snel_environment`); the campaign receipts "
        "record the same under `snel_environment`. Kinds:\n\n"
        f"{kinds}\n\n{environment_markdown()}"
    )


def main(argv):
    text = page()
    if "--check" in argv:
        if PAGE.read_text(encoding="utf-8") != text:
            print("docs/cli.md is out of date: run python docs/gen_cli.py")
            return 1
        return 0
    PAGE.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
