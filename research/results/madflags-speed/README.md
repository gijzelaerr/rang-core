# Sd selfcal's solver-flag pass: the FLAG write, not the rule (#466): identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity on the output-hash gate
and dev-smoke with an Sd round, and timings on cuts. No result changes.
Branch `madflags-speed`; base origin/main 564d0cc0. Python only: both arms run
the same `rang._core` build (no Rust change). On glacier the base arm is an
archive of 564d0cc0's `python/` with the branch's `_core.pyd` copied in; on
nash a second worktree at 564d0cc0 with the branch build's `.so` copied in;
each selected by `PYTHONPATH` (an import check showed `_or_flags_runs` absent
in the base arm and present in the branch arm). Both nash arms'
`bench.json` therefore record `rang_commit` `v0.6.0-297-g564d0cc0-dirty`.

## Profile

Issue #466: the gate's `selfcal-sd` case took 14-21 s with
`selfcal.solver_flags` at its default (`auto`, QuartiCal's `mad_flags`) and
6.3 s without it. py-spy 0.4 could not attach to the venv's Python 3.13
("Failed to find python version"), so the Sd round was profiled with
cProfile on the gate's own after-image state (glacier, 4 threads, shared;
the stage took 23.2 s under the profiler):

| part | seconds | calls |
| --- | ---: | ---: |
| `core_pipeline._or_flags` (the pass's cells into FLAG) | 15.41 | 1 |
| of which `WriteBack.read("FLAG", ...)` | 8.75 | 1,625 |
| of which `write_flags` -> `putcol` + `flush` | 6.57 | 1,622 |
| the pass itself (`solver_flags.seconds`, folded into the solve, #435) | 0.019 | - |
| the Sd solve | 0.27 | - |
| GeMClean (round image and final image) | 4.8 | 2 |

The rule and the residual were already folded into the solve and run in the
core (#435). The cost was the write: `_Fold.finish` keeps only the rows that
gain a flag (`keep = new.any(1)`), so the 5,193 new cells on A1 small sit on
rows that form 1,625 short runs, and `_or_flags` read and wrote FLAG once per
run, each write flushed (about 9.5 ms per run on glacier). No Rust work pays
here.

## Change

`core_pipeline._or_flags` merges every pending row (all intervals) into one
sorted list and ORs it into FLAG in blocks: at most 2^26 FLAG cells per block
(`OR_FLAGS_BLOCK_CELLS`), read across gaps of up to 2^22 cells
(`OR_FLAGS_GAP_CELLS`) between pending rows; gap rows are written back as
read. One read and one flushed write per block. `cells_flagged_before` /
`after` still count the pending rows only, so `summary.json` is unchanged.
Repeated rows (not produced by the pass) take the old run-by-run form, kept
as `_or_flags_runs`. `_put`'s flush per write (the crash journal) and
`solver_flags.or_writer` (calibrate's pass, whole intervals, not this path)
are untouched.

Tests (`tests/test_selfcal_madflags.py`):
`test_merged_or_flags_is_the_run_by_run_write` (unsorted rows, an empty
entry, random gaps, block and gap limits from 1 row to the whole MS, one
single-correlation flag in the input: FLAG bytes and both counts equal) and
`test_or_flags_with_repeated_rows_is_the_run_by_run_write`.

After: `_or_flags` 0.032 s on the same state (cProfile), 6 reads and 6
flushes through the writer in the whole stage, the apply's included (1,626 and
1,626 before); `stage_selfcal` 21.8 -> 6.5 s, the process 23.2 -> 7.9 s, under
the profiler.

## Identity

- Output-hash gate, `python tools/check_all.py --quick` on glacier: PASS, all
  seven cases, no reference change; `selfcal-sd` 109 items, 6.1 s.
- The Sd round alone on the gate's after-image state (`sd.py` below):
  `differences: []` against the `win32-amd64` reference in every run, branch
  and base; `solver_flags_written` 86,509 -> 91,702 in both.
- dev-smoke with one Sd round (nash, below): `0 differences` from main-1's
  `bench.json` for main-2, main-3 and all three branch runs (every stage's
  files and the MS after each stage, FLAG included). The pass adds 5,538,250
  cells there (`solver_flags_written` 5,758,260 -> 11,296,510 cells flagged
  on the touched rows, the same in all six runs).

## Cut timings

### dev-smoke with one Sd round (nash, the larger cut)

`tools/dev_bench.py dev-smoke --threads 8` with `selfcal.terms: [{type: Sd,
solint: 120}]` and `selfcal.average_time: false` (the fixture's selfcal is Sp,
so the stock bench never runs the pass), M B M B M B, shared 8 slots, nice 19
/ ionice -c3, load 12-21 on 36 cores. Seconds (`nash/*/bench.json`,
`nash/*/selfcal-summary.json`):

| run | selfcal stage | of which solve | of which apply (incl. the FLAG write) | peak RSS | whole bench |
| --- | ---: | ---: | ---: | ---: | ---: |
| main 1 | 129.4 | 46.2 | 36.3 | 5.18 GB | 554.2 |
| branch 1 | 111.9 | 46.0 | 20.5 | 5.35 GB | 576.2 |
| main 2 | 145.4 | 45.9 | 54.6 | 5.16 GB | 625.2 |
| branch 2 | 112.2 | 45.9 | 19.1 | 5.34 GB | 546.2 |
| main 3 | 132.1 | 44.2 | 43.9 | 5.24 GB | 577.9 |
| branch 3 | 130.1 | 45.3 | 38.3 | 5.35 GB | 566.5 |

Medians: selfcal 132.1 -> 112.2 s, its apply 43.9 -> 20.5 s. The gain
shows in 2 of 3 rounds; branch 3 (host load 16) is near main. The pass's write is part of
"apply" (`stage_selfcal` times the writeback session, the FLAG OR first);
that part was not timed alone on nash. Peak RSS of the stage 5.16-5.24 ->
5.34-5.35 GB; not attributed (see Open).

### A1 small: the gate and the Sd round alone (glacier, exclusive)

Three rounds, base then branch, every run under the exclusive heavy lock
(after 21:00, other sessions' shared jobs between runs), 4 threads as the
gate pins. Each round runs the whole gate (`--json`), then `sd.py` (the Sd
round alone on the after-image copy, without the restore). Seconds
(`glacier/gate-*.json`, `glacier/sd-times.jsonl`):

| round | gate, base | gate, branch | `selfcal-sd`, base | `selfcal-sd`, branch | Sd round alone, base | Sd round alone, branch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 38.9 | 26.5 | 18.23 | 5.78 | 17.94 | 7.20 |
| 2 | 36.3 | 25.5 | 17.07 | 5.67 | 17.50 | 5.79 |
| 3 | 37.0 | 28.9 | 17.52 | 6.41 | 17.83 | 5.96 |

Every run passed the gate with no difference (base against its own
reference, branch against the same reference). The Sd round now takes about
what #466 measured with the pass off (6.3 s); the pass itself costs 0.02 s
(the rule) and 0.03 s (the write), measured above.

## Runs and scripts

The scripts are in `glacier/` and `nash/` (they ran from
`~/Build/tmp/20261210-madflags-speed`, since removed); the cProfile tables
are `glacier/prof-base.txt` and `glacier/prof-branch.txt` (top 30 by
cumulative time):

- `prep.py`: `output_hash_gate.generate` and the stages flag to image on A1
  small with the gate's config, a copy of the MS and run directory after
  image (the `selfcal-sd` case's start), and `config-sd.yaml` (the gate's
  `SELFCAL_SD`).
- `sd.py <checkout> <work> <tag>`: restores that copy at the same path, runs
  `rang.core_cli selfcal config-sd.yaml` with the gate's environment (4
  threads, AVX2 pinned), prints the wall time and the `selfcal-sd` hashes
  compared with the reference.
- glacier: 3 rounds base, branch, each the whole gate (`--json`) then `sd.py`,
  every run under the exclusive heavy lock, from 21:00.
- nash: `tools/dev_bench.py dev-smoke --threads 8 --set
  'selfcal.terms=[{"type": "Sd", "solint": 120}]' --set
  selfcal.average_time=false`, M B M B M B, shared 8 slots, nice 19 / ionice
  -c3, `--expect main-1/bench.json`. A first attempt without
  `average_time=false` was refused by the config check (Sd solves every
  sample) and was discarded.

## Open

- One FLAG read of a short run cost about 5 ms and one flushed `putcol` about
  4 ms through `MsWriter` on glacier (1,625 reads and 1,622 writes in 15.4 s).
  Other callers that write many short runs through `WriteBack` pay the same;
  not looked at here.
- Memory: `_or_flags` now holds the pending `(row, chan)` flags of every
  interval in one array for the write, and a second, sorted copy while it
  reorders (main sorted one interval at a time): up to twice (rows gaining a
  flag) x nchan bytes extra, plus one FLAG block (at most 2^26 cells, 64 MB).
  On dev-smoke the pending flags are at most 38 MB, so these cuts cannot show
  the cost; on a large MS with many flagged rows it could matter.
- dev-smoke has no Sd configuration in `tools/dev_bench.py`'s `CONFIGS`, so
  the stock bench never runs this path; the runs here used `--set`.
- `solver_flags.or_writer` (calibrate's `solver_flags`, #58) writes per
  interval with the same run loop; its intervals are whole, so its runs are
  long, and it was not changed or timed.
