# ms-spans-488 (issue #488): multiscale `subtract_and_max` over horizontal runs: measured null, nothing shipped

Engineering change (AGENTS.md, Claims): byte-identity and a timing on a cut.
Branch `ms-spans-488` from origin/main `c1587f85` (local main was at
`1a98c23d`, the unpushed #496 merge, which changes `cli.rs` and `input.rs`
only, not `multiscale.rs` or `kernels.rs`). Host glacier (Ryzen 7 7700X, 8
cores, 32 MiB L3), 2026-12-12 14:43 to 15:45 local time, in the owner's
daytime use: every run below is a **shared-lock probe** (`heavy_lock.py run
--slots 4 --mem 12`, `-j 4`), a cut timing on a shared host. The exclusive
timing is not run (section 5). Scripts, records and logs in `glacier/`.

The idea is from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T07:38, item 3; issue #488): the sub-minor loop keeps its selected
positions as `(x, y)` pairs and gathers one kernel value per position per
component; "positions are raster ordered, so a few hundred horizontal runs
describe them", which would give one clip per run, a contiguous subtraction
and a channel-outer reduction, "3-5x on sub-minor loops (claimed; not
measured)".

**Verdict: null.** The premise does not hold on this cut: the selected
positions form runs of 1.2 to 1.7 pixels, so 20-39 thousand positions are
18-33 thousand runs, not a few hundred. A bit-identical implementation
(every FITS equal to main's) is slower: `components` 34.4 -> 42.9 s (medians
of 3, +25 %) on the deep clean, 1.62 -> 1.65 s on the 3 sigma clean. The
product code is unchanged; the candidate is commit `c28b7725` on this branch,
taken out again by the commit that adds this note.

## 1. Profile of main (before any code)

Fixture: stop28's `h5.ms` (simulated point sources, 1,814,400 rows, 8
channels, 14.5 M visibilities), copied read-only from
`D:\rang\outputs\stop28-20261116\data` to `~/Build/tmp/20261212-ms-spans-488`
(nothing written under D:, the copy removed afterwards). `gemclean -size 2048
2048 -scale 1.5asec -weight briggs 0.5 -mgain 0.9 -data-column DATA
-no-update-model-required -pol I -multiscale -j 4`, one output channel.
`cargo build --release --locked --bin gemclean` of `c1587f85`. One run each,
shared lock:

