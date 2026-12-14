# lc-phasor-482 (issue #482, item 3): phasor recurrence in the light-curve DFT

Engineering change (AGENTS.md, Claims): a speed-up that is **not
byte-identical**, so it merges on agreement within a tolerance written
before the timing. Branch `lc-phasor-482` from origin/main `c547a067`.
Sections 1 and 2 were committed before the kernel code and before any
measurement; later changes to them are dated and labelled post hoc.

## 1. Proposal (written 2026-12-14, before the code)

`core/src/lightcurve.rs` evaluates `(scale[c] * base[s]).sin_cos()` for
every row, channel and position. On an evenly spaced frequency grid the
phasor of channel c + 1 is that of channel c times a fixed step
`exp(i base[s] dscale)`, so one `sin_cos` per fixed segment of 64 channels
(the seed, main's own expression, bit for bit) and one for the step replace
64. This is `predict.rs`'s `Method::Recurrence` (segments of 64 channels at
fixed channel indices, four interleaved chains, a direct fallback for a
segment whose channels are not evenly spaced within `PHASE_SLACK` = 1e-11
rad), applied to the three light-curve kernels.

What must not change, and is checked bit for bit:

- the order in which terms are added to every accumulator (rows in blocks
  of 64, channels ascending, blocks in block order), so the result stays
  independent of the thread count and only the phase factor differs;
- weight sums and sample counts (no phase factor in them);
- the snapshot FITS (the wgridder path does not use this kernel);
- which inputs are refused (a non-finite sample with weight), and that a
  flagged NaN sample never enters the arithmetic;
- a `direct` method (`RANG_LIGHTCURVE_METHOD=direct`) that is main's kernel
  bit for bit: the reference of every measurement below.

## 2. Tolerance (frozen 2026-12-14, before the code and the timing)

For every sum the kernels return (per interval and position, full band and
per channel group):

```text
|S_recurrence - S_direct| <= 1e-9 * A,    A = sum(w |V|) / sum(w)
```

with A the weighted mean visibility amplitude of the samples in that sum.
A, not |S|: residual fluxes sit near zero, and A is what bounds the
difference. Each term is `w Re[V z]`; with the same order of additions,
`|dS| <= max |dz| * A` plus the rounding of the additions themselves
(about ulp * A, as on main).

Why 1e-9:

- **The input.** Visibilities are float32: each sample carries a relative
  rounding of up to 6e-8 (half an ulp, 3e-8 on average). A tolerance of
  1e-9 * A is 30 to 60 times below what a single input sample carries, and
  the thermal noise per visibility is orders of magnitude above that again.
  A difference inside it cannot be told from the data's own rounding.
- **The precedent.** `predict.rs` holds its recurrence to
  `RECURRENCE_TOLERANCE` = 1e-9 of the summed component flux; the light
  curve inverts that predictor.

Expected size, to be measured (section 4), from two terms:

- the chain: at most 63 complex products of about 2 ulp each from an exact
  seed, about 3e-14;
- the argument: main rounds `scale[c] * base[s]` (about 1e-16 * |phase|),
  the recurrence accumulates `base[s] * dscale` and inherits the grid's own
  departure from even spacing (below `PHASE_SLACK`). At |phase| of several
  hundred radians (8 km baselines, positions 0.4 degrees out, UHF) that is
  about 1e-13.

So `|dz|` of order 1e-13 is expected, four orders inside the tolerance.

Decision rule:

- every measured difference (unit tests, the output-hash gate's lightcurve
  case, the nash cut) inside the tolerance, and the bit-for-bit list of
  section 1 holding: the branch is handed to the coordinator with the
  measured maximum and the hash change. The gate's references are **not**
  updated in this branch.
- a difference above the tolerance anywhere: not handed over as a default;
  recorded as it is.
- the re-seeding interval is 64 channels, fixed before measuring
  (`predict.rs`'s). The error is measured against chain length (16, 64,
  256, the full band) and reported; if 64 does not hold the tolerance the
  interval is shortened and the change labelled post hoc.
- timing: host nash, the dev-img-3k copy of the first part of #482, 3 + 3
  interleaved runs, `/usr/bin/time` elapsed; cut timings on a shared host.
  No gain is recorded as a null result.
