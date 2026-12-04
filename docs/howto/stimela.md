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

| | Stimela 2 | Stimela Ninja (Stimela 3.0) |
| --- | --- | --- |
| Recipe | {gh}`recipes/rang-chain.yaml` (cabs in {gh}`recipes/rang-cabs.yaml`) | {gh}`recipes/rang_ninja.py` (cabs and recipe in Python) |
| Extra | `recipes`: Stimela 2.1.4 | `stimela-ninja`: stimela-ninja 0.1.0 |
| Python | 3.13 or older | 3.11 or newer, Linux or macOS (0.1.0 does not import on Windows; use WSL) |
| Checked in | {gh}`research/w5-stimela.md` | {gh}`research/ninja-recipe.md` |

In both, every MS column, every calibration table and every FITS pixel were
bit-identical to the four commands run by hand on the same MS.

## Stimela Ninja

```sh
pip install 'rang-core[stimela-ninja]'
ninja run recipes/rang_ninja.py:chain --config config.yaml --ms my.ms
```

`ninja run recipes/rang_ninja.py:chain --help` lists the inputs: `--config`,
`--ms` and `--run-dir`. `--dryrun` prints the four steps, each waiting for
the one before it. One stage alone, with `--force` to run a finished stage
again:

```sh
ninja run recipes/rang_ninja.py:calibrate --config config.yaml --ms my.ms --force
```

The cabs `flag`, `calibrate`, `apply` and `image` take `config` and `ms`
(positional, in that order), `run_dir` (`--run-dir`) and `force`
(`--force`). In your own recipe, import them from the file
(`shinobi`'s `ninja run` loads it by path) and wire `ms` from the previous
step's `ms` output, which is what orders the steps. Leave Ninja's step cache
off (its default): rang skips finished stages itself, from `state.json`, and
Ninja's cache would skip a step without asking rang.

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
