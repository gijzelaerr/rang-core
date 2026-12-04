# CARACal's written unit weights as an option (`data.write_weights`, issue #48)

Status at freeze, 2026-12-04: **proposed; nothing in this note was built or measured.** Branch
`calwt-48` from origin/main `850df5c7`, committed before the code that tests it. Host: **glacier**
(Windows, 16 threads; CASA in WSL docker on WSL's own ext4 disk), main checkout's
`tools/heavy_lock.py`, shared slots. nash is not used (full). Results go under "Measured result";
nothing above it changes except by a dated amendment, labelled post hoc when it could have seen a
result. Procedure: [docs/agents/propose-and-measure.md](../docs/agents/propose-and-measure.md).

## 1. What is already settled (read, not re-measured)

- **calwt.** `apply.calwt` equals CASA `applycal(calwt=True)` to 1.0e-6 on E2-N (24.5 M cells), and
  by CASA's rule (⟨|B|²⟩ over the band) it makes weights channel-flat; on E2-N it was worse than the
  raw L0 weights (implied natural-weighting noise e: raw 1.039, unity 1.078, calwt 1.083). Null; the
  default stays `false` ([apply-calwt.md](apply-calwt.md)).
- **Re-weighting.** `apply.reweight` (`clipped`, statwt exact) lowers e by 1.7-3.6 % against raw on
  E2-N but costs 5 % at Briggs −0.5 on the target; off by default ([weights-48.md](weights-48.md)).
- **What CARACal does** (read in `caracal/workers/prep_worker.py` and `crosscal_worker.py`, WSL
  checkout `8f7bb363`): `prep.specweights: uniform` (on in `meerkat-defaults.yml` and the full-Stokes
  defaults, [c1-calibration-chain.md](c1-calibration-chain.md) 1.2) runs
  `initweights(vis, wtmode='ones', dowtsp=True)` on the whole MS, before flagging and 1GC. crosscal
  applies every table with `calwt: [False]`; polcal applies its Gpol with `calwt: True` (amplitude 1,
  so after `initweights` the reset gives 1 again). The other modes (`calculate` from a SEFD table,
  `delete` the column) are not built here.
- **What rang does now.** `data.weights: uniform` (CARACal's choice) solves with unit weights and
  images with gemclean `-unit-weights`, **in memory only** ([w6-imaging-inputs.md](w6-imaging-inputs.md)):
  the MS keeps katdal's raw WEIGHT_SPECTRUM. A tool that reads the MS after rang (the #48 reporter's
  snapshot imager, WSClean, CASA) sees the raw weights; under CARACal it sees ones. This is the open
  item in [v8-open-casa.md](v8-open-casa.md) (item 6, "`initweights` written to the MS") and
  [c4b-apply-ms.md](c4b-apply-ms.md) (open item 4). The #48 reporter's "unity" arm (11.4 σ against
  10.2 σ raw, their block 1680477139, not held here) is this case.

## 2. The change (implementation, frozen before the code)

New key **`data.write_weights`**, bool, default `false`, out of the stage hashes at its default.

- `true` needs `data.weights: uniform` (`rang-core config check` refuses it with `as_is`, since a
  later calibrate with `as_is` would then read different weights than the first: with `uniform` a
  rerun is unchanged).
- The **apply** stage, inside its write-back session and **before** any table is applied, writes on
  **every row of the MS** (CASA's `initweights` takes no selection): WEIGHT = 1, SIGMA = 1,
  WEIGHT_SPECTRUM = 1 (the column added when absent, as `dowtsp=True`), and SIGMA_SPECTRUM as CASA
  does when it exists (what CASA writes there is measured in O1; rang follows the measurement). FLAG,
  FLAG_ROW, DATA and every other column are untouched. With `apply.calwt: true` the tables then reset
  the weights from the new SIGMA and scale them, as CASA's `applycal` after `initweights`.
- The apply summary records `weights_written` (rows, columns, columns added); a store input
  (MSv4) is refused, as `apply.reweight` is. Docs: the key's text, `docs/cli.md` (`docs/gen_cli.py`),
  a CHANGELOG line. The original weights are not kept (CASA does not keep them either); the key's
  text says so.

## 3. Hypothesis and what is not claimed

**H:** with `data.write_weights: true` the MS after `rang-core run` holds the weights CARACal's
sequence (`initweights(ones, dowtsp)`, then `applycal` with the same tables and calwt) leaves, so any
tool that reads it afterwards images what CARACal's MS images.

Not claimed: a noise gain. Unit weights were worse than raw L0 weights on E2-N (section 1), so no
default change is proposed from this note; no novelty (CASA's and CARACal's own behaviour).

## 4. Data

- **S (oracle cases):** A1 `small` (`python -m rang.simtruth_ms generate small`, its default seeds: 16 antennas, 64
  channels), copied three times, with katdal-shaped weights written by the measurement script before
  either side reads them (seed 20261204 for the shape; WEIGHT_SPECTRUM a per-row, per-channel
  positive shape with a band edge roll-off, WEIGHT its channel median, SIGMA = 1/sqrt(WEIGHT) × 1.3 so
  WEIGHT ≠ 1/SIGMA²):
  **S1** with SIGMA_SPECTRUM (= 1/sqrt(WEIGHT_SPECTRUM)), **S2** without SIGMA_SPECTRUM (E2-N's
  prepared shape), **S3** without WEIGHT_SPECTRUM.
- **L (a real MeerKAT cut, not native L0):** LUNO development scans 1 and 2 (`D:\rang\data\e2-d`,
  MAIN_0 and MAIN_1, never held out), channels 2176-2687 (512 of 4,096, about 1,311-1,418 MHz), built
  by `research/results/e2-acceptance-scripts/e2_convert.py build --chan 2176:2688` and verified by its
  `verify`. Its WEIGHT_SPECTRUM varies across channels (median max/min 2.7 on a sampled row block),
  WEIGHT ≠ 1/SIGMA² (SIGMA = 1); its weights are processing products of a 2022 CASA reduction, not
  katdal's raw weights ([flagging-luno-candidate.md](flagging-luno-candidate.md)). Native L0 (E2-N)
  is on nash only and is not read.

## 5. Measures

- **O1 (oracle, `initweights`):** on copies of S1, S2, S3: rang's write (the function the apply stage
  calls) against CASA 6.7.6.14 `initweights(wtmode='ones', dowtsp=True)` (`rang-o-casa:6.7.6.14`,
  `examples/oracle_pol.py tasks` / `export`). WEIGHT, SIGMA, WEIGHT_SPECTRUM, SIGMA_SPECTRUM
  (presence and values), FLAG and FLAG_ROW: **bit-identical**; DATA unchanged on both sides.
