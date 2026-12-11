# GeMClean `-reorder` peak 99.1 -> 106.0 MB on main (issue #495)

Status: **measured; expected, no buffer added** (2026-12-11). On one
binary and one input, the `gemclean_memory` test's `-reorder` peak heap
varies from run to run with thread scheduling. It mostly takes one of two
values, 99,083,863 and 106,007,367 bytes, 6,923,504 apart. Both values occur
before #461. Since #461 (`61c33739`), the higher value is the one drawn in
nearly every run: 25 of 26 runs, against 7 of 12 before it in pass 1 and 0
of 4 in the `reorder-one-pass` check. #461 changed the odds of the draw,
probably through the timing of the faster FLAG read. It did not add memory:
neither value moved by a byte. There is nothing to fix on `main`'s path.
#465 (`reorder-one-pass`) replaces that path and peaks at 53.86-53.89 MB in
10 of 10 runs.

## Question

The `reorder-one-pass` merge check (`research/results/reorder-one-pass/README.md`
section 6, on that branch) measured main's `-reorder` peak at 99,082,962
bytes at `c872c33e` and 106,006,274 at `b9daa170`, 4 of 4 runs each.
Between the two, only #461 (Bool tiled reads in `core/src/ms.rs`, which
GeMClean's FLAG read uses) touches code that `gemclean` runs. #468, #455,
#466 and #484 change `cal/` and Python only.

## Method

The run used host nash, shared 8 slots / 16 GB under `tools/heavy_lock.py`,
nice 19 / ionice -c3. The worktree was `~/Worktrees/rang/reorder-mem-495`,
detached at each first-parent merge, with `CARGO_TARGET_DIR` inside it.

1. **Pass 1** (`bisect.sh`): `cargo test --release --test gemclean_memory
   -- --nocapture --test-threads 1 reorder_keeps`, 3 runs per merge, with
   `TMPDIR` in the run root and `GEMCLEAN_MEMORY_KEEP=1`, so that the
   reports stay.
2. **Pass 2** (`bisect2.sh`): the issue's invocation (all four tests at once,
   default temp dir), 10 runs at `b9daa170` (main) and at `d7ffd20f` (#465
   merged with `b9daa170`).
3. **Pinning:** one `gemclean` binary (`b9daa170`) on a kept `case.ms` with
   the test's `-reorder` arguments (`-j 2`): 10 runs unpinned, 10 under
   `taskset -c 0`. The `read` phase's `heap_peak_bytes` was taken from
   `g-report.json`.

## Results

Pass 1: peak heap in bytes, `-reorder` (`-no-reorder` in brackets when it
was not 353,966,736).

| merge | run 1 | run 2 | run 3 |
| --- | ---: | ---: | ---: |
| `c872c33e` (#464) | 106,007,367 | 106,007,367 | 106,007,367 |
| `135d3a53` (#468) | 106,007,367 | 106,007,367 | 99,083,863 |
| `c0dc19df` (#455) | 99,083,863 | 106,007,367 | 99,083,863 |
| `517f1151` (#466) | 99,083,863 | 106,007,367 | 99,083,863 |
| `61c33739` (#461) | 106,007,367 | 106,007,367 (354,203,284) | 106,007,367 |
| `b9daa170` (#484) | 106,007,367 | 106,007,367 | 106,007,367 |

Pass 2, the issue's invocation (all four tests; default temp dir, so the
bytes differ from pass 1 by a few hundred bytes of path names), peak heap in
bytes:

| commit | `-reorder`, 10 runs | `-no-reorder` |
| --- | --- | --- |
| `b9daa170` (main) | 106,006,466 in all 10 | 353,966,047 (9), 354,202,595 (1) |
| `d7ffd20f` (#465 merged with `b9daa170`) | 53,887,016 (6), 53,886,728, 53,882,920, 53,883,304, 53,860,372 (2) | 353,966,047 (10) |

Pinning: the `b9daa170` binary, `-j 2`, on the kept `case.ms`, with the
`read` phase's `heap_peak_bytes`:

| | 10 runs |
| --- | --- |
| unpinned | 106,007,243 (8), 106,007,249, 99,083,739 |
| `taskset -c 0` | 106,386,429 (4), 106,007,237 (2), 99,083,739, 99,083,733, 99,082,965, 102,067,125 |


- In pass 1, every run gave one of the same two values, to the byte, before
  and after #461. #461 moved neither value; after it the higher value is
  the usual draw: 6 of 6 in pass 1, 10 of 10 in pass 2, and 9 of 10
  unpinned.
- In both values the peak falls in the `read` phase. The buffer lists of the
  reports are identical (pass 1 kept dirs `gemclean-reorder-2050975`, 106.0 MB,
  and `gemclean-reorder-2051308`, 99.1 MB, both at `135d3a53`).
- The `-no-reorder` run varies too, though rarely, by 236,548 bytes: once
  in 18 runs in pass 1 and once in 20 in pass 2.
- Pinning both threads to one CPU did not make the peak one value. It gave
  four values, from 99.08 to 106.39 MB. The peak depends on how the two
  threads interleave, and time-slicing on one CPU interleaves them
  differently again.

## Explanation

`read_ms_sink`'s parallel `-reorder` path (#447,
`core/src/gemclean/input.rs`) works on 20,000-row chunks split into ranges
of 5,000 rows, formed two at a time on the `-j 2` pool. It hands a wave to
the sink on the calling thread (`rayon::in_place_scope`) while a spawned job
forms the next wave. When the sink finishes, rayon steals work, so one
range's DATA, FLAG and WEIGHT_SPECTRUM decode can overlap the sink and the
other range at different points. The allocator counts the heap of all
threads, so the peak is that of whichever overlap occurred. The FITS files
are byte-identical either way: the test asserts it in every run.

Measured: the same binary on the same input gives several peaks, and the
set of peaks changes under `taskset`. Thread interleaving is the only
nondeterministic input. The exact overlap behind each value, and the buffer
of 6,923,504 bytes, were not identified.

Both values are within #447's design bound (the rows alive at once are at
most a chunk's) and far below the test's 227,000,000-byte Linux bound.

## Decision

- **Expected:** no commit adds memory. The 99.1 -> 106.0 MB rise in
  section 6 of the `reorder-one-pass` note is one draw from each value.
  #461 made the higher value the usual one.
- **No fix on `main`'s path:** removing the variation would mean
  serialising the forming of a wave behind the sink, which gives up #447's
  overlap for a memory figure, not a saving. #465 replaces this path in any
  case. Its ranges are 1/npol as long, and its peak varied by at most
  27 kB over 10 runs (53.86-53.89 MB), so on it the problem has gone.
- For the memory test, compare `-reorder` peaks over several runs, or
  against the larger of the two values, and not one run per arm.

## Receipts

- `bisect.sh`, `bisect2.sh`: the drivers.
- `bisect.out`, `bisect2.out`: one line per run.
- `logs/`, `logs2/`: the cargo test output per run, without build logs.
- `pin/`: `g-report.json` per pinning run.
- `kept/`: the `-reorder` reports of the two values at `135d3a53` (pass 1
  runs 2 and 3).

The nash run root `~/rang-data/outputs/20261211-reorder-mem-495` was deleted
after the receipts were copied.

## For the coordinator

- Close #495 as expected. No commit adds memory: the `-reorder` peak on
  `main`'s path depends on thread scheduling, and #461 made the 106.0 MB value
  the usual draw.
- No code change. Once #465 is on `main`, the measured path is gone. #465's
  peak is 53.9 MB and steady to 27 kB.
- The test's bounds (227 MB Linux, 279 MB Windows) are unaffected.
