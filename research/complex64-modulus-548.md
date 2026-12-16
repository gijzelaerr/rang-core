# The complex64 residual modulus in `uvcontsub_flagger` (#548)

Frozen 2026-12-16, before the code. Correctness (flagging parity with
Tricolour 0.2.1); it changes results only with `transform_precision: complex64`.

## Question

With `transform_precision: complex64` (#185), `uvcontsub_flagger` should give
Tricolour 0.2.1's flags cell for cell. The host read (research/host-185-167.md,
branch host-185-167) found 460 of 530 cells still differ on A1, and 228 of 506
on S band. Per baseline, the cause shown there is the modulus of the residual
`|vis − fit|`:
- rang takes libm `hypotf` (`f32::hypot`);
- Tricolour takes NumPy's `np.abs` on complex64.

With NumPy's modulus, rang's transform port gives Tricolour's flags on every
baseline. Does computing the modulus as NumPy does close the gap?

## The reference kernel, and why

NumPy's complex64 `abs` has two SIMD kernels:
- **with FMA** (AVX2/FMA3, and the AVX-512 dispatch):
  `L * sqrt(fma(r, r, 1))` in float32, with `L = max(|re|, |im|)` and
  `r = min(|re|, |im|) / L`;
- **without FMA**: `L * sqrt(1 + r*r)`.

Checked in the cloud on 1,000,003 random values: NumPy 2.0.2 (Tricolour's
environment) and 2.5.5 both equal the FMA formula exactly, and differ from
`hypotf` on 31 %. The plain formula differs from the FMA one on 0.8 %; the
host read measured 3.7 % on its values.

**Reference: the FMA kernel.** Tricolour runs on MeerKAT hosts, and nash and
glacier (AVX2, FMA) take that kernel, so it is what Tricolour's flags are on
the hosts that matter. **Tricolour's own flags depend on the CPU:** on a
CPU without FMA, NumPy takes the plain kernel and Tricolour flags differently.
rang will not follow that. It computes the FMA formula with an explicit
`f32::mul_add`, a fused operation by definition (hardware or software), never
a contraction left to the compiler. So rang's flags are the same on every CPU,
and they equal Tricolour-on-an-FMA-host.

Special values, as NumPy 2.0.2 gives them (checked): either part infinite →
inf; else either part NaN → NaN; both zero → 0.

## Change

- `core/src/sumthreshold.rs`: in `uvcontsub_cycle`, when the fit is the
  complex64 one (`UvContSubFit::Numpy`), the residual modulus is the new
  `numpy_abs_c64(re, im)`. The float64 path (the default) keeps `hypot`, so its
  output is byte-identical.
- Strategy docs name the kernel and the CPU dependence of Tricolour itself.

## Tests and pass rule, decided now

- **T1, kernel:** `numpy_abs_c64` equals NumPy 2.0.2's `np.abs(complex64)` bit
  for bit on a fixed table of values where `hypotf` differs, and on the special
  values above (Rust unit test). Also in the cloud, on 1,000,003 random values
  against NumPy 2.0.2 (a script, not CI): 0 differences.
- **T2, a cell between the moduli:** a synthetic window in which one cell's
  residual lies between the two moduli (FMA modulus above the threshold,
  `hypotf` at or below it, or the other way). rang `complex64` must equal a
  NumPy reference of Tricolour's loop that uses the explicit FMA modulus, and
  must differ from the same reference with `hypotf` at that cell. The
  reference computes `fma(r, r, 1)` in float32 exactly (float64 plus a
  correction at float32 midpoints), not with `np.abs`. Then the test does not
  depend on the CI runner's CPU.
- The existing #185 tests switch their reference from `np.abs` to the same
  explicit kernel. Then they hold on any CI CPU.
- **Unchanged:** the float64 default is byte-identical (the #185 tests, the
  full suite, and the output-hash gate stay green).

**Pass:** T1 and T2 hold and the float64 output is unchanged. The host re-read
of A1 and S band (cells remaining against Tricolour) is left to the hosts. If
cells remain there, the cause is something else and gets its own report.
