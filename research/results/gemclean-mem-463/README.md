# gemclean memory estimate: fixed overhead per thread count and side (#463), 2026-12-15

Engineering measurement (AGENTS.md, Claims): no product code changed. Host
**glacier** (Windows 11, Ryzen 7 7700X, 16 threads, 63 GB), shared
`heavy_lock.py` holds (16 slots, 2 GB; the host otherwise idle). Source:
main `3e168ad7`, worktree `gemclean-mem-463`; `gemclean.exe` built
`cargo build --release --bin gemclean` (the release profile, thin LTO,
x86-64-v3) and, for the issue's own observation, `cargo build --bin gemclean`
(debug).

**Case.** The bound test's MS (`core/tests/gemclean_memlimit.rs`,
`write_case(24, 40, 64)`: 11,040 rows x 64 channels, 706,560 cells, 212,193
weighted), written by `mem463_ms.rs` (a copy of the test's writer, run as a
temporary integration test and removed). The test's argv (Briggs 0, 2asec,
`-wgridder-accuracy 1e-4`, so single precision; `-auto-threshold 3`) with
`-size`, `-j` and `-memory-limit 1000`. One run at a time, interleaved
(repeat outermost): release 5 repeats x 3 sides x 5 thread counts (75 runs,
44 s of gemclean), debug 3 x 2 x 5 (30 runs, 287 s).

**Tool.** As section 3 of `research/gemclean-memlimit.md`: the report's
`peak_memory_bytes` (Windows peak working set) and `memory_estimate`; the
binary's per-phase `memory.phases` (heap and working set) for the PSF pass.
`run.py` (driver), `table.py` (table), `release.jsonl`, `debug.jsonl` (every
run: raw phases, E, inputs, peaks, phases, FITS SHA-256), `probe.jsonl` (two
release runs before the sweep).

Columns (MB = 1e6 B, min-max over the repeats): `model psf` the raw "psf 2n"
phase; `E` the estimate (x 1.03, + 16 MiB per thread above 8); `peak`
`peak_memory_bytes` and the phase that set it; `psf peak` the working set's
peak in the PSF pass, measured (m) where the pass raised the high-water mark,
else reconstructed (r) as the working set at its start plus the heap's rise in
it; `recon err` measured minus reconstructed where both exist (0.4-1.7 MB
release, 1.8-2.3 MB debug: the reconstruction reads low by that much);
`overhead` psf peak minus model psf; `nonheap` working set minus live heap at
the PSF pass's start, the fixed overhead (code, thread stacks, allocator
retention); `E - peak` the bound's headroom.

## Release

| side | j | runs | model psf | E | peak | peak set by | psf peak | overhead | recon err | nonheap | E - peak |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 5 | 45.6-45.7 | 52.6 | 51.0-51.1 | read | 34.9-35.0 (r) | -10.7 | - | 5.8 | +1.5 |
| 256 | 2 | 5 | 45.8-45.9 | 50.4-50.6 | 49.0-49.2 | read | 35.1-35.3 (r) | -10.6 | - | 5.9-6.1 | +1.5 |
| 256 | 4 | 5 | 46.1-46.3 | 50.4-51.4 | 49.0-49.9 | read | 35.6-35.8 (r) | -10.5 | - | 6.2-6.4 | +1.5 |
| 256 | 8 | 5 | 46.6-47.1 | 50.2-52.5 | 48.8-51.0 | read | 36.4-36.9 (r) | -10.2 | - | 6.8-7.2 | +1.5 |
| 256 | 16 | 5 | 48.1-48.7 | 184.4-186.2 | 44.1-50.4 | read | 38.4-39.0 (r) | -9.7 | - | 8.2-8.8 | +135.7-+140.3 |
| 512 | 1 | 5 | 125.1-125.2 | 128.9 | 76.4 | psf 2n | 76.4 (m) | -48.7 | +0.49 | 5.8 | +52.5 |
| 512 | 2 | 5 | 125.3-125.4 | 129.0-129.2 | 76.7-76.9 | psf 2n | 76.7-76.9 (m) | -48.6--48.4 | +0.50-+0.67 | 5.9-6.1 | +52.2-+52.4 |
| 512 | 4 | 5 | 125.5-125.9 | 129.2-129.6 | 77.3-77.8 | psf 2n | 77.3-77.8 (m) | -48.3--48.1 | +0.61-+0.78 | 6.1-6.5 | +51.8-+52.0 |
| 512 | 8 | 5 | 126.2-126.6 | 129.9-130.4 | 78.6-79.1 | psf 2n | 78.6-79.1 (m) | -47.6--47.4 | +0.72-+1.01 | 6.8-7.2 | +51.1-+51.4 |
| 512 | 16 | 5 | 128.1-129.4 | 266.2-267.5 | 81.8-82.6 | psf 2n | 81.8-82.6 (m) | -46.8--45.9 | +0.62-+1.53 | 8.7-10.0 | +183.9-+184.9 |
| 1024 | 1 | 5 | 383.1 | 394.6 | 214.5-214.6 | residual: predict | 213.2-213.3 (m) | -169.9--169.8 | +0.43-+0.53 | 5.8 | +180.1 |
| 1024 | 2 | 5 | 383.3-383.5 | 394.8-395.0 | 215.1-215.4 | residual: predict | 213.6-214.0 (m) | -169.7--169.4 | +0.44-+0.71 | 5.9-6.1 | +179.5-+179.6 |
| 1024 | 4 | 5 | 383.5-383.7 | 395.0-395.2 | 216.4-216.9 | residual: predict | 214.7-215.1 (m) | -168.9--168.6 | +0.62-+0.99 | 6.2-6.4 | +178.2-+178.7 |
| 1024 | 8 | 5 | 384.0-384.9 | 395.6-396.4 | 220.1-221.1 | write | 216.4-217.1 (m) | -167.8--167.6 | +0.78-+1.01 | 6.7-7.5 | +175.3-+175.7 |
| 1024 | 16 | 5 | 386.4-388.4 | 532.2-534.3 | 232.4-233.9 | write | 221.0-222.6 (m) | -166.3--165.0 | +0.51-+1.73 | 9.0-11.0 | +299.6-+300.4 |
side 256: 1 distinct FITS hash set(s) over every thread count and repeat
side 512: 1 distinct FITS hash set(s) over every thread count and repeat
side 1024: 1 distinct FITS hash set(s) over every thread count and repeat

