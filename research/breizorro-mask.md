# breizorro's clean mask inside rang (2026-12-05)

Engineering, not a science claim: no proposal note, no frozen tolerance. The
check is identity with breizorro on the same input. Owner request, 2026-12-05
("absorb the breizorro source code into rang and improve it"), after Landman's
advice on the ESO 137-006 showcase ("use a mask for clean-like algorithms
before you do selfcal. Try breizorro").

## What is in rang

- `rang.mask` (`python/rang/mask.py`): breizorro 0.2.0's mask
  (`breizorro/breizorro.py`), its steps in its order. The noise map is minus
  the minimum over a `boxsize` box scaled to a standard deviation (DDFacet's
  minimum filter, as breizorro's comment names it), no lower than its own
  median; the mask is the pixels above `threshold` times it, the border row
  and column cleared; then merge, subtract, island numbering, removal and
  extraction, minimum size, binary, invert, dilate (a disc), erode, fill holes.
- `rang-core mask IMAGE [-o MASK]` with breizorro's option names.
- `selfcal.cleanmask_method: breizorro` (CARACal's name, refused until now):
  from image 2 on, the mask is made from the restored image before it (the MFS
  image when there is one) at `selfcal.cleanmask_thr` (6.5 when not given),
  with `cleanmask_boxsize` (50), `cleanmask_dilate` (0) and
  `cleanmask_fill_holes` (false), written as `breizorro-mask.fits` in the
  image's directory and recorded in the stage summary. Image 1 has no image
  before it: `breizorro` there is refused, and takes `wsclean`, `none` or a
  FITS mask (one made by `rang-core mask` from an earlier image, for example).
  Since issue #127, image 1 takes it from the `image` stage's image when that
  stage runs before selfcal in the same run (and no other stage wrote the MS
  after it); a configuration convenience with no quality claim (a 6.5 sigma
  mask before selfcal read worse on ESO 137-006, `eso137-masked-rerun.md`).

## Measured

Host glacier, 2026-12-05, single runs, not under the lock (seconds each).
Input: the showcase's DI-only round-1 MFS image
(`D:/rang/outputs/20261205-eso137-showcase/lband/run/selfcal/ESO137-001/round-1/image-MFS-image.fits`,
4800², float32). Oracle: breizorro 0.2.0 from public PyPI in its own venv
(Python 3.12, scipy 1.18.1, numpy 2.5.5). Wall time of the whole call:
breizorro's process (imports included) against `rang.mask.mask_file` in a
running interpreter, so the ratio flatters rang by breizorro's start-up.

| Options | Masked pixels | Same pixels | breizorro (s) | rang (s) |
| --- | --- | --- | --- | --- |
| defaults (`-t 6.5 -b 50`) | 154,257 | yes | 4.6 | 1.6 |
| `--dilate 2 --fill-holes` | 251,388 | yes | 5.6 | 2.8 |
| `-t 5 -b 31 --minimum-size 9 --dilate 3 --erode 1` | 467,483 | yes | 5.5 | 3.2 |
| `--number-islands --remove-islands 1,2,3` | 154,204 | yes (island numbers too) | 5.0 | 2.1 |

Median noise 1.9125947749986066e-05 Jy/beam from both. Each kernel also equals
the scipy call breizorro makes (`minimum_filter`, `label`, `binary_dilation`
with a disc, `binary_erosion`, `binary_fill_holes`) on random images of three
shapes and four fill fractions (`tests/test_mask.py`, skipped without scipy).

Not measured: any effect on image quality (that is the showcase rerun's
question, research/eso137-showcase.md), images with blanked pixels against
breizorro, cubes, sizes above 4800².

## Differences from breizorro

- NumPy and astropy only (both already rang's dependencies): no scipy,
  regions, scabha, omegaconf; no upper Python version (breizorro 0.2.0 needs
  Python below 3.13 and names Linux only).
- Linear-time kernels: a van Herk running minimum, run-length connected
  components with union-find, the disc dilation as row runs.
- Blanked (NaN) pixels are never masked and count as zero in the noise map.
- The output is one float32 plane with the image's header, not a copy of the
  input cube with a plane overwritten.
- `--minimum-size N` keeps islands of at least N pixels. That is what
  breizorro does; its help says "fewer than or equal".
- Errors are exceptions with a message (breizorro raises strings in places).
- Not ported: region files for merge and subtract, `--outregion`, the
  catalogue (`--outcatalog`), the GUI, `--sum-peak`. `--savenoise` is.

## Licence

breizorro's metadata says "GNU GPL v3" (Ian Heywood & RATT); its sources carry
no notice and are silent on later versions. `rang/mask.py` follows
`breizorro.py` step by step and carries `GPL-3.0-or-later` like rang's other
files derived from GPL code, with a notice in `THIRD-PARTY-NOTICES.txt`.
rang-core as distributed is GPL-3.0-only, so nothing changes for the package.
It adds one file (about 150 derived lines) to what an MIT relicensing would
have to rewrite or move (research/mit-relicense-audit.md); a rewrite from the
method's description alone would be small. DDFacet's licence was not read
here; breizorro's comment is the only source for that origin.

## For the coordinator

- Branch `breizorro-mask` from main `f23dc7a5`: `python/rang/mask.py`,
  `rang-core mask`, `selfcal.cleanmask_method: breizorro` with three new
  selfcal keys, `tests/test_mask.py`, register rows, the notice, the changelog.
- Behaviour change: `cleanmask_method: breizorro` is no longer refused except
  for image 1; `cleanmask_thr` is now also read for breizorro images. Runs
  that do not use them are unchanged (no code path touched without the method).
- Owner call: whether the GPL header is acceptable on the MIT route, or the
  module should be rewritten clean-room (my estimate: under a day).
- Not done: an MCP tool for `mask`; a mask for image 1 inside selfcal (a
  shallow first image, then the mask) so that no earlier image is needed.
