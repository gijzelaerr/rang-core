# Heavy-lock readings of jobs under Git Bash (2026-12-02)

Status: **fixed, measured and tested** on branch `lock-msys`; not deployed
(the coordinator merges). A bug fix in a tool; no scientific claim.

## Report

On glacier, 2026-12-02 18:01, a shared hold `run --slots 8 --mem 16 -- bash
.../probes8.sh` read "~0.0 cores IDLE, 0.0/16 GB resident, sustained ~0.0
cores, lends 5" while a grandchild had used 127 CPU s in under a minute with
3.8 GB resident. The suggested cause was a parent walk that stops at a dead
msys parent.

## Cause: two separate losses

Reproduced on a private lock: `run --slots 2` around Git Bash, a script that
`exec`s a second script, and below it a Python burning one core with 300 MB.

1. **The sustained figure, which lending uses, does not walk parents.** Since
   2026-11-29 it has read a Job Object, created with
   `JOB_OBJECT_LIMIT_BREAKAWAY_OK`. msys requests
   `CREATE_BREAKAWAY_FROM_JOB` when its job allows it, so what Git Bash starts
   leaves the job. A 1 s burn below Git Bash added 0.03 s to that job, and
   1.07 s to a job without the flag. The broken parent chain is not needed:
   any command below Git Bash was lost. So was a `wsl.exe` started there,
   which left the hold not blind.
2. **The `status` snapshot (cores, resident) does walk parents**, and stops at
   the first one that has exited. `exec` in msys starts a new Windows process
   and ends the old one. This is the suggested cause; it holds for `status`
   only.

That msys asks for breakaway is inferred from the job readings with and
without the flag, not from msys's source.

## Design

- **Two nested jobs.** `run` puts itself into an outer job without limits,
  then into an inner one that allows breakaway. Breakaway climbs the chain
  only to the first job that does not allow it, so a child that asks for it
  still starts, and stays in the outer job, which is the one read. No
  kill-on-close on either, so processes that outlive `run` keep running.
- **Named outer job**, `Global\rang-heavy-<pid>-<creation time of run>`.
  `status` opens it by the hold's pid and reads CPU from the accounting
  (exited processes included) and members for the resident set. No slot file,
  ticket or owner.json key changed. `--no-lend` and exclusive holds get the
  job too, without a meter.
- **Fallback.** No job: `run` says so on stderr, the hold is blind (lends
  nothing), and `status` walks parents and prints `(parent walk only, may read
  low)`. The same mark appears on holds of older copies.
- **A missing measurement does not lend.** A failed reading (accounting,
  member list or process snapshot) restarts the 10-minute window; before, the
  older samples went on lending. Windows sidecars without `"job": "outer"`
  (older copies) no longer lend to waiters of the new code.
- **Linux and WSL.** The tree also takes the members of every process group
  in it other than `run`'s own, so an orphan re-parented to init counts. The
  CPU of a process that has left the tree stays in the meter's total.

## Readings

The same job on glacier, before (`origin/main` e36af30e) and after:

| | `status` cores | resident | sidecar `tree_peak` (80 s) | blind |
| --- | --- | --- | --- | --- |
| before | 0.0 IDLE | 0.0 GB | 0.001 | no |
| after | 1.0 | 0.4 GB | 0.972 | no |

`wsl.exe` below Git Bash, after: blind ("wsl.exe in the tree").

nash, the deployed copy, read only, one 1-slot hold of about 12 s each on the
live lock (a one-core burn):

| Job | `status` function | meter function |
| --- | --- | --- |
| `exec` chain of bash | 1.04 | 1.00 |
| orphan (its shell has exited; ppid 1, process group still the job's) | 0.0 | 0.0 |

So the msys loss does not occur on Linux, but orphans were lost there by both
figures. The fix for that is tested in WSL and CI, not run on nash.

## What still reads wrong

- Holds started by older copies, until they end. A waiter of an **older** copy
  still lends from their figures.
- Docker containers, and work done by servers outside the tree (an sccache
  server that some earlier job started). A server a hold starts itself is now
  counted to it, below Git Bash too.
- Linux: an orphan in its own session (`setsid`).
- A WSL hold seen from Windows is found by its marker, as before.
- **Breakaway below Git Bash.** A program there that insists on breakaway
  fails with access denied, since msys has already used the inner job. Under
  the desktop app this was already so without heavy_lock. From a plain
  terminal in no job it could have started before; that case was not
  measured.

## Tests

`tests/test_heavy_lock_msys.py`:

- Windows: the `exec` chain in a shared, a `--no-lend` and an exclusive hold
  (the burner is in the job and not in the parent walk); exited programs of
  Git Bash in the meter; a `run` inside a `run`, measured by both; a process
  left behind outlives `run`; no job means a message and blind.
- Both: an older Windows sidecar does not lend; a missing reading restarts the
  window; the CPU of a departed process is kept.
- `/proc`: an orphan in the job's process group is counted.

One existing test changed: `test_meter_record_feeds_lender_use` builds a meter
without a job, so on Windows its record now needs the mark.

`test_heavy_lock_lend_late.py`'s two-slot test failed at random on glacier, with
`origin/main`'s files too (18 of 50 cases, against 14 of 50 on the branch): two
slot files of one pid, named by `time_ns`, got the same name in one clock tick.
The test now keeps the names apart.

By hand on glacier: `cargo` (debug and release), `sccache` (its server outlived
`run`), `uv` and a venv's Python as jobs of the new `run`, directly and below
Git Bash; `run` started from the Bash tool and from PowerShell (both
inside the desktop app's jobs), a direct breakaway child, and `wsl.exe` as the
command. `gpu_run.py` was read, not run: it starts its command with a plain
`subprocess.call`, as the nested test does.
