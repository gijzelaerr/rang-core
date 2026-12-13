# df-rest-513: the rest of #478, measured first on dev-cal

Branch `df-rest-513`, 2026-12-12, hosts nash (measurements) and glacier
(tests). Issue #513 lists what #478 left: a memo for `calwt_factor`, the
`frequency_averaged` temporaries, unaveraged Df's three gauge loads and the
whole-band row-weight pass, and asks for a timing of calibrate on dev-cal.
An engineering change that must not alter results: bit-identity, a cut
timing, no claim.

Status: measured. **Three of the four pieces do not run on dev-cal and are
not implemented. The fourth (`frequency_averaged`) is implemented,
bit-identical; dev-cal calibrate 438.5 -> 428.0 s mean of 3 + 3 runs
(-2.4 %, ranges 1.7 s apart: "Faster" by the rule, by a thin margin; not
claimed as a gain, a caution added post hoc: section 3).** The decision rule
below was committed (03882615) before any timing run finished.

## 1. Where calibrate's time goes on dev-cal (main ecf22ab2)

`rang-core calibrate` on a fresh copy of dev-cal (558,558 rows, 1,024
channels, D's configuration: `average_time`, `average_freq`,
`casa_phase_weights`, `data.weights: uniform`, 8 GiB limit, model from the
frozen MODEL_DATA), through `prof513.py` (wall-clock timers around the
functions below, per step; `time/main-prof/`): 432.0 s elapsed, tables and
FLAG those of the unprofiled runs.

| Step | total s | read | prepare | solve | chunks |
| --- | ---: | ---: | ---: | ---: | --- |
| K | 57.5 | 35.8 | 19.5 | 2.1 | 1 |
| G | 32.0 | 3.1 | 28.8 | 0.0 | 1 |
| B | 32.2 | 1.7 | 28.1 | 2.3 | 1 |
| extendflags | 39.2 | 12.5 | 24.8 | 0.0 | - |
| Gpol | 104.2 | 21.9 | 82.1 | 0.0 | 2 (of intervals) |
| Kcross | 20.8 | 0.6 | 20.1 | 0.0 | 1 |
| Xf | 20.9 | 1.0 | 19.9 | 0.1 | 1 |
| Df | 45.0 | 1.6 | 42.6 | 0.7 | 1 |
| Gsec (child) | 32.6 | 8.5 | 24.0 | 0.0 | not profiled |
| Asec (child) | 165.4 | 18.9 | 16.7 | 101.8 | not profiled |
| F (child) | 24.1 | 0.7 | 23.3 | 0.0 | not profiled |

Gsec, Asec and F run in a child process beside Gpol to Df (issue #82): 222 s
against 191 s, so the child lane sets the stage's wall time after
extendflags, and the timers (set in the parent) did not reach it.

Inclusive seconds per function (calls), the parent's steps:

| Function | K | G | B | Gpol | Kcross | Xf | Df |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `cal_chunks._load_averaged` | 54.1 (1) | 29.7 (1) | 28.7 (1) | 87.3 (2) | 19.7 (1) | 19.8 (1) | 41.3 (1) |
| `prepare` (`_Field` or `_PolField`) | 13.5 (60) | 21.4 (60) | 21.9 (60) | 66.9 (30) | 15.3 (30) | 14.9 (30) | 31.6 (60) |
| `cal_gain._pre_apply` | - | 6.8 | 7.4 | 6.6 | 6.9 | 7.1 | 17.0 |
| `cal_gain.row_weights` | 8.5 | 8.7 | 8.6 | 3.0 | 4.2 | 4.2 | 5.9 |
| `cal_gain.sigma_weights` | - | 5.4 | 5.3 | 2.7 | 2.6 | 2.7 | 5.3 |
| `cal_gain.model_divided` | - | - | - | 39.6 (30) | - | - | - |
| `cal_gain.frequency_averaged` | - | 1.05 (1) | - | 10.60 (4) | - | - | - |
| `cal_chunks.PassCache` put + get | - | - | - | 2.43 (2 + 2) | - | - | - |
| `cal_chunks._read` | 35.5 | 2.9 | 1.5 | 9.5 | 0.5 | 0.9 | 1.5 |
| `cal_chunks.accumulate` (+ gauge) | 2.7 | 1.7 | 1.6 | 1.7 | 0.9 | 0.8 | 2.5 |
| `cal_chunks._averaged` | 1.4 | 1.4 | 1.4 | 7.4 | 1.5 | 1.4 | 2.2 |
| `cal_pol.rotate` | - | - | - | 0.8 | 0.9 | 0.9 | 2.0 |
| `cal_chunks.gauge` | - | - | - | - | - | - | 42.0 (1) |

What this says about the issue's four pieces:

| Piece | Calls on dev-cal | Seconds | Decision |
| --- | ---: | ---: | --- |
| `_PolField.calwt_factor` (and `cal_gain.calwt_factor`) | 0 | 0 | not implemented: D's configuration sets no `xf_calwt` nor `*_calwt` |
| `frequency_averaged` | 5 seen (G 1, Gpol 4; Gsec and F unseen) | 11.65 | implemented (section 2) |
| unaveraged Df's gauge loads (`cal_chunks.load`) | 0 | 0 | not implemented: `average_time` is on; off, dev-cal is refused at 8 GiB (K needs 55.1 GiB, `research/tool-timings.md` 2026-12-10) |
| whole-band row-weight pass (`cal_chunks.whole_row_weights`) | 0 | 0 | not implemented: every averaged solve is one whole chunk (Gpol two chunks of intervals, each whole), so no channel chunk exists |

- **The audit's "about 70 s of prepare on dev-cal" does not hold after
  #478.** Df takes 45.0 s, one load of the field (41.3 s). `gauge` (42.0 s
  inclusive) holds that load: with one chunk the arrays are kept in memory,
  so its other two passes and the histograms cost 0.7 s. Xf takes 20.9 s
  and B 32.2 s, each one load. Nothing in Df, Xf or B is repeated.
