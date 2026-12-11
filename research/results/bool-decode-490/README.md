# bool-decode-490 (#490): is the Bool (FLAG) tile decode still worth speeding up?

2026-12-11. Engineering question, no science claim. Cut timings on nash
(shared), not release timings.

## Why ask first

#490 was filed from #467 (`research/results/flagversion-save/`), whose
arms ran on main 564b4ba8. That base does not contain #461 (61c33739,
`research/results/reader-reuse-2/`), which already replaced the bit-by-bit
decode: on current main (2256c68b) both tiled paths, `read_ascending`
(through `unpack_pieces`) and `read_cached` (through `copy_pixels`),
call `unpack_bits`, which takes eight values at a time from a 256-entry
table of `u64`s between a bit-wise head and tail. The 4.4 s per FLAG read
in #490 is therefore a pre-#461 figure. The flag-version tables are
TiledShapeStMan (`python/rang/formats/flagversions.py`), so the save's
read-back takes the same path. `bits_into` (byte-wise expansion into a
temporary) is left only for StandardStMan and indirect (StManAipsIO)
Bool columns: FLAG_ROW and similar small columns.

## Decision rule (written before the measurement)

A faster decode is written only if both hold; otherwise this note is a
null result:

1. On a dev-cal copy, with main's build (2256c68b) and a probe build in
   which `unpack_bits` writes the output with a constant fill instead of
   decoding (every output byte still written, so page faults and the read
   stay), the probe's FLAG read wall is at least 10 % below main's, in
   the median of 3 interleaved rounds (warm page cache), for the range
   pattern or the flag-version save's reads.
2. In a release-mode micro-benchmark on one host, `unpack_bits` on an
   in-cache buffer takes at least 2x the time of a plain fill of the same
   output (otherwise no table or bit trick can save more than the fill
   costs anyway).

The probe build is not committed; its diff is in this directory.

## Outcome: null (rule 1 fails), no code change

On dev-cal the whole decode is about **0.06 s of a 1.77 s FLAG read**
(3 %); the flag-version save does not move outside its noise. A decode
that cost nothing would save at most that, so no new decode was written.
Rule 2 holds (in cache the table decode is 5.1-5.6x a fill at the build's
x86-64-v3), which only says the decode loop could be faster in isolation,
not that it matters in a read.

### Measurement (nash, Xeon E5-2695 v4, shared, nice 19 / ionice -c3)

Arms: `main` 2256c68b and `fill` (2256c68b plus `probe-fill.diff`), each
a detached checkout and venv in the run root (`build.sh`, `chain.sh`;
maturin release build, the repo's `.cargo` target x86-64-v3). The MS was
a symlink tree of `dev-fixtures/dev-cal` (558,558 rows, 1,024 channels,
4 correlations; FLAG 2,287,853,568 bytes out per full read). `drive.sh`
ran M F M F M F, each job its own shared `heavy_lock.py run --slots 8
--mem 24` hold, `RAYON_NUM_THREADS=8`, host load 5-14. Receipts in
`runs/` (`micro-*.json`, `sb-*.json`, `notes`, logs).

`flag_micro.py`: FLAG in 8,000-row ranges (`flag_range`) and by
`read_rows` for 8 baseline blocks (`flag_rows`), 3 warm runs per round
(read calls only; wall / user / sys s, medians over 9 runs; per-round
medians in brackets):

| pattern | main | fill (no decode) | change |
| --- | --- | --- | --- |
| `flag_range` | 1.766 (1.766, 1.752, 1.780) / 0.555 / 1.214 | 1.708 (1.705, 1.708, 1.719) / 0.494 / 1.211 | -3.3 % |
| `flag_rows` | 2.052 (2.047, 2.056, 2.058) / 0.629 / 1.430 | 1.995 (1.995, 2.010, 1.985) / 0.579 / 1.429 | -2.8 % |

Every main run gave the same SHA-256 per pattern (`88f9b47a...`,
`2f948437...`); the fill arm's bytes are all zero, as intended. The read
is two thirds system time (page-cache copy and first-touch faults of the
2.29 GB output), which no decode touches.

`savebench.py` (`research/results/flagversion-save/`, dev-cal, 8 chunks of
69,888 rows, 3 saves per round): wall median 5.16 s main (4.89-6.06, one
22.2 s outlier in round 1 from the host) against 5.06 s fill (4.89-5.18);
`getcol` (MS read plus read-back, summed over threads) 3.68 against
3.63 s. Within noise. #490's 4.4 s per FLAG read and #467's "about 9 s of
FLAG reads" were measured on 564b4ba8, before #461.

`decode_bench.rs` (`rustc -C opt-level=3`, with and without
`-C target-cpu=x86-64-v3`; `unpack_bits` copied verbatim, a fill, and a
table-free multiply-and-mask variant `mul`, outputs checked equal; 3
runs, `decode_bench*.log`), best of N, GB/s of output (range over the 3 runs where they differ):

| build | buffer | table | mul | fill |
| --- | --- | --- | --- | --- |
| default x86-64 | 4 KiB bits (cache) | 13.3 | 7.7 | 40 |
| default x86-64 | 36 MiB bits (302 MB out) | 7.4 | 7.1 | 5.8 |
| x86-64-v3 (as built) | cache | 7.2 | 14.5-14.6 | 37-40 |
| x86-64-v3 (as built) | 302 MB out | 3.6-4.4 | 5.3-5.4 | 5.2 |

At the build's target the table loop is 1.2-1.5x slower than `mul` on a
large buffer and `mul` equals the fill; on dev-cal's 2.29 GB per full
read that difference is the 0.06 s above. Not worth a change on its own;
`mul` is the variant to take if this path is touched again.

## Left for later

- `bits_into` (StandardStMan and indirect Bool columns: FLAG_ROW and the
  like) still expands into a temporary per call; those columns are one
  value per row and were not timed here.
- The FLAG read's remaining cost is system time on the output pages
  (#460's buffer reuse territory), not decode.

## For the coordinator

- #490 is answered by #461: close it with this note. No code change; the
  branch holds this directory and a tool-timings row only.
- No dev_bench arms and no quick check were run (no code changed); CI on
  the push only.
- Run root on nash removed after copying the receipts.
