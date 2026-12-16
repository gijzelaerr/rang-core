# Spectral-line memory: imcontsub and smooth_clip (#547)

Frozen 2026-12-16, before the code. Engineering, no change to results.

## Change

1. `line_imcontsub.subtract` fits the cube in pixel blocks: each block of
   pixels (the same blocks `fit_spectra` already solves in, in the same
   (ra, dec) order, with the knot jitter still drawn for every pixel at
   once from one generator) is gathered from the cube, fitted and written
   into the float32 (the cube's dtype) continuum and line outputs. The
   cube stays in its own dtype; it is read once.
2. `smooth_clip`'s spectral boxcar (`smooth_z`) transposes, smooths and
   writes back a bounded wave of pixels at a time instead of the whole cube.

## Rule

Pass when, for every case below, the output bytes equal main's
(SHA-256 of the FITS data, and of the mask and per-kernel records for
smooth_clip), and peak resident memory (ru_maxrss of a fresh process)
drops. Fail otherwise; a failed byte check is not shipped.

Cases: imcontsub on a 256 x 256 x 512 float32 cube with a line mask, with
and without jitter, ascending and descending frequency, `fit_tol` 0 and 20;
the existing tests of both modules. smooth_clip on the same cube with
kernels_xy [0, 3], kernels_z [0, 3, 9], replacement on.

Not in this change: the banded B-spline solve and float64 accumulation in
`boxcar_1d`, which change rounding and each need their own note.
