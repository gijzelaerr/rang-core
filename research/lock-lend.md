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
