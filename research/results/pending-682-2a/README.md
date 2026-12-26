# Interrupted GeMClean model writes, #682 step 2a

Engineering, 26 December 2026. Whole-column revision of `2f4d0f35` on
step 1 (`30734110`). Synthetic fixtures only, glacier, Windows. The
earlier implementation and measurements are recorded below for comparison.

## Failure and scope

GeMClean flushed chunks directly into a published column. A later solve
could consume the old tail and the flushed prefix after a kill. Round 5
had 224 new model rows and 2,656 old ones. Copying the MS could leave a
sidecar journal behind.

Both GeMClean commands and Python's `core_model.write_model_data` use
one Rust writer. Python keeps WriteBack's flag backup and journal.
Under the existing locks, preflight every member, publish one attempt ID
to all, then write, flush and sync all members before the first clear.
Each publication replaces `table.dat` atomically. New columns are marked
before creation. An interrupted initialization starts again from zeros.
For an existing column only the writer may merge preserved bytes.
A complete retry replaces the attempt for that column and leaves other
attempts in place. See [the format and limits](../../../docs/limits.md).

The whole-column rule removes partial repair, cell masks and coarsening.
A 64 KiB sanity limit covers the JSON, including the command. No output
digest, data verification pass or header readback remains. The required
row digest catches changed row identifiers. The existing selection hash
now covers the row count of the selection and its physical row and channel
indices. It catches a narrower retry under unchanged argv and identifiers.
After killing the first flush with `-minuvw-m 1`, zeroing UVW for row 2
excludes an already written row. The writer refused without changing any
MS file. Restoring UVW allowed the retry. Neither hash checks model inputs.

A second retry failure reproduced in scratch `implicit.py`. Imaging
without `-data-column` into an absent `CORRECTED_DATA` originally read DATA.
After a kill the default either refused the planned column or selected
the new output as the input. Both retries exited 2. A matching interrupted
command now retains DATA. Both cuts passed a whole-column comparison.

## Reproduction

Use the main checkout's `tools/heavy_lock.py`, shared with four slots and
8 GB for checks, exclusive for timings. Scratch is
`D:\rang\tmp\codex-682s2a` including TEMP and TMP. Build targets are
the worktree's existing links to `D:\rang\build\682-2a`.

- Run the core crate's `gemclean::predict` tests. A parent kills the
  test executable at barriers around the real calls. The 60-row fixture
  uses 5 channels, 4 hands, scattered baselines, 32 rows per test chunk,
  channels [1,4), 64², 20 arcsec, natural weights, two iterations and one
  thread. Compare every model byte with an uninterrupted run. Exercise
  a new `ALT_SKY` and existing `MODEL_DATA` on both CLI paths. Check the
  unselected rows and channels, all hands, DATA, joint begins and split
  clears, a second kill on retry and Windows sharing with and without
  delete permission. The release CLI contains no pause hook.
- Set `MODEL_TEST_BIN` to the unit executable from
  `cargo test --manifest-path core/Cargo.toml --lib --no-run` and run
  `pytest tests/test_ms_pending.py`. Use `test_g8_gemclean.tiny_ms`
  (seed 20261180), with row 0 made an autocorrelation. Check a fresh
  gaincal read, disjoint DATA and exact rerun bytes after each kill.
  Joint members skip different autocorrelations. The suite also covers
  planned columns, malformed records, cache hits, scattered, sliced and
  cell reads, Python retries, duplicate targets and a bad second member.

## Whole-column checks

Windows, 26 December 2026. Logs under scratch unless noted. Use the repo
venv to launch `tools/check_all.py --quick --linux off` with
`UV_OFFLINE=1`. It uses the worktree's venv for the checks. An initial
PyPI refresh failed with error 10051 (`slim-quick.log`). The approval
request for network access failed. The cached packages sufficed.