- **Where their time is:** the one whole-band prepare per term. Df: the
  pre-apply of five tables 17.0 s, the rows' weight sums 5.9 s, the SIGMA
  weights 5.3 s, P's rotation 2.0 s, the time average 4.7 s
  (`accumulate`, `_averaged`).
- **Not one of the four pieces, for the coordinator:** over the parent's
  steps `_pre_apply` is 52 s, `row_weights` 43 s, `sigma_weights` 24 s and
  Gpol's `model_divided` 39.6 s (each a NumPy pass over arrays of the read
  block's size, 5 million rows x channels a block; system time is 375 s of
  the stage's 1,779 CPU s). Not touched here.

## 2. The change (`python/rang/cal_gain.py`)

- `frequency_averaged` computes in blocks of rows of
  `FREQUENCY_AVERAGE_CELLS` (2^14) cells, so its double-precision
  temporaries (masked weights, weighted data, weighted model: 40 bytes a
  cell) stay in the cache instead of being three arrays of the chunk's
  size. The expressions are main's (`_frequency_averaged`, kept as the
  tests' reference), applied to slices of rows; a row's sums do not depend
  on the other rows. `micro.log` (nash, 6,000 x 1,024 x 4, best of 3):
  1.68 s whole, 0.94 s at 2^14 (the fastest of 2^12 to 2^22; 1.23 s at
  2^16), bytes equal at every size.
- A replayed solve (two chunks or more: pass 1 counts, pass 2 solves) kept
  pass 1's loaded arrays in the `PassCache` and averaged them in frequency
  again in pass 2. With `average_freq` the arrays put there are now the
  averaged ones (one channel): one averaging per chunk, not two, and scratch
  files of one channel instead of the band's (Gpol on dev-cal: put + get
  2.43 s -> 0.01 s). Pass 2 gets the bytes pass 1 computed.
