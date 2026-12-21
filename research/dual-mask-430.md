# Why GeMClean's final imaging reads like WSClean `dual` (#430, #541)

2026-12-17. Diagnosis, no code change. Cloud container, 4 cores.

## Question

#430 R0s: arm R's final image (GeMClean, rang 7973a34c) misses K by 3-4 % in flux
and its planted-source numbers (B 1.0284, C 0.8797) are those of WSClean 3.7 `dual`
(B 1.0292, C 0.8790), while WSClean 3.7 `single` on R's own data passes every bound.
Why does GeMClean behave like `dual`, and what in `dual` leaves the flux behind?

## Answer, part 1: R ran `dual`

GeMClean at 7973a34c had no other mode (`cli.rs` refused `-major-iteration-mode`
values other than `dual`), and `dual` is still the default on main. #541's host run
(`major-single-541.md` section 9) shows GeMClean `dual` equals WSClean 3.7 `dual` on
R0's Q data (Gdf-Wd model 1.0000, H1) and GeMClean `single` equals WSClean `single`
and K (model 1.0003). So "acts like dual" is not a GeMClean departure: it is `dual`.
What was unexplained is why `dual` loses the flux. That is part 2.

## Answer, part 2: `dual` freezes the Högbom auto-mask after iteration 1's first minor loop

Read in radler as bundled in WSClean 3.7 (`wsclean_3.7.orig.tar.bz2`, sha256
`7b542b21…abe827`), `external/radler/cpp/radler.cc`:

- `Radler::SetAutoMaskMode(model_set, use_mask)` builds `auto_mask_` from the model's
  nonzero pixels only `if (auto_mask_.empty())`. Nothing clears it until
  `InitializeDeconvolutionAlgorithm`. The first build is final.
- In `dual` (anything but `kNormal`), after a phase-1 minor loop that stops at
  `-mgain` (`another_iteration_required`, mask not finished), `Perform` calls
  `SetAutoMaskMode(model_set, true)` for the continued loop. In major iteration 1
  that is the first use, so **the mask is the model after iteration 1's first minor
  loop**. With `-mgain 0.9` that loop stops at 10 % of the field's peak.
- In later phase-1 iterations the first minor loop runs unmasked (line 279,
  `SetAutoMaskMode(.., false)`), so fainter sources are found and cleaned to the
  auto-mask threshold (6σ). Their continued loops (line 357) and all of phase 2
  (cleaning to `-auto-threshold 0.5` σ) run inside the frozen mask, which holds only the sources
  above about 10 % of the peak. **Every source fainter than that keeps about 6σ of
  peak flux in the residual.**
- In `single` the first use is the start of phase 2, so the mask is every pixel
  cleaned in phase 1, and every found source is cleaned to 0.5σ.

This is the Högbom (and joined-channel Högbom) path only: for `-multiscale`,
`SetAutoMaskMode` calls `SetMultiscaleAutoMaskMode` and never uses `auto_mask_`
(line 132), and the multiscale masks keep tracking components.

GeMClean follows this exactly (`gemclean.rs` `run_masked` and `joined.rs`:
`auto_pixels` is built once, `if auto_pixels.is_none()`), which is why it matches
WSClean `dual` to 0.0002.

The signature is an **absolute** deficit per faint source of just under the 6σ auto-mask threshold (of
the phase-1 σ), the same at every flux, so a fractional loss that grows toward the faint end.

## Evidence

### R0s's own numbers (no new run)

- Plant, R (GeMClean `dual`): model ratio C at 1, 2, 4, 8, 16 mJy is 0.54, 0.76,
  0.88, 0.95, 0.97. Missing flux is 0.46, 0.48, 0.48, 0.42, 0.46 mJy: constant.
  R0's final residual σ is 69 µJy (`R0s/post/final-Q-K.json`), so 0.46 mJy is about
  6.7σ of the final σ. Phase-1 σ is higher than the final one (in the simulation
  below, 70 µJy against 67 µJy at the last phase-1 cycle); the run's own `mask.json`
  holds R's phase-1 σ and would pin this down (see the host check below).
- R0's field peak is 176 mJy (`final-Q-K.json`), so the frozen mask holds roughly
  the sources above 17.6 mJy. All planted sources (1-16 mJy) are below it.
- #541 host `srcsplit`: single minus dual is +0.040, +0.044, +0.054, +0.047 and
  +0.029 Jy over 103, 102, 102, 61 and 41 sources, which is 0.39, 0.43, 0.53, 0.77
  and 0.71 mJy per source: about 6σ per faint source, as predicted. The brightest bin
  mixes masked and unmasked sources.

### Simulation (this note; `results/dual-mask-430/`)