- `slim-rust-final.log` ran 14 focused Rust tests in 27.85 s. The 68 kills
  in the main matrix include before and after both atomic renames, the
  first and last put and flush, creation and schema publication, and data
  sync. The earlier eight verification cuts disappeared with the reread.
  Joint kills, interrupted retries, changed UVW, implicit DATA and pinned
  headers also passed. The command for the focused group was
  `cargo +1.100.1 test --manifest-path core/Cargo.toml --offline --locked --lib -- gemclean::predict::tests gemclean::input::tests::pending_reads_include_c_abi_and_joint_defaults`.
- Worktree `outputs/check/20261226T123714Z-quick.log` passed Rust core
  and extension formatting, Ruff and Ruff format, diff check, release
  extension build and extension Clippy in 375 s. Ruff first flagged a
  nested context manager in the cache test, now combined.
- `slim-pending.log` passed all 38 tests in 27.59 s with the release unit
  binary `core/target/release/build/snelkat-core/ac4bc9de9e605c2b/out/snelkat_core-ac4bc9de9e605c2b.exe`.
  This includes 60 single-MS gaincal kills and two joint kills. Each
  blocked all reads tested on the marked column. Single-MS cases checked
  DATA bytes both before and after rerun. All reruns matched the
  uninterrupted model bytes and cleared the mark.
- `slim-target.log` passed 305 tests with 6 skips in 133.73 s using
  `--timeout=120`, the debug barrier binary
  `core/target/debug/build/snelkat-core/5aa954b794d07a95/out/snelkat_core-5aa954b794d07a95.exe`
  and the same release extension. The 19 files are the 11 from
  `repeatpy.log` below plus test_field_cache, test_hidden_read_errors_671,
  test_sliced_read, test_spectrum_columns_592, test_lightcurve_read_565,
  test_e5_table_writer_rest, test_e6_table_writer_final and
  test_mswriter_short_reads.
- `slim-basecheck.py` and `slim-basecheck.log` repeat the earlier six
  comparisons below with a debug child kill and a slim release rerun.
  All eight columns matched the uninterrupted step 1 binary byte for byte
  (1,720,320 bytes). Scratch directories in order were `cmpd1sz6x9p`,
  `cmp6m7tu39o`, `cmpmk9uvpw7`, `cmpfmt7ekib`, `cmp_loiyzog` and
  `cmpm9zzrrx5`. The script removes temporary copies.
- The Windows quick check (`outputs/check/20261226T123112Z-quick.log`
  and matching JSON) failed overall after 1,789 s. Rust tests passed
  (23 root, 568 core, 1 and 6 ignored respectively), as did all three
  Clippy and formatting checks. The Windows output gate matched all 335
  items against `079b840a` in 27.2 s. Gain archives were unavailable.
  Full pytest stopped advancing near 50%. After 120 s with all four
  workers idle I stopped only that pytest tree (398.30 s total).
  `slim-progress.log` records the wait. One worker had launched the
  real-stdio test server. A five-second isolated asyncio probe again
  timed out in socketpair accept (`slim-asyncio.log`). The cause of
  each worker's stall is unknown. No Linux leg or GPU gate.

## Whole-column timings on glacier

Indicative, Windows, exclusive, 16 threads. Same fixture and command as
the earlier measurement below, same step 1 `base.exe`, rustc 1.99.1
release builds for both binaries. One base-first warm-up pair followed
by five alternating pairs, slim first in pair one. Run `slim-cost.py`
under the exclusive lock. See `slim-cost.log` in scratch. The slim binary
SHA-256 was `bdb6f9d91123a346c2129239954bdda09d05e2f5a92a399474873449acdb0ddc`.
Temporary fixture directories were `fixturen8z5anmq` and `largerfxqaao25`.
All 24 model columns including warm-ups matched the first base output
for their size, with the same byte counts and hashes as below.

Milliseconds, medians [min, max]. Paired differences and publication
sums are computed before taking medians.

