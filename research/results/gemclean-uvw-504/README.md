# gemclean-uvw-504 (issue #504): two uvw copies in the major cycle

Engineering change (AGENTS.md, Claims): byte-identity and peak memory on a
cut. Branch `gemclean-uvw-504` from origin/main `674913d2`. Host glacier
(nash unreachable), cut timings. Scripts, logs and records in `glacier/`.

## 1. Are the two copies alive at the IQUV `-reorder` peak? No (null)

#503 estimated from block sizes that at the IQUV `-reorder` peak (the major
cycle's residual predict, 1.021 GB heap) entry 0's uvw is still held
(`drop_uvw`) beside the gridder's `Baselines`. The code says otherwise:

- `core/src/gemclean/cli.rs:3955-3963` (674913d2): under `-reorder`, when a
  channel's last polarisation is in (`p + 1 == npol`), every entry of that
  channel gets `drop_uvw` (`core/src/gemclean/measure.rs:388`, which frees
  `GridMeasurement::uvw` of a parked measurement). Entries are built
  0, 4, 1, 5, 2, 6, 3, 7 (the phase order in the log), so channel 0's four
  are dropped at entry 3 and channel 1's at entry 7, before the first
  residual.
- In the major cycle the only uvw-sized array is the plan's
  `Baselines::coord` (`core/src/wgridder.rs:3329`, `PlanState::bl`): parked
  with the plan (`wgridder.rs:3455`), read back by each residual
  (`Prepared::restore`, `wgridder.rs:3486`) and parked again after it
  (`Measurement::release`, `measure.rs:656`, through
  `release_unless_next_shares`, `joined.rs:329`), so one entry's at a time.

Receipt, main 674913d2, one `-memory-report` run per mode in one exclusive
`heavy_lock.py run` hold (03:27, `glacier/probe-main-*-memory-report.log`,
`glacier/probe-memrep.jsonl`; FITS equal to #503's branch run, 15 + 51):

| Mode | peak heap, phase | blocks of 43,545,600 B (1.81 M rows x 3 x f64) at the peak | `measurement: uvw` held |
| --- | --- | ---: | --- |
| IQUV `-reorder` | 1.021 GB, residual: predict | **1** (the plan's `Baselines`) | 0.000 GB (8 entries) |
| Stokes I `-no-reorder` | 1.694 GB, residual: predict | **4** | (no buffer table on this path) |

So at the IQUV `-reorder` peak there is nothing to cut: the one copy is the
row coordinates the residual grids with. In the PSF phase entry 4's pass
does hold three (entry 0's measurement uvw, entry 4's own, the pass's
`Baselines`), but that phase peaks at 1.006 GB under the run's 1.021 GB:
cutting there saves nothing at the peak; not done.

## 2. Where they are both alive: Stokes I (joined channels)

The joined-channel build (`cli.rs:2896-2944`, Stokes I and any single
polarisation with `-join-channels`) compacts each measurement
(`cli.rs:2929`) and keeps its `uvw` for the rest of the run, beside its
plan's `Baselines`: two channels x two copies = the four blocks above.
Once compacted nothing reads the measurement's copy (PSF, dense residual and
unplanned passes refuse or are not taken: `dense()`, `prepared` is set;
`band_columns` is called before compaction at `cli.rs:2914`).

### Change

- `GridMeasurement::drop_uvw` frees the uvw of any compacted measurement
  (`vis.sorted()`), parked or not; it was parked only. The polarisation
  build's call (under `-reorder`) is unchanged in effect: a parked
  measurement is compacted.
- The joined-channel build calls `drop_uvw` after compaction (`cli.rs:2929`).
  With `-no-plan-reuse` the measurement is not compacted and keeps its uvw.
- Test `compacted_and_shared_measurements_keep_the_bits` drops the uvw of the
  compacted, unparked `a` and plan-sharing `b` before its residual rounds
  (bits equal to the dense measurements, as before) and checks that an
  uncompacted measurement keeps its uvw.

### Decision rule (written before the timed runs)

Adopt if every FITS of every run equals main-1's (15 Stokes I, 51 IQUV), the
Stokes I peak-RSS ranges of the arms do not overlap, and IQUV is unchanged
(ranges overlap). The branch's Stokes I memory report must show 2 blocks of
43,545,600 B at the major-cycle peak (from 4), that phase's heap down about
0.087 GB. Expected run peak: about -44 MB, not -87: channel 1's PSF phase
(1.692 GB) still holds channel 1's own uvw and the pass's `Baselines` and
then sets the peak. If the ranges overlap: nil, recorded as such.

## 3. Measurement

Fixture and settings as #503 (`research/results/gemclean-psf-peak-503`):
stop28's `h5.ms` (simulated, 1,814,400 rows, 8 channels, 14.5 M
visibilities), copied read-only from `D:\rang\outputs\stop28-20261116\data`
to `~/Build/tmp/20261212-gemclean-uvw-504` (nothing written under D:);
`-size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 2000 -mgain 0.9
-auto-threshold 3 -channels-out 2 -join-channels -data-column DATA -j 8`,
Stokes I `-no-reorder` and IQUV `-join-polarizations -reorder`. Arms: main
(`674913d2`) and branch, interleaved, 3 runs each, then one `-memory-report`
run each, in one exclusive `heavy_lock.py run` hold, 2026-12-12 03:36 to
03:41 (306 s; `glacier/run.py`, `img.jsonl`, `memrep.jsonl`, `runs.log`,
`binaries.sha256`, `memrep-*-memory-report.log`). Peak RSS is the process's
`PeakWorkingSetSize` after exit. Cut timings on glacier, not full-size.

