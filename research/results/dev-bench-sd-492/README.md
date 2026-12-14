# dev_bench `dev-smoke-sd` (#492): first bench, two runs, `differences: []`

Issue #492: `tools/dev_bench.py` ran selfcal's Sd path (the
`delay_and_offset` solve, and the mad_flags pass that
`selfcal.solver_flags: auto` switches on for Sd terms) only through `--set`
overrides (`research/results/madflags-speed/`). `dev-smoke-sd` is that
recipe as a named configuration: `dev-smoke`'s MS, stages and settings, with
`selfcal.terms: [{type: Sd, solint: 120}]` and `selfcal.average_time: false`
(D's `true` is refused with an Sd term).

Engineering change (tool only); cut timings on nash, 2026-12-14. Shared
host, one heavy-lock booking of 8 slots / 24 GB per run beside one 10-slot
job, `--threads 8`, nice 19 / ionice -c3, load about 6 on 36 cores. Build:
origin/main 5cbc5cb4 (release wheel, 401.7 s) in the run root's own venv;
`tools/dev_bench.py` is this branch's (SHA-256 `11fa2180...`, placed in the
clone by hand before the first push; the branch changes no Rust and no
package code). `nash.sh` is the driver; the run root
(`~/rang-data/outputs/20261214-devbench-sd-492`) is removed.

## Runs

`run-1/` and `run-2/`: `bench.json`, the written configuration and
selfcal's `summary.json`. Run 2 ran with `--expect run-1/bench.json`.

| stage | run 1 wall, s | run 2 wall, s | CPU, s | I/O wait, s | peak RSS, GB |
| --- | ---: | ---: | ---: | ---: | ---: |
| flag | 73.3 | 74.7 | 521.1 / 524.7 | 0.0 / 0.5 | 1.92 / 1.91 |
| calibrate | 123.9 (noted) | 104.0 | 537.1 / 537.8 | 17.5 / 0.9 | 4.49 / 4.49 |
| apply | 17.7 | 18.6 | 36.7 / 38.0 | 1.9 / 1.5 | 4.89 / 5.11 |
| image | 61.3 | 60.4 | 391.4 / 389.4 | 0.1 / 0.0 | 1.57 / 1.57 |
| selfcal | 113.0 | 108.3 | 548.1 / 551.4 | 10.0 / 4.0 | 5.36 / 5.36 |
| whole bench (copy and hashing included) | 536.2 | 504.9 | | | |

Run 1's calibrate carries the tool's I/O note (17.5 s of 123.9 s waited at
equal CPU; issue #494): its wall is not a CPU-bound timing.

## Identity

Run 2 against run 1: `differences: []`, every stage rc 0. Hashed per run:
308 files of the stages' run directories (selfcal 77), the MS copy after
each stage (62-68 files) and its flag versions (12-27).

## What the selfcal stage ran (both runs equal)

- `solver_flags`: configured `auto`, ran `quartical`, sigma 10 / 10.
- The Sd term (`delay_and_offset`, CARACal's Fslope): 148,428 rows, 256
  channels, one solution interval, 50 iterations (the limit),
  `converged_fraction` 0.0, solve 44.1 / 44.9 s. dev-smoke's target images
  hold no field source (`research/dev-smoke-source.md`), so the solve does
  not converge: the configuration is for bytes and timings of the path, not
  for a solution.
- The flag pass: 5,538,250 cells added (of 37,997,568; 11,532,007 flagged
  on input), 1.9 / 2.0 s; FLAG on the touched rows 5,758,260 -> 11,296,510
  cells, the figures of #466's `--set` runs.
- Apply 24.8 / 19.0 s; the final image 41.2 / 41.2 s, 22,280 components,
  2 major cycles.

## Not done

- No second host and no main-against-branch pair: the change adds a
  configuration, so there is nothing to compare but a run with itself.
- `dev-smoke-sky` with an Sd term (27 iterations in
  `research/sd-parallel.md`, a solve that converges) is not a named
  configuration; `--set` on `dev-smoke-sky` still gives it.
