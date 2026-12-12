# lightcurve-482 (issue #482): one DFT pass for light curve and dynamic spectrum; `outside_grid` without the full array

Engineering change (AGENTS.md, Claims): byte-identity and a timing on a cut.
Branch `lightcurve-482` from origin/main `9d766f5e`, code at `58a058e8`.
Timings: **host nash** (2 x Xeon E5-2695 v4), 2026-12-12 22:09 to 22:45
SAST, shared lock holds (`heavy_lock.py run --slots 12 --mem 32`, nice 19,
ionice -c3, `RAYON_NUM_THREADS=12`) beside an 8-slot fixture build: **cut
timings on a shared host**, no exclusive run. Scripts and records in `nash/`.

Both ideas are from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T02:30, item 4; issue #482).

**Verdict.** Outputs byte-identical in every run; `rang-core lightcurve
--channels-out 16` on the dev-img-3k cut (225 integrations, 1,024 channels,
32 positions): wall **96.2 -> 61.9 s (-36 %)** without snapshots and
**152.4 -> 114.7 s (-25 %)** with 15 snapshots of 15 integrations (medians of
3 interleaved runs per arm). The DFT stage halves (70.8 -> 36.4 s); the
grid-edge count goes from about 9 s to 0.3 s per run. Peak RSS is unchanged
in both configurations (null: the peak is not the removed array). Without
`--channels-out` the DFT path is the old one and unchanged; the grid-edge
count is faster in every snapshot run, with or without it.

## 1. The audit's claims, checked before any code