- **O2 (oracle, CARACal's sequence):** on L, rang `run` (stages calibrate, apply; 1934−638 as fcal and
  bpcal, K, G, B; both fields applied) with `data.weights: uniform`, `data.write_weights: true` and
  `apply.calwt` true (arm Wt) and false (arm Wf). CASA on a copy of L: `initweights(ones, dowtsp)`,
  then `applycal` with rang's written CASA tables and calls rebuilt from rang's apply summary, calwt
  as rang applied it. WEIGHT_SPECTRUM and WEIGHT against CASA's on every unflagged cell: max relative
  difference **≤ 1e-5** (apply-calwt's O bound); arm Wf all ones.
- **M (image identity):** gemclean on arm Wf's MS without `-unit-weights` against gemclean with
  `-unit-weights` on arm U (L calibrated with `data.weights: uniform`, nothing written): FITS
  **byte-identical** (W6 criterion 2a's pattern).
- **N (noise, reported, not gating):** on L, arms A (`data.weights: as_is`, nothing written) and Wf:
  apply-calwt's N measure (V dump differences on CORRECTED_DATA, estimation and evaluation pairs,
  e(w) against held-out 1/σ̂², quintiles) for the weights each arm leaves in the MS, per field; and the
  natural and Briggs −0.5 Stokes V image rms (gemclean dirty, same grid) per arm.

## 6. Decision rule (frozen)

1. **O1 or O2 fails:** the write is fixed first; nothing ships until both pass.
2. **O1, O2 and M pass:** `data.write_weights` ships, **default `false`**. The default does not
   change on this evidence: it is not a bug fix (with `false` rang leaves the weights as CASA's
   `applycal(calwt=False)` does), and the only real data here are not native L0. A default change
   would need, on native L0 (E2-N on nash, or the reporter's block), unit weights to beat the raw
   weights in N by at least 5 % on the target; E2-N's existing numbers point the other way.
3. **N** is recorded whatever it shows, with the label "LUNO cut, processed weights, not native L0".

## 7. Stages

1. This note, committed and pushed. 2. Code and tests, separate commit. 3. S cases and O1. 4. L built,
   arms A, U, Wf, Wt; O2; M; N. 5. Result, rule, CHANGELOG, README and STATE lines; scratch in
   `D:\rang\tmp\20261204-calwt-48` and WSL `~/scratch/calwt-48`, removed at the end; scripts and
   compact JSON in `research/results/calwt-48/`.

## Amendments

**A1, 2026-12-04 14:40 SAST, before rang's side of O1 ran (CASA's side read: what the oracle does, not
a rang result).** CASA 6.7.6.14 `initweights(wtmode='ones', dowtsp=True)` on S1, S2, S3 writes
WEIGHT = SIGMA = WEIGHT_SPECTRUM = 1 (S3: column created), leaves FLAG, FLAG_ROW and DATA unchanged, and
**removes SIGMA_SPECTRUM** (S1). rang's table writer cannot remove a column (it adds columns only), so
where SIGMA_SPECTRUM exists rang writes 1 into it instead. Every later use reads the same numbers:
a calwt reset takes w⁰ = 1/SIGMA_SPECTRUM² = 1 against CASA's 1/SIGMA² = 1, and WSClean and gemclean do
not read SIGMA_SPECTRUM. O1 is read as frozen for WEIGHT, SIGMA, WEIGHT_SPECTRUM, FLAG, FLAG_ROW and
DATA; for SIGMA_SPECTRUM on S1 it records the labelled deviation (CASA absent, rang all 1) and adds a
check of the consequence: `applycal(calwt=True)` with one G table solved on S1 by CASA, after each
side's `initweights`, on a CASA copy of each side's MS, gives equal WEIGHT_SPECTRUM (≤ 1e-5).

## Measured result

## For the coordinator
