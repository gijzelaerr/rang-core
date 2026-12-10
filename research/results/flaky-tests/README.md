# Two flaky tests (#449, #452), 2026-12-10

Engineering change (AGENTS.md, Claims): test fixes, no product code changed.
Branch `flaky-tests`, base origin/main d7163871.

## #452 `gemclean_memlimit::estimate_bounds_the_peak_and_changes_no_image`

The test runs GeMClean with `-memory-limit 1000` and asserts that the
estimate (`memory_estimate.bytes`, the largest phase x 1.03) is at least the
run's peak resident memory (`peak_memory_bytes`). Its image was 256².

**Cause: both sides.** The bound is short at 256², and a measured quantity
decided whether that showed.

- The estimate's first phase, "read and weights", is the resident peak
  measured at the check (`resident_peak`, VmHWM). The other phases are
  modelled. In every run below, `estimate / 1.03` was either the read's
  peak to the byte or a modelled phase.
- In a **debug** build at 256² the 2n PSF pass peaked at 62.5-63.7 MB
  against its modelled 59.4-59.7 MB: 5-7 % over, beyond the 3 % margin. That
  is a few MB, inferred (not measured) to be allocator and thread overhead, that the per-pixel parts
  (fitted at 2048²-4096², `research/gemclean-memlimit.md` section 6) do not
  scale down to.
- The read's peak varied from 60.6 to 66.5 MB between identical runs. When it
  was above the PSF pass, the test passed; when below, it failed. On
  9d2cbef3 (main when the receipt was taken), debug, nash: **7 of 12 failed**
  one at a time and **12 of 24 failed** six at once (`oldseq`, `oldpar`). The
  receipt's 2 of 3 on main is the same failure.
- In a **release** build (CI's and `check_all`'s profile) the PSF pass is
  smaller (modelled 49.4-50.9 MB). The read's peak was always above it,
  so the test always passed. It was **vacuous**, though: the estimate was the
  read's peak x 1.03, so it compared a measurement with itself (`lold256`,
  `lmain256`: 0 of 60 runs set by a modelled phase). Since #440 (parallel
  MS read, merged e6ae9305) the read's peak is 66-72 MB in debug too, so main
  passed 44 of 44 in debug (`seq`, `par`) for the same reason.

**Fix (test side).** The bound test now images 1024² (`BOUND_SIDE`). There the
PSF pass sets both the estimate and the peak. It also asserts that a modelled
phase sets the estimate (`estimate > 1.03 x resident_peak`), so the check
cannot go vacuous again. `MARGIN`, the model and every other test are
unchanged; the other memlimit tests keep 256². Cost: about 8 s per run in
release (2.7 s before) and 183 s in debug (48 s).

| arm | build | source | side | runs | passed | estimate set by a model | estimate - peak (MB) | peak (MB) |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| oldseq | debug | 9d2cbef3 | 256 | 12 | 5 | 0 | -0.68 to 1.98 | 62.8-66.0 |
| oldpar (6 at once) | debug | 9d2cbef3 | 256 | 24 | 12 | 0 | -1.02 to 2.00 | 62.5-66.5 |
| seq | debug | main | 256 | 20 | 20 | 0 | 2.00-2.16 | 66.8-72.0 |
| par (6 at once) | debug | main | 256 | 24 | 24 | 0 | 1.99-2.16 | 66.4-72.0 |
| lold256 (6 at once) | release | 9d2cbef3 | 256 | 30 | 30 | 0 | 1.60-1.77 | 53.2-59.0 |
| lmain256 (6 at once) | release | main | 256 | 30 | 30 | 0 | 1.77-1.94 | 58.9-64.6 |
| r512 | release | main | 512 | 3 | 3 | 3 | 3.68-4.30 | 125.1-125.7 |
| r768 | release | main | 768 | 3 | 3 | 3 | 17.1-19.9 | 215.8-216.2 |
| lmain1024 (6 at once) | release | main | 1024 | 30 | 30 | 30 | 29.05-32.00 | 367.5-368.8 |
| lold1024 (6 at once) | release | 9d2cbef3 | 1024 | 30 | 30 | 30 | 28.80-31.94 | 368.0-369.2 |
| finalj (6 at once) | release | main + committed test | 1024 | 30 | 30 | asserted | 28.93-32.01 | 368.1-369.0 |
| finalold (6 at once) | release | 9d2cbef3 + committed test | 1024 | 30 | 30 | asserted | 29.06-31.50 | 367.7-369.0 |
| dmain1024 (6 at once) | debug | main | 1024 | 30 | 30 | 30 | 26.34-30.05 | 380.5-382.3 |
| glacier sweep | release | main | 256 / 512 / 1024 | 3 each | all | 0 / 3 / 3 | 1.79 / 5.1-5.4 / 28.8-29.0 | 59.6 / 123.5-123.8 / 365.6-365.7 |
| glacier final (3 at once) | release | main + committed test | 1024 | 30 | 30 | asserted | 29.20-29.71 | 366.5-367.0 |

