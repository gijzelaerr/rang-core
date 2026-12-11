# Issue #455: calibrate's concurrent secondary block on Windows, and the spawn guard

This is a correctness and speed change on ordinary checks (AGENTS.md, Claims),
a follow-up to #82 (`research/results/cal-concurrent/README.md`). Host:
glacier (Windows 11, 16 threads), shared, under the heavy lock. Branch
`cal-concurrent-win`, code commit `c3bef3e6`.

## 1. What happened on Windows before

- **Windows was serial by a rule.** `concurrent_plan` returned None when
  `os.name == "nt"`. The stated reason was a writer's rename of `table.dat`
  meeting a reader's open handle, which had not been measured.
- **With that rule removed, the tests passed.** `tests/test_cal_concurrent.py`
  (the serial and concurrent chains byte-for-byte, the child's error,
  `skip_filled_b`) gave 14 passed on glacier.
- **The child re-ran the caller's script (the real fault, on every
  platform).** multiprocessing's `spawn` runs the parent's `__main__` again
  in the child, as `__mp_main__`:
  - from its file (`init_main_from_path`);
  - or, under `python -m`, from its module (`init_main_from_name`).

  A script that calls `cal_chain.run` without an `if __name__ == "__main__":`
  guard therefore repeated its own work in the child. That work includes the
  chain itself, which runs the primary terms and extendflags and writes to
  the same MS and table directory beside the parent.

  The probe script (`unguarded.py`, run on the experimental edit) first removed its output
  directory, then called `run`. In the child that `rmtree` hit the parent's
  open field-cache files: `PermissionError [WinError 32]`. The child exited
  with code 1, and the parent failed with "the secondary block's process
  ended (exit code 1) without a result" after its own polarisation solves.

  On Linux nothing would have stopped the `rmtree`: it would have deleted
  the parent's MS. `spawn` is used on Linux too, so Linux had the same
  fault.

  A guarded script, pytest and the `rang-core` console script (whose
  launcher is guarded) were not affected.
