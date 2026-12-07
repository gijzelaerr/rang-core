# Cheaper scale-0 work in the multiscale loop: replay of the trace, no-go

2026-12-06. Item (c) of the 2026-12-06 imager list ("longer scale-0 loops; a
truncated PSF patch with an exact resync"). Status: **measured by replay of
an existing trace; nothing built; no-go.** No image was made.

Trace: `D:/rang/outputs/20261205-eso137-masked/diag-automask/trace.jsonl`
(ESO 137-006 L band, 4800² × 6 channels joined, 9 scales, `-auto-mask 4
-auto-threshold 1`, f64, 803 sub-minor loops, 429,353 components, 7 major
cycles; `research/speed-research-2.md` 4a). Script:
`research/results/scale0-loops/replay.py TRACE` (1 s); result
`research/results/scale0-loops/eso137-diag-automask.json`.

## 1. What a scale-0 loop end costs

A sub-minor loop ends when its scale's peak is down by `-multiscale-gain`
0.2. Each end pays a resync (one 2n FFT pair per channel), the map
convolutions of the active scales and the search for their maxima. For scale
0 in that run: 381 loops, resync 255 s, map convolutions 31 s, find maxima
27 s, so 0.82 s per loop end (f64, traced). In the f32 loop
(`pair2-f32`, 908 s wall, same data) the same shares give about 0.43 s per
loop end, 164 s in all.

## 2. Replay

| | count |
| --- | --- |
| sub-minor loops | 803 |
| scale-0 loops | 381, in 137 runs of consecutive loops |
| scale-0 loops followed by scale 0 (same cycle and stage) | 244 |
| of the 381 ends, the κ bound proves scale 0 still leads without a resync | 40 (masked peaks), 34 (unmasked) |
| components per scale-0 loop | median 142, 10 % ≤ 8, 90 % ≤ 2,489, largest 24,156 |
| κ₀₁ · Σ\|flux\| of the loop over the loop's end value, median | 11.9 |
| best other scale's peak over scale 0's end value, median | 0.60 |

- **Ceiling of any rule that lets scale 0 go on:** 244 loop ends, 30 % of
  the loops, about 105 s of 908 s (12 %) in f32, 200 s of 2,354 s (8 %) in
  the traced f64 run. That is the heuristic form (`-multiscale-gain` raised
  for scale 0): it changes which pixels a loop tracks and when the other
  scales are looked at, so it changes the model, and WSClean's help already
  calls 0.2 a sign of instability (`speed-research-2.md` section 6).
- **The form that keeps the scale sequence** (go on only while the κ bound
  of N4 proves no other scale has passed scale 0): 40 of 381 ends, about
  17 s of 908 s (1.9 %). The bound is loose by an order of magnitude for
  scale 0: a loop's summed |flux| times κ₀₁ is 12 times the loop's end
  value, while the nearest other scale sits at 0.6 of it.
- **Truncated PSF patch with a later exact resync:** the loop already
  subtracts the PSF exactly inside its position set; the resync is what makes
  the other scales' maps exact, and they are read at every loop end. A
  deferred resync is only allowed where the next pick is known without them,
  which is the same 40 ends. Where it is not deferred the patch saves
  nothing, and for the 170 loops above 200 components a patch per component
  costs more than the FFT pair.

## 3. Verdict

No-go for the two forms that keep today's sequence (under 2 %). The
heuristic form has a 12 % ceiling on the final image against a model that
changes and an upstream warning; it does not clear the bar of
`research/speed-research-2.md` for a result-changing step, and
`find-maxima-parallel` takes part of the same time without changing a byte.
Not proposed. If it is ever tried, the first arm is settings only:
`-multiscale-gain` 0.2, 0.35, 0.5 on a cut, loops and the image difference
against the rounding-level yardstick of `speed-research-2.md` 4c.

## For the coordinator

- Note, script and one JSON; no code. Branch `scale0-loops`.
- Item (c) closes as no-go by replay; nothing to merge beyond the note.
