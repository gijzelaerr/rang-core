# Heavy-lock lending of idle booked CPU (2026-11-29)

Status: **implemented and unit-tested** on branch `lock-lend`. The note was
committed first (`b16c5ee9`), before the code. Nothing is on a live queue
until the coordinator deploys it; lending has not been measured on a real
queue.

## The problem

A shared hold books its slots for its whole life. On nash the UHF gate's
`rang-core run` books 32 slots for every stage. In self-calibration it uses
6-17 cores, so the host sits at 15-50 % CPU while other tickets queue.
Backfill (research/lock-backfill.md) only reorders the queue within unbooked
room, so it cannot help.

DL0's profile of E2-N's selfcal stage (research/dl0-profile.md, nash) gives
the phase lengths the window has to fit:

| Phase | Length | Character |
| --- | --- | --- |
| Gain solves | about 43 min each | 99.7 % reading and averaging rows |
| GeMClean images | about 88 min each | major cycles of about 25 s between long minor cycles |
| Predicts | about 11 min each | |

## Measurement

`status`'s "using ~N cores" figure is not sound enough to lend against:

- it is a 2 s snapshot;
- it loses the CPU of children that exit between the two reads (a build's
  compilers);
- on Windows it sees ~0 for a hold run through `wsl.exe`;
- it cannot see Docker containers at all.

Instead, **each hold started by the new code measures itself**. Its
heartbeat thread runs every 20 s and writes to a sidecar file
`heavy-cpu/<slot file name>`, a new sibling directory that no older copy
reads. Each write records:

- **Tree CPU**: cumulative CPU seconds of the hold's process tree, including
  children already reaped.
  - Linux and WSL: `/proc/<pid>/stat` utime + stime + cutime + cstime, summed
    over the live tree. A reaped child's time moves into its parent's
    cutime/cstime, so nothing is lost or counted twice.
  - Windows: the `run` process puts itself into a Job Object before it starts
    its command. The job's accounting (TotalUserTime + TotalKernelTime)
    includes every process that has ever been in the job.
- **Host CPU**: host-wide busy cores.
  - Linux: `/proc/stat`, total minus idle and iowait.
  - Windows: `GetSystemTimes`. Measured on glacier 2026-11-29: four busy
    loops inside WSL moved it from 0.67 to 4.44 busy cores, so it includes
    the WSL VM.
- **Blind**, set for the rest of the hold's life when the tree ever contains
  a process the tree cannot follow:
  - `wsl.exe` on the Windows side;
  - a Docker or Podman client (containers are children of the daemon).

  A blind hold never lends.

**Window:** the sustained figure is the **peak of 1-minute means over the
last 10 minutes**, for both tree and host.

- 1-minute means absorb the 25 s major-cycle alternation and second-scale
  bursts, which the scheduler time-slices anyway.
- 10 minutes is shorter than a solve or image phase, so lending can start
  inside one. It is also long enough to see several minor/major
  alternations.
- A hold lends nothing until it has been measured for a whole window, so
  start-up (reading data) is never taken as "idle".

A sidecar older than 90 s (by mtime, as tickets are judged) is ignored.

## The rule

**Lenders.** A hold lends only when all of these hold:

- it is shared;
- it was started by the new code, so its slot file has `"lend": true`. That
  excludes:
  - exclusive holds;
  - `run --no-lend` holds (timing-sensitive jobs, and holds whose wall time
    is a measured result);
  - holds that borrowed themselves;
  - every hold of an older copy;
- its sidecar is fresh, not blind, and covers the full window.

A lender's **effective use** is `min(booked, ceil(peak + margin))`, with
`margin = max(2, 0.25 × peak)` cores. Every other hold counts at its
booked slots.

**Borrowing.** A shared ticket whose booked slots do not fit may still start
("borrow") when all of these hold:

1. **It may borrow.** It was written by the new code without `--no-lend`
   (`"lend": true` in the ticket). Exclusive tickets never borrow.
2. **Memory fits** at booked figures, exactly as now. Memory is never lent.
3. **Cores (A).** Σ effective use + earlier admissions this decision + its
   slots ≤ `RANG_HEAVY_SLOTS`.