| Mode | Arm | FITS vs main-1 | peak RSS (MB, 3 runs) | wall (s, mean of 3) |
| --- | --- | --- | --- | ---: |
| Stokes I | main | 15 equal x3 | 1,628.0-1,628.6 | 7.27 |
| Stokes I | **branch** | 15 equal x3 | **1,583.6-1,584.4** | 7.34 |
| IQUV `-reorder` | main | 51 equal x3 | 998.6-999.4 | 30.37 |
| IQUV `-reorder` | branch | 51 equal x3 | 998.0-998.5 | 30.17 |

Heap by `-memory-report` (one run per arm, FITS equal too):

| Mode | Arm | channel 1 PSF phase | major cycle (residual: predict) | run peak set by | uvw-sized blocks at the run peak |
| --- | --- | ---: | ---: | --- | ---: |
| Stokes I | main | 1.692 GB | 1.694 GB | residual: predict | 4 |
| Stokes I | branch | 1.649 GB | **1.607 GB** | channel 1: psf and beam | 3 |
| IQUV | main | 1.006 GB (entry 4) | 1.021 GB | residual: predict | 1 |
| IQUV | branch | 1.006 GB (entry 4) | 1.021 GB | residual: predict | 1 |

- Every FITS of every run equals main-1's (15 Stokes I, 51 IQUV; 16 runs).
- Stokes I: the major cycle's heap falls 0.087 GB (both channels' uvw), the
  channel 1 PSF phase's 0.043 GB (channel 0's); that phase now sets the
  peak, with 3 uvw-sized blocks (channel 1's measurement uvw, its PSF pass's
  `Baselines`, channel 0's plan `Baselines`). Peak RSS 1,628.3 -> 1,583.9 MB
  (means of 3; -44.4 MB, -2.7 %), ranges apart. Wall +0.07 s (one branch
  run at 7.44 s; the other two 7.29-7.30 s), within run-to-run spread.
- IQUV `-reorder`: unchanged, as section 1 predicts (the polarisation build
  already dropped its uvw): RSS ranges overlap, heap phases equal.

Decision rule met: adopt.

## 4. Checks

- `python tools/check_all.py --quick` on glacier (b262cc3c, under
  `heavy_lock.py run --slots 6 --mem 16`, through PowerShell): **PASS** in
  1,327 s (lock wait excluded, Linux leg 82 s): core tests 435 passed, root
  23 passed, pytest 2,646 passed / 174 skipped, gain-hash gate PASS,
  output-hash gate PASS (win32-amd64, reference `079b840a`), Linux leg clippy
  and 167 tests pass.
- Branch CI on b262cc3c: `tests` and `docs` green.
- `cargo test --release --lib gemclean::measure`: 5 passed, including the
  extended `compacted_and_shared_measurements_keep_the_bits`.
- Oracle and archive gates: not run (no result change; left to the
  coordinator's merge check).

## 5. For the coordinator

- Issue #504's IQUV `-reorder` claim is a null: one uvw copy at that peak
  (section 1). The two copies it named are alive in the joined-channel
  build (Stokes I), and that is what this branch cuts: -44 MB peak RSS on
  this cut, byte-identical.
- Not measured, same pattern: the single-channel build compacts at
  `cli.rs:1291` and keeps the measurement uvw (one channel: one 44 MB copy
  beside the plan's); the polarisation build without `-reorder` never calls
  `drop_uvw` (`vis_file` guard, `cli.rs:3960` on the branch). Both would free it with the
  same call; left out to keep this change to the measured path.
- Next on Stokes I: the channel 1 PSF phase (1.649 GB) sets the peak; its
  pass holds the measurement's uvw and its own `Baselines` built from it
  (`wgridder.rs:2501`/`3063`), the issue's pair in the PSF phase. Cutting it
  means building the PSF pass's baselines without a second copy, a gridder
  change; then the major cycle (1.607 GB, #500's held grids) is next.
- Follow-ups are not filed as issues (this task was not to touch GitHub).
