# #399: ESO 137-006 antenna count, flagged at native resolution and then averaged

2026-12-15/16, host nash. A descriptive read on one configuration. It makes no claim and changes no default.
- **Run root:** `nash:~/rang-data/outputs/20261215-eso-count-399`, deleted after archiving.
- **Build:** rang from origin/main aef31611 (`scripts/build.sh`: release wheel, Python 3.12 venv with python-casacore).
- **Host rules:** every step ran `nice -n 19 ionice -c3` under a shared `heavy_lock.py` hold (`scripts/driver.sh`).
- **Inputs:** the zarr stores `~/rang-data/e2-a/ESO137/ms1_{primary,target}.zarr` were read in place, read-only.

## Order and configuration

1. **Native build.** `e2_convert.py build` of scans 9, 10, 11 (`ms1_primary.zarr` MAIN_4, `ms1_target.zarr` MAIN_4, `ms1_primary.zarr` MAIN_5): 1,047,614 rows × 4,096 channels, 194 GB.
2. **Native flag** (`scripts/flag-native.yaml`). E2-A's flag section: Tricolour with CARACal's L-band calibrator first pass (SHA-256 `ce9ac66a…1774`), on **every field**, plus the showcase's `known_rfi: meerkat_l`.
3. **Average.** `rang-core split --chanbin 8`, the recipe in `docs/howto/flag.md`.
4. **DI chain** (`scripts/di-avg.yaml`). The showcase's `config-B.yaml` with the workaround undone:
   - K1 and G1 at **60 s**;
   - no flag stage, because Tricolour already ran in step 2;
   - the A0 term keeps `firstpass-avg8.yaml`;
   - `calibrate` and `apply` only, the point where the showcase's attempt A lost 15 of 61 antennas.

   Attempt A's own file is not in the repository, so this configuration is rebuilt from `research/eso137-showcase.md` section 2.

**Counting rule** (`scripts/ants.py`, fixed before the first read). Cross-correlation cells only, FLAG or FLAG_ROW. An antenna is *fully flagged* when every one of its cells is flagged, and *mostly flagged* when at least 90 % but not all are.

## Result

61 ANTENNA rows. **Only m023 is fully flagged, in every scan and at every step**: the dead antenna, which the showcase also lost. No antenna is lost to the gain solutions.

Flagged per cent at each step (all 61 antennas are present in every scan):

| Step | Scan 9, J1939-6342 | Scan 10, ESO137-001 (target) | Scan 11, J1939-6342 | Fully flagged | Mostly flagged (≥ 90 %), scans 9 / 10 / 11 |
| --- | ---: | ---: | ---: | --- | --- |
| native, after flag | 89.7 % | 59.1 % | 90.7 % | m023 | 29 / 0 / 41 |
| 8× split | 69.5 % | 57.0 % | 73.0 % | m023 | 0 / 0 / 0 |
| after calibrate (A0) | 70.0 % | 57.0 % | 73.6 % | m023 | 0 / 0 / 0 |
| after apply | 70.0 % | 57.0 % | 73.6 % | m023 | 0 / 0 / 0 |

- **Native calibrators** sit near 90 % per antenna (medians 89.8 % and 90.9 %). The 90 % "mostly" line therefore splits them about in half and is not a loss signal.
- **After the split,** the worst antenna other than m023 is 79.7 % flagged in scan 9 and 86.4 % in scan 11. On the target it is 65.9 %.
- **Solutions** (`meas/solutions.json`): K0 and G0 have one interval per calibrator scan and K1 and G1 have seven 60 s intervals per scan. In all four, m023 alone is flagged. B1 flags 21-28 % of channels per antenna.
- **Apply** added no flags on the target. The target is 57.0 % flagged after apply, against 63.2 % in the showcase's `eso137-lband-B.ms`, where Tricolour ran on 8× channels with scaled widths.
- **Comparison:** 1 of 61 antennas lost, against attempt A's 15 of 61 and `cal-avg-flag.md`'s native arm N (1 lost on ESO scan 11).
- **Split check** (`meas/checksplit.json`, 4,000 sampled rows): FLAG equals the all-of-8 rule on the native FLAG with 0 of 8,192,000 cells differing. The cross hands are 59 % flagged, so they were not averaged to flagged.

## A blocker on the way: issue #537

The first DI run (`logs/di-failed.log`) stopped at G0 with `gaincal wrote no solutions for field 0 (every solution flagged)`.

**How it happens:**
- `split` derives WEIGHT and SIGMA from WEIGHT_SPECTRUM. The archive's WEIGHT_SPECTRUM is 0 on the unflagged cross hands, so split writes SIGMA = 0 on XY and YX.
- With a table pre-applied, the gain solve takes its weights from SIGMA.
- With `average_time: true`, `cal_chunks._averaged` flags every averaged cell whose weight sum is 0. That flags every cross-hand cell.
- `reference::minblperant_ok` counts a cell only when no correlation is flagged, so no baseline counts.

**Controls on scan 9, with K0 pre-applied** (`scripts/diag/`):

| Weights | Flagged solutions |
| --- | ---: |
| SIGMA as written | all |
| SIGMA scaled to a median weight of 1 | all |
| SIGMA = 1 everywhere | m023 only |
| SIGMA = 1 on the cross hands only | m023 only |
| `average_time: false` | m023 only |
| no pre-apply | m023 only |

**Why the showcase never saw this:** `build-avg` and `e2_convert.py` write WEIGHT = SIGMA = 1.

**What this run did:** before the second DI run, `scripts/unitweights.py` set WEIGHT = SIGMA = 1 on the split MS, the values the showcase's MS had. The flags were first restored to `rang_original`, and a re-read equalled the split read. WEIGHT_SPECTRUM was left as written; it is unused with `data.weights: uniform`.

So the documented flag, split, calibrate order fails on this archive's data until #537 is fixed. Which layer is at fault is open in #537.

## Timings (nash, shared; `logs/*.time`)

| Step | Wall | Peak RSS | Hold |
| --- | ---: | ---: | --- |
| build | 403 s | 1.8 GB | 8 slots |
| native build | 2,301 s | 0.6 GB | 2 slots |
| flag | 2,983 s (stage) | 22.6 GB | 8 slots / 40 GB |
| split | 9,371 s | 1.2 GB | 2 slots; one core at about 90 %, CPU-bound |
| DI, failed | 121 s | 26.3 GB | 8 slots |
| DI | 296 s (calibrate 214 s, apply 78 s) | 19.3 GB | 8 slots |
| reads | 1-75 s each | | |

Quota peaked at about 9,600 G of the 9,800 G stop. Both MSs were deleted after the reads.

**Script changes after the run:**
- `scripts/solutions.py` and `scripts/diag/` were formatted with ruff afterwards: imports, `with open`, and `except cal_gain.NoSolutions` for `except Exception`. The logic is unchanged.
- `meas/` holds the JSON reads and the run directories' state and summaries; `logs/` holds the step logs and `/usr/bin/time -v` records.
