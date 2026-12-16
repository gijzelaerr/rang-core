# Doppler correction in the gridder (issue #226)

Status: **frozen 2026-12-16, before any code or run.** Sections 1-4 are not
edited after this commit; results go in section 5.

## 1. Question

ra-ng's spectral-line chain puts the data in a barycentric or LSRK frame by
resampling the MS (L6, `rang-core line regrid`, CASA `mstransform` regridms):
for each row and output channel the nearest input channel (CARACal's choice)
or a linear interpolation between two (CASA's default), into a new MS that
is then imaged. The Doppler shift drifts over a track (Earth rotation,
about ±0.4 km/s at MeerKAT, plus the orbit's slow change), so the nearest
pick steps by up to half a channel during a track, and linear interpolation
smooths the spectrum and correlates the noise of adjacent channels. tclean
instead maps each input channel to an output channel as it grids.

The question (candidate Q2 of [spectral-line-scope.md](spectral-line-scope.md)
section 7) is whether gridding each visibility at its own frame frequency,
with no resampled MS, gives a line profile (centroid, width, shape) closer to
the truth and per-channel noise no worse than the L6 + imaging path. The
scope note already expects that the gain may be below the noise at 26 kHz
channels.

## 2. Change

A GeMClean option set, off unless `-doppler-factors` is given (without it
nothing in the read, split or output changes):

- `rang-core line doppler-factors MS OUT [--outframe BARY|LSRK]` writes a
  sidecar with the frame factor k = f_frame / f_topo of every MS row
  (`rang.line_regrid.row_factors`, the factors L6 uses: astropy's
  barycentric correction plus the Sun's LSRK motion for LSRK) and prints the
  common output grid L6 would choose (`line_regrid.common_grid`).
- `gemclean -doppler-factors FILE -doppler-grid START WIDTH N
  [-doppler-mode bin|split]`: N output channels in the frame, channel j
  centred at START + j × WIDTH (Hz). Each unflagged visibility (row r, input
  channel c at f_c) has frame frequency f_c × k_r and position
  x = (f_c k_r − START) / WIDTH:
  - `bin` (default; tclean's on-the-fly channel map): the visibility goes,
    whole, to output channel round(x) if that is in 0..N;
  - `split`: its weight is shared between channels floor(x) and floor(x)+1
    as (1 − t, t), t = x − floor(x) (the adjoint of linear interpolation).
  Each visibility keeps its exact topocentric uv coordinates (uvw × f_c / c);
  imaging weights (MF or per channel) are formed on these entries as on any
  others. Images, FITS cards (band edges from the frame grid, SPECSYS
  BARYCENT or LSRK) and the JSON report follow `-channels-out N`.
- Refused with the option: several MS, an MSv4 store, several polarisations,
  `-channel-range`, `-average-channels`, `-channels-out`, `-reorder`,
  `-start-model`, and the model column update (pass
  `-no-update-model-required`). The cost is memory: one entry (uvw, value,
  weight) per visibility, about three times the Stokes I read.

## 3. Check (rule frozen here)

**Plumbing P0** (must pass before any result below counts): with every
factor 1 and the grid equal to the input channels, `bin` and `split` give
dirty images equal to plain `gemclean -channels-out N` on the same data
within 1e-6 of the peak.

**Simulation.** A synthetic MeerKAT-like MS (16 antennas of the MeerKAT
layout, 8 h track at 60 s, Dec −30°, phase centre transiting mid-track), a
point source 0.2° from the phase centre with no continuum and a Gaussian HI
line in the barycentric frame. The line is placed 0.3 output channel off a
channel centre. The visibility of input channel c in row r is the profile
averaged over that channel's topocentric box (erf), times the source's phase.
Factors from `row_factors` (BARY). Dirty images, 128 px,
`-wgridder-accuracy 1e-6`, natural weighting; spectrum read at the source
pixel.

Cases: channel width w = 26.123 kHz (4k L) and 3.265 kHz (32k L) ×
line FWHM 3 and 10 output channels × output width = w and 2w; 8 cases.
Input band: 96 input channels, topocentric, centred on the line's
topocentric frequency at mid-track; the output grid is the common grid of
`line_regrid.common_grid` cut to the channels inside every row's band.

Arms:

- A: `line regrid --interpolation nearest` (CARACal) onto the common grid,
  then `gemclean -channels-out N`. For output width 2w (L6 refuses ratios
  above 1.5) the input is first averaged in pairs of channels (topocentric,
  as CARACal's `chanaverage`), then regridded nearest.
- A_lin: the same with `--interpolation linear` (output width w only).
- B: `gemclean -doppler-mode bin` on the original MS, same grid.
- C: `gemclean -doppler-mode split`, same grid.

Truth per output channel: the profile averaged over the channel's frame box.
Over the channels where the truth is above 1 % of its peak:

- E_prof = rms(S − S_true) / max(S_true);
- centroid error |Σv S / Σ S − Σv S_true / Σ S_true| and width error of the
  second moment, in km/s.

Noise: the same MS with noise only (complex Gaussian, unit σ per
visibility, seed 226), each arm imaged; per channel the image rms over the
inner 64 × 64 px. Reported: mean rms, channel-to-channel spread of the rms
(std / mean) and the mean correlation of adjacent channels' noise images.

Wall time and bytes written per arm are reported, not judged.

**Outcomes:**

1. **Gain:** in at least one 32k case B or C has E_prof ≤ 0.5 × A's; in no
   case has the chosen mode E_prof more than 1.1 × A's; its mean noise is
   at most 1.02 × A's and its adjacent-channel correlation at most A's + 0.05
   in every case. The option is recommended for the line chain (still off
   by default; a real-data read decides any default).
2. **Parity:** not 1, and B's E_prof is within 0.9-1.1 × A's and its mean
   noise within 2 % of A's in every case: no science claim; the option is an
   engineering path (no resampled MS written).
3. **Worse:** anything else. Not for merge as an option without a cause.

## 4. What this does not show

Simulated data with an exact factor model shared by truth and arms: the
astropy factor's own error, real RFI, the chain's continuum subtraction and
WSClean's imaging are not exercised. A real-data comparison against the
L6 + WSClean cube is left to a host.

## 5. Results

**Erratum, 2026-12-16, before any run.** Section 3 labels the two channel
widths wrongly: 26.123 kHz is MeerKAT's 32k wide L-band channel (856 MHz /
32768) and 3.265 kHz the 32k narrow-band channel (107 MHz / 32768); there is
no 4k case. The numbers are the frozen ones and are kept. Outcome 1's "at
least one 32k case" was written for the narrow channels and is read as "at
least one 3.265 kHz case"; the scope note's "gain may be below the noise at
26 kHz channels" is the 26.123 kHz cases.

**Run** (2026-12-16, cloud container, 4 cores; branch `gridder-doppler-226`,
extension built from it): `research/results/gridder-doppler-226/sim226.py`;
per case `case-*.json` (truth, spectra at the source pixel, noise numbers),
scores in `score.json` (frozen protocol) and `score-aligned.json` (post hoc,
below), P0 in `p0.json`. 16 antennas (m000-m015), 481 dumps, 57 720 rows;
the barycentric factor spans 1.0000359-1.0000382 over the track, a drift of
3.3 kHz (0.69 km/s): about one 3.265 kHz channel and 0.13 of a 26.123 kHz
channel. The source sits on pixel (106, 22), 42 px from the centre on each
axis as placed.

**P0: pass.** `bin` and `split` with unit factors equal plain
`-channels-out 96` exactly (difference 0 of the peak).

**Frozen protocol: outcome 1 by the rule** (B, `bin`). Noiseless, per case
(E_prof; centroid error, km/s; noise: mean rms, adjacent correlation):

| case | A nearest | B bin | C split | A_lin |
| --- | --- | --- | --- | --- |
| 26.1 kHz, FWHM 3, ratio 1 | 0.0186; 0.336 | = A | 0.0076; 0.010 | = C |
| 26.1 kHz, FWHM 10, ratio 1 | 0.0056; 0.335 | = A | 0.0007; 0.001 | = C |
| 3.27 kHz, FWHM 3, ratio 1 | 0.0099; 0.002 | = A | 0.0200; 0.001 | = C |
| 3.27 kHz, FWHM 10, ratio 1 | 0.0009; 0.001 | = A | 0.0019; 0.000 | = C |
| 26.1 kHz, FWHM 3, ratio 2 | 0.1333; 4.80 | 0.0093; 0.336 | 0.0168; 0.014 | - |
| 26.1 kHz, FWHM 10, ratio 2 | 0.0402; 4.82 | 0.0028; 0.335 | 0.0016; 0.001 | - |
| 3.27 kHz, FWHM 3, ratio 2 | 0.0717; 0.324 | 0.0025; 0.002 | 0.0146; 0.002 | - |
| 3.27 kHz, FWHM 10, ratio 2 | 0.0217; 0.326 | 0.0003; 0.001 | 0.0014; 0.000 | - |

"= A" and "= C": spectra equal within 1.4e-5 of the peak (B against A;
C against A_lin), the noise numbers to four digits. B's mean noise is
within 2 % of A's in every case (ratio 2: 0.00205 against 0.00201 at
26.1 kHz, equal at 3.27 kHz), adjacent-channel correlation −0.04 to −0.01;
C and A_lin correlate adjacent channels by 0.05-0.28 and lower the
per-channel noise by 6-21 % (the smoothing of linear interpolation).
B writes nothing; A writes a 52-96 MB MS per run. Wall time (one run,
4 cores, reported only): A 3.0-5.7 s, B 4.1-5.6 s, C 6.8-10.2 s.

**Why, and why this is not a gain of the gridder.**

1. *Ratio 1: B is A and C is A_lin.* When the output channels are as wide
   as the input channels' frame width, giving each input channel to the
   output channel nearest its frame frequency (tclean's map, `bin`) and
   giving each output channel the input channel nearest its centre
   (CARACal's nearest) are the same one-to-one map, apart from the band
   edges; sharing a visibility's weight (1 − t, t) between two channels
   (`split`) is then the same weighted mean as linear interpolation with
   the same t. Equal results are the expected ones.
2. *The centroid bias of nearest (0.33 km/s at 26.1 kHz).* A nearest (or
   `bin`) channel holds samples offset from its centre by the frame offset
   of their row. `common_grid` (CARACal's `changrid: auto`) aligns the grid
   to the row with the highest factor, so every row's offset lies in
   [−drift, 0] and the profile moves by the track mean, half the drift
   (0.34 km/s). The bias averages out only where the drift spans a whole
   channel (3.27 kHz, ratio 1: 0.002 km/s). Linear interpolation has no
   such bias.
3. *Ratio 2.* Arm A as frozen averages pairs of topocentric channels and
   then regrids nearest. With the grid the script chose (the common grid
   of the original MS shifted by half an input channel) the averaged
   channels sit an input channel off the output centres, so nearest picks a
   pair half an output channel away: A's 4.8 km/s at 26.1 kHz is that
   misalignment, a mis-specified arm. Post hoc (`aligned`, labelled as
   such): A on the grid `changrid: auto` gives the pair-averaged MS. Then at
   26.1 kHz A = B (bias 0.335 km/s both, item 2), and at 3.27 kHz A keeps a
   0.305 km/s bias (its pairs drift by half an output channel, one-sided)
   while B has 0.001-0.002 km/s: B's input channels are half the output
   width, so their offsets fill the output channel. A last post hoc arm,
   A_rg_avg (regrid nearest at the input width first, then average pairs
   of output channels), equals B in every ratio-2 case within 6.3e-5 of the
   peak. B's advantage at ratio 2 is the order of the two steps, which a
   regrid-then-average chain has as well, not gridding at the exact
   frequency.

**Reading.** By the frozen rule outcome 1, but the cause is known and it is
not the gridder: wherever the chain regrids at the native width before it
averages, B gives the same spectra and noise. Read honestly this is
outcome 2 (parity): no science claim for gridding at the exact frequency.
The option stays off by default as an engineering path (no resampled MS
written, the regrid-then-average order built in); no batch-list row, as no
batch run images a line cube with it. Two findings for the line chain,
filed separately: CARACal's grid alignment gives nearest a centroid bias of
half the track's Doppler drift, and averaging before a nearest regrid keeps
it where regridding first would not (#539).