`examples/gemclean_bench_simulate.py`, 64 antennas, 1 h, 8 channels, 45 µJy
visibility noise, 1024² at 1.5″. Sky `sky.json`: one 176 mJy point (R0's peak), 40
plants at 1, 2, 4, 8, 16 mJy (8 each, as R0s 7.4) and 4 controls at 40 mJy, all on
pixel centres at least 45 px apart. R0's imaging shape: Briggs 0, `-mgain 0.9
-auto-mask 6 -auto-threshold 0.5`; P is one channel, J is `-channels-out 3
-join-channels -fit-spectral-pol 2` (R0's). `grow` is `dual` with a diagnostic
(`diag-grow-mask.patch`, not on this branch) that rebuilds the Högbom mask from the
model at every phase-1 continued loop and freezes it only in the iteration that
finishes the mask. Model flux in a 6 px disc over the truth, median per level:

| run | 1 mJy | 2 | 4 | 8 | 16 | 40 | 176 | model total (Jy) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P dual | **0.604** | **0.791** | **0.912** | **0.949** | **0.976** | 1.001 | 1.000 | 0.5681 |
| P single | 0.966 | 0.983 | 1.007 | 0.994 | 1.000 | 1.001 | 1.000 | 0.5831 |
| P grow | 0.965 | 0.981 | 1.008 | 0.994 | 1.000 | 1.001 | 1.000 | 0.5831 |
| J dual | **0.604** | **0.792** | **0.912** | **0.949** | **0.976** | 1.001 | 1.000 | 0.5681 |
| J single | 0.965 | 0.984 | 1.007 | 0.994 | 1.000 | 1.001 | 1.000 | 0.5831 |
| J grow | 0.964 | 0.982 | 1.008 | 0.994 | 1.000 | 1.001 | 1.000 | 0.5831 |
| R0s plant, R (GeMClean dual, real data) | 0.54 | 0.76 | 0.88 | 0.95 | 0.97 | | | |

- `dual` reproduces R0s's plant curve on a simulated sky with R0's peak and noise:
  missing flux 0.35-0.42 mJy at every level (about 6σ, σ 67-70 µJy).
- The 40 mJy controls and the 176 mJy source, above 10 % of the peak and so inside
  the frozen mask, are recovered in `dual`.
- Letting the mask grow (`grow`, still `dual`: same continued loops, same gains and
  thresholds) closes the deficit completely and gives `single`'s total model to
  0.1 mJy. The frozen mask is therefore the cause, not the continued loop, the gain
  or the threshold.
- Control `N` (`sky-nobright.json`: the same plants, no source above 16 mJy, so the
  frozen mask is cut at about 1.6 mJy): `dual` loses 0.40 mJy at 1 mJy (0.603) and
  nothing at 2-16 mJy (0.98-1.00). The deficit moves with the field's peak, as the
  mechanism says.

- `-mgain` test (added after review, `sky-mgain.json`: 176 mJy, 8 × 25 mJy, 8 × 2 mJy;
  `score-G.json`). The cut-off should sit at (1 − mgain) × peak: 17.6 mJy at 0.9,
  35 mJy at 0.8. Median model ratio, dual / single:

  | -mgain | 2 mJy | 25 mJy | 176 mJy |
  | --- | ---: | ---: | ---: |
  | 0.9 | 0.821 / 1.004 | 0.999 / 1.000 | 1.000 / 1.000 |
  | 0.8 | 0.821 / 0.996 | **0.986** / 1.000 | 1.000 / 1.000 |

  The 25 mJy sources are inside the frozen mask at 0.9 and outside it at 0.8, where
  they lose 0.35 mJy, the same absolute deficit as the 2 mJy ones. The cut-off moves
  with `-mgain` as the mechanism says.

Every run's `mask.json` and the scores (`score-{P,J,N}.json`) are in the folder.

## What this means

- **Cause of #430 arm R's 3-4 % miss: GeMClean ran WSClean 3.7's default `dual`
  mode, and in `dual` radler's Högbom auto-mask is frozen at the model after major
  iteration 1's first minor loop.** On R0's field (peak 176 mJy, `-mgain 0.9`) that
  mask holds only sources above about 18 mJy, so every fainter source keeps about 6σ
  of its flux in the residual. CARACal's WSClean 3.6 behaves as `single`
  (#541: single lands on K within 0.15 %; that 3.6 has no `dual` code path was not
  checked in its source here) and does not lose it. This is a radler behaviour that GeMClean reproduces on purpose; it is not
  a GeMClean bug.
- It looks unintended in radler: the comment on the empty check says the mask is
  generated from the model, and the `dual` path makes that happen far earlier than
  in `single`. Whether upstream intends it is not established here. It is worth
  reporting to radler (owner's call).
- `-major-iteration-mode single` (merged, #541) already gives K's flux on R0's data.
  Options for the owner: (a) arm R runs with `-major-iteration-mode single`, as Q does
  (amendment 7); (b) make `single` GeMClean's default (a default change, measured
  first); (c) a `dual` variant whose mask grows, as `grow` here. (c) would depart from
  WSClean 3.7 on purpose and needs its own proposal. No option is coded here.

## Host check (optional, not needed for the cause)

On nash, R0s's R final-image `*-mask.json` gives the phase-1 σ of each cycle; the
plant deficit should be about 5.5-6× that σ. `results/dual-mask-430/run.sh` with
`GEM=<gemclean built with diag-grow-mask.patch>` and mode `grow` on R's final MS and
argv should recover the plants as `single` does.
- Upstream report for radler: filed 2026-12-19 as [RD/radler#2](https://git.astron.nl/RD/radler/-/work_items/2) (first draft: [radler-upstream-draft.md](results/dual-mask-430/radler-upstream-draft.md)).
