# gemclean-joined-487 (issue #487): the joined minor step in one pass per map

Engineering change (AGENTS.md, Claims): byte-identity and a cut timing.
Branch `gemclean-joined-487` from origin/main `d9c99fe2`. Host glacier, cut
timings. Scripts and records in `glacier/`. The issue comes from
Antigravity's audit (`outputs/agent-mail/from-antigravity.md`, 2026-12-10,
item 3); its claims were checked in the code before anything changed
(section 1).

## 1. The audit's claims, checked (main `d9c99fe2`)

- **Patch subtracted kc times per step: real.** The audit's lines 743-744
  are now `core/src/gemclean/joined.rs:757-767`: per component, for each of
  the kc entries, `subtract_patch` on the entry's map and
  `Working::subtract_patch` on the integrated working map, one thread each.
  The working map's patch region was streamed kc times per step and the tile
  bounds walked kc times. The patch is not 8.4 MB at the default `-patch 64`:
  129² pixels, 133 kB per beam (the audit's figure is a ±512 patch).
- **Dense delta zeroed per entry per resync: real.** `Touched::delta_into`
  (`joined.rs:242`) zeroed all n² values before writing the cycle's touched
  pixels, once per entry per resync (`resync`, `joined.rs:311-314`): 33.5 MB
  per entry at 2048², beside two FFT passes of the same image.
- **kc dense models at the end: partly wrong.** `joined.rs:902-909` built
  one dense model at a time (not kc at once) to sum the integrated model:
  kc allocations and passes of n² each. The sparse sum is valid.

## 2. The change

- `Working::subtract_patches` and `subtract_patch_rows` (`core/src/gemclean.rs`)
  and `subtract_step` (`joined.rs`): one step subtracts every entry's patch
  from the working map in one pass, row by row with the entries in order
  inside each row, the rows split in one band per thread when the patches
  hold 32,768 pixels or more (`PATCH_PAR_MIN`); the entries' own maps go
  over the threads beside it (`rayon::join`). Every array element takes the
  same `sub_scaled` operations (multiply, then subtract, no FMA, at every
  SIMD level) in the same order, so the bits are those of the 2 kc passes.
  The tile bounds are then raised entry by entry in the old order (same
  `upper`, `stale` and work counts); with `-eager-tiles` the old per-entry
  calls are kept, since one rescan per tile would change the work counts.
  Patches of different widths per entry are handled (union of rows).
- `Touched::delta_into` writes only the cycle's touched pixels;
  `Touched::clear` sets them back to `0.0` after each convolution, so the
  buffer (which lives across major cycles, while `Touched` is new each
  cycle) is all zero between resyncs.
- `Models::integrated` sums `a_k m_k` at the touched pixels in entry order
  from `0.0`; elsewhere the dense sum was `+0.0` for finite `a_k` (with a
  non-finite coefficient the dense sum is kept).
- Tests (`joined.rs`): `fused_step_is_the_per_entry_passes_bit_for_bit`
  (old against new kernels: maps, working map, bounds, stale flags, tile
  pixels, work counts and the next argmax, at 1, 2 and 8 threads, scalar,
  AVX2 and AVX-512, lazy and eager tiles, with and without a mask, serial and
  banded, five entries with patches 5 to 30, corner, edge and inner picks),
  `sparse_delta_is_the_dense_delta_across_cycles` (one buffer reused across
  three cycles whose touched pixels are not supersets),
  `sparse_integrated_model_is_the_dense_sum` (signed zeros, exact
  cancellations) and `joined_run_is_the_same_at_1_2_and_8_threads` (four
  entries, ±64 patches at 128², the banded path).

## 3. Measurement

Fixture: stop28's `h5.ms` (simulated, 1,814,400 rows, 8 channels), copied
read-only from `D:\rang\outputs\stop28-20261116\data` to
`~/Build/tmp/20261212-gemclean-joined-487` (nothing written under D:).
`-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 20000 -mgain 0.9
-auto-threshold 3 -data-column DATA -no-update-model-required`, modes
`iquv` (`-channels-out 4 -join-channels -pol IQUV -join-polarizations
-no-reorder`, 16 entries) and `ij8` (`-channels-out 8 -join-channels -pol I
-no-reorder`, 8 entries). Both reach the 20,000-component limit.
Binaries: `cargo build --profile gemclean --bin gemclean` of main
`d9c99fe2` and of the branch at `5168c35e` (`glacier/binaries.sha256`).
origin/main `5ce1c21f`, merged into the branch in `d3659d2d`, changes no file
under `core/`, `src/` or `Cargo.*` since `d9c99fe2`, so both binaries stand
for the merged branch and for that main.

### Probe (shared lock, `-j 4`, one run per arm)

2026-12-12 ~11:40, `heavy_lock.py run --slots 4 --mem 12`, a quick check
starting beside it (`glacier/probe.jsonl`). Every FITS of the branch equals
main's (85 IQUV, 45 joined I); the work counts (pixels subtracted and
rescanned, tile rescans, full scans) are equal.