`grep -rn "dft_grouped\|outside_grid" core/src python/rang` at `9d766f5e`
(the issue's line numbers were stale):

| Claim (issue #482) | Finding |
| --- | --- |
| (1) with `--channels-out M`, `dft` and `dft_grouped` both run, every sin_cos twice | Holds: `python/rang/lightcurve.py:651-652`, two calls per interval; `core/src/lightcurve.rs` `dft_sums` and `dft_sums_grouped` each evaluate `(sc * b).sin_cos()` per row, channel and position. |
| one pass can give both, byte-identical | Holds only with **two accumulators**. The full-band sum is not the sum of the group sums in floating point (the existing Rust test holds them to 1e-9 only), so the one-pass kernel adds each term to the full-band sum and to its group's sum, each in its own kernel's order. |
| (2) `outside_grid` allocates (2016, 2, 4096) float64, 132 MB per dump | Holds: `lightcurve.py:435-442`, `np.abs(uvw[:, :2, None]) * (freq / c)`, rows x 2 x channels float64 (plus the boolean arrays). It runs only with snapshots (not with `--no-images`), once per interval, so with `--interval-steps N` it is N times larger: 480 MB at 15 integrations of this cut. "79 GB per 600 dumps" is allocated and freed in turn, not held. |
| pre-filtering rows by max(\|u\|, \|v\|) x freq.max()/c gives the same count | Holds, with the operand order kept: `\|u\| * (f / c)` is a rounded product of non-negative factors, which does not decrease when a factor grows, so a row below the edge at the highest frequency has no sample at or beyond it. |
| (3) phasor recurrence, 8-12x, within 1e-13 | Not done: not byte-identical by the issue's own text. Open (section 5). |

## 2. The change

- `core/src/lightcurve.rs`: `dft_sums_with_groups` (new). The loop of
  `dft_sums_grouped` with a second accumulator: `term = wt * (re cos - im
  sin)` once, added to `full.numerator[s]` and `grouped.numerator[s * groups
  + g]`; weight sums and sample counts likewise; the same 64-row blocks,
  added in block order. `dft_sums` and `dft_sums_grouped` are untouched (the
  old path, and the reference of the tests).
- `core/py/src/lightcurve.rs`, `lib.rs`: `rang._core.lightcurve_dft_with_groups`.
- `python/rang/lightcurve.py`: `dft_with_groups` (the two functions'
  post-processing, unchanged); `light_curves` calls it when `channels_out`
  is given and `dft` otherwise. `outside_grid` selects the rows with
  `not (max(|u|, |v|) * max(freq / c) < limit)` (a NaN coordinate keeps its
  row) and expands those, 64 at a time (4 MB at 4,096 channels), with the
  old expression; a negative or NaN frequency expands every row.

## 3. Byte-identity

| Check | Result |
| --- | --- |
| Rust `one_pass_sums_equal_the_two_kernels_bit_for_bit_at_1_2_and_8_threads` | 1,037 rows (not a multiple of 64), 24 channels, 3 positions, zero weights, groups 1, 3, 8, 24: `to_bits` equal to `dft_sums` and `dft_sums_grouped` at 1, 2 and 8 threads |
| pytest `test_one_pass_dft_equals_the_two_kernels_bit_for_bit` | `dft_with_groups` against `dft` and `dft_grouped` (bytes, dtypes, shapes, a group without weight), in a fresh interpreter at `RAYON_NUM_THREADS` 1, 2 and 8, one digest |
| pytest `test_dynamic_spectrum_run_equals_the_two_pass_run` | `light_curves(channels_out=4)` against the two-pass route and against a run without `channels_out` |
| pytest `test_outside_grid_counts_as_the_full_product_did` | the old expression as reference: samples exactly on the edge, one ulp either side, zero weights, no row and every row beyond, reversed and single frequencies, NaN and infinite uvw, NaN and negative frequency; 4 pixel sizes |
| nash, real data (section 4) | `dyn`: 7 runs, `img`: 6 runs, `img8`: 2 runs; within each configuration every file has one SHA-256 over both arms |
| quick check on `58a058e8` (glacier) | PASS: pytest 2,727 passed / 174 skipped / 1 xfailed; gain-hash and output-hash gates PASS, references unchanged |

Files compared on nash: `lightcurve.csv`, `dynspec.csv`, the 15 snapshot FITS
(`img`, `img8`) and `lightcurve.json` **without its `seconds` block** (wall
times; the only field excluded). Runs used `--no-receipt`. The `img8` pair
(8 arcsec pixels) counts 2,305,656 weighted samples beyond the edge in both
arms; at 4 arcsec the count is 0 in both (`nash/compare.json`).

**The output-hash gate does not run `lightcurve`** (`tools/output_hash_gate.py`
has no light-curve case), so its PASS says only that nothing else moved.
Adding a case is not done here.

## 4. Timings (cut timings, host nash, shared)

Input: a copy of `~/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms` (UHF,
target scan 4, field 3, 439,425 rows, 225 integrations, 1,024 channels,
34 GB) in the run root. `rang-core --no-receipt lightcurve <ms> --positions
positions.csv --field 3 --no-model --channels-out 16`, 32 positions within
0.4 degrees of the phase centre (`nash/positions.csv`, seed 482), unit
weights (the default). Arms: base `9d766f5e` (extension SHA-256
`d82e10f3...`), branch `58a058e8` (`a2c56469...`), each built in its own
worktree venv (`nash/build_arm.sh`). One untimed warm-up, then base, branch
three times per configuration (`nash/time_arms.sh`; the copy committed in
`58a058e8` still had `--field 0` and a third configuration, the one run is
the copy of `d1e74b3e`). `nash/compare.py` was reformatted by `ruff format`
after the run (run copy SHA-256 `9b9bbb75...`); its logic is unchanged. Wall and peak RSS by
`/usr/bin/time -v`; stage seconds from `lightcurve.json`.

| Configuration | Arm | Wall s (3 runs) | Median | `dft` s | `read` s | `image` s | Rest s | Peak RSS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `dyn`: `--no-images`, 225 intervals | base | 95.9, 96.2, 96.3 | 96.2 | 70.7, 70.8, 70.8 | 23.9-24.1 | - | 0.3 | 245 MB |
| | branch | 61.9, 62.1, 61.3 | 61.9 | 36.4, 36.4, 36.3 | 23.7-24.3 | - | 0.3 | 245-253 MB |
| `img`: `--interval-steps 15 --size 1024 --scale 4asec --fits`, 15 intervals | base | 153.6, 152.4, 151.5 | 152.4 | 59.4, 59.4, 58.9 | 31.6-32.2 | 51.7-52.6 | 9.1, 8.9, 9.0 | 2.86-2.87 GB |
| | branch | 115.1, 114.6, 114.7 | 114.7 | 30.4, 30.5, 30.5 | 31.8-31.9 | 51.7-52.3 | 0.3, 0.3, 0.3 | 2.86-2.87 GB |
| `img8`: as `img` at `--size 512 --scale 8asec` (one run per arm, for the count) | base | 149.5 | - | 59.1 | 31.8 | 49.1 | 9.3 | 2.83 GB |
| | branch | 111.1 | - | 30.4 | 31.7 | 48.4 | 0.4 | 2.84 GB |

"Rest" is `total - read - dft - image` of `lightcurve.json`: `outside_grid`
has no timer of its own and is the only step of the loop outside the three.

- `dyn`: wall -35.7 %, `dft` -48.6 % (1.95x).
- `img`: wall -24.7 %; of the 37.7 s, 28.9 s is the DFT and 8.7 s the
  grid-edge count (0.6 s per interval of 29,295 rows before, 0.02 s after).
- **Peak RSS: no change** in either configuration (measured). Why is
  reasoned from the code, not measured: in `img` the peak is presumably set
  by the read (four correlations) or the gridder's arrays of the interval,
  and the 480 MB array, allocated after them, stayed below it. The saving is time, and
  memory only where `outside_grid` was the largest allocation.
- Not measured: `--weights ms`, Stokes V, other thread counts, and a run
  without `--channels-out` (its DFT is the old code; with snapshots it gains
  the grid-edge count only).

## 5. For the coordinator

- Branch `lightcurve-482`, pushed; not merged. Quick check PASS on glacier;
  CI status in the hand-back. The full local check (oracles, archives) is
  left to the merge check.
- Issue #482 item (3), the phasor recurrence, is open: not byte-identical,
  needs a written tolerance. After this change the DFT is still 59 % of the
  `dyn` wall (36 of 62 s) and the read 39 %.
- The output-hash gate has no `lightcurve` case; one small case (with
  `--channels-out` and snapshots) would cover this path on CI. Not filed as
  an issue here (no GitHub writes in this task).
- At 15 integrations per interval `img` spends as long in the wgridder
  (52 s) as in read and DFT together.
- nash: run root `~/rang-data/outputs/20261212-lightcurve-482/` and the
  worktrees `~/Worktrees/rang/lightcurve-482` and `-base` are removed at the
  end of the task; the copy of dev-img-3k went with the run root (the
  fixture itself was only read).
- The copy of the fixture (`cp -r`, 34 GB, 71 s) was booked at 1 slot, not
  12: the honest figure for a single-thread copy.
