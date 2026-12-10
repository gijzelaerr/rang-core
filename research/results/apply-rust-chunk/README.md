# Apply step 2 (#450): the GIL is not the limit; the Rust chunk kernel is not built

Engineering question (AGENTS.md, Claims): before moving `applycal._compute_chunk`'s
NumPy work (row and field selection, the DATA copy, P's per-row angle lookup,
the flag and weight updates) into the Rust apply kernel, measure whether the
GIL limits step 1's overlapped loop (`research/results/apply-overlap/README.md`,
item 3, which named GIL contention as the candidate). **It does not**, so step 2
was not built. The branch carries this measurement only; no product code
changed, so there are no dev_bench arms (main against itself would compare
nothing). Measured, not derived, except where marked.

Host nash, shared, 8 slots (`heavy_lock.py run --slots 8 --mem 24`), nice 19 /
ionice -c3, `RAYON_NUM_THREADS=8`. Code: main dfdeffbd (step 1 merged), built
in its own nash worktree venv (`venv.sh`, 434 s). Fixture dev-smoke (298,809
rows, 256 channels): `prep.sh` ran `tools/dev_bench.py dev-smoke --stages flag
calibrate --keep` (flag 93.0 s, calibrate 150.5 s; `prep-bench.json`), and each
probe applied a fresh copy of that MS and run directory (`probe.sh`; the run
directory's `state.json` names the copy). These are **cut timings**.

## Method

`probe.py` wraps, without changing rang's code, `applycal._read_chunk`,
`_compute_chunk`, `_keep_old`, `_field_angles` and `cal_apply.apply` (the Rust
kernel with its packing), and times the MS thread's write between two
partials. Each record holds wall and the calling thread's CPU
(`time.thread_time`). `PROBE_SERIAL=1` runs the same loop with
`overlap=False`. `phases.py` sums them (`phases.log`). If the threads fought
for the GIL, the overlapped arms would show (a) a longer compute or write wall
than the serial arms at the same CPU, and (b) a wall minus CPU gap in the
worker's Python that the serial arm lacks. Two py-spy runs corroborate:
`spy-ov` (`--gil --threads`, 200 Hz: only GIL-holding samples) and
`spy-native` (`--idle --threads --native`, 100 Hz, started by hand as
`SPYARGS="--threads --idle --native --rate 100" SPYOUT=all.txt ./probe.sh
spy-native 0 spy` under the same lock), summarised by `spy.py` (`spy.log`).
Order: ov1, ser1, ov2, ser2, spy-ov, then spy-native.

## Results (dev-smoke apply, 3 row chunks)

| arm | stage wall (probe) | loop wall | compute wall / CPU | compute outside the kernel: wall - CPU | write wall / CPU | read wall | MS thread waits on compute (`next` - read) |
| --- | ---: | ---: | --- | ---: | --- | ---: | ---: |
| ov1 | 36.8 s, 167 % | 17.8 s | 11.55 / 8.86 s | 0.39 s | 11.07 / 8.80 s | 3.09 s | 3.62 s |
| ov2 | 34.5 s, 176 % | 16.1 s | 11.25 / 8.57 s | 0.40 s | 9.62 / 8.91 s | 2.96 s | 3.54 s |
| ser1 | 43.7 s, 140 % | 24.0 s | 11.35 / 8.66 s | 0.39 s | 9.51 / 8.79 s | 2.98 s | - |
| ser2 | 45.9 s, 138 % | 27.1 s | 12.07 / 9.25 s | 0.41 s | 10.68 / 8.91 s | 4.15 s | - |

Peak RSS 4.98 / 4.99 GB overlapped, 4.97 / 4.97 GB serial (`runs/*/apply.time`).
The kernel (7 calls, the calwt corrupt calls included) is 3.2-3.4 s wall in
every arm.

1. **No GIL contention.** The worker's compute takes the same wall overlapped
   as serial (11.3-11.6 against 11.4-12.1 s) at the same CPU. Its unexplained
   wait (0.39-0.41 s) is the same in both modes, so it is not the other
   thread's GIL. The writes take the same wall and CPU in both modes. py-spy
   `--gil`: of the 40.2 s spy-ov run the GIL was held about 3.5 s (main 2.5 s,
   worker 0.65 s, plus 0.35 s on an unnamed thread). Treat that as a rough
   figure: py-spy fell 1.52 s behind in sampling. The NumPy work and the
   kernels run with the GIL released.
2. **The loop is at its pipeline bound.** dev-smoke has 3 row chunks. With
   per chunk read r ≈ 1.0, compute c ≈ 3.8 and write w ≈ 3.4 s, the loop
   `overlapped` runs is r0 + max(c0, r1) + max(c1, w0 + r2) + max(c2, w1) + w2
   ≈ 16.4 s (derived). Measured: 16.1 and 17.8 s. The MS thread is the longer
   side (r + w ≈ 4.4 s per chunk against c ≈ 3.8 s). Compute shows only where
   the pipeline fills and drains.
3. **The ceiling of step 2 (derived).** The MS thread waited 3.5-3.6 s for
   compute. A compute of zero cost would save at most that. With the kernel's
   ~1.1 s per chunk left, a one-call Rust chunk would save about 2.5-3 s of the
   34.5-36.8 s stage (7-9 %), with a new Rust path to keep byte-equal to CASA's
   weights, P's flags and the uncovered-row rules. Not built.
4. **Where the stage's time goes.** From the spy-native run, which py-spy
   slowed to 49.5 s, the main thread spent 47.7 s:

   | part | s |
   | --- | ---: |
   | flag backup (`stage_version` → `core_writeback.backup_flags` → `flagversions.save`) | 8.4 |
   | `WriteBack.begin` (the new output column: `_create`, `ms::copy_pixels`) | 8.2 |
   | `WriteBack.write` (output column) | 8.5 |
   | `WriteBack.write_flags` | 6.4 |
   | waiting on the loop (`_inline_partials`: reads and compute) | 10.7 |
   | `_field_angles` (scan and P's angle tables) | 3.1 |
   | start-up and the rest | about 2 |

   In the timed arms, about 17.5 s pass before the loop starts. Most of that is
   the flag backup and `begin`, plus 1.3-1.5 s of angles. The writes are
   CPU-bound in native code: 8.8-8.9 s CPU of 9.5-11.1 s wall. The writer's
   inclusive time includes `ms_write::TsmW::runs` (9.8 s), `TsmW::put` (5.3 s),
   `extend_file` (3.4 s) and `put_bits` (3.4 s). On the worker (18.4 s of
   compute, slowed by py-spy), `_correct` takes 16.2 s: NumPy copies
   (`_contig_to_contig`) 7.0 s, fancy-index get and set 3.6 and 2.9 s,
   `spread_flags` 4.0 s, `any` 2.8 s, and `cal_apply.apply` 4.9 s.

## Scope and limits

- dev-smoke only (3 chunks). dev-cal (1,024 channels, more chunks) was not
  probed. With more chunks the fill and drain weigh less, and the ceiling
  in 3 shrinks toward zero while compute stays shorter than I/O. Per-chunk
  compute against I/O on dev-cal is not measured.
- The margin is thin: per chunk I/O 4.2-4.9 s against compute 3.8-4.0 s.
  Once the writer or the flag backup gets faster, compute becomes the long
  side, and this step is worth measuring again.
- Probe walls include the probe's import and wrappers, so they are 3-5 s
  above step 1's plain `rang-core` timings (31.1 / 31.7 s). The host load was
  4-14.

## Follow-ups for the coordinator (not filed here)

- The flag backup before apply: 8.4 s of a 35 s dev-smoke apply.
- `WriteBack.begin` on a new output column: 8.2 s.
- The native MS writer's CPU (`TsmW::runs`, `put`, `put_bits`): 9.5-11.1 s of writes (14.9 s in the py-spy run)
  for 3 chunks. This is now the long side of the overlapped loop.
- Smaller or more row chunks on small MSs, to shorten the pipeline's fill
  and drain (compute c0 and write w2 are exposed).
- Step 2 itself: revisit once the items above make compute the long side.

## Files

`venv.sh`, `prep.sh`, `probe.sh` and `probes.sh` (nash scripts); `probe.py`,
`phases.py` and `spy.py` (probe and summaries); `phases.log` and `spy.log`
(their output); `prep-bench.json`; and per arm under `runs/<arm>/`,
`phases.json`, `notes`, `apply.log` and `apply.time` (not for the py-spy arms),
plus `gil.txt.gz` and `all.txt.gz` (py-spy raw). The probe MS copies, the
prep MS, the nash worktree and the nash run root
(`~/rang-data/outputs/20261210-apply-rust-chunk`) have been removed.
