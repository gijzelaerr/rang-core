# Output-hash gate and determinism matrix (issues #367, #390)

2026-12-09. Engineering (implemented and measured); no scientific claim. Branch `hash-gates`.

## 1. What was built

- **`tools/output_hash_gate.py`** (#367), the `output-hashes` step of `python -m rang.check`, so of the
  full and the quick `tools/check_all.py`. It writes A1 small from its seeds (`research/a1-simtruth.md`)
  in a scratch directory and runs the stages one at a time on the tutorial configuration
  (`examples/ms-to-image/config.yaml`) plus one selfcal round (Sp): generate, flag, calibrate, apply,
  image, selfcal. After each stage it hashes canonical content, not file bytes:
  - the MS columns the stage writes (generate: DATA, FLAG, FLAG_ROW, WEIGHT, SIGMA, WEIGHT_SPECTRUM,
    UVW, TIME, ANTENNA1/2, FIELD_ID; flag: FLAG, FLAG_ROW; calibrate: MODEL_DATA, FLAG; apply:
    CORRECTED_DATA, FLAG, WEIGHT_SPECTRUM; image: MODEL_DATA; selfcal: CORRECTED_DATA, CORRECTED_1GC,
    MODEL_DATA, FLAG);
  - every column of each CASA table in the stage's run directory (K, G, B, Gsec, F, F.append; subtables
    and keywords not hashed; a column whose cells hold no array, such as the tables' WEIGHT, is hashed
    as the reader's message);
  - every zarr array of selfcal's `gains.qc`, decoded by the core's blosc decoder;
  - every FITS file's pixels and its header without the volatile cards (`VOLATILE_CARDS`: DATE,
    ORIGIN, SOFTWARE, SWVERSIO, VERSION, HISTORY, COMMENT, CHECKSUM, DATASUM).

  Not hashed: JSON reports, logs, `state.json`, receipts (wall times, hosts, paths;
  `tools/dev_bench.py` hashes those stabilised on the dev fixtures). Arrays hash as little-endian
  bytes with dtype and shape, so one ulp anywhere changes the hash. 215 items in all.
- Pinned in the gate: 4 threads (RAYON_NUM_THREADS, `data.threads`, `image.threads`), generator
  workers 2, `RANG_GEMCLEAN_SIMD=avx2` and `RANG_WGRIDDER_SIMD=avx2`. The SIMD pin is meant to let one
  reference serve every x86-64-v3 host of a platform: gemclean's AVX-512 gather sum agrees with AVX2
  to rounding only (`rang.core.ENVIRONMENT`), and glacier has AVX-512 where nash has not. Not measured:
  whether another Linux host (an AVX-512 CPU, another glibc or NumPy build) reproduces nash's
  reference; NumPy's own CPU dispatch is not pinned. A different venv on glacier (main checkout:
  Python 3.14.10, NumPy 2.5.4, astropy 8.0.2, against the reference's 3.13.16, 2.5.5, 8.0.3)
  reproduced every array hash.
- **References**: `tests/data/output-hashes/a1-small.json`, one entry per platform
  (`<sys.platform>-<machine>`) with provenance: commit, dirty flag, UTC time, host, CPU model,
  `rustc +1.93`, Python, NumPy, astropy, the pinned settings and the stage times. Recorded:
  `win32-amd64` on glacier (AMD Ryzen 7 7700X) and `linux-x86_64` on nash (Xeon E5-2695 v4),
  first at `5e1426d8`/`934e62d6`. Merging main `2bdcd3cf` into the branch (gemclean now writes
  TELESCOP, OBSERVER, OBJECT, RADESYS, MJD-OBS and WSC* cards from the MS and the command line)
  changed 15 header hashes on each platform (5 image, 10 selfcal) and no array; the gate named
  exactly those, and both references were recorded again (`079b840a` on glacier, `6052f6ab` on nash,
  the same code). This is the gate's intended use. A platform without an entry reports SKIPPED and passes (contributors on macOS or
  aarch64). An intended change of outputs records the new reference with
  `python tools/output_hash_gate.py --update` in the same commit.
