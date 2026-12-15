# Issue #479: do the shipped (baseline x86-64) wheels lose time to x86-64-v3?

Issue #479, v0.8.0. Branch `avx2-dispatch-479`, from main `7117cca1`, cloud thread, 2026-12-15. A speed
question, so ordinary checks apply (AGENTS.md). **Status: measured, null on this cut. No dispatch code was
written.**

## Question

The audit claimed 15-25 % on flag, calibrate and image for `pip install` users. The wheels build with
`-C target-cpu=x86-64` (SSE2), while local builds use `.cargo/config.toml`'s `x86-64-v3`, which measured -22 %
instructions. The proposal was runtime AVX2/FMA dispatch on the kernels that lack it. The kernels that already
dispatch at run time are gemclean's `kernels.rs`, `wgridder.rs` and `cal/leakage_simd.rs`. Before adding
dispatch anywhere, this measures whether the whole-stage gap exists.

## Method

- Two builds of the extension from the same tree, main 7117cca1, with rustc 1.93, `--release`, LTO off and 16
  codegen units (the cloud's quick build profile):
  - `base`: `RUSTFLAGS="-C target-cpu=x86-64"`, as the wheels are built;
  - `v3`: the repository's default, `x86-64-v3`.
- Data: `python -m rang.simtruth_ms generate full OUT --max-per-scan 4 --workers 4`. That gives A1 full's 64
  antennas and 256 channels, with every scan cut to 4 integrations: 185,472 rows and 2.3 GB.
- Run: `rang-core run` with the `ms-to-image` example's `config.yaml` and `strategy.yaml` (flag, calibrate,
  apply, image), on a fresh copy of the MS each time. Scripts:
  [bench479.sh](results/avx2-479/bench479.sh), [rep479.sh](results/avx2-479/rep479.sh).
- Host: the cloud container, 4 cores with AVX2, FMA and AVX-512F. It is not the heavy-locked nash or glacier, so
  this is a cut timing, labelled as such.

## Result (stage wall seconds, as `rang-core run` prints them)

| run | flag | calibrate | apply | image |
| --- | ---: | ---: | ---: | ---: |
| base 1 | 26.7 | 39.9 | 3.9 | 13.0 |
| v3 1 | 26.2 | 41.3 | 3.7 | 13.0 |
| v3 2 | 25.7 | 44.2 | 3.9 | 13.0 |
| base 2 | 26.2 | (disk full, cut off) | | |
| base 3 | 27.0 | 39.4 | 3.7 | 13.3 |
| v3 3 | 27.6 | 40.3 | 3.5 | 13.3 |
| base 4 | 27.5 | 41.6 | 3.4 | 13.1 |
| v3 4 | 28.0 | 39.4 | 3.5 | 13.6 |
| **median base** | 26.85 | 39.9 | 3.7 | 13.1 |
| **median v3** | 26.9 | 40.3 | 3.5 | 13.3 |

- Every stage differs by less than its run-to-run spread (flag ±1 s, calibrate ±2.5 s).
- The images are byte-identical between the builds: the same SHA-256 over the five FITS files of runs 3 and 4 in
  both builds.

## Reading

- On this cut the SSE2 wheels lose no measurable stage time to x86-64-v3. The 22 % fewer instructions do not
  turn into wall time. Two likely reasons: the stages are bound by memory, I/O and Python here, and the kernels
  that gain most from wide SIMD (gridding, CLEAN, the leakage solve) already dispatch at run time.
- So adding `#[target_feature]` entry points to sumthreshold, apply, average and the other modules would add
  unsafe code for no measured gain. Not done.
- Not covered:
  - a 16-thread host, where memory bandwidth per core differs;
  - full-size data, where cache behaviour differs;
  - kernel-level profiles. A gap hidden inside one stage could be found with `RANG_PROFILE` on nash.

  If the coordinator wants that before closing, it is one `dev_bench.py` run of the two builds on a dev fixture.

## For the coordinator

Null on a cloud cut: no change is proposed. Suggest closing #479 as measured null, or keeping it on v0.8.0
pending one dev-fixture timing on nash with the two builds (`RUSTFLAGS="-C target-cpu=x86-64"` against the
default).
