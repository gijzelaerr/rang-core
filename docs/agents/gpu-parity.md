# Run the GPU parity check on the GPU host

For: the coordinator, or a session it asks, on the host with a GPU (glacier).
Ends in a JSON record in `outputs/gpu-parity/` that says whether the GPU
paths still agree with the CPU within their written tolerances, and a row for
`research/tool-timings.md`. Background: issues #368 and #405,
{gh}`research/x2-wgpu.md` (criteria 4 and 7), `docs/limits.md`.

CI has no GPU adapter, so its GPU tests cannot run there. They report
`GPU parity: not run (...)`, which is not a pass. This job is where parity is
measured.

## 1. A checkout for the job

The build installs the extension with the cargo feature `gpu` into the
checkout's `.venv` and `python/snel/`, so use a worktree kept for this job,
not the main checkout:

```sh
git -C ~/Github/rang worktree add --detach ~/Worktrees/rang/gpu-parity-weekly origin/main
```

Before each run, move it to the current main:

```sh
git -C ~/Worktrees/rang/gpu-parity-weekly fetch origin
git -C ~/Worktrees/rang/gpu-parity-weekly checkout --detach origin/main
```

The first run needs the worktree's venv: run `python tools/check_all.py
--quick` in it once, which creates `.venv` with `uv`. It also needs the public
fixture, `outer_scans.zip`: pass it with `--fixture PATH` or `SNEL_FIXTURE`.
On glacier a verified copy is in the notebook cache,
`~/.cache/rang-notebook/outer_scans.zip` (`snel.notebook.data.download_fixture`
fetches it). Without it the fixture part fails, and so does the run.

## 2. Run it

```sh
cd ~/Worktrees/rang/gpu-parity-weekly
python tools/gpu_parity.py --fixture ~/.cache/rang-notebook/outer_scans.zip
```

The script does three things:

1. It builds the extension and the GPU tests under the heavy lock (4 slots),
   before any booking (`--no-build` skips the extension only).
2. Holding 4 slots, it books the GPU through
   `~/.gpu/gpu_run.py run --owner snelkat` (about 6 s of GPU time). Inside
   that booking it runs, with `SNEL_REQUIRE_GPU=1`:
   - the Rust GPU tests;
   - `tests/test_x2_gpu.py`;
   - the public fixture's f64 image against the CPU, to 1e-10 of the peak.
3. It writes `outputs/gpu-parity/<UTC time>.json` and a line in
   `history.jsonl`.

The last printed line is `gpu_parity: PASS` or `gpu_parity: FAIL`, and the
exit status is 0 only for PASS. A run with no adapter, or with a skipped GPU
test, is a FAIL. `--no-build` reuses the last build.

Copy the printed `tool-timings row:` into `research/tool-timings.md` with the
next commit. A failing test's names and output tail are in the record
(`parts.<part>.failed`, `.tail`).

## 3. Weekly schedule

The owner approved a weekly run on 2026-12-10. The Task Scheduler task
`rang-gpu-parity-weekly` (current user, only while logged on, Sundays 22:00,
stopped after 8 hours, a missed start is not caught up) runs the main
checkout's copy of `tools/gpu_parity_weekly.py` with the main checkout as its
working directory. That script does sections 1 and 2 itself:

1. refreshes the detached worktree `~/Worktrees/rang/gpu-parity-weekly` to
   `origin/main` (makes it on the first run; if it cannot be moved, removes
   it with `git worktree remove` and makes it again), and its `.venv` through
   that checkout's `tools/check_all.py`;
2. runs that checkout's `tools/gpu_parity.py --fixture
   ~/.cache/rang-notebook/outer_scans.zip --out <main>/outputs/gpu-parity`,
   which takes the heavy lock and the GPU booking as above (no second lock
   or booking around it);
3. classifies the record: **pass**; **parity**, a GPU test or the fixture
   comparison ran on an adapter and failed; **infra**, anything that kept
   the tests from running (fixture, worktree, venv, build, booking, no
   adapter);
4. on **parity** only, files it: a comment on the open issue titled `Weekly
   GPU parity failed`, else a new issue with that title on milestone v0.7.0,
   labels `kind: correctness` and `area: infrastructure`, holding the
   failing test names and the tests' output tail. If the open issues cannot
   be listed, nothing is filed. An **infra** failure is only logged.

The log is `outputs/gpu-parity/<date>.log` in the main checkout, beside the
JSON records; exit status 0 pass, 1 parity, 2 infra, 3 outside 21:00-06:00.
`--dry-run` changes nothing; `--record JSON` classifies an existing record
and prints what would be filed; `--any-time` lifts the window for a run by
hand. Read each result at the next coordinator wake; `tools/dev_status.py`
shows the booking while the run holds the GPU.

The task, as created:

```powershell
$a = New-ScheduledTaskAction -Execute <python.exe> `
  -Argument 'C:\Users\gijsm\Github\rang\tools\gpu_parity_weekly.py' `
  -WorkingDirectory 'C:\Users\gijsm\Github\rang'
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At 22:00
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 8) `
  -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName rang-gpu-parity-weekly -Action $a -Trigger $t `
  -Settings $s -Description 'snelkat weekly GPU parity (docs/agents/gpu-parity.md)'
```
