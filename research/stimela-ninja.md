# Stimela Ninja recipe for the rang chain (#70)

Issue [#70](https://github.com/gijzelaerr/rang-core/issues/70): run rang's
chain (`flag`, `calibrate`, `apply`, `image`) as a Stimela Ninja recipe.
Stimela Ninja (PyPI `stimela-ninja`, package `shinobi`, command `ninja`)
describes itself as Stimela 3.0 and defines recipes in Python. Branch
`issue-70-stimela-ninja` from main `c29cffd0`. The Stimela 2 recipe and its
check are [w5-stimela.md](w5-stimela.md).

Status: **implemented and measured** on A1 small (run
`outputs/ninja-20261204-02`, section 4). The recipe runs the chain end to end
with exit status 0. Every main-table column of the MS (FLAG and
CORRECTED_DATA included), every calibration table (byte for byte), the flag
versions and every FITS pixel are bit-identical to the four commands run by
hand. A second run skips every stage, a stage that fails fails the recipe, and
a refused stage fails it before anything is written. This is an interface: no
claim about image quality or speed, and no change to rang's numerics or to
the Stimela 2 recipe files. No novelty claim.

## 1. Decisions

1. **Cabs.** `recipes/rang_chain.py` reads the cabs of the Stimela 2 recipe,
   `recipes/rang-cabs.yaml`, through `shinobi.loaders.yaml_cab.load_file`. One
   cab source serves both runners and the Stimela 2 files stay byte-identical.
   Each cab is a binary cab whose command is the console script
   (`rang-core flag` and so on), so receipts, thread caps and exit statuses
   (0 ran or skipped, 1 a stage failed, 2 refused) are those of the command a
   user types. The issue's open question (here or in Dosho) is answered here:
   the cabs stay in rang-core (section 6).
2. **Ordering.** The stages share the MS and the run directory, which no step
   declares as an output, so Stimela Ninja sees no data edge between them. The
   recipe gives each `StepRef` an explicit `after` edge on the stage before it,
   with `backend="native"` and `cache=False` on the `Recipe`. `Recipe.add_step`
   has no `after=` in 0.2.0b1, so the recipe builds the `StepRef`s directly.
   Without the edges the chain fails at four workers (section 4).
3. **Extra.** `stimela-ninja = ["stimela-ninja==0.2.0b1; ...", "dosho==0.2.0b2; ..."]`,
   both with `python_version >= '3.11' and sys_platform != 'win32'`
   (shinobi needs Python 3.11 and imports `fcntl`). On Python 3.10 and on
   Windows the extra installs nothing rather than failing to resolve. It
   cannot be installed together with `recipes` below Python 3.14: Stimela
   2.1.4 needs pydantic < 2, Stimela Ninja pydantic >= 2.14. This is
   documented, not worked around. `pip install rang-core` gets no new
   dependency. The CI pytest job installs the extra (a separate one-line
   change to `.github/workflows/tests.yml`, which the owner can drop).
4. **Evidence.** `tests/test_ninja_recipe.py`: two tests that need shinobi
   (the cabs' inputs against the commands' argparse arguments, and the command
   lines shinobi builds parsed by the commands' own parsers; the recipe's
   steps, wiring, order and settings) and are skipped without it, and two
   static tests that run everywhere (the recipe's marker and usage line; the
   extra's pins and markers). End to end: `tools/oracles/ninja/run.sh`, which
   reuses W5's comparator `tools/oracles/w5/compare.py`.
5. **Docs.** `docs/installation.md` (a row of the extras table and a how-to
   after the Stimela 2 one), one sentence in `docs/gen_cli.py`'s introduction
   (and so `docs/cli.md`), two README lines. No new docs page.

## 2. Environment

- Host: a Linux cloud container (2 cores, 7 GiB), not the host of
  [STATE.md](STATE.md).
- `.venv`: CPython 3.13.18 (uv), `maturin develop --release --locked --extras
  test,casacure,stimela-ninja`; rang-core 0.5.0 editable at the checkout,
  stimela-ninja 0.2.0b1, dosho 0.2.0b2, pydantic 2.14.4, casacure 3.8.35, all
  from public PyPI (`out/environment.txt`). `rang-core`, `ninja` and `gemclean`
  from `.venv/bin`, first on `PATH`.
- The extension was built with Rust 1.97.0 (the host's stable), not the
  project's 1.93.1: rustup could not download 1.93.1 from this host. The
  comparison is between two arms on the same build, so this does not bear on
  the result.
- `.code/` holds `head.txt` (`c29cffd0`), `diff.patch` and `untracked.tgz` of
  the code as run. They were taken before this note's results and the
  tool-timings row were filled in from the run; neither is run by the script.

## 3. Arms and checks

`bash tools/oracles/ninja/run.sh outputs/ninja-<date>-NN` generates A1 small
(`examples/a1_simtruth.py generate small`: 12,480 rows, 64 channels, 4
correlations, 16 antennas, 4 fields), copies it into four arm directories and
uses `examples/ms-to-image/config.yaml` with its strategy, which passes
`rang-core config check` first.

- **S (Stimela Ninja):** `ninja run recipes/rang_chain.py:rang_chain --config
  <run>/config.yaml --ms <run>/S/a1-small.ms`, from `<run>/S`.
- **H (by hand):** `rang-core flag`, `calibrate`, `apply`, `image`, each
  `<run>/config.yaml <run>/H/a1-small.ms`, from `<run>/H`.

Both arms use the default run directory `<ms>.rang-run`. Checks:

1. S equals H on every gate of `tools/oracles/w5/compare.py`: gate 1 (all four
   stages `done`, one receipt per stage with exit 0, each receipt's argv equal
   to arm H's with the arm directory masked), 2a (every MS column's SHA-256),
   2b (every calibration table's cells, keywords and subtables, and its files),
   2c (every FITS data array), 2d (flag versions' FLAG in order).
2. The recipe again on arm S: the log says `skipped` for all four stages, and
   the `stages` of `state.json` are unchanged (attempts, times and summaries).
3. **F (a stage fails):** the configuration with `refant: nope`. `ninja` exits
   1 naming `calibrate` and exit status 1; `state.json` has flag `done`,
   calibrate `failed`, apply and image absent. With the configuration repaired
   the same command resumes: flag skipped, calibrate `running (was failed)`,
   all four `done`.
4. **R (a refusal):** a configuration of `schema: nonsense`. `ninja` exits 1
   naming `flag` and exit status 2; the MS is unchanged (`diff -rq` against
   the generated copy).
5. **Why the `after` edges** (arms W4, W1, E4). The script writes
   `<run>/noafter.py`, which loads the shipped `recipes/rang_chain.py` and
   copies its recipe with every step's `after` emptied (no second copy of the
   recipe). Workers are set with Stimela Ninja's
   `SHINOBI_EXECUTION__MAX_WORKERS`. W4: no edges, 4 workers, expected to fail
   (`ninja` exit 1) with a command refused as `in use by another rang-core
   command`. W1: no edges, 1 worker (the default), expected exit 0 with all four stages
   `done`. E4: the
   shipped recipe, 4 workers, expected exit 0 with all four stages `done`.

## 4. Results (run `outputs/ninja-20261204-02`)

`bash tools/oracles/ninja/run.sh outputs/ninja-20261204-02`, log
`outputs/ninja-20261204-02.log`, comparator output `out/compare.json`, step
times and exit statuses `out/steps.txt`. The script ended `status 0`.

| Check | Result | Verdict |
| --- | --- | --- |
| Chain end to end | `ninja run` exit 0 in 9.8 s; flag, calibrate, apply, image `done` in both arms' `state.json`; one receipt per stage, exit 0 | met |
| Argv of each step | `rang-core <verb> <run>/config.yaml <run>/S/a1-small.ms`: equal to arm H's with the arm masked. Unlike Stimela 2.1.4 (W5 section 5), Stimela Ninja passes the MS path absolute, as given | met |
| 2a: every MS column | all 25 columns' SHA-256 equal, FLAG, FLAG_ROW, DATA, MODEL_DATA, CORRECTED_DATA, WEIGHT, WEIGHT_SPECTRUM and SIGMA included; none unreadable | met |
| 2b: calibration tables | K, G, B, Gsec, F and `F.append`: every cell, keyword and subtable cell equal; every file byte-identical | met |
| 2c: image pixels | 5 FITS files under `image/SIM-TARGET/`, data arrays bitwise equal, no header difference | met |
| 2d: flag versions | `rang_original`, `rang_flag_…`, `rang_calibrate_…`, `rang_apply_…` in both arms, FLAG equal in order | met |
| Second run | exit 0 in 1.7 s; four `done …, skipped` lines; `stages` of `state.json` byte-identical before and after | met |
| A stage fails | exit 1 in 2.3 s, `step 'calibrate' in recipe 'rang-chain' failed (returncode 1)`; `flag=done calibrate=failed` | met |
| Resume after repair | exit 0 in 8.0 s; `calibrate: running (was failed)`; all four `done` | met |
| A refusal | exit 1 in 0.7 s, `step 'flag' in recipe 'rang-chain' failed (returncode 2)`; MS unchanged | met |
| W4: no edges, 4 workers | exit 1 in 1.2 s: the four commands started at once; flag, image and calibrate were refused (`... .rang-run is in use by another rang-core command`) and apply failed for want of calibration tables; `step 'flag' in recipe 'rang-chain' failed (returncode 2)` | fails, as expected |
| W1: no edges, 1 worker | exit 0 in 9.5 s; all four stages `done` | met |
| E4: the shipped recipe, 4 workers | exit 0 in 9.4 s; all four stages `done` | met |
| Static and shinobi tests | `tests/test_ninja_recipe.py`: 4 passed with stimela-ninja installed | met |

Reported, not gated:

- **Summaries and state** with times and arm paths removed are equal, except
  `image/summary.json`'s hash of gemclean's `image-report.json`, as in W5: the
  report holds gemclean's argv with the arm's paths, and per-phase RSS and
  timings.
- **Wall times** (2-core container, not a timing run): generate 6.0 s, config
  check 0.2 s, arm S 9.8 s, arm H 1.5 + 1.1 + 0.8 + 4.9 s, comparator 1.1 s;
  the steps 58 s in all.
- In W4 the step that `ninja` names is whichever concurrent command it sees
  fail first (flag in this run; calibrate in an earlier one), so the script checks the refusal
  message, not the step.

## 5. Limits and what was not checked

- **Exit status.** `ninja` exits 1 both when a command exits 1 (a stage
  failed) and when it exits 2 (refused); its message carries the command's
  status (`returncode 1` or `returncode 2`). A caller that needs the
  difference reads the message or `state.json`.
- **Native backend only.** No container image of rang exists; the container
  and Slurm backends were not tried (out of scope).
- **HOME.** `ninja` writes `~/.shinobi/workspace-owners.json` (and its lock) in
  the user's home on every run.
- **Not run:** macOS, Stimela Ninja's `--sandbox`, containers. Sandbox mode
  would move back only declared outputs, and the cabs declare none (the run
  directory and the MS are written in place), so it is not expected to work.
- **`--force`** is in the cabs but not exposed by the recipe, as in the Stimela
  2 recipe; `--run-dir` is exposed and was checked by the tests, not in a run.
- **Without `after`, at four workers, the chain fails** (W4, section 4).
  The default is one worker, where the recipe without edges also runs (W1),
  so the edges matter only where a user or a configuration raises
  `execution.max_workers`; with them the recipe runs in order at four (E4).
- **The pin is a beta**, and the docs at Stimela Ninja's head describe features
  missing from 0.2.0b1; behaviour here is that of the installed package. A
  future Stimela-2-only key in `rang-cabs.yaml` could break Ninja's loading;
  only the CI job with the extra would catch it.
- The O-CASA slice of W5 was not run: it is not public, and the issue asks for
  a public MS.

## 6. Owner decisions

- **Dosho.** The cabs stay in rang-core, one file for both runners. Mirroring
  them into Dosho, the cab repository Stimela Ninja includes, would put a
  second copy that must follow `rang-cabs.yaml`; not done.
- **The CI extra.** `.github/workflows/tests.yml` installs `stimela-ninja` in
  the pytest job, so the two shinobi tests run in CI (Linux; on Windows the
  extra installs nothing and they skip). Dropping that line leaves only the
  static tests in CI.
- **The extra's name**, `stimela-ninja`, after the PyPI package; `ninja` or
  `stimela3` are the alternatives.
- **When to bump the pin**: at Stimela Ninja's first non-beta release, or when
  `Recipe.add_step` gains `after=`.

## For the coordinator

- **research/README.md**: the index line is in this branch.
- **research/STATE.md**, log, newest first (not edited here):
  `#70, 2026-12-04 (implemented and measured; [stimela-ninja.md](stimela-ninja.md)). New recipes/rang_chain.py runs rang-core flag, calibrate, apply and image under Stimela Ninja 0.2.0b1 (native backend, explicit after edges, its step cache off), from the cabs of recipes/rang-cabs.yaml, unchanged. On A1 small every MS column, calibration table and FITS pixel equals the four commands by hand; a second run skips every stage; a failed stage (exit 1) and a refusal (exit 2) fail the recipe with exit 1, and the repaired run resumes. New optional extra stimela-ninja (Python 3.11+, not Windows; not with recipes below Python 3.14). No novelty claim.`
- **Shared files changed:** `README.md`, `docs/installation.md`,
  `docs/gen_cli.py` and `docs/cli.md` (regenerated), `pyproject.toml` (the
  extra), `CHANGELOG.md`, `research/tool-timings.md`,
  `research/results/mit-relicense-audit/files.csv` (the row for `run.sh`),
  `.github/workflows/tests.yml` (one line). No Python or Rust code of rang
  changed. The pyproject change triggers the wheels workflow.
- **Not removed:** `outputs/ninja-20261204-02` (684 MB, mostly the MS copies).
