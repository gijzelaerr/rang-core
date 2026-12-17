# gemclean-57: SIGSEGV at gridding start on a 10.6 h MeerKAT track (#57)

Status (2026-12-17): **mechanism reproduced; the reporter's crash is not confirmed to be it.** On a
small simulated track with fixed input and fixed options, the binary with reduced worker stacks
overflows in some runs and not in others (section "Intermittent overflow at fixed input"). Every
overflowing stack is rayon's own split, join and steal frames from one *flat* parallel loop; no rang
recursion and no large local is involved. This matches every fact in the report (fixed input,
intermittent, stage just after the weights line, silent SIGSEGV in the extension, no crash under gdb).
The fix, 64 MiB gemclean worker stacks, is on main. Only a core file from the reporter would prove
that their crash was this.

Status (2026-12-05): **crash still not reproduced; cause suspected, not proven: worker stack overflow at
128 threads.** At the reported shape one -j 128 run on nash used 1,867 KiB of a worker's 2 MiB stack
(section "Stack high-water marks at the reported shape"). Branch `gridding-segv-57` gives every gemclean
pool 64 MiB worker stacks (hardening, images byte-identical).

Status (2026-11-25): **open, not reproduced**. Every simulated run at the reported options completed cleanly. Two of them match the
failing run's rows and visibilities per output channel. An audit found no 32-bit index or size in the
path that this shape could overflow. No fix is merged. The next step is the reporter's backtrace
(draft request in `outputs/drafts/gemclean-57-reply.md`).

## Report

- **Command:** rang-core 0.3.0 wheel, `python -m rang.gemclean`, called from `rang-core run` selfcal
  round 1. Options: `-size 10240 -scale 1.1asec -weight briggs -0.3 -niter 80000 -gain 0.15 -mgain 0.9
  -auto-threshold 3 -wgridder-accuracy 5e-5 -average-channels 2 -channels-out 8 -join-channels
  -fit-spectral-pol 4 -auto-mask 4 -multiscale -multiscale-scales 0,4,16,64 -data-column
  CORRECTED_1GC -field 3`.
- **Data:** 1 754 910 rows, 1024 channels averaged to 512, 4 correlations, 31 antennas.
- **Failure:** exit -11 within minutes of the line `512 channels into 8 output channels, MF weighting,
  joined, 187.68 s read, 56.72 s weights`. Nothing on stderr, and memory was not the cause (877 GB free).
- **Passing control:** the same command on RCW57 (146 k rows x 1024 channels).

## Audit (origin/main de22d05e; `core/src/wgridder.rs` identical to v0.3.0)

- **Sizes after the weights line.** Each output channel holds 1.75 M x 64 = 1.12e8 visibilities.
  The full read (1.75 M x 1024 x 4 = 7.2e9 cells) is read in chunks of at most about 256 MB.
  `split_channels`, `GridMeasurement`, the layout (`VisRef {row: u32, ch: u32}`, `order: Vec<u32>`
  over at most 1.12e8 refs) and every flat index are `usize`. `check_common` refuses 2^32 rows or
  channels.
