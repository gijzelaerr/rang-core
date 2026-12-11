# gemclean-floor-489 (issue #489): the in-memory read's floor workers read ranges of one chunk

Engineering change (AGENTS.md, Claims): byte-identity and memory on the
test's case and a cut. Branch `gemclean-floor-489` from main `9388aac8`.
Host nash, shared 8 slots (`heavy_lock.py run --slots 8 --mem 16`), nice 19,
ionice -c3; Windows on glacier under the lock (4 slots). Scripts:
`nash/run.sh`, `nash/memrep.sh`; logs in `nash/` and `windows/`.

## 1. Does #489 still apply after #465?

Yes. #465 rewrote `-reorder`'s sink path (`read_pols_sink`), which already
formed ranges of one chunk (#447). The in-memory read (`read_ms`, every
`-no-reorder` run and the pipeline's Stokes I imaging) still formed
`read_workers` whole chunks at once: #453's floor of four (clamped to the
pool) whenever the output rule allows only one. Main's numbers below, with
`READ_FLOOR_WORKERS = 1` as the target (throwaway arm `floor1`), show the
gap is 88 MB on the memory test, not the 47 MB the issue quoted (that was
against #439's 307 MB, before #464's copy-free read).

## 2. Change

`core/src/gemclean/input.rs`: `read_ms` keeps `read_workers` (so the read's
parallelism is unchanged) and adds `read_ranges`: when the floor, not the
output's rule, sets the workers, each chunk is split into ranges of
`step × in_flight / workers` rows (at least `REORDER_RANGE_ROWS`, 256), where
`in_flight` is the chunks the output's rule allows (at least 1). The masks
are counted per chunk as before and split with the ranges; each range's place
in the output is fixed by the counts, so every value is the serial loop's.
When the output's rule sets the workers (D, dev-img-3k) nothing changes. The
source path (the GIL) stays at one worker on whole chunks.

On the memory test's case (`-j 2`, 33,120 rows): two workers on ranges of
10,000 rows instead of chunks of 20,000 and 13,120. On dev-smoke field 3
(`-j 8`, 148,428 of 298,809 rows, 164 MB chunks): four workers on ranges of
5,000 rows instead of four chunks of 20,000.

New unit tests: `ranges_of_a_chunk_equal_one_chunk` (ranges of 1-7 rows,
chunks of 6 and 1,000, 1/2/4 threads, ranges with no selected row, a short
last range; bit-equal to one chunk) and
`read_ranges_split_the_chunks_only_for_the_floor`.

## 3. Memory test (`cargo test --release --test gemclean_memory -- --nocapture --test-threads 1`)

Peak heap of `reorder_keeps_the_bytes_and_lowers_the_peak_heap`, bytes, 3
interleaved runs per arm (`nash/run.log`, `nash/mem-*.log`; 5 of 5 tests pass
on every nash run):

| Arm | Host | without `-reorder` | with `-reorder` |
| --- | --- | ---: | ---: |
| main `9388aac8` | nash | 353,966,866 (3 of 3) | 53,887,831-53,888,087 |
| main, floor 1 (throwaway) | nash | 266,177,756 (3 of 3) | 53,861,477-53,888,121 |
| **#489** | nash | **266,207,712** (3 of 3) | 53,861,477-53,884,409 |
| **#489** | Windows | **270,400,942** (4 of 4) | 57,674,415-58,139,311 |

- Without `-reorder`: -87.8 MB on nash, within 30 kB of the floor-1 target,
  and the same in all three runs (main's value too: the two-value overlap of
  #495 shows only with `-reorder` here, 53.86-53.89 MB, a 27 kB spread).
- With `-reorder`: unchanged (that path is not touched).
- Run wall 57-72 s once built (the first run per arm includes the build).

**Post hoc bound change (Windows only).** Windows without `-reorder` now
peaks at 270,400,942, under the old Windows `REORDER_BOUND_BYTES` of
279,000,000, so `the case no longer separates` failed (3 of 3,
`windows/mem-branch-{1,2,3}.log`). The Windows bound is now 70,000,000,
1.2 × the Windows peak with `-reorder` (58,139,311), the rule #439 used for
Linux; dated in the test's comment. With it the test passes
(`windows/mem-branch-bound.log`). The Linux bound (227,000,000) is unchanged:
266 MB without `-reorder` still exceeds it, 54 MB with stays under. CI runs
`cargo test` on Linux only.

## 4. dev-smoke field 3: byte-identity, read and wall

#464's settings (`nash/run.sh`): dev-smoke's MS (a copy), field 3, DATA, 256
channels, 1536² at 6", 2 joined channels, briggs -0.3, `-niter 2000
-auto-threshold 3`, `-j 8`; main's `gemclean` (`9388aac8`) against #489's,
cargo-built, interleaved, two runs each. Cut timings, shared host.

| Run | read (s) | GeMClean wall (s) | peak RSS (kB) | FITS vs main-1 |
| --- | ---: | ---: | ---: | --- |
| Stokes I, `-no-reorder`, main-1 | 0.70 | 28.7 | 1,777,228 | reference (15 files) |
| Stokes I, #489-1 | 0.71 | 29.0 | 1,778,304 | equal |
| Stokes I, main-2 | 0.67 | 29.2 | 1,774,124 | equal |
| Stokes I, #489-2 | 0.73 | 29.0 | 1,779,628 | equal |
| IQUV joined, `-reorder`, main-1 | 4.99 | 95.9 | 1,430,920 | reference (51 files) |
| IQUV, #489-1 | 4.39 | 94.5 | 1,420,616 | equal |
| IQUV, main-2 | 4.55 | 95.1 | 1,423,152 | equal |
| IQUV, #489-2 | 4.45 | 95.1 | 1,420,016 | equal |

Stokes I with `-memory-report` (`nash/memrep.sh`, `nash/memrep.log`, two
interleaved runs each):

| Arm | read phase peak heap (bytes) | run peak heap (bytes), phase | read (s) |
| --- | ---: | --- | ---: |
| main | 1,530,243,373 (2 of 2) | 1,792,746,406-1,795,067,662, channel 1 psf and beam | 0.70-0.73 |
| #489 | **728,231,190** (2 of 2) | 1,795,022,502-1,795,443,366, channel 1 psf and beam | 0.71 |

- Every FITS file of every run equals main-1's (`nash/img/*/fits.sha256`).
- The in-memory read keeps its speed (0.67-0.73 s both arms, within the
  shared host's noise) and its peak heap falls from 1.53 to 0.73 GB (-802 MB):
  three of the four 164 MB chunks in flight are gone.
- The run's peak RSS does not move (1.77-1.78 GB): on dev-smoke the PSF and
  beam phase, 1.79 GB of heap, sets it, not the read. The `-reorder` path is
  not changed; its read differences are noise.

## 5. Checks

- `cargo test` (core lib `gemclean::input`) on Windows: pass.
- `python tools/check_all.py --quick` on glacier (Windows plus the Linux
  leg; it includes the gain-hash and output-hash gates): first run FAIL on
  one pytest, `tests/test_applycal_groups.py::test_one_pass_equals_one_call_per_group[2-False-True]`
  (applycal, not touched by this change); that file passed 5 of 5 on a rerun.
  Gain-hash gate PASS, output-hash gate PASS (win32-amd64, reference
  `079b840a`), core tests 428 passed. Second full run (same Rust, before the
  notes were written): **overall PASS**, pytest 2,537 passed, gain-hash and
  output-hash gates PASS, Linux leg PASS (PASS in 392 s (lock wait excluded, Linux leg 29 s)).
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 6. For the coordinator

- Ready to merge on byte-identity: FITS equal on 15 + 51 files x 2 runs,
  memory test target reached, read speed kept.
- Behaviour change in a test bound only: Windows `REORDER_BOUND_BYTES`
  279 -> 70 MB (post hoc, section 3).
- dev-smoke's peak is now the PSF and beam phase (1.79 GB of heap), not the
  read; a further cut there is a separate issue.
- `test_applycal_groups.py::test_one_pass_equals_one_call_per_group[2-False-True]`
  failed once in the quick check and passed on rerun: possibly flaky; wants
  an issue if it recurs.
