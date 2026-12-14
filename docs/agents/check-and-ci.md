# Check a branch: quick check, push, CI

For: any agent session that changed code on a branch and needs to know it
passes. Ends in a branch whose CI run is green, and in a coordinator merge
check that is the one full local check the change gets. Background and
measurements: `research/speedup-tools.md`.

On the development host about eight sessions share one 16-thread machine
through the heavy lock (`tools/heavy_lock.py`). A full local check holds 8
slots for 20-50 min; the same tests on GitHub's runners cost the host nothing
and, on this public repository, cost nothing either (standard GitHub-hosted
runners are free for public repositories, per GitHub's Actions billing page).
So a session lets CI run the tests and keeps the host for what CI cannot do.

## 1. Quick check before pushing

```sh
python tools/check_all.py --quick
```

Any Python 3.10+ starts it, from PowerShell, cmd or Git Bash. It takes the
heavy lock itself (shared, 4 slots, 8 GB), so do not wrap it in another
`heavy_lock.py run`. If it is wrapped anyway, it sees `RANG_HEAVY_LOCK_HELD`
(set by `heavy_lock.py run` for its child) and runs inside the outer hold
instead of queueing behind it; any nested `heavy_lock.py run` does the same,
with a warning when it asks for more than the hold. It runs ruff, ruff format, `git diff --check`, cargo fmt,
clippy with warnings as errors, the root and core Rust tests (cargo with
`--locked`, as CI), the extension build into this worktree's `.venv` (created
with `uv` if missing, topped up with any extra added since; ruff and maturin
at the versions CI pins), the whole pytest suite (as CI's `tests` job; since
issue #429: on 2026-12-09 a selection by the diff left out the whole-FITS
comparisons a branch then failed on CI), the gain-hash gate and
the output-hash gate (`tools/output_hash_gate.py`, about 40-50 s: every stage of
A1 small, flag to one selfcal round (Sp), one Sd round at the
`selfcal.solver_flags` default (issue #459) and `rang-core lightcurve` on
image's outputs (issue #515: the CSVs, the snapshot FITS and `lightcurve.json`
without its wall times and path; about 1 s), hashed against this platform's reference
in `tests/data/output-hashes/a1-small.json`; `research/determinism-matrix.md`).
A change that should keep results must keep every hash; an intended change of
outputs records the new reference with `python tools/output_hash_gate.py
--update` in the same commit, so the change shows in the diff. A new case is
recorded with `--add`, which keeps the recorded cases as they are and refuses
when any of them differs. CI's `tests` job runs the same gate on Linux and
Windows (section 2), so a forgotten `--update` shows red there too.

