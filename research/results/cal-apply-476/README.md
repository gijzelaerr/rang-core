# cal-apply-476: compact term tables in `cal::apply::run`

Branch `cal-apply-476`, 2026-12-12, host glacier (16 threads). Issue #476
comes from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T02:08, item 1); credit for finding it is the audit's. An
engineering change that must not alter results: validated by bit-identity
(unit tests against the old path, the gain-hash and output-hash gates with
unchanged references), timed on a synthetic cut.

## Claims checked in the code

`run` (`core/src/cal/apply.rs`) built, per term, a table of
`pairs x nband` Recs (40 B each; `pairs` the (antenna, time) pairs of the
chunk, `nband` the window's channels) and called `fill` for every pair.

- **(1) Channel-invariant terms: true.** With one solution channel
  `resample_freq` has zero or one good channel, so every data channel gets
  that value or the flag: the Rec is the same on all channels. That holds
  for G, T (and B, Df, Xf if ever on one channel), not for K and KCROSS,
  whose phase is `2 pi tau (nu - nu_ref)` per channel.
- **(2) Single-slot antennas: true.** With one slot every time
  interpolation (`linear`, `nearest`, `linearvalid`, `nearestvalid`) returns
  that slot whatever the time; with no slot the Rec is flagged. The row was
  recomputed and stored once per timestamp.
- **(3) Channel-sliced chunks: true.** A chunk of `nchan` channels from
  `first_chan` (`rang.cal_apply.apply(channels=)`, the channel chunks of
  calibrate's prepare, `research/sliced-read.md`) filled all `nband`
  channels and read `first..first + nchan`.
- **(4) `resample_freq` binary search per channel: true, not changed here**
  (the brief's goal is item 1; items 2 and 3 came with the same table).
  After item 3 it runs over the chunk's channels only.
- **31.4 GB for one chunk: arithmetic right, and the shape is reachable.**
  The old table was `pairs x nband` whatever `nchan`: 64 antennas x 500
  dumps x 4,096 channels is 5.24 GB per term, 31.4 GB for six, also for a
  chunk that holds a few channels. `rang.cal_chunks.plan` cuts the
  per-channel solves (B, Xf, Df) into consecutive channels of one interval,
  all its dumps, and pre-applies the earlier tables on each
  (`apply(channels=)`), which is that shape; the 64 x 64 row below already
  builds 3.4 GB of tables for 64 dumps. How many dumps the pipeline's
  chunks carry was read from the code, not measured on a run.

## The change

`Table` (new, private): per term one row of Recs per (antenna, time) pair,
except one row for all times of an antenna with at most one slot; a row
holds the chunk's `nchan` channels, or one Rec for a channel-invariant term
(`nchan_sol == 1` and not K or KCROSS), read with a channel step of 0.
`fill` and `resample_freq` take the first channel and fill a slice; the
`same` test (solution channels equal to the data's) and the phase unwrap
still run over the whole band, so a channel's value does not depend on the
slice. The row loop is untouched apart from the lookup: the flag ORs and
the complex multiplies and divides run on the same values in the same
order. **Nothing forced a change of operation order, so bit-identity
holds.**

## Bit-identity

- The old `run` is kept as `run_full_band` under `#[cfg(test)]` (the body of
  origin/main 5ce1c21f, `fill` called for the whole band).
  `compact_tables_equal_full_band_tables_bit_for_bit` compares data bits and
  flags, old against new, at 1, 2 and 8 threads: four chains (G, T, K,
  KCROSS, B, Df, Xf; one solution channel, the data's channels with and
  without flags, 3 to 24 other channels), slot counts of 0, 1 and several
  per antenna in one term, an antenna in no row, baselines missing at some
  times, five channel windows (whole band, inside, both ends, one channel),
  four interpolation pairs, both directions: 960 comparisons with the new
  path and as many of the old path against itself across threads.
  `compact_table_sizes` checks the row and Rec counts.
- The test has teeth: treating K on one channel as invariant
  (`invariant = nchan_sol == 1`) fails both tests at the first case.
- `cargo test --release --lib cal::apply`: 21 passed.
- The bench (below) hashes the corrected data and flags: equal between
  main's extension and the branch's on all four shapes.
- `python tools/check_all.py --quick` on 24058544 inside
  `heavy_lock.py run --slots 4 --mem 8`, from PowerShell: PASS in 2,624 s
  (Linux leg 144 s): Rust 441 core tests, pytest 2,674 passed / 174 skipped
  / 1 xfailed, gain-hash gate PASS (10.7 s, read from the archive, not
  skipped), output-hash gate PASS (324 items, `win32-amd64`, reference
  079b840a). No reference changed.

## Timing (synthetic cut, shared lock, not a gate run)

`b476.py`: `rang._core.cal_apply` on 64 antennas (2,016 baselines), NT dumps
x NCH channels from channel FIRST of a 4,096-channel band,
`RAYON_NUM_THREADS=4`. Chain "full": K (one slot, one channel), B (one
slot, 4,096 channels, 2 % flagged), G (one slot per 8 dumps, one channel),
T (one slot per dump, one channel), Df (one slot, 4,096 channels); chain
"gt": G and T only. Main's extension (main checkout, `_core.pyd` built
2026-12-12 13:46; `apply.rs` last changed there 2026-12-10) against the
branch's (24058544, built 14:05), interleaved, 3 invocations x 3 runs per
arm (`run476.sh`, `t476.log`), under the shared heavy lock
(`--slots 4 --mem 8`) in the owner's daytime use of glacier, with other
jobs on the host. Medians of the three per-invocation medians; table bytes
computed from the shapes (40 B per Rec):

| chunk (NT x NCH @ FIRST), chain | main | branch | change | tables main | tables branch |
| --- | --- | --- | --- | --- | --- |
| 4 x 4,096 @ 0, full | 0.932 s | 0.874 s | -6 %, within the scatter | 210 MB | 31.5 MB |
| 64 x 64 @ 2,016, full | 2.268 s | 0.208 s | -91 % (10.9x) | 3,355 MB | 0.8 MB |
| 4 x 4,096 @ 0, gt | 0.379 s | 0.403 s | +6 %, within the scatter | 83.9 MB | 12.8 kB |
| 64 x 64 @ 2,016, gt | 0.538 s | 0.096 s | -82 % (5.6x) | 1,342 MB | 0.3 MB |

- **Whole-band chunks: null for time.** The row loop (2,016 baselines per
  dump against 64 table rows) dominates; the invocation medians of the two
  arms overlap (full: 0.855-0.944 against 0.852-0.906 s; gt: 0.368-0.415
  against 0.384-0.420 s). Only the table memory drops (6.7x on the full
  chain; K, B and Df keep one full-band row per antenna).
- **Channel-sliced chunks: 5.6x to 10.9x** on a 64-channel window of 64
  dumps, where main filled 4,096 channels to read 64. This is the shape of
  calibrate's channel-chunked pre-apply; the pipeline stages themselves
  (dev fixtures, `tools/dev_bench.py`) were **not** timed here.
- Exclusive timings (after 21:00) **not taken**: pending.

## Not done

- Item 4 of the issue (a two-pointer cursor in `resample_freq`): after item
  3 the searches are per channel of the chunk, not of the band; left open.
- No dev-fixture or full-size timing; none is needed to merge
  (engineering change, byte-identical).

## For the coordinator

- Ready to merge on the quick check and CI; the full local check (oracles)
  was not run by this session.
- The branch was cut from origin/main 5ce1c21f; main moved during the work,
  so origin/main c1587f85 is merged in (no force-push; `CHANGELOG.md` and
  `research/tool-timings.md` kept both sides, nothing else conflicted and
  main did not touch `apply.rs`). The quick check ran on 24058544, before
  that merge; CI ran on the merged branch.
- #476: items 1 to 3 done, item 4 open (no new issue filed, no comment
  posted). The pipeline's own gain (calibrate prepare, `tools/dev_bench.py`)
  is not measured.
- Exclusive timing after 21:00 is pending, from this directory with both
  extensions in place: `python tools/heavy_lock.py run -- bash run476.sh
  4 4096 0 gt` first (the one to settle: the whole-band row loop now builds
  a small `Vec` per row and indexes through it, and this shape read 0.379
  against 0.403 s, within the shared host's scatter), then `4 4096 0 full`,
  `64 64 2016 full` and `64 64 2016 gt`.