4. **Host (B).** For every fresh host figure (at least one is required):
   `ceil(host peak + margin)` + booked slots of holds younger than the window
   + earlier admissions + its slots ≤ that system's cores. This covers other
   users' load on nash and anything a tree cannot see.
5. **Cap (C).** Overbooking stays within the cap: `max(0, Σ booked + its
   slots − base) ≤ floor(RANG_HEAVY_LEND_MAX × RANG_HEAVY_SLOTS)`.
   - `base` is `RANG_HEAVY_SLOTS`, or the largest single booking when an
     oversized hold runs alone. nash's note gives 24 slots there, so a
     32-slot UHF hold is such a hold.
   - The cap is computed statelessly, so it shrinks as holds end.
   - `RANG_HEAVY_LEND_MAX` defaults to 0.25: 6 slots at nash's 24, 4 at
     glacier's 16. `0` turns lending off.
6. **Queue order.** The ticket passes the same gates as a backfill:
   - The head may borrow, a critical head included unless it has
     `--no-lend`.
   - A head that fits, or that could borrow, holds back every later ticket.
   - Behind a head that can do neither, later tickets may borrow only within
     the head's drain limit, and never past a critical head.
   - Earlier tickets that could start, by booking or by borrowing, have
     their room reserved first, in queue order.

A borrowed hold carries `"borrow": N` in its slot file (the slots beyond the
booked room at its start) and `"lend": false`. `status` marks it `borrowed
N`, shows each lender's sustained figure, and prints the overbooking against
the cap.

## Compatibility

Old waiters and old holds keep working as before:

- **Old holds publish no sidecar**, so they never lend and count at their
  booked slots. The UHF hold running on nash now was started by the old code
  and will not lend until it is relaunched.
- **Old tickets have no `lend` key**, so they never borrow, and the new
  waiters reserve room for them only by booking. Old waiters run the old
  `decide`. When borrowers have overbooked the host, an old waiter sees
  negative free room and waits; it never overbooks itself.
- **New files and keys are invisible to old copies.** The sidecar directory
  is never globbed by old copies. The new slot-file keys (`lend`, `borrow`)
  are ignored by the old `live_shared` and `status`.
- The slot file is still written once and only touched afterwards. A torn
  read of a rewritten slot file would make an old waiter drop that hold's
  booking for one decision, which is why measurements go to the sidecar.
- **When no measurement is available, nothing is lent.** That covers macOS
  without `/proc`, a failed Job Object, an unreadable sidecar, and lending
  set to `0`.

## Failure modes

- **A lender ramps up after lending.** For example, a solve ends and an image
  starts. The host is then oversubscribed by at most the cap (CPU only, so
  slower, not killed). Nothing is preempted. Margin, window and cap bound it.
  Jobs that must not suffer this use `--no-lend`.
- **A process leaves the tree.** A daemonised child re-parented to init is
  not counted, so its hold reads low. The host condition (B) still sees its
  CPU.
- **WSL holds see only the VM.** On glacier their host figure misses Windows
  load, while a Windows hold's figure includes WSL. Every fresh figure must
  fit, so the stricter one decides when both exist.
- **Breakaway.** The Job Object allows breakaway
  (`JOB_OBJECT_LIMIT_BREAKAWAY_OK`), so a child that asks to leave the job
  still starts. Its CPU is then counted only by the host bound (B).
  (Corrected 2026-12-02: msys asks for it on every start, so all work below
  Git Bash went uncounted and was lent; an outer job now keeps such children,
  [lock-msys.md](lock-msys.md).)
- **Blind detection is a 20 s snapshot.** A short-lived `wsl.exe` or Docker
  client can be missed; the host bound (B) still sees its work.
- **Work done by servers outside the tree.** Compiles run by an sccache
  server, or anything else handed to a daemon, are likewise seen only by (B).
- **Holds taken outside `run`.** A hold taken with `acquire_shared` directly
  (tests, or a script that imports the helper) has no meter. It never lends
  and counts at its booking.
- **The meter's own failure.** If the meter raises in the heartbeat thread,
  measuring stops; the heartbeat never does, because a stale slot file would
  drop the hold's booking from every count. If `Meter()` itself fails, the
  job runs without a meter.
