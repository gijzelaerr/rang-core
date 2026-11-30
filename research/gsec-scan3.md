# Gsec on J1609+2641 scan 3 of dev-smoke: residual GSM RFI, not a solver fault

Measured 2026-11-30 on glacier (dev-smoke) and nash (UHF gate run D, read
only). Follows `run-speed.md` 8.2, which left the cause open.

## Answer

- **Not a rang fault.** Gsec's solve is correct. Scan 3 of dev-smoke still
  holds GSM-900 downlink RFI (931-959 MHz, dev-smoke channels 182-195) on
  baselines over 700 m after dev-smoke's flag stage. The visibilities there
  do not fit a point source times antenna gains.
- **D is not affected.** D's flag stage runs at full resolution (4,096
  channels) and flags those channels on every baseline. D's Gsec converged
  on all 4 secondary scans (3, 5, 6, 8) with no antenna flagged. D's F
  flags no antenna on any scan. D's apply flagged no new cells of the
  secondary or the target.
- 8.2's statement that scan 3's data "look as clean as scan 5's" was wrong
  (corrected here, post hoc). The checks there were time coherence and
  per-channel amplitude, and neither sees a narrow-band correlated signal.
  Coherence over time and frequency together does see it.

## Evidence

Scripts and the reduced D flags are in
[results/gsec-scan3/](results/gsec-scan3/).

The inputs are:

- the MS kept from the 8.2 P8 probe (`D:/rang/tmp/20261130-run-speed/p8/probe2`,
  main e74c2919), with its flags restored to "before calibrate", which is
  dev-smoke's flag-stage output;
- K and B from that run's calibrate.

The Gsec call is `cal_gain.gaincal` with the dev-smoke settings: field 2,
solint inf, calmode ap, refant m022,m023,m024, uvrange >150, K and B
pre-applied, `average_time`, `average_freq`, `casa_phase_weights`.

**1. Scan 3 fails alone, so this is not cold start or chunking.** Results
per scan (`solve.py`):

| arm | scan 3 | scan 5 |
| --- | --- | --- |
| dev-smoke flags | 50 iterations, not converged; median SNR 3.3; 31 antennas flagged | 25 iterations; median SNR 12.3; 0 flagged |
| without the time average, the frequency average, or both | same gains to 3 decimals; median SNR 1.8-2.4; 57-61 flagged | converged; median SNR 7.6-11.5; 0 flagged |
| no pre-apply (raw DATA) | not converged; median SNR 4.3; 10 flagged | 31 iterations; median SNR 10.8; 0 flagged |

- The kernel flags nothing (`kernel_flags` and `blperant` are empty).
- Every flag comes from `minsnr` 3: the median SNR is 3.3.
- The gains do not change with the averaging options. The solve depends
  only on the weighted sum per baseline, so the averages are not the cause.

**2. The scan-3 visibilities are not antenna-factorable on long baselines.**
These figures use raw DATA with dev-smoke's flags.

- A rank-1 fit to the per-baseline averages (`rank1.py`) leaves an rms
  residual of 2.40 in scan 3 against 0.48 in scan 5, with |V| about 2.1 in
  both.
- Coherence over time and frequency per baseline (`coh.py`): the median is
  0.978 in both scans. The 10th percentile is 0.107 in scan 3 and 0.332 in
  scan 5.
- Delay to m022 (`delay.py`): the outer antennas (44, 45, 49, 51, 52, 54,
  61) show a dominant signal at ±60 to 175 ns in scan 3, with coherence
  0.11-0.63. Every short-baseline antenna sits at 0 ns with coherence above
  0.96.

**3. D at full resolution shows the same signal, and its flag stage removes
it.** This was read on nash (`dprobe.py`) for baselines from antenna 21.

- With the flags from before D's flag stage, the scan-3 delays drift slowly
  within the scan:
  - antenna 44: 140 to 175 ns;
  - antenna 51: 204 to 191 ns;
  - antenna 54: -115 to -142 ns;
  - antenna 61: 492 ns.

  The coherence is 0.12-0.77. A drifting delay on long baselines is a
  correlated, off-axis emitter.
- With D's flag-stage flags, every one of these baselines sits at 0 ns with
  coherence 0.98-0.99 in both scans.

**4. D's flags fix dev-smoke's solve.** D's flags were reduced to
dev-smoke's 256 channels on nash (`dflags.py`, OR or AND over each group of
16) and written onto field 2 of the copy (`setflags.py`).

| flags on field 2 | scan 3 | scan 5 |
| --- | --- | --- |
| D's flag stage, AND over 16 | 21 iterations; median SNR 157; 0 flagged | 21 iterations; median SNR 166; 0 flagged |
| D's flag stage, OR over 16 | 33 iterations; median SNR 123; 0 flagged | 27 iterations; median SNR 141; 0 flagged |
| **dev-smoke's own, plus channels 182-195 flagged** | **17 iterations; median SNR 184; 0 flagged** | **15 iterations; median SNR 197; 0 flagged** |

