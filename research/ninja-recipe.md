# The rang chain as a Stimela Ninja recipe (issue #70)

GitHub issue #70: run `rang-core flag`, `calibrate`, `apply` and `image` as a
[Stimela Ninja](https://github.com/shinobi-dosho/stimela-ninja) (Stimela 3.0)
recipe, next to the Stimela 2 recipe of [W5](w5-stimela.md). Branch
`stimela-ninja` from main `850df5c7`, 2026-12-04, host glacier (the run in
WSL, see section 2).

Status: **implemented and measured.** This is an interface: no claim about
image quality or speed, no change to rang's numerics, so it merges on
ordinary checks (AGENTS.md "Claims"); the check is byte identity with the
commands run by hand. No novelty claim.

## 1. What was added

- `recipes/rang_ninja.py` (marked `# rang-recipe: user`): four binary cabs
  `flag`, `calibrate`, `apply`, `image` (Ninja names `rang-<verb>`), each
  with `command="rang-core <verb>"` and the native backend, so a step is the
  console script a user types, with its receipt, thread caps and exit status.
  Inputs `config` and `ms` (positional, leading, in that order), `run_dir`
  (`--run-dir`) and `force` (`--force`), as `recipes/rang-cabs.yaml`. Each cab
  echoes `ms` as an output; the recipe `chain` wires each step's `ms` from the
  previous step's output, so the four run in order whatever `max_workers`
  says (`--dryrun` shows the chain flag, calibrate, apply, image). Ninja's
  step cache and its mutation snapshots stay off (their default): rang skips
  finished stages from `state.json`.
- Extra `stimela-ninja = ["stimela-ninja==0.1.0; python_version >= '3.11' and
  sys_platform != 'win32'"]`; `pip install rang-core` gains nothing, and the
  `recipes` extra and the Stimela 2 files are unchanged. The tests workflow and
  `tools/check_all.py`'s new venvs install the extra, so the import test runs
  on Linux CI and skips on Windows.
- `tests/test_ninja_recipe.py`: static checks (the file's marker, the console
  commands, the pin and its markers) that run everywhere, and, when `shinobi`
  imports, the cabs' fields against `rang-core <verb>`'s argparse arguments,
  the argv Ninja builds (`shinobi.policies.build_argv`) parsed back by rang's
  own parser, and the recipe's graph (`shinobi.graph.build_graph`: each step
  depends on the one before).
- `docs/howto/stimela.md`: Stimela 2 and Stimela Ninja on one page; rows in
  `docs/installation.md`, `docs/cli.md` (via `docs/gen_cli.py`) and the README.
- `tools/oracles/ninja/run.sh`: the end-to-end check below; it reuses W5's
  comparator `tools/oracles/w5/compare.py` unchanged.

**Open question of the issue (cabs here or in dosho):** here. dosho's
current release is a pre-release (0.2.0b2), and keeping the cabs beside the
recipe and the test lets one pull request change all three. Moving them to
dosho later changes only the import in `recipes/rang_ninja.py`.

## 2. Platform finding

stimela-ninja 0.1.0 does not import on Windows: `shinobi/storage.py` (and
`ownership.py`, `clonefs.py`) import `fcntl` at module level, reached from
`import shinobi`. Measured on glacier, Python 3.14, Windows 11:
`ModuleNotFoundError: No module named 'fcntl'`. The extra therefore carries
`sys_platform != 'win32'`, the docs say Linux or macOS (WSL on Windows), and
the run below is in WSL (Ubuntu, Python 3.14.4, rang-core 0.5.0 built from
this branch with `maturin develop --release`, extras imaging, casacure,
test). macOS was not tried.

## 3. Check (run `-02`)

Data: A1 small ([a1-simtruth.md](a1-simtruth.md)), written by
`examples/a1_simtruth.py generate small` as `tools/e2e/run.py` does (12,480
rows, 64 channels, 16 antennas), with `examples/ms-to-image/config.yaml`
(K, G, B, Gsec, F; 1024 x 1024 GeMClean image, 2 threads), the configuration
of the MS-to-image tutorial. No seed beyond the generator's own fixed one.

Arms, on copies of one MS with the same basename in different directories
(the copies' files hashed identical before anything ran):

- **S:** `ninja run recipes/rang_ninja.py:chain --config CONFIG --ms S/a1-small.ms`
  from `S/`.
- **H:** `rang-core flag|calibrate|apply|image CONFIG H/a1-small.ms`, in that
  order, from `H/`.

Comparator: W5's (every MS column by SHA-256 through casacure; every
calibration table the calibrate summary lists, cell by cell and file by file;
every FITS data array under `<run>/image/`; the flag versions' FLAG and
FLAG_ROW in order; the receipts' commands with the arm directory removed).
Then: the recipe again on S (every stage must be skipped, no output file may
change); one cab alone with `--run-dir` and `--force`; F1, the chain with
`image.gemclean` set to a missing file (image exits 1); F2, the chain with
`fields.fcal` naming a missing field (calibrate refuses, exit 2).

RESULTS

## 4. Limits

- Native backend only; there is no rang container image, so Ninja's
  container and Slurm backends were not tried (out of scope in the issue).
- Windows is unsupported by stimela-ninja 0.1.0 (section 2); macOS untested.
- One small simulated MS. The interface adds no computation, so a larger
  MS would test rang, not the recipe.
- `selfcal`, the research recipes and offloading (`ninja compile`) are not
  covered.

## For the coordinator

- Shared files changed: `pyproject.toml` (new extra), `.github/workflows/tests.yml`
  and `tools/check_all.py` (the extra in the pytest venv), `docs/gen_cli.py`
  and `docs/cli.md`, `docs/installation.md`, `docs/howto/index.md`,
  `README.md`, `research/README.md`, `research/tool-timings.md`, the
  provenance register. No Python package or Rust code changed.
- research/STATE.md log line, newest first: `Issue #70, 2026-12-04
  (implemented and measured; [ninja-recipe.md](ninja-recipe.md)). New
  recipes/rang_ninja.py: the chain as a Stimela Ninja 0.1.0 recipe (binary
  cabs on the rang-core console script). On A1 small every MS column, table
  and FITS pixel is bit-identical to the four commands by hand; a rerun skips
  every stage; exit 1 and 2 fail the recipe. stimela-ninja 0.1.0 does not
  import on Windows (fcntl), so the extra is Linux/macOS only.`
- Issue #70 can be closed on merge; every "done when" box is met (section 3).
