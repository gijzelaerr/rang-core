# Heavy-lock thread caps (issue #67, 2026-11-30)

Status: **implemented and tested** on branch `lock-threads`; not deployed
(the coordinator merges and deploys the main checkout's `tools/heavy_lock.py`).
A tool change, not a scientific or performance claim.

## The problem

`heavy_lock.py run --slots N` booked slots but left the job's thread pools at
their defaults. DD16 (research/dd16-real.md, 2026-11-29) saw rang's solves use
about 14 cores in a 6-slot hold on glacier; the GC tutorial run used 16
GeMClean threads in a 7-slot hold (`image.threads: 16`).

## Where rang defaults to all cores

Read on `origin/main` 57be7c74:

- **Rust core.** Every kernel with `threads` 0 (solves, applies, predicts,
  flaggers, gridders) and GeMClean without `-j` run on rayon's global pool,
  which reads `RAYON_NUM_THREADS` and otherwise takes every core. The
  explicitly sized `ThreadPoolBuilder` pools are either test code or follow an
  explicit argument. So the 14 cores came from `RAYON_NUM_THREADS` being
  unset, and no Rust change is needed: only the `-j` help text changed.
- **Python.** `image.threads` null passes no `-j`; `data.threads` null and
  `core_tasks.total_threads` take `RAYON_NUM_THREADS`, else the CPU count;
  spool workers and `core_launch` scripts set their own explicit figure.
- **BLAS.** `rang-core`'s `pin_threads` and `tests/conftest.py` cap
  OpenBLAS/OMP/MKL to 1 only where unset, so a lock export would have silently
  lifted them to N per process (and per xdist worker).
- **pytest.** `rang.check` ran `min(8, CPU count)` xdist workers whatever the
  hold: 8 workers in `check_all --quick`'s 4 slots.

## What changed

- `run` exports `RAYON_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and
  `OPENBLAS_NUM_THREADS` equal to `--slots` (exclusive: `min(RANG_HEAVY_SLOTS,
  CPU count)`, what the lock books; glacier's 16 cores) where the command's
  environment leaves each unset, and lists what it set as
  `RANG_HEAVY_THREADS_SET=NAME=VALUE,...` (in `rang.core.ENVIRONMENT`). From
  Windows those names and the marker go into `WSLENV`.
- The BLAS caps treat a listed value as the hold's ceiling and still pin 1.
  A value changed by hand inside the hold no longer matches the marker and
  counts as explicit.
- `rang.check` runs at most the hold's slots of xdist workers and, under a
  lock-set `RAYON_NUM_THREADS`, gives each worker `slots // workers` rayon
  threads.
- Explicit values still win. `run` warns at start when an inherited thread
  variable, `-j N`, `-jN`, `-threads N`, `--threads N` or a `*.threads=N`
  override exceeds the hold; `rang-core run` and `config check` warn when
  `image.threads` or `data.threads` exceeds `RANG_HEAVY_LOCK_HELD`.
- `status` showed memory OVER only; it now marks a hold `CPU OVER` when its
  2 s snapshot or the lend meter's sustained figure (`tree_peak`, also for a
  blind hold, whose figure is a lower bound) exceeds 1.1 x slots + 0.5 cores,
  and counts such holds on the last line.

No slot-file or ticket key changed, so holds and tickets of the current lock
and of the frozen copy keep their meaning.

## Tests

`tests/test_heavy_lock_threads.py`: the export and its marker, explicit values
kept, an outer lock's values replaced, `WSLENV`, the start warning, `CPU OVER`
from both figures, the CLI caps under the lock, pytest workers and their rayon
share, `rang-core`'s warning, and an end-to-end run: the worktree's helper on
a temporary lock directory runs `--slots 2` around a child that calls the
core's `predict_components` at `threads` 0 for 3 s and reports process CPU
over wall. It asserts the four variables equal 2 and the measured cores are
at most 2.3 (and above 1.05 when the host has at least 4 cores).

Results (glacier rows measured 2026-11-30 under `heavy_lock.py run --slots 2 --mem 4`, main checkout's copy, F8 holding 4 slots beside it; the Linux row is the branch's `tests` CI run):

| Host | Run | Measured cores at 2 slots | Result |
| --- | --- | --- | --- |
| glacier (Windows, 16 cores) | end-to-end test, `-s` | 1.96 (109 calls in 3 s) | pass (limit 2.3) |
| ubuntu-latest CI | the same test in `tests` | see the branch's CI run | |

Other checks on glacier, all inside a 2-slot hold:

- The lock tests (lend with the frozen-copy compatibility cases, queue,
  backfill, nested, nice, wsl), `test_check_all`, `test_core_cli`,
  `test_core` and the new file: 132 passed, 4 skipped (POSIX-only). The
  same with the four variables and `RANG_HEAVY_THREADS_SET` set by hand at 2,
  as the deployed lock would set them inside the check: 132 passed, 4 skipped.
- One existing lock test changed: `test_heavy_lock_wsl`'s exact `WSLENV`
  string now includes the lock-set names after the pid.
- Not measured: an uncapped control (it would take 16 cores beside F8), a run
  through `wsl.exe`, and the change on nash.
