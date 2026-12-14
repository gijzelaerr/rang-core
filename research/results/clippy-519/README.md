# clippy-519: clippy on the newest stable Rust (issue #519)

2026-12-14, host glacier, branch `clippy-519`. Implemented and checked; a lint
change, so nothing is measured beyond the gates.

## What failed

`cargo +stable clippy --all-targets -- -D warnings` (stable 1.99.1,
58cf8f9c3) failed on one lint only, `clippy::chunks_exact_to_as_chunks`
(`chunks_exact(N)` or `chunks_exact_mut(N)` with a constant `N`), at 77 sites.
Run without `-D warnings`, so that every target is linted, no other lint fires.

| Crate | Sites |
| --- | --- |
| root (`src/response.rs` 9, `src/projector.rs` 2) | 11 |
| `core/` lib and tests, 19 files | 50 |
| `core/` with `--features gpu` (`gpu/invert.rs` 2, `gpu/tests.rs` 3) | 5 |
| `core/examples` (5), `core/src/bin/gram_solver_bench.rs` (1) | 6 |
| `core/py` (`cal_delay_offset.rs` 3, `clean.rs` 2) | 5 |

## What changed

Every site is fixed; no `allow` was needed. An `allow` of this lint would
itself need `unknown_lints` allowed on 1.93, which does not know it.

- 60 sites take clippy's own suggestion: `as_chunks::<N>().0` (or
  `as_chunks_mut`), with `.iter()` / `.iter_mut()` where an iterator is chained.
- 17 sites clippy gave no suggestion for (the second half of a `zip`, an
  iterator held in a variable): the same replacement by hand.
- Where the chunk iterator's remainder was used (`projector::dot`,
  `sumthreshold::lanes_add`, `lanes_slide`, `lanes_drain`), the remainder is
  the second half of `as_chunks`'s pair. Loop bodies, their order of
  operations and the local copies of each block are as before.
- The chunk is now `&[T; N]`, so 25 `x.try_into().unwrap()` (or `.expect`)
  to an array became `*x`, and `core/src/predict.rs` lost two `try_into`
  lines that only restated the type.
