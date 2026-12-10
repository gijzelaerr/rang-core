# Run the chain from Stimela

rang ships the chain (`rang-core flag`, `calibrate`, `apply`, `image`) as a
recipe for two workflow managers. Both run the console script a user types,
so a step is the command itself: its receipt in `<run>/receipts/`, its thread
caps and its exit status (0 ran or skipped, 1 a stage failed, 2 refused
before anything was written). A non-zero exit fails the step and stops the
recipe. The stages share the run directory (`<ms>.rang-run` beside the MS
unless `run-dir` is given), so running a recipe again skips the finished
stages and resumes at a failed one, as `rang-core run` does
({doc}`image-your-ms`). Each step runs its own stage whatever `run.stages`
says.

Both run the native backend: `rang-core` must be on `PATH`, from the
environment that has rang installed. There is no rang container image yet.
Both read the same cabs, {gh}`recipes/rang-cabs.yaml`.

| | Stimela 2 | Stimela Ninja (Stimela 3.0) |
| --- | --- | --- |
| Recipe | {gh}`recipes/rang-chain.yaml` | {gh}`recipes/rang_ninja.py` |
| Extra | `recipes`: Stimela 2.1.4 | `stimela-ninja`: stimela-ninja 0.2.0b1 and dosho 0.2.0b2 |
| Python | 3.13 or older | 3.11 or newer, Linux or macOS (it does not import on Windows; use WSL) |
| Checked in | {gh}`research/w5-stimela.md` | {gh}`research/ninja-recipe.md` |

In both, every MS column, every calibration table and every FITS pixel were
bit-identical to the four commands run by hand on the same MS.

Below Python 3.14 the two extras do not install into one environment:
Stimela 2.1.4 needs pydantic 1, Stimela Ninja pydantic 2.14 or newer. The
recipes are not in the wheel, so run them from a clone of the repository.

## Stimela Ninja

The build needs Rust, as in {doc}`../installation` (from source). Use
Python 3.11 or newer: on Python 3.10 the extra installs nothing, and `ninja`
is then not found, or is the build tool of that name.

```sh
git clone https://github.com/gijzelaerr/rang-core
cd rang-core
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://pypi.org/simple '.[stimela-ninja]'
ninja run recipes/rang_ninja.py:chain --config config.yaml --ms my.ms
```

`ninja run recipes/rang_ninja.py:chain --help` lists the inputs: `--config`,
`--ms` and `--run-dir`, which goes to every command. `--dryrun` draws the
four steps, each under the one before it, without running them. One stage
alone, with `--force` to run a finished stage again:

```sh
ninja run recipes/rang_ninja.py:calibrate --config config.yaml --ms my.ms --force
```

The cabs `flag`, `calibrate`, `apply` and `image` are the Stimela 2 cabs as
Stimela Ninja reads them: `config` and `ms` (positional, in that order),
`--run-dir`, `--force` and `--keep-stale-code`. The stages share the MS and
the run directory, which no cab declares as an output, so Stimela Ninja sees
no data edge between them; the recipe orders them with an explicit `after`
edge on each step, and they run in order at any `execution.max_workers`. In
your own recipe, import the cabs from the file (`ninja run` loads it by path)
and give each step `after=[<the step before>]`: without the edges and with
more than one worker, the commands start at once and rang refuses all but one
(the run directory is in use). A recipe written from the how-to of rang-core
0.6.0 wired `ms` from the previous step's `ms` output: the cabs have no
output now, so it needs the `after` edges instead. The names `flag`,
`calibrate`, `apply` and `image` still import; the keys of the file's `CABS`
are now the cabs' names (`rang-flag`). The recipe turns Stimela Ninja's step cache
off: rang skips finished stages itself, from `state.json`, and Ninja's cache
would skip a step without asking rang.

When a stage fails or is refused, `ninja` exits 1 in both cases and names the
step and the command's own exit status (`returncode 1` failed, `returncode 2`
refused). After the repair the same line resumes at that stage. `ninja` also
keeps a file of its own in your home directory,
`~/.shinobi/workspace-owners.json`.

## Stimela 2

```sh
pip install 'rang-core[recipes]'
stimela run recipes/rang-chain.yaml config=config.yaml ms=my.ms
```

Stimela 2 hands the MS to each command as a path relative to its working
directory; the outputs are the same ({gh}`research/w5-stimela.md`, section 5).

The research recipes `recipes/core-*.yaml` (each marked
`# rang-recipe: research`) replay frozen campaigns against archives and are
not recipes for your own MS.
