# The table reader and writer past 2^31 cells and 4 GiB files (issue #270, #57)

2026-12-15, cloud. A test, not a code change: no 32-bit offset was found.

## Question

#57 (a gemclean SIGSEGV on a 10.6 h track, 3.6e9 visibilities) asked whether a 32-bit index breaks
past 2^31. The gridder path was audited then (`gemclean-57.md`). The table reader and writer had no
test past the small edge-case tables (`msv2-edge-cases.md`). A 10.6 h full-resolution MeerKAT track is
about 4e10 cells.

## What was run (`tests/test_large_tables_270.py`)

The tables are sparse. The writer sizes tile files with `set_len`, so only the written tiles take
disk. Each case writes three-row blocks at the first, middle and last rows. They are read back by
rang's reader: whole cells, a channel slice and a row gather. They are also read by casacore
(casacure 3.8.35, in a fresh process):

| case | managers | rows | cells | DATA tile file |
| --- | --- | ---: | ---: | ---: |
| rang creates and writes | TiledShapeStMan, TiledColumnStMan | 524,296 | 2.15e9 (just past 2^31) | 17 GB |
| rang creates and writes | both | 10,000,000 | 4.1e10 | 328 GB |
| rang grows by `addrows` in 2^17 chunks | TiledShapeStMan | 524,296 | 2.15e9 | 17 GB |
| rang `addcols` DATA and FLAG to a table (write-back's `ensure_column`) | TiledShapeStMan | 10,000,000 | 4.1e10 | 328 GB |
| casacore creates and writes; rang reads, writes, casacore reads back | both | 10,000,000 | 4.1e10 | 328 GB |
| StandardStMan indirect array (WEIGHT_SPECTRUM-shaped), not sparse | StandardStMan | 270,000 | 1.1e9 | `table.f0i` 4.4 GB |

FLAG (Bool, bit-packed) reaches 4.1e10 bits, a 5.1 GB file, so its bit offsets pass 2^32 too.

Result: every case passed on the cloud container (Linux, ext4). The tiled cases take about 20 s in all.
The StandardStMan case was run once by hand and passed: rang wrote it, rang read it back, and
casacore read rang's table. In the suite it runs only where 30 GB are free, because the file is not
sparse. Windows skips the sparse cases, because NTFS fills a file's gap on write.

## What this says about #57

It says nothing new about the crash itself. Its cause is still not known. The suspected cause, a
worker stack overflow at 128 threads, was hardened against in 7bf6b053 (64 MiB gemclean worker
stacks) but has not been shown. The reporter later found the crash intermittent on a fixed MS, which
points away from a size limit. What this adds is that the MS reader and writer handle the
reported size and 10 times more, in both directions against casacore.
