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

## 5. Results (2026-12-16, cloud container, 4 cores)

Run root `/home/user/r541` (not kept). Scripts, scores, WSClean log
excerpts, GeMClean `mask.json` files and the identity hashes are in
[results/major-single-541](results/major-single-541/).

- GeMClean built from main 01c4cadb had sha256 `79f37719…`. The branch
  build had `1f341066…`. Both were built with the same flags (release, no
  LTO, 16 codegen units, rustc 1.93).
- WSClean 3.7 needed two build fixes, neither of which touches arithmetic:
  - casacore 3.9 no longer exports `std::string` as `string`, so a
    force-included `using std::string;` was added;
  - `OPENBLAS_NUM_THREADS=1` was set.

### Outcome by the frozen rule: 3 (not for merge)

| run | mode | X1 G / W | X3 G / W | F1 G/W − 1 | F2 failed / apertures |
| --- | --- | --- | --- | ---: | --- |
| J | single | 2 / 2 | 4 / 4 | −0.03 % | **2 / 200** |
| J | dual | 3 / 3 | 4 / 4 | +0.05 % | 0 / 204 |
| P | single | 2 / 2 | 4 / 4 | −0.01 % | **1 / 200** |
| P | dual | 3 / 3 | 4 / 4 | +0.05 % | 0 / 203 |
| M | single | 5 / 5 | 7 / 7 | +0.02 % | 0 / 30 |
| M | dual | 5 / 5 | 6 / 6 | −0.01 % | 0 / 30 |

- **A passes.** On J, P and M, the branch without the option and with
  `-major-iteration-mode dual` gives every FITS file and `mask.json` the same
  SHA-256 as main, with or without the flag. That is 33 files per build.
- **E passes.** WSClean single − dual model flux is +0.0709 Jy (+1.27 %) on
  J and +0.0687 Jy (+1.23 %) on P. GeMClean's is +0.0669 and +0.0653 Jy, 6 %
  and 5 % from WSClean's. On M the shift is −0.01 % (reported only).
- **X1, X3 and F1 pass** in both modes.
- **F2 fails in single only**, on one or two bright points (39-44 mJy, about
  1,000 σ):
  - J: |F_G − F_W| is 1.58 and 1.41 mJy against bounds of 1.30 and
    1.21 mJy.
  - P: 1.40 mJy against 1.21 mJy.
  - Over all apertures the agreement is tight: the median G/W − 1 is 0.0000,
    with p5 −0.78 % and p95 +0.22 %. Dual has p5 −0.25 % and p95 +0.23 %.

### Cause of the F2 misses (post hoc diagnostics, not part of the rule)

- **Phase 1 is not where they come from.** P was rerun with `-nmiter 2`,
  which stops at the end of phase 1. At the failing source (668, 834) the
  aperture flux then agrees to 0.4 % (40.51 against 40.66 mJy). The total
  phase-1 models agree to 0.05 %.
- **The difference is in phase 2, at isolated mask pixels.** The 2×2 cores
  of both models agree within 0.6 mJy. The misses are single negative
  components of about 1 mJy at stray pixels 3-4 pixels from the source.
  These pixels were picked once in phase 1, at the 6 σ level, as sidelobe or
  noise components. They are therefore in the frozen Högbom mask, and
  cleaning to 0.5 σ with the doubled gain puts mJy-level flux in them.
- **Which stray pixels exist depends on each imager's phase-1 pick
  sequence.** GeMClean's Högbom loop is its own (G4, "departures by
  design"), not radler's sub-minor loop. The phase-1 masks share 1,357 of
  GeMClean's 1,417 and WSClean's 1,391 pixels.
- **Dual does not show this.** In dual the Högbom mask is the model after
  the first minor loop of iteration 1, cleaned only to 5.4 mJy. Before any
  stray picks it has 567 (GeMClean) and 558 (WSClean) pixels.
- **A shared mask confirms it.** Both imagers were run on P with WSClean's
  phase-1 support as `-fits-mask`. The aperture spread in single narrows
  from p5 −0.78 % / p95 +0.22 % to −0.05 % / +0.05 %. One aperture still
  fails, at another source, (654, 342): there WSClean has two stray negative
  components (−1.46 and −1.34 mJy) that GeMClean's picks did not include.
