# Resync beam on a smaller cyclic grid: `-beam-grid` (#130), stage 0

2026-12-14, cloud thread, branch `beam-grid-130`. Status: **option built, stage 0 read on two
simulated replays; the last major cycle fails the issue's rule on both.** Not proposed for the
batch list until the early-cycles variant below is built and read.

## 1. What the option does

`gemclean -beam-grid f` (1 < f <= 2, default 2) builds the beam's resync convolver on a cyclic
grid of side `m = smooth(ceil(f n))` (factors 2, 3, 5, 7; 1.5 x 6,144 = 9,216) from the same 2n
PSF: offsets up to `m/2` in each axis sit in their own cells, longer ones fold onto the offset
`m` away. The patch, the exterior, `f` and the restoring beam are the whole 2n beam's; major
cycles are untouched (the gridder; in `-replay` the image-plane major cycle keeps an exact 2n
beam of its own). The multiscale Fourier resync's shape spectra are built on the same grid.
`-beam-band` columns scale with the grid. Refused with `-stop-rule certified` and `-audit`
(both assume exact resyncs). The run logs `beam grid: ...` with the largest `|b|/b(0)` the
fold leaves out.

Default (`f = 2`) is the old code path: 38 of 38 FITS byte-identical against main e6ee1ab9 on
a simulated MS (4-channel joined multiscale, Högbom, and a 4-channel multiscale replay).

