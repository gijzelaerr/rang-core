# GeMClean against WSClean 3.7 in `dual` mode: the remaining gap (#541)

2026-12-16. Diagnosis, engineering parity. The diagnostic switch below became
the opt-in `-radler-residual` (amendment 1).

## Question

With `-fast-subminor`, GeMClean matches WSClean 3.7 `single` to 0-1 pixels of
model support (research/major-single-541.md). In `dual` it was still 55/66
pixels apart on run P and 50/61 on run J, and it took one more major cycle
(5 against 4). That note named the likely cause but did not test it: radler's
residual after a minor loop. What causes the gap?

## The mechanism (radler, WSClean 3.7)

`GenericClean::ExecuteMajorIteration` runs one sub-minor loop. It then calls
`SubMinorLoop::CorrectResidualDirty` to update the residual images:
- the loop's model is convolved with the **image-sized `n × n` PSF**, so
  offsets beyond ±n/2 are dropped;
- the convolution is an FFT product on a grid padded to `ceil(1.1 n)`, so it
  is **circular**: sidelobes past the padded edge wrap back into the image.

In `single` mode that residual is thrown away: the next major cycle grids a
fresh one. In `dual` mode, `Radler::Perform` starts the continued loop inside
the automatic mask from that approximate residual (radler.cc, the
`kNormal` check before `ExecuteMajorIteration(..., continued_loop_gain)`).
GeMClean starts it from the exact residual: the model convolved with the full
`2n` PSF, with no wrap.

## Test

`RANG_GEMCLEAN_RADLER_RESIDUAL=1` (branch dual-gap-541) replaces GeMClean's
residual at the start of the continued loop with radler's. This applies to
Högbom (`gemclean.rs`) and joined channels (`joined.rs`). `=window` keeps the
`n × n` window but does not wrap. The test
`radler_convolve_is_the_windowed_circular_sum` checks the convolution
against a direct windowed, wrapped sum. Runs P and J are from the #541 cut
(`run.sh`, the H6 field), with `-fast-subminor`.

| run | GeMClean residual | G-only / W-only support px | major cycles G / W | model flux G − W |
|---|---|---|---|---|
| P | exact (as merged) | 55 / 66 | 5 / 4 | +0.04 mJy |
| P | `n × n` window, no wrap | 25 / 41 | 5 / 4 | +0.19 mJy |
| P | radler's (window + wrap) | **2 / 3** | **4 / 4** | +0.02 mJy |
| J | exact (as merged) | 50 / 61 | 5 / 4 | +0.04 mJy |
| J | `n × n` window, no wrap | 25 / 32 | 4 / 4 | +0.25 mJy |
| J | radler's (window + wrap) | **0 / 1** | **4 / 4** | +0.15 mJy |

The per-aperture model flux on P (`apertures-P.txt`, the 203 apertures of
the #541 F2 test) changes as follows. Exact residual: G/W − 1 p5/p95
−0.10 %/+0.11 %, worst 1.3 %. Radler's residual: 0.000 %/0.000 %, worst
0.07 %.

## Cause

The dual-mode gap comes from radler's approximate residual at the start of
the continued loop. Both parts of the approximation contribute: the
`n × n` window alone closes about half of the gap, and the window with the
circular 1.1× grid closes all of it. GeMClean's own residual there is the
exact one. So the gap is a WSClean approximation, not a GeMClean error.
With the emulation, GeMClean `dual` matches WSClean 3.7 `dual` as closely as
`single` already did.

## What it means

- For CARACal parity (#430 arm R), a GeMClean option that reproduces radler's
  residual would close the last pixel-level difference in `dual`. Making that
  option is an owner decision, because it makes GeMClean less exact on
  purpose. The switch on this branch is a diagnostic, not that option.
- The effect on flux is small: model flux moves by under 0.3 mJy of 5.6 Jy,
  and apertures move by at most about 1 %. It does not explain R0's 11 %
  (#430). That needs the host run.

Files: research/results/dual-gap-541 (`compare.py`, `compare.txt`,
`apertures-P.txt`, `run.sh`). The runs were made in the cloud (`/home/user/r541`)
with the WSClean 3.7 oracle built there.

## Amendment 1 (2026-12-16, owner decision, before the option's code): an opt-in option

Gijs (15:13 UTC) decided: add the WSClean-matching residual as an opt-in
option for comparisons; the default stays exact.

- **gemclean `-radler-residual`**, off by default. In `dual` mode, the
  continued loop inside the automatic mask starts from radler's residual
  (the minor loop's model convolved with the `n × n` PSF window, circularly
  on a `ceil(1.1 n)` grid), as WSClean 3.7 does. It applies to Högbom and
  joined channels/polarisations, the paths measured above.
- Refused where it would do nothing or is not measured: without
  `-auto-mask`/`-abs-auto-mask`, with `-major-iteration-mode single`, and with
  `-multiscale` (radler's multiscale loop corrects its residual in its own
  way; not measured here).
- The diagnostic environment variable `RANG_GEMCLEAN_RADLER_RESIDUAL` is
  removed; the option replaces it.
- **Checks, decided now:** without the option, P and J are byte-identical to
  main (every FITS file and `mask.json`); with it, P and J reproduce this
  note's table (2/3 and 0/1 support pixels, 4 cycles); unit tests for the
  convolution and the refusals. It is a comparison option, not proposed as a
  default.

### Amendment 1 result (2026-12-16)

`-radler-residual` built (Högbom and joined). Without it, P and J with
`-fast-subminor` give every FITS file and `mask.json` byte for byte as main
3fde2626 (`img-report.json` differs only in paths and timings). With it, P is
2/3 support pixels from WSClean and J 0/1, both in 4 major cycles, as the table
above. The `window` variant of the diagnostic is not kept.
