# cal-hot-517: calibrate's per-block NumPy passes on dev-cal

Branch `cal-hot-517` from main dd596cd5, 2026-12-14, hosts nash
(measurements) and glacier (tests). Issue #517 lists the hot spots the
#513 profile left in `rang-core calibrate` on dev-cal:
`cal_gain.row_weights` (43 s), the per-term whole-band `_pre_apply` (52 s),
`cal_gain.model_divided` (39.6 s, Gpol) and `sigma_weights` (24 s), and
asks why Asec takes 165 s. An engineering change that must not alter
results: bit-identity, a cut timing, no claim.

Status: measured. **Outputs identical; dev-cal calibrate 423.3 -> 374.7 s
mean of 3 + 3 runs on nash (-11.5 %, ranges 46 s apart: Faster by the
frozen rule), user + sys 1,753 -> 1,627 s (-7.2 %). Cut timings on one
host.** The decision rule below was committed (264056c7) before any timing
run. `_pre_apply`'s kernel and Asec are reported, not changed (section 4).

## 1. Profile (main dd596cd5, nash, `time/main-prof/`)

`prof517/` (after `prof513.py`): wall-clock timers around the functions, per
calibrate step, installed by a `sitecustomize.py` so that the spawned child
(Gsec, Asec, F; issue #82) is seen too. 419.9 s elapsed; tables and FLAG
those of the unprofiled runs.

Steps (s): K 55.5, G 31.0, B 32.2, extendflags 38.8, then the parent lane
Gpol 93.2, Kcross 20.5, Xf 21.0, Df 44.7 (179 s) beside the child lane
Gsec 31.0, Asec 161.1, F 22.8 (215 s). **The child lane sets the wall time
after extendflags**, so of the functions' seconds only those in K, G, B,
Gsec and F can show in the elapsed time; Gpol to Df's are CPU seconds.

Inclusive seconds per function (calls):

| Function | K | G | B | Gsec | F | Gpol | Kcross | Xf | Df | sum |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `prepare` | 12.9 (60) | 21.1 (60) | 21.9 (60) | 12.8 (24) | 12.2 (24) | 65.7 (30) | 14.3 (30) | 15.0 (30) | 31.7 (60) | 207.4 |
| `cal_gain.row_weights` | 8.07 | 8.32 | 8.40 | 3.37 | 3.37 | 2.87 | 2.85 | 4.09 | 5.83 | 47.2 |
| `cal_gain._pre_apply` | - | 6.85 | 7.57 | 3.93 | 3.83 | 6.72 | 7.33 | 7.16 | 17.18 | 60.6 |
| of it `cal_apply.apply` | - | 6.50 | 7.21 | 3.70 | 3.69 | 6.34 | 6.97 | 6.98 | 16.44 | 57.8 |
| of that `cal_apply.pack` | - | 0.26 | 0.52 | 0.27 | 0.27 | 0.51 | 0.82 | 0.97 | 1.36 | 5.0 |
| `cal_gain.sigma_weights` | - | 5.32 | 5.33 | 2.09 | 2.11 | 2.65 | 2.64 | 2.65 | 5.30 | 28.1 |
| `cal_gain._weights` (ones) | 3.01 | - | - | - | - | - | - | - | - | 3.0 |
| `cal_gain.model_divided` | - | - | - | - | - | 38.55 | - | - | - | 38.6 |

On the lane that sets the wall (K, G, B, Gsec, F): `row_weights` 31.5 s,
`_pre_apply` 22.2 s, `sigma_weights` 14.9 s, `model_divided` 0 s.

## 2. The changes (`python/rang/cal_gain.py`, `cal_apply.py`, `cal_pol.py`)

Python only; no Rust. Main's expressions stay in the module as the tests'
references (`_row_weights`, `_over_channels`, `_model_divided`).

- **`row_weights`, weights known per row (the counted path).** On dev-cal
  every solve's weights are the same in every channel of a row: unit
  weights (K, `data.weights: uniform`) or `1/SIGMA^2` of a (row, corr)
  SIGMA (the terms with pre-applied tables). Main summed 1,024 copies of
  that value per row and hand, masked by the flags, in float64. The sum
  adds `n` copies of a float32 `v` and zeros: every partial sum is `k v`
  with `k <= n < 2^29`, at most 24 + 29 = 53 significant bits, so exact in
  float64 in any order of summation, and the result is `n v`, which one
  product gives exactly. `prepare` now hands `row_weights` the per-row
  values (`per_row`) and the rows' own flags (`skip`: FLAG_ROW, uvrange,
  autocorrelations) instead of OR-ing them into a copy of the cell flags;
  the function counts each row's unflagged channels per hand
  (`np.count_nonzero`) and multiplies. Kept on the sums' path (`None` from
  `_row_weights_counted`): weights other than float32; a hand holding a
  NaN, an infinity (the NaN's bits) or a negative zero (the zero's sign);
  2^29 channels or more. No unflagged channel gives the sum's +0.0 (not
  `0 * v`, which is -0.0 for a negative `v`). `calwt` factors are applied
  to `per_row` by the same float32 product as to the weights.
