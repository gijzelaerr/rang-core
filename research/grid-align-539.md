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

**Run** (2026-12-16, cloud container; branch `grid-align-539`):
`research/results/grid-align-539/sim539.py` (the #226 harness), per case
`case-*.json`, scores `score.json`. The barycentric factor spans
1.0000359-1.0000382 (mean 1.0000371): a drift of 0.13 channel at
26.123 kHz and 1.02 channels at 3.265 kHz. Noiseless E_prof; centroid
error (km/s); noise mean rms, adjacent correlation:

| case | A (extreme) | M (mean) | R (rms, post hoc) | L (linear) |
| --- | --- | --- | --- | --- |
| 26.1 kHz, FWHM 3 | 0.0191; 0.345 | 0.0002; 0.000 | = M | 0.0078; 0.010 |
| 26.1 kHz, FWHM 10 | 0.0057; 0.344 | 0.00002; 0.000 | = M | 0.0008; 0.001 |
| 3.27 kHz, FWHM 3 | 0.0099; 0.002 | 0.0135; 0.000 | 0.0099; 0.001 | 0.0200; 0.001 |
| 3.27 kHz, FWHM 10 | 0.0009; 0.001 | 0.0013; 0.001 | 0.0009; 0.000 | 0.0019; 0.000 |

Noise: M and R within 0.4 % of A's mean rms in every case, adjacent
correlation −0.015 to −0.013 against A's −0.020 to −0.013 (L: −6 to −17 %
rms, +0.05 to +0.20 correlation).

**Frozen rule: fail.** Criterion 1 passes (M's centroid error 0.000 km/s
in both 26.1 kHz cases, against 0.345), criterion 2 fails: in both
3.265 kHz cases M's E_prof is 1.36 × and 1.37 × A's (width error
0.023 against 0.017 km/s at FWHM 3).

**Cause (shown).** A nearest channel's samples sit at the rows' frame
offsets folded into ±½ channel. The diurnal Doppler term goes as the sine
of the hour angle, so a track dwells at the ends of its factor range. At
3.265 kHz the drift is 1.02 channels: aligned at the extreme factor, both
ends fold to near the channel centre (offsets −1.02 and 0), so the samples
bunch at the centre; aligned at the mean, both ends fold to ±0.51, the
channel edges, so the samples bunch at the edges and the effective channel
response is wider. The mean is the least-squares alignment only when the
drift is under about half a channel; in general the alignment that keeps
the samples closest to the centres minimises the mean squared folded
offset.

**Post hoc (labelled; not a claim):** R, `common_grid(align="rms")`, places
the grid at the mean factor shifted by the fraction of a channel that
minimises the rows' mean squared folded offset at mid-band. On the same
four cases R equals M at 26.1 kHz (the minimiser is the mean there) and A
at 3.265 kHz (E_prof 0.0099 and 0.0009, centroid 0.001 km/s or less), and
passes criteria 1 and 2. Fresh cases would be needed for a claim: an
amendment (other declinations and track lengths, so the drift takes other
fractions of a channel, same criteria with R in place of M) waits for the
owner's OK. Until then the branch is not for merge; `auto` is unchanged.
