# Batch list: options waiting for the next batch run

`AGENTS.md`, Claims (owner, 2026-12-12; [eval-ladder.md](eval-ladder.md) section 3): scientific
work merges behind an option, off by default, on its frozen rule read on a cut. Each such option
gets a row in [batch-list.yaml](batch-list.yaml). The batch run (`tools/batch_run.py`, rule in
[batch-run.md](batch-run.md)) compares `main`'s defaults with `main` plus every waiting option,
full size; its reading moves the row to the log below.

**Status:** the runner is built and validated on a simulated observation with stand-in options
(batch-run.md section 7); since 2026-12-14 arms share the stages they agree on and the table
holds the flagged fraction (sections 8 and 10, checked on a dev fixture on nash). The set of
full-size runs is proposed as [batch-set-nash.yaml](batch-set-nash.yaml), owner to confirm, and
the schedule is proposed, not fixed (owner decisions); no batch run has been made.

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
