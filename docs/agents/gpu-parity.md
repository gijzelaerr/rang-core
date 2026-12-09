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
checkout's `.venv` and `python/rang/`, so use a worktree kept for this job,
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
fixture, `outer_scans.zip`: pass it with `--fixture PATH` or `RANG_FIXTURE`,
or put it in the notebook cache (`rang.notebook.data.download_fixture`). On
glacier a copy is at `D:/rang/outputs/cta-20261113-inputs/outer_scans.zip`.
Without it the fixture part fails, and so does the run.

## 2. Run it

```sh
cd ~/Worktrees/rang/gpu-parity-weekly
python tools/gpu_parity.py --fixture D:/rang/outputs/cta-20261113-inputs/outer_scans.zip
```

The script does three things:

1. It builds the extension and the GPU tests under the heavy lock (4 slots),
   before any booking (`--no-build` skips the extension only).
2. Holding 4 slots, it books the GPU through
   `~/.gpu/gpu_run.py run --owner rang` (about 6 s of GPU time). Inside
   that booking it runs, with `RANG_REQUIRE_GPU=1`:
   - the Rust GPU tests;
   - `tests/test_x2_gpu.py`;
   - the public fixture's f64 image against the CPU, to 1e-10 of the peak.
3. It writes `outputs/gpu-parity/<UTC time>.json` and a line in
   `history.jsonl`.

The last printed line is `gpu_parity: PASS` or `gpu_parity: FAIL`, and the
exit status is 0 only for PASS. A run with no adapter, or with a skipped GPU
test, is a FAIL. `--no-build` reuses the last build.

Copy the printed `tool-timings row:` into `research/tool-timings.md` with the
next commit. A FAIL is filed as an issue (`kind:correctness`, `area:imaging`)
with the JSON record linked.

## 3. Weekly schedule (the owner's decision)

Nothing in the repository creates a schedule. Ask the owner before you
create one. The owner uses glacier in the daytime, so a weekly run starts
after 21:00. On Windows, a Task Scheduler entry could be:

```text
schtasks /Create /TN rang-gpu-parity /SC WEEKLY /D SUN /ST 21:30 ^
  /TR "cmd /c cd /d %USERPROFILE%\Worktrees\rang\gpu-parity-weekly && git fetch origin && git checkout --detach origin/main && python tools\gpu_parity.py --fixture D:\rang\outputs\cta-20261113-inputs\outer_scans.zip >> outputs\gpu-parity\scheduled.log 2>&1"
```

Read each result at the next coordinator wake. `tools/dev_status.py` shows
the booking while the run holds the GPU.
