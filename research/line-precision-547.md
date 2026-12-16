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

## Results (2026-12-16)

### A: local basis, **pass**

- Same output SHA-256 as main on all four imcontsub bench cases
  ([precision-imc.jsonl](results/line-memory-547/precision-imc.jsonl) against
  [main.jsonl](results/line-memory-547/main.jsonl)). Time is 28-31 s against
  main's 36-41 s and line-memory-547's 40-46 s.
- `test_local_basis_is_the_dense_basis_bit_for_bit` covers orders 1, 2, 3
  and 5, with 2 to 149 basis functions. The basis is equal bit for bit.
- Basis time per block, local against dense:
  - 0.14 against 0.22 s at 13 functions;
  - 1.1 against 14.4 s at 149 functions (2,048 channels, 300 km/s).
- Measured after the change, the normal-matrix einsum and the solve are
  0.03 s of 0.20 s at 13 functions (512 channels). At 4,096 channels they
  are 0.018 s against 0.067 s for the basis (25 functions), and
  0.018 s against 0.022 s (81 functions).
  - A banded solve could therefore save up to about half of what remains,
    but only on cubes with many knots. It is still not built. It would
    need its own note and bound, because it changes rounding.

### B: `boxcar_f64`, **pass**

- B1, off: the bench `sc` case's mask and records equal main's
  ([precision-sc.jsonl](results/line-memory-547/precision-sc.jsonl)).
- B2, on: every output is 0 ulps from the exact mean on all 24 lines
  (64-32,768 values, radius 1, 4 and 25, with and without NaNs). Test:
  `boxcar_f64_is_within_one_ulp_of_the_exact_mean`.
- B3, the float32 path's largest error on the same lines:
  - 2-6 ulps at 64 values;
  - 7-23 ulps at 512 values;
  - 11-47 ulps at 4,096 values;
  - 55-142 ulps at 32,768 values.
  - This is the drift the note expected.
- B3 on the bench cube:
  - The final mask is the same here.
  - Per-kernel voxel counts move by 19-32 of 10^5 to 10^7. The masks
    accumulate across kernels, so a change in one kernel carries into the
    next.
  - Per-kernel rms moves by 8e-7 to 5e-5 relative.
- Time is the same (2.6 s against 2.7 s).

The default stays float32. Turning `boxcar_f64` on by default changes
masks near the threshold, and that call is the owner's.
