# Selfcal faster than CARACal's sequence (selfcal-fastest)

2026-12-07, in progress. Engineering change (AGENTS.md, Claims): speed-ups
that must not change results, checked by byte-identity on the dev fixtures
and on #65's cut, timed on that cut (a cut timing). No scientific claim.
Goal (owner): rang's selfcal faster than CARACal's sequence (WSClean 3.7 +
QuartiCal 0.2.7) at equal threads on #65's cut, where arm O\* took 2,712 s
([selfcal-caracal-65.md](selfcal-caracal-65.md), "Measured result: cut round
1"). After [sd-parallel.md](sd-parallel.md) rang's two-round arm R is
estimated at about 3,700 s.

## 1. Where the time goes (profile, before any code change)

Pending: main `26f1d0fb` under `results/selfcal-fastest/profile.py` (timers
around the pieces of the Sd solve and the apply, no package edit) on
dev-smoke-sky + Sd and on one round of #65's cut.
