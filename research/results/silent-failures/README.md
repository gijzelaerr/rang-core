<!-- SPDX-License-Identifier: MIT -->
# Silent failures in snelkat

2026-12-24 · engineering audit · glacier (Windows) · `codex/silent-failures` from `c3344d07`

**28 reproductions across 23 findings that matter to a user or gate.** The
highest priority is MultiFile packing. A successful flush replaced four
recorded bytes with zeros. A damaged weight column also changed the weights
used for imaging, and a backup could omit that column. No production code
changed. These are small fault injections, with no estimate of prevalence
on observations.

I searched `core/src`, `src`, `python/snel`, `tools/check_all.py` and
`tools/ci_gate.py` for termination paths, ignored errors, fallback values,
empty comparisons, skipped work and exit status. I followed each candidate
to a return value, saved artifact, receipt or command summary. The audit is
selective. It does not certify every path.

- **(a)** Wrong result, misleading user decision or false gate pass. Only
  these cases have new tests. Each asserts the desired behaviour.
- **(b)** Misleading wording or accounting with the decisive information
  still available and the intended gate policy preserved.
- **(c)** False alarm. The error, skip or fallback is visible to the caller.

Locations below refer to the base commit. Python tests are in
[`tests/test_silent_failures.py`](../../../tests/test_silent_failures.py)
unless named otherwise. A Rust test name below omits the common
`silent_failure_` prefix. Both automatic Högbom tests live in
`core/src/gemclean/joined.rs` to share its fixture.

**Duplicate status is incomplete.** #642 is the supplied match. Other
numbers are related leads from the checkout, including the
[improvement backlog](../../improvement-backlog.md). “?” means no local
lead. None of the issue states was verified live. The sandbox blocked
`gh issue list --state open -L 300 --search` for both the general and
component queries. Approval requests failed and the public GitHub issue
list was inaccessible. No issues were opened.

## (a) Stop reasons lose the actual cause

`StopReason::Threshold` promises an exact residual below threshold
(`core/src/gemclean.rs:1501–1506`). The tests measure the residual at the
injected point after the last major cycle. All four 32 × 32 tests use a
unit point at 1.2 GHz. Högbom uses seed 5, multiscale seed 11.

| Location and cause | Test and observation | Possible duplicate | Fix direction |
|---|---|---|---|
| `core/src/gemclean/mask.rs:512–531` reduces budgets and completion to one boolean. `gemclean/joined.rs:863,1096–1102`, `gemclean.rs:2034,2271–2277` and `gemclean/multiscale.rs:2427,2850–2856` map false to threshold. | `auto_major_budget` stopped at one major cycle with 0.185302 left. `auto_component_budget` and `multiscale_auto_budget` stopped at one component with 0.900000 left. All reported `Threshold`. | #642, including sibling paths | Carry the reason out of the mask state machine, distinguishing the mask limit, major limit and component limit. |
| `core/src/gemclean/multiscale.rs:2494–2507,3005–3006` plans the final cycle at entry and honours that plan after the minor loop hit its budget. | `multiscale_final_cycle_budget` has no automatic mask. One component at gain 0.1 left 0.900000 against 0.5, with `Normal` and `Threshold`. | Related to #642, separate branch | Check the actual minor stop and measured residual before declaring threshold. |

## (a) Errors become absent data or defaults