- **`row_weights`, weights per cell (WEIGHT_SPECTRUM, SIGMA_SPECTRUM):**
  main's expression in blocks of rows of `ROW_BLOCK_CELLS` (2^16) cells; a
  row's sum does not depend on the other rows (as #513's
  `frequency_averaged`). Does not run on dev-cal.
- **`sigma_weights` (and a (row, corr) WEIGHT):** the copy of the per-row
  values over the channels (`over_channels`) writes a row's four float32
  as one 16-byte element per channel through a void view, not a
  four-element inner loop per channel. A copy of the same bytes.
- **`model_divided`:** main's loop on blocks of rows of `ROW_BLOCK_CELLS`
  cells a hand; every value is an element-wise expression of its own cell.
- **`_pre_apply` / `cal_apply.apply`:** the kernel reads the bool flags
  through a uint8 view (was a uint8 copy) and writes the returned bool
  array itself (was a uint8 array copied to bool; the kernel writes
  `u8::from(bool)` into every byte, `core/src/cal/apply.rs`), and
  `_pre_apply` no longer ORs the input flags into the returned ones (the
  kernel starts from them). Three passes over a block's flags less per
  call. **The kernel itself is not touched** (section 4).

`micro517.py` (nash, one read block of 4,883 x 1,024 x 4, best of 3,
`micro.log`; bytes equal in every line):

