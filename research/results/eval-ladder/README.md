# eval-ladder: scorecard scores (2026-12-12)

Archive of [eval-ladder.md](../../eval-ladder.md) section 10. Host glacier, shared 4-slot holds.

- `scorecard.json`: `tools/scorecard.py read` on the run root: per arm the paired differences
  over the four noise seeds, the verdict of each primary measure and the reading.
- `s<seed>/<arm>.json`: each run's score with its stage seconds. `control` is the chain on
  `main`'s defaults (flag and image scores); `controlT` the image of the truth-calibrated target
  (amendment A1), the base of the image arms K1, I1, I4, I3; I2's base is I3; S1o and S2w are
  the bases of S1 and S2; C1's base is `control`.

Reproduce: `generate`, `control`, `truthcal` and `arm` of `tools/scorecard.py` per seed, each
under `tools/heavy_lock.py run --slots 4 --mem 16`. Not bit-reproducible across hosts (the
simulator and the images go through libm and the platform's SIMD levels).
