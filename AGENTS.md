# snelkat working conventions

snelkat is the project and the PyPI distribution; `snel` is its Python package
and its command line. It was called rang, rang-core or ra-ng before 2026-12-21,
and older records keep those names. The project's direction, audiences and scope
are in `research/vision.md`.

This file is for every person and every coding agent (Claude, Codex or any
other) working in this repository. Part 1 applies to everyone. Part 2 applies
only to the owner and to agents working in the owner's checkout on the owner's
instruction; contributors can skip it. Task procedures for agents are in
`docs/agents/`; `.claude/skills/` holds thin wrappers that point there.

## Part 1: everyone

### Start here and leave a trail

- Read `research/README.md` for the research index and `research/STATE.md` for
  the latest progress before starting work. Gain-TV-guided flagging
  (`research/flagging-verdict.md`) and beam and pointing
  (`research/b1-3-pointing-selfcal.md`) are both closed as null.
- Save meaningful progress, exact run paths, seeds/settings, provenance, checks,
  rejected/null outcomes and next steps in the repository as work proceeds.
  Distinguish proposed, implemented and measured work. Link compact result
  archives; raw observations and generated checkpoints belong in ignored outputs.
- Record negative and null results as carefully as positive ones; do not drop a
  failed arm, seed or protocol. Keep scientific status and handoff links current.
- Wall-time pipeline tool runs and add a row to `research/tool-timings.md`
  (name the host when it is not the one in `research/STATE.md`).

### How changes reach main

- Contributors and their agents open a pull request against `main` from a
  branch or fork; `CONTRIBUTING.md` gives the route.