| Location and cause | Test and observation | Possible duplicate | Fix direction |
|---|---|---|---|
| `core/src/multifile.rs:672–706` consumes the dirty set, defaults a failed read to empty bytes and pads to the logged length. | `missing_staged_file` packed `data`, logged `edit`, removed the staged file and packed again. The second pack succeeded. Reopening extracted `[0, 0, 0, 0]`. | #378 concerns readers | Read and validate dirty contents before overwriting blocks. Propagate the path and error and retain pending work on failure. |
| `core/src/gemclean/input.rs:1360–1365,1788–1795` treats a failed spectrum probe as no spectrum. `python/snel/core_pipeline.py:212–242,2794–2800` treats every failed sample as unwritten. | `truncated_weight_spectrum` truncated the populated tile of the 23-row, five-channel fixture. Read succeeded with `weight_spectrum=false` and first weight 2 → 4. `test_pipeline_rejects_weight_io_error` injected an OSError and selected `WEIGHT`. The chosen column is visible, the read fault is lost. | #382, #585, #592 | Distinguish undefined cells from hard read errors in both readers and propagate the latter. |
| `python/snel/core_writeback.py:117–121,152–157` and `formats/weightversions.py:137,153–157` filter unreadable spectra before writing or verifying a backup. | `test_weight_backup_rejects_weight_io_error` requested two columns on one row, injected a spectrum read error and reopened a successful backup containing only `WEIGHT`. | #536, #585 | Refuse an incomplete backup on a read failure before publishing the version. |
| `python/snel/cal_pol.py:232–258` converts both bulk and per-row FEED read errors to undefined cells, which bypass the linear-feed check. | `test_receptor_angles_require_readable_feed_types` returned 0.1 rad for one antenna even though every read of the declared `POLARIZATION_TYPE` failed. | ? | Accept only known undefined cells and propagate failed reads with their row numbers. |
| `python/snel/core_pipeline.py:4441–4451,4465,5018,5050` substitutes the configured average when the loss-limited factor cannot be read. | `test_model_write_requires_actual_average` passed 8 to the model writer with a truncated report and loss cap 0.01. A valid report with `used=2` returned 2. The writer was a spy. | ? | Require the measured factor for adaptive averaging before prediction or write-back. |
| `python/snel/line_imcontsub.py:200–210,296–316` checks sample count, then ignores the rank returned by the least-squares fallback. | `test_continuum_reports_underdetermined_pixel` fit one flat pixel, 12 channels from 1 GHz at 1 MHz spacing, last six masked, order 1, 1,200 km/s segments, seed 0, no jitter. One basis function had no support. The last line value was 1, with zero skipped and zero unfitted. | #214, #547 | Record the fallback and rank. Mark an underdetermined fit as such and count it in the summary. |
| `core/src/gemclean/replay.rs:126–151` stops at the first missing dirty file. `gemclean/cli.rs:3613` uses the prefix. | `replay_gap` loaded three 16 × 16 channels, removed only channel 1's dirty file, then successfully loaded just channel 0. | ? | Check contiguous dirty/PSF pairs and save an expected channel count for detecting lost tails. |

## (a) Lost writes, skipped work and unchecked state

| Location and cause | Test and observation | Possible duplicate | Fix direction |
|---|---|---|---|
| `core/src/bin/gram_solver_bench.rs:477–480,534–564` discards observer I/O errors, then returns the summary write status. | `trace_write` used a read-only trace. `checkpoint_write` put a directory at the requested iteration-1 checkpoint. Both 4 × 4 fixed-operator solves returned success and wrote the summary. The first trace was empty. | ? | Return the first observer error, including the output path, before reporting success. |
| `python/snel/core_cli.py:1521–1527,1544–1568,1582` checks out-of-list force requests only for a nonempty stage list. Both halves of the averaging path can be empty. | `test_run_cannot_drop_forced_stage` used `run.stages=[]`, `average.chanbin=2`, a missing MS and `--force image`. Exit 0. A separate run with an explicit receipt recorded exit 0 too. | #399 | Validate forced stages even for an empty list and reject a plan with no work. |
| `python/snel/core_cli.py:1920–1928,2023–2031` replaces unreadable stage state with an empty mapping before a restore. | `test_restore_requires_readable_stage_state[flag]` and `[weight]` reached both mocked restore writers with truncated state and printed `restored original`. The ordinary rerun reminder never mentions the failed safety check. | #205, #536 | Refuse mutation when existing run state cannot be validated. |
| `python/snel/report.py:78–82,575,1036–1047` reduces broken run state to an empty object. | `test_report_rejects_truncated_state` gave `snel report --no-ms` a truncated `state.json`. It wrote both reports and exited 0. | #342 | Require parseable state and return a diagnostic before writing the reports. |
| `python/snel/report.py:411–433` drops a table when keyword discovery fails before the per-table error handler. | `test_report_identifies_unreadable_calibration_table` put three bytes in `calibrate/gain.G/table.dat`. Both inventory lists were empty, with no error. | #342 | Report unreadable table paths separately from recognised non-calibration tables. |

## (a) Gates accept missing evidence or return the wrong status

