# GeMClean `-major-iteration-mode single` (issue #541)

Status: **frozen 2026-12-16, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

#430's R0 study (`research/results/caracal-compare-430/R0/flux-cause.md` on
branch `claude/project-thread-ie2y4l`, e8d4b989) found that WSClean 3.7's
default `-major-iteration-mode dual` puts about 11 % less flux into the model
than WSClean 3.6 or 3.7 `single`, on the same data and argv. GeMClean has
only `dual`: `core/src/gemclean/cli.rs` refuses every other value. Arm R of
#430 therefore cannot follow K (CARACal's WSClean 3.6) once Q is imaged in
`single` (amendment 7).

The question: does a GeMClean `single` mode, written from radler's source,
reproduce WSClean 3.7 `single` as well as GeMClean `dual` reproduces WSClean
3.7 `dual`?

Which mode gives the truer faint-source flux is not asked here. That is
#430's plant test.

## 2. What radler does (read before the code)

Source: radler as bundled in Ubuntu's `wsclean_3.7.orig.tar.bz2` (sha256
`7b542b21c4224679de3a4235103b5128f5135bf9c31db1aec7cfac69a0abe827`),
`external/radler/cpp/radler.cc` `Radler::Perform` and
`math/gain_calculations.h` `CalculateContinuedLoopGain`. WSClean's
`main/commandline.cpp` maps `single` to `MajorIterationStrategy::kNormal`,
`dual` to `kDual` and `full` to `kFull`.

- The only use of the strategy in `Perform` is the guard of the continued
  minor loop. After the first minor loop of a major iteration, radler starts
  a second minor loop inside the automatic mask in the same major iteration
  when the strategy is not `kNormal`, another iteration is wanted, the
  automatic mask is on, and the mask is not yet finished or was finished in
  this iteration. With `kNormal` that block is skipped: every major
  iteration ends after its first minor loop.
- In that block radler also sets the final threshold
  (`SetThreshold(final_threshold)`) when the mask finished in this
  iteration. With `kNormal` the final threshold is set at the start of the
  next major iteration instead, and only when `-auto-threshold` is given
  (otherwise the threshold radler holds stays the auto-mask one, as in
  `dual` with `-abs-threshold` alone).
- Everything else is the same in both modes: the phase-1 thresholds, the
  switch, the doubled minor-loop gain once the mask is finished, the
  `-auto-mask-nmiter` stop, and the first-iteration gain boost.
- Consequence for the Högbom mask (`SetAutoMaskMode`): it is built from the
  model's nonzero pixels the first time it is used and never grown. In
  `dual`, the first use is the continued loop of major iteration 1, so the
  mask is the model after one minor loop. In `single`, the first use is the
  first phase-2 iteration, so the mask is every pixel cleaned in phase 1.
  Multiscale tracks per-scale masks in every non-continued minor loop, so it
  should be less affected. This is the expected mechanism of #430's 11 %.
  Section 5 reports whether it is.

## 3. Change

- `-major-iteration-mode single` is accepted (`dual` stays the default;
  `full` stays refused). It sets one flag in the automatic-mask state
  (`mask::AutoState`). With the flag, `end_stage` returns no continued minor
  loop. No other code path reads it. Högbom, joined and multiscale all take
  their continuations from `end_stage`, so all three follow.
- Without the option, or with `-major-iteration-mode dual`, nothing changes:
  every output file must be byte-identical to main's.
- The option is engineering parity with an oracle (WSClean 3.7), not a
  scientific claim. No batch-list row: the batch run reads no claim from it.
  #430's arm R is the reader.
- The MCP `gemclean` tool keeps refusing the flag unless it is already
  allowed. `tests/test_mcp_pid_and_options.py` decides.

## 4. Protocol

### Oracle and data

- WSClean 3.7, built in the cloud container from the tarball above, against
  conda-forge casacore 3.9.0.
