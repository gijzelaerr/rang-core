<!-- SPDX-License-Identifier: MIT -->
# CASA `tclean` and a direct DFT as oracles for gemclean's dirty image and PSF (issue #377)

Status: **proposal, frozen 2026-12-15** before the held-out run of section 4.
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

(not yet run)
