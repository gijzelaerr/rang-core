# dev_bench `dev-smoke-sky-sd` (#520): first bench, two runs, `differences: []`

Issue #520: `dev-smoke-sd` (#492, `research/results/dev-bench-sd-492/`) runs
selfcal's Sd path on dev-smoke, whose target images hold no field source, so
its `delay_and_offset` solve stops at 50 iterations with
`converged_fraction` 0.0 and a change to the solver's convergence does not
show. `dev-smoke-sky-sd` is `dev-smoke-sky` (the static mask on every
baseline, F in the target's chain: 12 sources over 240 sigma) with
`dev-smoke-sd`'s selfcal settings: `selfcal.terms: [{type: Sd, solint: 120}]`,
`selfcal.average_time: false`, `selfcal.solver_flags` at its default. It is
the `--set` recipe of `research/sd-parallel.md` section 3.1 as a named
configuration.

Engineering change (tool only); cut timings on nash, 2026-12-14. Shared
host, one heavy-lock booking of 8 slots / 24 GB per run beside one 10-slot
job, `--threads 8`, nice 19 / ionice -c3, load 3-6 on 36 cores. Build:
origin/main 39d009bf (release wheel, 395.7 s) in the run root's own venv;
`tools/dev_bench.py` is this branch's (SHA-256 `55a8a136...`, copied into
the clone by hand before the first push; the branch changes no Rust and no
package code). `nash.sh` is the driver; the run root
(`~/rang-data/outputs/20261214-devbench-sdsky-520`) is removed.

## Settings

The first settings tried gave a converged solve, so nothing was tuned:
`solint` 120 (one solution interval over the target's 600 s) and the
defaults (`stop_criterion` 1e-7, `stop_fraction` 0.99, 50 iterations at
most). No other `solint` or setting was run.

## Runs

`run-1/` and `run-2/`: `bench.json`, the written configuration and selfcal's
`summary.json` (the written strategy, CARACal's without the mask's `uvrange`
line, is not archived: `docs/agents/dev-fixtures.md` section 1); `bench.log` is the driver's output without the
compiler's lines. Run 2 ran with `--expect run-1/bench.json`.

| stage | run 1 wall, s | run 2 wall, s | CPU, s | I/O wait, s | peak RSS, GB |
| --- | ---: | ---: | ---: | ---: | ---: |
| flag | 74.5 | 81.0 | 524.3 / 565.1 | 0.8 / 1.0 | 1.92 / 1.92 |
| calibrate | 115.8 | 105.8 | 544.1 / 544.4 | 10.1 / 1.1 | 4.49 / 4.49 |
| apply | 16.9 | 18.6 | 38.2 / 39.1 | 0.3 / 1.6 | 5.12 / 5.12 |
| image | 84.1 | 84.5 | 515.4 / 517.3 | 0.0 / 0.0 | 1.85 / 1.85 |
| selfcal | 141.7 | 136.0 | 701.2 / 699.6 | 10.8 / 7.2 | 5.18 / 5.23 |
| whole bench (copy and hashing included) | 571.6 | 565.0 | | | |

No stage got the tool's I/O note (a wait over 2 s and 10 % of the wall);
run 1's calibrate waited 10.1 s of 115.8 s at equal CPU, just under it
(issue #494).

## Identity

Run 2 against run 1: `differences: []`, every stage rc 0. Hashed per run:
308 files of the stages' run directories (selfcal 77), the MS copy after
each stage (62-68 files) and its flag versions (12-27).

## What the selfcal stage ran (both runs equal)

- The Sd term (`delay_and_offset`, CARACal's Fslope): 148,428 rows, 256
  channels, one solution interval, **27 iterations, `converged_fraction`
  0.99396** (the stop is 0.99), `flagged_fraction` 0.1992, no gain clipped,
  solve 31.4 / 31.2 s. The 27 iterations are those of
  `research/sd-parallel.md` (2026-12-07, before the flag pass existed).
  `dev-smoke-sd` on the same MS: 50 iterations, 0.0, 44-45 s.
- `solver_flags`: configured `auto`, ran `quartical`, sigma 10 / 10. The
  flag pass added 242,723 cells (of 37,997,568; 8,395,905 flagged on
  input), 2.3 / 2.1 s; FLAG on the touched rows 4,394,731 -> 4,637,454
  cells. `dev-smoke-sd`'s pass added 5,538,250.
- The round's model is the image stage's (reused): 56,161 components, 4
  major cycles. Apply 25.9 / 20.9 s; the final image 81.1 / 80.7 s, 57,050
  components, 4 major cycles.

## Not done

- No second host and no main-against-branch pair: the change adds a
  configuration, so there is nothing to compare but a run with itself.
- No reading of what the Sd solution does to the image: the configuration
  is a regression cut for the Sd path where it converges, not a quality
  measurement. Deconvolved images of `dev-smoke-sky` carry no tolerance at
  the clean's own stop (`research/dev-smoke-source.md` section 10), and that
  holds here.
- The fraction's sensitivity to a solver change is not measured: one
  interval of 63 antennas and 256 channels gives it; which cells miss the
  stop was not looked at.
