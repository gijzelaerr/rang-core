# Scratch space for QuartiCal residual flags (#623)

**Survives on the synthetic small cut.** On glacier the retained code
reduced median wall time by 51.4% and peak live Rust allocation by 71.6%.
Every returned mask matched the serial reference. The measurement covers
one kernel call, with no observation or full selfcal run.

Engineering test on glacier, 2026-12-22. Branch `codex/623-mad-buffers`,
base `db819203`. The unit of work is one `flags_quartical` call in
[`core/src/flag_residual.rs`](../../../core/src/flag_residual.rs).
The [parallel rule from #435](../madflags-fold/README.md) gathers every
included value twice, once in row order for the global statistics and once
in its baseline's vector. Both sets of vectors grow as they fill. Computing
the median absolute deviation (MAD) allocates a further vector while the
original samples are live. With two hands the four real and imaginary
parts can hold those allocations concurrently.

## Decision and variants

The replay criterion from `outputs/mad-623/README.md` was to keep a change
only if its masks match the original serial rule byte for byte and it
reproducibly saves wall time or peak allocation without a timing regression.
Check process CPU alongside wall time. Compare all eight combinations.

- **orig** runs the parallel rule at the base commit.
- **a** reuses each median's reordered input for the absolute deviations.
- **b** counts cells with flag other than 1 by baseline once for all parts.
  Prefix sums delimit a flat sample vector for each part. Reserve the exact
  global length when that vector is present.
- **c** omits the global sample vector. Two radix passes over the baseline
  samples find the global median and two more find the MAD. Keys preserve
  `f32::total_cmp` order. In combinations with c, a applies to baselines only.

## Small cut and measurement

Synthetic, seed 623. Use the base file's `layout(64, 8)`, `lcg` and `gauss`.
Eight dumps of 2,016 cross baselines give 16,128 rows × 1,024 channels.
For each cell in row order draw u, mask the outer 64 channels on each
side and u < 0.1, draw four independent standard normals, multiply by 1.6
on baselines touching antenna 3 and cast to f32. Add 30 to the first real
part for u > 0.998. Select both complex hands with baseline and global
thresholds 5 and 10 and `max_deviation` 0. Of 16,515,072 cells, 13,005,110
enter the statistics. The original serial function flags 96,745 cells.

The first session could not access the shared mutex or uv cache and produced
no measurements. On retry, build and verify under the main checkout's
`tools/heavy_lock.py run --slots 4 --mem 8 --`. Use Rust 1.100.1, release,
thin LTO, one codegen unit, x86-64-v3, Rayon 1.12.0. Run prebuilt executables
under `run --` exclusively on glacier (Windows, 16 Rayon threads). This
supersedes the prepared harness's four-thread shared timing plan before
any timing. Compare each warm-up and measured output in full with
`flags_quartical_serial` from `db819203` outside the timer.

Eight interleaved rounds balance position. Time the call including output
allocation with `Instant` and process user plus kernel CPU with
`GetProcessTimes`. A separate build wrapping Rust's system allocator tracks
the peak live requested bytes above the pre-call level, including vector
capacity and treating reallocation as a size change. This excludes inputs,
the warmed runtime and allocator overhead. Only the normal build supplies
times. All timings are indicative for this small cut.

## Eight-way comparison

Medians over eight calls per arm. The [per-call results](glacier.csv) pair
time and heap readings by run, round, position and arm. The last column
counts rounds with lower wall time than orig.

| Arm | Wall ms | Wall range ms | CPU ms | Peak live MiB | Faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| orig | 290.0 | 286.3–323.0 | 1757.8 | 706.8 | — |
| a | 282.0 | 268.6–319.1 | 1773.4 | 508.3 | 5/8 |
| b | 217.0 | 211.6–222.4 | 1335.9 | 595.5 | 8/8 |
| c | 258.8 | 248.0–347.7 | 1703.1 | 254.3 | 7/8 |
| ab | 206.2 | 195.9–215.3 | 1359.4 | 397.1 | 8/8 |
| ac | 251.1 | 241.1–285.9 | 1539.1 | 254.3 | 8/8 |
| bc | 167.2 | 159.7–176.4 | 1382.8 | 200.6 | 8/8 |
| abc | 163.9 | 154.5–172.1 | 1039.1 | 200.6 | 8/8 |

All masks passed. Arm a alone saved 198.4 MiB, but its CPU median rose
slightly and its wall range overlapped orig. Arm b reached 496.3 MiB in
two calls and 595.5 in six. Arm c alone was slower than orig once. Combining
b and c gave the lowest peak with or without a. Their wall ranges overlap,
so the extra wall saving from a in this pair is uncertain. Retain abc for
the direct replay. It had the lowest wall and CPU medians, and avoids
allocating a deviation vector for each baseline.

## Implementation and replay

The retained code uses one histogram per part for both global selections.
For up to 131,072 included values on a 64-bit target, a disposable f32 copy
uses at most the histogram's 512 KiB, so it uses selection on the copy.
This size rule was added after the eight-way comparison. The synthetic
interval uses the histogram. Baseline samples are gathered in row and
channel order within each slice. Both global statistics finish before
baseline medians and deviations overwrite those slices.

The shared verification compared the retained gather and statistics with
the base's allocating code on this same cut, using `to_bits()` for both
members of each nonempty pair. All four global pairs and 8,064 nonempty
baseline pairs matched, as did the 256 empty slots (autocorrelations).
The local check `outputs/mad-623/verify_stats.py` extracted the Rust helpers
and gather from the worktree and the reference from `git show db819203`.
It also checked each baseline's sample sequence before selection. In
`outputs/mad-623/stats.log` the global (MAD, median) bit patterns are

| Hand | Part | MAD bits | Median bits |
| --- | --- | ---: | ---: |
| 0 | real | 1060067296 | 994308494 |
| 0 | imaginary | 1060033257 | 961326678 |
| 1 | real | 1060037952 | 3113574084 |
| 1 | imaginary | 1060042662 | 3114015312 |

Run `python outputs/mad-623/replay.py` from the worktree root for the eight
arms, then add `--final` to extract the retained code and alternate it with
orig. Local logs in `outputs/mad-623/` on glacier include
`20261222-211030-factorial.verify.log`, `20261222-211822-factorial.time.log`,
`20261222-211841-factorial.heap.log`, `20261222-212020-final.verify.log`,
`20261222-215928-final.time.log` and `20261222-215934-final.heap.log`.

### Retained code against db819203

The `final` rows in [glacier.csv](glacier.csv) compare the actual function
from the worktree with the original in the same executable. Each pair
alternates which version runs first. Medians and ranges over eight pairs
on glacier, Windows, 16 threads, exclusive, indicative small cut.

| Measurement per call | db819203 | Retained | Reduction |
| --- | ---: | ---: | ---: |
| Wall ms | 320.0 (301.9–376.9) | 155.4 (145.7–165.8) | 51.4% |
| Process CPU ms | 1812.5 (1562.5–1921.9) | 1218.8 (1093.8–1437.5) | 32.8% |
| Peak live bytes | 741,087,264 | 210,391,336 | 71.6% |

All eight pairs favoured the retained code on all three measures. The peak
was constant for each build across all eight calls. The base wall median
shifted between runs (290.0 to 320.0 ms), so compare within each run.
The two comparisons agree on the direction and allocation saving.

## Checks on glacier

The ten focused Rust tests (`cargo +1.100.1 test --manifest-path core/Cargo.toml
--lib --locked --offline -j 4 flag_residual -- --test-threads=4`) passed
under the four-slot, 8 GB hold. They cover both sides of the allocation
boundary, odd and even lengths, ties, adjacent floats, signed zeros, infinities,
NaNs and empty baseline slices. The serial mask oracle keeps the original
allocating MAD under `cfg(test)`.

The first `python tools/check_all.py --quick` on retry took 1,356 s
(`outputs/check/20261222T192127Z-quick.log`). The worktree used the public
PyPI cache with `UV_OFFLINE=1` after network access to PyPI failed. Ruff,
formatting, the diff check, release builds, Clippy with warnings denied
on the root, core and extension, and Rust tests passed (23 root, 533 core,
five ignored). All eight Windows output-hash cases passed in 37.4 s,
including the 109 items in selfcal-sd. The check failed overall. Pytest
could not access the host temporary directory, the gain gate could not
find its input archive, and the Linux leg could not access Ubuntu in WSL.

With `PYTEST_DEBUG_TEMPROOT` set to this worktree's `outputs/pytest`, the
second quick check took 740 s (`outputs/check/20261222T194423Z-quick.log`,
queue excluded). The Rust checks passed again and all eight Windows output
hash cases passed in 34.6 s. The gain archive and WSL remained unavailable.
I stopped this check's pytest processes after 556 s at 52% when all four
workers stayed idle in `test_agent_bench.py`, `test_flagversions_cli_205.py`,
`test_mosaic_msv4_speed.py` and `test_mcp_msv4.py`. Replaying the last
file's `test_config_check_on_a_store` with `--timeout=30` stopped in
`socketpair()` waiting in `accept()` during Zarr's asyncio loop creation
(`outputs/check/623-msv4-diagnostic.log`). The cause of the wait is unknown.

The focused extension tests passed under a separate four-slot, 8 GB hold.
`pytest -q tests/test_flag_residual.py tests/test_solver_flags.py
tests/test_selfcal_madflags.py` passed all 41 tests in 10.57 s
(`outputs/check/pytest-623-focused.xml`).

## For the coordinator

**Kill test survives.** The combined change met the replay rule in both
comparisons. No timing on observations, on nash or for the whole pipeline
is claimed. The short-vector copy path was tested for correctness only.
The local quick check remains red. Recheck the full suite, archived gains
and Linux leg on a host with the required access before merging.
