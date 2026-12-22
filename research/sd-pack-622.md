# Packing the parallel hands for the Sd solve (#622)

**Killed on speed.** Both packed layouts matched the direct solution bit
for bit on the tested inputs. The best saved 4.35% of the median time for
a complete solve, including packing. The threshold was 10%. The solver
stays unchanged.

2026-12-22, glacier, Windows, exclusive, 16 threads, Rust 1.100.1 release
(`x86-64-v3`, AVX2 dispatch). Indicative timings on a synthetic small cut,
branch `codex/622-sd-pack`, base `db819203`.

| Layout | Median ms | Range ms | Time saved | Faster than direct in same round |
| --- | ---: | ---: | ---: | ---: |
| Direct | 84.660 | 83.006–108.400 | — | — |
| Packed f32 | 80.975 | 78.426–91.371 | 4.35% | 17/18 |
| Packed f64 | 91.021 | 89.521–125.458 | −7.51% | 0/18 |

The 10% threshold corresponds to 76.194 ms. Even the fastest f32 solve
took 78.426 ms. The experiment did not time the pack, arithmetic and
reduction separately, so the cause of the small saving and the f64
slowdown is unknown.

## What changes in the experiment

In `core/src/cal/delay_offset.rs`, `cell_terms_par` reads XX and YY from
four-correlation arrays on every iteration. It finds the local channel
and indexes both antennas' gains each time. The hypothesis was that paying
once for a denser copy and two precomputed gain indices would save time
over the repeated passes.

The test packs the active cells of each interval in order, 16 per block.
There are ten arrays per block for the two complex data values, two complex
stored model values and two weights, plus two arrays of u32 gain indices.
One version keeps the inputs in f32 and widens at use, the other widens to
f64 at pack time. They add 48 and 88 bytes per cell respectively before
tail padding. Both feed the same f64 hand arithmetic and leave the antenna
reduction alone. The experiment covers the bounded, stored-model,
multithreaded path.

## Small cut and comparison

