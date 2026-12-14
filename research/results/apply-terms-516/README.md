# apply-terms-516: per-term passes in `cal::apply`

Branch `apply-terms-516` from main e6ee1ab9, 2026-12-14, hosts glacier
(tests, kernel bench) and nash (kernel bench, dev-cal). Issue #516, from
#511's null (`origin/apply-rows-511`, `research/results/apply-rows-511/`
there): with compact tables (#476) the whole-band chunk time goes to the
channel loop, which matched each term's kind per channel. An engineering
change that must not alter results: bit-identity, cut timings, no claim.

Status: implemented; decision rule written before any timing run of the
branch (this section and the next). Results below.

## The change

`run` (`core/src/cal/apply.rs`) corrected one channel at a time: per
channel it loaded the four correlations, ran every term's flag rule (kind
matched per channel), then every term's values (kind and direction matched
per channel), then stored. Now, per row, per tile of 64 channels (4 KiB of
f64 values and their flags, in L1):

- load the tile (f32 to f64, as before);
- one flag pass per term in VisCal correct order (reversed list for
  corrupt, as before), the kind matched once per tile: `flag_diag`,
  `flag_df`; a channel-invariant term (step 0) ORs its four flags, worked out
  once, into the tile, and does nothing when none is set;
- one value pass per term in apply order, kind and direction matched once
  per tile (`apply_diag::<CORRECT>`, `apply_df::<CORRECT>`, const generics);
  a channel-invariant diagonal term forms `g_a conj(g_b)` per correlation
  once, and to correct, Smith's division's branch, ratio and scale once
  (`Divisor`), so per cell only `(ar + ai rat) scl`, `(ai - ar rat) scl`
  remain;
- store the tile (f64 to f32).

**NaN results.** Rust (like LLVM) leaves the sign and payload of a NaN
that arithmetic returns unspecified: the compiler may swap the operands of
`+` and `*`, and x86 returns the first operand's NaN or, for an invalid
operation such as `inf - inf`, its default NaN (sign set). The first run of
the new test, with infinite and NaN gains among the solutions, found an
output NaN of the old loop `0xffc00000` and of the new passes `0x7fc00000`
(window 17+1, chain K B G T Df, correct). Two compilations of one
expression can differ the same way. The second run counted them per chain:
none with finite solutions and finite data; with NaN and infinite *data*
(a few cells) under finite solutions, 1,752 and 2,769 output NaNs of other
bits in the chains with K, B, Df, Xf and KCROSS (none in the G T chain);
with zero, infinite and NaN solutions 10,098; of 41.9 M values in all.

**Tolerance (written before any timing run):** every output value that is
not NaN bit for bit equal to main's, every flag equal, and a NaN output
where main's is NaN (its sign and payload free). The tests assert that;
for finite solutions and finite data they assert all bits. On real data
the outputs must be byte-identical (dev-cal below): a NaN there would show
as a hash difference and be reported.

Values stay f64 between terms. Each cell sees the same operations on the
same values in the same order as in the per-channel loop: the flag passes
read only the tables and the cell's own flags (Df's rule reads the
accumulated parallel-hand flags, and the term order is kept), the value
passes read only the tables' flags, never the accumulated ones. `Divisor`
is `C::div` split in two, with the zero divisor (`ar / |br|`) and NaN (the
`else` branch) cases kept. Rust does not contract to FMA. The old loop stays
as the tests' reference (`run_full_band`, the pre-#476 row loop); there is
no runtime switch.

## Tests (`cargo test --release --lib cal::apply`, glacier: 24 passed)

- `tile_passes_equal_per_cell_code_in_f64` (added after 6fd94464, before
  any result was read): `flag_diag`/`apply_diag` and `flag_df`/`apply_df`
  on one tile against the per-cell code of the old loop, in f64 (before
  the f32 store), every bit: diagonal and Df, step 0 and 1, both
  directions, receptor flags on one side, both and none, input flags,
  tiles of 1, 2, 17 and 64 cells; 5,120 cells.
- `per_term_passes_equal_per_channel_loop_bit_for_bit`: `apply` against
  `run_full_band` (the per-channel loop on full-band tables), chunks of 1,
  1, 63, 64, 65, 130, 200 and 70 channels at first channels 0 to 130 of a
  200-channel band, five chains (K B G T Df; two G, Xf, KCROSS, Df on one
  channel, T; G T unflagged; two with zero, infinite and NaN solutions),
  NaN and infinite data in every other window, both directions, 1, 2 and 8
  threads: 240 cases, 41.9 M values. NaN bits as in the tolerance above.
- `divisor_equals_complex_div_bit_for_bit`: 331,776 quotients of 24
  special and random parts each (zeros of both signs, subnormal, huge,
  infinite, NaN): all bits equal, NaN included.
- `compact_tables_equal_full_band_tables_bit_for_bit` (#476's) passes
  unchanged, strict bits.
- **Teeth.** With Smith's `Re` branch changed to `ar scl + ai rat scl` (a
  rounding change) the Divisor test and the f64 tile test fail at their
  first case; the two tests through `apply` pass: the f32 store hides
  most f64 rounding differences, which is why the f64 test was added.

## Decision rule (written before any timing run of the branch)

