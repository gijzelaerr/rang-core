# df-simd-518: vector bodies for the Df solve's factorisation and diagonal

Branch `df-simd-518`, 2026-12-14, hosts glacier (Ryzen 7 7700X, Zen 4:
AVX2 and AVX-512F) and nash (Xeon E5-2695 v4, Broadwell: AVX2). Issue
#518, the follow-up of #509 (`research/results/df-chol-509/README.md`). An
engineering change: no frozen proposal note, but the rule below is
committed before any bench timing.

## Rule (committed before measuring)

**Results.** #509's rule, unchanged: every output of `leakage::solve`
stays **bit-identical** to main (1574fc59): `d`, the flags, `chi2`, `neq`,
`npar`, `gauge_antenna`, `var_re` and `var_im`. Every instruction-set
level (scalar, AVX2, AVX-512F) must give the scalar bodies' bits:

- Cholesky: each entry `(i, j)` of `L` receives its subtractions
  `l_ik * l_jk` in ascending `k`, one rounded multiply and one rounded
  subtract each (no fused multiply-add, no partial sums), then one
  division by the same `l_jj`; the pivot test fails at the same row.
- Diagonal of the inverse: each component of `L^-1 e_i` receives its
  subtractions `l_jk * z_k` in ascending `k`, then one division; the
  squares are summed in row order.
- Accumulation (if tiled): each entry receives the same addends in the
  same order.

Checks: unit tests of every level the CPU has against #509's test-only
`reference` (the factor, the solve, the diagonal, failing pivots, the
whole `Solution` on #509's seven problems), run on glacier (scalar, AVX2,
AVX-512F) and on nash (scalar, AVX2); the bench's output hash, which must
equal #485's on every case and arm (1 x 4,096 `0f866ee863241a59`,
4 x 1,024 `734516f3c3ea7c29`, 16 x 256 `570d78c90f45787d`), with
`cmp485.py` reporting 100 % of the variances bit-equal; the gain-hash and
output-hash gates with unchanged references.

**Timing.** #485's synthetic bench as #509 ran it
(`../df-chol-509/b509.py`, `run509.sh`, `all509.sh`: 64 antennas, n = 254,
one interval of 1 x 4,096, 4 x 1,024 and 16 x 256 dumps x channels,
`RAYON_NUM_THREADS=4`). Baseline: the extension built from main
(1574fc59) on the host, copied aside; branch: the extension at the
measured commit, copied aside. Three interleaved invocations of three runs
per arm.

- nash: the whole script under one shared
  `heavy_lock.py run --slots 4 --mem 8`, `nice -n 19 ionice -c3`. Cut
  timings on a shared host.
- glacier: exclusive holds are for 21:00-07:00 only and this session runs
  in the daytime, so the script runs under a shared
  `heavy_lock.py run --slots 4 --mem 8` beside other sessions. Cut
  timings, shared, labelled as such.
- A case is **faster** when all three branch invocation medians are below
  all three baseline medians and the median of medians falls by at least
  5 %; **slower** by the mirror rule.
- The change ships if at least one case is faster on a host and none is
  slower on either host. Otherwise it is recorded as null and the code
  reverted.
- A piece (the AVX-512F level beside AVX2 on glacier; a tiled
  accumulation) is kept only if it passes the same rule against the
  branch without it; pieces that fail are recorded with their numbers.

Kernel timings at n = 254 (a standalone program and the crate's ignored
test, one thread) choose between variants while developing; they are
indicative and decide nothing by themselves.

## What changed

Every piece keeps the operations of each number and their order; only the
loops around them differ.

1. **Vector bodies of `cholesky` and `inverse_diagonal`**
   (`core/src/cal/leakage_simd.rs`; `std::arch`, x86-64 only), chosen at
   run time by `is_x86_feature_detected!`: AVX-512F, else AVX2, else the
   scalar bodies of #509, which stay as they were. No environment
   variable; the tests pass the level as an argument.
   - *Cholesky.* Columns in blocks of 8 (4, 2, 1 at the end). A vector
     holds one column's entries of `W` consecutive rows (4 with AVX2, 8
     with AVX-512F), a register per column. The steps `k` left of the
     block are one loop over `k` for those `W x 8` entries: the rows'
     `l_ik` is one load from row `k` of the upper triangle (`L^T`), each
     `l_jk` a broadcast, then `x = x - l_ik * l_jk` with a separate
     multiply and subtract. The steps inside the block follow in the
     registers; the division by the pivot is one vector division for the
     `W` rows. The block's own rows take their steps inside the block one
     row at a time in scalar code, with #509's pivot test.
   - *Diagonal of the inverse.* A vector holds one component of `W`
     right-hand sides `e_i0 .. e_(i0 + W)`, rows in blocks of 8 as above,
     the squares summed per lane in row order. All `W` start at row `i0`;
     the rows above a right-hand side's own stay `+0` (`0 - l * 0 = +0`,
     `+0 / l_jj = +0`, `+0 + 0 * 0 = +0`), so the padding changes no bit.
   - #509's four-step pass is not what was vectorised. With the pass
     alone in vectors the row form gained nothing (table below): the
     chain `l_ik -> l_i,k+1` (a division, a multiply and a subtract per
     step, about 19 cycles) and the set-up of 8,000 short passes bound it.
     Lanes across rows turn that chain into one vector division per `W`
     rows.
   - On return the upper triangle and the diagonal hold `L^T`, the same
     bits at every level. The strict lower triangle holds `L` only at the
     scalar level; nothing reads it afterwards.
