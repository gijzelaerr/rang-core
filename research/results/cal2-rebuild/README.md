# cal2-rebuild: `cal2.ms` (set A, the held-out real MS) rebuilt on nash, 2026-12-15

The 2026-12-10 D: wipe destroyed every copy of `cal2.ms`. It blocks #528 (the gemclean memlimit
gate) and #420 (DD17, whose rebuild chain starts here). This step rebuilds cal2 only and compares
it with `research/results/floor-5/scripts/cal2-workstation.sha256`. DD7, DD8, DD14 and DD16 follow
after this report.

**Outcome: partly reproduced.**
- 62 of the 67 reference files are byte-equal. The list has 67 entries, not 70.
- `table.f0_TSM0` (DATA) differs.
- `table.dat` and `table.lock` differ, and `table.f4` and `table.f4_TSM1` are absent. The cause is the
  MODEL_DATA column that was added to the workstation copy after the recipe ran.
- WEIGHT_SPECTRUM, FLAG, WEIGHT, SIGMA, the row columns and every subtable are equal.
- The rebuild is deterministic: two `average` runs from one `cal.ms` agree in all 65 files.

The rebuilt MS is `nash:~/rang-data/outputs/20261215-cal2-rebuild/cal2.ms` (4.9 GB, 65 files). It
was not copied to glacier.

## Recipe and versions

The chain comes from `research/gemclean-heldout.md` sections 4-5 and
`research/results/gemclean-heldout-scripts/{gain,cal,avg}.sh`. The code is
`examples/gemclean_heldout_real.py`. `convert` and `verify` (`raw.ms`) are not inputs to cal2, so
they were not run.

1. `gainload GAINS ZARR gains.npz` loads the publisher's QuartiCal net gain
   `ESO137/ms1_gains.qc/GKB-net/GKB-net_0` on the pilot's grid.
2. `calibrate ZARR gains.npz cal.ms` keeps XX and YY, computes V / (g_p g_q*) and scales the
   weight by |g_p g_q|².
3. `average cal.ms cal2.ms --factor 2` averages to 256 channels of 417,968.75 Hz.

Versions:
- **rang at `4eea9dff`.** It is the commit that recorded the pilot and the last commit that touches
  the script. `core/src` has 427 commits since. It was cloned and built in the run root (`src/`).
- **Build:** maturin 1.16.0 `develop --release`, rustc 1.93.1, target-cpu x86-64-v3 from
  `.cargo/config.toml`.
- **Python:** CPython 3.14.10, numpy 2.5.4, scipy 1.18.1, from public PyPI.
- **Why numpy 2.5.4:** the original WSL venv is gone, and no note records its numpy. 2.5.4 is the
  version in the October rows of `tool-timings.md`. It was current on 2026-11-03: 2.5.4 was uploaded
  on 2026-10-10 and 2.5.5 on 2026-11-15.
- No QuartiCal or dask-ms runs in this chain. The gains are read as raw zarr chunks by `core_zarr`.

## Inputs (all SHA-256-checked)

- **Pilot store** (`ms1_target.zarr`, MAIN_0, tiles 5-8): copied from
  `~/rang-data/outputs/f8-20261128/d/data/eso137-pilot/ESO137` into `data/`. All 3,071 files are
  equal to `research/results/gemclean-heldout-pilot-manifest.json` (`pilot-check.json`).
  - `~/rang-data/e2-a/ESO137/ms1_target.zarr` holds only MAIN_4, so it is not the pilot's scan.
- **Gains:** the 78 keys of `research/results/gemclean-heldout-gains-manifest.json`, fetched again
  from `https://ratt-public-data.s3.af-south-1.amazonaws.com` (545,374,341 B, 23 s). All 78 are equal
  (`gains-check.json`). Only the gains were fetched.
- **Checks against the recipe:**
  - `gainload` gives a 0.0 Hz frequency offset and a 0.0 s time offset, with 450 gain times.
  - `calibrate` gives 823,500 rows, 28.14 % flagged and 101,308 new gain-flag cells.
  - `average` gives 27.82 % flagged, as `gemclean-heldout.md` reports (27.8 %).

## Hash comparison (`compare.json`, `cal2-rebuild.sha256`, `cal2-rebuild-det.sha256`)

| file | result | what it holds |
| --- | --- | --- |
| 62 files: every subtable, `table.f0`-`f3`, `f3i`, `f1_TSM0`, `f2_TSM0`, `table.info` | equal | WEIGHT_SPECTRUM, FLAG, WEIGHT, SIGMA, the row columns, the TSM headers |
| `table.f0_TSM0` | **differs** | DATA (TiledColumnStMan `TiledData`, 3,373,268,992 B, 12,868 tiles of 64 rows) |
| `table.dat`, `table.lock` | differ | the table description and lock. The reference has a fifth data manager. |
| `table.f4`, `table.f4_TSM1` | absent in the rebuild | MODEL_DATA (TiledShapeStMan `TiledModel`, 3.37 GB, floor-5 clarification 1) |

