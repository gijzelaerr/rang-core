<!-- SPDX-License-Identifier: MIT -->
# Serial work in selfcal (#637)

2026-12-24 · glacier · Windows · 8 physical cores, 16 hardware threads ·
`codex/637-serial` from `71964f06d053d367913ac32e311b18646b3b75b7`.

**Survives** the 3% kill test on this synthetic cut. Hashing independent
files concurrently saved a median paired **3.51%** of eight-thread command
wall in the pilot. The implementation saved **4.71%** across six new pairs.
The two measured sections account for **3.39%**. The rest includes scatter
in imaging and solving. All timings here are indicative. The
[#430 profile](../../cpu-attribution-430.md) puts the expected ceiling
on nash R0s at **1.8%**.

## What the main thread waited for at the base

The [#430 profile](../../cpu-attribution-430.md) sections 9.2–9.5 motivated
this check. Its 56 s, 22 s and 27 s are samples of the main thread on
nash. The 96 s is the whole apply step at 16 threads.

- **Solve read.** `cal_delay._solve_field.run` calls `cal_chunks.load`.
  Its `_read` comprehension waits for each column of the chunk on one
  open table before preparation and the solve. `replayed_kept` reads the
  first of two chunks again to finish it from saved states.
- **Solver flags.** The same caller runs `cal_selfcal._Fold` after the final
  solve of each chunk. Its interval loop waits for `residual_cells` then
  `interval_flags`. Those Rust calls use Rayon internally. A main-thread
  sample here does not imply that the other cores are idle.
- **Apply.** `stage_selfcal` first merges solver flags through `_or_flags`.
  Then `cal_selfcal.apply` reads data, flags and antennas, waits for
  `apply_jones`, counts flags and writes each chunk. On this MS,
  `WriteBack._put` flushes each write. The next chunk waits. The table
  handles are bound to their opening thread.
- **Hashes.** `_selfcal_image` reads and hashes every output except the log
  in sequence. At command exit `Receipt.record` calls `_path_record` for
  each path. New output trees require a second pass over the images and
  include the run's other files. Modified inputs such as the MS use a
  listing digest. The receipt's own wall counter stops before this work.

## Cut and kill test

[bench.py](bench.py) uses the C5 fixture on a new tiled MS. There are 63
antennas, 1,953 cross baselines, eight integrations across two scans,
15,624 rows, 512 channels and four correlations. C5's gain seed is
20261341 and the UVW/noise seed is 20261342. Use delay gains, four dumps
per interval, noise 0.05, +5 on correlation 0 at channel 111 every 31st row,
`WEIGHT_SPECTRUM` from `WEIGHT`, and 74% random cell flags shared across
correlations (seed 637). The input is 649 MB. One Sd round reads DATA,
predicts in memory, runs the default solver flags and writes CORRECTED_DATA.
The two 1024² images join three bands, with Briggs 0, 1,000 iterations
maximum and single major-iteration mode. The cap is 7,812 rows and 4 GiB.
The 15 arcsec scale triggers a sampling warning from the synthetic antenna
positions. C5 supplies separate random UVW within ±300 m. This cut measures
engineering cost only.

Time `core_cli.dispatch` through receipt write in a fresh Python process,
including both GeMClean subprocesses. Copy the input before the timer and
check outputs after it. Use the main checkout's `tools/heavy_lock.py run`
with 8 GB and one or eight slots, which sets `RAYON_NUM_THREADS` and the
other thread ceilings. Alternate AB then BA. A is the base. The rule is
median of 100 × (A − B) / A over all pairs at eight threads, at least 3%.
No warmup pair was dropped.

Every `-j1` timing used `heavy_lock.py run --slots 1 --mem 8`. The lock
exported `RAYON_NUM_THREADS=1`. The benchmark left both `data.threads`
and `image.threads` unset and passed no explicit `-j` to GeMClean.
`outputs/637/base1/receipt.json` records the lock export for the initial
baseline. For both A and B of each pair `r1_0`, `r1_1`, `r1_2` and `r1_3`,
`outputs/637/<arm>.json` records `j = 1` read from that environment variable.
These timings did not exercise a one-thread config under a larger export.

First baseline in seconds, before any prototype (`outputs/637/base{1,8}.log`).
Read and put span both the solver-flag write and apply. The solve read
covers the three cell-column loads. The hash columns include the extension
in the stage and input listings in the receipt path walks.

| Threads | Command | Solve read | Fold | OR flags | Apply | Read | Put | Stage SHA | Receipt paths |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 31.595 | 0.152 | 0.540 | 0.026 | 0.439 | 0.090 | 0.107 | 0.280 | 0.265 |
| 8 | 12.310 | 0.143 | 0.150 | 0.019 | 0.288 | 0.086 | 0.091 | 0.269 | 0.340 |

Two eight-thread pilots, six pairs each. Raw logs, per-file SHA-256 and
timings are in `outputs/637/{p8,h8}_{0..5}{A,B}.{log,json}`. The isolated
five-pair read and hash probe is in `outputs/637/probe.log`. It checked
the column bytes and tree records on the same files.

| Pilot B | Median A s | Median B s | Paired savings in order (%) | Median |
| --- | ---: | ---: | --- | ---: |
| p8, combined | 10.999 | 10.609 | 1.84, 3.25, 3.92, 2.28, 3.29, 3.82 | 3.27% |
| h8, hashing only | 10.996 | 10.618 | 3.23, 2.87, 4.22, 4.79, 3.79, 3.10 | 3.51% |

Reject the combined variant. Parallel column reads on separate handles
saved 31 ms paired. Overlapping apply with `core_tasks.overlapped` on
1,024-row blocks cost 20 ms paired. The owner thread performed I/O while
seven threads applied gains. Flushes rose from 5 to 33 counting the flag
merge. Median put time grew from 82 to 204 ms and the MS `table.lock`
differed. Its sync record counts changes on flush. The read saving alone
was 0.28% of command wall. Keep the solve and apply paths unchanged.

## Implemented and measured

`core_tasks.map_file_hashes` runs at most eight workers within the process
thread budget. At one thread it reads files inline. It submits up to 128
paths at a time. Only file reads and per-file hashes run concurrently.
The caller consumes the results in input
order, including failures. The CLI retains its retry on Windows replacement
and skips vanished entries. The sorted tree digest still receives each
relative POSIX path then its hex digest. Only new output directories of
`snel selfcal` opt in at receipt time. The image summary covers both fresh
and reused selfcal images. Each pass reads its own files afresh.

| Pair | Order | A wall (s) | B wall (s) | Saved |
| --- | --- | ---: | ---: | ---: |
| r8_0 | AB | 10.9825 | 10.6958 | 2.61% |
| r8_1 | BA | 11.3184 | 10.5072 | 7.17% |
| r8_2 | AB | 11.3029 | 10.7627 | 4.78% |
| r8_3 | BA | 11.1790 | 10.6593 | 4.65% |
| r8_4 | AB | 11.2572 | 10.7152 | 4.81% |
| r8_5 | BA | 11.0451 | 10.6734 | 3.37% |
| r1_0 | AB | 30.1376 | 29.8917 | 0.82% |
| r1_1 | BA | 29.7849 | 29.6442 | 0.47% |
| r1_2 | AB | 29.8399 | 38.3697 | −28.59% |
| r1_3 | BA | 37.0420 | 36.6441 | 1.07% |

The following are medians of each arm in seconds. Sections overlap.
The image hash estimate subtracts the two GeMClean subprocess walls from
the two `_selfcal_image` calls, so it includes their Python setup. Receipt
output time measures `_path_record(content=True)`, including directory
walks. Apply read and put include `_or_flags`.

| Section | 1 A | 1 B | 8 A | 8 B |
| --- | ---: | ---: | ---: | ---: |
| Whole command | 29.989 | 33.268 | 11.218 | 10.685 |
| GeMClean | 21.105 | 23.409 | 6.502 | 6.461 |
| Image hashes and setup | 0.272 | 0.294 | 0.267 | 0.067 |
| Solve | 6.530 | 6.961 | 2.191 | 2.164 |
| Solve read | 0.147 | 0.155 | 0.154 | 0.152 |
| Solver flags | 0.486 | 0.516 | 0.162 | 0.161 |
| OR flags | 0.019 | 0.023 | 0.020 | 0.019 |
| Apply | 0.353 | 0.387 | 0.312 | 0.308 |
| Apply read | 0.078 | 0.085 | 0.081 | 0.079 |
| Apply put | 0.083 | 0.099 | 0.093 | 0.088 |
| Receipt record | 0.643 | 0.714 | 0.667 | 0.468 |
| Receipt output trees | 0.242 | 0.255 | 0.245 | 0.070 |

At eight threads, median paired savings were 0.530 s for the command
and 0.380 s for the two hash sections together. Five of six pairs met 3%.
At one thread the median paired change was +0.64% saved but the arm
medians went the other way. Another four-slot job was active during
r1_2B. Both imaging and solving slowed. The precise cause is unknown.
Keep the outlier and make no one-thread speed claim.

## Review follow-up (2026-12-24)

The CLI creates the receipt before validating the config. At `31fef309`,
the version timed above, it passed only a parallel flag to the output
tree walk. Image hashing checked only `image.threads`. With
[`RAYON_NUM_THREADS=16` as in #430](../caracal-compare-430/common.sh)
and `image.threads: 1`, the regression test observed four receipt workers
for four files. The CLI now passes the validated limit to the receipt.
Both hash passes respect the lower of the specified `data.threads` and
`image.threads` limits within the process budget. With neither set they
follow `RAYON_NUM_THREADS`, then the CPU count.

The CLI test uses a stand-in imager and the real hash and receipt code.
With the export still at 16, setting either limit to one created no thread
pool, even with the other set to four. Limits of four and two gave two
workers for each pass. All six configurations gave the same tree SHA-256.

## Byte checks

The [fixture test](../../../tests/test_selfcal_hashes_637.py) compares every
file's bytes after serial and parallel hashing on one C5 snapshot. It
includes the MS after apply, three model FITS files, the Sd store and
delays, the image hash summary and the entire receipt. It also checks
out-of-order completion, a one-worker cap, a vanished file and propagation
of the first read failure in path order.

For each timed implementation run, replay the base's `Receipt.record` on
that run's snapshot after the timer. Use the same receipt inputs and the
three recorded counters (wall, CPU and peak RSS). Compare the resulting
JSON bytes with the actual receipt on disk, without deleting or rewriting
any field. Independently check every image digest against the base file
reader, and compare the SHA-256 of every file before and after replay.

Across independent runs the paths, start times, process IDs, resource
readings, MS mtimes and flag version names vary. Ten files differ even
between controls. These are the receipt, state, summary, two image reports,
two logs, write-back journal, flag version list and the flag backup's
`table.dat` (contains the timestamped name twice). Their bytes are only
compared for equality on the same snapshot. Compare the two schedules
across runs by matching the timestamped backup directory by role and
reporting all raw digest differences. No receipt fields are dropped.

All 20 replayed receipts matched byte for byte. All 215 file hashes per
run were unchanged by replay. Across independent runs 205 matched,
including all MS files, 40 FITS files, both masks, 80 store files and the
delay NPZ. For the 81 gain products the SHA-256 of the concatenated
relative POSIX names and hex digests in path order was
`61c1fd2bce56b86d4ffb6bdeb58d66ceac4a8114cc72076ee8d2247f0ddfbd62`
in both thread sets. See `outputs/637/compare{1,8}.log` for the raw
difference lists.

## Reproduction and local checks

Use the branch's release extension (Rust 1.100.1, CPython 3.13.16,
NumPy 2.5.5 on glacier). At the base save `python/snel/core_cli.py`,
`core_pipeline.py` and `core_tasks.py` in `outputs/637/base/`. The
benchmark selects those parent modules for A and the worktree for B.
The imager and extension are the same in both. From the repository root
run the following under the shared lock, four slots for setup and the
arm's thread count for each timing.

```text
python -m maturin develop --release --locked --offline --uv
python research/results/serial-637/bench.py outputs/637 make
python research/results/serial-637/bench.py outputs/637 r8_0A
python research/results/serial-637/bench.py outputs/637 r8_0B
```

Repeat in the table's order. Each arm uses a temporary tree under
`outputs/637/` and retains the manifest and times in `<arm>.json`.
For each set run `python research/results/serial-637/bench.py outputs/637 compare r8 6`
or the same with `r1 4`.
Console logs are `<arm>.log`. The initial setup failed because WriteBack
protects DATA (`make.log`). The fixture now injects spikes at creation as
in the madflags tests (`make2.log`). The first replay checker tried to
hash the gain directory as an image (`f8_0A.log`). The checker now selects
images by prefix and includes the entire gain directory in the tree and
manifest. The measurement restarted with pair r8_0.

The scoped native `python tools/check_all.py --quick --linux off` passed
in 117 s. The log `outputs/check/20261224T053045Z-quick.log` gives the
exact step and test selection. Ruff, formatting, diff checks, cargo fmt
and Clippy with warnings denied passed for the root, core and extension.
Thirteen test files gave 119 passed and 7 skipped. The three new tests
also passed separately (`outputs/637/direct.log`). The synthetic A1 output
gate matched all 335 reference items, including 108 Sp and 109 Sd items.
It checks canonical content. The byte checks above run separately.
The full suite, archive gain gate, WSL and CI were outside this run.
GitHub issue access was blocked, so the owner brief and the local #430
report supplied the task and threshold.

After the review fix, all four hashing tests passed in 2.34 s. The
scoped native quick check passed in 57 s under the four-slot lock
(`outputs/check/20261224T060812Z-quick.log`). Ruff, formatting, diff
checks, cargo fmt and Clippy with warnings denied passed. Eleven focused
test files gave 110 passed and 7 skipped. All 335 synthetic A1 hashes
matched. The timing pairs were not rerun.

## For the coordinator

Sections 9.2–9.3 of the [#430 R0s profile](../../cpu-attribution-430.md)
on nash put hashing at 27 s of a 1,505 s selfcal at 16 threads. Even
eliminating that cost would save only **1.8%** of command wall, below
the 3% kill threshold. Apply, the solve read and the solver-flag pass
are unchanged. This is the expected ceiling on R0s. The coordinator
still needs to measure it on nash and run the full suite and archive gates.