512² would not do: its headroom (3.7-5.4 MB) is the size of the shortfall.
At 1024² the worst headroom (26.3 MB, debug) is about 15 times the largest
spread of the peak in any arm (1.8 MB).

nash: shared host, nice 19, ionice -c3, under `heavy_lock.py` (3 slots one at
a time, 14 slots six at once), Rust 1.93.1, `RUST_TEST_THREADS=12`;
debug arms with `RAYON_NUM_THREADS=1` as the receipt's `loop.sh`. glacier:
Windows, Rust 1.93, shared 3-6 slots, with two other checks running. The arms
other than `final*` and `glacier final` ran a copy of the test that read the
side from `MEMLIMIT_SIDE` and printed the report (`loop.sh`, `loop-rel.sh`,
`summary.py`; per-arm figures in `nash-summary.txt`). `s1024seq` (debug, 2
runs) was stopped by hand after its first run, which passed (26.94 MB).

For the coordinator: the estimate is 5-7 % short at 256² in debug builds
(about 4 MB of overhead the model does not scale down to). That does not
matter at the sizes the model was fitted on, and the refusal figures are
unchanged. A fixed term in `with_margin` would cover it but would move F1 at
16 threads over the 8 GiB refusal (`research/gemclean-memlimit.md` 8.5), so
it is left as an issue to file.

## #449 `test_mcp_server` FileNotFoundError on Windows CI

The file that vanished was the MCP job's `<run>/mcp/jobs/<job>.json.tmp`.
The runner writes it and renames it onto the job file while `rang-core run`
starts. The receipt's walk of the run directory (`Receipt.__init__` ->
`_path_record`) listed the `.tmp` file and then stat'ed it after the rename.
This is the race of #438. CI run 48364045462 ran on branch `reader-nozero` at
d74d6500, which was cut before the #438 fix (4e995067, merged 786b4382). Its
traceback is the old walk, `stat = p.stat()` at `core_cli.py:636`.

On main the walk stats each file once and skips one that vanished. It also
retries a PermissionError during a replace for up to 2 s, and
`mcp_tools._fingerprint` does the same. The other readers were checked as well:
`_read_json` retries while the `.tmp` file exists, and `run_status` reads only
after the job ends. No new window was found, so no code changed.

| loop | code | runs | passed |
| --- | --- | ---: | ---: |
| `test_confirmed_run_backs_up_then_runs`, 4 at once (`mcp_loop.py`) | pre-#438 walk (d74d6500's `_path_record` in main's `core_cli.py`) | 460 | 460 |
| same | main | 460 | 460 |
| #438 stress test `test_receipt_walk_survives_a_job_file_being_replaced` (`stress30.sh`) | pre-#438 walk | 30 | 0 (PermissionError in the failure inspected on the job file) |
| same | main | 30 | 30 |

The real test did not reproduce the race on glacier, even before the fix
(460 runs, host shared with two full checks). Only the targeted stress test
separates before from after. glacier, Windows, Python 3.14, shared 2-4 slots.
