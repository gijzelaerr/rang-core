# df-rest-513: the rest of #478, measured first on dev-cal

Branch `df-rest-513`, 2026-12-12, hosts nash (measurements) and glacier
(tests). Issue #513 lists what #478 left: a memo for `calwt_factor`, the
`frequency_averaged` temporaries, unaveraged Df's three gauge loads and the
whole-band row-weight pass, and asks for a timing of calibrate on dev-cal.
An engineering change that must not alter results: bit-identity, a cut
timing, no claim.

Status: profile measured; the change and its decision rule (below) were
committed before any timing run finished; results follow in this note.

## Decision rule (written before the timing runs)

Identity (required): `tools/dev_bench.py dev-cal`, main against itself and
the branch against main, `differences: []`; the calibrate table files and
the MS's FLAG equal in all timing runs; the new tests; the quick check with
unchanged references.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal, nash, heavy
lock shared 10 slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`,
3 runs per arm interleaved main, branch, branch, main, main, branch
(`drive.sh`), wall = `/usr/bin/time -v` elapsed. Cut timings on a shared
host. The rule of `research/results/fieldcache-ws-477/`:

- **Faster**: branch mean wall at least 2 % below main's and the arms'
  ranges apart.
- **Slower**: at least 2 % above with ranges apart: not merged.
- **Null**: anything else. **Expected: null.** The profile puts the changed
  function at 11.7 s of 432 s, 10.6 s of it in Gpol, which runs beside the
  longer secondary lane (Gsec, Asec, F in a child process).

Also reported, not deciding: Gpol's step seconds and the function's seconds
in a profiled run of each arm (`prof513.py`), user + sys CPU.