- **Pickling of the child's arguments.** The child receives `(ms, terms,
  given tables, args)`: plain data and `core_chunks.Budget`, all importable
  from rang. No `__main__` object reaches it unless a caller passes one.
- **Rename against open handles, probed deterministically** (`handles.py`,
  same process, which on Windows behaves as two processes do, because
  sharing is per handle). A FLAG write renames `table.dat_tmp` and
  `table.f<seq>_tmp` over the old files:
  - **Rust reader held open:** a `core_ms.open_table` reader (the parent's
    path, under `known_rows`) with DATA and FLAG read, kept open across the
    write. The write succeeds, and DATA read again afterwards is equal.
    Rust's `File::open` shares delete on Windows, and the MS reader does not
    memory-map.
  - **Python handles held open:** `open(..., "rb")` handles on `table.dat`
    and every `table.f*`. The write fails with `Access is denied (os error 5)`.
  - **Who holds Python handles during the solves:** nothing in the parent
    holds a Python handle on an MS file while it solves the polarisation
    terms.
    - Its MS reads go through the extension.
    - `_check_writable` uses `os.access`.
    - `core_tasks._stamp` and `core_pipeline` use `stat` and `is_file`.
    - The memory-mapped files are the field cache's own `.rang-fields-*`
      files.

  So the rename concern does not apply to the concurrent path. A scanner
  that opens a file without sharing delete would hit the serial path's
  renames as well.
- **Job Objects.** Only `tools/heavy_lock.py` uses them, to track the
  process tree, with no memory limit, so parent and child are not killed
  together.

## 2. What changed (`python/rang/cal_chain.py`)

- The `os.name == "nt"` refusal is gone. Windows takes the concurrent path
  under the same conditions as Linux.
- `_bare_main()`: while `Process.start()` runs, `sys.modules["__main__"]` is
  an empty module (no `__file__`, `__spec__` None), so `spawn` neither runs
  the caller's script nor imports its `-m` module in the child.
  - The original module is restored in `finally`.
  - `spawn` writes its preparation data and the pickled process object
    before `start()` returns, on both Windows (`popen_spawn_win32`) and
    POSIX (`popen_spawn_posix`).
  - The child needs nothing from `__main__`.
- `_unshippable(payload)` runs before the spawn: it pickles the child's
  arguments under the empty `__main__`.
  - It catches objects of the caller's script, lambdas, local classes and
    open handles.
  - If pickling fails, the block runs in the parent, in term order, with
    the log line `Gsec, Asec, F: run here, not in a child process (its
    arguments cannot be sent to one: <error>)`.

## 3. Tests (`tests/test_cal_concurrent.py`; all run on Windows and Linux CI)

- The `posix` skip marks are removed. The plan, the serial and concurrent
  chains byte-for-byte, the child's error and `skip_filled_b` now run on
  CI's Windows leg too.
- `test_unshippable_refuses_what_the_child_cannot_import`: accepts a plain
  payload and a module-level class. It refuses a local class, a lambda and
  a class of a stand-in `__main__`, and the original `__main__` is
  restored afterwards.
- `test_unshippable_arguments_run_the_block_here`: the fallback runs the
  block here, with the log line, the same steps order, tables and MS
  columns as serial.
- `test_an_unguarded_script_runs_once[script|module]`: an unguarded script
  run as `python file.py` and as `python -m`.
  - Its module body writes a PID mark.
  - The child path must run and the script must finish, with exactly one
    mark.
  - With `_bare_main` replaced by a null context, both cases fail
    (checked on glacier).
- Quick check: `tools/check_all.py --quick` PASS on glacier in 1,609 s
  (first build of the worktree):
  - pytest: 2,502 passed;
  - gain-hash gate: PASS;
  - output-hash gate: PASS (win32-amd64);
  - Linux leg: 136 passed.

  Log: `outputs/check/20261210T184434Z-quick.log` in the worktree. The A1
  output-hash case has no polarisation section, so it does not exercise the
  concurrent path; dev-smoke below does.

## 4. Identity and cut timing on dev-smoke (glacier)

- **Inputs.**
  - dev-smoke (3.6 GB) and run D's `cfg/` (with the lsm catalogue) were
    copied from nash to
    `~/Build/tmp/20261210-cal-concurrent-win/{fixtures,dcfg}`.
  - The manifest's `ms` and the config's `lsm` paths were pointed at the
    copies; nothing else changed.
- **Build.** One build (the worktree's venv, extension `v0.6.0-309-gc3bef3e6`).
- **Command.** `tools/dev_bench.py dev-smoke --stages flag calibrate
  --threads 8` (`bench.sh`).
- **Arms.** `RANG_CAL_CONCURRENT=0` (serial) and `1` (concurrent), 3
  interleaved runs.
- **Lock.** Each run held its own shared hold (10 slots, 16 GB), beside
  other sessions' checks, starting at 21:43 local time.
- **Identity.** Each concurrent run used `--expect` against the serial run
  just before it: `differences: []` in all 3. The comparison covers 211
  run-directory files (the calibration tables and the JSON reports without
  their volatile fields), 66 MS files and 17 flag-version files.
  - Only the concurrent runs logged "Gsec, Asec, F: in a child process
    beside the polarisation solves".
  - Receipts: `bench/*.json` and `bench/conc-r1-calibrate.log`.
- **Timing** (calibrate stage wall, s; a shared-host cut timing):

| Arm | r1 | r2 | r3 | Median |
| --- | ---: | ---: | ---: | ---: |
| serial | 61.2 | 58.5 | 55.3 | 58.5 |
| concurrent | 49.3 | 50.8 | 49.3 | 49.3 |

- Calibrate takes 58.5 -> 49.3 s (-16 %), and every concurrent run is
  below every serial run. The flag stage is 33.9-35.7 s in both arms.
- On nash, #82 measured dev-smoke at 160.7 -> 139.5 s (single runs) and
  dev-cal at 947 -> 718 s.
- Peak RSS is not recorded on Windows (`dev_bench` reads it from
  `/usr/bin/time` on Linux only). #82's memory note (parent plus child
  about 2 GB above serial on dev-cal) applies.

## 5. Left open

- dev-cal (43 GB) was not run on glacier; its identity and timing are #82's
  on nash.
- #456 (split the threads and memory between parent and child) is
  unchanged. Book 10 slots for an 8-thread calibrate on Windows too.
