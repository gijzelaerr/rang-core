# Tool timings

Started 2026-10-29 at the user's request. Every pipeline tool run is wall-timed
and logged here, failures included. The log feeds an investigation of upstream
bugs and performance (QuartiCal, dask-ms, python-casacore, Stimela2, CARACAL)
and a later review of pipeline complexity. Each row gives one run. The host is
the WSL2 workstation in [STATE.md](STATE.md) (16 cores, 30 GiB) unless noted.
Rows marked "archived" are copied from earlier reports, not re-measured.

| Date | Tool / stage | Input | Wall | Peak RSS | Notes |
| --- | --- | --- | ---: | ---: | --- |
| 2026-10-29 | pytest 9.1.1, full suite (654 tests) | repo | 986 s | – | dominates every pre-commit check |
| 2026-10-29 | curl, `fetch-luno-support.sh` | 122 S3 objects, 3.22 GB | 325.7 s | – | about 9.9 MB/s from af-south-1; user 14 s, sys 13 s |
| 2026-10-29 | curl, `fetch-luno-solve.sh` subtables + MAIN_1 row columns | 2,608 small S3 objects, 2.3 MB | 432.4 s | – | about 6 objects/s; sequential per-object curl, latency-bound (FEED is 56 groups × many tiny chunks) |
| 2026-10-29 | casacore 3.8.1 + numcodecs, `build_luno_ms.py` | 192 rows × 2048 ch × 4 corr | 2.4 s | 32 MB | pinned container, dry run (DATA = MODEL) |
| 2026-10-29 | QuartiCal 0.2.7 `goquartical`, G complex 2×32, 50 iter | dry MS, 4 stations | 27 s (28.0 s with container) | 32 MB (container wrapper) | single-threaded; converged immediately (DATA = MODEL), so this is mostly start-up cost (Numba JIT) |
| 2026-10-29 | rang native normals + NumPy rank, `survey_luno_solved.py` | 117,556 TRAIN cells, 1024 bins | 0.47 s | 98 MB | host venv |
| 2026-10-29 | curl, `fetch-luno-solve.sh --data` | 17 objects, 2.72 GB | about 461 s | – | about 5.9 MB/s; from file mtimes, because `time` output was lost in the background run |
| 2026-10-29 | casacore, `build_luno_ms.py` (real DATA) | 192 rows × 2048 ch | 4.4 s | 32 MB | |
| 2026-10-29 | QuartiCal 0.2.7, real 1934−638 solve, 50 iter | 4-station MS | 27.5 s (28.7 s with container) | – | 24.6 s graph execution against 23.9 s for the trivial dry run, so JIT dominates and the solve itself costs about 1 s |
| 2026-10-29 | `survey_luno_solved.py` | 117,556 cells | 0.79 s | 97 MB | host |
| 2026-10-29 | pytest full suite, repeated | repo | 175 s | – | against 986 s earlier the same day; load-dependent |
| 2026-10-29 | `run-injections.sh` (QuartiCal 0.2.7 trials) | prepared SKA fixture | 296 s | – | archived; 400 s on the previous Mac host |
| 2026-10-29 | CARACAL native strategies | fixture | 1265 s | – | archived |
| 2026-10-29 | response stage | fixture | 96 s | – | archived |
| 2026-10-29 | concurrent suite | fixture | 445 s | – | archived |
| 2026-10-29 | five-track `run-next.sh` campaign | fixture | 436 s | – | archived |
| 2026-10-29 | feasibility: `docker run` + `python -c pass`, `rang-flagging:local` | – | 0.54 s | 32 MB (client) | container start-up alone; [feasibility study](stack-consolidation-feasibility.md) |
| 2026-10-29 | feasibility: `import quartical.executor` in the container | – | 2.4 s (3.25 s with container) | 322 MB | per-solve import cost |
| 2026-10-29 | feasibility: numcodecs Blosc decode of LUNO DATA tiles 8–23 | 2,717,394,612 B compressed → 3,276,800,000 B decoded → 12,582,912 B kept | 2.3 s (process 2.5 s; user 1.0 s, sys 3.5 s) | 615 MB | 192 of 50,000 rows per tile kept: 260× overdecode |
| 2026-10-29 | feasibility: `build_luno_ms.py` real DATA (repeat) | same slice → 38,257,794 B MS | 4.1 s (user 2.3 s, sys 6.1 s) | 467 MB | `outputs/stack-feasibility-20261029-01/work.ms` |
| 2026-10-29 | feasibility: python-casacore `getcol` of the solver columns | 33,037,824 B | 0.02 s | 86 MB | DATA, MODEL_DATA, FLAG, WEIGHT_SPECTRUM, row columns |
| 2026-10-29 | feasibility: `solve_luno.py`, cold Numba cache (`/tmp` tmpfs) | 4-station MS | 28.3 s subprocess (25.2 s graph); 29.1 s with wrapper | 633 MB | gains hash `57809b86…`, equal to the archived run |
| 2026-10-29 | feasibility: `solve_luno.py`, first run with a bind-mounted cache | same | 27.2 s (24.3 s graph) | 633 MB | populates 3,876,574 B of cache |
| 2026-10-29 | feasibility: `solve_luno.py`, warm cache, two repeats | same | 3.56 s and 3.66 s subprocess (1.02 s graph) | 382 MB | gains hash `769a69b1…`; differ from cold by ≤1.1e-16 absolute, ≤2.0e-14 relative; gain flags identical |
| 2026-10-29 | feasibility: `survey_luno_solved.py`, cold-cache and warm-cache gains | 117,556 cells | 1.78 s and 1.50 s | 98 MB | identical 389/43 classification for both |
| 2026-10-29 | core phase 1: `validate_core_phase1.py`, frozen run `-01` (fixture + LUNO) | 140×4096×4 and 192×2048×4 cubes | 1.31 s (user 1.86 s, sys 0.29 s) | 391 MB | whole script with NumPy oracles; [protocol](core-phase1.md) |
| 2026-10-29 | core phase 1: fused Rust pass, fixture, in-process | 140×4096×4 | 0.058 s | – | replaces the NumPy residual and split-MSE path, 0.194 s in the same process; reported, not an end-to-end speedup |
| 2026-10-29 | core phase 1: fused Rust pass, LUNO, in-process | 192×2048×4 | 0.056 s | – | antenna-diagonal normals; the existing full-normal kernel with its NumPy preparation took 0.168 s |
| 2026-10-29 | core phase 1: `validate_core_phase1.py`, rerun `-02` with criterion 4b | same inputs | 1.08 s (user 1.74 s, sys 0.22 s) | 391 MB | fused pass 0.057 s fixture, 0.046 s LUNO in-process |
| 2026-10-29 | core phase 2: `validate_core_phase2.py`, frozen run `-01` | fixture + LUNO | 5.09 s (user 7.25 s, sys 0.78 s) | 187 MB | whole validator, including QuartiCal-gain comparisons and the in-memory rank survey |
| 2026-10-29 | core phase 2: Rust `complex` solve, LUNO, 50 iterations | 192×2048×4 | 0.77 s | – | in-process; QuartiCal 28.3 s cold / 3.6 s warm on the same MS |
| 2026-10-29 | core phase 2: load arrays + Rust solve + fused pass, LUNO | 33 MB arrays.npz | 0.94 s | 96 MB | `/usr/bin/time` on the cost subprocess |
| 2026-10-29 | core phase 2: Rust `complex` solve, fixture, 50 iterations | 140×4096×4 | 0.49 s | – | archived QuartiCal subprocess 29.4 s |
| 2026-10-29 | `export_ms_arrays.py` in `rang-flagging:local`, LUNO work.ms (repeat, `-02`) | 8 columns | 0.73 s with container | – | 33,035,408 B arrays.npz; SHA256 `8b221f7b…` equal to the first export |
| 2026-10-29 | core phase 3: injection campaign on the Rust core, frozen run `-01` | prepared fixture, 49 solves | 25.9 s (user 25.5 s, sys 1.0 s) | 708 MB | one process, no MS or container; host reproduction 296 s |
| 2026-10-29 | core phase 3: injection campaign on the Rust core, post-hoc run `-02` | same | 24.6 s (user 24.5 s, sys 1.0 s) | 738 MB | |
| 2026-10-29 | core phase 3b: prospective track on the Rust core | five-track prepared inputs, 54 solves | 32.8 s (user 33.2 s, sys 0.4 s) | 548 MB | one process; the reproduced track took 6 min 23 s inside the 435 s campaign |
| 2026-10-29 | core phase 3: actions stage on the Rust core | prepared fixture, 17 solves | 9.2 s (user 10.0 s, sys 0.2 s) | 234 MB | one process; host reproduction about 6 min |
| 2026-10-29 | core phase 3 trend chain test: mirror build, seven core baseline solves | concurrent suite states | 14.5 s | 196 MB | `build_core_trend_mirror.py` |
| 2026-10-29 | frozen `flagging_trend.run` on the core mirror (host venv) | seven baselines × four patterns | 31.3 s | 355 MB | unedited consumer |
| 2026-10-29 | core phase 3c-a: africanus oracle in `rang-flagging:local` | 84 rows × 2048 channels, three sets | 21.9 s with container | 32 MB (client) | catalogue 8.1 s per call |
| 2026-10-29 | core phase 3c-a: Rust component predictor, 5153-component catalogue | 84 × 2048 | 8.3 s | – | single-threaded, bit-identical to africanus |
| 2026-10-29 | core phase 3c-a: validator rerun `-02` | three sets + NumPy oracles | 11.3 s | 1853 MB | NumPy catalogue oracle on three rows dominates memory |
| 2026-10-29 | core phase 3c-b: UVW export of the two signal cases in `rang-flagging:local` | 140 rows each | 0.47 s each with container | – | both arrays.npz SHA256 `6e8e7e6c…` |
| 2026-10-29 | core phase 3c-b: signal track on the Rust core | two seeds, 9 solves | 34.5 s (user 38.1 s, sys 0.6 s) | 817 MB | one process; reproduced track 2 min 39 s inside the campaign |
| 2026-10-29 | core section 6: numcodecs chunk oracle in `rang-flagging:local` | 68 chunks | 10.7 s with container (decode 1.48 s) | – | c-blosc 1.21.6 |
| 2026-10-29 | core section 6 prototype, run `-01` (zarr → solve → survey) | LUNO slice | 9.26 s process; pass 3.70 s, 2.86 s excluding decode | 299 MB | criterion 8 failed |
| 2026-10-29 | core section 6 prototype, run `-02` | LUNO slice | 5.18 s process; pass 2.96 s, 1.67 s excluding decode | 140 MB | all eleven criteria pass |
| 2026-10-29 | core section 6 checker, runs `-01` and `-02` | reruns the pass with oracles | 23.0 s | – | untimed rerun plus 68 full chunk decodes |
| 2026-10-29 | core task G: curl probe: HEAD, 16-byte ranged GET, two-range GET | `FLAG/0.8.0` | 0.32 s, 0.21 s, (not timed) | – | see precondition |
| 2026-10-29 | core task G: `python3 -m venv` | worktree | 0.04 s, failed | – | no `ensurepip` on this Ubuntu; recreated with `uv venv` |
| 2026-10-29 | core task G: `uv venv` + `uv pip install -e .[pointing,beam,test] ruff` | public PyPI | 23.3 s | – |  |
| 2026-10-29 | core task G: `cargo +1.93 build --release` (core, 4 jobs) | `core/` | 2.4 s | – | warm cache |
| 2026-10-29 | core task G: run planning from archived tiles (Python, no network) | 64 tiles | about 3 s | – | 2048 runs, 751,619,313 B |
| 2026-10-29 | core task G: pytest, `test_core_fetch.py` + `test_core_zarr.py` | local HTTP server | 1.1–8.4 s | – | the 8.4 s run included retry backoff on a wrong test store |
| 2026-10-29 | core task G: `fetch_luno_slice.py`, 8 workers, run `-01` | 2,124 requests, 751,848,436 B | 74.5 s fetch; 75.3 s process (user 4.3 s, sys 2.9 s) | – | 817 MB peak RSS (see above) |
| 2026-10-29 | core task G: `check_core_fetch.py` | run `-01` against 4.87 GB of archived tiles | 3.0 s | – | streams only the needed spans |
| 2026-10-29 | core task G: `bash tools/check-all.sh` (4 cargo jobs) | repo, 671 tests | 1531 s (pytest 1517 s) | – | PASS; host load average 58–72 on 16 cores from the eight wave 1 sessions |
| 2026-10-29 | core task H: `uv venv` + `uv pip install -e '.[pointing,beam,test]' ruff` (public PyPI) | – | 26.0 s | 69 MB | `python3 -m venv` fails on WSL (no `ensurepip`); uv chose its managed Python 3.13 |
| 2026-10-29 | core task H: `uv pip install stimela==2.1.4` | – | 3.8 s | – | pulls omegaconf 2.4.0; no QuartiCal |
| 2026-10-29 | core task H: `cargo +1.93 build --release` core crate, `CARGO_BUILD_JOBS=4` | – | 1.8 s | 193 MB | shared cargo cache warm |
| 2026-10-29 | core task H: `cargo +1.93 build --release` root crate | – | 2.0 s | 194 MB |  |
| 2026-10-29 | core task H: five phase 3 comparators, host versus archive (precondition) | – | 0.02–0.03 s each | 17 MB | `outputs/core-h-20261029-01-precondition` |
| 2026-10-29 | core task H: ten phase 3 comparators, phase 3 core runs versus archive and host | – | 0.01–0.02 s each | 17 MB | same directory, `core3-*` |
| 2026-10-29 | core task H: `pytest tests/test_core_cli.py` (8 tests), three times while writing | – | 0.2 s | – |  |
| 2026-10-29 | core task H: Stimela `core-actions` | – | 9.3 s | 254 MB | first recipe run, passed first time |
| 2026-10-29 | core task H: Stimela `core-injections` | – | 27.4 s | 752 MB |  |
| 2026-10-29 | core task H: Stimela `core-trend` | – | 79.9 s | 355 MB | concurrent with the CLI batch |
| 2026-10-29 | core task H: Stimela `core-prospective`, failed YAML load, then rerun | – | 0.8 s; 51.9 s | 73 MB; 568 MB |  |
| 2026-10-29 | core task H: Stimela `core-signal`, failed YAML load, then rerun | – | 1.0 s; 56.7 s | 73 MB; 840 MB |  |
| 2026-10-29 | core task H: CLI actions, injections, trend-mirror, trend, prospective, signal | – | 8.4, 26.6, 18.5, 60.4, 50.8, 57.8 s | 245, 728, 215, 356, 564, 837 MB | concurrent with the Stimela batch |
| 2026-10-29 | core task H: 23 comparator runs through `core_cli compare` (archive, host, phase 3 oracles) | – | 0.1–0.3 s each | – | receipts beside the results |
| 2026-10-29 | core task H: `bash tools/check-all.sh` (cargo, clippy, fmt, ruff, 676 pytest tests) | – | 3042 s (pytest 3027 s) | 1999 MB | once, before the final commit; PASS, concurrent with sibling sessions |
| 2026-10-29 | core task A: `compare_imaging_reproduction.py`, archive vs WSL reproduction | two result JSONs | 0.12 s | 44 MB | 0 failures; precondition |
| 2026-10-29 | core task A: venv creation (`uv venv --seed` + README pip line) | public PyPI | 51 s | – | `python3 -m venv` fails on this host: no `ensurepip` for 3.14 |
| 2026-10-29 | core task A: `run_imaging_sensitivity.py` smoke, 2 jobs × 2 variants, in `rang-flagging-next-imaging:local` | archive checkpoints | 5.7 s with container | – | pixel digests equal the archive |
| 2026-10-29 | core task A: `run_imaging_sensitivity.py` frozen run `-01`, 19 variants × 15 jobs | archive checkpoints, two 58 MB MS copies | 552 s with container (20 s per variant at defaults; 12 s for 1 w-layer, 71 s for 256) | – (client 33 MB) | 285 inversions, 730 MB of FITS and receipts |
| 2026-10-29 | core task A: `cargo +1.93 build --offline --release` root and core, `CARGO_BUILD_JOBS=4` | fresh worktree | 4.4 s | – |  |
| 2026-10-29 | core task A: `pytest tests/test_imaging_sensitivity.py` | 11 tests | 0.06 s | – |  |
| 2026-10-29 | core task A: `bash tools/check-all.sh`, `CARGO_BUILD_JOBS=4` | whole tree | 53 min 13 s (pytest 679 passed in 3180 s) | – | overall PASS; run once, with seven sibling sessions sharing the 16 cores |
| 2026-10-30 | core task B: task B oracle: 21 WSClean 3.6-1 inversions with `-store-imaging-weights` in `rang-flagging-next-imaging:local` | 15 jobs + 2 repeats + 2 uniform + 2 natural, 84 × 2048 × 4 | 33.4 s in-container (34.2 s with `docker run`) | – | 1.3–1.8 s per WSClean call, 0.11–0.16 s per MS copy and checkpoint write, 0.04–0.24 s per export; first attempt failed at once because the flag followed the MS argument |
| 2026-10-30 | core task B: task B comparator, `--oracle-only` | 21 oracle runs | about 1 s | – | precondition, all identical |
| 2026-10-30 | core task B: task B comparator, full (19 core jobs + oracles) | same | 3.4 s process including a 2.0 s core rebuild | – |  |
| 2026-10-30 | core task B: core Stokes I formation, in-process | 140 × 2048 × 4 | 1.5–2.3 ms (5.9 ms once) | – | first call 2.0 s includes the ctypes library load |
| 2026-10-30 | core task B: core imaging weights (grid, Briggs finish, rank filter, lookup), in-process | 84 rows × 2048 channels on 616 × 308 | 4.7–9.2 ms | – | WSClean's "Precalculating weights" is not separately timed in its log |
| 2026-10-30 | core task B: `cargo test` (core, weights filter) and `pytest tests/test_core_weights.py` | 7 + 6 tests | 0.9 s and 2.0 s | – |  |
| 2026-10-30 | core task B: `bash tools/check-all.sh` | repo (674 pytest tests, 25 core and 19 root Rust tests) | 3046 s (pytest 3028 s) | – | overall PASS, once before the final commit; pytest slow because eight sibling sessions shared the 16 cores |
| 2026-10-29 | core task C: `uv pip install` of the venv extras | – | 19.4 s | – |  |
| 2026-10-29 | core task C: `cargo +1.93 build --release` of `core/` before the port | – | 1.3 s | – |  |
| 2026-10-29 | core task C: Oracle: fifteen WSClean runs in the container | – | 23.6 s | – |  |
| 2026-10-29 | core task C: WSClean diagnostic variants (three runs, one job) | – | about 6 s | – |  |
| 2026-10-29 | core task C: Core run `-02`, fifteen jobs (gridding only) | – | 62.0 s | – |  |
| 2026-10-29 | core task C: Core run `-03`, fifteen jobs (wall) | – | 659.6 s | – |  |
| 2026-10-29 | core task C: Core run `-04`, fifteen jobs (wall) | – | 420.6 s | – |  |
| 2026-10-29 | core task C: Core run `-05`, fifteen jobs (wall) | – | 467.8 s | – |  |
| 2026-10-29 | core task C: `compare_core_gridder.py`, 30 images | – | 2.4 s | – |  |
| 2026-10-29 | core task C: `cargo test` of the gridder (5 tests) | – | under 0.1 after a 3 s build s | – |  |
| 2026-10-29 | core task C: `pytest tests/test_core_grid.py` (4 tests) | – | 3.4–9.3 s | – |  |
| 2026-10-29 | core task C: `bash tools/check-all.sh` | – | 1978 (pytest 1943, 672 tests, PASS) s | – |  |
| 2026-10-29 | core task D: PyPI JSON for tricolour 0.2.1 and crystalball 0.4.3 | 2 requests | 1.0 s | – |  |
| 2026-10-29 | core task D: curl sdist + wheel of tricolour 0.2.1, extract | 2 files | 1.7 s | – | hashes equal PyPI |
| 2026-10-29 | core task D: `uv venv` + `uv pip install -e .[pointing,beam,test] ruff` | worktree | 2 s | – | cached wheels; `python3 -m venv` fails on this host (no `ensurepip` for Python 3.14), so `uv venv` was used with the same public index |
| 2026-10-29 | core task D: `cargo +1.93 build --release` core and root | worktree | 2 s + 1 s | – |  |
| 2026-10-29 | core task D: `docker run` + python-casacore facts script in `rang-flagging-parallel:local` | 4 diagnostic MSs | 2.0 s | – |  |
| 2026-10-29 | core task D: `compare_core_flags.py archive-host` | 2 JSON + 8 npz | 0.22 s | – | pass |
| 2026-10-29 | core task D: oracle step, `oracle_tricolour.py` in the container | 4 controls | 123.9 s (121.2 s in Python) | – | control 0: 116.5 s, of which Numba compilation of `sum_threshold_flagger` 74.9 s at step 2 and 39.2 s again at step 8 (the narrow step passes `spike_width_time: 2`, an int, so Numba specialises a second time); controls 1–3 warm: 2.2 s, 1.2 s, 1.3 s |
| 2026-10-29 | core task D: port run `-01` (`run_core_flags.py`) | 4 controls | 40.8 s | – | failed criteria 1–3 |
| 2026-10-29 | core task D: port run `-02` | 4 controls | 60.9 s (19.0, 17.4, 11.3, 10.5 s) | – | pass; load 68 |
| 2026-10-29 | core task D: port run `-03` after speedups | 4 controls | 50.7 s (12.7, 15.5, 10.8, 9.0 s) | – | pass; load 59–65 |
| 2026-10-29 | core task D: `compare_core_flags.py run` | 3 runs | 1.9 s each | – |  |
| 2026-10-29 | core task D: port, control 0 first-pass strategy, CPU | 140 rows × 4096 ch | 4.16 s CPU (18.4 s wall) | – | step 2 `sum_threshold` 2.40 s CPU, `uvcontsub` steps 0.13 s and 0.17 s CPU |
| 2026-10-29 | core task D: Tricolour 0.2.1 warm kernels, same inputs, in the container | same | step 2: 1.19 s CPU; `uvcontsub` step 3: 0.11 s CPU | – | first call of step 2: 73.9 s CPU (JIT) |
| 2026-10-29 | core task D: `tools/check-all.sh` (pytest 677 tests) | repo | 2119 s (pytest 2092 s) | – | PASS; load 60–74, against 175–986 s for the suite on a quiet host |
| 2026-10-29 | core task E: `uv venv` + `uv pip install -e '.[pointing,beam,test]' ruff` (README's `python -m venv` fails: no `ensurepip` on this Python 3.14) | worktree | 0.5 s | – | cached wheels |
| 2026-10-29 | core task E: `cargo +1.93 build --release` core crate, `CARGO_BUILD_JOBS=4` | `core/` | 2.6 s | – | before any task E code |
| 2026-10-29 | core task E: `git clone --depth 1 --branch v3.8.1 casacore` | 43 MB | 4.5 s | – | format reference |
| 2026-10-29 | core task E: python-casacore `getdminfo` inventory in `rang-flagging:local` | 2 MSs, 6 tables each | 0.73 s | – | container included |
| 2026-10-29 | core task E: `oracle_ms_columns.py` in `rang-flagging:local`, run `-01` | 3 MSs, 15 tables, 103 columns | 1.16 s | – | container included; `getcol` of the 140 × 4096 × 4 DATA 27 ms, of LUNO DATA 8 ms |
| 2026-10-29 | core task E: same, run `-02` | same | 1.22 s | – | byte-identical dumps |
| 2026-10-29 | core task E: `check_ms_reader.py --self-check` | the two dumps | 0.61 s | – | precondition passes |
| 2026-10-29 | core task E: `cargo +1.93 test` of `ms::` unit tests and the fixture smoke test | `core/` | 4.8 s build + 0.3 s | – |  |
| 2026-10-29 | core task E: `pytest tests/test_core_ms.py` (4 tests, includes a core rebuild) | fixture, LUNO | 10 s | – |  |
| 2026-10-29 | core task E: `check_ms_reader.py` run `-02` | 173 columns, 414 reads | 3.2 s | – | peak RSS 165 MB |
| 2026-10-29 | core task E: `check_ms_reader.py` run `-03` | same | 2.8 s | – | peak RSS 161 MB |
| 2026-10-29 | core task E: `bash tools/check-all.sh` (with the two `lib.rs` lines present) | repo | 51.6 min | – | PASS; pytest 672 passed in 3,070 s while seven sibling sessions shared the 16 cores (175–986 s earlier on a quiet host) |
| 2026-10-29 | core task F: `uv venv` + `uv pip install -e .[pointing,beam,test] ruff numcodecs` (public PyPI) | – | 20.7 s | – | numpy 2.5.4 (archive 2.5.3), numcodecs 0.17.1 |
| 2026-10-29 | core task F: `cargo +1.93 build --release` of `core/` (warm cache) | – | 1.9 s | – | `CARGO_BUILD_JOBS=4` |
| 2026-10-29 | core task F: venv recreated on `/usr/bin/python3.14` (`uv venv -p`, same packages) | – | 1.4 s | – | uv cache warm; first venv had picked uv's 3.13 |
| 2026-10-29 | core task F: `examples/bench_core_f.py baseline outputs/core-f-20261029-01` | – | 48.0 s | – | solve 7.3 s, blosc 34.7 s, survey 5.9 s; load 0.8–0.9 |
| 2026-10-29 | core task F: perf record of solve (5 solves), blosc (16 tiles × 2), survey (3 passes) | – | 3.6 s, 5.5 s, 3.3 s | – | debug-symbol builds in `~/Build/tmp/20261029-rang-core-f` |
| 2026-10-29 | core task F: `cargo +1.93 build --release` of `core/` after each kernel change | – | 0.9–1.4 s | – |  |
| 2026-10-29 | core task F: `bench_core_f.py check … --target solve`, runs `-02`, `-03` | – | 6.6 s, about 12 s | – | load 15 and 20–23; all solver checks pass |
| 2026-10-29 | core task F: `bench_core_f.py check … --target blosc`, runs `-04`, `-05` | – | 93.7 s, about 120 s | – | load 45 and 57; all blosc checks pass |
| 2026-10-29 | core task F: paired `perf stat` old/new, 2 rounds × (5 solves + 48 tile decodes) | – | about 190 s | – | load 52–60; counts in the table above |
| 2026-10-29 | core task F: LAPACK `eigh` timing for the survey note | – | 10 s | – | 5 repeats, `OPENBLAS_NUM_THREADS=1` |
| 2026-10-29 | core task F: `bench_core_f.py check outputs/core-f-20261029-06 …` (all targets, final library) | – | 183 s | – | load about 55; all eight equality checks pass; timings not usable |
| 2026-10-29 | core task F: `bash tools/check-all.sh` (once, before the final commit) | – | 51 min 32 s (user 158 min) | – | PASS: root 19 tests, core 20 tests, clippy, fmt, ruff, 668 pytest; load 55–75 (siblings' suites running) |
| 2026-10-29 | core task F: `bench_core_f.py check outputs/core-f-20261029-07 …` (all targets, final library, quiet load 1.4–1.8) | – | 34.5 s | – | all checks pass; the wall table above; results-only commit followed, no code change |
| 2026-10-29 | core task I: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff` (public PyPI) | – | 1.6 s | – | uv cache warm from wave 1 |
| 2026-10-29 | core task I: `cargo +1.93 build --release` core and root crates, `CARGO_BUILD_JOBS=8` | – | 3.8 s | – |  |
| 2026-10-29 | core task I: `uv pip install stimela==2.1.4` | – | 2.9 s | – | for criterion 9 |
| 2026-10-29 | core task I: input probe: core MS reads of both backups, task C export check, one job's Briggs weights | – | 2.8 s (2.5 s first library load) | – | scratch, not committed |
| 2026-10-29 | core task I: `compare_core_imaging.py` archive vs host reproduction with 30 task C rerun images (precondition) | – | 0.59 s, then 0.27 s | 68 MB | first run found the unit-flux gap |
| 2026-10-29 | core task I: `pytest tests/test_core_imaging.py` (8 tests), four times while writing; `tests/test_core_cli.py` (8) once | – | 0.1–0.5 s | – |  |
| 2026-10-29 | core task I: one-job smoke (`omitted-total`) through `image_job`, scratch script | – | 4.3 s | 119 MB | labelled smoke; FITS deleted |
| 2026-10-29 | core task I: **frozen run `-01`**, `examples/run_core_imaging.py` (15 jobs, both comparisons) | – | 61.9 s | 213 MB | gridding 3.96–4.09 s per job (60.6 s), Stokes I + weights 6 ms per job, FITS 10 ms, MS reads 0.04 s each; comparators 0.3 s and 0.1 s |
| 2026-10-29 | core task I: Stimela `core-imaging`, Python 3.14 venv (failed load of the native backend) | – | 1.2 s | 93 MB | `outputs/core-i-20261029-02-stimela`, logs only |
| 2026-10-29 | core task I: direct CLI run `-03` + two `compare` subcommands | – | 60.5 s + 0.27 s + 0.08 s | 222 MB | criterion 9 |
| 2026-10-29 | core task I: `uv venv -p 3.13 .venv313` + extras + `stimela==2.1.4` | – | 1.9 s | – | environment step for criterion 9; not committed, deleted after the run |
| 2026-10-29 | core task I: Stimela `core-imaging` run `-04`, Python 3.13 venv, + host comparison | – | 62.7 s + 0.07 s | 221 MB | `image` cab 60.7 s; Stimela overhead 1.5 s |
| 2026-10-29 | core task I: `examples/archive_core_imaging.py` (three runs) | – | 0.09 s | – |  |
| 2026-10-29 | core task I: `bash tools/check-all.sh`, `CARGO_BUILD_JOBS=8` | – | 216 s (pytest 721 passed in 208 s) | 1.76 GB | once before the final commit; overall PASS, machine otherwise idle |
| 2026-10-29 | core task J: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 3.9 s | – | uv cache warm; numpy 2.5.4, maturin 1.16.0 |
| 2026-10-29 | core task J: `cargo +1.93 build --release` core and root crates, `CARGO_BUILD_JOBS=8` | – | 2.6 s + 1.0 s | – | before any task J code |
| 2026-10-29 | core task J: `cargo +1.93 fetch` of the `core/py` skeleton (pyo3 0.30.1, numpy 0.30.0 and 22 dependencies) | – | 3.3 s | – | the only network use of the crate build |
| 2026-10-29 | core task J: precondition suite on ctypes, `tools/core-j-suite.sh outputs/core-j-20261029-00-ctypes` (the table above) | – | about 150 s | 637 MB (checker) | load 0.7–2.9; section 6 cold-cache cost failure, warm repeat 4.5 s + 18.2 s; task I repeat 52.7 s |
| 2026-10-29 | core task J: first `cargo +1.93 build --offline --release` of `core/py` (cold, after the freeze) | – | 7.5 s | – | compiled first time; clippy and fmt clean after one type alias |
| 2026-10-29 | core task J: `uv pip install -e '.[pointing,beam,test,imaging]'` through the maturin backend (public PyPI, crates.io) | – | 4.3 s | – | warm cargo target; writes `python/rangtoy/_core.abi3.so` and `rangtoy.pth` |
| 2026-10-29 | core task J: `pytest` of the eight core test modules (38 tests) under `RANG_CORE_BACKEND=extension` and `=ctypes` | – | 1.6 s, 1.4 s | – | all pass on both |
| 2026-10-29 | core task J: `pytest tests/test_core_backends.py` (11 tests), several times while writing | – | 0.35 s | – | one abort found on the way: `rang_core_grid_kernel(7, 2)` panics with no `catch_unwind` (either backend); the test now uses WSClean's settings |
| 2026-10-29 | core task J: `maturin develop --release --offline` warm | – | 0.46 s | – | the `ext-build` step of check-all |
| 2026-10-29 | core task J: extension suite, `RANG_CORE_BACKEND=extension tools/core-j-suite.sh outputs/core-j-20261029-02-extension` (the table above) | – | about 145 s | 437 MB (checker) | load about 1; section 6 cold-cache cost failure as in the precondition; warm repeat 4.5 s + 11.7 s |
| 2026-10-29 | core task J: `examples/compare_core_backends.py` ctypes versus extension (three comparisons) | – | 0.5 s each | – | 94 + 34 + 3 files, zero differences |
| 2026-10-29 | core task J: `bench_boundary.py` under each backend, two repeats | – | 0.14–0.17 s per process | 40 MB | the cost table above |
| 2026-10-29 | core task J: `maturin develop --release --offline` cold (`core/py/target` removed) and `maturin build --release` wheel | – | 7.45 s, 0.14 s | – | wheel 800 KB |
| 2026-10-29 | core task J: `bash tools/check-all.sh`, `CARGO_BUILD_JOBS=8`, first run | – | 245 s (user 3,085 s) | 1.78 GB | every step PASS and `overall: PASS`, but pytest `1 failed, 731 passed in 234 s` (the `core_cli` environment test, masked by the pipeline; see the post-hoc note) |
| 2026-10-29 | core task J: `pytest tests/test_core.py tests/test_core_cli.py tests/test_core_backends.py` after the fix | – | 0.5 s | – | 27 passed, `_core` imported first |
| 2026-10-29 | core task J: `bash tools/check-all.sh`, second run on the final code | – | 80 s (user 574 s) | 1.71 GB | overall PASS: root 19 and core 47 Rust tests, clippy, fmt, `ext-build` 0.5 s, `ext-clippy`, `ext-fmt`, ruff, 732 pytest passed in 73 s; host idle |
| 2026-10-30 | core task K: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI, maturin backend builds `rangtoy._core`) | – | 9.0 s | – | uv cache warm |
| 2026-10-30 | core task K: `cargo +1.93 build --release` core and root, `CARGO_BUILD_JOBS=8` | – | 3.3 s | – |  |
| 2026-10-30 | core task K: `pytest tests/test_core_campaign.py` (7 tests), three times while writing | – | 0.1–1.5 s | – | the first run failed on `cargo` missing from `PATH` (the root crate's TV kernel builds on demand); passes with `~/.cargo/bin` on `PATH` as check-all sets it |
| 2026-10-30 | core task K: labelled smoke of the chain on the archived local objects, no network (`outputs/core-k-20261030-00-smoke`, scratch script) | – | 13.2 s | 391 MB | found the UVW chunk key (`0.0`, not `0`) and a `protected_flags` broadcast shape; both fixed before the freeze of the code commit `50cb137`; one Tricolour arm, one TV loop, two images |
| 2026-10-30 | core task K: **precondition**, `examples/precondition_luno_campaign.py` (`outputs/core-k-20261030-00-precondition`) | – | 3.6 s | 147 MB | all eight checks pass |
| 2026-10-30 | core task K: **frozen run `-01`**, `examples/run_luno_campaign.py` under `/usr/bin/time -v` (`outputs/core-k-20261030-01`), started 04:09:05 UTC, load 0.7 | – | 110.4 s (107.5 s inside Python) | 461 MB | fetch 75.7 s of it; stage times below |
| 2026-10-30 | core task K: `examples/check_luno_campaign.py`, first call | – | 0.6 s | 54 MB | **failed in the checker, not the run**: the checker looked for `MAIN/MAIN_1/UVW/.zarray` in the support slice; post-hoc fix of the archive-path lookup (checker only; the run's bytes and results are untouched) |
| 2026-10-30 | core task K: `examples/check_luno_campaign.py`, after the fix (`outputs/core-k-check-20261030-01`) | – | 1.3 s | 121 MB | criteria 1–7 pass |
| 2026-10-30 | core task K: `examples/archive_luno_campaign.py` | – | 0.1 s | – | 43 KB archive |
| 2026-10-30 | core task K: `bash tools/check-all.sh`, once before the final commit (`outputs/core-k-20261030-01.check-all.log`) | – | 96.6 s (pytest 739 passed in 74.3 s) | 1.68 GB | overall PASS; machine otherwise idle |
| 2026-10-30 | core task K stage: fetch (2,124 ranged/whole requests + 17 extra objects) | run `outputs/core-k-20261030-01` | 75.7 s (74.2 s for the slice, 1.5 s for the extras) | 75 MB | task G 74.5 s, 751.8 MB; whole tiles 679 s |
| 2026-10-30 | core task K stage: decode (2048 blocks, 751.6 MB, Rust) | run `outputs/core-k-20261030-01` | 0.36 s | 110 MB | task G 0.74 s |
| 2026-10-30 | core task K stage: section 6 reference pass | run `outputs/core-k-20261030-01` | 1.23 s | 172 MB | section 6 1.67 s |
| 2026-10-30 | core task K stage: split (seed 7) | run `outputs/core-k-20261030-01` | 0.04 s | 172 MB |  |
| 2026-10-30 | core task K stage: solve `original` | run `outputs/core-k-20261030-01` | 0.32 s | 172 MB | QuartiCal 27.5 s cold / about 3 s warm; section 6 0.62 s |
| 2026-10-30 | core task K stage: Tricolour first-pass port (12 steps) | run `outputs/core-k-20261030-01` | 1.55 s | 172 MB | task D 4.16 s CPU on 140 × 4096; Tricolour 1.19 s warm + 74 s JIT |
| 2026-10-30 | core task K stage: Tricolour mild port (10 steps) | run `outputs/core-k-20261030-01` | 0.89 s | 182 MB |  |
| 2026-10-30 | core task K stage: TV loop (scores, TV, 6 distinct candidate solves) | run `outputs/core-k-20261030-01` | 1.68 s | 293 MB |  |
| 2026-10-30 | core task K stage: TV loop on the first-pass arm | run `outputs/core-k-20261030-01` | 1.67 s | 323 MB |  |
| 2026-10-30 | core task K stage: each inversion (six arms) | run `outputs/core-k-20261030-01` | 3.87–3.96 s | 461 MB | task I 3.96–4.09 s; WSClean 1.4–1.7 s |
| 2026-10-30 | big plan U1: uv venvs for quartical 0.2.7, tricolour 0.2.1, dask-ms 0.2.32 (Python 3.13/3.12) | 3 venvs | 155.8 s | – |  |
| 2026-10-30 | big plan U1: `goquartical` 0.2.7, cold cache | scan 9, G complex 2×32, 50 iterations | 29.3 s | – | execute graph 25.49 s |
| 2026-10-30 | big plan U1: `goquartical` 0.2.7, warm cache | same | 4.0 s | – | graph 1.65 s; cache 4.3 MB |
| 2026-10-30 | big plan U1: Tricolour 0.2.1 `sum_threshold_flagger`, cold cache | 1×1×64×256 window | 79.7 s | – | compiles 50.8 s (float) + 28.2 s (int) |
| 2026-10-30 | big plan U1: same, warm cache | same | 0.71 s | – |  |
| 2026-10-30 | big plan U1: Tricolour `uvcontsub_flagger` scaling | 32–256 baselines × 20 × 1024 | 1.36 s | – | quadratic in baselines per window |
| 2026-10-30 | big plan U1: dask `ProgressBar(dt=300)`, non-TTY | 1 s task | 300.0 s | – | Tricolour #110 |
| 2026-10-30 | big plan U1: QuartiCal element-kernel JHJ check | synthetic | 3.3 s and 1.4 s | – | two script versions; QuartiCal #452 |
| 2026-10-30 | big plan U1: `dask-ms convert` to zarr | scan 9 | 2.2 s | – |  |
| 2026-10-30 | big plan U1: `uv venv` + editable install (Python 3.14) | worktree | 9 s | – |  |
| 2026-10-30 | big plan U1: `tools/check-all.sh` | repo, 739 tests | 578 s | – | PASS; pytest 554 s under concurrent load |
| 2026-10-30 | big plan U1: `tools/check-all.sh` | repo, 739 tests | 1105 s | – | PASS; pytest 1090 s, four agents sharing the cores |
| 2026-10-30 | big plan S1: `cargo +1.93 build --release --offline` root and `core/`, `maturin develop --release --offline` | worktree (existing `.venv`, Python 3.14) | 0.06 s, 0.01 s, 0.45 s | 37 MB | already up to date |
| 2026-10-30 | big plan S1: `uv pip install numcodecs` and later `coverage` (public PyPI) | `.venv` | not timed | – | numcodecs 0.17.1 for `bench_core_f.py`; coverage 7.17.0 |
| 2026-10-30 | big plan S1: `inventory.py` | checkout at `df42ea0` | under 1 s | – | `inventory.json` |
| 2026-10-30 | big plan S1: labelled smoke of the offline K replay (`outputs/simplification-review-20261030-00-smoke`) | archived K fetch | 19.65 s | 430 MB | included 3.2 s of recompilation by the `stable` toolchain; gains and images hash-equal |
| 2026-10-30 | big plan S1: timed suite `suite.sh` (`-01`), 29 steps | archived inputs of every chain | 377 s in all | 827 MB (task F bench) | load 0.4–4.6; every step exit 0; per-step table in section 2.2 |
| 2026-10-30 | big plan S1: py-spy and perf `pyspy.sh` (`-02`), 10 chains + SVG + 2 perf runs | as the suite | about 6 min | 838 MB | py-spy walls 1.9–73 s (profiler overhead included; not used as walls) |
| 2026-10-30 | big plan S1: probes `probes.sh` (`-03`): OpenBLAS A/B (10 runs), subsets (6), variant builds (3) and checks (7) | archived K fetch, F baseline | 272.5 s of runs + 18.0 s of builds (4.2, 6.9, 6.9 s) | 845 MB | load 13–20; walls noisy, hashes and counts not |
| 2026-10-30 | big plan S1: line-level perf attempt `perfline.sh` (`-04`) | K replay, debug-line build | about 25 s | – | addresses did not resolve to lines reliably; not used |
| 2026-10-30 | big plan S1: `convergence.py` (`-05`, then `-07` with gauge-invariant metrics) | archived K fetch | 11.3 s, 12.4 s | 182 MB | 22 solves each, 1–200 iterations |
| 2026-10-30 | big plan S1: `subset_iters.py` | archived K fetch | not timed (about 10 s) | – | `subset-iterations.jsonl` |
| 2026-10-30 | big plan S1: `perf stat` of the K replay, three builds × 2 | archived K fetch | about 100 s | 413 MB | load 16–19 |
| 2026-10-30 | big plan S1: `pytest -q --durations=0` (once) | 739 tests | 1,060 s | 1.82 GB | 7.7 threads busy; load 16–33 (siblings' check-all running); 739 passed |
| 2026-10-30 | big plan S1: coverage `coverage.sh` (`-06`), 12 chains under `coverage run` (sysmon) | as the suite | 4.4–59.7 s per chain, about 4.5 min | 838 MB | load 18–29 |
| 2026-10-30 | big plan S1: validators and comparators left out of the suite (`-08`): phase 1, phase 3c-a, task G fetch checker, backends comparator against task J, OpenBLAS A/B on the actions comparator (3 + 3) | archived inputs | 5.2 s, 29.0 s, 6.9 s, 1.5 s, 0.12–0.24 s each | 1.9 GB (3c-a) | load 27–30; outcomes in section 1.4 |
| 2026-10-30 | big plan S1: `bash tools/check-all.sh` (once, on commit `7090451`, the review and profiles) | branch | 1,139 s (pytest 739 passed in 1,118 s) | 1.71 GB | overall PASS (root 19 and core 47 Rust tests, clippy, fmt, ext build, ruff, diff-check, 739 pytest); load 18–31 (sibling sessions); log `outputs/simplification-review-20261030-09-check-all.log`; the follow-up commit that adds these rows and the fixups is document-only |
| 2026-10-30 | big plan W1: `docker pull quay.io/pypa/manylinux_2_28_x86_64` | – | 115.8 s | – | 1.75 GB image |
| 2026-10-30 | big plan W1: `uv python install 3.10 3.11 3.12 3.13 3.14` | – | 46.1 s | – | 3.13 already present |
| 2026-10-30 | big plan W1: `tools/wheel/build.sh` x86_64, cold (rustup download 23.5 s, wheel 10.8 s) | – | 43.4 s | 32 MB (host side) | `-01` |
| 2026-10-30 | big plan W1: `tools/wheel/build.sh` x86_64, warm caches (wheel 7.5–10.5 s, sdist 0.2 s, repair 0.7–1.1 s, C ABI 1.4–2.3 s, root lib 0.9 s, wheel from sdist 7.5–11.4 s) | – | 23.0–34.6 s | – | `-02`, `-03`, `-06`; load up to 17 |
| 2026-10-30 | big plan W1: `tools/wheel/build.sh` aarch64 by zig, failed (zig not found) and succeeded | – | 26.4 s, 23.2 s | – | `-08-aarch64` |
| 2026-10-30 | big plan W1: `tools/wheel/test.sh` 5 versions, archive suite on 3.10 and 3.14 | – | 138 s, 273 s, 475 s | 262 MB | `-04`, `-05`, `-07` (iterations) |
| 2026-10-30 | big plan W1: `SUITE_ALL=1 tools/wheel/test.sh` 5 versions, full archive suite on each | – | 1,585 s | 442 MB (section 6 checker) | `-09`; load 15–22; task C 79–185 s and task I 56–178 s per version against 52–54 s in task J on an idle host |
| 2026-10-30 | big plan W1: `tools/wheel/build.sh` x86_64 and aarch64 with the committed scripts and explicit `RUSTFLAGS` | – | 35.2 s, about 25 s | – | `-11`, `-11-aarch64`; same `.so` hashes as before |
| 2026-10-30 | big plan W1: `tools/wheel/test.sh` 5 versions, suite on 3.10 and 3.14, with the classifier | – | 435.4 s | 439 MB (section 6 checker) | `-12`; load 5–16; overall FAIL on section 6 cost only |
| 2026-10-30 | big plan W1: `uv venv` + editable install `.[pointing,beam,test,imaging] ruff maturin` (worktree `.venv`) | – | 24.3 s | – | for check-all |
| 2026-10-30 | big plan W1: `actionlint` (first `uv tool run`, includes download) | – | 4.9 s | – | 0 errors |
| 2026-10-30 | big plan W1: `bash tools/check-all.sh` before the second commit (classifier, `RUSTFLAGS`) | – | 387.9 s (user 4,662 s) | 1.69 GB | overall PASS, 739 pytest passed in 380 s; `outputs/wheel-20261030-13-check-all` |
| 2026-10-30 | big plan W1: `bash tools/check-all.sh`, `CARGO_BUILD_JOBS=8`, before the first commit (this file still being written) | – | 901.7 s (user 6,711 s) | 1.77 GB | overall PASS: root 19 and core 47 Rust tests, clippy, fmt, `ext-build`, ruff, 739 pytest passed in 860 s; load 16–27 from the siblings (80 s on an idle host in task J) |
| 2026-10-30 | big plan P8: `uv venv -p python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin numcodecs` (public PyPI) | worktree | 23.3 s | – |  |
| 2026-10-30 | big plan P8: `maturin develop --release --offline` (Rust 1.93) | worktree | 24.1 s | 385 MB | first build of the extension in this worktree |
| 2026-10-30 | big plan P8: `manifest.sh before`, `move.sh` (`git mv`), `manifest.sh after` | 70 files | under 1 s each | – | hashes identical |
| 2026-10-30 | big plan P8: `extract.py`, `docs.py`, `pointer.py`, `wrap.py`, `ruff --fix`/`format` on 3 tests | tests, docs, 33 notes | under 1 s each | – |  |
| 2026-10-30 | big plan P8: `pytest` on the five edited or dependent test files | 53 tests | 2.5 s | 107 MB | 53 passed |
| 2026-10-30 | big plan P8: S1 suite `suite.sh` (`-01`), 29 steps | archived inputs of every chain | 613 s in all | 846 MB (F bench) | load 8–20; 28 exit 0, `section6-check` exit 1 (cost criterion) |
| 2026-10-30 | big plan P8: validators (`-02`): phase 1, phase 3c-a, task G fetch checker, backends comparator against S1's `-01` | archived inputs | 1.0 s, 11.4 s, 2.0 s, 4.3 s | 1.90 GB (3c-a) | load 12–17; verdicts above |
| 2026-10-30 | big plan P8: pre-move baseline (`-03`): worktree at `43dc3c7`, venv, extension and both crates built, then `core_cli prospective`, `signal` | archived inputs | build not timed (about 2 min); 20.5 s, 52.7 s | 836 MB | worktree removed afterwards |
| 2026-10-30 | big plan P8: `bash tools/check-all.sh` (once, on `8cb2665`) | branch | 689.5 s (pytest 555 passed in 663 s) | 1.72 GB | overall PASS; load 6–23 |
| 2026-10-30 | big plan P8: `section6`, `section6-check` re-run (`-05`) | archived inputs | 19.0 s, 16.5 s | 437 MB | load 14–20; `8_cost` fails again (7.88 s), all else passes |
| 2026-10-30 | big plan P8: post-hoc section 6 A/B (`-07` pre-first, `-08` post-first): pre-move worktree at `43dc3c7` rebuilt (venv, extension, both crates) twice, 3 + 3 alternating pairs | archived inputs | about 2 min build + about 4 min runs, each time | – | load 26–46; all 12 runs fail `8_cost` only; worktree removed both times |
| 2026-10-30 | big plan P3: `uv venv -p /usr/bin/python3.14 .venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | worktree | 0.02 s + 20.8 s | 377 MB | load 16–19 |
| 2026-10-30 | big plan P3: `cargo +1.93 build --release --offline` core / root, `maturin develop --release --offline` | `43dc3c7` | 17.9 s, 5.9 s, 17.9 s | 386 MB | load 22 |
| 2026-10-30 | big plan P3: bench smoke (`-00/smoke`, K only, 1 repeat, per-step) | K fetch | 10.8 s | 104 MB | additions equal the archive; layout check only |
| 2026-10-30 | big plan P3: `run_core_flags.py` (`-01/d-port`) | D oracle arrays | 8.74 s | 98 MB | load 3.0 |
| 2026-10-30 | big plan P3: `compare_core_flags.py run` (`-01/d-compare`) | `-01/d-port` | 0.34 s | 65 MB | pass, criteria 1–5 |
| 2026-10-30 | big plan P3: `bench_p3_flags.py run --per-step` (`-01/bench-ext`) | D + K | 73.1 s | 127 MB | load 2.8–4.1; extension |
| 2026-10-30 | big plan P3: `bench_p3_flags.py run` with `RANG_CORE_LIB` (`-01/bench-ctypes`) | D + K | 52.0 s | 125 MB | load 4.1–14.1; a ctypes library rebuilt by the default toolchain; slower per CPU-s than the extension under that load, not used further |
| 2026-10-30 | big plan P3: development builds, unit tests, clippy and smokes (`-02`, post-hoc development, not results) | worktree | `cargo build` 10–18 s each, `maturin develop` 12–18 s, module tests 0.15 s, smoke benches 7–30 s, three `perf record` runs about 30 s each | 186 MB (bench) | load 15–21; every smoke identical to `-01` |
| 2026-10-30 | big plan P3: targeted pytest `tests/test_p3_flags.py tests/test_core_flag.py` | worktree | 4.2 s (3.5 s in pytest) | 167 MB | 12 passed |
| 2026-10-30 | big plan P3: `measure.sh` (`-03`, frozen): bench at 1, 2, 4, 8, 16 threads | D + K | 30.5, 7.4, 4.9, 3.8, 12.1 s | 131–183 MB | load 6–10; per-step replay at 1 and 16 |
| 2026-10-30 | big plan P3: `run_core_flags.py` + `compare_core_flags.py run` at 1 and 16 threads (`-03`) | D oracle arrays | 4.92 + 0.46 s; 1.75 + 0.36 s | 102 / 148 MB | pass 5/5 both |
| 2026-10-30 | big plan P3: A/B at 16 threads (`-03`), new | D + K | 1.64–1.68 s each | 180 MB | the three old runs **failed** (0.1 s, exit 1): the shadow package of the old extension did not resolve `core_root()`; tooling, not a result |
| 2026-10-30 | big plan P3: probe ×16 at 1, 2, 4, 8, 16 threads (`-03`) | K ×16 + K | 64.9, 45.7, 34.0, 21.2, 20.5 s | 800–853 MB | load 6.6 → 24; old-build probe and both `compare` calls **failed** as above |
| 2026-10-30 | big plan P3: post-hoc `-04`: the same old runs with `core/` linked | D + K | old 0.14–1.1 s (exit 1), new 2.1–2.2 s | 309 MB | **failed** again: `core_campaign.STRATEGY_DIR` resolves beside the shadow package |
| 2026-10-30 | big plan P3: post-hoc `-05`: shadow layout with `core`, `outputs`, `research`, `data` linked (`mkold.sh`, validated first in `~/Build/tmp`); A/B three pairs at 16 threads | D + K | old 16.8–16.9 s, new 3.7–3.9 s | 126 / 181 MB | load 20–22; extension hashes `f04c2f4c…` (old) and `72ae90ba…` (new) recorded |
| 2026-10-30 | big plan P3: `-05` old-build probe at 1 thread | K ×16 + K | 75.4 s | 624 MB | load 21–22 |
| 2026-10-30 | big plan P3: `-05` `bench_p3_flags.py compare` (all runs against `-01`) and `compare` of the probes against the old build | bench records | 0.25 s, 0.10 s | 40 MB | 96/96 and 20/20 identical |
| 2026-10-30 | big plan P3: archive script (scratch, not committed) | run directories | under 1 s | – | `results/p3-sumthreshold.json` |
| 2026-10-30 | big plan P3: `bash tools/check-all.sh` (once, `-06`), code of `6b38f6c`/`3155e74` with this file's results in the tree | branch | 1,432 s (pytest 742 passed in 1,401 s) | 1.89 GB | overall PASS; load 16 → 46 (sibling sessions); later commits document-only |
| 2026-10-30 | big plan P3: `git diff --check 43dc3c7 HEAD` | branch | under 1 s | – | clean |
| 2026-10-30 | big plan P1: `bench_core_f.py check --target all` (`-02`, `RAYON_NUM_THREADS=1`) | – | 36.0 s | 827 MB |  |
| 2026-10-30 | big plan P1: `validate_core_phase2.py` (`-03`) | – | 1.96 s | 116 MB |  |
| 2026-10-30 | big plan P1: `validate_core_phase2.py --cost` | – | 0.40 s | 97 MB |  |
| 2026-10-30 | big plan P1: `validate_core_phase1.py` (`-04`) | – | 1.02 s | 383 MB |  |
| 2026-10-30 | big plan P1: `precondition_luno_campaign.py` (`-05-precondition`) | – | 2.34 s | 144 MB |  |
| 2026-10-30 | big plan P1: `bench_p1_solver.py sweep`, base, one thread, 3 rounds × 5 repeats (`-07`) | – | 8.3 s | 204 MB |  |
| 2026-10-30 | big plan P1: venv (`uv venv` + `uv pip install -e .[…]`), core and root release builds, `maturin develop` | worktree | 65 s in all (core build 14.0 s, root 7.0 s, extension 22.5 s) | 385 MB | load 13.8–22.4 |
| 2026-10-30 | big plan P1: baseline: `bench_core_f.py check --target all` (`-02`) | archived LUNO, fixture, blosc oracle | 36.0 s | 827 MB | base library, 1 thread, load 6.4 → 4.2, all 8 checks pass |
| 2026-10-30 | big plan P1: baseline: phase 2 validator (`-03`), `--cost`, phase 1 validator (`-04`), K precondition (`-05`) | archived inputs | 1.96 s, 0.40 s, 1.02 s, 2.34 s | 116, 97, 383, 144 MB | load 4.2; all pass as archived |
| 2026-10-30 | big plan P1: baseline: `bench_p1_solver.py sweep` (`-07`), base, 1 thread, 3 × 5 | LUNO + fixture | 8.3 s | 204 MB | load 3.9–4.1 |
| 2026-10-30 | big plan P1: `bench_core_f.py check --target all` at 1, 4, 16 threads (`-09`–`-11`) | as above | 56.3, 57.5, 54.8 s | 849–861 MB | new library, load 21–23, all checks pass |
| 2026-10-30 | big plan P1: phase 2 validator (`-12`), `--cost` (1 thread / default), phase 1 validator (`-13`), K precondition (`-14-precondition`) | archived inputs | 3.19 s, 0.93 / 0.56 s, 2.17 s, 4.25 s | 120, 100 / 101, 386, 155 MB | load 22.7–23.5; all pass |
| 2026-10-30 | big plan P1: `bench_p1_solver.py sweep` (`-16`), base / v1 / new × 1–16 threads × 3 rounds × 5 | LUNO + fixture | 3 min 20 s | 229 MB | load 14.5–25.9; all 45 processes equal |
| 2026-10-30 | big plan P1: `perf stat` instruction counts, development variants (8 pairs) | one bench run each | 2–4 s each | about 210 MB | load 6–20 |
| 2026-10-30 | big plan P1: `cargo test` core (51 tests, release) | – | 1.0–3.1 s | – | – |
| 2026-10-30 | big plan P1: `tests/test_p1_solver.py` | synthetic | 0.34–0.61 s | – | three subprocesses |
| 2026-10-30 | big plan P1: post-hoc section 6 prototype and checker, actions, injections, prospective with comparators, base (`-20`) and new (`-21`) | archived inputs | base 23.1 + 43.4 + 11.1 + 31.8 + 41.8 s; new 9.9 + 40.0 + 8.1 + 22.1 + 32.6 s (compares 0.2–0.3 s each) | up to 766 MB | load 31–40; all comparators pass identically; section 6 criterion 8 (cost) fails for both at that load; first attempt `-18`/`-19` failed without `cargo` on `PATH` (1–5 s each) |
| 2026-10-30 | big plan P1: `bash tools/check-all.sh` (`-17`) | branch | 28 min 25 s (pytest 740 passed in 1,665 s) | 1.73 GB | PASS; load 13.7–40.0 |
| 2026-10-30 | big plan P2: `uv venv` + `uv pip install` of the worktree venv | – | 14.5 s | – |  |
| 2026-10-30 | big plan P2: `cargo +1.93 build --release --offline` of `core/` (baseline) | – | 10.7 s | 382 MB |  |
| 2026-10-30 | big plan P2: `maturin develop --release --offline` (baseline) | – | 0.8 s | 34 MB |  |
| 2026-10-30 | big plan P2: `bench_p2_gridder.py c-inputs` | – | 0.8 s | 95 MB |  |
| 2026-10-30 | big plan P2: `bench_p2_gridder.py k-replay --dump-inputs` (baseline, precondition) | – | 27.1 s | 333 MB |  |
| 2026-10-30 | big plan P2: `run_core_gridder.py` (baseline) | – | 118.6 s | 138 MB |  |
| 2026-10-30 | big plan P2: `compare_core_gridder.py` (baseline) | – | 0.6 s | 65 MB |  |
| 2026-10-30 | big plan P2: `run_core_imaging.py` (baseline) | – | 96.9 s | 212 MB |  |
| 2026-10-30 | big plan P2: `bench_p2_gridder.py bench` K, old, t1 × 3 | – | about 100 s | 126 MB |  |
| 2026-10-30 | big plan P2: `bench_p2_gridder.py bench` C, old, t1 × 3 | – | about 270 s | 148 MB |  |
| 2026-10-30 | big plan P2: `perf record` + `time` K `original` (baseline) | – | about 6 s | – |  |
| 2026-10-30 | big plan P2: `cargo build` + `cargo test grid` stage (a) | – | 5.0 s + under 1 s | – |  |
| 2026-10-30 | big plan P2: `bench` C and K, stage (a), t1 and t16, one repeat | – | about 140 s | 402 MB |  |
| 2026-10-30 | big plan P2: `maturin develop` run in `core/py` (operator error, at setup and stage a) | – | 0.8 s | – |  |
| 2026-10-30 | big plan P2: `maturin develop --release --offline` from the root (stage a) | – | about 30 s | – |  |
| 2026-10-30 | big plan P2: `k-replay` stage (a) | – | 7.3 s | 611 MB |  |
| 2026-10-30 | big plan P2: `cargo clippy -D warnings`, `cargo fmt --check` (core) | – | about 20 s | – |  |
| 2026-10-30 | big plan P2: `cargo build` + `cargo test grid` + clippy stage (b) | – | 25.5 s + under 1 s | – |  |
| 2026-10-30 | big plan P2: `maturin develop --release --offline` (final) | – | 32.7 s | 681 MB |  |
| 2026-10-30 | big plan P2: `k-replay` final | – | 7.1 s | 708 MB |  |
| 2026-10-30 | big plan P2: `run_core_gridder.py` final | – | 7.5 s | 515 MB |  |
| 2026-10-30 | big plan P2: `compare_core_gridder.py` final | – | 0.8 s | 66 MB |  |
| 2026-10-30 | big plan P2: `run_core_imaging.py` final | – | 7.6 s | 568 MB |  |
| 2026-10-30 | big plan P2: `time --save-images` C and K (t16) + `diff` | – | about 12 s | – |  |
| 2026-10-30 | big plan P2: `perf record` K `original` final | – | about 1 s | – |  |
| 2026-10-30 | big plan P2: `bench` K, old t1 + new t1–16, three repeats | – | 168 s | 466 MB |  |
| 2026-10-30 | big plan P2: `bench` C, old t1 + new t1–16, three repeats | – | 426 s | 494 MB |  |
| 2026-10-30 | big plan P2: scale probes 4×, 16×, 41× | – | 37 s | 774 MB |  |
| 2026-10-30 | big plan P2: `pytest tests/test_p2_gridder.py tests/test_core_grid.py tests/test_core_imaging.py` | – | 1.8 s | 81 MB |  |
| 2026-10-30 | big plan P2: `bash tools/check-all.sh` (final tree) | – | 1702.6 s | 1.88 GB |  |
| 2026-10-30 | big plan L1: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 7.9 s | – | uv cache warm |
| 2026-10-30 | big plan L1: three scratch probes of the archived row columns, UVW and tile headers (row structure, uv extent, dead stations) | – | 1–3 s each | – | before the protocol |
| 2026-10-30 | big plan L1: `pytest tests/test_core_campaign_array.py` while writing (8, then 10 tests) | – | 0.2–1.6 s | 71–209 MB | one run failed on `cargo` missing from `PATH` (the TV kernel builds on demand), as in K |
| 2026-10-30 | big plan L1: **precondition**, `examples/precondition_luno_array.py` (`-00-precondition`, code `4584936`) | – | 47.4 s | 310 MB | all three parts pass |
| 2026-10-30 | big plan L1: labelled smoke, stations 0–11 (`-00-smoke`) | – | 69.9 s | 1.2 GB | **crashed**: the frozen first-pass TV loop raised because its base had no validation loss; bug fix (record the arm as unavailable), see amendment 1 |
| 2026-10-30 | big plan L1: labelled smoke, stations 0–11 (`-00-smoke-b`) | – | 15 min 13 s | 2.6 GB | completed; found the invalid-prediction mechanism |
| 2026-10-30 | big plan L1: scratch mechanism check on `-00-smoke-b` (station-bins 4 and 5 × frequency bin 9) | – | about 10 s | – | after the smoke, before the amendment |
| 2026-10-30 | big plan L1: **precondition** rerun with the amended code (`-00-precondition-b`, code `e6e0d07`) | – | 2 min 34 s | 314 MB | all three parts pass; ran beside the next smoke |
| 2026-10-30 | big plan L1: labelled smoke, stations 0–11 (`-00-smoke-c`, amended code) | – | 19 min 30 s | 2.6 GB | amendment paths exercised |
| 2026-10-30 | big plan L1: **frozen run `-01`**, `examples/run_luno_array.py` under `/usr/bin/time -v`; MemAvailable 27.2 GiB at start; load average 28 from sibling pytest runs | – | **2 h 07 min 40 s** (user 5,164 s, sys 140 s, 69 % CPU) | **12.46 GB** | stage table below |
| 2026-10-30 | big plan L1: `examples/check_luno_array.py` (`outputs/luno-array-campaign-check-20261030-01`) | – | 5.7 s | 210 MB | criteria 2, 4 and 6 FAIL as frozen; 1, 3, 5 and 7 pass |
| 2026-10-30 | big plan L1: post-hoc diagnostic (labelled): derived FLAG_ROW, and model Stokes I by baseline length (`outputs/luno-array-campaign-20261030-01-posthoc.json`) | – | 25.4 s | 5.3 GB | not part of the frozen run |
| 2026-10-30 | big plan L1: `examples/archive_luno_array.py` | – | 0.1 s | 21 MB | 84.7 KB archive |
| 2026-10-30 | big plan L1: `bash tools/check-all.sh`, once before the final commit (`outputs/luno-array-campaign-20261030-01.check-all.log`) | – | 22 min 04 s (pytest 749 passed in 21 min 22 s) | 1.87 GB | overall PASS (criterion 8); load average 19–27 from sibling sessions, against K's 96.6 s on an idle host |
| 2026-10-30 | big plan L1: input integrity (hash 92 objects, 5.9 GB, against the receipts) | – | 3.9 s | 51 MB | 0.62 |
| 2026-10-30 | big plan L1: decode (64 whole tiles, Rust blosc) | – | 38.2 s | 7.25 GB | 0.54 |
| 2026-10-30 | big plan L1: split (seed 7) | – | 31.8 s | 9.87 GB | 0.50 |
| 2026-10-30 | big plan L1: solve `original` + per-baseline features | – | 269.0 s | 10.08 GB | 0.56 |
| 2026-10-30 | big plan L1: plain solve (`tricolour-firstpass`) | – | 90.7 s | 11.47 GB | 1.00 |
| 2026-10-30 | big plan L1: solve `tricolour-mild` | – | 149.6 s | 12.46 GB | 0.89 |
| 2026-10-30 | big plan L1: Tricolour first-pass port (12 steps) | – | 763.5 s | 11.42 GB | 0.62 |
| 2026-10-30 | big plan L1: Tricolour mild port (10 steps) | – | 278.2 s | 12.46 GB | 0.93 |
| 2026-10-30 | big plan L1: TV loop (scores, TV, 9 distinct candidate solves of 86–163 s each) | – | 1,146.9 s | 12.46 GB | 0.90 |
| 2026-10-30 | big plan L1: first-pass TV loop, frozen (its base has no validation loss) | – | 0.0 s | – | – |
| 2026-10-30 | big plan L1: first-pass TV loop, amendment 1 (base re-solve and 8 candidate solves) | – | 1,418.1 s | 12.46 GB | 0.82 |
| 2026-10-30 | big plan L1: image, per arm (correct and weight, 4 × 512-channel grid groups) | – | 232–840 s | 12.46 GB | 0.42–0.97 |
| 2026-10-30 | big plan L1: amendment 1 calls (19 restricted fused passes) | – | 56.2 s | 12.46 GB | 0.92 |
| 2026-10-30 | big plan P4: `uv venv -p python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin numcodecs` (public PyPI) | worktree | 14.2 s | 390 MB |  |
| 2026-10-30 | big plan P4: `cargo +1.93 build --release --offline` root, core; `maturin develop --release --offline` | base `4167141` | 5.9 s, 12.3 s, 0.5 s | 380 MB | load 9–18; A library frozen from this build |
| 2026-10-30 | big plan P4: `cargo test` / `clippy` / `fmt` / `build` root crate, during implementation | branch | under 1 min each | – | first test run failed my own 2-station rank expectation (scalar model gives rank 8 of 12, as documented); test corrected; clippy `needless_range_loop` allowed on the EISPACK port |
| 2026-10-30 | big plan P4: targeted pytest: `test_p4_eigen.py`, `test_flagging_influence.py`, `test_flagging_response.py`, `test_native_support_diagnostics.py` (B library) | 55 tests | 1.6 s | 78 MB | 55 passed |
| 2026-10-30 | big plan P4: record suite `-02`, both arms (11 steps each) | archived inputs | A: section 6 11.8 s, check 43.5 s, phase 2 5.0 s, bench-f 14.4 s, LUNO solved 1.6 s, support 5.3 s, audit 6.1 s, prospective 40.2 s, signal 94.9 s; B: 9.3, 39.3, 3.3, 8.5, 1.2, 2.7, 2.8, 37.1, 55.9 s | 973 MB (signal) | load 29–33; `section6-check` exit 1 both arms (`8_cost` only) |
| 2026-10-30 | big plan P4: identity analysis `-03`: 14 replays, 7 dumps, 7 `p4_dump_audit` runs, 15 diffs | `-02` recordings | replays 1–80 s (signal 80 s, 77 s), audits 0.5–30 s | 480 MB | load 28–34; all pass |
| 2026-10-30 | big plan P4: timing suite `-04`: 6 × bench-f survey, 6 × section 6 + check, 6 × prospective, 6 × signal, interleaved; 3 × replay microbenchmark | archived inputs | 15.5 min in all; replays 9.6–10.5 s | 838 MB (signal) | load 18–32; Jacobi `section6-check` exit 1 (`8_cost`) 3 of 3, QL exit 0 3 of 3 |
| 2026-10-30 | big plan P4: `bash tools/check-all.sh` (once, on `6d3199b` plus this document) | branch | 1,380 s (pytest 558 passed in 1,296 s) | not measured | load 31–41; overall PASS; log `outputs/p4-eigen-20261030-05/check-all.log` |
| 2026-10-30 | big plan P6: trend | – |  | – |  |
| 2026-10-30 | big plan P6: signal | – |  | – |  |
| 2026-10-30 | big plan P6: trend | – |  | – |  |
| 2026-10-30 | big plan P6: signal | – |  | – |  |
| 2026-10-30 | big plan P6: trend | – |  | – |  |
| 2026-10-30 | big plan P6: signal | – |  | – |  |
| 2026-10-30 | big plan P6: base | – |  | – |  |
| 2026-10-30 | big plan P6: new | – |  | – |  |
| 2026-10-30 | big plan P6: `uv venv` + `uv pip install -e .[...]` + `maturin develop --release` | – | about 2 min | – | background; cached wheels |
| 2026-10-30 | big plan P6: root crate first build (`_native_library()`) | – | 10.3 s | – | `cargo` on `PATH` |
| 2026-10-30 | big plan P6: baseline `-01`, trend and signal × 3 | – | 0.6–1.3 s each | 44–190 MB | **failed as frozen**: `cargo` not on `PATH` |
| 2026-10-30 | big plan P6: baseline `-02`, trend × 3 | – | 89.9, 68.2, 84.8 s | 340–344 MB | exit 1: `runtime_unchanged` audit (files created during the runs); load 26–32 |
| 2026-10-30 | big plan P6: baseline `-02`, signal × 3 | – | 59.2, 0.2, 93.4 s | 828–834 MB | repeat 2 failed (`NameError`, half-written file); load 28–32 |
| 2026-10-30 | big plan P6: cProfile signal base / new (`-03`) | – | 85.2 / 60.8 s (profile totals) | – | load about 30; first signal port |
| 2026-10-30 | big plan P6: cProfile trend frozen / prefix-sum-only port (`-04`) | – | 121.4 / 103.2 s | – | load 35–45; identity pass (all 9 files) |
| 2026-10-30 | big plan P6: one case, 8 calls, frozen / ported (scratch, development) | – | 12.4–17.8 / 2.7–8.0 s | – | load 30–44; same results checked each time |
| 2026-10-30 | big plan P6: pytest P6 files (development, several runs) | – | 3–8 s | – |  |
| 2026-10-30 | big plan P6: A/B `-05` | – | 0.05 s each | – | **failed as frozen**: `/usr/bin/time` cannot run shell functions (exit 127) |
| 2026-10-30 | big plan P6: A/B `-06` (frozen measurement) | – | 12 runs, see Results | 340–872 MB | load 42 → 7 |
| 2026-10-30 | big plan P6: identity and comparators in `-06` | – | under 1 s each | – | all pass |
| 2026-10-30 | big plan P6: cProfile signal base / new (`-07`) | – | 60.3 / 44.1 s | 833 / 868 MB | load 15–22 |
| 2026-10-30 | big plan P6: diagnostic `-08` (post hoc), 4 signal runs | – | 91.0, 71.2, 98.2, 65.8 s | – | load 25–38 |
| 2026-10-30 | big plan P6: labelled trial `-09`: switched `rang-core trend` / `signal` | – | 31.7 / 34.2 s | 414 / 870 MB | load 30–33; comparators pass; reverted |
| 2026-10-30 | big plan P6: `bash tools/check-all.sh` | – | 4,539 s | – | PASS; pytest 584 passed, 1 skipped (4,280 s); load 27 → 99 |
| 2026-10-30 | big plan P6: `micro.py` (`cond`/`inv` per cell vs per run, 70,000 matrices) | – | about 1 s | – | load 13; default and one OpenBLAS thread |
| 2026-10-30 | big plan P6: `negzero.py` (signed zeros, post hoc) | – | under 1 s | – | all agree |
| 2026-10-30 | big plan P6: identity pre-P6 vs `-06` (`-10`, post hoc) | – | under 1 s | – | pass, both arms |
| 2026-10-30 | big plan P10: base-1 | – |  | – |  |
| 2026-10-30 | big plan P10: base-2 | – |  | – |  |
| 2026-10-30 | big plan P10: base-3 | – |  | – |  |
| 2026-10-30 | big plan P10: A1 | – |  | – |  |
| 2026-10-30 | big plan P10: B1 | – |  | – |  |
| 2026-10-30 | big plan P10: B2 | – |  | – |  |
| 2026-10-30 | big plan P10: A2 | – |  | – |  |
| 2026-10-30 | big plan P10: `uv venv` / `uv pip install -e .[pointing,beam,test,imaging]` / `maturin develop --release` | P10 worktree | 0.01 / 10.6 / 10.5 s | 22 / 377 / 382 MB | setup, `outputs/p10-tests-20261030-01/` |
| 2026-10-30 | big plan P10: pytest 9, full suite base-1/2/3 (tests of `4167141`) | 555 tests | 946 / 760 / 1,294 s | 1,676 / 1,630 / 1,703 MB | CPU 7,679 / 6,892 / 8,968 s; load 27–34; 145 threads |
| 2026-10-30 | big plan P10: pytest, one full-coverage test, 6 thread settings × 2 | 1 test | 12.8–148.7 s | 747–848 MB | probe table in `research/p10-tests.md` |
| 2026-10-30 | big plan P10: pytest, three pointing modules after the change | 71 tests | 95.5 s | 1,370 MB | user 110 s, load 19 |
| 2026-10-30 | big plan P10: pytest full suite A1 / B1 / B2 / A2 | 555 tests | 672 / 223 / 311 / 4,140 s | 1,638 / 1,631 / 1,777 / 1,528 MB | CPU 6,031 / 188 / 235 / 13,263 s; load 26.5 / 25.8 / 26.9 / 68.5 |
| 2026-10-30 | big plan P10: `bash tools/check-all.sh` on `d2c6812` + first version of this note | repo | 758 s (pytest step 584 s) | 1,770 MB | PASS; user 281 s, sys 18 s; load 65–82 (A2 took 4,140 s at load 68); `outputs/p10-tests-20261030-06/`; no lock |
| 2026-10-30 | big plan P10: `bash tools/check-all.sh` on the corrected note | repo | 838 s (pytest step 701 s) | 1,813 MB | PASS; user 223 s, sys 12 s; load 73–83; `outputs/p10-tests-20261030-07/`; no lock (started before the lock instruction), lock wait 0 |
| 2026-10-30 | big plan U2: stimela 2.2.0rc1 `stimela run` echo recipe, Python 3.14.8 | 1 native cab | 3.8 s | 95 MB | fails (no event loop); 2.1.4: 2.6 s, 91 MB, fails |
| 2026-10-30 | big plan U2: same, Python 3.13.16 | 1 native cab | 2.9 s | 89 MB | exit 0 |
| 2026-10-30 | big plan U2: same, 3.14.8 with the U2 fix | 1 native cab | 2.1 s | 94 MB | exit 0 |
| 2026-10-30 | big plan U2: stimela `pytest tests` (fix branch), Python 3.14.8 | 72 tests | 368 s | 88 MB | 72 passed |
| 2026-10-30 | big plan U2: stimela `pytest tests` (fix branch), Python 3.13.16 | 72 tests | 762 s | 82 MB | 72 passed |
| 2026-10-30 | big plan U2: tricolour 0.5.0-dev #111 test, before fix, empty Numba cache | 2x2x32x64 | 98.5 s | 583 MB | 2 signatures |
| 2026-10-30 | big plan U2: tricolour 0.5.0-dev #111 test, after fix | same | 51.6 s | 480 MB | 1 signature |
| 2026-10-30 | big plan U2: tricolour 0.5.0-dev `pytest -m "not acceptance"` (#111 branch) | 60 tests | 69.0 s | 579 MB | 58 passed, 2 skipped |
| 2026-10-30 | big plan U2: tricolour 0.5.0-dev `pytest -m "not acceptance"` (lanes branch) | 59 tests | 105.4 s | 558 MB | 57 passed, 2 skipped |
| 2026-10-30 | big plan U2: lanes benchmark, first round per variant (cold JIT) | 3 shapes x 6 calls | 239.9 s base, 142.2 s lanes | 444 / 458 MB | `bench.sh` |
| 2026-10-30 | big plan U2: lanes benchmark, warm rounds 2-7 | 3 shapes x 6 calls | 21.7-33.6 s base, 19.5-27.9 s lanes | 232 / 235 MB | `taskset` one core |
| 2026-10-30 | big plan U2: CARACal `pytest tests` | 13 tests | 12.1 s | 98 MB | 13 passed |
| 2026-10-30 | big plan U2: QuartiCal v0.2.8-dev conjugate-baseline test (8 cases), before fix | – | not recorded | – | 8 failed; incl. JIT (wall line cut from the log) |
| 2026-10-30 | big plan U2: same, after fix | – | 792 s | – | 8 passed; incl. JIT, load about 60 |
| 2026-10-30 | big plan U2: QuartiCal 0.2.7 `goquartical` scan 9, cold Numba cache, 5 iterations | 140 rows x 4096 ch | 99.1 s | 795 MB | trial |
| 2026-10-30 | big plan U2: QuartiCal 0.2.7 sweep, 1 x 1 intervals, k = 1-100 (16 runs + k26, k51) | same | 10.4-45.2 s per run | 545-550 MB | warm cache |
| 2026-10-30 | big plan U2: QuartiCal 0.2.7 sweep, 2 x 32 intervals (16 runs + k26, k51) | same | 11.4-18.8 s per run | 431-432 MB | warm cache |
| 2026-10-30 | big plan U2: Tricolour 0.2.1 CARACal first-pass strategy, native flags, cold cache | scan 9 | 514.9 s | 764 MB | under `script` (TTY) |
| 2026-10-30 | big plan U2: same, 60.7 % pre-flags, warm cache | scan 9 | 12.7 s | 440 MB |  |
| 2026-10-30 | big plan D2: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` + notebook packages | public PyPI | 132 s | – | Python 3.14 |
| 2026-10-30 | big plan D2: `maturin develop --release` | `core/py` | 82 s | 606 MB | – |
| 2026-10-30 | big plan D2: `core_ms` probe (`probe1.py`) | fixture scan 9 MS | 0.23 s read | – | every needed column and subtable readable |
| 2026-10-30 | big plan D2: loader probe (`probe2.py`) | fixture + local LUNO slice | 62 s | 222 MB | includes the root crate's first cargo build, 33.6 s, triggered by `gain_tv`; fixture load 3.6 s (first extraction), LUNO load 17.0 s (cold 724 MB decode), LUNO solve 0.67 s |
| 2026-10-30 | big plan D2: function smoke (`probe3.py fixture`) | fixture | 145 s | 1.28 GB | survey 2.5 s, strategies 0.8–3.5 s, solve 0.9 s, image 2.0 s each, robust sweep (3 images) 15.7 s, arms 9.1 s, arm images 12.3 s; first attempt stopped on a widget constructor bug (fixed) |
| 2026-10-30 | big plan D2: function smoke (`probe3.py luno`) | local LUNO slice | 110 s | 1.05 GB | load 20.5 s, survey 5.6 s, arms 3.9 s, arm images 6.1 s |
| 2026-10-30 | big plan D2: nbconvert, five notebooks in series, LUNO on | fixture + slice | 755 s | 1.16 GB (children) | 01 22.3 s, 02 8.9 s, 03 20.9 s, 04 636.8 s, 05 66.3 s; 04's cells summed 37 s, the rest was a kernel-shutdown stall ("KeyboardInterrupt caught in kernel") not reproduced on rerun |
| 2026-10-30 | big plan D2: nbconvert, 04 alone | fixture | 37.4 s | 809 MB | – |
| 2026-10-30 | big plan D2: `pytest tests/test_notebook_functions.py tests/test_notebook_execute.py` | fixture + slice | 78 s | 839 MB | 15 passed; the concurrent notebook fixture 47.6 s |
| 2026-10-30 | big plan D2: `data.download_fixture` + `data.load_luno(fetch=True)` (`fetchcheck.py`) | public LFS fixture; RATT bucket | 116 s | 179 MB | fixture 45,452,147 bytes in 5.9 s, hash verified; slice and extra objects 754.9 MB fetched and loaded in 101.9 s with the polled progress line every 10 s; `.partial` renamed, nothing left over; split, original-arm TV 0.018794641730921754 and losses equal to the local copy; the 769 MB cache was deleted afterwards (log `outputs/d2-notebook-20261030-02/fetch.log`) |
| 2026-10-30 | big plan D2: `bash tools/check-all.sh` | branch tree | 4,755 s | 2.28 GB | **PASS**; pytest 585 passed, 1 skipped in 4,276 s at load 70–100; started before the coordinator's `flock` rule, so no lock wait; log `outputs/d2-notebook-20261030-01/check-all.log`. After it, only notebook 05's markdown changed (the model-limited caveat); the no-outputs test passes on the rebuilt notebooks |
| 2026-10-30 | big plan U2: `tools/check-all.sh` | branch u2-upstream-prs, 560 tests | 4,738.6 s | 1.86 GB | PASS; before the lock; load 55–98 |
| 2026-10-30 | big plan L2: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 83.4 s | – |  |
| 2026-10-30 | big plan L2: `maturin develop --release` | – | 1.1 s | – |  |
| 2026-10-30 | big plan L2: probe 1: 16-byte ranged GETs of the 19 objects, MAIN_2 row columns, UVW, stored MODEL_DATA statistics (`-00-probe/probe.json`) | – | 13.1 s | 1.34 GB |  |
| 2026-10-30 | big plan L2: probe 2: FLAG structure, eligible support per tile, short-baseline support (`-00-probe/probe2.json`) | – | 6.8 s | 516 MB |  |
| 2026-10-30 | big plan L2: `pytest tests/test_core_campaign_1830.py` while writing (17, then 18 tests) | – | 0.5–4.2 s | 67 MB |  |
| 2026-10-30 | big plan L2: **fetch**, `examples/fetch_luno_1830.py` (`-01-fetch`) under `/usr/bin/time -v` | – | 2 min 23 s (fetch 136.5 s) | 194 MB |  |
| 2026-10-30 | big plan L2: precondition, `examples/precondition_luno_1830.py` (`-00-precondition`, code `df01a01`) | – | 4 min 50 s | 615 MB |  |
| 2026-10-30 | big plan L2: labelled smoke, stations 0–11, stored model (`-00-smoke-stored`) | – | 4 min 47 s | 1.31 GB |  |
| 2026-10-30 | big plan L2: labelled smoke, stations 0–11, scalar model (`-00-smoke-scalar`) | – | 2 min 49 s | 1.30 GB |  |
| 2026-10-30 | big plan L2: **precondition** rerun (`-00-precondition-b`, code `262ba2c`) | – | 1 min 09 s | 607 MB |  |
| 2026-10-30 | big plan L2: **frozen run, stored** (`-02-stored`), `examples/run_luno_1830.py` under `/usr/bin/time -v`; MemAvailable 12.7 GiB; load average 47–62 | – | **25 min 15 s** (user 1,431 s, sys 113 s, 101 % CPU) | **6.43 GB** |  |
| 2026-10-30 | big plan L2: **frozen run, scalar** (`-02-scalar`); MemAvailable 14.0 GiB; load average 46–97 | – | **36 min 39 s** (user 1,417 s, sys 106 s, 69 % CPU) | **6.48 GB** |  |
| 2026-10-30 | big plan L2: `examples/check_luno_1830.py` (`-02-check`) | – | 17.8 s | 104 MB |  |
| 2026-10-30 | big plan L2: `examples/archive_luno_1830.py` | – | 0.3 s | 22 MB |  |
| 2026-10-30 | big plan L2: `bash tools/check-all.sh`, once before the final commit (`outputs/l2-1830-20261030-02.check-all.log`) | – | 57 min 31 s (pytest 588 passed, 1 skipped in 46 min 20 s) | 1.93 GB |  |
| 2026-10-30 | big plan DDF: `git clone` ×3 (DDFacet, killMS, ducc) | GitHub | 11 s | – | 22 MB, 32 MB, 7.7 MB |
| 2026-10-30 | big plan DDF: `uv venv -p 3.12` | – | 0.05 s | – |  |
| 2026-10-30 | big plan DDF: `uv pip install ./DDFacet ./killMS` | sources | 49.8 s | – | **failed** (killMS on GCC 15) |
| 2026-10-30 | big plan DDF: `uv pip install ./DDFacet` | source | 94.5 s | – | built; 3 pybind11 modules |
| 2026-10-30 | big plan DDF: `uv pip install ./killMS` | source | 9.9 s | – | **failed**: `Gridder.c:309` incompatible pointer types |
| 2026-10-30 | big plan DDF: `uv pip install ./killMS` with `CFLAGS=-Wno-error=incompatible-pointer-types` | source | 24.5 s | – | built |
| 2026-10-30 | big plan DDF: `DDF.py` dirty, field 0 default | LUNO slice MS | 7.9 s | – | **failed**: "no rows" (data are field 1) |
| 2026-10-30 | big plan DDF: `DDF.py` dirty, 1 facet | LUNO slice, 2,048 ch, Briggs 0.5, 512→525 px at 8″, NCPU 4 | 16.6 s | – | CPU 58 % |
| 2026-10-30 | big plan DDF: `DDF.py` dirty, 3×3 facets | same | 32.4 s | – | 1 vs 9 facets: 2.5 % L∞, 0.49 % RMS of peak |
| 2026-10-30 | big plan DDF: `DDF.py` clean, Hogbom, 3 major cycles | same | stopped after about 10 min | – | stalled in the first minor cycle with an overflow warning; killed |
| 2026-10-30 | big plan DDF: `DDF.py` clean, SSD | same | killed at start | – | no result (the run was cancelled with Hogbom's chain) |
| 2026-10-30 | big plan DDF: `DDF.py` clean, HMP, 2 major cycles, 2,000 minor | same | 234.5 s | – | CPU 126 %; 161 minor iterations; degrid 61 s single-core per facet job; DDFacet reports 3 min 41.5 s |
| 2026-10-30 | big plan DDF: `uv venv -p 3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` | worktree | 194.9 s | – | rang venv for the core comparisons and check-all |
| 2026-10-30 | big plan DDF: `uv pip install ducc0` | PyPI | 3.9 s | – | 0.42.0 wheel |
| 2026-10-30 | big plan DDF: `export_and_ref.py` (export, DFT, ducc0) | slice, every 16th channel | 244.2 s | – | DFT 243 s; ducc0 variants at the default convention (4 % off: `divide_by_n` and w sign) |
| 2026-10-30 | big plan DDF: `orient.py`, `tiny.py` | same; 64² synthetic | under 30 s each (not wrapped in `time`) | – | convention pinned: w sign flipped, `divide_by_n=False` |
| 2026-10-30 | big plan DDF: `ducc_cmp.py` | slice export | 2.4 s | – | the table in section 3.1 |
| 2026-10-30 | big plan DDF: `core_cmp.py`, `core_cmp2.py`, `core_point.py` | slice export | 2.9 s; others under 1 min (not wrapped) | – | core against the DFT: unresolved convention |
| 2026-10-30 | big plan DDF: `core_psf.py` | slice export, exact DFT PSF | under 10 min (not wrapped) | – | PSF sidelobes 0.80 at the edge |
| 2026-10-30 | big plan DDF: `core_psf2.py`, `core_psf3.py` | same | under 2 min each (not wrapped) | – | padding 2, kernel 15, 512 layers: still 1.6 % on the PSF |
| 2026-10-30 | big plan DDF: `facet_beam.py` | katbeam 0.1 | seconds (not wrapped) | – | the table in section 3.1 |
| 2026-10-30 | big plan DDF: `uv pip install meqtrees-cattery` | PyPI | 9.5 s | – | 1.8.0; imports |
| 2026-10-30 | big plan DDF: `kMS.py` CohJones, scalar, `--DicoModel` from the HMP run | LUNO slice | 8.3 s | – | **failed**: `AsyncProcessPool._init_default` missing in DDFacet 1.0.0.0 |
| 2026-10-30 | big plan DDF: evidence copy and SHA256SUMS | – | seconds | – | `outputs/ddfacet-feasibility-20261030-01`, 15 MB |
| 2026-10-30 | big plan DDF: `bash tools/check-all.sh` (first attempt, without the lock) | worktree at `e2296e0` | about 60 min, then stopped | – | stopped during pytest on the coordinator's load-control instruction; log `check-all-aborted-unlocked.log` |
| 2026-10-30 | big plan DDF: `flock /home/gijsm/.rang-checkall.lock bash tools/check-all.sh` | worktree at `5aaf758` (documents only) | 2,534.8 s; lock wait 0 s | – | **PASS**; pytest 570 passed and 1 skipped in 2,225.6 s; root 19 and core 55 Rust tests; clippy, fmt, ruff clean; load 77–81 at the start; log `check-all.log` |
| 2026-10-30 | big plan X1: clone | – | 21.2 s | – |  |
| 2026-10-30 | big plan X1: toolchain | – | not timed | – |  |
| 2026-10-30 | big plan X1: core | – | 56.3 s (cold, including the crate download) | – |  |
| 2026-10-30 | big plan X1: root | – | 8.1 s | – |  |
| 2026-10-30 | big plan X1: venv | – | 0.2 s; 83.7 s | – |  |
| 2026-10-30 | big plan X1: extension | – | 3.8 s failed; 2.1 s warm | – |  |
| 2026-10-30 | big plan X1: import | – | <1 s | – |  |
| 2026-10-30 | big plan X1: backend tests | – | 52.1 s | – |  |
| 2026-10-30 | big plan X1: suite | – | 414.5 s | – |  |
| 2026-10-30 | big plan X1: Windows `build.py ../wheel-win-01 --sdist` | – | 127.4 s (rustc 24.1 s, which includes rustup fetching the `1.93.1` name; wheel 63.4; sdist 4.8; ctypes 33.5) | – |  |
| 2026-10-30 | big plan X1: Windows `build.py ../wheel-win-02 --no-ctypes`, after the `.gitignore` fix | – | 64.9 s | – |  |
| 2026-10-30 | big plan X1: Windows `test.py` on `wheel-win-01`, py3.10 / py3.14 / py3.14 `--no-ctypes` | – | 4.5 / 3.3 / 4.2 s | – |  |
| 2026-10-30 | big plan X1: Windows `test.py` on `wheel-win-02`, py3.10 / py3.14, ctypes from `-01` | – | 4.6 / 3.1 s | – |  |
| 2026-10-30 | big plan X1: Windows `test.py` on `wheel-win-02`, py3.14, **uv removed from PATH** (the CI path: `python -m venv` and pip, `PIP_INDEX_URL` public PyPI) | – | 49.0 s (install 37.0 s) | – |  |
| 2026-10-30 | big plan X1: Linux (WSL) `build.py` | – | 271.7 s (wheel 139.3 s, ctypes 104.4 s, load about 50) | – |  |
| 2026-10-30 | big plan X1: Linux `test.py`, py3.10 / py3.14 / `--no-ctypes` | – | 5.9 / 7.5 / 6.0 s | – |  |
| 2026-10-30 | big plan X1: Windows: clone from WSL main repository | – | 21.2 s | – | CRLF by default; converted to LF |
| 2026-10-30 | big plan X1: Windows: `cargo +1.93 build --release --locked` core, cold | – | 56.3 s | – | includes the crate download |
| 2026-10-30 | big plan X1: Windows: `cargo +1.93 build --release --locked` root | – | 8.1 s | – | pdb collision warning |
| 2026-10-30 | big plan X1: Windows: `uv pip install -e ".[pointing,beam,test,imaging]" ruff maturin` | – | 83.7 s | – | includes the extension build |
| 2026-10-30 | big plan X1: Windows: `maturin develop --release`, warm | – | 2.1 s | – | after one failure (uv cache) |
| 2026-10-30 | big plan X1: Windows: `pytest tests/test_core_backends.py` | – | 52.1 s | – | 10 passed, 1 skipped; includes the cargo build of core |
| 2026-10-30 | big plan X1: Windows: full pytest | – | 414.5 s | – | 529 passed, 17 failed, 5 skipped, 3 collection errors |
| 2026-10-30 | big plan X1: WSL → `/mnt/c` copy of the task D inputs (585 MB) | – | 116.0 s | – |  |
| 2026-10-30 | big plan X1: Windows: task D port run / comparator | – | 2.8 s / 1.1 s | – | criteria 1–4 pass, 5 fails as frozen (path separators) |
| 2026-10-30 | big plan X1: WSL: task D port run / comparator, same commit | – | 6.5 s / 2.1 s | – | all pass; load about 50 |
| 2026-10-30 | big plan X1: Windows: `tools/wheel/build.py --sdist` | – | 127.4 s | – |  |
| 2026-10-30 | big plan X1: Windows: `tools/wheel/build.py --no-ctypes` | – | 64.9 s | – |  |
| 2026-10-30 | big plan X1: Windows: `tools/wheel/test.py`, per Python version | – | 3.1–4.6 s | – | 15.8 s on the first run (cold uv cache) |
| 2026-10-30 | big plan X1: WSL: `tools/wheel/build.py` | – | 271.7 s | – | load about 50 |
| 2026-10-30 | big plan X1: WSL: `tools/wheel/test.py`, per run | – | 5.9–7.5 s | – |  |
| 2026-10-30 | big plan X1: actionlint with shellcheck | – | 11.7 s | – | 0 errors |
| 2026-10-30 | big plan X1: WSL: `uv venv` + editable install for check-all | – | 89.3 s | – |  |
| 2026-10-30 | big plan X1: WSL: `bash tools/check-all.sh`, first run, started before the coordinator's lock rule and without it | – | 4,709 s (78 min 29 s; pytest 4,350 s) | – | overall FAIL on `ext-build` only: `maturin develop` found no pip in the uv-created venv ("if working with a uv venv try `maturin develop --uv`"); every other step passed: root 19 and core 55 Rust tests, clippy, fmt, ruff, ruff format, diff-check, **570 passed, 1 skipped**; load 50-96 from five concurrent check-all runs. Fix of the environment, not the tree: `uv pip install pip` into `.venv` |
| 2026-10-30 | big plan X1: WSL: `flock /home/gijsm/.rang-checkall.lock bash tools/check-all.sh` (coordinator's load rule), `OPENBLAS_NUM_THREADS=1 RAYON_NUM_THREADS=4`, after pip was added to `.venv` | – | lock wait 1,803 s (requested 13:25:24, acquired 13:55:27, load 80 then 22); run 229.3 s (pytest 153.6 s) | – | **overall PASS**: root 19 and core 55 Rust tests, clippy, fmt, `ext-build`, ruff, ruff format, diff-check, 570 passed and 1 skipped; the first run's FAIL was the venv. Logs in `outputs/x1-crossplatform-20261030-01/check-all/` |
| 2026-10-30 | big plan P5: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin psutil` | – | 1 min 20 s | – |  |
| 2026-10-30 | big plan P5: `maturin develop --release --offline` | – | 1 min 21 s | – |  |
| 2026-10-30 | big plan P5: `cargo build --release` (core) | – | 55 s | – |  |
| 2026-10-30 | big plan P5: bench `campaign` stations 0–3 (`k4-before`) | – | 45 s (run), 1 min 14 s (process) | 577 MB (bench); 621 MB `time -v` (includes `cargo`) |  |
| 2026-10-30 | big plan P5: bench `campaign` stations 0–7 (`s8-before`) | – | 44 s | 1,470 MB (bench) |  |
| 2026-10-30 | big plan P5: bench `campaign` stations 0–11 (`s12-before`) | – | 1 min 44 s | 2,909 MB (bench) |  |
| 2026-10-30 | big plan P5: `examples/precondition_luno_array.py` unmodified (`precondition-before`) | – | 39 s | 614 MB |  |
| 2026-10-30 | big plan P5: scratch score pre-check, stations 0–3 and 0–11 | – | 14 s, 43 s | 155 MB, 1.19 GB |  |
| 2026-10-30 | big plan P5: unmodified whole-array run (`array-before`) | – | 14 min 57 s | 13.2 GB at kill |  |
| 2026-10-30 | big plan P5: standalone P5 crate: build, test (11), clippy `-D warnings`, rustfmt (twice; one clippy fix `collapsible_if`, one rustfmt rewrite) | – | about 1 min each | – |  |
| 2026-10-30 | big plan P5: scratch unit checks, stations 0–3 (includes the first standalone build) | – | 48 s | 332 MB |  |
| 2026-10-30 | big plan P5: scratch unit checks, stations 0–11 | – | 40 s | 2.97 GB |  |
| 2026-10-30 | big plan P5: unmodified whole-array run from a pristine export (`array-before-b`), `time -v`, 8 threads, load 50–90 | – | **1 h 21 min 38 s** | **13,308,612 kB** |  |
| 2026-10-30 | big plan P5: bench `campaign` 0–3 with the group check (`k4-after`) | – | 45 s | 380 MB (bench) |  |
| 2026-10-30 | big plan P5: `precondition_luno_array.py` with P5 (`precondition-after`) | – | 51 s | 440 MB |  |
| 2026-10-30 | big plan P5: targeted pytest (`test_p5_memory`, `test_core_campaign_array`, `test_core_fetch`, `test_core_zarr`, `test_core_campaign`) | – | 41 s | 161 MB |  |
| 2026-10-30 | big plan P5: bench `campaign` 0–7 and 0–11 (`s8-after`, `s12-after`) | – | 1 min 30 s, 1 min 58 s | 646 MB, 885 MB (bench) |  |
| 2026-10-30 | big plan P5: coordinator lines in a scratch copy (`exttest.log`): uv venv, core build/test/clippy/fmt, `maturin develop`, extension clippy/fmt, pytest on both backends, bench through the extension | – | about 20 min (load 60–90) | – |  |
| 2026-10-30 | big plan P5: bench `campaign` 0–3 without the group check (`k4-after-b`) | – | 58 s | 366 MB (bench) |  |
| 2026-10-30 | big plan P5: bench `campaign` all stations (`array-after`), 4 threads, `OPENBLAS_NUM_THREADS=1`, load 36–70 | – | **37 min 28 s** | **10,406 MiB (bench composed)**; `time -v` 9,070,168 kB is invalid under the HWM reset |  |
| 2026-10-30 | big plan P5: `compare` after vs before; scratch archive comparisons (before and after vs L1) | – | seconds | – |  |
| 2026-10-30 | big plan P5: `flock /home/gijsm/.rang-checkall.lock bash tools/check-all.sh` (4 threads, `OPENBLAS_NUM_THREADS=1`; lock wait 0 s) | – | 3 min 24 s (pytest 586 passed, 1 skipped in 2 min 17 s) | 1.50 GB |  |
| 2026-10-30 | big plan L5: `cargo build --release` (core) | – | 54.5 s | – |  |
| 2026-10-30 | big plan L5: `validate_core_phase2.py` | – | 12.4 s | – |  |
| 2026-10-30 | big plan L5: `precondition_luno_campaign.py` (K) | – | 7.4 s | – |  |
| 2026-10-30 | big plan L5: `bench_core_f.py check --target solve` vs `core-f-20261029-01` | – | 5.2 s | – |  |
| 2026-10-30 | big plan L5: venv + `maturin develop` (setup) | – | 83 s | – |  |
| 2026-10-30 | big plan L5: precondition `-01` (build, validator, K precondition, bench) | – | 54.5 + 12.4 + 7.4 + 5.2 s | 151 MB |  |
| 2026-10-30 | big plan L5: compatibility `-02` (build 94 s, maturin 148 s, bench ×4, validator, K precondition) | – | ≈ 5 min | 151 MB |  |
| 2026-10-30 | big plan L5: `cargo test --release --lib solve::` | – | 2 min 45 s build, 9.3 s tests | – |  |
| 2026-10-30 | big plan L5: `pytest tests/test_l5_solver.py` | – | 3.5 s | – |  |
| 2026-10-30 | big plan L5: fixture sweeps `-03`, `-06`, `-08` | – | 57–59 s each | 205–211 MB |  |
| 2026-10-30 | big plan L5: slice sweeps `-04`, `-07`, `-09` | – | 63–84 s each | 231 MB |  |
| 2026-10-30 | big plan L5: diagnostic `-05` (slice, R to 5,000 iterations) | – | 4 min 46 s | 93 MB |  |
| 2026-10-30 | big plan L5: confirms `-10`…`-14` | – | 7–35 s each | 118–506 MB |  |
| 2026-10-30 | big plan L5: 32-station sweep `-15` | – | 52 min 50 s | 3.5 GB |  |
| 2026-10-30 | big plan L5: 32-station confirms `-16` (images), `-17` | – | 1 min 59 s, 43 s | 5.8 GB |  |
| 2026-10-30 | big plan L5: whole-array lean sweep `-18` | – | 25 min 41 s | 10.1 GB |  |
| 2026-10-30 | big plan L5: whole-array confirm `-19` (3 A/B pairs, images of D and C, 59 s and 55 s) | – | 4 min 38 s | 12.2 GB |  |
| 2026-10-30 | big plan L5: `flock ~/.rang-checkall.lock bash tools/check-all.sh` (`-20.check-all.log`), head 4f9f70e | – | 5 min 16 s (lock wait 0 s) | – |  |
| 2026-10-30 | big plan L5: `validate_core_phase2.py` `-21` on the check-all extension (Rust 1.93 build) | – | 2.1 s | – |  |
| 2026-10-30 | big plan U3: `git clone` DDFacet, killMS | GitHub | 10.8 s | – |  |
| 2026-10-30 | big plan U3: `uv pip install ./DDFacet` (v1.0.0.0) | source | 80.2 s | 874 MB | Python 3.12.15 |
| 2026-10-30 | big plan U3: `uv pip install DDFacet==0.9.1` | PyPI | 4.3 s | 72 MB | **failed**: astlib 0.13.2 on GCC 15; retries with CFLAGS 0.9-1.0 s, failed |
| 2026-10-30 | big plan U3: `uv pip install --no-deps ./killMS` (3.3.0) | source | 13.4 s | 68 MB | **failed**: `Gridder.c:309` |
| 2026-10-30 | big plan U3: same with `CFLAGS=-Wno-error=incompatible-pointer-types` | source | 13.3 s | 76 MB | built |
| 2026-10-30 | big plan U3: `uv pip install ./DDFacet ./killMS` (fix branch, no CFLAGS) | source | 132.7 s | 874 MB | built |
| 2026-10-30 | big plan U3: `gcc -c Gridder.c` before/after + `objdump` | one file | seconds | – | disassembly identical |
| 2026-10-30 | big plan U3: `uv build --sdist` licence branches | DDFacet, killMS | 0.9 s, 1.8 s | – | `GPLv2+` in PKG-INFO |
| 2026-10-30 | big plan U3: new `TestClassMSSelection` (pytest) | 3-row MS | 0.5-0.8 s | 106 MB | fails before, passes after |
| 2026-10-30 | big plan U3: `nosetests DDFacet.Tests.FastUnitTests` | 35 / 36 tests | 19.4 s / 17.9 s | 351 MB | OK / OK |
| 2026-10-30 | big plan U3: `DDF.py` dirty, default field 0 | LUNO slice copy, 128 px | 5.4 s (before), 2.2 s (after) | 296 / 279 MB | exit 1 both; new message after |
| 2026-10-30 | big plan U3: `DDF.py` dirty, `//F1` and `--Selection-Field 1` | same | 6.7 s, 6.6 s | 445 MB | exit 0 |
| 2026-10-30 | big plan U3: `DDF.py` Hogbom 3×3 facets, synthetic point source | slice geometry, 2048 ch, 512 px | 101.7 s | 8.9 GB | diverges to inf; CPU 299 % |
| 2026-10-30 | big plan U3: same, UVW ×30 | same | 104.2 s | 9.0 GB | diverges (8.3e15 Jy) |
| 2026-10-30 | big plan U3: same, 1 facet | same | 273.1 s | 21.5 GB | converges; CPU 71 % |
| 2026-10-30 | big plan U3: rang worktree venv (`uv venv -p 3.14` + editable install) | worktree | 61.7 s | 501 MB |  |
| 2026-10-30 | big plan U3: `flock ... bash tools/check-all.sh` | worktree at 6e7444b | 259.0 s; lock wait under 1 s | 1.58 GB | **FAIL**, not from U3: see below |
| 2026-10-30 | big plan U3: issue #75 snippet check (`field_snippet_check.sh`) | slice copy, 2 `DDF.py` runs | under 30 s | – | exit 0, then exit 1 as reported |
| 2026-10-30 | big plan E2: `docker build` of `tools/ms-reader` (`rang-ms-reader:local`), first try | Dockerfile | 0 s | — | started with `&` inside `wsl -e bash -lc`; died with the shell, empty log |
| 2026-10-30 | big plan E2: same, as a background tool run | Dockerfile | 28.3 s | 53 MB | python-casacore 3.8.1, NumPy 2.5.3 |
| 2026-10-30 | big plan E2: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin casacure` | worktree | 36.2 s | — | builds the extension |
| 2026-10-30 | big plan E2: `git clone` casacure | GitHub | 1.5 s | — | 4.7 MB, 240 commits |
| 2026-10-30 | big plan E2: casacure probe of the three MSs | 3 MSs | < 1 s | — | before the protocol (see the header) |
| 2026-10-30 | big plan E2: `eval_casacure.py reads` (R1, R2, R4) | oracle `-01`, 173 columns | 1.86 s | 285 MB | casacure reads 0.26 s in process; full columns 97 ms (`core_ms` 105 ms) |
| 2026-10-30 | big plan E2: container `describe`, `bigendian`, `taql` ×2 | 3 MSs | 0.99, 1.50, 0.77, 0.77 s | 31 MB | container start included |
| 2026-10-30 | big plan E2: casacure `describe`, `compare-describe` | 3 MSs | 0.09, 0.17 s | 43, 38 MB |  |
| 2026-10-30 | big plan E2: `eval_casacure.py bigendian` (R6) | 2 big-endian copies | 4.88 s | 276 MB | casacure and `core_ms` |
| 2026-10-30 | big plan E2: TaQL host / container, three rounds (scripts fixed between) | ms0, ms1 | 0.16–0.80 s / 0.61–1.86 s | 300–320 MB / 31 MB |  |
| 2026-10-30 | big plan E2: `eval_casacure.py write` W1(a, b) | fixture columns | 0.53 s | 226 MB |  |
| 2026-10-30 | big plan E2: `inplace` W4, `caltable` W5 | 2 copies; synthetic G | 0.55, 0.16 s | 221, 45 MB |  |
| 2026-10-30 | big plan E2: container read-backs (`oracle_ms_columns.py` ×5, `putflag`, `info`) | written tables | 0.54–1.27 s each | 30–31 MB | W1(b), W1(c) read-backs fail (casacore cannot open them) |
| 2026-10-30 | big plan E2: `write` variants c, d (post hoc) | fixture columns | 0.50, 0.59 s | 172 MB |  |
| 2026-10-30 | big plan E2: `eval_casacure_tiled_reference.py` (container) | — | 2.84 s | 30 MB |  |
| 2026-10-30 | big plan E2: `verify-writes` | `-04` | 1.07, 0.69 s | 433–451 MB |  |
| 2026-10-30 | big plan E2: `measures-cases` + container `measures` | 30 cases | 0.78 s | 31 MB |  |
| 2026-10-30 | big plan E2: `measures` (casacure, astropy) | 30 cases | 1.08 s | 170 MB |  |
| 2026-10-30 | big plan E2: `uvw` | LUNO, fixture | 0.93, 0.87 s | 169 MB | plus one scratch variant (CIRS/ERA and J2000/GMST) |
| 2026-10-30 | big plan E2: `cargo +1.93 fetch` + `cargo +1.93 build --release` of `examples/casacure_rs` | crate + 13 dependencies | 44.3 s | 499 MB | first build; rebuild 0.5 s; fmt and clippy clean |
| 2026-10-30 | big plan E2: `eval-casacure-rs` (R3) | 15 tables | 0.46 s | 128 MB |  |
| 2026-10-30 | big plan E2: copy MSs and oracle to the Windows scratchpad | 257 MB | 2.9 s | — |  |
| 2026-10-30 | big plan E2: Windows `uv venv` + `uv pip install casacure==3.8.35 numpy` | PyPI | failed, then 3.1 s | — | uv cache "too many temporary files"; retried with `UV_CACHE_DIR=~/Build/cache/uv` |
| 2026-10-30 | big plan E2: Windows `eval_casacure.py reads --no-core` (P1) | local copies | 1.17 s | 249 MB | 0.29 s in process |
| 2026-10-30 | big plan E2: same, in place over `\\wsl.localhost` | WSL outputs | 15.1 s | — | hashing over 9P dominates |
| 2026-10-30 | big plan E2: Windows `cargo +1.93 build --release` (P2) | crate | 17 s (fail); 13.1 s | — | fails without `date` on PATH (`celestial-eop-data` build script); passes with Git `usr\bin` on PATH |
| 2026-10-30 | big plan E2: Windows `eval-casacure-rs` + compare | 15 tables | 0.45 s | — |  |
| 2026-10-30 | big plan E2: performance runs (section 5), 5 repeats × 8 runs | LUNO, fixture | about 1 min | see the table |  |
| 2026-10-30 | big plan E2: `eval_casacure_robustness.py` | LUNO, fixture | 0.81, 0.79 s | 69, 72 MB | 8 child processes each |
| 2026-10-30 | big plan E2: casacure `cargo test --workspace --release` (stable 1.99.1) | clone | 87.1 s | 987 MB | 323 passed |
| 2026-10-30 | big plan E2: casacure `cargo +1.93 build -p casacure --release` | clone | 18.2 s | 498 MB |  |
| 2026-10-30 | big plan E2: casacure `maturin build` (for 3.14 by mistake, then 3.12) | clone | 25.2, 42.0 s | 517, 505 MB |  |
| 2026-10-30 | big plan E2: casacure `make_fixtures.py` + `pytest tests/` | clone | 28.6 s | 460 MB | the first attempt failed at collection (wheel for the wrong interpreter) |
| 2026-10-30 | big plan E2: python-casacore `addcols` on a LUNO copy (post hoc) | LUNO copy | < 2 s | — | container |
| 2026-10-30 | big plan E2: `uvw` rerun with the GCRS method (post hoc, after review) | LUNO, fixture | 1.02, 0.96 s | 170 MB | 4.1 and 3.3 mm |
| 2026-10-30 | big plan E2: python-casacore `truncate-after-open` probe (post hoc) | fixture copy | < 2 s | — | container; raises |
| 2026-10-30 | big plan E2: ghcr manifest and config of `tmolteno/killms:v3.15.12` | registry metadata | < 2 s | — | source label |
| 2026-10-30 | big plan E2: `RANG_CHECKALL_LOCKED=1 flock ~/.rang-checkall.lock bash tools/check-all.sh` | repository at `c183430` plus this table's edits | 287 s | 1.64 GB | PASS; pytest 634 passed, 3 skipped in 171 s (`RANG_CHECKALL_LOCKED=1`, because the script takes the same lock itself and would wait on the outer `flock`) |
| 2026-10-30 | big plan E2: `pytest tests/test_casacure_optional.py` | — | 0.52 s | 136 MB | 3 passed |
| 2026-10-30 | big plan A1: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 38.3 s | – |  |
| 2026-10-30 | big plan A1: `maturin develop --release --offline` | – | 0.3 s | – |  |
| 2026-10-30 | big plan A1: `audit_emptied_bins.py run l2` under `/usr/bin/time -v` (MemAvailable 14 GiB) | – | 3 min 12 s | 3.38 GB |  |
| 2026-10-30 | big plan A1: `audit_emptied_bins.py run l1` (MemAvailable 25 GiB) | – | 5 min 24 s | 10.05 GB |  |
| 2026-10-30 | big plan A1: `summarise` (L2 only, then both, without figures) | – | 0.2 s | – |  |
| 2026-10-30 | big plan A1: `uv pip install -e '.[…,plot]'` (matplotlib, public PyPI) | – | 30.3 s | – |  |
| 2026-10-30 | big plan A1: `summarise` with archive and figures | – | 2.1 s | – |  |
| 2026-10-30 | big plan A1: scratch probe: input-FLAG coverage of the static channels by baseline length (both calibrators, labelled) | – | 5.8–7.4 s | 7.3 GB |  |
| 2026-10-30 | big plan A1: scratch probe: the rule that can run before the split against the emptied set, from `bins.npz` | – | about 1 s | – |  |
| 2026-10-30 | big plan A1: `ruff check --fix` / `ruff format` on the script | – | < 1 s | – |  |
| 2026-10-30 | big plan A1: `flock ~/.rang-checkall.lock bash tools/check-all.sh` (first attempt) | – | killed after about 20 min | – |  |
| 2026-10-30 | big plan A1: `bash tools/check-all.sh`, run plainly, once before the commit (`outputs/a1-rfi-audit-20261030-01/check-all.log`) | – | 4 min 15 s (pytest 631 passed, 3 skipped in 2 min 41 s) | 1.66 GB |  |
| 2026-10-30 | big plan P7: `tools/wheel/build.py` | worktree | 32.7 s | – | wheel-only acceptance wheel |
| 2026-10-30 | big plan P7: wheel-only acceptance suite (cargo absent) | archived inputs | about 120 s | – | F 32 s, signal 13 s, notebooks 18 s, trend 17 s; every archived verdict reproduced |
| 2026-10-30 | big plan P7: Windows clone / editable install / maturin develop / full pytest | native Windows, Rust 1.93 MSVC, CPython 3.14 | 7 / 64 / 67 / 153 s | – | 622 passed, 43 skipped, 0 failed |
| 2026-10-30 | big plan P7: golden archive generation (both old backends) | 5965d37 | 19 s | – | identical bytes |
| 2026-10-30 | big plan P7: `bash tools/check-all.sh` | branch, 664 tests | 3 min 9 s | – | PASS |
| 2026-10-30 | big plan DF1: `git clone` ducc (GitLab) + checkout | `ducc0_0_42_0` | 4.2 s | – | read-only reference; deleted at the end |
| 2026-10-30 | big plan DF1: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin ducc0==0.42.0` | worktree | 60.2 s | – |  |
| 2026-10-30 | big plan DF1: `maturin develop --release --offline` | worktree | 0.5 s | – |  |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py export` | LUNO slice MS | 0.30 s | – | nvis 7,377, weight sum 129,363.328125 (study's numbers) |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py synthetic` | 4 cases | 1.6 s | – |  |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py convention` | `wide-0p3rad` | 0.42 s | – | `flip_w=True, divide_by_n=False` 9.2e-13 |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py dft-slice` | slice, 512² | 47.4 s | – | dirty and PSF |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py ducc` | synthetic, 4 ε | 0.86 s | – |  |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py ducc` | slice, 4 ε | 0.29 s | – |  |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py item0` | slice | 48.1 s | – | 680 ducc0 calls for the aliasing prediction |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py kerneldb` (first) | `gridding_kernel.cc` | 0.08 s | – | **failed**: 938 rows, the last row's `}};` not matched; fixed |
| 2026-10-30 | big plan DF1: `oracle_ducc0.py kerneldb` | same | 0.08 s | – | 939 rows, SHA256 `0427f594…` |
| 2026-10-30 | big plan DF1: `cargo build` standalone (first) | `df1-standalone` | 6.5 s | – | **failed**: trait bounds (13 errors); fixed |
| 2026-10-30 | big plan DF1: `cargo test` standalone | same | 32.1 s | – | **1 failed**: wrong expected `good_size_complex` values in the test (181 → 189, 1025 → 1029); test fixed |
| 2026-10-30 | big plan DF1: `cargo test` standalone | same | 39.5 s | – | 7 passed |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py gates` (smoke, labelled) | 2 synthetic cases | 77.7 s | – | includes a core library build; all checks pass |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py gates` | all cases | 33.6 s | – | **pass**; about 28 s was a standalone rebuild (wrapper rewrote its files each process; fixed later) |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py threads` | 1, 2, 4, 8, 16 | 141.0 s | – | identical; 26–30 s per process, the same rebuild |
| 2026-10-30 | big plan DF1: pytest `test_core_wgridder.py` | 6 tests | 37.4 s | – | pass |
| 2026-10-30 | big plan DF1: `cargo clippy -D warnings` standalone | same | 2.8 s | – | **failed**: 6 lints (needless range loops, `chunks_exact`, items after tests, negated comparisons); fixed |
| 2026-10-30 | big plan DF1: `cargo clippy -D warnings`, `rustfmt --check`, `cargo test` | same | 0.3 s, –, 26.8 s | – | clean; 7 passed |
| 2026-10-30 | big plan DF1: pytest `test_core_wgridder.py` without cargo on PATH | 6 tests | 0.7 s | – | **6 errors**: the shell lacked `~/.cargo/bin` (environment, not code); rerun below |
| 2026-10-30 | big plan DF1: pytest `test_core_wgridder.py test_core_grid.py` | 10 tests | 23.9 s | – | pass |
| 2026-10-30 | big plan DF1: `bench_df1.py time` smoke ×3 (labelled) | K `original` | 0.64 s / 28.5 s / 0.24 s | – | the 28.5 s was the rebuild; fixed (`_write_if_changed`), then 0.11 s per call |
| 2026-10-30 | big plan DF1: `bench_df1.py bench` | K six arms, 1/4/16 threads, 2 repeats | 35.0 s | – | table above |
| 2026-10-30 | big plan DF1: `bench_df1.py bench --single --epsilon 1e-4` | K six arms, 1/16 | 4.0 s | – |  |
| 2026-10-30 | big plan DF1: `bench_df1.py bench --tile 4/16/41` | K `original` | 3.9 / 9.1 / 18.4 s | – |  |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py science` + `run_core_gridder.py` | task C, 15 jobs | 7.9 s | – | driver criteria pass |
| 2026-10-30 | big plan DF1: `compare_core_gridder.py` (first) | C images | 0.26 s | – | **failed**: wrong candidate path (`c-run` instead of `c-run/images`); rerun 0.36 s |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py science` + `run_core_imaging.py` | task I | 8.4 s | – | exit 1: comparisons fail (reported above) |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py science` + `bench_p2_gridder.py k-replay` | task K | 0.15 s | – | **failed**: `outputs/core-k-20261030-01/fetch/result.json` no longer on the host |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py kpixels` | K six arms | 2.7 s | – |  |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py gates` / `threads` (final code) | all | 1.1 s / 2.5 s | – | all outputs identical to the first runs |
| 2026-10-30 | big plan DF1: `bash tools/check-all.sh` (takes the host lock itself) | worktree at `d682714` plus the uncommitted examples/research edits | 283.5 s | – | **PASS**: root 23 and core 60 Rust tests, clippy, fmt, extension build, ruff, format, diff check; pytest 637 passed, 3 skipped in 176.2 s; load 5–9; log `logs/check-all.log` |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py fitscheck` (post hoc) | slice uvw, w ×±100 | 12.8 s | – | `fits_image` and padded w-stacking agree to 5.3e-5, same peak pixel |
| 2026-10-30 | big plan DF1: probes (scratch scripts, not wrapped in `time`) | wide case, single rows, border and corner pixels | seconds each | – | edge difference scales with ε; not rounding |
| 2026-10-30 | big plan DF1: `cargo build` of a mirrored-tap prototype (scratch crate `core/target/df1-mirror`, deleted) | `wgridder.rs` copy | about 40 s (not wrapped) | – | mirrored taps change the edge difference only 1.7e-10 → 1.4e-10; not adopted |
| 2026-10-30 | big plan DF1: `bench_df1.py bench --impls ducc,wgrid` with `OMP_NUM_THREADS` unset (post hoc) | K six arms, 1/4/16 | 6.6 s | – | ducc0 0.039 s per image at 4 threads, 0.059 s at 16 |
| 2026-10-30 | big plan DF1: same, `--tile 41` | K `original` × 41 | 19.3 s | – | ducc0 2.35 / 0.69 / 0.38 s at 1 / 4 / 16 threads |
| 2026-10-30 | big plan DF1: `compare_core_wgridder.py summary`; ruff check, format check, `git diff --check` on the later edits | outputs, examples | under 1 s each | – | clean; result file with repository-relative paths |
| 2026-10-30 | big plan L1-M: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 27.5 s | – |  |
| 2026-10-30 | big plan L1-M: `maturin develop --release --offline` | – | 0.3 s | 38 MB |  |
| 2026-10-30 | big plan L1-M: GitHub API (commit of the lsm, master) and `curl` of the lsm, LICENSE and master copy into `outputs/l1m-20261030-00-fieldmodel` | – | about 3 s | – |  |
| 2026-10-30 | big plan L1-M: download and unpack of the astro-tigger-lsm 1.8.0 wheel (PyPI, SHA256 `44e8516b…`) into the scratchpad, read only | – | about 2 s | – |  |
| 2026-10-30 | big plan L1-M: `curl` of CARACal's `crosscal_worker.py`, `crosscal_schema.yml`, `southern_calibrators.txt`, tree listing | – | about 3 s | – |  |
| 2026-10-30 | big plan L1-M: probe 1: phase centre, stored model vs A0, predictor sign and speed (all stations) | – | 10.9 s | 9.3 GB |  |
| 2026-10-30 | big plan L1-M: probe 2: lsm content and weights (stations 0–11) | – | 1.6 s | 0.45 GB |  |
| 2026-10-30 | big plan L1-M: **L1 precondition** unedited (`-00-precondition`) | – | 1 min 23 s | 568 MB |  |
| 2026-10-30 | big plan L1-M: probe 3: DFT check, PA bound, first ceiling (stations 0–11) | – | 38.5 s | 1.2 GB |  |
| 2026-10-30 | big plan L1-M: probe 4: stored − A0 structure (stations 0–11, then all) | – | about 12 s each | 7.1 GB |  |
| 2026-10-30 | big plan L1-M: probes 5–7: least-squares decomposition of the stored model onto the lsm | – | 9.5–12.8 s each | 7.1 GB |  |
| 2026-10-30 | big plan L1-M: probe 8: model-swap ceilings (stations 0–11; every other station) | – | 22.2 s; 2 min 9 s | 1.2 GB; 6.4 GB |  |
| 2026-10-30 | big plan L1-M: `fetch_l1m.py` (file present, hash verified) and the three four-station smokes (`-00-smoke-{stored,point,field}`, labelled) | – | 22.8 s, 23.3 s, 25.7 s | 0.87 GB each |  |
| 2026-10-30 | big plan L1-M: `check_l1m.py` on the smokes (`-00-smoke-check`, labelled) | – | about 15 s | 0.2 GB |  |
| 2026-10-30 | big plan L1-M: the new tests from the scratchpad (`pytest`, 25 then 26 tests) | – | 0.3–1.0 s | 70 MB |  |
| 2026-10-30 | big plan L1-M: **frozen stored run `-01-stored`** (`run_l1m.py` under `time -v`; MemAvailable 23 GiB, load 6) | – | **13 min 02 s** | **10.57 GB** |  |
| 2026-10-30 | big plan L1-M: frozen point run `-02-point` | – | 24 s | – |  |
| 2026-10-30 | big plan L1-M: targeted tests after amendment 2 (`test_lsm`, `test_core_campaign_fieldmodel`, `test_core_campaign_array`) | – | 0.2 s | – |  |
| 2026-10-30 | big plan L1-M: **frozen point run `-02b-point`** (MemAvailable 28 GiB, load 3–6) | – | **11 min 57 s** | **10.64 GB** |  |
| 2026-10-30 | big plan L1-M: **frozen field run `-03-field`** (MemAvailable 29 GiB) | – | **14 min 36 s** | **10.57 GB** |  |
| 2026-10-30 | big plan L1-M: `check_l1m.py` (`-04-check`) | – | 12.7 s | 0.21 GB |  |
| 2026-10-30 | big plan L1-M: `archive_l1m.py` | – | 0.1 s | 41 MB |  |
| 2026-10-30 | big plan L1-M: `bash tools/check-all.sh` (plain; it takes the host lock itself), once before the final commit (`outputs/l1m-20261030-check-all.log`) | – | 3 min 31 s (pytest 657 passed, 3 skipped in 1 min 58 s) | 1.65 GB |  |
| 2026-10-30 | big plan O-CASA: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` | worktree `o-casa`, public PyPI | 28.7 s | 638 MB |  |
| 2026-10-30 | big plan O-CASA: KERN-10 probes (apt versions, PyPI closure of casatools/casatasks, casalite deb listing), scratch | `ubuntu:24.04@sha256:fe815609…` + `ppa:kernsuite/kern-10` | ~1–3 min each | – |  |
| 2026-10-30 | big plan O-CASA: `build.sh` first image | Dockerfile + `requirements.lock` with the casatools `manylinux_2_34` wheel | 170.7 s | 53 MB (client) |  |
| 2026-10-30 | big plan O-CASA: `build.sh` final image | same with the `manylinux_2_28` wheel; apt layer cached | 56.1 s | – |  |
| 2026-10-30 | big plan O-CASA: labelled smoke `run.sh` ×6 | `-00-smoke` … `-00-smoke-f` | 5–90 s each | ≤ 521 MB |  |
| 2026-10-30 | big plan O-CASA: **`run.sh` `-01`** under `/usr/bin/time -v` | archived slice + solve inputs + `work.ms`, code `7162468` | 47.4 s | 521 MB |  |
| 2026-10-30 | big plan O-CASA: **`run.sh` `-02`** | same | 44.9 s | 521 MB |  |
| 2026-10-30 | big plan O-CASA: post-hoc WSClean `-j 1` ×2 (`posthoc.sh`, `-03-wsclean-j1`) | copy of `-01`'s `c.ms` | 0.91 s, 0.92 s | 77 MB |  |
| 2026-10-30 | big plan O-CASA: post-hoc arms E, F (`posthoc.sh`, `-04-arm-e`, `-05-arm-f`), solve + apply | copies of `-01`'s `work.ms` | 1.8 + 1.1 s each | 320 MB |  |
| 2026-10-30 | big plan O-CASA: `archive.py` | `-01`, `-02`, `-00-build2/image.json`, `-03`/`-04`/`-05` | < 1 s | – |  |
| 2026-10-30 | big plan O-CASA: `bash tools/check-all.sh`, once before the final commit | branch at `6ef269d` minus the commit itself (log `outputs/o-casa-20261030-01.check-all.log`) | 404.7 s (pytest 645 passed, 4 skipped in 120.3 s) | 1.53 GB |  |
| 2026-10-30 | big plan O-CASA: solve-c (setjy, K, G, B) | – |  | – |  |
| 2026-10-30 | big plan O-CASA: apply-c | – |  | – |  |
| 2026-10-30 | big plan O-CASA: solve-ch / restore / apply | – |  | – |  |
| 2026-10-30 | big plan O-CASA: solve-sh / restore / apply | – |  | – |  |
| 2026-10-30 | big plan O-CASA: flagdata tfcrop / rflag | – |  | – |  |
| 2026-10-30 | big plan O-CASA: setjy SR2016 / PB2010 | – |  | – |  |
| 2026-10-30 | big plan O-CASA: WSClean (`-j 4`) | – |  | – |  |
| 2026-10-30 | big plan O-CASA: summarize / compare (host) | – |  | – |  |
| 2026-10-30 | big plan P9: WSL: `uv venv` + editable install + `maturin develop --release --offline` | – | 60 s | – |  |
| 2026-10-30 | big plan P9: identity suite `before` at `f36ff80` (20 cases) | – | 6.8 s | – | outputs above |
| 2026-10-30 | big plan P9: identity suite `wrapper` (thin wrappers) | – | 5.7 s | – | identical to `before` |
| 2026-10-30 | big plan P9: identity suite `cli`, `cli-final` (`517e07b`), `cli-head` (`ed3e18c`) through `rang-core STAGE VERB` | – | 5.5 s, 7.9 s, 6.5 s | – | identical to `before` |
| 2026-10-30 | big plan P9: WSL: `rang-core check --all` at `902a74d` | – | 206 s (pytest 126 s) | – | PASS, 681 passed, 2 skipped |
| 2026-10-30 | big plan P9: thread caps, flags comparator, 5 pairs | – | 0.45–0.52 s each | – | 0.33–0.39 vs 1.15–1.18 user CPU-s |
| 2026-10-30 | big plan P9: bench smokes: P2 `bench` (one label, two runs), P1 `sweep` (one round) | – | 1.2 s, 1.8 s | – | hash-equal |
| 2026-10-30 | big plan P9: Windows: clone over `\\wsl.localhost` | – | 8.1 s | – | first attempt refused (`safe.directory`) |
| 2026-10-30 | big plan P9: Windows: `uv venv` + editable install (builds the extension) | – | 60.6 s | – |  |
| 2026-10-30 | big plan P9: Windows: `rang-core.exe check --all` at `902a74d` | – | 212 s | – | FAIL on ext-build only (launcher in use) |
| 2026-10-30 | big plan P9: Windows: `rang-core.exe check --all` at `252c823`; `python -m rangtoy.check --python` | – | 113 s; 105 s | – | FAIL on ext-build only (uv cache) |
| 2026-10-30 | big plan P9: Windows: `python -m rangtoy.check --only ext-build`; `rang-core.exe check --all` at `ed3e18c` | – | 1.9 s; 106 s | – | PASS, 640 passed, 44 skipped |
| 2026-10-30 | big plan P9: WSL: `bash tools/check-all.sh` at `ed3e18c` + report | – | 227 s (pytest 140 s) | – | PASS, 682 passed, 2 skipped |
| 2026-10-30 | big plan P9: identity `cli-head2` (`-m`) and `console` (`.venv/bin/rang-core`), final CLI | – | about 7 s each | – | identical to `before` |
| 2026-10-30 | big plan P9: legacy cab path `rang-core compare` on 7 real-archive cases | – | about 1 s | – | receipts minus `comparator` equal `before` |
| 2026-10-30 | big plan P9: WSL: `bash tools/check-all.sh`, after the review fixes | – | 157 s (pytest 150 s) | – | PASS at `00c4be2`, 683 passed, 2 skipped |
| 2026-10-30 | big plan C1: `uv venv -p /usr/bin/python3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin` (public PyPI) | – | 45.2 s | 0.93 GB |  |
| 2026-10-30 | big plan C1: `maturin develop --release --offline` | – | 0.3 s | 37 MB |  |
| 2026-10-30 | big plan C1: probe 1 (closure SNR and weight scale, stations 0–11), run twice (scratch, then archived) | – | 12.1 s; 12.9 s | 0.54 GB |  |
| 2026-10-30 | big plan C1: standalone crate: rustfmt, `cargo test`, clippy `-D warnings`, build | – | 9.0 s | 0.29 GB |  |
| 2026-10-30 | big plan C1: `pytest tests/test_core_closure.py` | – | 3.6 s | 0.30 GB |  |
| 2026-10-30 | big plan C1: **L1 precondition** unedited (`-00-precondition`) | – | 9.9 s | 0.35 GB |  |
| 2026-10-30 | big plan C1: four-station smoke (`-00-smoke-4`, labelled) | – | 22.1 s | 0.87 GB |  |
| 2026-10-30 | big plan C1: R²_add debug on the four-station data (scratch) | – | about 3 s | 0.3 GB |  |
| 2026-10-30 | big plan C1: twelve-station smoke (`-00-smoke-12`, labelled) | – | 1 min 06 s | 1.34 GB |  |
| 2026-10-30 | big plan C1: `check_c1.py` and `archive_c1.py` on the smoke (`-00-smoke-check`, labelled) | – | 3.1 s | 55 MB |  |
| 2026-10-30 | big plan C1: targeted pytest (both C1 test files) | – | 0.4 s | 0.3 GB |  |
| 2026-10-30 | big plan C1: **frozen run `-01`** (`run_c1.py` under `time -v`; MemAvailable 27.5 GiB, load 1–2) | – | **19 min 48 s** | **10.9 GB** |  |
| 2026-10-30 | big plan C1: `check_c1.py` (`-02-check`) | – | 8.8 s | 0.21 GB |  |
| 2026-10-30 | big plan C1: `archive_c1.py` | – | 0.1 s | 40 MB |  |
| 2026-10-30 | big plan C1: `bash tools/check-all.sh` (plain; it takes the host lock itself), once before the final commit (`outputs/c1-20261030-check-all.log`) | – | 4 min 18 s (pytest 701 passed, 5 skipped in 2 min 06 s) | 1.66 GB |  |
| 2026-10-30 | big plan C1: post-hoc probe 2, the split-half null (`-03-posthoc`, labelled; MemAvailable 28 GiB) | – | 2 min 42 s | 9.0 GB |  |
| 2026-10-30 | big plan C1: `bash tools/check-all.sh` (plain), again before the commit of the post-hoc text (`outputs/c1-20261030-check-all-2.log`) | – | 1 min 41 s (pytest 701 passed, 5 skipped in 1 min 36 s) | 1.62 GB |  |
| 2026-10-30 | big plan E3: `git clone --depth 1 --branch v3.8.1 casacore` | 43 MB | 17.7 s | – | format reference, `~/Build/tmp/20261030-e3/casacore-src` |
| 2026-10-30 | big plan E3: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin casacure==3.8.35` | worktree | 41.4 s | – |  |
| 2026-10-30 | big plan E3: determinism inventory, python-casacore 3.8.1 in `rang-ms-reader:local` | 19 cases × 2 copies | 4.2 s | – | container included |
| 2026-10-30 | big plan E3: `cargo +1.93 test` (core, 85 tests, fixture set) | `core/` | 35.8 s | – | build included; 0.8 s of tests |
| 2026-10-30 | big plan E3: `maturin develop --release --offline` (with the binding lines) | extension | 31–43 s | – |  |
| 2026-10-30 | big plan E3: `pytest tests/test_core_ms_write.py tests/test_core_ms.py` | fixture, LUNO | 4.5 s | – | 9 passed, 4 skipped (before the oracle run) |
| 2026-10-30 | big plan E3: `oracle_ms_write.py write` (run `-01`) | 24 cases | 2.7 s | – | container included |
| 2026-10-30 | big plan E3: `oracle_ms_write.py scale-build` / `scale-write` | 2 tables, 342 M flags | 0.6 s / 2.3 s | – | container; casacore `putcol` 0.056 s and 0.089 s |
| 2026-10-30 | big plan E3: `check_ms_writer.py cases` (`-02`) | 24 cases | 2.1 s | – |  |
| 2026-10-30 | big plan E3: `check_ms_writer.py readback` | 48 tables | 6.3 s | – | container 3.4 s |
| 2026-10-30 | big plan E3: `check_ms_writer.py roundtrip` | 41 tables | 3.4 s | – | casacore container 1.1 s, read-back container 1.0 s |
| 2026-10-30 | big plan E3: `check_ms_writer.py reader` | task E oracle | 0.9 s | – |  |
| 2026-10-30 | big plan E3: `check_ms_writer.py addcols` | 6 columns | 4.3 s | – | 6 containers |
| 2026-10-30 | big plan E3: `check_ms_writer.py locks` | fixture copies | 22.2 s | – | includes the 12 s and 8 s holds |
| 2026-10-30 | big plan E3: `check_ms_writer.py serialisation` | 41 tables | 0.07 s | – |  |
| 2026-10-30 | big plan E3: `check_ms_writer.py scale` | 2 × 342 M flags | 0.7 s | – | peak RSS 460 MB (input 342 MB) |
| 2026-10-30 | big plan E3: `check_ms_writer.py locks` post hoc (`-03`) | fixture copies | 22.4 s | – |  |
| 2026-10-30 | big plan E3: `check_ms_writer.py scale` post hoc (`-04`) | 2 × 342 M flags | 0.7 s | – | peak reset per table |
| 2026-10-30 | big plan E3: `oracle_ms_write.py write` post hoc (`-05`) | 24 cases | 2.9 s | – | container; padding comparison with `-01` |
| 2026-10-30 | big plan E3: `bash tools/check-all.sh` (with the wiring diff of the appendix present) | repo | 3.5 min | – | PASS: root 23, core 85 Rust tests; pytest 661 passed, 3 skipped (98 s); log `outputs/e3-20261030-02/check-all.log` |
| 2026-10-30 | big plan FS1: oracle_setjy.py (docker) | run fs1-20261030-01 | 166.1 s | 295 MB | 114 arrays |
| 2026-10-30 | big plan FS1: oracle_setjy.py --dense-1934 | fs1-20261030-03 | 29.8 s | 282 MB | 303 SPWs |
| 2026-10-30 | big plan FS1: oracle_setjy.py rerun | fs1-20261030-04 | 146.2 s | 293 MB | bit-identical to 01 |
| 2026-10-30 | big plan FS1: oracle_setjy.py --reread-ocasa | fs1-20261030-05/-06 | 1.8 / 1.6 s | 351 MB | 06 is evidence |
| 2026-10-30 | big plan FS1: uv venv + install | worktree | 63.4 s | 891 MB | |
| 2026-10-30 | big plan FS1: check_fluxstd.py | 01,03,04,06,O-CASA | 0.1 s | 46 MB | all acceptance true |
| 2026-10-30 | big plan FS1: bash tools/check-all.sh | eb88550 / 078eb4f | 333.5 / 214.8 s | 1.67 / 1.59 GB | PASS, 698 passed 5 skipped |
| 2026-10-30 | big plan L4: `examples/verdict_tables.py --check` | 11 archives | 0.04 s | 20 MB | stdlib |
| 2026-10-30 | big plan L4: `bash tools/check-all.sh` | branch l4-verdict | 8 min 25 s incl. lock wait | 1.6 GB | PASS, 726 passed 5 skipped (pytest 150.6 s) |
| 2026-10-30 | big plan P11: venv (uv) and `maturin develop --release --offline` | – | about 2 min | – |  |
| 2026-10-30 | big plan P11: suite `-01` under coverage, base | – | 134 s (steps) | – |  |
| 2026-10-30 | big plan P11: suite `-01b` (`bench f`), base | – | 36 s | – |  |
| 2026-10-30 | big plan P11: suite `-01r`, base repeat | – | 164 s | – |  |
| 2026-10-30 | big plan P11: suite `-02`, extracts, frozen present | – | 169 s | – |  |
| 2026-10-30 | big plan P11: suite `-02b` (phase 3c-a, `bench f`) | – | 41 s | – |  |
| 2026-10-30 | big plan P11: suite `-03`, after the move | – | 174 s | – |  |
| 2026-10-30 | big plan P11: targeted pytest (new live copies) | – | 2.4 s | – |  |
| 2026-10-30 | big plan P11: targeted pytest (rewired tests, notebooks) | – | 23 s | – |  |
| 2026-10-30 | big plan P11: pytest collect-only at the base (temporary worktree, removed) | – | 2.4 s | – |  |
| 2026-10-30 | big plan P11: `bash tools/check-all.sh` at `61e3b26` | – | 482 s (pytest 136 s) | – |  |
| 2026-10-30 | big plan P11: suite `-04` at `a04766d` | – | 170 s (steps) | – |  |
| 2026-10-30 | big plan P11: `archive` verbs and `imaging legacy-archive` on `-01r` and `-04` | – | about 10 s | – |  |
| 2026-10-30 | big plan P11: `bash tools/check-all.sh` at the final tree | – | 196 s (pytest 106 s) | – |  |
| 2026-10-30 | big plan DF2a: `git clone` ducc (GitLab) + checkout | `ducc0_0_42_0` | 3.2 s | – | read-only reference; deleted at the end |
| 2026-10-30 | big plan DF2a: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin ducc0==0.42.0` | worktree | 45.2 s | – |  |
| 2026-10-30 | big plan DF2a: `maturin develop --release --offline` | worktree | 43.4 s | – |  |
| 2026-10-30 | big plan DF2a: `perf record` of DF1 (labelled) | K × 41, one thread | 7.7 s (not wrapped) | – | **inconclusive**: perf could not resolve the cdylib's symbols; replaced by scratch experiments |
| 2026-10-30 | big plan DF2a: `bench_df2.py refs` (DF1 code) | gate cases, K, K × 41, array | 19.8 s | – | 55 arrays; 20 gated hashes equal DF1's archive |
| 2026-10-30 | big plan DF2a: `bench_df2.py bench` DF1 baseline | K / K × 41 / array, 1/4/16, 3 repeats | 15.0 / 46.8 / 254.9 s | – | interleaved with ducc0 |
| 2026-10-30 | big plan DF2a: `cargo build` standalone (first, step c) | `df1-standalone` | 0.2 s | – | **failed**: 5 errors (closures capturing raw pointers); fixed |
| 2026-10-30 | big plan DF2a: `cargo build` + `cargo test` standalone (per step, 9 builds) | same | 28–41 s + 36–44 s | – | 7 passed each time |
| 2026-10-30 | big plan DF2a: `bench_df2.py compare` (first) | step c | 24.0 s | – | **failed**: summary key error in the script (zero-data counters); fixed |
| 2026-10-30 | big plan DF2a: probes (scratch scripts, labelled) | edge pixels per border width, PSF identity, K plans | seconds each | – |  |
| 2026-10-30 | big plan DF2a: `bench_df2.py bench` quick (wgrid, 1 repeat) ×8 steps | K / K × 41 / array, 1/4/16 | 2.4–5.5 / 4.3–19.9 / 19.0–61.9 s | – | table "Per step" |
| 2026-10-30 | big plan DF2a: scratch experiment crates (labelled) ×10 | K × 41, array, one thread | 40–80 s each | – | taps/accumulation split, FMA, AVX-512, store forwarding, split loops, even/odd |
| 2026-10-30 | big plan DF2a: `cargo rustc --emit asm` (scratch, labelled) | experiment crate | ~40 s ×2 | – | accumulation found unvectorised |
| 2026-10-30 | big plan DF2a: `compare_core_wgridder.py gates` ×4 | all cases | 7.0–7.4 s | – | pass every time |
| 2026-10-30 | big plan DF2a: `compare_core_wgridder.py threads` ×4 | 1, 2, 4, 8, 16 | 13.3–20.0 s | – | identical every time |
| 2026-10-30 | big plan DF2a: `bench_df2.py compare` ×6 | all reference outputs | 8.4–12.9 s | – |  |
| 2026-10-30 | big plan DF2a: `compare_core_wgridder.py hashes` per SIMD level ×4 runs | gate cases | 2.1–2.6 s each | – | identical at every level |
| 2026-10-30 | big plan DF2a: plane-group experiment (`groups.sh`) | K / K × 41 / array, G 1–8, 1/16 | about 4 min (not wrapped) | – | table "(a)" |
| 2026-10-30 | big plan DF2a: `cargo clippy -D warnings` standalone (first) | same | 2.7 s | – | **failed**: 2 lints (`as_deref_mut` on a reference); fixed, clean |
| 2026-10-30 | big plan DF2a: pytest `test_core_wgridder.py test_core_grid.py` (first) | 11 tests | 39.2 s | – | **1 failed**: the new test asked for f32 at ε 1e-7 (no kernel); test fixed |
| 2026-10-30 | big plan DF2a: pytest same | 11 tests | 0.4 s | – | pass |
| 2026-10-30 | big plan DF2a: `bench_df2.py edge` (first) | 2 cases × 4 ε | 5.9 s | – | **failed**: ducc0 called with its default `do_wgridding=False`; fixed |
| 2026-10-30 | big plan DF2a: `bench_df2.py edge` | same | 6.8 s | – | table "(f)" |
| 2026-10-30 | big plan DF2a: f32 probe (labelled) | K arms | 0.9 s | – |  |
| 2026-10-30 | big plan DF2a: `bench_df2.py bench` final | K / K × 41 / array / K f32, 3 repeats | 24.0 / 50.2 / 118.1 / 9.0 s | – | load 2–5 |
| 2026-10-30 | big plan DF2a: `bench_df2.py bench` repeat (labelled) | K / K × 41 | 11.4 / 22.4 s | – | load 3.8–4.1 |
| 2026-10-30 | big plan DF2a: `bench_df2.py summary` | both runs | < 1 s | – | `research/results/df2-wgridder-speed.json` |
| 2026-10-30 | big plan DF2a: DF2a against DF1 over the correction (post-hoc probe, scratch script) | 0.3 rad cases, f64 ε 1e-7 | 0.8 s | – | flat: 1.8e-14 border and inside (`df2-vs-df1-correction.json`) |
| 2026-10-30 | big plan DF2a: `bash tools/check-all.sh` (takes the host lock itself; wall from timestamps, not wrapped) | worktree at `7240935` | 293.1 s | – | **PASS**: root 23 and core 74 Rust tests, clippy, fmt, extension build, ruff, format, diff check; pytest 656 passed, 4 skipped in 96.2 s; log `outputs/df2-20261030-02/logs/check-all.log` |
| 2026-10-30 | big plan PC1: venv at the worktree (`uv venv`, `uv pip install`, `maturin develop --release --offline`) | – | about 2 min | – |  |
| 2026-10-30 | big plan PC1: `precondition_luno_array.py` at `f6d6a96` (`-01-l1`) | – | 9.3 s | 349 MB | reproduces: image-only fail |
| 2026-10-30 | big plan PC1: `precondition_luno_1830.py` at `f6d6a96` (`-01-l2`) | – | 6.2 s | 150 MB | reproduces: `ValueError` |
| 2026-10-30 | big plan PC1: bisect worktrees and venvs, four commits | – | about 30 s each | – | `uv` and cargo caches warm |
| 2026-10-30 | big plan PC1: bisect runs `-02` to `-05` | – | 1.5–1.8 s each | 120–126 MB | harness failure: no `cargo` on `PATH` for the pre-P7 ctypes build |
| 2026-10-30 | big plan PC1: L1 precondition at `4584936` (`-06`) | – | 47.9 s | 309 MB | pass |
| 2026-10-30 | big plan PC1: L1 precondition at `cbf9003` (`-07`) | – | 33.7 s | 622 MB | fail, image-only |
| 2026-10-30 | big plan PC1: L2 precondition at `a279d34` (`-08`) | – | 34.9 s | 626 MB | pass |
| 2026-10-30 | big plan PC1: L2 precondition at `29d67b4` (`-09`) | – | 28.9 s | 627 MB | fail, `ValueError` |
| 2026-10-30 | big plan PC1: L1 precondition with the fix (`-10`) | – | 8.7 s | 333 MB | pass |
| 2026-10-30 | big plan PC1: L2 precondition with the fix (`-11`) | – | 8.8 s | 310 MB | pass |
| 2026-10-30 | big plan PC1: `check_c1.py` against the new precondition (`-12`) | – | 4.3 s | 209 MB | all criteria pass |
| 2026-10-30 | big plan PC1: `check_l1m.py` against the new precondition (`-13`) | – | 12.4 s | 209 MB | all criteria pass |
| 2026-10-30 | big plan PC1: `precondition_luno_campaign.py` (`-14`) | – | 1.7 s | 150 MB | all pass |
| 2026-10-30 | big plan PC1: pytest, the two new tests | – | 17.7 s | – | 2 passed |
| 2026-10-30 | big plan PC1: `bash tools/check-all.sh` (`-15-check-all.log`) | – | 4 min 44 s | 1.9 GB | PASS: 106 Rust tests, clippy, fmt, ruff, 599 passed and 5 skipped in pytest |
| 2026-10-30 | big plan PC1: `bash tools/check-all.sh` plain, after the report fixes (`-16-check-all.log`) | – | 2 min 0 s | – | PASS: 599 passed and 5 skipped in pytest |
| 2026-10-30 | CLEAN theory: `cargo test --release --manifest-path core/Cargo.toml clean::` | core crate, 5 new tests | 63 s (build; tests 0.00 s) | – | Windows workstation, native; [clean-theory.md](clean-theory.md) |
| 2026-10-30 | CLEAN theory: `clean_theory` example, four MeerKAT configurations, E1-E6 | 64 antennas; 2,016 and 26,208 visibilities; 64² grid | 68.8 s compute (2 min 54 s with the release build) | – | PSFs 0.02-0.33 s; CG for Q_∞ 3-4 s each; E2 (9,600 CLEAN runs) dominates; `results/clean-theory.json` |
| 2026-10-30 | CLEAN theory: `lake update mathlib && lake exe cache get` | Mathlib v4.33.1, 8,690 cached files | 290 s | – | Windows, first time, clone included; `formal/.lake` ignored |
| 2026-10-30 | CLEAN theory: `lake build` (`Clean.lean` + axiom audit) | `formal/` | 44 s (48.9 s first build) | – | all but 2 s is loading Mathlib |
| 2026-10-30 | CLEAN theory: `python -m rangtoy.check` on native Windows (`.venv\Scripts\python`) | repo at the `clean-theory` branch tip | 321 s (first attempt 228 s) | – | root 23 and core 111 Rust tests, clippy, fmt, extension build, ruff, format, diff check PASS; pytest 537 passed, 31 skipped, **37 failed**, all pre-existing Windows-environment failures in untouched modules (`test_core_closure` builds `core/target/c1-standalone` with an unescaped Windows path in `core_closure.py`; `test_p11_extract`, `test_core_wgridder`, `test_core_grid`, `test_fluxstd`); the first attempt failed earlier because the venv lacked maturin (installed 1.16.0) |
| 2026-10-30 | big plan B1: zip central-directory probe of `MeerKAT_L_band_primary_beam.npz` by HTTP range | – | ~5 s | – |  |
| 2026-10-30 | big plan B1: small arrays + metrics file | – | 9.1 s | 83 MB |  |
| 2026-10-30 | big plan B1: upstream sources, shallow clones | – | – | – |  |
| 2026-10-30 | big plan B1: fixture extract | – | ~3 s | – |  |
| 2026-10-30 | big plan B1: ESO137 metadata probe | – | 74.3 s + 2.2 s | 26 MB / 45 MB |  |
| 2026-10-30 | big plan B1: Python urllib, zip central-directory probe | L-band npz, 6 range reads | ~5 s | – | not timed; member offsets and npy headers |
| 2026-10-30 | big plan B1: Python urllib, small arrays + metrics npz | 4 range reads + 28,235,140 B | 9.1 s | 83 MB | `b1-20261030-01` |
| 2026-10-30 | big plan B1: git shallow clones + wheel | 3 GitLab repos, scikits.fitting 0.7.2 | – | – | not timed; `b1-20261030-02-ska-pointing-src` |
| 2026-10-30 | big plan B1: Python zipfile, fixture extract | `outer_scans.zip` | ~3 s | – | not timed; `b1-20261030-03-fixture` |
| 2026-10-30 | big plan B1: Python urllib, ESO137 S3 listing + `.zarray` probe | 3 stores, 15 MAIN groups | 74.3 s | 26 MB | latency-bound listings |
| 2026-10-30 | big plan B1: core blosc decode, PHASE_DIR / CHAN_FREQ | 5 small chunks | 2.2 s | 45 MB |  |
| 2026-10-30 | big plan B1: uv venv + install, `maturin develop --release --offline` | worktree | 0.35 s (maturin) | 37 MB | extension already built in the checkout's target |
| 2026-10-30 | big plan B1: Python urllib, holography product fetch | 24,320 + 64 range reads, 3.72 GB | 1993.4 s | 6.9 GB | about 1.9 MB/s; RSS is the memmap's resident pages; user 82 s, sys 33 s |
| 2026-10-30 | big plan B1: `examples/b1_baselines.py` G1a, run 1 | fixture, 5 scans | 0.65 s | 226 MB | **failed**: refused a fully flagged reference antenna (upstream keeps it) |
| 2026-10-30 | big plan B1: `examples/b1_baselines.py` G1a, run 2 | fixture | 1.20 s | 221 MB | **G1a failed**: 4.4e-6 rad; current datamodels time stamps |
| 2026-10-30 | big plan B1: `examples/b1_baselines.py` G1a, run 3 | fixture | ~1.2 s | – | pass, 8.9e-16; wall not captured (the run 4 row times the same code) |
| 2026-10-30 | big plan B1: scikits.fitting 0.7.2 oracle | 56 chunk fits | 0.99 s | 87 MB | separate venv; 0.0′ difference |
| 2026-10-30 | big plan B1: EIDOS 1.1.2 probe, three attempts | 3 frequencies | 0.9 s each | 112 MB | **failed**: `recon_par` location; NumPy 2.5.4 refuses `np.sum(generator)` inside EIDOS (an error since 2.4.0); scipy `spline_filter` has no `axes` |
| 2026-10-30 | big plan B1: EIDOS probe, re-expressed reconstruction | 3 frequencies | 1.64 s | 131 MB | 0.2 s per channel |
| 2026-10-30 | big plan B1: `examples/b1_beam_product.py`, smoke | every 20th channel | 1.79 s | 2.93 GB |  |
| 2026-10-30 | big plan B1: `examples/b1_beam_product.py`, full | 82 channels, 815 held-out channels | 23.3 s | 4.17 GB | rerun with the compact archive 23.8 s, 4.17 GB |
| 2026-10-30 | big plan B1: `examples/b1_baselines.py` with G1b, run 4 | fixture + 13 injections × 200 seeds | 55.9 s | 494 MB | baseline 0.37 s, sep-pol 0.38 s, G1b 54.5 s |
| 2026-10-30 | big plan B1: post-hoc EIDOS flip check | 82 channels × 2 flips | 36.1 s | 717 MB | labelled post hoc |
| 2026-10-30 | big plan B1: pytest, the two new test files | 13 tests | 1.6 s | – |  |
| 2026-10-30 | big plan B1: `bash tools/check-all.sh` | worktree | 254.8 s | 1.67 GB | PASS; pytest 739 passed, 5 skipped in 123.9 s; log `outputs/b1-20261030-check-all.log` |
| 2026-10-30 | big plan B1: post-hoc squint decomposition of G1b | 4 antennas × 14 chunks | 2.65 s | 296 MB | first attempt gave NaN (NaN-σ chunks not excluded); `squint.log` is the rerun |
| 2026-10-30 | big plan B1: post-hoc stuck-chunk check | fixture amplitudes | ~1 s | – | not timed; `stuck.log` |
| 2026-10-30 | big plan B1: `bash tools/check-all.sh`, after the post-hoc edits | worktree | 95 s | – | PASS; pytest 739 passed, 5 skipped in 91.6 s (Rust steps cached); log `outputs/b1-20261030-check-all-2.log` |
| 2026-10-30 | CLEAN theory (continued): `clean_theory` example with E2c and E7 | four MeerKAT configurations | 71.1 s compute | – | Windows; E2c 100 trials × 5 k per config, E7 Gram-exact blob inner products |
| 2026-10-30 | CLEAN theory (continued): `lake build` with `FiniteDim.lean`, `Projection.lean` and the audit | `formal/` | 40.6 s | – | thirteen theorems, standard axioms only |
| 2026-10-30 | big plan P12: venv + editable install, before / after (WSL, uv) | – | 69 s / 64 s | – |  |
| 2026-10-30 | big plan P12: targeted pytest (pc1, notebooks, P11, receipts, CLI), before / after / final | – | 31.7 s / 29.6 s / 24.6 s | – |  |
| 2026-10-30 | big plan P12: P9 identity suite through `rang-core`, before / after / final | – | 6.2 s / 6.2 s / 8.1 s | – |  |
| 2026-10-30 | big plan P12: full pytest, before / after | – | 168.2 s / 165.0 s | – |  |
| 2026-10-30 | big plan P12: `bash tools/check-all.sh` at `86e2a8d` (cold extension build) / `0085b36` | – | 334.9 s / 134.8 s | – |  |
| 2026-10-30 | big plan P12: `rang-core check` (Linux) | – | 132.5 s | – |  |
| 2026-10-30 | big plan P12: `tools/wheel/build.py` Linux, `86e2a8d` / `0085b36` | – | 73.8 s / about 70 s (maturin step 67.2 s) | – |  |
| 2026-10-30 | big plan P12: `tools/wheel/test.py` Linux | – | 11.1 s | – |  |
| 2026-10-30 | big plan P12: Windows clone / venv / editable install (MSVC extension) | – | 11.5 s / 0.1 s / 124.8 s | – |  |
| 2026-10-30 | big plan P12: Windows `rang-core check`, `86e2a8d` (FAIL, pre-existing) / `0085b36` (PASS) | – | 339.8 s / 112.3 s | – |  |
| 2026-10-30 | big plan P12: Windows `build.py` / `test.py`, at `86e2a8d` and at `0085b36` | – | 102.9 s and 102.2 s / 8.7 s and 8.7 s | – |  |
| 2026-10-30 | big plan P12: Windows clone of main, install and the 4 failing test files | – | 140.5 s | – |  |
| 2026-10-30 | big plan P12: `build.py --sdist` Linux / `maturin build` from the unpacked sdist | – | 62 s / 68 s | – |  |
| 2026-10-30 | big plan D1: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging,notebook]' ruff maturin pip` | worktree | 79 s | – | builds the extension |
| 2026-10-30 | big plan D1: `uv pip install` sphinx furo myst-parser myst-nb papermill resvg-py pillow | public PyPI | 3.9 s | – | |
| 2026-10-30 | big plan D1: Sphinx trial strict build, `automodule :members:` × 67 | `python/rang` | 3.3–5.3 s | – | 453 objects, 11 warnings (all `\|x\|`) |
| 2026-10-30 | big plan D1: `docs/logo/render.py` (resvg-py 0.5.0, Pillow 13.0.0) | 3 SVGs | 0.34 s | – | 16 PNGs + favicon.ico |
| 2026-10-30 | big plan D1: `download_fixture` (fresh) | public LFS object | 4.7 s | – | 45,452,147 bytes, hash verified |
| 2026-10-30 | big plan D1: `docs/gen_cli.py` | `rang-core -h` × 29 | 0.8–1.1 s | – | |
| 2026-10-30 | big plan D1: `actionlint` (actionlint-py) | docs.yml, wheels.yml | 0.6 s | – | no findings |
| 2026-10-30 | big plan D1: CI emulation: `maturin develop --release --locked --extras docs,notebook,imaging,pointing,beam` | clean export, `CARGO_BUILD_JOBS=4` | 89.3 s | 1.13 GB | cold |
| 2026-10-30 | big plan D1: CI emulation: `execute_notebooks.py` (papermill) | fixture, LUNO off, no YAMLs | 26.9 s | 821 MB | 5.0/2.5/4.3/8.6/5.0 s |
| 2026-10-30 | big plan D1: CI emulation: `sphinx-build -W` | executed notebooks | 12.1 s | 395 MB | 0 warnings, 14 MB site |
| 2026-10-30 | big plan D1: `sphinx-build -W` in the worktree | unexecuted notebooks | 7.0–8.1 s | – | 0 warnings |
| 2026-10-30 | big plan D1: `pytest tests/test_d1_docs.py` | worktree | 8.0 s | – | 3 passed |
| 2026-10-30 | big plan D1: `bash tools/check-all.sh` | branch tree | 439 s | 1.99 GB | **overall: PASS**, first run on `1f8ee6e` (pytest 635 passed, 3 skipped in 235 s) |
| 2026-10-30 | big plan D1: `bash tools/check-all.sh`, final | branch tree | 295 s | 2.02 GB | **overall: PASS** on `beb14fd` (pytest 636 passed, 3 skipped in 285 s); log `outputs/d1-20261030-check-all-2.log` (first run: `d1-20261030-check-all.log`) |
| 2026-10-30 | CLEAN phase transition: simms antenna tables (3 files) and GitHub API metadata, curl | ratt-ru/simms master `e715505` | not timed | – | Windows; listing redirected from radio-astro/simms |
| 2026-10-30 | CLEAN phase transition: `cargo test --release` (core), first build with the new kernels / after the example | 115 tests | 128.6 s / 221.0 s | – | Windows; tests themselves 0.4-0.9 s, the rest is compilation |
| 2026-10-30 | CLEAN phase transition: `clean_phase_transition` pilot, 10 trials per cell (first version / with Theorem 8 and the pairs) | 16 configurations | 42.9 s / 48.0 s | – | Windows, 16 threads; used to size the run |
| 2026-10-30 | CLEAN phase transition: `clean_phase_transition`, 100 trials per cell | 16 configurations, 64,205 placed trials + 25,600 pairs, noiseless and noisy | 301.1 s | – | Windows, 16 threads; WSRT snapshots 77 s each (every trial runs to the 20,000-component cap), others 1.4-22 s; archive 773 KB |
| 2026-10-30 | CLEAN phase transition: determinism check, `clean_phase_transition` with 10 trials per cell, twice | 16 configurations | 67.8 s / 65.5 s | – | Windows; archives identical apart from the timing fields |
| 2026-10-30 | CLEAN implicit objective: full Rust checks before the first commit (fmt, clippy, test) | worktree | 137 s | – | Windows; 111 tests pass |
| 2026-10-30 | CLEAN implicit objective: `clean_implicit`, first version with a coordinate-descent lasso | first case only | about 9 min, aborted | – | negative: coordinate descent crawls on correlated atoms; replaced by an exact homotopy |
| 2026-10-30 | CLEAN implicit objective: `clean_implicit` with the lasso homotopy, three levels | 4 cases | 9.5 s | – | |
| 2026-10-30 | CLEAN implicit objective: `clean_implicit`, five levels, tied-set eigenvalues on every path | 4 cases | 147.9 s | – | 50 s of it on the γ = 1 run's huge tolerance sets; eigenvalues then restricted to FS |
| 2026-10-30 | CLEAN implicit objective: `clean_implicit`, final run | 4 cases, 5 levels | 36.5 s | – | deterministic (identical to the previous run but timings); track disc 28.7 s, other cases 0.7-3.9 s |
| 2026-10-30 | CLEAN implicit objective: `lake build RangFormal.Stagewise`, first build / rebuild after fixes | `formal/` | 248 s / 22 s | – | first build ran alongside the aborted example |
| 2026-10-30 | CLEAN implicit objective: `lake build` of `Separation` and `Clark`, failing / passing | `formal/` | 38 s / 38 s | – | |
| 2026-10-30 | CLEAN implicit objective: clean `lake build` of all seven files and the audit | `formal/` | 121 s | – | 33 theorems, standard axioms only |
| 2026-10-30 | CLEAN implicit objective: fmt check / clippy / test, after the example (incremental) | worktree | 1 s / 0.3 s / 3 s | – | |
| 2026-10-30 | CLEAN implicit objective: `lake build` after adding `stagewise_pick_optimal` | `formal/` | 120 s | – | Stagewise and its dependents rebuilt; 34 theorems, standard axioms only |
| 2026-10-30 | big plan RV1: PyPI JSON + GitHub API facts (tags, branches, 10 issues/PRs, comments) | 2 + ~20 requests | about 5 s | – | unauthenticated API |
| 2026-10-30 | big plan RV1: `git clone` tricolour, QuartiCal | 2 repos | 2.4 s, 2.7 s | – | |
| 2026-10-30 | big plan RV1: worktree venv (`uv venv` + editable install with the extension) | worktree | 86.4 s | 1.1 GB | |
| 2026-10-30 | big plan RV1: five oracle uv venvs (tricolour 0.2.1 / 0.5.0-dev / #114, QuartiCal 0.2.7 / 0.2.8-dev) | – | 12.7, 3.8, 1.6, 2.2, 0.5 s | ≤ 117 MB | warm uv cache |
| 2026-10-30 | big plan RV1: Tricolour 0.2.1 step chain, cold Numba (venv, Python 3.12) | 4 controls, 140 rows × 4096 ch | 101.5 s | 911 MB | 64.6 + 28.7 s compilation in control 0 |
| 2026-10-30 | big plan RV1: Tricolour 0.5.0-dev `367ff54` step chain, cold | same | 24.1 s | 750 MB | 16.8 s compilation, one signature |
| 2026-10-30 | big plan RV1: same, warm | same | 9.8 s | 497 MB | chain 8.1 s |
| 2026-10-30 | big plan RV1: Tricolour PR #114 head step chain, cold / warm | same | 33.5 s / 7.6 s | 783 / 505 MB | two signatures (branch predates #112) |
| 2026-10-30 | big plan RV1: Tricolour 0.5.0-dev `tricolour` CLI (Ray Serve, xarray-ms), `-nw 4` | per control | 13.1–15.4 s | 360 MB (driver) | warm Numba; 0.2.1 native was 302 s |
| 2026-10-30 | big plan RV1: Tricolour 0.5.0-dev `pytest -m "not acceptance"` | 60 tests | 71.1 s | 701 MB | 58 passed, 2 skipped |
| 2026-10-30 | big plan RV1: core flag port, `run_core_flags.py` | 4 controls | 2.2 s | 106 MB | 0.22–0.44 s per control |
| 2026-10-30 | big plan RV1: QuartiCal 0.2.7 `goquartical`, fixture, cold / warm | 140 rows × 4096 ch, 2 × 32 | 29.4 s / 3.65 s | 652 / 398 MB | fresh uv venv, Numba 0.68.1 |
| 2026-10-30 | big plan RV1: QuartiCal 0.2.8-dev `d54c46b`, fixture, cold / warm / `referenced=false` | same | 40.0 / 2.86 / 3.04 s | 721 / 410 / 410 MB | |
| 2026-10-30 | big plan RV1: QuartiCal 0.2.7, LUNO slice (cache warm from fixture), two runs | 192 rows × 2048 ch | 4.58 s, 3.41 s | 375 MB | |
| 2026-10-30 | big plan RV1: QuartiCal 0.2.8-dev, LUNO slice, verbatim ×2 / `referenced=false` | same | 3.05, 2.90 / 3.49 s | 387 MB | |
| 2026-10-30 | big plan RV1: core `solve_complex`, fixture / LUNO, archived and `qp_weights=transposed` | 50 iterations | 0.047–0.051 s / 0.19–0.29 s solve; ≤ 0.42 s process | 93 / 79 MB | `RAYON_NUM_THREADS=4` |
| 2026-10-30 | big plan RV1: RV1 comparators (flags ×7, QuartiCal ×1, archive build) | – | 0.4–2.3 s each | ≤ 90 MB | |
| 2026-10-30 | big plan RV1: `bash tools/check-all.sh` (RV1 branch) | repo | 1113 s (pytest 352 s) | 1.7 GB | `overall: PASS`, 623 passed, 5 skipped; load about 2–10 |
| 2026-10-30 | big plan DF2b: `uv venv -p 3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin pip` | worktree | 73.0 s | 1.18 GB | builds `rang._core` |
| 2026-10-30 | big plan DF2b: `compare_df2b.py floor` | C `clean-full`, K `original` | 48.9 s | 1.02 GB | includes the standalone cargo build (about 40 s) |
| 2026-10-30 | big plan DF2b: `compare_df2b.py ms-inputs` + `make-ms` + WSClean 3.7 w-stacking and wgridder (precondition) | C `clean-full` | 0.2 + 1.1 + 2.8 + 1.7 s | 55 MB (host) | pixel-identical to the 3.6 archive |
| 2026-10-30 | big plan DF2b: harness check (scratch script) | precondition run | 0.65 s | 73 MB | |
| 2026-10-30 | big plan DF2b: `run_core_gridder.py` (base) | 15 C jobs | 6.5 s | 302 MB | |
| 2026-10-30 | big plan DF2b: `python -m rang.core_imaging run` (base) | 15 I jobs | 5.2 s | 365 MB | |
| 2026-10-30 | big plan DF2b: `compare_df2b.py kinvert` (base) | 6 K arms | 1.9 s | 242 MB | |
| 2026-10-30 | big plan DF2b: `precondition_luno_array.py` (base) | K slice, four stations | 12.9 s | 360 MB | pass |
| 2026-10-30 | big plan DF2b: `compare_df2b.py dump-l1` | whole array, three arms | 36.0 s | 9.2 GB | decode, state, correct, Briggs |
| 2026-10-30 | big plan DF2b: `compare_df2b.py image` wstack, four groups (base) | L1 `original` | 17.9 s | 2.80 GB | gridding 16.9 s |
| 2026-10-30 | big plan DF2b: `cargo build --release` (`core/py`, first) | bindings | – | – | **failed**: 12 type errors (`len()` returns `PyResult` on dynamic arrays); fixed with `as_array().len()` |
| 2026-10-30 | big plan DF2b: `maturin develop --release` ×3 | worktree | 34.4 s (one timed) | 611 MB | |
| 2026-10-30 | big plan DF2b: `cargo test --release --lib wgridder` | core | 117.2 s | 1.14 GB | 8 passed (build-dominated) |
| 2026-10-30 | big plan DF2b: `cargo clippy --release --all-targets -D warnings` (core and `core/py`), `cargo fmt` | | 8.6 s | – | clean after `cargo fmt` |
| 2026-10-30 | big plan DF2b: pytest (first): `test_df2b_wgrid`, `test_core_wgridder`, `test_core_grid`, `test_core_imaging` | 25 tests | 3.1 s | 85 MB | **4 failed**: two test-side errors in the new file and the two task I tests above; fixed |
| 2026-10-30 | big plan DF2b: pytest, the same files plus `test_core_cli` and `test_core_campaign` | 54 tests | 1.1 s | – | 53 passed, 1 skipped (ducc0, before it was installed) |
| 2026-10-30 | big plan DF2b: `compare_core_wgridder.py threads` (extension, 1 and 4 threads) | DF1 gate cases | 4.9 s | 65 MB | 20 hashes equal DF2a's |
| 2026-10-30 | big plan DF2b: `compare_core_wgridder.py gates` (first) | all cases | 0.19 s | 37 MB | **failed**: no ducc0 in the venv |
| 2026-10-30 | big plan DF2b: `uv pip install ducc0==0.42.0` | venv | 0.6 s | – | public PyPI |
| 2026-10-30 | big plan DF2b: `compare_core_wgridder.py gates` | all cases | 7.7 s | 86 MB | all gated checks pass |
| 2026-10-30 | big plan DF2b: `run_core_gridder.py` / `core_imaging run` / `kinvert` / L1 precondition / L1 wstack image (after) | as base | 11.0 / 11.7 / 5.5 / 18.8 / 27.3 s | 0.31 / 0.36 / 0.24 / 0.35 / 2.80 GB | load 10–20 |
| 2026-10-30 | big plan DF2b: `rang-core gridder run ... --gridder wgrid` | 15 C jobs | 3.8 s | 140 MB | criteria 1–3 pass |
| 2026-10-30 | big plan DF2b: `rang-core imaging run ... --gridder wgrid` | 15 I jobs | 3.9 s | 212 MB | |
| 2026-10-30 | big plan DF2b: `compare_core_imaging.py` (wgrid I against the archive) | I run | 1.1 s | 67 MB | exit 1: 53 failures, as reported |
| 2026-10-30 | big plan DF2b: `compare_df2b.py kinvert --gridder wgrid` | 6 K arms | 1.1 s | 97 MB | |
| 2026-10-30 | big plan DF2b: `compare_df2b.py image` ×42 (C, K; wstack and wgrid, 3 repeats) | per input | 0.3–0.9 s each | 70–227 MB | table "Cost" |
| 2026-10-30 | big plan DF2b: `compare_df2b.py image` wgrid ×3 (4 threads), ×1 (16 threads), four groups ×1 | L1 `original` | 11.6–18.8 / 5.6 / 12.0 s | 2.46–2.51 GB | process wall; gridding 8.7–13.9 / 4.4 / 10.8 s |
| 2026-10-30 | big plan DF2b: `compare_df2b.py image` wgrid and wstack (four groups) | L1 `tricolour-firstpass`, `tv-policy` | 12.2–13.7 / 21.8–27.2 s | 2.45 / 2.80 GB | |
| 2026-10-30 | big plan DF2b: `compare_df2b.py image` wgrid ×15 | C jobs | 0.3–0.7 s each | 70 MB | |
| 2026-10-30 | big plan DF2b: `compare_df2b.py make-ms` (container) ×21 | C jobs, K arms | 0.6–1.1 s each | 36–82 MB | |
| 2026-10-30 | big plan DF2b: `compare_df2b.py make-ms` (container) | L1 `original` | 27.3 s | 2.43 GB | 4.4 GB MS |
| 2026-10-30 | big plan DF2b: WSClean 3.7 wgridder `-j 1`, accuracy 1e-6 ×21 | C jobs, K arms | 1.6–3.2 s each | 70–71 MB | container wall |
| 2026-10-30 | big plan DF2b: WSClean 3.7 wgridder `-j 1`, accuracy 1e-4 / 1e-6 / 1e-8 | L1 `original` | 98.1 / 67.7 / 133.2 s | 833–847 MB | |
| 2026-10-30 | big plan DF2b: WSClean 3.7 wgridder `-j 1`, accuracy 1e-4 and 1e-8 | C `clean-full`, K `original` | 1.9–2.6 s | 70–75 MB | |
| 2026-10-30 | big plan DF2b: WSClean 3.7 wgridder `-j 4`, accuracy 1e-6 | C `clean-full` / K `original` / L1 `original` | 4.4 / 2.1 / 42.4 s | 70 / 71 / 847 MB | timing only; load about 20 |
| 2026-10-30 | big plan DF2b: `compare_df2b.py compare` (first) | run `-02` | 35.1 s | 2.87 GB | **failed**: accuracy file names (`0.0001`); fixed |
| 2026-10-30 | big plan DF2b: `compare_df2b.py compare` | run `-02` | 40.7 s | 2.91 GB | all gates pass |
| 2026-10-30 | big plan DF2b: `compare_df2b.py summary` | `compare.json` | 0.3 s | – | `research/results/df2b-wgrid.json` |
| 2026-10-30 | big plan DF2b: `compare_df2b.py kdriver` (post hoc, first) | K four stations, local tiles | 16.0 s | 499 MB | numbers as below; summary predicate counted `all_equal` (fixed) |
| 2026-10-30 | big plan DF2b: `compare_df2b.py kdriver` (post hoc) | same | 13.0 s | 499 MB | K `image_arm` both gridders; L1 driver replay with wgrid 7.7 s |
| 2026-10-30 | big plan DF2b: `bash tools/check-all.sh` (first; cancelled while queued on the host lock, before it started, because the tree changed) | `f27cc92` + record | – | – | no output |
| 2026-10-30 | big plan DF2b: `bash tools/check-all.sh` (takes the host lock itself; not wrapped) | worktree at `00a50d7` | 32 min 53 s from the call, mostly queued behind four other tasks' runs | – | **PASS**: root 23 and core 112 Rust tests, clippy, fmt, extension build, ruff, format, diff check; pytest 624 passed, 4 skipped in 170.4 s; log `outputs/df2b-20261030-check-all.log` |
| 2026-10-30 | big plan DF2b: pytest `tests/test_pc1_preconditions.py -rs` | L1 and L2 preconditions | 26.1 s | – | 2 passed (not skipped: the LUNO inputs are on the host) |
| 2026-10-30 | certified CLEAN: uv venv + editable install (WSL) | worktree `clean-certified-imaging` | 96.6 s | – | `uv venv --seed`, pip from PyPI |
| 2026-10-30 | certified CLEAN: `examples/clean_certified_export.py`, first run | O-CASA `-01` `c.ms`, 117,556 visibilities | 40.6 s | 951 MB | includes the standalone wgridder library build; core dirty + PSF at ε 1e-9; superseded run `clean-certified-20261030-01` |
| 2026-10-30 | certified CLEAN: orientation scan, core wgridder vs WSClean `r1` | 16 flip/transpose maps, ε 1e-6 | 2.7 s | – | scratch; DF1's map (flip v, w, transpose) is best, 17 % remains |
| 2026-10-30 | certified CLEAN: WSClean 3.7 exploration, 5 jobs | copy of `c.ms` | 7.4 s | 78-100 MB | `clean-certified-20261030-00-wsclean-explore`; showed the minimum-grid-resolution 17 % and the divergence |
| 2026-10-30 | certified CLEAN: `examples/clean_certified_wsclean.sh`, 7 jobs | copy of `c.ms` | 12.8 s | 78-101 MB | 1.10-2.55 s per job with container start; `clean-certified-20261030-02-wsclean` |
| 2026-10-30 | certified CLEAN: `examples/clean_certified_export.py`, final | `-02-wsclean/c.ms`, 4 references, 2 PSFs | 0.80 s | 126 MB | dirty 2.6e-7 of the peak from WSClean `-no-min-grid-resolution -wgridder-accuracy 1e-6` |
| 2026-10-30 | certified CLEAN: first core test build + `clean` tests | core crate | 70.1 s | – | 13 tests |
| 2026-10-30 | certified CLEAN: `cargo +1.93 test --release`, full core | core crate | 67.0 s | 1.15 GB | 117 tests |
| 2026-10-30 | certified CLEAN: `clean_certified` smoke, 5 major cycles, no divergence limit | `-01` inputs | 154.1 s | 211 MB | the image-size-beam run spent 105 s on 100,000 components and overflowed `Q`; the divergence limit was added after it |
| 2026-10-30 | certified CLEAN: `clean_certified`, final | `-03` inputs, 10 configurations | 74.9 s | 156 MB | CG for `Q_∞` 45.4 s; each CLEAN 0.2-10.6 s; `clean-certified-20261030-03/run` |
| 2026-10-30 | certified CLEAN: `examples/clean_certified_compare.py` | 10 rang + 4 WSClean models | 3.5 s | 138 MB | every model scored through the exact operator |
| 2026-10-30 | certified CLEAN: `clean_certified` CG sweep, 50-1600 iterations | `-03` inputs | 970.5 s | 180 MB | 3,150 normal-operator applications, 0.22-0.34 s each |
| 2026-10-30 | certified CLEAN: `examples/archive_clean_certified.py` | run, comparison, sweep, WSClean logs | 0.09 s | 17 MB | 113 kB archive |
| 2026-10-30 | certified CLEAN: `maturin develop --release --offline` with the `clean_certified` binding | worktree | 248.2 s | 958 MB | cold build of the extension crate in this worktree |
| 2026-10-30 | certified CLEAN: pytest `tests/test_core_clean.py` | 3 tests | 2.8 s | – | 1.2-1.7 s in pytest |
| 2026-10-30 | certified CLEAN: binding cross-check on the slice | `exact-mgain`, `image-mgain` | 4.0 s | 148 MB | bit-identical to the example; `clean-certified-20261030-05-binding-check.json` |
| 2026-10-30 | certified CLEAN: `bash tools/check-all.sh` at `8adebce` | worktree | 1608.4 s | 1.53 GB | PASS; the wall includes waiting for the host lock behind two coordinator runs; pytest 600 passed, 25 skipped in 365.1 s; log `outputs/clean-certified-20261030-check-all.log` |
| 2026-10-30 | big plan D3: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging,notebook,docs]' ruff maturin pip` | worktree | 175.0 s | 1.09 GB | builds the extension |
| 2026-10-30 | big plan D3: probe: JAX toy, Rust experiment, audits, `solve_pointing` | Rust toy fixtures | 26.5 s | 776 MB | gain audit on the complete fixture 4.2–6.0 s |
| 2026-10-30 | big plan D3: probe: katbeam audit, native and no rotation | complete toy, katbeam H | 31.3 s | 818 MB | native 22.9 s (JAX compile): gated behind `RANG_NOTEBOOK_SLOW` |
| 2026-10-30 | big plan D3: smoke test of `rang.notebook.science` | archives, toy, fixture | 41.8 s | 826 MB | every reader and figure |
| 2026-10-30 | big plan D3: papermill, notebook 06 | fixture, switches off | 11.6–12.5 s | 828 MB | two runs |
| 2026-10-30 | big plan D3: papermill, notebook 07 | toy + fixture, switches off | 28.0–29.8 s | 860 MB | two runs |
| 2026-10-30 | big plan D3: `pytest tests/test_d3_notebooks.py` | worktree | 33.6 s | 869 MB | 16 passed in 30.6 s |
| 2026-10-30 | big plan D3: `pytest tests/test_d3_notebooks.py tests/test_d1_docs.py` | worktree | 47.0 s | 855 MB | 19 passed, 1 failed: the link test, before this report existed |
| 2026-10-30 | big plan D3: CI emulation: `maturin develop --release --locked --extras docs,notebook,imaging,pointing,beam` | clean export, `CARGO_BUILD_JOBS=4` | 149.3 s | 1.09 GB | cold |
| 2026-10-30 | big plan D3: CI emulation: `execute_notebooks.py` | seven notebooks, LUNO off | 102.9 s | 870 MB | 06 10.3 s, 07 40.3 s |
| 2026-10-30 | big plan D3: CI emulation: `gen_cli.py --check` | | 6.2 s | 35 MB | |
| 2026-10-30 | big plan D3: CI emulation: `sphinx-build -W --keep-going` | executed notebooks | 33.4 s | 387 MB | 0 warnings, 17 MB site |
| 2026-10-30 | big plan D3: `bash tools/check-all.sh` | branch tree (the three code commits and this report) | 2,121.7 s | 2.06 GB | **overall: PASS**; pytest 652 passed, 3 skipped in 194.7 s; the wall includes about 30 min waiting on the shared lock behind four other tasks; log `outputs/d3-20261030-check-all.log` |
| 2026-10-30 | big plan D3: papermill, both notebooks, every switch on | worktree, LUNO slice, holography product | 15.6 s / 76.4 s | 0.93 / 1.03 GB | K replay exact; executed copies deleted (CC BY-NC maps) |
| 2026-10-30 | big plan E4: `git clone --depth 1 --branch v3.8.1 casacore` | 43 MB | 5.1 s | – | format reference, scratch |
| 2026-10-30 | big plan E4: `git clone --sparse` casa6 mirror (CalTables, MSVis) | dic-case-studies/casa6 | ~60 s | – | NewCalTable reference, scratch, not timed precisely |
| 2026-10-30 | big plan E4: `git clone --depth 1 --branch v3.8.1 python-casacore` |  | 1.3 s | – | `default_ms` reference, scratch |
| 2026-10-30 | big plan E4: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin pip` | worktree | 74.7 s | – |  |
| 2026-10-30 | big plan E4: `uv pip install casacure==3.8.35` |  | 0.7 s | – | E3's second read-back oracle (criterion 7) |
| 2026-10-30 | big plan E4: determinism inventory, python-casacore 3.8.1, 4 containers | 3 tables | 2.3 s | – | pre-freeze scratch |
| 2026-10-30 | big plan E4: deep copy of O-CASA's K, G, B, python-casacore 3.8.1 | 3 caltables | ~3 s | – | pre-freeze scratch |
| 2026-10-30 | big plan E4: `cargo build --release` (core) | `core/` | 150.6 s | – | first build in the worktree |
| 2026-10-30 | big plan E4: `maturin develop --release` | extension | 108–265 s | – | six builds |
| 2026-10-30 | big plan E4: `cargo test --release` (core, 115 tests) | `core/` | 256.6 s | – | build included |
| 2026-10-30 | big plan E4: `pytest tests/test_e4_table_create.py tests/test_core_ms_write.py` |  | 7.8 s | – | 18 passed, 1 skipped |
| 2026-10-30 | big plan E4: oracle `write` (run `oracle`) | 18 cases | 1.8 s | – | container; 103 MB |
| 2026-10-30 | big plan E4: oracle `write`, second / `MALLOC_PERTURB_=85` | 18 cases | 1.5 s / 1.6 s | – |  |
| 2026-10-30 | big plan E4: `check_ms_create.py cases` | 18 cases | 0.7 s | – |  |
| 2026-10-30 | big plan E4: `check_ms_create.py determinism` | 2 × 18 cases | 2.3 s | – |  |
| 2026-10-30 | big plan E4: `check_ms_create.py casa` (CASA K, G, B, Df, dump, rebuild) | O-CASA `c.ms` | 5.7 s | – | container 4.6 s; CASA tasks 0.30–0.53 s |
| 2026-10-30 | big plan E4: `check_ms_create.py apply` | 3 × `applycal` | 6.9 s | – | container 6.5 s |
| 2026-10-30 | big plan E4: `check_ms_create.py readback` | 103 tables | 7.6 s | – | container 3.5 s |
| 2026-10-30 | big plan E4: `check_ms_create.py refusals` | 8 attempts | 0.4 s | – |  |
| 2026-10-30 | big plan E4: `check_ms_create.py e3` | E3 oracle | 7.8 s | – |  |
| 2026-10-30 | big plan E4: `check_ms_create.py serialisation` | 103 tables | 0.1 s | – |  |
| 2026-10-30 | big plan E4: `bash tools/check-all.sh` (wiring diff present) | repo | 786 s | – | PASS: root 23, core 115 Rust tests; pytest 630 passed, 4 skipped (118 s); log `outputs/e4-20261030-check-all.log`; a first run (867 s) failed only `git diff --check` on this file's appendix |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `cp -r --no-preserve=mode` of the comparator inputs to `C:\Users\gijsm\Build\tmp\20261030-rang-x2\inputs` | – | 4.8 s | – | 532 MB (X1: 116 s for 1 GB) |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `uv venv -p 3.14` + `uv pip install -e ".[pointing,beam,test,imaging]" ruff maturin pip` | – | 130.7 s | – | builds the extension |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `cargo build --release` of the wgpu adapter probe (first wgpu 30.0.1 download) | – | 39 s | – | probe outside the repository |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): C driver + comparator, CPU, precondition | – | 4.8 s + 1.1 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): I driver, CPU, precondition | – | 5.7 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `bench_x2_gpu.py k-inputs`, CPU, precondition | – | 2.7 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `bench_x2_gpu.py array-inputs` | – | 1.5 s | – | 424 MB npz |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): baseline CPU images, C/K/array at 1 and 16 threads | – | 6.6 / 4.2, 3.3 / 2.0, 6.2 / 3.4 s | 1.6–2.2 GB (array) | `x2-20261030-01/baseline` |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `python -m rang.check` on the untouched CRLF tree | – | 508 s | – | FAIL: 20 `test_p11_extract` cases (CRLF), all else pass |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `cargo build --release` of `core/`, feature off / on | – | 86 s / 185 s | – | first build with wgpu |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `cargo test --release --features gpu` of `core/` (each, incl. build) | – | 159–302 s | – | 19 grid/gpu tests, 1–2 s to run |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `maturin develop --release --features gpu` | – | 310–412 s | – | thin LTO, codegen-units 1, with wgpu |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `cargo clippy --all-targets --features gpu -D warnings` | – | 18–75 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): development probe builds (`lto = false`, outside the repository) | – | 52–104 s | – | used for the post-hoc design iterations |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): comparators `x2-20261030-03`: C driver + compare (f64 / f32 / CPU) | – | 12.1 + 3.8 / 7.4 + 3.7 / 11.5 + 3.6 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): I driver (f64 / f32 / CPU) | – | 11.9 / 9.7 / 12.9 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): K inputs replay (f64 / f32 / CPU) | – | 6.5 / 5.6 / 6.2 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `bench_x2_gpu.py bench` K / C / array, 4 configs × 3 repeats (`-04`) | – | 42.0 / 74.6 / 64.8 s | 2.2 GB (array) |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): one-layer-batch GPU runs K / C | – | 2.7 / 3.2 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): post-hoc 4 GiB budget benches K / array (GPU configs) | – | 14 / 25 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `bench_x2_gpu.py summarize` | – | about 15 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `cargo fetch --locked` of `core/` | – | 3.7 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `uv pip install -e …` | – | 104.1 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `cargo build --offline --locked --release` of `core/`, feature off | – | 76.8 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `cargo build --offline --release --features gpu` (wired copy) | – | 136.6 s | – |  |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `cargo test --offline --release --features gpu -- gpu grid` | – | 128.3 s | – | 19 passed, GPU tests skipped (llvmpipe rejected) |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): `python -m rang.check` on `7af8917` (final code, feature off) | – | 481 s | – | `## overall: PASS`; pytest 593 passed, 34 skipped |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): feature-off CPU images C/K/array at 1 and 16 threads (criterion 6) | – | about 40 s | – | all bit-identical to the baseline |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `bash tools/check-all.sh` on `abb913a` (`OPENBLAS_NUM_THREADS=1 RAYON_NUM_THREADS=4`) | – | 787 s | – | `## overall: PASS`; pytest 620 passed, 7 skipped; load 2.4–2.6 at the end |
| 2026-10-30 | big plan X2 (Windows unless marked WSL): WSL `uv pip install -e ".[test]"` + `maturin develop --release --features gpu` (scratch wired checkout) | – | 75.5 s + 101.4 s | – | then `pytest tests/test_x2_gpu.py`: 3 passed, 2 skipped |
| 2026-10-30 | big plan B1-2: uv venv + install (builds the extension) | worktree | 88.4 s | 1.12 GB | `.[pointing,beam,test,imaging]` ruff maturin pip |
| 2026-10-30 | big plan B1-2: `fetch_eso137_pilot.py probe` | subset metadata, row columns, FLAG, MODEL_DATA | 14.5 s | 52 MB | 5,531,329 B |
| 2026-10-30 | big plan B1-2: `core_fetch.fetch_slice` DATA probe | 4 stations, row chunk 0 | 12.1 s | 67 MB | 105,573,706 B |
| 2026-10-30 | big plan B1-2: HEAD sizing of the track | 7 scans × 8 objects | 19.5 s | 24 MB |  |
| 2026-10-30 | big plan B1-2: astropy parallactic-angle spans | 4 sets | 1.3 s | 169 MB |  |
| 2026-10-30 | big plan B1-2: `fetch_eso137_pilot.py fetch` (S4) | 1,043,366,221 B | 100.5 s | 969 MB | 10.4 MB/s |
| 2026-10-30 | big plan B1-2: `fetch_eso137_pilot.py track` (S5) | 1,882,001,185 B | 189.0 s | 284 MB | 10.0 MB/s |
| 2026-10-30 | big plan B1-2: `b1_identifiability.py survey S1` (`-03`) | 192 rows × 2,048 ch, 3 variants | 196.4 s | 1.22 GB | fired the convergence rule; family-line bug |
| 2026-10-30 | big plan B1-2: `b1_identifiability.py fieldmodel` (`-04`) | 46,822 rows × 500 ch | 1,979 s | 14.4 GB | orientation check 196 s, rounds 631, 591, 555 s; 4096² images |
| 2026-10-30 | big plan B1-2: survey S1 (`-06`) | as `-03` | 226.0 s | 1.21 GB | native anchored 6,048 calls included |
| 2026-10-30 | big plan B1-2: survey S2 (`-07`) | 41,786 rows × 2,048 ch, 196 components, 2 variants | 3,064.7 s | 6.48 GB | survey 2,663 s; noise + model 365 s |
| 2026-10-30 | big plan B1-2: survey S1-posthoc (`-08`) | as S1 | 90.1 s | 1.21 GB | superseded (c = 1 bug) |
| 2026-10-30 | big plan B1-2: survey S3 (`-09`) | 15,400 rows × 2,048 ch, 1 component | 70.9 s | 2.60 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: chromatic factors | 3 × 32 channels | ~2 s | – | not timed |
| 2026-10-30 | big plan B1-2: post hoc: noise by dump, S1 / S3 / S4 | – | 1.9 / 429.9 / 348.2 s | 0.13 / 2.97 / 2.38 GB | per-baseline Python loop |
| 2026-10-30 | big plan B1-2: post hoc: S3 product sampling (`-10`) |  | 78.9 s | 2.43 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: S1 product sampling (`-11`) |  | 108.0 s | 0.68 GB |  |
| 2026-10-30 | big plan B1-2: survey S4 (`-12`) | 46,822 rows × 500 ch, 157 components, 3 variants | 1,471.6 s | 1.95 GB |  |
| 2026-10-30 | big plan B1-2: survey S5 (`-13`) | 7 × ≈ 46,700 rows × 128 ch, 2 variants | 2,261.0 s | 2.97 GB | per-scan gain solves 662 s |
| 2026-10-30 | big plan B1-2: post hoc: S3 / S1 with gain slope (`-14`, `-15`) |  | 129.3 / 78.8 s | 2.56 / 1.18 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: S3 per channel (`-16`, `-17`) |  | 175.0 / 164.3 s | 2.74 / 2.74 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: S1 8-channel (`-18`) |  | 80.6 s | 1.21 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: field-model gains, model by length |  | ~10 s, 5.8 s | –, 1.67 GB |  |
| 2026-10-30 | big plan B1-2: post hoc: S4 tapered (`-19`) | 1 variant | 545.2 s | 1.86 GB |  |
| 2026-10-30 | big plan B1-2: `b1_identifiability.py archive` | 14 runs | 0.37 s | 91 MB |  |
| 2026-10-30 | big plan B1-2: pytest `tests/test_b1_identifiability.py` | 13 tests | 2.5 s | – |  |
| 2026-10-30 | big plan B1-2: `bash tools/check-all.sh` | worktree | 737 s | 1.91 GB | **overall: PASS**; pytest 630 passed, 5 skipped in 153.9 s; wall includes waiting for the host lock behind two other tasks; log `outputs/b1-2-20261030-check-all.log` |
| 2026-10-30 | big plan MK1: `uv venv -p 3.14` + editable install (extension build) | worktree | 78.6 s | – | `[pointing,beam,test,imaging]`, ruff, maturin, pip |
| 2026-10-30 | big plan MK1: `uv pip install katdal[ms]==0.23 katsdptelstate[rdb]==1.0.0` | Python 3.12 / 3.13 / 3.14, Linux | 7.9 / 2.4 / 12.6 s | – | 3.14 builds cityhash and python-lzf from sdist |
| 2026-10-30 | big plan MK1: `uv pip install katdal==0.23 katsdptelstate[rdb]==1.0.0` | Python 3.13 / 3.14.7, native Windows | 11.7 / 14.6 s | – | MSVC builds python-lzf (and cityhash on 3.14) |
| 2026-10-30 | big plan MK1: `mvftoms.py -f --quack 0` | MK1 fixture, 7 antennas, 19 dumps × 64 ch | 2.75 s (2.9 s in the check) | 316 MB | setuptools<81 for `pkg_resources` |
| 2026-10-30 | big plan MK1: `examples/check_meerkat_loader.py --large` | fixture + 1.36 GB L-band-scale set | 21.4 s | 5.6 GB (writer), 2.0 GB loader child | run `outputs/mk1-20261030-03` |
| 2026-10-30 | big plan MK1: `rang.meerkat` loader, one dump chunk | 64 antennas, 4,096 ch, 2,016 rows | 0.75 s (dask read 0.19 s) | 2.0 GB VmHWM | DASK_NUM_WORKERS=4 |
| 2026-10-30 | big plan MK1: `examples/fetch_meerkat_mvf.py --native-flags` | fixture, 3 antennas | 0.78 s | 262 MB | 5 chunks, 57 rows |
| 2026-10-30 | big plan MK1: pytest `tests/test_mk1_meerkat.py` | 8 tests | 4.1 s | 307 MB |  |
| 2026-10-30 | big plan MK1: `bash tools/check-all.sh` | worktree | 124 s | – | `overall: PASS`, 669 passed, 9 skipped; log `outputs/mk1-20261030-check-all.log` |
| 2026-10-30 | big plan DF-IO: `docker build` `rang-formats-oracle:20261030` | four venvs, DDFacet and killMS built from sdists | 206.7 s | – | then 10.0 s (GLib layer), 1.0-1.1 s (measures data layers); one failed apt attempt 9.7 s |
| 2026-10-30 | big plan DF-IO: `uv venv` + editable install with the extension build | worktree | 78.1 s | – |  |
| 2026-10-30 | big plan DF-IO: `cargo test --release --lib blosc` | core | 61.9 s | – | 7 tests |
| 2026-10-30 | big plan DF-IO: `maturin develop --release` | core | 75.0 s | – | after the blosc fix |
| 2026-10-30 | big plan DF-IO: CASA 6.7.6 `flagmanager(mode='save')` probe | `c.ms` copy | 2.3 s | – | before freezing |
| 2026-10-30 | big plan DF-IO: `check_formats.py ct` (frozen `-01`; post hoc `-02`) | 5 CASA tables, 4 synthetic, 15 `applycal` | 24.3 s; 23.6 s | 765,512 KB; 642,584 KB | `applycal` ×15 18.4 s; `gaincal` T 1.7 s; python-casacore dumps 0.4 s; core read 0.01 s and write 0.06 s per table |
| 2026-10-30 | big plan DF-IO: `check_formats.py qc` (`-03`) | 2 stores (16 × 64 × 4 × 1 × 4; delay 16 × 2048), 5 QuartiCal applies | 187.3 s | 350,812 KB | delay solve 46.6 s; `xds_from_zarr` ×5 11.5 s; `load_from` apply ×5 101.2 s; core read 3-10 ms, write 7-21 ms |
| 2026-10-30 | big plan DF-IO: `check_formats.py sky` (`-03`; post hoc `-04`) | 196 components; 192 rows × 2048 ch × 4 | 36.6 s; 50.0 s | 88,664 KB; 89,704 KB | Crystalball 0.4.3 15.4 s; core predict 0.94 s; WSClean 3.7 clean + source list 3.3 s; DicoModel read 1 ms |
| 2026-10-30 | big plan DF-IO: `check_formats.py h5` (frozen `-01`; post hoc `-03`, `-04`) | 32 × 2048 × 4 × 1 × 2 | 2.4 s; 9.4 s; 9.2 s | 193,432 KB; 184,480 KB; 245,876 KB | losoto read, make, list 3.1 s; CASA split 3.7 s; DP3 6.6.0 applycal 1.3 s; core write 0.07 s (16.8 MB) |
| 2026-10-30 | big plan DF-IO: `check_formats.py kms` (`-03`) | 2 files, 3 × 2 × 4 × 2 × 2 × 2 | 2.1 s | 47,272 KB | killMS `MergeSols.py` 1.8 s (container) |
| 2026-10-30 | big plan DF-IO: `check_formats.py fv` (`-01`) | `c.ms` copy | 6.2 s | 58,520 KB | `flagmanager` list + restore 5.8 s; core save 0.03 s |
| 2026-10-30 | big plan DF-IO: `pytest tests/test_dfio_formats.py` | – | 0.3 s | – | 16 tests |
| 2026-10-31 | big plan DF-IO: `tools/check-all.sh` | worktree | 587 s (first run: FAIL on a stale `docs/cli.md` and trailing blanks in this file, both fixed); the final run's time is in its log | – | final run `overall: PASS`, log `outputs/dfio-20261030-check-all.log` |
| 2026-10-30 | big plan T1: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin pip casacure==3.8.35` | worktree | 87.5 s | 1.21 GB | builds the extension |
| 2026-10-30 | big plan T1: scratch inventory, `core_ms` vs casacure | 5 fixture MSs, 70 tables, 665 columns | 1.20 s | 165 MB | includes extracting the 45 MB zip (82 MB) |
| 2026-10-30 | big plan T1: container python-casacore probes (string array, ragged column) | synthetic tables | < 2 s each | — | `rang-ms-reader:local` |
| 2026-10-30 | big plan T1: `pytest tests/test_t1_casacure_oracle.py` | fixture zip | 2.7 s (3.3 s process) | 238 MB | 15 passed |
| 2026-10-30 | big plan T1: `tools/wheel/build.py` (Linux) | worktree | 181.8 s | 1.14 GB | `CARGO_BUILD_JOBS=4`, shared host |
| 2026-10-30 | big plan T1: `tools/wheel/test.py --python 3.10 --fixture-cache` (WSL) | Linux wheel | 24.6 s | 256 MB | fixture downloaded 4.9 s; pytest 15.7 s; 52 passed |
| 2026-10-30 | big plan T1: same, `--python 3.14`, warm cache | Linux wheel | 18.4 s | 261 MB | fixture verify 0.5 s; pytest 16.9 s; 52 passed |
| 2026-10-30 | big plan T1: `actionlint` (`uv tool run --from actionlint-py`) | `wheels.yml` | 0.9 s | — | clean |
| 2026-10-30 | big plan T1: Windows: `uv venv` + editable install as above | worktree | 269.9 s | — | includes the extension build; shared host |
| 2026-10-30 | big plan T1: Windows: `pytest` T1 + `test_core_backends.py` | fixture zip | 12.3 s | — | 28 passed |
| 2026-10-30 | big plan T1: Windows: `tools\wheel\build.py` | worktree | 226.3 s | — | `win_amd64` wheel |
| 2026-10-30 | big plan T1: Windows: `tools\wheel\test.py --python 3.10 --fixture-cache` | Windows wheel | 38.3 s | — | fixture downloaded 4.6 s; pytest 24.6 s; 47 passed, 5 P7 skips |
| 2026-10-30 | big plan T1: Windows: same, `--python 3.14` | Windows wheel | 28.1 s | — | pytest 24.3 s |
| 2026-10-31 | big plan T1: Windows: `tools\wheel\test.py` pip branch (uv removed from PATH), CPython 3.14 | Windows wheel | 50.3 s | — | venv 6.4 s, pip install 28.7 s, fixture 0.7 s, pytest 13.4 s; PASS |
| 2026-10-30 | big plan T1: `bash tools/check-all.sh` (`OPENBLAS_NUM_THREADS=1 RAYON_NUM_THREADS=4`) | branch at `9ce0332` | 1,291 s including the lock wait | 1.89 GB | PASS; pytest 682 passed, 13 skipped in 322 s |
| 2026-10-31 | big plan T1: Windows: `python -m rang.check` | branch at `9ce0332` | 696.5 s | — | PASS; pytest 651 passed, 44 skipped in 151 s |
| 2026-10-30 | big plan E5: `git clone --depth 1 --branch v3.8.1 casacore` |  | 4.6 s | – | format reference, scratch |
| 2026-10-30 | big plan E5: `git clone --depth 1 --branch v3.8.1 python-casacore` |  | 2.0 s | – | storage option, `tabledefinehypercolumn` |
| 2026-10-30 | big plan E5: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin pip casacure==3.8.35` | worktree | 83.6 s | – | builds the extension |
| 2026-10-30 | big plan E5: determinism inventory, python-casacore 3.8.1, 8 containers | 9 probes × 4 runs | 4.4–5.3 s | – | pre-freeze scratch, three passes |
| 2026-10-30 | big plan E5: MultiFile gap probe, 4 containers | 2 tables | ~5 s | – | pre-freeze scratch, not timed precisely |
| 2026-10-30 | big plan E5: python-ptrace syscall trace of an ISM creation in the container | 1 table | >120 s, stopped | – | abandoned (too slow); the host's strace needs a newer glibc than the image |
| 2026-10-30 | big plan E5: `cargo check --release --all-targets` (core) | `core/` | 2–7 s | – | incremental, about 15 runs |
| 2026-10-30/31 | big plan E5: `maturin develop --release` | extension | 50–235 s | – | ten builds |
| 2026-10-31 | big plan E5: `cargo test` (core, 128 tests) | `core/` | 33 s | – | build included |
| 2026-10-31 | big plan E5: clippy (core, extension), fmt, ruff, `git diff --check` | repo | 5.8–14 s | – |  |
| 2026-10-31 | big plan E5: `pytest` of the E3, E4 and E5 table tests |  | 4.7–5.0 s | – | 25 passed, 1 skipped |
| 2026-10-31 | big plan E5: oracle `write` + `write-mf` (`oracle`, `-twin`, `-perturb`) | 23 cases | 2.4 / 2.2 / 2.3 s | – | containers; 217 MB each |
| 2026-10-31 | big plan E5: `check_ms_rest.py cases` | 23 cases | 1.1 s | – |  |
| 2026-10-31 | big plan E5: `check_ms_rest.py determinism` | 2 × 23 cases | 2.8 s | – |  |
| 2026-10-31 | big plan E5: `check_ms_rest.py readback` | 111 tables | 10.3 s | – | container 4.3 s, plus 4 MemoryStMan containers |
| 2026-10-31 | big plan E5: `check_ms_rest.py refusals` | 3 attempts | 0.1 s | – |  |
| 2026-10-31 | big plan E5: `check_ms_rest.py regress` | E3 and E4 oracles | 6.9 s | – |  |
| 2026-10-31 | big plan E5: `check_ms_rest.py serialisation` | 111 tables | 0.2 s | – |  |
| 2026-10-31 | big plan E5: `check_ms_rest.py posthoc` | 2 cases | 0.1 s | – | post hoc |
| 2026-10-31 | big plan E5: `bash tools/check-all.sh` | repo | 327 s | – | PASS: root 23, core 128 Rust tests; pytest 655 passed, 6 skipped (137 s); log `outputs/e5-20261031-check-all.log` |
| 2026-10-30 | big plan A-FLAG: curl AOFlagger v3.5.0 tarball (gitlab) | 989 KB | 0.95 s | – | read as data |
| 2026-10-30 | big plan A-FLAG: `docker build` `rang-aflag-aoflagger:3.5.0` (KERN-10 debs) | Dockerfile | 91.1 s | – | 427 MB image |
| 2026-10-30 | big plan A-FLAG: `uv venv` + `uv pip install -e .[pointing,beam,test,imaging]` (worktree) | repo | 202.6 s | 1.1 GB | builds `rang._core` |
| 2026-10-30 | big plan A-FLAG: `uv venv` + Tricolour 0.2.1 lock (RV1 resolution) | 26 pins | 0.9 s | – | cached wheels; freeze identical to RV1 |
| 2026-10-30 | big plan A-FLAG: AOFlagger probes in the container | synthetic | 0.5–2 s each | – | about 15 probes |
| 2026-10-30 | big plan A-FLAG: `tricolour_dump.py` (Tricolour 0.2.1, Numba 0.60) | 4 controls, 16 steps | 89.2 s | 413 MB | includes Numba compilation; gate PASS |
| 2026-10-30 | big plan A-FLAG: `oracle_aoflagger.py stages` (AOFlagger 3.5.0) | 12 container runs | 19.6 s | 81–86 MB | 0.99–1.28 s per run, 99 % CPU |
| 2026-10-30 | big plan A-FLAG: `oracle_aoflagger.py hybrid` (frozen, void) | 4 runs | 12.7 s | – |  |
| 2026-10-30 | big plan A-FLAG: `oracle_aoflagger.py chain` port / mapped / tuned | 4 controls each | 3.3 / 19.0 / 20.3 s | – | 4 container runs per control for the AOFlagger chains |
| 2026-10-30 | big plan A-FLAG: `run_core_flags.py` (fresh port run) | 4 controls | 3.6 s | 109 MB | 199 % CPU at `RAYON=4` |
| 2026-10-30 | big plan A-FLAG: `oracle_aoflagger.py port-cost` | 4 controls × 2 thread counts | 0.7–1.8 s each | 84–94 MB |  |
| 2026-10-31 | big plan A-FLAG: `oracle_aoflagger.py hybrid` (post hoc `-10`) | 4 runs, about 24,000 images each | 13.7 s | – |  |
| 2026-10-31 | big plan A-FLAG: `oracle_aoflagger.py stages` / `chain mapped` (post hoc) |  | 12.0 / 9.2 s | – |  |
| 2026-10-31 | big plan A-FLAG: `tricolour_dump.py` (post hoc `-14`) | 4 controls | 41.7 s | 331 MB | Numba cache warm |
| 2026-10-31 | big plan A-FLAG: `s1_values.py` (post hoc `-15`) | 4 controls | 37.0 s | 198 MB |  |
| 2026-10-31 | big plan A-FLAG: `compare_aoflagger.py` | all runs | 139.6 s | 152 MB | first full run 101.3 s |
| 2026-10-31 | big plan A-FLAG: `bash tools/check-all.sh` | worktree `54dd65e` | 719 s | – | `overall: PASS`, 674 passed, 14 skipped; load 3–6 |
| 2026-10-31 | big plan A-FLAG: `bash tools/check-all.sh` | worktree `fd9b09b` (final code) | 848 s | – | `overall: PASS`, 674 passed, 14 skipped (pytest 133 s); log `outputs/aflag-20261031-check-all.log` |
| 2026-10-31 | big plan DF2c: `uv venv -p 3.14` + `uv pip install -e '.[pointing,beam,test,imaging]' ruff maturin pip` | worktree | 2 min 57 s | 1.14 GB | builds `rang._core` |
| 2026-10-31 | big plan DF2c: `precondition_luno_array.py` (base / after) | K slice, four stations | 15.0 / 16.0 s | 340 / 342 MB | pass, identical |
| 2026-10-31 | big plan DF2c: `precondition_luno_1830.py` (base / after) | K slice | 12.4 / 13.8 s | 307 / 306 MB | pass, identical |
| 2026-10-31 | big plan DF2c: `reimage_df2c.py chunk0 --gridders wstack` (base) | L1 `original`, C1 `closure-outlier` | 1 min 31 s | 10.2 GB | state 41.6 s |
| 2026-10-31 | big plan DF2c: `reimage_df2c.py l2 --gridders wstack` (base) | L2 stored `original` | 33.8 s | 4.38 GB |  |
| 2026-10-31 | big plan DF2c: pytest, the DF2c, DF2b, CLI, docs and five campaign test files | 106 tests | 5.3 s | 94 MB | 105 passed, 1 skipped |
| 2026-10-31 | big plan DF2c: `reimage_df2c.py chunk0` | L1, L1-M ×3, C1: 32 arms | 6 min 58 s | 10.6 GB | load 6–8 |
| 2026-10-31 | big plan DF2c: `reimage_df2c.py l2` | L2 stored, scalar: 12 arms | 1 min 48 s | 4.65 GB |  |
| 2026-10-31 | big plan DF2c: `reimage_df2c.py default` ×3, `summary` (first failed: path; repeated) |  | < 1 s each | – |  |
| 2026-10-31 | big plan DF2c: `rang-core campaign-array run --smoke --stations 0-3 --gridder wgrid` | four stations | 12.1 s | 225 MB |  |
| 2026-10-31 | big plan DF2c: `rang-core campaign-1830 run --model stored --smoke --stations 0-3 --gridder wgrid` | four stations | 6.8 s | 168 MB |  |
| 2026-10-31 | big plan DF2c: `core_campaign_fieldmodel.run(..., 'stored', gridder='wgrid')` | four stations | 11.5 s | 225 MB |  |
| 2026-10-31 | big plan DF2c: `core_campaign_closure.run(..., gridder='wgrid')` (first: no cargo on PATH; repeated) | four stations | 0.3 / 17.8 s | 39 / 284 MB |  |
| 2026-10-31 | big plan DF2c: `bash tools/check-all.sh` (takes the host lock itself; not wrapped) | worktree at `37c221c` | 10 min 17 s | – | **PASS**: Rust tests, clippy, fmt, extension build, ruff, format, diff check; pytest 696 passed, 16 skipped in 198.9 s; log `outputs/df2c-20261031-check-all.log` |
| 2026-10-31 | big plan DF2c: pytest `tests/test_pc1_preconditions.py -rs` | L1 and L2 preconditions | 17.9 s | – | 2 passed, not skipped |
| 2026-10-30 | big plan L5-C: `uv venv` + `uv pip install -e .[pointing,beam,test,imaging,formats]` (L5-C worktree) | public PyPI | 166 s | 1.15 GB | builds the extension |
| 2026-10-30 | big plan L5-C: CASA 6.7.6 `gaincal` environment smokes 1–4 (L5-C) | synthetic copy of O-CASA's slice MS | 3.5–6 s each | ≈ 300 MB | scratch, deleted |
| 2026-10-30 | big plan L5-C: `oracle_casa_gaincal.py run fixture` (labelled smoke `l5c-20261031-00-smoke`) | fixture `work.ms` | 136 s | 308 MB container | deleted |
| 2026-10-30 | big plan L5-C: `oracle_casa_gaincal.py run fixture` (`l5c-20261031-01`) | fixture `work.ms`, 128 chunks | 92.9 s | 302 MB container | G solve 20.1 s (128 calls, 0.134 s each), T 16.1 s, restarts 12–14 s each, apply 3.3 s |
| 2026-10-30 | big plan L5-C: `oracle_casa_gaincal.py run slice` (`l5c-20261031-01`) | `luno-solve-20261029-02/work.ms`, 64 chunks | 92.0 s | 287 MB container | G solve 8.7 s (64 calls, 0.113 s), T 18.0 s, restarts 10–12 s, apply 7.0 s |
| 2026-10-30 | big plan L5-C: `compare_l5c.py compare fixture / slice` | `-01` | 6.8 s / 10.4 s | 729 / 555 MB | core D 0.049 / 0.096 s wall at 4 threads |
| 2026-10-30 | big plan L5-C: `bash tools/check-all.sh` (L5-C) | branch `l5c-casa-gaincal` | 557.6 s | 1.98 GB | overall PASS; pytest 686 passed, 15 skipped |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `uv venv` + editable install (`pointing,beam,test,imaging,notebook`, ruff, maturin, pip) | worktree | 169.4 s | — | includes the extension build; shared host |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `docker pull cartavis/carta:6.0.0` | Docker Hub | 20.2 s | — | 312 MB image, digest `sha256:951834b9…f79f2` |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `docker pull selenium/standalone-chromium@sha256:c7c17cd7…` | Docker Hub | 103.2 s | — | 2.29 GB image (155.0) |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `git clone --depth 1 --branch v1.2.0 carta-python` | GitHub | not timed (seconds) | — | read as data, scratch |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `uv pip install` carta-python at `989af8ed` + selenium, requests, simplejson | PyPI + GitHub | 7.6 s | — | selenium 4.52.0, simplejson 4.2.0 |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: scratch probes (headless session, open, snapshot) | whole-array dirty image | 12.6 s each | — | first probe drew an empty raster (no WebGL); SwiftShader flags fixed it |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: live acceptance notebook (start containers, both images, snapshots, stop) | whole-array image; LUNO slice | 35.7 s | 606 MB | open 7.1 s + snapshot 2.3 s; cube 2.0 s + open 0.27 s; two earlier attempts failed (root-owned mount, top-level-relative path), fixed |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `pytest tests/test_nb_carta.py`, `RANG_NOTEBOOK_CARTA=1`, backend up | worktree | 11.0 s | — | 15 passed |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: nbconvert notebook 04, switch on | fixture | 19.9 s | — | cell opened the dirty image and showed the snapshot |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: papermill notebook 04 via `docs/execute_notebooks.py` `execute`, switch off | fixture | 8.2 s | — | skip line printed |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: Windows: `pytest` of the scratch copy, main mirror's `.venv` | Windows | 2.3 s | — | 8 passed, 7 skipped |
| 2026-10-31 | big plan NB-CARTA: big plan NB-CARTA: `bash tools/check-all.sh` | branch at `654c61e` | 502.4 s including the lock wait | 2.06 GB | `overall: PASS`; pytest 731 passed, 14 skipped in 172.9 s |
| 2026-10-31 | big plan W4: `uv venv` + editable install, all extras | worktree | 190 s | – | extension built by maturin |
| 2026-10-31 | big plan W4: `bash tools/check-all.sh` | `17653e4` | 730 s | – | `overall: PASS`; pytest 784 passed, 10 skipped in 383.1 s (load 5–7) |
| 2026-10-31 | big plan W4: determinism matrix (8 processes) | synthetic P1/P2/DF2b/P3 cases | 6 s | – | every hash identical |
| 2026-10-31 | big plan W4: `tools/wheel/build.py --sdist` | `17653e4` | 181 s | – | maturin 180.2 s; wheel 3.19 MB, 95 entries |
| 2026-10-31 | big plan W4: `twine check` | wheel + sdist | 5 s | – | pass |
| 2026-10-31 | big plan W4: pip-audit 2.10.1 | worktree venv | 31 s | – | no known vulnerabilities |
| 2026-10-31 | big plan W4: bandit / vulture / radon | `python/rang` | 4 s / 2.7 s / 2.6 s | – | no security finding; one unused argument |
| 2026-10-31 | big plan W4: clippy `--all-features -D warnings` (core, `gpu`) | worktree | 37.5 s | – | pass |
| 2026-10-31 | big plan W4: clippy pedantic core / ext / root | worktree | 7.3 s / 48.1 s / 1.5 s | – | 4,804 pedantic warnings in core, none promoted |
| 2026-10-31 | big plan W4: `cargo doc --no-deps --all-features` | core | 4.5 s | – | no warnings |
| 2026-10-31 | big plan W4: `cargo test --release --features gpu` | core | 327.3 s | – | 135 passed (6 more than the check runs) |
| 2026-10-31 | big plan W4: `cargo install --locked cargo-audit` (0.22.2) | crates.io | 213.7 s | – | |
| 2026-10-31 | big plan W4: `cargo audit` core / `core/py` / root lock | worktree | 7.2 s / 2.2 s / 0.9 s | – | no advisory among 1,395 |
| 2026-10-31 | big plan W4-3: venv (`uv venv`, `uv pip install -e`) | worktree | 237 s | – | |
| 2026-10-31 | big plan W4-3: kernel parity before/after (`parity.py`) | 171 arrays | 1.8 s / < 2 s | – | byte-identical |
| 2026-10-31 | big plan W4-3: `check_c1.py` / `check_fluxstd.py`, no cargo | C1 frozen run / FS1 runs | 5.4 s / 0.23 s | – | equal to archives except wall time |
| 2026-10-31 | big plan W4-3: `maturin develop --release` | `core/py` | 0.9 s (a wrong first invocation 67.5 s) | – | |
| 2026-10-31 | big plan W4-3: `tools/wheel/build.py` | branch `0cebcbe` | 190.3 s | – | 3.2 MB wheel |
| 2026-10-31 | big plan W4-3: `tools/wheel/test.py` (3.14) | that wheel | 28.3 s | – | PASS, 56 passed |
| 2026-10-31 | big plan W4-3: r05 rerun | that wheel | 0.95 s | – | both kernels ran |
| 2026-10-31 | big plan W4-3: `bash tools/check-all.sh` | `0cebcbe` | 672.6 s (lock wait included; pytest 301.5 s) | – | overall PASS, 735 passed, 19 skipped |
| 2026-10-31 | big plan W4-5: `uv venv` + `uv pip install -e ".[pointing,beam,test,imaging]"` + tools | worktree | 245 s | – | includes the extension build |
| 2026-10-31 | big plan W4-5: `maturin sdist` (1.16.0) before / after the exclude list | worktree | 1.3 s / 1.0 s | – | 1,012 → 250 entries, 5,401,998 → 1,216,930 B |
| 2026-10-31 | big plan W4-5: `tools/wheel/build.py OUT --sdist` | worktree | 179.6 s / 181.2 s | – | host wheel (manylinux_2_35_x86_64) and sdist; `twine check --strict` 0.5 s, PASSED |
| 2026-10-31 | big plan W4-5: `maturin build --release --locked` from the unpacked sdist | sdist | 196.4 s / 194.0 s | – | then the wheel test subset from the sdist's tests, 15.7 s |
| 2026-10-31 | big plan W4-5: `actionlint` both workflows | worktree | 0.7 s | – | 0 errors |
| 2026-10-31 | big plan W4-5: `tools/check-all.sh` | worktree | 1278 s (lock wait included) | – | `overall: PASS`, log `outputs/w4-5-20261031-check-all.log` |
| 2026-10-31 | big plan W4-1: `uv venv` + `uv pip install -e .[pointing,beam,test,imaging,formats]` | public PyPI | 230 s | – | builds the extension |
| 2026-10-31 | big plan W4-1: acceptance `before` (identity, K/L1/L2 pre, L1/L2/L1-M/C1 checks, L5 fixture sweep, L1 smoke) | `outputs/w4-1-20261031-01/before` | 20.1 + 4.0 + 19.8 + 7.0 + 8.7 + 18.6 + 5.8 + 12.2 + 37.8 + 15.4 s | – | at ecccbf0 |
| 2026-10-31 | big plan W4-1: acceptance `after` (same cases) | `outputs/w4-1-20261031-01/after` | 14.6 + 2.9 + 16.2 + 5.6 + 4.5 + 16.7 + 6.4 + 12.4 + 39.0 + 14.3 s | – | at eca9061; identical apart from the new fields |
| 2026-10-31 | big plan W4-1: `maturin develop --release` | worktree | 188 s | – |  |
| 2026-10-31 | big plan W4-1: `cargo test --release --lib solve::` | core | 173 s build, 0.9 s tests | – | 15 pass |
| 2026-10-31 | big plan W4-1: r02 / r05 (wheel in a scratch repository) | `outputs/w4-1-20261031-01` | 1.1 s / 0.9 s | – | wheel build 1 s (target reused) |
| 2026-10-31 | big plan W4-1: `bash tools/check-all.sh` | branch `w4-1-receipts` | 1156 s (lock wait included) | – | overall PASS; pytest 750 passed, 18 skipped |
| 2026-10-31 | big plan E6: `git clone --depth 1 --branch v3.8.1 casacore` (and v3.7.1) |  | 4.4 s | – | format reference, scratch |
| 2026-10-31 | big plan E6: KERN-10 package probe (container, network) |  | 54.5 s | – | deb versions before pinning |
| 2026-10-31 | big plan E6: `build.sh rang-casacore-cpp:3.7.1` (first build) | Dockerfile | 83.4 s | – | apt from KERN-10 |
| 2026-10-31 | big plan E6: `build.sh` rebuilds with `oracle.cc` |  | 6.9 s / 1.8 s | – | cached layers; the second in the frozen run |
| 2026-10-31 | big plan E6: `uv venv` + `uv pip install -e '.[pointing,beam,test,imaging,casacure]' ruff maturin pip` | worktree | 186 s | – | builds the extension |
| 2026-10-31 | big plan E6: pre-freeze probes (python-casacore, C++, MultiFile continuation), 3 runs each |  | 1.6–5 s | – | scratch |
| 2026-10-31 | big plan E6: `cargo check --release` (core) | `core/` | 5.8–13 s | – | incremental, about 15 runs |
| 2026-10-31 | big plan E6: `maturin develop --release` | extension | 190–200 s | – | eight builds |
| 2026-10-31 | big plan E6: `cargo test --release` (core, 131 tests) | `core/` | 177 s | – | build included |
| 2026-10-31 | big plan E6: `pytest` E3, E4, E5, T1 table tests / E6 tests |  | 8.9 s / 0.3 s | – | 44 passed / 6 passed, 1 skipped |
| 2026-10-31 | big plan E6: frozen `oracle` (python-casacore write + 4 write-mf + 6 C++ cases) | 21 cases + H-mfh5 | 8.8 s | – | twin 8.2 s, perturbed 8.2 s |
| 2026-10-31 | big plan E6: `check_ms_final.py cases` | 21 cases | 0.8 s | – |  |
| 2026-10-31 | big plan E6: `check_ms_final.py determinism` | 2 × 21 cases | 2.0 s | – |  |
| 2026-10-31 | big plan E6: `check_ms_final.py readback` | 21 tables | 12.9 s | – | container included |
| 2026-10-31 | big plan E6: `check_ms_final.py refusals` | 5 attempts | 1.1 s | – | one python-casacore container |
| 2026-10-31 | big plan E6: `check_ms_final.py regress` | E3, E4, E5 oracles | 16.1 s | – |  |
| 2026-10-31 | big plan E6: `check_ms_final.py serialisation`, `crossversion`, `summary`, `posthoc` |  | 0.3 s each | – |  |
| 2026-10-31 | big plan E6: `bash tools/check-all.sh` | repo | 1111 s | – | FAIL: core `cargo fmt --check` only (formatting after the frozen run); log `outputs/e6-20261031-check-all.log` |
| 2026-11-02 | big plan E6: `bash tools/check-all.sh` | repo | 754 s | – | PASS: root 23, core 131 Rust tests; pytest 756 passed, 17 skipped (295 s); log `outputs/e6-20261102-check-all.log` |
| 2026-11-02 | clean-major-cycles: `cargo test --release` new tests, first build | Windows worktree | 4 min 24 s, then 4 min 47 s | – | 5 new tests; contended host |
| 2026-11-02 | clean-major-cycles: `cargo build --release --example clean_major_cycles` | Windows worktree | 4 min 50 s; 1 min 29 s after the timing-mode edit | – | contended host |
| 2026-11-02 | clean-major-cycles: `lake build`, first in the worktree, one error | Windows, competing with the smoke run | 14 min 6 s | – | rebuilds all RangFormal files |
| 2026-11-02 | clean-major-cycles: `lake build` after the fix | Windows worktree | 1 min 47 s | – | 46 theorems on the standard axioms |
| 2026-11-02 | clean-major-cycles: `cargo test --release` full | Windows worktree | 5 min 3 s | – | 134 passed |
| 2026-11-02 | clean-major-cycles: smoke run of the example, 512² only, stopped by hand | Windows, competing with Lean | not timed; killed near the end | – | 112 table rows; earlier schemes, cap 60 |
| 2026-11-02 | clean-major-cycles: `clean_major_cycles` final run | `de303bf`, 16 threads | 1,314.2 s, PROVISIONAL | – | 158 runs; contended host, CPU time not recorded; over the 15 min asked for |
| 2026-11-02 | clean-major-cycles: `CLEAN_MAJOR_TIMING=1`, 1 rayon thread | Windows | 95.8 s, PROVISIONAL | – | crossover and 4 schemes on one sky |
| 2026-11-02 | clean-major-cycles: `CLEAN_MAJOR_TIMING=1`, 16 threads | Windows | 37.5 s, PROVISIONAL | – | the same |
| 2026-11-02 | clean-major-cycles: pre-commit check (fmt, clippy, test, `lake build`) | Windows worktree, before `9f07507` | not timed separately | – | 134 passed; contended host |
| 2026-10-31 | big plan W4-2: uv venv + editable install (WSL) | worktree | 226 s | – | includes the extension build |
| 2026-10-31 | big plan W4-2: `maturin develop --release` (WSL) | after the Rust changes | 187 s | – | 73 s at setup, 50 s after the merge |
| 2026-10-31 | big plan W4-2: fmt, clippy core and ext, blosc tests (WSL) | branch | 198 s | – | all pass |
| 2026-10-31 | big plan W4-2: pytest full (WSL, cargo not on PATH) | branch, first build | 306 s | – | 721 passed; 9 `test_core_closure` failures from the missing `cargo` (pre-W4-3 standalone build) |
| 2026-10-31 | big plan W4-2: base `ecccbf0` unpack + venv + build | `~/Build/tmp` | 198 s | – | identity reference |
| 2026-10-31 | big plan W4-2: identity suite, base / head | 33 steps | 244 s / 249 s | 1.9 GB (phase3c-a) | statuses equal |
| 2026-10-31 | big plan W4-2: `rang-core backends compare` | base vs head | 7 s | – | 572 non-numerical failures, 0 numerical |
| 2026-10-31 | big plan W4-2: phase1/2/3c-a + bench-f rerun, base and head | git-checkout base | about 60 s | – | identical but for 3 `rust_seconds` |
| 2026-10-31 | big plan W4-2: cold gpu cost (clippy, test, both features) | throwaway target | 639 s | – | table above |
| 2026-10-31 | big plan W4-2: targeted pytest after the merge (9 files) | branch + `fdf186b` | 41 s | – | 83 passed |
| 2026-10-31 | big plan W4-2: Windows uv venv + editable install | Windows worktree | 258 s | – | includes the extension build |
| 2026-10-31 | big plan W4-2: Windows `python -m rang.check`, first run | CRLF checkout, branch + `fdf186b` | not recorded | – | FAIL: 20 `test_p11_extract` (CRLF), 4 df2c (run scripts); cold GPU steps pass, 136 tests |
| 2026-11-02 | big plan W4-2: Windows `python -m rang.check`, LF checkout | branch + `d03a95a` | 1,829 s | – | FAIL: 4 df2c (run scripts) |
| 2026-11-02 | big plan W4-2: Windows `python -m rang.check`, LF checkout | branch + `9813608`, `as_posix` only | 1,843 s | – | FAIL: 1 df2c (`None` from `mem_available_gib`) |
| 2026-11-02 | big plan W4-2: Windows `cargo test --features gpu gpu:: --nocapture` | RTX 4070 Ti | 353 s (build included) | – | 6 of 6 pass, no skip |
| 2026-11-02 | big plan W4-2: Windows `python -m rang.check`, final | final code | 1,008 s | – | PASS, 753 passed, 54 skipped |
| 2026-11-02 | big plan W4-2: WSL `tools/check-all.sh` | branch + `d03a95a` | 3,013 s (with lock wait) | – | PASS, 780 passed, 20 skipped |
| 2026-11-02 | big plan W4-2: WSL `tools/check-all.sh`, final | final code | 4,117 s (with lock wait) | – | PASS, 787 passed, 20 skipped |
| 2026-10-31 | big plan DF5-O: `docker build` pfb-imaging 0.0.11 image (first; rebuilt for the xarray bound) | lock | 116 s; 76 s | – | 2.45 GB, `sha256:226e8e81…` |
| 2026-10-31 | big plan DF5-O: `simulate_df5_field.py` | 241,920 rows × 16 channels | 21.7 s | 857 MB | 4 threads; MS write 1.2 s, predict 4.9 s |
| 2026-10-31 | big plan DF5-O: WSClean 3.7 `-niter 0`, 16 channels | field.ms | 137 s | 122 MB | `-j 4`, `-no-reorder` |
| 2026-10-31 | big plan DF5-O: WSClean 3.7 Högbom (two runs) | field.ms | 675 s; 789 s | 282 MB | 7 major, 5,119 minor; bit-identical |
| 2026-10-31 | big plan DF5-O: WSClean 3.7 multiscale (two runs) | field.ms | 1,199 s; 1,437 s | 915 MB | 7 major, 40,819 minor |
| 2026-10-31 | big plan DF5-O: WSClean 3.7 multiscale, auto-mask, fit-spectral-pol 4 (two runs) | field.ms | 2,452 s; 2,182 s | 918 MB | 7 major, 84,749 minor |
| 2026-10-31 | big plan DF5-O: WSClean 3.7 arms, failed first launches (`-save-source-list`; read-only MS) | field.ms | ≤ 1 s; 147 s | 282 MB | deviations D1, D2 |
| 2026-10-31 | big plan DF5-O: pfb 0.0.11 `init` (each arm) | field.ms | 41–68 s | 544 MB | 4 threads; first attempt failed on xarray/zarr (42 s, D3) |
| 2026-10-31 | big plan DF5-O: pfb 0.0.11 `grid` (each arm) | xds | 43–76 s | 1,120 MB | 4 threads |
| 2026-10-31 | big plan DF5-O: pfb 0.0.11 `sara` (two runs) | dds | 5,020 s; 4,463 s | 5,479 MB | 10 major, not converged |
| 2026-10-31 | big plan DF5-O: pfb 0.0.11 `kclean`, failed on the tbb path (four runs) | dds | 10–14 s | 523 MB | deviation D4 |
| 2026-11-02 | big plan DF5-O: pfb 0.0.11 `kclean` with mop (two runs) | dds | 140 s; 154 s | 3,423 MB | 5 major |
| 2026-11-02 | big plan DF5-O: pfb 0.0.11 `kclean --no-mop-flux` (two runs) | dds | 111 s; 94 s | 3,419 MB | 5 major; bit-identical |
| 2026-10-31 | big plan DF5-O: `compare_df5o.py floor` | 16 channels × 200 CG, sweep | 3,986 s | 740 MB | 175–185 s per channel |
| 2026-11-02 | big plan DF5-O: `compare_df5o.py p2`; `measure` (12 runs) | FITS, field.npz | 20.1 s; 19–30 s each | 1,295 MB; 735 MB | 4 threads |
| 2026-11-02 | big plan DF5-O: `bash tools/check-all.sh` | repo | see log | – | PASS: root 23, core 129 Rust tests; pytest 693 passed, 15 skipped (527 s); log `outputs/df5o-20261102-check-all.log` |
| 2026-11-02 | big plan B1-3: uv venv + install | 78 s | 1.19 GB | builds the extension |
| 2026-11-02 | big plan B1-3: ESO137 names probe (`-00-probe-names`) | 0.41 s | 43 MB | one GET each, opcode scan |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-06-sim-F3` smoke, F3 R smoke | 11 s, 45 s | 2.2, 1.25 GB | superseded by `-33` |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-01-rerun-S3` | 59 s | 3.18 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-02-rerun-S1` | 157 s | 1.90 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-03-rerun-S4` | 391 s | 2.23 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-04-rerun-S5` | 792 s | 3.26 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-05-rerun-S2` | 1180 s | 6.39 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-07-sim-F2` | 26 s | 4.31 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-08-fixture` | 285 s | 0.45 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-10-F3-G` | 48 s | 1.02 GB | solver 41 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-11-F3-ii` | 59 s | 1.18 GB | solver 52 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-12-F3-R` | 65 s | 1.19 GB | solver 57 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-13-F2-G` | 291 s | 1.11 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-14-F2-ii` | 409 s | 1.27 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-15-F2-R` | killed | – | stopped by hand |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-33-sim-F3` | 52 s | 2.55 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-34-sim-F2` | 135 s | 6.09 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-35-F3-G` | 213 s | 1.43 GB | solver 165 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-36-F3-ii` | 244 s | 1.60 GB | solver 195 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-37-F3-R` | 250 s | 1.61 GB | solver 202 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-38-F2-G` | 523 s | 2.92 GB | solver 312 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-39-F2-ii` | 808 s | 2.95 GB | solver 579 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-40-F2-R` | 828 s | 2.99 GB | solver 585 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-41-F2-ii-average` | 772 s | 1.48 GB | solver 567 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-42-F2-R-average` | 821 s | 1.50 GB | solver 589 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-43-F2-free-G` | 627 s | 2.89 GB | solver 398 s, 3 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-44-F2-free-ii` | 838 s | 2.93 GB | solver 610 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-45-F2-free-R` | 979 s | 2.97 GB | solver 712 s, 4 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-46-S4-G` | killed | – | stopped by hand |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-58-S4-G` | 1547 s | 2.46 GB | solver 1488 s, 10 passes (4 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-59-S4-ii` | 210 s | 2.49 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-60-S4-R` | 285 s | 2.54 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-61-S5-G` | 3717 s | 3.89 GB | solver 3553 s, 10 passes (4 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-62-S5-ii` | 526 s | 3.89 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-63-S5-R` | 464 s | 3.89 GB | **failed** |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-64-S1-G` | 510 s | 1.78 GB | solver 461 s, 10 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-65-S1-ii` | 881 s | 1.78 GB | solver 834 s, 10 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-66-S1-R` | 940 s | 1.78 GB | solver 896 s, 10 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-67-S2-G` | 5665 s | 7.13 GB | solver 5320 s, 10 passes (4 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-68-S2-ii` | 5086 s | 7.34 GB | solver 4827 s, 10 passes (4 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-69-S2-R` | 5090 s | 7.32 GB | solver 4842 s, 10 passes (4 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-70-S4-ii` | 795 s | 2.59 GB | solver 714 s, 10 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-71-S4-R` | 1648 s | 2.70 GB | solver 1554 s, 10 passes (3 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-72-S5-ii` | 2296 s | 3.89 GB | solver 2153 s, 10 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-73-S5-R` | 2039 s | 3.89 GB | solver 1890 s, 10 passes (2 accepted) |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-74-posthoc-gains` | 536 s | 1.10 GB |  |
| 2026-11-02 | big plan B1-3: `b1-3-20261030-75-compare` | 4 s | 0.37 GB |  |
| 2026-11-02 | big plan B1-3: one S4 task, cProfile (3 attempts while optimising) | 29–31 s | – | 896 hand-bins |
| 2026-11-02 | big plan B1-3: `tests/test_b1_pointing_selfcal.py` | about 10 s | – | 18 tests |
| 2026-10-31 scratch diagnostics: `linesearch.py` (twice, F2), `stefcal_diag.py` (cap sweep, then with polishing), `conv.py` (toy), `halvings.py` (F3, F2, S4) | big plan B1-3: about 2–10 min each | – | not timed; scripts in `-74-posthoc-gains`, the F2 ones rerun there with a log |
| 2026-11-02 | big plan B1-3: F2 G smoke fit (4 passes, scratch), F2 simulation smoke | 3 min, 25 s | – | not timed; the first showed the slow convergence |
| 2026-11-02 | big plan B1-3: partial `compare` dry runs (twice) | seconds | – | not timed |
| 2026-11-02 | big plan B1-3: `bash tools/check-all.sh` | 17:35.65 | 1.74 GB | **overall: PASS**; pytest 679 passed, 9 skipped in 153.2 s; wall includes waiting for the host lock behind other tasks; log `outputs/b1-3-20261030-check-all.log`; ran on the code of the final commit (afterwards only this table changed) |
| 2026-11-02 | big plan W4-8: `uv venv` + editable install, all extras in the brief | – | 325 s | – | shared host |
| 2026-11-02 | big plan W4-8: `rang-core -h`, renderer install | – | seconds | – |  |
| 2026-11-02 | big plan W4-8: Quick start | – | 1.9 s | – | excluding the download |
| 2026-11-02 | big plan W4-8: `actionlint` (uv tool) | – | 1.9 s | – | clean |
| 2026-11-02 | big plan W4-8: `cffconvert --validate` (uv tool) | – | 6.1 s | – | valid |
| 2026-11-02 | big plan W4-8: `sphinx -W`, without executing notebooks | – | 58 s | – | passes |
| 2026-11-02 | big plan W4-8: `bash tools/check-all.sh`, first run | – | 3,023 s | – | FAIL, one test (above); most of it lock wait; pytest 377.6 s |
| 2026-11-02 | big plan W4-8: `bash tools/check-all.sh`, second run | – | 2031 s | – | `overall: PASS`, pytest 816 passed, 13 skipped in 212.2 s; includes lock wait |
| 2026-11-02 | big plan W4-8: `bash tools/check-all.sh`, third run, after merging `f376d4b` | – | 1697 s | – | `overall: PASS`, pytest 840 passed, 13 skipped in 246.1 s; includes lock wait |
| 2026-11-02 | big plan W4-8: `bash tools/check-all.sh`, final run, after merging `378b66b` | – | 1236 s | – | `overall: PASS`, pytest 858 passed, 13 skipped in 297.1 s; includes lock wait |
| 2026-11-02 | big plan W4-8: `bash tools/check-all.sh`, last run, after merging `4263f7c` (notes only) | – | 576 s | – | `overall: PASS`, pytest 858 passed, 13 skipped in 280.8 s; includes lock wait |
| 2026-11-02 | big plan W4-6: uv venv + editable install | WSL | 90 s | – |  |
| 2026-11-02 | big plan W4-6: identity suite, before / after | WSL | 8 s / 7 s | – | 20 cases |
| 2026-11-02 | big plan W4-6: pc1, p11 and backends tests, before / after | WSL | 23 s / 21 s | – | 37 passed |
| 2026-11-02 | big plan W4-6: `bash tools/check-all.sh` at `c658ec6` | WSL | 742 s | – | PASS; includes any lock wait; pytest 332 s |
| 2026-11-02 | big plan W4-6: `bash tools/check-all.sh` at `7fb4299` | WSL | 872 s | – | FAIL on the index test only; includes any lock wait; pytest 220 s |
| 2026-11-02 | big plan W4-6: uv venv + editable install | Windows | 190 s | – | includes the extension build |
| 2026-11-02 | big plan W4-6: `python -m rang.check` | Windows | 874 s | – | PASS with UTF-8 mode off; pytest 206 s |
| 2026-11-02 | big plan W4-6: `tools/wheel/build.py` / `test.py` | Windows | 136 s / 31 s | – | `PYTHONUTF8=0` |
| 2026-11-02 | big plan W4-6: actionlint | WSL | 0.9 s | – |  |
| 2026-11-02 | big plan FS2: `rsync` two tables | – | 10.9 s | – | 79,874 bytes |
| 2026-11-02 | big plan FS2: `curl` into selective `tar`, casarundata-2026.10.27-1 | – | 129 s | – | 352,724,572 bytes streamed, 8 files kept |
| 2026-11-02 | big plan FS2: `oracle_setjy.py --dump-tables` (docker) | `fs2-20261102-01` | 2.4 s | 30 MB | client |
| 2026-11-02 | big plan FS2: `oracle_setjy.py --fs2` (docker) | `fs2-20261102-01` | 781.6 s | 293 MB | container; control 40, PB2017 81, PB2013 67, secondary 157, epoch arm 408 s |
| 2026-11-02 | big plan FS2: `oracle_setjy.py --fs2-epoch` (docker) | `fs2-20261102-02` | 171.3 s | 31 MB | post hoc |
| 2026-11-02 | big plan FS2: `check_fluxstd.py --fs2` | runs 01, 02, FS1 run 01 | 0.3 s | 49 MB | |
| 2026-11-02 | big plan FS2: `bash tools/check-all.sh` | branch | 528.0 s | 1.99 GB | PASS, pytest 200.6 s |
| 2026-11-02 | big plan U4: `uv venv` + install, per tool | public PyPI, on D: | tigger 17.2 s, crystalball 18.2 s, casacure 15.8 s, pfb `[full]` 79.7 s | 46, 56, 39, 164 MB |  |
| 2026-11-02 | big plan U4: `pfb init`, `[full]` closure as resolved | DF5-O `field.ms` | 117.0 s | 484 MB | fails on `zarr_format` |
| 2026-11-02 | big plan U4: `pfb init`, `xarray<2026.4` | same | 96.5 s | 491 MB | exit 0 |
| 2026-11-02 | big plan U4: `pfb grid`, 256 px | same | 223.9 s | 620 MB | exit 0 |
| 2026-11-02 | big plan U4: `pfb kclean`, plain venv | same | 54.4 s | 463 MB | exit 1, threading layer |
| 2026-11-02 | big plan U4: `pfb kclean`, `LD_LIBRARY_PATH=<venv>/lib` | same | 179.0 s | 791 MB | exit 0 |
| 2026-11-02 | big plan U4: Tricolour PR venv install | `0.5.0-dev` + PR, Python 3.13 | 54.3 s | 105 MB |  |
| 2026-11-02 | big plan U4: Tricolour `pytest -m "not acceptance"` | rebased head | 31.3 s (warm) | 400 MB | 59 passed, 2 skipped; a first run without `zarr` took 123.5 s and stopped on the import |
| 2026-11-02 | big plan U4: `oracle_tricolour_050.py oracle` | 4 controls, rebased head, cold | 39.9 s | 735 MB | oracle total 30.2 s |
| 2026-11-02 | big plan U4: casacure `cargo fmt` + `clippy` | fix branch | 29.5 s | 428 MB |  |
| 2026-11-02 | big plan U4: casacure `maturin develop --release` | fix branch | 57.4 s | 576 MB |  |
| 2026-11-02 | big plan U4: casacure `cargo test --release --workspace` | fix branch | 52.5 s | 980 MB |  |
| 2026-11-02 | big plan U4: casacure `pytest tests/` (shim) | fix branch | 55.8 s | 246 MB | 471 passed |
| 2026-11-02 | big plan U4: `bash tools/check-all.sh` | this branch | 998.1 s (includes lock wait) | 2.11 GB | overall PASS; pytest 824 passed, 19 skipped. A first run (877.0 s) failed at collection: the briefed venv extras lack scipy; rerun with `.[pointing,beam,test,imaging,formats]` |
| 2026-11-02 | uv pip install editable venv | worktree | 227.5 s | – |  |
| 2026-11-02 | gmclean-bench simulate S1 / S2 / S3 (rang writer) | 1,814,400 rows × 8 × 4 | 36.5 / 36.8 / 206.9 s | 0.40 / 0.39 / 0.49 GB | PROVISIONAL (contended); DFT |
| 2026-11-02 | gmclean-bench WSClean `-niter 0` checks | 8 jobs, -j 16 | 300.0 s | 0.64 GB | PROVISIONAL |
| 2026-11-02 | gmclean-bench prepare S1 / S2 / S3 / slice | exact dirty and PSF, ε 1e-9, noise images | 37.6 / 31.2 / 32.3 / 2.0 s | 2.5 GB | PROVISIONAL |
| 2026-11-02 | gmclean-bench WSClean 3.7 matrix, 36 jobs -j 16 | simulations and slice, fast and plain loop | 4,036 s | 0.78 GB | PROVISIONAL; plain loop 284-571 s per job |
| 2026-11-02 | gmclean-bench WSClean 3.7 matrix, 30 jobs -j 1 | fast loop, slice plain loop | 4,551 s | 0.78 GB | PROVISIONAL |
| 2026-11-02 | gmclean-bench WSClean plain loop S1 abs nominres -j 1 | 85,000 iterations | 924 s | 0.77 GB | PROVISIONAL; deconvolution 725 s |
| 2026-11-02 | gmclean-bench `tools/check-all.sh` | `62670bf` | 426 s | – | pass; shared host |
| 2026-11-02 | gmclean-bench `cargo build --release --bin gmclean` | `d94850e` | 215.4 s | – | contended |
| 2026-11-02 | gmclean-bench gmclean matrix, 8 jobs -j 16 / 8 jobs -j 1 | `d94850e` | 1,043 / 2,571 s | 2.48 GB | PROVISIONAL; not a speed comparison |
| 2026-11-02 | gmclean-bench gmclean S1 abs `-tau-min 0.9` / `-mgain 0.1` | `d94850e`, -j 16 | 601 / 479 s | 2.5 GB | PROVISIONAL |
| 2026-11-02 | gmclean-bench scoring | per simulated model, 4 threads | about 20 s | 2.6 GB | PROVISIONAL |
| 2026-11-02 | gmclean-bench gmclean rebuild and S1 abs -j 16 at `0d804e4` | 1,000,000 components (limit) | 177 / 111 s | 2.85 GB | PROVISIONAL |
| 2026-11-02 | gmclean: `cargo build --release` core, first (Windows) | worktree | 300 s | – | shared host |
| 2026-11-02 | gmclean: `cargo test --release` core, full (Windows) | 143 tests | 335 s | – | build included, load from other sessions |
| 2026-11-02 | gmclean: `cargo build --release` example and bin (WSL, ext4 target) | worktree | 126-263 s | – | |
| 2026-11-02 | gmclean_sim write, 1024² MS, NTFS | 241,920 rows × 8 | 78 s | – | 76 s in the table writer on NTFS |
| 2026-11-02 | gmclean_sim write, 1024² MS, ext4 | 241,920 rows × 8 | 4.2 s | – | same writer, 3.4 s |
| 2026-11-02 | gmclean_sim sim, 2048² sky, ext4 | 483,840 rows × 64 (1.5 GB) | 17-30 s | – | three skies |
| 2026-11-02 | gmclean binary, first version, `perf record`, 3 skies, 2048² | 31 M vis | 92-100 s each | 3.7 GB | load 17-26 |
| 2026-11-02 | gmclean_compare cmp1-cmp5 sweeps | 3 repeats, 2048² | 20-50 min each | – | interleaved, load 4-17 |
| 2026-11-02 | gmclean_sim minor, 3 skies, 5 repeats | 12 variants | about 10 min | – | load 6-12 |
| 2026-11-02 | WSClean 3.7 on 2048² skies, 3 repeats | `-j 8`, default accuracy | 22-39 s per job | – | load 4-16 |
| 2026-11-02 | gmclean S1 bisection, 4 builds and runs | `s1-abs`, `-j 16` | 74-411 s per run | – | `961e162` first bad; flock |
| 2026-11-02 | gmclean stop rules, S1, S2, S3 | 13 rules | 22-41 s per job | – | flock; load 4-10 |
| 2026-11-02 | gmclean S1 `-j 1` | 14.5 M vis | 151 s | – | bit-identical to `-j 16` (34 s) |
| 2026-11-02 | gmclean_sim bench, 1024², 5 repeats | 14 variants and kernels | about 6 min | – | machine load 7-12 recorded per repeat |
| 2026-11-02 | `lake build` with Gmclean.lean | formal | 203-552 s | – | |
| 2026-11-02 | gmclean quieter retest: `minor`, 2 skies, and `cmp6`, 5 repeats | 2048² | about 25 min | – | under the lock, load 2.6-8 |
| 2026-11-02 | `lake build` with Gridder.lean | formal, packages linked | 69 s (first build of the base 284 s) | – | Windows |
| 2026-11-02 | `gridder_gram_bench`, `point` sky | pass, operator, sweeps | 28 + 187 + 326 s | – | flock; load 1.4-9 |
| 2026-11-02 | gridder-gram whole jobs | 6 skies × 6 variants, `-j 8` | 20-67 s per job | – | flock; load 4-17 |
| 2026-11-02 | gmclean S1 `-mgain 0.1` | default, operator; 87 major cycles | 480, 140 s | – | flock; load 13-15 |
| 2026-11-02 | `gmclean_bench_compare.py score` | 20 jobs, 3 skies; budget; 4096² | about 6 min in all | – | flock; load 8-13 |
| 2026-11-02 | `lake build` with Gridder.lean | formal, packages linked | 69 s (first build of the base 284 s) | – | Windows |
| 2026-11-02 | `gridder_gram_bench`, `point` sky | pass, operator, sweeps | 28 + 187 + 326 s | – | flock; load 1.4-9 |
| 2026-11-02 | gridder-gram whole jobs | 6 skies × 6 variants, `-j 8` | 20-67 s per job | – | flock; load 4-17 |
| 2026-11-02 | gmclean S1 `-mgain 0.1` | default, operator; 87 major cycles | 480, 140 s | – | flock; load 13-15 |
| 2026-11-02 | `gmclean_bench_compare.py score` | 20 jobs, 3 skies; budget; 4096² | about 6 min in all | – | flock; load 8-13 |
| 2026-11-02 | `tools/check-all.sh`, `gmclean-bench` merge | `8ed836b` | 555 s | – | pass; a first run (462 s) failed only because `uv` was not on the launcher's PATH |
| 2026-11-02 | `tools/check-all.sh`, `gmclean` merge | `ef6d2ed`, `303478d`, `705085d` | 694, 534, 538 s | – | fail (ruff format, registry), fail (CLI page), pass |
| 2026-11-02 | `tools/check-all.sh`, `gridder-gram` merge | `ce03bf2` | 850 s | – | pass; the wall includes waiting for the heavy lock |
| 2026-11-02 | `lake build` of the merged formal tree (Windows) | `303478d`, `ce03bf2` | 116, 85 s | – | 50 and 73 audited theorems |
| 2026-11-02 | F1 `f1_adjoint_validate.py` | 2 problems, dense adjoint | 31 s | 1.5 GB | 4 CPUs |
| 2026-11-02 | F1 `f1_saliency.py --probe` | LUNO 1934−638 | 84 s | 20.7 GB | no saliency |
| 2026-11-02 | F1 `f1_saliency.py` | LUNO 1934−638, 60 cases | 27 min 55 s | 25.0 GB | 4 CPUs |
| 2026-11-02 | F1 `f1_saliency.py`, two stopped launches | clean adjoint, MINRES | 31 min; about 90 min | 15 GB | no result; replaced by the dense adjoint |
| 2026-11-02 | `perf record --call-graph fp`, gmclean S1 | `force-frame-pointers`, 499 Hz | 35 s | – | flock; load 5-9 |
| 2026-11-02 | gmclean S1, `2994c97` against `gmclean-opt2` | `-j 16`, three interleaved pairs under `perf stat` | 26.0-27.0, 14.7-15.3 s | – | flock; load 6-13 |
| 2026-11-02 | gmclean S1 `-j 8` | three pairs with `-j 16` | 15.2-16.2 s | – | flock; load 4-12 |
| 2026-11-02 | gmclean PGO, S1 | build 91 s; three pairs | 14.8-15.2 s, as without | – | flock; load 5-12; `llvm-tools` from rustup |
| 2026-11-02 | `gmclean_bench_simulate.py`, w6, w12, l20, lw | 14.5 M vis, S1 or S3 sky | about 115 s each | – | flock; `DEC_DEG` overridden |
| 2026-11-02 | gmclean `-beam-no-w` | S1-S3, w6, w12, l20, lw, each with the default | 11-76 s per job | – | flock; load 4-12 |
| 2026-11-02 | `gmclean_bench_compare.py score` | six jobs, last-pass comparison | a few minutes in all | – | flock; not separately timed |
| 2026-11-02 | `cargo test --release`, fat LTO gmclean build | core; one bin | 117-155 s; 130-150 s | – | flock; lock queueing excluded |
| 2026-11-02 | `tools/check-all.sh`, then `pytest` alone, `gmclean-opt2` | core, extension, ruff; 705 passed, 45 skipped | 99, 97 s | fail: `ruff format` on one example not touched here | flock; the first pytest lacked dependencies |
| 2026-11-03 | `tools/check-all.sh`, `rename-gemclean` merge | `068efcd` | 622 s | – | pass, extension build included |
| 2026-11-03 | `lake build` of the merged formal tree (Windows) | `068efcd` | 369 s | – | 73 audited theorems; the wall includes waiting for the heavy lock |
| 2026-11-03 | `cargo build --profile gemclean` (Windows native) | `f0ca931`, fat LTO, clean tree | 221 s | – | flock; lock queueing excluded |
| 2026-11-03 | `gemclean` S1 (Windows native), `-j 16`; `-j 1` | 14.5 M visibilities, 2048², from `D:` | 13.7 s; 55.0 s | – | provisional: flock, host not reserved |
| 2026-11-03 | `uv pip install -e` with extras (Windows native) | extension build included | 152 s | – | flock |
| 2026-11-03 | `python -m rang.check --rust` (Windows native) | `f0ca931`, clean tree | 686 s | – | pass; flock |
| 2026-11-03 | `python -m rang.check --python` (Windows native) | `f0ca931`; 822 passed, 78 skipped | 157 s | – | pass; flock |
| 2026-11-03 | S3 download, ESO 137-006 pilot, 8 threads | 3071 objects, 18.15 GB, af-south-1 | 53 min | – | about 5.7 MB/s; SHA-256 per file |
| 2026-11-03 | `StaleBound::compute`, S1 | 37 calls (16 uniform), 99 calls (Chebyshev), 4096² | 53-113 s, 143-241 s | – | flock; load 2-12; `stop-rule-theorem` |
| 2026-11-03 | gemclean S1-S3, default and `-stop-rule certified` | `-j 16` | 14-15 s, 157-188 s (Chebyshev), 71-87 s (uniform) | 3.4, 4.0 GB | flock; **queue waits of 20 min to over 1 h per job**, sharing the lock with four sessions |
| 2026-11-03 | `stop_rule_probe`, S1 | 12 columns, 9 checkpoints per cycle, 16 uniform | 284 s | 6.1 GB | flock |
| 2026-11-03 | `tools/check-all.sh`, scratch copy of the tree | new venv on Python 3.14 | 896 s | – | pass; 832 passed, 68 skipped |
| 2026-11-03 | `lake build`, new worktree (Windows, junction to the packages) | 8718 jobs | 205 s first, 494 s with the axiom check | – | 96 audited |
| 2026-11-03 | gemclean `w6`, default and sampled rule | 64 uniform samples, 91 calls | 46 s, 529 s (table 319 s) | 3.1, 4.2 GB | flock |
| 2026-11-03 | `gemclean_bench_simulate.py` `w6` | 14.5 M vis | 106 s | – | flock |
| 2026-11-03 | `gram_solver_bench`, S1 probes (non-converging recipes) | FISTA, continuation, active-set CG, ADMM | 5-15 min each | 3.2 GB | stopped by hand; load 4-12 |
| 2026-11-03 | `gram_solver_bench` S1, PSF inner + exact outer, 6,000 iterations | signed ℓ1; non-negative 5,167 | 1,527 s; 1,196 s | 2.75 GB | 17.6 T, 14.3 T instructions; flock; load 4-13 |
| 2026-11-03 | `gram_solver_bench` S2, S3, same | signed; S2 non-negative | 1,269, 1,263, 1,098 s | 2.75 GB | 17.6, 17.6, 13.8 T; flock; load 4-25 |
| 2026-11-03 | `gram_solver_bench` S1 matched, 300 iterations | Gram, exact | 290, 945 s | 3.2, 2.7 GB | 7.13, 39.5 T; flock; load 5-11 |
| 2026-11-03 | `gram_solver_bench` S1 whole solves | Gram only, 3,200 iterations; PSF + Gram outer, 6,000 | 2,160, 1,248 s | 3.2, 3.5 GB | 64.6, 16.2 T; flock; load 4-7 |
| 2026-11-03 | `gram_solver_bench` counts and spectrum | S1 and two subsets; Lanczos 30-80 | 3 + 7 min | 3.2 GB | flock; load 0.1-10 |
| 2026-11-03 | `gram_solver_bench` accuracy sweep | 4 settings + control, 600 iterations | 137-143 s each | 3.5 GB | flock; load 2-7 |
| 2026-11-03 | `gemclean_bench_compare.py score` | about 30 models | 4 s each | – | flock |
| 2026-11-03 | gemclean S1-S3, this branch | `-j 8`, MS on `/mnt/d` | 75-80 s each | 3.2 GB | 1.03-1.18 T; lock held |
| 2026-11-03 | `cargo test --release --lib` core | 174 tests, this branch | 94 s | – | flock |
| 2026-11-03 | heavy-lock queue for this work | other sessions' WSClean and checks | about 3 h of 10 h | – | stage-level lock after 10:00 |
| 2026-11-03 | `gram_solver_bench` SARA-style, S2 | 700, 1,200 iterations, 2 dual a step | 1,179, 1,695 s | 3.1 GB | 32.9, 47.2 T; not converged; flock; load 4-8 |
| 2026-11-03 | `gemclean`, S1 plus 100 Jy at the centre, default | 14.5 M visibilities, 2048², `-j 8` | 44 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1 plus 100 Jy at the centre, -mgain 0.8 | 14.5 M visibilities, 2048², `-j 8` | 22 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1 plus 30 Jy at the centre, default | 14.5 M visibilities, 2048², `-j 8` | 43 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1 plus 30 Jy at the centre, -mgain 0.8 | 14.5 M visibilities, 2048², `-j 8` | 21 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1 plus 10 Jy at the centre, default | 14.5 M visibilities, 2048², `-j 8` | 16 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1 plus 10 Jy at the centre, -mgain 0.8 | 14.5 M visibilities, 2048², `-j 8` | 19 s | – | provisional; flock |
| 2026-11-03 | `gemclean`, S1, S2, S3 default stop rule (gram-solver baseline) | 2048², `-j 8`, from `/mnt/d` | 75, 111, 70 s | 3.2 GiB | load 3.7, 13.8, 12.6; provisional; flock |
| 2026-11-03 | `gemclean_bench_simulate.py`, H1-H4 | 1,814,400 rows × 8 | 17-60 s | 0.40 GB | contended; the driver's table also counts lock waits (157-1,616 s), not used |
| 2026-11-03 | `gemclean_heldout_real.py convert`, then `verify` (`/mnt/d`) | 850,950 rows × 512 × 4, 20 GB | 412 s, 344 s | 1.8, 3.0 GB | single thread, no lock |
| 2026-11-03 | `gemclean_heldout_real.py calibrate`, `average` (`/mnt/d`, WSL) | 823,500 rows × 512 × 2, then × 256 | 383 s, 199 s | 4.1, 2.9 GB | single thread, no lock |
| 2026-11-03 | gains fetch, `ms1_gains.qc` | 545 MB, 78 objects | 407 s | – | from af-south-1 |
| 2026-11-03 | WSClean 3.7 `-niter 0 -make-psf`, 4096 × 3″ | raw.ms from `/mnt/d`; averaged MS from WSL | 361 s; 47 s | – | PROVISIONAL |
| 2026-11-03 | WSClean 3.7 fast, plain; `gemclean`, 3 mJy, set A | 152 M active visibilities, 4096² | 218, 1,114, 151 s | gemclean 18.0 GB | PROVISIONAL (contended): not a comparison |
| 2026-11-03 | WSClean 3.7 fast, plain; `gemclean`, 3 mJy, set B | 142 M active | 243, 813, 132 s | gemclean 17.1 GB | PROVISIONAL (contended): not a comparison |
| 2026-11-03 | `gemclean`, A at 1 mJy; WSClean fast, native channels, 1 mJy | 442,000 and 433,000 comps | 361 s; 3,435 s | 18.1 GB | PROVISIONAL (contended): not a comparison |
| 2026-11-03 | sims, WSClean fast; plain; `gemclean` (H1, H2, H3, H4) | 14.5 M vis | 34, 28, 74, 46; 343, 216, 2,749, 256; 16, 18, 53, 13 s | – | PROVISIONAL (contended): not a comparison |
| 2026-11-03 | `gemclean_heldout_real.py score`, `badbaselines` | 3 jobs at ε 1e-7; per-baseline statistic | 263 s; about 150 s | 6.1 GB | flock |
| 2026-11-03 | `tools/check-all.sh`, `gemclean-heldout` | core, extension, ruff, pytest | 404-518 s | – | under the heavy lock; first run failed on one docs-index test, fixed |
| 2026-11-03 | `tools/check-all.sh`, merge of the two studies | core, extension, ruff, pytest | about 11 min | – | under the heavy lock |
| 2026-11-03 | `cargo build --release --bin gemclean`, same merge | WSL | 117 s | – | under the heavy lock |
| 2026-11-03 | `gemclean` with `-stale-floor`, 25 runs on 8 skies | 2048² and 4096², `-j 8` | 1096 s in all; S1 60, H3 105 | – | provisional; flock |
| 2026-11-03 | `gemclean -stale-floor 0.01`, pilot A 3 mJy, B 3 mJy, A 1 mJy | 4096 × 3″, `-j 16` | 193, 159, 344 s | 17.2, 16.3, 17.2 GiB | provisional; flock |
| 2026-11-03 | `tools/check-all.sh`, held-out merge | core, extension, ruff, pytest | about 8 min | – | under the heavy lock |
| 2026-11-03 | `tools/check-all.sh`, floor as default | core, extension, ruff, pytest | about 8 min | – | under the heavy lock |
| 2026-11-03 | `pdflatex`, draft paper, twice | 5 pages | under 1 min | – | Windows |
| 2026-11-04 | timing pass, `gemclean_bench_timing.sh`, 57 jobs | S1-S3, 3 repeats, gemclean build 1 run | 1 h 22 min | see [gemclean-speed.md](gemclean-speed.md) | quiet host, flock per job |
| 2026-11-04 | baseline pass, 18 gemclean jobs, 6 WSClean controls | S1-S3, 3 repeats, build 1 min 57 s | about 1 h | see [gemclean-speed.md](gemclean-speed.md) | quiet host, flock per job |
| 2026-11-04 | `docker build`, WSClean v3.7 native | 16 threads | 3 min 46 s | – | quiet host |
| 2026-11-04 | native pass, 129 runs | 7 skies, 3 repeats | see [gemclean-speed.md](gemclean-speed.md) | see there | quiet host, flock per job |
| 2026-11-04 | GeMClean coarse, 56 runs and scoring | 7 skies | see [gemclean-speed.md](gemclean-speed.md) | see there | quiet host, flock per job |
| 2026-11-04 | WSClean `-mgain` 0.9 and 0.95, 30 runs and scoring | 7 skies, 1 repeat | see [gemclean-speed.md](gemclean-speed.md) | see there | quiet host, flock per job |
| 2026-11-04 | GeMClean coarse `-tau-min` 0.3, 0.2, 0.1, 42 runs and scoring | 7 skies, 1 repeat | see [gemclean-speed.md](gemclean-speed.md) | see there | quiet host, flock per job |
| 2026-11-05 | GeMClean `-beam-band`, with and without `-tau-min 0.2`, 28 runs and scoring | 7 skies, 1 repeat | see [gemclean-speed.md](gemclean-speed.md) | see there | flock per job; `-j 16` rows doubtful |
| 2026-11-05 | GeMClean `-beam-band` on/off, interleaved, task G1: 153 runs (gate, 72 timed pairs, 4 image pairs), scoring | S1, H2, H3 at `-j 16` and `-j 1`, 12 pairs each; S2, S3, H1, H4 once | 20:47-23:21 (2 h 34 min, build and scoring included) | 5.26 GB (H3 off) | flock per run; a Windows process held one core throughout, all runs marked spoiled; see [gemclean-speed.md](gemclean-speed.md) |
| 2026-11-05 | A0 bucket listing and store metadata probe | `ratt-public-data`, 10 stores | 1.2 s, 48.6 s | – | listings and `.zarray` only ([a0-acceptance.md](a0-acceptance.md)) |
| 2026-11-05 | A0 `fp_a0_probe_state.py`, scan tables (+ failed decode) | row columns of 5 stores | 1 min 29 s | 86 MB | 12.1 MB read |
| 2026-11-05 | A0 `fp_a0_probe_state.py`, DATA state | 3 groups × 800 rows × 1 tile | 8.1 s | 77 MB | 31.2 MB read |
| 2026-11-05 | A0 `fp_a0_probe_band.py` | sizes, tar head, 2 groups × 7 tiles × 800 rows | 32.8 s | 79 MB | 94.3 MB read |
| 2026-11-05 | A0 astropy parallactic angles | scan tables | < 5 s | – | IERS auto-download off |
| 2026-11-06 | W1 `maturin develop --release` after the tiled-header change | worktree `fp-w1-writeback` | 100.3 s | 1.2 GB | [w1-writeback.md](w1-writeback.md) |
| 2026-11-06 | W1 `tools/check-all.sh`, full | worktree | 484 s | – | one failure: the research index line (coordinator's) |
| 2026-11-06 | W1 `tools/oracles/w1/run.sh` (frozen, `w1-20261106-01`) | M1 140 × 4096 × 4, M2 192 × 2048 × 4 | 191.7 s | – | 50 timed steps; all exit 0 |
| 2026-11-06 | W1 rang write-back (`w1_writeback.py write`) | M1 / M2, 48-row chunks | 5.16 s / 4.31 s | 110 / 86 MB | backup, 3 columns ensured, MODEL and FLAG written, hashes of every column |
| 2026-11-06 | W1 python-casacore 3.8.1 read-back (`rang-ms-reader`, host-timed incl. start-up) | M1 / M2 | 1.25 s / 1.84 s | – | every column hashed |
| 2026-11-06 | W1 python-casacore 3.7.1 read-back (`rang-o-casa`) | M1 / M2 | 0.86 s / 1.42 s | 136 / 99 MB | |
| 2026-11-06 | W1 dask-ms 0.2.32 `xds_from_ms` (`rang-formats-oracle`) | M1 / M2 | 2.80 s / 5.74 s | 293 / 251 MB | |
| 2026-11-06 | W1 CASA 6.7.6 `listobs` + `flagmanager(list)` | M1 / M2 | 1.98 s / 3.24 s | 275 MB | |
| 2026-11-06 | W1 CASA `flagmanager` restore / save | M1 | 1.65 s / 1.95 s | 271 / 276 MB | M2 2.77 s / 2.71 s |
| 2026-11-06 | W1 CASA `split` corrected / model | M1 | 3.59 s / 3.62 s | 305 MB | M2 4.93 s / 4.36 s |
| 2026-11-06 | W1 CASA `gencal` + `applycal` | M1 / M2 | 3.83 s / 3.10 s | 296 / 282 MB | into rang's CORRECTED_DATA on M1 |
| 2026-11-06 | W1 WSClean 3.7 `-niter 0 -j 1`, 512² | M1 / M2, per column | 1.5-2.5 s | 52-78 MB | 8 images; m1u with `-make-psf` 2.47 s |
| 2026-11-06 | W1 QuartiCal 0.2.7 `goquartical`, G diag_complex, 50 iter | M1 / M2 | 40.0 s / 31.2 s | 662 / 638 MB | reported only; mostly JIT |
| 2026-11-06 | W1 rang `restore_flags` of a CASA version | M1 / M2 | 0.39 s / 0.50 s | 51 / 48 MB | |
| 2026-11-06 | W1 M3 build (`w1_writeback.py make`, under the heavy lock) | 8,192 × 1,024 × 4, 274 MB | 3.61 s | 248 MB | seed 20261106 |
| 2026-11-06 | W1 M3 memory session | M3, 512-row chunks | 22.6 s | 93 MB | backup + CORRECTED_DATA added and initialised + FLAG rewritten; growth 53 MB |
| 2026-11-06 | W1 M3 SIGKILL cases (8, each with an MS copy, a python-casacore container read and a restore) | M3 | 265.6 s | 75 MB | dominated by 9 copies of 274 MB on D: |
| 2026-11-06 | W1 `tools/oracles/w1/run.sh` (supplementary, `w1-20261106-02`: weights written, M0 added) | M1, M2, M0 300 × 64 × 4 | 182 s | – | from started/finished stamps; per-step rows in the archive |
| 2026-11-06 | W1 post-hoc recheck of the frozen E3 cases with the changed core | 24 cases, `outputs/e3-20261030-01` | not timed | – | tiled cases identical; 19 of 24 identical as E3 recorded |
| 2026-11-06 | A1 `a1_simtruth.py generate small` (MS, and again for the twin) | 12,480 rows × 64 ch | 2.8 s each | 201 MB | 4 workers ([a1-simtruth.md](a1-simtruth.md)) |
| 2026-11-06 | A1 `a1_simtruth.py generate full` | 2,842,560 rows × 256 ch, 35.8 GB to `/mnt/d` | 10 min 48 s | 17.7 GB | 8 workers, heavy lock; `Pool.imap` runs ahead of the writer |
| 2026-11-06 | A1 `a1_simtruth.py generate full --noiseless` (twin) | 127,008 rows × 256 ch | 32.6 s | 1.2 GB | |
| 2026-11-06 | A1 CASA 6.7.6.14 `listobs` | small, full MS | 2.2 s, 187.6 s | 275 MB, 478 MB | container |
| 2026-11-06 | A1 CASA template solves (K, G per integration, B, KCROSS, Xf, Df) + overwrite | small twin, full twin | 17.1 s, 161.8 s | 298 MB, 607 MB | container |
| 2026-11-06 | A1 CASA `applycal`, 6 tables | small twin, full twin | 6.1 s, 79.7–93.0 s | 0.5 GB, 8.6 GB | once per `parang` value |
| 2026-11-06 | A1 `tools/a1_checks.sh full`, end to end | full MS and twin | 917 s | 4.3 GB (host) | heavy lock |
| 2026-11-06 | C4a uv venv for the worktree (mirror of the main venv's 153 packages) | public PyPI, uv cache | about 1 min | – | `uv pip freeze` of the main venv, then `uv pip install -r` |
| 2026-11-06 | C4a `maturin develop --release` (first build in the worktree) | extension | 87.4 s | – | later rebuilds about 30-60 s |
| 2026-11-06 | C4a `tools/check-all.sh` (protocol commit) | worktree | 582.6 s | 2.03 GB | FAIL only on `test_every_note_is_in_the_research_index` (the note is not in `research/README.md`, which this task may not edit) |
| 2026-11-06 | C4a `check_apply.py` run -01 (frozen) | `c.ms` 192 × 2048 × 4, 16 cases | 62.9 s (`applycal` ×16 in one container 40.5 s) | 496 MB | kernel per case 4-17 ms; `caltable.correct` 26-263 ms ([c4a-apply.md](c4a-apply.md)) |
| 2026-11-06 | C4a `check_apply.py` run -02 (post hoc) | same, 18 cases | 73.7 s (`applycal` ×18 47.6 s) | 520 MB | |
| 2026-11-06 | C4a `tools/check-all.sh` (kernel commit `95d85e5`) | worktree | 954.2 s | 1.84 GB | FAIL only on the research-index test, as above; host shared with W1 and A1 |
| 2026-11-06 | C4a `check_apply.py --heldout` run -03 | `c.ms`, 9 cases (2 on an MS copy with FLAG edited by casatools) | 34.5 s (`applycal` ×9 24.4 s) | 449 MB | |
| 2026-11-06 | C4a `tools/check-all.sh` (commit `5406ff4`) | worktree | 796.0 s | 1.89 GB | FAIL only on the research-index test |
| 2026-11-06 | C4a `check_apply.py --heldout --seed 20261108` run -04 | `c.ms`, 13 cases | 48.9 s (`applycal` ×13 34.7 s) | 385 MB | |
| 2026-11-06 | C4a `probe_apply_unwrap.py` | `c.ms`, one B table | about 10 s (one `applycal`) | – | post-hoc probe of CASA's unwrapped phases |
| 2026-11-06 | C4a `tools/check-all.sh` (commit `86b41a1`) | worktree | 1254.7 s (waited on the shared check-all lock) | 1.87 GB | FAIL only on the research-index test |
| 2026-11-06 | C4a `tools/check-all.sh`, `86b41a1` with the README index line applied, not committed | worktree | 931.9 s | 1.85 GB | `overall: PASS` |
| 2026-11-06 | C3a CASA 6.7.6.14 `setjy`, 5 calls (SR2016, CARACal manual on the slice; SR2016 and 2 manual on A1 small) | O-CASA work.ms 192 × 2048; A1 small 12,480 × 64 | 12.2 s (calls 1.3–3.3 s) | – | one container ([c3a-models.md](c3a-models.md)) |
| 2026-11-06 | C3a Crystalball 0.4.3 `-j 1`, pks1934-638.lsm as a WSClean list (196 components) | slice / A1 small | 15.7 s / 9.0 s | – | container |
| 2026-11-06 | C3a rang `calmodels.set_model` point, manual, lsm | slice / A1 small | 0.6–1.5 s; 9.5–10.1 s when the column is added on `/mnt/d` | 293 MB (driver) | whole `c3a_models.py run` 109.7 s |
| 2026-11-06 | W2 `uv venv` + `uv pip install -e .[...]` (worktree .venv, extension build) | repo | 141 s | – | heavy lock |
| 2026-11-06 | W2 `cargo build --release --bin gemclean` | core crate | 118 s | – | heavy lock |
| 2026-11-06 | W2 `rang-core flag` (Tricolour port, 23 groups, 12 steps) | A1 small MS, 12,480 rows × 64 ch | 20.0 s | 94 MB | 18.5 s in creating two flag versions on /mnt/d (cProfile); 0.9 s in the port |
| 2026-11-06 | W2 `rang-core calibrate` (complex, 2 partitions, 50 iterations) | same | 3.3 s | 101 MB | |
| 2026-11-06 | W2 `rang-core image` (gemclean, 512², 654 components) | same, field SIM-TARGET | 4.7 s | 261 MB | gemclean itself 1.34 s, -j 2 |
| 2026-11-06 | W2 `rang-core run`, image failing, then resumed | same | 24.2 s, then 5.9 s | 133 MB, 260 MB | the resumed run skips flag and calibrate |
| 2026-11-06 | W2 `tools/oracles/w2/run.sh`, frozen run -01 | A1 small MS copies | 114 s | – | shared host; not a timing run |
| 2026-11-06 | check-all, W2 branch at the code commit | repo | – | – | pytest 868 passed, 68 skipped, 1 expected failure (index) in 116 s |
| 2026-11-06 | C2a `tools/gain_hash_gate.py` (new `gain-hashes` check step) | archived fixture, slice, LUNO arrays | 2.0 s | 113 MB | `4ed2aa89…`, `7b370c13…` and LUNO phase 2 reproduced; 1.3 s inside check-all |
| 2026-11-06 | C2a `check_gain.py quartical` run -01 | slice, fixture | 2.9 s | 89 MB | failed in the container's column copy; nothing compared |
| 2026-11-06 | C2a `check_gain.py quartical` run -02 (class A) | slice, fixture, 7 cases | 139.8 s (`goquartical` ×7 136.4 s, 8-38 s and 388-643 MB each; rang 0.02-0.08 s per solve) | 239 MB | all seven pass |
| 2026-11-06 | C2a `check_gain.py casa` run -03 (class B, frozen set) | slice, A1 small, 17 cases | 159.8 s (edits and `gaincal` ×17 50.7 s, 1.1-1.7 s per call) | 203 MB | slice pass; A1 TIME, `int` matching, combine, minsnr fail |
| 2026-11-06 | C2a `probe_gain_weights.py` run -04 | A1 small, 3 copies | 25.8 s (one container 19.9 s) | – | post hoc: CASA's solve weights with a pre-apply |
| 2026-11-06 | C2a `check_gain.py casa` run -05 (frozen set again, post-hoc code) | as -03 | 211.3 s (container 52.2 s; host load from sibling sessions) | 214 MB | 13 pass, 4 fail (TIME on field 2, combine) |
| 2026-11-06 | C2a `check_gain.py casa --heldout` run -06 | slice, A1 small, 8 cases | 141.5 s (container 48.8 s) | 200 MB | 5 pass; 3 field-2 `inf` cases fail on TIME alone |
| 2026-11-06 | C2a `check_gain.py truth` run -07 (class T) | A1 small and twin | 53.7 s (container 10.0 s) | 216 MB | 5 of 6 pass; twin field 2 fails (the model, section 8) |
| 2026-11-06 | C2a `check_gain.py truth --parang-model` run -09 (post hoc) | A1 small and twin | 51.9 s (container 10 s) | 212 MB | all six pass with A1's `P_p M P_q^T` model |
| 2026-11-06 | C2a `probe_gain_readback.py` run -08 | slice, `c.K0` and a rang G table | 5.2 s (`applycal` container 3.3 s) | – | CASA applies rang's table; class C, flags exact |
| 2026-11-06 | C2a `tools/check-all.sh`, uncommitted tree mid-edit | worktree | 1179.1 s (waited on the shared check-all lock) | 1.89 GB | FAIL: ruff format on files being edited, and the research-index test |
| 2026-11-06 | C2a `tools/check-all.sh`, the tree of the code commit | worktree | 788.2 s (with lock wait; pytest 125.6 s, gain-hashes 1.3 s) | 1.84 GB | FAIL only on the research-index test; 884 passed, 68 skipped |
| 2026-11-06 | C4b `examples/recheck_c4a_under_flags.py` (C4a's 56 exports, every cell) | O-CASA slice, 192 × 2048 × 4 per case | 136.5 s | 256 MB | shared host; three passes as the kernel changed (similar walls) |
| 2026-11-06 | C4b `examples/check_apply_ms.py`, frozen run -02 | slice and A1 small copies, 10 cases | 288.7 s | 992 MB | CASA prepare 6.3 s, 10 `applycal` 26.4 s (0.9-3.1 s each), export 59.2 s; rang `applycal` 1.0-1.5 s (slice), 9.9-19.8 s (A1, mostly the flag version on `/mnt/d`) |
| 2026-11-06 | C4b `examples/check_apply_ms.py`, post-hoc run -03 | same | 323.0 s | 969 MB | CASA 6.6 s, 31.4 s, 77.6 s |
| 2026-11-06 | C4b `examples/check_apply_ms.py --heldout`, run -04 | same, seed 20261110 | 277.0 s | 992 MB | CASA 5.2 s, 24.9 s (0.9-2.8 s each), 55.5 s; rang 1.0-1.4 s (slice), 9.8-19.1 s (A1) |
| 2026-11-06 | C4b `examples/recheck_apply_ms.py` (five unedited cases of -03) | slice and A1 small | – | – | not timed |
| 2026-11-06 | W2b `examples/check_w2b.py`, run w2b-01 | A1 small copies | 86.3 s | 287 MB | `rang-core calibrate` with setjy 21.8 s, `rang-core run` flag-calibrate-apply-image 43.8 s, image of DATA 2.8 s |
| 2026-11-06 | W2b `examples/check_w2b.py --freqint 1`, run w2b-02 | same | 93.1 s | – | reported run; the solve converges on 83-87 % |
| 2026-11-06 | W2b `examples/check_w2b.py`, run w2b-03 (with the store comparison) | same | 89.7 s | – | calibrate 24.3 s, run 43.9 s |
| 2026-11-06 | check-all, C4b branch at `ff891a8` | repo | – | – | pytest 908 passed, 68 skipped, 1 expected failure (index) in 129 s |
| 2026-11-06 | check-all, C4b branch at the final head, the index line applied in the working tree (not committed) | repo | – | – | overall PASS; pytest 910 passed, 68 skipped in 135 s |
| 2026-11-06 | C2b worktree venv (`uv venv`, `uv pip install -e .[...]`, `maturin develop --release`) | worktree | 1444 s (mostly waiting on the heavy lock; the build 87 s) | – | as the WSL venv memory says |
| 2026-11-06 | C2b `cargo test --release --lib cal::delay` | core crate | 108 s build (after a long heavy-lock wait), tests 0.13 s | – | 5 pass |
| 2026-11-06 | C2b delay50 generation (`a1_simtruth.py generate delay50`, noisy and twin) | 16 ant, 256 ch, 104 int | 5.1 s and 5.2 s | 249 MB, 252 MB | A1's generator, 4 workers |
| 2026-11-06 | C2b `tools/a1_checks.sh` on delay50 | delay50 and twin | 57.5 s | 1.26 GB | round trip and noise pass; parallactic check fails as on A1 small |
| 2026-11-06 | C2b `check_delay.py quartical` run -01 (class A) | slice, A1 small, delay50, 8 cases | 284.4 s (container 182.2 s; `goquartical` 7.8-48.8 s and 404-778 MB each; rang 0.06-0.51 s per case) | 1.0 GB | all eight pass |
| 2026-11-06 | C2b `check_delay.py casa` run -02 | slice, A1 small, delay50, 13 `gaincal` K calls | 250.3 s (container 47.5 s; `gaincal` K 1.0-3.0 s per call; rang 1.5-9.0 s per case with reads and pre-apply) | 415 MB | 9 of 14 pass; slice and no-apply fail |
| 2026-11-06 | C2b `probe_delay_phase.py` run -03 (post hoc) | slice, A1 small, run -02's tables | 67.1 s | 203 MB | antenna phases explain the failures |
| 2026-11-06 | C2b `probe_delay_offset.py` run -04 (post hoc) | slice, A1 small; QuartiCal `delay_and_offset` ×3 | 87.7 s (container 81.1 s) | – | within CASA's tolerance on all three |
| 2026-11-06 | C2b `check_delay.py truth` run -05 (class T) | A1 small, delay50, twins, 16 cases | 264.8 s (container 27.3 s; rang 6.4-7.5 s per case) | 515 MB | twins pass; bias test fails on A1 field 0 |
| 2026-11-06 | C2b `check_delay.py truth --centred` run -06 (post hoc) | as -05 | 311.5 s (container 31.8 s) | 512 MB | centred bias test passes on all eight |
| 2026-11-06 | C2b `check_delay.py readback` run -07 | slice, delay50 field 0 | 15.6 s (`applycal` container 8.4 s) | 416 MB | class C, flags exact |
| 2026-11-06 | C2b `tools/check-all.sh`, tree before the lint fixes | worktree | 2100.5 s (with lock waits; pytest 256.3 s) | 1.88 GB | FAIL: clippy, rustfmt, ruff on the new files, and the research-index test; 914 passed, 68 skipped; gain-hashes pass |
| 2026-11-06 | C2b `tools/check-all.sh`, the tree of the code commit | worktree | 2514.0 s (mostly waiting on the shared check-all lock; pytest 122.9 s) | 1.86 GB | FAIL only on the research-index test; 914 passed, 68 skipped; gain-hashes pass |
| 2026-11-06 | G2 `cargo build --profile gemclean --bin gemclean`, 6 builds | core crate | about 2 min 13 s each (waits for the heavy lock not counted) | – | heavy lock |
| 2026-11-06 | G2 GeMClean identity set (7 skies × 2 forms + pilot-256), 5 binaries, 75 runs | `66c2967` to `83baf9f` | S1 10-34 s, H3 37-99 s, pilot-256 2 min 38 s-3 min 46 s | 2.0-18.4 GB | busy host (other agents, a Windows core); see [g2-memory.md](g2-memory.md) |
| 2026-11-06 | G2 GeMClean pilot-512 (`cal.ms`, 405.8 M cells), default and coarse | `83baf9f` | 3 min 43 s-4 min 54 s default, 3 min 25 s coarse | 19.69 / 15.66 GB | earlier binaries stopped at 20 and 23.5 GB |
| 2026-11-06 | G2 WSClean 3.7 native, `nominres` / `minres` | S1, H3, pilot-256, pilot-512 | S1 2 min, H3 2.5-3 min, pilot-256 11 min, pilot-512 19 min | 0.58-8.35 GB | in container, `time -v` inside; busy host |
| 2026-11-06 | G2 `tools/check-all.sh`, 5 runs | worktree | 667-1337 s (2529 s with lock wait) | – | FAIL only on the research-index test (new note); one run also on ruff 0.17.4, pinned back to 0.17.3 |
| 2026-11-06 | W4 worktree `.venv`: `uv venv` + `uv pip install` of C2b's frozen requirements + `-e .` (maturin, `nice`) | worktree | 199 s | – | shared host |
| 2026-11-06 | W4 check-all on the note commit `a6fcc80` | worktree | 2066 s (with lock wait behind C2b's) | – | FAIL only on the research-index test; pytest 918 passed, 68 skipped in 236 s |
| 2026-11-06 | W4 check-all on the code commit `1a3fd2e` | worktree | 1514 s (with lock wait) | 2.00 GB | FAIL only on the research-index test; pytest 939 passed, 68 skipped in 235 s |
| 2026-11-06 | W4 `examples/check_w4_unsupported.py`, smoke run-00-smoke (5 cases, harness debugging) | A1 small copies | 1315 s | 264 MB | load 14-17 (G2 and C2b running); every step fingerprinted then |
| 2026-11-06 | W4 `examples/check_w4_unsupported.py`, frozen run-01 (28 cases, 138 commands) | A1 small copies | 3740 s | 264 MB | shared host (load about 14); refusals 0.5-5.6 s each; flag 22-90 s, apply 17-51 s, calibrate 4.5-36 s, image 3.6-18 s per command, mostly flag versions and receipts on `/mnt/d` |
| 2026-11-06 | W4 gemclean (main's release build) directly on the ws-undefined MS | A1 small copy | – | – | exit 2: "WEIGHT_SPECTRUM: read of 8 bytes ... failed to fill whole buffer" |
| 2026-11-06 | W4 `examples/check_w4_unsupported.py`, post hoc run-02-posthoc-scans (scans-none, scans-other) | A1 small copies | 177.2 s | 96 MB | uncommitted narrowed `data.scans` rule; same verdicts as run-01 |
| 2026-11-06 | W4 check-all on the final tree (results commit) | worktree | 490.3 s | 1.81 GB | FAIL only on the research-index test; pytest 941 passed, 68 skipped in 128 s |
| 2026-11-06 | C2d `uv venv` + `uv pip install -e .[...]` + `maturin develop` (worktree .venv) | repo | 220 s + 2 s | – | |
| 2026-11-06 | C2d `mstransform` probe -00 (applycal + 4 windows, data preparation only) | A1 small | not timed separately | – | heavy lock |
| 2026-11-06 | C2d `check_fluxscale.py frozen` run -01 | A1 small, full twin, slice copies | 282.6 s | 1.23 GB | failed at CASA's first `gaincal` (the slice's field id); nothing compared |
| 2026-11-06 | C2d `check_fluxscale.py frozen` run -02 | 6 datasets, 12 P cases | 1,220.5 s (with heavy-lock waits) | 3.43 GB | 18 CASA `fluxscale` 35.7 s, 11 `gaincal` 44.1 s; rang chains 3.5-161.7 s (full64 161.7 s); crashed in class C (harness) |
| 2026-11-06 | C2d `check_fluxscale.py compare` on -02 (twice) | -02's outputs | 514.8 s, 467.5 s (mostly lock waits) | 94 MB | |
| 2026-11-06 | C2d `check_fluxscale.py recheck` on -02 (post hoc) | -02's CASA tables and copies | 1,158.1 s (with lock waits) | 3.43 GB | |
| 2026-11-06 | C2d `check_fluxscale.py readback` on -02 | A1 small copy | 37.9 s | 191 MB | rang `applycal` 21.2 s |
| 2026-11-06 | C2d held-out A1 version: generate (MS and twin) and CASA truth tables + round trip | small, new seeds | 10.8 s, 33.2 s | – | heavy lock |
| 2026-11-06 | C2d `check_fluxscale.py heldout` run -03 | 4 datasets, 4 P cases | 750.6 s | 203 MB | containers 37.8 s and 26.7 s; rang 191.9 s; comparisons 307.2 s |
| 2026-11-06 | check-all, C2d branch before the code commit (twice) | repo | 827.5 s, 995.5 s | 1.92 GB | first: ruff 0.17.4 in the fresh venv (SIM102 elsewhere) and a format; second: only the index test fails; pytest 923 passed, 68 skipped |
| 2026-11-06 | C2d `uv venv` + `uv pip install -e .[...]` + `maturin develop` (worktree .venv) | repo | 220 s + 2 s | – | |
| 2026-11-06 | C2d `check_fluxscale.py frozen` run -01 | A1 small, full twin, slice copies | 282.6 s | 1.23 GB | failed at CASA's first `gaincal` (the slice's field id); nothing compared |
| 2026-11-06 | C2d `check_fluxscale.py frozen` run -02 | 6 datasets, 12 P cases | 1,220.5 s (with heavy-lock waits) | 3.43 GB | 18 CASA `fluxscale` 35.7 s, 11 `gaincal` 44.1 s; rang chains 3.5-161.7 s (full64 161.7 s); crashed in class C (harness) |
| 2026-11-06 | C2d `check_fluxscale.py compare` on -02 (twice) | -02's outputs | 514.8 s, 467.5 s (mostly lock waits) | 94 MB | |
| 2026-11-06 | C2d `check_fluxscale.py recheck` on -02 (post hoc) | -02's CASA tables and copies | 1,158.1 s (with lock waits) | 3.43 GB | |
| 2026-11-06 | C2d `check_fluxscale.py readback` on -02 | A1 small copy | 37.9 s | 191 MB | rang `applycal` 21.2 s |
| 2026-11-06 | C2d held-out A1 version: generate (MS and twin), CASA truth tables and round trip | small, new seeds | 10.8 s, 33.2 s | – | heavy lock |
| 2026-11-06 | C2d `check_fluxscale.py heldout` run -03 | 4 datasets, 4 P cases | 750.6 s | 203 MB | containers 37.8 s and 26.7 s; rang 191.9 s; comparisons 307.2 s |
| 2026-11-06 | check-all, C2d branch before the code commit (twice) | repo | 827.5 s, 995.5 s | 1.92 GB | first: ruff 0.17.4 in the fresh venv (SIM102 elsewhere) and a format; second: only the index test fails; pytest 923 passed, 68 skipped |
| 2026-11-06 | C2c holdout256 generation (`a1_simtruth.py generate holdout256`, noisy and twin) | 16 ant, 256 ch, 104 int | 13.1 s and 10.1 s | 247 MB, 258 MB | A1's generator, 4 workers |
| 2026-11-06 | C2c `tools/a1_checks.sh` on holdout256 | holdout256 and twin | 73.2 s | 1.26 GB | round trip and noise pass; parallactic check fails as on A1 small |
| 2026-11-06 | C2c `check_bandpass.py kquartical` run -01 (K class A) | slice, A1 small, delay50, 10 cases | 431.0 s (container 295.9 s; `goquartical` 8.6-81.9 s, 404-791 MB; rang 0.06-1.47 s per case) | 1.27 GB | all ten pass |
| 2026-11-06 | C2c `check_bandpass.py kcasa` runs -02, -09, -14 (C2b's CASA K cases, rang only) | 14 cases | 209.6 s, 219.7 s, 227.2 s | 403-423 MB | -02 and -14 pass; -09 (change 1 alone) fails two |
| 2026-11-06 | C2c `check_bandpass.py ktruth` runs -03, -08, -13 | A1 small, delay50, twins, 16 cases | 151.8 s, 147.8 s, 170.0 s | 399-402 MB | -03 fails two; -08 and -13 pass |
| 2026-11-06 | C2c `probe_offset_start.py` run -06 | delay50 twin field 2 | 5.2 s | – | FFT estimate on the main lobe |
| 2026-11-06 | C2c `check_bandpass.py bquartical` run -04 (B class A) | slice, A1 small, delay50 | 189.2 s (container 103.4 s) | 762 MB | three pass |
| 2026-11-06 | C2c `check_bandpass.py bcasa` run -05 and `bextras` run -07 | 8 cases, `bandpass` | 305.4 s; 3.7 s | 368 MB; 51 MB | eight pass; the script stopped after them on a layout-check bug, rerun as -07 |
| 2026-11-06 | C2c `check_bandpass.py btruth` run -10 | A1 small, delay50, twins, 8 cases | 330.8 s (rang 37-57 s per case) | 402 MB | eight pass |
| 2026-11-06 | C2c `check_bandpass.py breadback` run -11 | delay50 field 0 | 9.0 s | 420 MB | class C, flags exact |
| 2026-11-06 | C2c `check_bandpass.py bheld` run -15 | holdout256, 2 cases | 110.4 s (container 16.7 s) | 382 MB | both pass |
| 2026-11-06 | C2c `check_bandpass.py kheld` run -17 | delay50, A1 small, holdout256, 6 cases | 84.8 s (container 36.7 s) | 390 MB | six pass |
| 2026-11-06 | C2c `check_bandpass.py chain` run -18 | slice, A1 small, delay50, twins; 4 CASA chains, 4 truth cases | 294.7 s (CASA tasks 1.1-1.8 s each; rang chain 4.5-17.5 s) | 385 MB | composite passes; G and B alone and the twin gate fail as frozen |
| 2026-11-06 | C2c `check_bandpass.py chainheld` run -19 | holdout256 field 2 | 52.3 s | 381 MB | composite passes; G and B alone fail |
| 2026-11-06 | C2c `probe_chain_terms.py` run -20 | run -18's tables, twins | 149.7 s | 312 MB | partial composites; twins 1.1e-5 with `nearest` |
| 2026-11-06 | C2c `check_bandpass.py kquartical` run -21 (K class A, final code) | as -01 | 443.3 s | 1.27 GB | all ten pass |
| 2026-11-06 | C2c `tools/check-all.sh`, the tree of the code commit | worktree | 725.8 s (pytest 147.1 s) | 2.0 GB | FAIL only on the research-index test; 935 passed, 68 skipped; gain-hashes pass |
| 2026-11-06 | C2e worktree venv (`uv venv`, `uv pip install -e`, `maturin develop --release`) | worktree | 184 s (after waiting for the heavy lock) | – | built |
| 2026-11-06 | C2e `probe_c2e_defaults.py` run -00 (main's code, then the branch) | slice, A1 small | 20.3 s, 19.0 s | – | all seven hashes equal |
| 2026-11-06 | C2e `check_c2e.py identity` run -03 (I-slice, KGBAKGB) | slice | 93.8 s | – | bit-identical |
| 2026-11-06 | C2e `check_c2e.py identity` run -04 (I-a1, primary and secondary, two A steps) | A1 small | 230.1 s | – | bit-identical |
| 2026-11-06 | C2e `check_c2e.py casa` runs -13 (C-slice), -11 (C-a1), -14 (H-h128) | slice, A1 small, holdout128 | 28.3 s, 94.4 s, 108.4 s (CASA tasks 0.3-2.0 s each) | – | all pass |
| 2026-11-06 | C2e `a1_simtruth.py generate holdout128` | 16 antennas, 128 channels | 3.2 s | – | written |
| 2026-11-06 | C2e `tools/check-all.sh` run 1 (working tree before formatting) | worktree | about 12 min including the lock wait | – | FAIL on ruff formatting (fixed) and the research-index test; 969 passed, 68 skipped; gain-hashes pass |
| 2026-11-06 | C7a venv (uv, Python 3.13, editable install builds the extension) | worktree | 242 s | – | the queued `maturin develop` was killed by the reboot |
| 2026-11-06 | C7a CASA 6.7.6.14 `setjy` manual polarised, 9 calls (M1–M8, P1) | slice 192 × 2048; A1 small 12,480 × 64 | 21.2 s (1.4 s per call on the slice, 2.6 s on A1 small) | – | one container ([c7a-polmodels.md](c7a-polmodels.md)); casatools FEED read 0.6 s |
| 2026-11-06 | C7a rang `calmodels.set_model` polarised manual | slice / A1 small | 0.8 s / 10.6 s (the column added on `/mnt/d`) | 158 MB (driver) | whole `c7a_polmodels.py run` -03 103.9 s; lock wait 57 min |
| 2026-11-06 | check-all, C7a branch before the first code commit (twice) | repo | 574.5 s, 1,222.2 s (with lock waits) | 1.94 GB | first: `maturin develop` failed (the uv venv had no pip); second: only the index test fails; pytest 962 passed, 68 skipped |
| 2026-11-06 | C7a `c7a_polmodels.py run` -04 (post hoc, M1–M8, P1, T) | slice / A1 small | 98.3 s (CASA 9 calls 21.2 s) | 308 MB | lock wait 18 min |
| 2026-11-06 | C7a `c7a_polmodels.py run --held-out` -05 (H1, 2 `setjy` calls on one copy) | A1 small | 20.2 s (CASA 5.5 s) | 272 MB | right after -04, no code change |
| 2026-11-06 | check-all, C7a branch before the post-hoc commit | repo | 510.7 s | 1.80 GB | only the index test fails; pytest 963 passed, 68 skipped |
| 2026-11-06 | check-all, C7a branch before the astropy-refusal commit | repo | 541.78 s | – | only the index test fails; 1 failed, 963 passed, 68 skipped in 125.55s (0:02:05) |
| 2026-11-06 | C6 truth sets (`a1_simtruth.py generate poldx`, `polholdout`, noisy and twin) | 16 ant, 256 ch, 104 int | 4.5-5.0 s each | 240-257 MB | 4 workers; lock wait about 26 min |
| 2026-11-06 | C6 `tools/a1_checks.sh` on poldx, polholdout | each version and twin | 56.6 s, 56.0 s | 1.29 GB | round trip and noise pass; parang check vs the CASA-frame truth 0.00029° median |
| 2026-11-06 | C6 `check_pol.py casa` run -01 (CASA chains of three cases, O2, P) | poldx | 69.0 s (CASA tasks 0.2-4.9 s) | 175 MB (host) | lock wait about 49 min |
| 2026-11-06 | C6 `check_pol.py parang` -02, `compare` -03, `truth` -04/-05, `chain-truth` -06 | poldx | 3.6 s, 388.1 s, 88.9 s, 79.6 s, 69.7 s | 597-615 MB | rang only, no lock |
| 2026-11-06 | C6 `check_pol.py readback` -07 (failed: path mapping), -12 | poldx | 12.4 s, 63.4 s | 158 MB, 456 MB | CASA `applycal` twice; lock waits 11 and 17 min |
| 2026-11-06 | C6 held out: `casa` -08, `compare` -09, `truth` -10/-11 | polholdout | 52.7 s, 129.5 s, 71.5 s, 79.1 s | 174-600 MB | one case |
| 2026-11-06 | check-all, C6 branch before the code commit (twice) | repo | 2,089 s, 573.3 s (the first with lock waits) | 1.86 GB | first: clippy (`needless_range_loop`), ruff format and C4a's KCROSS/Xf refusal test failed, fixed; second: only the index test fails, 981 passed, 68 skipped |
| 2026-11-06 | C2e `tools/check-all.sh` run 2, merge commit `1e47e68` | worktree | 1051 s including the lock wait (pytest 117.8 s) | – | FAIL only on the research-index test; 980 passed, 68 skipped; gain-hashes pass |
| 2026-11-06 | check-all, C6 branch at the merge of main `0de5690` | repo | 605.3 s (1,110 s with the lock wait) | 1.88 GB | only the index test fails; 987 passed, 68 skipped |
| 2026-11-06 | W3 `uv venv` + `uv pip install -e` (all extras, ruff 0.17.3, maturin; builds the extension) | worktree | 138.4 s | 1.18 GB | public PyPI |
| 2026-11-06 | W3 `a1_simtruth.py generate w3 --scans 1,3,4,5,23 --workers 3 --chunk-ints 1` | 40,320 rows × 4096 ch, 8.0 GB to `/mnt/d` | 1 min 56 s | 4.07 GB | heavy lock |
| 2026-11-06 | W3 check-all, implementation commit | worktree | 1116 s | 1.99 GB | FAIL only on the research-index test; pytest 960 passed, 68 skipped |
| 2026-11-06 | W3 probe-02: `tools/oracles/w3/run.sh` W at 2 GiB, flag / calibrate / apply | W copy | 4:28 / 21:22 / 5:21 | 0.77 / 0.95 / 1.49 GiB | heavy lock ([w3-chunking.md](w3-chunking.md) 5.1) |
| 2026-11-06 | W3 run-01 `tools/oracles/w3/all.sh` (S, O, W, L arms, refusal, verdict) | A1 small, O-CASA slice, W, A1 full | 14,669 s | 17.6 GiB (W unchunked calibrate) | per stage in w3-chunking.md 5.2; shared host |
| 2026-11-06 | W3 run-01 W flag U / D / T / M | W copy | 3:29 / 3:56 / 3:43 / 4:16 | 8.72 / 3.02 / 1.11 / 0.77 GiB | heavy lock |
| 2026-11-06 | W3 run-01 W calibrate U / D / T / M | W copy | 5:31 / 10:04 / 9:55 / 21:45 | 17.59 / 3.51 / 2.29 / 0.98 GiB | chunked: two passes |
| 2026-11-06 | W3 run-01 W apply U / D / T / M | W copy | 7:58 / 6:12 / 5:39 / 5:26 | 16.41 / 4.99 / 3.04 / 1.17 GiB | |
| 2026-11-06 | W3 run-01 L calibrate D / M (read only) | A1 full, 35.8 GB | 1:44 / 2:01 | 1.90 / 0.46 GiB | fcal scans only |
| 2026-11-06 | W3 run-01 S flag, calibrate, apply U / D / T | A1 small copies | 22 / 24 / 397 s; 18 / 19 / 339 s; 23 / 23 / 378 s | at most 0.16 GiB | T: 7-row chunks, a flush per put |
| 2026-11-06 | W3 run-01 O flag, calibrate, apply U / D / T | O-CASA slice copies | 3 / 3 / 8 s; 6 / 7 / 63 s; 9 / 10 / 15 s | at most 0.13 GiB | |
| 2026-11-06 | W3 merge: `maturin develop --release --offline` after merging main `0de5690` | worktree | 100.6 s | 1.32 GB | new K offset, bandpass, fluxscale kernels |
| 2026-11-06 | W3 merge: check-all on the merged tree | worktree | about 20 min | – | FAIL only on the research-index test; pytest 994 passed, 68 skipped; gain hashes pass |
| 2026-11-06 | W3 merge check run-02 S flag, calibrate, apply U / D / T | A1 small copies | 21 / 27 / 455 s; 18 / 22 / 368 s; 24 / 22 / 342 s | at most 0.17 GiB | U is main `0de5690` |
| 2026-11-06 | W3 merge check run-02 O flag, calibrate, apply U / D / T | O-CASA slice copies | 2 / 2 / 6 s; 5 / 6 / 51 s; 7 / 7 / 17 s | at most 0.13 GiB | |
| 2026-11-06 | W3 merge check run-02 C (C2e chain) flag, calibrate, apply U / D / T | A1 small copies | 21 / 26 / 410 s; 40 / 33 / 367 s; 26 / 30 / 286 s | at most 0.15 GiB | |
| 2026-11-06 | W5 setup: `uv venv -p 3.13 .venv313` + `-e .[recipes,casacure,test]` (Stimela 2.1.4) | worktree | 32 s | – | public PyPI; rebuilds the abi3 extension |
| 2026-11-06 | W5 setup: `cargo build --release` gemclean | worktree | 113 s | – | |
| 2026-11-06 | W5: check-all before the protocol commit | worktree | not recorded | – | FAIL only on the research-index test; pytest 1005 passed, 68 skipped; gain hashes pass |
| 2026-11-06 | W5 run -01: `stimela doc` per recipe file | 9 files | 0.4-0.6 s each | 74 MB | |
| 2026-11-06 | W5 run -01 case A: `stimela run recipes/rang-chain.yaml` (flag, calibrate, apply, image) | A1 small copy | 80 s | 245 MB | by hand: flag 19.5, calibrate 27.4, apply 25.5, image 6.3 s |
| 2026-11-06 | W5 run -01 case O: `stimela run recipes/rang-chain.yaml` | O-CASA slice copy | 33 s | 231 MB | by hand: flag 2.3, calibrate 13.4, apply 11.3, image 5.2 s |
| 2026-11-06 | W5 run -01: compare S against H (columns, tables, FITS, flag versions) | A / O | 49 / 31 s | 148 MB | |
| 2026-11-06 | C6w worktree venv (`uv venv`, `uv pip install -e` with the extension build) | worktree | 169 s including the lock wait | – | heavy lock |
| 2026-11-06 | C6w crash-only smoke: `rang-core calibrate` + `apply` with the polcal section | scratch copy of the poldx twin | 7 s | – | not a gated case; nothing compared |
| 2026-11-06 | C6w check-all run 1 (before the protocol commit) | worktree | 1,026 s including the lock wait | – | only `test_every_note_is_in_the_research_index` fails; pytest 988 passed, 58 skipped |
| 2026-11-06 | C6w `check_c6w.py run` -01: CASA prepare, 18 calls, export; `rang-core calibrate`, `apply`; reference | poldx noisy | 357 s total; CASA container 51.0 s (tasks 0.2-4.3 s); calibrate 56.3 s; apply 62.0 s (`chunk_rows` 700, on /mnt/d); reference 34.7 s | – | heavy lock; all gates met |
| 2026-11-06 | C6w `check_c6w.py run` -02 (held out) | polholdout noisy | 858 s total including about 10 min lock wait; CASA container 45.9 s; calibrate 42.7 s; apply 58.3 s; reference 33.1 s | – | heavy lock; all gates met |
| 2026-11-06 | C6w gate 3 (`validate` on e2a, e2b) | configurations | under 1 s | – | – |
| 2026-11-06 | W3b `uv venv` + `uv pip install -e` (all extras, ruff 0.17.3, maturin) + `maturin develop` | worktree | not timed (background) | – | public PyPI |
| 2026-11-06 | W3b oracle extension, `maturin build --release` of main ba65792 | detached checkout | 1 min 41 s (cargo) | – | heavy lock |
| 2026-11-06 | W3b `cargo test` counted-kernel tests + `maturin develop` | worktree | about 2 min (cargo 1 min 49 s) | – | heavy lock |
| 2026-11-06 | W3b library dev check (`w3b_dev.py`): K, G, B, Gpol, KCROSS, Xf, Df one call / chunked / 7-row cap | poldx prepared, read only | B 2.0 / 5.5 / 378 s; Xf 2.3 / 5.4 / 279 s; Df 2.2 / 11.5 / 782 s; others under 6 s | – | 7-row cap: one channel per chunk, the field re-read per chunk |
| 2026-11-06 | W3b check-all, implementation commit 295e65c | worktree | 16 min 34 s | 1.78 GiB | FAIL only on the research-index test; pytest 1027 passed, 68 skipped |
| 2026-11-06 | W3b `angles_memory.py` (P angles, ba65792 against angle tables) | poldx (12,480 rows); A1 full (2,842,560 rows), read only | poldx 3.7 / 1.2 s (first run, cold caches); A1 full 67.3 / 66.7 s | tracemalloc peak 1.16 MB / 0.55 MB; 255 MB / 3.8 MB | heavy lock for A1 full |
| 2026-11-06 | G3 `cargo build --profile gemclean --bin gemclean`, 3 builds (dev, main `0cb508b`, freeze) | core crate | 2 min 36 s-2 min 54 s (44 min with the lock wait once) | – | heavy lock |
| 2026-11-06 | G3 `examples/g3_spectral_simulate.py`, 4 skies | 907,200 rows × 16 channels | 35-40 s | 0.46 GB | heavy lock; written to `/mnt/d` |
| 2026-11-06 | G3 GeMClean, 4 skies × C0-C4 | 2048², 16 channels | C0 53-59 s, C1/C2 1 min 24 s-1 min 45 s, C3 59-63 s, C4 46-49 s | 2.9 / 7.0 / 7.0 / 4.0 / 3.3-3.6 GB | busy host; see [g3-spectral.md](g3-spectral.md) |
| 2026-11-06 | G3 WSClean 3.7 native, 4 skies × C0-C4 | same | C0 1 min 13 s-3 min, C1/C2 5 min 45 s-7 min 9 s, C3 3-3 min 24 s, C4 44-46 s | 0.49-0.77 GB | in container (reordering on `/mnt/d`); busy host |
| 2026-11-06 | G3 CASA 6.7.6 `mstransform` chanbin 2 | D1 | 126 s | 0.33 GB | `rang-o-casa:6.7.6.14` |
| 2026-11-06 | G3 GeMClean identity set (7 skies × 2 forms + pilot-256) | binary `f153db8d` | as G2's | 1.9-12.0 GB | all byte-identical |
| 2026-11-06 | G3 `tools/check-all.sh` | worktree | about 28 min | – | FAIL only on the research-index test (new note) |
| 2026-11-06 | E0 `check_e0.py refant` -01 (CARACal `get_refant` via msutils 1.2.0, rang `cal_refant`) | slice, A1 small | 2.3 s (inside the heavy lock; about 8 min lock wait) | 117 MB | failed: msutils raises on the slice's FIELD row without data |
| 2026-11-06 | E0 `check_e0.py refant` -02 (post-hoc antenna-part reference added) | slice, A1 small | 8.1 s | 129 MB | – |
| 2026-11-06 | E0 `check_e0.py extend` -03 (CASA 6.7.6.14 `flagdata` extend, rang `flag_extend`) | X1 slice, X2 A1 small | 63.8 s; rang's extension 0.9 s and 12.1 s | 148 MB | FLAG bit-identical |
| 2026-11-06 | E0 `check_e0.py refant` -04 (held out) | A1 full (msutils reads all FLAG), two A1 small copies | 248.9 s | 2.0 GB | – |
| 2026-11-06 | E0 `check_e0.py extend` -05 | X3, X4 | 44.9 s | 240 MB | failed building X4 (rows cannot be removed from A1's storage managers) |
| 2026-11-06 | E0 `check_e0.py extend` -06 (held out) | X3 holdout128, X4 stress | 103.4 s; rang's extension 9.8 s and 9.6 s | 240 MB | FLAG bit-identical |
| 2026-11-06 | E0 `check_e0.py extend` -07 (post hoc X6) | A1 small, XX-only mask and burst | 36.8 s | 143 MB | waited about 70 min for the heavy lock |
| 2026-11-07 | E0 `check_e0.py refant` -08 (reserve R6) | A1 small copy | 6.0 s | 124 MB | waited about 100 min for the heavy lock |
| 2026-11-07 | E0 `check_e0.py command` -09 | A1 small, three `rang-core calibrate` runs | 49.8 s | 202 MB | failed in the checker's table hashing |
| 2026-11-07 | E0 `check_e0.py command` -11 | A1 small, three `rang-core calibrate` runs | 145.4 s; calibrate 45-47 s each | 203 MB | – |
| 2026-11-07 | E0 gate 3, `rang-core config check` | e2b.yaml | 0.23 s | – | – |
| 2026-11-06 | E0 msutils oracle venv (`msutils-venv.sh`, uv) | PyPI | about 1 min a build, four builds (dask pin found by trial) | – | dask 2024.7.1 with dask-ms 0.2.21 |
| 2026-11-07 | E0 check-all run 1 | worktree | 682.84 s inside the heavy lock (about 2.5 h lock wait) | 1.84 GiB | Rust clippy and fmt failed on flag_extend.rs (fixed); pytest 1021 passed, 68 skipped, only `test_every_note_is_in_the_research_index` fails |
| 2026-11-07 | E0 check-all run 2 | worktree | 517.31 s inside the heavy lock | 1.81 GiB | only `test_every_note_is_in_the_research_index` fails; pytest 1021 passed, 68 skipped |
| 2026-11-07 | G9 WSClean 3.7 probe (`probe.sh`, ten small runs) | probe MS, 16 dishes, 4 channels, 512² | under 1 min each | – | oracle semantics only (research/g9-stokes.md) |
| 2026-11-07 | G9 `g9_stokes_simulate.py` P1 | 64 dishes, 2 h at 16 s, 16 channels, four Stokes | 67.8 s | 0.54 GB | per-channel, per-Stokes core predict |
| 2026-11-07 | G9 check-all run 1 | worktree | 19:49 with lock wait | 1.96 GB | only `test_every_note_is_in_the_research_index` fails |
| 2026-11-07 | G9 check-all run 2 | worktree | 34:47 with lock wait | 1.84 GB | only `test_every_note_is_in_the_research_index` fails |
| 2026-11-07 | G9 development runs, GeMClean `dev1` and WSClean 3.7 (D1, P1; `runs.tsv` in g9-20261107-02) | 2048², 16 channels | GeMClean 0:50-7:44, WSClean 1:00-21:23 per run | GeMClean up to 18.35 GB (Q3), WSClean up to 1.44 GB | shared host, no timing claim; GeMClean reads the MS once per polarisation (about 160 s of an IQUV run on /mnt/d) |
| 2026-11-07 | G9 held-out runs, GeMClean frozen and WSClean 3.7 (H1p; runs.tsv in g9-20261107-03) | 2048², 16 channels | GeMClean 0:54-7:28, WSClean 0:57-21:08 per run; simulation 69.8 s | GeMClean up to 18.42 GB (Q3), WSClean up to 1.45 GB | shared host, no timing claim |
| 2026-11-07 | G9 criterion A identity (main 0f5ef06 and frozen gemclean, D1, 11 runs) | 2048², 16 channels | about 1-2 min each | 2.10-6.86 GB | all FITS identical |
| 2026-11-06 | F2 `f2_simulate.py`, one F-SIM observation (5 scans, 32 antennas, 2,048 channels) | f2sim-v | 6 min 24 s | 4.3 GB | 2 threads; 18 min 9 s for three, 26 min 24 s for four (test and variants) |
| 2026-11-06 | F2 Stage 2 `f2_measure.py`, T, T-mild, N, Z, R, O with Q3 solves, both classes | f2sim-v | 9 min 26 s | 9.3 GB | heavy lock |
| 2026-11-06 | F2 Stage 3: parity and C1 of U (3 repeats of T and U) | f2sim-v; LUNO 1934−638 | 5 min 59 s | 10.5 GB | heavy lock, load 9-11 |
| 2026-11-06 | F2 `f2_train.py`, calibrators: 5 runs × 4,000 steps, JAX CPU, 4 feature workers | F-SIM train | 1 h 9 min | 9.5 GB | 12-14 min per run after 5.4 min preparation |
| 2026-11-07 | F2 `f2_train.py`, targets, the same | F-SIM train | 1 h 36 min | 9.9 GB | 17-18 min per run after 7.0 min preparation |
| 2026-11-07 | F2 Amendment 3: target validation and threshold curves | f2sim-v | 8 min 45 s | 9.4 GB | heavy lock |
| 2026-11-07 | F2 Stage 5 sim: parity, validation, two test observations, guards, both classes | f2sim-v, -t1, -t2, variants | 41 min 9 s | 10.4 GB | heavy lock; ended on a bug at the real-data step |
| 2026-11-07 | F2 Stage 5 real: LUNO 1934−638 (with 12 injection cases), 1830−211, ESO137 | LUNO, ESO137 | 26 min 8 s | 12.4 GB | heavy lock |
| 2026-11-07 | F2 cost: C1 at 4 and 1 threads (T and F-SIM, 3 repeats each) on LUNO 1934−638 and ESO137; C2 in two processes | LUNO 1934−638, ESO137 | 14 min 40 s | 7.55 GB | heavy lock; T 37.4 s (4 threads), 126.9 s (1); F-SIM 8.37 s, 25.6 s |
| 2026-11-07 | F2 `tools/check-all.sh`, two runs | worktree | 11 min 53 s; 7 min 40 s | – | heavy lock; first run: 3 failures (an unregistered RANG_ variable, a text write without newline), fixed; second: only `test_every_note_is_in_the_research_index` |
| 2026-11-06 | W3b probe -02: `tools/oracles/w3b/run.sh` W at 4.327 GiB, calibrate (K, G, B) | W copy | 55:24 | 1.66 GiB | heavy lock ([w3b-chainchunks.md](w3b-chainchunks.md) 5.1) |
| 2026-11-07 | W3b run -04 O calibrate / apply U / D / T / M | slice copies | 14 / 20 / 119 / 25 s; 12 / 19 / 22 / 19 s | 0.21 / 0.20 / 0.15 / 0.19 GiB (calibrate) | – |
| 2026-11-07 | W3b run -04 C calibrate / apply U / D / T / M | A1 small copies | 57 / 56 s / 16:16 / 48 s; 41 / 41 s / 6:36 / 30 s | at most 0.15 GiB | T: one channel per B chunk, 7-row flushes |
| 2026-11-07 | W3b run -04 P calibrate / apply U / D / T / M | poldx copies | D 0:50 / 1:00; T 28:42 / 9:34; M about 1 min each | 0.31 / 0.54 GiB at most | T: B, Xf, Df 256 channel chunks |
| 2026-11-07 | W3b run -04 W calibrate D / M; refusal R | W copies | 31:32 / 51:44; R 1.8 s | 3.35 / 1.66 GiB | heavy lock; about 2 h waiting for the lock before the first arm |
| 2026-11-07 | W3b run -05 held-out H, four arms | polholdout copies | 45 min in all; T 28:18 / 9:50 | 0.31 / 0.54 GiB at most | no lock (light arms) |
| 2026-11-07 | W3b oracle extension of main 0f5ef06 | detached checkout | about 2 min | – | heavy lock |
| 2026-11-07 | W3b check-all, merge with 0f5ef06 | worktree | 11:52 | 1.78 GiB | FAIL only on the research-index test; 1040 passed, 68 skipped |
| 2026-11-07 | W3b merge check -06, case E (poldx, refant auto, extendflags) U / D / T | poldx copies | calibrate 1:08 / 0:56 / 31:42; apply 1:03 / 0:58 / 10:41 | 0.31 / 0.32 / 0.25 GiB; apply 0.54 / 0.54 / 0.16 GiB | no lock; U main 0f5ef06 |
| 2026-11-06 | G6 gemclean `-predict` (case A) | A1 small MS, 6,720 rows × 64 ch, 512² | 5.2 s | – | release build; busy host |
| 2026-11-07 | G6 gemclean `-predict`, S1-S3, H1, H2 | 1,814,400 rows × 8 ch, 2048² | 42-51 s | 2.20-2.21 GB | one block; busy host |
| 2026-11-07 | G6 WSClean 3.7 `-predict`, S1-S3, H1, H2 | same | 1 min 23 s-2 min 4 s | 0.74 GB | in container |
| 2026-11-07 | G6 gemclean `-predict`, 8 output channels (D1, H1s) | 907,200 rows × 16 ch | 24-29 s | 1.47 GB | |
| 2026-11-07 | G6 gemclean clean + MODEL_DATA, pilot at 512 channels | 823,500 rows × 512 ch, 4096² | 6 min 14 s (model write 99.8 s, 4 blocks) | 19.74 GB | binary `b9a7dd9d`; no swap |
| 2026-11-07 | G6 WSClean 3.7 `-predict`, pilot at 512 channels | same | 7 min 56 s | 4.81 GB | in container |
| 2026-11-06 | G6 `rang-core image` with `write_model` (case A) | A1 small MS | 14.3 s (model 12.8 s) | – | through WriteBack |
| 2026-11-07 | W6 gemclean runs on A1's small MS (512², 300 components) | 12,480 rows × 64 ch | a few s each | – | nice, 4 threads |
| 2026-11-07 | W6 identity set (7 skies × 2 forms + pilot-256) | binary `5fb69682` | as G2's | 1.94-12.24 GB | all 15 byte-identical; busy host |
| 2026-11-06/07 | G6/W6 `tools/check-all.sh` | worktree | 12-13 min (3 runs) | – | FAIL only on the research-index test |
| 2026-11-08 | G9 merge of main 3defaae: check-all | worktree | 12:36 with lock wait | 1.83 GB | only `test_every_note_is_in_the_research_index` fails |
| 2026-11-08 | G9 merge check (main 3defaae build, merged build, criterion A, two smoke runs) | D1, H1p | builds about 2.5 min each; runs as before | 2.10-6.86 GB | heavy lock for every build and run; all identical |
| 2026-11-07/08 | G5 `cargo build --profile gemclean --bin gemclean`, 5 builds (dev1-3, freeze, main `b504ff9`) | core crate | 2 min 18 s-3 min 35 s (6 min with the lock wait) | – | dev1 and its clippy without the lock, the rest under it |
| 2026-11-08 | G5 GeMClean `-multiscale -mgain 0.8`, S2, S2g, H4, H4l, M1 | 2048², 8 channels | 2 min 50 s-3 min 12 s | 4.05-4.81 GB | busy host; [g5-multiscale.md](g5-multiscale.md) |
| 2026-11-07/08 | G5 WSClean 3.7 `-multiscale -mgain 0.8`, same five | same | 2 min 01 s-2 min 44 s | 2.07-2.36 GB | in container |
| 2026-11-08 | G5 GeMClean / WSClean, D2j (8 joined channels, fit) | 2048², 16 channels | 4 min 27 s / 9 min 30 s | 10.13 / 3.76 GB | |
| 2026-11-08 | G5 GeMClean / WSClean, the ESO 137 pilot set A (256 channels) | 4096² × 3″ | 9 min 13 s / 13 min 49 s | 15.17 / 5.11 GB | |
| 2026-11-08 | G5 `gemclean_bench_simulate.py --sky M1` | 1,814,400 rows × 8 ch | 65 s | 0.42 GB | heavy lock |
| 2026-11-08 | G5 identity set (15 runs + D1-C1, D1-C3), frozen binary | as G2 and G3 | as G2's | 1.91-11.96 GB | all 17 byte-identical |
| 2026-11-08 | G5 `tools/check-all.sh` | worktree | 12 min 14 s | 1.85 GB | FAIL only on the research-index test |
| 2026-11-08 | C5 `examples/c5_selfcal_sim.py`, one case | 55,552 rows × 64 ch, 32 antennas | 8-15 s | – | target only, MODEL_TRUE included |
| 2026-11-08 | C5 `rang-core selfcal`, 2 rounds + final image (2048², 2asec) | the same | 4 min 24 s - 18 min 22 s (stage 161-265 s; the rest waiting for the heavy lock) | 2.25 GB | gemclean 15-21 s per image; solve 3.1-3.7 s; round-1 apply 41 s (adds CORRECTED_DATA), later 2.6 s; on /mnt/d |
| 2026-11-08 | C5 library Sa / Sp / Sd solves, `check_c5.py t0` | two noiseless twins | 24-163 s for all three (twin generation included) | 0.79 GB | |
| 2026-11-08 | C5 QuartiCal 0.2.7 `goquartical`, phase / diag_complex / delay_and_offset | 55,552 rows × 64 ch | 28-71 s per solve; 57-106 s per container (2 solves) | – | single-threaded, Numba JIT included |
| 2026-11-08 | C5 `tools/check-all.sh` (2 runs) | worktree | 17 min 7 s, 9 min 18 s (lock waits included) | 1.85 GB | run 1: research-index test and a receipts-registry finding (fixed); run 2: research-index test only |
| 2026-11-09 | G9 merge of main a2450aa: check-all | worktree | see g9-20261109-checkall-4.time | – | only `test_every_note_is_in_the_research_index` fails |
| 2026-11-09 | G9 merge check 2 (main a2450aa build, merged build, criterion A, one smoke run) | D1, H1p | builds about 2.5 min each; runs as before | 2.11-6.86 GB | heavy lock; all identical |
| 2026-11-09 | Native Windows `python -m rang.check` on main 91392bd (mirror, CRLF checkout, no test extras) | – | 17 min 51 s | – | FAIL: 30 tests (CRLF, missing extras, POSIX-only test stand-ins), gain-hash archive absent |
| 2026-11-09 | Native Windows `python -m rang.check`, worktree native-check (2 runs, heavy_lock) | – | 19 min 33 s cold, 11 min 28 s warm | – | run 1: a1_simtruth fork; run 2: PASS, 1015 passed, gain-hash gate PASS |
| 2026-11-09 | E1 `a1_simtruth.py generate full --max-per-scan 32` (6 spawned workers, native Windows) | m32, 1,124,928 rows × 256 ch | 104.5 s | – | heavy lock |
| 2026-11-09 | E1 `rang-core run` flag, calibrate, apply, selfcal (native Windows) | m32 | 109.7 s, 723.0 s, 98.6 s, 764.1 s | – | heavy lock, host shared with G4 between jobs; every selfcal CLEAN stopped at niter 100,000 |
| 2026-11-09 | E1 control: `CORRECTED_TRUTH` write, gemclean image | m32 target, 451,584 rows | 110.8 s, 133.8 s | – | |
| 2026-11-09 | Tricolour 0.2.1 (`rang-tricolour:0.2.1-e1`, WSL docker), first-pass calibrator strategy | m32, 14 GB | 20 min 25 s | – | rang's flag stage on the same data: 109.7 s (not a timing claim) |
| 2026-11-09 | Tricolour 0.2.1, same | A1 small | about 5 min | – | mostly Numba compilation |
| 2026-11-09 | CASA 6.7.6.14 `gaincal` K (rang-o-casa) | m32 flux calibrator | 46 s | – | with the container |
| 2026-11-09 | E1 scorer, target pass (DFT of 55 components, three columns) | m32 target | at most 40 min 14 s | – | lock waits included |
| 2026-11-09 | G4 native Windows `python -m rang.check` (runs 1-4, heavy_lock) | worktree fp-g4-masks | run 4: 11 min 55 s | – | run 1: 2 clippy lints, stale docs/cli.md; runs 2, 3 killed (halt, session restart); run 4: only the research-index test fails |
| 2026-11-09 | G4 `cargo +1.93 build --profile gemclean` (native Windows, heavy_lock) | b13f7d3 | 3 min 49 s compile (16 min with lock wait) | – | gemclean-g4.exe f45a92dd |
| 2026-11-09 | G4 WSClean 3.7 (WSL docker, `-j 16`), T0-T6, T6′, F1, F2, A1-A4, P, H | S2, H4, D2, pilot cal2 (256 ch), H | 37-47 s per `-niter 0` run; F/A 140-266 s; P 1704 s; H 308 s (lock waits included in some) | – | `/usr/bin/time` files beside each run |
| 2026-11-09 | G4 GeMClean (native Windows, `-j 16`), same runs | same | `-niter 0` 8-12 s; F2 78 s, A1 272 s, A2-A4 34-114 s, P 1430 s (job wall incl. lock waits elsewhere) | – | no GNU time on Windows |
| 2026-11-09 | G4 gate A identity set, main-native and G4 binaries (18 runs each) | S1-S3, H1-H4, pilot p256, D1 | 13-62 s per simulated run, p256 96-175 s | – | 150 files identical |
| 2026-11-09 | G4 held-out H simulation (`gemclean_bench_simulate.py --sky M1`) | 1,814,400 rows x 8 ch | 18 s (830 s with lock wait) | – | native writer |
| 2026-11-09 | G4 native `python -m rang.check` run 5 (final, heavy_lock) | worktree fp-g4-masks | 12 min 29 s | – | only the research-index test fails; gain-hash gate PASS |
| 2026-11-09 | C5b `cargo +1.93 build --profile gemclean --bin gemclean` (native Windows, heavy_lock) | eaf40b7 Rust tree | 3 min 55 s | – | gemclean.exe 0ce4aec0 |
| 2026-11-09 | C5b `examples/c5_selfcal_sim.py`, one case (native Windows) | 55,552 rows × 64 ch, 32 antennas | 5.0-7.0 s | – | six cases |
| 2026-11-09 | C5b `rang-core selfcal`, arm u (C5's images: Högbom, 3σ, niter 1e5), 2 rounds + final image (native Windows) | the same | 54-63 s per job (MS copy, stage under heavy_lock, scoring) | – | 8 runs; C5 on WSL took 161-265 s per stage |
| 2026-11-09 | C5b `rang-core selfcal`, arm m (multiscale, auto-mask 10σ/6σ, cut-off 0.5σ, mgain 0.9) | the same | 3 min 19 s - 4 min 42 s per job | – | 8 runs; probe stage 219 s, its images 38 s, about 85 s, about 81 s |
| 2026-11-09 | C5b `rang-core selfcal`, arm mh (Högbom, the same masks) | the same | 29-32 s per job | – | 2 runs |
| 2026-11-09 | C5b `rang-core selfcal`, arm mo (post hoc, oracle FITS mask) and `c5b_oracle_mask.py` | the same | oracle image 8.7 s; job 4 min 20 s (c5pa, final image hit niter 1e6), 7 min 32 s (c5delay) | – | 2 runs |
| 2026-11-09 | C5b native `python -m rang.check` run 1 (heavy_lock) | worktree fp-c5b-masks | 21 min 7 s (lock wait behind the probe included) | – | only the research-index test fails; gain-hash gate PASS |
| 2026-11-09 | C5b native `python -m rang.check` run 2 (final, heavy_lock) | worktree fp-c5b-masks | 12 min 44 s | – | only the research-index test fails; gain-hash gate PASS |
| 2026-11-10 | G7 native gemclean `c7ca268`, pilot-512 4096², GD (f64, 1e-6) | `cal.ms`, 512 ch, 303 M visibilities | -j16 197.0 s (3 runs, 191-201); -j1 1026 s (2) | 19.73 GB (working set) | idle host, heavy lock; research/g7-defaults.md |
| 2026-11-10 | G7 native gemclean, GC (`-single -wgridder-accuracy 1e-4`) | the same | -j16 132.4 s (3); -j1 752 s (2) | 15.62 GB | adopted as the default |
| 2026-11-10 | G7 native gemclean, GB / GT / GP (`-beam-band` / `-tau-min 0.2` / plane group 1) | the same | -j16 191.7 / 185.3 / 211.3 s (3 each); -j1 1016 / 990 / 1181 s | 19.58 / 19.73 / 18.90 GB | not adopted |
| 2026-11-10 | G7 WSClean 3.7 native build, `nominres` / `minres` | the same, `/mnt/d` through 9p, temp on the WSL disk | -j16 306.0 / 201.8 s (3 each); -j1 1159 / 575 s | 8.35 / 7.77 GB | Docker in WSL |
| 2026-11-10 | G7 gemclean WSL build `c7ca268`, coarse | the same, `/mnt/d` | -j16 193.9 s (3); -j1 714 s | 15.65 GB | read 78-80 s through 9p (11-12 s native) |
| 2026-11-10 | G7 identity sets (18 runs each: reference `5b0ffbe` twice, beam fix once) | S1-S3, H1-H4, pilot-256, D1 | about 9-10 min per set | – | native, -j16 |
| 2026-11-10 | G7 `g7_score.py`, exact scoring of 7 models | pilot-512 | 12.6 min | – | f64, ε 1e-7, 60,000-row blocks |
| 2026-11-10 | G7 native `python -m rang.check` (heavy_lock) | worktree fp-g7-defaults | 19 min 20 s | – | only the research-index test fails |
| 2026-11-10 | G8 gemclean source build `ed836ec`, `gemclean` profile (fat LTO, v3), coarse defaults | pilot-512, native | -j16 137.7 s (3); -j1 788 s (2) | 15.64 GB | Job Object accounting; build 172 s |
| 2026-11-10 | G8 gemclean CI wheel (thin LTO, x86-64), console script | pilot-512, native | -j16 140.0 s (3); -j1 798 s (2, 772-825) | 15.67 GB | FITS identical to the source build; build 176 s |
| 2026-11-10 | G8 wheel x86-64-v3 / wheel fat LTO (diagnostic, candidate) | pilot-512, native | -j16 137.7 / 141.3 s (3 each); -j1 764 (spoiled) / 797 s | 15.65 GB | builds 190 / 176 s |
| 2026-11-10 | G8 gemclean WSL build / manylinux wheel | pilot-512, `/mnt/d` through 9p | -j16 189.9 / 196.6 s (3 each); -j1 729 / 730 s | 15.69 / 15.68 GB | builds 109 / 111 s; read 77 s both |
| 2026-11-10 | G8 `gemclean -version`, source binary / console script | – | 4.4 ms / 144 ms (10 each) | – | native |
| 2026-11-10 | G8 `tools/wheel/test.py`, CI wheel, Python 3.14, Windows / Linux | – | 15 s pytest each | – | PASS both (fixture skips) |
| 2026-11-10 | G8 native `python -m rang.check` (heavy_lock), twice | worktree fp-g8-wheel | 19 min 43 s; 13 min 18 s | – | only the research-index test fails (the first run also `test_p12_rename`, fixed before the code commit) |
| 2026-11-10 | F3 `f3_fetch.py`, LUNO MAIN_3-7 DATA and FLAG tiles 8-23 (anonymous HTTPS) | 210 objects, 4.56 GB | 52.4 min | – | about 1.45 MB/s; native |
| 2026-11-10 | F3 `f2_simulate.py f3sim-t` (heavy_lock) | 32 antennas, 5 scans, 2048 channels | 5.1 min | – | native, default threads |
| 2026-11-10 | F3 `rang._core.f3flag_features`, all baselines | ESO137 chunk 10 / f2sim-v scan, 18.0 / 25.6 M cells | 1.2 / 3.1 s | – | NumPy reference 26.8 / 39.9 s |
| 2026-11-10 | F3 C1(U3): W3 + `f3flag_logits` against `flag_rows` (T) | LUNO MAIN_1, 4 threads, 3 repeats | 17.5 s against 46.5 s | – | two T repeats provisional (other load 1.5-2.2 CPUs) |
| 2026-11-10 | F3 AOFlagger 3.5 `generic-default.lua`, Docker in WSL, one thread | ESO137 chunk (1,830 baselines × 27 × 512) / LUNO MAIN_1 (1,378 × 32 × 2048) | 19 s / 68 s in the container | – | plus about 1-3 s Docker and 9p I/O |
| 2026-11-10 | F3 `f3_shards.py` (T, A, 6 realisations per real scan) | calibrator train role: 3 LUNO scans + 9 F-SIM scans | 10.8 min | – | heavy_lock; wall of the last invocation, lock wait included |
| 2026-11-10 | F3 `f3_train.py`, JAX 0.12.0.1 CUDA, RTX 4070 Ti (WSL) | 30,000 steps, batch 32 × 256 channels | 21-48 min per seed | – | two classes at once; host batching bound; Ollama held 10 GB of the GPU |
| 2026-11-10 | F3 `f3_tau.py` (validation realisations rebuilt) | calibrators / targets | 19.7 / 41.4 min | – | includes heavy_lock waits |
| 2026-11-10 | F3 held-out `f3_eval.py real`, 7 arms, 19 cases | LUNO MAIN_1 / MAIN_2 | 47.2 / 31.0 min | – | A dominates (19 Docker runs) |
| 2026-11-10 | F3 native `python -m rang.check` (heavy_lock), twice | worktree fp-f3-flagger | 82 min; 42 min (wall includes lock waits) | – | second: only the research-index test fails |
| 2026-11-11 | F4 `make_injection` antenna-local widths (W3 + metadata, 6 seeds) | LUNO MAIN_4, MAIN_7; ESO137 2, 10 | 5.4-7.0 s per set | – | before the freeze; `RAYON_NUM_THREADS=2` |
| 2026-11-11 | F4 `f4_fetch.py` (whole GETs, sha256 receipt) | LUNO MAIN_0, MAIN_12, MAIN_14 row chunk 0, tiles 8-23: 126 objects, 4.54 GB | 27.6 min | – | network bound, no lock |
| 2026-11-11 | F4 `cargo test --release --lib f4flag` / `f3flag` | core crate | 0.10 / 0.16 s (tests) | – | build time not separated |
| 2026-11-11 | F4 `maturin develop --release --offline` (heavy_lock) | worktree fp-f4-flagger | 23.7 min wall, almost all lock wait | – | first two attempts failed (relative exe path; `-m` built `rang_core_py`) |
| 2026-11-11 | F4 `maturin develop --release --offline` after Amendment 2 (heavy_lock `--slots 4 --mem 8`) | worktree fp-f4-flagger | 26.1 min wall incl. lock wait (16:29-16:55) | – | build itself not separated from queue wait |
| 2026-11-12 | F4 `pytest tests/test_f4_flag.py tests/test_f3_flag.py tests/test_f2_sim.py` | rebuilt extension | 2.5 s (15 tests) | – | 11-11 run: 2.9 s, 1 failure (test bug, fixed efd6876) |
| 2026-11-12 | F4 `f4_queue.py` Stages 1-3 (heavy_lock shared, 4 slots) | sim 12.0, stage1 cal/target 46.5/25.8, nadelta 140.8/146.3, parity 153.4/11.3 min | c1u4 19.4 min (exclusive) | – | C1(U4) 0.441 not clean (host busy); shards not run |
| 2026-11-13 | F4 WSL GPU audit `f4_gpu_audit.py --steps 2000` (synthetic 23-plane shards; heavy_lock shared 4/16) | RTX 4070 Ti, jax 0.12.0.1 | 55.3 s (40.6 s train incl. JIT; 55.9 steps/s steady) | – | 52 min wall incl. lock wait; uv venv 36 s; ~630 MiB GPU above a 10.8 GB baseline held by Ollama |
| 2026-11-13 | F4 `f4_queue.py --only shards` (heavy_lock shared 4/16) | cal val/train 32.8/43.0 min, target val/train 26.0/16.7 min (incl. lock wait) | – | – | calibrator audit passes; targets label-audit stop (ignored 0.47-0.64 > 0.40); 31 GB shards on D: |
| 2026-11-17 | F4 shard copy glacier → nash, 6 parallel `gzip -1 \| ssh` streams, then `sha256sum -c` on nash | `-06-shards-cal/calibrator`, 58 files, 17 GB | 32.0 min (copy 31.0) | – | a single `tar \| ssh` stream ran at 2 MB/s and was stopped; 6 streams ~9-28 MB/s |
| 2026-11-17 | F4 `f3_train.py --nplanes 23 --steps 1000` pilot, host nash, JAX 0.12.0.1 CPU, `taskset` 8 cores | calibrator shards (load 27 s) | 1:59 (train 70 s) | 18.3 GB | discarded; 4.2 cores used of 8 |
| 2026-11-17 | F4 Stage 4 `f3_train.py --nplanes 23`, 30,000 steps, host nash, JAX CPU, 3 seeds in parallel, 6 cores each (heavy_lock 6/24, nice 19) | calibrator shards | 46:21-47:23 per seed (train 45.5-46.5 min) | 18.4 GB per seed | 4.41-4.45 cores per seed; GPU plan was ~25-30 min per seed |
| 2026-11-17 | F4 C1(U4) attempt 2 `f4_cost.py time --n4 U4` (exclusive, 4 threads), glacier | LUNO MAIN_1, 3 repeats | 30.5 min incl. lock wait; T 42.3-45.6 s, U4 18.8-20.1 s | – | C1 0.452, no repeat clean (other CPUs 1.6-2.9) |
| 2026-11-17 | F4 `f4_tau.py` (heavy_lock shared 4/16), glacier | calibrator validation: MAIN_7 ×2, f2sim-v ×3 | 4.0 min | – | τ −1.0 |
| 2026-11-17 | F4 `f4_eval.py real` smoke (validation MAIN_7, 10 arms incl. A in Docker/WSL and NA, r1 seed 19 only; heavy_lock shared 4/16), glacier | LUNO MAIN_7, clean + 4 cases | 15.2 min incl. lock wait (~3 min per case) | – | rc 0; a held-out set would take ~22 cases, about 65 min |
| 2026-11-17 | F4 `f4_cost.py rss` T / N4 (separate processes, 4 threads, heavy_lock shared 4/24), glacier | LUNO MAIN_1 | T 39.9 s, N4 17.8 s inside; 5.3 min / 0.4 min incl. lock wait | 5.519 / 5.519 GB (decode peak) | C2 1.00 |
| 2026-11-17 | F4 C1(U4) gated attempts 3-4 timed (`f4_c1_gate.py` + `f4_cost.py time`, exclusive, 4 threads), glacier, evening | LUNO MAIN_1, 3 repeats | 2.9 min each; T 33.9-35.8 s, U4 15.4-16.2 s | – | 0.459, 0.458; 3 and 5 of 6 repeats clean; plus 5 gate skips (10 s each) |
| 2026-11-11 | E4 `rang-core run` on A1 small (flag, calibrate, apply, image; `examples/ms-to-image/config.yaml`), native Windows, 2 threads, no heavy lock (CPU-light) | 12,480 rows × 64 ch × 4 corr, 41 MB | 9.7-11.7 s (2.0, 1.7, 1.3-1.9, 3.5-3.8 s) | – | host shared with E2; `tools/e2e/run.py` 16.5 s with generation; notebook 00 under papermill 24.9-30.1 s; research/e4-tutorial.md |
| 2026-11-11 | check-speed baseline `python -m rang.check --json` (main 3eab67c, heavy_lock exclusive), cold then warm, each after the outer `maturin develop -q` | detached checkout | cold 28.7 + 1,180.4 s; warm 1.1 + 783.0 s; `pytest --durations=50 -rA` 185.2 s | – | warm: core-build 226, core-test 103, core-test-gpu 259 s (gpu feature flip-flop); pytest 1 failure (casacure `test_missing_weights`, Windows access denied); research/check-speed.md |
| 2026-11-11 | check-speed probe: core-build after core-test-gpu, cargo fingerprint log | same | 262.4 s; again 0.1 s | – | `FeaturesChanged` gpu → [] |
| 2026-11-11 | check-speed branch, first code: check cold (tools/check.py) / warm; pytest serial and `-n 8` ×2 `-rA`, `-n 4`, `-n 16` | worktree | 1,189.7 / 718.9 s; 204.9 / 72.9, 83.4 / 90 / 72 s | – | outcomes identical serial vs `-n 8` |
| 2026-11-11 | check-speed branch, final code: targets removed, check cold, warm ×2 (heavy_lock exclusive, shared 0/16) | worktree | 1,165.1 s; 94.3, 97.3 s | – | only the casacure `test_missing_weights` fails, as on the baseline |
| 2026-11-11 | V3b intro notebooks I1-I9, papermill via `docs/execute_notebooks.py` `execute`, native Windows, 2 threads, no heavy lock (CPU-light) | fixture cached; A1 small, twin, poldx generated in the notebooks | 143.2 s (5.0, 4.3, 12.3, 12.1, 16.7, 15.6, 45.4, 25.8, 6.0 s) | – | host shared with E2; `python -m rang.simtruth_ms generate small` 3.0-4.6 s, `poldx` 5.5-6.2 s (157,301,861 bytes); research/v3-intro-track.md section 8 |
| 2026-11-11 | interactive MeerKAT page (v3-intro-track.md section 9): Sphinx build without notebooks or `-W` in a throwaway venv; five docs and research test files; 78 s video capture (2,340 frames, headless Chrome on the GPU, ffmpeg) | main checkout | 24 s; 7.6 s; 232 s | – | committed on the owner's word before the full `python -m rang.check`, which was still queued behind other jobs in heavy_lock; docs CI is the strict gate |
| 2026-11-10 | E2 fetch leg b, `e2_fetch.py` (stdlib, whole S3 objects, SHA-256 each) | LUNO MAIN_16-19, 3,734 objects, 36.27 GB | 3,354 s | – | 10.8 MB/s; rc 0 |
| 2026-11-10 | E2 fetch leg d, the same | LUNO MAIN_0-1, 3,422 objects, 31.51 GB | 2,645 s | – | 11.9 MB/s; rc 0 |
| 2026-11-10/11 | E2 fetch leg a, the same | ESO137 ms1 MAIN_4-5 + target MAIN_4, 7,777 objects, 180.02 GB | first attempt 50 min rc 1 (an S3 folder key); resumed, done 01:35:12 | – | rc 0 |
| 2026-11-10 | E1b chain `rang-core run`, twin `auto` (`-06`) | the small twin | 1,138 s | – | including heavy-lock wait from 23:10 (load 94 %); score 1 s |
| 2026-11-10/11 | E1b chain `rang-core run`, m32 `auto` (`-04`) | m32 copy | 1,855 s | – | rc 0 |
| 2026-11-11 | E1b chain `rang-core run`, m32 m000 (`-05`) | m32 copy | 1,848 s | – | rc 0 |
| 2026-11-11 | E1b control (`e1b_run.py control`), first attempt, both m32 arms | – | 119 s each | – | rc 1: G8's gemclean command passed as one token; fixed |
| 2026-11-11 | E1b control, m32 m000 (`-05`) | – | 202 s | – | rc 0 (the `-04` control: 12:29-13:16, mostly heavy-lock wait) |
| 2026-11-11 | E1b score `e1b_score.py chain`, `-04` / `-05` | – | 899 s / 9,289 s | – | rc 0; both include heavy-lock waits (the `-05` score waited behind other sessions' check-alls) |
| 2026-11-11 | E2-avg LUNO `e2_convert.py build` + `verify` | LUNO scans 1-2 (MAIN_0-1), 3.87e9 cells | 133 s + 130 s | – | 0 cells differ (2026-11-11 00:41) |
| 2026-11-11 | E2-avg LUNO `rang-core run`, calibrate only, `average_time: true`, 8 GiB | luno-dev.ms, 56 antennas, 4,096 channels | 1,807 s (CPU 2,178 s) | 2.87 GB | K, G, B, Gpol, KCROSS, Xf, Df |
| 2026-11-11 | E2-avg CASA 6.7.6.14, CARACal's 11 calls (`rang-o-casa`) | copy of luno-dev.ms | 2,357 s | – | third attempt; the first two (2,478 s, then from call 7) were killed by a WSL restart and a host restart |
| 2026-11-11 | E2-avg score (`e2avg_luno.py score`) | rang and CASA tables | 220 s | – | Gpol not class B |
| 2026-11-11 | E2-avg post hoc CASA `initweights(ones)` + Gpol | the CASA copy | 515 s | – | Gpol unchanged (1.4e-4° p95) |
| 2026-11-11 | E2-avg post hoc `cal_pol.gpol` rerun, control / channel-averaged kernel | luno-dev.ms scan 1, 4 threads (shared slot) | 690 s / 509 s | – | control equals the frozen table to 1.5e-6° |
| 2026-11-11 | E2-avg check-all (`maturin develop --release` + `python -m rang.check`, heavy-lock shared 8 slots), twice | worktree fp-e2-averaging | 1,384 s; 1,478 s (both including queue waits) | – | first FAIL only on the research index (the new note), second PASS: 1,049 passed, 70 skipped, gain hashes PASS |
| 2026-11-11 | E2 dry-run slice `e2_convert.py build --rows 20000` | LUNO MAIN_0, MAIN_1 (development), 40,000 rows x 4,096 ch | 36 s (12 s + 24 s) | – | shared lock, 2 slots |
| 2026-11-11 | E2 dry run b, `rang-core run` e2b shape (flag, calibrate, apply, image IQUV) | the slice above | 480 s of stages (59.7, 311.2, 32.0, 77.3 s) | – | exit 0; shared lock, 6 slots |
| 2026-11-11 | E2 dry run a, `rang-core run` e2a shape on A1 small | A1 small | first attempt image exit 2 (multiscale: no positive PSF peak at scale 55.2); second (multiscale off) 18.6 s of stages, selfcal 12.4 s | – | exit 0 on the second; shared lock, 4 slots |
| 2026-11-11 | E2 merged-tree check-all (`maturin develop --release` + `python -m rang.check`), three times | worktree fp-e2-acceptance after merging fp-e2-averaging and origin/main | 1,984 s; 2,058 s; 1,867 s (with queue waits) | – | FAIL (git diff --check on e2b.yaml CRLF; the preflight test's expectation), FAIL (ruff format of the test), PASS: 1,076 passed, 70 skipped |
| 2026-11-12 | sliced-read `rang-core calibrate`, T arm (`chunk_rows: 7`), before `bd15126` / after `sliced-read` | A1 small (64 ch) | 59.5 / 55.2 s; apply 34.3 / 36.0 s | 0.06 GiB both | native Windows, heavy lock exclusive, 1 run each; research/sliced-read.md |
| 2026-11-12 | the same, T arm | poldx (256 ch) | 147.5 / 68.1 s; apply 56.0 / 51.2 s | 0.24 GiB both | native Windows, exclusive |
| 2026-11-12 | the same, T arm | polholdout (256 ch) | 132.4 / 63.0 s; apply 51.8 / 51.4 s | 0.24 GiB both | native Windows, exclusive |
| 2026-11-12 | the same, D arm (one chunk) | poldx | 5.34 / 5.41 s; apply 4.00 / 4.11 s | 0.27 GiB both | native Windows, exclusive |
| 2026-11-12 | the same, D arm (8 GiB), calibrate K, G, B | `w3.ms` (4096 ch) | 806.7 / 607.9 s | 3.21 GiB both | native Windows, exclusive |
| 2026-11-12 | the same, M arm (4.33 GiB) | `w3.ms` | 1238.2 / 825.0 s | 1.64 GiB both | native Windows, exclusive |
| 2026-11-12 | sliced-read native `python -m rang.check` (heavy lock shared, 8 slots), head 816e614 | worktree sliced-read | 52 min 13 s (lock wait included) | – | FAIL on test_the_lock_keeps_a_second_process_out alone (fails on bd15126 too); gain-hash gate PASS |
| 2026-11-12 | U5 dask ProgressBar repro (dt = 20) | 1 s task | 20.4 s | – | native Windows; `u5-upstream.md` |
| 2026-11-12 | U5 casatools 6.7.6.14 venv + install, 2_34 / 2_28 wheels | public PyPI | 22.2 / 21.3 s | – | WSL |
| 2026-11-12 | U5 `repro_casa.py` (simulated MS, all CASA probes) | self-built MS | 8.2 s, 8.3 s | 274 MB | WSL, two runs |
| 2026-11-12 | U5 python-casacore 3.8.1 `MALLOC_PERTURB_` sets (fNi, MultiFile, MultiFile 4 KiB) | probes | 6.7, 4.3, 3.5 s | – | WSL |
| 2026-11-12 | U5 WSClean 3.7 read-only MS runs | 64 MB MS, 5 arms | 12 s | – | Docker `rang-wsclean-native:3.7` |
| 2026-11-12 | ms-lock-windows native `python -m rang.check` (heavy lock shared, 4 slots), on 2899c23 plus the Windows lock | worktree ms-lock-windows | 29 min 44 s (lock wait included) | – | PASS; 1248 pytest passed, gain-hash gate PASS; research/ms-lock-windows.md |
| 2026-11-12 | df-flag-rule `check_parang_flags.py run` (5 CASA `applycal` + 10 rang applies, `parang`) | O-CASA `c.ms`, 61 MB | 21.6 s (CASA 14.7 s) | – | Windows + Docker `rang-o-casa:6.7.6.14`, shared slots |
| 2026-11-12 | df-flag-rule `check_parang_flags.py predict` | O-CASA `c.ms` | 18.2 min incl. heavy-lock queue | – | Windows, shared slots |
| 2026-11-12 | E5 final: `maturin build --release` (wheel, local x86-64-v3 flags) + `maturin sdist` + two uv venvs from the wheel | worktree e5-final-early, `D:\rang\scratch\e5b` | 236 s build; 249 s to both installs | – | heavy lock shared, 4 slots; cold `target/` |
| 2026-11-12 | E5 final: installed-wheel checks (`tools/e2e/run.py --installed`, `docs/gen_cli.py --check`, tutorial notebook by nbconvert) | `D:\rang\scratch\e5b` | e2e 17 s (generate 5.8, run 7.3); CLI page 8 s; notebook 35 s | – | heavy lock shared, 4 slots |
| 2026-11-12 | E5 final: `sphinx-build -W` of `docs/` (notebooks not executed) | worktree e5-final-early | not timed (under 1 min) | – | heavy lock shared, 2 slots |
| 2026-11-12 | E5 final: native `python -m rang.check` (`tools/check.py`, extension built by `ext-build`), head 4cf782f | worktree e5-final-early | 1,125 s (lock wait excluded) | – | heavy lock shared, 8 slots; FAIL on two docs tests of the branch, fixed in 1a97c39 |
| 2026-11-12 | E5 final: native `python -m rang.check`, head 0bb0109 (E5-02, F-05) | worktree e5-final-early | 1,406 s (lock wait excluded) | – | heavy lock shared, 8 slots; FAIL on core clippy `collapsible_if` alone, fixed in a6ed448 |
| 2026-11-12 | E5 final: `maturin build --release` after F-01 + bare uv venv from the wheel | worktree e5-final-early, `D:\rang\scratch\e5b` | 232 s build | – | heavy lock shared, 8 slots; astropy 8.0.2 resolved |
| 2026-11-12 | E5 final: native `python -m rang.check`, head a6ed448 | worktree e5-final-early | 2,488 s (lock wait excluded; host shared) | – | heavy lock shared, 8 slots; PASS, pytest 1,245 passed, 78 skipped |
| 2026-11-12 | V8a CASA 6.7.6.14 `listobs` probe (`listobs.sh`, run 00) | luno, a1, eso137 | 124 s | 332 MB | WSL Docker `rang-o-casa:6.7.6.14`, heavy lock 1 slot; stopped at the fixture |
| 2026-11-12 | V8a CASA `listobs` gate run 01 (nine MSs, with msmetadata) | 9 MSs | 126.3 s (eso137 61.7 s) | 332 MB | WSL Docker, heavy lock 1 slot |
| 2026-11-12 | V8a rang `listobs.summary` + comparison | 9 MSs | 0.01-13.5 s per MS (eso137 0.89 s) | – | native Windows, MSs over `\\wsl.localhost` while E2 ran; research/v8a-listobs.md |
| 2026-11-13 | V8b CASA 6.7.6.14 `flagdata` development run 01 (`flagdata.sh`, 103 cases) | synthetic MSs, LUNO slice, A1, C6 Df tables | 59.5 s in the container (2,671 s incl. heavy-lock queue) | 304 MB | WSL Docker `rang-o-casa:6.7.6.14`, heavy lock 1 slot; research/v8b-flagdata.md |
| 2026-11-13 | V8b rang `flagdata` on the 103 development cases (NumPy tfcrop reference) | same | 241 s (tfcrop arms dominate) | – | native Windows; run outside the heavy lock (a lapse, see the note) |
| 2026-11-13 | V8b round 02 (`round.sh 02`: CASA `flagdata` on 116 development and probe cases, then rang) | synthetic MSs, LUNO slice, A1, C6 Df tables, `probe-fit` | CASA 66 s, rang 66 s | – | heavy lock 1 slot (one job); WSL Docker `rang-o-casa:6.7.6.14` + native Windows |
| 2026-11-13 | V8b CASA `split` of the held-out ESO137 subset (`v8b_heldout.sh`) | ESO137 raw.ms, scan 2, first 600 s, 512 ch, 4.4 GB out | 74.5 s | 360 MB | WSL Docker, heavy lock 1 slot |
| 2026-11-13 | V8b held-out run ho1 (`round.sh ho1`, 54 fixed-mode cases) | 5 SKA fixture MSs + ESO137 subset | CASA 300 s (691 MB peak), rang 153 s | 691 MB (CASA) | heavy lock 1 slot |
| 2026-11-13 | V8b CASA `split` of the second held-out split (`v8b_heldout2.sh`) | E2-B `e2b.ms` scan 19, 17,556 rows, 4,096 ch | 50.2 s | 726 MB | WSL Docker, heavy lock 2 slots (with ho2l) |
| 2026-11-13 | V8b held-out run ho2l (`round.sh ho2l`, 9 fixed-mode cases) | `luno-ho2` | CASA 288 s, rang 100 s | – | heavy lock 2 slots; 5,820 s lock wait |
| 2026-11-13 | speedup-tools: `tools/cold_build_bench.py`, arms A/B/C (no wrapper / sccache cold / sccache warm) | commit 2a02470, three `git archive` exports | A 980 s, B 973 s, C 900 s; hold 3,323 s | – | exclusive hold; sccache 0.19.0; null against the frozen 20 % rule, not adopted |
| 2026-11-12 | feed-poltype-read: `maturin develop --release` (4 build jobs) / string-array compare over 13 MSs (casacore dump in WSL; rang check native) / native `python -m rang.check` (heavy lock shared, 4 slots) | worktree feed-poltype-read | 229 s, 248 s / dump 6.1 s, check 19 s (with targeted pytest) / 456 s on 7314632 (lock waits excluded) | – | check PASS; two earlier check runs failed (SPDX lines, ruff 0.17.4, archive path; then a transient E0514 in core-test) |
| 2026-11-12 | V8a CASA 6.7.6.14 `listobs` probe (`listobs.sh`, run 00) | luno, a1, eso137 | 124 s | 332 MB | WSL Docker `rang-o-casa:6.7.6.14`, heavy lock 1 slot; stopped at the fixture |
| 2026-11-12 | V8a CASA `listobs` gate run 01 (nine MSs, with msmetadata) | 9 MSs | 126.3 s (eso137 61.7 s) | 332 MB | WSL Docker, heavy lock 1 slot |
| 2026-11-12 | V8a rang `listobs.summary` + comparison | 9 MSs | 0.01-13.5 s per MS (eso137 0.89 s) | – | native Windows, MSs over `\\wsl.localhost` while E2 ran; research/v8a-listobs.md |
| 2026-11-13 | docs-polish: GitHub `docs` workflow, run 43379688451 (`5bc8b0f`) | ubuntu runner, public fixture | 417 s job: ext build 251 s, notebooks 112 s, CLI check 4 s, `sphinx-build -W` 28 s | – | GitHub host; green, no warning |
| 2026-11-13 | docs-polish: `maturin develop --release` in the worktree venv, heavy lock shared 4 slots | worktree docs-polish | not run: 64 min in the queue behind an exclusive `cold_build_bench.py`, then withdrawn | – | Windows host; CI built the same commit |
| 2026-11-13 | #23: `cargo build --profile gemclean` of gemclean at `30d9412` (heavy lock shared) | worktree imaging-gaps | 228 s compile after about 1 h in the queue | – | Windows host; research/multiscale-df5o-a1.md |
| 2026-11-13 | #23: gemclean `-multiscale` (r1, r2), `-j 4`, heavy lock 4 slots | DF5-O field, 1024² × 16 ch | 325 s, 240 s | 3739 MB | Windows host, shared; deterministic (r1 = r2) |
| 2026-11-13 | #23: gemclean Högbom, `-j 4` | DF5-O field | 44 s | 2892 MB | Windows host, shared |
| 2026-11-13 | #23: gemclean multiscale variants v1, v2, v3, v4 | DF5-O field | 420 s, 243 s, 96 s, 720 s | 3377-3737 MB | Windows host, shared |
| 2026-11-13 | #23: `measure.py` (DF5-O scorer with the pedestal estimate), heavy lock 2 slots | one arm | 16-21 s | – | Windows host; queue waits up to 74 min excluded |
| 2026-11-14 | imaging-gaps: `check_all.py --quick` under heavy lock (shared 4 slots) | worktree imaging-gaps | not run: 58483 s (16.2 h) queued, then stopped by the coordinator; wrapping `check_all` in `heavy_lock run` nests the lock (4 slots held idle while it waits for 4 more) | – | Windows host; rerun unwrapped after merging main ff02b75 (nested-lock guard) |
| 2026-11-13 | xf-avg-fix: chi-offset `sim_chi.py rang`, 4 arms (control m90/m90_noavg, feed0 null/null_noavg) with the fix | chi-offset control and feed0 truths (151 MB each) | 13.4-14.3 s per arm, 80 s ticket | – | Windows host, heavy lock critical 4 slots 4 GB; research/xf-avg-fix.md |
| 2026-11-13 | xf-avg-fix: `e2b_groups.py` (metadata, angle tables, groups) | `D:\rang\data\e2-b\e2b.ms` (272,916 rows) | 10.3 s | – | Windows host; research/xf-avg-fix.md gate 2a |
| 2026-11-13 | xf-avg-fix: `tools/check_all.py --quick --priority critical` | worktree xf-avg-fix | 1517 s (lock wait excluded) | – | Windows host; PASS |
| 2026-11-13 | chi-offset `maturin develop --release` (worktree venv) | repo at 54bd119 | 24 min (compile 3 min 09 s, rest lock queue) | – | Windows native, 8 shared slots; an earlier attempt waited 55 min then failed on a relative exe path |
| 2026-11-13 | chi-offset `sim_chi.py gen` (poldx noiseless twin, 3 truths) | 16 antennas, 256 channels, 0.16 GB each | 4.6-5.3 s each | – | Windows native, 4 workers |
| 2026-11-13 | chi-offset sim arms: rang `run` calibrate+apply (13 arms) and CASA 6.7.6.14 chain (6 arms) | poldx twin copies | rang 8-12 s per arm, CASA 29-31 s per arm; batch 27 min 53 s incl. lock queue | – | Windows + Docker `rang-o-casa:6.7.6.14`, one 4-slot ticket |
| 2026-11-13 | chi-offset LUNO rerun build (`e2_convert.py build --rows 9576` MAIN_16, MAIN_17 + rang flag stage) | LUNO zarr | 16.8 s + 85.3 s | – | Windows native |
| 2026-11-13 | chi-offset LUNO rang calibrate+apply (`average_time` on) | s17: 2 scans × 6 int × 4,096 ch; s1: dry-run slice 40,000 rows | s17 215-231 s, s1 431-435 s per arm | – | Windows native, 8 shared slots; `average_time: false` refused (14.7 GiB per interval > 8 GB limit) |
| 2026-11-13 | chi-offset LUNO CASA 6.7.6.14 chain | as above | s17 368-380 s, s1 628-667 s per arm | – | WSL Docker, 4 shared slots; 4 h 03 min lock queue before the ticket |
| 2026-11-13 | chi-offset `chi_vs_psi.py` on E2-B frozen `casa/e2b.ms` scan 17 (read-only) | 221 GB MS, 74 integrations | 54 min per column (2 in parallel) | – | Windows native, 2 shared slots each; read-bound |
| 2026-11-13 | chi-offset `chi_vs_psi.py` on the dry-run slice scan 1 | 18 GB MS | 20-24 min per column incl. lock queue | – | Windows native |
| 2026-11-13 | notebooks-v020: `maturin develop --release` (branch venv, Windows host) | worktree v8-open-casa-a871c6 | 186 s compile (31 min lock wait excluded) | – | heavy lock shared, 8 slots; a first attempt failed after the wait on a relative maturin path |
| 2026-11-13 | notebooks-v020: `docs/execute_notebooks.py`, 19 notebooks, `RANG_NOTEBOOK_LUNO=0`, `RANG_NOTEBOOK_INTRO_SLOW=1`, first run | public fixture, A1 small, Windows host | 246 s | – | heavy lock shared, 4 slots; 18/19 clean, 08 failed (fixed) |
| 2026-11-13 | notebooks-v020: final `execute_notebooks.py` (19 notebooks) + `sphinx-build -W` | same, head 3987d96 | 255 s + 32 s | – | heavy lock shared, 6 slots; all clean; slowest I7 38.1 s, 07 27.8 s, 00 27.0 s, I8 22.5 s, 08 20.3 s, 09 7.8 s |
| 2026-11-13 | floor-prereg: `examples/floor_tests.py all` (prep, 3 sky sets + α bins + population, cheap, pilot, 37 arms × 13 tests), heavy lock shared 4 slots 20 GB, `RAYON_NUM_THREADS=4` | ESO137 pilot set A, 823,500 rows × 32 channels | 6,156 s compute (prep 12 s, skies 74/127/59 s per set, pilot 3.5 min, arms 2-3 min each); 9,516 s with the queue | – | native Windows host; research/imaging-floor.md |
| 2026-11-13 | floor-prereg: `tools/check_all.py --quick` | worktree floor-prereg-38d00e | 836 s (3,268 s with the lock wait) | – | native Windows host; PASS |
| 2026-11-13 | msv2-edge-cases `make` + `dump-casacore` / `dump-arcae` / `dump-xms` (`research/results/msv2-edge-cases/edge_cases.py`) | 10 tables + 8 MSs, 2.1 MB | make not timed; dumps 9.9 s (casacore), 9.0 s (arcae); xarray-ms rerun after the engine-name fix not timed | 65 / 160 / 160 MB | WSL, no heavy lock (seconds, under 0.2 GB) |
| 2026-11-13 | msv2-edge-cases `check` (rang.core_ms on 116 tables, 5333 cells) | same | 1.4-2 s | – | native Windows, no heavy lock |
| 2026-11-13 | selfcal-arms: pytest `tests/test_selfcal_arms.py -k fixture` (5 schedules on scan 9), heavy lock 2 slots | public fixture `outer_scans.zip` | 21 s (lock wait 38 min); first attempt failed after 92 min in the queue (relative interpreter path, no test ran) | – | native Windows host |
| 2026-11-13 | selfcal-arms probe: `rang-core selfcal` arm `u` on c5pa, threads 4 (4 slots) / gemclean default threads (8 slots) | c5pa (55,552 rows, 64 ch) | 52 s / 46-47 s stage (lock waits 39 / 43 min) | – | gains bit-identical; native Windows |
| 2026-11-13 | selfcal-arms development: `rang-core selfcal` u / r / p, 5 loops in parallel, 4 slots each | c5pa, c5delay | u 93-98 s, r 177-206 s, p 100 s stage (lock waits 14-20 min) | – | 2 GB C5 peak; native Windows |
| 2026-11-13 | selfcal-arms: QuartiCal 0.2.7 round-1 re-solve (Sp inf, Sd inf, Sp freqint 1), WSL docker, 1 slot | c5pa, c5delay | 73-90 s QuartiCal (30 min with lock wait); first pass 108-139 s, superseded (oracle predictor fix) | – | WSL docker from Windows |
| 2026-11-13 | selfcal-arms held out: `rang-core selfcal` u / r / p, 10 loops in parallel, 4 slots each | c5pa-held, c5delay-held, c5pa-held2, c5delay-held2 | u 61-71 s, r 121-146 s, p 65-67 s stage (lock waits 42-49 min) | – | native Windows |
| 2026-11-13 | selfcal-arms `tools/check_all.py --quick` (twice) | worktree | 55 s and 23 s (lock waits 8 and 48 min); first run before that failed on ruff only (1088 s) | – | native Windows |
| 2026-11-12 | E2-B frozen arm, `rang-core run e2b.yaml` under `e2_timed.py` (gate 1), exclusive | `e2b.ms`, 272,916 rows x 4,096 ch | 6,195 s | 49.0 GB tree RSS | exit 0; every stage |
| 2026-11-12 | E2-B amended arm (`calibrate.average_freq`), the same, exclusive | the restored `e2b.ms` | 6,249 s | 49.1 GB | exit 0 |
| 2026-11-12 | E2-B gate 3b CASA arm (`e2_casa3b.py run`, CASA 6.7.6.14, 18 tasks) | the CASA copy | 3,672 s | – | 0 errors |
| 2026-11-13 | E2-B transfer selftest (`e2_transfer.py selftest`, library apply of 7 tables to scan 17) | the CASA copy | apply 168 s; 1,584 s with flag restore and comparison (queue wait included) | – | bit-exact, shared 4 slots |
| 2026-11-13 | E2-B per-scan solves (`e2_transfer.py rang`), xfer17 / leak18p / leak18ap | the CASA copy | solve 558 s for xfer17; steps 527-1,383 s / 692-820 s / 299-301 s (frozen-amended, with queue waits) | – | shared 4 slots, 8 GB budget |
| 2026-11-13 | E2-B leakage images (`e2_leakage.py`, WSClean 3.7 dirty IQUV 2048², 8 channels, -j 8) | J1939−6342 scan 18 | 1,643-1,833 s per case | – | shared 8 slots |
| 2026-11-13 | E2-B CASA development tables (`e2_casa_xfer.py dev`, 11 tasks) | luno-dev.ms copy | 2,837 s | – | shared 8 slots |
| 2026-11-13 | E2-B CASA transfer/leakage cases (`e2_casa_xfer.py rows`, gaincal + applycal) | the CASA copy | 669-690 s per case | – | shared 8 slots |
| 2026-11-13 | E2-B gate 3c score (`e2_score3c.py`, matched oracle) | 3 fields' images | under 3,219 s including the queue wait behind an exclusive bench | – | – |
| 2026-11-13 | E2-A `e2_convert.py build` / `verify` / `e2_flaghash.py` | ESO137 scans 9, 10, 11: 1,047,614 rows x 4,096 ch (194 GB) | 1,304 s / 706 s / 30 s | – | shared 4 slots, critical priority; 0 cells differ |
| 2026-11-13 | E2-B amended post chain (`e2_post.py` steps wsclean0 ... tricolour, then CASA 3b, scorers, matched 3c oracle) | `e2b.ms` and its CASA copy | wsclean3c 22,625 s; copy 4,431 s; CASA 3b 4,782 s; tricolour 1,040 s (each with queue waits) | – | shared slots; 3a exact |
| 2026-11-14 | imaging-gaps: `check_all.py --quick` (unwrapped) on the merge with main 316b4ce | worktree imaging-gaps | 938 s | – | Windows host; PASS |
| 2026-11-14 | chunk-task-api identity arms (`tools/oracles/chunk_tasks/run.py arm`, flag/calibrate/apply), `abdfb5a` vs main `30d9412` | F, O, S, C, P (17 arms incl. P2T); W (40,320 rows x 4096 ch) U/P1/P4 | small cases 7-163 s per arm; W 607 / 869 / 870 s (U / P1 / P4) | – | shared 4 slots (W 20 GB); not timing runs; all 17 comparisons identical |
| 2026-11-14 | e2b-arms copy of `e2b.ms` and two flag versions to WSL ext4 (9p `cp`, `dd`, then Windows `cp` to `\wsl.localhost`) | `D:\rang\data\e2-b\e2b.ms` (51 GB) | 378 s (`cp`, failed with ENOMEM on two TSM files) + 224 s (`dd`; the 17.9 GB file failed again) + 185 s (Windows `cp` of that file) | – | disk work, run outside the lock on the coordinator's word; 9p cannot read the 17.9 GB file; sizes and FLAG hash verified |
| 2026-11-14 | e2b-arms A2 base deep copy (CASA `tb.query().copy`, fields 1, 2) / FLAG hash (`a2_flaghash_casa.py`) | the ext4 copy, 154,812 rows | 47 s and 53 s (remade after the D:-full stop) / 25 s | – | disk work, outside the lock |
| 2026-11-14 | e2b-arms A2 CASA cases (`a2_casa.py tasks`: setjy, K, G, bandpass, Gsec, Gapp append, fluxscale; match cases twice) | 29 GB case copies, scans 18-20 | after-spec 1,051 s, match-ones 1,160 s, match-spec 1,411 s, after-ones 1,323 s | – | shared, 1 slot each at OMP 1, two at a time; setjy 235 s, K 230 s, G 228 s, B 293 s, Gsec 65 s |
| 2026-11-14 | e2b-arms A2 scoring (`a2_score.py` control / case) | rang frozen tables vs CASA tables; composites on `R/casa/e2b.ms` | 59 s / 61-96 s per case | – | shared 4 slots, RAYON 4 |
| 2026-11-14 | e2b-arms A1 mini MS (`a1_casa.py mini`) / CASA `applycal` x32 (`a1_casa.py run`) / rang side (`a1_rang.py rang`) / compare | 41 rows x 4,096 ch | 23 s / 16 s (1,448 s with the queue) / 13 s / 3 s | – | mini MS outside the lock (disk work); the rest shared, 1 slot |
| 2026-11-14 | e2b-arms A1b P probe: CASA `applycal` parang only (`a1b_casa.py`) / rang side and rule (`a1b_rang.py`) | A1 mini MS, 41 rows | 7 s / 4,731 s (almost all queue) | – | shared, 1 slot each |
| 2026-11-15 | e2b-pastro A1c P astrometry: casacore side (`a1c_casa.py`) / rang side and rule (`a1c_rang.py`) / post hoc (`a1c_posthoc.py`) | A1 mini MS, 41 rows | 3 s / 1,213 s (almost all queue) / 8.8 s | – | shared, 1 slot each; post hoc outside the lock (seconds) |
| 2026-11-15 | e2b-pastro A4: WSClean 3.7 `-niter 0` IQUV 8 ch 2048² (`a4_run.sh`) / GeMClean dirty (`a4_rang.sh`), ε 1e-4 (C6), 1e-5, 1e-6, 1e-7 | R/casa/e2b.ms in gate 3c's matched state; J1331+3030, J1939−6342, J1833−2103 | WSClean 494–2,799 s per run (reorder over /mnt/d dominates; inversion 3–18 min) / GeMClean 171–539 s per run / score 33 s | – | shared, 4 slots each (WSClean -j 4, GeMClean -j 4); unit on/off 35 s |
| 2026-11-15 | e2b-pastro A1d casacore TOPO->HADEC emulation: container side (`a1d_casa.py`) / rang side and rule (`a1d_rang.py`) | A1 mini MS + 270 synthetic directions | 1 s / 2 s | – | shared, 1 slot each |
| 2026-11-15 | e2b-pastro A4b: WSClean 3.7 `-no-small-inversion` dirty, J1833−2103 ε 1e-6 (`a4b_queue.sh`) / score (`a4_score.py nosi`) | R/casa/e2b.ms in gate 3c's matched state | 481 s (unit on 25 s, off 0 s) / about 20 s | – | shared, 4 slots / 2 slots |
| 2026-11-13 | rml-gap: GeMClean build `30d9412` (`cargo build --release`), heavy lock shared | main checkout source | 216 s compile (62 min 19 s with lock wait) | – | Windows host (16 threads, 63 GB, shared); research/rml-gap.md §8.1 |
| 2026-11-13–14 | rml-gap: `gemclean_bench_compare.py prepare`, 10 skies, 4 slots | S1-S3, H1-H4, M1, N1, N2 | 48-5,873 s per sky (lock wait included; H3 57 s at 4096²) | – | Windows host; per-sky walls in `D:\rang\outputs\rml-gap-20261113\logs\prep-*.log` |
| 2026-11-14 | rml-gap: `gemclean_bench_simulate.py`, N1 and N2 | M1 recipe, fresh seeds | 60 s; 4,321 s (lock wait included) | – | Windows host; DFT check relative 2.2e-14, 1.4e-14 |
| 2026-11-13–15 | rml-gap: GeMClean G (`-wgridder-accuracy 1e-6`), 8 threads | 10 skies, 2048² (H3 4096²) | 70.5-611.8 s; CPU 501-2,696 s (Gt) | not measured | Windows host, shared load, 8 slots; every run in `…\runs.tsv`; Gt re-runs bit-identical models |
| 2026-11-13–15 | rml-gap: GeMClean Gd (default accuracy), 8 threads | 10 skies | 73.8-602.2 s | not measured | Windows host, shared load; reported only |
| 2026-11-13–14 | rml-gap: WSClean 3.7 `rang-wsclean-native:3.7`, 8 threads | 10 skies | 181.2-1,248.1 s; CPU 384-3,264 s | 1.5 GB at 2048² | WSL docker, MS over 9p, shared load, 8 then 4 slots; three failed attempts recorded (rc 125 disk full, rc 255 ENOMEM on 9p reads) |
| 2026-11-13–15 | rml-gap: pfb-imaging 0.0.11 `init`+`grid`+`sara` (U-a), 8 threads, 20/40-cycle cap | 10 skies | 1,187-10,871 s; CPU 4,291-35,723 s | 3.7-4.0 GB at 2048², 9.3 GB at 4096² | WSL docker, stores on ext4, shared load; never converged (eps 2.3-2.9e-3 at the cap); U-b..U-d tuning on S1-S3 1,151-1,766 s |
| 2026-11-14–15 | rml-gap: DF5-O field, G / Gd / W / pfb U-a (40 cycles) | 1024² × 2″, 16 channels | 1,179.8 / 1,420.7 / 3,142.0 / 11,085.7 s; CPU 6,952 / 7,758 / 7,520 / 45,203 s | – | Windows (G, Gd) and WSL docker (W, U), shared load |
| 2026-11-14–15 | rml-gap: `analyse.py` (section 4 scoring), 4 threads | 7 skies; 9 skies | 1,695 s; 1,511 s | – | Windows host, 4 slots, 12 GB |
| 2026-11-15 | rml-gap: `compare_df5o.py measure` ×4 and `df5o_l2.py` | DF5-O arms | 19-21 s each; 11 s | – | Windows host, 4 slots |
| 2026-11-14–15 | rml-gap: pfb-imaging 0.0.11 U-up (A3, gosara preset: `chan-average 4`, `bda-decorr 0.98`, robust -0.3), 8 threads | N2, 2048² | 18,149.8 s (init 325 s, grid 89 s, sara 17,733 s), 107 cycles; CPU 69,112 s | 3.3 GB | WSL docker, 4 slots, shared load; pfb's own divergence stop, not converged; precondition failed, not scored |
| 2026-11-15 | rml-gap: `analyse.py N2` rescore (U-a, U-up, Gd, Gt) | N2 | 135 s | – | Windows host, 4 slots, 12 GB |
| 2026-11-15 | e2b-pcasa P1: casacore fixture (`p1_fixture_casa.py`, 432 cases) / held-out measure (`p1_measure.py`) / 2b re-score on A1's mini MS (`a1_rang.py rang` + `compare`) | A1 mini MS, 41 rows | about 5 s / 2 s / 6 s | – | shared, 1 slot each (RAYON 1 for the re-score) |
| 2026-11-15 | e2b-pcasa 9.17: WSClean 3.7 `-no-small-inversion` dirty at ε 1e-4, three fields (`a4c_queue.sh`) / score (`a4_score.py g3c_nosi`) | R/casa/e2b.ms in gate 3c's matched state | 471 / 2,030 / 2,485 s (J1833, J1939, J1331; 9p I/O, about 0.2 cores used on a 4-slot booking) / about 30 s | – | shared, 4 slots (over-booked: dirty-only WSClean should be 1–2 slots on an ext4 copy) |
| 2026-11-15 | e2b-close 9.18: ext4 reduced copy of R/casa/e2b.ms (`a5_copy.py`, TaQL) / WSClean 3.7 dirty on ext4 at 2 slots (C10 ε 1e-4; 3 × `-no-small-inversion` ε 1e-6) / GeMClean ε 1e-6 at 4 slots / score | R/casa/e2b.ms, 272,916 rows | 667 s (34 GB) / 232 s; 440, 775, 506 s / 198, 643 s, J1331 291 s at 46 GB (an earlier 792 s run at a 16 GB booking is void) / about 60 s | GeMClean about 45 GB private | WSClean on ext4 4.4× faster than over 9p (1,032 s, 9.10) |
| 2026-11-15 | e2b-close 9.19 attempts (not run): native sha256 of FLAG+FLAG_ROW and CORRECTED_DATA with rang's reader (`b2_hash.py`) / casacore column steps over 9p | R/casa/e2b.ms | 102 s per hash (36 GB, native) / 6 attempts failed on 9p ENOMEM or a column-shape error, 37–653 s each | – | repair of the damaged MS 10:01 (twin header + restore), hashes equal |
| 2026-11-15 | gemclean-iquv-mask M0: GeMClean `-pol IQUV -join-polarizations -channels-out 8 -join-channels -auto-mask 5` / WSClean 3.7 same, `-no-small-inversion` (`a5-mask/a5_rang.sh m0`, `a5_run.sh m0`) | G9's P1 (907,200 rows, 16 channels), 2048² | 445 s / 2,432 s | – / 1.4 GB | 4 slots each; WSClean 0.8 cores |
| 2026-11-15 | gemclean-iquv-mask A5: private matched-state copy (`a5_slim.py`, compare included) / its copy to WSL ext4 with sha256 per file | R/casa/e2b.ms, 272,916 rows, 34 GB written | 1,500 s / 1,112 s | – | 1 slot / no lock (file copy) |
| 2026-11-15 | gemclean-iquv-mask A5: GeMClean joined IQUV, 8 ch, 2048², `-auto-mask 5 -auto-threshold 3 -mgain 0.9` (`a5_rang.sh e2b`) | J1331+3030, J1939−6342, J1833−2103 of the private copy | 1,533 / 1,014 / 431 s | 40.3 / 44.9 / 20.2 GB peak RSS | 4 slots, 2.7–3.5 cores; first booked 24 GB (too low), then 46 GB |
| 2026-11-15 | gemclean-iquv-mask A5: WSClean 3.7 cleaned, `-no-small-inversion`, masked / unmasked (`a5_run.sh wsclean`) | the same three fields, ext4 copy | 1,914 / 1,923 / 1,076 s masked; 3,017 / 3,337 / 909 s unmasked | 2.0 / 2.0 / 1.4 GB; 1.4 GB | `-j 4`, booked 2 slots, 1.1–1.6 cores used |
| 2026-11-15 | gemclean-iquv-mask A5 scores (`a5_score.py a5`, `control`) | the runs above | about 60 s each | – | no lock |
| 2026-11-15 | e2b-2b 9.24 (first numbered 9.22): source sha256 native / ext4 copy E (TaQL, read-only source) / CASA 6.7.6.14 applycal on E / copy-out 68 GB with sha256 / rang apply native / 3 comparisons native | R/casa/e2b.ms, 272,916 rows × 4,096 ch | 946 s / 665 s / 336 s / 1,025 s / 353 s / 271–349 s each | – | CASA on ext4 3.2× faster than over 9p (1,061 s); bookings 1–4 slots, 4–16 GB |
| 2026-11-15 | E2-A rerun `e2_convert.py build` / `verify` / `e2_flaghash.py` (e2-acceptance.md 9.8), main 8eb5b4d's extension | ESO137 scans 9, 10, 11: 1,047,614 rows x 4,096 ch (194 GiB) | 822 s / 777 s / 30 s | 0.56 / 0.67 / 0.16 GiB (tree, `e2_diskguard.py`) | shared 4/4/2 slots; 0.93 and 0.91 cores used; 0 cells differ, hashes equal 9.1 |
| 2026-11-15 | E2-A rerun smoke `e2_dryrun.py a-rerun` (frozen wheel) | A1 small | 26 s (25.1 s guard wall) | 1.35 GiB | shared 4 slots; exit 0, every stage |
| 2026-11-15 | `check_all.py --quick`, branch e2a-rerun | repo | 996 s | – | PASS; includes the first extension build of the worktree |
| 2026-11-15 | rml-gap: pfb-imaging 0.0.11 U-up2 (A4, gosara preset without `chan-average`/`bda-decorr`), 8 threads | N2, 2048² | 18,281.3 s (init 127 s, grid 38 s, sara 18,115 s), 107 cycles; CPU 70,394 s | 4.0 GB | WSL docker, 4 slots, shared load; pfb's own divergence stop, not converged (eps 1.21e-3) |
| 2026-11-15 | rml-gap: `analyse.py N2` (U-up2 first pass; rescore with A4's secondary branch) | N2 | 646 s; 198 s (lock wait included) | – | Windows host, 4 slots, 12 GB |
| 2026-11-15 | e2b-gpol A3: CASA deep copy of FIELD_ID 0 rows (`a3_run.sh lbase` / `xbase` incl. putflags and the copy back to D:) | luno4.ms 20,000 rows / e2b.ms 118,104 rows, 4,096 ch | 728 s / 1,514 s | 0.5 GB | WSL docker, 1 slot, 3 GB booked, reading over 9p |
| 2026-11-15 | e2b-gpol A3: CASA L (copy, setjy, Gpol) / S (simulation, two Gpol) / X (setjy, three Gpol) (`a3_run.sh`) | LUNO scan 1; E2-B scan 17 | 1,107 s / 1,305 s / 638 s (Gpol 165–181 s each on X) | 1.6 / 3.7 / 1.6 GB | WSL docker, 1 slot each, OMP 1 |
| 2026-11-15 | e2b-gpol A3: rang `cal_pol.gpol` per arm (`a3_rang.py arms`), T / F / K | L 20,000 rows; S 20,000; X 118,104 | L 99–101 s; S 99–115 s; X 722 / 503 / 656 s | 2.85 GB | Windows, RAYON 4 (L, S: 2) |
| 2026-11-15 | e2b-gpol A3: `calmodels.set_model` 3C286 on X's copy | 118,104 rows | 100 s | – | Windows, 1 slot |
| 2026-11-15 | gemclean-memory: probe matrix, Stokes I and joined IQUV × 256²-2048² × 1-8 channels, `-memory-report` (`matrix.sh`, binary `2eec8c1`) | synthetic 16-antenna MS, 24,000 rows × 64 channels | 1.1-158 s per run, about 25 min in all | up to 10.7 GB heap (IQUV 2048² 8 ch) | 4 slots, `-j 4` |
| 2026-11-15 | gemclean-memory: visibility axis, IQUV 8 ch 1024² masked (`visaxis.sh`) | synthetic 32-antenna MSs, 37,200 / 74,400 / 148,800 rows × 256 channels | 50.9 / 76.6 / 121.4 s | 3.86 / 5.16 / 7.56 GB heap | 4 slots |
| 2026-11-15 | gemclean-memory: private matched-state copy (A5's `a5_slim.py`, `slim.sh`) | R/casa/e2b.ms, 272,916 rows, 34 GB written | 1,075 s | – | WSL, 1 slot; SHA-256 of FLAG and RANG_CORRECTED_DATA equal A5's |
| 2026-11-15 | gemclean-memory: GeMClean J1833−2103, A5's argv + `-memory-report` (`j1833.sh`), before / fixes 1-5 / + reader chunks (binaries) / the wheel | the private copy, field 2, scans 17-20 | 416.6 / 398.2 / 419.0 / 398.3 s | 20.21 / 10.19 / 9.19 / 9.20 GiB peak working set (private 20.25 / 13.23 / 9.20 / 9.22 GiB) | 4 slots, `-j 4`, 3.4 cores; booked 46 / 24 / 16 / 12 GB; all 153 FITS identical |
| 2026-11-15 | gemclean-memory: `tools/check_all.py --quick` | worktree at `2eec8c1` (instrumentation) | 1,173 s | – | FAIL at core-build: the matrix held `core/target/release/gemclean.exe` open (access denied); not a code failure |
| 2026-11-15 | gemclean-memory: `tools/check_all.py --quick` | worktree with the fixes | 988 s | – | PASS; takes the lock itself |
| 2026-11-15 | gemclean-memory: pytest on the branch's extension (`test_g8_gemclean`, `test_g8_identity`, `test_g6_model`, `test_g7_defaults`, `test_w4_unsupported`, `test_w2_commands`, `test_e5_final`) | worktree | 30.4 s | – | 64 passed, 3 skipped, 1 xfailed; 4 slots |
| 2026-11-15 | gemclean-memory: `cargo test --features gpu --lib gpu` | core, cold target | about 9 min (build) / 1.4 s tests | – | 6 passed; 4 slots |
| 2026-11-15 | gemclean-memory: identity sweep, before against after (`sweep.py`) | G8's tiny MS, 14 then 20 cases | about 10 s each | – | 2 slots; reference rebuilt from `2eec8c1` for the second (169 s build, 4 slots) |
| 2026-11-16 | gemclean-beam-uv: `cargo test --lib theoretic_beam` (debug, before and after the fix) | worktree core, cold target | 28 s build / 0.00 s tests | – | 4 slots |
| 2026-11-16 | gemclean-beam-uv: theoretic-beam probe, old rule against !1068 (`research/results/gemclean-beam-uv/beam_probe.py`) | 13 archived MSes (S1-S3, H1-H4, D2, M1, G9 probe, cal, cal2, cal3) | 69 s | – | 2 slots, 10 GB; first full pass 76 s |
| 2026-11-16 | gemclean-beam-uv: `tools/check_all.py --quick` | worktree, cold target | 1064 s (lock wait excluded) | – | PASS: 279 core tests, 287 pytest, gain hashes |
| 2026-11-16 | gemclean-beam-uv: GeMClean pytest files (`test_g8_gemclean`, `test_g8_identity`, `test_g6_model`, `test_g7_defaults`, `test_w4_unsupported`, `test_w2_commands`, `test_e5_final`) | worktree | 42.9 s | – | 64 passed, 3 skipped (POSIX only), 1 xfailed; 4 slots |
| 2026-11-16 | #23 step 4: `cargo build --profile gemclean` of gemclean at `7de8911` (heavy lock shared) | worktree ms-flux-fix | 251 s | – | Windows host; research/multiscale-flux-fix.md |
| 2026-11-16 | #23 step 4: `simulate_df5_field.py` held-out fields (seeds 20261116/5116, 20261117/5117, 20261118/5118) | DF5-O instrument, 1024² × 16 ch | 20.7 s, 24.2 s, 23.9 s | 867-875 MB | Windows host |
| 2026-11-16 | #23 step 4: gemclean `-multiscale` default on the three held-out pairs, `-j 4`, 4 slots | H, H2, H3 | 325 s, 351 s, 356 s | 3677-3684 MB | Windows host, shared (about 87 % CPU) |
| 2026-11-16 | #23 step 4: gemclean arms on D, `-j 4`, 4 slots: hogbom, reff, b080, b075, ref1, b070, cap, b065, default, gauss, s48, sauto, noneg | DF5-O field | 47, 80, 115, 121, 145, 191, 198, 223, 316, 328, 336, 384, 1,934 s | 2461 (Högbom), 3503-3907 MB | Windows host, shared |
| 2026-11-16 | #23 step 4: gemclean arms on H, same order | H3 field | 58, 83, 87, 127, 153, 187, 219, 253, 356, 298, 309, 357, 2,052 s | 2460 (Högbom), 3509-4033 MB | Windows host, shared |
| 2026-11-16 | #23 step 4: WSClean 3.7 arms on D (`rang-o-casa:6.7.6.14`, `-j 4`, ext4): b065, b070, b075, b080, gauss, s48, sauto, noneg | DF5-O field | 669, 725, 632, 625, 1,006, 775, 824, 2,294 s | 851-1038 MB (noneg 989) | WSL docker on the Windows host, shared |
| 2026-11-16 | #23 step 4: WSClean 3.7 on H: multiscale r1, r2, hogbom, b065, b070, b075, b080, gauss, s48, sauto, noneg | H3 field | 822, 965, 539, 686, 626, 546, 523, 717, 724, 746, 1,474 s | 282 (Högbom), 851-1062 MB | WSL docker, shared |
| 2026-11-16 | #23 step 4: `decide.py` (frozen rule over 47 measure files) | D and H measures | 0.3 s | – | Windows host, no lock |
| 2026-11-16 | #23 step 4: `verify_field.py` D after-check (1 slot) | D field, 59 MS files | 291 s including the queue | – | Windows host; ok |
| 2026-11-16 | #23 step 4: `tools/check_all.py --quick` | worktree ms-flux-fix (docs and archive only) | 107 s (330 s with the lock wait) | – | Windows host; PASS |
| 2026-11-16 | v8-tfcrop: CASA `flagdata(mode='tfcrop')` probe batches b01-b05 (`tfcrop_probe.sh`, one CASA process per batch) | 1,104-plane probe MSs, 11.3 M cells each, 5-11 arms | 11.5-41.3 s per batch; 2.0-4.1 s per arm | 1.0 GB | 1 slot, WSL Docker `rang-o-casa:6.7.6.14` |
| 2026-11-16 | v8-tfcrop: gate run 1, `rang_flagdata.py` + `compare_flagdata.py` (NumPy reference) | 26 development cases (syn-noise, syn-rfi, a1, luno; T1-T8) | 212 s | – | 1 slot |
| 2026-11-16 | v8-tfcrop: `tools/check_all.py --quick` | worktree, cold target and new venv | 1000 s (lock wait excluded) | – | FAIL on ruff format of the new test only (fixed); 279 core tests, 60 pytest, gain hashes pass |
| 2026-11-16 | ts-p1: `tools/check_all.py --quick` (new worktree venv) | worktree, cold target | 1149 s (lock wait excluded) | – | FAIL: fmt, ruff, clippy, 4 pytest; fixed |
| 2026-11-16 | ts-p1: `tools/check_all.py --quick` | worktree | 1395 s (lock wait excluded) | – | PASS: 283 core tests, 501 pytest, gain hashes |
| 2026-11-16 | ts-p1: `examples/ts_p1_sim.py tsp1-dev` / `--noiseless` twin / `tsp1-held` | 64 antennas, 64 channels, 450 × 8 s, 907,200 rows, 5.76 GB each | 63 s / 69 s / 76 s | – | 4 slots, 4 GB; D:\rang\outputs\ts-p1-20261116 |
| 2026-11-16 | ts-p1: `rang-core lightcurve`, 6 positions, 1024² at 4″, `--fits` (dev attempt 1) | tsp1-dev | 108.6 s | 151 MB | 4 threads; image 95.9 s, read 10.6 s, DFT 1.3 s; 267 CPU-s |
| 2026-11-16 | ts-p1: `rang-core lightcurve`, 2048² at 2″ (dev / held-out) | tsp1-dev / tsp1-held | 241.0 s / 318.7 s | 285 MB | 4 threads; image 228 / 302 s, DFT 1.3 / 1.6 s; shared host |
| 2026-11-16 | ts-p1: `rang-core lightcurve`, 1024² at 4″ (held-out, frozen grid) | tsp1-held | 126.3 s | – | 4 threads |
| 2026-11-16 | ts-p1: `rang-core lightcurve --no-images` (noiseless twin) | tsp1-dev twin | 13.6 s | 81 MB | DFT only |
| 2026-11-16 | ts-p1: WSClean 3.7 `-intervals-out 450 -j 4`, 1024² at 4″ (dev / held-out) | ext4 copy, RESIDUAL_DATA | 128.5 s / 125.6 s | 155 MB | rang-wsclean-native:3.7, WSL; drops about 530-650 samples per interval beyond the grid |
| 2026-11-16 | ts-p1: WSClean 3.7 `-intervals-out 450 -j 4`, 2048² at 2″ (dev / held-out) | ext4 copy | 312.4 s / 402.2 s | 271 / 273 MB | all 129,024 samples gridded per interval |
| 2026-11-16 | ts-p1: `examples/ts_p1_measure.py` with in-stream T1 (remakes rang's snapshots) | tsp1-dev / tsp1-held, WSClean FITS over \\wsl.localhost | about 6-8 min | – | 4 slots, 6 GB |
| 2026-11-16 | ts-p1: `rang-core image` run arm (GeMClean 2048² at 2″, write_model) | copy of tsp1-dev, DATA | 89.8 s | – | GeMClean 58 s, MODEL_DATA 31 s; 4 threads |
| 2026-11-16 | v8-tfcrop: CASA probe batches b06-b09 (`tfcrop_probe.sh`) | 1,104-plane probe MSs, 3-21 arms | 9.5-52.0 s per batch | 1.0 GB | 1 slot |
| 2026-11-16 | v8-tfcrop: gate runs 2 and 3 and the post-hoc run (`rang_flagdata.py` + `compare_flagdata.py`, window statistics on) | 26 development cases | 70, 70, 72 s | – | 1 slot |
| 2026-11-16 | v8c-tfcrop: CASA `flagdata(mode='tfcrop')` readout probe batches c01-c10 (`tfcrop_probe.sh`, one CASA process per batch) | 1,104-plane probe MSs (`t24x40x256.ms`), 11.3 M cells each, 1-4 arms | 3.3-22.3 s per batch; 1.9-5.0 s per arm | 1.0 GB | 1 slot, WSL Docker `rang-o-casa:6.7.6.14` |
| 2026-11-16 | v8c-tfcrop: readout inversion and candidate scoring (`readall.py`, `evalflags.py` sweeps; NumPy, single thread) | readout groups of c01-c10 | 5 s to about 6 min per sweep | under 2 GB | 1 slot (2-4 GB booked) |
| 2026-11-16 | v8c-tfcrop: CASA readout batches c11, c12 (`tfcrop_probe.sh`) | 1,104-plane probe MSs, 2 arms | 6.0 s per batch | 1.0 GB | 1 slot |
| 2026-11-16 | v8c-tfcrop: N1 check of a template candidate through `rang.tfcrop.plane` (`n1eval.py`, NumPy) | V8 probe b05/b04 N1, 1,104 planes, 6 arms | about 3-4 min per candidate | under 2 GB | 1 slot |
| 2026-11-16 | gemclean-stop28: `cargo test --release --lib stop_tolerance`; `cargo build --release --bin gemclean` | worktree core, cold target | 2 m 46 s build, 3.8 s tests; build about 3 min | – | 8 slots |
| 2026-11-16 | gemclean-stop28: GeMClean development grid, S1-S3 × (default, ε 0, 0.005, 0.01, 0.02, 0.05, 0.10) (`stop28_runs.py dev`, binary `0775c4f`, accuracy 1e-6) | 14.5 M visibilities, 2048², `-j 8` | 17.8-28.6 s each, 480 s in all | 2.74 GiB | 8 slots; native Windows |
| 2026-11-16 | gemclean-stop28: `gemclean_bench_simulate.py` H5-H8 | 1,814,400 rows × 8 | 48-164 s (lock wait included) | – | booked 4 slots, used about 1 core |
| 2026-11-16 | gemclean-stop28: `gemclean_bench_compare.py prepare`, H1-H8 | 2048² (H3 4096²) | 44-1,037 s (lock wait included; H5 1,037 and H8 214 s queued) | – | 4 slots, 12 GB booked |
| 2026-11-16 | gemclean-stop28: GeMClean default and ε 0.02, H5-H8; H1-H4; bright cases (4) | 2048² (H3 4096²), `-j 4` | 28-59 s; 30-148 s; 29-95 s | 2.7 GiB (5.0 at 4096²) | 4 slots |
| 2026-11-16 | gemclean-stop28: WSClean 3.7 fast / plain, H5-H8 (`stop28_wsclean.sh`, `rang-wsclean-native:3.7`, nominres) | 2048², `-j 8` | 203 / 1,749, 114 / 227, 139 / 205, 173 / 781 s | – | WSL; fast 8 slots, plain 3 (it used about 2.2 cores; first booked 8, stopped and rebooked) |
| 2026-11-16 | gemclean-stop28: GeMClean pilot, default and ε 0.02: A 3 mJy, B 3 mJy, A 1 mJy | 152 / 142 M active visibilities, 4096 × 3″, `-j 4`, accuracy 1e-6 | 336 / 255, 230 / 240, 613 / 499 s | 10.9-11.4 GiB | 4 slots, 20 GB booked |
| 2026-11-16 | gemclean-stop28: `gemclean_heldout_real.py prep`, cal2 and cal3 | 4096 × 3″ | 572, 533 s (lock wait included) | – | 4 slots, 24 GB booked |
| 2026-11-16 | gemclean-stop28: `gemclean_bench_compare.py score` (dev, seen, new, WSClean, shipping); `gemclean_heldout_real.py score` / `compare` (pilot) | 2-7 jobs per call | 3.4-7.8 s per job; pilot score 120-149 s, compare 6-17 s | – | bench scores without the lock (single core, seconds); pilot under 4 slots |
| 2026-11-16 | gemclean-stop28: GeMClean H5-H8 at the shipping accuracy (1e-4 single), default and ε 0.02 | 2048², `-j 4` | 14-18 s each | – | 4 slots; post hoc |
| 2026-11-16 | gemclean-stop28: `tools/check_all.py --quick` | worktree, cold target | 1150 s (lock wait excluded) | – | PASS |
| 2026-11-16 | gemclean-stop28: GeMClean and MCP pytest files (the seven GeMClean files and `test_mcp_server`) | worktree extension | 57.5 s | – | 85 passed, 5 skipped, 1 xfailed; 4 slots |
| 2026-11-16 | ts-p1 P2: `examples/ts_p1_sim.py tsp1-noise` / `tsp1-held2` | 907,200 rows; 5.76 / 8.55 GB | 108 s / 93 s | – | 4 slots |
| 2026-11-16 | ts-p1 P2: `rang-core lightcurve --candidates 5`, 2048² at 2″ (noise / held2) | tsp1-noise / tsp1-held2 | 361 s / 359 s | 286 / 288 MB | 4 threads, shared host (about 2.4 cores in use) |
| 2026-11-16 | ts-p1 P2: WSClean 3.7 `-intervals-out 450 -j 4`, 2048² at 2″ | tsp1-held2 ext4 copy, RESIDUAL_DATA, WEIGHT_SPECTRUM | 339.6 s | 274 MB | ignores FLAG_ROW |
| 2026-11-16 | ts-p1 P2: `maturin develop --release --features gpu` | worktree, target in ~/Build/tmp/20261116-ts-p1-gpu | 5 min 22 s (cold) | – | 8 slots |
| 2026-11-16 | ts-p1 P2: T5, 45 snapshots at 2000², wstack CPU / GPU / wgrid | tsp1-held2 | about 6.0 s / 2.5 s per snapshot | – | 8 threads; RTX 4070 Ti, f64 |
| 2026-11-16 | ts-p1 P2: `tools/check_all.py --quick` | worktree | 214 s (lock wait excluded) | – | PASS: 504 pytest |
| 2026-11-16 | ts-p1 P2: T6 exclusive ticket | – | not started | – | head of the queue, blocked by an IDLE 4-slot E2-A hold; withdrawn |
| 2026-11-16 | e2n: `e2n_meta.py` run 1 (metadata plus a sparse flag fraction) | SARAO CBID 1735268787, RDB over HTTPS | 607 s, failed | 1.3 GB | `StoreUnavailable` connect timeout on a `correlator_data` chunk; WSL, 1 slot |
| 2026-11-16 | e2n: `e2n_meta.py` run 2 (metadata only) | the same | 732 s (469 s `katdal.open`) | 1.3 GB | RDB at about 0.7 MB/s; WSL, 1 slot |
| 2026-11-16 | e2n: `e2n_fetch.py`, katdal scan 35 (J1939-6342) | 414 chunks, 5.98 GB, plus the 328 MB RDB | 1,457 s | 1.0 GB | 4.1 MB/s overall, 8 HTTPS workers; WSL to D: over 9p |
| 2026-11-16 | e2n: `mvftoms.py -f -a` test, katdal scan 35 | 139,934 rows × 1,024 × 4, local MVF on D: | 171 s | 3.7 GB | straight to D: over 9p, rc 0; MS 8.8 GB (with SIGMA_SPECTRUM); deleted |
| 2026-11-16 | e2n: `tools/wheel/build.py` | worktree at 8f3e191 | 195 s (maturin) | – | 8 slots, 12 GB shared |
| 2026-11-16 | e2n: `tools/check_all.py --quick` | worktree at e9fa922 | 924 s (lock wait excluded) | – | PASS |
| 2026-11-16 | e2n: `e2n_fetch.py`, the rest of the selection (Windows host, WSL to D:) | 6,128 chunks, 88.6 GB in two runs (16, then 32 workers) | 16,002 s | 1.2 GB | 5.5 MB/s, the archive's rate; 3 failed (2 × HTTP 404, 1 timeout) |
| 2026-11-16 | e2n: `e2n_fetch.py` (host nash, nice/ionice), the selection | about 4,600 chunks fetched, the tail streamed from the Windows copy | 5,975 s, then a 632 s refetch | 1.0 GB | 9-15 MB/s; upload Windows → nash about 5 MB/s |
| 2026-11-16 | e2n: `mvftoms.py -f -a` (host nash, nice/ionice), the selection | 2,229,489 rows × 1,024 × 4, local MVF | 835 s | 5.6 GB | MS 139 GB with SIGMA_SPECTRUM, 105 GiB after |
| 2026-11-16 | e2n: `e2n_prep_ms.py` (host nash) | e2n.ms: token check, SIGMA_SPECTRUM drop, map, flag hashes | 40 s | – | – |
| 2026-11-16 | e2n: WSClean 3.7 build check, two images × dirty + PSF | G3 D1.ms, 1,024² | about 2 min | – | Windows host WSL docker, 4 slots |
| 2026-11-16 | v8c-tfcrop: `tools/check_all.py --quick` | worktree after merging origin/main | 894 s (lock wait excluded) | – | PASS; takes the lock itself |
| 2026-11-16 | lock-backfill: `tools/check_all.py --quick` | worktree, fresh .venv | 997 s (lock wait excluded; 1113 s wall) | – | PASS: 314 pytest |
| 2026-11-16 | msv4-interop: xradio 1.3.1 `convert_msv2_to_processing_set`, defaults | 9 MSv2s (20-12480 rows) | 3.2-4.3 s each; 11.6 s for `A-casa.ms` | – | WSL, Python 3.12, under the lock (2 slots, 4 GB) |
| 2026-11-16 | msv4-interop: xarray-ms 0.5.14 `open_datatree` + `to_zarr` | the same 9 MSv2s | 3.0-4.2 s each; 11.8 s for `A-casa.ms` | – | WSL; whole conversion job 411 s wall with lock wait, peak RSS 689 MB |
| 2026-11-16 | msv4-interop: `msv4_interop.py check` (rang.core_ms + rang.msv4) | 9 cases × 2 arms | 9 s wall | – | Windows, 1 slot; `A-casa` xradio arm 0.4 s |
| 2026-11-16 | msv4-interop: `tools/check_all.py --quick` | worktree, fresh .venv | 1011 s (lock wait excluded) | – | FAIL, 3 tests: the note not yet in the research index, and two `test_msv4` failures (the complex pad rule, a fixture zip without `table.lock`); all fixed |
| 2026-11-16 | msv4-interop: `tools/check_all.py --quick` | worktree, after the records | 35 s (lock wait excluded) | – | PASS: 63 pytest, 4 skipped |
| 2026-11-16 | msv4-interop: `tests/test_msv4.py` with xarray and zarr blocked | worktree | 0.05 s | – | 6 skipped, the skip path |
| 2026-11-16 | msv4-m1: `tools/check_all.py --quick` | worktree, fresh .venv | 875 s (lock wait excluded) | – | PASS |
| 2026-11-16 | msv4-m1: `msv4_interop.py check`, run 05 | 9 cases × 2 arms, `convert-01` stores | 9 s wall | – | Windows, 1 slot, 4 GB |
| 2026-11-16 | msv4-m1: `m1_diag_autos.py`, run 06 | 9 cases, xarray-ms arm | 10 s wall | – | Windows, 1 slot, 4 GB |
| 2026-11-16 | msv4-m1: `tools/check_all.py --quick` | worktree, after the records | 33 s (lock wait excluded) | – | PASS |
| 2026-11-16 | msv4-m1b: xarray-ms 0.5.14 `open_datatree(auto_corrs=True)` + `to_zarr` (`convert-02`) | 9 MSv2s | 3.0-4.0 s each; 12.2 s for `A-casa.ms` | – | WSL, 2 slots, 4 GB; 42 s wall, peak RSS 890 MB |
| 2026-11-16 | msv4-m1b: `tools/check_all.py --quick` | worktree, fresh .venv | 836 s (lock wait excluded) | – | PASS |
| 2026-11-16 | msv4-m1b: `msv4_interop.py check`, run 07 | 9 cases × 3 arms | 10 s wall | – | Windows, 1 slot, 4 GB |
| 2026-11-16 | msv4-m1b: `tools/check_all.py --quick` | worktree, after the records | 35 s (lock wait excluded) | – | PASS |
| 2026-11-16 | msv4-m2: `msv4_m3m2.py make-m3` (python-casacore) | c10-c14 from fixture scan 9 | 17 s wall | – | WSL, 1 slot, 4 GB |
| 2026-11-16 | msv4-m2: `convert-m3`, xradio 1.3.1 and xarray-ms 0.5.14 `auto_corrs=True` | 5 MSv2s × 2 arms | xradio 3.6-5.6 s, xms-auto 3.3-6.2 s each; 52 s run | – | WSL, 2 slots, 4 GB; 193 s with lock wait, peak RSS 512 MB |
| 2026-11-16 | msv4-m2: `tools/check_all.py --quick` | worktree, fresh .venv | 1108 s (lock wait excluded) | – | PASS |
| 2026-11-16 | msv4-m2: `check-m3`, run 08 | c1-c9 control × 2 arms, c10-c14 × 2 arms per data group | 16 s wall | – | Windows, 1 slot, 4 GB |
| 2026-11-16 | msv4-m2: `m2`, run 09 (Tricolour on c5, MSv2 ×2 and MSv4 ×2) | 140 rows × 4096 channels | 5 s wall; stage 0.5-0.6 s, kernel 0.19-0.22 s | – | Windows, 4 slots, 8 GB |
| 2026-11-16 | msv4-m2: `tools/check_all.py --quick` | worktree, after the records | 44 s (lock wait excluded) | – | PASS |
| 2026-11-16 | e2b-confirm: `c3_flags.py check` (native, rang's reader: npz flags, E3 input DATA) | E2-B, 272,916 rows | 570 s | – | 1 slot, 8 GB |
| 2026-11-16 | e2b-confirm: E on ext4 (TaQL from the read-only E3 input, flags rebuilt) | E2-B, 272,916 rows | 607 s | – | WSL docker, 2 slots |
| 2026-11-16 | e2b-confirm: CASA 6.7.6.14 applycal, 3 calls, on ext4 | E2-B | 354 s | – | WSL docker, 2 slots, 12 GB |
| 2026-11-16 | e2b-confirm: rang apply (native, today's main), per field J1833 / J1939 / J1331 | 35,112 / 119,700 / 118,104 rows | 137 / 173 / 140 s | – | 4 slots, 16 GB |
| 2026-11-16 | e2b-confirm: GeMClean joined IQUV 2048² 8 ch, dirty ε 1e-6 (J1833 / J1939 / J1331) | E2-B fields | 83 / 216 / 260 s | 8.8 / 17.8 / 16.9 GB | `-j 4`, 4 slots, shared load |
| 2026-11-16 | e2b-confirm: GeMClean the same, cleaned `-auto-mask 5`, ε 1e-4 | E2-B fields | 422 / 983 / 1,028 s | 9.2 / 16.7 / 14.6 GB | `-j 4`, 4 slots, shared load |
| 2026-11-16 | e2b-confirm: WSClean 3.7 the same, dirty / cleaned, `-no-small-inversion` | E2-B fields on ext4 | 234-415 s / 893-1,826 s | 0.5-0.8 / 1.4-2.0 GB | WSL docker, 2 slots, `-j 2` / `-j 4` |
| 2026-11-16 | e2b-confirm: `tools/check_all.py --quick` | worktree, cold | 1364 s (lock wait excluded) | – | PASS |
| 2026-11-16 | gpu-grid (#12): cargo build `gemclean` profile, baseline `a931b6c` | core, -j 4 | 305 s | – | native Windows, shared 4 slots |
| 2026-11-16 | gpu-grid: cargo build `gemclean` profile, feature `gpu` (`gemclean`, `gpu_grid_parity`) / feature off | core, -j 4 | 481 s / 176 s | – | `9ad7e75` |
| 2026-11-16 | gpu-grid: `cargo test --features gpu --lib wgridder::gpu` (debug) | 4 tests | 82 s | – | RTX 4070 Ti; the one-visibility batch test dominates |
| 2026-11-16 | gpu-grid: GeMClean CPU `a931b6c`, coarse / fine, `-j 8` shared | S1 S2 S3 H1 H2 H4 (2048²), H3 (4096²) | 13.5-47.6 s / 18.2-68.1 s | – | Gate 0 baseline; per-run walls in `base/*.log` |
| 2026-11-16 | gpu-grid: GeMClean `-gpu`, coarse / fine, `-j 8` shared | same seven skies | 13.9-45.4 s / 19.6-73.2 s | – | Gate 2; 588-1342 MiB on the GPU |
| 2026-11-16 | gpu-grid: GeMClean CPU / `-gpu`, coarse, `-j 8` shared | pilot-512 (4096², 3asec) | 196.0 s / 189.5 s | – | major cycles 99.3 s (5) / 65.9 s (4); GPU 4096 MiB, 3 batches per call |
| 2026-11-16 | gpu-grid: `gpu_grid_parity`, one residual + `dirty2vis` per arm | 7 skies x 2 forms, pilot | under 1 min per case; pilot 3.3 min (dirty image 2.3 min) | – | Gate 1; 8 threads |
| 2026-11-16 | gpu-grid: `tools/check_all.py --quick` | worktree | 987 s (lock wait excluded) | – | FAIL: cargo fmt only (fixed); 469 pytest passed |
| 2026-11-16 | gpu-grid: exclusive timing tickets (GeMClean Windows, WSClean WSL) | S1 H2 H3 plan | not started | – | 17:07-18:25; 4 + 4 tickets withdrawn after 10 min at the head (IDLE 4-slot E2-A hold); 1 GPU arm void (card 10.9 of 12.3 GB used) |
| 2026-11-16 | gpu-grid: exclusive timing tickets, second attempt (coarse, 1024 MiB) | S1 H2 H3 plan | not started | – | 18:40-18:57; WSClean ticket past the 15 min drain limit behind a long 1-slot fetch and a 2-slot job; withdrawn |
| 2026-11-16 | gpu-grid: `tools/check_all.py --quick` (final) | worktree `393ebd9` | 986 s (lock wait excluded) | – | PASS: 518 pytest |
| 2026-11-16 | nash-host, host nash: uv 0.13.8 `uv venv --python 3.14` + `uv pip install` of the check's ten extras, ruff, maturin | `5bade77`, empty cache | 23 s | – | shared host, nice 19; system Python 3.12 failed first (`sphinx>=9.2` needs 3.13) |
| 2026-11-16 | nash-host, host nash: `cargo +1.93 fetch`, three manifests | `5bade77` | 11 s | – | needed before the check: its cargo steps run `--offline` |
| 2026-11-16 | nash-host, host nash: `tools/check_all.py --quick --slots 16 --mem 32`, first | `5bade77` | 22 s | – | FAIL: every core and extension step, `no matching package named rayon` (empty cargo registry, `--offline`) |
| 2026-11-16 | nash-host, host nash: `tools/check_all.py --quick --slots 16 --mem 32` | `5bade77`, cold target | 997 s (lock wait excluded; 16:38 with start-up) | – | FAIL: gain-hash gate only (archive absent); fmt, ruff, clippy, root 23 and core 290 Rust tests, extension build pass; no pytest selected (no diff); nice 19, load1 1-11 |
| 2026-11-16 | nash-host, host nash: WSClean 3.7 `-size 512 512 -scale 8asec -weight briggs 0.5 -niter 500 -data-column DATA -j 16 -no-update-model-required` | public fixture scan 9 (copy) | 3.33, 2.88, 2.87 s | 74 MB | smoke, not a speed result: shared host, nice 19, our exclusive lock, load1 1.6-1.8; inversion 2.6 s of 3.3 |
| 2026-11-16 | nash-host, host nash: GeMClean (`.venv/bin/gemclean`, extension at `5bade77`), same arguments | public fixture scan 9 (copy) | 0.97, 0.98, 0.96 s | 137 MB | smoke as above; 500 components, 2 major cycles, AVX2 tier; repeats alternate with WSClean |
| 2026-11-16 | nash-host, host nash: `tools/check_all.py --slots 16 --mem 48` (full) | `5bade77`, warm targets | 683 s (lock wait excluded; 11:23 with start-up) | – | FAIL: gain-hash gate only (archive absent); pytest 1627 passed, 50 skipped (archives, oracles); nice 19 |
| 2026-11-16 | nash-host, host nash: `pytest -q -n 16 -rs` | `5bade77` | 126 s | – | 1627 passed, 50 skipped; run for the skip reasons; nice 19 |
| 2026-11-16 | nash-host: `tools/check_all.py --quick`, Windows host | worktree, branch `nash-host` | 1049 s (lock wait excluded) | – | PASS: 318 pytest passed, 13 skipped; new worktree venv and cold targets |
| 2026-11-16 | floor-2: `examples/floor2_tests.py smoke --rows-limit 6000` (declared smoke, 4 simulated arms), heavy lock shared 2 slots 6 GB | ESO137 set A, 6,000 rows × 32 channels | 208.6 s compute, 230 s with the queue | – | native Windows host; research/floor-2.md section 10 |
| 2026-11-16 | floor-2: `examples/floor2_tests.py all` (prep, 5 facet sets + 3 extended images, 25 arms + pilot + 3 G3 arms × 6 tests, summary), heavy lock shared 6 slots 16 GB, `RAYON_NUM_THREADS=6` | ESO137 set A, 823,500 rows × 32 channels | 1,634.5 s compute (prep and skies about 6 min, arms 50-65 s each, pilot 54 s); 1,925 s with the queue | – | native Windows host; research/floor-2.md section 11 |
| 2026-11-16 | floor-2: `tools/check_all.py --quick` | worktree `7726693` | 1,049 s (lock wait excluded) | – | PASS |
| 2026-11-16 | nash-gainhash, host nash: `fetch-luno-support.sh` + `fetch-luno-solve.sh` (+ `--data`), public S3 | LUNO slice and solve inputs, 2,747 objects, 5.94 GB | 428 s (81 + 347) | – | shared host, nice 19, ionice idle, serial curl; load1 0.37 before, 0.60 after; receipts identical to the workstation's |
| 2026-11-16 | nash-gainhash, host nash: `tools/check_all.py --slots 16 --mem 48` (full), archive in `~/rang-data/outputs` | `9d1cf8f`, warm targets | 213 s (lock wait excluded) | – | PASS, every step; gain-hash gate 2.77 s; pytest 1634 passed, 50 skipped; nice 19; load1 0.62 before, 6.54 after |
| 2026-11-16 | nash-gainhash: `tools/check_all.py --quick`, Windows host | worktree, branch `nash-gainhash` | 926 s (lock wait excluded; 1,450 s with the queue) | – | PASS; docs-only diff |
| 2026-11-16 | floor-3 arm P: copy to four correlations, G0, `rang-core selfcal` (Sp 300 s, GeMClean round 1 and final), score; heavy lock shared 8 slots 20 GB, `RAYON_NUM_THREADS=8` | ESO137 pilot `cal2.ms`, 823,500 rows | selfcal 1,138 s (solve 609 s, images 235 s and 167 s); copy 34.6 s, G0 29.4 s, score 52.1 s; 1,586 s in all | – | native Windows host; research/floor-3.md section 9; first attempt refused in 30 s (clarification 1) |
| 2026-11-16 | floor-3 arm PL: the same, solve above 400 m (`minuvw_m: 400`), no G0; heavy lock shared 8 slots 20 GB, `RAYON_NUM_THREADS=8` | ESO137 pilot `cal2.ms`, 823,500 rows | selfcal 971 s (solve 510 s, images 187 s and 162 s); copy 36.9 s, score 54.3 s; about 1,065 s compute, 2,734 s with about 28 min in the queue | – | native Windows host; research/floor-3.md section 9 |
| 2026-11-17 | floor-3: `tools/check_all.py --quick` | worktree `3bf41bd` | 940 s (lock wait excluded), 954 s in all | – | PASS; native Windows host |
| 2026-11-16 | gemclean-memory2: `tools/check_all.py --quick` | worktree at main 6909a31 (unchanged) | 1,109 s | – | PASS; takes the lock itself |
| 2026-11-16 | gemclean-memory2: input rebuild (`prep_queue.sh`: npy, make E on ext4, three subsets, D: copies, rang's apply) | E2-B `e2b.ms`, 272,916 rows | about 71 min (21:04-22:15) | – | make 809 s; apply 329 / 905 / 123 s (fields 2, 0, 1); shared host |
| 2026-11-16 | gemclean-memory2: `cargo build --release --bin gemclean` | core, main 6909a31 | 318 s | – | 4 slots, including lock wait |
| 2026-11-16 | gemclean (baseline 6909a31), A5's argv + `-memory-report`, `-j 4` | J1833−2103, 33,880 rows × 4096 ch, IQUV joined, 8 ch, 2048² | 404.3 s | 8.40 GiB tree RSS (9.20 private) | shared host, 4 slots |
| 2026-11-16 | gemclean (baseline 6909a31), the same | J1331+3030, 113,960 rows | 804.0 s | 15.87 GiB (17.38 private) | shared host |
| 2026-11-16 | gemclean (baseline 6909a31), the same | J1939−6342, 115,500 rows | 920.1 s | 16.46 GiB (17.43 private) | shared host |
| 2026-11-16 | gemclean `-reorder` (42ad6c6), the same | J1833−2103 | 335.1 s | 7.17 GiB (7.19 private) | shared host; FITS identical |
| 2026-11-16 | gemclean `-reorder` (42ad6c6), the same | J1331+3030 | 791.1 s | 9.12 GiB (9.14 private) | shared host; FITS identical |
| 2026-11-16 | gemclean `-reorder` (42ad6c6), the same | J1939−6342 | 880.8 s | 9.10 GiB (9.12 private) | shared host; FITS identical |
| 2026-11-16 | gemclean 42ad6c6 without `-reorder`, the same | J1833−2103 | 417 s | 9.18 GiB (9.20 private) | shared host; FITS identical to the baseline |
| 2026-11-16 | gemclean-memory2: identity sweep (`sweep.py`, 21 cases × 3 binaries) | G8's tiny MS | 27 s | – | 2 slots |
| 2026-11-16 | gemclean-memory2: `cargo test --test gemclean_memory` (debug) | the two cases | 315 s tests (1,757 s with build and lock wait) | – | 4 slots |
| 2026-11-16 | gemclean-memory2: `tools/check_all.py --quick` | branch at 04e3a86 | 911 s | – | PASS (the run before, 865 s, FAIL at core-clippy: type_complexity, fixed) |
| 2026-11-17 | `python -m rang.gemclean -reorder` (wheel, 04e3a86), A5's argv | J1833−2103 | 330.9 s | 7.18 GiB tree RSS | shared host; FITS identical to the baseline |
| 2026-11-17 | gemclean-memory2: `tools/check_all.py --quick` | branch at 07ba321 | 154 s | – | PASS |
| 2026-11-17 | gemclean-memory2: identity sweep on the regression case's MS (6 cases × 3 binaries) | 33,120 rows × 128 ch, two reader chunks | 98 s | – | 2 slots |
| 2026-11-15/16 | E2-A rerun, rang arm (`rang-core run e2a-rerun.yaml`, frozen wheel, `e2_timed.py` in `e2_diskguard.py`) | e2a.ms, 1,047,614 rows x 4,096 ch | 37,272 s (flag 2,738, calibrate 4,390, apply 578, image 5,280, selfcal 24,270) | 45.4 GB tree | exclusive; rc 0 |
| 2026-11-16 | E2-A post chain (`e2a_post.sh`, 22 steps) | e2a.ms in place | 13.3 h: wsclean0 817 s, daskms 2,894 s, applycal-inplace 3,138 s, compare 2,700 s, qc-avg 3,315 s, qc-selfcal 246 s, WSClean 3c dirty 3,367 s / clean 26,057 s / nosi dirty 3,538 s, restore 421 s, Tricolour 336 s (out of memory) | - | shared, bookings in 9.10; MS over 9p |
| 2026-11-16 | E2-A Tricolour per primary scan (`tricolour-scans 9,11`) | scans 9, 11 | about 20 min | - | 8 slots, 32 GB |
| 2026-11-16/17 | E2-A rows (`e2a_rows.sh`): CASA 3b KGB,KGB / CORRECTED_DATA copy / CASA applycal target / oracle WSClean clean / rang calibrate scan 9 | e2a.ms | 3,236 s / 503 s / 2,382 s / 26,837 s / 2,053 s | - | shared; all rc 0 |
| 2026-11-17 | e2a-3b-diag D0: archived E2-A 3b tables, 16 composites (every 8th time) and term swaps; heavy lock 2 slots 16 GB | `e2a.ms` metadata, 188,497,920 cells per composite | 203 s; D0b (K label swaps, 6 composites) 55 s | – | native Windows host; research/e2a-3b-diag.md section 7 |
| 2026-11-17 | e2a-3b-diag D1 build: CASA 6.7.6.14 `table.query` + deep copy of 15 antennas' field-0 rows (source read-only over 9p), flags, delmod, 6 copies; lock 2 slots 6 GB | `e2a.ms` → 12,480 rows × 4,096 channels | base 98 s, build 313 s in all | – | WSL docker |
| 2026-11-17 | e2a-3b-diag rang calibrate (frozen wheel), K G B A K G B on the subset; lock 4 slots 8 GB (T-T 20 GB) | subset, 12,480 rows | R0 145 s; T-I (cap 200) 158 s; T-T (`average_time` off, 16 GB limit) 308 s, first try refused at 8 GB in 11 s; T-S strict stop 135 s averaged, 973 s unaveraged | – | native Windows host |
| 2026-11-17 | e2a-3b-diag CASA 6.7.6.14 3b arm variants on the subset; lock 4 slots 8 GB | subset | C0 193 s, T-F 142 s, T-K 48 s, T-W 213 s, T-M 260 s (setjy with MODEL_DATA 59 s), T-K2 98 s | – | WSL docker, three in parallel |
| 2026-11-17 | e2a-3b-diag scoring (composites, residual delays) and D2 (B1 four ways, this branch's code); lock 2-4 slots 10-16 GB | subset | score 42-61 s per pass; D2 56 s (B1 8-16 s each) | – | native Windows host |
| 2026-11-17 | e2a-3b-diag D3: CASA 6.7.6.14 deep copy of `e2a.ms` field 0 (61 antennas) over 9p and putflags; then this branch's `cal_bandpass.bandpass` B1 averaged, off and on, chunked 6 GB; lock 2 slots 12 GB (copy), 8 slots 16 GB (solve, about 1 core used) | 196,664 rows × 4,096 channels, 37 GB copy | copy 1,060 s, flags 36 s; B1 off 300 s, on 371 s; score 47 s | – | WSL docker for the copy, native Windows for the solve; also T-K3 (CASA) 95 s |
| 2026-11-17 | `maturin develop --release` (xf-preavg worktree, fresh target) | repo | 218 s | – | Windows workstation; heavy lock 8 slots |
| 2026-11-17 | `simtruth_ms generate poldx --noiseless` (xf-preavg held-out, 720 s 3C286-SIM scans) | 448 integrations, 16 ant, 256 ch | 8.8 s | – | Windows workstation; 677 MB MS |
| 2026-11-17 | `rang-core run` calibrate + apply, E2-B polcal chain, `average_time` on / off | chi-offset dev sim (104 int) | 10 s / 9 s | – | Windows workstation; 4 slots; includes the MS copy |
| 2026-11-17 | `rang-core run` calibrate + apply, as above, `average_time` on / off | xf-preavg held-out sim (448 int) | 34 s / 33 s | – | Windows workstation; 4 slots; includes the MS copy |
| 2026-11-17 | CASA 6.7.6.14 chain (`oracle_pol.py`, WSL container), polcal preavg 300 / 8 | chi-offset dev sim | 38 s / 28 s | – | includes the MS copy |
| 2026-11-17 | CASA 6.7.6.14 chain, polcal preavg 300 / 60 / 8 | xf-preavg held-out sim | 125 s / 103 s / 127 s | – | includes the MS copy |
| 2026-11-16 | nash-timings, host nash: `tar` over ssh of `tsp1-held2.ms` + positions/truth, workstation to nash | 8.5 GB, 73 files | 2,034 s | – | about 4.2 MB/s; nice 19, ionice idle on nash; SHA-256 of every file equal |
| 2026-11-16 | nash-timings, host nash: `examples/a1_simtruth.py generate w3 ... --workers 3 --chunk-ints 1` | main `3d2995a` | 153 s (lock wait excluded) | – | shared 3 slots, nice 19; DATA column not bit-identical to D:'s `w3.ms` (other columns equal), so not used |
| 2026-11-16 | nash-timings, host nash: `tar` over ssh of `w3.ms`, workstation to nash | 7.5 GB, 65 files | 1,931 s | – | about 4.2 MB/s; SHA-256 of every file equal |
| 2026-11-16 | nash-timings, host nash: WSClean v3.7 from source (`PORTABLE=OFF`, Release, `-j 12`), second attempt | `4f395b28` | not timed | – | first attempt failed at link: cmake found a stray Python 3.6; fixed by naming 3.12 |
| 2026-11-16 | nash-timings, host nash: `maturin develop --release`, 2 worktrees (`abdfb5a`, `3544c0d`) | cold targets | not timed | – | shared 12 slots, nice 19 |
| 2026-11-17 | TS-P1 T6, host nash: `rang-core lightcurve` 2048² at 2″, `RAYON_NUM_THREADS=16`, 3 readings | `tsp1-held2`, 907,200 rows × 64 ch | 355.4, 360.7, 358.3 s (median 358.3) | 302 MB | exclusive among our jobs, nice 19; foreign load 0.21-0.27 cores; load1 1.0-4.2 before, 6.7-7.6 after (our 16 threads); research/ts-p1.md 15.9 |
| 2026-11-17 | TS-P1 T6, host nash: WSClean 3.7 native `-intervals-out 450 -j 16`, 3 readings | the same, own copy | 346.0, 343.4, 343.3 s (median 343.4) | 281 MB | as above; foreign load 0.19-0.28 cores; load1 2.9-4.2 before, 4.6-6.3 after |
| 2026-11-17 | chunk-task-api section 5, host nash: W-B-r0 (main `30d9412`, `RAYON_NUM_THREADS=16`, `memory_limit_gb: 32`), flag / calibrate / apply | W3's `w3.ms`, 40,320 rows × 4096 ch | 178.0 / 201.1 / 196.5 s | 2.6 / 6.3 / 13.1 GB | exclusive among our jobs, nice 19; foreign load 0.26-0.37 cores; load1 2.1-2.7 before; research/chunk-task-api.md 6.1 |
| 2026-11-17 | chunk-task-api section 5, host nash: W-N1-r0 (`abdfb5a`, `processes: 1, threads: 16`), flag / calibrate / apply | the same | 171.5 / 200.6 / 196.1 s | 2.7 / 6.3 / 13.1 GB | as above; foreign load 0.19-0.26 cores; bit-identical to W-B-r0 |
| 2026-11-17 | curl, UHF reference products, host nash (nice 19, ionice -c3) | 9 files from SARAO DOI releases hhhy-4r55, ez63-vx81, wdb0-h061; 39,235,200 B | 4.2 s | – | uhf-scope.md 6.2; load1 10.0 before, 9.6 after; no lock (download only) |
| 2026-11-17 | v030-ready: `tests/test_mcp_chain.py`, an agent's chain through `rang-core mcp --allow-write` (scripted JSON-RPC over stdio; flag, calibrate, apply, image, selfcal), Windows host | public fixture scan 9 (140 rows × 4096 ch, 4 antennas) | 8.3 s (server start to the last call; 12 run_status polls; earlier runs 8.5-11.9 s) | – | heavy lock 2 slots, 4 GB; receipt research/results/v030-mcp/chain.json (`6abdccd3`); 5 of 5 repeats passed, 13-18 s per pytest run |
| 2026-11-17 | v030-ready: `python tools/check_all.py --quick` on origin/main `9b4542cb` (no diff; builds the worktree extension), Windows host | repo | 884 s (lock wait excluded) | – | PASS |
| 2026-11-17 | v030-fix: `python tools/check_all.py --quick` on `07875d43` (B-01/B-02 notices, R-02, B-11-B-16, E5-22-24), Windows host | repo | 1040 s (lock wait excluded) | – | FAIL: one new cli.rs unit test lacked `-no-update-model-required`; pytest 768 passed, gain-hash gate PASS; fixed and rerun |
| 2026-11-17 | v030-fix: `python tools/check_all.py --quick` on `b572c7be`, Windows host | repo | 1170 s (lock wait excluded) | – | PASS (293 core tests, 768 pytest, gain-hash gate PASS) |
| 2026-11-17 | v030-fix: `python tools/check_all.py --quick` on `7523aa0a` (MIT-audit notices), Windows host | repo | 883 s (lock wait excluded) | – | PASS (806 pytest, gain-hash gate PASS) |
| 2026-11-17 | floor-4 G1, **host nash**: floor-3 arm P rerun (copy to four correlations, G0, `rang-core selfcal` Sp 300 s, score); heavy lock shared 8 slots 20 GB, `RAYON_NUM_THREADS=8`, nice 19 | ESO137 pilot `cal2.ms`, 823,500 rows | selfcal 2,658 s (solve 1,629 s, images 434 s and 316 s); copy 96.9 s, G0 64.4 s, score 134.8 s; 2,959 s in all | selfcal 11.8 GB, score 3.5 GB | about 16 min in the queue behind another session's exclusive point; load1 1.26 before, 4.24 after; research/floor-4.md section 9 |
| 2026-11-17 | floor-4 `floor4_tests.py sim`, **host nash**: prep, truth 8 × 8 and pilot 4 × 4 facets, 7 arms and the pilot, 4 StefCal tests each; heavy lock shared 8 slots 24 GB, nice 19 | pilot subset, 32 channels | 731 s | 6.2 GB | load1 1.26 before, 9.52 after |
| 2026-11-17 | floor-4 `floor4_tests.py x` + summary, **host nash**: X0-X3 (two numpy applies, three StefCal solves, five floors); heavy lock shared 4 slots 16 GB, nice 19 | pilot subset, G1's store | 131 s | 5.4 GB | load1 1.02 before, 8.19 after |
| 2026-11-17 | selfcal-defaults `base` + `sets`, **host nash**: four-correlation base copy of `cal2.ms`, then S_B and S_A prep, hands and thermal; heavy lock shared 4 slots 16 GB, nice 19 | `cal2.ms` | base 92.9 s, sets 127.8 s | base 1.4 GB, sets 3.1 GB | load1 1.32 before, 11.51 after |
| 2026-11-17 | floor-4: `tools/check_all.py --quick` | worktree `84392cd` | 31 s (lock wait excluded) | – | PASS; extension unchanged, not rebuilt; native Windows host |
| 2026-11-17 | selfcal-defaults grid, **host nash**: 13 `rang-core selfcal` runs on held-out copies (128 of 256 channels flagged), GeMClean 8 threads; heavy lock shared 8 slots (20 GB; 600 s 24 GB; D 96 GB), nice 19, up to three at a time beside other sessions' jobs | ESO137 pilot, four-correlation copy, 823,500 rows | selfcal stage: L60 3,291 s, L120 3,599 s, L300 5,753 s, L600 5,957 s; M60 1,807 s, M120 2,005 s, M300 3,083 s, M600 3,119 s; N60 2,622 s, N120 2,927 s, N300 4,659 s, N600 4,519 s; D 2,041 s. One Sp solve 250-380 s at 60-120 s, 755-1,050 s at 300-600 s, D's `inf` 299 s; images 230-320 s. prepare 35-207 s, score 91-243 s | selfcal 9.7 GB, 600 s runs 11.7 GB, D 37.1 GB; score 5.0 GB | load1 1-24 during the runs; L600's first attempt refused in 417 s (13.6 GiB > `memory_limit_gb` 12, clarification 1); research/selfcal-defaults.md section 8 |
| 2026-11-17 | selfcal-defaults absorption run X, **host nash**: P2@600 with `minuvw_m: 400` (2 Sp rounds, held-out copy); heavy lock shared 2 slots 24 GB (scheduling change), `RAYON_NUM_THREADS=8`, nice 19 | ESO137 pilot, 823,500 rows | selfcal 2,963 s; prepare 35.7 s, score 96.8 s | 11.6 GB | load1 15.2 before, 17.1 after |
| 2026-11-17 | floor-4 / selfcal-defaults: `tools/check_all.py --quick` (four runs, after each commit) | worktree `4483ec6` … `9870a16` | 28-37 s each (lock wait excluded) | – | PASS; native Windows host |
| 2026-11-17 | mit-audit: `python tools/check_all.py --quick` on `e0f76f5b` (research note and results only; builds the worktree extension), Windows host | repo | 906 s (lock wait excluded; 1,217 s with it) | – | PASS |
| 2026-11-17 | F5 draft: `tools/check_all.py --quick` (`RANG_FIXTURE` outer_scans.zip) | worktree f5-draft, research notes only | 1169 s (lock wait excluded), 1876 s in all | – | PASS; native Windows host; notes edited during the run (Landman's second reply), `tests/test_w4_8_docs.py` rerun on the final text: 9 passed |
| 2026-11-17 | e2a-3b-k, host nash: `maturin develop --release` (core/py), cold target | branch `e2a-3b-k` at `9b4542c` | 375 s | – | 4 slots booked, `CARGO_BUILD_JOBS=4`, nice 19 |
| 2026-11-17 | e2a-3b-k, host nash: CASA 6.7.6.14 (apptainer) `table.query` + deep copy, 15-antenna field-0 subset / field 0 of all 61 antennas, from `e3-input/e2a.ms` bound read-only | 12,480 / 196,664 rows × 4096 ch | 39.5 / 169.4 s | – | 2 / 1 slots; FLAG import 30 / 74 s; nice 19, ionice idle |
| 2026-11-17 | e2a-3b-k, host nash: `rang-core run`, calibrate only (`e2a-rerun.yaml`, `average_time` off), real subset and 6 simulated subsets | 12,480 rows × 4096 ch | 814 s real; 724-981 s simulated | – | 4 slots booked, about 1.0-1.6 cores used (over-booked; the coordinator asked for 1 slot) |
| 2026-11-17 | e2a-3b-k, host nash: the same with `average_time` and `bandpass_model_divided` on | the same | 457 s real; 445-623 s simulated | – | as above |
| 2026-11-17 | e2a-3b-k, host nash: CASA 6.7.6.14 3b chain on the subset (setjy, K0 G0 B0, K1 G1 B1, `OMP_NUM_THREADS=4`) / without K (rang's K) / B1 only | 12,480 rows × 4096 ch | 197-233 s / 155-171 s / 47-79 s | – | 4 slots booked, about 1 core used |
| 2026-11-17 | e2a-3b-k, host nash: CASA 3b chain on E2-A field 0, on rang's K / with its own K | 196,664 rows × 4096 ch | 2,255 s / 3,133 s | – | 4 slots booked, about 1 core used |
| 2026-11-17 | e2a-3b-k, host nash: `k_score.py` composites, subset / field 0 | every 8th time | 22-50 s / about 600 s | – | 1 slot, `RAYON_NUM_THREADS=1` |
| 2026-11-17 | e2a-3b-k, Windows host: `k_synth_probe*.py` (the 4-antenna test synthetic, SciPy reference) | test fixture | 1-10 s | – | 1 slot |
| 2026-11-17 | multinode-executor F gate (`tools/oracles/multinode/run.py arm`), flag / calibrate / apply, Windows host: O (main `9b4542c`, `RAYON_NUM_THREADS=4`) / Sp2 (spool, 2 workers x 1 thread) / Sp4T (4 x 1, `chunk_rows: 7`) / Kill (2 x 1, `chunk_rows: 7`, one worker killed per stage) | public fixture scan 9 (140 rows x 4096 ch) | O 2.6 / 1.9 / 1.9 s; Sp2 3.7 / 3.7 / 2.6 s; Sp4T 3.3 / 4.9 / 4.8 s; Kill 63.7 / 67.1 / 5.2 s | – | shared 4 slots under the heavy lock; Kill pays the 60 s lease once per stage that lost a task; all bit-identical to O (research/multinode-executor.md section 5) |
| 2026-11-17 | the same F gate, host nash | the same | O 5.5 / 2.1 / 1.7 s; Sp2 5.2 / 4.9 / 3.1 s; Sp4T 6.0 / 6.7 / 3.4 s; Kill 64.3 / 69.7 / 67.5 s | ≤ 0.17 GB (largest process) | shared 4 slots, nice 19; foreign load 9-26 cores (other jobs); all bit-identical to O |
| 2026-11-17 | multinode-executor W points, host nash (`tools/oracles/multinode/nash_points.sh`), flag / calibrate / apply: O (main `9b4542c`, defaults, `RAYON_NUM_THREADS=4`) | W3's `w3.ms` (fresh copy), 40,320 rows x 4096 ch | 512.4 / 739.5 / 176.5 s | 2.7 / 3.3 / 6.9 GB | shared 4 slots 24 GB, nice 19; foreign load 8-12 cores; the identity reference |
| 2026-11-17 | the same, I (inline, 2 threads, `memory_limit_gb: 2`) | the same | 908.9 / 1461.0 / 182.5 s | 0.7 / 0.7 / 1.1 GB | shared 3 slots; foreign 8.5 / 11.4 / 27.8 cores; bit-identical to O |
| 2026-11-17 | the same, S1 (spool, 1 worker x 2 threads, 2 GB) | the same | 940.7 / 1488.9 / 156.4 s | 0.7 / 0.7 / 1.4 GB (largest process) | shared 3 slots; foreign 16-24 cores; 17 / 132 / 54 tasks; bit-identical |
| 2026-11-17 | the same, S2 (2 workers) | the same | 523.3 / 726.2 / 109.2 s | 0.7 / 0.7 / 1.4 GB | shared 5 slots; foreign 7-12 cores; bit-identical; S(2) total 1.90 |
| 2026-11-17 | the same, S4 (4 workers) | the same | 296.4 / 430.1 / 120.8 s | 0.7 / 0.7 / 1.4 GB | shared 9 slots; foreign 12-17 cores; bit-identical; S(4) total 3.05 |
| 2026-11-17 | the same, S8 (8 workers) | the same | 192.3 / 254.6 / 107.2 s | 0.7 / 0.7 / 1.4 GB | shared 17 slots; foreign 4.5-7.2 cores; bit-identical; S(8) total 4.67 (flag 4.89, calibrate 5.85, apply 1.46) |
| 2026-11-17 | mit-own, Windows host: `tools/check_all.py --quick` (first run FAIL on ruff format only, fixed; second PASS; 1576 passed, 63 skipped) | 286 files changed (SPDX lines) | 1005 s / 204 s, lock wait excluded (1,468 s wall with the wait) | – | shared, 4 slots; waited behind gemclean-memory3's exclusive timing runs |
| 2026-11-17 | mit-own, Windows host: `spdx.py` (classify and stamp every tracked SPDX line) | 334 files | about 1 s | – | 1 slot |
| 2026-11-17 | mit-own follow-up, Windows host: `tools/check_all.py --quick` after stamping the 170 unheadered shipped files (PASS; 1643 passed, 67 skipped) | 180 files changed | 348 s, lock wait excluded (351 s wall) | – | shared, 4 slots |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py gates` (R0, G0), unpinned main `41bc3efb`, set aside | pilot `cal2.ms` subset, 32 ch | 92.4 s | 2.85 GiB (max RSS) | pass, superseded by the pinned rerun (clarification 2); 4 slots |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py skies`, unpinned, stopped | the same | 89.2 s (killed, signal 15) | 2.01 GiB (max RSS) | stopped for the pin; no output used |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py gates` (R0, G0) | the same | 72.4 s | 2.86 GiB (max RSS) | pinned build (worktree `6de8ecb`, extension `ce12e7d2`), nice 19, ionice idle; 4 slots; load1 26.5 before |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py skies` | set B facets | 248.4 s | 3.40 GiB (max RSS) | 4 slots; briefly about 5.6 cores before the thread cap (clarification 2); load1 44 after |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py pilot` (S1, Family I tests, HB) | S1 against m1 | 383.8 s | 11.23 GiB (max RSS) | 4 threads, 4 slots |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm H2` (a₁, a₂, a_max) | simulated arm on the subset | 704.8 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm C` (a₁, a₂, a_max) | simulated arm on the subset | 212.3 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm H1bA` (a₁, a₂, a_max) | simulated arm on the subset | 639.5 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm H8a` (a₁, a₂, a_max) | simulated arm on the subset | 671.8 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm H3c` (a₁, a₂, a_max) | simulated arm on the subset | 678.5 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm H1a` (a₁, a₂, a_max) | simulated arm on the subset | 666.0 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm K3` (a₁, a₂, a_max) | simulated arm on the subset | 389.3 s | 7.94 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm K1` (a₁, a₂, a_max) | simulated arm on the subset | 427.2 s | 9.12 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm XS2` (a₁, a₂, a_max) | simulated arm on the subset | 426.8 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm XS4` (a₁, a₂, a_max) | simulated arm on the subset | 423.2 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py arm XG4` (a₁, a₂, a_max) | simulated arm on the subset | 455.4 s | 10.30 GiB (max RSS) | 4 threads, 4 slots, six at once; load1 13-31 |
| 2026-11-17 | floor-5, host nash: G1 `floor3_score` copy (four-correlation pilot.ms) | `cal2.ms` | 111.5 s | 1.34 GiB (max RSS) | 8 slots |
| 2026-11-17 | floor-5, host nash: G1 `floor3_score` g0 | the copy | 69.1 s | 3.19 GiB (max RSS) | 8 slots |
| 2026-11-17 | floor-5, host nash: G1 `python -m rang.core_cli selfcal` `p1.yaml` (Sp, round-1 + final GeMClean) | pilot.ms, 823,500 rows × 256 ch | 2,775.8 s | 11.29 GiB (max RSS) | `RAYON_NUM_THREADS=8`, 8 slots; solve 1,695 s, images 455 + 327 s; bit-equal to floor-4's G1 |
| 2026-11-17 | floor-5, host nash: G1 `floor3_score` score | the same | 138.9 s | 3.37 GiB (max RSS) | 8 slots |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm R3 | G1's pilot.ms, 4096² at 3″ | 326.5 s | 11.28 GiB (max RSS) | 8 slots, two at once; 26,357 components, 3 major cycles |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm Dm1 | G1's pilot.ms, 4096² at 3″ | 387.8 s | 11.35 GiB (max RSS) | 8 slots, two at once; 48,849 components, 4 cycles |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm Dm03 | G1's pilot.ms, 4096² at 3″ | 468.5 s | 11.35 GiB (max RSS) | 8 slots, two at once; 110,140 components, 5 cycles |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm Dms03 | G1's pilot.ms, 4096² at 3″ | 2,235.7 s | 14.22 GiB (max RSS) | 8 slots, two at once; `-multiscale`, 105,646 components; minor loop 1,688 s |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm Du1 | G1's pilot.ms, 4096² at 3″ | 386.1 s | 11.29 GiB (max RSS) | 8 slots, two at once; 58,496 components |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm S | G1's pilot.ms, 4096² at 3″ | 1,029.8 s | 22.04 GiB (max RSS) | 8 slots, two at once; `-channels-out 8 -join-channels -fit-spectral-pol 2`, 26,982 components |
| 2026-11-17 | floor-5, host nash: Family II GeMClean (`python -m rang.gemclean`, -j 8) arm C0 | G1's pilot.ms, 4096² at 3″ | 501.2 s | 11.36 GiB (max RSS) | 8 slots, two at once; on DATA, 203,096 components |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py score` (7 Family II models on the subset) | S1 / S0, 32 ch | 500.3 s | 3.23 GiB (max RSS) | 2 threads, 2 slots; about 57 s per arm |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py twobytwo` | S1 against m1 and Dm03 | 216.4 s | 3.81 GiB (max RSS) | capped at 2 threads (Rayon, OpenMP, OpenBLAS), 2 slots; CPU time not logged; host load1 6.2 before, 25.9 after (other jobs) |
| 2026-11-17 | floor-5, host nash: `floor5_tests.py summary` | JSON only | 1.5 s | 0.37 GiB (max RSS) | 2 slots |
| 2026-11-17 | floor-5: `tools/check_all.py --quick`, Windows host | worktree, branch `floor-5` (write-up, archive) | 1035 s (lock wait excluded) | – | PASS; docs and archive diff; gain-hash gate PASS |
| 2026-11-17 | floor-5: `tools/check_all.py --quick`, Windows host, rerun after the post hoc fixes | the same | 41 s (lock wait excluded) | – | PASS; warm targets
| 2026-11-17 | calchain-floor, host nash: `maturin develop --release` (core/py), cold target | branch `calchain-floor` at `0229db1` | 337 s | – | 4 slots booked, `CARGO_BUILD_JOBS=4`, nice 19 |
| 2026-11-17 | calchain-floor, host nash: `cf_sim.py` (S0f′ / S0c from `src.ms`, k_sim's `make`) | 41,978 rows × 4096 ch | 33 s each | – | 1 slot |
| 2026-11-17 | calchain-floor, host nash: `rang-core run`, calibrate only (e2a-3b-k arm `u`), noise-free S0f′ / S0c, linear and nearest pre-apply | 12,480 rows × 4096 ch | 715-840 s | – | 2 slots booked each, five in parallel |
| 2026-11-17 | calchain-floor, host nash: the same, every term strict (1000 iterations, 1e-12, fraction 1.0), S0f′ | the same | 3,056 s | – | 2 slots |
| 2026-11-17 | calchain-floor, host nash: `cf_score.py` (arm scores, T0 on every field-0 row, T1, R) and the K1 probes | every 8th time; T0 all 12,480 rows | 30-80 s each; K1 probes 10-240 s | – | 1-2 slots, nice 19 |
| 2026-11-17 | calchain-floor, host nash: the same strict, S0c | 12,480 rows × 4096 ch | 3,625 s | – | 2 slots |
| 2026-11-17 | calchain-floor, host nash: `rang-core run` calibrate, S0c with `calibrate.k_zero_start` on / S0f′ on / S0f′ off (this branch) / S0c with ID 50's interval 7 flagged | 12,480 rows × 4096 ch | 922 s / 868 s / 770 s / 804 s | – | 2 slots each; the key's second K run adds about 10 % against CL's 840 s |
| 2026-11-17 | calchain-floor, Windows host: `check_all.py --quick` | branch | 961 s | – | 4 slots (the check's own booking) |
| 2026-11-17 | selfcal-memory (issue #34), **host nash**: `rang-core selfcal`, the default Sp then Sa `inf` at the default 8 GiB (streamed solves); heavy lock shared 8 slots 16 GB, `RAYON_NUM_THREADS=8`, nice 19 | E2 pilot copy, 823,500 rows x 256 ch, 128 held out | 2,207 s (solves 343 s, 575 s) | 9,748,364 KiB (GeMClean); rang-core 6,722 MiB | load1 4.8 before, 25.7 after; research/selfcal-memory.md section 5 |
| 2026-11-17 | selfcal-memory, **host nash**: `examples/selfcal_memory.py solve`, Sp / Sa `inf` streamed (limit 8) and one-call (limit 96); Sp 600 s (limit 16) and 300 s (limit 12) present path; 2 slots each, `RAYON_NUM_THREADS=2`, nice 19, up to six at once | the same pilot after the run (MODEL_DATA of round 2) | Sp 359 / 330 s, Sa 576 / 410 s; 600 s 946 s, 300 s 932 s | 3,798,392 / 37,066,116 KiB; 3,799,516 / 37,067,180 KiB; 6,282,172 KiB; 3,210,836 KiB | streamed read pass 134 s, cell file 7.0 GB; load1 about 20 |
| 2026-11-17 | selfcal-memory, **host nash**: `selfcal_grid.py base` and `prepare D`; extension build (`maturin develop --release`, 8 slots) | floor-5's copy of `cal2.ms` | base 93 s, prepare 38 s; build 322 s | 1.4 GB; 1.7 GB | – |
| 2026-11-17 | gemclean-memory3: gemclean `7be8c95` (main + tracer), A5's argv `-memory-report -reorder` (`field.sh 2`) | phase 2's `f2.ms`, J1833−2103 | 380.3 s | 7.16 GiB tree RSS | shared, 4 slots; byte-identical to phase 2 |
| 2026-11-17 | gemclean-memory3: gemclean `f20c06a` (arms A+B), the same | the same | 380.2 s | 5.73 GiB | shared, 4 slots; byte-identical |
| 2026-11-17 | gemclean-memory3: gemclean `f20c06a`, A5's argv `-memory-report`, without / with `-reorder`, two exclusive pairs per field | phase 2's `f0.ms`, `f1.ms`, `f2.ms` | J1331+3030 677.5, 682.0 / 712.0, 737.5 s; J1939−6342 767.5, 784.3 / 817.5, 812.0 s; J1833−2103 294.3, 354.9 / 316.5, 318.9 s | 16.53 / 7.73, 16.85 / 7.72, 7.72 / 5.73 GiB | exclusive (`heavy_lock.py run`), idle host; all byte-identical |
| 2026-11-17 | gemclean-memory3: `sweep.py` (21 cases × 3 binaries, G8 tiny MS) | G8's tiny MS | about 1 min | – | shared, 2 slots; run three times (A+B, regression MS 6 cases, default) |
| 2026-11-17 | gemclean-memory3: the wheel (`python -m rang.gemclean`, extension `bc62504`), A5's argv, `-reorder` by default | phase 2's `f2.ms`, J1833−2103 | 454.4 s | 5.78 GiB | shared, 4 slots; byte-identical |
| 2026-11-17 | gemclean-memory3: `tools/check_all.py --quick` | worktree at `032f36e9` (A+B, default) | 890 s | – | PASS; takes the lock itself |
| 2026-11-17 | gemclean-memory3: `-beam-band` identity pair, `7be8c95` (`-reorder`) / `bc62504` (default), A5's argv | phase 2's `f2.ms`, J1833−2103 | 386 / 565.5 s | – / 5.26 GiB | shared, 4 slots; byte-identical; CPU 1,235 / 1,338 s |
| 2026-11-17 | gemclean-ms-mask: `cargo +1.93 build --profile gemclean --bin gemclean`, Windows host glacier | worktree `gemclean-ms-mask` | 201 s (incl. lock wait) | – | 8 shared slots |
| 2026-11-17 | gemclean-ms-mask: `cargo +1.93 test --lib gemclean::multiscale::tests` (first run, then the new test alone) | worktree | 49 s; the new test 7.3 s | – | 4 shared slots; first run failed the new test's two-scale assertion (sky changed, then passed) |
| 2026-11-17 | gemclean-ms-mask RM: GeMClean `-multiscale -fits-mask`, H4, 40 µJy, `-mgain 0.95` | 2048², 8 channels | 337.7 s | 3.57 GiB (peak heap) | 8 shared slots, busy host; 1,345,339 components, diverged |
| 2026-11-17 | gemclean-ms-mask RM: WSClean 3.7 (WSL docker) | the same | 180.8 s | 1.41 GiB (max RSS) | 8 threads; diverged in major 2 |
| 2026-11-17 | gemclean-ms-mask RH: GeMClean Högbom with the mask, H4 | the same | 16.3 s | 1.87 GiB | 8 shared slots |
| 2026-11-17 | gemclean-ms-mask RH: WSClean 3.7 | the same | 92.8 s | 0.76 GiB | 8 threads |
| 2026-11-17 | gemclean-ms-mask PM: GeMClean `-multiscale -fits-mask`, the pilot `cal2.ms`, 0.3 mJy | 4096², 256 channels | 3,291.5 s | 12.42 GiB | 8 shared slots; 426,578 components |
| 2026-11-17 | gemclean-ms-mask PM: WSClean 3.7 | the same | 2,346 s | 5.14 GiB | 8 threads; diverged in major 3 |
| 2026-11-17 | gemclean-ms-mask RM1 (`-nmiter 1`): GeMClean; WSClean 3.7 | H4, 2048² | 15.4 s; 89.6 s | 3.43 GiB; 1.41 GiB | 8 slots each |
| 2026-11-17 | gemclean-ms-mask PM1 (`-nmiter 1`): GeMClean; WSClean 3.7 | pilot, 4096² | 145.3 s; 459.2 s | 12.16 GiB; 4.82 GiB | 8 slots each |
| 2026-11-17 | gemclean-ms-mask: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `gemclean-ms-mask` | 818 s (lock wait excluded) | – | PASS; `docs/gen_cli.py --check` PASS |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py meta` | MAIN_4 metadata | 1.8 s | 0.08 GiB (max RSS) | 1 slot; nice 19, ionice idle (every floor-6 row) |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py fetch` (GKB-net group 4, 520.8 MB) | public store | 24.5 s | 0.08 GiB (max RSS) | 1 slot |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py state` (pilot) | floor-5's `cal2.ms`, 32 ch | 983.7 s | 4.22 GiB (max RSS) | 4 slots, beside the build |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py build` (convert 772 s, verify 180 s, gainload 17 s, gaincheck 91 s, calibrate 602 s, average 315 s) | MAIN_4, 850,950 rows, channels 640:1152 | 1976.8 s | 5.01 GiB (max RSS) | single thread, 1 slot |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py score` fR3, fDm03, fS (gate GP) | pilot S1, 32 ch | 369.5 s | 3.26 GiB (max RSS) | 2 slots |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py copy` | held-out `cal2.ms`, 823,500 rows | 90.7 s | 1.35 GiB (max RSS) | 1 slot |
| 2026-11-17 | floor-6, host nash: `rang-core selfcal` p1.yaml (round 1, Sp 300 s, final 3 mJy) | held-out `pilot.ms` | 2848.1 s | 11.38 GiB (max RSS) | 8 slots, `RAYON_NUM_THREADS=8`; Sp solve 1787 s; beside the pilot arms |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py state` (held-out) | held-out `cal2.ms`, 32 ch | 270.0 s | 4.22 GiB (max RSS) | 4 slots |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py score` pRm3, pSm3, pSDm03 | pilot S1, 32 ch | 368.4 s | 3.26 GiB (max RSS) | 2 slots |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py score` R3, Dm03, C0, S | held-out S1 / S0, 32 ch | 306.8 s | 3.27 GiB (max RSS) | 2 slots |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py score` Dm1, Rm3, Sm3, SDm03 | held-out S1, 32 ch | 393.0 s | 3.27 GiB (max RSS) | 2 slots |
| 2026-11-17 | floor-6, host nash: `floor6_tests.py summary` | JSON only | 2.3 s | 0.58 GiB (max RSS) | 1 slot |
| 2026-11-17 | floor-6, host nash: GeMClean arm pRm3 (Högbom, mask, 3 mJy) | pilot `pilot.ms`, 4096², 256 ch | 581.2 s | 11.34 GiB (max RSS) | `-j 8`, 8 slots; beside build and state |
| 2026-11-17 | floor-6, host nash: GeMClean arm pSm3 (8 ch, 2 terms, mask, 3 mJy) | the same | 1096.0 s | 22.10 GiB (max RSS) | `-j 8`, 8 slots; beside build, copy and selfcal |
| 2026-11-17 | floor-6, host nash: GeMClean arm pSDm03 (8 ch, 2 terms, mask, 0.3 mJy) | the same | 2040.5 s | 22.10 GiB (max RSS) | `-j 8`, 8 slots; beside selfcal |
| 2026-11-17 | floor-6, host nash: GeMClean arm R3 (Högbom, 3 mJy, niter 1e6) | held-out `pilot.ms`, 4096², 256 ch | 347.0 s | 11.38 GiB (max RSS) | `-j 8`, 8 slots; beside the pilot score |
| 2026-11-17 | floor-6, host nash: GeMClean arm Dm03 (Högbom, mask, 0.3 mJy) | the same | 523.2 s | 11.45 GiB (max RSS) | `-j 8`, 8 slots, alone in the driver |
| 2026-11-17 | floor-6, host nash: GeMClean arm C0 (Dm03 on DATA) | the same | 445.7 s | 11.45 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: GeMClean arm S (8 ch, 2 terms, 3 mJy) | the same | 1033.3 s | 22.07 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: GeMClean arm Dm1 (Högbom, mask, 1 mJy) | the same | 342.0 s | 11.44 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: GeMClean arm Rm3 (Högbom, mask, 3 mJy) | the same | 336.3 s | 11.44 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: GeMClean arm Sm3 (8 ch, 2 terms, mask, 3 mJy) | the same | 1008.6 s | 22.13 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: GeMClean arm SDm03 (8 ch, 2 terms, mask, 0.3 mJy) | the same | 1714.1 s | 22.14 GiB (max RSS) | `-j 8`, 8 slots |
| 2026-11-17 | floor-6, host nash: `drive.sh`, whole run | all of the above | 11679 s (16:17:00-19:31:39) | – | rc 0; pilot and held-out tracks in parallel, finished before 21:00 |
| 2026-11-17 | floor-6: `tools/check_all.py --quick`, Windows host | worktree, branch `floor-6` (write-up, archive) | 839 s (lock wait excluded) | – | PASS; docs, archive and `.gitattributes` diff; gain-hash gate PASS |
| 2026-11-17 | gpu-grid: `cargo clippy --features gpu --all-targets` after the merge, host glacier | core, -j 4 shared | 36 s | – | compiles; 36 `chunks_exact` lints of the local clippy 1.99, none from the merge |
| 2026-11-17 | gpu-grid: `tools/check_all.py --quick`, host glacier | worktree `20c965d` (merged main) | 742 s (lock wait excluded) | – | PASS: 540 pytest |
| 2026-11-17 | gpu-grid timing attempt 3, exclusive, host glacier | S1 H2 H3 plan | 3.7 min, aborted | – | Ollama loaded 10 GB at 20:10; GPU arms void; `timing-20261117/` |
| 2026-11-17 | gpu-grid timing: GeMClean CPU, coarse / fine, `-j 16` exclusive, host glacier | S1, H2 (2048²), H3 (4096²) | 10.85, 14.92, 34.79 s / 14.63, 18.67, 50.80 s | 2.18, 2.02, 4.81 / 2.96, 2.95, 5.41 GB | medians of 2 clean repeats; `timing-20261117b/` |
| 2026-11-17 | gpu-grid timing: GeMClean `-gpu` (4096 MiB), coarse / fine, `-j 16` exclusive, host glacier | the same | 11.84, 16.22, 34.94 s / 19.13, 28.37, 59.91 s | 2.18, 1.94, 3.94 / 2.64, 2.64, 4.59 GB | RTX 4070 Ti, 758-2360 MiB on the card; H3 fine r2 111.15 s unclean (Ollama load) |
| 2026-11-17 | gpu-grid timing: WSClean 3.7 `minres` `-mgain` 0.8 / 0.9, `-j 16`, WSL Docker, host glacier | the same | 17.65, 15.76, 40.42 s / 12.69, 16.14, 40.55 s | 0.58, 0.58, 1.13 GB | clean repeat 1; repeat 2 unclean (GPU drift) 3-17 % slower |
| 2026-11-17 | gpu-grid timing session (warm-up, 2 repeats, stopped at a void GPU arm), host glacier | 25 GeMClean + 12 WSClean runs | 19.3 min exclusive | – | 20:32:20-20:51:35 |
| 2026-11-17 | gpu-grid: `tools/check_all.py --quick` (final), host glacier | worktree `d98a41a` | 96 s (lock wait excluded; build cached) | – | PASS |
| 2026-11-17 | xf-gap: `maturin develop --release` (fresh worktree), host nash | repo | 350 s | – | heavy lock 4 slots, `CARGO_BUILD_JOBS=4` |
| 2026-11-17 | xf-gap: `simtruth_ms generate poldx --noiseless`, sets dev / held / held4 / dev90, host nash | 16 ant, 256 ch | 12 / 15 / 7 / 15 s | – | 2 workers |
| 2026-11-17 | xf-gap: `rang-core run` calibrate + apply (noavg / avg), host nash | held (720 s xcal scans); dev | 93 / 88 s; 14 / 15 s | – | 2 slots, 2 threads; includes the MS copy |
| 2026-11-17 | xf-gap: CASA 6.7.6.14 chain (apptainer), host nash | held / dev / held4 / dev90 | 79 / 19 / 21 / 67 s | – | `OMP_NUM_THREADS=2`; includes the MS copy |
| 2026-11-17 | xf-gap: harness ladder L0-L3 (rang solvers on CASA tables), host nash | held noavg / avg; dev | 164 / 155 s; 11 s | – | four chains each |
| 2026-11-17 | xf-gap: mirror M1-M3 + T0 (CASA on rang's tables), host nash | held; dev | 133 s; 48 s | – | four CASA runs each |
| 2026-11-17 | xf-gap: CASA `casawt` (applycal, split, setjy, polcal Xf), host nash | held; dev | 31 s; 13 s | – | per arm |
| 2026-11-17 | xf-gap: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `xf-gap` at `b534e20` + index entry | 737 s (lock wait excluded) | – | PASS (369 passed, 41 skipped); gain-hash gate PASS; later commits: docs, receipts and two tests (run separately, pass) |
| 2026-11-17 | stop28-default: `gemclean_bench_simulate.py` S1-S3, H1-H16 (host nash) | 1,814,400 rows × 8 | 22.8 min for all (20:13-20:36), lock wait included | – | 2 slots, 6 GB booked each; nice 19, ionice idle |
| 2026-11-17 | stop28-default: regeneration hash check of the seen skies (host nash) | 11 MS | 26 min | – | S1, H3, H4 equal; eight copied from glacier |
| 2026-11-17 | stop28-default: GeMClean default and ε 0.02, H9-H16 (binary `7621d575`, accuracy 1e-4, host nash) | 2048², `-j 4` | 37-91 s each (lock wait included), 17 min in all | – | 4 slots, 6 GB booked |
| 2026-11-17 | stop28-default: GeMClean default, ε 0.02 (and ε 0 on S1-S3), S1-S3, H1-H8 (host nash) | 2048² (H3 4096²), `-j 4` | 31.7 min in all | – | 4 slots, 6/12 GB |
| 2026-11-17 | stop28-default: WSClean 3.7 (`/usr/bin/wsclean`) fast / plain, H9-H16 (host nash) | 2048², `-j 8` | fast 70-130 s, plain 386-3,210 s (lock wait included) | – | fast 8 slots, plain 3; the native image first exited at once (no AVX-512) |
| 2026-11-17 | stop28-default: GeMClean pilot default / ε 0.02: A 3 mJy, B 3 mJy, A 1 mJy (host nash) | 4096 × 3″, `-j 4` | `seconds.total` 310 / 224, 240 / 195, 784 / 628 s; 56.8 min stage | – | 4 slots, 20 GB |
| 2026-11-18 | stop28-default: scoring (`gemclean_bench_compare.py score`, `gemclean_heldout_real.py`) all cases (host nash) | 19 skies, 3 pilot runs | 3 h 36 min, almost all lock wait (11,879 s queued before H15); S1-S3 rescored in 1 min | – | 2-4 slots |
| 2026-11-18 | stop28-default: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `stop28-default` | 743 s (lock wait excluded) | – | PASS; `docs/gen_cli.py --check` PASS |
| 2026-11-18 | calwt-terms: `calwt_terms.py` rang chain arm (`rang-core run`, calibrate, 12 terms), Windows host glacier | poldx 16 ant × 256 ch, noisy and noiseless | 6.0-6.3 s per arm (19.6 s on `held`, 90 × 8 s xcal scans); keys on or off the same | – | heavy lock 4 slots, 12 GB; not a timing |
| 2026-11-18 | calwt-terms: CASA 6.7.6.14 chain (16 tasks, WSL docker), glacier | as above | 37-38 s per set (106 s on `held`) | – | 4 slots |
| 2026-11-18 | calwt-terms: generation, shared-upstream harness, scoring per set, glacier | as above | gen 3-6 s, shared 8-22 s, score 3-11 s; all 9 sets incl. CASA about 12 min | – | 4 slots |
| 2026-11-18 | calwt-terms: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `calwt-terms` | 715 s (lock wait excluded) | – | PASS (685 passed, 57 skipped; Rust core 301 passed) |
| 2026-11-18 | digest merge: `tools/check_all.py` (full), Windows host glacier | main `31750e14` (digest 2026-11-18 merged) | 1352 s (lock wait excluded) | – | PASS; pytest 1610 passed, 117 skipped; gain-hash gate PASS |
| 2026-11-18 | katdal-0-24: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `katdal-0-24` (pin and mvftoms edits) | 959 s (lock wait excluded; fresh venv and build) | – | PASS |
| 2026-11-18 | katdal-0-24: `pytest tests/test_mk1_meerkat.py`, katdal 0.24 | native Windows, Python 3.14 / WSL Ubuntu, Python 3.14.4 + python-casacore 3.8.1 | 4.4 s / 3.8 s (WSL venv install 5 s) | – | 8 passed, 1 skipped / 9 passed |
| 2026-11-18 | wsclean38-rebaseline: `docker build --build-arg WSCLEAN_TAG=v3.8` (`tools/oracles/wsclean-native`), glacier WSL | WSClean 3.8 `386ba535`, FetchContent deps | 105 s (first build, binary-only install, does not start) / 119 s (`cmake --install`) | – | heavy lock 8 slots |
| 2026-11-18 | wsclean38-rebaseline: `podman build` 3.7 and 3.8, host nash | same Dockerfile, rootless podman | 311 s / 181 s (lock wait excluded) | – | 4 slots, nice 19, ionice -c3 |
| 2026-11-18 | wsclean38-rebaseline: `cargo +1.93 build --profile gemclean --bin gemclean`, glacier WSL | `6c615524` | 152 s | – | 8 slots |
| 2026-11-18 | wsclean38-rebaseline arm P: S1 `-niter 0 -make-psf`, WSClean 3.7 and 3.8, minres and nominres, `-j 16`, glacier | S1 | 2 min for the four jobs | – | 8 slots, shared, daytime |
| 2026-11-18 | wsclean38-rebaseline arm M: WSClean 3.8 RH (nash) and RM1, RM, PM1, PM (glacier) | H4, the pilot | RH 103 s (nash); RM1 62 s, RM 83 s, PM1 346 s, PM 847 s (glacier) | – | 8 slots, shared, daytime; not a timing (3.7 on glacier: RM 181 s, PM 2,346 s) |
| 2026-11-18 | wsclean38-rebaseline arm D: `ws-multiscale`, native 3.7 and 3.8, host nash | DF5-O field, `-j 4` | 2,232 s / 1,875 s | – | 4 slots, nice 19, shared; not a timing |
| 2026-11-18 | wsclean38-rebaseline: `t_speed.sh` smoke (`SMOKE=1`), glacier | S1 `-j 16`, one repeat | 4.3 min | – | 8 slots, daytime; not scored |
| 2026-11-18 | release-030: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `release-030` (version 0.3.0, CHANGELOG, docs) | 1015 s (lock wait excluded; fresh venv and build) | – | PASS (pytest 383 passed, 33 skipped; Rust core 301 passed; gain-hash gate PASS; `test_w4_5_release.py` 16 passed at 0.3.0) |
| 2026-11-18 | stop28-confirm (amendment 4): S1-S3 WSClean nominres dirty + PSF, prepare `--wsclean-dirty`, GeMClean D / ε 0.02 / ε 0, scores (`stop28_default.py c-seen`, host nash) | 2048², `-j 8` WSClean, `-j 4` GeMClean | 10.9 min stage; dirty 48-52 s, prepare 22-23 s, GeMClean 35-48 s, scores 13 s (lock wait included) | – | 8 / 4 / 4 / 2 slots |
| 2026-11-18 | stop28-confirm: `gemclean_bench_simulate.py` H17-H24 (host nash) | 1,814,400 rows × 8 | 54-472 s each, 22.6 min stage (lock wait included) | – | 2 slots, 6 GB each |
| 2026-11-18 | stop28-confirm: prepare and GeMClean default / ε 0.02, H17-H24 (binary `7621d575`, 1e-4, host nash) | 2048², `-j 4` | prepare 21-22 s; GeMClean 36-101 s per job; 17.5 min stage | – | 4 slots, 12 / 6 GB |
| 2026-11-18 | stop28-confirm: WSClean 3.7 (`/usr/bin/wsclean`) fast / plain, H17-H24 (host nash) | 2048², `-j 8` | fast 64-272 s, plain 386-4,146 s (H17 plain 4,146 s); 2 h 50.9 min stage (lock wait included) | – | fast 8 slots, plain 3 |
| 2026-11-18 | stop28-confirm: scores H17-H24 (GeMClean and WSClean) and the table (host nash) | 16 score jobs | 13.5-17.3 s per job, 4.0 min stage; table 5 s | – | 2 slots, 12 GB |
| 2026-11-18 | stop28-default: `tools/check_all.py --slots 4 --mem 12` (full, `RANG_FIXTURE` outer scans), Windows host glacier | worktree, branch `stop28-default` at `13929063` | 1,547 s (lock wait excluded), 09:41-10:07 | – | PASS; pytest 1,677 passed, 68 skipped |
| 2026-11-18 | sdm03-default: fetch of ESO137 `ms1_target.zarr` MAIN_1 and MAIN_6, channel tiles 5-8 and row columns (host nash) | 18.10 + 18.12 GB | 58 s, 55 s | 0.1 GB | 2 slots each; 8 parallel requests |
| 2026-11-18 | sdm03-default: build (convert, verify, gainload, gaincheck, calibrate, average) MAIN_1, MAIN_6 (host nash) | 850k rows × 512 | 931 s, 932 s | 5.0 GiB | 1 slot each, side by side |
| 2026-11-18 | sdm03-default: `rang-core selfcal` p1.yaml (one Sp round) MAIN_1, MAIN_6 (host nash) | 4096² × 3″ | 1,763 s, 1,739 s | 11.4 GiB | 8 slots each |
| 2026-11-18 | sdm03-default: floor-6 `state` MAIN_1, MAIN_6 (host nash) | subset 32 ch | 289 s, 294 s | 4.2 GiB | 4 slots |
| 2026-11-18 | sdm03-default: GeMClean A0 (shipped default) on scans 4, 14 and the pilot (host nash, shared, paired with SDa) | 4096², 256 ch, `-j 8` | 494, 529, 531 s | 9.2 GiB | 1e-4, auto-threshold 3, no mask |
| 2026-11-18 | sdm03-default: GeMClean SDa (8 joined channels, 2 terms, auto-mask 6, auto-threshold 0.5, mgain 0.9) on scans 4, 14 and the pilot (host nash, shared) | 4096², 256 ch, `-j 8` | 5,961, 4,744, 5,512 s | 18.1 GiB | 9-12 × A0 |
| 2026-11-18 | sdm03-default: GeMClean Sa, SDm03, Sm on scans 4 / 14 (host nash, shared, in pairs) | 4096², `-j 8` | Sa 1,601 / 1,992 s; SDm03 2,387 / 1,700 s; Sm 2,817 / 2,343 s | 18.1 GiB | |
| 2026-11-18 | sdm03-default: WSClean 3.7 (`/usr/bin/wsclean`) at SDa / Sa settings on scans 4 / 14 (host nash, shared) | 4096², 256 ch, `-j 8` | SDa 1,188 / 1,227 s; Sa 911 / 1,004 s | 2.2 GiB | |
| 2026-11-18 | sdm03-default: `g3_spectral_simulate.py` X1-X4 and D1, prep, four or five arms each, score (host nash) | 907k rows × 16 ch, 2048² | sim 33-41 s; prep 35-67 s; A0 29-35 s; SDa/Sa 101-139 s (4.5 GiB); WSClean 88-111 s (0.6 GiB); score 124-143 s | 1.8 GiB (score) | |
| 2026-11-18 | sdm03-default: floor-6 `score` of six arms per reserve scan; post hoc cross-scan scoring (host nash) | subset 32 ch | 427 s, 474 s; cross 915 s | 3.3 GiB | 4 slots |
| 2026-11-18 | sdm03-default: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `sdm03-default` | 734 s (lock wait excluded) | – | PASS |
| 2026-11-17 | e2n, host nash: `rang-core run e2n.yaml e2n.ms` (Linux wheel `9b096274…0107`, 16 slots, 96 GB, `RAYON_NUM_THREADS=16`, nice 19) | e2n.ms, 2,229,489 rows × 1,024 × 4 | 69,527 s (flag 1,984, calibrate 4,819, apply 1,319, image 11,985, selfcal 49,304) | 36.4 GB | rc 0; shared host, load mean 37 %, max 99 %; queued 1.4 h before start; indicative, not a timing claim |
| 2026-11-18 | e2n, host nash: post chain (`e2n_nash_chain.sh`, 39 steps in one outer hold, 16 slots, 96 GB) | e2n.ms in place | 42,376 s (02:30-14:16 SAST; outer hold queued 3.3 h) | – | every step rc 0; largest steps: WSClean 3c clean 13,662 s, WSClean target oracle 10,961 s, QuartiCal averaging 4,831 s, Tricolour 1,518 s, CASA 3b sequence 1,292 s, CASA applycal 1,241 s, dask-ms 1,472 s; per-step times in `results/e2n/score/chain-steps.log` |
| 2026-11-18 | e2n-score, host nash: `e2n_native_size.py` | rang's and CASA's K, KCROSS, Xf tables | about 2 s | – | reported-only readings |
| 2026-11-18 | e2n-score, host nash: `tools/check_all.py --quick` under `heavy_lock.py run --slots 4 --mem 12`, nice 19 | worktree at `ad81a1e5` (research-only diff) | 57 s (lock wait excluded; 60 s with it) | – | PASS |
| 2026-11-18 | automask-cycle: rebuild of sdm03's Sp state, scans 4 / 14 (host nash, shared): fetchmeta, meta, gains, fetchdata, build, copy, selfcal p1, state | 18.1 GB per scan | fetchmeta 10.9 / 6.3 s (scan 14 first try rc 1 in 2.6 s); meta 0.9 / 0.7 s; gains 24.7 / 24.8 s; fetchdata 45.2 / 45.9 s; build 1,763 / 881 s; copy 89 / 89 s; selfcal 1,737 / 1,720 s; state 274 / 287 s | 5.0 GiB build, 11.4 GiB selfcal, 4.2 GiB state | selfcal 8 slots |
| 2026-11-18 | automask-cycle: worktree setup at `c3d6bf72` (venv, release extension; host nash) | – | 335 s | 1.4 GiB | 8 build jobs |
| 2026-11-18 | automask-cycle: GeMClean SDa with `-nmiter 1` / `2` on scan 4, `-nmiter 2` on scan 14 (host nash, shared) | 4096², 256 ch, `-j 8` | 482 / 785 s; 689 s | 18.0 GiB | |
| 2026-11-18 | automask-cycle: WSClean 3.7 SDa with `-nmiter 1` / `2` on scan 4, `-nmiter 2` on scan 14 (host nash, shared) | 4096², 256 ch, `-j 8` | 266 / 384 s; 386 s | 2.2 GiB | first tries rc 255 in 0.1-2.7 s, relaunched |
| 2026-11-18 | automask-cycle: `compare.py` M1-M3, three pairs (host nash) | 4096², 8 ch | 11-12 s each | 3.6 GiB | 1 slot |
| 2026-11-18 | automask-cycle: WSClean 3.7 SDa `-nmiter 2 -no-fast-subminor` on scan 4, post hoc (host nash, shared) | 4096², 256 ch, `-j 8` | 7,229 s (default sub-minor: 384 s) | 1.8 GiB | ~2 cores busy of 8 |
| 2026-11-18 | automask-cycle: `probe.py` on three MFS residuals (Windows host glacier) | 4096² | 2 s | – | 1 slot |
| 2026-11-18 | automask-cycle: `tools/check_all.py --quick`, Windows host glacier | worktree, branch `automask-cycle` | 909 s (lock wait excluded) | – | PASS |
| 2026-11-19 | dl-plan: `tools/check_all.py --quick` under `heavy_lock.py run --slots 4 --mem 12` (extension rebuilt) | main checkout, research-only diff (`dl-plan.md`, README, STATE) | 945 s (lock wait excluded) | – | PASS; Windows host glacier, daytime, beside another session's full check (8 slots) |
| 2026-11-19 | dl-plan: `tools/check_all.py` (full) under `heavy_lock.py run --slots 8 --mem 24` | main checkout, research-only diff | 1,140 s (lock wait excluded) | – | PASS; Windows host glacier, daytime; commit `4bad8f05` |
| 2026-11-19 | dl-plan: `tools/check_all.py` (full), two runs, `heavy_lock.py run --slots 8 --mem 24` | main checkout, research-only diffs (`dfaf01cf`, `7f037581`) | 150 s, 151 s (lock wait excluded) | – | PASS; Windows host glacier, daytime, warm |
| 2026-11-19 | dl-plan: SARAO archive catalogue read (GraphQL through the signed-in archive page, metadata only) | 9,409 L-band records, 95 pages of 100 | about 100 s | – | browser on glacier; no visibility read |
| 2026-11-19 | dl1-contract: `maturin develop --release` under `heavy_lock.py run --slots 4 --mem 8` (two builds: the first went to `core/py`'s own package by mistake) | worktree, new `learned` module | 293 s, 291 s | – | Windows host glacier, daytime, beside other sessions' checks |
| 2026-11-19 | dl1-contract: `tools/check_all.py --quick`, three runs | worktree diffs of `7f0f21d8` and `6849a5df` | 851 s (FAIL: fmt, ruff), 1,054 s (PASS), 122 s (PASS) | – | Windows host glacier, daytime; tests passed in all three (558 passed) |
| 2026-11-19 | dl1-contract: `cargo build --release` of `tools/dl1_runtimes` per arm under `heavy_lock.py run --slots 4 --mem 6` | kernel, tract (default, lean, mt), candle and burn (stable 1.99) | 6-9 min per arm cold (tract 6.3 min failed on an API mismatch, rebuilt) | – | Windows host glacier, daytime; candle and burn fail to build with 1.93 (research/dl1-contract.md) |
| 2026-11-19 | dl1-contract: `examples/dl1_runtimes.py --label provisional --threads 1,2,4,8` under `heavy_lock.py run --slots 8 --mem 4` | F3 ONNX, 7 arms × 4 thread counts | 477 s | – | **provisional**: Windows host glacier, daytime, shared host; archive `research/results/dl1-contract/runtimes-provisional.json` |
| 2026-11-19 | dl1-interp: `tools/check_all.py --quick`, five runs | worktree diffs (amendment 2; interpreter) | 71 s (PASS), 605 s (FAIL: clippy identity_op in a test), 707 s (PASS), 703 s (FAIL: blank line at EOF), see next | – | Windows host glacier, daytime |
| 2026-11-19 | dl1-interp: `cargo build --release --features interp` of `tools/dl1_runtimes` under `heavy_lock.py run --slots 4 --mem 6` | interpreter arm | 170 s | – | Windows host glacier, daytime |
| 2026-11-19 | spool flake: `test_a_failed_spool_task_raises_in_plan_order` 200 runs with the fixed `Spool.discard` and 200 with the old one, pytest `-n 6`, beside a full-suite run (`-n 4`), `heavy_lock.py run --slots 12 --mem 16` | Windows venv of dl2-data | 101 s (loop); 143 s (suite, 1,629 passed) | – | Windows host glacier; fixed 0 of 200 failed, old 10 of 200 (all at the empty-`done/` assertion) |
| 2026-11-19 | dl4b-astrodeconv: `astrodeconv_sim.py run`, 9,000 fields (rang DFT predict + WSClean 3.7 runs A/B/P per field) (host nash, shared, 14 slots) | 300 shards × 30 fields, `-j 1` per WSClean | 5,907 s wall; 79,837 s CPU | 0.31 GB per worker | 0 failed; 263-271 s per shard |
| 2026-11-19 | DL0 (#37): own copy of `e2n.ms` (`cp -a`, `heavy_lock.py run --slots 1 --mem 2`, nice 19, ionice idle), **host nash** | `e2n.ms` + flagversions, 112 GB | 295 s | – | `research/dl0-profile.md` 2.2 |
| 2026-11-19 | DL0: flag version restore (`dl0_restore.py`, `rang_calibrate_20261117T022650Z`), **host nash** | the copy, 2,229,489 rows | 209 s | – | 0.315 → 0.638 flagged |
| 2026-11-19/20 | DL0: E2-N profiled run, `rang-core run` calibrate, apply, selfcal (rang-core 0.3.0 from PyPI) under py-spy 0.4.3 at 1 Hz, `heavy_lock.py run --slots 16 --mem 64`, `RAYON_NUM_THREADS=OMP_NUM_THREADS=16`, nice 19, ionice idle, **host nash** (shared) | E2-N, 62 antennas, 1,024 channels | 57,780 s: calibrate 4,131, apply 3,998, selfcal 49,613 (images 36,662, column copy about 5,530, solves 3,695, predicts 1,945, applies 1,470) | 33.5 GiB | rc 0; CPU 256,826 s, **4.4 cores average against 16 booked**: about 20,800 s of single-core phases (calibrate, apply, column copy, solves, predicts, applies), images about 6 cores; the booking over-held 16 slots for those phases; 0.2.0's run took 69,527 s with flag and image stages |
| 2026-11-19 | DL0: `tools/check_all.py --quick`, four runs before the four commits | worktree `dl0-profile`, research-only diffs | 946 s (extension rebuilt), 90 s, 111 s, 66 s | – | PASS each; Windows host glacier |
| 2026-11-20 | dl1-interp: `examples/dl1_runtimes.py --label final --arms kernel,interp,tract` (threads 1-16) under `heavy_lock.py run --` (exclusive), started 12:39:53 SAST straight after session D's F5 timing, on the owner's go-ahead (glacier freed in the daytime, relayed by the coordinator 2026-11-20) | F3 ONNX, 3 arms × 5 thread counts, shapes A and B | 148 s | – | **final, exclusive**: Windows host glacier; archive `research/results/dl1-contract/runtimes-final.json` |
| 2026-11-20 | live-view spike: `cargo build --release --bin gemclean` (scratch branch, fresh target), `heavy_lock.py run --slots 6 --mem 8` | `core/` | 184 s | – | host glacier (Windows) |
| 2026-11-20 | live-view spike: gemclean (scratch build) 2048², multiscale, auto-mask 5, auto-threshold 3, mgain 0.8, `RAYON_NUM_THREADS=4`, `heavy_lock.py run --slots 4 --mem 8`; record hook off, then on | S2 (`20261102-gemclean-bench-sims/s2.ms`) | 103.70 s off, 100.77 s on (gemclean's wall) | – | host glacier, shared (another job booked 11 slots); FITS hashes equal; indicative, one run each ([live-view-scope.md](live-view-scope.md) section 8) |
| 2026-11-20 | live-view spike: Rerun bridge writing an `.rrd` from the finished record (rerun-sdk 0.43.2) | 71 events, 8.4 MB record | 3 s | – | host glacier; 9.0 MB `.rrd` |
| 2026-11-20 | `tools/check_all.py --quick` (extension built in a fresh worktree venv) | worktree `watch`, `rang-core watch` | 1,106 s (lock wait excluded) | – | PASS; host glacier (Windows), shared |
| 2026-11-20 | `tools/check_all.py` (full; extension built in a fresh worktree venv) | worktree `release-0.3.1` (v0.3.0 + `rang-core watch`, version 0.3.1) | 1,166 s (lock wait excluded) | – | PASS: pytest 1,653 passed, 113 skipped, 1 xfailed; host glacier (Windows), shared |
| 2026-11-19 | F5 pre-freeze profile (`outputs/dl3-f5/profile_f4.py`), `RAYON_NUM_THREADS=4`, heavy lock shared 4 slots | LUNO MAIN_1 (training scan, 85.6 M cells) | T 34.4 s; W3 1.45, 1.49 s; `f3flag_logits` 11.1, 11.7 s; `f4flag_logits` 13.7, 14.2 s | – | glacier, daytime, otherwise nearly idle; provisional (not exclusive); research/f5-flagger.md section 2a |
| 2026-11-19 | F5 pre-freeze features profile (`profile_feat.py`), 4 threads, shared 4 slots | LUNO MAIN_1, 27 and 275 baselines | F3 3.1 / 3.8 s, F4 3.3 / 4.4-5.0 s | – | glacier; the fixed passes over all baselines dominate the 27-baseline runs |
| 2026-11-19 | F5 G-gate sizing (`size_gates.py`, F4 seed-2 weights), 4 threads, shared 4 slots | LUNO MAIN_7 (validation), 13 runs of W3+T+N4 | 384 s | – | glacier; per full-array run 30.6 s |
| 2026-11-19 | uv venv + torch 2.15.0+cu132, numpy, onnx from PyPI (WSL Ubuntu) | `~/Build/tmp/20261119-f5-torch` | about 6 min | – | glacier WSL; network-bound |
| 2026-11-19 | F5 freeze: `tools/check_all.py --quick` (self-locked, 4 slots) | worktree `dl3-f5`, research-only diff | 770 s (lock wait excluded) | – | PASS; glacier, daytime |
| 2026-11-19 | F5 Stage 1 port parity (`examples/f5_port_parity.py`), torch 2.15.0+cpu, shared 4 slots | LUNO MAIN_7 (validation), F4 seed-2 weights | 49 s (3.2 min with lock wait) | – | glacier; PASS |
| 2026-11-19 | F5 Stage 1: `cargo test --release --lib f5flag` (core, rebuild) under `heavy_lock.py run --slots 6` | worktree `dl3-f5` | 201 s | – | glacier; first run 2 failures (Amendment 1), then 5 passed |
| 2026-11-19 | F5 Stage 1: `tools/check_all.py --quick` | worktree `dl3-f5`, code diff | 891 s FAIL (clippy `needless_range_loop`), then 752 s PASS | – | glacier, daytime |
| 2026-11-19 | F5 input copy to nash (`outputs/dl3-f5/xfer/copy.sh`: tar over ssh, sha256 both sides) | `f3-20261110-02-inputs`, 4.44 GB | 1,592 s | – | glacier to nash, 2.8 MB/s including both checksums |
| 2026-11-19 | F5 Stage 2 `r̂` (`examples/f5_cost.py pairs`, U5 L0 against T, 5 pairs), `RAYON_NUM_THREADS=4`, shared 4 slots | LUNO MAIN_1 | 242 s; T 33.1-35.2 s, U5 13.5-13.8 s, `r̂` 0.412 | – | glacier, daytime; 3 of 5 pairs clean |
| 2026-11-19 | F5 Stage 2: `tools/check_all.py --quick` | worktree `dl3-f5` | 546 s | – | PASS; glacier |
| 2026-11-19 | F5 GPU probe: `examples/f5_train.py` (torch 2.15.0+cu132, WSL) under `gpu_run.py run --owner rang --vram 2` on two F4 calibrator shards (23 planes), 2,000 steps, then 1,000 + 1,000 resumed | RTX 4070 Ti | 47.2 s (36.7 s training, 54.5 steps/s); resumed 21.4 + 23.4 s | 3.7 GB host; GPU +373 MiB | glacier; weights bit-identical after resume |
| 2026-11-19 | F5 N5W4 cost (`f5_cost.py pairs --kappa 5`, 3 pairs), 4 threads, shared 4 slots | LUNO MAIN_1 | about 150 s; ratio 0.427 | – | glacier; 1 of 3 pairs clean |
| 2026-11-19 | F5 Stage 3 scripts: `tools/check_all.py --quick` | worktree `dl3-f5` | 523 s | – | PASS; glacier |
| 2026-11-19 | F5 copy to nash (`copy2.sh`, 3 parallel tar-over-ssh streams, sha256 both sides) | `f3-20261110-01-fetch` 4.56 GB; F2 sim scans 1.58-3.15 GB each | 2,613 s (fetch); 836-1,984 s per scan | – | glacier to nash; about 2 MB/s per stream, 6 MB/s in all |
| 2026-11-19 | `docker save` of `rang-aflag-aoflagger:3.5.0` + `apptainer build` | 159 MB gzip, 142 MB SIF | about 4 min in all | – | glacier WSL, then nash |
| 2026-11-19 | F5 cross-host save on nash (W3, T, A via apptainer, U5 logits) under `heavy_lock.py run --slots 8` | LUNO MAIN_7 | 132 s | 2.9 GB | nash, nice 19, ionice -c3; PASS against glacier |
| 2026-11-19 | nash to glacier rate test (142 MB over ssh) | one file | 26 s | – | 5.5 MB/s, beside three uploads |
| 2026-11-19 | F5 Stage 2 degree (`f5_eval.py degree`, 15 preparation passes) under nash heavy lock 8 slots | LUNO MAIN_7 | 72 s | 6.3 GB | nash; d = 1 |
| 2026-11-19 | F5 Stage 2 ZE5/Z5 (`f5_eval.py stage2`) under nash heavy lock 8 slots | LUNO MAIN_7 (12 injection cases) + 3 f2sim-v scans | 1,532 s | 6.1 GB | nash; no Stop-E, no Stop-Z |
| 2026-11-19 | F5 Stage 3 shards and audit (`f5_shards.py`) under nash heavy lock 8 slots / 48-64 GB | calibrators: validation 2 real + 3 sim; train 30 real + 9 sim | 646 s; 2,007 s | 8.3 GB; 17.9 GB | nash; audit Stop-L (0.098 % < 0.1 %) |
| 2026-11-19 | F5 Stage 3 target real shards (`f5_shards.py --only-real`) under nash heavy lock 8 slots / 48 GB | ESO137 7 chunks × 6 realisations | 1,801 s | 5.5 GB | nash; audit passes |
| 2026-11-19 | F5 Stage 2 ZE5/Z5 targets under nash heavy lock 8 slots | ESO137 chunk 10 (12 cases) + 2 f2sim-v scans | 3,508 s (lock wait included) | 6.7 GB | nash; no Stop-E, no Stop-Z |
| 2026-11-20 | F5 resume test (`f5_gpu_train.sh resume`), torch 2.15.0+cu132, `gpu_run.py --owner rang` | calibrator shards, seed 1 3,000 steps ×2 + seed 2 | 44 s per 3,000 steps + 29 s load | 313 MB VRAM allocated, 524 MB reserved | glacier GPU; bit-identical after resume |
| 2026-11-20 | F5 N5-ph seeds 1-3 in one process (`f5_gpu_seeds.sh`) | calibrator shards, 30,000 steps each | 1,589 s | 26.2 GB host; 1.24 GB VRAM | glacier GPU, 34 % utilisation |
| 2026-11-20 | F5 reserved LUNO fetch (`f5_fetch.py`), public bucket | MAIN_8-11, 13, 15: 252 objects, 5.63 GB | 207 s | – | nash, 1 slot, 27 MB/s |
| 2026-11-20 | F5 target train shards incl. F-SIM (`f5_shards.py`), 16 slots | 6 F-SIM scans (real ones done) | 890 s | 8.7 GB | nash; audit passes |
| 2026-11-20 | F5 tau/kappa for N5-ph (`f5_tau.py`), 8 slots | MAIN_7 (2 realisations) + 3 f2sim-v scans | 355 s | 6.3 GB | nash |
| 2026-11-20 | F5 held-out scorer validation dry run (`f5_heldout.py --validation`), 8 slots | LUNO MAIN_7, all section-10 cases | 2,063 s | 3.6 GB | nash; no held-out read |
| 2026-11-20 | F5 target seeds 1-3 in one process (`f5_gpu_seeds.sh`) | target shards, 30,000 steps each | 1,899 s | 20.8 GB host | glacier GPU |
| 2026-11-20 | F5 target tau/kappa (`f5_tau.py`) on glacier CPU, 12 slots (nash locked) | ESO137 chunk 10 (2 realisations) + 2 f2sim-v target scans | 37 min incl. lock wait | – | glacier; tau -6.0, kappa 4 |
| 2026-11-20 | F5 Stage 6 exclusive timing (`examples/f5_timing.sh`, 8 cells × 5 pairs, `F5_TIMING_ANYTIME=1` on the owner's word, 11:02-12:39 SAST) | LUNO MAIN_1, ESO137 chunk 0; N5 and N5W4 against T; 4 and 1 threads | 97 min incl. one 20-min gate skip | – | glacier, exclusive hold; all cells beat (method rows C1 0.365-0.409) |
| 2026-11-20 | F5 Stage 5 targets held-out read (`f5_heldout.py`), glacier CPU 12 slots (nash locked) | ESO137 chunks 11, 12, 13 + f4sim-t target scans | 13 + 9 + 9 + 4 min | – | glacier; outcome F |
| 2026-11-20 | F5 N5-ph held-out reads (`f5_heldout.py`), nash 6 slots each | reserved LUNO MAIN_8, 9, 10, 11, 13, 15 | 51-96 min each | 3.7-4.1 GB | nash; post hoc outcome F |
| 2026-11-19 | DL2: `dl2_meta.py` (katdal 0.23 open of nine RDBs, telstate and scan list only) | nine SARAO capture blocks, metadata only | 253 s | 8.1 GB | host nash; outside the heavy lock (first run) |
| 2026-11-19 | DL2: `dl2_meta.py` rerun (adds `proposal_description`) under `heavy_lock.py run --slots 1 --mem 10`, `nice -n 19 ionice -c3` | the same | 266 s | 8.1 GB | host nash |
| 2026-11-19 | DL2: `tools/check_all.py --quick` under `heavy_lock.py run --slots 4 --mem 8` | branch dl2-data, research-only diff | 1,147 s; 95 s (warm rerun) (lock wait excluded) | – | FAIL (research index missing dl2-data.md), then PASS; Windows host glacier, daytime |
| 2026-11-19 | DL2 smoke: `dl2_fetch.py` (16 workers) then `mvftoms.py` (katdal 0.23), one scan, under `heavy_lock.py run --slots 2 --mem 16`, nice 19 / ionice idle | 1735892129 katdal scan 3 (14 dumps, 1,024 ch, 62 ant) | fetch 29 s (1.15 GB, 41 MB/s); convert 40 s | 1.1 GB; 4.4 GB | host nash; MS 1.77 GB, 26,474 rows |
| 2026-11-19 | DL2 teachers on the smoke scan: Tricolour 0.2.1 (`rang-tricolour_0.2.1-e1.sif`, `-nw 4`), AOFlagger 2.13.0 (`stimela_aoflagger_1.2.0.sif`, `-j 4`, CARACal `firstpass_QUV.rfis`), `heavy_lock.py run --slots 4 --mem 16` | 1735892129 scan 3, private copy | 308 s; 27 s | – | host nash |
| 2026-11-19 | DL2: `tools/check_all.py --quick` (locks itself) | branch dl2-data, research-only diff | 72 s | – | PASS; Windows host glacier |
| 2026-11-19 | DL2: `dl2_run.py` (fetch 16 workers, mvftoms, SHA-256) per block, two side by side, `heavy_lock.py run --slots 2 --mem 16` each, nice 19 / ionice idle | 1678312253 (26 scans, 84 GB est.), 1674958551 (22 scans) | 2,374 s; 2,400 s | 4.2 GB; 5.0 GB | host nash; MS 136.7 and 148.8 GB |
| 2026-11-19 | DL2: rang teacher (`rang-core flag`, Tricolour port, `data.executor: spool`, 4 workers), `heavy_lock.py run --slots 4 --mem 16` | 1735892129 scan 3, private copy | 125 s | – | host nash; labels bit-identical to Tricolour 0.2.1 (same flag.npy SHA-256) |
| 2026-11-19 | DL2: `tools/check_all.py --quick` on nash (new venv, extension build) | branch dl2-data at 8a8351af | 1,383 s | – | PASS; host nash |
| 2026-11-19 | DL2: `dl2_run.py` per block (fetch, mvftoms, SHA-256), up to four side by side, 2 slots each, nice 19 / ionice idle | 1579022459, 1573212012, 1571938260, 1629213076, 1749428161, 1735892129 | 12,874 s; 10,882 s; 15,482 s; 4,121 s; 3,384 s; 2,185 s | 10.2; 8.3; 9.8; 5.6; 5.2; 5.6 GB | host nash; disk-bound (sda about 93 % utilisation) while teacher copies ran |
| 2026-11-19 | DL2 teachers (rang port, Tricolour, AOFlagger), one scan, 8 threads | 1629213076 scan 0 (25 GB MS, calibrator J1939-6342) | 3,098 s (rang 1,225, Tricolour 611, AOFlagger 1,038) | – | host nash; disk-bound |
| 2026-11-19 | DL2: AOFlagger 2.13.0 `-direct-read -j 4` check (`dl2_direct_read_check.py`), `heavy_lock.py run --slots 4 --mem 16` | 1735892129 scan 3, private copy | 22.6 s | 73 MB | host nash; flag.npy identical to the default read |
| 2026-11-20 | DL2: stage 1 teachers (rang port via spool, Tricolour 0.2.1, AOFlagger 2.13.0), up to 7 streams at 6-8 threads, `--priority critical` from 10:54 UTC | 140 scans, six train and validation blocks (about 2.4 TB MS) | 2026-11-19 08:45 to 2026-11-20 15:57 UTC (with pauses) | AOFlagger 19.7 GB, Tricolour 9.5 GB at most | host nash, shared and disk-bound |
| 2026-11-20 | DL2: `dl2_agree.py` (rang vs Tricolour, every cell), 1 slot | 140 scans, 1.46e11 cells | 1,070 s | 4.7 GB | host nash |
| 2026-11-20 | DL4a: pilot regeneration (`selfcal_grid.py base`, `prepare D`) and `rang-core selfcal` at the defaults, `heavy_lock.py run --slots 8 --mem 40`, `RAYON_NUM_THREADS=8`, nice 19 / ionice idle | E2 pilot (823,500 rows x 256 ch x 4 corr) from `cal2.ms` | 275 s; 52 s; 2,029 s | 1.4 GB; 0.2 GB; 37.1 GB | host nash, shared; Sp 13 and Sa 37 iterations, as selfcal-memory |
| 2026-11-20 | DL4a: round models into MODEL_R1, MODEL_R2 (`core_pipeline._selfcal_model`), 4 slots | the pilot | 249 s; 252 s | 5.7 GB | host nash |
| 2026-11-20 | DL4a: 13 solve-only runs (`cal_selfcal.solve`, one-call, `stream=False`), 2 slots each, `RAYON_NUM_THREADS=2` | the pilot, Sp/Sa at inf and 120 s, arms A0-A3 and A0 at max_iterations 1 | 101-445 s each (see research/dl4a-screen.md section 8) | 36.2-37.0 GB | host nash, shared, disk-bound; wall reported only |
| 2026-11-20 | scp of `cal2.ms` glacier to nash | 8.1 GB | 1,611 s | – | about 5 MB/s |
| 2026-11-21 | k-refant-53: `k53_g3.py make` (simulated MS, rang `gaincal` K flex and strict), 2 slots | 12 ant, 4 scans, 64 ch | about 1 s | – | host nash |
| 2026-11-21 | k-refant-53: CASA 6.7.6.14 `gaincal(gaintype='K')`, three runs (`rang-o-casa_6.7.6.14.sif`, apptainer) | the same MS | 10 s | – | host nash |
| 2026-11-21 | k-refant-53: `tools/check_all.py --quick`, three runs (note-only, code, after fixes) | branch k-refant-53 | about 5-12 min each, lock waits excluded | – | host nash (glacier's lock was held by an idle 14-slot job) |
| 2026-11-20 | apply-calwt (#48): E2-N `rang-core run` calibrate + apply (`calwt: false`), rang-core 0.3.0, `heavy_lock.py run --slots 2 --mem 16`, `RAYON_NUM_THREADS=2`, nice 19, **host nash** (shared) | E2-N, 2,229,489 rows × 1,024 ch | 10,546 s (2 h 56 min) | 5.5 GiB | copy 8 min, flag restore 4 min before it |
| 2026-11-20 | apply-calwt: `rang-core run --force apply` with `calwt: true`, same booking, **host nash** | the same | 3,450 s | 9.1 GiB | |
| 2026-11-20 | apply-calwt: `calwt_score.py` F+U / T (Stokes V dump differences, two fields), `--slots 2 --mem 24`, **host nash** | target 141 M + J1744-5144 20 M evaluation cells | 1,425 s / 328 s (page cache) | 9.5 / 7.1 GiB | |
| 2026-11-20 | apply-calwt: CASA 6.7.6.14 applycal (apptainer, `calwt` as rang's summary), target only, `--slots 4`, **host nash** | ASKAPJ1745, 1.6 M rows | 1,020 s | – | rc 0 |
| 2026-11-20 | apply-calwt: A1 small generate + `rang-core run` calibrate, apply, **host nash** | A1 small | 37 s; calibrate 11.1 s, apply 4.0 s | 0.3 GiB | |
| 2026-11-20 | dl4b-step0: `dl4b_step0.py psfg` (9-delta grid PSF, WSClean 3.7 predict + inversion) shards 0-199 (host nash, 14 slots, nice 19) | 10 seeds per shard, 19 WSClean calls per seed, `-j 1` | 426-469 s per shard; stopped after 199 | ~0.3 GB per worker | shards copied to glacier when nash's account was locked |
| 2026-11-20 | dl4b-step0: `dl4b_step0.py psfg` shards 200-299 (host glacier, WSL docker `rang-wsclean-native:3.7`, 11 slots) | as above | 4,645 s wall (1:17:25), 463-523 s per shard | 0.23 GB | 8 of 1,000 seeds missed the 1e-4 dirty check by up to 1.1e-4 |
| 2026-11-20 | dl4b-step0: `dl4b_step0.py ladder` (7 WSClean arms + empty + truth through the exact cycle, 540 val+test fields) (host glacier, docker, 11 then 7 slots) | 18 groups of 10 seeds | 806-1,085 s per group; second run 13:38 for 7 groups | 0.28 GB | same ladder on nash for the cross-host check (818-1,157 s per group) |
| 2026-11-20 | dl4b-step0: `dl4b_train.py train` N1 seeds 1-3 (glacier RTX 4070 Ti via gpu_run, batch 32) | 5,500 steps (seed 1: 4,997, budget) | 1,236 / 1,167 / 1,147 s wall | 5.6 GB host RSS, 5.7 GiB GPU | after the failed seed 1 under amendment 2 (900 s) |
| 2026-11-20/21 | dl4b-step0: `dl4b_train.py train` NP seeds 1-3 (glacier GPU, batch 16, K = 4 passes) | 8,000 steps | 4,845 / 2,980 / 4,138 s training | 8.6 GB host RSS, 11.0 GiB GPU | seed 1 slowed by CPU contention; seed 3 in two segments |
| 2026-11-20/21 | dl4b-step0: `dl4b_step0.py netscore` exact-cycle scoring (ONNX Runtime one thread + WSClean predict/invert, glacier docker) | validation: N1 × 3 (1 pass), NP × 2, NP × 1; test: all six | 14:01, 30:52, 11:21; test 45:20 (15 slots) | 0.35-0.53 GB | – |
| 2026-11-21 | gemclean-54: `gemclean_bench_simulate.py --sky H4 --nchan 8 --size 4096 --scale 3` then the #54 command (`-niter 1000`, `-j 8`), main's build and this branch, under `heavy_lock.py run --slots 8 --mem 32` | T1-like MS, 1,814,400 rows × 8 channels, 4096² | sim 27 s; main 119 s (rc 2, the #54 error); branch 384 s | 24.7 GB (report peak) | Windows host glacier, shared |
| 2026-11-21 | gemclean-54 identity: the same with `-multiscale-max-scales 9`, main's build twice and this branch twice | same MS | 427, 439 s (main); 476, 372 s (branch) | 24.7 GB | Windows host glacier, shared; byte-identical FITS |
| 2026-11-20 | dl6-retrain dry run: `dl6_load_ms.py` (python-casacore) under `heavy_lock.py run --slots 1 --mem 16` | 1735892129 scans 1, 3, 19 (194,773 rows × 1,024 × 4) | 168 s (5,090 s with the lock wait) | peak not recorded per scan | nash, nice 19 |
| 2026-11-20 | dl6-retrain dry run: build of `dl3-f5` venv + extension (`maturin develop --release`) under `heavy_lock.py run --slots 4 --mem 8` | worktree `~/Worktrees/rang/dl6-dryrun` | 5,426 s incl. lock wait | 1.5 GB | nash, nice 19 |
| 2026-11-20 | dl6-retrain dry run chain under one `heavy_lock.py run --slots 8 --mem 48`: loader check, flag cache, `f5_shards.py` validation and train | 3 scans, 512 channels, 2 realisations | 23 s, 30 s, 113 s, 640 s | 13.4 GB (train shards) | nash, nice 19 |
| 2026-11-20 | dl6-retrain dry run: `f5_train.py` seed 1, 1,000 steps, CUDA, under `gpu_run.py run --owner rang` | 1.7 GB of shards | 45 s training, 56 s booked | 3.4 GB host | glacier RTX 4070 Ti, WSL |
| 2026-11-20 | dl6-retrain dry run, second booking (`--slots 8 --mem 48`): `f5_tau.py`, `f5_heldout.py real --validation` | scan 19 | 47 s, 733 s | 2.1 GB | nash, nice 19 |
| 2026-11-20 | F6 calibrator training shards (`f6_shards.py --role train`, L20 d1), 16 slots | LUNO train sets + 85 SARAO calibrator scans (4 blocks), 2-4 realisations | 12,956 s + 880 s rerun to mark | 33.2 GB | nash; IO-bound beside other jobs |
| 2026-11-21 | F6 target training shards (`f6_shards.py --role train`), 12 slots | ESO137 train chunks + 12 SARAO target scans | 9,527 s | **164 GB peak against 80 GB booked** | nash; under-booked, part of the 2026-11-21 swap; book ≥ 180 GB next time |
| 2026-11-21 | F6 per-seed trainers, heap-loaded shards (stopped) | calibrator shards 117 GB, 3 processes x 6 threads | stopped after 4,000-7,568 steps | 76-113 GB each against 40 GB booked | nash; drove 171 GB of swap; replaced by memory-mapped shards (057676f7) |
| 2026-11-21 | F6 calibrator seeds 1-3 in one process (`f5_train.py --seed 1,2,3`, memory-mapped shards), 12 threads | 117 GB train + 29 GB validation shards, 30,000 steps each | 8,226 s | 153 GB (mapped pages) against 160 GB booked | nash CPU |
| 2026-11-21 | F6 target seeds 1-3 in one process (same), 12 threads | 35 GB train + 8.4 GB validation shards | 14,561 s | 49.3 GB against 56 GB booked | nash CPU, beside the calibrator run |
| 2026-11-21 | F6 tau/kappa (`f6_tau.py`), 8 slots | calibrator validation shards + MAIN_7 + 3 SARAO scans | 582 s | 29.1 GB | nash |
| 2026-11-21 | F6 validation scorer (`f6_heldout.py --validation`), 6 slots per set | calibrator: sim 717 s; LUNO MAIN_7 2,515 s; SARAO 1573212012 scan 5 4,904 s | as listed | 3.2-4.3 GB | nash; no held-out read |
| 2026-11-20/22 | DL4c (#43): GeMClean images (rang-core 0.3.0, 4096², 3″, 8 joined channels, multiscale 9 scales, auto-mask 5 or FITS mask), `heavy_lock.py run --slots 4 --mem 40`, `-j 4`, nice 19, **host nash** (shared) | E2-N scans 8, 10 (533k rows, 512 ch); H4-recipe simulations T1-T3 (1.8M rows, 64 ch) | A: R2 18,728, R3 16,582, T1 13,807, T2 11,059, T3 11,719 s; masked: R2-P 15,105, R3-P 14,276, T1-T 7,591, T2-T 7,602, T3-T 6,824 s; R1-A stopped at 24 h | up to 33 GB | R1-A, R2-A at 8 slots `-j 8` before amendment 1 (4.4 / 4.8 cores used); R1-A (10 M budget) stopped by amendment 4 |
| 2026-11-20 | DL4c: bench simulations (H4 recipe, 4096² at 3″, 64 ch), **host nash** | 1.8M rows | 350-375 s each, 1 core | 1.2 GB | |
| 2026-11-22 | DL4c: `dl4c_score.py` (bench scores of six T images, FITS reads), `--slots 4 --mem 32`, **host nash** | 5 cases | about 25 min | – | |
| 2026-11-21 | wsclean38-rebaseline arm T (`t_speed.sh`), glacier WSL, **exclusive**, one hold per job: 3 repeats of S1-S3, H1-H4 at `-j 16` and `-j 1` (WSClean 3.7 and 3.8 minres and nominres, GeMClean default and coarse) | 7 skies × 2 thread counts × 6 imagers × 3 repeats | 21:04 to 01:18 (repeats 1-3: 83, 84, 87 min) | – | host glacier, exclusive; 20 jobs marked spoiled (section 7.4) |
| 2026-11-22 | wsclean38-rebaseline arm T, `-mgain 0.9` and `-mgain 0.95` cells (3.7 and 3.8 minres, one run each per sky and thread count) | 7 skies × 2 thread counts × 2 versions × 2 gains | 01:18 to 02:09 (22 and 29 min) | – | host glacier, exclusive |
| 2026-11-22 | wsclean38-rebaseline: `t_score.py` and `t_tables.py` on `D:\rang\outputs\wsclean38-20261118\t` | 308 job records | seconds | – | glacier, not timed |
| 2026-11-21 | gemclean-mem-32 profile: main's `gemclean` (`-memory-report`) and WSClean 3.7 on E2-N copies, under `heavy_lock.py run --slots 4 --mem 24` | case Q J1331+3030 joined IQUV 2048² (139,934 rows); case I target Stokes I multiscale 4096² (1,596,004 rows, `-niter 20000`) | GeMClean 2,051 s / 6,208 s; WSClean 1,343 s / 7,566 s | GeMClean 10.43 / 40.17 GB; WSClean 1.41 / 11.02 GB | nash, shared, nice 19 |
| 2026-11-21 | gemclean-mem-32 arm A pairs on case Q (main, arm A; arm A, main), `--slots 4 --mem 48` / `--mem 24` | case Q | main 2,184, 2,040 s; arm A 2,472, 2,343 s | main 10.43 GB; arm A 8.47 GB | nash, shared, nice 19 |
| 2026-11-21 | gemclean-mem-32 arm 0 trace of case I (`gemclean-arm`) | case I | 5,876 s | 40.17 GB (heap peak 41.05) | nash, shared, nice 19 |
| 2026-11-21 | gemclean-mem-32 identity sweep (phase 3's `sweep.py`, 21 cases × 3 legs) under `--slots 2 --mem 4` | G8's tiny MS | a few minutes | – | Windows host glacier, shared |
| 2026-11-21/22 | flag-residual (#51): E2-N `rang-core run` calibrate+apply, `flag.residual` off / on (final run), branch extension, `--slots 2 --mem 32`, `RAYON_NUM_THREADS=2`, **host nash** (shared) | E2-N, 2.23M rows × 1,024 ch | 2 h 04 min / 2 h 54 min (calibrate 8,838 s with residual pass and re-solve, apply 1,595 s) | – | two earlier `on` runs stopped at the tripwire (amendments 3, 4) |
| 2026-11-21 | flag-residual: A1 full generate (8 workers) and `run` calibrate+apply off / on, **host nash** | A1 full, 2.84M rows × 256 ch | 7 min; 1 h 06 min / 1 h 31 min | – | `data.memory_limit_gb` 24 |
| 2026-11-22 | flag-residual: G-Q dump (rang) and QuartiCal 0.2.7 kernels (apptainer), **host nash** | 139,934 rows × 128 ch | a few minutes each | – | three readings: 19.8 %, 1.40 %, 0 differing |
| 2026-11-21 | apply-reweight: `rw_g12.py` make (two simulated MSs and rang's weights), CASA 6.7.6.14 `statwt` (two copies), score; at 64 and 256 channels, and with flags at minsamp 200 | 16 ant, 3 scans, 20 dumps | make 4 s, statwt 16 s at 64 channels | – | host nash |
| 2026-11-21 | apply-reweight: `rw_g3.py` (G3, E2-N held out: raw, unity and rang `stokes_v` mad weights fitted on even pairs; two fields) | E2-N calibrated, 161 M evaluated cells | 2,446 s, 39.7 GB peak | - | host nash, `--slots 2 --mem 40` |
| 2026-11-22 | #56 gemclean-progress: maturin develop --release, `cargo test --lib gemclean`, pytest (progress, g8, watch), `check_all.py --quick`, `--slots 4 --mem 8`, **host nash** (shared) | – | build 334 s, cargo test 284 s, pytest 7 s, quick check 1,222 s (ruff missing from the venv, rerun alone: pass) | – | check_all locks itself: do not wrap it in heavy_lock |
| 2026-11-21 | dl4b-step1: `dl4b_step1.py simulate`, 168 skies at 4096² × 1.5″ (bench simulator + WSClean 3.7 dirty/PSF, docker) (host glacier, 16 slots, MS scratch on WSL ext4) | 8 workers × WSClean `-j 2` | 2,998 s wall (49:58), ~55 s per sky | ~0.4 GB per worker | first try with MS on /mnt/d via 9P: 135 s per sky, stopped |
| 2026-11-21 | dl4b-step1: validation ladder W1-W5 on V1-V4 (WSClean 3.7 docker `-j 15`) (host glacier) | 20 runs | 93-739 s per run; W1 median deconvolution 433 s | – | 2 runs repeated at 8 slots after a pause for the queue |
| 2026-11-21/22 | dl4b-step1: `dl4b_train1.py train` seeds 1-3 (glacier RTX 4070 Ti, CAN-48, batch 8, 512² crops) | 12,000 steps each | 17,555 / 17,146 / 16,976 s training (1.43-1.47 s per step) | 22-24 GB host RSS (data in RAM), 5.4 GiB GPU | seed 2 OOM-killed once (WSL), seed 3 paused for #47; resumes bit-identical |
| 2026-11-21/22 | dl4b-step1: P validation (`parm`, 3 seeds × 4 skies × 2 tau × K ≤ 3; WSClean `-j 4` lanes, ONNX 4 threads) (host glacier) | 24 chains | ~2.1 h per lane of 4 skies | ~15 GB per lane | early and shared-MS runs discarded (note) |
| 2026-11-22 | dl4b-step1: gated read (W1, W5, P seeds 1-3 at K=1 tau=5, each twice; WSClean `-j 16`, ONNX 16 threads) (host glacier, exclusive) | 4 skies | 08:35-13:08 plus W repeats 13:09-14:09 | – | `--tag "-r2"` parse fault: W repeats run after (note) |
| 2026-11-23 | gemclean-mem-32b V1 gates: `cargo build --release --bin gemclean` ×2 (`--slots 8 --mem 24`), phase 3's `sweep.py` 21 cases × 3 legs (`--slots 2 --mem 4`), `cargo test --release --test gemclean_memory` (`--slots 6 --mem 12`) (host glacier, shared) | G8's tiny MS; 3 memory cases | builds 193 s and 220 s; sweep 17 s; memory tests 99 s incl. build (tests 16.6 s) | – | sweep and memory tests ran side by side |
| 2026-11-23 | gemclean-mem-32b: `check_all.py --quick` after the V1 hunk (host glacier) | – | 925 s (lock wait excluded), 15:26 wall | – | PASS |
| 2026-11-23 | dd1: QuartiCal 0.2.7 oracle uv venv (`quartical==0.2.7`, numba 0.68.1, Python 3.13) on WSL ext4 (host glacier) | 1 venv | 97 s wall | – | warm uv cache |
| 2026-11-23 | dd1: `tools/oracles/dd1/sim.py` (64 antennas, 48 × 8 s, 16 channels, 4 facet models, noisy and noiseless) (host glacier, shared, loaded) | 96,768 rows, 325 MB MS | 6.3 s in-process (97 s wall incl. lock queue) | – | run twice (`-01`, `-02` from b6ec8d50): every column identical |
| 2026-11-23 | dd1: QuartiCal 0.2.7 `goquartical` DD `diag_complex`, cases P1-P4, `solver.threads=1`, single-threaded dask (host glacier, WSL ext4, shared, loaded) | 4 runs | P1 56.5 s, P2 28.9 s, P3 30.6 s, P4 46.3 s wall (graph 48.4, 24.9, 26.9, 41.5 s, Numba compile included) | 0.83-0.91 GB | indicative; no solver-only time in the log |
| 2026-11-23 | dd1: `tools/oracles/dd1/compare.py` (rang `solve_dd` on P1-P4 and P3-long, QuartiCal stores read, gates) (host glacier, 8 slots shared) | 4 cases + P3-long | rang solve 4.1-4.5 s per case at 1 thread, 0.82-1.06 s at 8 threads (50 iterations, marshalling included) | – | indicative, loaded host |
| 2026-11-23 | ts-p2: copy of `e2a.ms` (cp, 2 slots) (host glacier) | 208 GB | 399 s | – | own run root `D:\rang\outputs\p1-lightcurves-20261123` |
| 2026-11-23 | ts-p2: E2-A replay, `e2a_replay.py` steps 2-4 (restore, `applycal` K1 G1 B1, selfcal round 2 apply; 4 slots) (host glacier) | 1,047,614 rows × 4,096 ch | 189 + 1,314 + 571 s | – | flag counts equal E2-A's exactly; step 4 attempt 1 stopped before any write (shape fix) |
| 2026-11-23 | ts-p2: CASA 6.7.6.14 `split` width 8, field ESO137-001 (Docker, reads 9p) (host glacier) | 850,950 rows → 512 ch | 1,245 s + 157 s copy back | 749 MB | `rang-o-casa:6.7.6.14` |
| 2026-11-23 | ts-p2: `gemclean -predict`, 8 model images 4096² (8 slots) (host glacier) | 823,500 rows × 512 ch | 90 s | – | E2-A's final model |
| 2026-11-23 | ts-p2: `ts_p2_sim.py` tsp2-dev / tsp2-held (4 slots) (host glacier) | 907,200 rows × 64 ch | 93 / 73 s | – | 8.5 GB each |
| 2026-11-23 | ts-p2: `rang-core lightcurve --size 1024 --scale 2asec --channels-out 16` tsp2-dev / tsp2-held (4 slots) (host glacier) | 450 intervals, 6 positions | 55 / 57 s | – | shared host |
| 2026-11-23 | ts-p2: WSClean 3.7 `-intervals-out 450 -channels-out 16`, 1024² 2″, `-j 8` tsp2-dev / tsp2-held (host glacier) | 7,650 images | 549 / 778 s | 100 / 100 MB | dev attempt 1 stopped at interval 1 (script deleted channel images) |
| 2026-11-23 | ts-p2: `rang-core lightcurve --size 2048 --scale 2asec --channels-out 16 --candidates 5` real control / injected (`--fits`) (4 slots each, concurrent) (host glacier) | 450 intervals × 512 ch, 6 positions | 391 / 421 s | – | E2-A scan 10 |
| 2026-11-23 | ts-p2: WSClean 3.7 `-intervals-out 450`, 2048² 2″, `-j 8`, real track (host glacier) | 450 snapshots, 512 ch | 323 s | 298 MB | P1 T1 oracle |
| 2026-11-23 | ts-p2: WSClean 3.7 `-intervals-out 450 -channels-out 16`, 1024² 2″, `-j 8`, real track (host glacier) | 7,650 images, 512 ch | 929 s | 109 MB | P2 D2 oracle |
| 2026-11-23 | ts-p2: post hoc diagnostics `ts_p2_diag_linear.py` and `ts_p2_diag_weights.py` (2 and 4 slots) (host glacier) | real track, 450 intervals | about 10 and 15 min | – | not gates |
| 2026-11-23 | dd2: `dd2.py prepare` (solve_dd at cap 150 on P1 and P3, H5parms, regions, model image) (host glacier, 8 slots shared) | dd1.ms | solve 1.5 s (88 iterations); 22:37 wall incl. lock queue | – | – |
| 2026-11-23 | dd2: WSClean 3.7 native docker `-j 8`, 3 predicts + 4 images (niter 0) of 2400² at 4″, with and without facet solutions (host glacier, WSL ext4) | 7 runs | predict 1.8-2.4 s, image 1.7-3.4 s; 3:05 wall incl. MS copies | 0.24-0.41 GB | indicative |
| 2026-11-23 | dd2: `dd2.py rang` (rang predict and facet images: 4 full-field exact grids per facet case, ε 1e-7, f64) (host glacier, 8 threads) | 3 predicts, 7 image sets | predict 4.7-5.6 s, facet image 6.6-8.4 s per case; 79 s wall | – | indicative |
| 2026-11-23 | dd2 A3/A4: runs `-02` and `-03` (3200² at 3″; prepare, WSClean 3.7 7 runs, rang, compare) (host glacier, shared) | 2 runs | WSClean predict 2.9-3.9 s, image 3.5-5.4 s (`-02`); full chain about 40 min wall incl. lock queue | – | indicative |
| 2026-11-23 | dd2b: WSClean 3.7 native docker `-j 8`, run `-04` with `-feather-size 0` (3 predicts, 4 images of 3200² at 3″) (host glacier, WSL ext4, shared) | 7 runs | image 3.2-7.3 s each | 0.33-0.51 GB | indicative |
| 2026-11-23 | ts-p3: `rang-core run` run-arm (image: GeMClean 4 joined channels, fit 2, 2048² 2″, 8 threads) on tsp2-dev, then `lightcurve --channels-out 16` (host glacier) | 907,200 rows × 64 ch | 128 s + 59 s | – | stopped on 100,000 components |
| 2026-11-23 | ts-p3: `ts_p2_real.py inject` tsp2-real2 (4 slots) (host glacier) | 850,950 rows × 512 ch | – | – | INJECTED2_DATA, RESIDUAL2_DATA |
| 2026-11-23 | ts-p3: `rang-core lightcurve --size 2048 --scale 2asec --channels-out 16 --candidates 5`, 4 runs (ctl/inj × ms/unit), 4 slots each, concurrent (host glacier) | 450 intervals × 512 ch | 464 s (inj-ms), 346 s (inj-unit, `--fits`) | – | shared host |
| 2026-11-23 | ts-p3: unit-weight ext4 copy for WSClean (`unit_copy.sh`, cp over 9p + python-casacore in `rang-o-casa`) (host glacier) | 92 GB | 660 s + 32 s | – | WEIGHT_SPECTRUM := 1 |
| 2026-11-23 | ts-p3: WSClean 3.7 `-intervals-out 450` 2048² 2″ / `-intervals-out 450 -channels-out 16` 1024² 2″, `-j 8`, unit-weight copy (host glacier) | 450 / 7,650 images, 512 ch | 265 / 764 s | 298 / 110 MB | oracles for U1, U2c, U4 |
| 2026-11-23 | dd3: DD self-calibration loop, arm R (rang: solve_dd at cap 150, facet predict and image, Högbom on 3200² at 3″, 5 cycles) (host glacier, 8 slots shared) | 5 cycles | 4:32 wall; solve 7.5-9.5 s, images 10-13 s per cycle | – | indicative |
| 2026-11-23 | dd3: arm O (QuartiCal 0.2.7 `iter_recipe=[150]`, WSClean 3.7 4 facet predicts + corrupted predict + image, same Högbom) (host glacier, WSL ext4) | 5 cycles | 9:29 wall; QuartiCal 54-79 s per cycle (61.9 s, 0.83 GB in cycle 0) | – | indicative |
| 2026-11-23 | dd3b: DD loop arms P, Pown (rang only) and N, rang and QuartiCal + WSClean, 5 cycles each, plus QuartiCal DD `phase` at 1/5/20/150 iterations (host glacier, 8 slots shared, WSL ext4) | 5 loops + 4 QuartiCal runs | rang about 5 min per arm, oracle about 10 min per arm | – | indicative |
| 2026-11-23 | ts-p4: `rang-core lightcurve --size 1024 --scale 2asec --channels-out 16 --candidates 5` on tsp2-dev, old default / new default (`--fits`) / `--weights ms` / `--weights unit` (4 slots) (host glacier) | 450 intervals × 64 ch | 81 / 81 / 61 / 59 s | – | re-verification V1-V7 |
| 2026-11-23 | ts-p4: WSClean 3.7 `-intervals-out 450` and `-intervals-out 450 -channels-out 16`, 1024² 2″, `-j 8`, unit-weighted tsp2-dev copy (host glacier) | 450 / 7,650 images | 80 / 815 s | 106 / 102 MB | copy 50 s |
| 2026-11-23 | dd3c: DD loop arm C (catalogue fluxes fixed), rang and QuartiCal + WSClean, 5 cycles (host glacier, 8 slots shared, WSL ext4) | 2 loops | rang about 5 min; QuartiCal 65-88 s per cycle | – | indicative; the oracle waited about 35 min in the lock queue |
| 2026-11-21 | F7 D1 calibrator seed 2, source-balanced real batches (`f5_train.py --balance-real`, memory-mapped), 12 threads | F6's calibrator shards, 30,000 steps | 6,544 s | 148 GB (mapped pages) against 160 GB booked | nash CPU; validation-only diagnostic |
| 2026-11-21 | F7 D2 plane-movement probe (`f5_f6_probe.py --level 20`), 8 slots, 4 runs | ESO137 chunk 10 and SARAO 111, k = 1 and 8, 128 baselines | about 1-2 min each | – | nash; validation-only diagnostic |
| 2026-11-21 | F7 D3 level-40 shards (`f6_shards.py --level 40`): calibrator validation / train, 8 / 12 slots | F6's scans and seeds | 4,535 s / 15,461 s | 26.5 / 33.4 GB | nash; validation-only diagnostic |
| 2026-11-21 | F7 D3 level-40 shards: target validation / train, 8 / 12 slots | F6's scans and seeds | 4,363 s / 6,955 s | 20.8 / 164.6 GB | nash |
| 2026-11-21 | F7 D3 training, seed 2, level 40, balanced (`f5_train.py --balance-real`), 12 threads | calibrator / target shards, 30,000 steps | 4,261 s / 5,067 s | 147.7 / 49.3 GB (mapped) | nash CPU, both side by side |
| 2026-11-21 | F7 D3 tau and validation scorer, level 40 | calibrator / target | tau 705 / 484 s; scorer per SARAO scan up to 7,861 s, ESO137 chunk 10 1,305 s | 2.9-29.5 GB | nash |
| 2026-11-22 | F7 D4 level-42 target shards, validation / train, 8 / 12 slots | F6's target scans and seeds | 977 s / 6,233 s | 20.0 / 164.2 GB | nash; validation-only diagnostic |
| 2026-11-22 | F7 D5 G-drop by arm (`f7_gdrop_arms.py`), 8 slots | ESO137 chunk 10, F6 and D3 target methods, 9 draws each | 78 s / 99 s | 3.3 GB | nash |
| 2026-11-22 | F7 D7 extra ESO137 shards (`f6_shards.py --sources eso --f4-realisations 8`), 12 slots | 7 ESO137 training chunks, realisations 4-7 | 846 s | **5.8 GB against 180 GB booked** | nash; booked from the whole target shard job's peak; ESO-only jobs book about 8 GB |
| 2026-11-22 | F7 D7 training seed 2 (level 40, balanced), 12 threads, and tau | 86 target shards, 30,000 steps | 5,107 s; tau 512 s | 55.9 GB (mapped) against 64; 17 GB | nash CPU |
| 2026-11-23 | F7 D9b cost gate C1 (`examples/f7_timing.sh`, `f5_cost.py pairs`), exclusive | ESO137 chunk 0, U5 level 70 vs T, 5 pairs at 4 and 1 threads | T 10.6 / 38.8 s, N5 5.4 / 18.9 s per pass; whole run 21:00-23:43 (CPU gate waited 2 h 38 min) | 1.63 GB both (C2) | glacier |
| 2026-11-23 | F7 held-out SARAO labels (`dl2_teach.py rang,aoflagger --heldout-read`), 8 slots each | 3 blocks x 3 scans | 20:55-21:49 | 48 GB booked | nash |
| 2026-11-24 | F7 held-out read (`f6_heldout.py real --heldout-read`), 8 slots each | 9 SARAO scans, 7 ESO137 chunks, f4sim-t | SARAO 20-140 min per scan (incl. lock wait), ESO137 20-43 min per chunk; whole read 20:46-01:04 incl. H1 labels and H2 rerun | 32 GB booked | nash |
| 2026-11-23 | gate3c-rerun E2-A (glacier): copy e2a.ms 320 s; maturin wheel at b2d80dcd 319 s; rang apply --force 1,486 s; WSClean 3.7 dirty 4096² 3″ 1,340 s; WSClean dirty 6144² 2″ 1,529 s; GeMClean dirty 6144² 2″ 2,166 s | e2a.ms copy | as listed | – | shared lock slots 1-8; research/gate3c-rerun.md |
| 2026-11-23 | gate3c-rerun E2-N, host nash: copy e2n.ms 345 s; rang apply --force 2,409 s; WSClean dirty 3″ 368 s; WSClean dirty 2″ 480 s | e2n.ms copy | as listed | – | nice/ionice, shared slots; busy host |
| 2026-11-23 | nash to glacier link test, 19:50-20:00 local (random 500 MB file on nash, split in 8 x 62.5 MB; remote side `nice -n 19 ionice -c3`; deleted both ends) | test.bin / parts | Windows OpenSSH 9.5 `ssh cat`: 1 stream 42.9 s (11.7 MB/s), aes128-gcm 11.5 MB/s, 4 streams 11.2 MB/s, 8 streams 11.5 MB/s; Windows `sftp` (niced sftp-server) 6.7 MB/s; WSL `ssh cat` 8.2 MB/s (ext4), 8.6 MB/s (/mnt/d); WSL rsync 7.8 MB/s, `-z` 9.5 MB/s (random data), 4 parallel 10.7 MB/s, 8 parallel 10.3 MB/s | – | glacier evening, no other transfer; a ceiling of about 11.5 MB/s (~92 Mbit/s) that parallel streams do not raise; best route: Windows OpenSSH `ssh host 'cat f' > f` or WSL parallel rsync. Today's 0.7 MB/s was not the link at this hour |
| 2026-11-24 | gate3c-rerun E2-A arm D: GeMClean dirty 6144² 2″ `-average-channels 1` (4,096 channels, 823,500 rows), then `e2_score3c_a.py --dirty-only` | e2a.ms copy | 1,242 s; scoring 17 s | – (21.9 GB a minute in) | glacier, heavy_lock shared 8 slots / 48 GB, host otherwise idle after F7's timing run; read 139 s, weights 466 s; research/gate3c-rerun.md 6.1 |
| 2026-11-24 | gate3c-rerun E2-N, host nash: R1 flag hash 867 s; GeMClean dirty 6144² 2″ (512 ch) 1,091 s; arm D GeMClean dirty 6144² 2″ `-average-channels 1` (1,024 ch, 1,596,004 rows) 1,167 s; GeMClean clean 6144² 2″ multiscale 31,010 s; WSClean 3.7 clean 6144² 2″ (`-j 8`) 41,536 s; `e2_score3c_a.py` 31-143 s | e2n.ms copy | as listed | – | nice/ionice, heavy_lock shared (GeMClean 8 slots / 32-80 GB, WSClean 4-8 slots); the two clean arms ran concurrently; research/gate3c-rerun.md 6.2 |
| 2026-11-23 | chunk-task-api-1b thread probe (`tools/oracles/chunk_tasks/thread_probe.py`), K, G, B, Gpol, KCROSS, Xf, Df, applycal with P at 1/2/4/1 threads | W3b's unit-test MS | about 1 min in all | – | host glacier, heavy lock 4 slots; all outputs equal |
| 2026-11-23 | chunk-task-api-1b identity arms (`run_1b.py arm`, calibrate / apply), branch `chunk-api-3` vs main `e071bdab` | C, P, M (A1 small, poldx): U, P1, P4, P2T | U 4.0/1.3 (C), 6.0/4.7 (P), 3.6/1.7 (M) s; P2T 63-82 / 20-36 s | – | host glacier, shared under the lock (4 slots, P2T 2); not timing results; run `D:\rang\outputs\cta1b-20261123-02` |
| 2026-11-23 | the same, case W (`w3.ms`, K/G/B chain on the fcal, `memory_limit_gb: 20`) | 40,320 rows × 4096 ch | calibrate U 421.4, P1 526.7, P4 586.2 s; apply 28.2 / 28.5 / 22.7 s | – | host glacier, shared (4 slots, 24 GB); P4 at 1 rayon thread per worker against U's 4; not timing results |
| 2026-11-23 | chunk-task-api-1b identity arms rerun on `c37a8699` (row-weight fix), calibrate / apply | C, P, M, W: P1, P4, P2T | W calibrate P1 566.5, P4 524.9 s (U 421.4 from `-02`); small cases 4.5-122 s | – | host glacier, shared; not timing results; run `D:\rang\outputs\cta1b-20261123-03` |
| 2026-11-23 | `check_all.py --quick` on `c37a8699` | branch diff | 104 s (lock wait excluded) | – | host glacier; PASS, 338 passed, gain-hash gate PASS |
| 2026-11-24 | chunk-task-api-1b section 5 timing, host nash (`timing_1b.py matrix`, exclusive, nice/ionice), case W (`w3.ms`), T = 16, one repeat: flag / calibrate / apply | w3.ms copy | B (main e071bdab) 178.7 / 681.0 / 93.8 s; N1 179.1 / 686.2 / 94.8 s; N2 189.2 / 559.3 / 81.2 s; N4 204.7 / 464.0 / 74.1 s; N8 195.6 / 417.0 / 68.5 s | calibrate 17.0 GB (B, N1) to 1.8 GB (N8) | foreign load 0.17-0.31 cores; identity against B at every point; research/chunk-task-api-1b.md 6.1 |
| 2026-11-22 | e2n-followup rerun, host nash: copy e2n.ms (marker 10:08); wheel builds 336 s and 326 s; rang-core run flag..image (E2-N's wheel, 16 slots / 96 GB) 19,759 s (peak RSS 36.0 GB); gate1 5 s, prep-inplace 30 s, rows-snap-rang 95 s, restore 221 s | e2n.ms copy | as listed | 36.4 GB (run, process tree) | nice/ionice, heavy_lock shared; host CPU load mean 38 % during the run; research/e2n-followup.md 2.2 |
| 2026-11-23 | e2n-followup rerun CASA side, host nash: casa-prep-a 201 s, casa-run-a 660 s, k-only-m058 271 s, k-only-e2n 271 s, casa-prep-b 196 s, casa-run-b 563 s, score3b 150 s, casa-corr-prep 398 s, casa-applycal 1,216 s, rows-snap-casa 96 s, leakage-casa 111 s, target-wsclean 12,592 s, target-unit-off 5,963 s, target-score 105 s, final-restore 251 s | e2n.ms copy | as listed | – | nice/ionice, heavy_lock shared (CASA 4 slots / 32 GB, WSClean 8 slots / 64 GB); research/e2n-followup.md 2.2 |
| 2026-11-23 | dd4: ESO 137-006 pilot subset (64 ch, 823,500 rows): CASA split; rang DD loop R (5 cycles, 4 directions), DI, DI0; QuartiCal 0.2.7 DD cycle 0 (host glacier, 8 slots shared, WSL ext4) | 52.7 M cells | R about 2.2 min per cycle (solve 75-90 s); DI and DI0 about 35 s per cycle; QuartiCal cycle 0 651 s | QuartiCal 8.4 GB | arm O stopped after cycle 0 (setup) |
| 2026-11-23 | dd4 A4 controls C0′/C1: four-correlation copy of the subset (python-casacore), WSClean 3.7 no-facet and facet images (4-corr, and diagonal 2-corr), rang facet image (host glacier, 8 slots shared, WSL ext4) | 52.7 M cells | about 2.2 min (control1), unit-gain repeat similar | – | controls fail (3.0e-2); arm O not rerun |
| 2026-11-23 | dd4b: rang DD loop at cap 500 (R500, R500x, 4 directions, 5 cycles) and DI0x, ESO 137-006 subset (host glacier, R500 and R500x side by side at 8 slots each) | 52.7 M cells | R500 3275 s, R500x 3308 s (solve 307-337 s per cycle); DI0x 380 s | 11.4 GB resident each | off-axis solves do not converge at 500 |
| 2026-11-24 | dd4 A5 controls (matched and equal-weight four-correlation copies, two WSClean 3.7 facet images, rang images and the emulation) (host glacier, 8 slots shared, WSL ext4) | 52.7 M cells | 186 s | – | C2m and E1 pass at 2.9e-4 and 2.8e-4 |
| 2026-11-24 | dd4c: rang DD phase-only loop Rc (own gain, with a second solve per cycle for per-direction convergence) and Rq (last-direction gain), DI0c; QuartiCal 0.2.7 `phase` DD cap 500 + WSClean 3.7 on the matched copy, Oc (host glacier, 8 slots each, shared, WSL ext4) | 52.7 M cells, 5 cycles | Rc 6607 s (solve 945-995 s + 457-465 s), Rq 6137 s, DI0c 348 s, Oc 13,414 s (QuartiCal 2369-2596 s per cycle) | rang 11.4 GB resident; Oc 8.4 GB | Oc booked 8 slots, used about 1 core |
| 2026-11-24 | selfcal-mem-34 M0: `rang-core selfcal`, default selfcal (Sp, Sa, `inf`), no `memory_limit_gb`, main `6f438bc9`, 8 slots | E2 pilot (`D/pilot.ms`, 823,500 rows x 256 ch, 128 held out), 4096² | 2,533 s | 9,748,640 KiB | nash; GeMClean 9.98 GB per image; rang-core 6,722 MiB |
| 2026-11-24 | selfcal-mem-34 M1: the same on branch `bd4d6105` (single-image compaction), 8 slots, overlapping M0 for 31 min | own copy of the same pilot | 2,087 s | 7,890,824 KiB | nash; GeMClean 8.08 GB per image; outputs identical to M0 |
| 2026-11-24 | selfcal-mem-34 identity sweep (29 cases x 3 legs), 2 slots | G8's tiny MS | 53 s | 53,520 KB | nash |
| 2026-11-24 | dd4d: interval grid, rang `solve_dd` cycle-0 solve plus one-longer solve (cap 500), phase and diag_complex at 4, 16, 64, 450 × 8 s, full band (host glacier, shared; 450 points at 2 slots single-threaded, others 8 slots) | 8 points, 52.7 M cells | diag 1727 / 836 / 520 / 2665 s; phase 1065 / 1085 / 1138 / 7098 s | 11 GB resident each | one-interval solves run on one thread |
| 2026-11-24 | dd5: noise scale k from the real subset (`dd5.py noise`) (host glacier, shared) | 52.7 M cells | 44 s | – | k = 0.529 |
| 2026-11-24 | dd5: simulated copies of the ESO137 subset (`dd5.py sim`, skies a0, a, b, p, d, e, e0, e1; facet predicts, truth gains, noise, MS copy) (host glacier, 8 slots shared) | 823,500 rows × 64 ch each | 39-165 s in-process (lock waits up to 5.4 h on the shared queue) | – | – |
| 2026-11-24 | dd5: grid points, rang `solve_dd` cap 500 plus one-longer solve, 4 × 8 s (host glacier, 8 slots shared) | 52.7 M cells | `diag_complex` 546-823 s (A, B, C, D, E, E0, E1, P); `phase` 1,457-1,957 s (A, B, C, D, E, P); N0 (noise-free) 409 s; N0 cap 2000 2,704 s | 11 GB resident | predict and both solves, lock waits excluded |
| 2026-11-24 | dd5: grid points at longer intervals, `diag_complex` (host glacier; 450 points at 2 slots single-threaded, others 8 slots) | 52.7 M cells | C 16 / 64 / 450 × 8 s: 517 / 1,530 / 4,076 s; E: 604 / 641 / 2,088 s (E 450 stopped at 245 iterations) | 11 GB resident | lock waits excluded |
| 2026-11-24 | dd5 parity, arm B: rang DD loops Rd (`diag_complex`) and Rp (`phase`, own gain), cap 500 with the one-longer solve per cycle, 5 cycles (host glacier, 8 slots shared) | 52.7 M cells | Rd 545-634 s per cycle (2,864 s in all); Rp 1,368-1,960 s per cycle (8,574 s); walls 4,819 / 14,663 s include lock waits | 11 GB resident | per-cycle times include the one-longer solve and the image |
| 2026-11-24 | dd5 parity, arm B: oracle loops, QuartiCal 0.2.7 `diag_complex` (Od) and QuartiCal v0.2.8-dev `d54c46b9` `phase` (Op), cap 500, + WSClean 3.7 `-j 2` on the matched copy, 5 cycles (host glacier, 2 slots each, WSL ext4) | 52.7 M cells | Od 3,906-4,391 s per cycle (QuartiCal 3,341-3,766 s), wall 20,417 s; Op 3,056-4,066 s per cycle (QuartiCal 2,505-3,659 s), wall 18,186 s | QuartiCal 8.4 GB | single-threaded QuartiCal |
| 2026-11-24 | dd5: `dd5.py score` (gates L and S) / `looptruth` / `gainstats` (host glacier, 2 slots) | 5 cycles | score 47 s (wall with queue up to 1,835 s); looptruth 111 s (with queue up to 14,880 s); gainstats a few seconds | – | – |
| 2026-11-25 | weights-48 simulations: `w48_sim.py make` (5 MSs of 16 antennas × 256 channels, 6 arms each at the defaults, R1) (host glacier, 4 slots shared) | 5 × 7,200-5,400 rows | under 10 min of run time (walls include lock waits of up to 2 h) | – | the first run's make the same |
| 2026-11-25 | weights-48 G1: CASA 6.7.6.14 `statwt` on clean.ms (`rang-o-casa:6.7.6.14`, WSL docker) / Q: QuartiCal 0.2.7 robust on clean and rfi (host glacier, 4 slots, WSL ext4) | 7.37 M cells | statwt 9.9 s; QuartiCal 47.1 s for both | QuartiCal 0.48 GB | – |
| 2026-11-25 | k60 arms on E2-N: `rang-core run` calibrate+apply A (unperturbed) and B (19 antennas cut off m022), calibrate C (strict) (host nash, 6 slots shared, nice 19, `RAYON_NUM_THREADS=6`) | 2.23 M rows × 1,024 ch | A 1 h 49 min, B 2 h 10 min, C 1 h 36 min (walls exclude lock waits of up to 7 h) | 5.8 / 5.8 / 5.5 GB | copies of the 105 GB MS 31 min each, three at once |
| 2026-11-25 | msv4-next: `rang-core flag` (CARACal firstpass), `msv4_flag_write.py msv2` | 11 MSv2 copies (20-12480 rows) | 1.5-8.0 s each (stage 0.4-6.7 s); job 33 s | – | host glacier, Windows, shared lock 4 slots 8 GB, RAYON 4; c8 (gaps) 4.7 s stage against c5's 0.8 s; c9 refused (two cell shapes) |
| 2026-11-25 | msv4-next: xradio 1.3.1 and xarray-ms 0.5.14 (`auto_corrs`) conversions | 31 stores per writer | xradio 3.1-13.7 s, xarray-ms 1.8-19.5 s each; job 368 s with lock wait | – | host glacier, WSL, Python 3.12, lock 4 slots 8 GB |
| 2026-11-25 | msv4-next: `rang.msv4.flag`, `msv4_flag_write.py flag` | 11 runs × 2 writers × (1 process, 2 processes) + c5 blocks | inline 0.3-6.6 s (18.5 s first call, start-up); 2 processes 5.7-18 s | – | host glacier, Windows, lock 4 slots 8 GB, RAYON 4; spawn start-up dominates the pool at these sizes |
| 2026-11-25 | msv4-next: `msv4_flag_write.py xcheck` (xradio `open_processing_set`, `check_datatree`) | 11 cases × 2 writers × 4 stores | 44 s wall (run 01), similar run 02 | – | host glacier, Windows xradio venv, lock 2 slots 8 GB |
| 2026-11-25 | msv4-cli: `rang-core flag CONFIG STORE` (CARACal firstpass), `msv4_cli.py cli` | 11 cases x 2 writers (20-12480 rows) | 3.2-11.1 s per command (stage 0.6-7.4 s); C4 restore sequence 3.4-12.6 s per case; step 262 s | – | host glacier, Windows, lock 2 slots 4 GB, RAYON 2 |
| 2026-11-25 | msv4-cli: `msv4_cli.py kill` (K1-K3 on stores and MSv2 copies of c5, c6x) | 6 sides x 4 copies | step 236 s | – | host glacier, Windows, lock 2 slots 4 GB, RAYON 2 |
| 2026-11-25 | msv4-cli: `msv4_cli.py xcheck` (xradio `open_processing_set`, `check_datatree`) | 11 cases x 2 writers x 4 stores | not wall-timed (run 02) | – | host glacier, Windows xradio venv (dask 2026.11.0 added), lock 1 slot 4 GB |
| 2026-11-25 | msv4-fields: `rang-core flag CONFIG STORE` (CARACal firstpass), `msv4_fields.py cli` (M7's step, with C4) | 11 cases x 2 writers (20-12480 rows) | 3.8-13.2 s per command; step 282 s; whole run 01 287 s | – | host glacier, Windows, lock 2 slots 4 GB, RAYON 2 |
| 2026-11-25 | dd6: real ESO137 subset rebuilt from cal2.ms channels 96-159 into a copy of DD5's layout (`dd6.py realms`) (host glacier, 2 slots shared) | 823,500 rows × 64 ch | 16 s in-process, 26 s wall | – | S1 column equality pass |
| 2026-11-25 | dd6: k on the rebuilt subset (`dd6.py noise`) (host glacier, 4 slots shared) | 52.7 M cells | 68 s wall | – | k = 0.52914, DD5's to every digit |
| 2026-11-25 | dd6: GeMClean deep clean, the frozen command without -local-rms (A1), -j 8 (host glacier, 8 slots shared) | 52.7 M cells, 2880² at 3″, multiscale | 275 s (sim C), 756 s (sim E), 563 s (real); two refused starts under 1 s each (-local-rms not implemented) | – | 6 major cycles each; 84,377-303,755 components |
| 2026-11-25 | dd6: modelcheck, unit-gain facet residual for 2-3 models (host glacier, 4 slots shared) | 52.7 M cells | 1,207-1,565 s wall | – | facet predicts and images |
| 2026-11-25 | dd6: grid points, rang `solve_dd` cap 500 plus one-longer solve, `diag_complex` (host glacier, 4 slots shared; 450 at 2) | 52.7 M cells | 4 × 8 s: 376-544 s per solve; 16 / 64 × 8 s: 360-482 s; 450 × 8 s: 1,093-1,327 s; walls 784-5,707 s with lock waits | 11-12 GB resident | 20 points plus 3 reported-only |
| 2026-11-25 | dd6 parity: rang refant-0 solve and QuartiCal 0.2.7 DD solve with WSClean 3.7 facet predicts, real MF at 64 × 8 s (host glacier, 4 slots shared; WSL scratch on ext4) | 52.7 M cells | rang 546 s; oracle 2,568 s (QuartiCal 2,410 s); 3,121 s wall; a first try failed at 582 s (Git Bash rewrote the WSL scratch path) | QuartiCal 8.3 GB | – |
| 2026-11-25 | dd7: setup, copies of DD5's a/ and b/ and the real subset rebuilt (`dd7.py setup`, `dd6.real_ms`) (host glacier, 2 slots shared) | 823,500 rows × 64 ch | 15 s in-process, 1,676 s wall (lock queue) | – | S1 pass |
| 2026-11-25 | dd7: GeMClean deep clean of the real subset, DD6 A1's command, -j 8 (host glacier, 8 slots shared) | 52.7 M cells, 2880² at 3″ | 285 s | – | 65.771 Jy, DD6's to every digit |
| 2026-11-25 | dd7: B's noise regenerated and its signal checked against the predict (`dd7.py prep`) (host glacier, 4 slots shared) | 52.7 M cells, 4 facets | 91 s | – | max 2.7e-6 Jy |
| 2026-11-25 | dd7: DD5 grid point, `diag_complex` 4 × 8 s, cap 500, predict and two solves (host glacier, 4 slots shared), 17 points | 52.7 M cells, 4 directions | predict 43-57 s, solves 338-433 s each; walls 755-1,612 s | – | real and B-based arms alike |
| 2026-11-25 | dd7: DD5 grid point, 64 × 8 s (host glacier, 4 slots shared), 4 points | 52.7 M cells | solves 401-466 s each; walls 950-4,197 s with lock waits | – | |
| 2026-11-25 | dd7: R64, the real residual after MF-64 (`dd7.py resid`) (host glacier, 4 slots shared) | 52.7 M cells, 4 facets | 378 s | – | |
| 2026-11-25 | dd7: stage-1 statistics (`dd7.py stats`) (host glacier, 4 slots shared) | 61.6 M unflagged cells | 42 s | – | |
| 2026-11-25 | dd7: arm builds, MS copy and DATA/FLAG rewrite (`dd7.py build`) (host glacier, 2 slots shared) | 823,500 rows | 4-22 s of work (walls to 3,325 s in the lock queue) | – | 11 arms |
| 2026-11-25 | dd7: R3 DI pre-solve, one direction, per 8 s and 8 channels, cap 500, and the corrected MS (host glacier, 4 slots shared) | 52.7 M cells, 1 direction | 135 s wall incl. predict | – | 154 iterations, 0.990 |
| 2026-11-25 | dd7: L2000, real MF-4 at cap 2000 and its 2001-iteration second solve (host glacier, 4 slots shared) | 52.7 M cells, 4 directions | solves 1,455 s and 1,372 s; 2,880 s wall | – | still at the cap |
| 2026-11-24 to 2026-11-25 | gate3c-compact-avg (gate3c-rerun.md 7), **host nash** (nice/ionice, heavy_lock shared, host at about 40 of 36 cores): copy e2n.ms 3,630 s; 9.1 hash 123 s; E2-N wheel rebuild at 99a5261 350 s; `rang-core run` flag..image (16 slots / 96 GB) 49,898 s; R1 143 s; flag versions 475 s; WSClean 3.7 dirty 6144² 2″ (`-j 4`) 1,273 s; GeMClean dirty 2,132 s (512 ch) and 2,273 s (1,024 ch); GeMClean clean 6144² 2″ multiscale 50,547 s (512 ch) and 56,353 s (1,024 ch), both `RAYON_NUM_THREADS` 12; WSClean 3.7 clean (`-j 8`) 61,850 s; scoring 286 s and 201 s | e2n.ms copy, 1,596,004 target rows | as listed | run 35.1 GB; GeMClean dirty 44.4 / 55.2 GB; clean 61.3 / 72.4 GB; WSClean clean 28.6 GB (apptainer tree) | the three clean jobs concurrently (12 + 12 + 8 slots); `/usr/bin/time -v` records in results/gate3c-compact-avg/ |
| 2026-11-25 | gemclean-57: `sim57` example, simulated MS 1 753 920 rows x 128 ch (host glacier, 8 slots) | 64 antennas, 870 dumps | 230 s (predict 29 s, write 153 s) | – | 11 GB MS; flagged 256-ch variant 21 GB |
| 2026-11-25 | gemclean-57 run A: `gemclean.exe` (Windows release), reported options with `-channels-out 2` (host glacier, 16 slots) | sim128, 1.12e8 vis per channel | 2 524 s | ~20 GB working set at PSF | 5 majors, no crash |
| 2026-11-25 | gemclean-57 run W030: rang-core 0.3.0 PyPI wheel, `python -m rang.gemclean`, as A, -j8 (host glacier WSL, ext4) | sim128 | 3 850 s | 43.4 GB | 5 majors, no crash |
| 2026-11-25 | gemclean-57 run F: `gemclean.exe`, flags + NaN + `-average-channels 2`, -j8 (host glacier) | simf256 | 1 335 s | – | 4 majors, no crash |
| 2026-11-25 | gemclean-57 run AVX2: as A, -j8, `RANG_WGRIDDER_SIMD=avx2 -simd avx2` (host glacier) | sim128 | 2 313 s | – | 5 majors, no crash |
| 2026-11-25 | gemclean-57 dbg1: debug `gemclean.exe`, reported options at `-size 1024`, -j4 (host glacier) | flagged 80 640 rows x 64 ch | 1 104 s | – | no assert, no crash |
| 2026-11-25 | gemclean-57 stack bisect: `gemclean.exe -size 2048 -nmiter 1`, `RUST_MIN_STACK` 96 KiB-512 KiB at -j16 and -j128 (host glacier, 16 slots) | sim128 | 71-132 s per pass; overflows after 1-19 s | – | -j128 needs 256-512 KiB |
| 2026-11-25 | gemclean-57 stack, full options `-nmiter 1 -j 128`, 1/2/2/4 MiB (host glacier, 16 slots) | sim128 | 721-738 s each | ~43 GB | 4 of 4 exit 0 |
| 2026-11-25 | gemclean-57 `stack57` harness: set-up phases at 128/16 threads; `theoretic_beam` loops at 128-1024 threads pinned to 4 cores (host glacier) | 1.75 M rows x 1 or 64 ch | 22 s per phase pass; loops 0.3-37 s | – | no overflow at 2 MiB |
| 2026-11-25 | gemclean-57 repeats: full options at `-size 2048`, -j128, 20x Windows binary / 10x 0.3.0 wheel in WSL (host glacier, 16 slots) | sim128 | 155-160 s / 185-205 s each | – | 30 of 30 exit 0 |
| 2026-11-25 | gemclean-57 ThreadSanitizer: nightly `-Zsanitizer=thread -Zbuild-std` build (7 min); runs at `-size 512` -j16 and -j64 (host nash, 4 / 16 slots, nice 19) | 80 640 rows x 64 ch | 682 s / 2 772 s | – | 0 reports / 35 crossbeam-deque steal reports |
| 2026-11-25 | dd8: insertion build O, B plus the off-axis gap, 12 facet predicts and the GO check (`dd8.py insert`) (host glacier, 4 slots shared) | 823,500 rows × 64 ch, 4 facets | 151 s in-process, 182 s wall | – | GO pass |
| 2026-11-25 | dd8: MS copies with rows flagged (R1, R1c rebuilt; B-H, O-H, real-H held out) (`dd8.py rebuild`, `holdout`) (host glacier, 2 slots shared) | 823,500 rows | 4-23 s of work; walls 15-1,504 s (lock queue) | – | 5 copies |
| 2026-11-25 | dd8: cap-500 4 × 8 s and 64 × 8 s DD points, `diag_complex`, and their one-longer second solves (host glacier, 4 slots shared) | 52.7 M cells, 4 directions | predict 46-53 s, each solve 371-464 s; walls 846-4,219 s | – | 11 points, all at the cap |
| 2026-11-25 | dd8: cap-2000 DD points (L2000-16, L2000-64, RH-L2000, O-F-2000) (host glacier, 4 slots shared) | 52.7 M cells, 4 directions | each solve 1,545-1,937 s; walls 3,581-5,782 s | – | all at the cap |
| 2026-11-25 | dd8: one-direction DI references, 4 × 8 s, cap 500 (`dd8.py di`) (host glacier, 4 slots shared) | 52.7 M cells, 1 direction | predict 15-16 s, solve 24-38 s; walls 341-2,574 s | – | 84-131 iterations |
| 2026-11-25 | dd8: held-out score, all solutions of one base (`dd8.py score`) (host glacier, 4 slots shared) | 76,050 held-out + 682,000 in-sample rows, 4-6 solutions | 115-189 s in-process; walls 229-1,616 s | – | |
| 2026-11-26 | dd9: O rebuilt with DD8's `insert` (host glacier, 2 slots shared) | B's sim.ms, 52.7 M cells | 235 s | – | GO pass, equal to DD8's |
| 2026-11-26 | dd9: predict and compress one base and model to per-(block, baseline, hand) sums (`dd9.py sums`) (host glacier, 4 slots shared) | 52.7 M cells, 4 facets | 73-83 s | – | four sums files, about 115 MB each |
| 2026-11-26 | dd9: numpy reference DD solve on the sums, default, to cap 2000 with per-iteration history (host glacier, 1 slot shared, 14 jobs at once) | 113 intervals × 1,830 baselines × 2 hands, 4 directions | 1,621-1,635 s | – | about 0.8 s per iteration under load; cap 500 alone 130 s at 2 slots (gate) |
| 2026-11-26 | dd9: reference interventions to cap 2000 (I1 DI step, I2 Gauss-Seidel, I3 joint block, I4 warm start) (host glacier, 1 slot shared) | as above | I1 1,608-1,619 s; I2 2,202-2,221 s; I3 3,547-3,558 s; I4 459-495 s (both caps) | – | |
| 2026-11-26 | dd9: part (b) arms b0, bP, bM, bR, bL to cap 2000 on O and O-H (host glacier, 1 slot shared) | as above | 5,352-5,355 s per base (five arms) | – | bGS (A3) 1,287 s |
| 2026-11-26 | dd9: linearised rates, finite-difference Jacobians (default, I2, I3) per interval and hand (host glacier, 1 slot shared) | about 480 real unknowns per interval and hand | 726-759 s per 38 intervals; at I2's gains 509-521 s | – | |
| 2026-11-26 | dd9: real arms at cap 500 and robust held-out score (host glacier, 1 slot shared) | real sums, 314 baselines removed | 487 s (four arms), 722 s (b0 and bGS) | – | |
| 2026-11-26 | dd9: Rust `solve_dd` with three model columns (bM on O), cap 500 and the one-longer solve (host glacier, 4 slots shared) | 52.7 M cells, 3 directions | 556 s wall; solve 252 s | – | equals the reference |
| 2026-11-25 | solver-flags (#58): E2-N `rang-core run` flag, calibrate, apply, arm R (frozen worktree 669eeab1), **host nash** (shared; `heavy_lock.py run --slots 3 --mem 32`, `RAYON_NUM_THREADS=3`, nice 19, ionice idle) | E2-N, 2,229,489 rows × 1,024 ch | 15,678 s wall (flag 6,976, calibrate 5,858, apply 2,820) | 5.5 GiB | queued about 8 h on a memory-blocked lock first |
| 2026-11-25 | solver-flags: E2-N arms M0 / M1 / M2 (99a4e04a; mild strategy plus preset; M1 `solver_flags: quartical`; M2 `flag.residual`), **host nash**, as arm R | the same | M0 15,408 s (6,125 / 5,439 / 3,824); M1 17,988 s (5,775 / 8,297 / 3,890); M2 18,656 s (5,758 / 10,014 / 2,865) | 5.5 / 5.5 / 13.4 GiB | M1's passes and re-solves cost 2,858 s of calibrate over M0 |
| 2026-11-25 | solver-flags: QuartiCal 0.2.7 (uv venv, public PyPI) O1 G and O3 B on E2-N J1939-6342 (139,934 rows × 1,024 ch), run 1 with `mad_flags`, run 2 without; rang's side G / B, **host nash** (4 and 2 slots) | 143 M cells | QuartiCal G 241 + 88 s, B 959 + 708 s; rang G 365 s, B 957 s | QuartiCal 27.2 GB | cut 1 slot |
| 2026-11-25 | solver-flags: A1 generation (`simtruth_ms generate full`, 4 workers) and arms R / M0 / M1 / M2 (`rang-core run` flag, calibrate, apply, 4 threads, `memory_limit_gb` 12), host glacier (`heavy_lock.py run --slots 4 --mem 16`) | A1 full, 2,842,560 rows × 256 ch | generation 2,023 s; R 4,709 s, M0 1,616 s, M1 1,946 s, M2 3,549 s | ≤ 16 GB booked | moved from nash on the coordinator's word |
| 2026-11-25 | solver-flags: O4, QuartiCal 0.2.7 in WSL (uv venv, ext4 scratch) and rang on Windows, A1 J1939-6342 (181,440 rows × 256 ch), host glacier (4 / 2 slots) | 46 M cells | cut 175 s; QuartiCal two runs 106 s; rang 69 s | – | – |
| 2026-11-26 | solver-flags: `sf_score.py` on the four E2-N arms, **host nash** (4 slots, 24 GB) | 4 × E2-N | 4,504 s | – | – |
| 2026-11-25 | solver-flags: `tools/check_all.py --quick`, host glacier | worktree | 2,030 s (FAIL: clippy, test fixture), then 1,036 s (PASS) | – | lock wait excluded |
| 2026-11-26 | solver-flags (post hoc P0): A1 `rang-core run` flag stage only, the mild strategy without the preset, host glacier (`heavy_lock.py run --slots 4 --mem 12`, 4 threads) | A1 full, 2,842,560 rows × 256 ch | flag 411 s (4,848 s with the lock wait) | – | one earlier attempt refused: its config was not written |
| 2026-11-26 | solver-flags-2: `sf2_mild.py` (flag fractions of candidate starts from FLAG, frequencies and UVW), **host nash** (1 slot, 8 GB, nice 19) | E2-N, 9.1 G cells | 90 s | 0.3 GB | design input, before the note froze |
| 2026-11-26 | solver-flags-2: E2-N inputs per arm (copy 105 GB, restore online flags, `sf2_rows.py` R flags on three fields), **host nash**, four in parallel | E2-N | 19 min for all four (restore 225 s, rows 183 s each) | – | – |
| 2026-11-26 | solver-flags-2: E2-N `rang-core run` flag, calibrate, apply, arms P0 / PB / PG / PBG, **host nash** (shared, `nice -n 19 ionice -c3`, 3 threads, 3 slots and 32 GB each, four at once) | E2-N | P0 1 h 54 min (flag 593 s, calibrate 4,328 s, apply 1,896 s); PB 2 h 03 min (604 / 4,786 / 1,991 s); PG 2 h 17 min (602 / 5,708 / 1,883 s); PBG 2 h 27 min (593 / 6,457 / 1,740 s) | 5.6-5.9 GB RSS | – |
| 2026-11-26 | solver-flags-2: A1 `rang-core run` flag, calibrate, apply, arms P0 / PB / PG / PBG, host glacier (4 slots, 16 GB, 4 threads, `memory_limit_gb` 12, two at a time) | A1 full | stages P0 174 / 1,189 / 285 s; PB 169 / 1,323 / 313 s; PG 176 / 1,397 / 301 s; PBG 194 / 1,612 / 309 s (wall with lock waits 1,655-6,635 s) | ≤ 16 GB booked | lock shared with dd11 |
| 2026-11-26 | dd10: O rebuilt by `dd8.insert` (host glacier, 2 slots shared) | DD7's B, 2.5 GB copy | 230 s | – | GO pass |
| 2026-11-26 | dd10: fixed-point tests T1, T2 in DD9's reference (I2 with the default's flags imposed, 2001 iterations) (host glacier, 2 slots shared) | O-skyO sums | 843 s (T2 841 s) | – | |
| 2026-11-26 | dd10: Rust `solve_dd` default (Jacobi), O-X, cap 500, branch extension (host glacier, 8 slots shared) | 52.7 M cells, 4 directions | 392 s wall; predict 44 s, solve 246 s | – | bitwise equal to DD8's |
| 2026-11-26 | dd10: Rust `solve_dd` Gauss-Seidel, O-X, cap 500 and 501, no global stop (host glacier, 8 slots shared) | 52.7 M cells, 4 directions | 1,464 s wall; solves 672 s and 742 s | – | 2.7 × the default per iteration |
| 2026-11-26 | dd10: PSF (`fits_image`, 5760², w_I) on O and on the real subset with 145 baselines flagged (host glacier, 4 slots shared) | 52.7 M cells | 42-43 s | – | |
| 2026-11-26 | dd10: `tools/check_all.py --quick` (host glacier, 4 slots shared) | branch dd10-gs | 1,057 s (lock wait excluded) | – | FAIL: index entry and K2a test setup, both fixed |
| 2026-11-26 | dd10: Rust Gauss-Seidel O-X with stop fraction 0.99 (AX), cap 500 and 501 (host glacier, 8 slots shared) | 52.7 M cells, 4 directions | 2,333 s wall (lock wait included); solves 718 s and 672 s | – | bitwise equal to K2b |
| 2026-11-26 | dd10: DD3 loop on O, 3 Högbom cycles + final solve: AL (solved gains), AT (truth gains), ALu (A1) (host glacier, 8 slots shared) | 52.7 M cells, 2880² facet images | AL 5,602 s; AT 5,235 s; ALu 7,704 s (lock waits included) | – | per cycle: predict 26-34 s, GS solve 595-737 s, images 22-45 s, Högbom 400-421 s (one core) |
| 2026-11-26 | dd10: DD3 loop on the real subset with 145 baselines flagged (RL), 3 cycles + final solve (host glacier, 8 slots shared) | 52.7 M cells | 8,378 s (lock wait included) | – | |
| 2026-11-26 | dd10: `tools/check_all.py --quick`, second run (host glacier, 4 slots shared) | branch dd10-gs | 136 s (lock wait excluded; 4,448 s with it) | – | PASS |
| 2026-11-26 | weights-48 real-data arms on E2-N (arm A copy) and E2-N-c4: per field and arm `w48_real.py weights` / `n` / GeMClean V dirty images 2048² natural and Briggs −0.5 / target light curves; calwt re-apply (host nash, 8 slots shared, nice 19) | J1744 213,683 rows; target 3 scans | weights 23-650 s, n 120-230 s, two images 140-300 s per arm; E2-N chain about 5 h for 16 arm-field steps with the calwt re-apply; c4 about 2 h | – | first attempt died at the clipped arms (nash extension built before the clipped kernel); restarted 2026-11-26 13:45 |
| 2026-11-25 | E2-N-c4: `mvftoms.py -f -a --chanbin 4` of 1735268787 from the local MVF, then `rang-core run` flag, calibrate, apply (host nash, 4 then 6 slots shared) | 256 channels | conversion and chain finished 20:19 after the lock wait (apply 914 s) | – | first conversion failed: the katdal venv lacked python-casacore |
| 2026-11-26 | w48_blratio diagnostic (A2) on arm B's copy (host nash, 8 slots) | J0408, target, J1744 | 65 / 777 / 76 s | – | – |
| 2026-11-24 | dl4s-stage3: `tools/wheel/build.py` (8 slots, 12 GB) | worktree at 6f438bc9 | about 6 min | – | nash |
| 2026-11-24 | dl4s-stage3: CASA `concat` of a block's selected calibrator scans (staging copies, then concat), 1 slot, 8 GB | 8 blocks, 29.6-261.7 GB of MS | 117 s (29.6 GB, idle disk) to 26,069 s (261.7 GB, beside four other concats) | 0.35 GB | nash; walls include lock wait and disk contention |
| 2026-11-24 | dl4s-stage3: `rang-core flag` (E2-N flag section), 4 slots, 24 GB | the same | 816 s (29.6 GB) to 19,492 s (318.6 GB) | 3.4 GB | nash; walls include lock wait and contention |
| 2026-11-24 | dl4s-stage3: `rang-core calibrate` (E2-N calibrate, no polcal), k_zero_start off / on, 2 slots, 16 GB | the same, per arm | 3,386 / 3,204 s (29.6 GB) to 72,650 / 53,289 s (261.7 GB); 1571938260 off arm stopped at F after about 40 h (no transfer field) | 5.8 GB | nash; walls include lock wait and contention |
| 2026-11-26 | dl4s-stage3: `dl4s_screen.py` per block | two arms' tables | 3.5-8 s (one 3,627 s under lock wait) | 0.18 GB | nash |
| 2026-11-26 | dl4s-stage3: `tools/check_all.py --quick` under `heavy_lock.py run --slots 4 --mem 12` (host glacier) | worktree at 7c510e34 (merge of origin/main; research-only diff) | 1,230 s (lock wait excluded; 8,598 s with it) | – | PASS |
| 2026-11-26 | dd11: O rebuilt by `dd8.insert` (host glacier, 2 slots shared) | DD7's B, 2.5 GB copy | 239 s | – | setup gate pass (build.json equal to DD10's, sky SHA-256 DD8's) |
| 2026-11-26 | dd11: PSF (`fits_image`, 5760², w_I) on O and on the real subset with 145 baselines flagged (host glacier, 4 slots shared) | 52.7 M cells | 34 s and 46 s | – | peaks equal DD10's |
| 2026-11-26 | dd11: gate F, DD3's Högbom against the fast Högbom (search pixels only, flat gather) on DD10's ALu cycle-0 and cycle-1 residuals (host glacier, 1 slot shared, host busy) | 2880², 1,203 and 1,489 components | DD3's 357 s and 424 s; fast 262 s and 251 s; 1,297 s wall | – | bitwise equal; only 1.4-1.7 × faster |
| 2026-11-26 | dd11: DD3-style loop on O with rule U (untrusted gains set to 1), 6 cycles + scored GS solve and its one-longer solve: U6 (cycles 3-6 new), Q6 (unit-amplitude start), L6 (16 × 8 s start), P6 (Jacobi phase start) (host glacier, 8 slots shared, host busy) | 52.7 M cells, 2880² facet images | U6 2,989 s; Q6 6,433 s; L6 9,446 s; P6 11,330 s (lock waits included); GS solve 690-810 s, 16 × 8 s 803-809 s, Jacobi phase 593-595 s, Högbom 200-310 s | – | |
| 2026-11-26 | dd11: truth-gain controls on O: AT6 (cycles 3-6), ATs (truth for untrusted gains, 3 cycles) (host glacier, 8 slots shared) | 52.7 M cells | AT6 6,508 s; ATs 8,440 s (lock waits included) | – | AT6 includes 3 unneeded solves (A1) |
| 2026-11-26 | dd11: R-Q6, Q6's loop on the real subset with 145 baselines flagged, 6 cycles + scored solve (host glacier, 8 slots shared) | 52.7 M cells | 9,579 s (lock wait included) | – | |
| 2026-11-26 | dd11: ATm, truth gains with AL's row masks, 3 cycles + scored solve, run from the worktree's rang copy (host glacier, 8 slots shared) | 52.7 M cells | 2,189 s (lock wait included) | – | includes 1 unneeded solve (A1) |
| 2026-11-26 | dd11: `tools/check_all.py --quick` (host glacier, 4 slots shared) | branch dd11-start | 1,157 s (lock wait excluded) | – | PASS |
| 2026-11-26 | k-ambiguity: copy scan032 + scan060 (16 GB) into the run root (host nash, 1 slot) | 1678312253 | 55 s | – | |
| 2026-11-26 | k-ambiguity: `maturin develop --release` of the branch (host nash, 8 slots; second, package-level build not timed) | branch k-ambiguity | 356 s | 1.5 GB | |
| 2026-11-26 | k-ambiguity: rang-core flag, E2-N first-pass calibrator strategy (host nash, 4 slots, RAYON 4) | scan060.ms, 30,044 rows | 184 s | 3.3 GB | |
| 2026-11-26 | k-ambiguity: rang-core calibrate, K alone, key off / on, arrays captured (host nash, 2 slots, RAYON 2) | scan060.ms | 180 s / 170 s | 2.6 / 2.1 GB | 21 iterations, one interval |
| 2026-11-26 | k-ambiguity: `ka_probe.py` (five K re-solves of one interval) (host nash, 1 slot) | captured arrays | 69 s / 70 s | 1.6 GB | |
| 2026-11-26 | k-ambiguity: `ka_raw.py` over all 20 scans, each copied, read, deleted (host nash, 1 slot) | block 1678312253 | 128 s | 0.7 GB | scan 60 alone 5 s |
| 2026-11-26 | k-ambiguity: `tools/check_all.py --quick` (host glacier, 4 slots shared), three runs | branch k-ambiguity | 640 s FAIL (bare venv), 323 s FAIL (ruff format, one test), 71 s PASS (lock wait excluded) | – | |
| 2026-11-25 | OpenPBS master `cd7ab5ed` image build (`tools/oracles/multinode/cluster/Containerfile.pbs`, podman, host nash) | source build on Debian 13 | 403 s | – | shared 4 slots 8 GB, nice 19; v23.06.06 failed to compile on Python 3.13 (`eval.h`), not timed |
| 2026-11-25 | maturin develop --release, extension for multinode-2 (host nash) | `core/py`, branch `multinode-2` (core equal to main `cd6cf276`) | 383 s | – | shared 4 slots 8 GB, `CARGO_BUILD_JOBS=4`, nice 19 |
| 2026-11-26 | multinode-2 F arms on rootless-podman clusters, host nash (`tools/oracles/multinode/cluster_points.sh`), flag / calibrate / apply: O (main `cd6cf276`, login container, 4 threads) / Sl2 / Sl4T / SlKill / SlNode (Slurm 24.11) / Pb2 / PbKill (OpenPBS) | public fixture scan 9 | O 3.3 / 2.5 / 2.1 s; Sl2 10.1 / 6.5 / 3.8 s; Sl4T 6.5 / 8.8 / 5.7 s; SlKill 68.4 / 71.6 / 7.4 s; SlNode 67.9 / 68.9 / 52.0 s; Pb2 9.4 / 9.3 / 7.0 s; PbKill 69.3 / 74.1 / 9.4 s | – | walls include the array submission and job start; kill and node arms pay the 60 s lease per stage that lost a task; all bit-identical to O (research/multinode-2.md section 6) |
| 2026-11-26 | multinode-2 W points on rootless-podman clusters, host nash, flag / calibrate / apply: O (main, 4 threads, login container) / I (inline, 2 threads, 2 GB) / Sl1, Sl2, Sl4 (Slurm array, N x 2 threads, nodes of 2 CPUs 6 GB) / Pb4 (OpenPBS, 4 x 2) | W3's `w3.ms` (fresh copy per arm) | O 493.3 / 746.9 / 187.0 s; I 924.3 / 1329.4 / 166.1 s; Sl1 1328.7 / 1335.8 / 162.8 s; Sl2 495.2 / 704.3 / 119.9 s; Sl4 295.0 / 408.0 / 113.5 s; Pb4 307.3 / 401.8 / 114.8 s | – | shared tickets sized to the containers' caps (O, I 5 slots 18 GB; Sl1 6/22, Sl2 8/28, Sl4 and Pb4 12/40), nice 19, one repeat, provisional; workers' CPU-seconds 4,010-4,079 at every N; all bit-identical to O |
| 2026-11-26 | k-ambiguity-2: `ka_scan.py` over 220 per-scan MSs of nine DL4s blocks + E2-N's MS (2.9 TB; 512 channels, large MSs row-sampled) (host nash, two runners × 3 workers, 1 slot each, shared) | dl2-data, e2n.ms | 12,351 s | – | 1 MS/min on 30 GB scans; 218 GB target scans 40-60 min each even sampled |
| 2026-11-26 | k-ambiguity-2: `ka_scan.py` on E2-A's MS (host glacier, 1 slot) | e2a.ms, 195 GB | 4,200 s (lock wait included) | – | |
| 2026-11-23 | uhf-11 P1: Tricolour 0.2.1 (`rang-tricolour_0.2.1-e1.sif`, `-nw 4`) and `rang-core flag` 0.4.0 (`processes: 4`) with CARACal's `firstpass_UHF.yaml` | 1735892129 scans 3 and 1 (1.7, 8.8 GB, 1k ch), 1611426666 scan 4 (7.6 GB, 4k ch) | Tricolour 311, 609, 615 s; rang 231, 362, 322 s; copies 2-88 s | – | host nash, `--slots 4 --mem 24`, load from other jobs; three earlier attempts failed in setup (read-only copies, no casacore in the venv) before any teacher finished |
| 2026-11-23 | uhf-11: `check_all.py --quick` (Windows workstation) | branch uhf-11 | 904 s (lock wait excluded) | – | FAIL: research index entry missing for uhf-11.md, fixed in the next commit |
| 2026-11-26 | uhf-s-fetch: uv venv, katdal 0.23 + katsdptelstate 1.0.0 + python-casacore 3.8.1 (host nash) | public PyPI | 20 s | – | setuptools < 81 added after (katdal imports pkg_resources) |
| 2026-11-26 | uhf-s-fetch: `uhfs_meta.py`, four RDBs over the network (host nash, 1 slot shared, nice 19) | 1737424638, 1740534088, 1729932377, 1690097605 | 53 s | 1.57 GB | RDB opens 7.5-11.6 s each |
| 2026-11-26 | uhf-s-fetch: smoke fetch of 1737424638 scan 0 (host nash, 1 slot shared, 6 workers, 40 MB/s cap) | 1,698 chunks | 103 s | – | 0 bytes: every chunk HTTP 404 (not staged) |
| 2026-11-26 | uhf-s-fetch: `uhfs_stagecheck.py`, S3 listings of four blocks; control on DL2's nine (host nash) | 13 blocks | 2 s each run | – | four blocks 0 objects; control lists objects for all nine |
| 2026-11-26 | uhf-s-fetch: fetch of 1752418159's gate selection (host nash, 1 slot shared, 6 workers, 40 MB/s cap, nice 19) | 16,240 chunks, 10 scans | 6,088 s (243.2 GB, 39.96 MB/s) | – | at the cap; 14 flag chunks lost (404), confirmed by two later passes |
| 2026-11-26 | uhf-s-fetch: `mvftoms.py -f -a` of 1752418159's selection (host nash, 4 slots shared, nice 19) | 736 dumps, 4,096 ch, 63 antennas | 1,766 s | 7.4 GB | 144 % CPU; MS 288.7 GB, 1,437,408 rows |
| 2026-11-26 | uhf-s-fetch: `uhfs_prep_ms.py` on 1752418159 (host nash, 1 slot shared) | 1,437,408 rows | 183 s | 0.29 GB | token check, SIGMA_SPECTRUM removed, FLAG hashes |
| 2026-11-26 | uhf-s-fetch: `sha256sum` of every file of 1752418159.ms (host nash, 1 slot shared, ionice idle) | 288.7 GB, 77 files | 1,988 s | – | 145 MB/s |
| 2026-11-26 | uhf-s-fetch: DATA-state probe on 1752418159 (host nash, 1 slot shared) | 3 fields × 800 rows × 32 ch | 1 s | – | native, unphased (coherence 0.013) |
| 2026-11-26 | uhf-s-fetch: fetch of 1726220298's selection and reserve (host nash, 1 slot shared, 6 workers, 40 MB/s cap) | 35,912 chunks, 24 scans | 12,221 s (488.5 GB, 39.97 MB/s) | – | at the cap; 24 flag chunks lost, confirmed |
| 2026-11-26 | uhf-s-fetch: `mvftoms.py -f -a` of 1726220298's selection (host nash, 4 slots shared) | 22 scans, 4,096 ch, 60 antennas | 3,737 s | 7.3 GB | 102 % CPU; MS 418.4 GB, 2,083,290 rows |
| 2026-11-26 | uhf-s-fetch: prep and `sha256sum` of 1726220298.ms (host nash, 1 slot shared each) | 418.4 GB, 77 files | 683 s; 2,276 s | 0.31 GB | |
| 2026-11-27 | uhf-gate smoke 8.3: `rang-core run` uhf-dev.yaml's shape on A1 small (host nash, 16 slots shared) | A1 small, 64 ch | 111 s | 0.99 GB | every stage done; the DOI 1934-638 catalogue (7,779 components) as the model |
| 2026-11-27 | uhf-gate smoke 8.3: the post chain, 51 steps (host nash, shared bookings per step) | A1 small | about 19 min in all | 0.6 GB (largest) | Tricolour 0.2.1 `firstpass_UHF.yaml` 316 s; QuartiCal qc-selfcal 186 s; every other step < 45 s; four script failures fixed first (uhf-gate.md run log) |
| 2026-11-27 | apptainer pull `quay.io/stimela/tricolour:1.5.0` (host nash) | Stimela cab image | 58 s | – | for the CARACal arm |
| 2026-11-27 | uhf-gate D: `rang-core run uhf-dev.yaml` flag stage (host nash, 16 slots shared, nice 19) | 1752418159.ms, 1,437,408 rows × 4,096 × 4 | 6,216.6 s | – | firstpass_UHF.yaml; flagged 14.8 % → 31.3 %; CARACal arm ran beside it |
| 2026-11-27 | uhf-gate: `bench_predict.py`, rang `core.predict_components` (host nash, 1 slot) | 20 rows × 4,096 ch × 7,779 components | 18.89 s | – | 29.6 ns per element, single-threaded; projects 77 h for D's 294,903 1934-638 rows |
| 2026-11-27 | uhf-gate D CARACal arm: `cp -a` and `sha256sum -c` of 1752418159.ms (host nash, 1 slot each) | 269 GB, 77 files | 837 s; 1,303 s | 16 MB | equal to the receipt |
| 2026-11-26 | dd12: extension build (`maturin develop --release`, worktree venv, host glacier, 8 slots shared) | rang-core with `multiscale_image` | 206 s | – | |
| 2026-11-26 | dd12: O rebuilt by `dd8.insert`; PSF (`fits_image`, 5760², w_I) on O (host glacier, 2 and 4 slots shared) | DD7's B, 52.7 M cells | 223 s; 45 s | – | setup gate pass, PSF peak equal to DD10's |
| 2026-11-26 | dd12: gate M and pilot T, GeMClean multi-scale (5 scales, b 2.54 px) on a 2880² DD residual through `rang._core.multiscale_image` (host glacier, 8 slots shared) | 5,000 components, 155 sub-minor loops | 41.5 s run; 187 s job | – | M1 1.1e-16 |
| 2026-11-26 | dd12: gate R (Q6 cycle-0 residual + Högbom, cycle-1 GS solve) and its A1 rerun of part 1 (host glacier, 8 and 4 slots shared) | 52.7 M cells | 1,137 s (part 1 356 s, solve 773 s); rerun 402 s (3,744 s with lock wait) | – | bitwise |
| 2026-11-26 | dd12: loops on O, 8 slots shared each: MS12 (12 cycles, multi-scale), Q12 (cycles 6-12, Högbom), ATM12 (truth gains, multi-scale), AT12 (truth gains, cycles 6-12) | 52.7 M cells, 2880² facet images | MS12 11,948 s; Q12 8,253 s; ATM12 4,280 s; AT12 2,880 s (lock waits included); GS solve 260-770 s, image 34-50 s, multi-scale 21-45 s, Högbom 185-272 s | – | |
| 2026-11-26 | dd12: spill diagnostic (A2), multi-scale rerun on four saved residuals (host glacier, 4 slots shared) | 2880² | 228 s | – | |
| 2026-11-26 | dd12: `tools/check_all.py --quick` (host glacier, 4 slots shared) | branch dd12-msclean | 813 s (lock wait excluded) | – | PASS |
| 2026-11-26 | dd12: pin-flux diagnostic (A3), zero solves (host glacier, 1 slot shared) | 49 models of 2880² | 5 s | – | |
| 2026-11-27 | predict-par: `predict::tests::bench`, old loop and new kernel at 1 and 8 threads (host glacier, 8 slots shared, DD13 on the other 8) | 256 rows x 4,096 ch x 7,779 point components | old 1 thread 99.18 s (12.16 ns/term); new 1 thread 99.69 s (12.22); new 8 threads 15.52 s (1.90) | – | bitwise equal to the old loop; 105 min with lock wait and build |
| 2026-11-27 | predict-par: `predict::tests::bench`, new kernel at 1, 8, 16 threads (host glacier, all 16 slots shared, otherwise idle) | 256 rows x 4,096 ch x 7,779 point components | 1 thread 60.18 s (7.38 ns/term); 8 threads 13.67 s (1.68); 16 threads 9.08 s (1.11) | – | projected UHF D predict 2.9 h at 16 threads on glacier |
| 2026-11-27 | predict-par: `tools/check_all.py --quick` (host glacier, 4 slots shared), two runs | branch predict-par | 1,218 s; 1,119 s (lock wait excluded) | – | FAIL (bench env names in the variable registry; then ruff format of the new test), both fixed; every other step and the gain-hash gate PASS |
| 2026-11-27 | uhf-gate D: CARACal 8f7bb363 `caracal -c run.yml` (host nash, 16 slots shared, pinned to cores 20-35 from 07:53) | 1752418159.ms, calibrators split (558,558 rows) | 36,129 s, failed | 110 GB | rc 1 in crosscal: secondary K gaincal, MODEL_DATA has no array outside the fcal rows (crystalball); crystalball predict about 7 h |
| 2026-11-27 | uhf-gate: `tools/wheel/build.py` at main 8474b790 (predict-par) (host nash, 16 slots shared) | repo | 329.8 s (maturin) | – | wheel SHA-256 5ea3a37d…f093; 40-row spot check bit-identical to the frozen wheel (8 threads vs 1, 9.6 s) |
| 2026-11-27 | uhf-gate: fresh `cp -a` and `sha256sum -c` of 1752418159.ms for D attempt 2 (host nash, 1 slot each) | 269 GB, 77 files | about 15 min; about 18 min | – | equal to the receipt |
| 2026-11-27 | uhf-gate D attempt 2: `rang-core run` flag stage (host nash, 32 slots shared, nice 19) | 1752418159.ms (fresh copy) | 4,889.8 s | – | against 6,216.6 s in attempt 1 beside CARACal |
| 2026-11-27 | uhf-gate D attempt 2: calibrate's model step, wheel 5ea3a37d (predict-par), `RAYON_NUM_THREADS=32` (host nash) | 294,903 1934-638 rows × 4,096 ch × 7,779 components | about 2.8 h (19:05-21:55 SAST): MODEL_DATA column init about 18 min on one thread, then the threaded predict about 2.4 h at about 32 cores | – | from the process IO log (`D/R/model-watch.log`, 10 min resolution); first K table 22:50, 13,551 s after calibrate started; inside the 3.0-5.9 h projection's low side |
| 2026-11-28 | uhf-gate D CARACal r2 (`-sw prep`, prep.clearcal addmodel; host nash, 12 slots shared) | 1752418159-cal.ms | 5:44:14, failed | – | same crosscal secondary K failure: prep clearcal covers fcal and bpcal only |
| 2026-11-28 | uhf-gate D CARACal r3: CASA 5.8 `clearcal(addmodel=True)` all fields, then `-sw crosscal` (host nash) | 558,558 rows | 6:08:37 | 245 GB | crosscal done (primary K G B, secondary K G F); mostly crystalball; RSS above the 160 GB booking; polcal stopped on otfcal label 1kgb |
| 2026-11-28 | uhf-gate D CARACal r4 (`-sw polcal`, otfcal.label_cal 1gc1; host nash) | 1752418159-cal.ms | 1:29:20 | 9.7 GB | rc 0; 1pcal.Kcrs, Xf, Df, Gpol1 and callib written |
| 2026-11-28 | uhf-gate D attempt 2: `rang-core run` calibrate, apply, image stages (host nash, 32 slots shared) | 1752418159.ms | 38,990.9 s; 2,990.7 s; 28,105.2 s | – | selfcal running from 2026-11-29 ~00:30 |
| 2026-11-29 | uhf-gate D attempt 2: `rang-core run uhf-dev.yaml` whole (host nash, 32 slots shared, RAYON 32, nice 19; wheel 5ea3a37d) | 1752418159.ms, 1,437,408 rows × 4,096 × 4 | 182,501 s (flag 4,890, calibrate 38,991, apply 2,991, image 28,105, selfcal 107,331) | 67.0 GB | rc 0; selfcal is 59 % of the wall; shared host, indicative |
| 2026-11-27 | sband-gate: `mvftoms.py --scans` development half of S0 1747682474, then prep (host nash, 2 slots shared, nice 19) | 7 scans, 639 dumps, 4,096 ch, 1,056,267 rows, 212.1 GB | 1,615 s (121 % CPU, 5.96 GB peak); prep 111 s | – | prep waited about an hour in the lock queue |
| 2026-11-27 | sband-gate: `mvftoms.py --scans` development half of S1 1680455600, then prep (host nash, 2 slots shared, nice 19) | 7 scans, 333 dumps, 4,096 ch, 531,468 rows, 106.7 GB | 730 s (133 % CPU, 5.64 GB peak); prep 56 s | – | |
| 2026-11-27 | sband-gate: `tools/check_all.py --quick` (host Windows workstation, 4 slots shared), three runs | branch sband-gate | 1,263 s; about 1,200 s; 1,564 s (lock wait excluded) | – | FAIL (stale docs/cli.md), then PASS, then PASS after merging origin/main |
| 2026-11-27 | dd13: extension build into the worktree venv (`check_all.py -- --only ext-build`, host glacier, 8 slots shared) | rang-core 0.4.0 | 240 s (lock wait excluded) | – | PASS |
| 2026-11-27 | dd13: O rebuilt by `dd8.insert`; setup gate; PSF (`fits_image`, 5760², w_I) on O (host glacier, 2, 1 and 4 slots shared) | DD7's B, 52.7 M cells | 212 s; 1 s; 35 s | – | setup gate pass, PSF peak equal to DD10's |
| 2026-11-27 | dd13: gate R13 (Q12 cycle-11 image + Högbom, cycle-12 GS solve on DD12's M₁₂; host glacier, 8 slots shared) and gate UV (2 slots) | 52.7 M cells | 894 s (part 1 248 s, solve 639 s); gate UV 9 s | – | R13 bitwise; UV fail (1.8 % of the weight below 1,074 λ) |
| 2026-11-27 | dd13: loops on O, 8 slots shared each, two lanes: QA12 (stopped at 6), SA12, QP12 (12 cycles), ATP12 (truth gains, 12 cycles), ATa3, ATp3 (3 cycles) | 52.7 M cells, 2880² facet images | QA12 5,529 s; SA12 11,715 s; QP12 10,967 s; ATP12 5,044 s; ATa3 3,400 s; ATp3 3,365 s (lock waits included); GS solve 520-800 s, image 30-60 s, Högbom 200-300 s | – | |
| 2026-11-27 | dd13: diagnostic D (zero solves) and score (host glacier, 2 and 1 slots shared) | 16 gain sets | 10 s; 2 s | – | |
| 2026-11-27 | dd13: real PSF (`fits_image`, 5760², 4 slots) and real loop R-QP12, 12 cycles (8 slots shared) | DD7's real subset, 145 baselines flagged | 35 s; 11,235 s | – | lifts, tames d3 |
| 2026-11-27 | dd13: `tools/check_all.py --quick` (host glacier, 4 slots shared) | branch dd13-absorb | 738 s (lock wait excluded) | – | PASS |
| 2026-11-27 | dd14: beam rule, apertures, DD8's O rebuilt (gate GB 1), OB build (GB 2-3), PSF, gate R14 (host glacier, 1-4 slots shared) | DD7's B, 52.7 M cells | 1 s; 7 s; 238 s; 96 s; 37 s; 112 s | – | all gates pass, R14 bitwise |
| 2026-11-27 | dd14: loops on OB, 8 slots shared each, two lanes: Q12, QP12, QPN12 (12 cycles), AT12, ATP12 (truth gains), AX (one solve) | 52.7 M cells, 2880² facet images | Q12 15,164 s; QP12 10,841 s; QPN12 12,359 s; AT12 5,971 s; ATP12 4,170 s; AX 694 s (lock waits included) | – | 50 solves |
| 2026-11-28 | dd14: score (zero solves; host glacier, 2 slots shared) | 15 gain sets, 15 models | 6 s (first run rc=1, A2 path fix; second 6 s) | – | |
| 2026-11-28 | dd15: DD14's beam, apertures, O rebuild, OB build and PSF with gate GB15 (2 slots shared); gate R15 a-c, three image + Högbom reproductions (4 slots shared; host glacier) | DD7's B, 52.7 M cells | 398 s; 702 s | – | GB15 bitwise, R15 bitwise |
| 2026-11-28 | dd15: loops, 6 slots shared each, two lanes: ATG12 (truth gains), QPG12 on OB and QPG12-O on O (12 cycles, cycles 0-1 and cycle-2 solve reused) | 52.7 M cells, 2880² facet images | ATG12 4,874 s; QPG12 12,000 s (stage-stop wait included); QPG12-O 12,266 s (lock waits included) | – | 28 solves |
| 2026-11-28 | dd15: score (zero solves; 2 slots shared) | 14 gain sets, 21 models | 4 s | – | out |
| 2026-11-28 | gemclean-memlimit: `rang-core selfcal`, D's config, default 8 GiB, B0 main / B1 branch (8 slots shared; host glacier) | E2 pilot held-out copy, 823,500 rows x 256 ch | 889 s / 963 s | 7.52 GiB (GeMClean) | byte-identical; `research/gemclean-memlimit.md` |
| 2026-11-28 | gemclean-memlimit: gemclean round-1 argv, extension, F1-F4 and V1-V5 (8 slots shared; host glacier) | held-out / base pilot, 2048²-4096² | 39-194 s per image | 5.06-10.64 GiB | gate Q; R1 refusal 17 s |
| 2026-11-28 | gemclean-memlimit: extension builds (`maturin develop --release`, 8 slots; host glacier) | repo | 229-297 s | – | three builds |
| 2026-11-28 | gc-mosaic: katdal 0.24 `mvftoms.py -f -a --chanbin 8`, streamed from the archive (outside the lock, nice 19; host nash) | SARAO 1658556374, 404 GB MVF, 4,096 -> 512 ch | 3,040 s | – | MS 88 GB; `research/gc-mosaic-tutorial.md` |
| 2026-11-28 | gc-mosaic: `maturin build --release` of the branch (8 slots; host nash) | repo | 384 s | 1.44 GiB | |
| 2026-11-28 | gc-mosaic: `gc_mosaic.py render --downsample 4` (nice 19; host nash) | SARAO's released GC Stokes I mosaic, 10,121 x 10,527 | 16 s | 1.96 GiB | |
| 2026-11-29 | gc-mosaic: `rang-core run` rcw41.yaml, flag + 1GC + 16 images (7 slots, 96 GB booked; GeMClean -j 16; host nash) | SARAO 1658556374, 88 GB MS, 512 ch | 31,256 s (flag 1,807, calibrate 954, apply 1,271, image 27,099) | 45.9 GiB | rc 0 |
| 2026-11-29 | gc-mosaic: `gc_mosaic.py mosaic --frame galactic` (nice 19; host nash) | 16 images, 12,821 x 8,874 / 14 images, 6,849 x 7,840 | 124 s / 97 s | 4.8 / 3.5 GiB | |
| 2026-11-29 | gc-mosaic: `gc_mosaic.py render` (nice 19; host nash) | the two mosaics above | 53 s / 29 s | 11.0 / 5.3 GiB | |
| 2026-11-28 | gate3c-averaging: E2-N field-3 UVW/FLAG extraction, read-only, nice 19 / ionice -c3 (host nash) | 1,596,004 rows x 1,024 ch | 60 s (+44 s copy) | 2.2 GB | `research/gate3c-averaging.md` P1 |
| 2026-11-28 | gate3c-averaging: P1 prediction (core imaging weights, 2 slots) | E2-N geometry | 131 s | ~17 GB | partly explained |
| 2026-11-28 | gate3c-averaging: P2 gemclean dirty 6144² x 2", -average-channels 1/2/4 (8 threads) | 907,200 rows x 32 ch | 313 / 301 / 307 s | 32.5 GB | predictor met to 6e-4 |
| 2026-11-28 | gate3c-averaging: P2b gemclean multiscale clean 3072², n 1/2 (8 threads) | 907,200 x 32 ch | 128 / 556 s | 15.3 / 16.2 GB | not met (restored) |
| 2026-11-28 | gate3c-averaging: P3 gemclean G / Gdeep / twin dirty, 3072² multiscale, 8 ch joined (8 threads) | 907,200 x 64 ch | 456 / 614 / 55 s | 17.5 GB | G/W1 0.16 % |
| 2026-11-28 | gate3c-averaging: P3 WSClean 3.7 W1 / W2 / Wdeep (`-j 8`, Docker in WSL, ext4 scratch) | 907,200 x 64 ch | 716 / 691 / 1,085 s | – | W1 = W2 |
| 2026-11-28 | gate3c-averaging: simulations (bench simulator, 4 slots) | P2, P2b, P3, twin | 12 / 12 / 77 / 17 s | – | – |
| 2026-11-28 | gate3c-averaging: A4 gemclean Gcap / WSClean Wcap, -niter 13000 (8 threads / `-j 8`) | 907,200 x 64 ch, 3072² | 240 / 430 s | – | Gcap/Wcap 0.17 % |
| 2026-11-28 | gate3c-averaging: guard runs, gemclean dirty 3072² -average-channels 4 with -average-channels-max-loss 0.01 / 0.02 (4 threads) | 907,200 x 32 ch | about 60 s each | – | used 1 / 2 |
| 2026-11-28 | gate3c-averaging: E2-N half-width losses (core weights, 2 slots) | E2-N geometry | about 120 s | ~17 GB | n=2 8.1 % natural, 11.7 % Briggs |
| 2026-11-28 | msv4-m5: copy of inputs (MSs and both writers' stores, 36 trees; 1 slot 2 GB; host glacier) | 1.1 GB | 584 s | – | most of it queued behind an exclusive job; `research/msv4-weights.md` |
| 2026-11-28 | msv4-m5: run 01, W1-W4 (2 slots 4 GB, `RAYON_NUM_THREADS=2`; host glacier) | 13 cases x 2 writers, 5 `complex` solves each | 33 s | – | solve 0.41-0.48 s on the MS, 0.45-0.51 s from a store |
| 2026-11-28 | msv4-m5: read-path probe (1 slot 2 GB; host glacier) | 24 stores, 12 KB-94 MB read | 10 s | – | `Partition.rows()` 5-152 ms, decode 64-92 % of it; `research/msv4-weights.md` section 8 |
| 2026-11-28 | selfcal-io (#49, #50): `selfcal_grid.py base`, the four-correlation E2 pilot (1 slot shared; host glacier) | `cal2.ms` -> 823,500 rows x 256 ch x 4 corr | 38.5 s | – | base for the arms |
| 2026-11-28 | selfcal-io: `rang-core selfcal`, Sp then Sa at solint 120, `average_time`, copy CORRECTED_DATA -> CORRECTED_1GC; main `24572b76` (M) and branch `2cfac23d` (B), one chunk (1) and four chunks (N); heavy lock **shared** 8 slots 24 GB, `RAYON_NUM_THREADS=8`, another task on the host (not a timing) | E2 pilot, 823,500 rows x 256 ch, 4096² | stage M1 715 s, B1 769 s, MN 869 s, BN 655 s; solves M1 62+81, B1 95+61, MN 134+165, BN 87+46 s; copy and stores M1 29.8, MN 49.3, branch 1.0-1.1 s | process tree 7.6-8.2 GB (GeMClean) | identity met, research/selfcal-io.md 4.1 |
| 2026-11-28 | selfcal-io: the same four arms **exclusive** (`heavy_lock.py run --`, each prepared just before; started by the coordinator at 19:10, before 21:00, on the owner's word relayed by the coordinator), `RAYON_NUM_THREADS=8`, host glacier | E2 pilot, 823,500 rows x 256 ch, 4096² | stage TM1 609.5, TB1 585.0, TMN 702.3, TBN 588.4 s; solves TM1 53.7+54.0, TB1 54.7+35.0, TMN 111.4+110.0, TBN 56.8+36.8 s; copy and stores 28.7, 0.9, 34.7, 0.9 s; round-1 apply 23.3, 41.7, 32.6, 54.8 s | rang-core 7.41, 7.29, 5.39, 5.42 GB; tree 7.61 GB | identity met; research/selfcal-io.md 4.2 |
| 2026-11-29 | lock-lend: `tools/check_all.py --quick` (host glacier, 4 slots shared), two runs | branch lock-lend | 997 s (cold worktree: Rust build, extension); 104 s (lock wait excluded) | – | FAIL (stale docs/cli.md), then PASS (422 passed, 37 skipped) |
| 2026-11-29 | ts-p1 protocol 3: `examples/ts_p1_sim.py` tsp1-held2 (dev, regenerated) and tsp1-held3 (4 slots, `--no-lend`, host glacier, shared with another task) | 907,200 rows × 64 ch, 8.5 GB | 51 s, 67 s | – | research/ts-p1.md 16.10 |
| 2026-11-29 | ts-p1 protocol 3: `rang-core lightcurve --size 2048 --scale 2asec`, arm M (`--weights ms`) and U (default), 4 slots `--no-lend`, host glacier, shared | 450 intervals × 64 ch | dev M 224, U 210 s; held3 M 531, U 353 s | 298, 293; 290, 300 MB (receipt) | held3 runs shared with WSClean and the other task |
| 2026-11-29 | ts-p1 protocol 3: `fold_flagrow.sh` (9p copy from D: to WSL ext4, then FLAG \|= FLAG_ROW, optional WEIGHT_SPECTRUM := 1, rang-o-casa 6.7.6.14), 2 slots | 8.5 GB MS | copy 73-418 s, fold 0.3-29 s | – | 4,414,748 and 4,415,574 entries folded |
| 2026-11-29 | ts-p1 protocol 3: WSClean 3.7 `-intervals-out 450` 2048² 2″ `-j 4` (wsclean_intervals.sh, Docker on WSL, ext4), 4 slots `--no-lend` | 450 intervals × 64 ch | dev folded M 650, U 676, unfolded 671 s; held3 M 660, U 408 s | 273-280 MB | shared host |
| 2026-11-29 | ts-p1 protocol 3: `examples/ts_p1_measure.py` with `--wsclean` (snapshots remade in stream, 4 slots, host glacier, shared) | 450 intervals, 2048² | dev M with `--flag-row-ignored` 873 s; held3 U 203 s | – | WSClean FITS read over `\\wsl.localhost` |
| 2026-11-29 | ts-p1-close: `tools/check_all.py --quick` (4 slots shared, host glacier), three runs | branch ts-p1-close | 1307 s (cold worktree), 122 s, 137 s (lock wait excluded) | – | FAIL (ruff format), PASS, PASS |
| 2026-11-29 | dd16: `dd16.py setup` (reuse, H, G0 PSFs, G1 R-Q6 M6 bitwise), heavy lock shared 6 slots 16 GB `--no-lend`, host glacier, another task on the host | real ESO137 subset, 823,500 rows x 64 ch, 2880² | 351 s | – | G0, G1 pass |
| 2026-11-29 | dd16: `dd16.py wslsetup` (two MS copies on WSL ext4, flags written, matched four-correlation copy, G2), 2 slots 6 GB, glacier | same | 74 s | – | G2 pass |
| 2026-11-29 | dd16: R-K12 loop cycles 6-11 (rang GS DD solve cap 500, rule Q images, Högbom), 6 slots 16 GB `--no-lend`, glacier shared | same | 478, 877, 901, 737, 629, 555 s per cycle (cycle 6 solve reused; solves 401-442 s) | – | rang solves used about 14 cores on 6 booked slots |
| 2026-11-29 | dd16: gates G3-G5 (WSClean 3.7 predicts x4, two facet images, rang images), 6 slots 16 GB, glacier | same | 374 s (first two attempts crashed: A1 model columns, h5 overwrite) | – | all pass |
| 2026-11-29 | dd16: WSClean 3.7 per-facet predicts x4 (`-j 2`), 2 slots 6 GB, glacier | same | M6 144 s, M12 254 s | – | |
| 2026-11-29 | dd16: QuartiCal 0.2.7 DD `diag_complex`, 4 directions, 4 x 8 s, cap 500, single-threaded, 2 slots 8 GB `--no-lend`, WSL ext4, glacier shared | same | M6 2,491 s (398 it., conv 0.990); M12 2,751 s (500 it., 0.981) | 8.3 / 8.4 GB | |
| 2026-11-29 | dd16: rang arms (predict, `solve_dd` + one-longer solve, rang facet residual image, m5), 6 slots 16 GB `--no-lend`, glacier shared | same | M6: R 765 s (solve 362), Rj 239 (92), DI 51 (8); M12: R 818 (361), Rj 286 (115), DI 50 (8), Rx 186 (65) | – | |
| 2026-11-29 | dd16: WSClean 3.7 corrupted facet predict + facet residual image (`-j 6`), 6 slots 12 GB, glacier | same | M6 RW 88 s, O 82 s; M12 RW 82 s, O 94 s | – | |
| 2026-11-29 | dd16: `tools/check_all.py --quick` (host glacier, 4 slots shared), two runs | branch dd16-real | 1,171 s (cold worktree: Rust build, extension; FAIL on ruff format of two new files); 96 s (lock wait excluded) | – | FAIL, then PASS (28 passed, 3 skipped on the touched tests) |
| 2026-11-30 | msv4-stages M8: copy of inputs (36 trees; 1 slot 2 GB; host glacier) | 1.1 GB | 6 s | – | `research/msv4-calibrate.md` |
| 2026-11-30 | msv4-stages M8: run 01, K0-K4 (4 slots 8 GB `--no-lend`, `RAYON_NUM_THREADS=4`; host glacier, shared) | 11 cases x (MSv2 + 2 writers), 4 complex terms | 1,115 s | – | calibrate c5 1.4 s MS / 1.5 s store; c6x 25.4 s MS / 25.1 s xradio / 45.8 s xarray-ms; c6x `chunk_rows: 7` 402 s xradio, 227 s xarray-ms |
| 2026-11-30 | msv4-stages M9: apply run 01, A0-A4 (4 slots 8 GB `--no-lend`, `RAYON_NUM_THREADS=4`; host glacier, shared) | 11 cases x (MSv2 + 2 writers), calibrate + apply | 1,509 s | – | chain c5 1.8 s MS / 1.8 s store; c6x 21.0 s MS / 22.5 s xradio / 26.2 s xarray-ms; 2 processes 41.4 s; `chunk_rows: 7` 643 s |
| 2026-11-30 | msv4-stages: `tools/check_all.py --quick` (4 slots shared, host glacier, shared with f8-flagger) | branch msv4-stages | 1,432 s | – | PASS; pytest 526 passed, 55 skipped |
| 2026-11-30 | msv4-stages post hoc: within-time shuffle of the MSv2 kernel (2 slots 4 GB, `RAYON_NUM_THREADS=2`; host glacier) | c5, c8, c6x, 400 solves | 141 s | – | `research/msv4-calibrate.md` section 8 |
| 2026-11-30 | msv4-stages post hoc: xradio 1.3.1 `check_datatree` on M9 chain outputs (WSL, nice 19) | 12 stores | 4 s | – | venv set-up (uv, xradio, s3fs, dask) not timed; venv removed |
| 2026-11-30 | lock-threads: `tools/check_all.py --quick` (glacier, 4 slots shared, cold worktree) | branch lock-threads | 1,251 s (lock wait excluded) | – | FAIL: stale docs/cli.md and an exact WSLENV assertion; both fixed |
| 2026-11-30 | lock-threads: lock, CLI and core tests plus the new file, pytest -n 2, 2 slots 4 GB, glacier | same | 25.9 s; 21.5 s with the thread variables set by hand | – | 132 passed, 4 skipped |
| 2026-11-30 | lock-threads: quick check's test set, pytest -n 4, 4 slots 8 GB, glacier | same | 118.5 s | – | 1 failed (docs/cli.md), fixed |
| 2026-11-30 | msv4-image probe: MSv2 image stage, row-permuted MS against the MS (4 slots `--no-lend`, host glacier, shared) | c1, c5, c8, c11, c13, c6x x 11 arms | ~600 s | - | research/msv4-image.md section 2 |
| 2026-11-30 | msv4-image reader bench: P (rang.msv4 through the extension) and R (zarrs 0.23.14) on two synthetic 1.1 GB bench stores (4 slots `--no-lend`, glacier, shared) | 3 rounds x 2 stores x 2 readers | P 1.94 s / 4.83 s read, R 1.94 s / 2.04 s; stage 17.2 / 21.1 s | P 3.93 / 1.03 GB | medians; zarrs build 70 s at 4 jobs |
| 2026-11-30 | msv4-image gate run 01 (4 slots 8 GB `--no-lend`, `RAYON_NUM_THREADS=4`, glacier, shared) | 11 cases x 2 writers, chain, options, refusals | 1,678 s | - | fail as frozen (two report keys); c6x store image 11.2 s against 3.0 s on the MS |
| 2026-11-30 | msv4-image I5 and post hoc reruns (2-4 slots, glacier) | c5, c6x | ~300 s | - | I5 holds; report keys vary on MSv2 reruns |
| 2026-11-30 | msv4-image: `tools/check_all.py --quick` (4 slots shared, host glacier, shared with F8) | branch msv4-image | 1,002 s | - | PASS; pytest 744 passed, 69 skipped (an earlier run failed: clippy type_complexity, extension locked by the gate run, venv extras missing) |
| 2026-11-30 | msv4-image A2: 5 reruns x 10 arms of the MSv2 image stage on dev MSs c10 and the 64-antenna g.ms (4 slots `--no-lend`, glacier, shared) | 100 runs (c9 refused) | ~25 min | - | every FITS identical; no key beyond section 2's list varies |
| 2026-11-30 | msv4-image gate run 02 (4 slots 8 GB `--no-lend`, `RAYON_NUM_THREADS=4`, glacier, shared) | as run 01 | 1,624 s | - | fail as frozen on `memory_estimate.phase` (c5 unitw) |
| 2026-11-30 | msv4-image gate run 03 after A3 (4 slots 8 GB `--no-lend`, `RAYON_NUM_THREADS=4`, glacier, shared) | as run 01 | 1,640 s | - | pass (xradio), met (xms-auto); I5 re-read ~150 s |
| 2026-11-30 | msv4-image: `tools/check_all.py --quick` after the gemclean report fix (glacier, shared) | branch msv4-image | 738 s | - | PASS; pytest 756 passed; gain-hash gate PASS |
| 2026-11-30 | run-speed H3a: gemclean S3 4,096², 4 ch joined, multiscale, `-nmiter 3 -j 6` (Windows host, shared 6 slots) | main 5191b699 / branch (30 GB cache) | 284.1 s / 222.0 s, 221.4 s | - | 25 FITS identical; minor 127.7 → 69.7 s |
| 2026-11-30 | run-speed: D cut (scans 1-5, 195,300 rows, 4,096 ch) by TaQL from D's MS (nash, 2 lent slots) | python-casacore copy | 130 s | - | rows per scan 31,248 / 31,248 / 29,295 / 74,214 / 29,295 |
| 2026-11-30 | run-speed: `rang-core flag` on the D cut (nash, 6 lent slots) | branch run-speed | 1,230 s | - | CARACal firstpass_UHF |
| 2026-11-30 | `tools/dev_fixtures.py build dev-smoke` (nash, 2 slots 12 GB shared, nice 19, ionice -c3) | UHF run D, 298,809 rows → 256 ch | 511 s (read 160 s) | 3.6 GB | 3.76 GB fixture; host overbooked, I/O at idle class |
| 2026-11-30 | `tools/dev_fixtures.py build dev-img-3k` (nash, as above) | D scan 4, 439,425 rows → 1,024 ch, DATA + CORRECTED_1GC | 2,487 s (read 900 s) | 4.4 GB | 36.3 GB fixture |
| 2026-11-30 | `tools/dev_fixtures.py build dev-cal` (nash, as above) | D calibrator scans, 558,558 rows → 1,024 ch, DATA + MODEL_DATA | 3,306 s (read 1,272 s) | 4.5 GB | 46.1 GB fixture |
| 2026-11-30 | `tools/dev_fixtures.py replay-images` (nash, 1 slot) | D selfcal round 1, 8 dirty + 8 PSF FITS | 24 s | 0.04 GB | 2.6 GB |
| 2026-11-30 | maturin develop --release, origin/main e5bda4e3 (nash, 8 slots 16 GB shared) | dev-fixtures worktree | 380 s | 1.5 GB | for the main arm of tools/dev_bench.py |
| 2026-11-30 | lock-lend-live: `tools/check_all.py --quick` (glacier, shared) | branch lock-lend-live | 1,305 s | - | PASS; gain-hash gate PASS |
| 2026-11-30 | run-speed: `tools/dev_bench.py dev-smoke`, origin/main e74c2919 (glacier, 6 slots shared, `--threads 6`), 2 runs | dev-smoke (298,809 rows, 256 ch): flag, calibrate (no Df), apply, image 1,536², selfcal 1 round | 346.0 s, 344.1 s | - | calibrate 103.3 s ×2; research/run-speed.md 6.5 |
| 2026-11-30 | run-speed: the same on branch run-speed 1df0782d (H2, step 3, P8, H3b, P0) | as above | 315.7 s, 306.0 s | - | every table and FITS byte-identical to main; calibrate 91.5, 84.7 s |
| 2026-11-30 | run-speed: `tools/check_all.py --quick` (glacier, 8 slots shared) | branch run-speed 4aecf1ae | 1,086 s | - | PASS; gain-hash gate PASS |
| 2026-11-30 | copy dev-smoke nash → glacier (ssh tar) | 3.6 GB | ~1,300 s | - | ~2.8 MB/s |
| 2026-11-30 | run-speed P2 D cut: gemclean reference d49144cc (nash, 8 slots lent, `-j 8`) | imgcut, 74,214 rows, 1,024 ch → 8 out, 6,144² multiscale, 2 major cycles | 5,578 s | 60.9 GB | minor 2,148 s, resync 1,613 s |
| 2026-11-30 | run-speed P2 D cut: gemclean P2 791a580d (nash, as above) | as above | 4,210 s | 56.2 GB | minor 1,172 s, resync 1,379 s; within the frozen tolerance (research/run-speed.md 7.2) |
| 2026-11-30 | `tools/dev_bench.py dev-smoke`, main e74c2919 (P5 recurrence), 2 runs (nash, 4 slots 16 GB shared, --threads 4, nice 19) | dev-smoke, run-speed's smoke config | 1,256 s; 1,332 s (flag 169/171, calibrate 339/349, apply 58/60, image 236/234, selfcal 312/348) | 5.4 GB | includes ~135 s of MS hashing; main-1 = main-2 byte for byte |
| 2026-11-30 | same, `RANG_PREDICT_METHOD=direct`, 2 runs (nash, as above) | dev-smoke | 2,196 s; 2,214 s (calibrate 1,208/1,229) | 5.4 GB | only MODEL_DATA differs from main; every table and FITS identical |
| 2026-11-30 | `tools/dev_bench.py dev-smoke` as merged, first attempt (nash, as above) | dev-smoke | flag 169 s, calibrate 366 s (recurrence) / 1,206 s (direct), then Df "no solutions" | 4.4 GB | led to research/df-gauge.md |
| 2026-11-30 | `research/results/df-gauge/d_weights.py` (nash, 8 slots 16 GB shared) | D, J1939-6342 scan 1, 148,428 rows, every 16th channel, lsm predict | 300 s | 13.1 GB | read only |
| 2026-11-30 | dev-smoke flag + calibrate with D's config on branch df-gauge (nash, 4 slots) | dev-smoke, average_time true, Df kept | flag 170 s, calibrate 391 s | 4.7 GB | Df gauge fixed, median SNR 2,556 |
| 2026-11-30 | `maturin develop --release`, v0.4.0 and main 2dcc8e0b, each in its own worktree venv (glacier, 8 slots shared) | rang-core | 228 s; 209 s | - | bench-040; a first try was cut by a power loss |
| 2026-11-30 | `tools/dev_bench.py dev-smoke`, Df back (c9ec2425 on main 2dcc8e0b), 2 runs (glacier, 6 slots shared, `--threads 6`) | dev-smoke, whole calibrate chain, target without F | 248.2 s; 243.8 s (calibrate 79.0/75.6) | - | 0 differences over 635 files; research/run-speed.md 8.1 |
| 2026-11-30 | same, target apply with F (probe, `--keep`, flag+calibrate+apply); and with `calibrate.average_time: false` (glacier, 6 slots shared) | dev-smoke | 154 s; 190 s (calibrate 79.4; 118.5) | - | target 98.5 % flagged both; Gsec scan-3 fault, run-speed.md 8.2 |
| 2026-11-30 | v0.4.0 dev-smoke flag + calibrate with Df (glacier, 6 slots shared, `--threads 6`) | dev-smoke, 8.1 config | flag 58.7 s, calibrate 1,096 s, then Df "no solutions" | - | v0.4.0 has the Df gauge fault |
| 2026-11-30 | `tools/dev_bench.py dev-smoke` (2dcc8e0b's, Df-dropped config), v0.4.0 6d6396ee, 2 runs (glacier, **exclusive**, `--threads 16`) | dev-smoke | 1,280.9 s; 1,294.1 s (flag 35.2/35.0, calibrate 983.0/993.5, apply 20.7/20.6, image 62.5/64.8, selfcal 153.3/154.1) | - | release figure, run-speed.md 8.3; FITS equal run to run |
| 2026-11-30 | same, main 2dcc8e0b (+ tools c9ec2425), 2 runs (glacier, exclusive, `--threads 16`) | dev-smoke | 260.8 s; 234.5 s (flag 34.4/34.8, calibrate 59.3/57.6, apply 25.3/21.1, image 52.7/38.6, selfcal 63.1/57.5) | - | 5.2x on the bench total, 16.9x calibrate; main x2 0 differences |
| 2026-11-30 | `tools/dev_bench.py dev-smoke`, main c7dcb0fd, selfcal copy fused vs separate (probe switch), 2 runs each (glacier, **exclusive**, `--threads 16`) | dev-smoke | fused 226.5 s; 226.1 s (selfcal 40.8/39.2, apply step 13.3/12.3); separate 230.9 s; 233.6 s (selfcal 41.2/40.3, copy 9.3/9.1 + apply 4.9/4.7) | - | identical outputs apart from selfcal/summary.json; run-speed.md 8.4 |
| 2026-11-30 | gsec-scan3 probes: `cal_gain.gaincal` Gsec per scan, 12 solves (glacier, `RAYON_NUM_THREADS=4`, unlocked, seconds each) | dev-smoke field 2, scans 3 and 5 | 0.7-4.5 s per solve | - | research/gsec-scan3.md |
| 2026-11-30 | gsec-scan3: D's flags for field 2, scans 3 and 5, reduced to 256 channels (`dflags.py`, nash, nice 19 / ionice c3, read only) | D 1752418159.ms, 58,590 rows x 4,096 channels | 34 s | - | research/gsec-scan3.md |
| 2026-11-30 | gsec-scan3 arms: flag, calibrate, apply on dev-smoke, full-apply config (glacier, heavy lock 6 slots shared, 6 threads) | dev-smoke | avg16 45/95/30 s; staticall 67/104/32 s | - | staticall: target 22.1 % flagged, against 98.5 % |
| 2026-12-01 | uhf-3b-diag table scripts (k2, kres, xb, xf2, chan, anchors, flip, kcorr, comp, comp2; nash, nice 19 / ionice c3, unlocked, tables and subtables only) | D R/rang-run/calibrate, R/casa/tables | < 30 s each | < 2 GB | research/uhf-3b-diag.md |
| 2026-12-01 | uhf-3b-diag `comp3.py` scorer composite per time, fcal 19 times / gcal 8 times (nash, heavy lock 2 slots 8 GB, `RAYON_NUM_THREADS=2`) | D 1752418159.ms metadata + both arms' tables | 108 s / 48 s | 2.4 GB | reproduces g3b's fcal composite exactly |
| 2026-12-01 | uhf-3b-diag `comp4.py` / `comp5.py` composite variants, 5 fcal + 2 gcal times (nash, heavy lock 2 slots 8 GB) | same | 60 s / 82 s | 4.4 / 4.0 GB | research/uhf-3b-diag.md section 4 |
| 2026-12-01 | uhf-3b-diag `xfchain.py`, 1 xcal time (nash, heavy lock 2 slots 8 GB) | same | 6 s | 1.4 GB | |
| 2026-12-01 | uhf-3b-diag `kleft.py` (tables only; nash, nice 19 / ionice c3, unlocked) | D both arms' K, G, B | 21 s | 1.3 GB | research/uhf-3b-diag.md section 4 |
| 2026-12-01 | p12-gpu-conv `gpu_conv_bench 4096 3 f64` (glacier, heavy lock exclusive, GPU booking; first kernel: the gridder's naive radix DFT) | synthetic 4096² image, shapes 13/89/649 px, 2n beam | 14 s | – | per convolution CPU -j16 0.041-0.049 s (beam 0.106), GPU 0.143-0.155 s (beam 0.265); research/p12-gpu-conv.md section 4 |
| 2026-12-01 | p12-gpu-conv `gpu_conv_bench` 4096 f64, 4096 f32, 6144 f64 (glacier, exclusive, GPU booking; butterfly kernel) | synthetic | 65 s | – | exit 101: 12288² f64 grid refused (storage binding limit); f64 4096 compact figures 1.5-1.9 s not clean (see the rerun) |
| 2026-12-01 | p12-gpu-conv `gpu_conv_bench` 4096 f64 x2, 4096 f32, 6144 f64, 6144 f32, with the alongside-CPU split (glacier, exclusive, GPU booking) | synthetic | 81 s | – | f64 4096 calls contaminated (Ollama held 10.4 GB at the start); the rest in research/p12-gpu-conv.md 4.1 |
| 2026-12-01 | p12-gpu-conv `gpu_conv_bench` 4096 f64 x2 after the card's memory fell below 2 GB (glacier, exclusive, GPU booking) | synthetic | 22 s | – | f64 shapes 0.107-0.132 s, beam 0.194-0.223 s against CPU 0.041-0.043 s, 0.081-0.082 s; research/p12-gpu-conv.md 4.1 |
| 2026-12-01 | p9-selfcal-io `dev_bench.py dev-smoke` (glacier, heavy lock exclusive, `--threads 16`), main / branch default, selfcal stage | dev-smoke copy, 1 round (Sp) | main 38.7, 39.7 s; branch 36.8, 36.1 s (whole bench ~3.8 min per arm) | n/a (Windows) | research/p9-selfcal-io.md 4.2; byte-identical but MODEL_DATA |
| 2026-12-01 | p9-selfcal-io `dev_bench.py dev-smoke-2r` (glacier, exclusive, `--threads 16`), main / branch default, selfcal stage | dev-smoke copy, 2 rounds (Sp, Sa) | main 60.9, 57.6 s; branch 49.4, 50.0 s | n/a (Windows) | research/p9-selfcal-io.md 4.2 |
| 2026-12-01 | p9-selfcal-io `colhash.py` main-table column hashes, 3 MS copies (glacier, heavy lock 2 slots 4 GB) | dev-smoke / dev-smoke-2r copies | < 1 min each | < 1 GB | research/p9-selfcal-io.md 4.1 |
| 2026-12-01 | P10 `p10_bench 4096 4 3` (glacier, exclusive, 16 threads) | synthetic, 4 channels, 4 scales | 33 s | – | research/p10-fourier-minor.md 5.1 |
| 2026-12-01 | P10 `p10_bench 6144 8 2` (glacier, exclusive, 16 threads) | synthetic, 8 channels, 4 scales | 141 s | 28.5 GB (lock meter) | 5.1 |
| 2026-12-01 | P10 `p10_bench diag` 4096 691 px / 6144 86 and 691 px (glacier, shared 16 slots) | one channel, direct sums at 6 pixels | about 1-3 min each | – | 5.2 |
| 2026-12-01 | P10 gemclean S3 4,096² ×4 ch, `-j 16`, main / off ×2 / on ×2 (glacier, exclusive) | s3.ms | 133.3 / 127.0, 126.6 / 94.4, 94.6 s (report wall) | 16.6 / 16.6 / 17.5 GB | 5.3; minor + resync 97.4 / 93.6, 93.2 / 61.1, 60.9 s |
| 2026-12-01 | P10 `dev_bench.py dev-smoke` main / off ×2 / on ×2 (glacier, exclusive, 16 threads) | dev-smoke fixture copy | about 3.7 min per arm (stages 35 + 62 + 21 + 41-50 + 38-41 s) | – | 5.4 |
| 2026-12-01 | P10 maturin develop --release, p10-base and branch venvs (glacier, shared 8 slots) | – | about 6-8 min each | – | |
| 2026-12-01 | P10 selfcal-final control: gemclean dev-smoke final image off / on on one kept MS (glacier, shared 16 slots) | 1,536², 2 ch | about 20 s each | – | 5.4 |
| 2026-12-01 | p9-apply quick check (`tools/check_all.py --quick`, glacier, its own 4-slot hold) | branch p9-apply | 1,013 s | n/a | first run red on ruff format and one new test, fixed |
| 2026-12-01 | p9-apply `dev_bench.py dev-smoke-2r` (glacier, heavy lock exclusive, `--threads 16`), main / branch default / `apply_in_imager`, selfcal stage | dev-smoke copy, 2 rounds (Sp, Sa) | main 48.8 s; default 48.8, 49.3 s; option 47.8, 48.6 s (whole bench ~4 min per arm) | n/a (Windows) | research/p9-selfcal-io.md 6.4; round-1 apply 12.3 -> 11.1 s |
| 2026-12-01 | p9-apply `dev_bench.py dev-smoke` (glacier, exclusive, `--threads 16`), main / `apply_in_imager` | dev-smoke copy, 1 round | ~3.7 min per arm | n/a (Windows) | identical but the build's identity |
| 2026-12-01 | p9-apply `colhash.py`, 3 dev-smoke-2r MS copies (glacier, heavy lock 2 slots 4 GB) | M, O, A copies | < 2 min | < 1 GB | 25 of 25 columns equal |
| 2026-12-01 | P11 cargo build --release --bin gemclean, worktree (glacier, shared 8 slots) | – | 300 s cold, 248 s after a cli.rs edit | – | |
| 2026-12-01 | P11 gemclean S3 `-replay-dump` (-niter 1, -j 8, glacier shared 8 slots) | S3 4,096² × 4 | 44.6 s | – | dump 2.6 GB |
| 2026-12-01 | P11 stage0.py split (glacier, shared 4 slots) | S3 dump | 7-10 s per maxsize | – | |
| 2026-12-01 | P11 gemclean `-replay -nmiter 1` serial, cycle 1 (glacier, exclusive, -j 16) | S3 dump | 23.9 s, 21.7 s (clean 18.5 s) | – | p11 7 |
| 2026-12-01 | P11 4 crop replays at once, 2,560², -j 4 each (glacier, exclusive) | S3 dump crops | 19.6 s, 18.1 s | – | p11 7 |
| 2026-12-01 | P11 16 crop replays at once, 1,536², -j 1 each (glacier, exclusive) | S3 dump crops | 14.4 s, 14.7 s | – | p11 7 |
| 2026-12-01 | P11 post hoc: serial -nmiter 2 (shared 16), cycle-3 serial (exclusive), cycle-3 crops 2×2 and 4×4 (exclusive) | S3 dump | 40 s; 70 s; 41.4 s; 32.3 s | – | p11 7.2 |
| 2026-12-01 | P11 post hoc: serial cycle-1 replay at -j 1, 4, 8, 16 (glacier, exclusive) | S3 dump | 526 s with lock wait; minor + resync 34.5, 17.1, 13.1, 12.4 s | – | p11 7.3 |
| 2026-12-01 | P11 `tools/check_all.py --quick` (glacier, shared 4 slots) | branch | 1,043 s | – | FAIL: research index entry missing; fixed |
| 2026-12-01 | conv-channel-parallel: gemclean `-replay-dump` of S3, main build (glacier, shared 8) | S3 4,096² × 4 | 43.8 s (6 min with lock wait) | – | research/conv-channel-parallel.md 4.1 |
| 2026-12-01 | conv-channel-parallel: S3 replays main against branch 84f69900, 32 runs, cycle 1 at -j 1/4/8/16 and 3 cycles at -j 16, both resync paths (glacier, exclusive) | S3 dump | 16-88 s per run; minor + resync in 4.1's JSON (`v1`) | – | all FITS byte-identical |
| 2026-12-02 | conv-channel-parallel: the same 32 runs, main against branch 8b9f0dea (glacier, exclusive) | S3 dump | cycle 1 -j 16 minor + resync 12.4 / 16.0 s main, 9.8 / 10.5 s branch; 3 cycles 79.2 / 66.7 s (def), 59.0 / 53.0 s (fourier) | – | all FITS byte-identical; research/conv-channel-parallel.md 4.1 |
| 2026-12-01 | conv-channel-parallel: release build of gemclean, per checkout (glacier, shared 8) | core | 3-4.5 min | – | |
| 2026-12-01 | conv-channel-parallel: uv venv + editable install + `maturin develop --release`, per checkout (glacier, shared 8) | – | about 6 min each | – | |
| 2026-12-02 | conv-channel-parallel: dev-smoke whole fixture, main ×2, branch ×2, main/branch with `-multiscale-fourier-resync` (glacier, exclusive, 16 threads) | dev-smoke | 223.2, 223.5, 217.6, 220.7, 216.5, 214.7 s (bench 222.3, 222.6, 216.9, 220.0, 215.9, 214.0 s); image stage 39.4, 39.8, 38.0, 40.1, 37.9, 36.2 s | 2.47-2.57 GB (image report) | branch = main except the two summary.json; research/conv-channel-parallel.md 4.2 |
| 2026-12-02 | conv-channel-parallel: S3 replay 3 cycles -j 16, peak working set, main/branch × def/fourier (glacier, shared 16) | S3 dump | – | 13.70, 15.07, 14.72, 15.97 GB | research/conv-channel-parallel.md 2 |
| 2026-12-02 | conv-channel-parallel: gemclean `-replay` joined Högbom, -nmiter 2, main and branch (glacier, shared 8) | S3 dump | clean 12.2 s each | – | FITS byte-identical; research/conv-channel-parallel.md 4.3 |
| 2026-12-02 | conv-channel-parallel: `tools/check_all.py --quick` (glacier, shared 4) | branch | 926 s | – | FAIL: the new venv lacked ruff and scipy (set-up, not code); Rust steps, gain-hash gate PASS; rerun below |
| 2026-12-02 | conv-channel-parallel: `tools/check_all.py --quick` rerun after installing the full extras (glacier, shared 4) | branch | 323 s | – | PASS |
| 2026-12-02 | find-maxima-parallel: `cargo build --release --bin gemclean`, main (3c39e073) and branch (glacier, shared 16) | core | 198 s main; branch about 3 min | – | |
| 2026-12-02 | find-maxima-parallel: `cargo test --release --lib gemclean::` (glacier, shared 8) | branch | 170 s (build included) | – | 87 passed |
| 2026-12-02 | find-maxima-parallel: gemclean `-replay-dump` of S3, main's build (glacier, shared 8) | S3 MS | 42.2 s | – | 4.1 GB dump |
| 2026-12-02 | find-maxima-parallel: venvs (uv pip, full extras, `maturin develop --release`), branch and main (glacier, shared 16) | worktrees | 208 s, 243 s | – | |
| 2026-12-02 | find-maxima-parallel: S3 replays, 44 runs main/branch × def/fourier, -j 1/4/8/16, 1 and 3 cycles, -auto-mask 5 (glacier, exclusive) | S3 dump | 47 min in all; per run in s3-runs.json (e.g. 3 cycles -j 16 def 78.9-80.6 s main, 76.1-76.8 s branch) | – | 22/22 pairs byte-identical; research/find-maxima-parallel.md 4.1 |
| 2026-12-02 | find-maxima-parallel: dev-smoke whole fixture, main ×2, branch ×2, main/branch with `-multiscale-fourier-resync` (glacier, exclusive, 16 threads) | dev-smoke | 237.4, 224.6, 223.0, 230.7, 219.4, 223.7 s (bench 236.5, 223.9, 222.3, 229.9, 218.7, 223.1 s); image stage 41.1, 39.4, 38.7, 48.1, 36.7, 41.5 s | 2.49-2.76 GB (image report) | branch = main except the two summary.json; research/find-maxima-parallel.md 4.2 |
| 2026-12-02 | find-maxima-parallel: S3 replay 3 cycles -j 16, peak working set, main/branch × def/fourier (glacier, exclusive) | S3 dump | – | 15.08, 16.23, 15.97, 17.12 GB | research/find-maxima-parallel.md 4.1 |
| 2026-12-02 | find-maxima-parallel: `tools/check_all.py --quick` (glacier) | branch | 988 s | – | FAIL: the note was not yet in research/README.md (test_every_note_is_in_the_research_index); Rust steps, gain-hash gate PASS; rerun below |
| 2026-12-02 | find-maxima-parallel: `tools/check_all.py --quick` rerun after indexing the note (glacier) | branch | 102 s | – | PASS |
| 2026-11-30 | uhf-gate H: `rang-core run uhf-heldout.yaml` part 1 (host nash, 28 slots 128 GB `--no-lend`, lent from 09:11 UTC, nice 19; wheel 5ea3a37d) | 1726220298.ms | 60,731 s, rc 1 (flag 7,761, calibrate 48,566, apply 4,393 s until it died) | - | died on EDQUOT (user quota 10,240 GiB) at 13:44:01 SAST; resumed from apply (uhf-gate.md run log); indicative, shared host |
| 2026-11-30 | uhf-gate amendment 4: `cp -a` of D's and H's fetched MS for the oracle branch (host nash, 1 slot each, together) | 269 GB, 390 GB | 9,366 s each, both failed on the quota at 229 and 230 GB | - | about 50 MB/s each; disk at 100 % util, mq-deadline ignores ionice -c3 |
| 2026-11-30 | uhf-gate: A1 oracle branch `oracle-prep-a` (host nash, 1 slot) | A1 small copy | 5,607 s with lock wait | - | copy equals conversion (g2a) |
| 2026-11-30 | uhf-gate D: ws3c-clean, WSClean 3.7 6,144² on CORRECTED_1GC (gate 3c), 16 slots 96 GB shared (host nash) | 1752418159.ms target | 30,705 s | 22 GB | IO-bound for long stretches (oracle copies saturated the disk 11:03-13:39) |
| 2026-11-30 | uhf-gate H: `rang-core run` resume after EDQUOT (host nash, 28 slots 128 GB `--no-lend`, then `heavy_lock.py lend` at 14:30:29 SAST) | 1726220298.ms, apply..selfcal | started 14:30:29 SAST | - | lent from the start; wall time indicative |
| 2026-11-30 | uhf-gate: `tools/check_all.py --quick` (Windows workstation), branch uhf-gate after merging main | worktree | 429 s (lock wait excluded) | - | PASS; first attempt FAIL on a bare .venv (no maturin/pytest/numpy), recreated |
| 2026-11-30 | uhf-gate H oracle branch: Tricolour 0.2.1 `firstpass_UHF.yaml` on the oracle copy (host nash, 16 slots 96 GB critical) | 1726220298.ms copy, every field | 6,160 s (7,681 s with queue) | 49.9 GB | used ~31 cores on 16 booked; peak for future bookings |
| 2026-11-30 | uhf-gate H oracle branch: casa-model on the worktree .venv's single-threaded frozen wheel (host nash, 16 slots) | H 1934-638 rows | 11,568 s, stopped (rc 241) | 0.6 GB | ~1 core; ~77 h projected; rerun under wheel2 (uhf-gate.md) |
| 2026-12-02 | uhf-gate H: `rang-core run` resume, apply..selfcal (host nash, 28 slots 128 GB, lent from 14:30:29 SAST on 2026-11-30) | 1726220298.ms | apply 8,555, image 24,271, selfcal 114,092 s; ended 07:20:52 | 73 GB | rc 0; indicative, shared host |
| 2026-12-02 | uhf-gate H: `e2n_score3b` (host nash, 1 slot, 32 GB booked) | H oracle copy | first call 98 s, rc 1 (E2N_* names not exported); second 1,341 s, rc 0 | 221.5 GB | booking far too small; D's peaked at 75 GB |
| 2026-12-01 | uhf-gate D: serial post chain gate1..final-restore (host nash, critical from 2026-11-30 14:32) | 1752418159.ms | 2026-11-29 20:25 to 2026-12-01 21:14 (49 h) | 128 GB (c3-run) | casa-model 18,791 s at 16 threads; Tricolour peak 50 GB |
| 2026-12-02 | gemclean-mem: F1 4096² f64, `-j 8` before / now; `-j 16` before / now (glacier, exclusive) | held-out pilot | 124 / 118; 94 / 90 s | 7.53 / 7.53; 7.55 / 7.55 GiB | E 7.87, 8.00; research/gemclean-memlimit.md 8.2 |
| 2026-12-02 | gemclean-mem: `rang-core selfcal` B before / now (glacier, exclusive) | held-out pilot | 743 / 664 s | 7.53 / 7.53 GiB | 15 FITS identical; now is the rerun after the reboot |
| 2026-12-02 | gemclean-mem: S3 replay, 3 cycles, `-j 16`, `-memory-limit 12`, before / main / fix (glacier, exclusive) | S3 dump | 92 / 78 / 86 s | 12.81 / 14.19 / 12.01 GiB | fix 14 MiB over where it cannot fit; gemclean-memlimit.md 8.4 |
| 2026-12-02 | gemclean-mem: S3 replays, main / fix, limits 14.5, 16, 18 (glacier, exclusive) | S3 dump | 10 min | 14.78 / 12.38; 15.07 / 13.91; 15.97 / 14.53 GiB | fix clean 3-11 % slower; FITS identical |
| 2026-12-02 | gemclean-mem: S3 byte-identity replays, fix against main, 21 runs (glacier, exclusive) | S3 dump | 14 min | – | 14 fix runs equal 7 main runs |
| 2026-12-02 | gemclean-mem: dev-smoke, main, fix, find-maxima, both resync paths (glacier, exclusive) | dev-smoke | 215-223 s per arm | – | only the two summary.json differ; the 12:41 pass is discarded (old extension) |
| 2026-12-02 | find-maxima-parallel on gemclean-mem: S3 replays, 2 interleaved pairs, both resync paths (glacier, exclusive) | S3 dump | 13 min with the 3 limit runs | 15.08 / 16.23; 15.97 / 17.12 GiB | minor + resync 0.956x / 0.965x; find-maxima-parallel.md 6 |
| 2026-12-02 | gemclean-mem: `tools/check_all.py --quick` (glacier, shared 4) | branch | 982 s | – | PASS |
| 2026-12-02 | find-maxima-parallel on gemclean-mem: `tools/check_all.py --quick` (glacier, shared 4) | branch | 972 s | – | PASS |
| 2026-11-30 | selfcal-strategy `make_cut.py blocks` (python-casacore 3.8.1; nash, 1 slot, shared) | D target rows' FLAG, flag version before selfcal | 198 s | 1.1 GB | chose channels 768-1,791 |
| 2026-11-30 | selfcal-strategy `make_cut.py build` (nash, 1 slot, shared) | 878,850 rows × 1,024 native channels, 58.2 GB written | 1,167 s | 14.6 GB | read D over LVM /home while other jobs ran |
| 2026-11-30 | `tools/wheel/build.py` at 90751014 (nash, 4 slots, `CARGO_BUILD_JOBS=4`, shared) | branch selfcal-strategy | 385 s | - | maturin 381.5 s; not used (P4 copy bug, amendment 2) |
| 2026-11-30 | `cp -a` of the cut, five arm copies (nash, nice 19, ionice -c3, no lock) | 58.2 GB each | 64-257 s each | - | 723 s for all five |
| 2026-11-30 | selfcal-strategy smoke A0: `rang-core run` selfcal (f630776f; nash, in a 6-slot 32 GB hold, shared) | 296,856 rows (first 10 min of each target scan) × 1,024 channels, 512² | 1,516 s | - | +19.4 GB on disk per arm |
| 2026-11-30 | selfcal-strategy smoke A0 + Ac (Ac failed in round 2, the -start-model defect) (nash, shared) | as above | 2,427 s | 23.7 GB | amendment 6 |
| 2026-11-30 | `tools/wheel/build.py` at f630776f (nash, shared) | branch selfcal-strategy | 395 s | 1.8 GB | used by the first smoke only; superseded by amendment 7 |
| 2026-11-30 | selfcal-strategy: `tools/check_all.py --quick` at 6a5fe95f (Windows host, shared) | branch selfcal-strategy | 906 s | - | PASS; pytest 614 passed |
| 2026-12-02 | selfcal-strategy arm A0: `rang-core run` selfcal (830383c2; nash, 6 slots 32 GB, shared) | 878,850 rows × 1,024 channels, 3,072², 2 rounds | 4:17:21 | 27.9 GB | five arms at once on a shared host with changing neighbours: not a clean timing |
| 2026-12-02 | selfcal-strategy arm A3: `rang-core run` selfcal (830383c2; nash, 6 slots 32 GB, shared) | 878,850 rows × 1,024 channels, 3,072², 2 rounds | 2:56:45 | 27.9 GB | five arms at once on a shared host with changing neighbours: not a clean timing |
| 2026-12-02 | selfcal-strategy arm A4: `rang-core run` selfcal (830383c2; nash, 6 slots 32 GB, shared) | 878,850 rows × 1,024 channels, 3,072², 2 rounds | 3:48:24 | 33.7 GB | five arms at once on a shared host with changing neighbours: not a clean timing; above the 32 GB booked |
| 2026-12-02 | selfcal-strategy arm A6: `rang-core run` selfcal (830383c2; nash, 6 slots 32 GB, shared) | 878,850 rows × 1,024 channels, 3,072², 2 rounds | 2:46:33 | 27.9 GB | five arms at once on a shared host with changing neighbours: not a clean timing |
| 2026-12-02 | selfcal-strategy arm Ac: `rang-core run` selfcal (830383c2; nash, 6 slots 32 GB, shared) | 878,850 rows × 1,024 channels, 3,072², 2 rounds | 2:06:14 | 33.7 GB | five arms at once on a shared host with changing neighbours: not a clean timing; above the 32 GB booked |
| 2026-11-30 | `tools/wheel/build.py` at 830383c2 (nash, `CARGO_BUILD_JOBS=6`, shared) | branch selfcal-strategy | 378 s | - | the arms' wheel (maturin step) |
| 2026-12-02 | selfcal-strategy `score.py score`, the single read (nash, 2 slots 24 GB, shared) | five arms, 24 sources | 42 s | 4.2 GB | all four arms fail |
| 2026-12-02 | selfcal-strategy: `tools/check_all.py --quick` of the merge e9967927 (glacier, shared 4) | branch selfcal-strategy | 901 s | - | PASS; pytest 634 passed, 103 skipped; gain-hash gate PASS |
| 2026-12-02 | p10-dsize: copy of dev-img-3k from nash (tar over ssh, nice 19 / ionice -c3; glacier, shared 1) | 36.3 GB | 3,474 s | – | every column equals the manifest |
| 2026-12-02 | p10-dsize: memory probes, gemclean `-multiscale-fourier-resync`, 4 ch out, 2 cycles (glacier, shared; `-j 8`, `-j 16`, `-j 16`) | dev-img-3k first 300 s, 3,072² / 3,072² / 2,048² | 161 / 161 / 59 s | 9.72 / 8.56 / 4.68 GiB | memory only, not arms; p10-fourier-minor.md 7.3 |
| 2026-12-02 | p10-dsize: `tools/check_all.py --quick` (glacier, shared 4) | branch | 180 s | – | PASS; the first run (850 s) failed only on ruff and pytest missing from a hand-made venv |
| 2026-12-02 | p10-dsize: gemclean off / on / off / on (`-multiscale-fourier-resync`; glacier, exclusive, `-j 16`) | dev-img-3k first 300 s, 74,214 rows, 1,024 ch → 4 out, 6,144² multiscale, 2 major cycles, cache 8 GiB | 970 / 815 / 962 / 821 s | 30.3 / 32.6 / 30.3 / 32.6 GiB | minor + resync 574 / 422 / 567 / 425 s; section 4's criteria pass on both pairs (p10-fourier-minor.md 7.5) |
| 2026-12-02 | p10-dsize: `tools/check_all.py --quick` after merging main 2ebdb54b (glacier, shared 4) | branch | 938 s | – | PASS |
| 2026-12-02 | p10-dsize: memory probes at the cache floor, on path, one channel at a time (glacier, shared 8, `-j 8`) | 300 s cut, 8 ch: 3,072² / 2,048²; 4 ch: 3,072² / 2,048² | 341 / 107 / 189 / 71 s | 12.46 / 6.38 / 7.88 / 4.35 GiB | memory only; p10-fourier-minor.md 8 |
| 2026-12-02 | p10-dsize: gemclean off / on / off / on at `-memory-limit 8` (`-multiscale-fourier-resync`; glacier, exclusive, `-j 16`) | 300 s cut, 1,024 ch → 4 out, 6,144² multiscale, 2 major cycles | 1,022 / 900 / 1,029 / 902 s | 24.9 / 26.4 / 24.9 / 26.4 GiB | minor + resync 623 / 507 / 635 / 509 s; section 4's criteria pass on both pairs (8.1) |
| 2026-12-02 | p10-dsize: `tools/check_all.py --quick` after merging main 1036bffd (glacier, shared 4) | branch | 98 s | – | PASS |
| 2026-12-02 | lock-msys: `pytest tests/test_heavy_lock_*.py` (glacier, Windows, no extension built) | branch | 40 s | – | 94 passed, 14 skipped, 2 failed: one needs the extension, one fixture lacked the new mark (fixed, its file then passed); lock-msys.md |
| 2026-12-02 | lock-msys: five lock test files (glacier, WSL) | branch | 34 s | – | 55 passed, 8 skipped |
| 2026-12-02 | lock-msys: 1-slot probes on the live lock (nash, two sessions) | one-core burn | about 12 s per job | – | first session: shell quoting broke the exec-chain case, rerun; exec chain 1.0 cores, orphan 0.0; lock-msys.md |
| 2026-12-02 | lock-msys: `tools/check_all.py --quick` (glacier, shared 4) | branch | 816 s | – | FAIL: hand-made `.venv` without maturin and the dependencies, plus a flaky lend-late test (lock-msys.md) |
| 2026-12-02 | lock-msys: `tools/check_all.py --quick`, venv made by the check (glacier, shared 4) | branch | 421 s | – | PASS |
| 2026-12-02 | sband-run: `tools/wheel/build.py` at 6c4ee849 (host nash, shared 8, nice 19) | rang_core-0.4.0 wheel | 361 s | – | |
| 2026-12-02 | sband-run: smoke 8.1, map, four config checks, token search (host nash, shared 1, nice 19) | S0 and S1 development MSs, metadata only | 16 s | – | PASS |
| 2026-12-02 | sband-run: 8.3 dry run, `sg_chain.sh` 52 steps (host nash, shared 8, 8 GB, nice 19) | relabelled A1 small, 64 ch; S0 / S1 | 909 s / 922 s summed over steps (`run` 71 s each, tricolour 317 s each) | – | S1 includes the stopped `score3b` |
| 2026-12-02 | sband-run: 8.3 held-out rehearsal, `sg_heldout.sh` 12 steps (host nash, shared 8, 8 GB, nice 19) | relabelled A1 scan 23; S0 | 259 s summed over steps | – | |
| 2026-12-02 | sband-run: `tools/check_all.py --quick` (host glacier, shared 4) | branch sband-run | 789 s; 406 s | – | FAIL (empty .venv left by a stopped run), then PASS |
| 2026-12-02 | p10-default: copy of dev-img-3k's first rows from nash (ssh + `head -c`, nice 19 / ionice -c3; glacier) | 3.8 GB of 36.3 | 520 s | – | 300 s cut's columns equal `dsize-cut.json`; selfcal-sensitivity.md 6.5 |
| 2026-12-02 | p10-default: `tools/dev_bench.py dev-smoke --keep` off / on (glacier, shared 16) | dev-smoke | 248 / 234 s | – | reproduces P10's 0.192 / 0.217 Jy |
| 2026-12-02 | p10-default: gemclean final image of dev-smoke's selfcal, about 70 runs (glacier, shared 16, `-j 16`) | 148,428 rows × 256 ch, 1,536², 2 ch out | 16 s each | – | perturbation, tie and diagnostic arms; three arm sets failed on argument parsing and were rerun |
| 2026-12-02 | p10-default: gemclean image stage of dev-smoke, 6 runs (glacier, shared 16, `-j 16`) | as above | 39-50 s each | – | option off, G 7.6e-7 |
| 2026-12-02 | p10-default: gemclean dev-img-3k cut, 6 runs (glacier, shared 16, `-j 16`) | 74,214 rows × 1,024 ch, 3,072², 4 ch out, 2 major cycles | 146-154 s each | – | insensitive |
| 2026-12-02 | p10-default: `rang-core selfcal` on the cut, off / on (glacier, shared 16) | one Sp round, 3,072², 4 ch out, 2 major cycles | 334 / 282 s | – | one run each, not a timing; two earlier attempts refused at once (DATA, CORRECTED_1GC missing) |
| 2026-12-03 | p10-default: `tools/check_all.py --quick` (glacier, shared 4) | branch | 1,019 s | – | FAIL: 2 of 645 pytest (a hand-made venv without an extra; stale docs/cli.md), both fixed and passing |
| 2026-12-03 | p10-default: gemclean identity arms, main and branch extension (glacier, shared 16, `-j 16`) | dev-smoke final and image stage, dev-img-3k cut 3,072², S3 4,096² | 6 + 15 runs of 15-153 s | 2.2-16.6 GiB | switched off and Gaussian byte-identical to main; p10-fourier-minor.md 9.1 |
| 2026-12-03 | p10-default: `tools/check_all.py --quick` after the fixes (glacier, shared 4) | branch | 109 s | – | PASS, gain-hash gate included |
| 2026-12-03 | p10-default: `tools/dev_bench.py dev-smoke` with `image.multiscale_fourier_resync: false` / no setting (glacier, shared 16) | dev-smoke | 196 / 205 s of stages | – | FITS, stores, tables and MS byte-identical to main off / on; 5 JSON reports differ (argv, hash) |
| 2026-12-03 | p10-default: gemclean dev-img-3k cut to its own stop, default / off / 4 seeds (glacier, shared 16, `-j 16`) | 3,072², 4 ch out, 4 major cycles, 54.5k components | 243 / 302 / 299-309 s | – | selfcal-sensitivity.md 8.1 |
| 2026-12-03 | dev-smoke-source: `rang-core flag` / `calibrate` / `apply` on dev-smoke (glacier, shared 6 slots, 6 threads) | 298,809 rows × 256 ch | 61 / 95-98 / 30-39 s | – | two flag strategies, seven applies; shared host |
| 2026-12-03 | dev-smoke-source: `rang-core image`, arms A0 to A6 (glacier, shared 6 slots) | 148,428 rows × 256 ch, 1,536², 2 ch out | 52 / 31 / 32 / 66 / 44 / 94 / 88 s | – | shared host, not a timing |
| 2026-12-03 | dev-smoke-source: gemclean of dev-img-3k's 300 s, 1,536² 2 ch out / 3,072² 4 ch out `-nmiter 2` (glacier, shared 6 slots, `-j 6`) | 74,214 rows × 1,024 ch | 70 / 204 s | – | the cut itself 21 s; its copy from nash about 8 min |
| 2026-12-03 | dev-smoke-source: `vis.py`, seven arms against R (glacier, shared 2 slots) | 74,214 rows × 256 ch | 28 s | – | one run |
| 2026-12-03 | dev-smoke-source: Tricolour 0.2.1 `sum_threshold` × 4 in WSL (glacier, shared 2 slots) | 60 baselines × 76 × 256 | 15 s | – | second run, venv made, numba compile included; 0 cells differ from rang |
| 2026-12-03 | dev-smoke-sky: `tools/dev_bench.py dev-smoke-sky --keep` (glacier, shared 6 slots, 6 threads) | 298,809 rows × 256 ch | 486 s (76 / 138 / 44 / 82 / 108 s) | – | shared host, not a timing; two dev-smoke runs beside it for identity |
| 2026-12-03 | dev-smoke-sky: gemclean, 11 arms each of the selfcal final and the image stage (glacier, shared 6 slots, `-j 6`) | 148,428 rows × 256 ch, 1,536², 2 ch out | 64-97 s each | – | `--suffix -again` failed on parsing, rerun |
| 2026-12-03 | dev-smoke-nmiter: `tools/dev_bench.py dev-smoke-sky --keep` with `-nmiter 2` (glacier, shared 6 slots, 6 threads) | 298,809 rows × 256 ch | 63 / 96 / 30 / 39 / 63 s | – | flag / calibrate / apply / image / selfcal; shared host, not a timing |
| 2026-12-03 | dev-smoke-nmiter: gemclean, 22 arms with `-nmiter 2` and 4 at full depth (glacier, shared 6 slots, `-j 6`) | 148,428 rows × 256 ch, 1,536², 2 ch out | about 36 s each / 63 s each | – | |
| 2026-12-03 | memlimit-71: copy of dev-img-3k's first rows from nash and the 300 s cut (glacier, shared 1) | 3.8 GB of 36.3 | about 560 s | – | the cut's columns equal `dsize-cut.json` |
| 2026-12-03 | memlimit-71: gemclean.exe, main / branch, 12 arms (glacier, shared 8, `-j 8`; single runs beside other jobs, not timings) | dev-img-3k cut, 3,072², 4 or 8 ch out, 1-2 major cycles, limits 8-44 | 90-223 / 109-181 s each | 9.4-13.7 / 7.0-11.9 GiB | FITS byte-identical; multiscale-memlimit.md 4 |
| 2026-12-03 | memlimit-71: gemclean.exe, branch, per-loop / Fourier resync (glacier, shared 8, `-j 8`; single runs beside other jobs, not timings) | the same cut, 6,144², 4 ch out, 2 major cycles, limit 20 | 1,238 / 1,422 s | 18.1 / 18.1 GiB | FITS equal p10's archived main arms (24.9 / 26.4 GiB) |
| 2026-12-03 | memlimit-71: `tools/dev_bench.py dev-smoke`, main / branch extension (glacier, shared 8, `--threads 8`; single runs, not timings) | flag, calibrate, apply, image, selfcal | 269 / 264 s | image 2.28 / 1.90 GiB | 5 JSON reports differ, everything else byte-identical |
| 2026-12-03 | p10-default after #71: `tools/check_all.py --quick` (glacier, shared 4) | branch at the merge | 943 s | – | PASS, gain-hash gate included |
| 2026-12-03 | p10-default after #71: copy of dev-img-3k's first rows from nash and the 300 s cut (glacier, shared 1-2) | 3.8 GB of 36.3 | 412 + 21 s | – | the cut's columns equal `dsize-cut.json` |
| 2026-12-03 | p10-default after #71: `tools/dev_bench.py dev-smoke`, main / main with the option / branch off / branch default (glacier, shared 8, `--threads 8`) | flag, calibrate, apply, image, selfcal | 311 / 278 / 315 / 303 s of stages | – | two pairs, 5 JSON reports differ in each; p10-fourier-minor.md 9.4 |
| 2026-12-03 | p10-default after #71: gemclean arms through the extension (glacier, shared 8, `-j 8`; S3 shared 4, `-j 4`) | dev-smoke final and image stage, dev-img-3k cut 3,072², S3 4,096² | 21-31 / 50-167 / 136-212 / 166-190 s each | 1.8-12.2 GiB | off and Gaussian byte-identical to main; single runs, not timings |
| 2026-12-03 | p10-default after #71: gemclean.exe, default / off / Gaussian at limits 8 and 44 (glacier, shared 8, `-j 8`) | dev-img-3k cut, 3,072², 4 ch out, 2 major cycles | 143-170 / 178-190 / 169-198 s | 7.0-9.8 GiB | E / M 1.10-1.21 |
| 2026-12-03 | p10-default after #71: gemclean.exe, 8 channels out, main / off / default, limit 24 (glacier, shared 4, `-j 4`) | dev-img-3k cut, 3,072², 2 major cycles | 472 / 498 / 499 s | 14.7 / 14.7 / 15.3 GiB | 4.2 passes; single runs, not timings |
| 2026-12-03 | p10-default after #71: `tools/dev_bench.py dev-smoke-sky`, `-nmiter 2`, off / default (glacier, shared 8, 8 threads) | flag, calibrate, apply, image, selfcal | 235 / 254 s of stages | – | image 1.7e-5 σ at most |
| 2026-12-03 | dd-flux-racs: `ddflux.py arms`, image-domain aperture arms (glacier, shared 2 slots) | 2880² images, 3 imagers, RACS tables | 31 s | – | shared host, not a timing; first run, rerun three times for A1 (once without its arms) and A2, walls not recorded |
| 2026-12-03 | dd-flux-racs: `ddflux.py truth` TP / TF / TR, 12 image-domain Högbom cycles (glacier, shared 2 slots, in sequence) | 2880², 5760² PSF | 2,880 / 307 / 2,552 s | – | shared host, not a timing; TF cleans nothing after cycle 1 |
| 2026-12-03 | p10-default after #71: `tools/check_all.py --quick` after the records (glacier, shared 4) | branch | 195 s | – | PASS, gain-hash gate included |
| 2026-12-03 | p10-default 9.5: gemclean.exe off / on, exclusive, `-j 16` (glacier, 300 s cut) | 6,144² 4 ch limit 44 / 6,144² 4 ch limit 20 / 3,072² 8 ch limit 24 / S3 | 922 / 773; 1,034 / 918; 258 / 196; 126 / 102 s (medians of valid runs) | 18-31 / 15 / 12 GiB | p10-fourier-minor.md 9.6; three off runs invalid by the paging bound |
| 2026-12-03 | p10-default 9.5: copy of dev-img-3k's first rows from nash and the cut, again (glacier, shared 1-2) | 3.8 GB of 36.3 | about 660 s | – | the cut's columns equal `dsize-cut.json` |
| 2026-12-03 | sband-leakage: `tools/check_all.py --quick` (host glacier, shared 4) | branch sband-leakage, amendment 3 alone | 1,471 s | – | PASS |
| 2026-12-03 | sband-a1: held-out scripts on A1 after amendment 4, `sg_a1_rerun.sh` (host nash, one shared hold of 8 slots, 8 GB, nice 19) | relabelled A1 scan 23, 64 ch; S0 / S1, 14 steps each | 380 s / 369 s summed over steps | – | rc 0 throughout; scores not read |
| 2026-12-02 | sband-run: `tools/check_all.py --quick` (host glacier, shared 4), last two runs | branch sband-run | 109 s; 83 s | – | PASS |
| 2026-12-03 | sband-leakage: `tools/check_all.py --quick` (host glacier, shared 4), three runs | branch sband-leakage | 109 s; 145 s; 146 s | – | PASS |
| 2026-12-03 | sband-a1: `tools/check_all.py --quick` (host glacier, shared 4) | branch sband-a1, scripts | 993 s | – | PASS |
| 2026-12-03 | sband-a1: `tools/check_all.py --quick` (host glacier, shared 4) | branch sband-a1, run log and measures note | 101 s | – | PASS |
| 2026-12-03 | sband-heldout-fetch: RDB selection and checks, `sg_refetch.py list` (host glacier, shared 1) | two RDBs, with the katdal venv's install | 26 s | – | metadata only |
| 2026-12-03 | sband-heldout-fetch: download S1 scan 43, `sg_refetch.py fetch`, 4 connections (host glacier) | 818 chunks, 10.05 GB | about 4 min in a lock slot (3.2 MB/s, uncapped in effect) + 1,214 s (7.6 MB/s) | – | second part outside the lock, capped at 8 MB/s; the host was shared |
| 2026-12-03 | sband-heldout-fetch: download S0 scans 17, 35 (host glacier) | 3,264 chunks, 41.55 GB | 569 s + 4,630 s at the 8 MB/s cap | – | paused 08:28-11:30 UTC for P10's runs |
| 2026-12-03 | sband-heldout-fetch: `sg_refetch.py verify`, size, SHA-256, MD5 (host glacier, shared 1) | S1 10.05 GB / S0 41.55 GB | 18 s / 70 s | – | PASS, 4,082 of 4,082; page cache possible |
| 2026-12-03 | sband-heldout-fetch: `tools/check_all.py --quick` (host glacier, shared 4) | branch sband-heldout-fetch, fresh venv | 1,033 s | – | PASS |
| 2026-12-03 | p11-retest: `cargo +1.93 build --release --bin gemclean` (host glacier, shared 8) | fresh worktree | over 3 min | – | not timed on its own |
| 2026-12-03 | p11-retest: `gemclean -replay-dump`, S3, `-j 8` (host glacier, shared 8) | 4 × 4,096², `2n` PSFs | 42 s | – | 2.6 GB of dump |
| 2026-12-03 | p11-retest: `retest.py cycle3`, serial `-nmiter 2` replay and the crops for both cycles (host glacier, shared 16) | S3 dump | 60 s | – | first try failed (Windows file handle, code fixed); second try lost to a relative `python.exe` path |
| 2026-12-03 | p11-retest: one pair, serial then 4 or 16 boxes, `retest.py pair` (host glacier, exclusive, one hold per pair, GPU lock inside) | cycle 1 pairs 25-43 s each, cycle 3 pairs 86-93 s | – | – | 20 pairs, 17:02-17:20; per-run memory and paging in retest-results.json |
| 2026-12-03 | p11-retest: `tools/check_all.py --quick` (host glacier, shared 4) | 829474ac | 852 s | – | PASS |
| 2026-12-02 | gate3c-e2n: wheel build (8 slots) | 655ec0a0 + notes | 340 s | 1.7 GiB | nash, shared |
| 2026-12-02 | gate3c-e2n: copy, hash, flag restore | e2n.ms, 2,229,489 rows | 599 / 47 / 206 s | – | nash, shared |
| 2026-12-02 | gate3c-e2n: `rang-core run` calibrate, apply, selfcal (12 slots) | E2-N native | 50,460 s | 29.6 GiB | selfcal stage 45,062 s; fused copy (nash) |
| 2026-12-02 | gate3c-e2n: imgstate / unit | e2n.ms | 199 / 4 s | – | nash, shared |
| 2026-12-02 | gate3c-e2n: ws-n-dirty (`-j 4`) / d-dirty (12 threads) | 6144², 8 channels out | 423 / 1,259 s | 2.8 / 51.1 GiB | V1 1.132e-6 (nash) |
| 2026-12-02 | gate3c-e2n: score-d-dirty, failed then by hand | - | 1 / 59 s | 2.6 GiB | first run failed on import: no compiled extension in the worktree (nash) |
| 2026-12-02 | gate3c-e2n: G: GeMClean clean, `-niter 10000000` (12 threads) | 6144², 8 channels out | 48,922 s | 61.1 GiB | threshold, 7 cycles; shared host (nash) |
| 2026-12-02 | gate3c-e2n: W2: WSClean 3.7 clean (`-j 8`) | same | 38,880 s | 27.5 GiB | threshold, 7 cycles; shared host (nash) |
| 2026-12-03 | gate3c-e2n: W1: WSClean 3.7 clean (`-j 8`) | same | 42,181 s | 27.5 GiB | threshold, 7 cycles; shared host (nash) |
| 2026-12-03 | gate3c-e2n: score W1 / score W2 / read | - | 143 / 137 / 83 s | 11.3 GiB | nash, shared |
| 2026-12-04 | p10-cache-split: GeMClean traced (temporary build of main 4d6a7e7a), S3, `-multiscale-cache-gb 1`, `-j 16` | 4,096², 4 channels out | 117 s | 9.6 GiB | 3 cycles; glacier, shared 16-slot hold, not a timing |
| 2026-12-04 | p10-cache-split: `cargo build --profile gemclean --bin gemclean` (main, then the traced build) | - | 195 / 188 s | - | glacier, shared 8 slots |
| 2026-12-04 | uhf-gate H: serial post chain c3-flag..final-restore (host nash, normal priority, shared) | 1726220298.ms | 2026-12-02 11:13:56 to 2026-12-04 10:13:29 SAST (47.0 h) | 221.5 GB (score3b) | every step rc 0; casa-model 16,851 s, score3b 1,252 s |
| 2026-12-04 | uhf-gate H: `oracle_equal.py H/R H/oracle/R` (host nash, 2 slots 8 GB, --no-lend) | 142 items | 287 s | 2.1 GB | exit 3: target oracle CLEAN products differ; all else bit-equal or within the rule |
| 2026-12-04 | issue #70: `tools/oracles/ninja/run.sh` run-02 (host glacier, WSL, 3 slots 6 GB shared) | A1 small | 24.9 s total; `ninja run ...:chain` 7.2 s, the four commands by hand 6.4 s, rerun 1.2 s | 405 MB (image) | every gate met; [ninja-recipe.md](ninja-recipe.md) |
| 2026-12-04 | issue #70, pull request #72: `tools/oracles/ninja/run.sh` as in the pull request (`recipes/rang_chain.py`, code `c29cffd0`), Stimela Ninja 0.2.0b1, native backend (host: the contributor's Linux cloud container, 2 cores, 7 GiB; not the STATE host) | A1 small (12,480 rows, 64 channels), `examples/ms-to-image/config.yaml` | 58 s of steps; `ninja run` chain 9.8 s against 1.5 + 1.1 + 0.8 + 4.9 s by hand; second run 1.7 s; failing run 2.3 s, resume 8.0 s, refusal 0.7 s; no `after` at 4 workers 1.2 s (fails, as expected), at 1 worker 9.5 s; the recipe at 4 workers 9.4 s | – | `outputs/ninja-20261204-02` on that host, status 0; not a timing run; [ninja-recipe.md](ninja-recipe.md) section 5.2 |
| 2026-12-04 | issue #70: `maturin develop --release` in a fresh WSL worktree (host glacier, 4 slots 6 GB, CARGO_BUILD_JOBS=4) | – | 180 s | – | build only |
| 2026-12-04 | calwt-48: `e2_convert.py build` LUNO MAIN_0-1, `--chan 2176:2688` (glacier, shared 2 slots) | LUNO zarr, 236,208 rows | 23 s | - | verify: 0 cells differ |
| 2026-12-04 | calwt-48: `rang-core run` calibrate + apply, arms A / U / Wf (glacier, shared 4 slots, `RAYON_NUM_THREADS=4`) | luno-cut.ms (512 ch) | calibrate 541 / 552 / 551 s; apply 26.5 / 35.2 / 28.6 s | - | Wf writes unit weights at apply; Wt (`--force apply`, calwt) 69.6 s |
| 2026-12-04 | calwt-48: CASA 6.7.6.14 `initweights` + `applycal` (O2; WSL docker, shared 2 slots) | luno-cut.ms copy | copy 6.7 s, initweights 1.0 s, applycal 22.4 s | - | wall incl. lock wait 15 min |
| 2026-12-04 | calwt-48: `c48_score.py` (apply-calwt's N) arms A, Wf (glacier, shared 1 slot) | luno-cut.ms | 12.5 / 13.9 s | - | wall incl. lock wait 15-16 min |
| 2026-12-04 | iquv-mem: `cargo build --release --bin gemclean` (main `850df5c7`, then the branch) | fresh worktree | about 8 / 6 min | - | glacier, shared 8 slots; thin LTO link single-threaded |
| 2026-12-04 | iquv-mem: `gemclean` main, small cut (p3 copy, 907k rows × 64 ch, IQUV × 8 joined, 2048², `-j 4`) | 2.8 GB MS | 244.7 s | 9.53 GiB private | glacier, shared 4 slots (`main0`) |
| 2026-12-04 | iquv-mem: `gemclean` branch `3be55f21`, same cut | 2.8 GB MS | 259.0 s | 6.89 GiB private | glacier, shared 4 slots (`br0`) |
| 2026-12-04 | iquv-mem: ABBA main / `3be55f21` / `3be55f21` / main, same cut | 2.8 GB MS | 238.0 / 248.0 / 238.0 / 227.9 s | 9.53 / 6.89 / 6.89 / 9.54 GiB | glacier, exclusive |
| 2026-12-04 | iquv-mem: ABBA main / second commit ×2 / main, same cut | 2.8 GB MS | 232.0 / 231.9 / 232.1 / 229.9 s | 9.53 / 6.89 / 6.89 / 9.52 GiB | glacier, exclusive |
| 2026-12-04 | iquv-mem: G8 identity sweep (`sweep.py`, 21 cases × 3 runs) | tiny MS | about 3 min | - | glacier, shared 2 slots |
| 2026-12-04 | iquv-mem: `cargo test --release` gemclean + wgridder lib tests, `gemclean_memory` | repo | 9.3 s + 36 s run (build several min) | - | glacier, shared 8 slots |
| 2026-12-04 | ts-v-62: `examples/ts_v_sim.py` tsv-dev / tsv-held (4 slots) (host glacier, shared) | 907,200 rows × 64 ch, 8.5 GB | 49 / 43 s | – | research/ts-v-62.md 10 |
| 2026-12-04 | ts-v-62: `rang-core lightcurve --size 1024 --scale 2asec --channels-out 16 --fits`, `--stokes I` / `--stokes V`, arms ms and unit (4 slots `--no-lend`) (host glacier, shared) | 450 intervals × 64 ch, 6 positions | dev ms 62.0 / 70.3 s, unit 66.0 / 69.9 s; held ms 60.2 / 60.4 s, unit 62.4 / 62.9 s | – | V/I 1.00-1.13 |
| 2026-12-04 | ts-v-62: V0, `rang-core lightcurve --no-images --channels-out 16` main / branch on tsv-dev (4 slots) (host glacier) | 450 intervals | 8 / 7 s | – | outputs byte-identical |
| 2026-12-04 | ts-v-62: `fold_flagrow.sh` (9p copy to WSL ext4 + fold, `unit` sets WEIGHT_SPECTRUM := 1), 2 slots (host glacier) | 8.5 GB MS | dev 39 / 49 s, held 35 / 48 s (wall incl. copy) | – | 4,071,011 and 4,090,049 entries folded |
| 2026-12-04 | ts-v-62: WSClean 3.7 `-pol V -intervals-out 450`, 1024² 2″, `-j 4` (Docker on WSL, ext4), arms ms / unit, 4 slots `--no-lend` (host glacier, shared) | 450 snapshots × 64 ch | dev 79 / 67 s; held 66 / 66 s | held 108 / 102 MB | `tools/oracles/ts-v/wsclean_v.sh` |
| 2026-12-04 | ts-v-62: WSClean 3.7 `-pol V -intervals-out 450 -channels-out 16`, 1024² 2″, `-j 4`, arms ms / unit (host glacier, shared) | 7,650 images | dev 609 / 501 s; held 515 / 503 s | held 104 / 103 MB | |
| 2026-12-04 | ts-v-62: `examples/ts_v_measure.py --teeth` with both WSClean sets (FITS over `\\wsl.localhost`), 4 slots (host glacier) | 450 intervals, 7,650 + 450 images | dev 399 / 362 s; held 390 / 365 s | – | |
| 2026-12-05 | mcp-bench-27 (#27): `tools/agent_bench.py reference all --seed 0..9`, 70 runs (prepare, scripted reference through `rang.mcp_tools`, score), one thread, not under the lock (seconds per run; host glacier, shared, busy) | seeded W1-style MSs of 60 to 840 rows; fixture scans for AB-02 | 141 s and 88 s in all (two passes); worst single reference 4.2 s (AB-04 flag) | – | small-input figures, not timings of rang |
| 2026-12-05 | proposals-20: `tools/check_all.py --quick` (host glacier, shared 4) | d82bdc04, research notes only, fresh venv | 1,160 s (lock wait excluded) | – | PASS |
| 2026-12-05 | bf-scope-19: sigpyproc 2.0.0 write and read of five SIGPROC files (`tools/oracles/bf/sigpyproc_dump.py`, isolated venv, host glacier) | 5 files, 6 MB | 5.0 s | – | includes numba import |
| 2026-12-05 | bf-scope-19: `rang.filterbank` read and compare of the same five files (`tools/oracles/bf/compare_filterbank.py`, host glacier) | 5 files, 6 MB | 0.55 s | – | |
| 2026-12-04 | gemclean-57: `sim57 simf512.ms 870 512 10.6 flagged` | simulated 1.75 M rows x 512 ch | 486 s | 70.5 GB | nash, 4 slots; MS 41 GB |
| 2026-12-05 | gemclean-57: gemclean start-up (`-niter 0`, reported options, 8 joined channels, -size 10240), stack HWM build, -j 32 / 72 / 128 | simf512.ms | 2,092 / 2,202 / 2,153 s | 76 GB (j32) | nash, 32 slots, pinned to 32 cores; read 185 s, weights 83 s |
| 2026-12-05 | gemclean-57: gemclean small start-up loop, 105 runs (-j 32..512) | simf-small.ms, -size 512 | 7.5-71 s each | - | nash, 32 slots; stopped early (host oversubscribed) |
| 2026-12-05 | gemclean-57: byte identity main vs branch, reported clean options, -j 8 and default | simf-small.ms, -size 512 | 13.1-14.0 s each | - | nash, 8 slots, 8 cores |
| 2026-12-05 | gemclean-57: `cargo build --release --bin gemclean` (+ sim57 example) | repo | 348 s / 321 s (branch) | - | nash, 8 slots |
| 2026-12-05 | gemclean-57: same start-up run, release + debug assertions + overflow checks, -j 32 | simf512.ms | 2,391 s | - | nash, 32 slots, pinned to 32 cores; build 366 s |
| 2026-12-05 | presto-69: `docker build` of `tools/oracles/presto` (PRESTO v6.4.0 from source, meson `-j 4`), 4 slots (host glacier, WSL Docker) | Ubuntu 24.04 base | 213 s (lock queue 72 min more) | 54 MB (client) | image 1.52 GB; `research/presto-pin-2026-12-05.md` |
| 2026-12-05 | presto-69: PRESTO 6.4.0 upstream test suite (pixi `test` list + `test_presto_python.py`) in `rang-presto:6.4.0`, 4 slots (host glacier) | upstream tests | 96 s pytest | – | 110 passed, 24 skipped, 6 xfailed |
| 2026-12-05 | iquv-mem2-32: WSClean 3.7 `-pol IQUV -join-polarizations -channels-out 8 -join-channels`, 2048² 2″, `-j 4` (host nash, shared, nice 19) | the small cut (907,200 rows × 64 ch) / case Q (E2-N J1331+3030, 139,934 rows × 1,024 ch) | 553 / 1,316 s | 1.40 / 1.41 GB RSS | `research/results/iquv-mem2/q.sh` |
| 2026-12-05 | iquv-mem2-32: GeMClean main `83652bae`, same options, `-j 4`, side by side with the branch (host nash, shared, nice 19) | cut ×3 / case Q ×3 | 657, 608, 604 / 1,972, 1,988, 1,966 s | 7.20 / 7.28 GB RSS | |
| 2026-12-05 | iquv-mem2-32: GeMClean branch, mapped form (P3 `8e8b923d`, P4 `17808bf2`), same (host nash, shared) | cut / case Q | 684, 604 / 2,288, 2,339 s | 3.53, 3.55 / 3.57, 3.25 GB RSS | rejected on wall (1.16-1.18 × on Q) |
| 2026-12-05 | iquv-mem2-32: GeMClean branch, final form `26184cf2`, same (host nash, shared) | cut / case Q | 619 / 2,059 s | 3.53 / 3.25 GB RSS | FITS byte-identical to main |
| 2026-12-05 | iquv-mem2-32: `research/results/iquv-mem/sweep.py` main vs branch, 21 cases × 3 legs, 2 slots (host nash, shared) | G8 tiny MS | 50, 48, 48 s (three branch binaries; from the MS to `sweep.json`) | – | all identical |
| 2026-12-05 | iquv-mem2-32: `cargo build --profile gemclean --bin gemclean` (host nash, 8 slots, nice 19) | – | 321-364 s | – | |
| 2026-12-05 | iquv-mem2-32: GeMClean on the small cut, `-j 4`, main ×4 / branch mapped ×2 / branch final ×2, in two shared 8-slot holds beside other jobs (host glacier) | 907,200 rows × 64 ch, 2048², IQUV × 8 | 250, 191, 281, 347 / 265, 218 / 289, 273 s | 6.89 / 3.44 / 3.44 GiB private | walls not comparable (shared) |
| 2026-12-05 | iquv-mem2-32: `cargo build --release --bin gemclean` in `core/` (host glacier, 8 slots, shared) | – | 313, 346 s | – | |
| 2026-12-05 | racs-66: `racs66.py cells`, crossed aperture cells, RACS-high spectra, sample C (glacier, shared 2 slots) | 2880² images, 3 RACS tables | 71 s | – | shared host, not a timing |
| 2026-12-05 | racs-66: `racs66.py twins` IP / IZ, 24 injected twins, 12 image-domain Högbom cycles (glacier, shared 2 slots, in sequence) | 2880², 5760² PSF | 866 / 694 s | – | shared host, not a timing |
| 2026-12-05 | eso137-showcase: `rang-core flagdata mode=manual` (145 baselines) on a cal2.ms copy | 823,500 rows x 256 ch, 2 corr | 26 s | - | glacier |
| 2026-12-05 | eso137-showcase: `eso137_showcase.py expand` (2 to 4 correlations) | the same | 29 s | - | glacier, shared 2 slots |
| 2026-12-05 | eso137-showcase: `rang-core selfcal`, 3 rounds Sp60/Sp60/Sa60 + final, gemclean 5760² x 1.5″, 4 ch joined, multiscale | pilot4.ms | 4,415 s (each gemclean about 857 s) | 32 GB (gemclean) | glacier, shared 12 slots |
| 2026-12-05 | eso137-showcase: `eso137_showcase.py build-avg` (e2_convert build, 8x channel average) | ESO137 zarr scans 9-11, 1,047,614 rows x 4,096 ch | 1,308 s | 0.9 GB | glacier, shared 1 slot; first build discarded (cross hands with weight 0 flagged) |
| 2026-12-05 | eso137-showcase: `rang-core run` flag (Tricolour + known_rfi meerkat_l), failed attempt 1 | eso137-lband.ms, 512 ch | 664 s; calibrate failed after 13 min | 2.4 GB | glacier, shared 4 slots; K0 98 % flagged (cross hands) |
| 2026-12-05 | eso137-showcase: `rang-core run` DI attempt 2 (flag, original Tricolour widths), stopped after flag | eso137-lband.ms (rebuilt), 512 ch | flag 506 s | - | glacier, shared 4 slots; target 79 % flagged |
| 2026-12-05 | eso137-showcase: `rang-core run` DI attempt 3 (flag with widths / 8, calibrate, apply; K1/G1 60 s) | the same | flag 472 s, calibrate 223 s, apply 124 s (13.7 min) | - | glacier, shared 4 slots |
| 2026-12-05 | eso137-showcase: `rang-core selfcal` on attempt 3 (A), 3 rounds + final, gemclean 4800² x 1.5″, 6 ch joined | the same | 4,916 s (lock wait included: 6,189 s wall) | 32.4 GiB estimate | glacier, shared 12 slots; 15/61 antennas flagged by apply |
| 2026-12-05 | eso137-showcase: calibrate + apply with K1/G1 `inf` | the same | 272 s + 109 s (26.6 min with lock wait) | - | glacier, shared 4 slots; 9 antennas flagged |
| 2026-12-05 | eso137-showcase: flag (Tricolour on the target only) + calibrate + apply, K1/G1 `inf` | the same | 510 s + 224 s + 115 s | - | glacier, shared 4 slots; 1 antenna (dead) flagged |
| 2026-12-05 | eso137-showcase: `rang-core selfcal` final full band (L), 3 rounds + final, gemclean 4800² x 1.5″, 6 ch joined | the same | 6,195 s (133 min wall with lock wait) | 28.9 GiB estimate | glacier, shared 8 slots / 32 GB |
| 2026-12-05 | katbeam-band: `tools/check_all.py --quick` (4 slots, 8 GB; host glacier, shared, busy) | branch diff: 4 test files touched | 1,310 s held (lock wait excluded; about 7,050 s wall with the queue) | – | PASS; pytest 129 passed, 29 skipped; gain-hash gate PASS |
| 2026-12-05 | provenance-check: `tools/provenance_inject.py population` (reference matcher over the 385 notes of 5a58f9d5 and the JSON archives they link, one thread, not under the lock; host glacier, shared, busy) | 3,910 JSON files under `research/results/` | 21 s | – | P = 170 notes |
| 2026-12-05 | provenance-check: `tools/provenance_score.py posthoc` (the checker on the 10 clean and 10 injected held-out copies, as `heldout` runs it; host glacier, shared) | 10 notes, up to 54 archives each | 4.8 s in all, start-up included; slowest single check 1.2 s at the read | – | small-input figure |
| 2026-12-05 | provenance-check: `tools/check_all.py --quick` (host glacier, shared 4) | 80ccb9cb | 1,272 s (lock wait excluded) | – | PASS; later commits change notes, JSON and comments only |
| 2026-12-05 | msv4-5: xradio 1.3.1 `convert_msv2_to_processing_set` on 13 cases (WSL, 1 slot, host glacier, shared) | fixture scans, c6x (12,480 rows), M3 cases | 2.6-8.5 s per case | – | `research/results/msv4-scope/xradio_side.py` |
| 2026-12-05 | msv4-5 run-01: `rang.msv4_convert` MSv2 → store → MSv2 plus checks, 13 cases (2 slots, host glacier, shared) | as above | export 0.28-1.42 s, import 0.32-1.20 s per case (first case 6.4 s with imports); P1 at 2 processes 3.7 s (c5), 7.4 s (c6x) | – | `research/results/msv4-scope/roundtrip.py` |
| 2026-12-05 | msv4-5 X2 attempt 02: xradio `check_datatree`, `open_processing_set` and cell comparison (WSL, 1 slot 8 GB, host glacier) | 13 cases, up to 6.4 M cells | 438 s | – | `xradio_side.py x2` |
| 2026-12-05 | multinode-4: `apptainer build --fakeroot` of `tools/apptainer/rang-core.def` (python:3.12-slim-bookworm, rang-core 0.5.0 from PyPI, distributed, dask-jobqueue; %test run) (host nash, shared, nice 19) | – | 45.8 s (user 89 s) | – | image 107 MB |
| 2026-12-05 | multinode-4: `run.py` case F arms O, Dk2, Dk4T, DkA2, DkKill (flag, calibrate, apply each), 5 slots (host glacier, shared) | public fixture scan 9 | O 6.2 s; Dask arms 15-20 s per arm | – | research/multinode-4.md 3.1 |
| 2026-12-05 | multinode-4: case W, `w3.ms`, O / D1 / D2 / D4 / D8 (Dask LocalCluster, 2 rayon threads per worker), totals (host nash, shared, nice 19) | 40,320 rows x 4,096 ch | 1441 / 2560 / 1427 / 868 / 601 s | largest process 6.9 GB (O), 1.6 GB (D) | research/multinode-4.md 3.4 |
| 2026-12-05 | multinode-4: case W, `w3.ms`, O / D1 / D2 totals (host glacier, shared) | 40,320 rows x 4,096 ch | 623 / 1015 / 595 s | – | D4 not obtained (lock full) |
| 2026-12-05 | multinode-4: `dask_slurm_containers.sh`, podman Slurm 24.11 up + SLURMCluster pytest (host nash, shared) | synthetic MS | 12 min 8 s with lock wait; cluster up ~40 s, pytest 8.4 s | – | |
| 2026-12-05 | calwt-l0-48: `cl48_uhfcut.py` (python-casacore 3.8, `getcolslice`), host nash, 2 slots booked | UHF run D MS, scans 1-5, 512 of 4,096 channels, 720,657 rows | 998 s | 56.1 GiB | RSS far above the 8 GB booked: book 64 GB on a rerun |
| 2026-12-05 | calwt-l0-48: `rang-core run` calibrate + apply, E2-N full-Stokes chain, 8 threads (host nash, shared) | E2-N copy, 2.23 M rows × 1,024 ch | A 3,581 s (cal 2,246, apply 1,328); W `--force all` 3,489 s (1,823, 1,660) | 5.5 GiB | W writes unit weights first; tables byte-identical |
| 2026-12-05 | calwt-l0-48: `rang-core run` calibrate + apply, UHF gate chain, 8 threads (host nash, shared) | UHF cut, 720,657 rows × 512 ch | A 1,112 s (865, 244); W 999 s (739, 257) | 7.8 GiB | |
| 2026-12-05 | calwt-l0-48: gemclean dirty V, `-niter 0`, 4,096², `-j 8` (host nash) | E2-N target / UHF target | 600-610 s / 173-180 s per image | 36.6 / 9.9 GiB | natural and Briggs −0.5, two arms |
| 2026-12-05 | calwt-l0-48: `cl48_score.py` (N), 2 slots (host nash) | E2-N target + J1744−5144 / UHF target + J1609+2641 | 346 / 64 s | 9.5 / 3.9 GiB | |
| 2026-12-05 | calwt-l0-48: `cp -a` E2-N MS (host nash) | 105 GiB | 869 s | – | |
| 2026-12-05 | calinterp-edge: edge diagnosis from the showcase's flag versions (`edge_diag.py`, 1.05 M rows x 512 ch, 4 versions) | ESO137 scans 9-11 metadata + flag versions | 20.7 min incl. lock wait | - | glacier, shared 1 slot / 10 GB |
| 2026-12-05 | calinterp-edge: Tricolour port (`core_flag.flag_rows`), scan 9 averaged 8x, two strategies (`tc_steps.py`) | 98,332 rows x 512 ch | 32.8 s + 32.2 s flagging; 9.9 min wall incl. zarr read and lock wait | - | glacier, shared 4 slots / 14 GB |
| 2026-12-05 | calinterp-edge: CASA 6.7.6.14 `applycal` O1 + O2 (docker in WSL) | C6 prepared.ms, 12,480 rows x 256 ch | 11.4 min wall incl. lock wait and container start | - | glacier, shared 4 slots |
| 2026-12-05 | beam-model-61: urllib HTTP range fetch (`fetch_product`), UHF array average + 8 antennas (host glacier) | 0.93 GB | 225.8 s | – | about 4.1 MB/s; array average alone 45.6 s |
| 2026-12-05 | beam-model-61: the same fetch on nash, L and UHF (1 slot) | 0.93 GB each | 97.5 s, 59.7 s | 1.5 GB | array average 4.2 s, 4.7 s |
| 2026-12-05 | beam-model-61: `beam_compact_measure.py tune` (6 fits × 4 rounds, nash, 2 slots) | L 427 fit ch., UHF 488 | 380 s, 414 s | 0.83 GB | 50-83 s per fit |
| 2026-12-05 | beam-model-61: `fit` (factor 2, λ 1e-3, 4 rounds, nash, 2 slots) | L 635 ch., UHF 712 | 105.7 s, 116.7 s | 0.83 GB | |
| 2026-12-05 | beam-model-61: `score` (held-out read, all arms + 8 antennas, nash) | L 247 ch., UHF 270 | 12.1 s, 8.7 s | 1.27 GB | one 4,096² evaluation on one core 2.18 s |
| 2026-12-05 | tfcrop-8: CASA 6.7.6.14 probe batch d01 (`tfcrop_probe.sh`, 2 arms) (host glacier) | 1,104-plane probe MS, 40 x 256 | 10 s (2.9 s per arm) | 1.0 GB | 1 slot |
| 2026-12-05 | tfcrop-8: template candidate on V8c probes c01-c12 + d01 (`s2.py`-`s7.py`, NumPy) (host glacier) | about 200 groups, 280 M cells | about 10 s per candidate | about 3 GB | 1 slot |
| 2026-12-05 | tfcrop-8: N1 check per candidate (`n1s.py`, NumPy) (host glacier) | V8 b05 N1, 1,104 planes, one arm | about 25 s per candidate | under 1 GB | 1 slot |
| 2026-12-05 | tfcrop-8: CASA 6.7.6.14 probe batches d02, d03, d04 (`tfcrop_probe.sh`, 3 arms each) (host glacier) | 1,104-plane probe MSs, 40 x 256 | 12, 10, 10 s (2.2-2.6 s per arm) | 1.0 GB | 1 slot |
| 2026-12-05 | tfcrop-8: `tools/check_all.py --quick` (host glacier) | worktree, 4 test files | 1,192 s (lock wait excluded) | – | FAIL on ruff format and `git diff --check` only (pytest 75 passed, Rust tests, gain-hash gate passed); fixed, not rerun |
| 2026-12-05 | tfcrop-8: main and branch references on V8 probes b04, b06, b07, b09 (`pf.py`, NumPy) (host glacier) | 13 arms x 1,104 planes x 2 | about 6 min | under 2 GB | 1 slot |
| 2026-12-05 | tfcrop-8: CASA 6.7.6.14 probe batch d05 (`tfcrop_probe.sh`, 3 arms) (host glacier) | 1,104-plane probe MS, 40 x 256 | 17 s | 1.0 GB | 1 slot |
| 2026-12-05 | tfcrop-8: d05 analyses (`d04pp.py`, `bnd.py`, `sc05.py`, `v25.py`, `rules2-4.py`, `p7scan.py`, `p7s.py`, `p7rec.py`; NumPy) (host glacier) | probe planes d02-d05, N1 | 1-10 min each, about 40 min in all (lock wait excluded) | under 3 GB | 1 slot each |
| 2026-12-05 | robust-solve-s0: `examples/f2_measure.py` (F2 Q3 reproduction, all six arms), WSL rang venv, 4 slots (host glacier, shared) | f2sim-v calibrator scans 1, 2, 4 | 302 s | 8.6 GB | exact reproduction |
| 2026-12-05 | robust-solve-s0: `robust_s0.py prep-sim` (shared, T, O flags; two rang solves per scan), 4 slots (host glacier) | 3 scans | 102 s | 7.5 GB | |
| 2026-12-05 | robust-solve-s0: `robust_s0.py qc sim`, QuartiCal 0.2.7 complex G (2, 32), 4 dask threads, 18 solves incl. MS writes (host glacier, shared) | 3 scans, 32/16/16 dumps x 2,048 ch, 32 ant | 611 s (13-74 s per solve) | 4.9 GB | |
| 2026-12-05 | robust-solve-s0: `robust_s0.py prep-luno 1830` (decode, N0/T0, 12 injections with shared and T flags) (host glacier) | 15,400 rows x 2,048 ch | 338 s | 4.4 GB | |
| 2026-12-06 | robust-solve-s0: `robust_s0.py qc luno-1830`, 64 QuartiCal solves (host glacier, shared, 4 slots) | 15,400 rows x 2,048 ch, 56 ant | 7,630 s (85-171 s per solve) | 2.9 GB driver | |
| 2026-12-06 | robust-solve-s0: `robust_s0.py prep-luno 1934` (host glacier) | 41,786 rows x 2,048 ch | 718 s | 11.6 GB | |
| 2026-12-06 | robust-solve-s0: `robust_s0.py qc luno-1934`, 64 QuartiCal solves (host glacier, shared, 4 slots) | 41,786 rows x 2,048 ch | 8,900 s (69-296 s per solve) | 7.7 GB driver | |
| 2026-12-06 | robust-solve-s0: `robust_s0.py score` (host glacier) | 146 gain sets | 39 s | 2.2 GB | |
| 2026-12-06 | robust-solve-s0: `tools/check_all.py --quick` (host glacier, shared, 4 slots, fresh worktree venv) | branch | 1,158 s | – | PASS |
| 2026-12-05 | breizorro-mask: `rang-core mask` against breizorro 0.2.0, four option sets (host glacier, 1 thread) | 4800² MFS image | 1.6-3.2 s; breizorro 4.6-5.6 s with process start | – | the same pixels |
| 2026-12-05 | eso137 masked rerun: build of the MS by the showcase recipe (host glacier, shared 8) | ESO 137-006 L band, 73 GB | 1,164 s | – | `D:/rang/outputs/20261205-eso137-masked` |
| 2026-12-05 | eso137 masked rerun: `rang-core run`, flag, calibrate, apply, selfcal with 6.5 sigma masks (host glacier, shared 8) | as above, 4800², 6 channels, 4 images | 248.7 s, 218.0 s, 99.6 s, 6,898 s (images 1,141, 1,441, 1,515, 2,307 s) | 25.1 GiB peak | negative; `research/eso137-masked-rerun.md` |
| 2026-12-05 | speed-research-2 stage 0: `gemclean` multiscale on the small cut, main, instrumented and traced (host glacier, shared 8) | cal2.ms, 1440², 2 channels | 172-192 s each | – | same bytes in all three |
| 2026-12-06 | speed-research-2 stage 0: `gemclean -auto-mask 4 -auto-threshold 1 -multiscale -multiscale-trace` (host glacier, shared 8) | ESO 137-006 L band, 823,500 rows, 4800², 6 channels | 2,354 s (traced; the trace searches every scale every loop) | 26.6 GiB peak | `D:/rang/outputs/20261205-eso137-masked/diag-automask` |
| 2026-12-06 | speed-research-2 stage 0: the same without the trace, pooled cache (host glacier, shared 8) | as above | 2,291 s; the showcase run took 1,628 s for the same work, so shared-slot wall differs by 40 % between hours | 28.3 GiB peak | `diag-cache5`; same bytes as the row above |
| 2026-12-06 | faster-image: `stage0_bench fft 4800 m 5` (host glacier, exclusive, 8 and 16 threads) | m = 4864, 6480, 9600 | f64/f32 1.82, 1.85, 2.32 (1.79, 1.90, 2.38 at 16) | – | error 1.4-1.8e-7 of the peak |
| 2026-12-06 | faster-image: `gemclean` final image, f64 and `-multiscale-single`, two pairs and a per-loop-resync run (host glacier, shared 8, back to back) | ESO 137-006 L band, 4800², 6 channels | 1,556 and 1,101 s; 1,409 and 908 s; 1,621 s | 26.7 and 21.8 GiB | `research/speed-research-2.md` 4c |
| 2026-12-06 | faster-image: `rang-core run`, apply and selfcal with `-multiscale-single` (host glacier, shared 8) | as above, 4 images | apply 148.8 s, selfcal 3,351 s (images 614, 700, 735, 865 s); baseline selfcal 6,195 s | – | `run-single`, 4d |
| 2026-12-05 | pinpoint-dd: `ppdd.py setup` (copies, flags, GF) (host glacier, shared) | DD16 ESO137 subset, 823,500 rows × 64 ch | 54.8 s | – | GF pass |
| 2026-12-05 | pinpoint-dd: K2 (pinpoint `predict_stokes_i` against `core.predict_components` and the loop's wgridder), 4 slots (host glacier) | 2,000 rows × 64 ch | 11.4 s (13 s step) | – | pass after A1 |
| 2026-12-05 | pinpoint-dd: GeMClean `fit` (2880², 3″, 4 sub-bands, multiscale, `-j 8`), 8 slots 16 GB (host glacier, shared) | img.ms | 251 s | – | |
| 2026-12-05 | pinpoint-dd: pinpoint 0.1.0 (ea38297c) `fit`, 6 regions, 4 slots 8 GB (host glacier) | 4 sub-band images | 17.4 s | – | |
| 2026-12-05 | pinpoint-dd: K3 (pinpoint predict 7.5 s, GeMClean `rt` `-niter 1000` 68 s, refit 13.3 s) (host glacier) | img.ms | 89 s | – | K3 stop fired (A3) |
| 2026-12-05 | pinpoint-dd: K3a, six sources each predicted, imaged by GeMClean `-niter 1000000 -auto-threshold 1` and refitted (host glacier, shared) | img.ms | 5,376 s (GeMClean 1,556, 622, 699, 520, 1,756, 165 s) | GeMClean 5.8-7.5 GB | every run stopped on the component cap |
| 2026-12-05 | pinpoint-dd: `ppdd.py model` (mask, variants, pinpoint predicts, export) (host glacier) | 2,470,500 rows | 57.3 s (predicts 2.7-4.9 s each) | – | |
| 2026-12-05 | pinpoint-dd: oracle O-C (WSClean 3.7 predicts 54 s, residual route, WSClean image 33 s; DD16's QuartiCal gains reused) (host glacier) | same | 113 s | – | GR pass |
| 2026-12-05 | pinpoint-dd: rang arms C, P, Pc, Pcs, Ps, Pk (predict, GS DD solve cap 500, one-longer solve, image), 8 slots 18 GB, `RAYON_NUM_THREADS=8` (host glacier, shared) | same | 984, 1,218, 1,237, 1,219, 1,227, 1,357 s (solves 463, 573, 584, 576, 579, 609 s) | – | C and P ran concurrently with QuartiCal O-P |
| 2026-12-05 | pinpoint-dd: oracle O-P (WSClean predicts 71 s, pinpoint `--mode add` 10 s, QuartiCal 0.2.7 single-threaded cap 500, route) (host glacier, shared) | same | 1,831 s (QuartiCal 1,660 s) | QuartiCal 8.4 GB | conv 0.824 |
| 2026-12-05 | pinpoint-dd: `ppdd.py score` (host glacier) | 8 arms | 33 s | – | |
| 2026-12-06 | cal-avg-flag: `measure.py` ESO 137 scan 11 (N, T, M, WM, 3 seeds x 2 conventions injected, solve; host nash, 8 slots) | ms1_primary MAIN_5 | 3840 s | 49.7 GB | one Tricolour pass: N 222 s native, T 25 s, WM 31 s at 8x |
| 2026-12-06 | cal-avg-flag: `measure.py` E2-N scans 1, 2 (host nash, 8 slots) | e2n-native.ms cut | 1357 s, 1360 s | 15.9 GB | N 79 s, T 9 s, WM 10 s per pass |
| 2026-12-06 | cal-avg-flag: `measure.py` E2-N scans 3, 4 (host nash, 8 slots) | e2n-native.ms cut | 324 s, 325 s | 3.2 GB | N 21 s, T 3 s, WM 3 s per pass |
| 2026-12-06 | cal-avg-flag: `measure.py --no-inject` UHF D scans 2, 3, 5, 10 (host nash, 8 slots) | cal-native.ms cut | 433 s, 204 s, 204 s, 879 s | 19.3, 8.2, 8.2, 38.1 GB | D 10: N 451 s, T 55 s, M 63 s |
| 2026-12-06 | cal-avg-flag: `measure.py --no-inject` ESO 137 scan 9, kernel rerun of section 2 (host nash, 8 slots) | ms1_primary | 659 s | 32.8 GB | |
| 2026-12-05 | cal-avg-flag: `extract.py` UHF D scans 1, 2, 3, 5, 10 into an own MS (host nash) | 427,707 rows | 242.4 s | – | from `cal-native.json` |
| 2026-12-05 | cal-avg-flag: `extract.py` E2-N scans 1-4, 14 (host nash) | 472,750 rows | 71.3 s | – | from `e2n-native.json` |
| 2026-12-05 | cal-avg-flag: `diag.py` exploration runs (host nash) | ESO 9, E2-N 14, D 1 | 193-1594 s | 15-64 GB | section 2; ESO 9 1266 s 40.1 GB, D 1 1594 s 64.1 GB |
| 2026-12-06 | cal-avg-flag: `maturin develop --release --uv` (host nash, 8 slots) | worktree | 354.9 s | – | |
| 2026-12-06 | single-default: `gemclean` on the calibrator, f64, `-multiscale-single`, per-loop resync (host glacier, shared 8, not same-hour) | J1939-6342, scans 9 and 11, 4800², 6 channels | 1,179, 977, 1,190 s | 20.5, 15.6, 20.0 GiB | `hdr-{f64,f32,yard}`, `research/speed-research-2.md` 4e; no ratio claimed |
| 2026-12-06 | mask-scales: `gemclean -fits-mask` with and without `-fits-mask-scales` (host glacier, shared 8, not same-hour) | H4 2048²; ESO 137-006 4800², 6 channels | H4: 155, 16, 12 s (multiscale, scales bounded, Högbom); ESO: 1,265 and 880 s | – | `D:/rang/outputs/20261206-mask-scales`, `research/mask-scales.md` 3 |
| 2026-12-06 | scale-choice: `gemclean` on the flux-bias test bed, f64, default and `-multiscale-exact-scale` (host glacier, shared 4) | DF5-O field D and held-out H, 1024², 16 channels | D 139, 108, 126 s; H 152, 117, 130 s | – | `D:/rang/outputs/20261206-scale-choice`, `research/scale-choice.md` 3 |
| 2026-12-06 | find-maxima-parallel (f32 rebase): `cargo test --release --lib gemclean::` (glacier, shared 8) | branch | 273 s, 314 s (build included) | – | 99 passed; `gemclean::multiscale` 22 passed after the second merge |
| 2026-12-06 | find-maxima-parallel (f32 rebase): `cargo +1.93 build --release --bin gemclean`, branch and main `0333a671` (glacier, shared 8) | core | 285 s, 294 s | – | run from copies in the scratch root |
| 2026-12-06 | find-maxima-parallel (f32 rebase): gemclean `-replay-dump` of S3 (glacier, shared 8) | S3 MS | 43.5 s | – | 4.1 GB dump |
| 2026-12-06 | find-maxima-parallel (f32 rebase): S3 replays, 72 runs main/branch × f32/f64 × default/per-loop resync, -j 1/8/16, 1 and 3 cycles, `-auto-mask 5`, `-fits-mask` with and without `-fits-mask-scales`, `-memory-limit` 14.5 and 20 (glacier, shared 16/8/1) | S3 dump | 89 min of runs; 11-64 s each at -j 16, 3 cycles 36-64 s; the `-fits-mask` runs 263-426 s | – | 36/36 pairs identical; `research/find-maxima-parallel.md` 7, `s3-f32-runs.json` |
| 2026-12-06 | find-maxima-parallel (f32 rebase): `tools/check_all.py --quick` (glacier, shared 4) | branch | 1,500 s; 904 s; 180 s | – | FAIL (the check could not replace a `gemclean.exe` a replay was running), PASS on `6ca3c590`, PASS on `4930a0c2` |
| 2026-12-06 | speed-v050-v060: `tools/wheel/build.py`, v0.5.0 and main (host nash, shared 8 slots, `CARGO_BUILD_JOBS=8`) | checkout | 353 / 386 s | – | v0.5.0 queued on the lock while main built |
| 2026-12-06 | speed-v050-v060: `tools/dev_bench.py dev-smoke`, v0.5.0 × 3 / main × 3 / main `-multiscale-single` / main resync off (host nash, shared 8 slots no-lend, `--threads 8`) | flag, calibrate, apply, image, selfcal | 645 / 562 / 562 / 560 s of stages (medians) | image 2.27 / 1.92 / 1.69 / 1.88 GiB | image 117 / 72 / 70 / 74 s; speed-v050-v060.md |
| 2026-12-06 | speed-v050-v060: `tools/dev_bench.py dev-cal`, v0.5.0 × 2 / main × 2 (host nash, shared 8 slots no-lend, `--threads 8`) | calibrate | 1646-1651 / 1655-1660 s | 5.4 GiB | copy 164 s; hashes equal; third pair stopped |
| 2026-12-06 | speed-v050-v060: `tools/dev_bench.py dev-img-3k`, v0.5.0 × 2 / main × 2 / main `-multiscale-single` (host nash, shared 8 slots no-lend, `--threads 8`) | image, 3,072², 8 ch out | 2131-2152 / 1322-1333 / 1105 s | 25.1 / 21.8 / 17.8 GiB | dirty and PSF byte-identical |
| 2026-12-06 | selfcal-caracal-65: `rang-core selfcal` 2 Sd rounds + final, gemclean 4096² x 2″, 3 ch joined, 16 threads (smoke) | dev-img-3k smoke cut, 74,214 rows | 520 s | 14.2 GB | nash, shared 16 slots, pinned 20-35; engineering |
| 2026-12-06 | selfcal-caracal-65: CARACal sequence, WSClean 3.7 `-use-wgridder` + QuartiCal 0.2.7 L1 (smoke) | the same | 376 s (cold numba cache 500 s; L2 layout 500 s) | 14.2 GB | nash, shared 16 slots; engineering |
| 2026-12-06 | selfcal-caracal-65: CARACal sequence, WSClean 3.7 w-stacking + QuartiCal 0.2.7 L1 (smoke) | the same | 385 s | 14.2 GB | nash, shared 16 slots; engineering |
| 2026-12-06 | selfcal-caracal-65 c1-R: `rang-core selfcal` 2 Sd rounds (solint 120) + final, 16 threads | dev-img-3k cut, 439,425 rows x 1,024 ch | 9,844 s (Sd solves 4,033 + 4,124 s on about 1-1.5 cores, 2 solution intervals; images 378-381 s) | 44.0 GB | nash, tier 2 shared 16 slots, neighbours mean 10.0 cores |
| 2026-12-06 | selfcal-caracal-65 c1-Owg: WSClean 3.7 `-use-wgridder` x 3 + QuartiCal 0.2.7 delay_and_offset x 2 | the same | 2,713 s (images 578-595 s, solves 466-493 s) | 88.9 GB | nash, tier 2, neighbours mean 11.2 |
| 2026-11-28 | F8 quick check (`tools/check_all.py --quick`), first run in a fresh worktree (venv, release extension build) | f8-flagger | 919 s (failed on ruff of then-uncommitted files) | – | glacier, heavy_lock 4 slots |
| 2026-11-28 | F8 quick check, second run (extension built) | f8-flagger at bdf86c65 | 98 s, pass | – | glacier |
| 2026-11-28 | F8 unit tests (`tests/test_f8_net.py`, torch 2.15 CPU) | 12 tests incl. two trainer smokes | 3.9 s without the smokes; smokes 49 s | – | glacier, outside the lock (concurrent with the queued cost split, which had not started) |
| 2026-11-28 | F8 copy of F4-era inputs glacier → nash (`tar | ssh | tar`, ionice -c3 on nash) | F4 calibrator flag cache 471 MB | 108 s (4.4 MB/s) | – | glacier → nash; F7 measured 0.7 MB/s with scp |
| 2026-11-28 | F8 cost split (`examples/f8_cost_split.py`, untrained, level 70), exclusive hold, 4 threads | ESO137 chunk 0 (48,353 rows, 25.3 M cells) | N5 kernel 5.13 s; antenna pass 3.05 s; W3 0.47 s; interpreter network 2.02 / 3.51 / 4.45 s at 8 / 12 / 14 channels; all-baseline planes 44.2 s; whole run 22:35-22:44 SAST incl. 7 min queue | 1.4 GB | glacier; indicative (glacier → nash copy beside it) |
| 2026-11-28 | F8 copy of F4-era inputs glacier → nash, all (`tar | ssh | tar`) | 13.9 GB, 621 files, byte counts verified | about 75 min (2.7-4.4 MB/s) | – | glacier → nash |
| 2026-11-29 | F8 F2 simulations rebuilt (`f2_simulate.py`), 4 slots each | f2sim-v / f2sim-1-3 | 520 s / 1,427 s | 12 GB booked | glacier, heavy_lock shared |
| 2026-11-30 | F8 F4-era validation shards, 4 slots: B target (ESO137 chunk 10, sims), B calibrator (LUNO MAIN_7, sims), A target (set-pool crops) | level 70 / 20 / 70 | 133 s / 215 s / 380 s | 12 GB booked | glacier |
| 2026-12-02 | F8 DL2 pin check (`dl2_teach.py rang 1573212012 --scans 51`), 4 threads | one 2 GB calibrator scan | 105 s | 0.68 GB | nash; flags identical to DL2's label |
| 2026-12-02 | F8 host timing, arm A trainer (`f8_setpool_train.py`), 1,000 steps, F4-era target shards | 12 threads / GPU | 1,135 s / 296 s | 24.1 / 22.4 GB | nash CPU / glacier GPU (WSL, shards on D:); not exclusive, cold page cache |
| 2026-12-02 | F8 host timing, arm B trainer (`f5_train.py --balance-real`), 1,000 steps, F4-era target shards | 12 threads / GPU | 135 s / 177 s | 16.5 / 16.0 GB | nash CPU / glacier GPU (WSL, shards on D:); not exclusive |
| 2026-12-03 | F8 B-target train shards (`f6_shards.py --role train`, level 70, `max_dumps` loader), 8 slots on lent CPU | 12 SARAO scans x 2 realisations (ESO137 and simulation shards were there) | 4,122 s | 27.6 GB (booked 32) | nash, shared; commit a2499372 |
| 2026-12-03 | F8 loader test (`loader-test.sh`), 4 threads | 3 scans, old and new loader, two shards | 310 s old / 161 s new on the cut scan | 44.1 / 11.0 GB | nash, shared, on lent CPU |
| 2026-12-03 | F8 A0-target train shards (`f6_shards.py --role train --setpool --setpool-planes A0`, level 20, `max_dumps` loader), 8 slots | 12 SARAO scans x 2 realisations x 2 crops (the rest was there) | 6,289 s | 25.5 GB (booked 36) | nash, shared; commit 72b71e13 |
| 2026-12-03 | F8 A0-target training, seed 2 (`f8_setpool_train.py`, 30,000 steps, CUDA, shards on D:) | 192 shards | 08:27:58-09:00:42, about 33 min with loading, validation loss 0.0584 | – | glacier GPU (WSL torch 2.15.0+cu132), under gpu_run.py; host otherwise not recorded |
| 2026-12-03 | F8 B-target training, seed 2 (`f5_train.py --balance-real`, 30,000 steps, CUDA, shards on D:) | 86 train and 10 validation shards | 09:55:13-10:27:51, 33 min with loading | 41.1 GB resident (0.93 anonymous, the rest page cache) | glacier GPU (WSL torch 2.15.0+cu132), under gpu_run.py; booked 24 GB |
| 2026-12-03 | F8 A0-target tau (`f6_tau.py`, set-pool path through the interpreter), 8 threads | validation shards, ESO137 chunk 10, 1573212012 scans 111, 113, 115 | 1,525 s | 25.4 GB (booked 48) | nash, shared, through admit.sh; tau -2.5 |
| 2026-12-03 | F8 target screens: A0 G-drop (`f7_gdrop_arms.py`, set-pool interpreter) and R5 (`f8_screen_r.py`) | ESO137 chunk 10 767 s; 1678312253 scans 36/40/44 595/602/602 s; R5 chunk 7 182 s | as listed | 6.8 / 16.4 / 5.8 GB | nash, shared, 8 slots |
| 2026-12-03 | F8 target screens: B tau, G-drop and R5 (kernel path) | tau 481 s; G-drop 96 / 132 / 133 / 135 s; R5 99 s | as listed | 17.0 / 3.3-16.4 / 2.2 GB | nash, shared, 8 slots |
| 2026-12-03 | F8 A-target train shards (set-pool, level 70, `max_dumps` loader), 8 slots | 12 SARAO scans x 2 realisations x 2 crops | 9,297 s | 25.6 GB (booked 36) | nash, shared; commit 72b71e13 |
| 2026-12-03 | F8 S-target train shards (`--subarrays`, level 70, `max_dumps` loader), 8 slots | 12 SARAO scans x 2 realisations | 2,973 s | 27.7 GB (booked 36) | nash, shared; commit 2295a32e |
| 2026-12-03 | F8 calibrator validation shards, A and B, 8 slots | 1573212012 calibrator scans (the LUNO and simulation parts were there) | A 9,637 s, B 3,766 s | 26.4 / 22.4 GB (booked 32) | nash, shared; A by the old loader, B at 2295a32e |
| 2026-12-03 | F8 C-target training, seed 2 (`f5_train.py --balance-real --hidden 12`, 30,000 steps, CUDA) | B-target set, 6,961 weights | 13:36:36-14:07:37, 1,767 s of training, validation loss 0.0313 | – | glacier GPU, under gpu_run.py and gpu_gate.py |
| 2026-12-03 | F8 P-target train shards (`--subarrays --twins`, level 70, `max_dumps` loader), 8 slots | 12 SARAO scans x 2 realisations with twins | 3,694 s | 30.9 GB (booked 64) | nash, shared; commit 2295a32e |
| 2026-12-03 | F8 target training on glacier GPU: S (`--balance-real`) and P (`--balance-real --pairs`), seed 2, 30,000 steps | B-target validation shards, own train sets | S 1,507 s, P 9,719 s of training | – | glacier GPU, gpu_run.py and gpu_gate.py, 44 GB booked |
| 2026-12-03 | F8 target tau and screens for C, A, S, P (`now2.sh`, 8 slots each, one at a time) | as A0 and B | tau C – (chain), A 2,046 s, S 477 s, P 446 s; G-drop 97-1,094 s (A through the interpreter); R5 98-220 s | tau up to 25.5 GB; screens up to 16.4 GB | nash, shared, through admit.sh |
| 2026-12-04 | F8 P-calibrator train shards (`--subarrays --twins`, level 20, reserved LUNO, `max_dumps` loader), 8 slots, out of val-bsp order | 85 SARAO calibrator scans x 2 realisations with twins | 14,723 s | 26.8 GB (booked 64) | nash, shared; commit 7d5efd82 |
| 2026-12-04 | F8 A- and B-calibrator train shards, 8 slots | 85 SARAO calibrator scans x 2 realisations (+ reserved LUNO for B) | A 22:06-09:17 (about 11.2 h), B 09:17-14:03 (about 4.8 h) | – | nash, shared |
| 2026-12-04 | F8 copies nash -> glacier, zstd stream (`zcopy.sh`) | P-calibrator train 150 shards / twins 194 / B-calibrator validation 58 | 6,117 s (90 GB, 14 MB/s on disk) / 6,815 s (107 GB, 15 MB/s) / 1,998 s (26 GB, 13 MB/s) | – | glacier <- nash; plain tar streams beside them 3-4 MB/s; one ssh drop about 15:17-15:19 |
| 2026-12-06 | F8 shard re-hash against nash's sidecars after glacier's crash (`glacier-train-p.sh`, `glacier-train-cal.sh`) | P-calibrator train 223 / twins 214; B-calibrator train 223 / validation 63 shards | 15:32:38-15:40:01 (7.4 min) / 15:40-15:44:42 (4.7 min); B train 15:33:51-15:38:41 (4.8 min) / validation about 1.3 min; 0 bad | – | glacier, sha256 in Git Bash on D:; both drivers at once |
| 2026-12-06 | F8 B-calibrator training, seed 2 (`f5_train.py --balance-real`, 30,000 steps, CUDA) | B-calibrator train and validation shards, 3,201 weights | GPU 16:49:50-17:51:02, 3,407 s of training, validation loss 0.1083 | 44 GB booked | glacier GPU, gpu_run.py and gpu_gate.py, critical priority; lock wait 15:50-16:49 (other sessions' 30 GB jobs, one rc 75) |
| 2026-12-06 | F8 P-calibrator training, seed 2 (`--balance-real --pairs`, 30,000 steps, CUDA) | P-calibrator train + twins, B's validation shards | GPU 17:51:06-20:00:33, 7,491 s of training, validation loss 0.1049 | 44 GB booked | glacier GPU, as B |
| 2026-12-06 | F8 C-calibrator training, seed 2 (`--balance-real --hidden 12`, 30,000 steps, CUDA) | B-calibrator shards, 6,961 weights | GPU 20:13:23-21:14:23, 3,401 s of training, validation loss 0.0909 | 44 GB booked | glacier GPU, as B; lock wait 20:00-20:13 |
| 2026-12-06 | F8 calibrator tau (`f6_tau.py`, level 20), 8 slots, critical priority | B / C / P | 652 / 1,191 / 621 s | 29.0 / 29.0 / 29.2 GB (booked 48) | nash, shared, `now3.sh` through admit.sh |
| 2026-12-06 | F8 calibrator screens on LUNO MAIN_7: G-drop (`f7_gdrop_arms.py`) and R3 (`f8_screen_r.py`), 8 slots | B / C / P | G-drop 92 / 484 / 87 s; R3 71 / 121 / 66 s | 4.2-5.4 / 2.5-4.1 GB | nash, shared, critical priority |
| 2026-12-06 | F8 S-calibrator train shards (`f6_shards.py --role train --subarrays`, level 20, reserved LUNO, `max_dumps` loader), 8 slots, critical priority | 85 SARAO calibrator scans x 2 realisations, LUNO, simulations (223 shards) | 13,862 s (23:32-03:23) | 22.7 GB (booked 64) | nash, shared |
| 2026-12-06 | sband-gate held-out chunks: `sha256sum -c` against the receipts (host nash, shared 1) | S1 818 files 10.0 GB / S0 3,264 files 41.5 GB | 131 s / 355 s | – | all OK |
| 2026-12-06 | V5 builds (host nash, shared 8): GeMClean `cargo build --release`; rang wheel; Obit image (podman) | – | 6:29; 6:57; 4:55 | 1.9 GB (wheel) | as above |
| 2026-12-07 | selfcal-caracal-65 c1-Ows: WSClean 3.7 w-stacking x 3 + QuartiCal 0.2.7 x 2 | the same | 2,712 s (images 573-588 s, solves 459-507 s) | 90.5 GB | nash, tier 2, neighbours mean 12.1 |
| 2026-12-07 | selfcal-caracal-65 scoring, round 1 (3 arms: gains, C1, 3 predicts, 7 dirty images) + planted check | the same | 2,290 s + 1,587 s (after 21 + 5 min lock waits) | – | nash, shared 16 slots |
| 2026-12-07 | coarse-scales stage 0, set P: gemclean `-multiscale` (f32), control / `-multiscale-lattice 13` / `6`, `-j 8` | H4, 2048², 1,814,400 rows x 8 ch | 24.0 / 23.7 / 23.5 s (clean 15.0 / 14.8 / 14.5) | – | glacier, shared 8 slots, single runs back to back; the control with the `origin/main` binary 24.0 s |
| 2026-12-07 | coarse-scales stage 0, set D: the same with `-multiscale-double` | the same | 27.2 / 28.4 / 29.7 s (clean 18.2 / 19.4 / 20.1) | – | glacier, shared 8 slots; `origin/main` binary 27.3 s |
| 2026-12-07 | coarse-scales stage 0, set A: f32 with `-auto-mask 6 -auto-threshold 1` | the same | 48.2 / 50.9 / 47.4 s (clean 38.8 / 41.8 / 38.1) | – | glacier, shared 8 slots; `origin/main` binary 49.5 s |
| 2026-12-07 | coarse-scales: `tools/check_all.py --quick` on the new worktree (venv and extension built) | repo at 2bdf6177 | 1,156 s | – | glacier, shared |
| 2026-12-07 | coarse-scales: `cargo build --profile gemclean --bin gemclean` | core/ | 191 s, 186 s | – | glacier, shared 8 slots |
| 2026-12-07 | coarse-scales: `tools/check_all.py --quick` on the branch tip (PASS) | repo at 45baa193 | 976 s | – | glacier, shared; lock wait excluded |
| 2026-12-07 | selfcal-warm-start: `rang-core run` arm B (full) and arm W (`--force apply --force selfcal`, warm start) (host nash, shared 8 slots, loaded, back to back) | ESO 137-006 L band, 4800², 6 channels, 3 rounds | B 2:46:45 (flag 417, calibrate 523, apply 315, selfcal 8,688 s); W 1:43:00 (apply 391, selfcal 5,783 s) | 22.3, 22.7 GiB | `nash:~/rang-data/outputs/20261206-imager-next/run-{B,W}`, `research/selfcal-warm-start.md` 4 |
| 2026-12-07 | F8 copy nash -> glacier, zstd stream (`zcopy.sh`), S-calibrator train | 194 shards, 108,943 MB | 3,774 s (28 MB/s on disk) | – | glacier <- nash, at night |
| 2026-12-07 | F8 S-calibrator training, seed 2 (`f5_train.py --balance-real`, 30,000 steps, CUDA) | S-calibrator train, B's validation shards | GPU 06:45:28-07:42:25, 3,144 s of training, validation loss 0.1124 | 44 GB booked | glacier GPU; lock held from 04:52, waited for another GPU booking 06:05-06:45 |
| 2026-12-07 | F8 S-calibrator tau and screens on LUNO MAIN_7, 8 slots, critical priority | S | tau 637 s; G-drop 87 s; R3 70 s | 29.3 / 4.2 / 2.5 GB | nash, shared |
| 2026-12-07 | sd-parallel: `cargo test --release --lib cal::delay_offset` (glacier, shared 4) | branch | 176 s (build included) | – | 10 passed |
| 2026-12-07 | sd-parallel: `tools/check_all.py --quick` (glacier, shared 4) | branch | 1,250 s; 1,062 s | – | FAIL on one clippy lint in a new test (fixed), every other step passed; PASS on `39e66249`; gain-hash gate ok in both |
| 2026-12-07 | sd-parallel: `uv pip install` of main `b5577f32` and the branch into two venvs (nash, shared 8) | worktrees | 840 s for both | – | `research/results/sd-parallel/build.sh` |
| 2026-12-07 | sd-parallel: `tools/dev_bench.py dev-smoke`, main / branch (nash, shared 8, `--threads 8`) | flag, calibrate, apply, image, selfcal (Sp) | 581 / 559 s of stages | – | equal but run-naming fields of 5 JSON reports |
| 2026-12-07 | sd-parallel: `tools/dev_bench.py dev-smoke-sky` with Sd (`solint 120`, `average_time: false`), main j8 / branch j8 / branch j2 (nash, shared 8/8/2) | flag, calibrate, apply, image, selfcal (Sd) | 798 / 739 / 1,556 s of stages; selfcal 319 / 192 / 489 s | – | equal but run-naming fields of 5 JSON reports; three earlier arms refused by the config check (`average_time` with Sd), not used |
| 2026-12-07 | sd-parallel: `tools/dev_bench.py dev-cal`, main / branch (nash, shared 8, `--threads 8`) | calibrate | 1,674 / 1,625 s | – | `differences: []` |
| 2026-12-07 | sd-parallel: `rang-core selfcal`, #65 arm R with one round on #65's cut, main / branch (nash, shared 16, cores 20-35, 16 threads; load 10.7-19.1) | cut, 439,425 rows × 1,024 ch | 5,632 / 2,106 s; Sd solve 4,429 / 1,015 s | 42.95 / 42.96 GB | single runs, a cut timing (tier 2); 82 selfcal files and 65 MS files byte-identical |
| 2026-12-07 | sd-parallel: SHA-256 of both cut MS copies after the run (nash, nice 19) | 2 × 34 GB | about 4 min | – | 65/65 files equal |
| 2026-12-07 | wide-mask: `gemclean` final image, arms M1 to M4 (`-fits-mask` m1; m2 with `-fits-mask-scales`; m2; `-auto-mask 4 -no-negative`) (host nash, shared 8 slots, loaded, one at a time) | ESO 137-006 L band, 4800², 6 channels joined | 2,422; 1,672; 2,136; 10,926 s (M0 in pipeline 2,068 s) | 22.0, 19.5, 22.0, 23.4 GiB | `nash:~/rang-data/outputs/20261206-imager-next/wide`, `research/wide-mask.md` 3 |
| 2026-12-07 | sband-gate S0 development: `rang-core run s0-dev.yaml` (host nash, shared 12, nice 19 / ionice idle) | S0 dev MS, 1,056,267 rows × 4,096 ch, 212 GB | 120,932 s (flag 4,549, calibrate 11,023, apply 2,432, image 19,272, selfcal 83,489) | 64.6 GB peak RSS | `20261202-sband-run/S0/R`, rc 0 |
| 2026-12-07 | sband-gate S0 development, oracle and post steps (host nash, shared ≤ 12) | as above | copy 2,953; c3-run (rang image, unaveraged) 20,056; WSClean 3.7 3c dirty 589, clean 18,811; target-wsclean 22,527; Tricolour 0.2.1 2,535; CASA solves a 1,087, b 1,737; CASA applycal 2,863; QuartiCal qc-avg 8,890, qc-selfcal 348 s; whole chain 2026-12-04 11:53 to 12-07 01:00 | – | `S0/R/chain-steps.log`, every step rc 0 |
| 2026-12-07 | sband-gate S0 held-out: `sg_convert.sh 1747682474 heldout 17,35` (host nash, shared 2) | 148 dumps, 244,644 rows, 49.1 GB MS | mvftoms 813 s, prep 31 s | – | rc 0 |
| 2026-12-07 | sband-gate S0 held-out chain `sg_heldout.sh` (host nash, shared 8) | held-out MS, 2 scans × 5 cases × 2 arms | 41,170 s step sum (02:10-13:30); h-flag 1,166, h-model 1,938; rang leak18p 4,719 / 3,100, CASA 2,186 / 1,208 s | – | every step rc 0 |
| 2026-12-07 | sband-gate S1 development: `rang-core run s1-dev.yaml` (host nash, shared 12) | S1 dev MS, 531,468 rows × 4,096 ch, 107 GB | 73,062 s (flag 1,835, calibrate 7,150, apply 1,126, image 13,669, selfcal 49,131) | 57.6 GB peak RSS | rc 0 |
| 2026-12-07 | native-oracles: WSClean 3.7 `-DPORTABLE=OFF` build, rootless podman + apptainer SIF (nash, shared 6, `JOBS=6`) | source v3.7 | 381 s (podman 236 s, SIF 139 s) | 1.6 GB | `research/native-oracles.md` 4 |
| 2026-12-07 | native-oracles: FFTW 3.3.10 `-march=native` layer + SIF (nash, shared 6) | fftw.org tarball | 616 s (podman 454 s) | 1.7 GB | no measurable difference to WSClean's speed on the smoke |
| 2026-12-07 | native-oracles: `tools/wheel/build.py`, baseline / `--target-cpu native` (nash, shared 6, `CARGO_BUILD_JOBS=6`) | 17a5646b | 412 / 404 s | 2.0 / 2.0 GB | |
| 2026-12-07 | native-oracles: WSClean 3.7 image 1 (#65 cut argv, 4,096², 2″, `-j 16`), KERN / native / native+FFTW, wgridder, r1 and r2 (nash, shared 16, not pinned) | #65 smoke, 74,214 rows | 169.3, 181.5 / 158.7, 172.1 / 168.2, 171.0 s | 1.4 GB | small cut, indicative; CPU 583-605 / 485-513 / 508-510 s; images within the note's rules |
| 2026-12-07 | native-oracles: as above, w-stacking | #65 smoke | 172.0, 183.6 / 158.3, 171.1 / 163.6, 169.9 s | 1.4 GB | CPU 589-611 / 483-495 / 506-509 s |
| 2026-12-07 | native-oracles: `rang-core selfcal` (`rang-smoke.yaml`), baseline / native wheel, r1 and r2 (nash, shared 16, not pinned) | #65 smoke | 371.6, 359.7 / 378.1, 373.5 s | 14.2 / 14.2 GB | outputs and MS byte-identical; native not faster |
| 2026-12-07 | coarse-scales rule 2: gemclean `-multiscale` (f32) `-auto-mask 4 -auto-threshold 1 -save-masks`, control / `-multiscale-lattice 13` / `6`, 8 threads (host nash, shared 8 slots, nice 19) | ESO 137-006 L band, 4800² × 6, arm B's calibration | 2,098 / 2,064 / 1,927 s | 21.6 / 21.0 / 20.9 GiB | `origin/main` 26f1d0fb; lock waits excluded; single runs at different loads, no timing claim |
| 2026-12-07 | flux-gap-65: venv build from the branch (`build.sh`: uv, maturin; nash, shared 8, nice 19) | rang `5f2f9eec` | 396 s | 1.6 GB | rc 0 |
| 2026-12-07 | flux-gap-65: `rang-core selfcal`, #65 arm R (2 rounds; nash, shared 16, not pinned, 16 threads) | #65 cut, 439,425 rows × 1,024 ch | 3,312 s | 44.0 GB | bit-exact to #65's R images; not a timing of the comparison |
| 2026-12-07 | flux-gap-65: #65 arm O-ws (WSClean 3.7 w-stacking + QuartiCal 0.2.7 L1; nash, shared 16, not pinned) | #65 cut | 2,624 s (images 566-568 s, solves 478 / 445 s) | 87.5 GB | reproduced #65 (flux scatter 1.5 µJy) |
| 2026-12-07 | flux-gap-65: #65 `score_all.sh` (R, O-ws; nash, shared 16) | score MS, 256 ch | 1,534 s | 4.9 GB | C1 passes |
| 2026-12-07 | flux-gap-65: GeMClean final image of R's argv on O-ws's MS / on R's MS with O-ws's flags (nash, shared 16) | #65 cut | 395 / 362 s | 14.1 GB | Xg, Rf |
| 2026-12-07 | flux-gap-65: WSClean 3.7 image-3 argv on R's MS (nash, shared 16) | #65 cut | 633 s | 3.0 GB | Xw |
| 2026-12-07 | flux-gap-65: `flux.py pair` × 5 / PyBDSF 1.14.1 × 2 (numpy 2.2 venv; nash, shared 4) | 4,096² MFS images | 100 s / 128 s | 1.7 GB / – | PyBDSF fails under numpy 2.5 (`np.cross` on 2-vectors) |
| 2026-12-07 | gemclean-2g: gemclean byte-identity, main / branch, `-j 8` (glacier, shared 8) | simf-small.ms, 1024², 8 joined channels, multiscale | 14.0 / 17.0 s | | 45 FITS byte-identical; single runs under load, no timing claim |
| 2026-12-07 | k-parallel: `uv pip install` of a worktree into a venv (`build.sh`), main / branch (nash, shared 6) | rang-core + python-casacore + scipy | 398 / 406 s | 1.68 GB | release build |
| 2026-12-07 | k-parallel: `tools/dev_bench.py dev-cal` under `profile_terms.py`, main ×3 (one under py-spy) / branch ×2 (nash, shared 8, `--threads 8`) | calibrate | 1,722, 1,863, 1,665 (sampled) / 1,493, 1,511 s | – | `differences: []`; per-term segments in the receipts |
| 2026-12-07 | k-parallel: `tools/dev_bench.py dev-smoke`, main ×2 / branch ×2 (nash, shared 8, `--threads 8`) | flag, calibrate, apply, image, selfcal (Sp) | calibrate 219, 215 / 208, 253 s; stages 582, 552 / 545, 580 s | – | equal but run-naming fields of 5 JSON reports |
| 2026-12-07 | k-parallel: `kdelay_arm.py` (`cal_delay.gaincal(kind="delay")`, dev-cal field 0, solint inf, every sample), main ×2 / branch ×2 (nash, shared 8, 8 threads) | 2 intervals | process 1,514, 1,339 / 788, 773 s; kernel 1,282, 1,134 / 584, 583 s | 56.1 GB | solutions and table equal by SHA-256 |
| 2026-12-07 | k-parallel: `tools/check_all.py --quick` (glacier) | quick check | 1,141 s | – | PASS |
| 2026-12-07 | iquv-memory: gemclean joined IQUV (A5 argv, `-memory-report`, `-j 4`), main c0378137 main1/main2, branch br1/br2 (host glacier, shared 4-slot hold) | iquv-mem small cut (p3.ms remade), 2048² × 8 ch | 241.5, 274.1 / 253.9, 269.8 s | 3.44, 3.44 / 2.75, 2.76 GiB private | small cut; FITS byte-identical; shared host, no wall claim |
| 2026-12-07 | iquv-memory: sweep.py, 21 cases × 3 legs (host glacier, shared 2 slots) | G8 tiny MS | – | – | all identical |
| 2026-12-07 | gate3c-attrib Tier 0: `attrib.py` on the 3c run's G, W1, W2 FITS (nash, shared 2 slots / 32 GB, nice 19) | 3 arms × 8 ch, 6,144², 330 sources | 884 s | 8.4 GB | V-a met (5,264 fluxes equal the stored scores to 8.7e-7); first launch failed on import (no `rang._core`), relaunched unchanged |
| 2026-12-07 | gate3c-attrib A1: `attrib_a1.py` (nash, shared 2 slots / 32 GB, nice 19) | 3 arms × 8 ch, 6,144², 330 sources | 694 s | 11.1 GB | post hoc; per-source dumps |
| 2026-12-07 | gate3c-attrib Tier 1: venv build of the branch (nash, shared 6 slots) / copy of dev-img-3k plus FLAG_CATEGORY (2 slots) | wheel / 36 GB MS | 386 s / about 15 min incl. queue | 1.7 GB / – | – |
| 2026-12-07 | gate3c-attrib Tier 1 W1: WSClean 3.7 (SIF) on dev-img-3k, 3,072² × 3″, 8 ch joined, multiscale, auto-mask 5 / threshold 3 (nash, shared 8 slots, `-j 8`) | 439,425 rows × 1,024 ch | 4,231 s (inversion 321, prediction 146, deconvolution 3,693 s) | 7.1 GB | threshold after 4 major cycles, 20,593 components |
| 2026-12-07 | gate3c-attrib Tier 1 W2: as W1 (nash, shared 8 slots, `-j 8`) | dev-img-3k, 3,072² × 3″ | 4,200 s (deconvolution 3,629 s) | 7.1 GB | threshold after 4 major cycles, 20,771 components; C-V scoring 28 s |
| 2026-12-07 | gate3c-attrib: GeMClean thread determinism, dev-smoke field 0, 1,024² × 4″, 4 ch joined, multiscale, at 2 / 8 threads (nash, shared 8 slots) | 60,543 rows × 256 ch | 68 / 27 s | – | 25/25 FITS byte-identical |
| 2026-12-07 | V5 MFImage (Obit dc26694-p1, Apptainer) S1 `-j16` x3, `-j1`; pilot `-j16` x1 (host nash, shared 16/1 slots, nice 19, load1 6-30) | S1 2048² x 8; pilot 4096² x 8 joined | S1 1,571 s (1,444-1,634), `-j1` 15,115 s; pilot 18,180 s | 1.11 / 4.26 GB | `nash:~/rang-data/outputs/20261206-v5-obit`, `research/v5-obit.md` 11.4 |
| 2026-12-07 | V5 WSClean 3.7 (Apptainer), same matrix (host nash, shared) | as above | S1 224 s (221-250), `-j1` 467 s; pilot 1,032 s (980-1,083), `-j1` 3,294 s | 0.59 / 2.20 GB | as above |
| 2026-12-07 | V5 GeMClean `a8e0c630` (x86-64-v3), same matrix (host nash, shared) | as above | S1 158 s (157-162), `-j1` 917 s; pilot 823 s (798-848), `-j1` 8,111 s | 3.96 / 18.5 GB | as above |
| 2026-12-07 | V5 ms_to_obit.py conversion (host nash, shared 1 slot) | S1; pilot | 316 s; 560 s | – | as above |
| 2026-12-07 | cal-select: `research/results/cal-select/fixtures.py` main and branch (Windows workstation, shared 2) | two synthetic fixtures, 4 arms each | 13 s | – | issue #75: Kcross, Xf, Df move only on two xcal scans with combine not given |
| 2026-12-07 | selfcal-fastest: dev fixtures main 26f1d0fb vs branch 736c4b98 (host nash, shared 8 per arm, one arm at a time) | dev-smoke-sky + Sd solint 16 chunked; solint 120; dev-smoke-2r; dev-cal | selfcal 282 -> 194; 190 -> 177 (branch j2: 400); dev-smoke-2r selfcal 152 -> 148; dev-cal calibrate 1,615 -> 1,520 s | selfcal 6.9 -> 4.1 GB (Sd solint 120) | `research/results/selfcal-fastest/runs/smoke/`; every non-telemetry output equal |
| 2026-12-07 | selfcal-fastest: #65's cut, 2 rounds of arm R, main 26f1d0fb vs branch 736c4b98 (host nash, shared 16, single runs) | 439,425 rows × 1,024 ch, 63 antennas | selfcal 3,537 -> 2,196 s (Sd solves 1,957 -> 772, applies 502 -> 361, images 1,047 -> 1,032) | 43.0 -> 30.4 GB | `research/results/selfcal-fastest/runs/cut2-*`; selfcal.sha and ms.sha equal |
| 2026-12-08 | sband-gate S1 development, oracle and post steps (host nash, shared ≤ 12) | S1 dev MS, 107 GB | copy 1,423; c3-run 14,365; WSClean 3.7 3c dirty 488, clean 13,619; target-wsclean 12,326; Tricolour 1,464; CASA solves a 684, b 1,021; CASA applycal 1,183; QuartiCal qc-avg 4,154, qc-selfcal 417 s; whole chain 2026-12-06 12:40 to 12-08 01:18 | – | `S1/R/chain-steps.log`, every step rc 0 |
| 2026-12-08 | sband-gate S1 held-out: `sg_convert.sh 1680455600 heldout 43` (host nash, shared 2) + `sg_heldout.sh` (shared 8) | 37 dumps, 59,052 rows, 11.9 GB MS; 1 scan × 5 cases × 2 arms | convert 132 s; chain 5,926 s step sum (01:31-03:10); rang leak18p 1,294, CASA 493 s | – | every step rc 0 |
| 2026-12-08 | gate3c-sim simulation S (host nash, shared 8 per arm; four WSClean arms concurrent with G, G6) | 1,814,400 rows × 64 ch, 3072² × 2″, E2-N model as truth | sim 97; truth 14; WSClean predict 93; add 38; GeMClean dirty 150/146; G 799, G6 753; WSClean 3.7 W1 4,767, W2 4,741, W6a 4,081, W6b 4,121 s | G 14.8 GB, G6 13.4 GB, W 6.7 GB, W6 5.2 GB | `research/results/gate3c-sim/archive/logs/*.time`, every step rc 0 |
| 2026-12-08 | mfimage-diag: pilot `cal.ms` copy glacier→nash; `ms_to_obit.py` conversion (host nash, shared 1) | pilot, 10.35 GB | copy ~35 min; convert 438 s; Obit image build (podman + Apptainer) ~4 min | – | `research/v5-obit.md` section 12; run root `~/rang-data/outputs/20261208-mfimage-diag` |
| 2026-12-08 | mfimage-diag: MFImage `Niter 0`, 4 arms (frozen, `nuGrid` 4095, `Robust 0`, `Robust 0.3` + `nuGrid`) (host nash, shared 12) | pilot | 1,374; 1,409; 1,457; 1,455 s | 4.25 GB | Obit dc26694-p1 rebuilt, MFImage sha256 equal to V5's |
| 2026-12-08 | mfimage-diag: MFImage CLEAN to 10 mJy, `-j12`: frozen; `Robust 0.3` + `nuGrid` 4095; same + fixed `Beam` (host nash, shared 12 each, three at once) | pilot | 8,231; 7,252; 7,258 s | 4.26 GB | CPU/wall 9.0-9.2 |
| 2026-12-08 | mfimage-diag: WSClean 3.7 pilot (host nash, shared 8): `-niter 0`; `-niter 0 -make-psf` × 4 weightings; CLEAN to 3 mJy (`-j16`); to 10 mJy; to 10 mJy without `-fit-spectral-pol` | pilot | 89.8; 145-148; 941; 647; 618 s | 0.86; –; 2.20 GB | W-c repeats V5's W-P-j16-r1 measures |
| 2026-12-09 | flux-gap-2: copy of O-ws's run MS into the run root (host nash, shared 2) | 48 GB MS | 140 s | – | `research/flux-gap-65.md` follow-up 2 section; run root `~/rang-data/outputs/20261209-flux-gap-2` |
| 2026-12-09 | flux-gap-2: WSClean 3.7 (KERN SIF) `-niter 0`, padding 1.2/1.3 × wgridder (explicit) / O*'s flags (host nash, shared 8 each, four at once, `-j8`) | O-ws MS, 4096², 3 ch | 74.7-79.6 s | 1.81-1.83 GB | |
| 2026-12-09 | flux-gap-2: WSClean 3.7 `-niter 0 -gridder wstacking` padding 1.3 (host nash, shared 4, `-j4`) | same | 147.9 s | 12.2 GB | 120 w-layers |
| 2026-12-09 | flux-gap-2: WSClean 3.7 CLEAN, O*'s image-3 argv at padding 1.3 / 1.2 / 1.3 with `-gridder wstacking` (host nash, shared 9 each, `-j9`, three at once with another task's 16 slots) | same | 626; 589; 1,072 s | 3.0; 3.0; 15.2 GB | `/usr/bin/time` around `apptainer exec` |
| 2026-12-09 | flux-gap-2: venv build from `ac67460c` offline from uv's cache (host nash, shared 8) | branch | 385 s | 1.7 GB | |
| 2026-12-09 | flux-gap-2: GeMClean, Xg's argv (`-j16`), default / `-padding 1.3` (host nash, shared 16 each) | same | 357; 363 s | 14.1; 14.1 GB | default arm: 20 FITS byte-identical to flux-gap-65's Xg |
| 2026-12-09 | selfcal-fastest after merging main: main b51bec72 vs branch 5b02c97b (host nash, shared 8 per arm, two arms at once) | dev-cal; dev-smoke-sky + Sd solint 16 chunked | dev-cal calibrate 1,448 -> 1,364 s; selfcal 273 -> 185 s | – | `research/results/selfcal-fastest/runs/smoke2/`; dev-cal `differences: []` |
| 2026-12-09 | hash-gates: `tools/output_hash_gate.py` (host glacier, Windows, shared 4) | A1 small, 6 stages | 20.5-23.3 s (4 runs; 39.7 s once, loaded host) | – | 215 hashes equal in every run |
| 2026-12-09 | hash-gates: `tools/output_hash_gate.py` (host nash, shared 4) | A1 small, 6 stages | 31.6-32.5 s (3 runs) | 390 MB | `--update` then two compares, PASS |
| 2026-12-09 | hash-gates: `tools/determinism_matrix.py` (host glacier, shared 8) | A1 small; generate at 1/2/4/8 workers, base, 11 labels | 173 s | – | all identical; `C:/Users/gijsm/Build/tmp/20261209-hash-gates/matrix-glacier` |
| 2026-12-09 | hash-gates: `tools/determinism_matrix.py` (host nash, shared 16/4/2) | A1 small; generate at 1/2/4/16 workers, base, 13 labels | generate 23 s, base 57 s, t16 95 s, t4 134 s, t1 330 s | 391 MB | all identical; `~/rang-data/outputs/20261209-hash-gates/matrix-nash` |
| 2026-12-09 | hash-gates: extension build, `uv pip install -e` with rustc 1.93 (host nash, shared 6) | worktree | 7 min 16 s | 2.0 GB | – |
| 2026-12-09 | lofar-l0 oracle: DP3 6.6.0 (WSL Docker `rang-formats-oracle:20261030`, local heavy_lock shared 2): concat+uvwflag / predict HBA, HBA no-cut, LBA; DDECal tight arms (2,001 iterations) A, B, L x 3 modes; side arms D, C, X | HBA 540 rows x 320 ch; LBA 2,812 rows x 160 ch | prep 2.1/1.5, 1.2/1.8, 1.5/4.2 s; DDECal A 14-35, B 14-34, L 88-94, D/C 1.7-3.5, X 46 s (container start included) | – | `research/results/lofar-l0/oracle-run.txt`; 8 min wall incl. lock queue |
| 2026-12-09 | lofar-l0 rang side: `tools/lofar_l0/run_rang.py`, 15 solves + comparisons (Windows workstation, shared 4) | as above | whole run 3.6 s; solves 0.024-0.23 s each | – | `research/results/lofar-l0/run2-summary.json`; lock queue 10-20 min per launch |
| 2026-12-09 | gpu-parity #400: `lightcurve.snapshot(gridder="wstack")` 2048² at 2″, padded 2464, median of 3 after a warm-up (host glacier, GPU booked, shared 4 slots, `RAYON_NUM_THREADS=4`; small cut, labelled as such) | synthetic MeerKAT snapshot, 64 ant, 16 128 rows × 16 ch | GPU 2.12 s; CPU 8.49 s per snapshot; script 63 s | – | GPU vs CPU 5.6e-16 of peak; `research/results/gpu-parity/pad_2048.json` |
| 2026-12-09 | gpu-parity #368: `cargo test --features gpu -- gpu::` with an adapter / no matching adapter / no adapter + `RANG_REQUIRE_GPU=1` (host glacier, GPU booked, shared 2 slots) | 7 GPU-module tests | 1.4; 0.6; 0.5 s | – | ran; not run (reported); 3 failed, as intended |
| 2026-12-09 | gpu-parity #405: `tools/gpu_parity.py --no-build --fixture …` end to end (host glacier, GPU booked, shared 4 slots, includes the heavy-lock wait) | public fixture + 7 Rust GPU tests + `test_x2_gpu.py` | 390 s (tests 2.4 s + 3.1 s; fixture CPU 0.69 s, GPU f64 0.52 s, f32 0.39 s) | – | PASS; f64 dirty 8.9e-16, PSF 9.4e-16 of peak, counters and `psf_normalization` exact; a first run without the fixture FAILed as intended |
| 2026-12-09 | gpu-parity #405/#368 after review: `tools/gpu_parity.py --fixture …` with the build (heavy lock outside, GPU booking inside); then `rang.check --only core-test-gpu --json` booked (host glacier, shared 4 slots) | public fixture + GPU tests; core crate tests with `--features gpu` | 317 s (build 311 s, GPU held 6 s); check step 80 s | – | PASS, fixture f64 8.9e-16 / 9.4e-16 of peak; check: `RANG_REQUIRE_GPU=1`, 404 passed, `GPU parity: ran (RTX 4070 Ti, Vulkan, F32 + F64)` recorded in `--json` |
| 2026-12-09 | imaging-quick: venv build of origin/main and of the branch (`maturin develop --release --uv`, host nash, shared 8 slots) | wheel | about 15 min each incl. queue (approximate) | – | `~/Worktrees/rang/imaging-quick{,-br}` |
| 2026-12-09 | imaging-quick: WSClean 3.7 (nash SIF) `-niter 0 -make-psf`, 5 weighting arms (host nash, shared 8 slots, `-j 8`) | dev-smoke copy, field 3, 1,536² × 6″ | 14.2-14.8 s each | 0.46-0.52 GB | `research/results/imaging-quick/weights-oracle.json` |
| 2026-12-09 | imaging-quick: gemclean `-niter 0`, main + 5 branch weighting arms (host nash, shared 8 slots, `-j 8`) | dev-smoke copy, field 3, 1,536² × 6″ | 23.4-24.6 s each | 1.83-1.84 GB | defaults' data byte-identical to main |
| 2026-12-09 | imaging-quick: `tools/dev_bench.py dev-img-3k`, main b51bec72, `-beam-band` off / on, one exclusive run (host nash, exclusive, `--threads 16`) | image, 3,072², 8 ch out | off 690.4 s | – | not compared (moved to shared at the coordinator's word) |
| 2026-12-09 | imaging-quick: same, pairs off / on run side by side (host nash, shared host, one 16-slot hold, `--threads 8` each): pair 1; pair 2; `-nmiter 2` pair | image, 3,072², 8 ch out | 1107.5 / 1031.1 s; 1054.6 / 1044.5 s; 660.8 / 623.2 s | – | beam resync 201 / 139, 192 / 140, 78 / 54 s; `research/results/imaging-quick/README.md` |
| 2026-12-09 | cal-io-fast (#312, #78, #79, #85): dev fixtures base 5e28eafb vs branch 3f3615a4 (b85) and 5fcb84b7 (b79) (host nash, shared host, 8 slots and `--threads 8` per arm, single runs, several arms at once) | dev-smoke; dev-cal | dev-smoke calibrate 200.2 -> 182.5 (b85), 201.7 s (b79), apply 62.4 -> 70.8, 55.4 s; dev-cal calibrate 1,416.9 -> 1,454.0 s (b79) | apply 5.47 -> 4.55 GB | `research/results/cal-io-fast/runs/`; dev-cal `differences: []`; dev-smoke differs only in summary.json interpreter paths |
| 2026-12-09 | hash-gates after merging main 2bdcd3cf: gate compare and `--update` (hosts glacier shared 4, nash shared 4), extension rebuild on nash (shared 6) | A1 small | glacier 49.5-49.8 s (loaded host); nash 102 s (first run after the build) and 40 s; rebuild 6 min 55 s | 390 MB | 15 header hashes changed per platform, no arrays |
| 2026-12-09 | selfcal-madflags: venv builds, branch `8f6eaaf6` / base `84143ab0` (host nash, shared 8) | repo | 408 / 416 s | 1.7 GB | `research/results/selfcal-madflags/runs/` |
| 2026-12-09 | selfcal-madflags: `rang-core selfcal` R+ (`selfcal.solver_flags: quartical`), smoke / #65's cut, 2 rounds Sd (host nash, shared 16, not pinned) | 300 s smoke; #65's cut | 378 / 2,938 s (flag pass 27 / 212 s per round) | 8.5 / 30.1 GB | single runs, not a timing comparison |
| 2026-12-09 | selfcal-madflags: `rang-core selfcal` R, mode off, #65's cut (host nash, shared 16) | #65's cut | 2,354 s | 30.1 GB | gain stores and 60 FITS equal to flux-gap-65's c1-R |
| 2026-12-09 | selfcal-madflags: F1 `f1.py` (shared 2); #65 `score_all.sh` R+ vs O-ws (shared 16) | three run MSs; cut | 70 s; 1,492 s | 0.3; 4.9 GB | |
| 2026-12-09 | selfcal-madflags: dev fixtures, base `84143ab0` vs branch with `selfcal.solver_flags` off (host nash, shared 8, one arm at a time) | dev-smoke; dev-smoke-sky; dev-cal | selfcal 99.9 -> 93.0; 149.5 -> 150.6; calibrate 1,512 -> 1,447 s | – | `research/results/selfcal-madflags/runs/dev/`; every MS, flag, table and image hash equal; dev-cal `differences: []` |
| 2026-12-09 | multiscale-mask-rows #412: S3 replay suite, main `4e5b875f` against the branch (v1 `89426370`, v2 `9d2e9db4`), arms interleaved in one invocation (`research/results/multiscale-mask-rows/s3.sh`; host glacier, shared 8 slots, `-j 8`; small cut) | S3 4096² × 4 ch dump (46.7 s), 3 cycles; no mask, `-auto-mask 5`, FITS disc, `-fits-mask-scales` | runs 28-490 s each; v1 30 runs, v2 38 runs + 2 (f64 FITS disc again, branch first) | – | v1 15/15, v2 20/20 pairs byte-identical; v2 `find_maxima` medians: FITS disc 52.4 → 45.0 s, mask-scales 8.2 → 6.8 s, auto-mask (f32) 5.5 → 5.6 s, no mask 5.0 → 4.5 s (noise); `s3-runs.json` |
| 2026-12-09 | multiscale-mask-rows #412: `tools/dev_bench.py dev-img-3k` image stage, main ×2 / branch v2 ×2 (+ v1 ×1), in two holds: main-1 and v1, then v2-1, main-2, v2-2 (`nash.sh`; host nash, shared 8 slots, `--threads 8`) | 3,072², 8 ch out, D's multiscale with `-auto-mask 5` | main 1064.9 / 1073.0 s, branch 1071.6 / 1056.8 s (v1 1046.4 s); like for like in the second hold main-2 1073.0 s against 1071.6 / 1056.8 s; venv builds 411 / 393 s | 18.1 GB | every FITS equal (only `summary.json` differs: the binary's SHA-256, diffed at v1; both v2 runs give the same `summary.json` hash); `find_maxima` 117.3 / 123.0 → 104.9 / 100.8 s |
| 2026-12-09 | g3c-small-inversion: `-niter 0` dirty, 6144², 8 channels joined (host nash, shared; GeMClean 8 slots, WSClean 8 or 1) | U: dev-img-3k (439,425 rows × 1,024 ch) at 3″; S: S0 scan 4 (370,272 rows × 1,024 ch, mstransform 523 s) at 1″ | U: GeMClean 1e-4 1,504, 1e-6 2,123; WSClean KERN 1e-4 SI on 218, off 317, 1e-6 on 457, off 355, 1e-4 off `-j1` 840; native 1e-4 off 157, on 135 s. S: GeMClean 476, 671; WSClean 113, 116, 158, 187, 396; native 99, 101 s | GeMClean 41-42 GB; WSClean 1.2-3.1 GB | `/usr/bin/time` inside the lock; run root `~/rang-data/outputs/20261209-g3c-smallinv`; research/g3c-small-inversion.md |
| 2026-12-09 | df-core (#80, #92): `tools/dev_bench.py dev-cal` under `profile_terms.py`, base 7c2ce4df x2 / branch e8656a05 x2 / branch with `skip_filled_b` x1 (host nash, shared 8 per run, `--threads 8`, three then two at once) | calibrate | 1,474, 1,463 / 1,276, 1,269 / 1,250 s; Df segment 287, 300 / 113, 108 / 110 s | 5.47 GB | `research/results/df-core/`; `differences: []` in both pairs |
| 2026-12-09 | reader-nozero (#439): `tools/dev_bench.py dev-smoke`, main 98172f21 vs branch 338d4cf5, side by side (host nash, shared 8 slots and `--threads 8` per arm; cut timing, one run) | dev-smoke, every stage | flag 126.9 -> 106.1, calibrate 175.4 -> 163.6, apply 57.6 -> 47.8, image 65.7 -> 66.1, selfcal 101.6 -> 87.2 s; MS read: flag `read_rows` 7.24 -> 3.14, calibrate 14.10 -> 11.48, selfcal 4.00 -> 1.77, GeMClean `seconds.read` 6.47 -> 4.42 s | – | `research/results/reader-nozero/`; only `summary.json` of image and selfcal differ (venv path, binary hash) |
| 2026-12-09 | reader-nozero (#439): `tools/dev_bench.py dev-img-3k`, main 98172f21 vs branch 338d4cf5, side by side (host nash, shared 8 slots and `--threads 8` per arm; cut timing, one run) | image, 3,072², 8 ch out | 1,045.4 -> 1,017.2 s; GeMClean `seconds.read` 86.1 -> 50.6 s | – | `research/results/reader-nozero/`; only `image/summary.json` differs |
| 2026-12-09 | reader-nozero (#439): venv builds of main and branch on nash (`build.sh`, shared 8 slots each, at once) | extension, release | 136 s / 412 s | – | – |
| 2026-12-09 | reader-nozero (#439): second runs, `tools/dev_bench.py dev-smoke` and `dev-img-3k`, main 98172f21 vs branch 338d4cf5, side by side (host nash, shared 8 slots, `--threads 8` per arm; cut timing) | dev-smoke; dev-img-3k image | dev-smoke flag 115.9 -> 106.1, calibrate 178.5 -> 172.8, apply 55.9 -> 46.3, image 66.7 -> 71.5, selfcal 92.0 -> 85.1 s, reads flag 7.39 -> 3.13, GeMClean 6.81 -> 4.19 s; dev-img-3k 1,038.3 -> 1,042.3 s, GeMClean read 66.1 -> 43.2 s | – | `research/results/reader-nozero/runs/`; only `summary.json` differs |
| 2026-12-09 | reader-nozero (#439): `tools/dev_bench.py dev-cal`, main 98172f21 vs branch 338d4cf5, side by side (host nash, shared 8 slots, `--threads 8` per arm; cut timing, one run) | calibrate | 1,069.3 -> 977.9 s; `read_rows` 228.6 -> 186.3 s | – | `differences: []` |
| 2026-12-09 | profile-full: `rang-core flag` under py-spy 25 Hz (`--native --idle`), procmon, GNU time; page cache evicted (host nash, shared 8 slots, `RAYON_NUM_THREADS=8`, nice 19, ionice idle; commit 5e28eafb) | copy of UHF gate D `1752418159.ms` (1,437,408 x 4,096 x 4), pre-flag flags `rang_flag_20261127T155237Z`, `firstpass_UHF.yaml` | 8,644 s (stage 8,637 s) | 3.6 GB | CPU 38,998 s (4.37 cores without py-spy); kernel 4,873 s, read 2,363 s, FLAG write 607 s, version save 534 s; read 192 GB, written 21 GB; `research/profile-flag-image.md` |
| 2026-12-09 | profile-full: `rang-core apply` (D's calibrate tables, regenerating CORRECTED_DATA), procmon and GNU time, no profiler (host nash, shared 16 slots, nice 19, ionice idle; commit 5e28eafb, before #85) | same D copy, flags `rang_apply_20261128T035447Z` | 5,153 s (stage 5,149 s) | 7.1 GB | CPU 6,167 s (1.20 cores); read 352 GB, written 384 GB; 1,820 s DATA pre-fill (removed on main by #85); `research/profile-flag-image.md` |
| 2026-12-09 | profile-full: `rang-core image` (GeMClean 6,144^2 x 3", 8 ch joined, multiscale, `-auto-mask 5`) under py-spy 10 Hz, procmon, `-memory-report` (host nash, shared 16 slots, nice 19, ionice idle; commit 5e28eafb) | same D copy, CORRECTED_DATA of the target, flags `rang_selfcal_20261128T123304Z` | 4,774 s (GeMClean 4,724 s) | 60.9 GB | CPU 51,559 s (10.66 cores without py-spy); read 714, PSFs and beams 804, minor 1,185, resync 896, major 806, write 92 s; read 117 GB; `research/profile-flag-image.md` |
| 2026-12-09 | profile-full: `cp -a` of UHF gate D's MS to the profile run root (host nash, shared) | `uhf-gate-20261126/D/1752418159.ms` and flag versions, 283 GB | 1,097 s | – | 303 GB in and 303 GB out, 276 MB/s each way at once (the disk ceiling used in the note) |
| 2026-12-09 | cal-kernel-fast: venv builds, base `69780a98` / branch `93564985` (host nash, shared 8) | repo | ~670 / 712 s | – | `research/results/cal-kernel-fast/runs/chain-*.log` |
| 2026-12-09 | cal-kernel-fast: dev fixtures, base vs branch (host nash, shared 8, single runs) | dev-smoke; dev-cal | calibrate 189.6 -> 183.1, selfcal 94.9 -> 96.5; calibrate 1,184.2 -> 1,180.1 s | 4.45; 5.45 GB | byte-identical (dev-cal `differences: []`); K+B solve on dev-cal 5.6 -> 4.3 s |
| 2026-12-09 | cal-kernel-fast: `rang-core selfcal`, one round of #65's arm R under profile.py (host nash, shared 16, not pinned, arms overlapped 7 min) | #65's cut | 1,377.8 -> 1,295.2 s; Sd kernel 161.6 -> 119.0 s | 30.4 GB | gain store, images, applied MS equal |
| 2026-12-09 | cal-kernel-fast: `time_parallel_hands` micro-timing, one interval of 64 antennas x 256 channels (host glacier, shared 8) | synthetic | per accumulation 0.0232 -> 0.0210 s serial, 0.0059 -> 0.0049 s at 8 threads | – | `core/src/cal/delay_offset.rs` |
| 2026-12-09 | quick-ci #429: `tools/check_all.py --quick` before the change (origin/main's check_all), fresh worktree, cold targets (host glacier, shared 4) | branch base | 1,368 s (lock wait excluded) | – | PASS; core-build 365, core-test 559, ext-build 335 s, pytest 3 s (only `test_metamorphic.py` selected) |
| 2026-12-09 | quick-ci #429: same old check_all, warm targets, on the branch's diff (glacier, shared 4) | branch | 195 s | – | PASS; core-test 104 s, pytest 55 s on the 13 files the diff selected |
| 2026-12-09 | quick-ci #429: new `--quick`, warm targets, first run (glacier, shared 4) | branch | 429 s, of which Linux leg 24 s | – | FAIL on one test my `--locked` change broke (`test_core_cli`, fixed); pytest whole suite 265 s (2,385 passed); leg: 11 files, 133 passed |
| 2026-12-09 | quick-ci #429: new `--quick`, warm targets (glacier, shared 4) | branch | 413 s, of which Linux leg 23 s | – | PASS; core-test 100 s, pytest whole suite 251 s (2,386 passed, 151 skipped), gates 35 s; leg: 11 Linux-only files the diff affects, mirror 5 s, extension 3 s, 133 passed |
| 2026-12-09 | quick-ci #429: Linux leg alone, all 16 Linux-only files (WSL Ubuntu on glacier, shared 4): rsync over 9P cold / stat-only; tar on stdin first / warm | 10,085 files, 116 MB | 238 s, 159 s; 28 s, 17 s | – | rsync checksum 167 s, rsync stat 143 s; tar stream 2-6 s; extension: cold with LTO 207 s, CI profile rebuild 50 s, unchanged 0-3 s; pytest 14 s (171 passed) |
| 2026-12-09 | quick-ci #429: new `--quick --linux always` (Linux clippy for both crates, all 17 Linux-only files), warm targets (glacier, shared 4) | branch | 423 s, of which Linux leg 27 s | – | PASS; pytest 246 s (2,387 passed); leg 190 passed. Separately, Linux clippy in the mirror: 13 s cold, 0 s warm; Linux `cargo test --no-run` for core 135 s (not in quick) |
| 2026-12-09 | flag-overlap (#174, #249): `tools/dev_bench.py dev-cal --stages flag` (page cache dropped first), main 98172f21 vs branch `flag-overlap`, two pairs (host nash, shared, 8 / 9 slots, `--threads 8`) | dev-cal MS, 14 flag blocks | 711.3, 745.0 -> 610.4, 603.0 s (kernel 440-451 / 445-456, read 82-97, write 35-46, version saves 111-122 -> 99-100 s) | 3.19 -> 5.15 GB | cut timing; `differences: []`; `research/results/flag-overlap/` |
| 2026-12-09 | flag-overlap: `tools/dev_bench.py dev-smoke --stages flag`, main x2 / branch x2, plus the chain's flag (host nash, shared, 8 / 9 slots, `--threads 8`) | dev-smoke, 5 blocks | 111.0, 128.5, 121.3 -> 109.9, 114.3, 104.2 s | 2.10 -> 2.44 GB | cut timing; kernel-bound cut (read 7, write 4-14 s); `differences: []` |
| 2026-12-09 | flag-overlap: branch flag at 1 and 16 threads (host nash, shared, 2 / 17 slots) | dev-smoke | 577.4 / 64.1 s | 2.44 / 2.45 GB | FLAG equal to 8 threads' (`differences: []`) |
| 2026-12-09 | flag-overlap: `tools/dev_bench.py dev-smoke` chain and `dev-cal` (calibrate), main vs branch (host nash, shared, 8 / 9 slots) | dev-smoke; dev-cal | smoke stages 111.0+178.4+56.7+67.2+94.3 -> 109.9+171.7+53.8+63.9+93.3 s; dev-cal calibrate 1,029.2 -> 990.1 s | dev-cal 5.46 / 5.45 GB | dev-smoke: only interpreter paths and `gemclean_sha256` in two summaries differ; dev-cal `differences: []` |
| 2026-12-09 | flag-overlap: `save_bench.py` (one `flagversions.save`, chunk 65,536 rows, warm cache), main x2 / branch x2 (host nash, shared, 1 slot) | dev-smoke copy | 10.83, 8.83 -> 9.38, 8.84 s; reads 2.49-2.51 -> 1.63-1.65 s | - | version table bytes unchanged |
| 2026-12-09 | lto-pgo (#421): clean wheel builds `tools/wheel/build.py`, thin (main 5e28eafb) ×3 / fat LTO ×3 / PGO instrumented ×1 / PGO profile-use ×3 (host nash, shared 4 slots, `CARGO_BUILD_JOBS=4`) | rang-core wheel, x86-64 baseline | 395 / 411 / 442 / 333 s (medians) | – | three earlier 16-job builds thin 450, 379 / fat 415 s; `.so` 14.16 / 13.63 / 11.15 MB; same hash within each arm; `research/lto-pgo.md` |
| 2026-12-09 | lto-pgo: PGO training, `tools/e2e/run.py --installed` with the instrumented wheel ×2 / `dev_bench.py dev-smoke` instrumented (host nash, shared 8) | A1 small / dev-smoke | 64 / 71 s / flag stage alone 4,412 s, stopped | – | profiles 4.1 MB each, different hashes |
| 2026-12-09 | lto-pgo: `tools/dev_bench.py`, thin / fat (/ pgo-e2e) interleaved, 3 each (host nash, shared 8 per hold, `--threads 8`) | dev-cal; dev-img-3k; dev-smoke | dev-cal 1,440 / 1,501 s; dev-img-3k 1,077 / 1,095 s; dev-smoke stages 568 / 579 / 540 s (calibrate 222 / 222 / 198) | dev-img-3k 18.1 GB | medians; every output equal to thin (summary.json: extension hash and timings only) |
| 2026-12-09 | lto-pgo: `tools/dev_bench.py dev-cal`, thin / pgo-e2e interleaved, 3 each (host nash, shared 8, `--threads 8`) | calibrate | 1,483 / 1,429 s (CPU 2,967 / 2,867 s) | 5.5 GB | medians; `differences: []` |
| 2026-12-09 | multiscale-mask-scale-skip #432: builds of `gemclean` (glacier, cargo release, shared 8 slots) and of the extension wheel (nash, maturin, shared 8 slots) | worktree at main `98172f21` with the count patch / the branch | glacier: 269 s (measure), 601 s (branch and main one after the other); nash: 465 / 426 / 406 s (measure, main, branch) | – | `research/results/multiscale-mask-scale-skip/` |
| 2026-12-09 | multiscale-mask-scale-skip #432: S3 replays (`s3.sh`; host glacier, shared 8 slots, `-j 8`; small cut): dump, the empty-mask count (4 runs), the A/B of `-auto-mask 5` (3 pairs), the identity suite (13 pairs) | S3 4096² × 4 ch, 3 cycles | dump 44.6 s; runs 32-340 s (`-auto-mask 5` 32-36 s, FITS disc with `-auto-mask 5` 315-340 s) | – | empty masks: 6.9 % of per-scale `find_maxima` seconds with `-auto-mask 5`, 0-1.6 % otherwise; 16/16 pairs byte-identical; `-auto-mask 5` `find_maxima` median 5.32 → 4.86 s; `s3-runs.json`, `s3-ab-runs.json` |
| 2026-12-09 | multiscale-mask-scale-skip #432: `tools/dev_bench.py dev-img-3k` image stage with the empty-mask count (`nash.sh measure`; host nash, shared 8 slots, `--threads 8`) | 3,072², 8 ch out, D's multiscale with `-auto-mask 5` | 1,420.5 s with the fixture copy (image 1,043.4 s) | – | 7 of 2,143 scale convolutions with an empty mask, 0.35 % of per-scale `find_maxima` seconds; `empty-dev-img-3k.txt` |
| 2026-12-09 | gate-no-small-inv (#437): WSClean 3.7 `-niter 0` (`rang-wsclean-native:3.7`, WSL docker, ext4), W4s / W4n / W6s / W6n (host glacier, shared 4, `-j 4`) | A1 small target, 6,720 rows × 64 ch, 2,048² × 1″, 4 sub-bands | 1.30 / 1.41 / 2.02 / 1.38 s | 32 MB | `/usr/bin/time` around `docker run`; `research/results/g3c-small-inversion/a1-glacier/` |
| 2026-12-09 | gate-no-small-inv (#437): GeMClean `-niter 0` at 1e-4 / 1e-6 (host glacier, Windows, shared 4, `-j 4`) | same | 7.46 / 12.15 s | – | gemclean's own `wall` line |
| 2026-12-09 | interp-flagged #446: CASA 6.7.6.14 (`rang-o-casa`, WSL docker) simulator build and five `applycal` arms (`research/results/interp-flagged/run.sh all`) | 6 antennas, 345 rows x 4 ch x 4 corr | 14.3 s wall incl. lock and container starts | - | glacier, shared 1 slot / 2 GB |
| 2026-12-09 | interp-flagged #446: rang `applycal` five arms (`oracle.py rang`, main `df6261c4`) | same MS | 1.5 s wall incl. lock and MS copies | - | glacier, shared 1 slot / 2 GB |
| 2026-12-09 | multiscale-mask-scale-skip #432: `tools/dev_bench.py dev-img-3k` image stage, main-1, branch-1, branch-2, main-2 in one hold (`nash.sh bench`; host nash, shared 8 slots, `--threads 8`) | 3,072², 8 ch out, D's multiscale with `-auto-mask 5` | main 1066.6 / 1030.9 s, branch 1046.4 / 1042.8 s | 18.1 GB | every FITS equal (only `summary.json` differs: the binary's SHA-256); `find_maxima` 95.8 / 100.2 → 96.9 / 100.3 s (no change, 0.35 % empty share) |
| 2026-12-09 | cubical-oracle: CARACal 1.2.2 venv install (uv, Python 3.12, from the GitHub tag) (host nash) | – | 32 s | – | stimela 1.8.4; images from the apptainer cache, under 1 min |
| 2026-12-09 | cubical-oracle: CARACal 1.2.2 `flag` (flag_spw + AOFlagger firstpass_QUV) + `selfcal` (cal_niter 2, CubiCal f-slope, WSClean 3.6) on #65's smoke cut (300 s, 1,024 ch, 4096→1024 px at 6″) (host nash, shared 16) | smoke | 2,295 s (CubiCal 985 + 994 s, one thread; images 66-68 s; AOFlagger 38 s) | 42.2 GB | exit 0; CubiCal solver 32.6 GB |
| 2026-12-09 | cubical-oracle: arm C on #65's cut (host nash). image-1 WSClean 3.7 (shared 16); solve-1 CubiCal f-slope as CARACal ships it, `--data-time-chunk 120 --dist-max-chunks 1` (shared 2, booked 155 GB) | cut | image-1 581 s; solve-1 5,709 s (1:35:08, one thread) | 3.0; 132.2 GB (CubiCal's estimate 154 GiB; at chunk 240 about 220 GB) | solve-1 waited 6.3 h for 155 GB unbooked |
| 2026-12-09 | cubical-oracle: rest of the chain on #65's cut (host nash). solve-2 CubiCal (shared 2); CubiCal side solves Cbare and Cw; QuartiCal O-ws (shared 16) rounds 1 and 2; rang Sd (shared 16) rounds 1 and 2; WSClean image-2 and image-3; post.sh (Q1 predict and images, score, flux, imgdiff; shared 16) | cut | 5,036 s; 4,215 / 4,249 s; 353 / 297 s; 360 / 346 s; 557 / 542 s; 858 s | 132.2; 132.1 / 132.2; 57.0 / 57.6; 78.6 / 78.6; 3.0 / 3.0; 4.9 GB | CubiCal one thread (no TBB in the stimela image) |
| 2026-12-09 | cal-layout #445: wheel builds (`arms.sh`; host nash, shared 4 slots, `CARGO_BUILD_JOBS=4`): thin (`tools/wheel/build.py`), PGO instrumented, e2e training (A1 small, instrumented), `llvm-profdata merge`, PGO profile-use, branch | main `effff6f4`, branch `ee004770` | thin 395.8 s; gen 399.7 s; train 87.9 s; merge 0.1 s; branch about 400 s | – | `results/cal-layout/build-times.tsv` |
| 2026-12-09 | cal-layout #445: `rang-core calibrate` on dev-smoke's flagged copy (`prof.sh`; host nash, shared 8 slots, `RAYON_NUM_THREADS=8`; small cut), thin / thin + PGO / branch, 3 plain runs each per hold, two holds, plus one gperftools-profiled run per arm | dev-smoke after flag, 256 ch | wall 160.5-224.9 s; user: thin 660.7-667.7, PGO 579.0-581.7, branch 612.9-617.7 s | 4.66 GB | `results/cal-layout/prof-times.tsv`, load in `retime-load.txt`; profiled runs not timings |
| 2026-12-09 | cal-layout #445: `tools/dev_bench.py` identity runs (host nash, shared 8 slots, `--threads 8`): dev-cal thin and branch side by side, then dev-smoke thin, branch | dev-cal, dev-smoke | dev-cal calibrate 1,033.0 / 1,041.5 s; dev-smoke calibrate 183.8 / 167.1 s, sum of stages 505.5 / 486.1 s | 5.45 GB (dev-cal) | single runs; `results/cal-layout/bench/` |
| 2026-12-09 | apply-one-pass (#441): `tools/dev_bench.py dev-smoke`, main fb8aa11e vs branch 6715d333 from one venv, two interleaved rounds, profiling shim `rang-core-prof` (host nash, shared 8, `--threads 8`, load 6-19) | dev-smoke | apply 74.4 / 54.1 -> 45.7 / 45.4 s | 4.89 / 4.91 GB | cut timing; `research/results/apply-one-pass/`; `differences: []` both rounds |
| 2026-12-09 | apply-one-pass (#441): `tools/dev_bench.py dev-cal --stages calibrate apply`, apply targets gcal / fcal+xcal, same arms (host nash, shared 8, `--threads 8`) | dev-cal | calibrate 973.4 / 966.7 vs 999.6 / 972.4 s; apply 292.6 / 286.5 -> 272.8 / 273.9 s | 5.02 / 5.03 GB | cut timing; `differences: []` both rounds |
| 2026-12-10 | apply-one-pass (#441): `tools/dev_bench.py dev-smoke --set data.processes=4`, main fb8aa11e vs branch 6715d333, one venv, plain `rang-core` (host nash, shared 8, `--threads 8`) | dev-smoke | apply 35.9 -> 32.8 s (229 / 242 % CPU) | - | cut timing, single runs; only `apply-casa` 28 -> 14 in apply/summary.json differs |
| 2026-12-10 | madflags-fold #435: wheel builds of main, fold and kernel (`build.sh`; host nash) | worktrees at fb8aa11e / 7a97f142 / 37a496f1 | 393 / 401 / 398 s | 1.7 GB | `research/results/madflags-fold/` |
| 2026-12-10 | madflags-fold #435: `rang-core selfcal` with `selfcal.solver_flags` on, main / fold / kernel (`chain.sh`, `chain2.sh`; host nash, shared 16 slots, nice 19, one arm at a time; cut timing) | #65's cut (`rang-cut-madflags.yaml`) | 2,766 / 2,628 / 2,350 s (CPU 15,321 / 14,120 / 13,962 s) | 30.3 / 53.8 / 30.7 GB | pass per round 219 / 139 / 14.6 s; FLAG, stores, 60 FITS equal; `runs/c-*` |
| 2026-12-10 | madflags-fold #435: the same, smoke cut | `rang-smoke-madflags.yaml`, 300 s | 352 / 341 / 307 s (CPU 1,494 / 1,466 / 1,441 s) | 8.61 / 11.38 / 8.44 GB | pass per round 26.6 / 22.5 / 2.7 s; all equal; `runs/s-*` |
| 2026-12-10 | madflags-fold #435: `tools/dev_bench.py` main / kernel, `solver_flags` off (host nash, shared 8 slots, `--threads 8`) | dev-smoke; dev-cal | dev-smoke stages 470 / 486 s; dev-cal calibrate 1,008 / 991 s | dev-smoke 4.55 GB, dev-cal 5.45 GB (both arms) | identity runs; dev-cal `differences: []`, dev-smoke two summaries (metadata) |
| 2026-12-10 | boxfilter-small #448: wheel builds main / branch / instrumented (`bx.sh`; host nash, shared 4 slots, `CARGO_BUILD_JOBS=4`) | main 9d2cbef3, branch d3900207 | 376.7 / 381.1 / 384.9 s; core clippy 27.3 s, `cargo test --release` 1,087.9 s | – | `results/boxfilter-small/build-times.tsv` |
| 2026-12-10 | boxfilter-small #448: dev-smoke flag stage (`dev_bench.py --stages flag`) and `rang-core calibrate` on one flagged copy, main / branch, 3 interleaved runs each (`drive.sh`; host nash, shared 8 slots, `--threads 8`, nice 19, load 9.5-16.2; cut timing) | dev-smoke | flag wall 104.7 / 99.2 s, user 629.7 / 595.1 s; calibrate wall 172.5 / 169.6 s (ranges overlap), user 617.2 / 592.4 s | flag 1.98 GB, calibrate 4.66 GB (both arms) | means of 3; `results/boxfilter-small/times.tsv`, load in `load.txt` |
| 2026-12-10 | boxfilter-small #448: `tools/dev_bench.py` identity runs main, branch (host nash, shared 8 slots, `--threads 8`) | dev-smoke | flag 104.5 / 101.3, calibrate 163.1 / 173.4, apply 63.2 / 48.8, image 64.9 / 62.6, selfcal 86.0 / 82.2 s | 4.55 GB | single runs; two summaries differ in metadata only; `results/boxfilter-small/ident-*` |
| 2026-12-09 | issue #70, pull request #72 ported: `tools/oracles/ninja/run.sh` run-01 (host glacier, WSL, 3 slots 6 GB shared), Stimela Ninja 0.2.0b1 | A1 small | 39 s of steps (script 40 s); `ninja run ...:chain` 5.3 s, the four commands by hand 5.0 s, rerun 1.0 s; failed image 2.7 s, resume 3.5 s; refusals 0.4 and 1.1 s; no `after` at 4 workers 0.5 s (fails, as expected), at 1 worker 5.2 s; the recipe at 4 workers 5.2 s | 406 MB (image) | every check met; [ninja-recipe.md](ninja-recipe.md) section 5.5 |
| 2026-12-10 | issue #70, pull request 451 after its review: `tools/oracles/ninja/run.sh` runs -01 (`dbd47192`) and -02 (`068b8c35`, main `fc26816a` merged in) (host glacier, WSL, shared: 6 slots 8 GB with the build, then 3 slots 6 GB), Stimela Ninja 0.2.0b1 | A1 small | -01: 40 s of steps (script 41 s), `ninja run ...:chain` 5.3 s, the four commands by hand 5.4 s, rerun 1.1 s; -02: 46 s of steps (script 48 s), chain 6.0 s, by hand 7.0 s, rerun 1.6 s; extension build before -01 153 s (`maturin develop --release`, 6 jobs, warm target) | 406 MB (image) | every check met in both; not a timing run; [ninja-recipe.md](ninja-recipe.md) section 5.6 |
| 2026-12-10 | gemclean-read-par (#440): `tools/dev_bench.py dev-img-3k`, main fb8aa11e vs branch eb07ae0f (v2), interleaved main-1, main-2, branch-3, main-3, branch-4 (host nash, shared 8, `--threads 8`, nice 19 / ionice -c3) | dev-img-3k | image stage 1,040.7 / 1,037.7 / 1,043.1 -> 1,010.3 / 993.1 s; GeMClean read 63.0 / 64.3 / 63.2 -> 15.5 / 14.7 s | 18.08-18.09 GB | cut timing; `results/gemclean-read-par/`; only interpreter path and binary hash differ; v1 32037f9c read 12.3 / 12.1 s |
| 2026-12-10 | gemclean-read-par (#440): `tools/dev_bench.py dev-smoke`, same arms, main-1..3 vs branch-3, branch-4 (v2) and branch-1, branch-2 (v1) | dev-smoke | sum of stages main 484.2 / 480.7 / 485.1 s, v2 475.1 / 557.1 s (branch-4 calibrate 233.7 s, host load); image read 6.5-6.7 -> 6.1-6.4 s (v1 1.3-1.4 s) | image 1.69 GB (v1 2.28-2.61 GB) | cut timing; identity as dev-img-3k |
| 2026-12-10 | cal-read-once #78: `rang-core calibrate` with `RANG_FIELD_CACHE` off and on (host nash, shared 8 slots, `--threads 8`, main 9d2cbef3; cut timings). Phase 1: one instrumented read-count run per arm (`counts.sh`); phase 2/2b: 3 interleaved `/usr/bin/time -v` runs per arm (`time.sh`) | dev-cal; dev-smoke after flag | counts: dev-cal stage 947.7 / 933.3 s, dev-smoke 159.1 / 159.6 s (instrumented); timed: dev-cal wall 945.2 / 942.4 s (user 2,098 / 2,043, sys 391 / 441 s), dev-smoke 156.2 / 159.6 s; six failed dev-cal runs rc 1 at 48.2-55.3 s (read-only MS copy) | 5.70 / 5.72 GB (dev-cal), 4.66 GB (dev-smoke) | off / on; outputs equal; `results/cal-read-once/` |
| 2026-12-10 | apply-overlap (#450): `tools/dev_bench.py dev-smoke`, base apply-one-pass 59d13e76 vs branch fbe414d3, two rounds, plain `rang-core` (host nash, shared 8, `--threads 8`, load 4-17) | dev-smoke | apply 42.8 / 43.9 -> 31.1 / 31.7 s (142 / 140 -> 190 / 184 % CPU) | 4.55 / 4.55 -> 4.86 / 4.66 GB | cut timing; `research/results/apply-overlap/`; equal but for the interpreter path in two summaries (two worktrees) |
| 2026-12-10 | apply-overlap (#450): `tools/dev_bench.py dev-cal --stages calibrate apply`, apply targets gcal / fcal+xcal, same arms (host nash, shared 8, `--threads 8`, load 4-22) | dev-cal | calibrate 1000.9 / 958.2 vs 974.2 / 947.1 s; apply 272.3 / 266.6 -> 172.0 / 207.7 s (157 / 159 -> 246 / 201 % CPU) | 4.68 / 4.68 -> 5.23 / 5.21 GB | cut timing; `differences: []` both rounds |
| 2026-12-10 | apply-overlap (#450): the same, `--set data.processes=4` (dev-cal with `data.memory_limit_gb=24`), single runs | dev-smoke, dev-cal | dev-smoke apply 30.4 -> 25.5 s (254 -> 290 %); dev-cal calibrate 1043.9 vs 1071.2 s, apply 172.6 -> 162.7 s (309 -> 338 %) | 1.58 -> 1.27; 4.66 -> 5.41 GB | cut timing; dev-cal `differences: []` |
| 2026-12-10 | apply-overlap (#450): `cal_pol.angle_table_at` per field, old vs new `cal_pol.py`, one venv (`angles2.py`; host nash, shared 1) | dev-smoke 4 fields, dev-cal 3 fields | 5.11 -> 0.14 s; 6.95 -> 0.16 s | - | same SHA-256 per field; the metadata scan itself 0.09 s on dev-smoke |
| 2026-12-10 | flux-gap-65-repeat: venv build from `ca514b2c` (`build.sh`; host nash, shared 8); stage (base copy + check, shared 1) | repo; #65's base (21 GB) | 396 s; 204 s | 1.7; 0.1 GB | `research/results/flux-gap-65-repeat/runs/` |
| 2026-12-10 | flux-gap-65-repeat: `rang-core selfcal` R+ (`solver_flags: quartical`, `-padding 1.3`), #65's cut, 2 rounds Sd (host nash, shared 16, not pinned) | #65's cut | 2,117 s (images 313-320 s, Sd solves incl. flag pass 326 / 316 s, pass 14.5 s per round) | 31.0 GB | single run, neighbour cores mean 4.5; not a timing comparison |
| 2026-12-10 | flux-gap-65-repeat: O* WSClean 3.7 (KERN SIF) + QuartiCal 0.2.7 L1, #65's argv (host nash, shared 16, not pinned) | #65's cut | 2,525 s (images 537-553 s, solves 446 / 451 s) | 87.5 GB | single run |
| 2026-12-10 | flux-gap-65-repeat: F1 `f1.py` (shared 2); #65 `score_all.sh` R+ vs O* (shared 16); `flux.py pair` (shared 4); Xg13 GeMClean (shared 16) (host nash) | three MSs; cut; final MFS images; O*'s run MS | 40 s; 1,464 s; 15 s; 337 s | 0.3; 4.9; 1.7; 14.1 GB | |
| 2026-12-10 | cal-concurrent #82 (host nash, shared; `RAYON_NUM_THREADS=8`): wheel builds (`arms.sh`, 4 slots); `prof.sh` dev_bench profiles (10 slots) dev-cal main / branch develop build, dev-smoke main / develop, dev-cal base / branch, dev-smoke base / branch; `time.sh` `rang-core calibrate` on dev-cal, 3 interleaved runs per arm (10 slots; small cut) | dev-cal, dev-smoke | builds 380.8 / 375.9 s; dev-cal calibrate 986.9 / 709.0 s, 951.0 / 697.1 s; dev-smoke calibrate 199.6 / 137.7 s, 160.7 / 139.5 s; timed base 947.2, 925.7, 963.3 s, branch 713.6, 717.7, 726.9 s | base 5.45 GB; branch 5.31 GB single, 6.96-7.44 GB parent and child | `results/cal-concurrent/times.tsv`, `prof/*/bench.json` |
| 2026-12-10 | apply-rust-chunk (#450 step 2): `tools/dev_bench.py dev-smoke --stages flag calibrate --keep` (prep), main dfdeffbd (host nash, shared 8, `--threads 8`) | dev-smoke | flag 93.0 s, calibrate 150.5 s | - | cut timing; `research/results/apply-rust-chunk/`; venv build (uv, release extension) 434 s |
| 2026-12-10 | apply-rust-chunk (#450 step 2): `rang-core apply` under `probe.py` (phase timers), overlapped vs serial loop, 2 runs each, plus py-spy `--gil` and `--idle --native` runs (host nash, shared 8, `RAYON_NUM_THREADS=8`, load 4-14) | dev-smoke after calibrate | overlapped 36.8 / 34.5 s (loop 17.8 / 16.1 s), serial 43.7 / 45.9 s (loop 24.0 / 27.1 s); py-spy 40.2 s (`--gil`), 49.5 s (`--native`) | 4.98 / 4.99 GB; 4.97 / 4.97 GB | cut timing; no GIL contention; `research/results/apply-rust-chunk/` |
| 2026-12-10 | gpu-parity-weekly: `tools/gpu_parity_weekly.py --any-time` by hand, first run (new worktree and venv; `gpu_parity.py` build under the heavy lock, shared 4 slots, host full at 16/16 so most of it was the lock queue; GPU booked inside a 4-slot hold) on origin/main dfdeffbd | public fixture + 7 Rust GPU tests + `test_x2_gpu.py` | 87 min wall (build incl. lock waits 4981 s, booked 227 s, GPU held 17 s) | - | PASS: RTX 4070 Ti Vulkan F32 + F64, 7 Rust tests, pytest 7 passed 1 skipped, fixture f64 dirty 8.9e-16 / PSF 9.4e-16 of peak; the wrapper then died echoing cargo output to a cp1252 stdout (fixed, record `outputs/gpu-parity/20261210T101833Z.json`) |
| 2026-12-10 | gpu-parity-weekly: `tools/gpu_parity_weekly.py --any-time --no-build` by hand after the fix, existing worktree refreshed to origin/main, stdout to a file (host glacier, shared 4 slots, GPU booked) | public fixture + GPU tests | 9 s in `gpu_parity.py`, 15 s wrapper | - | PASS; f64 dirty 8.9e-16, PSF 9.4e-16 of peak; record `outputs/gpu-parity/20261210T114725Z.json` |
| 2026-12-10 | gemclean-read-floor (#453): `tools/dev_bench.py dev-smoke`, main c85a3717 vs branch d4353f8f, interleaved main-1, branch-1, ..., branch-3 (host nash, shared 8, `--threads 8`, nice 19 / ionice -c3) | dev-smoke | sum of stages 442.9 / 436.8 / 440.0 -> 422.6 / 430.9 / 427.5 s; image stage 63.6 / 63.1 / 70.9 -> 58.9 / 60.1 / 61.4 s; image read 3.94 / 3.87 / 4.40 -> 1.16 / 1.19 / 1.28 s | image 1.69 -> 1.93 / 1.86 / 1.80 GB | cut timing; identity, `research/results/gemclean-read-floor` |
| 2026-12-10 | gemclean-read-floor (#453): `tools/dev_bench.py dev-img-3k`, same arms (control: six workers in both) | dev-img-3k | image stage 993.6 / 978.5 / 987.8 -> 984.6 / 972.4 / 996.0 s; GeMClean read 9.32 / 9.21 / 9.23 -> 9.05 / 8.83 / 9.48 s | 18.08-18.10 GB | cut timing; identity, `research/results/gemclean-read-floor` |
| 2026-12-10 | skip-filled-b (#92): `maturin build --release` of main dfdeffbd and branch f68b5306 (`nash.sh build`; host nash, heavy lock shared 8 slots, nice 19 / ionice -c3) | repo | main 392.2 s, branch 380.5 s (incl. venv install) | - | cold target dirs in the run root; `results/skip-filled-b/dev-cal/build-*.log` |
| 2026-12-10 | skip-filled-b (#92): `score.py` on UHF gate tables D and H, rang against CASA Xf/Df (host nash, shared 1 slot) | D, H calibrate tables | D 15.3 s, H 6.6 s | 0.62 / 0.59 GB | reads tables only; `results/skip-filled-b/time-score-*.txt` |
| 2026-12-10 | skip-filled-b (#92): `tools/dev_bench.py dev-cal` (calibrate) main-1 (main dfdeffbd), off-1, on-xd-1 (Xf, Df `skip_filled_b`), on-kxd-1 (plus KCROSS), branch f68b5306 (host nash, shared 8 slots, `--threads 8`, nice 19 / ionice -c3) | dev-cal | calibrate 891.0 / 893.2 / 912.7 / 893.8 s; copy 103.5 / 44.1 / 42.3 / 73.4 s | 5.47 / 5.45 / 5.45 / 5.45 GB | cut timing, single runs; main-1 and on-kxd-1 concurrent; off-1 `differences: []` against main-1; `results/skip-filled-b/dev-cal/bench/` |
| 2026-12-10 | skip-filled-b (#92): `compare_92.py` (4 pairs) and `kx.py` (3 pairs) on the dev-cal runs (host nash, shared 1 slot) | dev-cal calibrate tables | 0.4-7.9 s each | 0.05 GB | `results/skip-filled-b/dev-cal/cmp/` |
| 2026-12-10 | skip-filled-b (#92) after merging main: `maturin build --release` of main 2813d0fc and branch f4804ad4 (`merge-2/nash.sh build`, in parallel; host nash, heavy lock shared 10 slots, nice 19 / ionice -c3) | repo | main 393.3 s, branch 393.1 s | - | `research/results/skip-filled-b/merge-2/` |
| 2026-12-10 | skip-filled-b (#92) after merging main: `tools/dev_bench.py dev-cal` (calibrate) main-1, off-1, on-c-1 (KCROSS, Xf, Df `skip_filled_b`, concurrent), on-s-1 (`RANG_CAL_CONCURRENT=0`), two lanes at once (host nash, shared 10 slots / 16 GB, `--threads 8`, nice 19 / ionice -c3) | dev-cal | 715.7 / 677.1 / 703.7 / 900.2 s | 5.31-5.44 GB | `research/results/skip-filled-b/merge-2/`; off vs main and serial vs concurrent `differences: []` |
| 2026-12-10 | reader-reuse (#439): `tools/dev_bench.py dev-smoke` x3, `dev-img-3k`, `dev-cal`, main dfdeffbd vs branch 9c4b2ec9, run one at a time M B M B M B (**host nash**, shared 8, `--threads 8`, load 3-32; quick check overlapped r1 and r2 main) | dev-smoke; dev-img-3k; dev-cal | dev-smoke flag 95.4 / 98.3 / 96.4 -> 94.9 / 100.5 / 93.5 s (read 3.00 / 3.22 / 3.07 -> 2.62 / 2.56 / 2.49), apply 28.0 / 27.5 / 27.8 -> 28.1 / 27.0 / 27.4 s (read 3.20 / 3.28 / 3.35 -> 2.82 / 2.68 / 2.62), image 63.9 / 64.0 / 63.8 -> 62.3 / 63.5 / 63.2 s (GeMClean read 4.10 / 4.10 / 4.08 -> 3.18 / 3.40 / 3.31); dev-img-3k image 971.3 -> 981.4 s (read 9.44 -> 9.32, parallel since #440); dev-cal calibrate 960.4 -> 932.6 s (read 172.9 -> 160.3) | equal per stage (dev-smoke apply 4.83 -> 4.86 GB; dev-img-3k 18.08 GB) | cut timings; dev-cal `differences: []`, others summaries only |
| 2026-12-10 | reader-reuse (#439): `read_micro.py` on a dev-smoke MS copy, warm cache, 3 runs per arm (host nash, shared 2) | dev-smoke, 298,809 rows x 256 ch | range 4.64-4.79 -> 3.62-3.75 s, rows 5.10-5.15 -> 3.69-3.88 s, rows_slice 1.16-1.20 -> 0.76-0.77 s (read calls only) | - | same SHA-256 per pattern; user 2.7-5x lower, sys about equal |
| 2026-12-10 | reader-reuse (#439): `tools/check_all.py --quick` in a nash worktree of 9c4b2ec9 under `heavy_lock.py run --slots 8 --mem 16` (**host nash**) | branch tree | 1,957 s (2,380 s with lock wait) | 3.0 GB | PASS; pytest 2507 passed, 79 skipped |
| 2026-12-10 | reader-reuse-2 (#461, #460): `tools/dev_bench.py dev-smoke` x3 and `dev-cal` x3, arms main 505b0023, bool 728c7631, reuse 455d956f, run one at a time M B R (**host nash**, shared 8, `--threads 8`, load 5-21) | dev-smoke; dev-cal | dev-smoke flag 89.7-125.0 s, apply 25.8-31.7 s; dev-cal calibrate 643-731 s; flag `read` 2.49-2.62 -> 2.10-2.13 s (bool) | flag 1.89 / 1.89 / 2.16 GB, apply 4.86 / 4.86 / 5.68 GB, dev-cal calibrate 5.31 / 5.31 / 6.34 GB | identical outputs; #461 kept, #460 dropped (`research/results/reader-reuse-2/`) |
| 2026-12-10 | reader-reuse-2 (#461, #460): `read_micro.py` on a dev-smoke MS copy, warm cache, 3 runs per arm (host nash, shared 2) | dev-smoke, 298,809 rows x 256 ch | flag_range 0.61 -> 0.235 s, flag_rows 0.65 -> 0.28 s (#461); range 3.02 -> 1.44 s, rows 3.15 -> 1.97 s into reused buffers (#460) (read calls only) | - | same SHA-256 every arm |
| 2026-12-10 | reader-reuse-2: `tools/check_all.py --quick` in a nash worktree of 378a5d82 under `heavy_lock.py run --slots 8 --mem 16` (**host nash**) | branch tree | 2,093 s (2,404 s with lock wait) | - | PASS; pytest 2569 passed, 81 skipped |
| 2026-12-10 | flaky-tests (#452): `cargo test --test gemclean_memlimit estimate_bounds` loops, Rust 1.93.1 (host nash, shared 3 / 14 slots, nice 19, ionice -c3) | test fixture, 256² / 1024² | debug 256²: 47-48 s per run; debug 1024²: 183 s; release 256²: 2.7 s, 512²: 3.9 s, 768²: 5.6 s, 1024²: 8.2-9.4 s one at a time; builds: debug 54 s, release 413-629 s | - | cut timing; 9d2cbef3 debug 256² failed 19 of 36; `research/results/flaky-tests/` |
| 2026-12-10 | flaky-tests (#452): the same test, release, Rust 1.93 (host glacier, shared 3-6 slots, two other checks running) | test fixture, 1024² | 4.0-4.2 s one at a time; 30 runs three at once 910 s wall incl. lock wait; release build of the test 354 s | - | 30 of 30 passed |
| 2026-12-10 | flaky-tests (#449): `test_confirmed_run_backs_up_then_runs` loops, 4 at once (host glacier, shared 4 slots) | w2 MS | 460 runs pre-#438 walk 588 s wall (4.9-6.1 s per run), 460 runs main 457 s (3.7-5.8 s) | - | all passed; the #438 stress test 0 / 30 before, 30 / 30 after |
| 2026-12-10 | writer-spans (#442): `tools/dev_bench.py` through `phase_timer.py` (`rang-core-timed`), main dfdeffbd vs branch cc298943, 3 interleaved rounds per lane, two lanes at once (host nash, shared 9 slots, `--threads 8`, nice 19, load 6-27) | dev-cal `--stages flag calibrate apply`; dev-smoke | dev-cal flag 543.0 / 539.6 / 545.2 -> 519.2 / 503.2 / 490.2 s, calibrate 862.2 / 851.2 / 845.2 -> 790.7 / 774.3 / 760.5 s, apply 154.0 / 194.9 / 147.2 -> 119.8 / 122.6 / 119.1 s, flag-stage FLAG putcol 87.4 / 87.1 / 86.8 -> 5.0 / 5.1 / 5.0 s; dev-smoke flag 129.5 / 94.4 / 93.3 -> 88.3 / 99.4 / 84.2 s, apply 29.0 / 27.7 / 29.9 -> 20.6 / 21.8 / 21.6 s, FLAG putcol 12.9 -> 1.1 s | flag 5.15 / 1.89 GB both arms; apply dev-cal 5.3 -> 5.7, dev-smoke 4.6-4.8 -> 5.0-5.1 GB | cut timing; `research/results/writer-spans/`; dev-cal `differences: []` x3, dev-smoke summaries differ only in `gemclean_sha256` and the worktree path |
| 2026-12-10 | gemclean-reorder-par (#447): `gemclean -pol IQUV -join-polarizations -reorder`, dev-smoke MS copy field 3, DATA, 1536^2, 2 joined channels, `-j 8`; main 2813d0fc vs branch 03ecc845 interleaved main-1, branch-1, ..., branch-3 (host nash, shared 8 slots, nice 19 / ionice -c3) | dev-smoke MS | GeMClean wall 112.6 / 113.2 / 112.3 -> 95.8 / 96.6 / 95.3 s; read 21.35 / 22.01 / 21.52 -> 5.48 / 5.48 / 5.40 s | 1.433 / 1.433 / 1.432 -> 1.444 / 1.438 / 1.438 GB | cut timing; 51 FITS equal to main-1 in every run, `research/results/gemclean-reorder-par` |
| 2026-12-10 | gemclean-reorder-par (#447): `cargo test --release --test gemclean_memory`, main 2813d0fc and branch 03ecc845 (host nash, shared 8 slots) | test cases | 35.2 s (branch), 38.6 s (main) test time after the build | `-reorder` peak heap 220.5 -> 123.5 MB | 4 of 4 pass on both |
| 2026-12-10 | gate-sd-selfcal (#459): `tools/output_hash_gate.py` with the `selfcal-sd` case (host glacier, Windows, shared 4) | A1 small, 6 stages + Sd round | 39.3-42.6 s (3 compare runs; `selfcal-sd` 17.9-21.6 s); 30.1 s with the pass turned off (`selfcal-sd` 6.3 s) | - | 324 hashes equal in every run |
| 2026-12-10 | gate-sd-selfcal (#459): the same (host nash, shared 4, nice 19) | A1 small, 6 stages + Sd round | 44.4-50.3 s (2 compare runs after `--add`; `selfcal-sd` 13.6-20.8 s) | - | PASS |
| 2026-12-10 | apply-setup (#457): `probe.py` apply probes on prepared copies (base origin/writer-spans 88433209 vs branch cd645a38, 3 interleaved per fixture) and `tools/dev_bench.py` pairs (dev-smoke all stages x2, dev-cal `--stages calibrate apply` x1); host nash, shared 8 slots, `--threads 8`, nice 19, load 7-15 | dev-smoke, dev-cal | flag-version `_create` 1.78-1.84 -> 0.24-0.28 s (dev-smoke), 3.30-3.35 -> 0.43-0.44 s (dev-cal); save 3.8-3.9 -> 2.4-8.2 s wall (2.2-2.4 s CPU), 16.6 -> 14.3-16.6 s (13.5-14.3 s CPU); apply 20.6 / 20.2 / 21.5 -> 26.2 / 20.5 / 20.3 s, 118.6 / 118.9 / 122.1 -> 115.2 / 121.9 / 119.3 s | apply 4.9-5.2, 5.77 GiB both arms | cut timing; `research/results/apply-setup/`; `differences` `[]` after recheck in all 3 pairs |
| 2026-12-10 | df-determinism: `tools/dev_bench.py dev-cal` (calibrate) on main 4045a261, arms a (default), b (repeat), c (`data.memory_limit_gb` 2.4), d (`--threads 2`), e (c with `RANG_CAL_CONCURRENT=0`), k (a with `--keep` and the recipe dump); host nash, shared 10 slots / 16 GB, nice 19 / ionice -c3; wheel build 384 s (4 slots) | dev-cal | 684.7 / 689.6 / 1,189.1 / 1,188.0 / 1,742.5 / 736.5 s | 5.31 / 5.31 / 1.90 / 5.32 / 2.41 / 5.31 GB | `research/results/df-determinism/`; b, d, k vs a `[]`; c differs (B, Df, Kcross `err_ns`); e vs c `[]` |
| 2026-12-10 | df-determinism: `df_blocks.py`, Df alone from arm k's recipe at 8 / 4 / 2.4 GiB (planned read blocks 4,953 / 2,222 / 1,130 rows) and crossed (8 GiB with 1,130, 2.4 GiB with 4,953); host nash, shared 10 slots / 16 GB | dev-cal field J1939-6342, 294,903 rows | Df 77.6 / 78.3 / 610.0 s; crossed 93.8 / 903.2 s | - | `research/results/df-determinism/`; the table follows the read block only |
| 2026-12-10 | gemclean-mem-464 (#464): `cargo test --release --test gemclean_memory -- --test-threads 1`, build included, at 6 merges of main plus 4 arms at `564d0cc0` (host nash, shared 8 slots, nice 19) | test cases | 434-448 s per point (build and test) | `-no-reorder` peak heap 307 -> 413 MB at #453; 404-411 -> 354 MB with the fix | 10 of 10 pass |
| 2026-12-10 | gemclean-mem-464 (#464): the same test, main `564d0cc0` and the fix (host glacier, Windows, shared 8) | test cases | 35.6 s (main), 36.2 s (fix) test time | `-no-reorder` 410.7 -> 356.1 MB, `-reorder` 121.0 -> 110.9 MB | 4 of 4 pass |
| 2026-12-10 | gemclean-mem-464 (#464): `gemclean` on dev-smoke field 3, 1536², 2 joined channels, main vs fix, 2 runs each (host nash, shared 8 slots, nice 19) | dev-smoke MS copy | IQUV `-reorder` 94.9-99.5 s (read 5.73-5.89 -> 5.19-5.37 s); Stokes I `-no-reorder` 28.2-29.5 s (read 1.23-1.30 -> 0.71-0.77 s) | 1.40-1.42 GB (IQUV), 1.81 -> 1.77 GB (I) | FITS equal in all 8 runs |
| 2026-12-10 | reorder-one-pass (#465): `gemclean -pol IQUV -join-polarizations -reorder`, dev-smoke MS copy field 3, DATA, 1536^2, 2 joined channels, `-j 8`; main 564d0cc0 vs branch 324c01d1 interleaved, 3 pairs (host nash, shared 8 slots, nice 19 / ionice -c3) | dev-smoke MS | GeMClean wall 97.1 / 96.2 / 97.2 -> 94.9 / 96.9 / 96.1 s; read 5.86 / 5.67 / 5.63 -> 4.48 / 4.58 / 4.80 s | 1.437 / 1.434 / 1.439 -> 1.454 / 1.455 / 1.444 GB | cut timing; 51 FITS equal to main-1 in every run, `research/results/reorder-one-pass` |
| 2026-12-10 | reorder-one-pass (#465): the same with `-pol I` (3 pairs) and with `-pol IQUV -reorder`, no joined polarisations (1 pair) (host nash, shared 8 slots) | dev-smoke MS | `-pol I` wall 28.98 / 29.30 / 29.21 -> 29.47 / 29.56 / 29.49 s, read 1.25-1.28 -> 1.24-1.38 s; MF wall 101.7 -> 100.6 s, read 7.13 -> 6.57 s | `-pol I` 1.84 GB both; MF 1.478 -> 1.466 GB | cut timing; all FITS equal to main-1 |
| 2026-12-10 | reorder-one-pass (#465): `cargo test --release --test gemclean_memory`, main 564d0cc0 and branch dc3a613f / 324c01d1 (host nash, shared 8 slots) | test cases | 34.4 s (main), 39.1 s (dc3a613f), 33.5 s (324c01d1) test time after the build | `-reorder` peak heap 121.9 -> 218.7 (dc3a613f) -> 58.9 MB (324c01d1) | 4 of 4 (main), 5 of 5 (branch) pass |
| 2026-12-10 | reorder-one-pass (#465) after merging main: `gemclean` on dev-smoke field 3, 1536², 2 joined channels, `-j 8`; main c872c33e vs merge b8d03d19, IQUV joined `-reorder`, `-pol I` `-no-reorder`, IQUV not joined `-reorder`, 2 interleaved runs each (host nash, shared 8 slots, nice 19 / ionice -c3) | dev-smoke MS copy | IQUV joined read 5.20 / 5.32 -> 4.86 / 4.32 s, wall 96.4-97.0 s both; I read 0.74-0.75 -> 0.77-0.80 s, wall 28.8-29.5 s; not joined read 7.17 / 14.35 -> 6.53 / 15.33 s (second pair on a loaded host) | 1.435-1.453 GB (IQUV), 1.81 GB (I), 1.476-1.496 GB (not joined) | cut timing; every FITS equal to main-1; build 398 s (main), 408 s (merge) |
| 2026-12-11 | reorder-one-pass (#465): `cargo test --release --test gemclean_memory`, merge 4adfdf7f (host glacier, Windows, shared 4 slots / 8 GB) | test cases | 385 s with the build, 11.6 s test time | `-reorder` 58.1 MB, `-no-reorder` 356.1 MB peak heap | 5 of 5 pass |
| 2026-12-11 | reorder-one-pass (#465): `tools/check_all.py --quick` on merge 4adfdf7f (host nash, its own lock, nice 19 / ionice -c3) | repo | 1,992 s (lock wait excluded) | - | PASS: core 423, pytest 2,584 passed, gain-hash and output-hash gates PASS |
| 2026-12-11 | reorder-one-pass (#465) third merge: the same 12 interleaved `gemclean` runs, main b9daa170 vs merge d7ffd20f (host nash, shared 8 slots, nice 19 / ionice -c3) | dev-smoke MS copy | IQUV joined read 7.29 / 5.35 -> 4.50 / 4.39 s, wall 95.6-98.6 s both; I read 1.37 / 0.71 -> 0.92 / 0.70 s, wall 28.8-31.2 s; not joined read 7.27 / 6.99 -> 6.53 / 6.49 s, wall 101.6-103.3 s; build 405 s (main), 416 s (merge) | 1.43-1.46 GB (IQUV), 1.81 GB (I), 1.47-1.49 GB (not joined) | cut timing; every FITS equal to main-1 |
| 2026-12-11 | reorder-one-pass (#465): `gemclean_memory` main b9daa170 / merge d7ffd20f (nash, shared 8) and d7ffd20f on glacier (Windows, shared 4 / 8 GB, 265 s with the build); `check_all.py --quick` on d7ffd20f (nash) | test cases; repo | test 33.9 / 33.0 s (nash), 11.1 s (Windows); check 1,962 s | `-reorder` 106.0 -> 53.9 MB (nash), 57.9 MB (Windows) | 4/4, 5/5, 5/5 pass; check PASS |
| 2026-12-10 | avg-determinism (#468): `tools/dev_bench.py dev-cal --threads 8`, calibrate, main 564d0cc0 against branch faf749b8 (host nash, shared 10 slots, nice 19) | dev-cal | calibrate 568.5 / 597.8 s (main), 575.6 / 571.0 s (branch); 1,070.2 s at `memory_limit_gb` 2.4 (branch) | 5.31 GB both; 1.90 GB at 2.4 | branch 2.4 GiB equals default except summary.json; branch vs main B, Df, CORRECTED_DATA at <= 1.5e-7 rel |
| 2026-12-10 | avg-determinism (#468): `tools/determinism_matrix.py` averaged arm, generate + base --average + 3 labels (host nash, shared 2-4 slots) | A1 small | 177 s (branch build), 212 s (main build) | - | branch identical; main differs in selfcal at 0.72 GiB |
| 2026-12-10 | cal-concurrent-win (#455): `tools/dev_bench.py dev-smoke --stages flag calibrate --threads 8` on c3bef3e6, `RANG_CAL_CONCURRENT=0` vs `1`, 3 interleaved per arm; host glacier (Windows), shared 10 slots / 16 GB beside other checks; also `check_all.py --quick` 1,609 s (first build of the worktree) | dev-smoke (copied from nash) | calibrate serial 61.2 / 58.5 / 55.3 s, concurrent 49.3 / 50.8 / 49.3 s (median 58.5 -> 49.3 s); flag 33.9-35.7 s both | not recorded (Windows) | cut timing; `research/results/cal-concurrent-win/`; `differences: []` in 3 of 3 pairs |
| 2026-12-10 | madflags-speed (#466): `tools/output_hash_gate.py --json`, then the `selfcal-sd` round alone on the after-image copy, base 564d0cc0 vs branch 9974094d, 3 interleaved rounds (host glacier, exclusive, 4 threads) | A1 small | gate 38.9 / 36.3 / 37.0 -> 26.5 / 25.5 / 28.9 s; `selfcal-sd` 18.23 / 17.07 / 17.52 -> 5.78 / 5.67 / 6.41 s; Sd round alone 17.94 / 17.50 / 17.83 -> 7.20 / 5.79 / 5.96 s; `_or_flags` 15.41 -> 0.032 s (cProfile, shared) | - | cut timing; every run PASS, no reference change; `research/results/madflags-speed` |
| 2026-12-10 | madflags-speed (#466): `tools/dev_bench.py dev-smoke --set 'selfcal.terms=[{"type": "Sd", "solint": 120}]' --set selfcal.average_time=false`, main 564d0cc0 vs branch, M B M B M B (host nash, shared 8 slots, `--threads 8`, nice 19 / ionice -c3, load 12-21) | dev-smoke | selfcal 129.4 / 145.4 / 132.1 -> 111.9 / 112.2 / 130.1 s, its apply (incl. the FLAG write) 36.3 / 54.6 / 43.9 -> 20.5 / 19.1 / 38.3 s, solve 44-46 s both | selfcal 5.16-5.24 -> 5.34-5.35 GB | cut timing; `0 differences` x5 against main-1; a first try without `average_time=false` was refused by the config check |
| 2026-12-11 | weights-par (#470): `tools/dev_bench.py dev-img-3k`, main 517f1151 vs branch f4b8d5de, M B B M M B (host nash, shared 8 slots / 24 GB, `--threads 8`, nice 19 / ionice -c3; another 8-slot job for part of the block) | dev-img-3k | image stage 1,009.5 / 985.9 / 984.8 -> 986.1 / 984.9 / 975.9 s; GeMClean weights 33.53 / 30.51 / 30.33 -> 29.26 / 29.39 / 24.19 s | 18.08-18.09 GB | cut timing; every FITS equal; also dev-smoke M, B (weights 2.59 -> 1.82 s), release wheel builds main 422 s / branch 403 s, `cargo test --lib weights::` 358 s with build; `research/results/weights-par` |
| 2026-12-11 | weights-par (#470): `python3 tools/check_all.py --quick` on ed606920 (host nash, nice 19 / ionice -c3, the check's own shared lock) | - | 1,995 s (lock wait excluded), PASS: Rust 423 passed, pytest 2,584 passed / 81 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-11 | weights-split-496 (#496): `tools/dev_bench.py dev-img-3k`, main 37cc0ca6 vs branch acd061f9, M B B M M B (host nash, shared 8 slots / 24 GB, `--threads 8`, nice 19 / ionice -c3) | dev-img-3k | image stage 976.4 / 978.7 / 981.5 -> 955.7 / 955.4 / 964.1 s; GeMClean weights 25.26 / 29.84 / 27.62 -> 9.22 / 9.13 / 7.55 s; GeMClean wall 963.4 / 965.5 / 965.7 -> 943.5 / 943.1 / 951.1 s | 18.08-18.09 GB (report peak 19.41-19.43 GB both arms; weights phase 16.5 -> 14.5 GB) | cut timing; every FITS equal; `research/results/weights-split-496` |
| 2026-12-11 | weights-split-496 (#496): `tools/dev_bench.py dev-smoke`, main 37cc0ca6 vs branch acd061f9, M B (host nash, shared 8 slots / 16 GB, `--threads 8`, nice 19 / ionice -c3) | dev-smoke | total 466.8 -> 463.7 s; image stage 59.4 -> 58.2 s, selfcal 62.7 -> 61.2 s; GeMClean weights 1.92 -> 0.84 s | 5.18 GB (apply) | cut timing, one run per arm; outputs equal |
| 2026-12-11 | weights-split-496 (#496): `gemclean` on a copy of dev-smoke (field 3, 1,536² at 6″, 2 channels joined, `-niter 2000`, `-j 8`), `-weight uniform` and `-weight briggs 0 -no-mf-weighting`, main vs branch (host nash, shared 8 slots / 16 GB, nice 19 / ionice -c3) | dev-smoke | uniform 28.5 -> 27.7 s (weights 1.98 -> 0.89 s); per-channel weights 28.0 -> 27.7 s (weights 1.86 -> 1.49 s) | 1.85-1.86 GB | cut timing, one run per arm; 15 of 15 FITS equal in each pair |
| 2026-12-11 | weights-split-496 (#496): release wheels (`maturin 1.16.0 build --release --locked`) of main 37cc0ca6 and branch acd061f9; `cargo test --release --locked --lib -j 8 -- weights:: split_channels` (host nash, shared 8 slots / 16 GB, nice 19 / ionice -c3) | repo | wheels 384.0 / 381.7 s; unit tests 306.7 s with build, 10 passed | - | - |
| 2026-12-11 | weights-split-496 (#496): timers-only `gemclean` builds, dev-img-3k `-niter 0 -channels-out 8 -j 8`, base-1, base-2 (37cc0ca6) and branch-1 (acd061f9) (host nash, shared 8 slots / 24 GB, nice 19 / ionice -c3) | dev-img-3k | wall 247.3 / 254.2 / 227.8 s; weights 31.77 / 37.30 / 8.86 s (base includes the profile's own counting pass, about 6 s); branch build 350 s | - | profile, not a timing claim; 45 of 45 FITS equal across the three |
| 2026-12-11 | weights-split-496 (#496): `python tools/check_all.py --quick` on 7dc53826 (host glacier, Windows, the check's own lock) | - | 1,918 s, PASS: Rust 23 + 428 passed, pytest 2,537 passed / 152 skipped, gain-hash and output-hash gates PASS, Linux leg 167 passed | - | quick check |
| 2026-12-10 | apply-calwt-fast (#469): `rang-core apply` alone (`apply.calwt=true`) on fresh copies of one prepared MS, main 135d3a53 vs branch 5e705a7d, M B M B M B (host nash, shared 8 slots / 24 GB, 8 threads, nice 19 / ionice -c3, load 4-25) | dev-cal, dev-smoke | dev-cal 373.2 / 368.3 / 362.4 -> 129.6 / 118.0 / 121.9 s; dev-smoke 38.6 / 41.1 / 45.0 -> 31.1 / 25.5 / 22.6 s | dev-cal 11.85-11.90 -> 6.25-6.26 GiB; dev-smoke 7.36 -> 5.26-5.76 GiB | cut timing; MS hashes equal in all 8 arms per fixture; dev_bench `differences: []` (dev-smoke after recheck); `research/results/apply-calwt-fast/` |
| 2026-12-10 | crosshand-par (#484): `probe.py` (`cal_kcross_solve`, `cal_xf_solve` alone, 40,000 rows x 1,024 channels, seed 484, 1 and 2 intervals, `RAYON_NUM_THREADS` 1 / 10, 3 repeats), main 564b4ba8 vs branch baad888d (host nash, shared 10 slots / 16 GB, nice 19 / ionice -c3) | synthetic | 1 interval, 10 threads: KCROSS 3.23 / 2.60 / 2.57 -> 0.44 / 0.34 / 0.32 s (1.00 -> 7.8-8.4 cores), Xf 3.73 / 4.08 / 3.86 -> 0.50 / 0.49 / 0.50 s; 2 intervals: KCROSS 1.69 / 1.27 / 1.29 -> 0.62 / 0.31 / 0.34 s, Xf 2.02 / 1.95 / 2.08 -> 0.48 / 0.50 / 0.48 s; 1 thread equal within 10 % | 4.3 GB arrays | kernel timing; wheel builds 381 s (main) and 384 s (branch), 10 slots; output SHA-256 equal across arms and thread counts; `research/results/crosshand-par/` |
| 2026-12-10 | crosshand-par (#484): `tools/dev_bench.py dev-cal` (calibrate) main 564b4ba8 vs branch baad888d, interleaved M B M B M B (host nash, shared 10 slots / 16 GB, `--threads 8`, nice 19 / ionice -c3, quick check overlapping) | dev-cal | calibrate 602.5 / 570.6 / 563.2 -> 633.8 / 569.2 / 587.9 s; Kcross solve 0.102 / 0.099 / 0.104 -> 0.044 / 0.044 / 0.045 s, Xf solve 0.144 / 0.125 / 0.125 -> 0.053 / 0.050 / 0.049 s; Kcross term 31.5 / 30.9 / 31.7 -> 87.1 (write 53.2) / 31.5 / 33.1 s, Xf term 32.9 / 31.7 / 31.8 -> 32.3 / 32.7 / 34.9 s | 5.31 GB all | cut timing; `differences: []` x5 against main-1; `calibrate.average_time: false` refused (K needs 55.1 GiB, Kcross 27.9 GiB at the 8 GiB limit); `research/results/crosshand-par/` |
| 2026-12-10 | flagversion-save (#467): `savebench.py` (`flagversions.save` alone, 3 interleaved rounds x 3 saves), `probe.py` apply probes on prepared copies (3 interleaved per fixture, with and without `sync` before apply), strace of one save, `tools/dev_bench.py` pairs (dev-smoke all stages, dev-cal `--stages calibrate apply`); main 564b4ba8 vs branch d18f29d7; host nash, shared 8 slots, `--threads 8`, nice 19, load 8-20 | dev-smoke, dev-cal | save 2.27 -> 1.31 s (dev-smoke), 13.97 -> 5.99 s (dev-cal) median, `_fsync_tree` 0.01-0.54 s; apply (probes, sync) 21.1 / 19.0 / 19.6 -> 22.1 / 18.9 / 19.4 s, 123.2 / 130.3 / 120.9 -> 111.0 / 109.6 / 111.4 s; apply (probes, no sync) 19.6 / 20.3 / 21.5 -> 18.7 / 18.0 / 19.9 s, 120.0 / 119.9 / 120.0 -> 115.0 / 111.7 / 109.0 s; dev_bench apply 21.2 -> 36.4 s, 118.2 -> 134.9 s at equal CPU (one run each) | apply 4.7-5.2 / 5.72-5.79 GiB both arms | cut timing; `research/results/flagversion-save/`; `differences` `[]` after recheck; quick check PASS 1869 s (d18f29d7), 1899 s (73858d60) |
| 2026-12-11 | bool-decode-490 (#490): `flag_micro.py` (FLAG in 8,000-row ranges and 8 baseline blocks, 3 warm runs) and `savebench.py` (3 saves) per round, 3 interleaved rounds, main 2256c68b vs a probe that fills instead of decoding; `decode_bench.rs` (3 runs); host nash, shared 8 slots / 24 GB, nice 19 / ionice -c3, load 5-14 | dev-cal (symlink tree) | `flag_range` 1.766 -> 1.708 s, `flag_rows` 2.052 -> 1.995 s (median of 9; decode about 0.06 s of the read); save 5.16 -> 5.06 s (noise); wheel builds about 7 min each, 8 slots | - | cut timing; null result, no code change; `research/results/bool-decode-490/` |
| 2026-12-11 | gemclean-floor-489 (#489): `cargo test --release --test gemclean_memory` 3 interleaved runs per arm (main 9388aac8, main with floor 1, branch 54e9deb7) and dev-smoke field 3 `gemclean` 1536² `-j 8` Stokes I `-no-reorder` / IQUV `-reorder`, main vs branch, 2 interleaved runs (host nash, shared 8 slots / 16 GB, nice 19 / ionice -c3) | dev-smoke field 3 | memory test 57-72 s per run once built (about 450 s with the build); Stokes I wall 28.7 / 29.2 -> 29.0 / 29.0 s, read 0.70 / 0.67 -> 0.71 / 0.73 s; IQUV wall 95.9 / 95.1 -> 94.5 / 95.1 s, read 4.99 / 4.55 -> 4.39 / 4.45 s | Stokes I 1.78 GB both; IQUV 1.42-1.43 GB; read-phase heap 1.53 -> 0.73 GB | cut timing; FITS byte-identical; `research/results/gemclean-floor-489/` |
| 2026-12-11 | gemclean-floor-489 (#489): `cargo test --release --test gemclean_memory` x4 on the branch (glacier, Windows, shared 4 slots) and `tools/check_all.py --quick` | test case | memory test 18.3-18.5 s per run; quick check 1751 s (lock wait excluded, Linux leg 110 s) | - | first quick check: one applycal pytest failed, passed on rerun; second quick check PASS (PASS in 392 s (lock wait excluded, Linux leg 29 s)) |
| 2026-12-11 | reorder-mem-495 (#495): `gemclean_memory` peak-heap bisect, first-parent merges `c872c33e`..`b9daa170` (3 runs each, reorder test alone), the issue's invocation at `b9daa170` and `d7ffd20f` (10 runs each), one `b9daa170` `gemclean` binary on the kept case MS (10 unpinned, 10 `taskset -c 0`); host nash, shared 8 slots / 16 GB, nice 19 / ionice -c3 | `gemclean_memory` case (synthetic, 33,120 rows x 128 channels) | release test build 6.5 min per merge; reorder test alone about 33 s; whole test file about 1-2 min; one `-reorder` gemclean run 17 s wall (read 0.83 s) | `-reorder` peak heap 99,083,863 or 106,007,367 on one binary (both before #461, the higher in 25 of 26 runs after it); `d7ffd20f` 53.86-53.89 MB | measurement, no code change; `research/results/reorder-mem-495/` |
| 2026-12-11 | dev-bench-iowait-494 (#494): `tools/dev_bench.py dev-smoke` all stages, origin/main's tool (m0) then the branch's tool interleaved default / `--sync` x3, plus flag-calibrate-apply with a 6 GB writer x2; build 9388aac8 (host nash, shared 8 slots / 24 GB, `--threads 8`, nice 19 / ionice -c3, load 6-19); venv build 413 s; quick check on glacier | dev-smoke | totals m0 479.4, n 476.4 / 482.2 / 486.3, sync 481.0 / 506.6 / 486.0 s; calibrate 109.6-116.4 s, outliers 131.7 / 123.5 s with 19.7 / 9.9 s cgroup I/O wait; selfcal 61.7-65.4 s, outlier 76.9 s with 13.3 s wait; apply 17.8-20.1 s, 27.9 s beside the writer (6.6 s wait); quick check 1,596 s | - | cut timing; 0 differences in 8 arms; `research/results/dev-bench-iowait-494/` |
| 2026-12-11 | mswriter-short-491 (#491): `micro2.py` (300 x 3-row FLAG reads, read-put-flush cycles with and without the `table.lock` fsync, FLAG_ROW put+flush on a fresh MS copy), main vs branch interleaved; glacier (Windows, shared, daytime) synth M B x3, main 9388aac8 build vs a24baae2; nash (shared 2 slots, nice 19 / ionice -c3, load 6-20) synth and dev-smoke M B x3 + M, main 43d140a9 vs 40f4be88 (= a24baae2 as a patch) | synth 20,000 rows; dev-smoke MS | glacier: read 0.19 -> 0.006 ms, cycle 6.0-6.4 -> 1.45-2.9 ms, cycle without fsync 3.9-4.2 -> 0.023-0.045 ms; nash dev-smoke: read 1.67-1.71 -> 0.026-0.028 ms, cycle without fsync 1.87-2.05 -> 0.080-0.082 ms, cycle with fsync 2.1-9.9 -> 2.3-2.8 ms (fsync, load) | - | MS, table.lock and read bytes identical in every run; `research/results/mswriter-short-491/` |
| 2026-12-11 | mswriter-short-491 (#491): `tools/dev_bench.py` dev-smoke (M B x3) and dev-cal (M B x2) lanes side by side, then `rang-core apply` alone on a prepared dev-smoke MS M B x4; main 43d140a9 vs branch 40f4be88 (host nash, shared 8 slots / 24 GB, `--threads 8`, nice 19 / ionice -c3, load 3-20) | dev-smoke, dev-cal | dev-cal calibrate 504.8 / 512.6 -> 514.9 / 516.2 s; dev-smoke total 479.0 / 481.8 / 475.3 -> 482.2 / 490.8 / 507.5 s (branch apply 18.1 / 34.4 / 32.3 s in the lanes at load 13-18); apply alone 20.9 / 18.3 / 17.6 / 19.5 -> 17.7 / 17.9 / 18.9 / 17.4 s | apply alone 5.38-5.43 GB both | dev-cal differences []; dev-smoke [] apart from the arms' gemclean path and build hash in two summaries (normalised []); within noise (34 writer reads in apply) |
| 2026-12-11 | gemclean-psf-mem-498 (#498): `gemclean` dev-smoke field 3, 1536², `-j 8`, main 88b2b688 vs held 1 vs held 2, M B H x2 (host nash, shared 8 slots / 16 GB, nice 19 / ionice -c3) | dev-smoke | Stokes I wall 27.72 / 27.76 -> 28.09 / 28.18 s (held 2), PSF phase 12.38 / 12.32 -> 12.50 / 12.61 s; IQUV `-reorder` wall 94.05 / 94.34 -> 94.81 / 94.26 s | 1.78 -> 1.68 GB (I), 1.43 -> 1.22 GB (IQUV) | cut timing; every FITS equal; held 1 PSF 12.82 / 13.07 and 29.99 / 30.24 s; `research/results/gemclean-psf-mem-498` |
| 2026-12-11 | gemclean-psf-mem-498 (#498): `python tools/check_all.py --quick` on d1028629 (host glacier, the check's own shared lock) | - | 1,806 s (lock wait excluded, Linux leg 144 s), PASS: Rust 428 passed, pytest 2,537 passed / 152 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-11 | flaky-applycal-497 (#497): `stress497.py` (the `[2-False-True]` case of `tests/test_applycal_groups.py` in a loop, fixture built once), parallel instances; host glacier, shared 4-6 slots / 8 GB, other checks on the host | test fixture MS (240 rows, `chunk_rows=7`, 2 processes) | before: 3 × 400 iterations 1,382-1,388 s, 4 errors (`table.f3` os error 2); after 495e7a3b: 3 × 600 iterations 1,901-1,904 s, 0 errors | – | about 3.2 s an iteration either way; `research/results/flaky-applycal-497/` |
| 2026-12-11 | flaky-applycal-497 (#497) after merging main bbd65672 (#491): `stress497.py`, 3 instances; host glacier, shared 4 slots / 8 GB | test fixture MS (240 rows, `chunk_rows=7`, 2 processes) | 3 × 400 iterations 1,068-1,076 s, 0 errors | – | about 2.7 s an iteration; `research/results/flaky-applycal-497/` |
| 2026-12-11 | f-preapply-flags (#493): `python tools/check_all.py --quick` on cdadc0cb (host glacier, shared 4 slots / 8 GB, first build of the worktree) | fixtures, A1 small gates | 1,575 s (lock wait excluded; Linux leg 71 s) | - | PASS; gain-hash and output-hash gates unchanged |
| 2026-12-11 | small-fixes-471-472 (#471, #472): `python tools/check_all.py --quick` (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`) | - | 1,553 s (lock wait excluded, Linux leg 75 s), PASS: Rust 430 passed, pytest 2,629 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-11 | cal-fixes-427-431 (#427, #431): `python tools/check_all.py --quick` on 1672c4c0 (host glacier, inside `heavy_lock.py run --slots 6 --mem 12`; two earlier runs on 6b101c25 and 3af5bfaa, 1,312 s and 1,260 s, failed on tests the fix moved) | - | 301 s (lock wait excluded, Linux leg 25 s, warm targets), PASS: Rust 432 passed, pytest 2,642 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-11 | cal-limits-501 (#501): `python tools/check_all.py --quick` on 60b6c024 (host glacier, inside `heavy_lock.py run --slots 6 --mem 12`, fresh worktree) | - | 1,354 s (lock wait excluded, Linux leg 86 s), PASS: Rust 434 passed, pytest 2,642 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-11 | selfcal-empty-502 (#502): `python tools/check_all.py --quick` on 0cb96423 (host glacier, inside `heavy_lock.py run --slots 6 --mem 12`, fresh worktree) | - | 1,287 s (lock wait excluded, Linux leg 42 s), PASS: Rust 434 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-major-mem-500 (#500): gemclean main / held 2 / held 1 on stop28 h5.ms (2048², 2 joined channels, `-j 8`), Stokes I and IQUV `-reorder`, 3 interleaved runs each plus one `-memory-report` run (host glacier, one exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 474 s for the 24 runs; wall Stokes I 7.34 / 7.35 / 8.10 s, IQUV 29.65 / 30.18 / 33.72 s (main / held 2 / held 1) | peak RSS Stokes I 1,806 / 1,628 / 1,625 MB, IQUV 1,306-1,315 MB all arms | research/results/gemclean-major-mem-500 |
| 2026-12-12 | gemclean-major-mem-500 (#500): `python tools/check_all.py --quick` on 14a8871f (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 1,322 s (lock wait excluded, Linux leg 73 s), PASS: Rust 435 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-psf-peak-503 (#503): gemclean main 266a9144 vs branch (2n PSF pass holds one grid under `-reorder`) on stop28 h5.ms (2048², 2 joined channels, `-j 8`), Stokes I and IQUV `-reorder`, 3 interleaved runs each plus one `-memory-report` run (host glacier, one exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 302 s for the 16 runs; wall Stokes I 7.26 / 7.25 s, IQUV 29.70 / 29.89 s, IQUV PSF and beams 3.06 / 3.18 s (main / branch) | peak RSS Stokes I 1,629 / 1,629 MB, IQUV 1,309-1,313 -> 999-1,001 MB | research/results/gemclean-psf-peak-503 |
| 2026-12-12 | gemclean-psf-peak-503 (#503): `python tools/check_all.py --quick` on 3ad319c3 (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 1,358 s (lock wait excluded, Linux leg 83 s), PASS: Rust 435 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-uvw-504 (#504): `cargo build --release --bin gemclean` in the worktree, main 674913d2 then branch (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 200 s / 197 s | - | build |
| 2026-12-12 | gemclean-uvw-504 (#504): gemclean main 674913d2 `-memory-report` probes, Stokes I and IQUV `-reorder`, one run each (host glacier, exclusive `heavy_lock.py run` hold) | h5.ms, 14.5 M visibilities | 38 s for the 2 runs; wall 7.38 / 30.22 s | peak RSS 1,628 / 999 MB | research/results/gemclean-uvw-504 (probe) |
| 2026-12-12 | gemclean-uvw-504 (#504): gemclean main 674913d2 vs branch (joined channels drop a compacted measurement's uvw) on stop28 h5.ms (2048², 2 joined channels, `-j 8`), Stokes I and IQUV `-reorder`, 3 interleaved runs each plus one `-memory-report` run (host glacier, one exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 306 s for the 16 runs; wall Stokes I 7.27 / 7.34 s, IQUV 30.37 / 30.17 s (main / branch) | peak RSS Stokes I 1,628.0-1,628.6 -> 1,583.6-1,584.4 MB, IQUV 998.6-999.4 / 998.0-998.5 MB | research/results/gemclean-uvw-504 |
| 2026-12-12 | gemclean-uvw-504 (#504): `python tools/check_all.py --quick` on b262cc3c (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 1,327 s (lock wait excluded, Linux leg 82 s), PASS: Rust 435 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-uvw-505 (#505): gemclean main e714dd88 vs branch, one `-memory-report` probe run per arm and mode (single-channel Stokes I, IQUV `-no-reorder`, joined Stokes I) on stop28 h5.ms 2048² `-j 8` (host glacier, exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 73 s for the 6 runs | peak RSS single I 1,476 / 1,436 MB, IQUV 2,253 / 1,921 MB, joined I 1,583 / 1,583 MB (main / branch) | research/results/gemclean-uvw-505 (probe) |
| 2026-12-12 | gemclean-uvw-505 (#505): gemclean main e714dd88 vs branch (single-channel and non-reorder polarisation builds drop a compacted measurement's uvw) on stop28 h5.ms (2048², `-j 8`), single-channel Stokes I, IQUV `-join-polarizations -no-reorder` over 2 joined channels, joined Stokes I control, 3 interleaved runs each plus one `-memory-report` run (host glacier, one exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 294 s for the 24 runs; wall single I 4.56 / 4.77 s, IQUV 24.44 / 23.75 s, joined I 7.39 / 7.30 s (main / branch) | peak RSS single I 1,477.9-1,478.8 -> 1,436.1-1,436.8 MB, IQUV 2,252.7-2,253.7 -> 1,921.2-1,922.4 MB, joined I 1,583.3-1,583.9 / 1,583.9-1,585.7 MB | research/results/gemclean-uvw-505 |
| 2026-12-12 | gemclean-uvw-505 (#505): `python tools/check_all.py --quick` on db243dfd (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 1,341 s (lock wait excluded, Linux leg 82 s), PASS: Rust 435 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-clean-peak-506 (#506): gemclean main 9a52261b vs branch, one `-memory-report` probe run per arm and mode (IQUV `-join-polarizations -no-reorder`, IQUV `-reorder`, joined Stokes I; 2 joined channels) on stop28 h5.ms 2048² `-j 8` (host glacier, exclusive `heavy_lock.py run` hold; cut timings) | h5.ms, 14.5 M visibilities | 127 s for the 6 runs | IQUV `-no-reorder` heap peak 2.191 / 1.989 GB, peak commit 2,113 / 1,920 MB, working set 1,920 / 1,921 MB; controls equal | FITS equal (51, 51, 15) |
| 2026-12-12 | gemclean-clean-peak-506 (#506): gemclean main 9a52261b vs branch (the non-reorder polarisation build widens the joined run's images one at a time) on stop28 h5.ms (2048², `-j 8`), IQUV `-join-polarizations -no-reorder` and `-reorder` over 2 joined channels, joined Stokes I, 3 interleaved runs each, then one `-memory-report` run each (host glacier, exclusive `heavy_lock.py run` holds; cut timings) | h5.ms, 14.5 M visibilities | 378 s for the 18 timed runs, 127 s for the 6 report runs; wall IQUV `-no-reorder` 24.06 / 24.07 s, `-reorder` 30.40 / 30.49 s, joined I 7.34 / 7.34 s | IQUV `-no-reorder` peak commit 2,109.5 -> 1,920.3 MB (means), working set 1,921.1 / 1,921.2 MB (null); controls overlap | FITS equal (30 runs) |
| 2026-12-12 | gemclean-clean-peak-506 (#506): `python tools/check_all.py --quick` on 67cefd22 (host glacier, inside `heavy_lock.py run --slots 6 --mem 16`) | - | 1,359 s (lock wait excluded, Linux leg 84 s), PASS: Rust 436 passed, pytest 2,646 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | mcp-msv4-472 (#472): `python tools/check_all.py --quick` on fd259226 (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`) | - | 1,339 s (lock wait excluded, Linux leg 43 s), FAIL: ruff format on tests/test_mcp_msv4.py only; Rust passed, pytest 2,662 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (cold build) |
| 2026-12-12 | mcp-msv4-472 (#472): `python tools/check_all.py --quick` on c93d6b19 (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`) | - | 343 s (lock wait excluded, Linux leg 22 s), PASS: Rust 436 passed, pytest 2,662 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (warm build) |
| 2026-12-12 | ingest-numerics-381-382 (#381, #382): gemclean main b9ca196a vs branch, Stokes I `-size 1024 -niter 0 -j 6 -no-update-model-required`, 7 interleaved pairs; `inspect_ms` 2×7 calls per arm (host glacier, shared `heavy_lock.py run --slots 6 --mem 12` hold in owner daytime use; cut timings, shared host) | copy of stop28 h5.ms, 14.5 M visibilities | 29 s for the 14 gemclean runs; read 0.33 / 0.34 s (main min / median) vs 0.32 / 0.34 s (branch); `inspect_ms` min 0.843-0.856 / 0.858 s | - | FITS byte-identical (5 per arm) |
| 2026-12-12 | ingest-numerics-381-382 (#381, #382): `python tools/check_all.py --quick` on 6d9da818 (host glacier, inside `heavy_lock.py run --slots 6 --mem 12`) | - | 1,082 s (lock wait excluded, Linux leg 39 s), FAIL: Linux clippy `identity_op` in the new test only; Rust 437 passed, pytest 2,664 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (cold build) |
| 2026-12-12 | ingest-numerics-381-382 (#381, #382): `python tools/check_all.py --quick` on d530502a (host glacier, inside `heavy_lock.py run --slots 6 --mem 12`) | - | 1,260 s (lock wait excluded, Linux leg 73 s), PASS: Rust 437 passed, pytest 2,664 passed / 174 skipped, gain-hash and output-hash gates PASS with unchanged references | - | quick check |
| 2026-12-12 | cal-speed-483-486 (#486): `rang._core.cal_gain_solve` main (main checkout extension, 07:23) vs branch, synthetic 64-antenna cut, 2 intervals x 2,064,384 cells, 50 iterations, `RAYON_NUM_THREADS=4`, 3 interleaved invocations x 3 runs each (host glacier, shared `heavy_lock.py run --slots 4 --mem 8`) | - | `ap` 1.838 -> 1.035 s, `p` 2.849 -> 2.216 s (medians); outputs byte-identical | - | cut timing |
| 2026-12-12 | cal-speed-483-486 (#483): `_casa_sky` and the 64-antenna `_casa_at` loop vs a broadcast prototype, MeerKAT antennas, 100 / 450 / 2,000 / 7,200 times, medians of 7 (host glacier, shared `heavy_lock.py run --slots 4 --mem 8`) | - | sky 10 / 37 / 174 / 708 ms; loop 2.7 / 6.0 / 19.9 / 89.6 ms; broadcast 1.0 / 6.0 / 28.4 / 112.1 ms: null, not shipped | - | cut timing |
| 2026-12-12 | cal-speed-483-486: `python tools/check_all.py --quick` on bbcc5f1f (host glacier, the check's own shared hold, 4 slots) | - | 1,506 s (lock wait excluded, Linux leg 100 s), PASS: Rust 438 passed, pytest 2,663 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (cold build) |
| 2026-12-12 | cal-speed-483-486: `python tools/check_all.py --quick` on 5463bfc9 (host glacier, the check's own shared hold, 4 slots) | - | 451 s (lock wait excluded, Linux leg 30 s), PASS: pytest 2,663 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (warm build) |
| 2026-12-12 | numerics-507 (#507): `python tools/check_all.py --quick` on 0c630606 (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`, owner daytime use) | - | 1,273 s (lock wait excluded, Linux leg 80 s), PASS: Rust 437 passed, pytest 2,673 passed / 174 skipped, gain-hash and output-hash gates PASS with unchanged references | - | quick check (cold worktree build) |
| 2026-12-12 | ci-hash-gate-433 (#433): `tools/output_hash_gate.py` (compare, 324 items) on GitHub runners, `output-hashes.yml` run 48957491776, three jobs per image (hosts: GitHub-hosted runners, 4 vCPU) | A1 small | ubuntu-24.04 22.2 / 27.1 / 31.6 s, windows-2025 23.7 / 35.3 / 37.3 s; every job PASS, recorded hashes identical to nash's / glacier's | - | CI runners; `tests` gate step 16.4-20.7 s Linux, 34.7-36.9 s Windows |
| 2026-12-12 | ci-hash-gate-433 (#433): `tools/output_hash_gate.py` in WSL Ubuntu (glibc 2.43) on glacier, uv venv on WSL's disk, shared `heavy_lock.py run --slots 4 --mem 8`, two runs | A1 small | 14 s / 13 s; both FAIL against nash in 81 of 324 items (from calibrate's B on), same with `NPY_DISABLE_CPU_FEATURES` | - | extension build 47 s (warm sccache) |
| 2026-12-12 | ci-hash-gate-433: `python tools/check_all.py --quick` on ccb8e33d (host glacier, the check's own shared hold, 4 slots) | - | 2,068 s (lock wait excluded, Linux leg 112 s), PASS: Rust 439 passed, pytest 2,665 passed / 174 skipped, gain-hash and output-hash gates PASS (output-hash 30.9 s) | - | quick check (cold build, fresh worktree) |
| 2026-12-12 | df-solve-485 (#485): `python tools/check_all.py --quick` on 0bae4403 (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`) | - | 1,987 s (lock wait excluded, Linux leg 150 s), PASS: Rust 441 core tests, pytest 2,665 passed / 174 skipped, gain-hash and output-hash gates PASS with unchanged references | - | quick check (cold build) |
| 2026-12-12 | df-solve-485 (#485): `rang._core.cal_df_solve` main (main checkout extension, 11:13) vs branch 0bae4403, synthetic 64 antennas, one interval of 1 x 4,096 / 4 x 1,024 / 16 x 256 dumps x channels, `RAYON_NUM_THREADS=4`, 3 interleaved invocations x 3 runs each (host glacier, shared `heavy_lock.py run --slots 4 --mem 8`, owner's daytime) | - | 14.41 -> 3.03 s, 3.94 -> 1.19 s, 1.35 -> 0.74 s (medians); d, flags, chi2 bit-identical, var within 2.3e-15 relative | - | cut timing |
| 2026-12-12 | df-solve-485 (#485): goal-1 extension vs goal 1 + 16-channel tiled accumulation (prototype), same cut and protocol | - | 2.66 -> 3.11 s, 0.90 -> 1.28 s, 0.53 -> 1.03 s: slower, bit-identical; null, not shipped | - | cut timing |
| 2026-12-12 | df-solve-485 (#485): `python tools/check_all.py --quick` on 1776ab5a (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`) | - | 1,957 s (lock wait excluded, Linux leg 187 s), PASS: pytest 2,665 passed / 174 skipped, gain-hash and output-hash gates PASS with unchanged references | - | quick check (rebuild after the reverted prototype) |
| 2026-12-12 | eval-ladder: `tools/scorecard.py generate` (A1 full design, 8 integrations a scan), seeds 1-4 (host glacier, shared 4 slots, 4 workers) | 370,944 rows x 256 ch, 4.4 GB | 43-62 s each | - | cut timing; research/eval-ladder.md |
| 2026-12-12 | eval-ladder: `tools/scorecard.py control` (flag, calibrate, apply, image 2,400^2 multiscale, 4 channels joined), seeds 1-4 (host glacier, shared 4 slots, 4 threads) | a1-mid | 195-243 s a chain (flag 25-29, calibrate 97-113, apply 7-12, image 62-91 s) | - | cut timing, lock waits excluded |
| 2026-12-12 | eval-ladder: `tools/scorecard.py truthcal` and `arm` for 10 arms x 4 seeds (host glacier, shared 4 slots, three holds side by side for seeds 2-4) | a1-mid | truth-calibrate 19-23 s; image arm 52-92 s; flag arm 21-32 s; selfcal arm 122-152 s (1 Sd round), 225-355 s (2 Sp rounds) | - | cut timings; outcome N (research/eval-ladder.md section 10) |
| 2026-12-12 | cal-apply-476 (#476): `python tools/check_all.py --quick` on 24058544 (host glacier, inside `heavy_lock.py run --slots 4 --mem 8`, PowerShell) | - | 2,624 s (lock wait excluded, Linux leg 144 s), PASS: Rust 441 core tests, pytest 2,674 passed / 174 skipped / 1 xfailed, gain-hash (10.7 s) and output-hash (33.9 s, 324 items) gates PASS with unchanged references | - | quick check (cold build) |
| 2026-12-12 | cal-apply-476 (#476): `rang._core.cal_apply` main (main checkout extension, 13:46) vs branch 24058544, synthetic 64 antennas, 4,096-channel band, chunks 4 x 4,096 @ 0 and 64 x 64 @ 2,016 (dumps x channels @ first channel), chains K B G T Df / G T, `RAYON_NUM_THREADS=4`, 3 interleaved invocations x 3 runs each (host glacier, shared `heavy_lock.py run --slots 4 --mem 8`, owner's daytime; `research/results/cal-apply-476/`) | - | whole band 0.932 -> 0.874 s / 0.379 -> 0.403 s (null, within scatter); 64-channel window 2.268 -> 0.208 s / 0.538 -> 0.096 s (medians); output hashes equal | - | cut timing |
| 2026-12-12 | batch-runner: `tools/batch_run.py run`, validation (a1-mid seed 1 truth-calibrated, image stage, 3 stand-in options; host glacier, shared 4 slots, 2 arms side by side) | 10.7 GB MS copied per arm | 362 s for 6 arms (an arm 27-86 s with its copy) | - | cut timing; culprits K1, I4 as predicted (research/batch-run.md section 7) |
| 2026-12-12 | batch-runner: `tools/batch_run.py run --only-defaults` x3 for the drift check (host glacier, shared 4 slots) | the same | 80-122 s each | - | cut timing; repeat 0 of 28 files, changed setting 28 of 28 |
| 2026-12-12 | batch-runner: `python tools/check_all.py --quick` on 7e4fa8b4, cold worktree (host glacier, the check's own shared hold, 4 slots, host full) | - | 2,288 s (lock wait excluded, Linux leg 72 s), PASS | - | cold build of the extension in the worktree venv |
| 2026-12-11 | fieldcache-views-454 (#454): release wheel of main 700540b3 (`maturin build --release --locked`, 8 slots), `gatherlog.py` calibrate profile per arm, `tools/dev_bench.py` dev-cal (calibrate) and dev-smoke (all stages) main 700540b3 vs branch 969faffc, one run each, the three second-arm jobs at once (host nash, shared 10 slots / 24 GB each, `--threads 8`, nice 19 / ionice -c3) | dev-cal, dev-smoke | wheel 414.3 s; profile 548.5 -> 490.1 s; dev-cal calibrate 558.5 -> 487.0 s; dev-smoke flag 122.3 -> 76.9, calibrate 136.4 -> 106.1, apply 37.0 -> 18.2, image 77.6 -> 58.2, selfcal 69.3 -> 62.9 s (arms under unequal load: identity only) | dev-cal calibrate 4.40 GB both; dev-smoke 1.69-5.18 GB | identity runs, not timings; dev-cal `differences: []`, dev-smoke `[]` after `recheck.py`; `research/results/fieldcache-views-454/` |
| 2026-12-12 | fieldcache-views-454 (#454): `rang-core calibrate` alone under `/usr/bin/time -v`, fresh dev-cal copy per run, main 700540b3 vs branch 969faffc, interleaved M B B M M B (host nash, shared 10 slots / 24 GB, `RAYON_NUM_THREADS=8`, nice 19 / ionice -c3; other shared jobs beside every run but the first, about 16 busy cores beside branch-3; lock waits up to 74 min excluded) | dev-cal | 493.9 / 498.0 / 494.2 -> 437.6 / 438.9 / 479.1 s (mean 495.3 -> 451.9 s, -8.8 %); user + sys 1,898.1 -> 1,810.7 s; summed per-term read 197.0 -> 110.6 s, prepare 344.3 -> 346.3 s | 4.40 GB both arms | cut timing; outcome Faster by the frozen rule; 210 table files and FLAG equal in all six; `research/results/fieldcache-views-454/` |
| 2026-12-12 | ms-spans-488 (#488): `cargo build --release --locked --bin gemclean -j 4` in a fresh worktree, then five rebuilds after edits to `multiscale.rs` (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`) | core/ at c1587f85 | 270 s cold; 242, 284, 302, 402, 202 s rebuilds | - | cut timings, shared host |
| 2026-12-12 | ms-spans-488 (#488): gemclean main c1587f85 profile probes, single-channel Stokes I `-multiscale -j 4`, `-niter 2000 -auto-threshold 3`, `-niter 1000000 -auto-threshold 3` and `-auto-threshold 1`, one run each (host glacier, shared 4 slots; cut timings) | copy of stop28 h5.ms, 2048², 14.5 M visibilities | wall 9.77 / 21.39 / 61.70 s; sub-minor `components` 0.011 / 2.20 / 38.10 s | - | research/results/ms-spans-488 (probe); 2,000 / 170,552 / 1,000,000 components |
| 2026-12-12 | ms-spans-488 (#488): gemclean main c1587f85 vs candidate c28b7725 (sub-minor loop over horizontal runs), `-multiscale` Stokes I `-j 4`, clean to 3 sigma (`t3`) and to 1 sigma or 1,000,000 components (`t1`), 3 interleaved runs each (host glacier, one shared `heavy_lock.py run --slots 4 --mem 12` hold in owner daytime use; cut timings, shared host, no exclusive run) | copy of stop28 h5.ms, 2048², 14.5 M visibilities | 492 s for the 12 runs; wall medians `t3` 17.68 / 17.91 s, `t1` 56.11 / 70.59 s; `components` `t3` 1.62 / 1.65 s, `t1` 34.43 / 42.92 s (main / candidate) | - | null, nothing shipped; FITS byte-identical (5 per run); research/results/ms-spans-488 |
| 2026-12-12 | ms-spans-488 (#488): variant probes on `t3` (gather or runs, per-position scan or channel-wise sum and SIMD maximum; 2 runs each) and main's gather with a software prefetch (`t3` 3 pairs, `t1` 1 pair) (host glacier, shared 4 slots; cut timings) | copy of stop28 h5.ms, 2048² | `components` 1.16-1.38 s (main's form) against 1.48-2.98 s (variants); prefetch `t1` 38.43 -> 29.35 s, `t3` 1.37-1.94 -> 1.12-1.35 s | - | probes; prefetch is a lead, not on the branch; FITS hashes equal |
| 2026-12-12 | ms-spans-488 (#488): `python tools/check_all.py --quick` at 8cd3818a (host glacier, inside a shared `heavy_lock.py run --slots 4 --mem 12` hold; core/target rebuilt from empty) | worktree ms-spans-488 | 1,666 s (Linux leg 66 s) | - | PASS; gain-hash and output-hash gates unchanged |
| 2026-12-12 | df-chunks-478 (#478): `b478.py run`, Df (K G B pre-applied) and B (K G) of field 0, `average_time`, main 53b7c9fb's tree vs branch 3f6ea7b4, same extension, M B x3 per limit (host glacier, shared 4 slots / 12 GB, `RAYON_NUM_THREADS=4`, another 4-slot job beside it); `b478.py setup` (K, G, B) 102 s | `w3.ms` copy, field 0: 24,192 rows x 4,096 ch, 63 antennas | Df 8 GiB (2 chunks) 111.6 / 114.2 / 113.8 -> 36.1 / 35.3 / 36.9 s; Df 2 GiB (9 chunks) 487.8 / 467.3 / 497.2 -> 67.1 / 65.0 / 87.8 s; B 8 GiB (1 chunk) 12.4 / 12.4 / 12.6 -> 11.2 / 12.3 / 19.1 s; B 2 GiB (5 chunks) 57.9 / 60.4 / 68.7 -> 37.1 / 38.4 / 47.3 s | - | cut timing; table hashes equal in all 12 runs; exclusive timing pending; `research/results/df-chunks-478/` |
| 2026-12-12 | df-chunks-478 (#478): `python tools/check_all.py --quick` on 3f6ea7b4 (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | - | 1,757 s (lock wait excluded, Linux leg 54 s), PASS: Rust 444 core tests, pytest 2,719 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS | - | cold build of the extension in the worktree venv |
| 2026-12-12 | ionice-499 (#499): worktree venv build at origin/main 5ce1c21f (host nash, shared 8 slots, nice 19 / ionice -c3) | repo | 409 s | - | `research/results/ionice-499/` |
| 2026-12-12 | ionice-499 (#499): `tools/dev_bench.py dev-smoke --threads 8 --stages flag calibrate apply`, `ionice -c3` against `ionice -c2 -n7`, 6 runs per arm interleaved, natural load (host nash, exclusive lock, nice 19) | dev-smoke, 3.6 GB | c3 277.7-284.1 s (calibrate 110.4-112.4, apply 17.6-18.9); c2 278.0-284.7 s (calibrate 109.4-110.4, apply 18.0-18.6) | - | cut timing; 0 differences; I/O wait c3 0.9-2.1 s, c2 0.1-0.6 s on calibrate; null |
| 2026-12-12 | ionice-499 (#499): the same beside a best-effort direct-I/O writer (about 1 GB/s) from calibrate on, 2 pairs (third cancelled in the queue) | dev-smoke | c3 289.2, 291.0 s (calibrate 116.0, 121.2; wait 16.1, 19.2 s); c2 281.9, 282.8 s (calibrate 114.2, 115.4; wait 14.2, 14.4 s) | - | cut timing; 0 differences; the wait stays in both arms |
| 2026-12-12 | ionice-499 (#499): 2 GB `dd` direct write / read probes, 3 per arm quiet and 3 beside the writer (host nash, exclusive lock) | 2 GB file on /home | quiet 1.8-3.3 s write, 1.6-3.2 s read, one c3 write 52.3 s; beside the writer c3 write 18.5-21.8 s, c2 4.6-5.0 s; reads 78-228 s in both | - | direct writes 4.1x faster at `-c2 -n7`; reads starve in both classes |
| 2026-12-12 | model-write-481 (#481): `rang-core selfcal` alone on a prepared dev-smoke state, `selfcal.write_model: true`, main 53b7c9fb vs branch 5dff4efc, M B x3 interleaved, one extension build (host nash, shared 8 slots / 24 GB beside one 8-slot job, `--threads 8`, nice 19 / ionice -c3, load 6-9; `research/results/model-write-481/`) | dev-smoke | model step 17.37 / 16.07 / 17.35 -> 15.47 / 14.71 / 14.80 s; selfcal 70.89 / 70.46 / 71.83 -> 70.41 / 69.93 / 69.86 s | 3.35 GB both | cut timing; MS hash equal in all runs; first form e841aa7f null (model 18.39 / 15.75 / 17.44 -> 17.07 / 16.36 / 17.30 s: no chunk skipped) |
| 2026-12-12 | model-write-481 (#481): `tools/dev_bench.py dev-smoke --set selfcal.write_model=true`, main 53b7c9fb, e841aa7f, 5dff4efc, one run each, plus the prepared state (4 stages) (host nash, shared 8 slots / 24 GB, `--threads 8`, nice 19 / ionice -c3); venv and extension build 406 s | dev-smoke | totals 470.8 / 469.9 / 484.6 s; selfcal 71.2 / 69.4 / 69.3 s; flag 72.5-85.7, calibrate 107.0-110.9, apply 16.5-19.1, image 58.9-59.5 s | selfcal 3.35 GB | cut timing; `differences: []` for both branch commits |
| 2026-12-12 | model-write-481 (#481): `python tools/check_all.py --quick` on e841aa7f (cold worktree) and 5dff4efc (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | - | 2,141 s and 473 s (lock wait excluded, Linux leg 106 / 56 s), PASS both: pytest 2,719 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS with unchanged references | - | quick check |
| 2026-12-12 | convolver-480 (#480): `cargo test --release --lib inverse_scaled` (cold build) and two `cargo build --release --locked --bin gemclean --bin p10_bench` (main arm a3637727, branch 07fe8924) (host glacier, shared 4 slots) | repo | 271 s; 267 s, 230 s | - | `research/results/convolver-480/` |
| 2026-12-12 | convolver-480 (#480): `p10_bench N 2 3` main a3637727 vs branch 07fe8924, `RAYON_NUM_THREADS=4`, 3 interleaved runs each at 2048² and 4096² (host glacier, shared `heavy_lock.py run --slots 4 --mem 12` holds in owner daytime use; cut timings, shared host, no exclusive run) | synthetic, 2 channels, 4 scales | 32 s and 141 s for the 6 runs; `inverse_scaled` per call 0.0292 / 0.0199 s at 2048², 0.1191 / 0.0768 s at 4096² (medians, main / branch); form (b) 0.530 / 0.398 s at 4096² | 1,704 MB / 6,734 MB peak working set, equal in both arms | output bits equal (12 runs) |
| 2026-12-12 | convolver-480 (#480): gemclean main a3637727 vs branch 07fe8924 on stop28 h5.ms (2048², `-j 4`), Stokes I `-multiscale` and IQUV `-join-polarizations -no-reorder` over 2 joined channels, 7 interleaved runs each (3, then 4) (host glacier, shared 4 slots; reps 1-4 beside another session's 8-slot check; cut timings, shared host) | copy of stop28 h5.ms, 14.5 M visibilities | 305 s and 399 s for the 28 runs; quiet reps 5-7 medians I 8.56 / 8.55 s, IQUV 38.33 / 38.16 s (main / branch) | I 1,751 MB, IQUV 1,911 MB peak working set, equal within 1 MB | null (the function is not called by gemclean); FITS byte-identical (5 and 51 per run) |
| 2026-12-12 | convolver-480 (#480): `python tools/check_all.py --quick` twice (first FAIL on the Linux leg's clippy, `items_after_test_module`; second PASS) (host glacier, shared 4 slots) | repo | 1,413 s, 1,401 s | - | lock wait excluded |
| 2026-12-12 | gemclean-joined-487 (#487): `cargo test --release --lib gemclean` on 5168c35e (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`) | - | 308 s incl. build, 120 passed / 1 ignored (tests 51 s) | - | unit tests |
| 2026-12-12 | gemclean-joined-487 (#487): gemclean main d9c99fe2 vs branch, one probe run per arm on stop28 h5.ms 2048², 20,000 components, `-j 4`, IQUV over 4 joined channels and Stokes I over 8 (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`, a quick check beside it; cut timings) | h5.ms, 14.5 M visibilities | 367 s for the 4 runs; wall IQUV 130.67 / 115.00 s, Stokes I 59.51 / 58.41 s; minor loop 8.19 / 3.82 s and 3.43 / 2.49 s (main / branch) | - | research/results/gemclean-joined-487 (probe) |
| 2026-12-12 | gemclean-joined-487: `python tools/check_all.py --quick` on 5168c35e (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, the probe beside it) | - | 2,319 s (lock wait excluded, Linux leg 119 s), PASS: Rust 443 passed, pytest 2,665 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check |
| 2026-12-12 | gemclean-joined-487 (#487): `cargo test --release --locked --lib gemclean` on d3659d2d (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`) | - | 416 s incl. build, 120 passed / 1 ignored (tests 134 s) | - | unit tests |
| 2026-12-12 | gemclean-joined-487 (#487): `glacier/variants.py`, gemclean main d9c99fe2 vs branch 5168c35e, 10 variants x 2 arms on stop28 h5.ms 1024², 3,000 components (1, 2, 8 threads, patch 16 / 64 / 256, auto-mask, eager tiles; host glacier, shared `heavy_lock.py run --slots 8 --mem 12`) | h5.ms, 14.5 M visibilities | 2,310 s for the 20 runs (lock wait included); every FITS and work count identical | - | research/results/gemclean-joined-487 (byte-identity, not a timing) |
| 2026-12-12 | gemclean-joined-487: `python tools/check_all.py --quick` on 5fbaa4c3 (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`) | - | 563 s (lock wait excluded, Linux leg 112 s), PASS: Rust 443 passed, pytest 2,674 passed / 174 skipped, gain-hash and output-hash gates PASS | - | quick check (warm build) |
| 2026-12-12 | gemclean-joined-487 (#487): gemclean main d9c99fe2 vs branch (5168c35e), stop28 h5.ms 2048², 20,000 components, `-j 8`, IQUV over 4 joined channels and Stokes I over 8, 3 interleaved runs per arm (host glacier, one exclusive `heavy_lock.py run` hold from 21:00; cut timings) | h5.ms, 14.5 M visibilities | 670 s for the 12 runs; wall IQUV 74.88 / 71.30 s, Stokes I 37.85 / 36.76 s; minor loop 4.93 / 2.75 s and 2.41 / 1.86 s (main / branch, means) | peak RSS unchanged (IQUV 2,813-2,816 MB, I 3,442-3,455 MB) | research/results/gemclean-joined-487 |
| 2026-12-12 | fieldcache-ws-477 (#477): `maturin build --release --locked` of main c7ef0df6, cold target (host nash, shared 8 slots, nice 19 / ionice -c3) | repo | 415.7 s | - | `research/results/fieldcache-ws-477/` |
| 2026-12-12 | fieldcache-ws-477 (#477): `tools/dev_bench.py dev-cal --threads 8`, main against the branch, `data.weights: as_is` and the fixture's `uniform`, one run per arm (host nash, shared 10 slots, nice 19 / ionice -c3) | dev-cal, 43 GB | calibrate as_is 437.2 -> 438.8 s; uniform 437.1 -> 429.3 s | - | cut timing; `differences: []` in both |
| 2026-12-12 | fieldcache-ws-477 (#477): `rang-core calibrate` alone, `/usr/bin/time` elapsed, 3 + 3 runs interleaved per weight mode, `RAYON_NUM_THREADS=8` (host nash, shared 10 slots, nice 19 / ionice -c3, beside another task's 8-slot job) | dev-cal, 43 GB | as_is main 449.2 / 442.0 / 437.8 s, branch 447.8 / 458.5 / 436.3 s (means 443.0 -> 447.5 s, +1.0 %); uniform main 450.0 / 439.2 / 432.7 s, branch 438.1 / 429.8 / 437.1 s (440.6 -> 435.0 s, -1.3 %) | 4.61 GB every run | cut timing; null (ranges overlap); tables and FLAG equal per mode; as_is MS bytes read 64.26 -> 59.94 GB |
| 2026-12-12 | fieldcache-ws-477 (#477): `python tools/check_all.py --quick` with a cold worktree venv and extension build (host glacier, shared 4 slots) | repo | 1,443 s (lock wait excluded; Linux leg 47 s) | - | FAIL on `ruff format` of one new test line only (fixed); pytest 2,723 passed, gain-hash and output-hash gates PASS |
| 2026-12-12 | ms-prefetch-512 (#512): `gemclean -multiscale` 2048² Stokes I, stop28 `h5.ms`, prefetch-distance sweeps `glacier/sweep.py` (host glacier, shared `heavy_lock.py run`, owner's daytime; `research/results/ms-prefetch-512/`): `-j 4` main + 6 distances x 3 at 1 sigma; `-j 8` main + 5 distances x 3 at 1 and 3 sigma | 971 MB MS | 1,534 s and 1,134 s for the sweeps (a 1 sigma run 40-120 s, a 3 sigma run 12-18 s) | - | cut timings; `components` at 1 sigma main 57.99 / 39.08 s, 64 ahead 34.52 / 26.70 s (medians, `-j 4` / `-j 8`); FITS equal in all 57 runs |
| 2026-12-12 | ms-prefetch-512 (#512): main 53b7c9fb vs branch, `glacier/run.py` 3 interleaved pairs x 2 modes, `-j 4` (host glacier, shared 4 slots beside the branch's quick check) | the same | 478 s for 12 runs | - | cut timing; `components` 45.36 -> 29.38 s (1 sigma), 1.93 -> 1.20 s (3 sigma), wall 68.33 -> 52.38 s and 18.78 -> 18.06 s (medians); FITS equal |
| 2026-12-12 | ms-prefetch-512: `cargo build --release --locked --bin gemclean`, warm worktree, x4 (host glacier, shared 4 slots) | - | 251-292 s each | - | the crate alone recompiles |
| 2026-12-12 | ms-prefetch-512: `python tools/check_all.py --quick` on the branch's code, warm worktree (host glacier, shared 4 slots, beside the pairs above) | - | 1,737 s (lock wait excluded, Linux leg 84 s), PASS | - | 2,716 pytest passed |
| 2026-12-12 | ms-prefetch-512 (#512): exclusive hold 21:12-21:29 (`glacier/exclusive.sh`; host glacier, asked 21:01, 11 min lock wait): distance check `-j 8` main + 3 distances x 2 at 1 sigma, then main vs branch f7f051f2, 3 interleaved pairs x 2 modes at `-j 8` and at `-j 4` | 971 MB MS | 306 s + 290 s + 425 s (32 runs) | - | cut timings; `components` at 1 sigma 24.73 -> 20.13 s (`-j 8`, 3 of 3 pairs), 31.20 -> 23.31 s (`-j 4`, 2 of 3 pairs: frozen rule not met); 3 sigma 1.04 -> 0.89 s, 1.16 -> 0.90 s; FITS equal |
| 2026-12-12 | ms-prefetch-512 (#512): post hoc repeat of the `-j 4` pairs, exclusive hold 22:07-22:14 (host glacier, about 35 min lock wait behind a full check) | the same | 402 s for 12 runs | - | cut timing; `components` 28.56 -> 22.39 s (1 sigma, 3 of 3 pairs), 1.20 -> 0.90 s (3 sigma); wall 52.13 -> 45.73 s; FITS equal |
| 2026-12-12 | lightcurve-482 (#482): `python tools/check_all.py --quick` twice (first FAIL on cargo fmt and ruff PLW1510 only; second PASS on 58a058e8) (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell, cold worktree) | repo | 1,651 s, 1,185 s (lock wait excluded, Linux leg 77 / 28 s); pytest 2,727 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS with unchanged references | - | quick check |
| 2026-12-12 | lightcurve-482 (#482): `cp -r` of dev-img-3k.ms into the run root (1 slot) and two extension builds, `uv venv` + `maturin develop --release --locked` (base 9d766f5e, branch 58a058e8; 12 slots) (**host nash**, shared, nice 19) | dev-img-3k, 34 GB | copy 71 s; builds 405 s, 397 s | - | `research/results/lightcurve-482/` |
| 2026-12-12 | lightcurve-482 (#482): `rang-core lightcurve --channels-out 16`, 32 positions, base 9d766f5e vs branch 58a058e8, `RAYON_NUM_THREADS=12`, 1 warm-up then 3 interleaved runs per arm, `--no-images` (225 intervals) and snapshots 1024² at 4″ with `--interval-steps 15 --fits`; one pair at 8″ (**host nash**, shared `heavy_lock.py run --slots 12 --mem 32` beside an 8-slot fixture build; cut timings, shared host, no exclusive run) | copy of dev-img-3k.ms: 439,425 rows, 225 integrations, 1,024 channels | wall medians 96.2 -> 61.9 s (`--no-images`; DFT 70.8 -> 36.4 s) and 152.4 -> 114.7 s (snapshots; DFT 59.4 -> 30.5 s, grid-edge count 9.0 -> 0.3 s); 8″ pair 149.5 -> 111.1 s; all 15 runs about 29 min; every output file byte-identical | 245 MB; 2.86 GB (unchanged by the branch) | `research/results/lightcurve-482/` |
| 2026-12-12 | df-rest-513 (#513): `maturin build --release --locked` of main ecf22ab2, cold target (host nash, shared 8 slots, nice 19 / ionice -c3) | repo | 399.3 s | - | `research/results/df-rest-513/` |
| 2026-12-12 | df-rest-513 (#513): `rang-core calibrate` through `prof513.py` (function timers), one run per arm, main ecf22ab2 vs branch ad0afb2c (host nash, shared 10 slots / 24 GB, `RAYON_NUM_THREADS=8`, nice 19 / ionice -c3, an 8-slot job beside it) | dev-cal, 43 GB | main 432.0 s: K 57.5, G 32.0, B 32.2, extendflags 39.2, Gpol 104.2, Kcross 20.8, Xf 20.9, Df 45.0, child lane Gsec 32.6, Asec 165.4, F 24.1 s; `frequency_averaged` 11.65 s (5 calls) -> 3.77 s (3), `PassCache` 2.43 -> 0.01 s; branch 439.6 s | 4.61 GB | profile, not a timing; `calwt_factor`, `whole_row_weights`, `cal_chunks.load` 0 calls |
| 2026-12-12 | df-rest-513 (#513): `rang-core calibrate` alone, `/usr/bin/time` elapsed, 3 + 3 runs interleaved M B B M M B, `RAYON_NUM_THREADS=8` (host nash, shared 10 slots / 24 GB, nice 19 / ionice -c3, another task's 8-slot job beside the first four runs) | dev-cal, 43 GB | main 443.2 / 441.3 / 431.1 s, branch 428.9 / 429.4 / 425.8 s (means 438.5 -> 428.0 s, -2.4 %); user + sys 1,800.8 -> 1,757.7 s; Gpol step 113.5 -> 92.9 s | 4.61 GB every run | cut timing; ranges 1.7 s apart, no gain claimed (profiled runs 432.0 vs 439.6 s); tables and FLAG equal in all eight runs |
| 2026-12-13 | df-rest-513 (#513): `tools/dev_bench.py dev-cal --threads 8`, main twice and the branch once (host nash, shared 10 slots, nice 19 / ionice -c3, host otherwise idle) | dev-cal, 43 GB | calibrate 427.3 / 427.8 -> 423.9 s; CPU 1,762.6 / 1,768.5 -> 1,754.4 s | - | cut timing; `differences: []` main against itself and branch against main |
| 2026-12-12 | df-rest-513 (#513): `micro513.py`, `frequency_averaged` on 6,000 x 1,024 x 4, best of 3 (host nash, shared 1 slot) | random array | whole 1.681 s; blocks of 2^12 1.273, 2^14 0.938, 2^16 1.234, 2^18 1.237, 2^20 1.343, 2^22 1.681 s | - | bytes equal at every size |
| 2026-12-12 | df-rest-513 (#513): `python tools/check_all.py --quick` with a cold worktree venv and extension build (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | repo | 1,874 s (lock wait excluded; Linux leg 113 s) | - | PASS: pytest 2,736 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS |
| 2026-12-13 | df-chol-509 (#509): `rang._core.cal_df_solve`, main's extension (ecf22ab2) vs the branch's (c36f3468), #485's synthetic 64 antennas, one interval of 1 x 4,096 / 4 x 1,024 / 16 x 256 dumps x channels, `RAYON_NUM_THREADS=4`, 3 interleaved invocations x 3 runs each (host glacier, exclusive `heavy_lock.py run`, 00:07) | - | 2.554 -> 0.622 s, 0.721 -> 0.211 s, 0.381 -> 0.135 s (medians of invocation medians); every output bit-identical, variances included | - | cut timing |
| 2026-12-12 | df-chol-509 (#509): the same bench, branch without and with the prefetch of strided cells (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`) | - | 0.726 -> 0.664 s (ranges overlap), 0.272 -> 0.214 s, 0.243 -> 0.144 s; main 2.484 / 0.724 / 0.394 s in the same run | - | cut timing |
| 2026-12-12 | df-chol-509 (#509): kernels at n = 254, one thread, x86-64-v3, best of 5 x 100 (host glacier, shared 1 slot, beside builds) | - | Cholesky 1,374-1,433 -> 243-254 us; diagonal of the inverse 356-597 -> 221-230 us | - | cut timing, indicative |
| 2026-12-12 | df-chol-509 (#509): `python tools/check_all.py --quick` on c36f3468 (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | - | 1,859 s (lock wait excluded, Linux leg 90 s), PASS: Rust 453 core tests, pytest 2,726 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS with unchanged references | - | quick check (cold test build) |
| 2026-12-12 | df-chol-509 (#509): worktree venv with uv and `maturin develop --release --locked` at ecf22ab2 (host glacier, shared 4 slots) | - | 330 s; later rebuilds after a change to `leakage.rs` about 5 min each | - | build |
| 2026-12-14 | df-chol-509 (#509): `python tools/check_all.py --quick` on f008d764, the branch with main (7 commits) merged in (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell, host otherwise idle) | - | 1,484 s (lock wait excluded, Linux leg 102 s), PASS: Rust 455 core tests, pytest 2,729 passed / 174 skipped / 1 xfailed, gain-hash and output-hash gates PASS with unchanged references | - | quick check (rebuild after the merge) |
| 2026-12-14 | lightcurve-gate-515 (#515): `python tools/output_hash_gate.py --add`, then two compare runs, with the new `lightcurve` case (host glacier, shared `heavy_lock.py run --slots 4 --mem 12`, worktree venv) | A1 small, 12,480 rows, 64 channels | gate 28.1, 28.8 s; `lightcurve` case 1.1 s (4 positions, 4 intervals, `--channels-out 4`, 4 snapshots of 256²) | - | PASS twice; `research/determinism-matrix.md` section 10 |
| 2026-12-14 | lightcurve-gate-515 (#515): `uv venv` + `maturin develop --release --locked` at 6eebfe6c, then the gate with `--add` and two compare runs (**host nash**, shared `heavy_lock.py run --slots 4 --mem 8`, nice 19, ionice -c3, glibc 2.39, Python 3.14.10) | A1 small | build 392 s; gate 42, 41, 41 s wall (40.5, 40.6 s reported); `lightcurve` case 0.8 s | - | PASS twice |
| 2026-12-14 | lightcurve-gate-515 (#515): `python tools/check_all.py --quick -- --only ext-build` (cold worktree), then `python tools/check_all.py --quick` on 18f7852b (host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | repo | 401 s; 1,377 s (lock wait excluded, Linux leg 94 s); pytest 2,730 passed / 174 skipped / 1 xfailed | - | quick check PASS |
| 2026-12-14 | lightcurve-gate-515 (#515): `output-hashes.yml` on GitHub's runners, run 49185870297 (3 x ubuntu-24.04 Xeon 6975P-C, 3 x windows-2025 EPYC 7763 / 9V74) | A1 small | gate 21.2-21.9 s (Linux), 30.9-37.0 s (Windows); `lightcurve` case 0.44-0.46 s, 0.68-1.34 s | - | 335 hashes equal to the committed references on all six |
| 2026-12-14 | devbench-sd-492 (#492): `uv venv` + `maturin build --release --locked` at 5cbc5cb4 (**host nash**, shared `heavy_lock.py run --slots 8 --mem 24`, nice 19, ionice -c3, beside one 10-slot job) | repo | 401.7 s | - | build only |
| 2026-12-14 | devbench-sd-492 (#492): `tools/dev_bench.py dev-smoke-sd --threads 8`, runs 1 and 2 (**host nash**, shared 8 slots / 24 GB beside one 10-slot job, nice 19 / ionice -c3, load about 6; `research/results/dev-bench-sd-492/`) | dev-smoke, 3.8 GB | totals 536.2 / 504.9 s; flag 73.3 / 74.7, calibrate 123.9 (17.5 s I/O wait, noted) / 104.0, apply 17.7 / 18.6, image 61.3 / 60.4, selfcal 113.0 / 108.3 s (Sd solve 44.1 / 44.9, flag pass 1.9 / 2.0 s) | selfcal 5.36 GB, apply 4.89 / 5.11 GB | cut timing; `differences: []` run 2 against run 1 |
| 2026-12-14 | devbench-sd-492 (#492): `python tools/check_all.py --quick` (cold worktree; host glacier, inside `heavy_lock.py run --slots 4 --mem 12`, PowerShell) | repo | 1,677 s (lock wait excluded, Linux leg 85 s) | - | PASS; 2,742 passed, 174 skipped; gain-hash and output-hash gates PASS |