On Windows it then runs the **Linux leg**: the test files that skip on
Windows and run on CI's Linux runner (a POSIX or `/proc` skip mark, or
`shinobi` from the Linux-only `stimela-ninja` extra, or conftest's `symlink`
fixture, which needs Developer Mode on Windows; `linux_only_tests`)
and that the diff can affect (`affected_tests`: changed tests, tests that
import a changed module or any module that imports one, directly or not, a
Rust change reaching every importer of `rang._core`, and tests that name a
changed file, tool or recipe). They run in WSL (`--wsl-distro`, default
`Ubuntu`) on a mirror of the worktree on WSL's own disk,
`~/Build/cache/rang-quick-linux` (one leg at a time, `flock`; safe to delete,
it rebuilds), with its own venv carrying CI's pytest extras and an
incremental `maturin develop`. When the diff changes Rust (`core/`, `src/`,
`Cargo.*`) the leg first runs CI's clippy with warnings as errors for the
root crate and `core/` on Linux, where `cfg!(target_os = "linux")` and
`#[cfg(unix)]` code differ (memlimit-71, 2026-12-03, went red on a
constant assertion only Linux's clippy saw; 13 s cold, 0 s warm). A selected test that skips for a missing
import fails the leg. On glacier (`LINUX_LEG_HOSTS`) a missing WSL fails the
check; elsewhere the leg says it did not run. `--linux always` runs every
Linux-only file, `--linux off` none (the full check's default). Still
CI-only: the Slurm tests (`tests/test_spool_launch.py`, one in
`tests/test_dask.py`), which need CI's one-node cluster; the Rust tests on
Linux (a build of about 135 s in the mirror plus the run, over the budget);
and tests that only fail on a loaded runner (timing and process-tree
measurements, issue #444). On a Linux host (nash) quick does not run the
Windows-only tests (Job Objects) that CI's Windows runner runs.
On glacier with warm targets the quick check takes about 7 min (413 s on
2026-12-09: pytest 251 s, Linux leg 23 s; research/tool-timings.md); a
fresh worktree adds about 20 min of Rust builds once.
It leaves out the two `gpu` steps. The log is
`outputs/check/<UTC time>-quick.log`, and the last line says
`check_all: PASS` or `check_all: FAIL`.

The wrapper also fixes the set-up faults that used to fail checks:
`RANG_ARCHIVE_OUTPUTS` mangled by Git Bash, or unset (`rang.check` repairs it,
or defaults to the WSL checkout's outputs when that exists); target
directories built by another rustc (E0514); and an outer `VIRTUAL_ENV` that
would receive the extension instead of this worktree's venv.

## 2. Push the branch and read CI

```sh
git push -u origin <branch>
gh run list --branch <branch> --workflow tests --limit 3
gh run watch <run-id> --exit-status
```

A pre-push hook (`tools/githooks/pre-push`, enabled for the main checkout
and every worktree by `git config core.hooksPath tools/githooks`) runs
`tools/prepush_check.py` in about a second. It refuses the push when a note
in `research/` is missing from `research/README.md`, a source file lacks its
SPDX line or its row in the provenance register
`research/results/mit-relicense-audit/files.csv` (own new code:
`<path>,<lines>,a,-,-,-,0,-,-`; CONTRIBUTING.md "Licence headers"), or ruff fails, which were the causes of most red branch runs.
In a worktree without a `.venv` it runs with the main checkout's `.venv`, and it
refuses a ruff whose version is not the one CI pins (`RUFF_VERSION` in
`.github/workflows/tests.yml`) rather than give another version's verdict.
This includes the first push of a frozen proposal: add the note's index line
in the same commit.

Never force-push. `tests.yml` runs on every push, to `main` too since issue
#526 (and on pull requests): lint, clippy, the Rust tests, and pytest and the
output-hash gate on Linux and Windows against the branch's extension.
GitHub's `ubuntu-24.04` and `windows-2025` runners reproduce the references
recorded on nash and glacier bit for bit, whatever their CPU (issue #433,
`research/determinism-matrix.md` section 9); the gate step adds about 25-40 s
and runs even when pytest fails. A later push to the same branch
cancels the run still in progress. On failure, read the failing job with
`gh run view <run-id> --log-failed`, fix, run the quick check, and push again.

Never leave a red run behind: every failed run mails the owner. Read the
result of each push (`gh run list --branch <branch> -L 3`; on failure
`gh run view <id> --log-failed`), fix it and push again. The usual causes: a
stale `docs/cli.md` (run `python docs/gen_cli.py` after any CLI or help
change, and after merging main into the branch), a new `RANG_*` variable
without an entry in `rang.core.ENVIRONMENT`, and new ruff rules (ruff is not
pinned).

**Hand back only a green head** (issue #526). A branch is handed back, or
put in a merge batch, only when the `tests` run on its head commit has passed
on Linux and Windows. Check it with

```sh
python tools/ci_gate.py --wait <branch>
```

which prints `green`, `red` (with the failed jobs), `pending` or `none` for
the head and exits 0 only when it is green; quote the run URL it prints in
the hand-back. `pending` is not green: the Windows job usually finishes last,
10-15 min after the push. On 2026-12-14 `profile-443` was handed back at
14:15 UTC; its `pytest windows-2025` job failed at 14:25 on `import resource`
at module load, and the glacier full check found the break an hour later.

The coordinator does the same for a merge batch before its full check:
`python tools/ci_gate.py <branch> <branch> ...` over the batch, and red,
pending, `none` or `missing` heads stay out of the batch and go back to their
threads. Merging a green head into main can still conflict or interact, which
is what the full check is for; the gate only keeps known-red heads out of it.

## 3. The gates CI lacks

CI has no archives and no oracles (CASA, QuartiCal, WSClean), so the gain-hash
gate and the oracle tests skip there; the output-hash gate does run on CI
(since issue #433). The quick check already runs the gain-hash gate.

When a change of outputs is intended, the output-hash references must be
recorded in the same commit: `python tools/output_hash_gate.py --update` on
glacier (`win32-amd64-ucrt<build>`) and nash (`linux-x86_64-glibc2.39`).
References are keyed by platform and C runtime (issue #508): glibc's version
on Linux, ucrtbase.dll's major.minor.build on Windows. Without those hosts,
record them on GitHub's runners: `gh workflow run output-hashes.yml --ref <branch>`
(`.github/workflows/output-hashes.yml`, three jobs per image), then
`gh run download <run-id>` and copy the `linux-x86_64-glibc2.39` and
`win32-amd64-ucrt*` entries of an artifact's `a1-small.json` into
`tests/data/output-hashes/a1-small.json` (each artifact's `report.json` lists
what differed, `runner.txt` the CPU and runtime). A host with another runtime
(WSL on glacier has glibc 2.43, which differs from calibrate on) gets its own
entry with `--update`, or, where its hashes equal another runtime's entry of
the platform, is added to that entry's `also`; re-recording an entry drops its
`also`, so re-run `--update` on those hosts after an intended change. Without
a reference for its platform and runtime the gate skips (exit 0); CI passes
`--require`, so a runner image on another glibc fails instead. If the change touches an oracle-gated path (calibration
solvers, imaging kernels, MS writing), either run the full check:

```sh
python tools/check_all.py
```

(8 slots, 12 GB, every step, log `outputs/check/<UTC time>-full.log`), or say
in the hand-back that it is left to the coordinator's merge check. The
coordinator runs one full check per merge, so a session does not need its own
on top of it.

## 4. The heavy lock's priority lane

`heavy_lock.py run --priority critical` puts a ticket ahead of every normal
ticket. It never preempts a running job: a critical exclusive ticket still
waits for the shared jobs to finish, and every normal ticket waits behind it.
It is only for the release's critical path (the E2 and E3 acceptance runs),
when the coordinator says so. Checks, builds, timing runs and everything else
queue normal. `python tools/heavy_lock.py status` shows the lane of each
waiting ticket.

## 5. Booked and real use

Book slots honestly: `--slots` is the threads the job really keeps busy and
`--mem` its peak memory, because every waiting ticket counts them. Do not wrap
`tools/check_all.py` in `heavy_lock.py run`; it locks itself, and a wrapper
only holds slots the inner check does not use. `python tools/heavy_lock.py
status` samples each hold's process tree for two seconds (`--sample`) and
prints its real use next to its booking, marks a hold IDLE when it uses under
5 % of one core per booked slot, and ends with `booked N slots, using ~M
cores`; holds of the other system (WSL seen from Windows and back) show
`n/a`. It only reports: it never stops or releases a hold, so ask the owner of
an IDLE hold before doing anything about it. Since 2026-12-09 it removes no
file either (dead and stale tickets and holds are left for the next waiter
to sweep), prints for each waiting ticket what the lock decides now ("may
start: ..." or "waits for ..."), and on its `lending:` line the slots a
borrower could take under each gate (cores, host, cap); on nash the host
gate (36 cores against 44 slots) usually binds.

Past a head's drain limit, a shared ticket may still start ("fill") when it
fits now and leaves the head's whole booking free beside every other filled
hold, so the head still starts once the holds that ran before its drain have
ended. An exclusive head still waits for every shared job. Lending measures
a hold's peak of 5-minute means over 10 minutes, so a bursty job (a build or
a bench) lends what it does not use on average; borrowed holds lend too.
Memory is never lent: book `--mem` at the job's peak. Background:
`research/lock-backfill.md`, `research/lock-lend.md`.

`run` caps the job's thread pools to the booking (issue #67): it exports
`RAYON_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and
`OPENBLAS_NUM_THREADS` equal to `--slots` (an exclusive run: what the lock
books, the host's cores) unless the command's environment sets them, and lists
what it set in `RANG_HEAVY_THREADS_SET`. rang's defaults follow them: rayon
pools without an explicit size, GeMClean without `-j`, `image.threads` and
`data.threads` left null, and `rang.check`'s pytest workers. An explicit value
above the booking (`-j 16`, `image.threads: 16`) still runs; `run` and
`rang-core run` warn at start, and `status` marks the hold `CPU OVER` when its
snapshot or the lend meter's sustained figure exceeds 1.1 x slots + 0.5 cores.
