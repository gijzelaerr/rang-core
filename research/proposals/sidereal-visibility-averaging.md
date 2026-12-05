# Proposal: sidereal visibility averaging for repeated MeerKAT tracks

Status: **proposed, 2026-11-11 (digest [2026-11-11](../digests/2026-11-11.md), rank 4);
DRAFT protocol added 2026-12-05 (last section), not frozen.
Nothing built or measured. A cost claim only; no novelty claim (the method is
published for LOFAR).**

## Hypothesis

For N calibrated tracks of one MeerKAT field, averaging visibilities across
tracks at equal sidereal time and matching (u, v, w) before imaging gives an
image within noise-level tolerance of imaging all N tracks together in
GeMClean, at about N times less gridding cost and data volume.

Source: de Jong et al. 2025, sidereal visibility averaging on LOFAR
([arXiv:2501.07374](https://arxiv.org/abs/2501.07374)), used for the 200 h
ELAIS-N1 image ([arXiv:2611.06152](https://arxiv.org/abs/2611.06152)). Deep
MeerKAT fields (LADUMA, MIGHTEE, MeerKAT pulsar fields) are multi-track, so
the cost case is MeerKAT-relevant; only the cost is claimed, never novelty.

## Oracle and data

- **Simulated truth:** N = 4 tracks of one field from `rang.simtruth`
  (`examples/a1_simtruth.py`), same sky, independent noise seeds, the same
  LST range, slightly different start LST (as real tracks), calibrated with
  the true gains so only averaging is tested.
- **Oracle:** GeMClean and WSClean 3.7 imaging the four MSs jointly.
- **Cost arms (the stronger baselines):** joint imaging with
  baseline-dependent averaging (WSClean 3.7 `-baseline-averaging`, applied
  per track), and per-track images stacked with inverse-variance weights
  (common in multi-track surveys; deconvolution per track). SVA must beat
  the cheapest of these at the quality bound, not only plain joint imaging.
- **Real data:** only if the owner names a public multi-track MeerKAT field;
  none is in hand.

## Tolerance to freeze (proposed)

- **Quality:** SVA image against the joint image: rms difference ≤ 0.1 × the
  joint image's noise, point-source fluxes within 0.5 %, restoring beam within
  1 %, with time and bandwidth smearing at the field edge reported against
  the joint image.
- **Cost:** imaging wall time and peak memory ≤ 0.4 × joint and ≤ 0.7 × the
  cheapest other cost arm that meets the same quality bound, at N = 4 (-j16,
  heavy lock), including the averaging step.
- **Null:** quality met but no cost win over the best cost arm, or quality
  not met at the outer field.

## Expected cost

Small to medium: an averaging step over the MS reader and writer
(`core/src/ms.rs`, `core/src/ms_write.rs`), simulation that exists, and a few
heavy-lock hours.

## Owner decisions

1. Approve as a cost study with no novelty claim.
2. Name a public multi-track MeerKAT field if a real-data arm is wanted.

## Homework and draft protocol, 2026-12-05 (DRAFT, not frozen)

Task proposals-20 (#20). Desk work only: nothing built, run or measured.
Ranking: [ranking-2026-12-05.md](ranking-2026-12-05.md). Tags: [full] full
text read, [abs] abstract only, [search] search summary only.

### What the paper measured (de Jong et al. 2025, 2501.07374 [full])

- Algorithm: an output time axis in LST; each input uvw mapped to the
  nearest output uvw; weighted mean of visibilities, summed weights, zero
  weight flagged. All inputs need the same channel centres and widths.
- Output time step `Δt = 2.9e4 · θ_res · √(1 − τ) / θ` s, τ the allowed
  peak retention (default 0.95, a 5 % loss at the field edge). The data
  shrink only if `Δt > Δt₀ / N`.
- Measured at N = 4 (LOFAR, two facets, 0.6″, Δt = 3.6 s from 8 s data):
  **data volume 1.8 × smaller, imaging 1.6 × faster**, WSClean wgridder,
  no baseline-dependent averaging (BDA; "should be compatible", untested).
  The 169 × and 14 × figures are projections for 3,000 h.
- Quality: integrated fluxes within 1 %, peaks down by up to 5 %, noise
  slightly up (figure only); astrometry not reported.
- Limits named: precession 50″/yr, aberration 20.5″, Doppler shifts;
  time-variable sources are lost; calibrated visibilities per track must
  be kept; direction-dependent calibration comes first.
- Code: `jurjen93/sidereal_visibility_avg`, PyPI `sidereal-visibility-avg`
  (Python, casacore; last push 2026-12-04; **no licence file**; README:
  "currently only written for LOFAR data").

### Corrections to the stub

- **The stub's cost bar is more than the paper measured.** Fact: at
  N = 4 the paper has imaging 1.6 × faster (0.63 × the joint time), on
  LOFAR; the stub asks ≤ 0.4 × at N = 4. Estimate for MeerKAT, not a
  measurement: volume shrinks by `N · Δt / Δt₀`; for L band (θ_res 6″,
  field radius 0.7-1°, Δt₀ 8 s; my arithmetic from the paper's formula,
  whose convention for θ I could check only to a factor of about two
  against the paper's own 3.6 s, so every figure below may be off by
  that factor either way):
  - τ = 0.95: Δt 11-15 s, volume ÷ 5-8 at N = 4, but with a 5 % peak
    loss, which breaks the stub's 0.5 % flux bound, and most of the
    factor is plain time averaging that any imager can do per track;
  - τ = 0.995 (the stub's 0.5 %): Δt 3.4-4.9 s, volume ÷ 1.7-2.4 at
    N = 4. "≤ 0.4 × joint" needs ÷ 2.5 before any overhead, so at
    N = 4 the bar is at the edge of the estimate.
  The SVA-specific factor is N, so the test is decisive at N ≥ 8.
- The stub's "matching (u, v, w)" is nearest-neighbour in the reference
  code, and the paper names the repeated interpolation as its noise cost.
- For rang it conflicts with `rang-core lightcurve`: the averaged set has
  no time axis. It is an imaging-only product.

### Novelty and state of the art

- No novelty claimed or available: published for LOFAR, an AIPS task
  did it (named `STUFFR` in a search summary of the paper) [search], HERA bins by LST [search]. One web
  search found no MeerKAT use (not exhaustive).
- MeerKAT differs in its favour: alt-az dishes repeat parallactic angle at
  equal LST, channels are fixed, no ionospheric facets at L band. Against
  it: tracks of one field rarely share an LST range exactly, and deep
  MeerKAT fields are imaged jointly today.
- **State of the art to beat:** joint imaging with WSClean 3.8
  `-baseline-averaging` per track (3.8 is the current release,
  [wsclean38-rebaseline.md](../wsclean38-rebaseline.md)), and the upstream
  SVA package if it runs on a MeerKAT MS.

### Oracle, data, cost

- **Oracle:** the joint image of the N unaveraged tracks (GeMClean and
  WSClean 3.8, which must agree first); `sidereal-visibility-avg` as the
  reference implementation where it runs (run as a tool, not copied: no
  licence).
- **Data:** simulated only. N = 8 and N = 16 tracks from `rang.simtruth`,
  one sky, independent noise seeds, start LST jittered by up to ± 10 min,
  true gains applied. A cut that fits glacier's 10 GB rule: 32 antennas
  (the longest baselines kept), 1 h, 32 channels is about 0.35 GB per
  track and 5.6 GB at N = 16, by scaling A1's "full" row (35.8 GB for
  2.84 M rows × 256 channels, 10 min 48 s, i.e. 49 bytes per row and
  channel); all 64 antennas at 64 channels is 2.9 GB per track-hour, so
  that size goes on nash. No public multi-track MeerKAT field is in hand;
  a real arm needs the owner to name one.
- **Cost:** 3-4 agent-days (averaging step over `core/src/ms.rs` and
  `ms_write.rs`, the simulation driver, scoring); under 3 h of shared
  slots on glacier (`--slots 8 --mem 16`) plus one exclusive evening hold
  for the timings. No GPU; nash only for the full-array size.
- **Claim class (AGENTS.md):** a cost claim. Ordinary checks: agreement
  within a tolerance written in the pull request and a timing on a small
  cut, labelled as such. No frozen note is required; the skeleton below
  is offered because the bar should still be fixed before the timing.

### Draft protocol

- **Hypothesis.** For N ≥ 8 tracks of one field at equal LST, SVA before
  imaging gives the joint image within the bounds below at ≤ 0.5 × the
  imaging wall time and peak memory of the cheapest baseline.
- **Not claimed:** novelty, anything at N < 8, real data, time-domain
  products, direction-dependent effects that differ between tracks.
- **Arms:** J joint; B joint with BDA per track; S SVA; SB SVA then BDA;
  K per-track images stacked (reported). Up as reference for S where it
  runs.
- **Measures and tolerances (to fix before the timing):** against J:
  residual-image rms difference ≤ 0.1 σ; point-source fluxes within 0.5 %
  inside half power and within 2 % to the first null (the smearing budget,
  stated as τ per radius); restoring beam within 1 %. Cost: wall and peak
  RSS at -j16, exclusive, three repeats, the averaging step included.
- **Decision rule:**
  - **Cost gain:** S or SB meets quality and costs ≤ 0.5 × min(J, B) at
    N = 8 and ≤ 0.3 × at N = 16.
  - **Null:** quality met, cost above those bars (BDA already takes it).
  - **Failure:** quality not met inside half power at any τ ≥ 0.99.
- **Stages and stops:** (1) J against WSClean 3.8 parity, else void; (2)
  S on N = 8 at τ = 0.995; stop if quality fails; (3) timings.
- **Owner decisions:** is there a user or a field for it (MIGHTEE-type
  work)? Without one this is a feature nobody asked for.

### Assessment

P(cost gain under this rule) about 0.35: the N-fold factor is arithmetic,
the risks are the smearing budget on MeerKAT's wide field and BDA taking
most of the gain on a core-heavy array. Value is real only for deep-field
users, and ra-ng has neither such a user nor such data today.
**Recommendation: hold until a multi-track field or user exists; third in
the ranking.**
