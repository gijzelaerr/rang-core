# The batch run: `tools/batch_run.py`

2026-12-12. **Status: built; validated on a simulated observation with stand-in options (section 7). No full-size run, no run on nash, set and schedule not fixed.** The rule (sections 1 to 6) was written before the code. The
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
| `rest` | all but the culprits | after a bisect that left options over; a rest that reads worse is bisected again |
| one per option | that option | for the options left on (all of them when `all` does not read worse), more than one, at most `--singletons` (6) |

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

## 7. Result (2026-12-12)

Host glacier (shared 4-slot holds beside other sessions' checks, `main` 43cbbe8e's extension),
run root `D:/rang/outputs/batch-runner-20261212`, archive
[results/batch-runner](results/batch-runner/README.md). Cut timings.

**Arms and bisect: as predicted.** One `run`, 6 arms, 362 s of wall time with the lock waits:

| Arm | Options on | Wall | E | B | Reading |
| --- | --- | ---: | ---: | ---: | --- |
| `defaults` | - | 81 s | | | base |
| `all` | K1, I1, I4 | 27 s | +316 % | -0.0092 | worse |
| half | K1, I1 | 38 s | +316 % | -0.0092 | worse |
| `on-I4` | I4 | 77 s | +7.4 % | -0.0001 | worse |
| `on-K1` | K1 | 31 s | +316 % | -0.0092 | worse |
| `on-I1` (the rest) | I1 | 86 s | -1.9e-6 | -5e-7 | not worse |

Culprits K1 and I4, each alone; I1 left and confirmed not worse. The numbers are the
scorecard's for seed 1 (`eval-ladder.md` section 10). The `image-terms` scorer on the same
images reads the same: K1 worse (ring rms 16.8x), I4 worse (1.40x, inner 1.51x), I1 not worse
(every ratio 1.0); 20 compact sources found.

**Drift: the first hashing failed the prediction, fixed, then as predicted.**

- First try (runs 1 to 3): a second `defaults` differed from the first in 4 of 32 files: the
  receipts (time in the name), the resolved configuration and two reports holding the arm's
  path. The runner hashed the whole run directory.
- Fix (dated 2026-12-12, after that reading): hash only what the stages wrote
  (`<run>/<stage>/`), JSON without times, hosts and versions and with the arm's folder as
  `<out>`, as `tools/dev_bench.py` does; a unit test holds it.
- After the fix (runs 4 to 6): a second `defaults` 0 of 28 files, "no drift"; `defaults` with
  `image.mgain: 0.7` 28 of 28, reported as drift; `drift` on two runs of one commit says the
  difference is not a change of `main`.

Unit tests (27): the list's checks, conflicts, set and append, the bisect (single culprits,
two, an interaction inside a half and across halves, at most 2N arms), the plan of arms, the
log rows, the drift search, the hashing, the terms on synthetic images.

**Fixed after a review of the finished tool (2026-12-12, after the runs above; unit tests
only).** With more than three options and a culprit, the options left had no arm of their own
and the log read them on `all` ("worse with the others on"); a rest that read worse was
recorded and not bisected. Now the rest is bisected until it does not read worse, the options
left get their own arms, and a row is never read on `all` once `all` read worse (four tests:
five options with one culprit, with a short `--singletons`, a pair across halves, a pair inside
one half). The live run above (three options) did not reach these paths.

**Found on the way.** The validation ran from the main checkout's venv; on Windows a running
stage holds `python/rang/_core.pyd` open, and the coordinator's merge check could not rebuild it
(13:51-13:58). `docs/agents/batch-run.md` now says: the commit's own worktree venv, never the
main checkout's.

**Not validated:** a full-size run; nash (`nice`, `ionice`, the quota reading); the
`image-terms` scorer on real data; a chain of more than one stage through the runner (the
stages are the scorecard's, run there one by one); the drift bisect over real commits (the
search is unit-tested, the builds are the session's); arms side by side beyond `--jobs 2`.

## For the coordinator

- Branch `batch-runner`, stacked on eval-ladder's de15d5ee. New: `tools/batch_run.py`,
  `tools/image_terms.py`, `tools/dev_img_cut.py`, `research/batch-list.yaml`,
  `docs/agents/batch-run.md`, this note, `research/dev-img-eso.md`, tests, the archive. Changed:
  `tools/dev_fixtures.py` (two entries, a per-fixture source), `research/batch-list.md`,
  `docs/agents/dev-fixtures.md` (section 5), `docs/agents/propose-and-measure.md`,
  `docs/agents/index.md`. `AGENTS.md` is not changed by this branch.
- Owner decisions, proposed in section 5: the set of full-size entries on nash, the cadence,
  and whether to take the clearer Claims wording of section 1.
- `dev-img-eso` is not built. nash answered again on 2026-12-12, and showed the calibrated
  source and the full-size images are gone (`dev-img-eso.md`, amendment A1): regenerate arm B's
  data (about 3 h), full-size M0 and M1, `dev_fixtures.py build dev-img-eso --source ...`, then
  `dev_img_cut.py hindcast`; 6 to 7 h on nash, its own session. The cut is a fixture only if
  the note's section 5 accepts it.
- Issues to file: sharing stages between arms (an image option reruns the whole chain here);
  the nash set file once the set is fixed; a `rang-core` report of flagged fraction for the
  runner's table.