| Location and cause | Test and observation | Possible duplicate | Fix direction |
|---|---|---|---|
| `python/snel/check.py:701–715,739–743,792–802` starts with zero failures even when filtering removes every step. | `test_check_must_run_a_step` selected `--rust --only pytest`. No runner call, `steps=[]`, `pass=true`, exit 0. | ? | Reject an empty selection before computing the overall verdict. |
| `tools/check_all.py:608–621,767–790` swallows producer OSError and returns only the reader status. | `tests/test_check_all.py::test_mirror_input_error_fails_check` sent one complete tar member then raised OSError. A Python tar reader accepted the prefix `['first.py']`. The wrapper returned 0. This tests the stream boundary, without WSL. | ? | Join the producer and propagate its exception even when the consumer accepts EOF. |
| `tools/ci_gate.py:119–120,146–152` trusts aggregate success and only retrieves jobs on red. | `tests/test_ci_gate.py::test_success_requires_windows_job` supplied a successful workflow with a skipped Windows pytest job. The CLI printed `PASS (1/1 green)` and exited 0. Synthetic API replies, no claim about a particular hosted run. | #526 | Require completed successful lint, Rust and both pytest jobs on the selected attempt. |
| `python/snel/core_compare.py:1509–1548,1566–1573` compares two empty file sets when both directories are missing. | `test_backends_requires_suites` passed with zero files, zero failures and exit 0. A reference-only file correctly failed. | ? | Require two readable roots and nonempty comparable contents after exclusions. |
| `python/snel/core_compare.py:953–963,1055–1066,1181–1190` applies three `all` checks to empty mappings. | `test_weights_requires_oracles` passed archive, structure and repeat checks without an oracle directory. | ? | Require the protocol's jobs, archive comparisons and repeat pairs before evaluating them. |
| `python/snel/core_compare.py:1184–1190,1604–1614,1654–1663` returns a literal zero independently of the weights verdict. `core_cli.py:2511–2526` uses that exit value. | `test_weights_failed_structure_exits_nonzero` provided one record with nonzero cross hands. Oracle-only mode returned `passed=False`, one failure, exit 0. | ? | Make the judged CLI exit reflect failed criteria. Preserve any required legacy script behaviour explicitly. |
| `python/snel/core_compare.py:303–307` defaults missing injection checks to an empty mapping. | `test_injections_requires_checks_for_each_case` matched one case without any of the four checks produced at `core_injections.py:158–166`. It passed. | ? | Require each expected case and all four named checks before reducing booleans. |
| `python/snel/core_compare.py:834–843` uses broadcastable inequality for final flags. | `test_flags_requires_matching_shapes_and_stages[short_flags]` supplied one row against two for all four controls. All five criteria passed with zero differences in eight expected cells per control. | ? | Verify shapes before counting unequal flags or stage cells. |
| `python/snel/core_compare.py:826,854–865` starts stage parity at true and only iterates keys present in the oracle. | `test_flags_requires_matching_shapes_and_stages[no_stages]` supplied empty stage archives against populated candidates. All five criteria passed. | ? | Require the protocol's stage keys and a nonempty matching set before comparison. |

## (b) Harmless or bounded reporting gaps

These probes were run locally. Their recipes stay here only.

| Location | Test and result | Possible duplicate | Fix direction |
|---|---|---|---|
| `tools/check_all.py:653–687,739–749` | With CI unset, mock a ready Windows WSL probe returning 77 and `inputs absent: missing.ms`, the main check returning 0 and Linux leg off. `inner` logged `c6w: SKIPPED` then `check_all: PASS` and returned 0. C6w is explicitly conditional on its inputs. See also `test_c6w_report`. | ? | Include the optional skip in the final line and machine-readable summary. |
| `tools/ci_gate.py:76–85,132–144,207–208` | Make `gh_api` raise `GateError("unreachable")` at head lookup. `main(["--repo","o/r","foo"])` said missing and exited 1 instead of 2. It still blocked hand-back. | #526 | Reserve missing for confirmed unknown refs and propagate transport errors. |
| `python/snel/core_pipeline.py:263–291` | Two sampled rows, first weight array `[[-1, 2]]`, second read raises OSError. `_negative_weights` says 1 of 2 sampled, although only one was readable. The negative-weight warning still fires. | #507 | Count successes and name unreadable rows separately. |
| `python/snel/core_spool.py:221–226,369–385,427–438` | Queue one task with a mismatched build and run `worker --max-tasks 1`. Worker reported one task and exited 0. The parent consumed the error file and raised `SpoolError`. The worker counts attempts. | ? | Show failed attempts in the worker summary and keep parent error propagation. |

## (c) False alarms and controls

