# Batch list: options waiting for the next batch run

`AGENTS.md`, Claims (owner, 2026-12-12; [eval-ladder.md](eval-ladder.md) section 3): scientific
work merges behind an option, off by default, on its frozen rule read on a cut. Each such option
gets a row in [batch-list.yaml](batch-list.yaml). The batch run (`tools/batch_run.py`, rule in
[batch-run.md](batch-run.md)) compares `main`'s defaults with `main` plus every waiting option,
full size; its reading moves the row to the log below.

**Status:** the runner is built and validated on a simulated observation with stand-in options
(batch-run.md section 7); since 2026-12-14 arms share the stages they agree on and the table
holds the flagged fraction (sections 8 and 10, checked on a dev fixture on nash). The set of
full-size runs is [batch-set-nash.yaml](batch-set-nash.yaml): since 2026-12-21 the ESO 137-006
entry alone, weekly. First batch run 2026-12-22 ([results/batch/2026-12-22](results/batch/2026-12-22/README.md)): four of its five options changed nothing on that entry and wait for a set that can read them.

## Waiting

The rows are the `options` of [batch-list.yaml](batch-list.yaml), one per option:

| Field | Meaning |
| --- | --- |
| `id` | short name; its own arm is `on-<id>` |
| `stage` | the first stage whose result it changes (flag, calibrate, apply, image, selfcal) |
| `set` | configuration keys (dotted) and the values that switch it on |
| `append` | list keys (`image.extra_args`) and the items it adds |
| `note` | the `research/` note with the frozen rule its claim is read on |
| `cut` | the cut and the rule's reading on it at the merge |
| `merged` | the merge commit |

Two options that set one key to different values cannot wait together: the second one's branch
says so in its note and waits for the first one's reading.

## Log

One row per option and entry of the set, printed by the run; the decision column is filled by
whoever reads the option's own arm by its note's rule.

| Batch run (date, commit, entry) | Option | Reading | Decision |
| --- | --- | --- | --- |
| no batch run (2026-12-15, owner decision on #458) | xf-calwt | removed before a batch run: the owner turned `calibrate.xf_calwt` on by default on the case in research/xf-calwt-458.md section 5 | default on; `xf_calwt: false` keeps the old weighting |
| 2026-12-22 `v0.7.0-26-g00030d25` eso137-l | sp-phase-least-squares | changed alone (compact peak 1.04 %), not worse; fitted to the entry's Sp, Sp, Sa schedule | null by sp-phase-from-ap-533.md section 4: residual robust rms +0.07 %; removed from the list, stays off |
| 2026-12-22 `v0.7.0-26-g00030d25` eso137-l | galactic-hi-cal | not worse alone; 0 cells flagged (the entry flags the target only) | not measurable on this entry; stays on the list |
| 2026-12-22 `v0.7.0-26-g00030d25` eso137-l | phase-lsq | not worse alone; byte-identical to the average_freq-only arm (no calmode p term) | not measurable on this entry; stays on the list |
| 2026-12-22 `v0.7.0-26-g00030d25` eso137-l | vdiff-reweight | not worse alone; no pipeline product changed (unit imaging weights) | null by vdiff-reweight-417.md section 4 on dirty images with the MS weights (V rms -5.6 %, compact flux 3.3 %); the pipeline images do not see it here; stays on the list |
| 2026-12-22 `v0.7.0-26-g00030d25` eso137-l | antenna-outliers | not worse alone; 0 cells added (input already flagged), fitted to firstpass-avg8 | not measurable on this entry; stays on the list |
| no batch run (2026-12-25, owner decision) | minor-psf-n | removed before a batch run: a deep clean without a mask can diverge (research/minor-psf-158.md, last section) | option removed from gemclean |