- **Clocks.** Holds younger than the window are found from their slot file's
  `start` (UTC). A few seconds of skew between WSL and Windows does not
  matter at a 10-minute scale.

## Tests

New file `tests/test_heavy_lock_lend.py`, on temporary lock directories only.

- **`decide` cases:**
  - the nash case borrows;
  - no lending from old-format, `--no-lend`, borrowed, blind, stale or
    young holds;
  - no lending with lending set to 0 or without a host figure;
  - no borrowing by exclusive, old-format or `--no-lend` tickets, past a
    critical head, past the drain limit, over memory, over the host bound or
    over the cap;
  - reservation order;
  - a head that could borrow holds back later tickets.
- **The sustained-figure function** on synthetic samples.
- **The meter**, in a subprocess (so pytest is never put into a Job Object):
  a child that burns CPU and exits is counted.
- **A race:** several waiters against one measured lender start no more than
  the cap allows. When the lender leaves, the rest start by booking.
- **Compatibility:** a frozen copy of main's `tools/heavy_lock.py` (commit
  `32c46fc3`) loaded as a second module on the same lock directory:
  - an old hold with a new waiter: no lending;
  - a new borrower with an old waiter: the old waiter waits and does not
    crash;
  - the old `status` on the new files.
- **Existing tests:** the lock tests stay unedited and must pass.

Result (2026-11-29, glacier, Python 3.14):

- `tests/test_heavy_lock_lend.py`: 26 passed (after the heartbeat and breakaway fixes), under `heavy_lock.py run
  --slots 2 --mem 4`.
- The existing lock tests (backfill, queue, nested, nice, wsl), unedited:
  44 passed, 4 skipped (POSIX-only).
- **Mutation check.** With the cap check replaced by `<= 999`, three tests
  fail: the race, the cap, and the share bound.
- The frozen copy is byte-identical to the main checkout's
  `tools/heavy_lock.py` on glacier (blob `cd9c3bee`).
