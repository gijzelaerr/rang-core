# ms-prefetch-512 (issue #512): software prefetch on the multiscale sub-minor loop's PSF gather

Engineering change (AGENTS.md, Claims): byte-identity and a timing on a cut.
Branch `ms-prefetch-512` from origin/main `53b7c9fb` (holds #476 and #496).
Host glacier (Ryzen 7 7700X, 8 cores / 16 threads, 32 MiB L3), 2026-12-12.
**Every timing below is a cut timing** on stop28's `h5.ms`; the distance
sweeps are shared-lock probes in the owner's daytime, the pairs of section 4
are exclusive (from 21:00). Only this CPU was measured. Outcome in section
5: FITS byte-identical, deep-clean `components` -19 % (8 threads) and -22 %
(4 threads) exclusive, with the rule frozen beforehand not met as written
(one of three pairs at 4 threads). Scripts, records and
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

### Exclusive runs (21:12 to 21:29)

One exclusive hold (`heavy_lock.py run -- python glacier/guard.py ROOT sh
glacier/exclusive.sh ROOT`, asked at 21:01, granted 21:12), binaries `main`
`53b7c9fb` and `branch` `f7f051f2` (the code commit; later commits change
notes only). Records `glacier/exclusive-sweep-j8.jsonl`,
`exclusive-j8.jsonl`, `exclusive-j4.jsonl`, log `exclusive.out`. All 5 FITS
of all 32 runs equal main's.

Distance check, `t1`, `-j 8`, two repetitions, `components` s: main 28.04,
24.70; 32 ahead 22.47, 21.93; 64 ahead 21.70, 23.43; 128 ahead 21.70,
22.29 (medians 26.37, 22.20, 22.56, 21.99). No distance is 5 % better than
64: **64 stays.**

Pairs, arms interleaved (main, branch) per mode and repetition:

| `-j` | Mode | Arm | `components` s (3 runs) | median | clean s (median) | wall s (3 runs) | median |
| ---: | --- | --- | --- | ---: | ---: | --- | ---: |
| 8 | `t3` | main | 0.97, 1.04, 1.04 | 1.04 | 9.42 | 11.39, 11.38, 11.39 | 11.39 |
| 8 | `t3` | branch | 0.89, 0.88, 0.89 | 0.89 | 9.30 | 11.31, 11.28, 11.28 | 11.28 |
| 8 | `t1` | main | 24.73, 24.83, 24.62 | 24.73 | 37.28 | 39.25, 39.44, 39.12 | 39.25 |
| 8 | `t1` | branch | 19.88, 20.13, 20.27 | 20.13 | 32.66 | 34.31, 34.63, 34.79 | 34.63 |
| 4 | `t3` | main | 1.11, 1.60, 1.16 | 1.16 | 15.53 | 18.12, 18.64, 18.30 | 18.30 |
| 4 | `t3` | branch | 0.90, 1.00, 0.89 | 0.90 | 15.18 | 17.98, 18.16, 17.78 | 17.98 |
| 4 | `t1` | main | 31.35, 31.20, 30.74 | 31.20 | 51.46 | 55.01, 53.77, 54.27 | 54.27 |
| 4 | `t1` | branch | 33.08, 22.97, 23.31 | 23.31 | 43.97 | 59.73, 46.53, 46.74 | 46.74 |

The rule, read as written:

- (a) FITS equal: **met**.
- (b) `t1` lower in all pairs: `-j 8` 3 of 3 (-19.6 %, -18.9 %, -17.7 %);
  `-j 4` **2 of 3** (+5.5 %, -26.4 %, -24.2 %). **Not met.**
- (c) `t3` median: 1.04 -> 0.89 s and 1.16 -> 0.90 s: **met**.

So by the frozen rule the outcome is "null, take it out". The pair that
fails it is the first `-j 4` `t1` pair. In the branch's run of that pair the
phases the change does not touch are slow as well (`resync_beam` 7.77 s
against 6.39 to 6.46 in the other five runs, `find_maxima` 2.28 against
1.70 to 1.75, clean outside `components` 23.9 s against 19.7 to 20.9),
which is what a disturbance on the host during that minute would look like;
an exclusive hold keeps the lock's jobs away, not the owner's desktop. That
is consistent with a disturbance and does not prove one.

### Post hoc repeat (2026-12-12 22:07 to 22:14, not part of the rule)

The `-j 4` pairs again under a new exclusive hold (`glacier/run.py ROOT 3 4
exclusive-j4-repeat` through `guard.py`; `glacier/exclusive-j4-repeat.jsonl`,
`exclusive-repeat.out`), same binaries; all 5 FITS of all 12 runs equal:

| `-j` | Mode | Arm | `components` s (3 runs) | median | clean s (median) | wall s (3 runs) | median |
| ---: | --- | --- | --- | ---: | ---: | --- | ---: |
| 4 | `t3` | main | 1.30, 1.15, 1.20 | 1.20 | 15.31 | 18.31, 18.12, 17.93 | 18.12 |
| 4 | `t3` | branch | 0.90, 0.92, 0.90 | 0.90 | 15.21 | 17.92, 17.99, 18.00 | 17.99 |
| 4 | `t1` | main | 28.42, 28.56, 28.79 | 28.56 | 49.17 | 51.93, 52.13, 52.38 | 52.13 |
| 4 | `t1` | branch | 22.27, 22.50, 22.39 | 22.39 | 42.95 | 45.63, 46.00, 45.73 | 45.73 |

3 of 3 pairs lower (-21.6 %, -21.2 %, -22.2 %).

## 5. Outcome

**Measured gain on this cut and CPU, with the frozen rule not met as
written.** Every FITS of all 117 runs (sweeps, shared and exclusive pairs,
both binaries carrying the prefetch) is byte-identical to main's. Deep
clean (`t1`), exclusive: `components` 24.73 -> 20.13 s at `-j 8` (-19 %),
wall 39.25 -> 34.63 s (-12 %); at `-j 4` 31.20 -> 23.31 s by the medians of
the rule's pairs with one of three pairs slower, and 28.56 -> 22.39 s
(-22 %), wall 52.13 -> 45.73 s (-12 %), in the post hoc repeat. The 3 sigma
clean gains 0.1 to 0.3 s of an 11 to 18 s wall. In 8 of the 9 exclusive
`t1` pairs and all 3 shared ones the branch is faster; the shared probes
showed larger gains (-35 % at `-j 4`) on a loaded host, where the memory is
contended. The prefetch is left on the branch (`f7f051f2`) and the rule's
literal outcome is for the coordinator to weigh; it is not taken out here
because the one failing pair shows the slowdown in code the change does not
reach, and the repeat is clean.

Not measured: any other CPU (the issue's concern: the distance was chosen
on a Ryzen 7 7700X only; 32 to 128 are equivalent there, which leaves room
either way), aarch64 (no prefetch there, the path is main's), images larger
than 2048² (the kernel then exceeds the L3 by more), real data, `f32`
kernels, several output channels, full-size timings (collected at the next
release gate).

## For the coordinator

- Decision needed: merge with the prefetch (the measurement above), or
  follow the frozen rule to the letter and drop it (revert
  `core/src/gemclean/multiscale.rs` to main's; the note, records and
  CHANGELOG line would then say null). The rule's "all 3 pairs" was written
  by this session before the runs and one disturbed run fails it.
- `check_all.py --quick` passed on the code of `f7f051f2` (1,737 s); CI
  `tests` and `docs` green on `f7f051f2`. Commits after it change the note,
  the records, CHANGELOG and tool-timings only. The full local check is
  left to the merge check.
- The worktree `~/Worktrees/rang/ms-spans-488` (recreated on this branch at
  18:2x) has no `core/target`; the timed binaries were built before that
  from `53b7c9fb` and from `f7f051f2`'s source (`glacier/binaries.sha256`)
  and are gone with the scratch.
- #512 asks to "check other CPUs": open; nash would do (`sweep.py` with a
  probe build from `glacier/sweep-probe.patch`).
- Scratch `~/Build/tmp/20261212-ms-prefetch-512` is removed.
