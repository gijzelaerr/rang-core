# MeerKAT S-band known RFI preset (issue #183)

2026-12-15, cloud. This adds the option and records its source. Nothing is measured on S-band data
yet.

## Source

- SARAO's External Service Desk page "S-band capability and status" (skaafrica.atlassian.net, ESDKB
  page 1588854789, read 2026-12-15, "Updated May 20") is the only published MeerKAT S-band RFI source
  found. It says: "The dominant source of RFI appears to be from the Globalstar satellite constellation
  at 2483.5 - 2495.0 MHz", "this affects mainly the short baselines. Baseline dependent flagging should
  be used", and that statistics on "other less frequent transmissions" are still being built.
- The MeerKAT DEEP2 S-band paper (MNRAS 536, 3647, doi:10.1093/mnras/stae2754) flagged with an averaged
  waterfall and lists no frequency ranges. It reports about 30 % flagged in S1 and 9 % in S4, and S2
  as "relatively free of RFI".
- No S-band mask exists in Tricolour 0.2.1 (its wheel ships the L and UHF masks only), and CARACal ships
  no S-band strategy (`sband-scope.md`).

## What was built

- `flag.known_rfi: meerkat_s` flags 2483.5-2495.0 MHz on every baseline, before the strategy and again
  after it, as `meerkat_l` and `meerkat_uhf` do. Channels are selected as `rang.flagdata` selects
  `spw='*:2483.5MHz~2495.0MHz'`.
- It refuses data that is not MeerKAT or not S band. S4 (2625-3500 MHz) gets no channel.
- It is off by default. Only the flag stage's hash changes when it is set.

**Why every baseline:** SARAO recommends a baseline-dependent rule but publishes no length. The L preset's
600 m for satellite bands comes from oxkat's L-band lists, and nothing shows it holds at 2.5 GHz. So the
preset does not guess a length. It flags the 11.5 MHz on every baseline, which is about 1.3 % of an
875 MHz sub-band on the long baselines. Without a source, the length is left to a measurement.

## Not done (host work)

- **The baseline length:** read on the S0 and S1 gate blocks (`sband-gate.md`; on nash). For each
  baseline-length bin, measure the strategy's flag occupancy in 2483.5-2495.0 MHz against the
  neighbouring 20 MHz. The length is where the excess falls to the neighbours' level. That would let a
  short-only rule replace "every baseline".
- **Other S-band transmitters:** find any with the same occupancy read over each sub-band, in 5 MHz
  bins.
- **Band-checked strategy defaults** (the issue's third item): not built. The L-band first pass runs
  at S band as it did in the S gate (outcome B, #18 closed).
- **The validation** the issue names (flags equal Tricolour with the same mask on S0) needs the S0
  block, so it is left to the host.

## Host read, 2026-12-15 (nash; descriptive, on cuts)

Archive and method: [results/host-183-399](results/host-183-399/README.md). One cut per gate block
(S0: 15 dumps of J1311-2216 and 30 of A3528S; S1: 18 of J0825-5010 and 30 of NGC2997; all 4,096
channels), flagged with the S-band gate's flag section (D) and with `known_rfi: meerkat_s` added (P).

- Received flags hold 4.1 % (S0) and 7.0 % (S1) of the band against 0.3 % and 0.7 % of the
  neighbouring 20 MHz. D flags 44.6 % and 61.0 % of it (neighbours 12.3 %, 18.8 %): 87-99 % below
  200 m, 8-9 % beyond 4 km.
- What D leaves in the band still has excess time-differenced variance (in-band over neighbour rms)
  out to 500 m on S0 (1.30 below 200 m, 1.08 at 200-500 m) and out to 2 km on S1 (1.06-1.63);
  beyond 2 km none (1.00-1.02). So the preset catches Globalstar RFI the default misses on the
  short and intermediate baselines.
- P costs +0.75 (S0) and +0.51 (S1) percentage points of the whole cut and moves the strategy's
  flags outside the band by +194,332 and -28,544 cells.
- The length: about 2 km on these 6-minute cuts, 500 m on S0's. Not enough to replace "every
  baseline"; that needs more epochs.
- Other occupied bands after D (5 MHz bins, unidentified): 2165-2205, 2245-2270 and 2065-2075 MHz in
  both blocks; 2105-2130 (96-98 %), 1995-2010 and 2225-2240 MHz in S0 only; 2010-2015 MHz in S1.
- Still open: the validation the issue names (flags equal Tricolour with the same mask on S0), and a
  multi-epoch length read.
