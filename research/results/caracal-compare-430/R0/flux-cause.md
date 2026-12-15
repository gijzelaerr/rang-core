# R0: cause of the PyBDSF flux miss of R against K (2026-12-15, nash)

R0's tier-2 read failed one gated measure against K. R/K PyBDSF flux is 1.0303 against a
bound of 0.0291, over by 0.0012. **The cause is WSClean 3.7's new default
`-major-iteration-mode dual`.** It is not calibration, not the source finder and not rang.
K's CARACal image ships WSClean 3.6, which has no such option and behaves like `single`.
The same argv therefore puts about 11 % less flux into the model under 3.7, and the flux
left in the residual is measured 1.30 times too high. Every number below is from the
existing R0 run root (`nash:~/rang-data/outputs/20261214-caracal-compare-R0/runs`). Four
single-arm re-images were made in shared 16-slot holds at nice 19, about 10 min each. No
arm was rerun.

## Mechanism

Script [fluxcause.py](fluxcause.py), output [cause/fluxcause.json](cause/fluxcause.json).

- **R tracks Q exactly.** R/Q PyBDSF is 1.0000-1.0002 in every flux bin. The final model
  sums are R 3.9116 and Q 3.9118 Jy, against K 4.3532 Jy.
- **The offset is additive, so faint sources dominate the median.** R/K by K's PyBDSF
  flux, in five bins (0.69-0.98, 0.98-1.63, 1.63-3.88, 3.88-14.5 and 14.5-476 mJy):
  1.088, 1.056, 1.026, 1.010 and 1.002. Q/K is the same to 0.003 in every bin. The
  aperture flux difference R-K is +150-240 µJy per source at every flux. The median ratio
  changes with the set: 1.038 without the brightest 10 %, 1.023 without the faintest 25 %.
  The flux-weighted ratio is 1.016.
- **The offset is the flux that K holds in the model and R and Q leave in the residual.**
  Per source, R has 450 µJy less in clean components than K and 591 µJy more in the
  residual; the median dF is +180 µJy. A source's residual flux is spread by the PSF, not
  the clean beam. Inside the 1.5 bmaj aperture, the PSF sums to 1.30 clean-beam areas,
  against 1.00 for the clean beam, in all three arms. Moving S from model to residual
  therefore adds about 0.30 S, and 0.30 x 591 is about 177 µJy.
- **What does not differ:**
  - Restoring beams agree to 0.02 % (28.57" x 10.76", PA 20.13°).
  - There is no radial trend beyond the faint sources at the edge. R/K is 1.019, 1.028,
    1.028 and 1.056 at 0-0.25, 0.25-0.5, 0.5-0.75 and 0.75-0.95°, which is the same in
    Q/K.
  - PyBDSF settings are identical for every arm (flux.py `bdsf_cat`), and matching is
    within one bmaj.

## Which side moves: re-imaging (`cause-img.sh`, `cause-q.sh`)

| Test | Imager | Data | Model, Jy | PyBDSF / K | Image difference to K | Residual rms / K |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| K as run | 3.6 | K's selfcal | 4.3532 | 1 | – | 1 |
| Q as run | 3.7 | Q's selfcal | 3.9118 | 1.0291 | 0.269σ | 1.040 |
| Qnmiter12: `-auto-mask-nmiter 12` | 3.7 | Q's | 3.9114 | 1.0302 | 0.268σ | 1.040 |
| K37 | 3.7 | **K's** | 3.9126 | 1.0326 | 0.264σ | 1.044 |
| Q36 | **3.6** (CARACal's `stimela_wsclean_1.8.0.sif`) | Q's | 4.3512 | 0.9996 | 0.079σ | 0.997 |
| Q37single: `-major-iteration-mode single` | 3.7 | Q's | 4.3537 | 0.9993 | 0.080σ | 0.996 |

- **Cleaning depth is not the cause.** WSClean 3.7 stops 2 major iterations after the
  auto-mask threshold (peak 56 µJy). With `-auto-mask-nmiter 12` it reached the 0.5σ
  global threshold, 35 µJy, as K does, and nothing changed.
- **The calibration is not the cause.** K's own data imaged with 3.7 behave like Q.
- **The imager is.** Q's data imaged with 3.6, or with 3.7 in `single` mode, reproduce K:
  model 4.35 Jy, PyBDSF ratio 0.999, image difference 0.08σ (under R0's old floor of
  0.10σ) and residual rms within 0.4 %.
- Of the options WSClean 3.7 has and 3.6 lacks, `-major-iteration-mode` (default dual)
  alone accounts for the difference.

## Consequences (for the coordinator; not ruled on here)

- R0's frozen K-Q bounds, and R's distance from K, measure WSClean 3.6 single against 3.7
  dual, the same imager split as amendment 2's M1. This covers all four: Q1 0.035, Q2
  0.040, PyBDSF 0.029 and image difference 0.269σ. With the imager matched, K-Q is about
  0.1 % in PyBDSF flux and 0.08σ in image difference.
- R cannot follow K here. GeMClean implements only radler's default `dual` mode
  (`core/src/gemclean/cli.rs` refuses `-major-iteration-mode single`). R matches 3.7 dual
  to 0.01 %.
- Options, each a dated amendment: image Q with `-major-iteration-mode single` (Q37single
  is that arm's final image); or report the imager split as a known K-Q difference. A
  rang-side `single` mode would be new GeMClean work; it is an issue, not a fix here.
- Which mode gives the truer faint-source flux is not decided by these data. That needs a
  plant test with known injected sources (flux-gap-65's `selftest` geometry).

Timings are in research/tool-timings.md.
