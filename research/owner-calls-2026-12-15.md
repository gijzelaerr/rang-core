# Three owner calls: #507, #524, #428 (2026-12-15)

Written for Gijs at the coordinator's request after his "Do what you think is best" (2026-12-15
04:22 UTC). Each call lists the options and recommends one. The rule given: a recommended option
that is reversible and behind an off-by-default setting is built; one that changes a default or a
scientific claim stops at this note.

## #507: a rule for negative weights

What is known (research/ingest-numerics-381-382.md, addendum section 3):

- WSClean 3.6 uses negative weights as given when gridding and weighting. rang's gemclean does the
  same.
- CASA's G and B solver (`VisCalSolver2`) skips cells with `wt <= 0`. Its K (`KJones`) and fringe
  solves use the weights as given; fringe prints "Negative weight".
- rang's diagonal kernel uses them as given in its iterations. Its CASA statistics and the delay
  kernels' statistics skip `w <= 0`.
- Valid MeerKAT data have no negative weight. ESO137-type data carry non-positive ones.

| Option | What changes | Reversible |
| --- | --- | --- |
| A. No rule (today) | nothing; a negative weight pulls a solve the wrong way, silently | - |
| B. Warn and count | every stage that reads weights counts cells with `w < 0` and warns once, naming the column; results unchanged | yes |
| C. B, and the solves treat `w < 0` as flagged | G, B, Gpol, Df, Xf skip them (CASA's G/B rule); K keeps them (CASA's K rule); imaging unchanged (WSClean) | yes, behind a key |
| D. Refuse | stop with an error | yes |

**Recommendation: B now; C behind `data.negative_weights: as_given | flag` (default `as_given`)
once a CASA run on data with negative weights shows what CASA's chain gives.** B changes no result
and tells the user something is wrong with their MS. C changes results only on such data, but it is
the default that matters, and that needs the CASA run. D is too strong: real archives carry
non-positive weights and WSClean images them.

Built: nothing yet; B is engineering (no result change) and is queued as the next cloud item.

## #524: whether the Asec step must write CORRECTED_DATA (31 s)

What is known (research/results/asec-521/README.md): the secondary's `applycal` adds
CORRECTED_DATA and writes every row of the MS (558,558 rows, 18.9 GB on dev-cal): the corrected
secondary, and DATA's values in the other fields' rows. That costs about 31 s of about 360 s of
calibrate. The flagger no longer reads it back (#521). `rang-core lightcurve`, `--column` and
`tools/dev_bench.py` take the column as their default when it exists.

| Option | What changes |
| --- | --- |
| A. Keep (today) | nothing |
| B. Write the secondary's rows only | the column exists with undefined values in other fields' rows until apply runs; anything reading it in between sees garbage |
| C. Do not write it at calibrate; flag from memory | saves about 31 s; CORRECTED_DATA appears only at `apply`; a user who stops after calibrate has no corrected secondary to look at; output hashes change |

**Recommendation: A, keep it, for 0.7.0.** 31 s is about 2 % of a dev-cal run. B leaves undefined
data in a column that tools read by default. C removes an output that CASA users expect after the
calibrator stage (CARACal's crosscal leaves CORRECTED_DATA on the calibrators). Revisit C with the
apply-path work in #85 if calibrate time matters again. The other leads in #524 (b, d, e) are
engineering with no output change and stay in the queue.

Built: nothing (A is the status quo).

## #428: a least-squares phase-only option

What is known (research/lofar-l0.md section 8): rang's calmode `p` kernel (QuartiCal's `phase`)
scales each visibility to the model's amplitude and normalises the residual by |J|^2. That does
not minimise the weighted least-squares cost that DDECal's `diagonalphase` and `scalarphase`
minimise. On LINC's HBA calibrator the difference is median 0.5° and p95 2-4°. On simulations it
grows with noise: 0°, 1.1° and 5.7° at noise 0, 0.3 and 1 times the model. The same kernel lands on
the least-squares minimum (1e-5°) when each row and frequency bin is given data X/|X|, model 1 and
weight |X|, with X = sum w V conj(M) (`rang.lofar.phase_statistic`). `calibrate.casa_phase_weights`
already builds the CASA datum the same way, with weight times |X|^2 instead of |X|.

| Option | What changes |
| --- | --- |
| A. Nothing | rang's phase-only solve stays QuartiCal's objective |
| B. `calibrate.phase_least_squares: true`, off by default | calmode `p` solves (G, Gpol) minimise the weighted least-squares cost, like DDECal; needs `average_freq`, like the CASA datum; the default and CASA parity are unchanged |
| C. Make it the default | changes every phase-only solve; a claim that needs a batch run |

**Recommendation: B.** It is reversible, off by default and byte-identical when off. The claim
(that least squares is better on MeerKAT data at low SNR) is read at a batch run, through a
batch-list row, before anyone proposes C. CASA-parity paths keep their objective
(`casa_phase_weights`), since the two keys are mutually exclusive.

Built: B, on branch `phase-lsq-428`, with its frozen rule in research/phase-lsq-428.md.
