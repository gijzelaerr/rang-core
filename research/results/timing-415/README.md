# #415: post-P5 timing of UHF run D's model predict (2026-12-16)

Measured at full size, kernel only: the lsm predict that calibrate's model step
runs, not the stage around it. Host nash, one exclusive heavy_lock hold, nice 19
/ ionice -c3, `RAYON_NUM_THREADS=32` and `threads=32` (the baseline's count),
`RANG_PREDICT_METHOD` unset (P5's recurrence, the default). Build: origin/main
4dcc8961, release wheel (`build.sh`), run root
`nash:~/rang-data/outputs/20261216-timing-415` (removed after the copy).

**Input.** Every J1939-6342 row of D's MS (294,903 of 1,437,408) × 4,096
channels × 7,779 components (`fitted.PKS1934.UBand.wsclean.cat.txt`); UVW,
CHAN_FREQ and phase centre read once into an npz (`prep`, 12 s), so the timed
runs read no MS. Chunks of 20,000 rows through `core.predict_components`, as
`calmodels.set_model` calls it. Script `time_model_415.py`, driver `run.sh`.

**Predicted before the run.** Baseline (`tool-timings.md`, 2026-11-27): 2.8 h
model step = about 18 min MODEL_DATA init on one thread + about 2.4 h predict
at 32 cores (8,640 s). P5's 9.4× on D's 2,000 rows at 8 threads gives about
920 s; its 4.5× per term on one thread gives about 1,920 s.

**Result.**

| run | wall s | CPU s | cores |
| --- | ---: | ---: | ---: |
| 1 | 952.6 | 29,116 | 30.6 |
| 2 | 941.1 | 28,834 | 30.6 |
| 3 | 940.0 | 28,838 | 30.7 |
| **median** | **941.1** (15.7 min) | | |

- 9.2× below the 2.4 h baseline predict: as the 9.4× prediction says. Runs
  equal (sum |V| identical), peak RSS 1.9 GB, 15 chunks of 47-64 s.
- Same session, model-row sample (`pair.json`, 2,000 rows): direct 222.4 s /
  recurrence 25.6 s at 8 threads (8.7×; recorded 242.4 / 25.9 s), 57.0 / 7.7 s
  at 32 threads (7.4×); max |V_rec − V_dir| 3.0e-13 Jy, as recorded. Direct
  scaled to all rows at 32 threads: 8,404 s, matching the 2.4 h baseline.
- Not re-timed: the MODEL_DATA init (18 min in the baseline) and the column
  writes. With them, D's model step is about 0.6 h at 32 threads instead of
  2.8 h, of which the predict is 16 min.

**For #415.** The issue's premise (2.8 h → 5 min) is pre-P5. The predict
nodes would now act on 16 min at 4,096 channels; the analysis's 2-3× there
saves about 8-11 min per UHF calibrate, less than the column init. Priority
drops; any node work should start from the even-spaced variant.
