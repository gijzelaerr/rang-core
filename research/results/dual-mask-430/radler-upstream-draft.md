# Upstream report for radler (sent 2026-12-19 as RD/radler#2, revised; this is the first draft)

**Title:** `dual` major-iteration mode freezes the Högbom auto-mask after the first minor loop of major iteration 1

In WSClean 3.7 (radler bundled in `wsclean_3.7.orig.tar.bz2`), with `-auto-mask` and the default
`-major-iteration-mode dual`, `Radler::Perform` calls `SetAutoMaskMode(model_set, true)` for the
continued loop already in major iteration 1, while the auto-mask is not finished (radler.cc ~357).
`SetAutoMaskMode` builds `auto_mask_` only `if (auto_mask_.empty())` (~135), so the mask becomes the
model after one minor loop, which with `-mgain 0.9` holds only sources above about 10 % of the peak.
Later phase-1 loops find fainter sources (unmasked first loop), but every continued loop and all of the
phase after the auto-mask threshold run inside that frozen mask. Sources below
(1 − mgain) × peak therefore keep just under `auto-mask` σ of their flux in the residual.

Reproducer: point sources of 1-16 mJy beside a 176 mJy source, `-weight briggs 0 -mgain 0.9
-auto-mask 6 -auto-threshold 0.5`; `dual` recovers 0.60/0.79/0.91/0.95/0.98 of the flux, `single`
0.97-1.00; with `-mgain 0.8` a 25 mJy source drops from 1.00 to 0.99. On a MeerKAT L-band field the
`dual` model holds 11 % less flux than `single` / WSClean 3.6. Multiscale is not affected (it tracks
its own masks). Rebuilding the mask until the auto-mask threshold is reached removes the effect.

Is the early freeze intended? If not, building `auto_mask_` only once the auto-mask is finished (or
growing it during phase 1) would match `kNormal`'s mask.