| | main | branch |
| --- | ---: | ---: |
| `row_weights`, per-row weights (with the OR of the rows' flags) | 0.155 s | 0.010 s (counted) |
| `row_weights`, weights per cell | 0.156 s | 0.057 s (blocks of 2^16; 2^12 0.087, 2^14 0.066, 2^18 0.055, 2^20 0.055) |
| copy over the channels (`sigma_weights`) | 0.083 s | 0.050 s (void view; complex128 view 0.047, 2 x uint64 0.084) |
| `model_divided` | 1.543 s | 0.789 s (blocks of 2^16; 2^12 0.970, 2^14 0.845, 2^18 0.788, 2^20 1.030) |
| the three flag passes around the apply kernel | 0.013 s | 0 |

## Decision rule (written before the timing runs)

Identity (required): `tools/dev_bench.py dev-cal`, main against itself and
the branch against main, `differences: []`; the 210 calibrate table files
and the MS's FLAG equal in all timing runs; the new tests
(`tests/test_cal_hot_517.py`); the quick check with unchanged gain-hash and
output-hash references. A piece that breaks any of these is dropped.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal (the run
root's own copy of the fixture and of D's cfg), nash, heavy lock shared 10
slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`, 3 runs per arm
interleaved main, branch, branch, main, main, branch (`drive.sh`), wall =
`/usr/bin/time -v` elapsed. Cut timings on a shared host. The rule of
`research/results/fieldcache-ws-477/` and `df-rest-513/`:

- **Faster**: branch mean wall at least 2 % below main's and the arms'
  ranges apart.
- **Slower**: at least 2 % above with ranges apart: not merged.
- **Null**: anything else; recorded as such.

**Expected: Faster, by 25 to 40 s (6 to 9 %).** From the profile and the
micro-benchmark, on the lane that sets the wall: `row_weights` 31.5 s ->
about 2 s plus the OR it no longer needs, `sigma_weights` 14.9 -> about
9 s, `_pre_apply` 22.2 -> about 19 s. `model_divided` (38.6 -> about 20 s)
and the Gpol to Df shares are CPU seconds only.

Also reported, not deciding: the steps' seconds, user + sys CPU, the
functions' seconds in a profiled run of each arm.

## 3. Result

Arms: main dd596cd5 (`venv-main`, release wheel built on nash in 381.3 s)
and the branch at 264056c7 (`venv-branch`: main's wheel with the branch's
`python/rang/*.py` copied over it; the branch changes no Rust;
`overlay.sha`). All runs on nash, 2026-12-14 02:58 to 04:31 (nash's clock), shared 10
slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`; no other job
held the lock after any run (`lock-after.txt`). The 1-minute load average
before the timed runs was 3.0 to 3.6 (`times.tsv`); it was 0.1 four minutes
after the last run, so most of it is the previous run's own tail, not
shown to be anything else.

### Identity: holds

- `dev_bench dev-cal`: main-2 against main-1 `differences: []`, branch-1
  against main-1 `differences: []` (`bench/`).
- The 210 calibrate table files (`tables.sha`) and the MS's FLAG
  (`flag.sha`) are equal in all nine calibrate runs (3 + 3 timed, the three
  profiled).
- Tests (`tests/test_cal_hot_517.py`, 34; run again on the merged branch):
  - counted row weights against main's sums at 1, 7, 8, 9, 17, 129, 257,
    1,023, 1,024 and 4,096 channels, 0 to 64 rows, values near float32's
    largest, subnormal, negative, zero and 1/3, flags of three densities
    with wholly flagged rows and rows with one unflagged channel, with and
    without `skip`: bytes equal; rows of negative weights wholly flagged
    give +0.0;
  - NaN (both signs), infinities and negative zero in a parallel hand,
    float64 weights, non-bool flags: the counted path declines and the
    blocked sums equal main's bytes (NaN bits, zero signs);
  - the blocked sums of per-cell weights with NaN and infinities at six
    block sizes, broadcast, reversed and float64 inputs;
  - `over_channels` against the broadcast copy (float32 x 4, float64 x 2,
    other layouts on main's path, a NaN payload, -0.0, empty shapes);
  - `model_divided` against the whole-array function with zero, NaN,
    infinite and 1e-30 models, non-finite data and weights, five block
    sizes, broadcast and reversed inputs; inputs not written;
  - `cal_apply.apply` with contiguous bool flags against the same flags
    as a non-contiguous array and as uint8 (main's copying path): data and
    flags equal, the returned flags bool, bytes 0 or 1, holding the input;
  - the solves: K (unit weights, WEIGHT, averaged), G (plain, unit, with K
    pre-applied, averaged, chunked, `p`, `p` with CASA's phase weights),
    Gpol (with and without CASA's phase weights, averaged, chunked),
    Kcross, Xf and Df (whole and chunked), and G, Gpol, Kcross, Df with
    `solve_calwt` and Xf with `calwt` (the factors on the per-row
    values), with small blocks: every `row_weights` call's result equals
    main's sums of the weights it was given, and every table
    column's bytes equal main's path (the sums, the broadcast copy, the
    whole-array division, and the kernel fed a uint8 copy and its uint8
    output copied to bool, which also asserts every output byte is 0 or 1
    and holds the input flag), and once more with the counted path off.
- Quick check on glacier at 264056c7 (`check_all.py --quick` inside
  `heavy_lock.py run --slots 4 --mem 12`, PowerShell): PASS in 1,630 s
  (Linux leg 82 s): Rust 452 core tests, pytest 2,773 passed / 174 skipped
  / 1 xfailed, gain-hash gate PASS (read from the archive), output-hash
  gate PASS (`win32-amd64`, reference 079b840a). No reference changed. CI
  `tests` and `docs` green on 264056c7.
- Again with origin/main db4e9c36 merged in and the calwt tests (code of
  aa8e4162): PASS in 1,704 s (Linux leg 68 s): Rust 456 core tests, pytest
  2,774 passed / 174 skipped / 1 xfailed, gain-hash gate PASS, output-hash
  gate PASS (main's references, the lightcurve case included).

### The functions (profiled run of each arm, `time/*-prof/prof.*.json`)

Seconds over all nine solve steps (wall lane: K, G, B, Gsec, F):

| | main | branch | wall lane, main -> branch |
| --- | ---: | ---: | --- |
| `prepare` (all) | 207.4 | 112.7 | 80.8 -> 34.3 |
| `row_weights` (main: without the OR of the rows' flags) | 47.2 | 3.9 | 31.5 -> 2.3 |
| `_pre_apply` | 60.6 | 43.7 | 22.2 -> 15.1 |
| `model_divided` (Gpol) | 38.6 | 19.2 | - |
| `sigma_weights` (branch: `sigma_weights_rows`, from `branch-prof2`) | 28.1 | 17.5 | 14.9 -> 8.7 |

The first profiled branch run had no timer on the branch's
`sigma_weights_rows`; a second (`time/branch-prof2/`, 376.4 s, with timers
on it, `over_channels` and `_weights_rows`; tables and FLAG equal, the
ninth run) gives the figure. Unit weights for K (`np.ones`) are unchanged
at 3.0 s.

`_pre_apply` fell by more than the micro-benchmark's three flag passes
(0.013 s a block, about 5 s over all calls): 16.9 s. Consistent with
copies that cost more inside the stage (fresh pages each call) than
best-of-3 on a warm heap; not shown.

### Timing (`time/`, `times-collected.tsv`; cut timings, nash)

| run | wall s | user s | sys s | prepare s | K | G | B | Gsec | Asec | F | Gpol | Kcross | Xf | Df |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | 423.6 | 1388.4 | 366.1 | 312.8 | 56.5 | 31.3 | 32.2 | 30.9 | 164.0 | 22.7 | 93.3 | 20.3 | 20.9 | 44.6 |
| main-2 | 423.8 | 1388.8 | 362.9 | 309.9 | 56.0 | 30.8 | 32.2 | 30.9 | 164.7 | 22.9 | 90.2 | 20.4 | 20.7 | 44.6 |
| main-3 | 422.6 | 1399.1 | 354.9 | 308.9 | 55.9 | 31.0 | 33.3 | 30.4 | 163.8 | 22.8 | 92.4 | 20.4 | 19.6 | 43.7 |
| branch-1 | 376.4 | 1326.9 | 304.9 | 214.3 | 47.9 | 16.8 | 17.9 | 25.6 | 164.8 | 17.5 | 68.5 | 13.8 | 13.7 | 31.9 |
| branch-2 | 371.4 | 1318.4 | 303.4 | 213.0 | 47.5 | 17.1 | 17.7 | 25.1 | 160.0 | 17.3 | 66.7 | 14.0 | 13.9 | 31.6 |
| branch-3 | 376.4 | 1324.2 | 301.8 | 211.2 | 48.0 | 17.2 | 18.0 | 25.3 | 164.6 | 16.8 | 66.1 | 14.0 | 13.6 | 31.8 |
| mean main | 423.3 | 1392.1 | 361.3 | 310.5 | 56.1 | 31.0 | 32.6 | 30.7 | 164.2 | 22.8 | 92.0 | 20.4 | 20.4 | 44.3 |
| mean branch | 374.7 | 1323.2 | 303.4 | 212.8 | 47.8 | 17.0 | 17.9 | 25.3 | 163.1 | 17.2 | 67.1 | 13.9 | 13.7 | 31.8 |
| branch / main | -11.5 % | -5.0 % | -16.0 % | -31.5 % | -14.8 % | -45.1 % | -45.1 % | -17.6 % | -0.6 % | -24.6 % | -27.0 % | -31.6 % | -32.7 % | -28.3 % |
| main-prof (timers) | 419.9 | 1383.1 | 363.3 | 313.0 | 55.5 | 31.0 | 32.2 | 31.0 | 161.1 | 22.8 | 93.2 | 20.5 | 21.0 | 44.7 |
| branch-prof (timers) | 375.5 | 1323.7 | 302.9 | 212.9 | 47.4 | 16.8 | 17.7 | 25.0 | 164.5 | 17.5 | 66.7 | 15.3 | 14.0 | 31.8 |

Wall is `/usr/bin/time`'s elapsed; `prepare` the steps' seconds summed.
Peak RSS 4.61 -> 4.48 GB. `dev_bench` (one run
per arm after the timing runs): 424.9 and 434.9 s (main twice; the second
with 13.7 s of I/O wait against 7.1) -> 377.1 s, CPU 1,751.8 / 1,762.3 ->
1,632.7 s.

### Verdict

- **By the frozen rule: Faster.** 423.3 -> 374.7 s (-48.6 s, -11.5 %);
  slowest branch run 376.4 s, fastest main run 422.6 s; the two profiled
  runs agree (419.9 and 375.5 s). User + sys 1,753.4 -> 1,626.5 s
  (-7.2 %).
- More than the 25 to 40 s expected: `_pre_apply` and the rest of
  `prepare` (which held the OR of the rows' flags) fell by more than the
  micro-benchmark's figures.
- Where the wall went: K -8.3, G -14.0, B -14.7 s before the fork (-37 s);
  the child lane Gsec -5.4, F -5.6 s, Asec unchanged (-12 s). The parent
  lane's Gpol to Df fell by 51 s (177 -> 127 s), which does not show in
  the wall: the child lane (Gsec, Asec, F: 206 s) is the longer one.
- A cut timing on one host (nash, 8 threads, dev-cal: 558,558 rows x 1,024
  channels, D's configuration). Not a full-size figure.

## 4. Reported, not changed

### `_pre_apply`: the kernel

After the change `_pre_apply` is `cal_apply.apply` (43.7 s over the nine
steps, 5.1 s of it `pack`): the Rust kernel `cal::apply` and its two fresh
output arrays. Per block of 5 million cells on 8 threads: 70 ms for K
alone (G), 83 ms for K and G (B), about 200 ms for Xf's and Df's five
tables. The kernel computes each visibility in float64 with one complex
division per correlation and term; a faster form (the product of the
terms' gains first, one division; or float32) changes the rounding, so
none was tried: it cannot keep every bit. What could, untested: the
per-row `Vec` of table offsets and the per-call `Table::new`; no profile
of the kernel was taken.

### Asec (161 to 165 s): where it goes

Asec is the secondary's apply and flag (`applycal` to CORRECTED_DATA, then
`flag_corrected`, the Tricolour port, on it), on field J1609+2641: 117,180
rows in 4 scans of 29,295 rows. From `time/main-prof/prof.*.json` (child
process) and the step record:

| Part | s |
| --- | ---: |
| `core_flag.flag_rows`, 4 calls (one per scan), the step's `solve` | 99.6 |
| rest of `flag_corrected` (reads of CORRECTED_DATA and FLAG, FLAG write) | 7.5 |
| `applycal`: `WriteBack.write` of CORRECTED_DATA (18.9 GB written, column added) | 26.4 |
| `applycal`: `_read_chunk` (DATA, FLAG; 19.5 GB read in the step) | 14.5 |
| `applycal`: `_compute_chunk` (the apply kernel 3.3 s of it) | 10.7 |
| `applycal`: rest | 2.4 |
| step total | 161.1 |

- 62 % is the flagger's core call: about 25 s a scan of 29,295 rows x
  1,024 channels, the four scans one after the other. `firstpass_UHF.yaml`
  runs two `sum_threshold` passes (windows 1 to 8, then 32 to 128
  channels; 5 background iterations, 3 major iterations each) between
  static masks and NaN flags.
- 33 % is `applycal`, half of it writing a CORRECTED_DATA column that the
  step itself adds and the flagger then reads back (2.9 s of
  `read_rows`).
- The branch does not change Asec (164.2 -> 163.1 s mean; its apply call
  2.5 s against 3.3 s).

Leads, none tried (flagging is out of this task's scope):

- the four scans' `flag_rows` calls in parallel, if the core call does
  not already use the 8 threads (not measured here: user time per step is
  not recorded);
- flag the corrected visibilities from memory and write only FLAG, when
  no later step reads this CORRECTED_DATA (the apply stage writes its own):
  up to 26 s of writing and the read-back;
- with Asec at 163 s the child lane (206 s) is now 79 s longer than the
  parent lane (127 s): moving F, or the next thing that can run beside
  Asec, does not help; only Asec itself shortens the stage further.

### Receipts

`times-collected.tsv` (`collect.py`), `times.tsv` (the driver's, with lock
waits and load), `time/<arm>-<n>/` (`time.txt`, `tables.sha`, `flag.sha`,
`lock-after.txt`, the calibrate `summary.json`; `prof.<pid>.json` for the
profiled runs: the lower pid is the parent), `bench/` (three `bench.json`
and `dev_bench`'s lines), `cfg/dev-cal.yaml`, `overlay.sha`, `micro.log`,
`drive.log`, `setup.log` (the build), `nash.sh`, `drive.sh`, `prof517/`,
`micro517.py`. The run root on nash
(`~/rang-data/outputs/20261214-cal-hot-517`) is removed.

## For the coordinator

- Ready to merge on ordinary checks (no result changes, references
  unchanged; Python only). The full local check was not run by this
  session. Measured from base dd596cd5; origin/main db4e9c36 (df-chol-509,
  lightcurve-gate-515, gemclean-model-481) is merged in at aa8e4162: none
  of the three touches `python/rang/` (`git diff --name-only`), so the
  Python overlay timed is the merged branch's; df-chol-509 changes Df's
  solve in Rust (0.7 s of dev-cal's Df step), not in the timed wheel.
- `ROW_BLOCK_CELLS` is 2^16 from nash's micro-benchmark (`model_divided`
  0.789 s; 2^14 0.845 s). On glacier, beside the quick check, 2^14 was
  faster (0.30 against 0.42 s; whole array 0.47 s): one run, a loaded
  host; either size is faster than main and gives the same bytes.
- Not done, would want issues (kind: speed, area: calibration):
  - the apply kernel (43.7 s over the solve steps after this branch; 15 s
    on the wall lane): only bit-keeping work is open (table set-up,
    per-row allocations), measured first with a Rust profile;
  - Asec's two leads above (parallel scans in the flagger; no
    CORRECTED_DATA round trip), the only way to shorten the stage's wall
    further on dev-cal;
  - K's read (34.5 s of its 47.8 s) and `np.ones` for unit weights
    (3.0 s in K): an 80 MB array of ones a block that only the time
    average reads;
  - `model_divided` still 19.2 s (Gpol, CPU only): a kernel would have to
    reproduce NumPy's complex128 division bit for bit; not tried.
- System time fell 361 -> 303 s with the temporaries gone; the rest is
  fresh pages for the block-sized arrays that remain. Untested lead: glibc
  `mallopt` (no mmap for large blocks, no trim) would keep them mapped, at
  the cost of a larger resident set against the memory limit.