Identity (required; a piece that breaks it is dropped):

- Rust: `compact_tables_equal_full_band_tables_bit_for_bit` (#476's, now
  the per-term passes against the per-channel loop, bit for bit, NaN
  included), the new `per_term_passes_equal_per_channel_loop_bit_for_bit`
  and `divisor_equals_complex_div_bit_for_bit` (bit for bit except that
  two NaNs are equal); a mutation of the new path must make them fail
  (teeth);
- the kernel bench's hash of corrected data and flags equal between arms on
  every shape;
- dev-cal on nash: `tools/dev_bench.py dev-cal` main against itself and the
  branch against main `0 differences`; in every timing run the calibrate
  tables (`tables.sha`), FLAG (`flag.sha`), every column of the MS
  (`ms.sha`) and the MS's file list equal across both arms;
- the quick check with unchanged gain-hash and output-hash references.

Timing, kernel (`b476.py`, #476's bench unchanged: 64 antennas, chains
`full` K B G T Df and `gt` G T, shapes 4 x 4,096 @ 0 and 64 x 64 @ 2,016,
`RAYON_NUM_THREADS=4`): main's extension against the branch's,
interleaved, 3 invocations x 3 runs per arm, shared 4-slot hold, on glacier
and on nash. Per shape, the median of the three invocation medians:

- **Faster**: branch at least 5 % below main and the ranges of the
  invocation medians apart;
- **Slower**: at least 5 % above with ranges apart (not merged);
- **Null**: anything else.

Timing, stage (dev-cal `rang-core calibrate` alone on a fresh copy, nash,
shared 10 slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 + 3
runs interleaved main, branch, branch, main, main, branch; wall from
`/usr/bin/time -v`): the rule of `research/results/cal-hot-517/` (mean
at least 2 % below with ranges apart: Faster; 2 % above with ranges apart:
Slower; else Null).

**Expected**: kernel Faster on `gt` (both terms channel-invariant: no
division setup per cell, two divisions per correlation and term fewer) by
20 to 50 %, smaller on `full` (B and Df are per channel and keep the
per-cell division), 10 to 30 %. Stage: probably Null; the apply kernel is
a part of calibrate's pre-applies and Asec, and the rest of the stage is
NumPy, the solvers and I/O.

## Results

### Kernel (`b476.py`): Faster on every shape, both hosts; hashes equal

Arms: nash, main e6ee1ab9 (`venv-main`) against the branch at 6fd94464
(`venv-branch`; the kernel code is unchanged since, 4cac2636 added a test
only), release wheels built on nash by `nash.sh build` (411.9 s and 570.6
s, shared 8 slots); `micro.sh`, each invocation its own shared 4-slot hold,
nice 19 / ionice -c3, 2026-12-14 15:58-16:14 (`nash-micro.log`). Glacier,
the main checkout's extension (main, built 11:56 by its check, `apply.rs`
there is main's) against this worktree's (built by its quick check at
4cac2636), `run516.ps1` inside one shared 4-slot hold, ending 2026-12-14 16:20
(`glacier-micro.log`). Median of the three invocation medians (range):

| host | chunk, chain | main | branch | change |
| --- | --- | --- | --- | --- |
| nash | 4 x 4,096 @ 0, gt | 0.724 s (0.649-0.739) | 0.313 s (0.291-0.329) | -57 %, Faster |
| nash | 4 x 4,096 @ 0, full | 1.484 s (1.462-1.550) | 1.007 s (0.972-1.093) | -32 %, Faster |
| nash | 64 x 64 @ 2,016, full | 0.378 s (0.356-0.390) | 0.250 s (0.247-0.252) | -34 %, Faster |
| nash | 64 x 64 @ 2,016, gt | 0.177 s (0.176-0.182) | 0.092 s (0.091-0.095) | -48 %, Faster |
| glacier | 4 x 4,096 @ 0, gt | 0.340 s (0.327-0.373) | 0.129 s (0.129-0.141) | -62 %, Faster |
| glacier | 4 x 4,096 @ 0, full | 0.679 s (0.677-0.743) | 0.456 s (0.450-0.478) | -33 %, Faster |
| glacier | 64 x 64 @ 2,016, full | 0.176 s (0.171-0.179) | 0.115 s (0.111-0.115) | -35 %, Faster |
| glacier | 64 x 64 @ 2,016, gt | 0.088 s (0.087-0.089) | 0.039 s (0.038-0.044) | -56 %, Faster |

- The hash of corrected data and flags is equal between the arms on every
  shape and invocation, on each host (the hosts' hashes differ from each
  other, as the bench's random data do between NumPy builds; within a host
  both arms read the same input).
- Within the expectation written above for `gt` (20-50 %: measured 48-62 %,
  above it on the whole band) and above it for `full` (10-30 %: measured
  32-35 %). The whole band is no longer slower per cell than the 64-channel
  window: `full` 1.007 s for 33 M cells against 0.250 s for 8.3 M.
- First glacier attempt lost: `run516.ps1` named the interpreters `$M`,
  `$B` and the outputs `$m`, `$b`, one variable each in PowerShell, so
  every invocation after the first failed (its one good pair, gt whole
  band, read 0.351 against 0.159 s). Fixed and rerun in full; the table is
  the rerun.