| Run | components | sub-minor loops | positions (sum) | `components` s | `positions` s | `find_maxima` s | clean s | wall s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `-niter 2000 -auto-threshold 3` (the siblings' setting) | 2,000 | 17 | 6,535 | 0.011 | 0.022 | 0.58 | 5.95 | 9.77 |
| `-niter 1000000 -auto-threshold 3` (`t3`) | 170,552 | 192 | 130,866 | 2.20 | 0.28 | 1.51 | 17.37 | 21.39 |
| `-niter 1000000 -auto-threshold 1` (`t1`) | 1,000,000 | 374 | 661,842 | 38.10 | 0.49 | 1.80 | 57.91 | 61.70 |

`components` is `subtract_and_max` and the few lines around it
(`multiscale.rs:2085`). At the siblings' 2,000 components the loop is 0.1 %
of the wall; it carries the run only in a deep clean into the noise (`t1`:
62 % of the wall, the issue's regime: loops of 10-39 thousand positions for
20-70 thousand components each). All components are at scale 0 (point
sources); the threshold scan (`positions`) is under 2 % everywhere, so it was
left alone.

Run lengths, counted by a five-line `eprintln!` in the loop (not committed;
`glacier/runs-q*.txt` has one line per sub-minor loop: scale index,
positions, runs, components; `spanstat.py` sums them):

| Run | position updates (np x components) | work-weighted mean run length | plain mean |
| --- | ---: | ---: | ---: |
| `t3` (`runs-q1`) | 3.15e8 | 1.53 px | 1.60 |
| `t1` (`runs-q2`) | 1.22e10 | 1.24 px | 1.32 |
| `t3` with `-multiscale-scales 10,30` (`runs-q4`: shaped scales only, 159,292 components) | 5.45e8 | 1.71 px | 1.75 |

The largest loops of `t1`: 29,446 positions in 23,254 runs (71,476
components), 38,898 in 32,507, 37,031 in 31,100. With
`-multiscale-scale-bias 1.0` the run still picks scale 0 only. A scale-0
loop selects the pixels above a level set by the sub-minor gain, which in the
noise are scattered single pixels; the convolved maps of the shaped scales
are smoother but their runs are no longer (1.7 px). **Not measured: real
data with bright extended emission**, where the loops at large scales could
hold longer runs; no such MS was in this task's inputs.

Cost per position update on main: 38.1 s / 1.22e10 = 3.1 ns of wall with
four threads (`t1`, tasks of 2,048 positions), 3.5-7 ns serial (`t3`, loops
under 4,097 positions). The kernel here is the 2048² `f64` PSF, 32 MiB, as
large as the L3; each component reads one value per position at a new
offset.

## 2. The candidate (commit `c28b7725`)

`Spans::new(positions, n)`: runs `(first, y, x0, len)` in raster order, cut
at every row end and every multiple of `SUB_CHUNK` (2,048) positions so each
task owns whole runs. `subtract_and_max` per task and channel: the kernel
row and the clip once per run, then `v[i] -= t[j].into() * c` over the
contiguous pieces (a one-pixel run takes a direct path); the weighted sum
`0.0 + a_0 v_0 + a_1 v_1 ...` channel by channel over the task's positions;
the maximum by a new `kernels::max_skip_nan` (scalar, AVX2, AVX-512; a NaN
never taken, as `if v > best`) and a search for its first occurrence. Every
value sees the same operations in the same order: one subtraction of one
product per channel (no fused multiply-add), the sum from 0.0 in channel
order, the first of the largest under `>`.

Unit tests (4, passing at `c28b7725`): the earlier body kept as
`subtract_and_max_gather` and compared bit for bit (pick, value, every
channel's values, every sum) over 10 successive components on random masks
of density 0.003 to 1.0 in images of 1, 9, 96 and 257 pixels, `f64` and
`f32` kernels, 1 and 3 channels, both signs of `negative`, centres on the
four corners (windows clipped on every side) and on the picked position,
ties, a NaN at position 0, in the middle and at the end, all NaN and all
-inf; the runs give back the positions and never cross a row or a task; the
kernel equals the scalar scan at every level; the existing
`subtract_and_max_is_the_loop_and_sub_max`.

## 3. Measurement (shared-lock probes, cut timings)

No decision rule was written before these runs (an engineering change
merges on byte-identity and a cut timing; a gain had to show in the
`components` seconds of `t1`, the mode that exercises the loop).

`glacier/run.py ROOT 3 4 shared`: arms interleaved (main, branch) per mode
and repetition, one shared hold 15:37:05 to 15:45:00, binaries
`glacier/binaries.sha256` (main `c1587f85`, branch `c28b7725`), records
`glacier/shared.jsonl`, summary by `glacier/summarise.py`.

| Mode | Arm | FITS vs main-1 (5 files) | `components` s (3 runs) | median | clean s (median) | wall s (3 runs) | median |
| --- | --- | --- | --- | ---: | ---: | --- | ---: |
| `t3` | main | equal x3 | 1.08, 1.62, 1.68 | 1.62 | 14.85 | 17.95, 17.49, 17.68 | 17.68 |
| `t3` | branch | equal x3 | 1.18, 1.65, 1.85 | 1.65 | 15.04 | 18.07, 17.67, 17.91 | 17.91 |
| `t1` | main | equal x3 | 32.51, 34.43, 45.98 | 34.43 | 53.33 | 55.87, 56.11, 69.36 | 56.11 |
| `t1` | branch | equal x3 | 42.92, 40.52, 47.31 | 42.92 | 67.04 | 70.59, 62.37, 70.72 | 70.59 |

The branch is slower in all six pairs (`t1`: +32 %, +18 %, +3 %; `t3`: +9 %,
+2 %, +10 %). The host was shared (other sessions' jobs ran beside these; `t1` main alone
spans 32.5 to 46.0 s), so the size of the loss is loose; that there is no
gain is not. **Null.**

Earlier probes, kept as records:

- `glacier/probe-candidate1.jsonl` (15:07 to 15:13, one pair per mode, a
  busier hour): the first form of the candidate, without the one-pixel path
  (binary `e3f5fd29...`, not committed): `components` 3.18 -> 5.42 s (`t3`),
  81.5 -> 130.4 s (`t1`); 5 FITS equal per mode.
- `glacier/variants.txt` (`variants.sh`; `variants.patch` applies to
  `c28b7725`; `RANG_PROBE488` bit 0: runs instead of the gather, bit 1:
  channel-wise sum and SIMD maximum instead of the per-position scan), `t3`,
  two runs each, `components` s: gather + old scan 1.16, 1.38; runs + old
  scan 1.60, 1.57; gather + new scan 2.48, 1.77; runs + new scan 1.48, 2.98.
  No part of the proposal is faster than what main does; the FITS hash is
  the same in all eight.

## 4. Why, and a lead (not built)

With runs of 1.2-1.7 pixels a run costs as much to set up as a position
did, and there is nothing contiguous to vectorise. The scan over the task's
sums is a small part of a 3 ns update. What an update costs is the read of
the kernel: one value per position from a 32 MiB table at an offset that
moves with every component.

Probe of that reading (`variants-prefetch.txt`, `variants2.sh`, bit 2 of
`RANG_PROBE488` in `variants.patch`): main's gather with a software prefetch
of the kernel value 16 positions ahead, which cannot change a result. `t1`,
one pair: `components` 38.43 -> 29.35 s (-24 %), wall 61.9 -> 52.7 s; `t3`,
three pairs: 1.94, 1.52, 1.37 -> 1.16, 1.12, 1.35 s; FITS hashes equal.
**One shared-host pair on the mode that matters: a lead, not a result.** It
is outside this issue (no runs, no SIMD) and is not on this branch.

## 5. Exclusive timing: not run

glacier's exclusive window opens at 21:00; this session's runs ended at
15:45, so the exclusive timing is pending. The shared probes above are the
record until then. To repeat them under an exclusive hold (Git Bash, from
21:00; `guard.py` refuses outside the window, checked at 15:49: exit 3):

```sh
mkdir -p ~/Build/tmp/20261212-ms-spans-488/bin
cp -r /d/rang/outputs/stop28-20261116/data/h5.ms ~/Build/tmp/20261212-ms-spans-488/h5.ms
cd ~/Worktrees/rang/ms-spans-488
git checkout --detach c1587f85 && (cd core && cargo build --release --locked --bin gemclean) \
  && cp core/target/release/gemclean.exe ~/Build/tmp/20261212-ms-spans-488/bin/gemclean-main.exe
git checkout --detach c28b7725 && (cd core && cargo build --release --locked --bin gemclean) \
  && cp core/target/release/gemclean.exe ~/Build/tmp/20261212-ms-spans-488/bin/gemclean-branch.exe
git checkout ms-spans-488
python C:/Users/gijsm/Github/rang/tools/heavy_lock.py run -- python research/results/ms-spans-488/glacier/guard.py \
  C:/Users/gijsm/Build/tmp/20261212-ms-spans-488 python research/results/ms-spans-488/glacier/run.py \
  C:/Users/gijsm/Build/tmp/20261212-ms-spans-488 3 8 exclusive
python research/results/ms-spans-488/glacier/summarise.py C:/Users/gijsm/Build/tmp/20261212-ms-spans-488/exclusive.jsonl
rm -rf "C:/Users/gijsm/Build/tmp/20261212-ms-spans-488"
```

(the builds under `heavy_lock.py run --slots 4 --mem 12 --`; about 5 min
each, the timed runs about 8 min).

## For the coordinator

- Nothing to merge but this note, the CHANGELOG line and the tool-timings
  rows; `core/` at the branch tip equals `c1587f85`. `check_all.py --quick`
  passed at `8cd3818a` (1,666 s); the unit tests of section 2 exist at
  `c28b7725` only and left with the candidate. Local main `1a98c23d` also
  appended to `research/tool-timings.md`: expect an append conflict there.
- #488 can be closed as measured null on this cut, with the open point that
  no extended-emission MS was tried (run lengths at large scales on real
  data: count them with the `eprintln!` of section 1 before reopening).
- A new issue is worth filing (kind: speed, area: imaging): "multiscale
  sub-minor loop: the kernel gather is memory-bound; software prefetch (a
  shared probe gave -24 % of `components` on a deep clean, FITS equal), or
  a kernel layout that keeps the reads in cache". Not filed here (no GitHub
  writes in this task).
- The exclusive timing of section 5 is pending; for a change that is not
  adopted it would only size the loss, and nothing waits on it.
- Scratch `~/Build/tmp/20261212-ms-spans-488` is removed.
