# #548 kernel checks (cloud, 2026-12-16)

- `abscheck.py` (NumPy 2.0.2 in a Tricolour 0.2.1 venv, and NumPy 2.5.5):
  on 1,000,003 random complex64 values `np.abs` equals the FMA formula on all,
  differs from the plain formula on 7,951 and from `hypotf` on 309,158. Output:
  `2.0.2 fma-diff 0 plain-diff 7951 hypot-diff 309158` (2.5.5 the same).
- The Rust `numpy_abs_c64` (copied into a standalone program) on the same
  1,000,003 values against NumPy 2.0.2's bits: 0 differ; `hypotf` 309,158.
- `research/results/tricolour-exact-185/step185.py` on this branch: every
  complex64 case 0 cells against Tricolour 0.2.1 (float64 1 cell on two
  cases, as before).
