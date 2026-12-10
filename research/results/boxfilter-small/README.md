# Fixed-width box filter for 1-16 columns (#448): identity, cut timings

Engineering change (AGENTS.md, Claims): byte-identity on dev-smoke and
timings on that cut. No result changes. Branch `boxfilter-small`, commit
d3900207 on main 9d2cbef3; one file, `core/src/sumthreshold.rs`. Host nash,
shared 8 slots per job (`heavy_lock`), nice 19 / ionice -c3, other jobs on
the host (load 9.5-16.2 at the start of each timed run, `load.txt`).
These are **cut timings** on dev-smoke, not full-size ones.

## Headline

| stage | measure | main (3 runs) | branch (3 runs) | change |
| --- | --- | ---: | ---: | ---: |
| flag | user CPU | 629.7 s (623.8-635.7) | 595.1 s (587.4-603.0) | -5.5 % |
| flag | wall | 104.7 s (102.8-108.3) | 99.2 s (98.7-99.5) | -5.3 % |
| calibrate | user CPU | 617.2 s (616.9-617.5) | 592.4 s (591.1-593.2) | -4.0 % |
| calibrate | wall | 172.5 s (167.8-179.0) | 169.6 s (164.4-175.1) | not resolved |

Peak RSS is unchanged: flag 1.98 GB, calibrate 4.66 GB in every run. Flag
output, calibration tables, applied data, every FITS and gain store are
byte-identical to main.

## Design

`box_filter_axis0_with` now dispatches on the column count: 1-16 columns go
to `box_filter_axis0_fixed::<W>`, wider blocks to the previous lane path
(`box_filter_axis0_lanes`, unchanged). The fixed path keeps the running sums
in a `[f64; W]` array and the rows as `[f32; W]` chunks, so every lane loop
has a constant trip count, no 8-lane block plus scalar remainder and no
per-row `split_at_mut`. The per-lane operations and their order are those of
the lane path, so the bits are the same. Test
(`core/src/sumthreshold.rs`): the fixed dispatch against the lane path for
widths 1-64 and 65, 255-257, several radii and pass counts, on noise and on
weight and zeroed-data arrays, compared bit for bit.

## Call shapes

An instrumented build (main plus a counter, `RANG_BOXHIST`, not shipped)
recorded every `box_filter_axis0_with` call of dev-smoke flag and calibrate
(`hist-counts/`; `hist-4111708.tsv` is the flag stage, `hist-4113675.tsv`
calibrate, from the file times and `hist/bench.json`):

| stage | widths seen | calls with <= 16 columns | cells with <= 16 columns |
| --- | --- | ---: | ---: |
| flag | 1, 12, 15, 16, 31, 64, 256 | 2,524,156 of 4,485,811 (56 %) | 4.52e9 of 22.25e9 (20 %) |
| calibrate | 1, 15, 256 | 1,104,418 of 1,656,610 (67 %) | 2.26e9 of 4.38e9 (52 %) |

## Identity

`tools/dev_bench.py dev-smoke --threads 8`, every stage, main then branch
with `--expect` main (`ident-main/`, `ident-branch/`, `ident-*.out`):

- flag: the MS (62 files, FLAG included) and `summary.json` equal.
- calibrate: all 211 files equal. apply: equal, MS equal.
- image and selfcal: one difference each, `summary.json`. The field-by-field
  diff shows only run metadata: venv and run-directory paths in argv,
  `reused_from`, `store` and model name, wall and predict seconds,
  `flag_version` and `apply_finished` (timestamps), `gemclean_sha256` (the
  `rang._core` extension, which this branch changes) and the hash of
  `image-report.json`. The `image-report.json` pair differs only in argv,
  the MS path, seconds and memory figures. Every FITS and store is equal.
- The six timed flag runs give the same MS hashes as the identity runs, and
  the six timed calibrate runs the same calibration tables
  (`cal-main-r1/tables.sha`, 270 files, equal in all six).

dev-cal was not run for this change.

## Timings

Interleaved main, branch, branch, main, main, branch (`drive.sh`, one job at
a time under the lock):

- flag: `dev_bench.py --stages flag` on a fresh copy of dev-smoke
  (`flag-*/flag.time`, `/usr/bin/time -v`).
- calibrate: `rang-core calibrate` with `RAYON_NUM_THREADS=8` on a copy of
  one flagged MS made by main (`prep/`), so both arms calibrate the same
  input (`cal-*/time.txt`).

`times.tsv` columns: stage, arm, run, wall s, user s, sys s (and rc for
calibrate). The user-CPU ranges of the two arms do not overlap in either
stage. Calibrate wall does: the host's load varied between runs, and the two
single identity runs went the other way (calibrate 163.1 s main, 173.4 s
branch; `ident-*.out`). The identity runs' apply (63.2 -> 48.8 s) does not
touch the box filter and is load, not this change.

The issue estimated up to about 2 % of dev-smoke calibrate CPU from the
profile; the measured user-CPU saving is 24.8 s (4.0 %), and the flag stage
gains 34.5 s (5.5 %).

## Checks on nash

`cargo clippy --all-targets -D warnings` and `cargo test --release` in
`core/` passed on nash (`build-times.tsv`, `run-checks.out`). The nash
`cargo fmt --check` did not run (rustfmt not installed for 1.93.1,
`logs/fmt.log`); formatting is checked by `tools/check_all.py --quick`
before the push. Wheel builds 377 / 381 / 385 s (main, branch,
instrumented), `wheel-hashes.txt`.

## Files

`drive.sh` (the sequence), `bench.sh` (one job), `bx.sh` (sources, wheel
builds, checks); the wheels were built from a tarball of main with the
branch's `sumthreshold.rs` copied in (sha256 76a9218e... equal to
d3900207's). `times.tsv`, `build-times.tsv`, `load.txt`, `drive.out`,
`wheel-hashes.txt`, `ident-*/` (bench.json and stage `.time`), `flag-*/`
(bench.json, flag.time), `cal-*/time.txt`, `cal-main-r1/tables.sha`,
`hist-counts/`, `hist/bench.json`. Build scratch on nash
(`~/Build/tmp/20261210-boxfilter-small`) and the run root
(`~/rang-data/outputs/20261210-boxfilter-small`) are kept for the
coordinator to discard after the merge.
