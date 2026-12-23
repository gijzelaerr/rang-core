<!-- SPDX-License-Identifier: MIT -->
# A half-turn biases a whole-band KCROSS delay (#608)

**H-step holds in [Amendment 2, test 1](../../xf-branch-608.md#amendment-2-2026-12-23-before-any-run-on-the-new-tables).**
On 2026-12-23 the unchanged solver missed the injected delay by **1.153163
to 1.364277 ns** in all 27 stepped runs. The largest error in the nine
unstepped controls was **0.000308411 ns** (0.308411 ps). All 36 solves and
36,864 Xf channels returned valid results. No real table or measurement set
was used.

The frozen rule uses the absolute error of each signed fit, before rounding.
It holds if every stepped error exceeds 0.5 ns and every control error is
at most 0.05 ns. It fails if any stepped error is at most 0.05 ns.
All other outcomes are undecided. No seed was averaged away or excluded.

The approximate prediction of 1.0–1.6 ns needs a sign qualification.
13 of 27 stepped fits were negative. Only 13 of 27 signed fits were in
that positive interval, and 24 of 27 magnitudes were in it. The three
exceptions by magnitude were the 0.36 ns, 900 MHz runs, with one at
+1.625 ns and two near −0.905 ns. The rule scores distance from truth.

## Why the fitted delay moves

KCROSS combines the model-normalised XY and conjugated YX into a spectrum S.
It searches for the strongest peak of an eightfold zero-padded FFT and
refines its position with a parabola. The table reports the coherent
amplitude `A(t) = |mean(S / K(t))|` at the injected and fitted delays.

At the true delay, the step leaves the two sides pointing in opposite
directions. At 800 MHz, 482 channels cancel against 542, so the expected
amplitude there is only 60/1024 ≈ 0.059. The displaced peak gives about
0.723. Every stepped fit has a larger A at the fit than at truth. The
noiseless sign pattern is real after removing the delay and common phase,
so its Fourier magnitude is symmetric about the true delay. Sampling the
peaks on the FFT grid and adding noise can select either side. At zero
delay and a 900 MHz step the fit changes sign across seeds.

The per-channel Xf absorbs the remaining slope and step. Its combined
KCROSS and Xf phase error is 0.176–0.196° RMS across the 36 runs.
Using just the circular mean of Xf in the upper window would leave a
peak absolute phase error of 95.47–136.63° on stepped runs and at most
0.059° on controls. That comparison describes the effect of taking one
phase from the band top. It adds no gate and tests no proposed remedy.

## What was simulated

[simulate.py](simulate.py) uses the [#527 fixture](../../../tests/test_xf_branch_527.py)
with the [#527 table grid](../xf-flip-527/README.md#inputs) of 1,024 channels
of 531.25 kHz over 544–1088 MHz. Samples are at channel centres, from
544.265625 to 1087.734375 MHz. One scan contains six dumps of all 45 cross
baselines of ten antennas, in one solution interval.

- The point source and solve model agree throughout the band. I = 10 Jy,
  p = 9.8%, EVPA = 0.576 rad, V = 0. The six common feed angles span
  −1.0 to 1.2 rad in equal steps. `simtruth.stokes_coherency` and
  `simtruth.rotate` give XX, XY, YX and YY in the feed frame. The weak
  reversed source interval of #527 is absent. There is no leakage,
  flagging, RFI or upstream gain error.
- With frequency in GHz and delay in ns, let
  `K(τ) = exp(2πi τ (ν − 0.816))`. Multiply XY by
  `g = K(τ) exp(0.6i)` and YX by its conjugate. For a step, negate g
  from the first channel centre at or above the stated frequency.
  XX and YY receive noise only on top of the model.
- Add independent Gaussian noise of σ = 0.05 Jy to each real and imaginary
  component of all four hands, with weights 400 Jy⁻². NumPy `default_rng`
  uses `SeedSequence(seed, spawn_key=(delay_ps, step_mhz))`, with 0 for no
  step. Seeds 608, 609 and 610 give separate streams for each case.
- Use the unchanged [array solves](../../../python/snel/cal_pol.py)
  backed by [crosshand.rs](../../../core/src/cal/crosshand.rs).
  Call `kcross_solve` once over the band, divide XY by K at the fitted
  delay and YX by its conjugate, then call `xf_solve` on the corrected
  arrays. Xf retains the default per-channel solution. The optional
  KCROSS refinement and continuous Xf branch are off.

## All fits

The Xf column gives the circular mean over the 130 channels wholly inside
the note’s 960–1029.7 MHz window. RMS is the root mean square of the
wrapped phase of `g / (K(fit) x)` over all channels, with x the fitted
per-channel Xf. Both columns are in degrees. A(true) and A(fit) are the
coherent amplitudes defined above. The table rounds for display only.

| True ns | Step MHz | Seed | Fit ns | Abs. error ns | Upper Xf ° | RMS ° | A(true) | A(fit) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.00 | none | 608 | +0.000062 | 0.000062 | +34.37 | 0.184 | 0.9999 | 0.9999 |
| 0.00 | none | 609 | -0.000294 | 0.000294 | +34.39 | 0.182 | 0.9999 | 0.9999 |
| 0.00 | none | 610 | +0.000035 | 0.000035 | +34.37 | 0.182 | 1.0002 | 1.0002 |
| 0.00 | 700 | 608 | +1.153163 | 1.153163 | +140.05 | 0.187 | 0.4259 | 0.6562 |
| 0.00 | 700 | 609 | +1.153282 | 1.153282 | +140.07 | 0.181 | 0.4260 | 0.6562 |
| 0.00 | 700 | 610 | +1.153317 | 1.153317 | +140.06 | 0.186 | 0.4259 | 0.6563 |
| 0.00 | 800 | 608 | -1.364082 | 1.364082 | -57.68 | 0.186 | 0.0586 | 0.7232 |
| 0.00 | 800 | 609 | -1.364277 | 1.364277 | -57.67 | 0.180 | 0.0585 | 0.7231 |
| 0.00 | 800 | 610 | -1.364145 | 1.364145 | -57.70 | 0.179 | 0.0584 | 0.7230 |
| 0.00 | 900 | 608 | -1.263507 | 1.263507 | -64.18 | 0.181 | 0.3085 | 0.6839 |
| 0.00 | 900 | 609 | +1.263529 | 1.263529 | +132.95 | 0.183 | 0.3087 | 0.6839 |
| 0.00 | 900 | 610 | +1.263621 | 1.263621 | +132.94 | 0.184 | 0.3085 | 0.6841 |
| 0.13 | none | 608 | +0.130216 | 0.000216 | +34.37 | 0.183 | 1.0002 | 1.0002 |
| 0.13 | none | 609 | +0.130106 | 0.000106 | +34.37 | 0.176 | 1.0003 | 1.0003 |
| 0.13 | none | 610 | +0.130308 | 0.000308 | +34.36 | 0.185 | 0.9999 | 0.9999 |
| 0.13 | 700 | 608 | +1.284801 | 1.154801 | +139.95 | 0.181 | 0.4258 | 0.6560 |
| 0.13 | 700 | 609 | +1.284859 | 1.154859 | +139.94 | 0.187 | 0.4257 | 0.6560 |
| 0.13 | 700 | 610 | +1.284804 | 1.154804 | +139.95 | 0.189 | 0.4258 | 0.6561 |
| 0.13 | 800 | 608 | -1.232390 | 1.362390 | -57.84 | 0.185 | 0.0586 | 0.7231 |
| 0.13 | 800 | 609 | -1.232273 | 1.362273 | -57.83 | 0.187 | 0.0586 | 0.7229 |
| 0.13 | 800 | 610 | -1.232552 | 1.362552 | -57.81 | 0.187 | 0.0586 | 0.7230 |
| 0.13 | 900 | 608 | +1.394439 | 1.264439 | +132.88 | 0.179 | 0.3087 | 0.6841 |
| 0.13 | 900 | 609 | +1.394432 | 1.264432 | +132.85 | 0.186 | 0.3086 | 0.6840 |
| 0.13 | 900 | 610 | -1.134593 | 1.264593 | -64.09 | 0.182 | 0.3087 | 0.6840 |
| 0.36 | none | 608 | +0.359989 | 0.000011 | +34.38 | 0.196 | 1.0003 | 1.0003 |
| 0.36 | none | 609 | +0.360250 | 0.000250 | +34.34 | 0.186 | 1.0001 | 1.0001 |
| 0.36 | none | 610 | +0.360200 | 0.000200 | +34.36 | 0.185 | 1.0000 | 1.0000 |
| 0.36 | 700 | 608 | +1.514692 | 1.154692 | +139.96 | 0.179 | 0.4259 | 0.6561 |
| 0.36 | 700 | 609 | +1.514911 | 1.154911 | +139.94 | 0.188 | 0.4258 | 0.6561 |
| 0.36 | 700 | 610 | +1.514959 | 1.154959 | +139.95 | 0.182 | 0.4258 | 0.6563 |
| 0.36 | 800 | 608 | -1.002431 | 1.362431 | -57.82 | 0.179 | 0.0586 | 0.7229 |
| 0.36 | 800 | 609 | -1.002491 | 1.362491 | -57.81 | 0.179 | 0.0584 | 0.7229 |
| 0.36 | 800 | 610 | -1.002420 | 1.362420 | -57.83 | 0.188 | 0.0586 | 0.7229 |
| 0.36 | 900 | 608 | +1.624653 | 1.264653 | +132.87 | 0.185 | 0.3086 | 0.6839 |
| 0.36 | 900 | 609 | -0.904929 | 1.264929 | -64.10 | 0.180 | 0.3085 | 0.6838 |
| 0.36 | 900 | 610 | -0.904865 | 1.264865 | -64.07 | 0.179 | 0.3086 | 0.6838 |

## Reproduction and channel record

Base `3aaf6f37`, branch `codex/608-step-test`, glacier Windows,
Python 3.13.16, NumPy 2.5.5, Rust 1.100.1. From the repository root
with this worktree’s release extension installed, run

```powershell
python C:\Users\gijsm\Github\rang\tools\heavy_lock.py run --slots 4 --mem 8 -- .venv\Scripts\python.exe research/results/xf-step-608/simulate.py
```

The script prints the rows above and the decision and writes
`outputs/xf-step-608/spectra.csv.gz`. The [archived copy](spectra.csv.gz)
has one MIT comment line followed by a CSV header. Each row carries
`true_ns`, `step_mhz` (0 means none), `seed`, the unrounded `fit_ns` and
`freq_hz`. All four phases are signed principal angles in degrees
to seven decimal places.

| Column | Phase of |
| --- | --- |
| `after_k_deg` | Injected response left after KCROSS, `g / K(fit)` |
| `xf_deg` | Xf's fitted gain x for that channel |
| `residual_deg` | Truth after both solves, `g / (K(fit) x)` |
| `upper_residual_deg` | Truth after KCROSS and the upper-window mean in place of x |

Two runs gave byte-identical compressed CSV files. Recomputing the
three residual columns from the grid, injected parameters and recorded
fits agreed within 0.0000002° after wrapping. All 36 summary rows agree
with the channel record to display precision. The [run log](../../tool-timings.md)
includes the scoped Windows checks and the failed first pytest launch.

## Test 3 (Amendment 3)

H-step matched 4 of 8 large-delay blocks and all 9 controls.
The verdict is **undecided**.

## For the coordinator

A step alone suffices to displace this estimator on this synthetic UHF grid.
Its origin and the cause of the reported delays on real blocks remain open.
Test 2 awaits a separate table read. Phase 0, the seven arms, threshold
calibration, blind testing and signed-V acceptance remain open. No solver
or default changed.
