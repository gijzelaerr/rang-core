# apply-terms-516: per-term passes in `cal::apply`

Branch `apply-terms-516` from main e6ee1ab9, 2026-12-14, hosts glacier
(tests, kernel bench) and nash (kernel bench, dev-cal). Issue #516, from
#511's null (`origin/apply-rows-511`, `research/results/apply-rows-511/`
there): with compact tables (#476) the whole-band chunk time goes to the
channel loop, which matched each term's kind per channel. An engineering
change that must not alter results: bit-identity, cut timings, no claim.

Status: measured. **Kernel 32-62 % faster on all four shapes of #476's
bench, nash and glacier (Faster by the frozen rule; whole band K B G T Df
1.484 -> 1.007 s, G T 0.724 -> 0.313 s on nash); dev-cal calibrate outputs
identical (`0 differences`; tables, FLAG, every column equal in six runs),
its CPU 1,670 -> 1,617 s (-3.2 %), its wall Null by the rule on a loaded
host. Cut timings, shared.** The decision rule was committed (6fd94464)
before any timing run.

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
  infinite, NaN): equal with NaNs as equal; all bits equal, NaN included,
  observed (printed, not asserted).
- `compact_tables_equal_full_band_tables_bit_for_bit` (#476's) passes
  unchanged, strict bits.
- **Teeth.** With Smith's `Re` branch changed to `ar scl + ai rat scl` (a
  rounding change) the Divisor test and the f64 tile test fail at their
  first case; the two tests through `apply` pass: the f32 store hides
  most f64 rounding differences, which is why the f64 test was added.
  With the tile offset dropped from `run`'s value passes (`bp + c0 * step`
  -> `bp`), `per_term_passes_equal_per_channel_loop_bit_for_bit` fails at
  its first chunk of more than 64 channels (window 7+65, chain K B G T Df,
  correct: value 512, the remainder tile's first channel, 3.348 against
  8.471); #476's test, whose chunks are at most 64 channels, passes.
  Reverted; `git diff -- core` empty after each mutation.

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
(`venv-branch`; `git diff 6fd94464 HEAD -- core/src/cal/apply.rs` touches
`mod tests` only), release wheels built on nash by `nash.sh build` (411.9 s and 570.6
s, shared 8 slots); `micro.sh`, each invocation its own shared 4-slot hold,
nice 19 / ionice -c3, ending 2026-12-14 16:14 (nash's clock; `nash-micro.log`). Glacier,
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
  32-35 %).
- First glacier attempt lost: `run516.ps1` named the interpreters `$M`,
  `$B` and the outputs `$m`, `$b`, one variable each in PowerShell, so
  every invocation after the first failed (its one good pair, gt whole
  band, read 0.351 against 0.159 s). Fixed and rerun in full; the table is
  the rerun.

### dev-cal calibrate: identity holds; wall Null by the rule, CPU -3.2 %

Arms as for the kernel on nash (`venv-main` e6ee1ab9, `venv-branch`
6fd94464). `drive.sh`, 2026-12-14 16:16 to 19:28 (nash's clock): 3 + 3
`rang-core calibrate` runs interleaved main, branch, branch, main, main,
branch, shared 10 slots / 24 GB, nice 19, ionice -c3,
`RAYON_NUM_THREADS=8`, then `dev_bench dev-cal` main, main, branch. The
host was busy: other sessions' jobs booked 37 to 43 of 44 slots and up to
316 of 320 GB, and the 1-minute load before the runs was 3.3 to 15.7
(`times.tsv`; its wall column includes the lock wait, up to 840 s). Every
exit code 0.

**Identity: holds.**

- `dev_bench dev-cal`: main-2 against main-1 `0 differences`, branch-1
  against main-1 `0 differences` (`bench/*.out`).
- In all six timing runs: the calibrate tables (`tables.sha`), FLAG
  (`flag.sha`), the MS's file list (`ms.files`) and every column of the
  main table (`ms.sha`, 24 columns; CORRECTED_DATA 0939e8b0..., as
  asec-521's) equal. The `ms.sha` files differ as files only by the
  `heavy_lock: waiting ...` lines the hashing job's lock wrote into them
  (stderr went to the same file); without those lines all six are equal.

**Timing** (`/usr/bin/time -v`, `time/*/time.txt`):

| run | elapsed | user + sys | peak RSS |
| --- | ---: | ---: | ---: |
| main-1 | 401.5 s | 1,671.8 s | 3.54 GB |
| branch-1 | 423.1 s | 1,608.0 s | 3.53 GB |
| branch-2 | 410.4 s | 1,613.6 s | 3.49 GB |
| main-2 | 648.0 s | 1,665.8 s | 3.49 GB |
| main-3 | 536.0 s | 1,673.7 s | 3.49 GB |
| branch-3 | 416.2 s | 1,627.9 s | 3.49 GB |

- **Wall: Null by the frozen rule.** Mean main 528.5 s (401.5-648.0),
  branch 416.6 s (410.4-423.1): 21 % lower, but the ranges overlap (main-1
  is below every branch run). main-2 and main-3 ran at loads of 15.7 and
  7.6 beside other sessions' jobs; the elapsed time here measures the
  host more than the code. Not claimed.
- **CPU, reported, not deciding: -3.2 %.** user + sys mean 1,670.4 s
  (1,665.8-1,673.7) against 1,616.5 s (1,608.0-1,627.9), ranges 38 s
  apart; `dev_bench`'s CPU agrees (1,665.5 and 1,652.2 s main, 1,623.8 s
  branch). About 54 CPU-seconds of the stage's pre-applies and Asec apply
  went (where in the stage, pre-applies or Asec's apply, was not
  measured); spread over 8 busy threads that would be about 7 s of wall,
  an estimate, below what this host resolved today (asec-521's quiet-host
  runs scattered 6 s).
- `dev_bench`'s walls (430.3, 393.5 s main; 455.7 s branch) carry I/O
  waits of 53.6, 22.4 and 74.9 s and its own I/O notes: not a timing.

## Conclusion

- The kernel is 32 to 62 % faster on #476's shapes, on both hosts, with
  equal outputs; the per-row whole-band chunk of K B G T Df now costs
  about two thirds of main's and G T under half.
- On dev-cal's calibrate stage the apply kernel is a small part: CPU -3.2 %
  (ranges apart), wall not resolved on a loaded host (Null by the rule).
- Outputs byte-identical on dev-cal; in the unit tests every value bit
  for bit except the sign and payload of NaN results under non-finite
  inputs (tolerance above).

## For the coordinator

- Branch `apply-terms-516`, quick check PASS at 4cac2636 (gates PASS,
  references unchanged); the full local check (oracles) was not run by
  this session. CI as in the hand-back.
- **NaN caveat.** Byte-identity is shown on dev-cal and the gate fixtures.
  With NaN or infinite visibilities, or non-finite gains, through chains
  with K, B, Df, Xf or KCROSS, an output NaN can carry another sign and
  payload than main's (unit tests: 1,752 and 2,769 of 41.9 M values with
  NaN/inf data and finite gains), so a hash comparison of such data (the
  batch-run bisect, for one) can report a difference where the values
  agree as NaN. The cause, operand order in the compiled code, is inferred
  from the expressions being the same, not shown by an experiment.
- A quieter dev-cal wall timing (or the next batch run) could resolve the
  stage's few seconds; not needed for an engineering merge.
- Nash run root removed (`~/rang-data/outputs/20261214-apply-terms-516`);
  compact results here. The first micro invocation booked 16 GB, the rest
  6 GB (`nash.sh` edited during the run; the kernel bench needs about 3).
