# Issue #477: no weight column for a solve with pre-applied tables

Status: implemented 2026-12-12; identity and timing pending (sections below are filled in as measured). The
Change, Audit check and Decision rule sections were committed before any timing.

Credit: the finding is Antigravity's audit (`outputs/agent-mail/from-antigravity.md`, 2026-12-10T02:08,
item 2), filed as issue #477 unverified. This note checks it in the code and measures it.

## Audit check (read in the code, main c7ef0df6)

- **True**: a solve with pre-applied tables takes its weights from SIGMA (`cal_gain.sigma_weights`) and uses
  the weight column for nothing but its shape, yet `cal_gain._Field.__init__` (K, G, B, F) and
  `cal_pol._PolField.__init__` (Gpol, KCROSS, Xf, Df) put the weight column among the field's cells whatever
  the tables. Each such term so read the column per chunk, and the field cache (`core_fieldcache._fill`)
  read it from the MS and wrote it to a scratch file for every field such a term touched.
- **Only with `data.weights: as_is`**: with `uniform` (CARACal's `prep.specweights`; run D, and so the dev
  fixtures' configuration) `weight_column` is None and no term reads a weight column. The audit's "Gpol read
  69.4 s on dev-cal" is therefore not WEIGHT_SPECTRUM: the #454 profile of dev-cal lists DATA 53.1 GB,
  MODEL_DATA 53.1 GB and FLAG 18.3 GB as the whole 124.5 GB of cache reads. `as_is` is the configuration
  default.
- **Since #454** a weight column read inside `views()` is a view of the scratch file, not a copy, so what is
  left to save under `as_is` is the fill (one MS read and one scratch write of the column per field no
  table-free term uses), the reads outside `views()` and the scratch disk.
- The issue's second proposal (one persistent memory map per column instead of a map per `_gather`) is not
  taken here: #454 removed most `_gather` copies; what is left is FLAG (deferred) and several-run reads.

## Change

- `cal_gain._Field`: the weight column is among `cells` only when no table is pre-applied; `prepare` then
  builds the SIGMA weights with the data's shape (before: the shape of the weights it had read, which is the
  data's shape for WEIGHT_SPECTRUM and for a WEIGHT repeated over the channels).
- `cal_chain._solve_pol`: a polarisation term with pre-applied tables is solved with `weight_column=None`,
  which `_PolField` already takes (no weight column among its cells; `prepare` reads SIGMA in that branch
  whatever the weight column). `cal_pol.py` is not changed.
- A term without tables (the first K of a chain; selfcal's solves) reads the column as before.
- Not changed: the A steps (`applycal` reads WEIGHT_SPECTRUM only for rows calwt does not rewrite), direct
  calls of `cal_pol`'s solves outside the chain (they keep the caller's `weight_column`).

No option: results are the same bytes, so the change is on by default.

## Decision rule (frozen before timing)

Identity (required for any merge):
- `tools/dev_bench.py dev-cal`, branch against main, in both configurations, `differences: []`:
  `uniform` (the fixture's own; the changed lines run but no weight column existed to drop) and
  `data.weights: as_is` (`--set data.weights=as_is`; the case of the issue);
- the gain-hash gate and the output-hash gate pass with unchanged references (`check_all.py --quick`);
- the new tests: the chain with the weight column among the cells of every term (the old cells, restored by
  a patch) gives the same tables and MS columns; the cache fills the weight column only for the field of
  the table-free term.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal, nash, heavy lock shared 10 slots / 24 GB,
nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 runs per arm interleaved main, branch, branch, main, main,
branch (`nash.sh time`), wall = `/usr/bin/time -v` elapsed (not the driver's `times.tsv`, which includes the
wait for the lock). Two sets: `as_is` (where the change can act) and `uniform` (the fixture's
configuration; expected null by construction, run as the control). Cut timings on a shared host.

Per set:
- **Faster**: branch mean wall at least 2 % below main's and the arms' ranges apart (slowest branch run
  faster than the fastest main run).
- **Slower**: branch mean wall at least 2 % above main's with ranges apart: reported as negative, not
  merged.
- **Null**: anything else. The change still merges on identity (it removes reads and scratch bytes and adds
  none).

Also reported, not deciding: the bytes the cache filled and the MS bytes read per run (the steps' `io` in
`calibrate/summary.json`), user + sys CPU, peak RSS.
