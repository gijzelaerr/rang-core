# df-simd-518: vector bodies for the Df solve's factorisation and diagonal

Branch `df-simd-518`, 2026-12-14, hosts glacier (Ryzen 7 7700X, Zen 4:
AVX2 and AVX-512F) and nash (Xeon E5-2695 v4, Broadwell: AVX2). Issue
#518, the follow-up of #509 (`research/results/df-chol-509/README.md`). An
engineering change: no frozen proposal note, but the rule below is
committed before any bench timing.

## Rule (committed before measuring)

**Results.** #509's rule, unchanged: every output of `leakage::solve`
stays **bit-identical** to main (1574fc59): `d`, the flags, `chi2`, `neq`,
`npar`, `gauge_antenna`, `var_re` and `var_im`. Every instruction-set
level (scalar, AVX2, AVX-512F) must give the scalar bodies' bits:

- Cholesky: each entry `(i, j)` of `L` receives its subtractions
  `l_ik * l_jk` in ascending `k`, one rounded multiply and one rounded
  subtract each (no fused multiply-add, no partial sums), then one
  division by the same `l_jj`; the pivot test fails at the same row.
- Diagonal of the inverse: each component of `L^-1 e_i` receives its
  subtractions `l_jk * z_k` in ascending `k`, then one division; the
  squares are summed in row order.
- Accumulation (if tiled): each entry receives the same addends in the
  same order.

Checks: unit tests of every level the CPU has against #509's test-only
`reference` (the factor, the solve, the diagonal, failing pivots, the
whole `Solution` on #509's seven problems), run on glacier (scalar, AVX2,
AVX-512F) and on nash (scalar, AVX2); the bench's output hash, which must
equal #485's on every case and arm (1 x 4,096 `0f866ee863241a59`,
4 x 1,024 `734516f3c3ea7c29`, 16 x 256 `570d78c90f45787d`), with
`cmp485.py` reporting 100 % of the variances bit-equal; the gain-hash and
output-hash gates with unchanged references.

**Timing.** #485's synthetic bench as #509 ran it
(`../df-chol-509/b509.py`, `run509.sh`, `all509.sh`: 64 antennas, n = 254,
one interval of 1 x 4,096, 4 x 1,024 and 16 x 256 dumps x channels,
`RAYON_NUM_THREADS=4`). Baseline: the extension built from main
(1574fc59) on the host, copied aside; branch: the extension at the
measured commit, copied aside. Three interleaved invocations of three runs
per arm.

- nash: the whole script under one shared
  `heavy_lock.py run --slots 4 --mem 8`, `nice -n 19 ionice -c3`. Cut
  timings on a shared host.
- glacier: exclusive holds are for 21:00-07:00 only and this session runs
  in the daytime, so the script runs under a shared
  `heavy_lock.py run --slots 4 --mem 8` beside other sessions. Cut
  timings, shared, labelled as such.
- A case is **faster** when all three branch invocation medians are below
  all three baseline medians and the median of medians falls by at least
  5 %; **slower** by the mirror rule.
- The change ships if at least one case is faster on a host and none is
  slower on either host. Otherwise it is recorded as null and the code
  reverted.
- A piece (the AVX-512F level beside AVX2 on glacier; a tiled
  accumulation) is kept only if it passes the same rule against the
  branch without it; pieces that fail are recorded with their numbers.

Kernel timings at n = 254 (a standalone program and the crate's ignored
test, one thread) choose between variants while developing; they are
indicative and decide nothing by themselves.
