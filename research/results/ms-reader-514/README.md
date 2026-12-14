# ms-reader-514: StandardStMan tables after `removecols`

Issue #514, branch `ms-reader-514`, 2026-12-14, glacier (Windows; python-casacore 3.8.1 in WSL
Ubuntu). An engineering fix on ordinary checks: no frozen note, no full-size run.

## The fault

`rang-core` and `gemclean` stopped on a table whose StandardStMan had lost columns through casacore's
`table.removecols`:

```
<ms>: StandardStMan column count mismatches the table
```

A StandardStMan keeps two blocks in `table.dat`, one entry per column: the column's offset in a bucket
and the number of its bucket index. On `removecols` casacore moves the later columns' entries forward and
leaves both blocks at their old length; only a later added column resizes them. This is read from the
bytes of python-casacore 3.8.1's tables, not from casacore's source (big-endian `Block` records in `table.dat`), 10 columns at the start, the fixture's cases:

| Case | Columns left | Offsets block | Index block |
| --- | --- | --- | --- |
| `r0-base` (nothing removed) | 10 | 0 28 84 85 197 281 337 393 394 422 | ten 0 |
| `r1-mid` (T removed) | 9 | 0 28 84 85 197 281 393 394 422 **422** | ten 0 |
| `r2-many` (5 removed) | 5 | 0 84 337 394 422 **422 422 422 422 422** | ten 0 |
| `r5-readd` (2 removed, N added) | 9 | 0 85 197 281 337 393 394 422 28 | nine 0 |
| `r8-index-gone` (Z added, the first 10 removed) | 1 | 0 **and ten more** | 0 **0 1 1 1 1 1 1 1 1 1** |

Entry `i` belongs to the manager's `i`-th remaining column, in table order; the tail (bold) is stale. In
`r8-index-gone` casacore dropped the first bucket index and renumbered the second to 0, so the tail names
an index that no longer exists. The reader (`core/src/ms.rs`, `Ssm::open`) and the table writer
(`core/src/ms_write.rs`, `SsmW::open_mode`) both wanted the blocks' length to equal the number of columns.
The table is valid and casacore reads it: the fault was in rang's reader, not in the tool that removed the
columns.

## The change

- Reader: the first `n` entries are taken for the manager's `n` columns; blocks shorter than `n` are refused
  ("StandardStMan lists fewer columns than the table binds to it"). The tail is not read or checked.
- Table writer: opens the table by the same rule. A put or `addrows` leaves the manager's record with its
  tail, as casacore does. `add_column` first cuts both blocks to the column count, which is what casacore's
  table has after an added column, then takes free space in a bucket index or makes a new one as before.
- `tools/dev_fixtures.py` is unchanged (it copies only the columns it keeps).

## Checks

1. `tests/data/msv2-removed-cols`: eleven tables of 40 rows written by python-casacore 3.8.1
   (`tools/oracles/msv2-removed-cols/fixture.py`), 153 kB with `oracle.json` (casacore's cells). On `main`
   (1f95292b) the reader opened 3 of the first 10 (`r0-base`, `r4-whole`, `r5-readd`) and refused 7 with the
   message above; `r5a-removed` was added afterwards and has the same form as the refused ones.
   `tests/test_core_ms_removed_cols.py` reads every column of every table whole, by row list and row by
   row, and wants casacore's values with the column's dtype.
2. Writer, same test file: a put on `r2-many` keeps the blocks at 10 entries and every other column;
   adding the column `N` to `r5a-removed` gives blocks of 9 entries and `table.f0` and `table.f0i` equal
   to casacore's `r5-readd` byte for byte (casacore added it to the closed table, opened again; added in the
   session that removed the columns, casacore's `table.f0` differs from byte 58 of its header on and in where
   the index is kept, so that form is not the reference); `addrows` and puts on `r7-index2` (two bucket indices) read back. By hand, once:
   `r2-many` with `N` added, 3 rows added and two columns put by rang's writer is read by casacore with the
   values put (43 rows).
3. The builder's order on an MS written by rang: `builder_order.py` (this directory) repeats
   `tools/dev_fixtures.py` at 45f4a148 without the averaging on A1 small
   (`python -m rang.simtruth_ms generate small`, 40 MB): deep copy with `copynorows`, `removecols` of the 6
   columns outside the small list (FLAG_CATEGORY, DATA, WEIGHT_SPECTRUM, FLAG, WEIGHT, SIGMA), `addrows`,
   the large columns added again with managers of their own. The result keeps one StandardStMan of 17
   columns with sequence number 3 (0 to 2 are gone) beside new managers 4 to 8
   (`builder_order.casacore.json`: casacore's managers and the SHA-256 of every column as casacore reads it).
   `main`: `rang-core listobs` stops with the issue's message. The branch: `listobs` lists it (12,480
   records); the reader's bytes of all 22 main-table columns have casacore's SHA-256; `gemclean -size 256 256
   -scale 30asec -niter 100` gives an image FITS with the same SHA-256 as on the source MS (a23b6bdb...,
   0.2 s; a cut, not a timing) and adds MODEL_DATA through the table writer, after which casacore reads the
   22 columns with unchanged hashes and MODEL_DATA with 184,320 non-zero values.
4. `python tools/check_all.py --quick` (glacier, Rust 1.93 on Windows and clippy in the Linux leg): PASS in
   520 s at bf203121, gain-hash gate PASS, output-hash gate PASS against the unchanged reference
   (079b840a). Two earlier runs failed, each on this branch's own additions (a fixture replaced during the
   run; the licence register lacking the new fixture script's row); in both, the two hash gates passed.
   The full check (CASA, QuartiCal and WSClean oracles) was not run and is left to the coordinator's merge
   check. Clippy with warnings as errors for `core/` also passes on stable 1.99.1 (run by hand in a target
   directory of its own); no `chunks_exact` is added.

Not done: the 73 GB nash source and its cut were not rebuilt (out of scope), so the claim for that table
rests on the same message from the same build order on A1 small. `removecols` is not offered by rang's own
writer. Other managers: python-casacore 3.8.1 refuses to remove one of several columns of an
IncrementalStMan ("column B cannot be removed", tried on a table of five); in check 3 it removed whole
tiled managers, which leaves nothing behind for a reader. A tiled manager losing one of several columns
was not tried.

## For the coordinator

- Branch `ms-reader-514`, not merged; CI is reported in the hand-back.
- The builder's workaround can stay: copying only the kept columns is also the cheaper build.
- Scratch left on glacier, safe to delete: WSL `~/Build/tmp/20261214-ms514` (a venv with python-casacore,
  case sets, the rebuilt A1 small).
