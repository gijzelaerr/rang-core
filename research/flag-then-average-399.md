# Flag native, then average, then calibrate, inside `rang-core run` (#399 follow-on)

Frozen 2026-12-16, before the code. Engineering (wiring): no algorithm
changes. Off by default, and byte-identical when off.

## Why

#399 (closed) showed the order that keeps antennas: flag at native
resolution, then average, then calibrate. On ESO 137-006 that loses 1 of
61 antennas, against 15 of 61 when the averaged MS is flagged
(research/results/eso-count-399). #537 and #538 fixed the two faults found
on the way (G0 at zero weight after split, and split's speed). Until now
the order was a documented recipe of three commands
(docs/howto/flag.md): `rang-core flag` on the native MS, `rang-core
split`, then `rang-core run` on the averaged MS.

## Change

1. A new config section `average`, off by default:
   - `chanbin` (1);
   - `timebin` in seconds (0);
   - `out`: the averaged MS. The default is `<ms stem>-avg<chanbin>[t<timebin>].ms`
     next to the MS.
2. When `average` is on (`chanbin` > 1 or `timebin` > 0), `rang-core run` does
   the following:
   - It runs `flag`, if `run.stages` has it, on the given MS, in that MS's run
     directory.
   - It then writes `out` with `split.split`, from the DATA column, keeping
     the flags.
   - It runs the remaining stages on `out`, in `out`'s own run directory.
   - It writes `out/rang-average.json`. This holds the source MS, the
     source's fingerprint after flag (`ms_fingerprint`), chanbin and timebin.
3. On a re-run, an `out` whose record matches is reused. An `out` without a
   record, or with a record that does not match, is refused before anything
   is written. Moving it aside is the user's call: rang never deletes an MS.
   `--force average` rewrites it.
4. `config check` warns when `average` is on and `run.stages` holds no
   stage after `flag`.
5. `config from-caracal`:
   - A `transform` worker before the first `flag` worker with
     `split_field.chan_avg` > 1 or `time_avg` maps to `average`. That is
     CARACal averaging before flagging. rang flags first, on purpose, and
     the written config's comments say so.
   - A `transform` after `crosscal` (an on-the-fly target split) stays
     unmapped, with its reason.

## Rule

Pass when all of the following hold:
- With `average` off, the run is byte-identical: same state and outputs,
  and the tests are unchanged.
- On a synthetic MS, `run` with `average.chanbin: 4` gives the same FLAG,
  DATA and WEIGHT_SPECTRUM on `out` as running the three recipe commands by
  hand (`rang-core flag`, `rang-core split --chanbin 4`, `rang-core run`
  on the split), and the same calibration tables.
- A second `run` skips every stage and reuses `out`.
- A mismatched `out` is refused.
- from-caracal maps a pre-flag `transform` with `chan_avg: 8` to
  `average.chanbin: 8`.