| Measurement | 840 × 8 × 4 | 65,536 × 64 × 4 |
| --- | ---: | ---: |
| Base wall | 44.58 [43.67, 64.54] | 202.68 [193.00, 221.34] |
| Slim wall | 59.31 [54.27, 83.88] | 291.22 [288.44, 344.99] |
| Paired wall increase | 13.44 [10.60, 39.30] | 94.59 [69.89, 142.31] |
| Begin publication | 7.85 [6.96, 31.17] | 8.56 [6.18, 42.76] |
| Finish publication | 8.36 [7.40, 8.56] | 8.45 [7.74, 8.95] |
| Both publications | 15.35 [15.24, 39.73] | 16.74 [13.92, 51.71] |
| Paired increase less both publications | −1.91 [−5.54, −0.31] | 75.88 [53.50, 90.60] |
| Prepare mark | 0.91 [0.65, 0.95] | 45.63 [43.09, 46.03] |
| Final manager sync | 4.60 [3.17, 5.42] | 34.50 [33.01, 37.37] |

Ratios of median walls are 1.33× and 1.44×. Preparation includes reading
and hashing row identifiers, hashing the selection and encoding the mark.
Publication includes assembling, syncing and replacing the header.
The slim writer replaces the normal close publication. Subtracting the
four timed sections from paired differences leaves medians of −7.33 and
−3.09 ms, including differences in close cost and timing noise. No
isolated speed claim for that residual. These data do not establish
archive or Linux performance.

## Earlier checks at `2f4d0f35`

`python tools/check_all.py --quick --linux off` used the repo venv to
launch, then the worktree venv as selected by the script. Shared runs
booked four slots and 8 GB through the main checkout's heavy_lock.py.
Logs in worktree `outputs/check/` and `D:\rang\tmp\codex-682s2a`.

- `20261226T113631Z-quick.log` ran 23 root tests (1 ignored) and 570
  core tests (6 ignored) successfully. The focused debug test group
  passed 12/12 in 33.38 s (`rust.log`). All 76 CLI boundary kills
  passed, plus the joint kills, interrupted initialization retry,
  corrupted cross-hand check and Windows sharing tests. Handles denying
  delete sharing produced error 5. The writer left the old model at
  begin or the pending marker at finish. Delete sharing allowed both.
- `20261226T115307Z-quick.log` passed the updated extension build and
  Clippy. `20261226T115944Z-quick.log` passed all three fmt checks,
  Ruff and Ruff format, diff check, core Clippy and the Windows output
  gate (335 items against 079b840a, 39.7 s). Earlier Clippy flagged
  fixed-size chunks in the row hash. Switched to as_chunks_mut.
- `repeatpy.log` ran test_ms_pending, test_g6_model,
  test_gemclean_multims_135, test_line_transfer, test_p9_selfcal_model,
  test_g8_gemclean, test_gemclean_report_determinism,
  test_gemclean_start_model, test_gemclean_memlimit, test_w1_writeback
  and test_selfcal_empty_model with the release unit test binary
  `core/target/release/build/snelkat-core/ac4bc9de9e605c2b/out/snelkat_core-ac4bc9de9e605c2b.exe`.
  124 passed and one POSIX-only test skipped in 92.39 s. This includes
  68 interrupted predictions with calibration reads plus two joint kills
  on different row selections. Changing a row identifier blocked Python
  before add. Restoring it permitted a new custom column and preserved
  the unrelated mark.
- First Python run (`targetpy.log`) had 13 failures. The native writer
  recomputed the block size after Python had checked a different one,
  changing gridder plans in twelve existing equality tests. Pass the
  checked size through the binding. The new CLI test assumed Python's
  1e−6 accuracy while using the CLI's 1e−4 default. Set the same argument
  on both paths. A second run (`finalpy.log`) passed those checks and
  found one test fixture comparing a tuple to a decoded JSON array.
  Use a list in the fixture. No numerical tolerance changed.

