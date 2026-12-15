# Issue #217: rang's w-stacking floor against WSClean's on the same uvw

2026-12-15, host nash (shared, 8 slots / 24 GB under `tools/heavy_lock.py`,
nice 19 / ionice -c3). Engineering attribution; no science claim.

**Verdict: the floor is inherent to w-stacking at these settings, not a rang
defect.** WSClean 3.6 and 3.7 `-gridder wstacking` on the same Measurement
Set leave the same floor against their own wgridder as rang's `wstack` does
against rang's `wgrid`, at the same pixel, and rang's `wstack` image is within
5.7e-7 of the peak of WSClean's. The fix for #217 is therefore documentation
or a refusal of `--gridder wstack` at these settings, not a change to
`core/src/grid.rs`.

## Prior work

- `research/core-c-gridder.md`: rang's w-stacking gridder matches WSClean
  3.6-1 to 6.1e-7 of the peak on fifteen archived jobs (512² at 8″, 64
  layers, kernel 7, padding 1.2).
- `research/STATE.md` (DF1 item 0): the w-stacking edge error against an
  exact transform is Kaiser-Bessel aliasing at padding 1.2.
- `research/ts-p1.md` 14.3 and the cloud thread on #217 measured the floor
  but had no WSClean run at 2000² and 2″ on long MeerKAT baselines. This run
  adds that.

## Data

`wstack_217.py make-ms`: a synthetic MeerKAT snapshot, 64 antennas of
`data/meerkat.itrf.txt`, Dec −60°, 8 dumps of 8 s (the projection of
`research/results/gpu-parity/pad_2048.py`), 4 channels at 1.2-1.3 GHz,
16,128 rows, unit weights, no flags. Max |w| 12,365 λ (the cloud thread's
snapshot had 26,000 λ; its script is not in the repository), longest
baseline 32,341 λ. Two columns:

- `DATA`: 20 Jy at FITS pixel (800, 1000) (x = 0.4 W) plus 1 Jy Gaussian
  noise per correlation, seed 217;
- `CENTRE_DATA`: 20 Jy at the phase centre, no noise.

rang reads UVW and (XX+YY)/2 back from the MS, so all tools grid the same
uvw. Images 2000² at 2″, natural weighting, Stokes I.

## Settings

- rang (main 8b1ec134, `venv-rang3`; `core_grid.py`, `lightcurve.py`,
  `grid.rs` unchanged to c6894673): `wgrid` is `lightcurve.snapshot(gridder="wgrid")`
  (epsilon 1e-6); `wstack` is `lightcurve.snapshot(gridder="wstack")`
  (64 layers, kernel 7, padding 1.2, f64, CPU); the other arms call
  `core_grid.invert` with the layers, kernel and padding named.
- WSClean 3.6 (2025-02-07, `stimela_wsclean_1.8.0.sif`) and 3.7 (2026-02-16,
  `/usr/bin/wsclean`): `-size 2000 2000 -scale 2asec -pol I -weight natural
  -niter 0 -no-reorder -no-min-grid-resolution -j 8 -abs-mem 16` plus
  - `wgrid`: `-gridder wgridder -wgridder-accuracy 1e-6`;
  - `wstack`: `-gridder wstacking -wstack-nwlayers 64 -wstack-kernel-size 7 -padding 1.2`;
  - `wstack-l256-k15-p2`: `-gridder wstacking -wstack-nwlayers 256 -wstack-kernel-size 15 -padding 2.0`.

  WSClean's own suggestion for this MS is 8 w-layers.

The decision rule is in the docstring of `wstack_217.py`, written before the
runs.

## Results

max |A − B| over the full image / the inner half (central 1000²), as a
fraction of the wgridder peak (20.0004 Jy on `DATA`, 20.0000 Jy on
`CENTRE_DATA`). All thirteen images per column peak at the same pixel.

