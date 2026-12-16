# imcontsub's B-spline cost and smooth_clip's boxcar accumulation (#547)

Frozen 2026-12-16, before the code. Follows research/line-memory-547.md
(same issue), whose "not in this change" items these are.

## A. imcontsub: where the time goes, and the banded solve

Measured before deciding (one block of 420 pixels x 512 channels, 13 basis
functions, the bench cube of line-memory-547):

| step | seconds per block |
| --- | ---: |
| `bspline_basis` (dense Cox-de Boor over every knot interval) | 0.265 |
| normal matrix `einsum("pck,pc,pcl->pkl")` | 0.018 |
| right-hand side einsum | 0.004 |
| `np.linalg.solve` | 0.005 |
| fit einsum | 0.003 |

The dense einsum and the dense solve are 9 % of a block; the basis is 90 %.
A banded normal matrix and a banded solve would change rounding to save at
most that 9 %, so **the banded solve is not built** (no option).

What is built instead: `bspline_basis` evaluates only the order + 1
non-zero functions at each channel (the knot interval holding the channel,
then the same recursion on a window padded with zeros, with the same
formulas and guards) and scatters them into the dense array. Every non-zero
value comes from the same floating-point operations as before, so this is
expected to be **byte-identical** and needs no option.

Rule A: pass when the five line-memory-547 bench cases give the same output
SHA-256 as main and imcontsub's time drops; the basis also equals the dense
one value for value on random knots (unit test, both kept). If any byte
differs, the change is not shipped as is: it goes behind an option with its
own bound.

## B. smooth_clip: float64 accumulation in `boxcar_1d`

Today `boxcar_1d` keeps a float32 running mean from the end of the line
(`line[i] = line[i+1] + (x[i] - x[i+w]) / w`). Its rounding error is a
random walk over the line: about sqrt(n) x 2^-24 x |values| after n steps,
up to n x 2^-24 in the worst case, so long spectra (thousands of channels)
drift.

Option (off by default, default byte-identical): `boxcar_f64` in
`rang._core.smooth_clip`, `line_mask.make(boxcar_f64=...)`, `line mask
--boxcar-f64` and the line stage's `mask.boxcar_f64`. It keeps the running
*sum* in float64 and writes `float32(sum / w)`.

Expected change: each output becomes the correctly rounded boxcar mean of
its float32 inputs, or one float32 ulp from it; smoothed values move by
up to the float32 path's drift; mask voxels within that distance of the
threshold can flip.

Rule B, decided now:
1. Off: byte-identical to main (bench `sc` case SHA-256 and records).
2. On: on lines of 64, 512, 4,096 and 32,768 values (Gaussian noise plus a
   constant offset of 100 sigma, and with NaNs), every output is within
   1 float32 ulp of the float64 direct-sum boxcar rounded to float32.
3. Reported, no bound: the float32 path's largest error on the same lines
   (in ulps), and on the bench cube the voxels whose mask changes and the
   per-kernel rms change.

Pass = 1 and 2. A pass does not change the default; turning it on by
default changes results and is the owner's call.
