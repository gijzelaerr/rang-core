# Line regrid grid aligned to the mean Doppler factor (issue #539)

Status: **frozen 2026-12-16, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

[gridder-doppler-226.md](gridder-doppler-226.md) section 5 found that a
nearest regrid (L6, `line regrid --interpolation nearest`) onto the grid
`line_regrid.common_grid` gives (CARACal's `changrid: auto`) moves a line's
centroid by about half the track's Doppler drift: 0.33 km/s with 26.123 kHz
channels on a simulated 8 h track. The cause, shown there: the grid's first
channel is placed at `freq[0] × k_max + step`, so every row's frame offset
from the output centre lies in [−drift, 0] and the profile moves by the
track mean of the offset. A grid placed at `freq[0] × k_mean` plus whole
steps makes the mean offset zero by construction. The question is whether
that removes the bias without any other cost.

## 2. Change

`line.doppler.changrid: auto-mean` (the existing key; `auto` stays the
default and is unchanged byte for byte), and `common_grid(..., align=)` with
`"extreme"` (default, today's) or `"mean"`:

- k_mean is the mean factor over the selected rows; the step is the widest
  input width × k_mean (in place of × k_max, so the grid stays aligned
  across the band);
- the first channel is `freq[0] × k_mean + m × step` with m the smallest
  whole number that puts it at or above today's first channel
  (`freq[0] × k_max + width × k_max`, one channel inside every row's band);
  the last is the largest such channel at or below today's last
  (`freq[-1] × k_min − width × k_max`); a descending band is the same
  mirrored.
- `rang-core line doppler-factors --align mean` prints that grid for
  gemclean's `-doppler-grid`.

## 3. Check (rule frozen here)

The #226 simulation (`research/results/gridder-doppler-226/sim226.py`
functions, unchanged), equal widths only (ratio 1): channel width 26.123
and 3.265 kHz × line FWHM 3 and 10 output channels, 4 cases. The line is
placed 0.3 channel off a channel centre of today's grid, as in #226. Arms,
each on its own grid with the truth computed on that grid:

- A: nearest regrid onto `common_grid` (today's), then `gemclean
  -channels-out N`, dirty, natural weights;
- M: nearest regrid onto `common_grid(align="mean")`, the same imaging;
- L: linear regrid onto today's grid (reference only).

Metrics as #226 (E_prof, centroid and width error in km/s against the truth
on the arm's own grid; noise-only MS: mean per-channel rms and adjacent
correlation).

**Pass** if all of:

1. in both 26.123 kHz cases M's centroid error is at most 0.05 km/s;
2. in every case M's centroid error is at most A's + 0.01 km/s, its E_prof
   at most 1.1 × A's, its mean noise within 2 % of A's and its adjacent
   correlation at most A's + 0.05;
3. with `changrid: auto` the line stage's regridded MS is byte-identical to
   today's (test).

Otherwise **fail**: the option is not for merge without a new cause.

## 4. What this does not show

One simulated track and declination with a factor model shared by truth and
arms; real data, several fields (each field's grid is its own), and the
WSClean imaging chain are left to a host. Parity with CARACal/CASA stays
the default.

## 5. Results

(none yet)