The overall Windows quick check failed after 2,076 s. The full pytest
run stalled near 50%. All four workers ceased advancing, one in
`test_a_reference_over_a_real_stdio_server`. I stopped this pytest
process tree. An isolated `asyncio.run(asyncio.sleep(0))` with a five
second traceback timer also stalled at socketpair accept in this sandbox
(`asyncio.log`). The exact cause of each stall is unknown. An approval
request for an unsandboxed rerun failed. The gain gate reported missing
archive inputs before solving. The subsequent output gate passed in
45.8 s. No Linux leg or GPU gate.

An additional comparison (`basecheck.py`, `basecheck.log` in scratch)
used the test binary to kill the writer after its first chunk flush or
between joint clears. Rerun with the branch release binary and compare
the entire column with the base release binary on the same initial MS.
Both commands passed on existing MODEL_DATA (initially 5+7i), fresh
ALT_SKY and two existing MSs. Eight columns, 1,720,320 bytes, all equal.
Use tiny_ms, channels [1,5), one thread, 64², 4 arcsec, natural weights
and two iterations for imaging. For prediction put 1.5 at [32,32] and
0.25 at [35,30]. Scratch directories in that order for prediction then
imaging were `cmp8et8v65y`, `cmp2nsodh38`, `cmpngbv6qqo`, `cmpujb5fya5`,
`cmpcdpu88uw` and `cmp803rm95l`. Temporary MS copies removed after each
comparison. These checks ran shared and are excluded from timings.

## Earlier timings at `2f4d0f35`

Windows, exclusive host lock, 16 threads, release builds with the same
rustc 1.99.1. Scratch under `D:\rang\tmp\codex-682s2a` holds
`base.exe`, `branch.exe`, `cost.py` and `cost.log`. Run the command
`gemclean -predict -name sky -j 16 target.ms` on a new copy of each seed
MS with an existing zero MODEL_DATA. The 128² FITS plane has 4 arcsec
pixels, centre (0, −1) radians, values 1.5 at [64,64] and 0.25 at
[67,59], zero elsewhere. The small MS is the tiny_ms fixture above
without the autocorrelation edit. The larger one is w1.make_ms with
65,536 rows, 64 channels, 4 hands, 8 antennas, tiled FLAG, seed 682,
and a CAL field at the same centre.

One warm-up pair then five alternating pairs, branch first in pair one.
Wall includes process startup and report output, excludes copying, fixture
preparation and external byte checks. Publication timers cover header
assembly from prepared JSON, syncs, replacement and reread. Verification
includes hashing the put buffers and opening and hashing an independent
readback. Row identity, mask planning and manager sync are in total wall.
Measure both publications together per run before taking the median.

Milliseconds per prediction, median [min, max].

| MS | Base wall | Step 2a wall | Begin | Finish | Both | Verify |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 840 × 8 × 4 | 50.78 [48.47, 53.36] | 65.90 [60.98, 70.77] | 6.06 [4.56, 8.62] | 8.18 [8.01, 8.40] | 14.07 [12.96, 16.71] | 4.26 [3.57, 4.44] |
| 65,536 × 64 × 4 | 200.76 [193.64, 233.71] | 461.13 [428.14, 515.94] | 7.81 [6.61, 8.11] | 4.79 [3.98, 10.45] | 12.78 [11.17, 18.56] | 149.50 [146.60, 158.30] |

The ratios of median wall times are 1.30× and 2.30×. On the larger MS
verification is the largest separately timed new cost. The remainder
also includes changes to sync and planning. This comparison cannot
isolate them. These small Windows timings do not predict archive costs.

All 24 runs compared every byte to the first base result, including
warm-ups. The header was 7,478 bytes initially and after base prediction,
7,506 after step 2a. The temporary MSs were under `fixturei9t_197r` and
`larger7zlmex95` in scratch. SHA-256 receipts follow.