The input is [#414's synthetic interval](cal-kernel-fast.md#3-kernel-micro-timing-a-cut-timing),
`sim(64, 1, 256, 0.3, 15e-9)`, seed 20261106, with 2,016 cross baselines,
256 channels and 516,096 cells. Only the iteration count (27) and
reference antenna (21) come from [#520's first solve](results/dev-bench-sdsky-520/run-1/selfcal-summary.json).
The replay uses `max_iterations = 27`, `stop_fraction = 2` to disable early
stopping and `estimate_antenna = None` (no FFT). It measures the Sd solver
alone, excluding fixture generation and output comparisons.

After one warm-up per layout, `time_parallel_hands` runs each of the six
orders three times. The statistic is one minus each packed median divided
by the direct median, with 18 solves per layout. Each solve must complete
27 iterations and match the first direct solution before its time counts.

## Checks and run paths

`packed_hands_match_direct_solves` uses a four-thread Rayon pool. It
compares both layouts with `solve_counted` on five inputs.

- `rich()` includes two frequency bins, a dead antenna, autocorrelations,
  flags and zero weights.
- `sim(5, 3, 64, 0.3, 15e-9)` starts from an estimate on antenna 0.
- Seeds 622, 623 and 624 use nine antennas, two time bins and 37 channels
  with autocorrelations, random flags, unequal weights and complex models.

The comparisons use `f64::to_bits` on both delays and offsets, every real
and imaginary gain component and the converged fraction. They check both
sets of flags and the iteration count exactly. The five inputs also check
the per-iteration convergence and flag counts. The timing uses the same
solution check outside the timer.

On both Rust 1.99.1 and the CI pin 1.100.1 the release tests passed
(18 passed, two timing tests ignored). The pinned build ran the replay
separately. All 54 timed solutions and the two packed warm-ups matched
the direct warm-up. The replay test took 5.04 s. Core and root Clippy
passed with warnings denied.

Local files in `outputs/sd-pack-622/` on glacier include `experiment.patch`
against the base (SHA-256
`63384f1bdb877102d3b0a807e4344e4e9e3ce24f057e3b8c94088b3cead04332`),
`focused.log`, `clippy.log` and `timing.log`. To repeat on glacier with
the saved patch, start at the clean base. Use the executable that Cargo
prints on its `Running unittests` line if the build path differs.

```powershell
$lock = 'C:\Users\gijsm\Github\rang\tools\heavy_lock.py'
git apply outputs/sd-pack-622/experiment.patch
$env:RAYON_NUM_THREADS = '4'
python $lock run --slots 4 --mem 8 -- cargo +1.100.1 test `
    --manifest-path core/Cargo.toml --locked --release -j 4 `
    --lib cal::delay_offset::tests -- --test-threads=1
$exe = 'core/target/release/build/snelkat-core/ec75f843773c6310/out/snelkat_core-ec75f843773c6310.exe'
$env:RAYON_NUM_THREADS = '16'
python $lock run -- $exe --exact cal::delay_offset::tests::time_parallel_hands `
    --ignored --nocapture
```

## Individual solves

Milliseconds in run order, rounded to the nearest microsecond. D is
direct, S stores f32, W stores widened f64. Medians above use the
unrounded times. All rounds count.

| Round | Order | Direct | Packed f32 | Packed f64 |
| ---: | :---: | ---: | ---: | ---: |
| 0 | DSW | 83.006 | 81.570 | 89.736 |
| 1 | SWD | 108.400 | 85.792 | 125.458 |
| 2 | WDS | 87.943 | 86.405 | 92.610 |
| 3 | WSD | 84.624 | 80.694 | 91.273 |
| 4 | SDW | 84.645 | 80.233 | 90.917 |
| 5 | DWS | 84.675 | 83.542 | 95.657 |
| 6 | DSW | 83.988 | 78.426 | 90.319 |
| 7 | SWD | 88.445 | 81.694 | 90.664 |
| 8 | WDS | 84.748 | 79.763 | 90.010 |
| 9 | WSD | 84.069 | 81.255 | 92.621 |
| 10 | SDW | 87.344 | 79.657 | 93.472 |
| 11 | DWS | 84.384 | 81.496 | 89.521 |
| 12 | DSW | 84.347 | 80.482 | 90.978 |
| 13 | SWD | 89.063 | 81.439 | 107.909 |
| 14 | WDS | 84.083 | 79.324 | 89.669 |
| 15 | WSD | 83.138 | 79.623 | 90.580 |
| 16 | SDW | 85.016 | 79.633 | 91.063 |
| 17 | DWS | 85.787 | 91.371 | 91.770 |

## For the coordinator

Close #622 as a null on this cut. The trial code is preserved locally in
the patch and removed from the source. No observation or nash job was run.
The replay gives no end-to-end selfcal timing.

With the solver restored, `python tools/check_all.py --quick` on glacier
(`outputs/check/20261222T191958Z-quick.log`, 1,377 s excluding lock wait)
passed Rust formatting, the project Ruff checks, builds, Rust tests,
Clippy and all 335 Windows output hashes (39.9 s, including 109 hashes
for Sd selfcal). The run failed overall. Windows denied pytest access to
its shared temporary directory, the gain archive was unavailable and the
Linux leg could not start Ubuntu in WSL.

The repeat (`outputs/check/20261222T194319Z-quick.log`, 655 s excluding
lock wait) used `PYTEST_DEBUG_TEMPROOT` under `outputs/pytest-622/` and
the documented WSL path for `SNEL_ARCHIVE_OUTPUTS`. The Windows output
hashes passed again (41.6 s). Windows denied access to the archive's
`state.npz` and Ubuntu remained unavailable to the check. Pytest started
but stalled at 52% and was stopped. A separate eight-second probe of
`asyncio.run(asyncio.sleep(0))` hung in `socket.accept` while creating
the event loop's socket pair. The cause of each worker's stall was
not verified.

The focused Python rerun passed all 53 tests in 6.49 s
(`outputs/sd-pack-622/pytest.log`, shared four slots, `pytest -q --timeout=90`
on `test_cal_delay.py`, `test_cal_delay_zero_start.py`, `test_sd_start_535.py`
and `test_selfcal_fastest.py`). The full pytest suite, gain hashes and
Linux leg still need a host check.
