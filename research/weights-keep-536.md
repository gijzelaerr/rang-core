# Keep the archive weights: a weight version before the first weight write (issue #536)

2026-12-15, cloud. Correctness and I/O, not scientific work. Every value rang writes into the MS is
unchanged. What changes is that the weights it replaces are kept.

## 1. What happened

A real MeerKAT run (Killick, ra-ng testing space, 2026-12-15) used `apply.reweight` (`stokes_v`,
`chanbin` 16, `timebin` scan). That replaced WEIGHT_SPECTRUM and WEIGHT on the polcal field in place,
and no copy of the original weights survived. The data had to be fetched again.

## 2. Root cause

Three stages write the weight columns of the input MS. All three go through
`core_writeback.WriteBack.write`:

| stage | writes | copied from | since |
| --- | --- | --- | --- |
| `apply.reweight` (`rang.reweight.stage`) | WEIGHT_SPECTRUM, WEIGHT | CASA `statwt` | 0.4.0 (#55) |
| `apply` with `calwt` on a G, T or B table (`rang.applycal`) | WEIGHT, WEIGHT_SPECTRUM, reset from SIGMA | CASA `applycal` | 0.1.0 |
| `data.write_weights` (`rang.initweights.ones`) | WEIGHT, SIGMA, WEIGHT_SPECTRUM, SIGMA_SPECTRUM | CASA `initweights(wtmode='ones')` | #48 |

`WriteBack` saves FLAG and FLAG_ROW as the CASA flag version `rang_original` before its first
write. It saves nothing else. Each stage copied its CASA task's in-place behaviour, and the notes that
designed them (`apply-reweight.md`, `calwt-48.md`, `apply-calwt.md`) never weighed keeping the
originals. `data.write_weights`' help text even says "the original weights are not kept".

This is worse on MeerKAT than the CASA precedent suggests. katdal's WEIGHT_SPECTRUM carries
per-channel information, the bandpass shape of the L0 weights (`apply-reweight.md` line 6). SIGMA is
per row and does not hold that. So once calwt or reweight has run, the original cannot be rebuilt from
anything left in the MS. Flags have a version that can be restored, but weights do not.

## 3. Design and why

The owner's words (2026-12-15): "lets not overwrite". He was answering the proposal to save the
original weights the first time rang changes them, the way flag versions work, and add a restore
command. Two designs keep the archive weights.

- **A, a weight version.** Before the first write of any weight column in a `WriteBack` session,
  WEIGHT, SIGMA, WEIGHT_SPECTRUM and SIGMA_SPECTRUM, as present when the session began, are saved
  once as `<ms>.flagversions/weights.rang_original`. Stages then write the columns as now, and
  `rang-core weightversions MS restore` puts the originals back.
- **B, new columns.** rang never writes the archive columns. It writes its weights to columns of its
  own, and every reader inside rang prefers them.

**A is chosen.**

1. It is the design the owner said yes to.
2. It has one choke point. `WriteBack._put` is the only place the three stages write weights, so the
   save cannot be missed. B needs every reader of weights in rang (imaging, selfcal, calibrate,
   lightcurve, the line chain, split and the MSv4 converter, about 30 call sites) to pick the right
   column. A single missed reader would silently image with archive weights after a reweight. That
   is a scientific error with no error message.
3. Tools outside rang read WEIGHT_SPECTRUM, among them WSClean, CASA tclean and the users' own
   scripts. Under A they see the weights rang used, as with CASA's tasks. Under B they would silently
   ignore the reweighting.
4. Both cost the same disk: one more float32 per visibility for WEIGHT_SPECTRUM, about half of DATA.
   A spends it only on an MS whose weights rang changes, and only once. A flag-only run saves
   nothing.

The rules of A:

- **Once.** The version is written only when it does not exist. A later session never replaces it,
  so it always holds the weights as they were before rang first changed them. That matches
  `rang_original` for flags.
- **Before any weight is written.** The save runs inside the first weight `_put`, before the put. A
  save that fails (a full disk, say) raises, and no weight is written.
- **Columns as found.** The version holds the weight columns the MS had when the session opened. A
  WEIGHT_SPECTRUM that the session adds (`ensure_column`) is rang's and is not saved. Restore writes
  the saved columns back. rang's table writer cannot remove a column, so a spectrum column that the
  version lacks is set to its row column repeated over channels (WEIGHT for WEIGHT_SPECTRUM, SIGMA
  for SIGMA_SPECTRUM). That is what readers take when the column is absent, and it is what
  `ensure_column` initialises it to.
- **Durable.** As flag versions: written under a temporary name, read back and compared, fsynced,
  then renamed.
- **Next to the flag versions** in `<ms>.flagversions/`, the directory rang's write-back already
  owns, so the MS and its backups travel together as they do for flags. CASA's `flagmanager` lists
  only `FLAG_VERSION_LIST` and ignores the `weights.*` tables.

## 4. Checks (ordinary checks, no frozen rule)

- Every MS column value written is byte-identical to main. Only the new version table is added.
- Tests:
  - reweight, calwt and initweights each save the version once, with the original values;
  - a second session keeps the first version;
  - a flag-only session saves none;
  - an added WEIGHT_SPECTRUM is not in the version;
  - restore gives back the original bytes;
  - a failing save writes no weight.

## 5. Not done

- MSv4 stores. A store's apply does not write weights, and `apply.reweight` and
  `data.write_weights` are refused on a store (`core_pipeline.store_apply_problems`), so there is
  nothing to keep.
- Weights already overwritten before this change cannot be recovered. They need the archive again.
