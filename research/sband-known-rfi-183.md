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