- **Kernel choice depends on the visibility count** (`choose_kernel`). Plans were printed from a scratch
  test, with w over 0-44 kλ and epsilon 5e-5:

  | grid | vis / channel | f64 support | nu | nu*nv | planes |
  | --- | ---: | ---: | ---: | ---: | ---: |
  | n = 10240 | 9.3e6 (RCW57) | 10 | 12 320 | 1.5e8 | 49 |
  | n = 10240 | 1.12e8 (#57) | 8 | 13 440 | 1.8e8 | 51 |
  | 2n = 20480 (PSF) | 9.3e6 / 1.12e8 | 10 | 24 640 | 6.1e8 | 168 |
  | 2n, f32 | any | 7 | 31 752 | 1.0e9 | 210 |

  No grid comes near 2^31 cells, so the support change (10 to 8) on the n grid is the only plan
  difference between the passing and the failing run.
- **Unsafe code read:**
  - tile dumps, column writes in `grid_to_image`, degrid writes and prefetches (`wgridder.rs`);
  - `Convolver` row blocks (`gemclean.rs`);
  - the SIMD gathers (`kernels.rs`, bounds from image geometry only);
  - `HugePageAlloc` (`host.rs`: mmap, head and tail trims, in-place shrink, `realloc`);
  - the allocation tables (`memory.rs`).

  None has an offset that depends on the visibility count in a way that could leave its buffer.
- **Stack overflow:** in the Python extension, Rust's guard handler is not installed, so a stack
  overflow would surface as a silent SIGSEGV.

## Reproduction attempts (null)

- **Simulated MS.** `core/examples/sim57.rs`, 64 antennas, 870 dumps, 1 753 920 rows, 10.6 h at
  dec -24.5 deg, 856-1712 MHz.
  - `sim128.ms`: 128 channels, 5 points plus noise.
  - `simf256.ms`: 256 channels, zero weights on all baselines of antennas 0-3, on two RFI bands and on
    20 % of the rest at random, with NaN data under every zero weight.
- **Locations.** Runs in `D:/rang/outputs/gemclean-57-20261125/` (glacier). The WSL copy is in
  `~/rang-scratch/gemclean-57/`, the nash copy in `~/rang-data/outputs/gemclean-57-20261125/`.
- **Results.**

| run | host / build | input | options changed from the report | result |
| --- | --- | --- | --- | --- |
| A | glacier, Windows `gemclean.exe` (system allocator), -j16, AVX-512 | sim128, 1.12e8 vis/ch | `-channels-out 2 -fit-spectral-pol 2`, no averaging | exit 0, 5 majors, 2 524 s |
| W030 | glacier WSL, Linux, **0.3.0 PyPI wheel** (`HugePageAlloc`), -j8 | sim128 | as A | exit 0, 5 majors, 3 850 s, 43.4 GB peak RSS |
| F | glacier Windows, -j8 | simf256 (flags, NaN), `-average-channels 2` to 2 x 64 ch | `-channels-out 2 -fit-spectral-pol 2` | exit 0, 4 majors, 1 335 s |
| dbg1 | glacier Windows **debug** build (overflow checks, debug asserts), -j4 | flagged 80 640 rows x 64 ch | `-size 1024 -scale 11asec`, otherwise as the report (`-average-channels 2 -channels-out 8 -fit-spectral-pol 4`) | exit 0, 4 majors, 1 104 s |
| stack | glacier Windows, `-size 2048 -nmiter 1`, -j8 | sim128 | `RUST_MIN_STACK` 64 KB / 128 KB / 256 KB | 64 KB: overflow at start (expected); 128 KB and 256 KB: exit 0 |

Run AVX2 repeated A at -j8 with `RANG_WGRIDDER_SIMD=avx2 -simd avx2`, so the gridder and the clean
kernels took their AVX2 paths. It exited 0 after 5 majors in 2 313 s, so the AVX2 path is covered as
well as AVX-512.

Run B8, the nash Linux binary under gdb with 8 output channels at -j8, was cancelled before it ran.
Every -j8 arm had been null, and B8 held an 80 GB ticket in a blocked queue.

### Reporter's facts (2026-11-25, via the coordinator; reported, not verified)

- **Intermittent:** the identical command on the same MS ran clean twice (07:51; 09:38, 80 000
  components in 4 479 s) and segfaulted on the third run (11:00). Two wsclean jobs ran throughout; a
  disk-heavy job had just started when it crashed.
- **Host:** AMD EPYC 9555P (Zen 5, AVX-512), 128 threads, `ulimit -s 8192`, no `RANG_`/`RAYON_`/`RUST_`
  variables, wheel 0.3.0.

Intermittency on fixed input points away from a size limit and towards a race, or towards
scheduling-dependent stack depth at 128 threads.

### Stack depth against thread count (measured; hazard, not shown to be #57)

Without `-j`, gemclean runs in rayon's default global pool. Its threads have 2 MiB stacks; `cli.rs`
sets no `stack_size`. Inside the extension, a stack overflow is a silent SIGSEGV.

| case | threads | `RUST_MIN_STACK` | result |
| --- | ---: | ---: | --- |
| sim128 `-size 2048 -nmiter 1`, 16 cores | 16 | 96, 128, 192, 256, 512 KiB | all exit 0 |
| same | 128 | 96, 128, 192 KiB | overflow within 1-9 s |
| same | 128 | 256 KiB | overflow right after the weights line, the reported place |
| same | 128 | 512 KiB | exit 0 |
| sim128 full options `-size 10240 -nmiter 1`, 16 cores | 128 | 1, 2, 2, 4 MiB | 4 of 4 exit 0, 720-738 s |
| `stack57 beam`: `theoretic_beam` alone, 1 or 64 channels, pinned to 4 cores | 128 | 256 KiB | exit 0 |
| same | 128, 256, 512, 1024 | 2 MiB | exit 0 (500 loops at 1 channel, 100 loops at 64 channels) |

Findings:
- The stack need grows with the thread count: under 96 KiB at 16 threads, 256-512 KiB at 128.
- No case reached the 2 MiB default. The full-size run passed even at 1 MiB, and oversubscription to
  1024 threads on 4 cores did not overflow 2 MiB.
- So the margin at the default is at least 2x on these hosts. Whether a 128-core Zen 5 under I/O
  load crosses it is open, and only the reporter's backtrace can decide it.
- The same hazard applies to every rayon user in the extension, not only gemclean.

What decides it in the backtrace:
- **Stack overflow:** the fault address (`$_siginfo._sifields._sigfault.si_addr`) lies just below
  `$rsp`, under hundreds of repeating rayon join/steal frames.
- **Race or corruption:** a fault address far from `$rsp`. The next arm is then a ThreadSanitizer build
  of the stack57 harness on Linux.

What these runs rule out:
- 1.12e8 visibilities per channel at n = 10240 with the reported clean settings;
- the Linux huge-page allocator at that load, on the released wheel;
- zero-weight rows, channels and cells, NaN data and `-average-channels`;
- the AVX2 and AVX-512 paths at 8-16 threads;
- a stack need near 2 MiB at up to 1024 threads on 4 cores;
- a data race in rang's own code under ThreadSanitizer at -j16 and -j64 (small size);
- a crash in 30 repeated -j128 runs (20 Windows, 10 with the Linux wheel).

What they do not cover:
- 8 output channels at full load (about 3x the memory of runs A and W030);
- 128 real cores;
- the reporter's machine under concurrent I/O load;
- real uv coverage, with 31 antennas and the field-3 selection from a multi-field MS.

### Stack high-water marks at the reported shape (measured 2026-12-04/05, nash)

**Method.** A measurement-only build (not merged; patch kept in the run root as `hwm.patch`) on
origin/main 7f3b24c4. With `RANG_STACK_HWM=1` it builds the global pool with a `start_handler` that
fills each worker's unused stack with a pattern, and at every `RANG_GEMCLEAN_TRACE` line and at exit
it reports the deepest byte each worker changed. Readings include about 64 KiB of the worker's own
start-up frames, so they overstate slightly.

**Input.** `simf512.ms` from `sim57 ... 870 512 10.6 flagged`: 1,753,920 rows x 512 channels x 4
correlations, flagged as `simf256` (dead antennas, two RFI bands, 20 % random, NaN under zero
weights); 41 GB, 486 s to write, 70 GB peak RSS. The reported options with `-niter 0` (read, weights,
theoretic beams, eight channels of 2n PSF, plan, compaction and the first residual: the stage that
crashed), `-data-column DATA`, the Linux binary, pinned to 32 cores (`taskset -c 4-35`), host
Xeon E5-2695 v4 (AVX2), with S0 running beside it. 5.3e7 to 7.9e7 visibilities per output channel.

| run | threads | wall | peak RSS | deepest worker | p90 | p50 | where it peaked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| main-j32 | 32 | 2,092 s | 76 GB | 129 KiB | 121 | 85 | first residual grid |
| main-j72 | 72 | 2,202 s | - | 380 KiB | 306 | 218 | 2n PSF layout, then residual grid |
| main-j128 | 128 | 2,153 s | - | **1,867 KiB** | 536 | 319 | first residual grid (895 KiB already at a 2n PSF layout) |

All three exited 0. The -j 128 run came within 181 KiB of rayon's 2 MiB default: one worker was 3.5x
deeper than the next but two (1,867, 1,146, 895 KiB). The depth is set by work stealing: a worker
waiting in a `join` runs stolen jobs on top of its stack (the nested `par_iter` in `grid_group` and
the layout passes), so it grows with the thread count and with scheduling, which explains an
intermittent failure on fixed input. The reporter's machine runs 128 threads by default, under load
from other jobs. The earlier ladder (16 cores, 128 threads, 1 to 4 MiB all clean) did not sample this
tail; this measurement replaces its "margin at least 2x" reading.

**Small case for the distribution** (`simf-small.ms`, `-size 512`, `-niter 0`, 25 runs per thread
count, pinned to 32 cores; deepest worker per run, KiB): -j 32: 69-111 (median 69); -j 64: 110-176
(150); -j 128: 155-272 (196); -j 256: 176-371 (240); -j 512: 93-183 (5 runs, stopped: the loop
oversubscribed the shared host, load average 411, at the coordinator's request). All 105 runs exited
0. The small case does not reach the tail of the full-size run; the tail needs the full-size layouts.

**Debug assertions at full size.** The same build with `RUSTFLAGS="-C debug-assertions -C
overflow-checks"` (release otherwise), the same start-up run at -j 32: exit 0, 2,391 s, no assertion
or overflow fired, deepest worker 131 KiB. This covers the full shape that the 2026-11-25 debug run
(-size 1024, -j 4) did not.

**Crash rate observed:** 0 of 4 full-size start-up runs (one with debug assertions), 0 of 105 small
runs. No crash was produced; the reported crash rate (1 in 4 on the reporter's host) is not
reproduced at 32 physical cores.

**Fix (hardening, branch `gridding-segv-57`).** `cli::run` builds the pool for every run, with or
without `-j`, through `worker_pool`, with `stack_size(WORKER_STACK)`, 64 MiB: 35x the deepest worker
measured. The private pool of a second run in one process gets the same. A stack is reserved address
space; untouched pages are not committed. The thread count is unchanged (rayon's default without
`-j`). Test `worker_pool_stacks_hold_deep_frames` runs 8 MiB of frames on a worker of that pool
(four times the old default). Images: main 7f3b24c4 against the branch on `simf-small.ms` with the
reported clean options (`-niter 2000`, multiscale, auto-mask, 8 joined channels), `-j 8` and without
`-j`: all 90 FITS byte-identical; main's `-j 8` and default images are also identical to each other.
Run root `nash:~/rang-data/outputs/20261204-segv57/` (`ident.sh`, `results.txt`, `small-results.txt`).

What it does not show: that #57 was a stack overflow. Only the reporter's core file (fault address
just below `$rsp` under rayon frames) or a crash under the trace wheel at the residual or a 2n PSF
layout would.

### Repeats and ThreadSanitizer (measured)

**Repeated runs at -j128** (options as the report except `-size 2048 -scale 5.5asec -channels-out 2
-fit-spectral-pol 2`, sim128, default stacks):
- 20 of 20 exit 0 with the Windows binary on glacier (155-160 s each, `repeat-j128.log`);
- 10 of 10 exit 0 with the 0.3.0 wheel on Linux (glacier WSL, `-X faulthandler`, 185-205 s each,
  `repeat-wsl-j128.log`).

**ThreadSanitizer** (nash):
- **Build:** nightly with `-Zsanitizer=thread -Zbuild-std` (`tsan-build.sh`). A planted `static mut`
  race was reported first, which shows the instrumentation works.
- **Options:** as the report except `-size 512 -scale 22asec`, including `-average-channels 2
  -channels-out 8 -fit-spectral-pol 4`.
- **tsan1, `simf-small.ms` (flagged, NaN, so the dense residual path), -j16:** 0 reports, exit 0,
  682 s.
- **tsan2, `sim-small.ms` (unflagged, so the compacted sorted path), -j64:** 35 reports, exit 66
  (TSan's code), 2 772 s.
  - Every one is a write by a worker into its own job-deque buffer (1 KiB, allocated in
    `rayon_core::Registry::new`) racing with a `crossbeam_deque::Stealer::steal` read.
  - That is crossbeam's speculative steal read, which it validates by a compare-and-swap afterwards:
    the known benign false-positive class, not a race in rang's data.
  - The reporting stacks were up to 221 frames deep, nested `join_context` / `wait_until_cold`
    steals. This shows the nesting behind the stack-depth table above.

No report involves the gridder, the CLEAN kernels, the convolver or the allocator.

### 32-bit audit, second pass (2026-12-07, branch `gemclean-2g`; reading, not a reproduction)

Method: by reading, and with a clippy sweep of `core/` at c0378137
(`-W clippy::cast_possible_truncation -W clippy::cast_possible_wrap`, 784 casts), filtered to casts into
8-32-bit integers in the read, weights, gridder and gemclean code. There is no C or C++ under the
gridder: `ffi_wgridder.rs` only exports Rust, and the Python ctypes path was removed in W4-3.
`python -m rang.gemclean` runs the Rust CLI, so Python sizes no buffer.

Findings:
- **No reachable overflow at the #57 shape.** 3.6e9 counts correlations over the whole band. A gridder
  plan sees one Stokes product of one output channel: 1.75 M x 64 = 1.12e8 visibilities, or 9e8 for
  the whole band. The only count-dependent 32-bit values are unsigned and are wrong only from 2^32:
  - `VisRef {row: u32, ch: u32}`, guarded by `check_common`;
  - the visibility-order permutation (`Vec<u32>`), unguarded.

  A signed 32-bit wrap at 2^31 does not exist in this path. The crash was also intermittent on fixed
  input, which a size limit would not be.
- **Fixed, latent:** `make_order` built `(0..refs.len() as u32)`.
  - Above 2^32 - 1 active visibilities in one plan, this truncates the permutation. Example: 1.75 M
    rows x 4096 channels into one output channel.
  - The misfit (`Prepared::residual`) would then sum only `n - 2^32` terms: a wrong number, not a
    segfault, since the indexing is bounds-checked.
  - The permutation is now `VisOrder`: 32-bit up to 2^32 - 1 entries, exactly as before, and 64-bit
    beyond. Parking and restoring keep the width; the memory report counts 4 or 8 bytes.
- **Checked and left alone:**
  - the GPU invert's `as u32` casts, guarded at `gpu/invert.rs:360`;
  - `joined.rs` slots (`try_from`);
  - `grid.rs` pixel coordinates;
  - casacore's on-disk u32/i32 fields and the `tiled.rs` tile-shape arithmetic, which mirror casacore
    (changing them would change files);
  - file offsets in `ms.rs` (u64).
- **Tests:**
  - `wgridder::tests::plan_sizes_past_2_31` tests the row/channel guard, the flat index and the
    permutation width at 2^31 + 1, 2^32 - 1, 2^32 and 2^32 + 3, without allocating;
  - `wide_order_matches_narrow` forces the 64-bit order on 500 visibilities and checks that it equals
    the 32-bit order, survives a park and restore, and gives the same misfit sum bit for bit.
- **Byte-identity.** Two gemclean binaries were compared on `D:/rang/outputs/gemclean-57-20261125/simf-small.ms`
  (glacier, Windows): main c0378137 and the branch.
  - Options: the report's clean options (`-size 1024 -scale 5asec -niter 2000 -multiscale -auto-mask 4
    -average-channels 2 -channels-out 8 -join-channels -fit-spectral-pol 4`) at `-j 8`.
  - Both runs did 191 components in 4 major cycles, the same Q/Q0, and wrote 45 FITS. All 45 are
    byte-identical (`cmp`).
  - The script is `ident.sh` in `~/Build/tmp/20261207-gemclean-2g`, a scratch directory.
  - A second arm with `-use-wgridder-f32` did not run: gemclean has no such option.

### Intermittent overflow at fixed input (2026-12-17, cloud, 4 cores)

**Method.** origin/main 59f73c17, release build with debug info and frame pointers, with a local,
uncommitted probe that sets the pool's stack from an environment variable in place of `WORKER_STACK`.
Input `sim57 small.ms 200 64 10.6`: 403,200 rows x 64 channels. Options as the report except `-size
2048 -scale 5.5asec -niter 0`, at `-j 128` (oversubscribed 32x). Cores were read with a gdb script that
sums `$rsp` differences per function on the faulting thread (`/mnt/project-files/gemclean-57/frames.py`,
`loop.sh`).

| worker stack | runs | overflowed | where |
| ---: | ---: | ---: | --- |
| 80 KiB | 1 | 1 | read: `read_in_memory`, zero-fill `(0..cells).into_par_iter()...collect_into_vec` |
| 96 KiB | 1 | 1 | read |
| 104 KiB | 2 | 1 | read: `Former::chunk_pols`, a zipped `par_chunks_mut` |
| 112 KiB | 2 | 1 | read: `Former::chunk_pols` |
| 128 KiB | 3 | 0 | (one of them under gdb) |

**What the stacks show.** In each overflow the faulting thread held 67-95 nested
`join_context` / `bridge_producer_consumer::helper` frames and 37-44 nested `wait_until_cold` steals,
about 2-3 KiB of stack per nested steal, and nothing else: one flat parallel loop, not rang's nested
`par_iter`s. A worker that waits in `join` for a stolen half runs other jobs of the same loop on top of
its own stack; a job it steals gets the splitter reset to the thread count and splits again, so each
nested steal adds about log2(threads) joins. The number of nested steals depends on the schedule, so
the depth is a random variable whose tail grows with the thread count. That is why the same input and
options overflow on one run and not on the next.

**How this fits the report.** At the reported shape the gridder passes after the weights line are
longer and wider than the read loops here, and the nash measurement put the deepest worker at 1,867 KiB
of the 2,048 KiB default at -j 128 (section "Stack high-water marks"); a heavier tail on a loaded
128-core host crosses it. In the Python extension Rust's guard handler is not installed, so the
overflow is a silent SIGSEGV (exit -11), as reported; the standalone binary aborts with `fatal runtime
error: stack overflow`.

**What is still not shown.** That the reporter's crash was this overflow. Their core file, with the
fault address just below `$rsp` under rayon frames, would decide it.

**Remaining hazard (not fixed).** The extension's other rayon users (calibration, flagging) run in
rayon's lazily built global pool with 2 MiB stacks. The same mechanism applies to them at 128
threads; their depth is not measured. Building the global pool with large stacks at module import
would spawn the threads at import, which breaks `fork` after import (`simtruth_ms.py` forks), so it
needs a lazy hook, not an import-time pool.

## Next

1. **The reporter's backtrace** (running on their side 2026-11-25), with `si_addr` against `$rsp` and the
   frame count of the faulting thread. If it is clean, rerun with `RUST_MIN_STACK=1073741824` and with
   `-j 8`. The draft follow-up is in `outputs/drafts/gemclean-57-reply.md`; the owner approves posting.
2. **Done on branch `gridding-segv-57` (2026-12-05):** every gemclean pool has 64 MiB worker stacks
   (section "Stack high-water marks"). Open: the same for the extension's other rayon users
   (calibration, flagging), whose depth at 128 threads is not measured.
3. **Done:** full-shape start-up runs on nash (`simf512.ms`, above); `sim57 flagged` wrote 512
   channels in 70 GB RSS without a chunked writer.
