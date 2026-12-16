# SIGMA at zero weight: the convention (#546)

2026-12-16. Correctness read, no code change. Oracle: CASA 6.7.6
(casatasks in `/home/user/casa-venv`), katdal 0.24 `ms_extra.py`, WSClean
3.7 source.

## Question

`rang-core ingest` writes `SIGMA_SPECTRUM = WEIGHT_SPECTRUM ** -0.5` and,
without averaging, `SIGMA = WEIGHT ** -0.5`, so both are `+inf` where the
weight is zero (Antigravity's audit, #546). Is that a bug, what do CASA,
mvftoms and casacore write there, and does any reader mishandle `inf`?

## What each writer does

| writer | zero-weight SIGMA / SIGMA_SPECTRUM | flags the cell |
|---|---|---|
| katdal mvftoms (`ms_extra.py` 383, 397) | `+inf` (`weight_data ** -0.5`, `mean(...) ** -0.5`) | no |
| rang ingest, no averaging | `+inf` (mvftoms parity, on purpose) | no |
| rang ingest `--chanbin/--timebin`, rang split | SIGMA `0` (`split._row_weight` rule), SIGMA_SPECTRUM `+inf` | no |
| CASA mstransform / split, no averaging | copies the input (`+inf` stays `+inf`) | no |
| CASA mstransform `chanaverage` | `-1` | yes |
| CASA statwt | recomputes every weight from the scatter; no `inf` | - |

The MS definition (casacore MSv2, note 229) defines SIGMA as the estimated
rms noise and says nothing about zero weight, so there is no casacore
convention: CASA's own tasks use `-1` (with a flag) when averaging and copy
`inf` through otherwise. A side observation: CASA's averaged row SIGMA is
the mean of SIGMA_SPECTRUM *including the `-1` cells* (row 3 of
`probe_casa_writers.py`: 0.0152 for weight 6), a CASA quirk that rang need
not copy.

## What each reader does with it

| reader | `+inf` | `0` | `-1` |
|---|---|---|---|
| CASA initweights `wtmode="sigma"` (WEIGHT = 1/SIGMA^2) | **0** | 1.19e-7 (FLT_EPSILON) | **1.0** |
| CASA gaincal, applycal `calwt=True`, tclean | fine: no NaN or inf in CORRECTED_DATA, WEIGHT, the solutions or the image | fine | fine |
| rang `cal_gain.sigma_weights` (solves with SIGMA weights) | 0 | 0 | 0 |
| rang `applycal._reset_weights` (calwt) | 0 | 0 | 0 |
| WSClean 3.7 | does not read SIGMA (no `SIGMA` in its source) | | |

## Answer

Cause: `inf` comes from mvftoms' formula, which rang ingest copies on
purpose for row-for-row parity with an mvftoms MS. It is not a bug: no
reader tested mishandles it, and it is the *only* one of the three values in
use that CASA's `initweights(wtmode="sigma")` maps back to a zero weight. A
`0` there would give the cell weight 1.19e-7 and CASA's own `-1` gives it
weight 1.0 (CASA relies on the flag it writes alongside). So ingest keeps
`+inf`; `tests/test_zero_weight_sigma_546.py` pins it and pins rang's
readers.

Left for the owner, not changed here: rang split (and ingest with
averaging) write row SIGMA `0` at zero weight. Unflagged, such a row would
get weight 1.19e-7 from CASA `initweights(wtmode="sigma")`. Writing `+inf`
there instead changes SIGMA bytes of split outputs, so it would be a
behaviour change behind its own note; #540 (rebuild weights from SIGMA)
should read SIGMA `<= 0` and `inf` as weight 0 either way.

## Reproduce

`research/results/zero-weight-sigma-546/`: `make_small.py` cuts 4 antennas
out of a simulated 8-channel MS (`/home/user/r541/H4.ms`, the #541 field;
any MS with WEIGHT_SPECTRUM works), `probe_casa_writers.py` writes `inf` at
four zero-weight patterns and runs the CASA writers,
`probe_casa_readers.py` runs gaincal, applycal `calwt=True` and tclean on
it, `probe_casa_sigma_values.py` replaces `inf` by `0` and `-1` and runs
initweights and applycal. Run each with the CASA venv's python.
