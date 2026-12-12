# ms-prefetch-512 (issue #512): software prefetch on the multiscale sub-minor loop's PSF gather

Engineering change (AGENTS.md, Claims): byte-identity and a timing on a cut.
Branch `ms-prefetch-512` from origin/main `53b7c9fb` (holds #476 and #496).
Host glacier (Ryzen 7 7700X, 8 cores / 16 threads, 32 MiB L3), 2026-12-12.
**Every timing below is a cut timing** on stop28's `h5.ms`; the distance
sweeps are shared-lock probes in the owner's daytime, the pairs of section 4
are exclusive (from 21:00). Only this CPU was measured. Scripts, records and
logs in `glacier/`.

The lead is from #488's note (`research/results/ms-spans-488/README.md` on
branch `ms-spans-488`, section 4): `subtract_and_max` reads one kernel value
per selected position per component from the 2048² `f64` PSF (32 MiB, the
size of the L3) at an offset that moves with every component, about 3 ns per
position update, and one shared pair with a prefetch 16 positions ahead gave
`components` 38.43 -> 29.35 s.

## 1. The change

`core/src/gemclean/multiscale.rs` only. In `subtract_and_max`'s gather, per
position `j` of a task: the address of the kernel value of position
`j + PREFETCH_AHEAD` (same task, same channel) goes to
`_mm_prefetch(.., _MM_HINT_T0)` behind `cfg(target_arch = "x86_64")`; on any
other architecture the helper does nothing. The address is formed with
`wrapping_offset` and not clipped: a prefetch reads nothing and faults on no
address, so a position outside the kernel (which the gather skips) costs one
useless hint. No arithmetic changes, so no result can.
`PREFETCH_AHEAD = 64`, a constant (no option, no environment variable).

## 2. Fixture and arms

As #488: `h5.ms` of stop28 (simulated point sources, 1,814,400 rows, 8
channels), copied read-only from `D:\rang\outputs\stop28-20261116\data` to
`~/Build/tmp/20261212-ms-prefetch-512` (nothing written under D:, the copy
removed afterwards). `gemclean -size 2048 2048 -scale 1.5asec -weight briggs
0.5 -niter 1000000 -mgain 0.9 -data-column DATA -no-update-model-required
-pol I -multiscale`, one output channel, in two modes: `t1`
(`-auto-threshold 1`: 1,000,000 components, 374 sub-minor loops, 661,842
positions; the deep loops the gather carries) and `t3` (`-auto-threshold 3`:
170,552 components, 192 loops, 130,866 positions).

Binaries (`cargo build --release --locked --bin gemclean`,
`glacier/binaries.sha256`): `main` = `53b7c9fb`; `probe` = main with
`glacier/sweep-probe.patch` (the distance read from `RANG_PROBE512`, for the
sweep only, not committed); `branch` = this branch's code commit.

## 3. Distance sweep (shared-lock probes)

`glacier/sweep.py`, arms interleaved, 3 repetitions, other sessions' jobs on
the host (a quick check and another campaign, 8 of 16 slots). `components`
is the seconds in `subtract_and_max` and the lines around it (the report's
`multiscale.seconds.components`). All 5 FITS of every run equal main's
first run of that mode.

`-j 4` (`heavy_lock.py run --slots 4 --mem 12`, 16:55 to 17:19,
`glacier/sweep-j4.jsonl`), `t1`:

| Arm | `components` s (3 runs) | median | wall s (median) |
| --- | --- | ---: | ---: |
| main | 57.99, 94.39, 55.02 | 57.99 | 85.52 |
| 4 ahead | 56.00, 56.51, 59.94 | 56.51 | 82.16 |
| 8 | 51.07, 51.74, 51.17 | 51.17 | 76.67 |
| 16 | 41.12, 41.69, 42.43 | 41.69 | 67.46 |
| 32 | 44.54, 33.48, 38.51 | 38.51 | 63.99 |
| 64 | 34.66, 34.52, 34.19 | 34.52 | 60.45 |
| 128 | 37.07, 37.17, 37.29 | 37.17 | 62.54 |