| A − B | DATA full | DATA inner half | CENTRE full | CENTRE inner half |
| --- | ---: | ---: | ---: | ---: |
| rang wstack (64, k7, p1.2) − rang wgrid | 0.0193 | 0.0011 | 0.0150 | 7.6e-4 |
| WSClean 3.6 wstack − WSClean 3.6 wgridder | 0.0193 | 0.0011 | 0.0150 | 7.6e-4 |
| WSClean 3.7 wstack − WSClean 3.7 wgridder | 0.0193 | 0.0011 | 0.0150 | 7.6e-4 |
| rang wstack − WSClean 3.6 wstack | 3.8e-7 | 3.8e-7 | 5.3e-7 | 5.3e-7 |
| rang wstack − WSClean 3.7 wstack | 3.6e-7 | 3.6e-7 | 5.7e-7 | 5.7e-7 |
| rang wgrid − WSClean wgridder (control, 3.6 and 3.7) | 4.7e-8 | 4.7e-8 | 4.6e-8 | 4.6e-8 |
| rang wstack 256, k15, p2.0 − rang wgrid | 2.1e-4 | 5.2e-5 | 2.6e-4 | 4.4e-5 |
| WSClean 3.6 / 3.7 wstack 256, k15, p2.0 − own wgridder | 2.1e-4 | 5.2e-5 | 2.6e-4 | 4.4e-5 |
| rang wstack 256, k15, p2.0 − WSClean 3.6 / 3.7 same | 3.7e-7 / 3.8e-7 | same | 5.0e-7 | same |

rang's other arms against rang `wgrid` (`DATA`, full / inner half): 16
layers 0.0193 / 1.7e-3; 31 layers 0.0193 / 1.3e-3; 256 layers 0.0190 /
3.4e-4; 64 layers, kernel 15, padding 2.0 0.0016 / 1.1e-3. The largest
differences at kernel 7 and padding 1.2 sit within 7 pixels of the image
border ((1993, 1094) on `DATA`, (7, 1037) on `CENTRE_DATA`), at the same
pixel in rang and in both WSClean versions.

Reading:

- Gate A holds: rang's 64-layer floor on `DATA` is 0.0193 of the peak, the
  cloud thread's 0.019. Gate B holds: the wgridders agree to 4.7e-8.
- At the default settings the full-image floor is Kaiser-Bessel aliasing at
  the border: more layers do not move it, kernel 15 with padding 2.0 removes
  it (0.0193 → 0.0016), and what remains inside is the w-layer
  quantisation, which more layers reduce (inner half 1.1e-3 → 3.4e-4 at 256
  layers; 5.2e-5 with 256 layers, kernel 15 and padding 2.0).
- This disagrees with the cloud thread's report that kernel 7/11/15 with
  padding 1.2/1.5/2.0 all stay at 0.0165-0.0168. On this MS, in both rang
  and WSClean, kernel 15 with padding 2.0 moves the full-image floor by 12×.
  The cloud thread's snapshot (max |w| 26,000 λ) was not reproduced exactly,
  so its numbers are not re-measured here.
- Even at 256 layers, kernel 15 and padding 2.0, both tools stay at 2.1e-4
  of the peak, 20× above #217's proposed validation of 1e-5 against the
  wgridder. Plain w-stacking does not meet that bound on this geometry in
  WSClean either.

## Files and timings

- `wstack_217.py`: MS builder, rang arms, comparison; `run.sh`: the nash
  driver (run root `~/rang-data/outputs/20261215-wstack-217/`, deleted after
  the archive was taken).
- `wstack_217.json`: every pair, both columns, peak values and positions,
  argmax pixels; `sim.ms.json`: row count and w range;
  `rang_timings.json`, `timings.txt`: wall times.
- Wall (nash, 8 threads, shared): rang, both columns, 14 images, 349 s
  (wgrid 0.6 s, wstack 9.6 s, 256 layers 33.7 s, 256/k15/p2 95.6 s per
  image); WSClean 3.6 per image wgridder 3 s, wstack 8 s, 256/k15/p2 54 s;
  WSClean 3.7 2 s, 6-7 s, 53 s.
