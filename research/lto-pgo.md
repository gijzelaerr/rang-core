# Fat LTO and PGO for the shipped wheels (issue #421)

2026-12-09, measured. **Outcome: neither ships.** Fat LTO gave no speed-up
(CPU +2 % on every fixture); PGO gave 3-4 % on calibrate and about 2 % on the
dev-smoke chain, for twice the build time and a profile that must be committed
to be reproducible. The wheels keep the thin-LTO release profile (branch
`lto-pgo`: fat LTO in `d4fe0ded`, reverted in `2a47d04b`). Engineering change (AGENTS.md, Claims): a build setting
that must not change results, checked by byte-identity on the dev fixtures and
timed on them (timings on small cuts, nash, shared host). No scientific claim.
The issue's estimate (6-12 % across the Rust kernels, from a review) came with
`core/Cargo.toml`'s `gemclean` profile note: fat LTO gave 5.9 % fewer
instructions on the standalone GeMClean binary (research/gemclean.md section 5).

## 1. Arms

All arms are wheels built like the shipped ones: `tools/wheel/build.py`
(maturin 1.16.0, rustc 1.93.1, `RUSTFLAGS=-C target-cpu=x86-64`, abi3, a clean
`CARGO_TARGET_DIR` per build), installed into their own uv venvs (Python
3.12) on nash.

| Arm | Source | Profile | `_core.abi3.so` | Wheel |
| --- | --- | --- | ---: | ---: |
| thin | main `5e28eafb` (`git archive`) | release: thin LTO, codegen-units 1 | 14,161,888 B | 6,337,252 B |
| fat | branch `lto-pgo` | `wheel`: release + `lto = "fat"` | 13,634,544 B (-3.7 %) | 6,311,696 B |
| pgo-e2e | branch, `-Cprofile-use` | `wheel` + the e2e profile (section 3) | 11,149,000 B (-21 %) | 5,520,093 B |

`.so` SHA-256: thin `de1d6aa1…`, fat `85e6833a…`, pgo-e2e `fc04c8a5…`
(full hashes in [`results/lto-pgo/wheel-hashes.txt`](results/lto-pgo/wheel-hashes.txt)).

## 2. Build time and reproducibility