- Not in CI: the references are per platform and recorded on the owner's hosts, so GitHub's runners
  (other CPUs, other libm builds) are not held to them. A CI job would need its own reference per
  runner image; filed as #433 (with the portability measurement it needs first). Superseded
  2026-12-12: the references travel to GitHub's runners and the gate runs in CI (section 9).
- **`tools/determinism_matrix.py`** (#390): `generate` (A1 small at several worker counts), `base`
  (the gate's chain at 1 thread, 1 process, with a snapshot of the working directory before each
  stage), `run LABEL...` (each stage alone from its snapshot, so a difference in one stage cannot hide
  the next), `report` (identical bytes, or elements differing, max |a − b| and max |a − b| / |b|).
  Labels `tN-pM[-cR][-rK]`: N threads, M `data.processes`, R `data.chunk_rows`, K a repeat.

## 2. Cost

| Host | Gate wall | Per stage (generate, flag, calibrate, apply, image, selfcal) |
| --- | ---: | --- |
| glacier, Windows, shared 4 slots | 20.5-23.3 s (4 runs; one at 39.7 s on a loaded host) | 3.9-4.2, 2.7-3.0, 2.6-2.9, 2.2-2.4, 2.8-3.3, 6.3-7.1 s |
| nash, Linux, shared 4 slots | 31.6-32.5 s (3 runs) | 4.4-4.6, 1.8, 1.9-2.0, 1.6-1.7, 6.2-6.3, 13.1-13.4 s |

Under the 60 s bound, so the gate runs in the quick check too. Peak RSS 390 MB (nash, `time -v`).

With the Sd case (2026-12-10, issue #459, section 7): glacier 39.3-42.6 s (3 runs, `selfcal-sd`
17.9-21.6 s), nash 44.4-50.3 s (2 runs, `selfcal-sd` 13.6-20.8 s); shared 4-slot holds. Still under
60 s.

With the lightcurve case (2026-12-14, issue #515, section 10; after #466 made the Sd case 6-12 s):
glacier 28.1-28.8 s (2 runs, `lightcurve` 1.1 s), nash 40.5-40.6 s (2 runs, `lightcurve` 0.8 s);
shared 4-slot holds.

## 3. Stability of the gate

Five gate runs on glacier and three on nash (215 items), each in a new temporary directory, gave the same 215
hashes; every run of the matrix below, in another directory again, reproduced the base. No FITS card
other than the volatile list changes from run to run (the headers carry no paths or dates today;
DATE and ORIGIN are listed so a later writer cannot break the gate).

Across platforms the hashes differ from the first stage on: Windows and Linux agree on 9 of 11
generate items but not on DATA and UVW (most likely the simulator's trigonometry, which goes through
each platform's libm; not isolated), so everything computed from DATA differs too (flag happens to agree, 2 of 2; calibrate 68 of
80; apply 2 of 3; image 0 of 11; selfcal 78 of 108). This is why the references are per platform.

## 4. The matrix

A1 small: 12,480 rows (120 baselines, 104 integrations, 23 scans), 64 channels. `c480`: 480 rows per
chunk, so that the processes get work: with it, flag ran 32 `flag-block` tasks, calibrate 26
`chain-chunk` tasks (solves of 2 to 5 chunks per term, B in 4 channel chunks) and apply 52
`apply-casa` tasks, over 2 processes (each stage's `summary.json`, `chunking`). Image and selfcal have
no chunk tasks: `data.processes` does not reach them (gemclean is one process; selfcal solves and
applies in its own process), so for them `p2` only repeats the thread setting.

### glacier (Windows, Ryzen 7 7700X, shared 8 slots)

Run root `C:/Users/gijsm/Build/tmp/20261209-hash-gates/matrix-glacier` (`matrix.md`, `matrix.json`,
per-label `items.json`, logs and `*-summary.json`; the arrays, `items.npz`, and the MS copies were
deleted after the report); base t1-p1 from `gen-w2`.

| Generator workers | Seconds | Against gen-w2 |
| --- | ---: | --- |
| 1 | 3.52 | identical |
| 2 | 3.75 | identical |
| 4 | 4.82 | identical |
| 8 | 7.48 | identical |

| Run | flag | calibrate | apply | image | selfcal |
| --- | --- | --- | --- | --- | --- |
| t1-p1, t1-p1-r2 | identical | identical | identical | identical | identical |
| t4-p1, t4-p1-r2 | identical | identical | identical | identical | identical |
| t8-p1, t8-p1-r2 | identical | identical | identical | identical | identical |
| t1-p1-c480 | identical | identical | identical | identical | identical |
| t1-p2-c480 | identical | identical | identical | identical | identical |
| t4-p2-c480, -r2 | identical | identical | identical | identical | identical |
| t8-p2-c480 | identical | identical | identical | identical | identical |

### nash (Linux, Xeon E5-2695 v4, shared holds of 16, 4 and 2 slots)

Run root `~/rang-data/outputs/20261209-hash-gates/matrix-nash`; driver
`~/Build/tmp/20261209-hash-gates/matrix.sh`.

| Generator workers | Seconds | Against gen-w2 |
| --- | ---: | --- |
| 1 | 7.86 | identical |
| 2 | 4.64 | identical |
| 4 | 4.43 | identical |
| 16 | 4.31 | identical |

| Run | flag | calibrate | apply | image | selfcal |
| --- | --- | --- | --- | --- | --- |
| t1-p1, t1-p1-r2 | identical | identical | identical | identical | identical |
| t4-p1, t4-p1-r2 | identical | identical | identical | identical | identical |
| t16-p1, t16-p1-r2 | identical | identical | identical | identical | identical |
| t1-p1-c480 | identical | identical | identical | identical | identical |
| t1-p2-c480, -r2 | identical | identical | identical | identical | identical |
| t4-p2-c480, -r2 | identical | identical | identical | identical | identical |
| t16-p2-c480, -r2 | identical | identical | identical | identical | identical |

Wall times: generate 23 s, base 57 s (image 14 s and selfcal 32 s at one thread), the t16 labels
95 s, the gate's three runs 32 s each and the t4 labels 134 s, the t1 labels 330 s. Peak RSS 391 MB.
Archived reports: `research/results/determinism-matrix/{glacier,nash}-matrix.md`.

## 5. Verdict

Every stage is bit-identical across 1, 4, 8 and 16 threads, across 1 and 2 processes (where
processes reach the stage: flag, calibrate, apply), across chunking (`chunk_rows` 480 against one
chunk), and from run to run, on both hosts: 204 items per run, 24 runs, 0 differences. The generator
is bit-identical at 1, 2, 4, 8 and 16 workers. No stage is non-deterministic where it should be
deterministic, so no issue is filed under #390.

Limits of this result: A1 small is one configuration (Stokes I, K/G/B/Gsec/F, one Sp round,
Hogbom-style clean without multiscale, 16 antennas, 64 channels); polarisation terms (Kcross, Xf, Df),
multiscale, Sa/Sd and lightcurve are not in it, and neither are the dev fixtures' sizes, where chunk
and task counts are larger: filed as #434. The SIMD level of gemclean's gather sum (AVX2 against AVX-512) is known to
agree to rounding only and is pinned, not measured here. Windows and Linux differ from the first
stage (section 3): that is a platform difference, covered by per-platform references, not a
determinism fault.

## 6. Reproduce

```sh
python tools/output_hash_gate.py              # compare with this platform's reference
python tools/output_hash_gate.py --update     # record it (an intended change)
O=<run root>
python tools/determinism_matrix.py generate $O --workers 1,2,4,16
python tools/determinism_matrix.py base $O
python tools/determinism_matrix.py run $O t1-p1 t1-p1-r2 t4-p1 t16-p1 t1-p1-c480 t1-p2-c480 t16-p2-c480
python tools/determinism_matrix.py report $O
```

Run each thread count under its own heavy-lock hold (`--slots` equal to the threads); labels of one
run root run one after another (they share `$O/work`, the base's path, because a run directory
refuses an MS at another path).

## 7. The Sd selfcal case (issue #459, 2026-12-10)

Engineering (gate coverage); no scientific claim. Branch `gate-sd-selfcal`.

- **Why**: #436 made `selfcal.solver_flags.mode: auto` the default (QuartiCal's mad_flags after each
  Sd solve when every term is Sd). The gate's one Sp round, the gain-hash gate and the dev fixtures
  (Sp, Sa) run no Sd selfcal, so neither the Sd path nor the new default was gated.
- **What**: a seventh case, `selfcal-sd`, after the six stages. After image the gate copies the MS
  and its run directory aside; after the Sp selfcal has been hashed it puts them back at the same
  path (a run directory refuses an MS at another path) and runs `selfcal` with `{rounds: 1, terms:
  [{type: Sd}]}` and no `solver_flags` key, so the default `auto` runs as `quartical`. It hashes
  what the selfcal stage hashes (MS CORRECTED_DATA, CORRECTED_1GC, MODEL_DATA, FLAG; the Sd
  `gains.qc` arrays; every FITS) plus one text item, `summary:solver_flags`: the selfcal
  `summary.json` `solver_flags` record as sorted JSON (`absent` when the pass did not run). 109
  items; 324 in all. On A1 small the pass flags 5,193 cells (20,772 with correlations, all on
  SIM-TARGET, all with non-zero weight): `cells_flagged_before` 86,509, `after` 91,702.
- **Reference**: recorded with a new `--add` (only the cases a platform lacks, after every recorded
  case matched; the recorded hashes and provenance are left as they were, the new case's provenance
  is under `provenance.added`). `win32-amd64` on glacier at f8dd25e6, `linux-x86_64` on nash at
  9109502a (worktree venv, Python 3.14, the six stages matched the 2026-12-09 reference first).
  Windows and Linux agree on 78 of 109 items (the `summary:solver_flags` record among them).
- **Checks**: three compare runs on glacier, each in a new temporary directory, PASS with 0
  differences; two on nash, PASS. With the default flipped to `off` by hand in `rang.core_config`
  (then reverted), the gate failed in `selfcal-sd` only (`ms:FLAG` and `summary:solver_flags` among
  the differences; the six other stages ok), and the case took 6.3 s instead of 17.9-21.6 s: on A1
  small the pass costs about 12-15 s of the case's wall on glacier (indicative, shared hold).
- **Cost**: the case adds 14-21 s to the gate, so to `check_all --quick` and the full check (section 2).
- Not covered: Sd mixed with Sp or Sa (`auto` is off there), more than one round, `data.processes` 2.

## 8. The averaged arm (issue #468, 2026-12-10)

Engineering (measured), branch `avg-determinism`; details in
`research/results/avg-determinism/README.md`.

- **Why**: section 5's matrix never set `average_time`. On dev-cal,
  `data.memory_limit_gb` changed the averaged solves' results by up to 1.5e-7
  relative (branch `df-determinism`). The cause: each read block's rows were
  reduced pairwise before being added to the running sum.
- **Tool**:
  - `base OUT --average`: `calibrate.average_time`,
    `calibrate.average_freq` and `selfcal.average_time` on, in its own run
    root.
  - Labels `-mG` (`data.memory_limit_gb` G) and `-avg`, so
    `tN-pM[-cR][-mG][-avg][-rK]`.
  - On A1 small, 0.72 GiB cuts every averaged solve's read block to about
    1,013 rows, against one block of up to 2,400 at the default.
    `research/results/avg-determinism/blocks.py` computes the planned blocks.
- **Result** (nash, labels t4-p1-avg, t4-p1-m0.72-avg and t1-p1-m0.72-avg
  against base t1-p1 averaged):
  - Main `564d0cc0` differs in selfcal at 0.72 GiB: CORRECTED_DATA in 2 of
    3,194,880 cells (relative 3.9e-10) and the Sp gains in 16 of 64 (1.3e-13).
  - The fix (each row added to the running sum in turn) is identical in every
    stage and label.
  - The gate's own configuration has no averaging, so its references are
    unchanged.

```sh
python tools/determinism_matrix.py generate $O --workers 2
python tools/determinism_matrix.py base $O --average
python tools/determinism_matrix.py run $O t4-p1-avg t4-p1-m0.72-avg t1-p1-m0.72-avg
python tools/determinism_matrix.py report $O
```

## 9. The gate in CI (issue #433, 2026-12-12)

Engineering, measured; no scientific claim. Branch `ci-hash-gate-433`. Compact archive:
`research/results/ci-hash-gate-433/portability.json`, with each runner's CPU, NumPy dispatch, versions,
times and whether its recorded hashes equal the reference, plus the WSL recording and its differences.

- **Question**: do the references recorded on nash (`linux-x86_64`) and glacier (`win32-amd64`) hold on
  other hosts of the same OS (other CPUs, AVX-512 or not, NumPy's unpinned dispatch, CI's build with
  LTO off and 16 codegen units, Python 3.14.10)?
- **Runners**: `.github/workflows/output-hashes.yml` (temporarily also on push to the branch) ran the
  gate against the committed references and then recorded the runner's own hashes (`--update` into the
  runner's copy, uploaded as an artifact), three jobs per image. Run 48957491776, commit 4747f8e8:

  | Job | CPU | NumPy SIMD found | Against reference | Recorded = reference | Gate |
  | --- | --- | --- | --- | --- | ---: |
  | ubuntu-24.04 1 | AMD EPYC 7763 | X86_V3 | PASS, 324 items | identical | 27.1 s |
  | ubuntu-24.04 2 | Intel Xeon Platinum 8370C | X86_V3, X86_V4, AVX512_ICL | PASS | identical | 31.6 s |
  | ubuntu-24.04 3 | Intel Xeon 6975P-C | X86_V3, X86_V4, AVX512_ICL, AVX512_SPR | PASS | identical | 22.2 s |
  | windows-2025 1 | AMD EPYC 7763 | X86_V3 | PASS | identical | 37.3 s |
  | windows-2025 2 | AMD EPYC 7763 | X86_V3 | PASS | identical | 35.3 s |
  | windows-2025 3 | AMD EPYC 9V45 | X86_V3 | PASS | identical | 23.7 s |

  Python 3.14.10, NumPy 2.5.5, astropy 8.0.3 on every runner. Four CPU models, AVX-512 dispatch on and
  off: every one of the 324 hashes equals nash's on Linux and glacier's on Windows.
- **WSL on glacier** (Ubuntu with glibc 2.43, Ryzen 7 7700X with AVX-512, a uv venv on WSL's own disk,
  `~/Build/tmp/20261212-ci-hash-gate-433`, Python 3.14.8): two runs gave the same hashes and both
  FAIL against nash in 81 of 324 items. generate and flag match; the first difference is calibrate's B,
  F, F.append and Gsec tables (K and G match), then apply's CORRECTED_DATA, every image array and most
  of selfcal and selfcal-sd. The same 81 differ with `NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL"`
  (`numpy.show_runtime()` then finds X86_V3 only), so NumPy's dispatch is not the cause. nash and the
  `ubuntu-24.04` image both carry Ubuntu 24.04's glibc 2.39; the most likely cause is the libm of the
  newer glibc (not isolated). So a Linux reference holds for one glibc, not for one OS.
- **Decision**: the references travel to both runner images, so `tests.yml` runs the gate as it is,
  after pytest in the `pytest` job on `ubuntu-24.04` and `windows-2025`, with the extension that job
  built: no per-runner references, no new key. Pinning NumPy's dispatch is not needed (it changed
  nothing). The gate step runs when pytest fails too (`!cancelled()`), so a red pytest does not hide
  it.
- **Refresh path**: an intended change of outputs records both references in the same commit as
  before (`--update` on glacier and nash, or `--add` for a new case). A contributor without those
  hosts runs `gh workflow run output-hashes.yml --ref <branch>` (once the workflow is on main) and
  copies the `linux-x86_64` and `win32-amd64` entries of the artifacts' `a1-small.json` into the
  committed file; the provenance then names the runner. Should a runner image move to another glibc
  or C runtime, the gate fails on every branch with the same items from calibrate on; the same
  workflow records the new hashes, and the decision above (one key per platform) is revisited with a
  key per runner image.
- **Validation** (`tests` workflow, the gate step after pytest):

  | Run | Commit | ubuntu-24.04 | windows-2025 |
  | --- | --- | --- | --- |
  | 48958202352 attempt 1 | b39d1908 | PASS, 16.4 s | PASS, 36.2 s |
  | 48958202352 attempt 2 (rerun, new VMs) | b39d1908 | PASS, 20.7 s | PASS, 34.7 s |
  | 48960501978 | 4256b0e4, deliberate: A1 small's first DATA value one ulp up (real part, `np.nextafter`) | FAIL, 16.7 s | FAIL, 36.9 s |

  The red run's pytest passed on both (2,671 and 2,644 passed), so the gate alone made it red. It
  named generate's `ms:DATA` and then apply (CORRECTED_DATA), selfcal and selfcal-sd; flag,
  calibrate and image kept every hash (one ulp in one of 3.2 M visibilities did not move the
  solutions or the images at all). 4256b0e4 was reverted by a new commit (ccb8e33d); no force-push.
- **Known limitation**: a Linux host with another glibc (WSL on glacier, a newer distribution) fails
  the gate in the quick check although nothing changed; the gate does not key Linux references by
  glibc. Addressed by issue #508 (2026-12-14): references are keyed by platform and C runtime
  (`linux-x86_64-glibc2.39`, `win32-amd64-ucrt<build>`), a host with another runtime skips (or
  records its own entry with `--update`), and CI passes `--require`. The libm call behind the
  2.39/2.43 difference is still not isolated (it needs a 2.43 host).

## 10. The lightcurve case (issue #515, 2026-12-14)

Engineering (gate coverage); no scientific claim. Branch `lightcurve-gate-515`.

- **Why**: the gate ran nothing of `rang-core lightcurve`, so #482's one-pass DFT and grid-edge count
  merged on tests and nash files only (`research/results/lightcurve-482/README.md` section 3).
- **What**: an eighth case, `lightcurve`. After image (the command only reads the MS, so selfcal and
  the Sd case start from the same bytes as before) the gate runs `rang-core --no-receipt lightcurve
  a1-small.ms --field SIM-TARGET --position centre=300.0,-36.0 --position east=300.05,-36.0
  --position south=300.0,-36.04 --position far=300.0,-35.6 --interval-steps 14 --size 256 --scale
  3asec --channels-out 4 --fits` with the gate's thread and SIMD pins: the residual CORRECTED_DATA
  minus MODEL_DATA, unit weights (the default), 4 intervals of 14 of the target's 56 integrations
  (1,680 rows each), 4 groups of 16 channels, 4 dirty snapshots. `far` lies outside the snapshots
  (no pixel); 296 weighted samples lie beyond the grid's edge at 3 arcsec, so `outside_grid` is not
  zero (162, 114, 20, 0 per interval; glacier). It is reported last. 11 items, 335 in all:
  - `lightcurve.csv` and `dynspec.csv` as text;
  - `lightcurve.json` as sorted JSON without `seconds` (wall times) and `ms` (the scratch path);
  - each snapshot FITS as every other FITS (pixels; header without the volatile cards).

  A file that is not written is hashed as `absent`. The receipt is not written (times, paths).
- **Reference**: recorded with `--add` after every recorded case matched. `win32-amd64` on glacier and
  `linux-x86_64` on nash (glibc 2.39-0ubuntu8.13, Python 3.14.10, a worktree venv in the run root),
  both at d8ea125f. Windows and Linux agree on the 4 FITS headers and on none of the other 7 items,
  as for image (0 of 11): the residual differs from generate on (section 3).
- **CI runners**: `gh workflow run output-hashes.yml --ref lightcurve-gate-515`, run 49185870297 at
  18f7852b, three jobs per image. Each passed against the committed references with 0 differences
  and recorded 335 hashes equal to them, the lightcurve case's 11 included:

  | Job | CPU | Against reference | Recorded = reference | Gate | `lightcurve` |
  | --- | --- | --- | --- | ---: | ---: |
  | ubuntu-24.04 1 | Intel Xeon 6975P-C | PASS | identical | 21.2 s | 0.44 s |
  | ubuntu-24.04 2 | Intel Xeon 6975P-C | PASS | identical | 21.4 s | 0.45 s |
  | ubuntu-24.04 3 | Intel Xeon 6975P-C | PASS | identical | 21.9 s | 0.46 s |
  | windows-2025 1 | AMD EPYC 7763 | PASS | identical | 37.0 s | 0.77 s |
  | windows-2025 2 | AMD EPYC 9V74 | PASS | identical | 30.9 s | 0.68 s |
  | windows-2025 3 | AMD EPYC 7763 | PASS | identical | 36.4 s | 1.34 s |

  ubuntu-24.04 carries glibc 2.39-0ubuntu8.12; Python 3.14.10 on every runner. All three Linux jobs
  drew the same CPU model this time (four models in section 9), so the lightcurve case is shown on
  one Intel model on Linux and two AMD models on Windows, not on every model of section 9.
- **Stability**: two compare runs after `--add` on each host, each in a new temporary directory:
  glacier PASS, PASS (28.1, 28.8 s; `lightcurve` 1.1 s); nash PASS, PASS (40.5, 40.6 s; 0.8 s).
  Before the reference existed, two runs on glacier gave the same 11 hashes. Quick check on 18f7852b
  (glacier): PASS, pytest 2,730 passed / 174 skipped / 1 xfailed, gain-hash gate PASS.
- **It catches a change** (commit df6fedac, deliberate, reverted by dbe244ba; no force-push): while
  the lightcurve case reads the MS, the real part of the target's first unflagged XX CORRECTED_DATA
  value (row 1440, channel 0) is four ulps up; the row is put back before selfcal.

  | Where | Gate | Differences |
  | --- | --- | --- |
  | glacier (local, 32.4 s) | FAIL, exit 1 | `lightcurve` only: `lightcurve.csv`, `dynspec.csv`, `lightcurve.json`, snapshot `t0000` pixels |
  | nash (local, 40.6 s) | FAIL, exit 1 | the same four |
  | CI `tests` run 49187379788, ubuntu-24.04 (16.6 s) | FAIL | the same four |
  | CI `tests` run 49187379788, windows-2025 (36.2 s) | FAIL | the same four |

  The red CI run's pytest passed on both images and lint and rust were green.

  Every other case kept every hash on all four, so the case alone made the gate red. The other three
  snapshots' pixels and all headers did not move (the value is in the first interval).
- **One ulp is not enough, and that is arithmetic, not the gate** (null, kept): with the same value
  one ulp up the gate passed on glacier. CORRECTED_DATA minus MODEL_DATA is a single-precision
  subtraction; for this cell (0.464545 minus 0.13812958) the exact difference lies halfway between
  two single-precision numbers both before and after the change, and both round to the same one
  (ties to even), so the residual, and every output, is the same number. An earlier trial on the MS
  as the Sd case leaves it did see one ulp (both CSVs, the JSON and the first snapshot).
- **Cost**: 0.8-1.3 s on glacier and nash, 0.4-1.3 s on the runners; the gate stays at 28-41 s.
- Not covered: `--weights ms`, `--stokes V`, `--candidates`, `--gridder wstack`, `--no-model`, the
  receipt, and the DFT without `--channels-out` (the two-kernel path; pytest compares the two).

## 11. More configurations and the lightcurve stage (issue #434, 2026-12-14)

- **Question**: are the configurations the A1 small chain leaves out bit-identical across threads,
  processes with chunking, and run to run: the polarisation chain (Gpol, KCROSS, Xf, Df, P applied
  with parang), two selfcal rounds (Sp then Sa), an Sd round, and multiscale clean of two joined
  channels; and `rang-core lightcurve` as a stage of the matrix?
- **Tool**: `tools/determinism_matrix.py base OUT --config OVERLAY.yaml` merges an overlay into the
  gate's configuration (mappings key by key, lists replaced); the base records it and every `run` of
  that root applies it. The overlays are `tools/determinism/{pol,selfcal-sp-sa,selfcal-sd,
  multiscale-joined}.yaml`. The chain now ends with `lightcurve` (the gate's case, from the snapshot
  image left, as the gate runs it); a root made before this has no lightcurve column. A1 small has no
  polarised calibrator, so the polarisation overlay writes CARACal's NRAO 3C286 model on SIM-GCAL:
  the solutions are not physical, only repeatable. An IQUV image is refused with `write_model`
  (which selfcal needs), so the images stay Stokes I.
- **Run**: a 4-core cloud container (Intel Xeon @ 2.30 GHz, Linux, glibc 2.39), main 79332e5c with
  the extension built from it plus #101 (its key off), one generator (2 workers), one base per
  configuration at t1-p1, then `t1-p1-r2 t4-p1 t8-p1 t16-p1 t1-p1-c480 t4-p2-c480 t16-p2-c480`
  (threads above 4 oversubscribed). Items per base: pol 278, Sp+Sa 320, Sd 226, multiscale 286.
  Tables: `research/results/determinism-434/<overlay>.md`.
- **Result**: every cell identical, 4 configurations x 7 runs x 6 stages (flag, calibrate, apply,
  image, selfcal, lightcurve). No issue filed.
- **Windows and nash (2026-12-14, glacier and nash, main 8b1ec134)**: the four overlays on glacier,
  same labels: every cell identical (`research/results/determinism-434/windows-*.md`). dev-smoke at
  1, 8 and 16 threads on nash, two runs each: every MS, caltable, image and flag-version hash
  identical; only the run records (image-report.json, summary.json) differ, by the thread count and
  the gridder's `cache_bytes` (`research/results/determinism-434/nash-dev-smoke.md`).
- **Not done before that**: the dev-smoke run at 1/8/16 threads on nash and Windows. Base seconds at one thread: the polarisation calibrate stage 2.0 s (1.0 s
  without), selfcal 17.6-26.5 s; a polarisation case in the output-hash gate (calibrate and apply,
  about 3.5 s) fits the quick check's 60 s, but needs a Windows reference recorded with it
  (glacier or output-hashes.yml), so it is proposed, not added.

## 12. A part of the matrix in CI (issues #162 and #125, 2026-12-15)

Engineering, no claim. Until now the identities of sections 4 and 11 were read by hand on the hosts;
`tests/test_thread_identity_162.py` runs a part of them in pytest on every push (Linux and Windows):

- `base --until STAGE` ends the chain at a stage (its snapshots and its record end there), and
  `run --stages S,...` reruns only those stages from the base's snapshots; `report` marks the
  others `-`.
- Cases, each a base at t1-p1 up to the stage, then only that stage under the other labels:
  Högbom image at t3-p1 and t8-p1 and multiscale with two joined channels at the same (#162:
  gemclean's FITS pixels and headers, MODEL_DATA); selfcal Sp then Sa, and Sd, at t4-p1 and t4-p2-c480
  (#125: the gain store's arrays and the columns selfcal writes, at 4 threads and in chunks shared by
  2 processes). Every item must have the same bytes as the base.
- Cost: 99 s wall for the four cases on the 4-core cloud container (pytest -n 4, 4 min CPU), main
  d388432d. All four pass there.
- The gain-hash part of #125 is already covered: the output-hash gate hashes selfcal's `gains.qc`
  arrays for Sp and, in its `selfcal-sd` case, Sd (sections 1 and 7), in CI since section 9.
