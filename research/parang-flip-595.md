<!-- SPDX-License-Identifier: MIT -->
# parang-flip-595: does 3C 286's angle follow the parallactic angle at UHF? (issue #595)

Diagnosis, no code or default changes. Branch `parang-flip-595` from main
59f73c17.

**Result: no. The scan-to-scan change is Faraday rotation, not a parallactic
or feed-angle error.** In 1700804152 the difference between the two 3C 286
scans is proportional to λ² and goes to 0.2 ± 0.6° at λ² = 0. A geometric
error does not depend on frequency, so it would survive at λ² = 0 as a
multiple of Δψ = 65° (k = 1: 65°, k = 2: 130° ≡ −50°). Both scans
extrapolate to the same intrinsic angle, 29.5 ± 1.0° and 29.6 ± 0.9°. The
rotation measures are −3.8 and −7.2 rad m⁻², negative as the ionosphere's is
from the southern hemisphere looking north. The later scan has the larger
|RM|: it is at midday rather than early morning, and 5.5° lower in elevation.

## Inputs

- The reporter's `polcheck-perscan.txt` for 1700804152 (rang 0.6.0, the
  reporter's K, G, B, Gpol, Kcross, Xf and Df applied with `parang: true`).
  It is in the #527 bundle and is not committed. The bins come from rang's
  CORRECTED_DATA per scan, 34 MHz wide.
- Bins at ≥ 830 MHz only. The band below that holds the Xf half turn of
  #527 (`research/xf-527b.md`), which is common to both scans and is a
  separate question.
- Script: [results/parang-flip-595/fit595.py](results/parang-flip-595/fit595.py).
  Output: [fit595-1700804152.json](results/parang-flip-595/fit595-1700804152.json).
  It fits χ = χ0 + RM λ² per scan and to the difference of the scans,
  and gives ψ and elevation from astropy (MeerKAT array centre, 3C 286 J2000).

## Numbers (1700804152, 833-1037 MHz, 7 bins)

| | ψ (astropy) | El | Local time (SAST) | χ0 | RM (rad m⁻²) | rms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| scan 2 | −152.2° | 22.4° | 07:53 | 29.45 ± 1.02° | −3.80 ± 0.17 | 0.33° |
| scan 22 | +142.7° | 16.9° | 12:42 | 29.61 ± 0.88° | −7.22 ± 0.14 | 0.28° |
| 22 − 2 | Δψ 65.2° | | | **0.16 ± 0.63°** | −3.42 ± 0.10 | 0.20° |

The astropy ψ agrees with the reporter's −152° and +143°, so the ψ that rang
applies is right for these scans. An error of k·ψ in the applied ψ would put
k·65.2° (mod 180°) into the intercept of the difference, so the fit bounds
|k| below about 0.02 (2σ).

## Other evidence

- **1698562253.** Only band-averaged numbers per scan are in the bundle.
  The xf-527b re-solve on the reporter's visibilities
  ([results/xf-527b/arms.json](results/xf-527b/arms.json), `chi_fit_full`)
  gives χ0 of 41.0° and 42.0° for the two scans, with RM −5.4 and −8.0 rad m⁻²:
  again the same intercept and a different RM. Its upper-band-only fit,
  17.3° and 42.6°, has a 4-5° rms over a short λ² lever arm, which is too
  noisy to read the intercept. The reporter's band-averaged +12.6° and
  −13.6° (26°) are what a ΔRM of 3-5 rad m⁻² gives at the band's mean λ²
  of 0.1-0.14 m².
- **rang against CASA on the frame.** `research/chi-offset.md` section 9
  simulated four 3C 286 scans over 120° of ψ. With the frame configured
  right, rang and CASA 6.7.6 give the same χ to 0.01°, with no ψ slope, and
  rang's ψ matched astropy to 0.07°. `core/src/cal/parang.rs` and
  `measures.py` have changed since then only by a merge that does not touch
  ψ (b5ab4868, `processes`).
- **CASA on the same visibilities.** xf-527b ran CASA polcal Xf on the
  reporter's 1700804152 copy and matched rang's to 0.007° median. CASA
  applycal per scan was not run. It is not needed for the cause: the
  intercept test reads rang's own corrected output and finds no geometric
  term.

## What is left (not #595)

- **χ0 ≈ 29.5°, not 33°.** The same 29.4° was found at L-band on LUNO
  (`chi-offset.md` section 9 (iii), both scans). It is constant in ψ and
  in frequency, so it is not this issue. Candidates are a few degrees of
  receptor angle or Xf, or the reference angle; this is not tested here.
- **The `nrao` model has RM 0 and one angle for the whole observation.**
  Between scans the ionosphere turns the angle by 3.4 rad m⁻² × λ², which is
  18° at 1 GHz and 49° at 600 MHz. Any one-angle model then fits at most one scan, and the
  combined Xf solve sees U with different signs (#527). A per-scan
  ionospheric RM (RMextract and IONEX) or the data's own angle per scan
  before Xf would handle it. That is an owner call with its own frozen
  note. No ionospheric RM was computed here.