The MODEL_DATA column:
- The recipe never makes it.
- rang's write-back (`ensure_column`, `research/w1-writeback.md` and `g6-predict.md`) added it in
  place to the workstation copy, after the `cp` in `avg.sh`.
- The workstation (8.3 GB) less this column's 3.37 GB matches the rebuild's 4.9 GB.
- `table.dat` and `table.lock` differ for the same reason. That tool was not replayed.

**The DATA difference.** There is no original to diff against, so this section gives no max abs
difference. What is known:

- **Deterministic.** A second `average` from the same `cal.ms` gives identical `table.f0_TSM0`.
- **Same arithmetic on both hosts.** `scripts/divtest.py` runs the recipe's operations on 2 M fixed
  random cells and keeps them in double precision:
  - the operations are calibrate's complex division and |g|², and average's weighted mean;
  - the runs were numpy 2.5.4 on glacier WSL (AVX512) and on nash (AVX2 only);
  - all six outputs are bit-identical, complex128 and complex64.
  - So CPU SIMD dispatch is not the cause.
- **No gross difference** (floor-5's R0 gate, `r0.json`, `scripts/r0.py`):
  - it ran `floor_tests.prep` from nash's main `21078796` with numpy 2.5.5;
  - `nrow`, `active`, `noise_c` (1.025014042854309), `sigma_part_at_median_weight` and
    `gridding_weight_sum` all equal `research/results/imaging-floor/prep-meta.json` exactly;
  - only `noise_c` reads DATA, and it is a subsampled median over 64 of 256 channels, so it is
    blind to sparse or ulp-level differences.
- **DATA summary** of the rebuild (`datastats.json`):
  - all 421,632,000 cells are finite;
  - zero cells number 117,315,672, which equals the flagged cells;
  - max |DATA| is 85.582 Jy;
  - Σ|DATA| over unflagged cells is 1.58813e9;
  - the padding of the last tile (52 rows, 212,992 B) is all zero.
- **Cause not established.** The candidates are:
  - the original venv's numpy, or uncommitted code in the 2026-11-03 worktree (`avg.sh` ran a
    `fix10.py` patch beforehand that was not archived);
  - an in-place rewrite of DATA tiles when write-back opened the workstation copy to add
    MODEL_DATA.
  - Excluded: the inputs (hash-equal), nondeterminism and CPU dispatch.
- No descendant of the original DATA survives on nash (`vis.npy`, `pilot.ms`, `cal3.ms`: none).
  `outputs/dev-img-eso-src/eso137-lband-B.ms` is a different, full-band MS.

The recipe was not changed to force a match.

## Commands (nash, run root `~/rang-data/outputs/20261215-cal2-rebuild/`)

```
bash scripts/setup.sh    # clone ~/Github/rang -> src, checkout 4eea9dff, venv, maturin develop (8 slots / 8 GB)
bash scripts/inputs.sh   # copy + check the pilot store, fetch + check the gains
bash scripts/run.sh      # gainload, calibrate, average, average again (det/), sha256, compare.py
python -I scripts/r0.py ~/Github/rang cal2.ms r0                  # main venv, 1 slot / 8 GB
src/.venv/bin/python -I scripts/datastats.py cal2.ms datastats.json  # 1 slot / 6 GB
```

`run.sh` and `inputs.sh` expect these files in `scripts/` beside them:
- `cal2-workstation.sha256` and `cal2-nash.sha256` (from `research/results/floor-5/scripts/`);
- the two manifests (from `research/results/`).

Every job ran as `nice -n 19 ionice -c3` inside `heavy_lock.py run --slots N --mem G`, with
`RANG_HEAVY_LOCK=~/rang-data/locks/heavy`, 44 slots and 320 GB. The pilot copy (`cp -a`) ran
outside the lock.

## Wall times (host nash, Xeon E5-2695 v4)

| step | wall | peak RSS |
| --- | ---: | ---: |
| `maturin develop --release` | 245 s | 1.26 GB |
| pilot check (3,071 files), gain fetch, gain check | 58 s, 23 s, 2 s | – |
| `gainload` | 9.8 s | 1.37 GB |
| `calibrate` | 293 s | 4.30 GB |
| `average` (twice) | 192 s, 190 s | 2.89 GB |
| R0 `floor_tests.prep` | 33 s | 0.95 GB |
| `datastats.py` | 19 s | 1.10 GB |

Quota was 9,034 G at the start, peaked at 9,072 G and was 9,057 G after cleanup.

## Left on nash (23 GB)

- `cal2.ms` (4.9 GB) is the deliverable.
- `data/eso137-pilot` (17 GB, the checked pilot store) is kept for the DD rebuilds: the f8 copy
  belongs to another task.
- `gains/` (521 MB) is kept because it exists nowhere else on the hosts.
- `src/` (513 MB, the 4eea9dff build) is kept.
- Logs and JSON are kept.
- Deleted: `work/cal.ms`, `det/cal2.ms`, `work/gains.npz` and the R0 prep arrays.