The last row changes one variable only, so channels 182-195 are the whole
cause. The other two rows also change the rest of the flags, which differ by
16 % and 11 % of cells.

**5. Where dev-smoke's flag stage falls short.**

- D's flag stage flags channels 184-195 (scan 3) and 182-192 (scan 5) on
  every baseline. Dev-smoke's flags 76-85 % of them.
- Of the cells left unflagged in channels 182-195, 88 % are on baselines
  over 700 m.
- The CARACal strategy's static mask covers the GSM band only on uvrange
  0-700 m. Longer baselines are left to sum_threshold.
- Scan 5 is hurt as well, but less: its SNR rises from 12 to 197 with the
  band flagged. That is why F flags one antenna there and 57 in scan 3.

## Why the flag stage misses it on dev-smoke (arms)

- **Hypothesis.** The strategy's frequency parameters are in channels:
  `spike_width_freq` 10 and 64, and `windows_freq`. They were tuned for
  4,096 channels. On dev-smoke's 16x average, the 35 MHz band is about 17
  channels wide, and the background smoother absorbs it.
- **Test.** Two arms of flag, calibrate and apply, each on a fresh copy of
  the fixture with the full-apply configuration (the target applied with F).
  They ran under the heavy lock with 6 slots and 6 threads, on main
  c7dcb0fd's extension.

Both arms ran on main c7dcb0fd's extension. Each one copied the fixture
fresh, with the configuration `arm-*.yaml` in
[results/gsec-scan3/](results/gsec-scan3/) and the strategy beside it. They
ran under the heavy lock with 6 shared slots and `RAYON_NUM_THREADS=6`.

| arm | flag / calibrate / apply (s) | B flagged | Df flagged | Gsec | F on field 2 (any hand) | secondary / target flagged after apply |
| --- | --- | ---: | ---: | --- | --- | --- |
| baseline (8.2, `main-fullapply.json`) | - | 10.6 % | 10.4 % | converged 0.5; 11 antennas flagged in scan 3 | 62 / 1 antennas | 94.8 % / 98.5 % |
| `avg16`: every sum_threshold `spike_width_freq` /16; `windows_freq` /16 (rounded up, at least 1) | 45 / 95 / 30 | 29.2 % | 74.2 % | converged 0.5 (50 iterations) | 58 / 0 | 99.0 % / 99.9 % |
| `staticall`: the static mask on every baseline (`uvrange: "0~700"` dropped) | 67 / 104 / 32 | 20.3 % | 24.3 % | **converged 1.0 in 17 iterations, 0 flagged** | **0 / 0** | **66.1 % / 22.1 %** |

- **Channel-unit hypothesis: not supported.** Scaling the frequency
  parameters makes things worse. It over-flags the primary (B 29 %, Df
  74 %) and still leaves scan 3 unsolvable. Why sum_threshold on the
  averaged cut misses the GSM band on long baselines is still open; this
  arm is a null.
- **The static mask on every baseline fixes the chain.**
  - Gsec and F solve both scans with no antenna flagged.
  - The target is 22.1 % flagged, against 98.5 %.
  - B and Df rise to 20.3 % and 24.3 % flagged, from 10.6 % and 10.4 %.
  - This is a property of dev-smoke's configuration on the 16x cut. D
    keeps CARACal's `0~700`, and its full-resolution sum_threshold flags the
    band on the long baselines.
- **Not done.**
  - No CASA or QuartiCal oracle was run. The fault follows the flags (step
    4), and the same rang solve converges at a median SNR of 157-184 once
    the band is flagged, so there is no solver question for an oracle to
    settle.
  - dev-smoke's configuration (`tools/dev_bench.py` `CONFIGS`) is unchanged.
    Adopting `staticall`, or another band mask, would shift every dev-smoke
    hash and every branch's baseline. That is for the coordinator to decide
    (below).

## For the coordinator

- Cause: residual GSM-900 RFI on baselines over 700 m in dev-smoke's scan 3
  (and less in scan 5), left by the CARACal strategy run on 16x-averaged
  channels. Gsec, Asec and F act correctly on it.
- D: not affected (Gsec 4/4 converged with 0 flags, F 0 antennas flagged,
  apply flags nothing new).
- Branch `gsec-scan3`: this note, the dated correction in `run-speed.md`
  8.2, scripts and the reduced D flags. No change under `python/rang` or
  `tools/`.
- Decision open: whether dev-smoke's configuration applies the static mask
  on every baseline (`staticall`). That would let F back into the target
  apply (target 22.1 % flagged) and shift every dev-smoke hash. It is not a
  calibration-quality claim.
- Candidate known limitation for v0.5.0: the CARACal UHF strategy run on
  data averaged 16x in channel leaves GSM-900 on baselines over 700 m.
  Full-resolution runs (D) are unaffected.
