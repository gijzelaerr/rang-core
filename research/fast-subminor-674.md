# -fast-subminor with the whole PSF (#674) on #430's R0s row (fast-subminor-674)

Proposed 2026-12-26, frozen before any run of it. **A repeat of
[fast-subminor-depth.md](fast-subminor-depth.md) (job 4) with the #674 fix.** It is a speed
measurement, gated by image bounds.

## Why

Job 4 measured RF/R wall 0.792 and CPU 0.667. Its fast loop subtracted only the image-sized part of the
PSF, which #674 found can diverge (−7.41 Jy against 3.44 Jy on a deep, unmasked fixture). The fix,
`c5f9e261` on branch `claude/674-whole-psf` (main `e2e38082` plus the fix), subtracts the whole PSF. It
costs 9-25 % more time per component in that loop, measured in a noisy container. This note measures the
fixed RF over the whole pipeline.

## What changes from fast-subminor-depth.md

Nothing in the arms, method, scoring or decision rule, except:

- **Build.** One wheel for both arms, from `c5f9e261` with its own `tools/wheel/build.py` on nash
  (speed-main-vs-070's `speed.build`), venv `venv-M674` in the run root. `build.json` records the
  commit. R runs the legacy route, which the fix does not touch, so R is the control for the build.
- **Run root.** `nash:~/rang-data/outputs/20261226-fsd674/`, with its own copy of K (the input check of
  amendment 14 must pass).
- **Code.** `results/fast-subminor-674/fsd674.py` imports fast-subminor-depth's `fsd.py` unchanged,
  and only replaces its venv and commit constants. `chain.sh` is job 4's chain with these paths.

The five bounds, the three q38 gate pairs, the depth rule (every image ends on `Threshold`), the
neighbour-load validity rule and the order `R-1 RF-1 R-2 RF-2 R-3 RF-3` are unchanged.

## Status of the result

- **The run comes before Codex's review of `c5f9e261`.** If the reviewed code changes the gemclean
  sources before it merges, this result is void and is run again on the merged commit.
- **It replaces job 4's 0.792 (wall) and fast-subminor-r3's 0.980, whatever it shows.** Those figures
  were measured with the cut PSF.
- **If it counts** (fast-subminor-depth.md's rule), the L-band row (fast-subminor-r3) is repeated with the
  same build, under its own frozen note.
- **The CLEAN default** (`codex/fast-subminor-default`) still waits for this result and the review.

## Result (2026-12-26, nash; measured, sections above unchanged)

Run root `nash:~/rang-data/outputs/20261226-fsd674/`, build `c5f9e261` (`venv-M674`, `receipts/build.json`).
The input check passed. The six runs ran in the frozen order, all with rc 0, from 07:15 to 09:16 SAST.
Post-processing and the score ran until 09:57. Receipts: `results/fast-subminor-674/receipts/` (`score.json`,
`chain.log`, `build.json`, `input-check.json`).

**It counts.**
- Every image of every run ends on a genuine `Threshold` stop.
- The rounds are identical to round 1 in every run.
- All five bounds hold for RF against R. Separately:
  - flux_bdsf deviates by 4.0e-6 (bound 0.002) and flux_m1 by 5.9e-4 (bound 0.002);
  - imgdiff is 0.058 (bound 0.1);
  - q1_f deviates by 4.4e-4 (bound 0.001) and q2 by 1.0e-3 (bound 0.015).
- Both arms pass the three q38 gate pairs, and nothing is missed beside q37.

The final model flux is 4.3604 Jy for R-1 and 4.3475 Jy for RF-1. Each row below is the median of three runs.

| Measure | R | RF | RF/R |
|---|---:|---:|---:|
| Wall, s | 1,260.1 | 1,005.9 | **0.798** |
| CPU, s | 13,698.6 | 9,366.9 | **0.684** |
| Image CPU, s | 10,798.4 | 6,468.1 | 0.599 |
| Deconvolution CPU (minor + resync), s | 5,892.6 | 1,194.8 | 0.203 |
| Peak RSS, GB | 29.21 | 29.21 | 1.00 |

- The ratios per pair agree to 0.001.
- This replaces job 4's 0.792 and 0.667, which were measured with the cut PSF. So the whole-PSF fix costs about 1 % of wall time in this pipeline. It also replaces fast-subminor-r3's 0.980.
- The degrid, predict, grid and FFT stages are 6-9 % slower in the RF arm, and the image (other) stage 34 % slower. The cause is not known.

**The void clause fired** (coordinator's ruling, 2026-12-26, recorded before any further run).
"Status of the result" says: "If the reviewed code changes the gemclean sources before it merges,
this result is void and is run again on the merged commit." The reviewed code did change gemclean's
sources before the merge (`59ee3356`, the read-error set). So:
- The row above stands **as measured at `c5f9e261`**. Its images still count for the bounds. Codex found
  the 280 FITS on the fast route byte-identical between `c5f9e261` and `59ee3356`, and the normal outputs
  byte-identical to main. Byte-identical images show that the science holds, but not that the timing does.
  No default or paper claim rests on this row alone.
- It is checked on merged main by one R/RF pair, under the amendment below.

The original reading follows, unchanged:

**Whether the result is void.** After `c5f9e261`, the merged code (batch 65) adds `59ee3356` (the removal of
`-minor-psf`) and the read-error set, which touch gemclean's sources (the CLI, and replay dumps).
- Codex found 280 FITS on the fast route byte-identical between `c5f9e261` and `59ee3356`, and the
  normal outputs byte-identical to main.
- Section "Status of the result" voids the run if the gemclean sources change. Whether output-identical changes
  count is for the coordinator to rule (post hoc question, recorded here before any answer).

Next, as frozen: if it counts, repeat the L-band row (fast-subminor-r3) with the same build, under its own note.

## Amendment 1 (2026-12-26, before any run on main): one check pair on `9a7c0288`

- **Build.** Merged main `9a7c0288` (batch 65), built on nash with speed-main-vs-070's `speed.build`
  as `venv-M9a7` in the run root `nash:~/rang-data/outputs/20261226-r3m/` (`build.json` records the
  commit). The same build serves the L-band row (fast-subminor-r3, amendment 3).
- **The pair.** One R and one RF run, in that order, with this note's arms, configs, inputs and
  harness (`fsd9a7.py`, which is `fsd674.py` with the run root `20261226-r3m/uhf`, the venv, the commit and the runs replaced;
  `fsd.py` unchanged). Its own copy of K, with the input check passing.
- **Acceptance range, fixed now from the three pairs above.** Per-pair RF/R ratios at `c5f9e261`:
  wall 0.7928, 0.7984, 0.7991; CPU 0.6841, 0.6844, 0.6834; deconvolution CPU 0.2027, 0.2060, 0.2028.
  The range is [min − spread, max + spread], where the spread is max − min:
  - wall: 0.7865 to 0.8054;
  - CPU: 0.6824 to 0.6854;
  - deconvolution CPU: 0.1994 to 0.2093.
- **Rule.**
  - If the new pair's three ratios all fall inside their ranges, and both runs end every image on a
    genuine `Threshold`, the row above stands for main.
  - If not, all three pairs are repeated on `9a7c0288`, and that result replaces the row above.
  - A failed run is "not decided", and the three pairs are repeated.
- **Reported, not gated.** Whether the new pair's FITS are byte-identical to R-1's and RF-1's at
  `c5f9e261`, and the per-stage CPU. That shows whether the 6-9 % slower degrid and grid stages and the
  34 % slower image (other) stage in RF repeat.
- **Placement.** Each run is exclusive on node 1 (16 cores), as before. The neighbour load is recorded.
  The sampler's per-stage attribution is read for a cause of the slower RF stages:
  - thread placement (cores busy per stage);
  - fewer busy cores after the shorter CLEAN.
  If neither explains them, "not known" is written.

## Check pair on `9a7c0288` (2026-12-26, nash): **the row stands for main**

Run under amendment 1, in `nash:~/rang-data/outputs/20261226-r3m/uhf/`, with the build `venv-M9a7` (`9a7c0288`). R-1 ran from 11:30 to 11:53 SAST and RF-1 from 11:53 to 12:11. Both had rc 0 and both counted as valid for cost. The mean neighbour load was 0.28 cores, with a p95 of 0.63–0.65.

| RF/R | New pair | Frozen range | Inside |
| --- | ---: | ---: | --- |
| wall | 0.7976 (1,006.5 / 1,261.9 s) | 0.7865–0.8054 | yes |
| CPU | 0.6839 (9,377 / 13,712 s) | 0.6824–0.6854 | yes |
| deconvolution CPU | 0.2057 (1,207 / 5,867 s) | 0.1994–0.2093 | yes |

- Every image of both runs ends on a genuine `Threshold`.
- Reported, not gated: all 60 FITS of each run are byte-identical to the same run at `c5f9e261`. The source changes between the two commits change neither the pixels nor, within the frozen range, the timing.
- So, under amendment 1's rule, the row above stands for main `9a7c0288`.
- Receipts are in [receipts-9a7/](results/fast-subminor-674/receipts-9a7/).
- The slower degrid, grid and image (other) stages in RF are read from the L-band runs of fast-subminor-r3 amendment 3, which are running on the same build.
