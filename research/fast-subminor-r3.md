# `-fast-subminor` on the held-out L-band field (#430 R3)

2026-12-23. **Frozen plan, before any run with the option on R3.** Owner Claude
(glacier); reviewer Codex. This is a second dataset for a possible change of
default; it decides no default. The default, and #633 arm C, are Gijs's.

## Why

[#633 step 1](compact-subminor-633.md) on R0s image 1 (nash, main `000d234f`):
`-fast-subminor` (F) cut deconvolution CPU to 0.144x and whole-image CPU to
0.527x of R, with every T2 image bound against WSClean 3.7 met (model flux
1.00028, restored-difference rms 0.024 σ_W). That is one image of one field.
R3 is the held-out L-band block of [caracal-compare-430](caracal-compare-430.md)
(capture block 1743335366, WD40 field, Amendment 4 there), the paper's held-out
row. Its selfcal imaging ([rang-selfcal-r3.yaml](results/caracal-compare-430/rang-selfcal-r3.yaml))
is Högbom, `mgain 0.9`, `-major-iteration-mode single`, as R0s, so the option
applies (core/src/gemclean/cli.rs refuses it only with `-multiscale` or without
`-mgain`/`-minor-to-threshold`).

## Arms

All on nash, exclusive lock, one process at a time, inputs copied into this
plan's own run root.

- **R**: snelkat 0.7.0 as released, `rang-selfcal-r3.yaml` unchanged (the
  #430 R arm).
- **RF**: R plus `-fast-subminor` appended to `image.extra_args`, same build.
- **Q(3.8)**: #430's Q arm (QuartiCal + WSClean) with WSClean 3.8 from the
  SIF of [g7-nash §10](g7-nash.md) (SHA-256 recorded there).
- **Q(3.7)**: only if the 3.8 check (g7-nash §10.1–10.2) shows WSClean 3.7 and
  3.8 give different images or ratios on R0s; then the same reading is repeated
  against it.

One run per arm for the image bounds (the pipeline is deterministic at fixed
thread count; the R arm is checked byte-identical against #430's archived R3 R
products where they exist). Then R, RF in the order R RF, RF R, R RF for cost.

## Frozen bounds

RF must meet all of these on R3's final image:

1. **The five #430 image bounds** (Table 4's), read by
   [bounds.py](results/caracal-compare-430/bounds.py) `read` with R3's frozen
   `bounds.json`, RF against Q(3.8): q1_f, q2, flux_m1, flux_bdsf, imgdiff.
2. **The six T2 bounds** of [#633 §4.2](compact-subminor-633.md) against the
   Q(3.8) WSClean image: mask-finishing iteration equal, major cycles within
   one, total model flux within 1 %, restored-difference rms ≤ 0.10 σ_W within
   0.95°, σ and restored peak within 1 %.

The same readings are reported for R against Q(3.8), and for RF against R.

## Cost (reported, not gated)

Deconvolution CPU, whole-image CPU, selfcal-chain CPU, wall and peak RSS,
RF/R medians and ranges over the three pairs, and against Q(3.8); resyncs by
cause and full rebuilds from the run reports.

## Decision

- **Pass**: RF meets every bound in 1 and 2. Recorded as the second dataset
  for `-fast-subminor`; the default question goes to Gijs with both datasets.
- **Fail**: any bound missed. Recorded here with the measures; the option stays
  off and the default question does not go forward on this evidence.
- A failed or non-finite run is a fail, not a rerun. Anything missing is
  "not decided".

## Order

After the WSClean 3.8 check and the private test now queued on nash. Results,
run root, commands and hashes are appended below under a dated heading.
