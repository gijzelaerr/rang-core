# Heavy-lock backfill (2026-11-16)

Status: **implemented and unit-tested** on branch `lock-backfill`; not yet on
the live queue (it takes effect for new tickets once merged and pulled into the
main checkout, whose `tools/heavy_lock.py` every session calls).

## The incident

On 2026-11-16 the queue was strict first come, first served. The head was a
shared ticket for 4 slots and 46 GB. One running 6 GB hold left 42 of 48 GB,
so the head did not fit, and every ticket behind it waited for about an hour
with 14 of 16 slots free, 1-slot 2 GB jobs included. An exclusive ticket at
the head blocks the queue in the same way while it drains the shared jobs
(research/next-session.md, "Exclusive holds"; ts-p1's T6 ticket on the same day).

## The rule

`tools/heavy_lock.py`, function `decide`, evaluated at every poll and again
under the mutex from a fresh read of the queue and the holds before a waiter
starts:

1. The head starts as soon as it fits, as before (an oversized shared job still
   runs alone; an exclusive ticket waits for every shared job).
2. A shared ticket further back may **backfill** while the head does not fit,
   if it fits the slots and memory free right now, strictly (no
   oversized-job-runs-alone exception). Earlier backfill-aware shared tickets
   that fit get their room reserved first, in queue order, so backfillers do
   not overtake each other.
3. **Drain limit.** Backfill past the head stops once the head has waited its
   limit, counted from the time in its ticket name (the critical offset added
   back; the mtime is refreshed every poll). The running jobs then drain and
   the head starts. The limit is the head's own: `run --drain MIN`, written
   into its ticket as `drain_s`; default `RANG_HEAVY_DRAIN_MIN`, 15 minutes;
   `--drain 0` is strict first come, first served. For a ticket written by an
   older copy of the helper (no `drain_s`) the backfiller's default applies.
4. **Exclusive.** An exclusive head is backfilled past until its limit, then
   drains. Exclusive tickets never backfill themselves.
5. **Critical.** No ticket backfills past a critical head, so `--priority
   critical` keeps its meaning: served first, never preempting.
6. A backfilled hold carries `"backfill": true` in its slot file; `status`
   marks it `backfilled`, prints every ticket's wait, and on the head says
   whether later tickets may backfill or the queue is draining.

The rule is stateless: a ticket that becomes head after waiting longer than its
limit behind an earlier head is draining at once, which is intended (it has
waited long enough).

Known limit: a backfilled job can still delay the head by its whole runtime,
since the lock has no runtime estimates; the drain limit only stops new
backfills. A job that must not be delayed asks `--drain 0`, or, on the
release's critical path, `--priority critical`.

## Compatibility with running waiters

Waiters already running an older copy keep strict FIFO for themselves: they
start only at the head and never backfill. Their tickets have no `drain_s`, so
new waiters reserve no room for them while they wait further back. New files go
nowhere that old copies glob; the new keys in tickets and slot files are
ignored by them.

## Tests

`tests/test_heavy_lock_backfill.py` (11 tests; temporary lock directories only):
the incident replayed through `decide` and through real waiters; no backfill
past the drain limit (the head's own limit, the environment default for an
older ticket); reservation order; an exclusive head backfilled past then
drained; exclusive tickets never backfill; a critical head holding back a
ticket that would fit; the CLI option and the variable.
`tests/test_heavy_lock_queue.py::test_exclusive_waits_for_shared_and_blocks_later_shared`
now pins `drain_s=0`, the behaviour it asserted before; the #30/#31 tests
(ticket order, a reader on a ticket, the mutex re-check) are unchanged and pass.
The five `RANG_HEAVY_*` variables are now in `rang.core.ENVIRONMENT`, and
`tests/test_w4_1_receipts.py` scans `tools/heavy_lock.py`.

## Fill during a drain (added 2026-12-09, post hoc)

**Incident.** On nash (`RANG_HEAVY_SLOTS=44`, `RANG_HEAVY_MEM_GB=320`) a
260 GB head, and once an exclusive head, passed its 15 min drain limit and
held back every ticket for 40+ minutes while 20-28 of 44 slots sat idle.

**Rule.** Past the drain limit a shared ticket of the new helper (`"fill":
true` in its ticket) may still start when it fits what is free now and, with
every hold already filled during any drain (`"fill": true` in its slot file)
and every earlier fill ticket that would start too, fits beside the head's
whole booking in slots and memory (`fill_room`, `decide`). Holds filled
during an earlier head's drain count too, which errs safe. The mark is
explicit rather than inferred from start times, because `start` has
one-second resolution and Windows and WSL clocks differ.

**Guarantee.** No hold that ran before the drain began can be replaced by a
fill that the head could not live beside, so the head starts at the latest
when every hold that ran before its drain has ended, which is the worst case
without fill too. A fill can delay the head within that bound (it takes room
an early-ending pre-drain hold would have freed). No fill past an exclusive,
oversized or critical head, a `--drain 0` head (strict FIFO stays strict), or
a head that fits or could borrow; a fill never borrows. An exclusive head
therefore still drains every shared job, as before; nothing changes for a
single exclusive job.

**Compatibility.** Older waiters never fill and get no fill reservation; the
new keys are ignored by older copies.

**Tests** (`tests/test_heavy_lock_backfill.py`): the nash case through
`decide`; no fill past exclusive, oversized, critical, `--drain 0` heads or a
head that fits; reservation for earlier fill tickets; a fake-clock stream of
fill tickets every minute against pre-drain holds ending at minutes 30, 45
and 70, where the head starts by minute 70 and booked slots and memory never
exceed capacity; two real waiters racing for room only one may fill.
`test_waiter_does_not_backfill_past_a_head_beyond_its_drain_limit` now uses a
3 GB waiter (it would push the 46 GB head out); a 2 GB one fills.