- **End-to-end smoke** (scratch script, temporary lock directory, inside a
  real 2-slot hold). The new helper ran
  `run --slots 2 --mem 1 -- python -c <burner>`, where the burner starts a
  fresh 2 s CPU-bound child after the last one exits. After 85 s the sidecar
  read:

  | Path | `tree_peak` | `host_peak` | `host_cores` |
  | --- | --- | --- | --- |
  | Windows (Job Object) | 0.987 | 4.35 (glacier's other load) | 16 |
  | WSL (`/proc`) | 0.998 | 1.01 (the VM only) | 16 |

  So the CPU of children that had already exited was counted. `status`
  showed "sustained ~1.0 cores over 1 of 10 min" (window not yet full, so
  nothing lent). The sidecar was removed when the run ended.
- **Real lend, end to end** (scratch script `e2e.py`, temporary lock
  directory, 16 slots, inside a real 1-slot hold, 2026-11-29 10:01-10:13 UTC
  on glacier). The new helper ran an idle
  `run --slots 15 --mem 1 -- python -c "time.sleep(760)"`.
  - **During the window.** A `run --slots 4` waiter kept waiting ("shared
    jobs to fit") for 20 s, while the window was not yet full.
  - **After 11 minutes.** A second `run --slots 4` started in 3.2 s ("head
    of the queue, on lent CPU").
  - **Slot files.** The borrower's slot file carried `"lend": false,
    "borrow": 3`; the lender's carried `"lend": true`.
  - **`status`.** It showed the lender as "sustained ~0.0 cores, lends 12"
    (15 booked, effective 3).

## Late lending: `lend <pid|slot file>` (2026-11-30)

Status: **implemented and unit-tested** on branch `lock-lend-live` (an
engineering change; no frozen note). Applied on nash to the UHF run H: see
"Live on nash" below.

### Problem

A hold started with `run --no-lend`, or by a copy older than 2026-11-29, has
no meter and `"lend": false` (or no key), so it can never lend. On nash on
2026-11-30, UHF run H (pid 1790672, 28 slots, 128 GB, `--no-lend`, started
2026-11-29 18:51 UTC) used about 1-2 cores while three tickets queued and the
host ran at 12 of 36 cores. The owner asked for a command that makes a
running hold lend from now on.

### What `lend` does

`heavy_lock.py lend <pid|slot file>`, run on the hold's own system:

1. **Flag.** Writes `heavy-lend/<slot file name>` (`{"lend": true, "since":
   <UTC>, "pid", "meter"}`), a new sibling directory no older copy reads or
   sweeps. The new code's `live_shared` attaches it as `_late`, and
   `lends()` takes it in place of the slot file's `"lend"`. So the flag
   survives a holder that rewrites its slot file without the mark. No
   heartbeat so far does that: every copy since the first only touches the
   slot file's mtime (checked back to `a156a4a3`).
2. **Slot file mark (POSIX).** Rewrites the slot file atomically (temporary
   sibling, `os.replace`, under the mutex) with `"lend": true, "lend_late":
   <UTC>` and nothing else changed. That makes waiters running the previous
   copy, which read only the slot file, lend too; on nash every queued
   waiter runs such a copy. A rename is atomic on Linux, so a waiter reads
   either file whole. It is not done on Windows, where a sharing violation in
   the holder's `os.utime` would end its heartbeat.
3. **Meter.** Starts a detached process, `heavy_lock.py _meter <slot file>`
   (own session, stdio to /dev/null, under `nice -n 19 ionice -c3`), with
   `Meter(root=<hold pid>)`. Every `METER_EVERY_S` it writes the same
   `heavy-cpu/<slot file>` sidecar as `run`'s heartbeat: tree CPU from
   `/proc` (utime + stime + cutime + cstime over the hold's live tree) and
   host CPU from `/proc/stat`. It never touches the slot file. It exits, and
   removes its sidecar, when the hold's process exits (zombies count as
   gone), the slot file goes, or the flag is turned off. A second `lend`
   finds the live meter's pid in the flag and starts no other.

The lending rules are unchanged. Memory is never lent, and nothing is lent
until the late meter has covered `LEND_WINDOW_S` (10 min after `lend`). The
margin and the `RANG_HEAVY_LEND_MAX` cap apply as before.

`lend --off <pid|slot file>` writes the flag `"lend": false` and restores
the slot file's `"lend": false` (dropping `lend_late`). It then waits for the
meter to exit, and removes the sidecar and the flag. Borrowers already
running stay; nothing is preempted.

**Refused:**

- borrowed holds;
- holds that already lend through their own meter (`"lend": true` without a
  flag);
- holds of the other system or dead pids;
- hosts without `/proc`. A Windows Job Object cannot adopt a running tree,
  so `Meter(root=...)` on Windows is blind by construction.

Exclusive holds have no slot file, so they cannot be named.

**`status`** marks such a hold `lends late, since <UTC>`, in place of
`no-lend`, followed by the usual sustained figure ("over N of 10 min", then
"lends N").

### Live on nash (2026-11-30)

**Steps.**

- The branch's copy of `heavy_lock.py` (sha1 `36aa0d11`) is at
  `~/Build/tmp/20261130-lock-lend-live/heavy_lock.py`. The late meter runs
  from that file, so it must stay until H ends.
- A dry run on a scratch lock came first (an old-copy `--no-lend` hold of
  `sleep`):
  - the meter ran at nice 19;
  - the sidecar was written;
  - `--off` restored `"lend": false`;
  - the meter exited when the hold ended.
- `lend 1790672` ran at **09:11:15 UTC**. The meter pid is 2282477. H was
  not signalled.

**Result at 09:23 UTC, once the window was full.** H read "lends late,
sustained ~1.8 cores, lends 24" (sidecar `tree_peak` 1.786, `host_peak`
11.6 of 36). With D's 7, that makes 31 booked slots lendable.

**No ticket was admitted.** The new `decide`, run read-only on the live
queue, gives the reasons:

- **The head** (6 slots, 48 GB, past its drain limit) needs 48 GB, but only
  36 GB are free at booked figures (284 of 320; H alone books 128 GB and
  holds about 3 GB resident). Memory is never lent.
- **The cap would stop it anyway.** Overbooking is already 6 of 11, and
  6 + 6 = 12.
- **Every later ticket waits** while the head drains.

So CPU is no longer what blocks the queue: memory booking and the cap are.
Lending was left on.

**09:29 UTC: the head started, but not on lent CPU.** The head (pid 2262838,
`scripts/cal_prof.sh`, 6 slots, 48 GB) started without a `borrow` mark and
logged no "on lent CPU" line. Its waiter runs with `RANG_HEAVY_SLOTS=60`,
not nash's 44. So once a 12 GB hold ended, it judged itself to fit by
booking. The lock is now at 54 of 44 slots, 320 of 320 GB. This is a
misconfigured job, not lending.

### Tests

`tests/test_heavy_lock_lend_late.py`, on temporary lock directories:

- **Flag** (platform-neutral, both a no-lend and an older-format hold file):
  - without the flag a measured idle hold lends nothing;
  - with it, a 2-slot head borrows;
  - a slot file rewritten without the mark still lends;
  - an "off" flag beats a slot file that says `"lend": true`.
- **Never lent:** memory is never lent late.
- **`status`:** shows `no-lend`, then `lends late, since ...` and
  `lends 24`.
- **Housekeeping:** flags of gone holds are swept; the CLI dispatches `lend`
  and `lend --off`.
- **`/proc` only** (Linux CI and WSL; skipped on Windows, where a separate
  test checks the refusal):
  - a real `lend` on a sleeping process: the slot file is marked and
    otherwise unchanged, a sidecar appears, and a second `lend` starts no
    second meter;
  - `--off` stops the meter and removes the sidecar and flag;
  - `lend` again, then the hold is killed: the meter exits and cleans up;
  - borrowed and unknown holds are refused, and a self-metered hold is left
    alone.

Result, 2026-11-30:

| Where | Tests | Result |
| --- | --- | --- |
| glacier WSL, Python 3.14 | `test_heavy_lock_lend_late.py`, `_lend`, `_backfill`, `_queue` | 54 passed, 2 skipped |
| glacier Windows | all heavy-lock tests | 85 passed, 8 skipped (POSIX-only); 1 failed, `test_rang_core_warns_on_threads_above_the_hold`, because the worktree had no built extension; the quick check builds it and it passes there |

## A hold lasts as long as its job's tree (2026-11-30)

Status: **fixed and tested** on branch `lock-lend-live`. This is a bug fix;
it does not change any lending rule.

**Report.** On nash, 2026-11-30, a borrower's `heavy_lock.py run` was
killed, but its `rang-core calibrate` child ran for about 25 more minutes
outside any hold. The agent that reported it read this as "lost its hold to
lending".

**The cause is not lending.** No code recalls a loan or preempts a
borrower. A borrowed hold is an ordinary hold until its command exits. The
cause is how `run` ended:

- `run` started its command with `subprocess.call` and left SIGTERM at its
  default action.
- A `kill <run pid>` therefore ended `run` at once, with no `finally`. The
  command's tree, re-parented to init, kept running.
- The slot file was then swept as a dead pid, so the tree ran outside any
  hold.
- Reproduced in WSL with main's copy: after `kill -TERM` of `run`, `sh -c
  "sleep 301"` and its `sleep` were still running and the slot file was
  left for the sweep.

**Fix: `held_call`, POSIX.**

- The command starts in its own process group (`process_group=0`, or
  `start_new_session` before Python 3.11).
- SIGTERM, SIGINT and SIGHUP sent to `run` are forwarded to that group,
  except a signal `run` already ignores (under `nohup`, SIGHUP). A second
  signal is sent as SIGKILL.
- `run` returns, and so releases the hold, only once the group is empty. A
  process that ignores SIGTERM therefore keeps the hold until it exits.
- If the command's root dies of a signal (the OOM killer, a `kill` of the
  command alone), the rest of the group gets SIGTERM, and the hold is kept
  until the group has gone.
- After a clean exit, processes left in the group get `LEFTOVER_S` (10 s).
  `run` then releases with a warning that names the group, so a build that
  leaves a background server does not hang its hold.

**Limits.**

- `kill -9` of `run` itself cannot be caught. Stop a job with
  `kill -- -<command pid>`, or by signalling `run` without `-9`.
- A process that leaves the group with `setsid` is not followed.
- The command no longer sits in the terminal's foreground group, so a
  command that reads the terminal stops with SIGTTIN. Ctrl-C still reaches
  it, forwarded by `run`.
- **Windows** is unchanged (`subprocess.call`). Setting kill-on-close on the
  Job Object would fix the same case there, but would also end servers a
  build leaves behind, such as sccache's. Left open.

**Tests:** `tests/test_heavy_lock_tree.py`, POSIX only, against a real `run`
on a temporary lock. The job is a root with one grandchild.

| Case | Result |
| --- | --- |
| SIGTERM to `run` | the whole tree stops before the slot file goes |
| The grandchild ignores SIGTERM | the slot file stays while it lives; a second SIGTERM kills the group and releases |
| SIGKILL of the root alone | the grandchild is stopped and the hold released |
| A clean exit with a background `sleep` left | released after the grace, with a warning |
| Under `nohup`, SIGHUP to `run` | ignored as before; the next SIGTERM is still sent as SIGTERM |

On glacier WSL (Python 3.14) the tree, late-lend, lend, nested and nice
tests passed in 3 of 3 repeats: 57 passed, 1 skipped. With the fix, the WSL reproduction
printed "keeping the hold until the job's process group ... has exited" and
left no process.

## Bursty and borrowed holds (added 2026-12-09, post hoc)

**Observation.** On nash on 2026-12-09, holds booked 8-16 slots, averaged
1-7 cores, and nash sat about 80 % idle with every slot booked, while lending
rarely lent. A read-only sample of the holds' trees on nash (20 s cadence,
14:44-15:20 UTC+2, `_proc_tree_cpu` of main's helper; scratch, not kept)
showed why:

| Hold | Booked | Mean | Peak of 1-min means | Peak of 5-min means |
| --- | --- | --- | --- | --- |
| bench (`bench_arms.sh`) | 8 | 2.96 | 6.78 | 3.07 |
| build + bench (`nash.sh`) | 8 | 2.48 | 6.18 | n/a (under 5 min) |
| image (`image.sh`) | 16 | 13.61 | 15.78 | 15.05 |
| 8-slot hold (started 14:48) | 8 | 3.39 | 6.95 | 4.31 |
| 8-slot hold (started 14:53) | 8 | 2.18 | 7.39 | 4.36 |
| 2-slot hold | 2 | 1.10 | 1.99 | 1.46 |

The lend figure was the 1-minute peak, so `6.78 + 2` reached the booking and
the bench lent 0; one 1-minute burst per window was enough. On the
5-minute figure the three 8-slot holds lend 2, 1 and 1 (`ceil(peak + 2)`),
4 slots in all; the image hold, busy throughout, still lends nothing. Two more causes
from the code: borrowed holds never lent, so under churn the lendable pool
shrank as borrowers replaced lenders; and the host bound (B) uses
`host_cores` (36 on nash), below `RANG_HEAVY_SLOTS=44`, so it binds first
whenever nash is busy (a snapshot at 14:36: 15 slots lendable, cores room 18,
cap room 14, host room 6, so an 8-slot ticket waited). The host bound protects
nash's other users and is unchanged.

**Change.** The meter also writes `tree_lend`, the peak of 5-minute means
over the same 10-minute window, and a hold lends against it when present
(older meters' `tree_peak` otherwise; `tree_peak` keeps its meaning for older
waiters and for `CPU OVER`). A borrowed hold lends once measured over the
whole window (only lending tickets borrow). Margin, cap, host bound and the
memory rule are unchanged; memory is never lent. `status` prints each gate's
room ("a borrower fits up to N slots (cores, host, cap)") and, per waiting
ticket, what `decide` says now.

**Risk.** A lender that bursts above its 5-minute figure while borrowers run
oversubscribes the host by at most the cap, as before (CPU only: slower, not
killed). Timed jobs use `--no-lend` as before.

**Tests** (`tests/test_heavy_lock_lend.py`): a bursty series (4 min at 1 core,
1 min at 16) lends on its 5-minute figure and not on an older meter's; the
meter writes `tree_lend`; a borrowed hold lends once measured, not before its
window and not after `lend --off`; 300 random queues and holds never admit
past `CAPACITY_MEM_GB` or the overbooking cap, with fill, borrow, backfill and
head verdicts all reached.
