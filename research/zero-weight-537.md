# Zero-weight cross hands and pre-averaged G solves (issue #537)

Status: correctness fix, measured against CASA 6.7.6 on a synthetic MS,
2026-12-16. Not a quality claim: no frozen note, no option.

## Symptom

From #399's host run: on the ESO 137-006 split MS, G0 under
`calibrate.average_time: true` with K0 pre-applied wrote no solution. The
archive's WEIGHT_SPECTRUM is 0, unflagged, on the cross hands; `split`
writes SIGMA = 0 there; the pre-applied solve weights by 1/SIGMA^2 (0).

## Cause (shown)

Three rules met:

1. rang's time pre-averaging (`cal_chunks._averaged`) and frequency
   pre-averaging (`cal_gain.frequency_averaged`) flagged every averaged
   cell whose weight sum was 0, also when its samples were unflagged
   (research/e2-average-time.md: "semantics stated, not CASA-verified").
2. The solver flags a whole cell when any correlation is flagged
   (`solve::data_flags`), which is CASA's default (`corrdepflags=False`).
3. So the averaged cross hands flagged every cell, minblperant counted no
   baseline and every solution was flagged. Unaveraged, the zero-weight
   cross hands are unflagged and the solve goes through.

Rule 1 is the one that departs from CASA. Measured with
`research/results/zero-weight-537/repro537.py` (7 antennas, 12 × 10 s,
16 channels, cross hands weight 0 unflagged, SIGMA 0, a CASA K table
pre-applied to both tools):

| | CASA 6.7.6 gaincal G | rang before | rang after |
| --- | --- | --- | --- |
| solint 60 s (CASA pre-averages; rang `average_time`) | 28 solutions, 0 flagged | none written | 28, 0 flagged |
| solint int / rang `average_freq` | 168, 0 flagged | none written | 168, 0 flagged |
| rang, no averaging | - | 28, 0 flagged | 28, 0 flagged |

rang's averaged gains equal CASA's within 4.9e-6 (`compare.json`).
Controls: with the cross hands *flagged*, CASA's K solve writes nothing
under its default `corrdepflags=False` and solves with `True`, so rule 2 is
CASA's. CASA `mstransform` time averaging keeps zero-weight unflagged cells
unflagged at weight 0 (SIGMA −1).

## Change

A pre-averaged cell is flagged only when no unflagged sample reached it
(`cal_chunks.accumulate_seen`, the frequency average's all-channels test).
A cell whose samples all weigh 0 stays unflagged at weight 0 with data and
model 0, so it adds nothing to the solve, as unaveraged. Results change only
where unflagged zero-weight cells exist.

## Also found, not changed

CASA `mstransform` channel averaging (what `rang-core split --chanbin`
stands in for) *flags* an averaged channel whose weights are all 0 and
writes SIGMA −1; rang's split keeps it unflagged with SIGMA 0. Under CASA's
default `corrdepflags=False` the CASA-split MS then gives no K or G solution
at all, so rang's split is the more useful of the two here; the difference
is recorded, not removed.