- `slice::as_chunks` is stable since Rust 1.88, so the pinned 1.93 compiles it.
  (The repository's floor is higher: 1.89, see "The pin bump" below.)

The other `chunks_exact` calls in the three crates (on 26 lines, rayon's
`par_chunks_exact` included) have a size known only at run time; the lint does
not apply and they are unchanged. None sits behind a `cfg` that Windows
skips.

## Checks

| Check | Result |
| --- | --- |
| `cargo +1.93 clippy --locked --all-targets -- -D warnings`: root, `core/`, `core/ --features gpu`, `core/py` (Windows) | pass |
| the same with `+stable` (1.99.1, Windows) | pass |
| `+stable`, root and `core/`, on Linux (WSL Ubuntu, a copy of the commit) | pass |
| `+1.93` on Linux (the quick check's Linux leg) | pass |
| `python tools/check_all.py --quick` | PASS, see below |
| gain-hash gate, output-hash gate | PASS, references unchanged (no file under `tests/data/` in the diff) |

Stable clippy was not run on macOS or aarch64, and `core/py` was not linted
with `--features gpu` on stable. CI runs 1.93 only.

Quick check runs (PowerShell, inside `heavy_lock.py run --slots 6 --mem 16`):

- at the first commit (before the rebase onto the #481 merge, 76 of 77 sites):
  PASS in 1,679 s, cold worktree; Rust 23 root and 455 core tests, pytest
  2,740 passed / 174 skipped / 1 xfailed, gain-hash gate PASS, output-hash
  gate PASS (reference 079b840a), Linux leg 155 passed / 2 skipped.
- at 9e307dd2 (all 77 sites, on the #481 merge db4e9c36): PASS in 1,516 s;
  Rust 23 root and 456 core tests, pytest 2,740 passed / 174 skipped /
  1 xfailed, gain-hash gate PASS, output-hash gate PASS (reference 079b840a),
  Linux leg 167 passed / 2 skipped.

## What a pin bump needs (written before the bump)

Before the bump below the pin was 1.93 (1.93.1 where a patch version is named). A bump touches:

- `python/rang/check.py` `TOOLCHAIN`, and the same constant in
  `tools/check_all.py`, `tools/cold_build_bench.py`, `tools/gpu_parity.py`;
  `tools/output_hash_gate.py` has `+1.93` written out (line 519).
- CI: `RUST_VERSION` in `.github/workflows/tests.yml`, `docs.yml`,
  `output-hashes.yml`, `wheels.yml`. The cargo cache keys carry the version,
  so the first runs are cold.
- Wheels: the default `RUST_VERSION` in `tools/wheel/build.py` and
  `tools/wheel/build.sh` (the manylinux container installs it with rustup in
  `build-inside.sh`, so no image change, but a new toolchain download and a
  fresh wheel audit: glibc floor, the x86-64 baseline, abi3).
- MSRV: no `Cargo.toml` declares `rust-version` and there is no
  `rust-toolchain.toml`. Either add `rust-version` to the three manifests at
  the bump, or keep stating the version in prose only. The code needs
  1.89, not 1.88 as first written here (see below).
- Hash references: a new compiler (and its LLVM) can change floating-point
  code generation. The gain-hash and output-hash references
  (`tests/data/output-hashes/`) have to be compared on glacier, nash and the
  six CI runners, and re-recorded with a note if they move
  (`research/determinism-matrix.md`).
- Each host's toolchain: glacier (Windows and WSL), nash, and the
  `.rang-rustc-vV` stamps, which make every target directory rebuild once.
- Prose: `CONTRIBUTING.md`, `README.md`, `docs/contributing.md`,
  `docs/developer/index.md`, `docs/installation.md`, `docs/quickstart.md`,
  `tools/check-all.sh`'s usage line. The frozen campaigns in `history/` keep
  1.93 (their receipts depend on it).
- The lints between the bump's version and the newest stable at that time:
  rerun this note's first command without `-D warnings`.

## The pin bump to 1.100.1 (2026-12-14, branch `rust-pin-519`)

Host glacier; latest stable 1.100.1 (20ddd0171, 2026-11-25), installed with
`--profile minimal -c clippy,rustfmt` on Windows and in WSL Ubuntu.

- Lints: `cargo +1.100.1 clippy --locked --all-targets` without `-D warnings`
  raised one new lint, `clippy::needless_range_loop`, at two sites:
  `src/lib.rs` (`Operator`'s sky loop, now
  `self.cache[i].iter().take(self.sky.len())`, the same elements in the same
  order) and a test in `core/src/cal/diag.rs`. No `allow` needed.
  With `-D warnings`: root, `core/`, `core/ --features gpu`, `core/py` pass on
  Windows; root and `core/` pass on Linux (WSL, a copy of cbcd94c6).
  `cargo fmt --check` on 1.100.1: no change in any crate.
- References changed: `TOOLCHAIN = "1.100.1"` in `python/rang/check.py`,
  `tools/check_all.py`, `tools/cold_build_bench.py`, `tools/gpu_parity.py`;
  `tools/output_hash_gate.py` reads `rang.check.TOOLCHAIN` for its provenance;
  `RUST_VERSION` in `tests.yml`, `docs.yml`, `output-hashes.yml`,
  `wheels.yml`; the defaults in `tools/wheel/build.py` and `build.sh`;
  `tests/test_check_all.py`, `tests/test_core_cli.py` (which now takes the
  toolchain from `rang.check`); prose in `README.md`, `CONTRIBUTING.md`,
  `docs/contributing.md`, `docs/developer/index.md`, `docs/installation.md`,
  `docs/quickstart.md`, `tools/check-all.sh`. `history/`, `research/`
  receipts and `examples/` keep 1.93; `CONTRIBUTING.md` says the frozen
  campaigns keep it. `docs/cli.md` regenerates unchanged. No `rust-version`
  added to the manifests; the prose names the floor.
- Floor, measured with `cargo +<v> check --locked --all-targets` on Windows
  (toolchains removed afterwards): 1.88 fails on the AVX-512 intrinsics
  (`stdarch_x86_avx512`, stable in 1.89); 1.89 passes for root, `core/` and
  `core/py`; `--features gpu` needs 1.90 (`ordered-float` declares
  `rust-version = 1.90`), and 1.90 passes it. Not run: Linux, macOS, aarch64
  at the floor.
- Hashes: the full check on cbcd94c6 built the extension with 1.100.1
  (`core/py/target/.rang-rustc-vV`) and passed the gain-hash gate (archive in
  WSL) and the output-hash gate (win32-amd64, reference 079b840a); nothing
  under `tests/data/` changed. The reference JSON's provenance still names
  rustc 1.93.1, the compiler it was recorded with.
- Full check: `python tools/check_all.py` PASS in 2,059 s (cold worktree and
  target directories); Rust 23 root, 466 core, 473 core gpu tests; pytest
  2,891 passed / 174 skipped / 1 xfailed. Log
  `outputs/check/20261214T142303Z-full.log` in the worktree.
- Not verified locally: the manylinux wheel build and audit on 1.100.1 and
  `sphinx-build -W` (the `wheels` and `docs` workflows run on pull requests
  only); nash's toolchain (needs `rustup toolchain install 1.100.1`).

## For the coordinator

- Branch `clippy-519`, two code commits and one for the notes; merged.
- Branch `rust-pin-519` (the bump): not merged. After the merge every local
  target directory, the WSL quick-leg mirror and the CI caches rebuild once;
  nash needs 1.100.1 installed. The CI results are in the hand-back.
- clippy-519 only: issue #519 asks for the fix and the bump in one change; the bump was left
  out on instruction, so the issue stays open for it (or is split).
- clippy-519 only: no full local check was run; the oracle and archive gates were left to the
  merge check.