2. **Tiles of channels, gathered** (`gather`, `tile_width`). An interval's
   channels go in tiles of up to 4 adjacent channels and at most 4 MiB of
   gathered cells (4 channels up to 18,396 rows, 3 up to 24,528, 2 up to 36,792, then 1; narrower when the solve has fewer than 4 tiles a thread:
   the cells are read in place as before). One pass over the rows copies
   the tile's cross-hand cells (model, data XY and YX, their weights; 56
   bytes a cell) and usable-cell masks into per-channel buffers; each
   channel is then accumulated from its buffer, row by row. A row's
   channels are adjacent in the inputs, where one channel's cells are a
   whole row of channels apart. One matrix is in use at a time, unlike
   #485's 16-channel tiles.

**aarch64** runs the scalar bodies (#509's code, unchanged). A NEON body
of the same form would use two lanes (`float64x2_t`; `vmulq_f64` and
`vsubq_f64` kept separate, never `vfmsq_f64`; `vdivq_f64`), with 32
registers. It is not built: the two-lane SSE2 form was slower than the
scalar four-step pass on both hosts here (below), and no aarch64 host was
available to measure or to test on. The gather is plain Rust and runs on
every target.

## Identity

- Unit tests (`cargo test --release --locked --lib cal::leakage`, 10 passed
  and 1 ignored on each host): glacier at levels scalar, AVX2 and
  AVX-512F; nash at scalar and AVX2.
  - `vector_levels_keep_every_bit`: n = 1..41, 61, 64, 127 and 254, the
    upper triangle poisoned before the call; `L^T`, the solve and the
    diagonal against #509's test-only `reference`, bit for bit, and a
    failing pivot at n = 64 and 254 failing at every level.
  - `solve_keeps_every_bit_of_the_reference_solve`: the whole `Solution`
    (`d`, flags, `chi2`, `neq`, `npar`, gauge, variances) on #509's seven
    problems, per level, and with tiles of 1, 2, 3, 4, 5 and all channels.
- Bench on glacier: every arm of every run gives #485's hashes
  (`0f866ee863241a59`, `734516f3c3ea7c29`, `570d78c90f45787d`);
  `cmp485.py` PASS with 100 % of the variances bit-equal.
- Bench on nash: main and every branch arm give the same hashes, and
  `cmp485.py` reports every line bit-equal, but the hashes are not #485's
  (`20747f1a85cd4217`, `956237978d30d34d`, `f22489cdf25327f6`; the
  variance hashes equal glacier's). **Post hoc, 2026-12-14:** the rule
  asked for #485's hashes on every host. The bench's input differs:
  `inhash.py` hashes the generated arrays, and with numpy 2.5.5 on both
  hosts `data` is `315fa77f28cd6a33` on Windows and `4b187f8a9cc43e33` on
  Linux, while the model, weights, flags and noise-free signal are equal.
  On nash the check read is therefore main against the branch, on the same
  input.
- The gain-hash and output-hash gates hold no Df solve (#485's note); they
  pass with unchanged references (Checks).

## Timing (cut timings, shared hosts)

Seconds for one `cal_df_solve`, 4 threads; the three invocation medians'
median. Arms: `main` 1574fc59; `avx2` the vector bodies capped at AVX2;
`simd` the vector bodies (10fd585c); `branch` with the gathered tiles.

**nash** (shared `--slots 4 --mem 8`, `nice -n 19 ionice -c3`, 08:13;
`t518-nash-3.log`; `branch` is 09c9d183, which differs from the pushed
code only by the narrowing for few channels, not reached on this bench):

| dumps x channels | main | simd | branch | branch vs main | branch vs simd |
| --- | ---: | ---: | ---: | --- | --- |
| 1 x 4,096 | 2.599 | 1.675 | 1.504 | -42.1 %, faster | -10.2 %, faster |
| 4 x 1,024 | 0.958 | 0.732 | 0.605 | -36.8 %, faster | -17.3 %, faster |
| 16 x 256 | 0.538 | 0.473 | 0.479 | -11.0 %, faster | +1.3 %, neither |

Earlier nash runs of the vector bodies alone: -34.3 / -25.4 / -15.8 %,
all faster (12-column blocks, `t518-nash-1.log`); -34.9 / -24.6 / -7.5 %,
faster, faster, neither (`t518-nash-2.log`).

**glacier** (shared `--slots 4 --mem 8`, daytime). Three runs; the host
was idle for the first only.

| run | arms | 1 x 4,096 | 4 x 1,024 | 16 x 256 |
| --- | --- | --- | --- | --- |
| 07:18, no other job (`-1.log`) | main / avx2 / simd, 12-column blocks | 0.597 / 0.429 / 0.337 | 0.210 / 0.167 / 0.146 | 0.142 / 0.138 / 0.134 |
| 07:49, 16 of 16 slots booked (`-2.log`) | main / avx2 / simd | 0.877 / 0.499 / 0.417 | 0.321 / 0.219 / 0.209 | 0.262 / 0.197 / 0.198 |
| 08:31, 12 slots booked (`-3.log`) | main / avx2 / simd / branch | 0.937 / 0.536 / 0.471 / 0.367 | 0.278 / 0.239 / 0.243 / 0.227 | 0.204 / 0.151 / 0.149 / 0.140 |

- Vector bodies against main: run 1 faster on all three (-43.6, -30.5,
  -5.6 %); run 2 faster, faster, neither; run 3 (branch) faster, faster,
  neither (-60.8, -18.3, -31.4 %; main's invocations spread 0.66-0.95 s).
- AVX-512F against AVX2 (`pieces518.py`): run 1 faster, faster, neither
  (-21.4, -12.6, -2.9 %); run 2 faster, neither, neither; run 3 neither
  on all (-12.1, +1.7, -1.3 %). Kept. Measured on Zen 4 only; no Intel
  AVX-512 CPU was measured.
- Gathered tiles against the vector bodies: run 3 neither on all (-22.1,
  -6.6, -6.0 %, inside the spread). Kept on nash's result; never slower.
- No glacier run after 07:18 had a quiet host, and none is an exclusive
  timing. The first run is of the 12-column build. A quiet rerun of the
  final code on glacier is open (For the coordinator).

**Few channels** (`t518-few-glacier.log`, 8 channels, 4 threads): tiles
of 4 left 2 jobs for 4 threads and took 2, 3 and 4 ms against 1, 1 and
3 ms without tiles (1, 4 and 16 dumps; slower by the rule). The tiles now
narrow until the solve has 4 jobs a thread; with that the three cases
equal the arm without tiles. The bench never has fewer than 256 channels.

**Post hoc:** the tile limits (4 channels, 4 MiB) were chosen from the
prototype's runs on this same bench (below), not frozen beforehand.

## Variants tried (kernel timings, n = 254, one thread, microseconds)

`kernel-variants/` is the program; `kernel-variants-<host>-<flags>.log`
its output (identity asserted for every variant before timing; glacier's
logs ran beside other jobs). Cholesky / diagonal of the inverse:

| variant | glacier | nash |
| --- | ---: | ---: |
| scalar four-step pass (#509) | 242 / 227 | 1,013 / 956 |
| pass in vectors, one row (AVX2) | 330 / 326 (234 / 244 in an earlier, quieter run) | 1,048 / 1,050 |
| pass in vectors, 4 rows share a pass, AVX2 | 273 / 238 (171-176 / 153-172 earlier) | 676 / 605 |
| the same, SSE2 | 276 / 340 | 831 / 817 |
| the same, AVX-512F | 229 / 209 | - |
| blocked, SSE2 (2 lanes), 12 columns | 293 / 251 | 953 / 858 |
| blocked, AVX2, 4 / 6 / **8** / 10 / 12 columns | 165 / 161 / **157** / 175 / 170 (Cholesky) | 623 / 594 / **585** / 627 / 622 |
| blocked, AVX-512F, 6 / **8** / 12 / 16 / 24 columns | 126 / **121** / 131 / 126 / 134 | - |
| blocked, tiles in memory, one sweep per step (AVX2 / AVX-512F) | 183-210 / 249-269 | 671-682 / - |

- The vector bodies time the same under the wheels' flags
  (`-C target-cpu=x86-64`; `#[target_feature]`): glacier AVX2 159 / 122,
  AVX-512F 122 / 88. Only the scalar bodies depend on the flags (348 /
  340 on glacier without x86-64-v3).
- **SSE2: null, not built.** Two lanes were slower than the scalar
  four-step pass on glacier and 6-10 % faster on nash; CPUs without AVX2
  keep the scalar bodies.
- **8 against 12 columns:** chosen on the kernel timings (6-11 % on the
  Cholesky). On the bench the two builds do not differ by the rule on
  either host (glacier run 3: neither on all three).
- **Not kept, null:** prefetching the strided lane loads 2, 6 or 16 rows
  ahead (no change); mirroring the lower triangle into the upper for
  plain loads (194 against 182 us); the sweep form.
- In the crate (`timings_of_the_kernels`, ignored test;
  `kernels-<host>-crate.log`, glacier's from 10fd585c): Cholesky with its
  copy 310 -> 163 (AVX2) -> 136 us (AVX-512F) on glacier and 1,042 ->
  609 us on nash; diagonal 257 -> 132 -> 92 us and 979 -> 536 us.

**Gather prototype** (`gather-prototype-on-f959ae2f.patch`,
`rungather.sh`: one build, the tile width from a prototype-only
environment variable that is not in the branch; against no tiles):

| channels to a tile | glacier 1 x 4,096 / 4 x 1,024 / 16 x 256 | nash |
| --- | --- | --- |
| 2 | -2.8 / -1.9 / **-6.7 %** (faster) | **-9.4 / -13.6** / -2.6 % |
| 4 | -3.9 / +1.9 / +9.7 % | **-10.2 / -17.7** / +1.8 % |
| 8 | -4.2 / +7.1 / +16.4 % (slower) | -8.6 / -19.6 / +20.0 % (slower) |
| 16 | -3.1 / +21.4 (slower) / +20.1 % (slower) | -9.5 / -13.9 / +26.8 % (slower) |

Wide tiles lose with many dumps to an interval, as #485's 16-channel
tiles did: the gathered cells (56 bytes x rows x channels) leave the
cache. Hence 4 channels and 4 MiB, which makes 16 x 256 (32,256 rows)
use 2.

## Checks

- `cargo fmt --check`; clippy `--all-targets -D warnings` for `core/` on
  stable (1.99.1) and on 1.93: clean. `as_chunks`, no `chunks_exact`.
- `python tools/check_all.py --quick` on glacier under
  `heavy_lock.py run --slots 6 --mem 16` (PowerShell), 1,809 s: FAIL on
  two tests only, both `tests/test_licence_register.py` (the new
  `leakage_simd.rs` had no row in
  `research/results/mit-relicense-audit/files.csv`); 2,777 passed, 174
  skipped, 1 xfailed; every other stage passed, the Linux leg included
  (167 passed); gain-hash gate PASS, output-hash gate PASS, no reference
  changed. The row was added and that test file rerun: 4 passed. The
  whole quick check was not run again after the row.
- CI on the pushed branch at 313d2155: `tests` (Linux and Windows) and `docs` green; a later push only edits this line.
- Not run: the full `check_all.py` (CASA, QuartiCal and WSClean gates).
  Neither gate holds a Df solve; left to the coordinator's merge check.
- aarch64 was neither built nor tested here (no target installed, no
  host); CI's wheels job builds it if the pull request triggers it.

## For the coordinator

- Ships: vector bodies (AVX2, AVX-512F, run-time choice, scalar
  fallback) and gathered tiles of up to 4 channels. Bits unchanged at
  every level and tile width. nash: -42 / -37 / -11 % against main, all
  faster. glacier: -44 / -31 / -6 % for the vector bodies on a quiet host
  (12-column build); the later runs were on a loaded host.
- Open, to do or to file: a quiet (21:00-07:00, exclusive) glacier run of
  `all509.sh` with main, the AVX2-capped build, 10fd585c and the branch,
  to settle the AVX-512F piece and the tiles on Zen 4 properly.
- `leakage_simd.rs` carries the MIT header of new files but is a
  submodule of `leakage.rs` and repeats two of its loops (`step`,
  `finish_row`); the coordinator may want the header to follow
  `leakage.rs`.
- The strict lower triangle of the factor is scratch at the vector
  levels; a later reader of `L` there must use the upper triangle.
- Candidate issues (kind:speed, area:calibrate): a NEON body once an
  aarch64 host exists; lanes = columns for step 1 of the block (fewer
  broadcasts on AVX2); two row groups interleaved per block (the FP-add
  port binds on Broadwell); AVX-512F on an Intel host; the accumulation
  itself, now the larger share with many dumps (16 x 256 gains least).
- Scratch removed: glacier `~/Build/tmp/20261214-df-simd-518`, nash
  `~/rang-data/outputs/20261214-df-simd-518`. The worktree
  `~/Worktrees/rang/df-simd-518` stays until the merge.
