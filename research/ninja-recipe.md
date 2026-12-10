# The rang chain as a Stimela Ninja recipe (issue #70)

GitHub issue #70: run `rang-core flag`, `calibrate`, `apply` and `image` as a
[Stimela Ninja](https://github.com/shinobi-dosho/stimela-ninja) (Stimela 3.0)
recipe, next to the Stimela 2 recipe of [W5](w5-stimela.md). Branch
`stimela-ninja` from main `850df5c7`, 2026-12-04, host glacier (the run in
WSL, see section 2).

**Since 2026-12-09 the recipe is the one of section 5** (pull request #72:
the cabs of the Stimela 2 recipe, explicit `after` edges, Stimela Ninja
0.2.0b1). Sections 1 to 4 describe the first version of 2026-12-04 (Stimela
Ninja 0.1.0, cabs in Python, ordered by an echoed `ms` output) and are kept
as measured.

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

Run `tools/oracles/ninja/run.sh ~/Build/tmp/20261204-stimela-ninja/run-02`
in WSL under `heavy_lock.py run --slots 3 --mem 6`, code `88eedce2` (empty
`diff.patch`). Compact receipts in
[results/ninja-recipe-20261204-02/](results/ninja-recipe-20261204-02/)
(`compare.json`, `steps.txt` with wall s, peak KB and exit per step,
`rerun.txt`, `fail.txt`, `force.txt`, `environment.txt`, `inputs.txt`,
`head.txt`). A first run (`-01`, the same code uncommitted) gave the same
verdicts.

| Done-when box (issue #70) | Measured | Verdict |
| --- | --- | --- |
| Recipe runs the chain end to end, exit 0 | `ninja run` exit 0; flag, calibrate, apply, image `done` in `state.json`, one receipt per stage, each exit 0 | met |
| Every main-table column bit-identical | all 25 columns' SHA-256 equal (FLAG, FLAG_ROW, DATA, MODEL_DATA, CORRECTED_DATA, WEIGHT_SPECTRUM and the rest) | met |
| Calibration tables bit-identical | K, G, B, Gsec, F, `F.append`: every cell, keyword and subtable cell equal, every file byte-identical | met |
| FITS pixels bit-identical | 5 FITS files: data arrays bitwise equal, no header difference | met |
| Rerun skips the finished stages | exit 0; four receipts added, each stage logs `done ..., skipped`; SHA-256 of every file of the MS, `calibrate/` and `image/` unchanged | met |
| A failing stage fails the recipe | F1: image exits 1 (`image.gemclean ... not found`), `ninja run` exits 1. F2: calibrate refuses (exit 2), `ninja run` exits 1, apply and image never start (receipts flag:0, calibrate:2 only) | met |
| Test of the cabs' inputs against the commands, skipped without stimela-ninja | `tests/test_ninja_recipe.py`: 4 passed in the WSL venv; on Windows the two import tests skip | met |
| Optional pinned extra, `pip install rang-core` unchanged, Stimela 2 recipes unchanged | section 1; the test checks the pin and the untouched `recipes` extra; `recipes/*.yaml` not modified | met |

Also measured:

- **argv.** The receipts' commands are `rang-core <verb> <config> <ms>`
  with absolute paths in both arms, equal once the arm directory is removed
  (W5's gate 1, which Stimela 2 missed by handing over a relative MS path, is
  met here). One cab alone with `--run-dir` and `--force` ran
  `rang-core flag CONFIG MS --run-dir RD --force`, exit 0.
- **Reported, not gated:** stage summaries and `state.json` with times and
  arm paths removed are equal except `image/summary.json`'s hash of
  gemclean's `image-report.json` (argv and timings), as in W5.
- **Wall times** (shared host, not timing measurements): arm S 7.2 s for the
  chain under Ninja; arm H 1.1 + 1.3 + 0.7 + 3.3 s; the rerun 1.2 s; the
  whole script 25 s.

## 4. Limits

- Native backend only; there is no rang container image, so Ninja's
  container and Slurm backends were not tried (out of scope in the issue).
- Windows is unsupported by stimela-ninja 0.1.0 (section 2); macOS untested.
- One small simulated MS. The interface adds no computation, so a larger
  MS would test rang, not the recipe.
- `selfcal`, the research recipes and offloading (`ninja compile`) are not
  covered.

## 5. The Stimela 2 cabs and `after` edges (2026-12-09, pull request #72)

Pull request [#72](https://github.com/gijzelaerr/rang-core/pull/72)
(Sphesihle Makhathini; branch `issue-70-stimela-ninja` from main `c29cffd0`,
2026-12-04) implemented issue #70 on its own while section 1's version was
merged to main. Its design replaces section 1's. From main's version the file
name `recipes/rang_ninja.py`, the entry `chain` and the single cabs are kept,
so the command lines of [docs/howto/stimela.md](../docs/howto/stimela.md) stay
valid. Post hoc to sections 1 to 4, which are not edited.

### 5.1 Decisions

1. **Cabs.** `recipes/rang_ninja.py` reads the cabs of the Stimela 2 recipe,
   `recipes/rang-cabs.yaml`, through `shinobi.loaders.yaml_cab.load_file`,
   instead of section 1's second copy in Python. One cab source serves both
   runners and the Stimela 2 files stay byte-identical. Each cab is a binary
   cab whose command is the console script (`rang-core flag` and so on), so
   receipts, thread caps and exit statuses are those of the command a user
   types. A YAML cab puts the options before the positionals
   (`rang-core calibrate --run-dir D --force CONFIG MS`), which rang's parser
   reads to the same values; the chain passes no options, so its argv is the
   one typed by hand.
2. **Ordering.** The stages share the MS and the run directory, which no step
   declares as an output, so Stimela Ninja sees no data edge between them. The
   recipe gives each `StepRef` an explicit `after` edge on the stage before
   it, with `backend="native"` and `cache=False` on the `Recipe`.
   `Recipe.add_step` has no `after=` in 0.2.0b1, so the recipe builds the
   `StepRef`s directly. Without the edges the chain fails at four workers
   (5.2, arm W4). Section 1 ordered the steps by an echoed `ms` output, which
   the YAML cabs do not have.
3. **Single cabs.** `flag`, `calibrate`, `apply` and `image` are module names
   for the loaded cabs, each copied with `backend="native"` (Stimela Ninja's
   default backend is a container), so
   `ninja run recipes/rang_ninja.py:calibrate ... --force` runs one stage as
   in section 1, now with `--keep-stale-code` (issue 272) from the YAML too.
4. **Extra.** `stimela-ninja = ["stimela-ninja==0.2.0b1; ...", "dosho==0.2.0b2; ..."]`,
   both with `python_version >= '3.11' and sys_platform != 'win32'`. Dosho
   formats the command line. Below Python 3.14 the extra cannot be installed
   together with `recipes`: Stimela 2.1.4 needs pydantic < 2, Stimela Ninja
   pydantic >= 2.14. Documented, not worked around.
5. **Tests.** `tests/test_ninja_recipe.py`: the two static tests (the file's
   marker, usage line and single cab source; the pins and their markers, the
   untouched `recipes` extra) and the two that need shinobi (the cabs' inputs
   against the commands' argparse arguments, `--keep-stale-code` included, and
   the argv shinobi builds parsed back by rang's parser; the recipe's steps,
   wiring, `after` edges, settings and graph).
6. **Oracle script.** One `tools/oracles/ninja/run.sh` with both versions'
   arms: S against H through W5's comparator; the rerun (four `skipped`, no
   output file changed, the stages of `state.json` unchanged); S2, one cab
   alone, then again with `--force`; F, a stage that fails (exit 1) and the
   resume after the repair; R, a refusal at flag (exit 2); C, a refusal at
   calibrate and the resume; W4, W1 and E4, the recipe without and with its
   `after` edges at four workers and one. Section 3's F1 and F2 are replaced
   by F, R and C, which check more (the named step and return code,
   `state.json`, the resume, the unchanged MS). The pull request's failing
   stage was calibrate with `refant: nope`, which exited 1 at its base
   `c29cffd0`; current main refuses that configuration before anything is
   written (exit 2), so it became arm C, and F fails the image stage with a
   missing `image.gemclean`, as section 3's F1 did. Every check sets the
   script's exit status.
7. **Docs.** `docs/howto/stimela.md` (install from a clone, since the recipe
   is not in the wheel; the `after` edges; `ninja`'s exit status; the file in
   the home directory), the row in `docs/installation.md`.

### 5.2 Measured in the pull request (its host, not re-measured here)

Run `outputs/ninja-20261204-02` on the contributor's host: a Linux cloud
container (2 cores, 7 GiB), CPython 3.13.18, rang-core 0.5.0 at `c29cffd0`
built with Rust 1.97.0 (both arms on the same build), stimela-ninja 0.2.0b1,
dosho 0.2.0b2, pydantic 2.14.4, casacure 3.8.35. The recipe was
`recipes/rang_chain.py:rang_chain`, the pull request's file before it was
ported onto `recipes/rang_ninja.py`; the script was the pull request's
`run.sh`, which ended `status 0`. The run directory is not in this
repository. A1 small with `examples/ms-to-image/config.yaml`, as section 3.

| Check | Result | Verdict |
| --- | --- | --- |
| Chain end to end | `ninja run` exit 0 in 9.8 s; flag, calibrate, apply, image `done` in both arms' `state.json`; one receipt per stage, exit 0 | met |
| Argv of each step | `rang-core <verb> <run>/config.yaml <run>/S/a1-small.ms`: equal to arm H's with the arm masked (Stimela Ninja passes the MS path absolute, as given) | met |
| Every MS column | all 25 columns' SHA-256 equal; none unreadable | met |
| Calibration tables | K, G, B, Gsec, F and `F.append`: every cell, keyword and subtable cell equal; every file byte-identical | met |
| Image pixels | 5 FITS files, data arrays bitwise equal, no header difference | met |
| Flag versions | `rang_original`, `rang_flag_…`, `rang_calibrate_…`, `rang_apply_…` in both arms, FLAG equal in order | met |
| Second run | exit 0 in 1.7 s; four `done …, skipped` lines; `stages` of `state.json` byte-identical before and after | met |
| F: a stage fails | exit 1 in 2.3 s, `step 'calibrate' in recipe 'rang-chain' failed (returncode 1)`; `flag=done calibrate=failed` | met |
| F: resume after repair | exit 0 in 8.0 s; `calibrate: running (was failed)`; all four `done` | met |
| R: a refusal | exit 1 in 0.7 s, `step 'flag' in recipe 'rang-chain' failed (returncode 2)`; MS unchanged | met |
| W4: no edges, 4 workers | exit 1 in 1.2 s: the four commands started at once; flag, image and calibrate were refused (`... .rang-run is in use by another rang-core command`) and apply failed for want of calibration tables | fails, as expected |
| W1: no edges, 1 worker | exit 0 in 9.5 s; all four stages `done` | met |
| E4: the recipe, 4 workers | exit 0 in 9.4 s; all four stages `done` | met |

In W4 the step that `ninja` names is whichever concurrent command it sees
fail first (flag in that run, calibrate in an earlier one), so the script
checks the refusal message, not the step. Wall times are from a 2-core
container and are not timing measurements.

### 5.3 Limits added by the pull request

- **Exit status.** `ninja` exits 1 both when a command exits 1 (a stage
  failed) and when it exits 2 (refused); its message carries the command's
  status (`returncode 1` or `returncode 2`). A caller that needs the
  difference reads the message or `state.json`.
- **HOME.** `ninja` keeps `~/.shinobi/workspace-owners.json` (and its lock)
  in the user's home. The pull request reports a write on every run; in WSL
  on glacier the two files exist and the runs of 2026-12-09 (5.5) left their
  modification times at 2026-12-04, so a write per run was not confirmed
  here.
- **Not run:** macOS, Stimela Ninja's `--sandbox`, containers, Slurm. Sandbox
  mode would move back only declared outputs, and the cabs declare none (the
  run directory and the MS are written in place), so it is not expected to
  work.
- **`--force`** is in the cabs but not exposed by the chain, as in the
  Stimela 2 recipe; a single cab takes it (5.1, item 3).
- **Without `after`, at four workers, the chain fails** (W4). The default is
  one worker, where the recipe without edges also runs (W1), so the edges
  matter only where a user or a configuration raises `execution.max_workers`.
- **The pins are betas**, and the docs at Stimela Ninja's head describe
  features missing from 0.2.0b1; behaviour here is that of the installed
  package. A future Stimela-2-only key in `rang-cabs.yaml` could break
  Ninja's loading; the CI job with the extra would catch it.

### 5.4 The pull request's questions for the owner

The beta pins were accepted by the owner in the pull request on 2026-12-06,
until a stable 0.2.0 is out. The rest are the recommendations of the review
of 2026-12-07, which the owner can overrule; the port follows them.

- The pytest job in CI keeps the extra, so the shinobi tests run on Linux.
- The cabs stay in rang-core, one file for both runners; they are not
  mirrored to Dosho until a second consumer exists.
- The extra keeps the name `stimela-ninja`.
- The pins move to the first non-beta release of Stimela Ninja when it
  appears, or when `Recipe.add_step` gains `after=`.

### 5.5 Rerun on main (run `-01` of 2026-12-09)

The ported recipe (5.1) at commit `b75f2dbf` on main `effff6f4` (empty
`diff.patch`), `tools/oracles/ninja/run.sh
~/Build/tmp/20261209-ninja-rebase/run-01` in WSL on glacier under
`heavy_lock.py run --slots 3 --mem 6`. Environment: CPython 3.14.8, rang-core
0.6.0 with the extension built at main `df6261c4`, an ancestor of
`effff6f4`, with `maturin develop --release --locked` (no file under `core/`,
`src/` or `Cargo.*` differs between `df6261c4` and `b75f2dbf`; Rust 1.99.1,
WSL's stable, not the project's 1.93.1; both arms on the same build),
stimela-ninja 0.2.0b1, dosho 0.2.0b2, pydantic 2.14.4, casacure 3.8.35. Data
and configuration as section 3. The script ended `status 0`; compact
receipts in
[results/ninja-recipe-20261209-01/](results/ninja-recipe-20261209-01/)
(`compare.json`, `steps.txt` with wall s, peak KB and exit per step,
`rerun.txt`, `fail.txt`, `force.txt`, `environment.txt`, `inputs.txt`,
`inputs.sha256`, `head.txt`, `run.log`).

| Check | Measured | Verdict |
| --- | --- | --- |
| Chain end to end | `ninja run recipes/rang_ninja.py:chain` exit 0 in 5.3 s; all four stages `done` | met |
| S equals H | gates 1, 2a, 2b, 2c, 2d of `tools/oracles/w5/compare.py` true: the receipts' argv, all 25 MS columns, the calibration tables, 5 FITS arrays, the flag versions | met |
| Second run | exit 0 in 1.0 s; four `skipped`; SHA-256 of every file of the MS, `calibrate/` and `image/` unchanged; the stages of `state.json` unchanged | met |
| S2: one cab alone | `...:flag --run-dir RD` exit 0, then with `--force` exit 0 and not skipped; receipts flag:0 flag:0 | met |
| F: a stage fails | `image.gemclean` missing: exit 1, `step 'image' in recipe 'rang-chain' failed (returncode 1)`; flag, calibrate, apply `done`, image `failed` | met |
| F: resume after repair | exit 0 in 3.5 s; three stages skipped, `image: running (was failed)`; all four `done` | met |
| R: a refusal at flag | `schema: nonsense`: exit 1, `step 'flag' ... failed (returncode 2)`; no receipt, MS unchanged | met |
| C: a refusal at calibrate | `refant: nope`: exit 1, `step 'calibrate' ... failed (returncode 2)`; flag `done`, apply and image never start; after the repair flag is skipped and all four are `done` | met |
| W4: no edges, 4 workers | exit 1 in 0.5 s, a command refused as `in use by another rang-core command` | fails, as expected |
| W1: no edges, 1 worker | exit 0 in 5.2 s; all four `done` | met |
| E4: the recipe, 4 workers | exit 0 in 5.2 s; all four `done` | met |
| Tests | `tests/test_ninja_recipe.py` 4 passed in the WSL venv (8 with `tests/test_w5_recipes.py`); on Windows the two shinobi tests skip | met |

Wall times (shared host, not timing measurements): arm S 5.3 s under Ninja
against 0.7 + 1.0 + 0.6 + 2.7 s by hand; the steps 39 s in all, peak RSS
406 MB (image). Not run here: macOS, containers, Slurm, `--sandbox`, and the
full `tools/check_all.py` (left to the merge check).

**2026-12-10, correction.** The receipt lists in this run's `fail.txt` and
`rerun.txt` are sorted by the receipts' start second alone, so stages that
started in the same second are listed out of order (`C-refuse: ... receipts:
calibrate:2 flag:0`). The stage statuses, exit codes and every check are
unaffected: no check reads the order of a list with more than one stage. The
archive is left as written; `run.sh` now breaks a tie by the time the
receipt file was written, and the runs of 5.6 list them in order.

### 5.6 After the review of pull request 451 (runs `-01` and `-02` of 2026-12-10)

The review found six things, all changed:

- `CHANGELOG.md` and the how-to say what changed for a recipe written from
  the 0.6.0 how-to: the cabs and `chain` have no `ms` output (order the steps
  with `after`), and the keys of `CABS` are the cabs' names.
- `ninja run ...:chain --help` and `...:<verb> --help` describe each option
  again. Stimela Ninja 0.2.0b1 keeps an input's `info` from the YAML in the
  cab's `field_meta` and builds the help from the fields' descriptions, which
  it leaves empty; the recipe copies the one to the other, and
  `tests/test_ninja_recipe.py` compares the help with `rang-cabs.yaml`.
- `run.sh` orders a receipt list by start second, then by the file's write
  time (the correction in 5.5).
- `run.sh` needs Linux: it uses GNU `realpath -m`, `time -f`, `sha256sum`,
  `sort -z` and `sed`. Its header said Linux or macOS.
- 5.5 names the commit the extension was built at.
- The how-to names the minimum Python: on 3.10 the extra installs nothing.

Run `-01`: commit `dbd47192` (these changes on the branch as merged with
main `9d2cbef3`), the extension rebuilt at that commit (`maturin develop
--release --locked`, 153 s, Rust 1.99.1). Run `-02`: commit `068b8c35`, the
same with main `fc26816a` merged in (apply in one pass, #441); no file under
`core/`, `src/` or `Cargo.*` differs from `dbd47192`, so the same build.
Both: `tools/oracles/ninja/run.sh ~/Build/tmp/20261210-ninja-review/run-NN`
in WSL on glacier under `heavy_lock.py run` (shared; `-01` in a 6-slot job
with the build, `-02` in 3 slots), empty `diff.patch`, environment as 5.5,
`status 0`, all 20 checks `ok`. Receipts in
[results/ninja-recipe-20261210-01/](results/ninja-recipe-20261210-01/) and
[results/ninja-recipe-20261210-02/](results/ninja-recipe-20261210-02/).

| Check | `-01` (`dbd47192`) | `-02` (`068b8c35`) |
| --- | --- | --- |
| Chain end to end | exit 0 in 5.3 s | exit 0 in 6.0 s |
| S equals H (gates 1, 2a to 2d) | all true | all true |
| Second run | exit 0 in 1.1 s, four skipped, no file changed | exit 0 in 1.6 s, four skipped, no file changed |
| S2: one cab alone, then `--force` | receipts flag:0 flag:0 | flag:0 flag:0 |
| F: image fails | exit 1, receipts flag:0 calibrate:0 apply:0 image:1 | the same |
| F: resume | exit 0, three skipped, then flag:0 calibrate:0 apply:0 image:0 | the same |
| R: refusal at flag | exit 1 (returncode 2), no receipt, MS unchanged | the same |
| C: refusal at calibrate | exit 1 (returncode 2), receipts flag:0 calibrate:2 | the same |
| W4: no edges, 4 workers | exit 1, refused as in use | exit 1, refused as in use |
| W1 and E4 | exit 0, all four `done` | exit 0, all four `done` |
| Tests | 9 passed (5 in `tests/test_ninja_recipe.py`) | 9 passed |

Wall times (shared host, not timing measurements): `-01` the steps 40 s, the
chain 5.3 s against 0.6 + 1.3 + 0.7 + 2.8 s by hand; `-02` the steps 46 s,
the chain 6.0 s against 0.8 + 1.4 + 0.7 + 4.0 s; peak RSS 406 MB (image) in
both. Not run: macOS, containers, Slurm, `--sandbox`.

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
- **2026-12-09, pull request #72 (section 5).** Shared files changed by the
  port: `pyproject.toml` (the extra's pins), `CHANGELOG.md`,
  `docs/howto/stimela.md`, `docs/installation.md`, `research/README.md`,
  `research/tool-timings.md`, the provenance register. `.github/workflows/`,
  `tools/check_all.py`, `docs/gen_cli.py` and `docs/cli.md` are unchanged. The
  pyproject change triggers the wheels workflow. Pull request #72 itself
  cannot be updated (the contributor's branch does not allow maintainer
  edits); it is superseded by this branch and closes with issue #70.
- **2026-12-10, review of pull request 451 (section 5.6).** Six findings
  changed; rerun twice, the second at the head merged with main `fc26816a`.
  The recipe's `--help` text depends on a field of Stimela Ninja's cab model
  (`field_meta[name].info`); the test fails if a new pin drops it.