- Not done: a Rust kernel. The sums run channel by channel per row and
  correlation (NumPy's order for this layout); the blocks keep that order
  by construction, a kernel would have to reproduce NumPy's complex product
  of non-finite values as well. What is left of the function is 3.8 s of a
  430 s stage.

The other three pieces: no code. For the row-weight pass the #478 note's
reason stands and is sharper now: `row_weights` sums a row's channels with
NumPy's pairwise order over the whole band, so sums per channel chunk
cannot give the same bits without re-implementing that order; and the pass
did not run here.

## Decision rule (written before the timing runs)

Identity (required): `tools/dev_bench.py dev-cal`, main against itself and
the branch against main, `differences: []`; the calibrate table files and
the MS's FLAG equal in all timing runs; the new tests; the quick check with
unchanged references.

Timing: `rang-core calibrate` alone on a fresh copy of dev-cal, nash, heavy
lock shared 10 slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`,
3 runs per arm interleaved main, branch, branch, main, main, branch
(`drive.sh`), wall = `/usr/bin/time -v` elapsed. Cut timings on a shared
host. The rule of `research/results/fieldcache-ws-477/`:

- **Faster**: branch mean wall at least 2 % below main's and the arms'
  ranges apart.
- **Slower**: at least 2 % above with ranges apart: not merged.
- **Null**: anything else. **Expected: null.** The profile puts the changed
  function at 11.7 s of 432 s, 10.6 s of it in Gpol, which runs beside the
  longer secondary lane (Gsec, Asec, F in a child process).

Also reported, not deciding: Gpol's step seconds and the function's seconds
in a profiled run of each arm (`prof513.py`), user + sys CPU.

## 3. Result

Arms: main ecf22ab2 (`venv-main`, release wheel built on nash in 399.3 s)
and the branch at ad0afb2c (`venv-branch`: main's wheel with the branch's
`python/rang/*.py` copied over it; the branch changes no Rust;
`overlay.sha`). All runs on nash, 2026-12-12 23:03 to 2026-12-13 00:58,
shared 10 slots / 24 GB, nice 19, ionice -c3, `RAYON_NUM_THREADS=8`; another
task's 8-slot job (about 7 cores) ran beside every run up to main-2 and had
ended by main-3, branch-3 and the three `dev_bench` runs (`lock-after.txt`).

### Identity: holds

- `dev_bench dev-cal`: main-2 against main-1 `differences: []`, branch-1
  against main-1 `differences: []` (`bench/`).
- The 210 calibrate table files (`tables.sha`) and the MS's FLAG
  (`flag.sha`) are equal in all eight calibrate runs (3 + 3 timed, the two
  profiled).
- Tests (`tests/test_e2_average_freq.py`):
  - `test_frequency_averaged_in_row_blocks_is_the_whole_array_bit_for_bit`:
    the blocked function against main's on 1,024, 4,096, 1,023, 257, 129,
    17 and 1 channels, 4, 2 and 1 correlations, 0 to 64 rows, with wholly
    flagged rows, zero weights, NaN and infinite data, model and weights
    (flagged and not), broadcast and non-contiguous inputs, at five block
    sizes from one cell to the whole array: dtype, shape and bytes equal.
    The test MS has 16 channels, where NumPy's order of summation could
    hide a difference; hence the widths.
  - `test_chunked_average_freq_averages_each_chunk_once`: G (`ap` and
    `p`) and Gpol (with and without CASA's phase weights) on two chunks or
    more with small blocks: tables (CPARAM, FLAG, PARAMERR, SNR, TIME
    bytes) equal main's path (the whole-array function, pass 2 loading and
    averaging again); one averaging per chunk against two; the scratch
    arrays hold one channel; no scratch directory left.
- Quick check on glacier at ad0afb2c's code (`check_all.py --quick` inside
  `heavy_lock.py run --slots 4 --mem 12`, PowerShell): PASS in 1,874 s
  (Linux leg 113 s): Rust 450 core tests, pytest 2,736 passed / 174 skipped
  / 1 xfailed, gain-hash gate PASS (read from the archive), output-hash
  gate PASS (`win32-amd64`, reference 079b840a). No reference changed. CI
  `tests` and `docs` green on ad0afb2c.

### The function (profiled run of each arm, `time/*-prof/prof.json`)

| | main | branch |
| --- | ---: | ---: |
| `frequency_averaged`, Gpol | 10.60 s (4 calls) | 3.15 s (2 calls) |
| `frequency_averaged`, G | 1.05 s (1) | 0.62 s (1) |
| `PassCache` put + get, Gpol | 2.43 s | 0.01 s |

14.1 s -> 3.8 s in the parent's steps; Gsec and F (child) not seen.

### Timing (`time/`, `times-collected.tsv`; cut timings, shared host)

| run | wall s | user s | sys s | prepare s | Gpol s | Asec s (child) | Df s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main-1 | 443.2 | 1411.9 | 404.4 | 354.3 | 117.7 | 173.6 | 49.1 |
| main-2 | 441.3 | 1412.0 | 390.9 | 344.1 | 111.6 | 173.2 | 48.1 |
| main-3 | 431.1 | 1392.7 | 390.7 | 339.5 | 111.2 | 169.7 | 45.5 |
| branch-1 | 428.9 | 1397.9 | 365.5 | 315.4 | 92.7 | 165.2 | 45.5 |
| branch-2 | 429.4 | 1392.0 | 365.2 | 315.7 | 94.1 | 164.7 | 45.1 |
| branch-3 | 425.8 | 1381.3 | 371.1 | 312.3 | 92.0 | 163.4 | 44.8 |
| mean main | 438.5 | 1405.5 | 395.3 | 346.0 | 113.5 | 172.2 | 47.6 |
| mean branch | 428.0 | 1390.4 | 367.3 | 314.5 | 92.9 | 164.4 | 45.1 |
| branch / main | -2.4 % | -1.1 % | -7.1 % | -9.1 % | -18.1 % | -4.5 % | -5.1 % |
| main-prof (timers) | 432.0 | 1403.7 | 375.1 | 330.0 | 104.2 | 165.4 | 45.0 |
| branch-prof (timers) | 439.6 | 1407.8 | 397.8 | 343.5 | 108.4 | 171.0 | 47.6 |

Wall is `/usr/bin/time`'s elapsed; `prepare` the steps' seconds summed. Peak
RSS 4.61 GB in every run. `dev_bench` (one run per arm, host otherwise
idle): 427.3 and 427.8 s (main twice) -> 423.9 s, CPU 1,762.6 / 1,768.5 ->
1,754.4 s.

### Verdict

- **By the frozen rule: Faster** (-2.4 %, slowest branch run 429.4 s,
  fastest main run 431.1 s). The expectation written beforehand was null.
- **Not claimed as a gain (a caution added post hoc, 2026-12-14: the rule
  did not make the profiled runs or the host's load deciding).** The margin between the ranges is 1.7 s; the two
  profiled runs go the other way (main 432.0 s, branch 439.6 s) and with
  them the ranges overlap; on the idle host the `dev_bench` runs differ by
  0.8 %. The function's own saving is 10.3 s, nearly all in Gpol, which is not on the
  longer lane. Gpol's step fell by 20.6 s in the timed runs and Asec, in the
  child beside it, by 7.8 s, with 28 s less system time: consistent with
  less memory traffic beside the child lane, but Gpol's step varies by
  14 s between main's own four runs (`model_divided` 39.6 s against 48.6 s
  in the two profiled runs), so this is not shown.
- By host load (post hoc): with the other task's 8-slot job beside, main
  443.2 / 441.3 s against branch 428.9 / 429.4 s (about -3 %); host
  otherwise idle, timed runs 431.1 against 425.8 s and `dev_bench` 427.3 /
  427.8 against 423.9 s (about -1 %). The 1.7 s between the ranges is set by
  main-3, the one timed main run on the idle host. Every matched pair has
  the same sign.
- Read it as: identical outputs, 10.3 s less work in `frequency_averaged`
  and its scratch, about -1 % of dev-cal calibrate's wall on an idle host
  and about -3 % beside another job, on 3 + 3 runs of a cut.

### Receipts

`times-collected.tsv` (`collect.py`), `times.tsv` (the driver's, with lock
waits), `time/<arm>-<n>/` (`time.txt`, `tables.sha`, `flag.sha`,
`lock-after.txt`, the calibrate `summary.json`; `prof.json` for the
profiled runs), `bench/` (three `bench.json` and `dev_bench`'s lines),
`cfg/dev-cal.yaml`, `overlay.sha`, `micro.log`, `drive.log`, `build.log`,
`nash.sh`, `drive.sh`, `prof513.py`, `micro513.py`. The run root on nash
(`~/rang-data/outputs/20261212-df-rest-513`) is removed.

## For the coordinator

- Ready to merge on ordinary checks (no result changes, references
  unchanged); the full local check was not run by this session.
- Of #513's four pieces one is done. The other three have no code: they do
  not run in D's configuration (the dev fixtures', `average_time` on, no
  `calwt` keys, one chunk per solve at 8 GiB). They matter only for
  `average_time: false` with channel chunks, `xf_calwt` and full-size bands
  at a low limit; a cut that reaches them (the w3 cut of #478) would have
  to show their cost first. #513 could be closed with that as a new, smaller
  issue; none filed, nothing posted.
- The profile's larger items are not in #513 and want issues (kind: speed,
  area: calibration): `cal_gain.model_divided` (39.6 s in Gpol),
  `cal_gain.row_weights` (43 s over the parent's steps), `sigma_weights`
  (24 s) and the per-term whole-band `_pre_apply` (52 s); all whole-block
  NumPy passes, where row blocks as here keep the bytes. Asec (165 s,
  solve 102 s) sets the stage's wall time after extendflags.
- `prof513.py` does not reach the child lane (Gsec, Asec, F).
