# The batch run: `tools/batch_run.py`

2026-12-12. **Status: rule written before the code (sections 1 to 6); nothing measured.** The
tool that reads the second step of `AGENTS.md`'s Claims rule (owner, 2026-12-12;
[eval-ladder.md](eval-ladder.md) section 3): options merged on a cut wait in
[batch-list.yaml](batch-list.yaml); a full-size run on `main` compares the defaults with the
options switched on. Engineering, not a quality claim: it merges on tests and the validation of
section 6. Later changes are dated.

## 1. Two gaps in the rule, settled here

The rule says "better under the options' frozen rules: the claim is recorded; worse: the list is
bisected by halves".

- **What the combined arm is read on.** Each option's frozen rule fits its own arm, not a
  bundle. The combined arm is read on fixed terms per entry of the set (section 3), and only for
  harm: **worse**, **changed** or **not worse**. The runner never reads "better".
- **Which option gets a claim.** A claim is read on that option's own arm (only that option
  on), by its note's frozen rule, by the session that owns the note. The runner makes that arm
  and keeps its products; it does not read the note's rule.

`AGENTS.md`'s Claims text is the one the owner approved on 2026-12-12 and is not changed by this
branch; the two points above are how the runner reads it. A clearer wording is proposed to the
owner, not applied: "the run is read for harm only; worse: the list is bisected by halves and
the culprit stays off; not worse: each option gets its own arm and its note's frozen rule is
read there". `AGENTS.md` says a row goes in `research/batch-list.md`: that page now gives the
fields, and the rows themselves are in `batch-list.yaml`.

## 2. Arms

Per entry of the set, at one commit of `main`:

| Arm | Options on | When |
| --- | --- | --- |
| `defaults` | none | always |
| `all` | every waiting option | the list is not empty |
| halves | half of a group that read worse | `all` reads worse and holds more than one option |
| `rest` | all but the culprits | after a bisect that left options over |
| one per option | that option | `all` does not read worse, more than one option, at most `--singletons` (6) |

- Bisect by halves: a group that reads worse is split in two (list order); each half that reads
  worse is split again; a group whose halves both read not worse is an **interaction** and is a
  culprit as a group. A culprit stays off and its row goes to the log as worse. At most 2N arms.
- Two options that set one key to different values cannot both be on: the run refuses the list
  and names the pair. List keys (`image.extra_args`) are appended, in list order.
- Every arm is the whole chain of the entry on its own copy of the MS, in its own directory,
  under one hold of the heavy lock with the entry's slots and memory, `nice -n 19 ionice -c3`
  on Linux. An arm that finished is not run again (`arm.json`). No stage is shared between
  arms in this version.
- A stage that exits non-zero makes the arm **worse**.

## 3. Terms

`image-terms` (real data; the terms and thresholds of `wide-mask.md` section 2, frozen there
2026-12-06, in `tools/image_terms.py`), arm against `defaults`, on the entry's final image:

1. ring rms of the residual, 12-25';
2. residual rms inside 10';
4. the 20 brightest compact sources of `defaults`, the arm's pixel against `defaults`'.

**Worse:** (1) > 1.02x or (2) > 1.05x. **Changed:** not worse and a compact peak off by more
than 1 % (wide-mask counts this as worse for a mask; for a calibration option a flux change can
be the point, so it goes to the option's own reading). **Not worse:** otherwise. Reported, not
read: residual peaks above 5 sigma, negative model flux, deepest negative, model flux, wall
times, flagged fraction where the run reports it. An entry may set the radii for a small image.

`a1-truth` (simulated entries, for the validation only): E and B of `eval-ladder.md` section 7;
worse when E rises by more than 2 % or B by more than 0.005.

## 4. Drift of `main`

Each batch run archives `batch.json`: per entry the commit, the SHA-256 of every file of the
`defaults` run directory (logs and time stamps left out, as `tools/dev_bench.py`) and its terms.

- Next run: equal hashes, no drift. Otherwise the new `defaults` is read against the old one on
  the terms of section 3 (its peaks at the old positions) and the count of differing files is
  reported with the CHANGELOG's behaviour changes between the two commits.
- **Worse** drift is bisected over the first-parent commits between the two runs: the test at a
  commit is "its `defaults` hashes equal the old run's". `batch_run.py drift` keeps the
  bookkeeping and names the next commit; the build of that commit (worktree, venv, extension)
  is the session's, as in `docs/agents/dev-fixtures.md` section 1.

## 5. The set and the schedule (owner decisions, proposed)

- The set is a YAML file on the host (`--set`): per entry the MS, the configuration, the stages,
  the scorer, slots and memory. Proposed for nash: the ESO 137-006 L band chain through selfcal
  (the showcase) and one UHF block; not fixed here, and no run is scheduled by this branch.
- Proposed cadence: weekly, started by the coordinator when the list is not empty or `main`
  holds a behaviour change since the last run.

## 6. Validation (before the merge)

On glacier, one simulated observation of `eval-ladder.md` (a1-mid, seed 1, truth-calibrated
target), entry of one stage (image), scorer `a1-truth`, the list K1, I1, I4 of that note as
stand-in options:

- predicted: `all` worse; the bisect names K1 and I4, each alone, and leaves I1; `rest` (I1)
  not worse;
- a second `defaults` arm in another root has equal hashes (no drift), and a `defaults` with
  one changed setting is reported as drift;
- unit tests for the plan, the conflict check, the bisect (single culprits, an interaction, no
  culprit), the terms and the drift search.

Not validated here: a full-size run, nash, the `image-terms` scorer on real data (it is read on
the ESO 137-006 cut fixture first), a drift bisect over real commits.

## 7. Result

None yet.