- Both imagers read the same MS and write nothing to it.
- Simulated MSs from `examples/gemclean_bench_simulate.py`: 64 antennas,
  2 h at 8 s, 8 channels 1.3-1.5 GHz, 20 µJy noise, `--size 1024 --scale 1.5`.
  - Sky H6: 800 points, 50 µJy to 50 mJy, a faint population like R0's.
  - Sky H4: 30 points and 6 Gaussians, for multiscale.
  - Default sky and noise seeds; nothing is fitted, so no held-out sky is
    needed.

### Settings

Common to every run: `-size 1024 1024 -scale 1.5asec -niter 1000000 -gain 0.1
-nmiter 1000 -pol I -data-column DATA -no-update-model-required -j 4`.
WSClean also gets `-gridder wgridder -no-min-grid-resolution
-wgridder-accuracy 1e-6`, as in G4. GeMClean gets `-wgridder-accuracy 1e-6`.

| run | sky | options beyond the common ones |
| --- | --- | --- |
| J | H6 | `-weight briggs 0 -mgain 0.9 -channels-out 3 -join-channels -fit-spectral-pol 2 -auto-mask 6 -auto-threshold 0.5` (R0's imaging shape) |
| P | H6 | `-weight briggs 0 -mgain 0.9 -auto-mask 6 -auto-threshold 0.5` |
| M | H4 | `-weight briggs 0.5 -mgain 0.8 -multiscale -auto-mask 6 -auto-threshold 1` |

Each run is made four times: {GeMClean, WSClean} × {`single`, `dual`}.

### Definitions

- `σ`: 1.4826 MAD of WSClean's residual on the inner field (central 2N/3),
  per run and mode.
- `Ω`: WSClean's restoring-beam area in pixels.
- An aperture of `N` pixels has noise term `ε = 3 σ √(N / Ω)`.
- Model flux: the sum of the model image (`-MFS-model.fits` for J).

### Criteria

Gated, on the `single` pairs (GeMClean against WSClean):

- **X1:** the major iteration in which the auto-mask threshold is reached is
  the same (WSClean's log, GeMClean's `mask.json`).
- **X3:** total major iterations are equal, or GeMClean's is within one of
  WSClean's.
- **F1:** GeMClean's model flux is within 1 % of WSClean's.
- **F2:** for every truth point with `S ≥ 200 σ`, take a 6-pixel disc
  aperture. Then `|F_G − F_W| ≤ 0.02 |F_W| + √2 ε`, where F is the model flux
  in the aperture. This is G4's M2.
- **A:** byte identity. A GeMClean built from this branch's base on main and
  one built from the branch each run J, P and M without the option, and
  again with `-major-iteration-mode dual`. Every FITS file and `mask.json`
  must have the same SHA-256.

Gated, the effect (J and P):

- **E:** let `ΔW = W_single − W_dual` (WSClean model flux) and `ΔG` the same
  for GeMClean. If `|ΔW| ≥ 0.01 W_dual`, then `ΔG` has the sign of `ΔW` and
  `|ΔG − ΔW| ≤ 0.25 |ΔW|`. Otherwise E is reported only.

Reported, not gated:

- the same X, F1 and F2 numbers on the `dual` pairs (the control);
- on J and P, the Högbom mask's pixel count in each mode, and GeMClean's
  model flux outside the `dual` mask (the mechanism in section 2);
- wall times (shared container, no timing claim).

### Outcomes

1. A, X1, X3, F1, F2 and E pass. The option ships, off by default.
2. A fails. Not for merge; the cause is found first.
3. A passes, and any of X1, X3, F1 or F2 fails on a `single` pair while the
   same criterion passes on the `dual` pair. Not for merge; the cause is
   sought in the `single` path.
4. A passes, and a criterion fails on both modes alike. The departure is
   GeMClean's general one, not this option's. Reported; the option can
   ship, and the owner decides.
5. Only E fails. Reported with the numbers; the option can ship, and the
   owner decides.

The R0 check on real data (GeMClean `single` on Q's `run.ms` against
`cause/Q37single`) needs nash. It is asked of the host and is not gated
here.

## 5. Results

(after the run)
