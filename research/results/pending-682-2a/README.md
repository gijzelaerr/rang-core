# Interrupted GeMClean model writes, #682 step 2a

Engineering, 26 December 2026. Base `30734110`, the step 1 reader branch.
Glacier, Windows. No archive MSs, oracles or shared Linux runs.

## Failure and scope

The writers flushed chunks into a published column. With no record in
MAIN of what was still being written, a later solve could consume both
the old tail and the flushed prefix. Round 5 had 224 new model rows and
2,656 old ones. A sidecar journal could be left behind on copy.

Both GeMClean commands and Python's `core_model.write_model_data` now use
the same Rust writer. Python keeps WriteBack's flag backup and journal.
The active writer alone merges preserved bytes. The plan covers the local
physical row selection and mapped channels in all hands. All members get
preflighted under their existing writer locks. One attempt ID links the
members. Each member has its own atomic begin and finish. The new column
schema flush retains the mark. Verification hashes each put buffer and
the same physical span from a new reader after sync. Coverage counts the
selected rows in order and checks the full initialization span. Only
regenerated cells count towards clearing earlier marks.

The v1 `operation` string holds the command, initialization mode and SHA-256
of the exact physical selection. That suffices for a user-initiated model
rerun and keeps the existing JSON schema. A matching initialization retry
zeros only its remaining defaults. An unrelated prediction cannot clear
those defaults. The writer checks the SHA-256 of the ordered identifiers
specified in [limits](../../../docs/limits.md). It does not authenticate
the FITS files or other inputs. Rerun with the same inputs. No new
recovery keyword, automatic recovery, lock changes, applies or selfcal.

## Reproduction

- Run the core crate's `gemclean::predict` tests. The parent pauses a child
  test executable at the actual calls and kills the process. Only the
  test executable has the barrier. The fixture has 60 rows, 5 channels,
  4 hands, scattered baselines, 32 rows per test chunk, channels [1,4),
  64², 20 arcsec, natural weights, two iterations and one thread. Exercise
  a new `ALT_SKY` and existing `MODEL_DATA` on both CLI paths. Compare all
  column bytes after rerun with an uninterrupted command. Check all four
  hands, unselected rows, out-of-range channels and DATA. Also kill between
  joint clears and during a retry, force a mismatch in a zeroed cross-hand
  and pin the Windows header with and without delete sharing.
- For the cross-language gate set `MODEL_TEST_BIN` to the executable
  reported by `cargo test --manifest-path core/Cargo.toml --lib --no-run`.
  Run `pytest tests/test_ms_pending.py`. This uses the same barrier on
  `test_g8_gemclean.tiny_ms` (seed 20261180), with row 0 made an
  autocorrelation. Check a fresh gaincal read while marked. The ordinary
  tests also exercise alternate scans and channel repairs, CLI and Python
  writes, bad second members and duplicate targets. Kill a joint attempt
  with different autocorrelation rows per member, once after both begins
  and once after the first clear. Compare both members to uninterrupted
  prediction and run gaincal on each pending member.

## Results on Windows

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

## Indicative cost on glacier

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
isolate them. A whole-column design keeping verification still pays
for readback. These small Windows timings do not predict archive costs.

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

## What a whole-column mark would lose

Both designs would block round 5's mixed MODEL_DATA and the same later
solve after a kill in prediction. Both need the mark before creation and
the final replacement after all flushes. A bit alone does not prove
coverage. A different field or a narrower channel rerun could clear the
bit while damaged rows remain. A safe simpler design records the original
plan identity and insists on a matching full rerun. It blocks even clean
fields, scans and channels until that succeeds. Joint prediction still
needs a common attempt and verification before the first clear.

At an apply kill either design can block all affected output, FLAG and
weight reads if every affected column was marked. Neither makes in-place
repetition safe. To rerun the whole step one still needs the original
flags and weights, a clean DATA restart and a way to reject replay after
a committed clear with lost acknowledgement. A bare bit plus rerun offers
no such protection. These apply paths are outside this branch.

Estimated added lines including tests, rounded, for the remaining work.
The smaller estimates assume whole-step replay with the same safeguards
for destructive inputs. The lock work remains independent of mask detail.

| Step | Cell coverage | Whole columns |
| --- | ---: | ---: |
| 2b, apply and fused copy | 900–1,300 | 600–900 |
| 3, recovery and receipts | 850–1,200 | 500–800 |
| 4, shared locks and cache invalidation | 900–1,300 | 900–1,300 |
| 5, remaining writers | 1,000–1,500 | 700–1,100 |
| Total | 3,650–5,300 | 2,700–4,100 |

The cell estimates for 3–5 follow the coordinator's addendum. The 2b
estimate allows for coupled-column kill tests. Dropping cell subtraction
mainly saves coverage tracking and combinations of independent repairs.
These estimates are planning judgments.

## For an issue

- #684 already tracks POSIX lock loss on extra descriptor closes.
- Empty scattered reads can still read an entire unmarked column for its
  shape. Both observations predate this change.

## For the coordinator

The process-kill gate survives on the tested Windows fixtures for both
GeMClean commands. Read guards depend on new opens and retained MAIN
keywords. No claim about power loss, concurrent readers with old handles,
external tools ignoring the mark, or changed prediction inputs. Step 2b
still owns the apply and selfcal paths. Please repeat the full check
with archives and Linux available at integration. Git could not create
this worktree's index.lock. The changes are uncommitted, including this
new file. No branch push.
