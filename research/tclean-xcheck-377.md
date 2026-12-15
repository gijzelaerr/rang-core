<!-- SPDX-License-Identifier: MIT -->
# CASA `tclean` and a direct DFT as oracles for gemclean's dirty image and PSF (issue #377)

Status: **measured 2026-12-15, outcome 3** (T1 exact DFT passes; tclean differs by convention). Proposal frozen 2026-12-15 (71b69dfd) before the held-out run of section 3.
Engineering comparison, not a science claim; no pipeline code changes.
Results go under "Measured result"; nothing above it changes except by a
dated, labelled amendment.

## 1. Question

The imaging oracles are WSClean and Obit (`research/improvement-backlog.md`,
audit section 1); no CASA `tclean` gate exists. Does gemclean's dirty image
and PSF (`-niter 0`) agree with `tclean(niter=0)` from CASA 6.7.6, natural
and Briggs 0, w-term off and on, and how far, given that the two use
different gridding kernels (CASA: prolate spheroidal; gemclean's wgridder:
exponential of a semicircle at accuracy 1e-4)?

## 2. Exploration before the freeze (seen data, labelled)

On A1 small (`simtruth_ms generate small`, field 3 SIM-TARGET, DATA, 512²
at 2″, natural; source near the edge at pixel (y 392, x 451)), these were
seen before this note was written:

| gemclean | tclean | dirty max \|Δ\|/peak | inner quarter | PSF max |
| --- | --- | ---: | ---: | ---: |
| default (w-gridding) | standard | 2.75e-2 | 5.2e-3 | 6.4e-4 |
| `-no-wgridding` | standard | 5.6e-3 | 1.3e-3 | 1.2e-4 |
| default | wproject, wprojplanes −1 | 7.2e-2 | 3.1e-2 | 1.8e-3 |

A direct DFT of the same visibilities (Stokes I = weighted (XX + YY), natural
weights, flags honoured, phase exp(−2πi(ul + vm + w(n − 1)))) at seven
pixels, peak 0.012450: gemclean default equals it to the sixth decimal at
every pixel (0.012450, 0.011876, 0.011257, …); `-no-wgridding` and tclean
standard agree with each other (0.012373, 0.012369) and leave out the
w-term; tclean wproject reads 0.012634 at the peak, 1.5 % above the DFT.
So the DFT is the exact reference for the dirty image, `tclean standard`
is a second implementation of the w-off image, and `tclean wproject` with
automatic planes is itself off the DFT near the edge.

## 3. Rule (frozen)

Data: a held-out A1 small, `simtruth_ms generate small --seeds
20261521,20261522,20261523,20261524` (not seen before this freeze), field 3,
DATA. Image 512² at 2″, `-niter 0`, Stokes I. Arms: weighting natural and
Briggs 0 (gemclean `-weight briggs 0`, tclean `weighting='briggs',
robust=0`); w-term on (gemclean default, tclean `wproject`) and off
(gemclean `-no-wgridding`, tclean `standard`). Metrics as `cmp.py`: Δ =
gemclean − tclean, divided by tclean's image peak; inner quarter = pixels
128-383 on both axes.

| Gate | Pair | Limit |
| --- | --- | --- |
| T1 exact | gemclean default dirty vs direct DFT at 64 pixels (peak, its 8 neighbours, 55 drawn with `default_rng(377)`), natural and Briggs 0 | max \|Δ\| ≤ 1e-4 of the DFT peak (the gridder's accuracy) |
| T2 w off | gemclean `-no-wgridding` vs tclean standard, dirty | inner quarter ≤ 2e-3, whole image ≤ 1e-2 |
| T3 PSF | gemclean vs tclean standard, PSF (w off both) | whole ≤ 5e-4; peak at the centre in both |
| T4 w on, report | gemclean default and tclean wproject vs the DFT at T1's pixels | reported, no limit (section 2: tclean's automatic planes miss the DFT) |
| T5 headers | CRVAL1-2, CDELT, CRPIX, BUNIT, CRVAL3 | reported |

