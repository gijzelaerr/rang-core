# Joined GeMClean resync (#632)

2026-12-23, branch `codex/632-resync-fuse`, base `000d234f`. Engineering
change. Licence mark **from GPL source** for the suggestion in the review.
The implementation and tests use snelkat's own code. No upstream source was
consulted.

The #430 attribution on `cpu-430` (`e00bcb7b`, `research/cpu-attribution-430.md`)
counts 1,625 resyncs across three images. The error certificate triggered
1,612 of them. This change addresses the work per resync. The certificate
and the number of resyncs remain part of the check.

## Where the passes came from

Each channel used to write the inverse FFT to a shared dense scratch image.
Subtraction read that image back. The joined loop then read all the updated
maps into a fresh weighted sum and traversed the sum again for tile peaks.
At 4,096² the convolution scratch and the extra integrated image each take
128 MiB while live together.

The forward rows and column transforms stay in place. A worker takes one
tile row (two for odd tile heights) so neither a real FFT pair nor a tile
straddles workers. It subtracts the widened real and imaginary outputs
from the corresponding two rows of the major residual. It writes the
channel map and adds the weighted result to the existing integrated buffer,
starting at +0.0 on the first channel. The last channel updates the peaks
on each pair in raster order. With `-reorder` the worker reads its residual
band from the temporary file. The separate passes used as the reference
live in the test module. The special `-radler-residual` comparison has
its own convolution and is unchanged.