- **The cause is therefore in the masks, not in the `single` path.** The
  state machine follows radler: X1 and X3 are equal and the thresholds match.
  The misses come from the phase-1 pick departure that GeMClean has in both
  modes. `single` exposes it at the few bright sources where a stray pixel
  enters the mask. In spirit this is outcome 4, but the frozen rule names
  outcome 3, so the branch is not for merge without the owner's word.

Mechanism note for #430 (reported):
- On these skies, dual's final model support is larger than single's (2,505
  against 1,414 px for GeMClean; 2,428 against 1,389 for WSClean).
- The +1.2 % flux of single here is far from R0's +11 %. The R0 mechanism
  (#430) is not reproduced by H6 at this depth, and stays a host question.

Wall times are in `seconds.txt` (shared container, no timing claim). On P,
GeMClean takes 22-26 s and WSClean 3.7 50-52 s.

## 6. Amendment 1 (2026-12-16, frozen before its code and runs): the sub-minor candidate set

Gijs, on the hand-back (09:12 UTC), said "don't take shortcut, understand what the problem is, fix it if you
can". The coordinator read that as: fix the stray picks before any merge.

### Reading

The reading is radler `algorithms/generic_clean.cc` `ExecuteMajorIteration` and `algorithms/subminor_loop.cc`,
both from the same tarball. WSClean's default Högbom is radler's `GenericClean` with the sub-minor optimisation.
Each minor loop, including a continued one, works like this:

- It computes `firstThreshold = max(threshold, (1 − mgain) · |initial peak|)`. The initial peak is taken over
  the clean mask, if one is set.
- It fixes the candidate set S. That is every pixel inside the clean mask and the clean border whose
  integrated residual has `|r| ≥ firstThreshold` at the loop's start (`findPeakPositions`).
- It picks only inside S. The pick is the exact argmax of |r| over S, and S is updated with the full PSF.
- It stops when the largest |r| on S is at or below the threshold.
- A pixel outside S cannot be picked in that loop, even if cleaning pushes it over the threshold.

GeMClean's Högbom has no such set. It picks over the whole image, or the whole mask. That makes it WSClean's
`-no-fast-subminor` (classic Högbom), not WSClean's default.

### Evidence, post hoc (section 5's runs plus three more)

- **8 of GeMClean's 567 dual Högbom-mask pixels on P lie outside S of iteration 1.** S is computed from
  WSClean's dirty image at WSClean's printed 5.38 mJy. Those pixels were below the loop threshold at its
  start. WSClean has none outside S, which is true by construction.
- **WSClean 3.7 with `-no-fast-subminor` agrees with GeMClean.** On P single, F2 passes with 0 of 201
  apertures failing, against 1 of 200 with WSClean's default. The aperture spread narrows to p5/p95
  −0.06 %/+0.04 %. Iteration 1's mask then differs by 22 pixels instead of 33.

### Change

- A GeMClean option, `-fast-subminor`, off by default, byte-identical when off. It applies to Högbom, plain
  and joined. It is refused with `-multiscale`, whose loop is radler's own multiscale sub-minor loop.
- With the option, each minor loop, the first and every continued one, restricts its candidates to S as
  above. `firstThreshold` comes from the loop's own threshold and peak-fraction gain. With
  `-minor-to-threshold` it is the threshold. Other cycle rules are refused with the option.
- S is computed on the exact working map at the loop's start: the residual, or the integrated residual
  when channels are joined, inside the mask in force.
- `-no-fast-subminor` is accepted and changes nothing (GeMClean's default).

### Protocol

- Re-run section 4's J and P with GeMClean `-fast-subminor` in both modes. WSClean's runs are unchanged.
  M is not re-run, because multiscale does not take the option.
- Same criteria and outcome rule as section 4: X1, X3, F1, F2, E, and A (the default byte-identical to main;
  section 5's hashes).
- Also reported: iteration 1's Högbom mask agreement (`-nmiter 1`, dual), and GeMClean's pixels outside S.

## 7. Amendment 2 (2026-12-16, frozen before the final runs; informed by post hoc diagnostics)

Section 6's runs were scored first (`score-fs.json`). J then passed every criterion. P single still failed F2 on
one aperture: (654, 342), G 46.12 mJy against W 44.43 mJy. Three diagnostic runs, all post hoc, found two more
departures from radler's sub-minor loop.

1. **Weak-greedy picks.** GeMClean's pick is the argmax of its lazy working map, which is updated only within
   ±64 pixels. It is taken when its weak-greedy certificate τ is at least 0.5. radler picks the argmax of its
   residual on S, updated after every component. GeMClean with `-fast-subminor -resync-every 1 -drift 0`
   makes every pick exact (153 s for phase 1 instead of 17 s). With that, P single passes F2 (0 of 201) and
   the 2×2 core of (654, 342) matches WSClean to 1 µJy.
2. **radler's PSF window.** radler's sub-minor loop updates S with the PSF image, which is the image's size
   and centred at n/2 (`psfX = x_j − x + width/2` must lie in [0, width)). Offsets outside [−n/2, n − n/2)
   are not subtracted inside the loop. The major cycle corrects them. GeMClean's beam covers every offset.
   - The test: an exact-pick sub-minor loop on S using the full beam (`-fs2`) left phase-1 masks 33/20
     pixels apart on J and 33/21 on P.
   - With radler's window (`-fs3`), the final models' support differs by 0 and 1 pixels on J and 0 and 0
     on P.
   - So the far-sidelobe updates that radler leaves out decide the threshold-edge picks.

### Change (replaces section 6's pick rule)

With `-fast-subminor`, each minor loop keeps the residual of every channel map on S. After each component it
updates that residual with the beam inside radler's window. Each pick is the first argmax of
`|Σ a_k r_k|` over S in row-major order, as radler's `GetMaxComponent`. The component is taken from those
values. The lazy working map stays exact beside it and is resynced as before, so the end of each cycle is
exact. Off, nothing changes.

### Protocol

Section 6's: J and P with GeMClean `-fast-subminor` in both modes (tag `-fsr`), the criteria and outcome
rule of section 4, and A again on J, P and M.

## 8. Results of amendments 1 and 2 (2026-12-16)

Scores: [score-fs.json](results/major-single-541/score-fs.json) (amendment 1's candidate set alone),
[score-fs2.json](results/major-single-541/score-fs2.json) (exact picks with the full beam, a diagnostic) and
[score-fsr.json](results/major-single-541/score-fsr.json) (amendment 2, the code as committed). WSClean's runs
are section 5's.

### Outcome by the frozen rule: 1 (with `-fast-subminor`)

| run | mode | X1 G / W | X3 G / W | F1 G/W − 1 | F2 failed / apertures | E: ΔG against ΔW |
| --- | --- | --- | --- | ---: | --- | --- |
| J | single | 2 / 2 | 4 / 4 | −0.000 % | 0 / 200 | +0.07085 against +0.07091 Jy |
| J | dual | 3 / 3 | 5 / 4 | +0.000 % | 0 / 204 | |
| P | single | 2 / 2 | 4 / 4 | −0.000 % | 0 / 200 | +0.06866 against +0.06871 Jy |
| P | dual | 3 / 3 | 5 / 4 | +0.000 % | 0 / 203 | |

- A passes again: without the option, J, P and M are byte-identical to main.
- In single mode, the final models' support differs from WSClean's by 0/1 pixel on J and 0/0 on P. Without
  the option it differs by 58/33 and 60/34. The per-aperture G/W − 1 has p5/p95 of −0.003 %/+0.005 % on J
  and −0.005 %/+0.003 % on P. Without the option those are −0.76 %/+0.20 % and −0.78 %/+0.22 %.
- Dual is closer too, but not equal: support 50/61 and 55/66 pixels apart, aperture p5/p95 about ±0.13 %,
  and one more major cycle (5 against 4, inside X3).

### Cause of the stray picks: three departures of GeMClean's Högbom from radler's sub-minor loop

1. **The candidate set** (section 6). radler only picks among pixels at or above the loop's first
   threshold when the loop starts. GeMClean picked anywhere.
2. **Weak-greedy picks** (section 7). GeMClean's lazy working map is exact only within ±64 pixels, and
   its pick is accepted at a certificate τ ≥ 0.5. radler picks the argmax of its residual on S.
3. **radler's PSF window** (section 7). Inside a loop, radler does not subtract offsets outside the
   image-sized PSF. GeMClean's beam covers them all.

Each departure changes which pixels sit within a step of the threshold at the end of phase 1. In single
mode, a stray pixel picked once there joins the frozen Högbom mask, and phase 2 then loads it with mJy.

### Not explained here

- Dual's remaining gap. The likely cause is radler's residual after a minor loop: `CorrectResidualDirty`
  convolves the image-sized PSF on a 1.1× padded grid, circularly. Dual's continued loop starts from that
  residual, while GeMClean's is exact. This is not tested.
- R0's 11 % (#430). It needs the host run. Section 9 has the run: GeMClean single gives it.

## 9. Host run on real data (2026-12-16, nash; reported, not gated)

Section 4 asks the host for the R0 check and does not gate it, so there is no outcome number here and no
quality claim. Run root `nash:~/rang-data/outputs/20261216-single-541` (images not kept). The scripts that
ran are in [results/major-single-541/host](results/major-single-541/host/) (sha256 equal to the run root's
`src-host/`). The small measures are in its `post/` folder. `post.tgz` holds every measure, including the
per-source `final-*`, `flux-*`, `bdsf-*` and PyBDSF catalogues.

- **Data and argv.** These are #430 R0's Q `run.ms` (a copy) and R0's WSClean argv as GeMClean flags: 4096²,
  2″, Briggs 0, `-channels-out 3 -join-channels -fit-spectral-pol 2`, `-auto-mask 6 -auto-threshold 0.5`,
  `-mgain 0.9`, `-padding 1.3` (`chain.sh`). The references are R0's runs, reused and read only: Ws is
  `cause/Q37single` (WSClean 3.7 `single`), Wd is `Q/out/img-3` (WSClean 3.7 `dual`) and K is CARACal's
  WSClean 3.6 `image_3`.
- **Arms.** Hold 1 (`chain.sh`) built GeMClean at 277f0c7e and ran Gs (`-major-iteration-mode single`) and
  Gd (default dual). Hold 2 (`chain2.sh`) built at 0c2a486e and ran Gsf and Gdf (the same two with
  `-fast-subminor`), then Gs2 and Gd2 (the same as Gs and Gd, again). `-radler-residual` (merged
  later, dce201bc) was not run: no arm beyond the frozen ones.
- **Identity across builds.** All 23 FITS and JSON files of Gs and Gd were compared with Gs2 and Gd2. Every
  FITS file and `mask.json` is byte-identical. `report.json` differs in its name and wall-time fields only
  (`post/identity-277f-0c2a.txt`).

### Model flux, single minus dual

| measure | GeMClean | GeMClean `-fast-subminor` | WSClean 3.7 |
| --- | ---: | ---: | ---: |
| whole MFS model, single (Jy) | 4.3597 | 4.3545 | 4.3537 |
| whole MFS model, dual (Jy) | 3.9114 | 3.9118 | 3.9118 |
| single / dual − 1 | **+11.46 %** | **+11.32 %** | **+11.30 %** |
| ΔG − ΔW, as a share of ΔW (E's measure) | +1.4 % | +0.2 % | |
| model within 0.95°, single / dual − 1 | +10.11 % | +9.87 % | +9.90 % |
| of which outside the dual model's support (Jy) | +0.715 | +0.699 | +0.710 |
| of which inside it (Jy) | −0.443 | −0.432 | −0.443 |

K's whole model is 4.3532 Jy, and 2.9635 Jy within 0.95°. Single mode in either imager lands on K within
0.15 %. The first line uses imgdiff's `model_sum`, which sums the whole MFS model image. The 0.95° rows come
from `diag.json` and `diag-fs.json` (diag.py names its arguments by position: in `diag-fs.json`, "Gs" and "Gd"
are Gsf and Gdf). The mechanism is section 2's. Single adds model flux outside dual's support,
1,479 pixels in GeMClean (1,440 with `-fast-subminor`) against WSClean's 1,454, and takes some back inside it.

### Pairs (`score.py final`, `flux.py pair`, `imgdiff.py`, within 0.95°)

| pair | model A/B | residual rms A/B | diff rms / resid B | restored flux A/B, median (scatter, n) | Theil-Sen b [95 %] | reading |
| --- | ---: | ---: | ---: | --- | --- | --- |
| Gs-Ws | 1.0014 | 0.9993 | 0.058 | 0.99997 (0.0044, 340) | +0.00018 [−0.00015, +0.00050] | H1 |
| Gsf-Ws | 1.0002 | 1.0001 | 0.019 | 0.99993 (0.0017, 340) | +0.00001 [−0.00007, +0.00009] | H1 |
| Gd-Wd | 0.9999 | 0.9999 | 0.031 | 1.00031 (0.0026, 323) | +0.00010 [−0.00012, +0.00032] | H2-additive |
| Gdf-Wd | 1.0000 | 1.0002 | 0.017 | 0.99999 (0.0014, 323) | +0.00001 [−0.00006, +0.00011] | H1 |
| Gs-K | 1.0015 | 0.9954 | 0.089 | 0.99909 (0.0103, 336) | −0.00035 [−0.00091, +0.00010] | H2-additive |
| Gsf-K | 1.0003 | 0.9962 | 0.081 | 0.99871 (0.0090, 336) | −0.00053 [−0.00104, −0.00007] | H2-additive |
| Gd-K | 0.8985 | 1.0401 | 0.267 | 1.05595 (0.0643, 336) | +0.00628 [+0.0036, +0.0100] | H2-scale |
| Gdf-K | 0.8986 | 1.0405 | 0.270 | 1.05461 (0.0621, 336) | +0.00614 [+0.0036, +0.0099] | H2-scale |
| Gs-Gd | 1.1146 | 0.9571 | 0.255 | 0.94443 (0.0541, 323) | −0.00826 [−0.0127, −0.0051] | H2-scale |
| Gsf-Gdf | 1.1132 | 0.9575 | 0.255 | 0.94437 (0.0546, 323) | −0.00805 [−0.0123, −0.0051] | H2-scale |
| Ws-Wd | 1.1130 | 0.9576 | 0.255 | 0.94632 (0.0538, 323) | −0.00819 [−0.0124, −0.0051] | H2-scale |

The readings are `flux.py`'s ([flux-gap-65.md](flux-gap-65.md) section 6). Against K, single in GeMClean
does not read H1. It reads H2-additive, with a small slope (Gsf-K's interval excludes zero) and a restored-
flux scatter of about 1 %. This is the WSClean 3.6/3.7 difference that both single arms inherit, not
GeMClean's: against WSClean 3.7 single, GeMClean single's restored-flux scatter is 0.0017-0.0044 (the first
two rows).
The dual arms against K reproduce R0's gap: model 0.90 and the restored source flux 5.5 % high, H2-scale.

### Per source (`srcsplit.py`; model flux in a 14-pixel disc around each of R0's 409 sources, binned by K's PyBDSF flux)

| K flux (mJy) | n | K model (Jy) | WSClean 3.7 s−d (Jy) | GeMClean s−d | `-fast-subminor` s−d | sources with no dual component |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| < 0.98 | 103 | 0.0642 | +0.0400 | +0.0402 | +0.0400 | 16 |
| 0.98-1.63 | 102 | 0.1330 | +0.0442 | +0.0454 | +0.0441 | 6 |
| 1.63-3.88 | 102 | 0.2210 | +0.0538 | +0.0544 | +0.0538 | 1 |
| 3.88-14.5 | 61 | 0.4323 | +0.0471 | +0.0470 | +0.0471 | 0 |
| ≥ 14.5 | 41 | 1.7746 | +0.0293 | +0.0317 | +0.0297 | 0 |
| outside every disc | | | +0.0626 | +0.0636 | +0.0615 | |

Single's extra flux is spread over all bins, about 0.03-0.05 Jy each. In WSClean it is 161 % of dual's disc flux below
0.98 mJy and 1.7 % above 14.5 mJy. As many sources lack a model component in single as in dual (16/6/1 in
WSClean), so single adds flux to sources dual has already found rather than finding new ones. The discs overlap: bins plus
"outside" exceed the within-0.95° total by 0.119-0.129 Jy per image, because a pixel shared by two discs is
counted twice. The "no dual component" count is WSClean's; GeMClean's arms agree within 2.

### Reading

- Section 1's question on real data: GeMClean `single` reproduces WSClean 3.7 `single` as closely as
  GeMClean `dual` reproduces WSClean 3.7 `dual` (Gs-Ws model 1.0014, Gd-Wd 0.9999). With `-fast-subminor`,
  both come within 0.0002 (Gsf-Ws, Gdf-Wd: H1, intervals across zero, diff rms 1.7-1.9 % of the residual rms).
- R0's 11 % is the mode. GeMClean `single` (with or without `-fast-subminor`) closes it against K: model
  1.0003-1.0015, median restored source flux 0.999. #430's arm R can follow K with
  `-major-iteration-mode single`. Which mode is truer for faint sources stays #430's plant test.

## 10. The PSF window diverges, and is dropped (2026-12-25, issue #674)

**Cause.** The matrix of the visibility operator is positive semidefinite, so with a gain below 2 each component taken from
the exact residual lowers the misfit. The minor loop uses the phase-centre PSF, shifted, in its place. The two are the same
only when the PSF does not change over the field: without w-terms, or where these are small across the image. With
w-gridding on a wide field they differ, and the shifted PSF is then in general neither symmetric nor positive. On this
128-pixel fixture the departure is small (smallest eigenvalue below), and dropping the window is enough. On a field 17°
wide (2,048 pixels of 30″) it is not: both routes diverge with the whole PSF too, and converge without w-gridding (#678,
found in the review of this change; where it starts is not yet measured). So this section repairs the window's fault; it
does not show that the loop converges in general. Section 7's window sets every entry beyond half the image to zero, and the matrix that is left has
negative eigenvalues. On the candidate set S the loop then is a descent on a quadratic form with no minimum: along those
modes the kept residual grows, the picks follow it, and the exact misfit rises.

Measured on the fixture of `tests/test_gemclean_start_model.py` (128 pixels, no mask, `-threshold 0.002`, `-mgain 0.8`):

| | window | whole PSF | `-no-fast-subminor` |
| --- | ---: | ---: | ---: |
| model flux (Jy) | −6.675 | 3.447 | 3.444 |
| components | 20,000 (the limit) | 2,142 | 2,142 |
| final misfit | 3.33 | 0.001577 | 0.001577 |
| largest error of a pick (Jy, `-audit`) | 0.87 | 3e-16 | |

A numpy model of the loop, on the first of two channels of the same data, gives the details:

- Cycle 4 has 7,915 candidates, and 43 % of their pairs are cut. The smallest eigenvalue on S is −3.7 PSF peaks with the
  window and −0.002 with the whole PSF. The modes below −0.5 (36 found) hold 0.1 % of the residual's power
  on S at the start and 23 % at the end.
- The first cut component is not where it fails. In cycle 3 the first component is already cut, the first wrong pick is
  the 50th, and the cycle still ends. In cycle 4 the first component that raises the misfit is the 611th, and the misfit
  rises for good after the 1,701st.
- With candidates only in the central half of the image no pair is cut, and both loops are identical.

**Which runs.** All three must hold: candidates more than half the image apart in x or y; PSF sidelobes there (up to 0.20
of the peak here); and enough components in one loop to add those up. Deep loops without a mask have all three. On this
data at 128 to 512 pixels, runs to 2 mJy without a mask all diverged, those to 5 mJy diverged or wasted components, those to
20 mJy or 3σ did not, and with `-auto-mask 6` the window changed nothing. No depth is safe in general.

**How to read it from a report.** `gap / dq_predicted` of a cycle compares the misfit change with the one the picks
promised. It is 1.3 or more in size in the diverging cycles, 0.03 in the cycle before, and 0.2 in runs that only waste
components. In the UHF image of [fluxm1-633](results/fluxm1-633/README.md) (4,096 pixels, `-auto-mask 6`) the largest is
0.005 with the option and 0.005 without it, and the misfit falls in every cycle: no sign of the fault.

**Change.** `-fast-subminor` subtracts the whole PSF from S. This gives up section 8's agreement with WSClean in the
model's support to 0-1 pixel; section 7's diagnostic with the whole PSF left the phase 1 masks 20-33 pixels apart. The time per
component of the loop on S rose by 9 to 25 % (medians of 3, 512 and 2,048 pixels, noisy container).
Not measured: real data, and nash.