## Debug

| side | j | runs | model psf | E | peak | peak set by | psf peak | overhead | recon err | nonheap | E - peak |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 256 | 1 | 3 | 48.6-49.2 | 54.8-55.4 | 53.3-53.7 | read | 38.3-38.9 (r) | -10.3 | - | 9.2-9.7 | +1.6 |
| 256 | 2 | 3 | 49.4 | 53.2-53.6 | 51.7-52.0 | read | 39.1 (r) | -10.3 | - | 9.9 | +1.6 |
| 256 | 4 | 3 | 49.7-49.9 | 53.4-53.9 | 51.8-52.3 | read | 39.5-39.7 (r) | -10.2--10.1 | - | 10.2-10.4 | +1.6 |
| 256 | 8 | 3 | 51.0-51.2 | 54.4-55.6 | 52.9-54.0 | read | 41.1-41.3 (r) | -9.9--9.8 | - | 11.4-11.7 | +1.6 |
| 256 | 16 | 3 | 54.0-54.3 | 189.8-190.2 | 48.9-53.9 | read | 44.6-45.1 (r) | -9.4--9.2 | - | 14.4-15.0 | +136.0-+141.3 |
| 512 | 1 | 3 | 128.1 | 132.0 | 81.2 | psf 2n | 81.2 (m) | -46.9 | +1.90-+1.91 | 9.2 | +50.8 |
| 512 | 2 | 3 | 128.8 | 132.7 | 81.9-82.0 | psf 2n | 81.9-82.0 (m) | -46.9--46.8 | +1.87-+1.98 | 9.8 | +50.7-+50.8 |
| 512 | 4 | 3 | 129.1-129.3 | 133.0-133.2 | 82.6-82.7 | psf 2n | 82.6-82.7 (m) | -46.7--46.5 | +1.83-+1.99 | 10.1-10.3 | +50.4-+50.6 |
| 512 | 8 | 3 | 130.3-131.0 | 134.2-134.9 | 84.4-84.9 | psf 2n | 84.4-84.9 (m) | -46.1--45.8 | +1.92-+2.21 | 11.2-12.0 | +49.7-+50.0 |
| 512 | 16 | 3 | 133.0-135.1 | 271.2-273.3 | 88.5-90.0 | psf 2n | 88.5-90.0 (m) | -45.1--44.5 | +2.00-+2.32 | 14.1-16.0 | +182.7-+183.3 |
side 256: 1 distinct FITS hash set(s) over every thread count and repeat
side 512: 1 distinct FITS hash set(s) over every thread count and repeat

Every FITS (dirty, image, model, PSF, residual) is byte-identical across all
thread counts, repeats and both builds at each side (one SHA-256 set per side
over the 105 runs).

## Reading

- **The model is not short anywhere.** E >= peak in all 105 runs. At 256² the
  read's measured peak sets both (E - peak = 1.5-1.6 MB, the 3 % margin); at
  512² and 1024² a modelled phase sets E and sits 50-300 MB above the peak.
- **The PSF pass is 9-170 MB under its model**, in release and debug alike,
  reconstructed or measured (the reconstruction's 2 MB low reading does not
  reach the 9 MB). The issue's +3-4 MB (debug, 256², 2026-12-10, `9d2cbef3`)
  is gone: #498 (merged `44effddc`, 2026-12-11) grids the 2n PSF pass's plane
  group two planes at a time, while `grid_2n` still counts the whole group's
  grids. At 1024² that is about 170 MB of the model's 383 MB.
- **Fixed overhead per thread count** (nonheap at the PSF pass): release 5.8,
  6.0, 6.3, 7.0, 8.2-11.0 MB at 1, 2, 4, 8, 16 threads, the same at every
  side; debug 9.2-9.7 to 14.1-16.0 MB. About 5.6 MB plus 0.2-0.3 MB per thread.
  It is already in E: the resident memory at the check (`rest`) holds it. The
  PSF pass's own growth with threads is 6-9 MB from 1 to 16 (0.4-0.6 MB per
  thread), against E's thread term of 128 MiB at 16.
- **Verdict: no model change.** Nothing here is uncovered, so a fixed term has
  nothing to add; any additive term in `with_margin` would move F1 at 16
  threads (E 7.99963 GiB, 0.37 MiB under 8 GiB, section 8.2) and the
  multiscale budget, which also calls it. F1's refusal and every image are
  unchanged because no code changed.