All rows are still inverted. An intermediate masked resync can be the last
one when the next pick is under threshold. At that point `since.steps` is
zero, so the final conditional resync does not fire. Both a mask change
and the whole-image `stale_linf` diagnostic can then need skipped rows.
Deferring them (#412) would need tracking and completing missing work
across those exits. No such change or timing here.

## Correctness checks on glacier

`gemclean::joined::resync_tests::resync_matches_separate_passes` compares
the independent passes with the fused resync using `to_bits` on every
channel map, integrated pixel, tile bound and winning value. It checks
tile indices, flags, work counts, the winning index, cleared corrections
and reuse of the integrated allocation. Seed 632, sides 33 and 64, three
channels with mixed transform widths and band limits, resident and filed
f32 and f64 residuals. Each of four thread/tile settings sees four touched
counts (1, floor(n²/8), n², 0) and four masks (none, empty, two occupied
rows, random), including equal absolute peaks and signed zeros.

The end-to-end inputs are synthetic. Build `gemclean` with
`cargo build --release --locked --manifest-path core/Cargo.toml --bin gemclean`
on each side (rustc 1.99.1, x86-64-v3). Generate one MS with
`core/tests/gemclean_memory.rs::write_case(path, 24, 40, 64)` at the base,
seed `0x2026_1115_0032_0001`, 11,040 rows. Use the following options on both
binaries with `-name <out>/g -size N N` and the same MS.

```text
-scale 2asec -weight briggs 0 -niter 100000 -mgain 0.9 -auto-threshold 3
-auto-mask 5 -wgridder-accuracy 1e-4 -join-channels -data-column DATA
-no-update-model-required -memory-report -j 2
```

| Case | N | Additional options | Components | Counted resyncs |
| --- | ---: | --- | ---: | ---: |
| joined | 512 | `-channels-out 3 -fit-spectral-pol 2 -patch 16 -major-iteration-mode single -bitpix 64 -resync-every 5` | 85 | 15 periodic, 2 threshold |
| resident | 256 | `-pol IQUV -join-polarizations -channels-out 4 -no-reorder` | 44 | 2 tau, 1 threshold |
| filed | 512 | `-pol IQUV -join-polarizations -channels-out 4 -reorder` | 80 | 4 threshold |

Worktree paths are `outputs/632/{fixture.rs,fixture.exe,case.ms,fixtures.py}`
and `outputs/632/{before,after}` with the case names above. Direct comparison
found identical file sets and bytes, including headers, on all 190 FITS
files (20, 85, 85), including 44 each of image, model and residual. All
three mask JSON files matched byte for byte. The joined runs' JSON also
matched after excluding `seconds` and `correction_seconds_per_step` throughout,
including `stale_linf`, resync counts and tile work.

[Fixture receipts](results/resync-fuse-632/fixtures.json) include the peak
allocated heap across the phases labelled `minor`. That peak fell by 2.00,
1.00 and 3.26 MiB in table order. Whole-process peak RSS rose slightly on
the resident case. Each `hashes.txt` is the list of FITS SHA-256 hex digests,
two spaces and basename, sorted by basename with CRLF. Each `metrics.json`
is the list of cleaned run objects (Python `json.dumps`, sorted keys).
The two-thread shared fixture runs are correctness checks only.

## Resync microbenchmark

Glacier, Windows, x86-64-v3. The ignored Rust test `resync_2048` uses
an in-memory 2,048² image with three separate full-band 4,096² f64
beam transforms, f32 residuals, no mask and 64-pixel tiles. Xorshift
seed 632, 256 distinct touched model pixels, weights 0.31, 0.27 and
0.42. Each arm gets one warm-up. Compare the arrays before and after
ten timed pairs per thread count, alternating the order. The forward
and column clocks are test-only. Subtraction, allocation plus integration
and refresh are timed separately on the reference. The remaining time
includes inverse rows, sparse delta handling and bookkeeping. On the
fused arm it includes the three operations folded into the inverse rows.

Build under the main checkout's shared lock (4 slots, 8 GB) and run the
printed test executable under the exclusive timing lock.

```powershell
$env:CARGO_PROFILE_RELEASE_LTO="off"
$env:CARGO_PROFILE_RELEASE_CODEGEN_UNITS="16"
cargo +1.100.1 test --release --locked --manifest-path core/Cargo.toml --target-dir outputs/632/bench -j 4 --lib --no-run
& $testExe --ignored --nocapture resync_2048
```

### Measured on glacier

Two runs, 20 pairs at each thread count. Medians in ms per resync across
all three channels, computed separately by column, so the parts need not
add to the total. An em dash means the operation is included in the
inverse rows column. [All samples](results/resync-fuse-632/timings.csv)
include the outlier at 58.954 ms on the fused path.

| Threads | Path | Forward rows | Columns | Inverse rows and other | Subtract | Integrate | Tiles | Total |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Separate | 16.90 | 148.45 | 37.73 | 8.30 | 27.00 | 2.20 | 240.85 |
| 1 | Fused | 17.46 | 150.32 | 48.21 | — | — | — | 216.02 |
| 16 | Separate | 4.79 | 26.67 | 8.94 | 8.18 | 5.68 | 0.85 | 55.00 |
| 16 | Fused | 4.68 | 26.42 | 15.29 | — | — | — | 46.03 |

**Survives on the synthetic cut.** The median wall time fell 10.3% at
one thread (20/20 pairs faster) and 16.3% at 16 threads (19/20). At 16
threads the median time outside the forward rows and columns went from
23.75 to 15.29 ms. Columns alone still account for over half the fused
time. These are indicative Windows microbenchmarks. The shared two-thread
fixture walls were slightly longer on all three cases, with a single
observation per binary ([tool timings](tool-timings.md)).

The benchmark was built before changing the loop and saved as
`outputs/632/base-test.exe`. The timing lock was still queued when the
build path was reused. Thus both `outputs/632/BASE.log` and
`outputs/632/fused1.log` ran the fused binary with its in-process
reference. Their separate/fused medians at 16 threads were 54.77/45.22
and 55.31/46.70 ms. As a control, `outputs/632/original.log` ran the saved
binary with the same harness under the same lock. The timed reference
and original `State::resync` took 254.95/256.96 ms at one thread and
57.28/55.85 ms at 16. The comparison above pairs arms within a binary
to avoid attributing variation between builds or runs to fusion.

## Checks

The joined release tests passed (12, plus the separately run timing).
Native Windows `python tools/check_all.py --quick --linux off` used the
worktree venv and the default shared lock (4 slots, 8 GB). The first
venv setup failed on a denied hardlink and left incomplete package
metadata. A fresh install with `UV_LINK_MODE=copy` from the cached public
PyPI packages succeeded. No WSL mirror was built.

`outputs/check/20261223T120125Z-quick.log` records a failed overall check.
Ruff and formatting, Cargo fmt, Clippy with warnings denied, root tests
(23 passed, 1 ignored), core tests (535 passed, 6 ignored), the extension
build and the output-hash gate (32.4 s) passed. Standalone rustfmt on the
included `convolver_body.rs` suggests the same two changes on the base and
this branch, both outside the diff. Pytest could not access the existing
`pytest-of-gijsm` directory. The gain gate could not find the archived
inputs. The approval service rejected an unsandboxed retry.

With a fresh worktree-local `--basetemp`, all 26 tests in the nine
`tests/test_gemclean*.py` files passed in 35.48 s
(`outputs/632/pytest-gemclean.log`). The wider retry of pytest and the
gain gate (`outputs/check/20261223T122318Z-quick.log`) still lacked the
archive. Pytest was stopped after all four workers stalled in MCP and
store tests (`outputs/632/stalled.log`). A separate 30 s timeout on
`test_flagversions_cli_205.py::test_a_store_has_the_same_commands`
showed Windows `socketpair()` blocked in `accept()` during Zarr event
loop creation (`outputs/632/store-probe.log`). The cause on the other
workers is unknown.

## For the coordinator

Review the joined loop and the memory profile with filed residuals. The
real-data joined cut and nash timing after the cpu-430 chain remain with
the coordinator. Rerun the full check with the archive and normal local
socket access. No pipeline speed estimate or change of science settings.