Clean wheel builds on nash, shared host, booked at 4 slots with
`CARGO_BUILD_JOBS=4` (a GitHub runner's 4 vCPUs). Thin and fat 3 each,
interleaved; the PGO builds ran later in their own holds, not interleaved:

| Arm | Builds (s) | Median |
| --- | --- | ---: |
| thin | 395.0, 394.2, 395.2 | 395 s |
| fat | 407.8, 411.2, 427.9 | 411 s (+4 %) |
| pgo-e2e, profile-use build | 357.1, 333.3, 323.8 | 333 s |
| PGO instrumented build | 441.9 | – |
| PGO whole (instrumented build + 2 trainings + merge + use build) | 442 + 64 + 333 | about 840 s (2.1 × thin) |

Three first builds at 16 jobs (stopped after the coordinator asked for
bookings that match use: the fat link sustained about 1.8 cores): thin 449.8
and 378.7 s, fat 414.9 s. The spread at 16 jobs is as large as the arm
difference, so no conclusion on job scaling is drawn. Every thin build gave
the same `.so` hash, and every fat build the same; two profile-use builds
from the same profile gave the same hash. Two training runs of the same
workload gave **different** profiles (`e2e-1` `315d006b…`, `e2e-2`
`6caa9569…`, both 4,143,704 B) and so different binaries (`fc04c8a5…`,
`d03d366a…`); hypothesis, not checked: the counters of the multithreaded
kernels differ from run to run (they are not atomic).
A PGO wheel is reproducible from a committed profile, not from a profile
regenerated in CI.

CI (`wheels`, workflow_dispatch run 48265462766, fat LTO): all five wheel
jobs and every test and e2e cell green. Wheel job wall time against main's
run 48261792507 (single runs): linux-x86_64 4:21 / 4:22, linux-aarch64 4:35
/ 4:19, windows-x86_64 7:20 / 7:32, macos-arm64 6:35 / 6:53, macos-x86_64
11:33 / 7:40.

## 3. PGO training

`-Cprofile-generate` on the fat build, then `llvm-profdata merge`
(rustup's `llvm-tools` for 1.93.1, LLVM 21.1.8), then `-Cprofile-use` with
`-Cllvm-args=-pgo-warn-missing-function` (no warnings).

- **e2e** (the profile used): `tools/e2e/run.py --installed`, the wheels
  workflow's e2e job (A1 small: flag, calibrate, apply, image), 64.4 and 71.4 s
  instrumented. The dev fixtures are not in the training set, so every
  fixture below is held out. Hottest functions: the AVX2 grid and degrid
  tasks of the wgridder, `Vec::resize`, rayon's bridge, rustfft's AVX
  butterflies and transposes.
- **dev-smoke** (an in-sample upper bound): stopped. The instrumented flag
  stage alone took 4,412 s (uninstrumented 117 s), one stage of one run at 8
  threads; hypothesis, not checked: the shared counters of the multithreaded
  kernels contend. Training on more than A1 small looks impractical in CI.
  There is no in-sample arm.

## 4. Runtime on the dev fixtures

`tools/dev_bench.py` per fixture, the arms interleaved round-robin (order
rotating per repeat) inside one hold, `--threads 8`, nash, shared 8 slots,
nice 19, ionice -c3. Wall seconds (CPU = user + system from `/usr/bin/time`),
medians of 3. Runs and receipts: [`results/lto-pgo/bench/`](results/lto-pgo/bench/).

Thin against fat, one hold per fixture (dev-cal, dev-img-3k, dev-smoke):

| Fixture, stage | thin wall | fat wall | thin CPU | fat CPU |
| --- | ---: | ---: | ---: | ---: |
| dev-cal, calibrate | 1,440 (1,440 / 1,561 / 1,440) | 1,501 (1,523 / 1,501 / 1,491) | 2,990 | 3,046 (+1.9 %) |
| dev-img-3k, image | 1,077 (1,077 / 1,128 / 1,069) | 1,095 (1,095 / 1,121 / 1,071) | 6,432 | 6,560 (+2.0 %) |
| dev-smoke, sum of 5 stages | 568 (568 / 596 / 550) | 579 (550 / 579 / 597) | 2,163 | 2,205 (+2.0 %) |

dev-smoke per stage (medians, wall / CPU s), with the PGO arm in the same hold:

| Stage | thin | fat | pgo-e2e |
| --- | ---: | ---: | ---: |
| flag | 117.0 / 649 | 124.7 / 675 | 121.2 / 679 |
| calibrate | 222.1 / 758 | 221.9 / 760 | **198.1 / 666** (194 / 206 / 198 against 222 / 239 / 216) |
| apply | 58.1 / 77 | 64.9 / 84 | 58.1 / 77 |
| image | 68.1 / 373 | 70.0 / 378 | 68.7 / 381 |
| selfcal | 97.3 / 305 | 97.0 / 309 | 95.2 / 308 |
| sum | 567.8 / 2,163 | 579.0 / 2,205 | 539.8 / 2,112 (-2.4 % CPU) |

PGO lowers calibrate (CPU -12 %) and leaves flag and image where fat LTO put
them (+2-5 % CPU over thin), so the chain gains about 2 %.

Thin against pgo-e2e on dev-cal, a second hold with its own thin arm
(`bench/dev-cal-pgo/`): calibrate 1,483 s (1,484 / 1,483 / 1,461) against
1,429 s (1,404 / 1,459 / 1,429), CPU 2,967 against 2,867 s: **-3.7 % wall,
-3.4 % CPU**, every PGO run below every thin run. PGO was not run on
dev-img-3k: dev-smoke's image stage showed no gain (+0.9 % wall, +2 % CPU),
and the host was full.

Thin-against-thin spread in these holds: up to 8 % on dev-cal (1,440-1,561 s),
5.5 % on dev-img-3k, 8 % on dev-smoke's sum; no wall difference of fat
exceeds it. The CPU differences (+2 % in all three fixtures) are consistent
but small.

## 5. Identity

Every repeat of every arm against thin repeat 1: dev-cal `differences: []`;
dev-img-3k and dev-smoke differ only in `image/summary.json` and
`selfcal/summary.json`, whose differing fields are the extension's own
SHA-256 (`gemclean_sha256`), wall times, time-stamped names, the venv path
and the raw hash of `image-report.json` (whose normalised hash dev_bench
finds equal). Every FITS image, calibration table, gain store and MS file is
byte-identical. Rust does not reassociate floating point or contract FMAs
without explicit flags, so neither LTO nor PGO may change a result; none did.

## 6. Decision

- **Fat LTO: no-ship.** No runtime gain on any fixture (CPU +2 % on each),
  build +4 % at 4 jobs, extension -3.7 %. The `gemclean` profile's 5.9 %
  fewer instructions (standalone binary, research/gemclean.md section 5) does
  not carry over to the extension's stages. Reverted on the branch; the
  `gemclean` profile in `core/Cargo.toml` is left as it is.
- **PGO: no-ship in CI now.** The gain is 3-4 % on calibrate (dev-cal) and
  about 2 % on the dev-smoke chain, flag and image not improved. The cost:
  - about 2.1 × the build time per platform (instrumented build, training,
    use build), on five wheel jobs, one of them the scarce macOS arm64 runner;
  - linux-aarch64 is cross-built on x86_64 (zig), so it cannot train in its
    build job; Linux wheels build inside the manylinux container, where the
    training needs the wheel's Python dependencies;
  - a profile regenerated in CI gives a different binary every run (section
    2); a reproducible wheel needs a committed profile (4.1 MB, tied to
    rustc 1.93.1's LLVM, stale as the kernels change: stale functions fall
    back to no profile without an error);
  - whether a Linux x86_64 profile applies to the other four targets is
    untested.
- Open, not measured: PGO on the thin-LTO build (every PGO arm here is fat +
  profile, so fat's +2 % on flag and image may hide part of PGO's effect);
  why calibrate responds to the profile (layout or inlining of a hot solver
  loop that a source-level change could get without PGO).

## 7. Paths

nash `~/Build/tmp/20261209-lto-pgo` (scripts `build_arms.sh`,
`bench_arms.sh`, `summarize.py`; wheels, venvs, profiles, bench runs),
worktree `~/Worktrees/rang/lto-pgo`. Copies of the scripts, `build-times.tsv`,
the hashes, every `bench.json` and `.time` file and `summary.txt` (the output
of `summarize.py`) are in [`results/lto-pgo/`](results/lto-pgo/); FITS
images, tables, wheels and profiles stay on nash until cleanup.