- CI: `tests` (ruff, ruff format, cargo fmt, clippy with warnings as errors,
  cargo test for the root crate and `core/`, pytest and the output-hash gate
  on Linux and Windows against the branch's extension) runs on every pull request and on every push,
  to `main` too; `docs` (notebooks on the public fixture, the
  CLI page check, `sphinx-build -W`) on pull requests, and `wheels` when the
  pull request touches `core/`, `src/`, `Cargo.*`, `.cargo/`, `pyproject.toml`
  or `tools/wheel/`. A session runs `python tools/check_all.py --quick`, pushes
  its branch (`git push -u origin <branch>`) and reads the run with
  `gh run list` / `gh run watch` (`docs/agents/check-and-ci.md`). CI has no
  archives or oracles (CASA, QuartiCal, WSClean), so their gates still need
  the full local check (`python tools/check_all.py`, which builds the
  extension itself), run by the session or left to the coordinator's one
  merge check; report which in the pull request or hand-back.
- After every push, to `main` or any branch, read that commit's CI runs
  (`gh run list --branch <branch> -L 3`, `gh run view <id> --log-failed`) and
  fix a red run before moving on: each failure mails the owner. Frequent
  causes: a stale `docs/cli.md` (`python docs/gen_cli.py`), a new `SNEL_*`
  variable missing from `snel.core.ENVIRONMENT`.
- Hand back (or merge) only a head whose `tests` run is green on Linux and
  Windows: `python tools/ci_gate.py --wait <branch>` exits 0 only then; quote
  its run URL in the hand-back (`docs/agents/check-and-ci.md`, issue #526).
- Never force-push a shared branch; never rewrite `main`.
- Commit under your own name and address. An agent commits as the person it
  works for, never under an agent or bot identity of its own.
- AI attribution trailers (co-author lines, generated-by footers): the project
  prefers commits without them; contributors decide for their own commits.

### Claims

- Full verification is for two things only: **releases** (the release gates,
  e.g. the UHF gate for v0.5.0) and **scientific work** (a claim that results
  get better: image or calibration quality, flagging accuracy, or a published
  comparison with a state-of-the-art tool). These bring, before the claim is
  recorded:
  - a proposal note in `research/` (hypothesis, data, settings, decision rule),
    committed before the code that tests it;
  - a frozen tolerance;
  - an oracle: the upstream tool or reference path the result is checked
    against;
  - the measurement, with its run paths, seeds and receipts.

  Later changes to the protocol are dated and labelled post hoc.
  `research/f3-flagger.md` is a worked example.
- Scientific work reaches `main` in two steps (owner, 2026-12-12;
  `research/eval-ladder.md`):
  - **Merge on a cut.** Behind an option, off by default and byte-identical
    off, with the note's frozen rule read on a cut that runs in an hour or
    two. The merge makes no claim: the CHANGELOG says the option is unmeasured
    at full size, and the option gets a row in `research/batch-list.md`.
  - **Claim at the batch run.** A full-size run on `main`, weekly on nash,
    compares the defaults with every listed option switched on, on a fixed
    set. Better under the options' frozen rules: the claim is recorded and the
    default goes to the owner. Worse: the list is bisected by halves. A change
    in `main`'s own results since the last batch run is bisected over the
    merges between them.
  - No full-size arm per idea before the merge. Release gates are unchanged.
- Everything else, including speed-ups, I/O, memory, refactors and new
  formats, merges on ordinary checks:
  - the test suite and the gain-hash gate;
  - for a change that should not alter results, byte-identical outputs on
    fixtures or a small cut, or agreement within a tolerance written in the
    pull request;
  - for a speed-up, a timing on a small cut, labelled as such.

  No frozen note and no full-size run. Iterate on cuts that run in an hour or
  two, and merge piece by piece. Full-size timings are collected at the next
  release gate.
- Novelty must target demonstrably higher calibration/imaging quality at
  comparable cost, or comparable quality with materially lower runtime/resource
  use than a relevant state-of-the-art method. Wins against weak baselines and
  software reimplementations alone do not establish novelty. Record matched
  accuracy/cost comparisons and negative results.
- Validate numerical correctness before claiming a performance or scientific
  improvement; for a speed-up, byte-identity or the written tolerance is that
  validation.
- Share a host through `tools/heavy_lock.py` (the main checkout's copy): builds,
  tests, the full check and campaigns as shared jobs,
  `run --slots N --mem G -- <command>` with honest thread and memory figures;
  timing and tuning runs exclusive (`run -- <command>`), which waits for an
  otherwise idle host. Keep the host busy; don't oversubscribe it.
  `--priority critical` (served first, never preempting) is for the release's
  critical path only, on the coordinator's word; everything else queues normal.
- **Speed and quality first** (owner, 2026-12-09: "the highest quality,
  fastest, easiest to use and correct piece of radio astronomy software"):
  - every step should become the fastest and most accurate available at its
    task, easy to use and correct;
  - every possible improvement is an issue on a release milestone, labelled
    `kind:` (speed, quality, usability, correctness) and `area:`; a new one
    found during work is filed, not left in a note;
  - when hosts are idle, agents pick from the first wave in
    `research/improvement-backlog.md`, in its order.

### Layout

| Path | Contents |
| --- | --- |
| `python/snel` | the Python package and the `snel` command line |
| `core/`, `src/` | the Rust core (`core/py` builds the extension `snel._core`); the root crate |
| `history/` | the frozen campaigns' recipes, containers and modules |
| `research/` | reports and compact result archives |
| `docs/`, `formal/` | the documentation site (task procedures in `docs/agents/`); Lean proofs |

`notebooks/`, `examples/`, `recipes/`, `tests/`, `tools/` and `data/` hold what
their names say. Raw data and run outputs go in ignored `outputs/`.

### Scope

- snelkat aims to be the home for agentic radio astronomy: beginners learn from
  notebooks and by asking questions, astronomers make science-grade images and
  time series, algorithm scientists improve the code and contribute it back.
- MeerKAT first (`research/meerkat-scope.md`); keep LOFAR in mind, with
  telescope specifics behind the existing boundary, and do not generalise before
  a second telescope's data and oracle exist.
- Time series means pulsars and transients (FRBs, GRBs); new scope,
  scoped in a note before anything is built.
- Use GPU acceleration where it pays, but stay cross-platform: every GPU path has
  a CPU path with the same result within a written tolerance.
- Use simulations and comparisons to test research hypotheses; distinguish proposed methods, implemented methods and measured results.
- Preserve reproducible experiment settings, seeds, data provenance and relevant negative results.
- Inspect CARACAL's shipped MeerKAT strategies and flag-worker semantics when
  verifying flagging methods; a reduced kernel ablation is not a full CARACAL baseline.

### Implementation languages

- Use Rust for computational kernels and performance-sensitive simulation and calibration work.
- Use Python for astronomer-facing interfaces, experiment scripting and pipeline orchestration.
- Install Python packages from public PyPI only (`https://pypi.org/simple`).
- The owner explicitly requested JAX DFT prediction and automatic
  differentiation for the smooth pointing-solver reference path; retain it and
  the existing Rust baseline.

## Part 2: the owner only

These rules hold for the owner and for agents working in the owner's checkout on
the owner's instruction. They do not apply to contributors.

### Commits and pushes

- The owner commits to main directly and authorizes regular pushes of verified
  checkpoints to origin/main so astronomers can follow progress. Run the full
  local checks before every commit; push normally, never force-push.
- Always use `gijsmolenaar@gmail.com` for non-Spotify or public work, including
  this repository. Do not use a Spotify email for snelkat commits.
- Commits use the owner's Git identity. Do not substitute an agent or bot identity.
- Never add agent signatures, AI attribution, generated-by footers or co-author
  trailers to commit messages. Never name Codex or OpenAI as a co-author. Never
  include a Spotify email address in a snelkat commit message, author or committer
  identity.
- Use public PyPI only, never the Spotify package registry.
- Follow the owner's global Git and pre-commit verification rules.

### Coordinator habits

- The owner's main checkout stays on `main`; branch work goes in a worktree
  (`~/Worktrees/rang/<branch>`), merged and pushed by the coordinator.
- Plans and their open owner decisions live in `research/` (now
  `research/finish-plan.md` and `research/vision.md`); a task's report ends with
  a section for the coordinator. A background task keeps
  `outputs/status/<task>.md` (under 15 lines, updated at least every 30
  minutes) and hands back in about 15 lines.
- Development runs natively on Windows; WSL only for the Linux oracles. Large
  data goes on `D:\rang`, not C:.

### Who does what (owner, 2026-12-22)

| Role | Responsible for |
| --- | --- |
| The owner | Goals, science choices, releases, and anything sent or published in the owner's name. |
| The project coordinator (Claude) | Planning, priorities, the paper, literature, drafts of outgoing messages, and reviewing Codex's designs. |
| The host coordinator (Claude, on the owner's workstation) | Every run on the shared hosts, full checks and merges, and briefing Codex. |
| Codex | The larger code work of the current milestone, and reviewing Claude's code. |
| Antigravity | The GPL-to-MIT rewrite, when it has capacity (not started). |

1. Every issue has one owner, set in the GitHub project's Owner field, so no
   two agents touch the same files.
2. The writer never approves their own work: Codex reviews Claude's code, and
   Claude reviews Codex's.
3. Only the host coordinator merges to `main` or runs jobs on the shared hosts.
   A science change still needs the owner's yes.
