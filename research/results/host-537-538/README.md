# host-537-538: the #538 split re-time and the #537 G0 re-read on nash

Engineering checks, no science claim. Host nash, run root
`~/rang-data/outputs/20261216-host-537-538` (MSs deleted after recording; compact results here), code main
219feaa5 (both merges in), driver `scripts/driver.sh`, every step
`nice 19` / `ionice -c3` under a **shared** `heavy_lock.py` hold.

**Data:** eso-count-399's input, rebuilt: ESO 137-006 scans 9-11
(J1939-6342, ESO137-001, J1939-6342) from the archive's zarr
(`e2_convert.py build`), Tricolour on every field at native resolution
(`flag-native.yaml`). 1,047,614 rows x 4,096 channels x 4 corr, 194 GB.

## #538: `rang-core split native.ms avg.ms --chanbin 8`

| Run | Wall | CPU | Peak RSS | Hold |
| --- | ---: | --- | ---: | --- |
| #399, main aef31611 (before #538) | 9,371 s | ~90 % of one core | 1.2 GB | 2 slots, shared |
| this run, 219feaa5 | **3,838 s** (time -v 1:03:58) | 82 %: user 1,318 s, sys 1,847 s | 1.39 GB | 1 slot / 16 GB, **shared host** |

2.44x faster on the same 194 GB. Labelled shared host: the exclusive ticket
this task first took was killed by the coordinator at 19:42 after it held nash
drained for 7 h behind a 9 h shared hold; the split then ran beside other
shared jobs on the 36-core host (load not recorded per minute). System time now exceeds user time, so
the remaining cost is reading and writing, not averaging.

On the 12,000-row subset (`scripts/subset.py`: two whole-dump blocks per
scan), the pre-#538 split (`scripts/splitold.py` running dbaf38e2's
`split.py`) took 105.9 s and the head's 33.4 s (3.2x), both one core.

**Byte comparison** (`scripts/compare.py`, `meas/compare.json`): every MAIN
column of the pre-#538 split of the subset, the head's split of the subset and
the head's full split at the same rows is equal as raw bytes: DATA, FLAG,
FLAG_ROW, WEIGHT, SIGMA, WEIGHT_SPECTRUM, UVW, TIME, TIME_CENTROID, INTERVAL,
EXPOSURE and the ID columns; SPECTRAL_WINDOW CHAN_FREQ, CHAN_WIDTH, NUM_CHAN,
TOTAL_BANDWIDTH equal across all three. FLAG_CATEGORY has no array in any of
them (not compared). `all_equal: true`.

**Flag rule** (`scripts/checksplit.py`, `meas/checksplit.json`): on 4,000
sampled rows of scan 10, the split FLAG equals the all-of-8 rule on the native
FLAG, 0 of 8,192,000 cells differing; the cross hands are 59.2 % flagged. Same
result as #399.

**Antennas** (`scripts/ants.py`, `meas/ants-*.json`): native after Tricolour,
scan 9: m023 fully flagged, 29 antennas over 90 %, 89.7 % flagged; after the
split: m023 only, none over 90 %; flagged fraction 69.5 / 57.0 / 73.0 % on
scans 9 / 10 / 11.

**Weights** (`scripts/sigma_scan9.py`, `scripts/sigma_cross.py`): no NaN or
inf. Parallel hands on scan 9: SIGMA 0.048-0.51, none zero. Cross hands: SIGMA
= WEIGHT = 0 on **every** row of the calibrator scans 9 and 11 (98,332 rows
each), nonzero on the target scan 10 (median WEIGHT 218). That is the #537
condition, from the split's own WEIGHT_SPECTRUM, with no `unitweights.py`.

## #537: K0 and G0 with `average_time: true` on the split's own weights

`scripts/di-g0.yaml`: eso-count-399's `di-avg.yaml` cut to K0 (solint inf)
and G0 (solint inf, `calmode: ap`, `preapply: [K0]`, linear), calibrate only,
`average_time: true`, `data.weights: uniform`, on `avg.ms` exactly as split
wrote it (cross-hand SIGMA 0 on scans 9 and 11; no `unitweights.py`). The
resolved config confirms `average_time: true` and the pre-apply.

| Table | Scan 9 | Scan 11 |
| --- | --- | --- |
| K0 | m023 flagged, 60 of 61 solved | m023 flagged, 60 of 61 solved |
| G0 | m023 flagged, 60 of 61 solved | m023 flagged, 60 of 61 solved |

(`scripts/solutions.py`, `meas/solutions-di-g0.json`.) Before #537's fix the
same run on #399's split stopped at G0 with every solution flagged; now G0
matches the #399 controls with SIGMA = 1 or `average_time: false` (m023 only;
m023 is fully flagged in the data). Calibrate 111.7 s (K0 24.2 s, G0 10.9 s),
wall 117 s, peak RSS 26.3 GB, 8 slots / 40 GB shared (`logs/di-g0.*`).
The re-read closes #537 on real data.

## Timings (`logs/*.time`)

| Step | Wall | Peak RSS | Hold |
| --- | ---: | ---: | --- |
| wheel build | 403 s | 1.8 GB | 8 slots / 16 GB |
| native build (`e2_convert.py`) | 3,509 s | 0.6 GB | 2 slots / 8 GB |
| flag (Tricolour, native) | 3,128 s | 22.6 GB | 8 slots / 40 GB |
| subset | 28.9 s | 0.1 GB | 1 slot |
| split, subset, pre-#538 / head | 105.9 / 33.4 s | 1.07 / 1.23 GB | 1 slot |
| split, full | 3,838 s | 1.39 GB | 1 slot / 16 GB |
| compare / checksplit / ants / sigma | 15 / 3 / 11 / 11 s | <= 1.0 GB | 1 slot |
| K0 + G0 (`rang-core run`, calibrate) | 117 s | 26.3 GB | 8 slots / 40 GB |
