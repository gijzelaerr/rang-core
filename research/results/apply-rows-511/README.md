# apply-rows-511: row list reused, frequency walk in `cal::apply`

Branch `apply-rows-511`, 2026-12-12, host glacier (16 threads). Issue #511,
the two costs #476 left in `core/src/cal/apply.rs`
(`research/results/cal-apply-476/README.md`). An engineering change that must
not alter results: validated by bit-identity (unit tests against the old
paths, the gain-hash and output-hash gates with unchanged references), timed
on #476's synthetic cut. **Result: bit-identical, and null for time on all
four shapes.**

## The change

- **Row loop.** `run` built a `Vec` of (first Rec of antenna 1, of antenna 2,
  channel step) per term for every row. It is now one list per rayon job
  (`for_each_init`), cleared and refilled per row. The channel loop is the
  same code on the same values in the same order.
- **`resample_freq`.** The solution channel below a data channel was a
  binary search (`partition_point`) per channel, per parameter and float.
  Now the first channel of a slice that falls inside the solutions' range
  is searched and the others walk from the last count found (up while the
  next solution frequency is `<= x`, down while the last counted one is
  `> x`, so descending or unordered data channels are served too). The walk
  counts what the search counts only when the unflagged solution
  frequencies do not decrease; that is tested once per parameter, and
  otherwise the search per channel is kept (`check` does not require ordered
  `sol_freq`). The end tests (`x >= hi`, `x <= lo`), the `same` copy branch,
  the phase unwrap and the interpolation arithmetic are untouched.
  `resample_freq` and `fill` take a `walk` flag: `true` in `Table::new`,
  `false` in the tests' reference path.

## Bit-identity

- `walk_equals_search_bit_for_bit` (new): `resample_freq` with the walk
  against the search, bits of the values and the flags, 8,100 comparisons:
  G, T and K (phase and float parameters, one and two parameters), 1, 2, 3,
  16, 96 and 200 solution channels, frequencies between the data's, on them
  (exact ties), repeated, descending and unordered (the last two take the
  fallback), 0, 25 and 90 % flagged, linear and nearest, data channels
  ascending, descending and unordered, five windows.
- `compact_tables_equal_full_band_tables_bit_for_bit` (#476's test): its
  reference `run_full_band` (the pre-#476 row loop, no per-row list) now
  fills its tables with the search (`walk` false), so the test compares old
  row loop and search against new row loop and walk, at 1, 2 and 8 threads,
  960 comparisons as before.
- Teeth: with `<=` changed to `<` in the walk both tests fail at their first
  case with a tie.
- `cargo test --release --lib cal::apply`: 22 passed.
- The bench hashes the corrected data and flags: equal between main's
  extension and the branch's on all four shapes (`t511.log`).
- `python tools/check_all.py --quick` on f9b05540 inside
  `heavy_lock.py run --slots 4 --mem 12`, from PowerShell: PASS in 1,735 s
  (Linux leg 92 s): Rust 451 core tests, pytest 2,726 passed / 174 skipped /
  1 xfailed, gain-hash gate PASS (9.6 s, read from the archive), output-hash
  gate PASS (`win32-amd64`, reference 079b840a). No reference changed.

## Timing (cut timings, glacier, exclusive)

`b476.py` (copied unchanged from #476) through `run511.sh` / `all511.sh`:
64 antennas, NT dumps x NCH channels from channel FIRST of a 4,096-channel
band, `RAYON_NUM_THREADS=4`; chain "full" K B G T Df, chain "gt" G T. Main's
extension (main checkout 15d76559, built 23:08; `apply.rs` there is #476's,
24058544) against the branch's (f9b05540, built 23:11), interleaved, 3
invocations x 3 runs per arm, in one exclusive `heavy_lock.py run` hold
(2026-12-12 23:18, 91 s). Median of the three invocation medians, and their
range:

| chunk (NT x NCH @ FIRST), chain | main | branch | change |
| --- | --- | --- | --- |
| 4 x 4,096 @ 0, gt | 0.330 s (0.324-0.365) | 0.349 s (0.345-0.365) | +6 %, ranges overlap: null |
| 4 x 4,096 @ 0, full | 0.705 s (0.618-0.768) | 0.731 s (0.671-0.746) | +4 %, ranges overlap: null |
| 64 x 64 @ 2,016, full | 0.128 s (0.122-0.130) | 0.130 s (0.124-0.155) | +2 %, ranges overlap: null |
| 64 x 64 @ 2,016, gt | 0.062 s (0.060-0.068) | 0.065 s (0.059-0.068) | +5 %, ranges overlap: null |

- **Null on every shape: no gain above the scatter.** Single runs of one
  arm differ by up to 30 % on the whole-band rows (main G T 0.284-0.372 s)
  and 25 % on the window rows, so an effect of a few per cent either way is
  below what this bench resolves; a gain of the size #476 hoped for the
  `Vec` (6 %) is not shown and not excluded, a large one is excluded.
- The hold was the lock's exclusive one: it waited for a shared 4-slot job
  of another task to end (first line of `t511.log`) and then held the host
  against every job that goes through the lock. Load outside the lock was
  not measured. The two arms loaded different extensions (checked:
  `rang.core.extension().__file__` is the main checkout's `_core.pyd` of
  23:08 and this worktree's of 23:11).
- **#476's open question:** the per-row `Vec` is not a cost this bench can
  see. Main (with the `Vec`) reads 0.330 s on whole-band G T in an
  exclusive hold, and the branch without it 0.349 s. The whole-band row loop is the
  per-cell complex arithmetic, 33 M cells x terms.
- **What the bench can show of the walk:** only B (4,096 solution channels,
  2 % flagged) reaches the search branch; K, G and T have one solution
  channel and Df takes the `same` copy. With one slot per antenna that is 64
  table rows of 4,096 (or 64) channels, two parameters of two floats:
  about 1 M searches in a 0.7 s call on the whole band, 16 thousand on the
  window. A table with many (antenna, time) rows of a flagged per-channel term
  on other channels than the data's would do more of them; not benched.
- These are the first exclusive timings of #476's table too: main now reads
  0.128 s and 0.062 s on the 64 x 64 rows (0.208 and 0.096 s under the
  shared lock in #476's note).

## Not done

- No restructuring of the channel loop (per-term passes over a row, kind
  matched outside the loop): beyond #511, and it would need its own
  bit-identity argument.
- No dev-fixture or full-size timing.

## For the coordinator

- Null for time; bit-identical; quick check and CI as reported in the
  hand-back. Merging is a matter of taste: the code is no faster, the walk
  adds a flag and a fallback; the new test and the search-based reference
  are the part worth keeping. Closing #511 as measured null is supported
  either way.
- The full local check (oracles) was not run by this session.
- No issue comment posted, nothing merged.