| Location | Test and result | Possible duplicate | Direction |
|---|---|---|---|
| `src/lib.rs:69–70,507–509,576–587,834–837`, `src/main.rs:6–8` | `sim_output("--budget", "-1")` raised a budget error. The fit records its iteration limit and a failed line search separately. | ? | Keep the explicit termination field. |
| `core/src/solve.rs:755–781` | `unsupported_gains_stay_flagged_and_identity` removed support for antenna 3. Its identity gain carried flag 1. | ? | Preserve the flag. |
| `core/src/gemclean/multiscale.rs:2237–2251` | `a_scale_without_a_positive_psf_peak_is_dropped` kept scales 0 and 4 and reported dropped scale 24 and its nonpositive peak. | #54 | Keep the drop record. |
| `python/snel/core_grid.py:140–150,311–315`, `check.py:109–128` | `test_gpu_request_fails_cleanly_without_feature_or_adapter` raised on this CPU build. `test_check_never_counts_a_gpu_skip_as_parity` recorded “not run” for a skipped adapter. | #368 | Keep the explicit refusal and parity status. |
| `python/snel/learned.py:337–376` | `test_refusal_order_gates_header_envelope` and `test_receipt` exercised the F3 fixture. Forced gates and out-of-envelope proposal fallback are recorded. | ? | Preserve these fields. |
| `tools/ci_gate.py:121–122,188–202,220–225` | `test_states` classified a cancelled workflow as none. A mocked pending head with `--wait --timeout 0` exited 1. | #526 | Keep both non-green. |
| `python/snel/mcp_tools.py:434–446` | `job_status({"pid": None})` returned lost, `job_status({"exit": 127})` returned failed. | ? | Keep both distinct from done. |
| `python/snel/core_pipeline.py:237–249` | One valid 2 × 4 spectrum sample followed by OSError raised `Refused`. The misleading fallback above requires all sampled reads to fail. | #382 | Preserve the mixed-state refusal. |

## Reproduction and checks

Worktree `C:\Users\gijsm\Worktrees\rang\codex-silent`. CPython 3.13.16,
NumPy 2.5.5, Astropy 8.0.3, pytest 9.2.0. Built the worktree's CPU extension
with maturin 1.16.0 in the development profile. Only local synthetic inputs
or test doubles were used. No observations, campaigns or external oracles.
From PowerShell in the worktree, with the worktree venv on PATH, the
following commands deliberately expose the failures.

```powershell
$lock = 'C:\Users\gijsm\Github\rang\tools\heavy_lock.py'
$env:RUSTUP_TOOLCHAIN = '1.100.1'
$env:CARGO_BUILD_JOBS = '4'
$env:RAYON_NUM_THREADS = '4'
python $lock run --slots 4 --mem 8 -- python -m pytest -q --runxfail --tb=short --basetemp=outputs/silent-probe tests/test_silent_failures.py tests/test_check_all.py::test_mirror_input_error_fails_check tests/test_ci_gate.py::test_success_requires_windows_job
python $lock run --slots 4 --mem 8 -- cargo test --offline --manifest-path core/Cargo.toml --no-fail-fast --lib --bin gram_solver_bench silent_failure -- --ignored --nocapture --test-threads=1
```

- Explicit runs failed at all 19 Python assertions and all 9 Rust assertions
  as intended. Local logs are `outputs/silent-python.log` and
  `outputs/silent-rust-pinned.log`. The first MS probe targeted a nonexistent
  tile 0. The corrected test checks the populated tile 1 before truncation.
  The shared pytest temp directory was inaccessible, so the tests used
  isolated worktree directories under `outputs/`.
- Normal selection passed with 46 Python passes and 19 strict expected
  failures (`outputs/silent-suite.log`). This included the complete
  check_all, ci_gate and core_compare test modules, plus the GPU, fail-fast
  and learned controls. Rust passed 7 controls with 9 ignored. The controls
  also exercised valid MS and replay reads, the mask, and header round trips.
- Ruff 0.17.3 lint and format checks passed on `python examples tests` and
  both requested tools. Cargo fmt and all-target Clippy with warnings as
  errors passed for root, core and core/py on the CI pin 1.100.1. The
  initial default 1.99.0 Clippy flagged an existing range loop in
  `core/src/sumthreshold.rs:3265`. That file is unchanged.
- Used targeted checks because `check_all.py --quick` also runs archive and
  fixture pipeline gates and would mirror this Rust diff outside the
  worktree. No full or hosted CI verdict.

## For the coordinator

Prioritise the MultiFile overwrite, unreadable spectra and incomplete
backups. Review the mask cases together with #642 and track the unmasked
multiscale exit separately. Repeat the live issue search before filing
anything. The audit survives the reproduction test because each retained
case exposed a misleading result under explicit execution. No fixes,
commits, pushes or performance claims.
