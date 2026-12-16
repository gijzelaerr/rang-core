# An exact Tricolour transform in the uvcontsub step (issue #185)

Status: **frozen 2026-12-15, before the flagger option is built.** Sections 1-4
are not edited after this commit; results go in section 5.

## 1. Cause (shown)

A1's 530 differing cells against Tricolour 0.2.1 are 413 from one baseline,
traced in `e2-acceptance.md` section 2.5 to the port's `lowpass_fit`: an exact
float64 DFT rounded to complex64, where Tricolour calls `np.fft.fft` and
`np.fft.ifft` on complex64. One cell 2 float32 ulps from the threshold flips,
and step 9 turns that into 18 whole channels. Owner decision 2 accepted the
difference; #185 asks for an exact mode.

Read from NumPy 2.x (`numpy/fft/_pocketfft.py`, `_pocketfft_umath.cpp`;
Tricolour 0.2.1 requires `numpy>2.0`), and reproduced bit for bit before
this note:

- `np.fft.fft(x)` with `norm=None` passes the Python int `1` as the scale
  factor. Type resolution then runs the **double** loop: complex64 in,
  pocketfft's C++ `cfftp<double>` with `fct = 1.0`, result rounded to complex64.
- `np.fft.ifft(x)` passes `1/n` as a Python float, which casts to the input's
  type: the **float** loop, `cfftp<float>` with `fct = float32(1/n)`
  multiplied in after the backward pass.
- `cfftp` factors 4 first, then 2, 3, 5, 7, 11 and a generic pass; twiddles
  come from `sincos_2pibyn`, which on x86_64 Linux and macOS evaluates
  `0.25L*pi/n` in 80-bit long double (`MSVC` builds use double).

The port in `core/src/pocketfft_c.rs` (MIT AND BSD-3-Clause, pocketfft's
licence kept) reproduces both calls on the 39 lengths `pfcheck.py` lists (1 to
32768, factors 2, 3 and 5) with 0 differing bits under NumPy 2.0.2 and 2.5.5 on x86_64
Linux (`research/results/tricolour-exact-185/pfcheck.py`). It handles the
factors 2, 3, 4, 5 and 8 only and refuses other lengths.

## 2. Change

`uvcontsub_flagger` gains `transform_precision: float64 | complex64` in the
strategy kwargs. `float64` (default) keeps today's exact DFT and is byte
identical. `complex64` replaces the fit with Tricolour's two NumPy calls as
ported: forward double with factor 1, round to complex64, zero bins from
`taylor_degrees`, backward float with factor `float32(1/n)`. A channel count
with a prime factor above 5 is refused with `complex64`. Nothing else in the
step changes.

## 3. Check (rule frozen here)

Synthetic only (the S0, S1 and A1 reads need host data and stay with a host).

- **T1, transform:** `pfcheck.py`: 0 differing bits against `np.fft.fft` and
  `np.fft.ifft` on complex64 for every length it lists, under the NumPy in
  `/home/user/tric-venv` (2.0.2) and the repo venv (2.5.5).
- **T2, step:** `step185.py`, seeds 560, 561, 562, each at 256, 1000, 1024
  and 4096 channels: a synthetic window (6 baselines, 32 times, a smooth
  bandpass, Gaussian noise, narrow-band and broadband RFI, a few flagged
  channels) through rang's `flag_rows` with the strategy step
  `uvcontsub_flagger` alone (defaults, and `or_original_from_cycle: 0`).
  Tricolour 0.2.1's own `uvcontsub_flagger` runs on rang's window intensity
  and input flags for that step. **Pass:** 0 differing cells on all 24 cases
  with `complex64`. The `float64` count is reported, not gated.
- **T3, default:** the existing suite and the output-hash gate unchanged.

Pass on T1-T3 ships the option (off by default). A fail is written up here
with its cause, and nothing ships.

## 4. Not claimed

Gate 3a on S band (S0 460 cells, S1 46) is not addressed: its per-step
attribution needs the S-band data. Whether the A1 cells reach 0 with the
option is a host read (A1 run with `transform_precision: complex64`).
Windows builds (MSVC NumPy uses double twiddles) are not checked here.

## 5. Results (2026-12-15, cloud container, x86_64 Linux)

**Pass on T1-T3.**

- **T1:** `pfcheck.py` seeds 0 and 1: no differing value on any listed
  length, under NumPy 2.0.2 (Tricolour's venv) and 2.5.5.
- **T2** (`step185.json`, Tricolour 0.2.1 under NumPy 2.0.2): `complex64` 0
  differing cells on all 24 cases (49,152 to 786,432 cells each, Tricolour
  flagging 13-35 %). `float64` differs by 1 cell on 4 cases (s560 4096 o0,
  s561 1000 o1, s562 1024 o0, s562 4096 o1) and 0 on 20. A single cell, not
  A1's 18 channels, because here no later step (A1's step 9) re-thresholds on
  the step's flags.
- **T3:** the full suite passes with the option off; nothing in the default
  path changed (the `float64` branch is the old code).
- `tests/test_tricolour_exact_185.py` keeps T1 on 8 lengths and T2 on two
  cases against a NumPy copy of Tricolour's published loop.

Batch-list row: none. The claim is "Tricolour's cells exactly", read against
Tricolour itself on A1 and S band (gate 3a's rule), not by the batch run's
quality table. That host read is: A1 with `transform_precision: complex64` in
the strategy, expected 413 of the 530 cells to go (the other 117 are not
attributed).

## 6. Host reads (2026-12-16, glacier and nash; post hoc)

**The expectation in section 5 fails: the 413 A1 cells stay with
`complex64`.** Details, scripts and archives in
[host-185-167.md](host-185-167.md).

- **A1** (E1's m32 regenerated, Tricolour 0.2.1 under NumPy 2.0.2, gate 3a's
  count): float64 530 cells (reproduces E1), complex64 460, of which 413 on
  scan 1 m014-m053 as before. Same totals from the Windows build and a Linux
  wheel of `ca0cf727`.
- **S band** (every scan of S0 and S1, read in place): float64 S0 460, S1 46
  (reproduces the gate); complex64 S0 227, S1 1.
- **Cause, shown per baseline on all 31 A1 and 9 S-band baselines that
  differ:** two independent roundings at the clip threshold. (1) The
  transform, which this option fixes: every cell it removes. (2) The
  residual's modulus: rang takes `f32::hypot` (libm `hypotf`); Tricolour
  takes NumPy 2's complex64 `np.abs`, which with AVX2/FMA3 dispatch is
  `L * sqrt(fma(r, r, 1))` (`r = min/max` of the absolute parts in float32)
  and differs from `hypotf` on 35 % of values. With the port's transform and
  NumPy's modulus, an instrumented copy of Tricolour's loop gives Tricolour's
  flags at the first differing step on every baseline; with `hypotf`, rang's.
  The modulus holds every remaining cell (A1 418 + 42, S band 228). Section
  1 was right for float64: on m014-m053 the float64 DFT with NumPy's modulus
  still gives rang's cell. But the same cell flips on the modulus alone, so
  it needs both parts exact; so do the other five A1 baselines that keep
  their cells.
- T2 did not see it: its 24 synthetic cases have no cell whose two moduli
  fall on opposite sides of the threshold.
- Without FMA dispatch (`NPY_DISABLE_CPU_FEATURES` removing AVX2 and FMA3)
  NumPy computes `L * sqrt(1 + r*r)`, which differs from the FMA result on
  3.7 % of values: Tricolour's own flags depend on the host CPU.
- Defect not patched here; filed as #548.
