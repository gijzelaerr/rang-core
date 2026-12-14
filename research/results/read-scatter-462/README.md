# read-scatter-462: direct piece reads off Unix

Branch `scatter-462` from main caa8ee3a, 2026-12-14. Issue #462, the
follow-up to #439 (`research/results/reader-reuse/README.md`). An
engineering change that must not alter results: byte-identity, timing on
glacier, no claim.

Status: **code and tests done; not timed. Off by default until glacier's
timing says otherwise.**

## Change

`core/src/ms.rs` `read_pieces` serves the tiled reader's ascending-row reads
(`read_ascending`). On Unix it scatters the span of a tile straight into
the output with one vectored read (#439). Off Unix it reads the span into a
reused scratch buffer and copies each piece out, so Windows keeps one copy
of every byte read. With `RANG_READ_SCATTER=1` (read once per process,
registered in `core.ENVIRONMENT`) off Unix, `read_pieces_direct` instead
merges the pieces that are adjacent both in the file and in the output into
runs and reads each run with one positioned read (`FileExt::seek_read`,
ReadFile with an offset) straight into its place: no scratch, no copy, and
the gaps between pieces are not read. Unix ignores the variable.

Not done: ReadFileScatter needs a handle opened with
`FILE_FLAG_NO_BUFFERING | FILE_FLAG_OVERLAPPED`, page-sized and page-aligned
segments and a page-aligned offset, which tile pieces (cell runs of any
length at any offset) are not; it would also bypass the page cache the
stages rely on. Truly overlapped reads (several in flight) need the file
reopened with `FILE_FLAG_OVERLAPPED` and a Windows API crate the build does
not have; the synchronous positioned reads are tried first.

Trade-off to measure: the default path makes one read call per tile span
plus a memcpy; the direct path makes one call per run. Where a tile holds
many short runs (few channels sliced from wide tiles, or rows spread across
tiles), the calls may cost more than the copy saved, so the timing must
cover both `range` (long runs) and `rows_slice` (short runs).

## Byte-identity

`direct_pieces_equal_the_span_read` (core/src/ms.rs, runs on every
platform): the direct path gives the bytes and the error message of
`read_pieces` for gaps before, between and after pieces, runs adjacent in
one sense only, 500 merged pieces, 3,000 one-byte pieces, two base offsets,
a read past the end of the file, and refuses out-of-order and overrunning
pieces. `test_read_scatter_gives_the_same_reads` (tests/test_sliced_read.py)
reruns the tiled sliced-read tests in a child with the variable set, so
Windows CI reads through the real `seek_read` path. Default path unchanged, so outputs are byte-identical with the
variable unset.

## Timing (glacier, to do)

`read_bench.py` here: `python read_bench.py <ms> <out.json> [pairs] [repeats]`
runs the #439 read patterns (`range`, `rows`, `rows_slice`) in a child
process per arm, `off` and `on` interleaved, and records the read calls'
wall, user and system seconds (`os.times`) and the SHA-256 of the bytes,
exiting 1 if the arms' hashes differ. Suggested: a dev-smoke copy on the
same disk the stages use, 3 pairs, 3 warm repeats, then one dev-smoke stage
pair (`RANG_READ_SCATTER` unset and `1`) with `tools/dev_bench.py` for the
flag, apply and image read seconds. Turn it on by default only if `range`
and `rows_slice` both read faster and the stage hashes are equal.