The PSF gridding pass at 1.5n (the issue's second half) is not built: it would also shrink
the exterior the Högbom loops need, and it waits on the reading below.

## 2. Stage 0

Simulated MeerKAT MS (`core/examples/gemclean_sim sim DIR SKY 1024 2 60 4 2`: 64 antennas,
2 h, 60 dumps, 4 channels over 200 MHz), 1024^2 at 2", Briggs 0, `-channels-out 4
-join-channels -multiscale -replay-dump`, then `-replay -multiscale -mgain 0.8
-auto-threshold 3 -niter 1000000` at f = 2, 1.5, 1.25. `stale_linf / peak` per major cycle
against the rule `(1 - mgain)/2 = 0.10` (cloud container, 4 cores; timings are labelled
container, not cut timings).

Disc sky (8 discs + 20 points, 262 Jy model): largest |b|/b(0) folded 1.6e-2 at both grids.

| cycle | peak | f=2 | f=1.5 | f=1.25 |
| --- | --- | --- | --- | --- |
| 1 | 1.08 | 2.5e-8 | 7.2e-3 | 9.8e-3 |
| 2 | 0.217 | 1.5e-7 | 1.6e-2 | 2.1e-2 |
| 3 | 0.043 | 1.0e-6 | 4.6e-2 | 5.7e-2 |
| 4 | 0.0086 | 4.3e-6 | **0.12** | 0.088 |
| 5 | 0.0017 | 2.6e-5 | **1.60** | **1.85** |

Resync 3.72 / 3.15 / 2.40 s (-15 %, -36 %), clean 15.0 / 13.9 / 12.5 s; 5 cycles each;
components 41,230 / 39,974 / 38,419. Final residual rms 8.286e-4 / 8.327e-4 / 8.374e-4
(+0.5 %, +1.1 %), model sum 262.74 / 262.67 / 262.37 Jy.

Point sky (50 points, 44 Jy):

| cycle | peak | f=2 | f=1.5 | f=1.25 |
| --- | --- | --- | --- | --- |
| 1 | 0.84 | 5.6e-8 | 1.2e-2 | 1.5e-2 |
| 2 | 0.167 | 4.6e-7 | 1.8e-2 | 2.8e-2 |
| 3 | 0.033 | 2.6e-6 | 2.2e-2 | 3.7e-2 |
| 4 | 0.0067 | 9.7e-6 | **0.52** | **0.57** |

Resync 1.11 / 0.74 / 0.55 s; 4 cycles each; final residual rms 1.3710e-3 / 1.3716e-3 /
1.3720e-3.

## 3. Reading

The cycle count does not change, but the rule fails in the last cycle on both skies, and in
the fourth on the disc sky at 1.5. The error is the folded sidelobe (1.6 % of the peak here,
a 2 h track) times the cycle's absolute flux, and the last cycle cleans many components near
the noise, so its flux is large against its peak. A full track's far sidelobes are lower, so
real data may read better, but the simulated reading does not support the option as a whole-run
setting.

Next step, as the issue foresaw ("1.5n for the early cycles only"): fold only while the bound
`2 x wrap fraction x b(0) x cycle |flux|` stays under `(1 - mgain)/2` of the cycle's peak, and
switch the beam to its exact 2n convolver after (the beam would hold both spectra, +56 % of its
spectrum memory, or rebuild once). On these sims that keeps 50-70 % of the resync time on the
cheap grid. Owner to decide whether that variant is worth building before v0.7.0.

## 4. Reproduce

```
cargo +1.93 build --release --manifest-path core/Cargo.toml --bin gemclean --example gemclean_sim
core/target/release/examples/gemclean_sim sim OUT disc 1024 2 60 4 2
core/target/release/gemclean -name OUT/ref -size 1024 1024 -scale 2asec -weight briggs 0 \
  -channels-out 4 -join-channels -multiscale -niter 20000 -auto-threshold 3 -mgain 0.8 \
  -no-update-model-required -replay-dump OUT/dump OUT/sim.ms
core/target/release/gemclean -replay -name OUT/rp1.5 -size 1024 1024 -scale 2asec -multiscale \
  -niter 1000000 -auto-threshold 3 -mgain 0.8 -beam-grid 1.5 OUT/dump
```

The per-cycle `stale_linf` was read from `joined.integrated.cycles` by a temporary print in
`run_replay` (not committed: the replay JSON is unchanged).

## Real replay dump (2026-12-14, owner's choice on #130)

Read on nash before any more code, as the owner chose on 2026-12-14. Branch e310efad, the
temporary per-cycle print of section 4 applied as
[temp-print.patch](results/beam-grid-130/real-dump/temp-print.patch) (not committed to the code).

- **Dump:** dev-img-3k (UHF gate run D, target scan 4, 1,024 channels) with D's image arguments
  adapted to the cut: 3,072² at 3″, Briggs 0.5, `-mgain 0.9`, `-auto-threshold 3`, `-auto-mask 5`,
  multiscale, `-fit-spectral-pol 2`, 8 joined channels, CORRECTED_DATA, field 3, unit weights,
  `-niter 1 -nmiter 1 -replay-dump`. 439,425 rows, 8 channels × (3,072² dirty, 6,144² psf2n),
  2.9 GB, kept at `nash:~/rang-data/outputs/20261214-beam-grid-130/dump/`
  ([SHA-256](results/beam-grid-130/real-dump/dump-SHA256SUMS)). Dump run 5:01 wall, 15.2 GB peak.
- **Replays:** no flag, `-beam-grid 2`, `1.5`, `1.25`, one at a time in a 10-slot / 24 GB shared
  hold on nash, nice 19, ionice -c3 ([bg.sh](results/beam-grid-130/real-dump/bg.sh)). Rule at this
  cut's `mgain 0.9`: `stale_linf / peak_start ≤ (1 − 0.9)/2 = 0.05` in every major cycle.
- **Check:** the no-flag and `-beam-grid 2` models are byte-identical in all 8 channels and their
  ratios are 7e-7 to 1.6e-5, as expected of an exact grid.

| Cycle | none / f2 ratio | f1.5 ratio | f1.25 ratio | resync s: none, f1.5, f1.25 |
| ---: | ---: | ---: | ---: | --- |
| 0 | 6.9e-7 | 0.020 | 0.027 | 50.2, 32.6, 26.7 |
| 1 | 4.0e-6 | **0.063** | **0.099** | 34.8, 25.1, 23.6 |
| 2 | 1.0e-5 | **0.103** | **0.244** | 27.6, 20.8, 20.6 |
| 3 | 1.6e-5 | 0.017 | 0.036 | 9.9, 9.1, 10.0 |

Four major cycles in every arm, all stopping at the threshold. Clean seconds 250.0 (none), 255.9
(f2), 217.0 (f1.5, −13 %), 218.7 (f1.25); resync total 122.5, 124.2, 87.6 (−28 %), 81.0 s.
Components 66,151 / 66,151 / 66,182 / 66,912; model sum 34.645 / 34.645 / 34.396 (−0.7 %) /
32.699 Jy (−5.6 %). Folded sidelobe fraction (`beam grid:` line) 5.7e-3 to 1.3e-2 per channel at
1.5 (sides 4,608²) and 6.3e-3 to 1.3e-2 at 1.25 (3,840²).

**Verdict: the rule fails at 1.5 on real data**, in cycles 1 and 2 (0.063 and 0.103 against
0.05); cycles 0 and 3 pass. Unlike the simulated replays, where only the last cycle failed, the
failures here are in the middle cycles, where the model's flux grows fastest (cycle 2 cleans
46,000 components). So `-beam-grid 1.5` does not go to the batch list as is. A fixed
"early cycles only" switch would fold only cycle 0 here (about 18 s of 122 s resync); the per-cycle
bound of the next step (fold while `2 × wrap fraction × b(0) × cycle |flux|` stays under
`(1 − mgain)/2` of the cycle's peak) is the variant this reading supports, since it decides cycle
by cycle. Cut timings on a shared host. The run root, except `dump/`, is removed.

## Per-cycle bound (2026-12-14, owner's choice on #130)

Built on the owner's choice after the real dump. The beam now holds both convolvers: the exact
2n one and the folded one. `Beam::convolve`, and so the replay's major cycle, is always exact. A
resync takes the folded convolver only when its bound fits the cycle's budget:

- bound: `cost × Σ|x|`, `cost = 2 × max |b(Δ)|` over offsets with a component past `grid − n` (a
  folded offset and the one it lands on are both that far out). With a Fourier-resync shape,
  `Σ|x| × Σ S`.
- budget: `FOLD_SHARE = 0.5` of `(1 − g)/2 × first peak`, set at each cycle start in the Högbom,
  joined and multiscale loops (`fold_budget`). It is zero for the rules without `g` (certified,
  misfit fraction, threshold), so every resync is exact there.
- A resync that replaces the map (the whole cycle's change) needs bound ≤ budget. One that adds to
  the map (the multiscale Fourier resync) spends from the budget, as its errors add up.

The run logs `beam grid: N resync convolutions folded, M exact` in `-replay`. With `-beam-grid`
the beam holds both spectra, so it takes more memory than the default.

Simulated replays (section 2's dumps, mgain 0.8, rule 0.10):

| sky | f | folded / exact | worst stale/peak | resync s | clean s |
| --- | --- | --- | --- | --- | --- |
| disc | 2 | - | 2.6e-5 | 4.31 | 16.7 |
| disc | 1.5 | 79 / 517 | 7.8e-3 | 4.20 | 16.4 |
| disc | 1.25 | 52 / 520 | 6.4e-3 | 3.77 | 14.2 |
| point | 2 | - | 9.7e-6 | 0.92 | 3.0 |
| point | 1.5 | 25 / 131 | 2.7e-3 | 0.94 | 2.9 |
| point | 1.25 | 26 / 134 | 3.1e-3 | 0.95 | 2.9 |

The rule now holds in every cycle, with a margin of 13 or more. Only 9-16 % of the resyncs fold,
so the speed-up is within the container's noise. The bound is a worst case: the measured stale is
far below it. Default (f = 2) is still byte-identical to main (38 of 38 FITS).

Reading: safe, but as built it buys little. The nash dump
(`nash:~/rang-data/outputs/20261214-beam-grid-130/dump/`) gives the real fold share. If that is
also low, the next lever is a tighter bound (for example the beam's largest value at each folded
offset distance, not one maximum over all), not a looser budget.

## Reading and decision: null, parked until after v0.7.0 (2026-12-14)

The per-cycle bound on the real dump (nash, #130 comment 7708193004): the rule holds in every
cycle at 1.5 and 1.25 (worst 8.6e-3 against 0.05), but only 3.6 % and 2.8 % of resyncs fold,
and clean is 254.3 s with and without the flag. **Null on speed.**

Why a tighter per-offset bound is not tried now. A pointwise bound must hold at the worst pixel,
so it is still `Σ|x|` times the largest beam change among the folded offsets that pixel sees, and
the folded offsets are by construction the far ones; sorting them by distance moves the constant
little. Even an exact error oracle could not fold much: with the whole run folded, cycles 1 and 2
measured 0.063 and 0.103, above the rule, so at most cycles 0 and 3 could fold whole. In the
first real reading cycle 0 was about 18 s of 122 s resync, so the ceiling is roughly 10-15 % of
resync, a few percent of clean, before the cost of holding both spectra. That does not justify
more machinery before the release.

What would change the picture: a resync scheme that is exact on the smaller grid (radler MR 224's
1.5n residual update with an image-size PSF, which needs the model's support bounded), or the
2n PSF pass at 1.5n for the PSF build (the issue's other half, 804 s of D's image stage), which
this branch did not touch. Both are for after v0.7.0. The branch stays unmerged as the record;
the option is off by default and byte-identical off.
