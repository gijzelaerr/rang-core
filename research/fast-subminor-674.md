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
