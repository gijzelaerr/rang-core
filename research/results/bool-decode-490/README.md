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
