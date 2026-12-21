# Imaging: weighting, gridding and the replay

## Imaging weights

`snel.core_weights` ports WSClean 3.6's natural, uniform and Briggs
weighting: a weight grid of the padded image size over half the uv plane,
WSClean's rank filter (3.0 over 16 cells) and nearest-cell lookup, plus its
Stokes I formation from XX and YY. On all 19 oracle runs the weights are
bit-identical to the ones WSClean stored ({gh}`research/core-b-weighting.md`).
The defaults are snelkat's imaging settings: 512 pixels of 8 arcsec, padding
1.2. Briggs robustness trades sensitivity (natural, robust 2) against
resolution and sidelobes (uniform, robust −2); tutorial 4 sweeps it.

## Gridding

Two gridders turn weighted visibilities into a dirty image and its PSF.

**W-stacking** (`snel.core_grid`) ports WSClean 3.6-1's `WStackingGridder`
inversion path with its Measurement Set reader conventions. It matches
WSClean's dirty images and PSFs to at most 6.1e-7 of the peak on all fifteen
archived jobs, once WSClean's default image padding is modelled
({gh}`research/core-c-gridder.md`).

**The exact wgridder** (`snel.core_wgridder`) ports ducc0 0.42.0's wgridder
(Arras et al. 2021): `vis2dirty` and `dirty2vis`, f32 and f64, the
exponential-of-semicircle kernel and w-planes, with the kernel chosen by
ducc0's cost model for one thread so results are bit-identical at any thread
count. It agrees with ducc0 to 1e-12 to 1e-14 of the peak away from the
field edge and is adjoint to 4e-13. The 19 % difference between the
w-stacking image and a direct Fourier transform turned out to be aliasing of
WSClean's Kaiser–Bessel kernel at padding 1.2, not a defect
({gh}`research/df1-wgridder.md`). After DF2a it took 1.06–1.07 times ducc0's time
on a whole-array input on a WSL 2 workstation, more on small ones ({gh}`research/df2-wgridder-speed.md`). It is bound in the
extension `snel._core` (`snel.core_wgridder`) like every other kernel, so it
needs no Rust compiler.

Both use the direct Fourier transform's sign and axis conventions documented
in the module docstrings, and `fits_image`/`write_fits` give WSClean's FITS
orientation.

## The imaging replay

`snel.core_imaging` reruns the fifteen archived dirty inversions of the
imaging track with the core's weights, w-stacking gridder and Measurement Set
reader instead of WSClean, and recomputes the archived template fits,
response fractions and closures with the unedited audit algebra. Pixels
agree within 6.1e-7 of the peak and template fluxes within 1.4e-7
({gh}`research/core-i-imaging-replay.md`). `snel research imaging replay` runs it.

## Deconvolution

GeMClean is snelkat's deconvolver: `gemclean` takes a Measurement Set to FITS
with WSClean-style options (Högbom minor cycles with the exact image-domain
value at each step, major cycles in the visibilities, multiscale, automatic
masks, Stokes IQUV), and `snel image` runs it from a configuration
({gh}`research/gemclean.md`, {gh}`research/g8-wheel.md`). Each minor cycle
ends by a measured stop rule with a floor, `-stale-floor 0.01` by default
({gh}`research/stale-floor.md`). Against WSClean built for the same CPU, on one
Windows desktop with WSL 2 (a rerun on nash, Linux, is planned after 0.7.0), it
was faster on 16 threads, not always on one; with the current defaults it uses
2.0-2.4 times WSClean's memory on the real pilot at 512 channels
({gh}`research/gemclean-speed.md`, {gh}`research/g7-defaults.md`). The CLEAN study
({doc}`../research/index`, {gh}`research/clean-theory.md`) implements Högbom
and Clark iterations in `core/src/clean.rs` to measure what can and cannot
be proven about them. Notebook I7 ({doc}`../tutorials/notebooks/i7-imaging-and-deconvolution`)
runs Högbom's loop by hand and then GeMClean on A1 small.
