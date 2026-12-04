# CARACal's written unit weights as an option (`data.write_weights`, issue #48)

Status 2026-12-04: **measured (below): O1, O2 and M pass; `data.write_weights` ships, off by default (rule 2).**
N on the LUNO cut: raw and unit weights equal in thermal noise (e within 0.06 %).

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

**A2, 2026-12-04 15:00 SAST, before any LUNO arm ran.** K and G at `solint: 120s` (section 5 named no solint;
at `inf` one K interval on the cut needs 22.3 GiB) and `data.memory_limit_gb: 12`.

**A3, 2026-12-04 16:40 SAST, post hoc (after O2 on L was read).**
- *A1's consequence check:* `gaincal` with `minsnr 0`; with the default 3 it flagged 27 of 32 solutions (no
  model, S1's simulated delays) and `applycal` then flagged every cell, so nothing was compared.
- *Data facts that change what L can show:* on the cut, LUNO's WEIGHT_SPECTRUM is nearly flat across channels
  (median max/min within a row 1.02; section 4's 2.7 was a full-band sample with the band edges) and **SIGMA is
  already 1**. So on L a calwt reset gives the same weights with or without the write: O2 on L tests rang's calwt
  against CASA's after `initweights`, but it cannot see the write.
- *Added check O2-S,* the one that can: on a fresh copy of S1 (SIGMA = 1.3/sqrt(WEIGHT) ≠ 1, SIGMA_SPECTRUM present,
  mvftoms's shape), rang's `initweights.ones` then `rang.applycal` with A1's CASA G (S1.G), gainfield J1939−6342,
  linear, calwt true, every field, against A1's CASA MS (`initweights` then the same `applycal`). Bound 1e-5, as
  O2. Control: the same without the write must differ.

## Measured result

All on glacier, 2026-12-04, branch `calwt-48` at `57904153` (code), CASA 6.7.6.14
(`rang-o-casa:6.7.6.14`, WSL docker, scratch on WSL's ext4 disk). Archive:
[results/calwt-48/](results/calwt-48/) (scripts, the S and LUNO JSON, the four arms' configurations and apply
summaries). Setting deviations from the brief of section 4/5, before any arm ran: K and G at `solint: 120s` and
`data.memory_limit_gb: 12` (at `inf` one K interval needs 22.3 GiB on this cut).

### O1, `initweights` on S1-S3 (A1 small with katdal-shaped weights): **pass**

| Case | WEIGHT | SIGMA | WEIGHT_SPECTRUM | SIGMA_SPECTRUM | FLAG, FLAG_ROW | DATA unchanged |
| --- | --- | --- | --- | --- | --- | --- |
| S1 (with SIGMA_SPECTRUM) | bit-identical | bit-identical | bit-identical | CASA removes it; rang all 1 (A1) | bit-identical | both sides |
| S2 (no SIGMA_SPECTRUM) | bit-identical | bit-identical | bit-identical | absent on both | bit-identical | both sides |
| S3 (no WEIGHT_SPECTRUM) | bit-identical | bit-identical | bit-identical (added by both) | absent on both | bit-identical | both sides |

A1's consequence check (CASA `gaincal` G on S1's J1939−6342, `minsnr 0`, then `applycal(calwt=True)` on a copy of
each side's initialised S1): WEIGHT_SPECTRUM **bit-identical** on all 3,194,880 cells. The first try with
`gaincal`'s default `minsnr 3` flagged 27 of 32 solutions (no model, S1's simulated delays), so `applycal` flagged
every cell and there was nothing to compare; `minsnr 0` is a change to the check, not to any measure.
[o1.json](results/calwt-48/o1.json), [s/a1chk-casa-result.json](results/calwt-48/s/a1chk-casa-result.json).

### The LUNO cut

`e2_convert.py build` then `verify`: 236,208 rows (scans 1 J1331+3030, 2 J1939−6342, 9.7 min each, 8 s dumps),
56 antennas, 512 channels; 0 cells differ from the zarr. 26.8 % of cells flagged as stored. **On this cut LUNO's
WEIGHT_SPECTRUM is almost flat across channels** (median max/min within a row 1.02; the 2.7 of section 4 was a
full-band sample that includes the band edges), so arms A and U differ mainly by a per-row, per-baseline scale.
K on J1939−6342 warns of delays near the half-period on m033, m045, m050 (±2,330 ns) in one interval; the same
in every arm.

| Arm | data.weights | write_weights | calwt | calibrate | apply |
| --- | --- | --- | --- | ---: | ---: |
| A | as_is | false | false | 541.4 s | 26.5 s |
| U | uniform | false | false | 552.3 s | 35.2 s |
| Wf | uniform | true | false | 550.9 s | 28.6 s |
| Wt | (Wf's MS, `run --force apply`) | true | true | skipped | 69.6 s |

U and Wf: tables, CORRECTED_DATA and FLAG **SHA-256 identical**; Wf's WEIGHT, SIGMA and WEIGHT_SPECTRUM are 1 on
every row (arm U's MS keeps LUNO's weights). [luno/hashes.json](results/calwt-48/luno/hashes.json).

### O2, CARACal's sequence against rang: **pass** (O2-S tests the write; O2-L the reset at scale)

**O2-S (A3), S1:** WEIGHT_SPECTRUM max relative difference **4.4e-7** over 3,194,880 cells, WEIGHT 4.4e-7 over
49,920; control without the write **656** (rang resets from S1's SIGMA_SPECTRUM). So the write is what makes rang's
calwt weights equal CASA's after `initweights`, including where SIGMA_SPECTRUM is set to 1 instead of removed.
[c48_o2s.py](results/calwt-48/c48_o2s.py), [s/o2s.json](results/calwt-48/s/o2s.json).

**O2-L, the LUNO cut** (SIGMA already 1 there, so this leg does not see the write):

CASA on a copy of the cut: `initweights(ones, dowtsp)` then `applycal` with rang's K, G, B, gainfield J1939−6342,
linear, calwt true on all three (as rang's apply summary records: effective on G and B), both fields. Against arm Wt:
WEIGHT_SPECTRUM max relative difference **8.4e-7** over 352,285,480 unflagged cells; WEIGHT 8.5e-7 over 944,832
(bound 1e-5). Arm Wf (calwt false) is all 1, as CASA's `initweights` alone. [luno/o2.json](results/calwt-48/luno/o2.json).

### M, image identity: **pass**

gemclean (`-pol V -niter 0`, natural, 2,048² at 2″) on Wf's MS without `-unit-weights` against `-unit-weights` on U's
MS: all five FITS (dirty, image, model, psf, residual) **byte-identical** on both fields.

### N, noise (reported; LUNO cut, processed weights, not native L0)

Apply-calwt's dump-difference measure on CORRECTED_DATA (e = 1 ideal; lower is better; 9.39 M and 11.33 M
evaluation cells). e falls just below 1 here, as on E2-N's J1744−5144: 9.7 min scans give few estimation pairs per
block, so the held-out "ideal" is noisy; the arms compare with each other on the same cells.

| Field | A: raw LUNO weights | A: unity | Wf: written ones |
| --- | ---: | ---: | ---: |
| J1939−6342 | 0.9962 | 0.9968 | 0.9968 |
| J1331+3030 | 0.9987 | 0.9985 | 0.9985 |

Raw quintiles of |d|²w: J1939−6342 [0.54 0.94 1.23 1.27 1.02], J1331+3030 [0.96 0.99 1.00 1.01 1.03].

Dirty Stokes V robust rms (1.4826 MAD over the image):

| Field | natural A / Wf | Briggs −0.5 A / Wf |
| --- | --- | --- |
| J1331+3030 | 2.085 / 2.090 mJy (+0.3 %) | 0.429 / 0.432 mJy (+0.6 %) |
| J1939−6342 | 2.683 / 2.101 mJy (−21.7 %) | 0.290 / 0.270 mJy (−6.8 %) |

The J1939−6342 image difference is not thermal noise: N, which measures it, gives 0.06 %, and natural rms
9 × the Briggs rms on a 15 Jy source is sidelobe and leakage structure in V, which the weights redistribute (A and Wf
also differ in their calibration weights, so their CORRECTED_DATA differ). weights-48 A2 met the same limit of
V-image rms on bright calibrators.

### Verdict by section 6: **rule 2**

O1 (with A1's SIGMA_SPECTRUM deviation and its identical consequence), O2 (O2-S 4.4e-7 against a control of 656; O2-L 8.4e-7) and M pass. `data.write_weights` ships,
default `false`. No default change: rang's default already matches CASA `applycal(calwt=False)`, and the only real
data here are not native L0; on them raw and unit weights are equal in thermal noise. E2-N's native numbers
([apply-calwt.md](apply-calwt.md): raw 1.039, unity 1.078) say unit weights cost 3.7 % there.

## For the coordinator

- #48: CARACal's behaviour is now an option: `data.weights: uniform` + `data.write_weights: true` writes CASA
  `initweights(ones, dowtsp)` into the MS at apply, so the reporter's own imager would see unit weights, as after
  CARACal. Equal to CASA bit for bit (O1), and with `calwt: true` to 4.4e-7 on a katdal-shaped case where SIGMA ≠ 1 (O2-S; without the write 656) and 8.4e-7 on a LUNO cut (O2-L, SIGMA already 1 there). Default off; no default change.
- Deviation to know: CASA removes SIGMA_SPECTRUM; rang's writer cannot remove a column, so it writes 1 there
  (same numbers downstream). A `removecols` in the Rust writer would close it; not scheduled.
- Not done: native L0 (E2-N is on nash only); the reporter's block. The key is in the `data` section, so turning it
  on changes every stage's hash (flag and calibrate rerun once); moving it under `apply` would avoid that.
- Suggested answer on #48 (owner's words decide): rang-core can now leave unit weights in the MS as CARACal does
  (`data.write_weights`); on E2-N unit weights were 3.7 % worse than the raw L0 weights, so it stays opt-in; how
  the reporter's block was processed is still the open question.