| Object | SHA-256 |
| --- | --- |
| Base executable | `1e4d5be7534a626f849d0f89c0f427c7fbf3dff050a64cc9acfa974f8aa0c9ba` |
| Step 2a executable | `b11e8b63dc2882fa1bd4403b49a37acc0dad907fe5f70bb5403e6c4a90951357` |
| Fixture 215,040 bytes | `b4fadba8ebafde595babb11eaa8e6e362b2b63583294a0f5216368ec0e7bb7d6` |
| Larger 134,217,728 bytes | `7b808556f618c737914d7b586a675491fe87bed9b3309279b217255553335982` |

## Combined step 1 and 2a diff

Git shortstat, including checks, docs and lockfiles. From `fc0e33ea`
the original `2f4d0f35` diff was +4,236/−3,584. The slim diff is
+3,572/−3,573. This includes unrelated main changes since the common
ancestor `9a7c0288`. From that ancestor the branch alone went from
+3,843/−374 to +3,178/−362. No rebase or merge.

## Remaining work

Estimated added lines including tests and documentation. These are
planning estimates for whole-column replay, excluding lock changes.

| Step | Lines | Main work |
| --- | ---: | --- |
| 2b | 550–800 | Share the begin and finish path with WriteBack. Group apply outputs, FLAG, FLAG_ROW and weights. Protect selfcal's fused source copy. Test kills between coupled writes and restart from clean inputs. |
| 3 | 50–120 | Extend the rerun messages and test the command text and documentation. Assumes no separate recovery CLI or manual clear. |
| 5 | 600–950 | Wrap remaining writers, including flag and weight operations, line products and restores. Test coupled columns and writer-specific restart inputs. |
| Total | 1,200–1,870 | Excludes step 4. |

A mark cannot reconstruct overwritten input. Reapplying from mutated flags
or weights can apply the correction twice. Step 2b needs clean originals
and a replay rule for a lost acknowledgement. A partial fused copy cannot
serve as a complete source. Those requirements drive the estimate.

## For an issue

- #684 tracks POSIX lock loss on extra descriptor closes.
- An empty scattered read can still fetch an entire unmarked column for
  its shape. Both findings predate this change.

## Integration with #669, 26 December 2026

Local working tree from `d5245522` and `f0d0b3ca`, base `30734110`.
The two branches planned model writes separately. Checking just the first
cell missed refusals on later rows, and opening a writer for puts could
create a missing IncrementalStMan array file before another MS refused.
Open for checking, keep the locks, and check every planned put and bucket
before marking any MS. Preflight and execution now share the same steps,
including zero-filled gaps when restarting a new column. The joint retry
test kills after the second schema flush, makes its tile read-only and
checks every file of both MSs before and after refusal. The second MS has
no selected rows but still needs initialization. Restoring write access
allows the retry to finish.

On glacier, Windows, shared four slots and 8 GB, rustc 1.100.1, scratch
as above. `merge-rust-final.log` covers 52 passing debug tests in 26.53 s
including the 68-cut matrix and both damaged-manager tests. The initial
15-test pass took 25.22 s before the sync change. `merge-pytest.log`
records 128 passes in 123.81 s, no skips, with the debug `MODEL_TEST_BIN`
above and rebuilt release extension. Run pytest with `--timeout=120` on
`test_ms_pending`, `test_gemclean_multims_135`, `test_ism_full_bucket_676`,
`test_gemclean_progress`, `test_g6_model` and `test_line_transfer`.
Selected quick steps in `outputs/check/20261226T131149Z-quick.log` passed
in 304 s, including all three fmt and Clippy checks, Ruff, release
extension build and 335 Windows output hashes against `079b840a` (26.6 s).
Ruff and Ruff format passed again after formatting the new retry test.

## For the coordinator

The process-kill gate survives on these Windows fixtures. Reruns used
unchanged inputs. The guarantee covers new snelkat opens with the MAIN
keyword intact. It does not extend to old readers, external tools, power
loss or storage corruption. Repeat full pytest outside this sandbox and
the gain gate with archives at integration. No push or merge.
