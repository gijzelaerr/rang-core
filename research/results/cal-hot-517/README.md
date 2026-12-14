# cal-hot-517: calibrate's per-block NumPy passes on dev-cal

Branch `cal-hot-517` from main dd596cd5, 2026-12-14, hosts nash
(measurements) and glacier (tests). Issue #517 lists the hot spots the
#513 profile left in `rang-core calibrate` on dev-cal:
`cal_gain.row_weights` (43 s), the per-term whole-band `_pre_apply` (52 s),
`cal_gain.model_divided` (39.6 s, Gpol) and `sigma_weights` (24 s), and
asks why Asec takes 165 s. An engineering change that must not alter
results: bit-identity, a cut timing, no claim.

Status: implemented, the decision rule below frozen; **not yet timed**.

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
| `prepare` | 12.9 (60) | 21.1 (60) | 21.9 (60) | 12.8 (24) | 12.2 (24) | 65.7 (30) | 14.3 (30) | 15.0 (30) | 31.7 (60) | 207.6 |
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