T2 and T3 limits are set from section 2 (about 1.5× the seen value for the
inner quarter, 2× whole) to cover the kernel difference, not tuned on the
held-out set. 1e-4 of the peak against tclean, as the issue proposed, is not
reachable with different kernels and is replaced by T1's exact DFT, which
holds gemclean to that level.

Outcomes: 1. T1-T3 pass on both weightings: tclean and the DFT become
documented oracles (`docs/` limits line, scripts kept under
`results/tclean-377/`). 2. T1 fails: a gemclean defect, issue filed before
anything else. 3. T2 or T3 fails with T1 passing: the difference is
tclean's or the kernels'; documented, not a gemclean finding.

## Measured result

2026-12-15, cloud container (4 cores), main c6894673 imaging code (gemclean
from the polfromgain-97 build), CASA 6.7.6. Held-out A1 small (seeds
20261521-4; `results/tclean-377/held-provenance.json`), commands
`run377.sh` and `score377.py`; numbers in `results/tclean-377/score.json`.
Fractions are of the reference image's peak.

| Gate | natural | Briggs 0 | Limit | Reading |
| --- | ---: | ---: | --- | --- |
| T1 gemclean (w on) vs DFT, 64 pixels | 1.6e-5 | 1.1e-5 | 1e-4 | **pass** |
| T2 dirty, w off, inner quarter | 2.08e-3 | 2.23e-1 | 2e-3 | **fail** |
| T2 dirty, w off, whole | 6.0e-3 | 2.37e-1 | 1e-2 | natural pass, Briggs fail |
| T3 PSF, w off, whole | 1.2e-4 | 1.0e-2 | 5e-4 | natural pass, Briggs fail; peaks at (256, 256) in all |
| T4 tclean wproject vs DFT, 64 pixels | 4.1e-2 | 1.1e-1 | report | at the peak 0.009070 vs DFT 0.008973 (natural) |

T5: CRVAL1 −60 (gemclean) and 300 (tclean), the same angle; CDELT, CRPIX
and CRVAL2 equal; BUNIT `JY/BEAM` and `Jy/beam`; CRVAL3 1284.000 MHz
(gemclean, band centre) and 1284.037 MHz (tclean, channel-weighted mean).

**Reading (frozen rule): outcome 3.** T1 passes on both weightings: given
its weights, gemclean's dirty image is the direct DFT to 1.6e-5 of the peak,
with the w-term. T2 fails narrowly on natural (2.08e-3 against 2e-3: the two
kernels, prolate spheroidal against exponential of a semicircle, near the
source at the edge) and widely on Briggs; T3 fails on Briggs. These are
differences of tclean's convention or kernel, not a gemclean finding.

**Briggs, post hoc diagnostic (labelled, not part of the rule;
`diag-briggs.json`).** gemclean `-padding 1.0` (the weight grid as large as
the image, as CASA's) takes the Briggs dirty difference from 2.2e-1 to
1.1e-2 and the PSF from 1.0e-2 to 4.0e-4; `-weighting-rank-filter 0`
changes almost nothing (1.0e-2 / 2.2e-4 together with padding 1.0); tclean's
`perchanweightdensity` changes nothing on these 64 channels. So the Briggs
difference is WSClean's 1.2 weight-grid padding, which gemclean follows on
purpose; the 1 % left is not separated further.

**tclean wproject** (`wprojplanes=-1`) is off the DFT by 4-11 % near the
edge, as in the exploration. It is not an oracle for the w-term here;
gemclean's w-gridder matches the DFT.

What this gives users from CASA: tclean `standard` and gemclean
`-no-wgridding` agree to about 2e-3 of the peak in the inner quarter with
natural weighting; for Briggs, gemclean `-padding 1.0` comes within about
1 % of tclean's weighting. The exact oracle for the dirty image is the
DFT (`score377.py`), which holds with and without the w-term.