`-j 8` (`--slots 8 --mem 12`, 17:20 to 17:38, `glacier/sweep-j8.jsonl`):

| Mode | Arm | `components` s (3 runs) | median | wall s (median) |
| --- | --- | --- | ---: | ---: |
| `t1` | main | 37.56, 39.08, 39.26 | 39.08 | 55.63 |
| `t1` | 16 ahead | 31.73, 35.13, 28.78 | 31.73 | 47.80 |
| `t1` | 32 | 27.55, 39.01, 29.04 | 29.04 | 45.60 |
| `t1` | 64 | 26.70, 36.21, 24.73 | 26.70 | 43.20 |
| `t1` | 128 | 29.06, 36.54, 25.27 | 29.06 | 45.45 |
| `t1` | 256 | 30.27, 43.18, 26.06 | 30.27 | 46.55 |
| `t3` | main | 2.36, 3.28, 1.71 | 2.36 | 14.17 |
| `t3` | 16 ahead | 1.91, 2.84, 1.66 | 1.91 | 13.75 |
| `t3` | 32 | 1.71, 2.29, 1.53 | 1.71 | 13.54 |
| `t3` | 64 | 1.54, 1.81, 1.40 | 1.54 | 13.29 |
| `t3` | 128 | 1.59, 2.05, 1.40 | 1.59 | 13.35 |
| `t3` | 256 | 1.70, 1.23, 1.54 | 1.54 | 13.23 |

64 has the lowest `t1` median at both thread counts and sits in the middle
of a flat stretch (32 to 128 within 12 % of it); 4 gains nothing and 16,
the distance of #488's probe, about half. The host was shared (the second
repetition at `-j 8` is slow in every arm; main at `-j 4` spans 55 to 94 s),
so the sweep ranks distances and does not size the gain. **64 is chosen.**

`glacier/aborted-sweep-j4.jsonl` (16:48 to 16:54): the first four runs of a
sweep stopped because it had no main arm (its `d0` prefetches the value
about to be read; it is not main): `components` 75.42 (`d0`), 60.10 (2
ahead), 58.05 (4), 49.18 s (8); FITS equal.

## 4. Decision rule and exclusive pairs

Rule, written at 17:40 before any run of the branch binary and before the
exclusive window: the prefetch stays if, under an exclusive hold, (a) every
FITS of every run equals main's, (b) `t1` `components` is lower on the
branch in all 3 interleaved pairs at `-j 8` and in all 3 at `-j 4`, and (c)
the `t3` median of `components` is not more than 5 % higher on the branch at
either thread count. Otherwise the result is null and the prefetch is taken
out again. The distance stays 64 unless a two-repetition exclusive sweep
(main, 32, 64, 128 at `-j 8`) shows another distance more than 5 % better in
the `t1` median.

Shared-lock probe of the branch binary before the window (`glacier/run.py
ROOT 3 4 shared`, `-j 4`, `--slots 4 --mem 12`, 17:44 to 17:52 beside this
branch's quick check, `glacier/shared.jsonl`), arms interleaved; all 5 FITS
of all 12 runs equal main's:

| Mode | Arm | `components` s (3 runs) | median | clean s (median) | wall s (3 runs) | median |
| --- | --- | --- | ---: | ---: | --- | ---: |
| `t3` | main | 1.89, 1.93, 2.12 | 1.93 | 15.74 | 18.66, 18.78, 19.49 | 18.78 |
| `t3` | branch | 1.20, 1.19, 1.42 | 1.20 | 14.96 | 18.06, 17.77, 19.46 | 18.06 |
| `t1` | main | 45.36, 48.41, 43.11 | 45.36 | 65.27 | 68.33, 71.25, 66.33 | 68.33 |
| `t1` | branch | 29.38, 34.11, 26.32 | 29.38 | 49.32 | 52.38, 57.87, 48.73 | 52.38 |

**Pending: the exclusive window opens at 21:00.**

## For the coordinator

- Pending (section 4).
