# Spectral-line memory: imcontsub and smooth_clip (#547)

Frozen 2026-12-16, before the code. Engineering, no change to results.

## Change

1. `line_imcontsub.subtract` fits the cube in pixel blocks: each block of
   pixels (the same blocks `fit_spectra` already solves in, in the same
   (ra, dec) order, with the knot jitter still drawn for every pixel at
   once from one generator) is gathered from the cube, fitted and written
   into the float32 (the cube's dtype) continuum and line outputs. The
   cube stays in its own dtype; it is read once.
2. `smooth_clip`'s spectral boxcar (`smooth_z`) transposes, smooths and
   writes back a bounded wave of pixels at a time instead of the whole cube.

## Rule

Pass when, for every case below, the output bytes equal main's
(SHA-256 of the FITS data, and of the mask and per-kernel records for
smooth_clip), and peak resident memory (ru_maxrss of a fresh process)
drops. Fail otherwise; a failed byte check is not shipped.

Cases: imcontsub on a 256 x 256 x 512 float32 cube with a line mask, with
and without jitter, ascending and descending frequency, `fit_tol` 0 and 20;
the existing tests of both modules. smooth_clip on the same cube with
kernels_xy [0, 3], kernels_z [0, 3, 9], replacement on.

Not in this change: the banded B-spline solve and float64 accumulation in
`boxcar_1d`, which change rounding and each need their own note.

## Results (2026-12-16)

[main.jsonl](results/line-memory-547/main.jsonl) (main 01c4cadb) and
[branch.jsonl](results/line-memory-547/branch.jsonl), from
`results/line-memory-547/run.sh`, each case in a fresh process on the cloud
container (4 cores). The 256 x 256 x 512 float32 cube is 128 MiB.

| case | output SHA-256 main = branch | peak RSS main | peak RSS branch | seconds main / branch |
| --- | --- | ---: | ---: | ---: |
| imcontsub, jitter, ascending | yes (cont and line) | 2075 MiB | 816 MiB | 35.6 / 39.6 |
| imcontsub, no jitter | yes | 2070 MiB | 809 MiB | 38.8 / 42.3 |
| imcontsub, descending frequency | yes | 2075 MiB | 812 MiB | 40.8 / 46.4 |
| imcontsub, `fit_tol` 20 | yes (skipped 1 = 1) | 2074 MiB | 814 MiB | 38.3 / 43.4 |
| smooth_clip, 6 kernel pairs | yes (mask and records) | 480 MiB | 438 MiB | 2.3 / 2.5 |

**Pass** by the rule: every output is byte-identical and peak memory drops,
by 2.5x for imcontsub (about 16x the cube's bytes down to 6x, of which
about 1.5x is the interpreter and astropy). The existing tests of both
modules pass, and `smooth_z_waves_are_byte_identical` checks waves of 1 to
100 pixels against one wave.

Cost: imcontsub is 5 to 14 % slower. Gathering and scattering each block
through the cube's stride costs about 2.6 s of the 40 s (measured alone),
where main paid for one transposed copy; the rest is run-to-run spread.
smooth_clip saves one cube (the 64 MiB wave stays), so its gain grows with
the cube.