| Mode | Arm | minor (s) | resync (s) | major (s) | clean total (s) | wall (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| iquv | main | 8.19 | 36.69 | 56.03 | 109.29 | 130.67 |
| iquv | branch | 3.82 | 33.05 | 52.76 | 97.28 | 115.00 |
| ij8 | main | 3.43 | 19.22 | 18.12 | 43.86 | 59.51 |
| ij8 | branch | 2.49 | 18.15 | 18.90 | 42.64 | 58.41 |

The minor loop is a small share of the run: the resyncs (57 in `iquv`, each
kc FFT convolutions) and the major cycles dominate.

### Variants (shared lock, second session, 2026-12-12 ~13:30-14:05)

The probe compares old against new in two configurations at `-j 4`, and the
run-level unit test compares the new code with itself across thread counts.
`glacier/variants.py` therefore runs main's binary against the branch's on a
smaller cut of the same MS (1024², 3 asec, 3,000 components, else as above)
over the other paths, inside `heavy_lock.py run --slots 8 --mem 12`
(`glacier/variants.jsonl`; 2,310 s for the 20 runs, lock wait included).
**Every FITS (85 per IQUV run, 45 per joined I run) and every work count is
identical in all 10 variants.** One run per arm on a shared host: the times
are not timings.

| Variant | minor main (s) | minor branch (s) |
| --- | ---: | ---: |
| `iquv`, `-j 1` (serial path) | 1.63 | 0.93 |
| `iquv`, `-j 8` | 0.86 | 0.49 |
| `ij8`, `-j 1` (serial path) | 0.63 | 0.76 |
| `ij8`, `-j 8` | 0.54 | 0.32 |
| `iquv`, `-patch 256`, `-j 8` (bands inside every map) | 14.11 | 6.41 |
| `ij8`, `-patch 256`, `-j 2` | 9.45 | 7.46 |
| `iquv`, `-auto-mask 5`, `-j 8` | 1.86 | 0.68 |
| `ij8`, `-auto-mask 5`, `-j 8` | 0.77 | 0.42 |
| `iquv`, `-eager-tiles`, `-j 8` (per-entry calls kept on the working map) | 1.73 | 0.75 |
| `ij8`, `-patch 16`, `-j 8` (below `PATCH_PAR_MIN`, serial) | 0.07 | 0.12 |

The two serial rows where the branch is slower (`ij8` at `-j 1`, `-patch 16`)
are single shared runs of under a second; not judged, recorded.

The call site was also read against the old one: `coef[k]` is set for every
entry in every step (no entry is skipped), `values[k]` is the `c` the old
loop passed, `State::buffers` has no writer but `resync`, and
`Models::dense` is built from `pixels` and `values` only.

### Decision rule (written after the probe, before the timed runs)

Timed: `-j 8`, arms main and branch interleaved, 3 runs each per mode, in
one exclusive `heavy_lock.py run` hold after 21:00 (owner's daytime use of
glacier). Adopt if every FITS of every run equals main-1's per mode and, in
at least one mode, the ranges of the minor-loop time (`seconds.minor` in the
report) of the arms do not overlap, the branch's lower; a mode whose ranges
overlap is a null for that mode, recorded. Resync time and wall time are
reported, not judged (the resync change saves one n² memset per entry
beside two FFTs).

### Timed runs (exclusive, `-j 8`, 3 interleaved runs per arm)

2026-12-12 21:00:57 to 21:11:30 (last run's start; script done 21:12:07), one
exclusive `heavy_lock.py run` hold, no lock wait (`glacier/img.jsonl`,
`glacier/runs.log`; `run.py ROOT 3 --threads 8 --sub img`). Every FITS of
every run equals main-1's per mode (85 IQUV, 45 joined I; 12 runs); the work
counts are identical across all runs of a mode. Cut timings on glacier.

| Mode | Arm | minor (s, 3 runs) | resync (s) | major (s) | clean total (s) | wall (s) | peak RSS (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| iquv | main | 5.07, 5.10, 4.63 | 22.46, 22.42, 22.02 | 30.00, 29.10, 28.91 | 62.34, 61.47, 60.32 | 75.94, 75.09, 73.60 | 2,813-2,815 |
| iquv | **branch** | **2.86, 2.67, 2.72** | 21.40, 20.64, 21.75 | 28.86, 28.27, 29.12 | 58.04, 56.29, 58.45 | 71.81, 70.07, 72.01 | 2,814-2,816 |
| ij8 | main | 2.44, 2.38, 2.41 | 12.44, 12.53, 12.67 | 10.57, 10.46, 10.62 | 27.45, 27.39, 27.66 | 37.93, 38.00, 37.61 | 3,442-3,443 |
| ij8 | **branch** | **1.85, 1.85, 1.87** | 11.96, 11.89, 11.61 | 10.96, 10.47, 10.48 | 26.83, 26.18, 25.97 | 37.54, 36.18, 36.54 | 3,442-3,455 |

- Minor loop: `iquv` 4.93 -> 2.75 s (means, -44 %), `ij8` 2.41 -> 1.86 s
  (-23 %); ranges apart in both modes.
- Resync: `iquv` 22.30 -> 21.26 s (-5 %), `ij8` 12.55 -> 11.82 s (-6 %),
  ranges apart (reported, not judged).
- Wall: `iquv` 74.88 -> 71.30 s (-4.8 %), `ij8` 37.85 -> 36.76 s (-2.9 %);
  peak RSS unchanged.

Decision rule met in both modes: adopt.

## 4. Checks

- `cargo test --release --lib gemclean` (shared lock, 4 slots): 120 passed,
  1 ignored, the four new tests included.
- `python tools/check_all.py --quick` on 5168c35e (glacier, under
  `heavy_lock.py run --slots 4 --mem 12`, through PowerShell): **PASS** in
  2,319 s (lock wait excluded, Linux leg 119 s; the probe ran beside it):
  core tests 443 passed, root 23 passed, pytest 2,665 passed / 174 skipped,
  gain-hash gate PASS, output-hash gate PASS (win32-amd64, reference
  `079b840a`), Linux leg clippy and 167 tests pass.
- After the merge of origin/main `5ce1c21f` (`d3659d2d`, conflicts in
  `CHANGELOG.md` and `research/tool-timings.md` only, both sides kept):
  `cargo test --release --locked --lib gemclean` 120 passed, 1 ignored
  (416 s with the build, tests 134 s); `python tools/check_all.py --quick` on
  `5fbaa4c3` through PowerShell inside `heavy_lock.py run --slots 4 --mem 12`:
  **PASS** in 563 s (lock wait excluded, Linux leg 112 s): core tests 443
  passed, root 23, pytest 2,674 passed / 174 skipped / 1 xfailed, gain-hash
  gate PASS, output-hash gate PASS (27.2 s, win32-amd64, reference
  `079b840a`), Linux leg clippy and 167 tests pass.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 5. For the coordinator

- All three audit claims hold in substance (line numbers moved; the patch is
  133 kB at the default patch, not 8.4 MB; finalize built one dense model at
  a time, not kc at once).
- Timed (exclusive, `-j 8`, 3 runs per arm, cut timings): minor loop
  `iquv` 4.93 -> 2.75 s (-44 %), `ij8` 2.41 -> 1.86 s (-23 %), resync -5 to
  -6 %, wall -4.8 % and -2.9 %; every FITS byte-identical (12 timed runs, 4
  probe runs, 20 variant runs). Decision rule met: adopt.
- Next: the resyncs (`iquv` 33-37 s, 57 of them, 16 FFT convolutions each)
  are the larger minor-cycle cost.
