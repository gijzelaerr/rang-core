# The batch run: `tools/batch_run.py`

2026-12-12. **Status: built; validated on a simulated observation with stand-in options (section 7). 2026-12-14 (issue #510): arms share the stages they agree on, checked on a dev fixture on nash (section 8); a set file for nash is proposed, owner to confirm (section 9); the table holds the flagged fraction (section 10). No full-size run, set and schedule not fixed.** The rule (sections 1 to 6) was written before the code. The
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
  arms in this version. (Changed 2026-12-14: section 8.)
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
  (2026-12-14: written out as [batch-set-nash.yaml](batch-set-nash.yaml), still proposed;
  section 9.)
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

## 8. Shared stages (2026-12-14, issue #510)

The rule, written with the code while the unshared root ran on nash and before any shared
result was read; committed with the result (786a8e7f), so git does not show the order.
Engineering: it merges on tests and on byte-identity on a cut.

- **When two arms agree.** For each arm the runner takes `rang.core_config.stage_hash` of every
  stage of the arm's configuration: the hash rang itself uses to decide that a finished stage
  need not run again (the sections the stage depends on, resource keys left out). The key of
  the state after stage k is the SHA-256 of the entry, the build and the hashes of stages 1 to
  k. `image`'s own hash does not hold `calibrate`'s settings; its place in the chain does. Two
  arms agree up to stage k when those keys are equal. An option's listed `stage` is not
  trusted: the runner prints a line when the first hash an option changes is of another stage.
- **Where checkpoints go.** Only before a stage that is the first one some option of the list
  changes (never before the first stage). Every arm passes those cuts: at each it takes the
  checkpoint with its key, or makes it. A checkpoint is the chain's whole state (the MS, its
  flag versions, its run directory) in `<root>/<entry>/shared/<stage>-<key>/`, made once
  however many arms ask, under its own hold of the heavy lock.
- **Branching.** The arm copies the three trees and runs its remaining stages. A run directory
  is bound to its MS by path (`state.json`), so the checkpoint's folder is rewritten as the
  arm's in the JSON, YAML and text files of the run directory and the flag versions; tables
  and images are copied as they are.
- **Disk.** One more copy of the MS per checkpoint (real copies: nash's `/home` is ext4, no
  reflink). No checkpoint is made without room for `--jobs` + 1 copies; the arm then runs the
  rest alone. Checkpoints are deleted when the entry is done. `--no-share` runs every arm alone.
- **Decision rule.** On a dev fixture, the same arms in a `--no-share` root and a sharing root:
  every arm's hashes equal, 0 files differing, over the stage outputs (as section 4) and every
  file of the arm's final MS and flag versions (as `tools/dev_bench.py` hashes them;
  `--hash-ms`). Any differing file: sharing does not merge as the default.

**Result (2026-12-14, host nash; cut timings).** Fixture `dev-smoke` with the configuration
`dev-smoke-sky` of `tools/dev_bench.py` (298,809 rows, 256 channels, 3.8 GB; flag, calibrate,
apply, image, selfcal), `score: none`, two stand-in options (not waiting options:
`batch-list.yaml` is empty): `mask4` (`image.auto_mask: 4.0`) and `sp60` (`selfcal.terms`
Sp at `solint` 60). Four arms: `defaults`, `all`, `on-mask4`, `on-sp60`. `--jobs 1 --hash-ms`,
every arm and checkpoint in its own shared hold of 10 slots and 32 GB, nice 19, ionice -c3,
10 threads; rang built from `main` 0be3a328 in the run root (the branch changes no code of
`python/rang` or the core). Archive: [results/batch-510](results/batch-510/README.md).

| Run | Wall | Stage seconds run | Copies | Files differing from the arms run alone |
| --- | ---: | ---: | ---: | --- |
| alone (`--no-share`) | 1,560 s | 1,379 s | 14 s | - |
| shared, first try | 1,235 s | 1,012 s | 53 s | **2 of 402 in every arm** |
| shared, after the fix | **956 s** | 730 s | 54 s | **0 of 402 in every arm** |

- **The first try failed the rule, and the failure was a real one.** In every arm
  `selfcal/summary.json` and `selfcal/<field>/round-1/image-report.json` differed: selfcal did
  not reuse the image stage's images for its round 1 and imaged again (selfcal 170-176 s
  against 99-102 s alone). rang reuses them only when the files still have the SHA-256 that
  image's summary recorded, and the copy had rewritten the path inside `image-report.json`
  without updating that record. The other 400 files, the MS and the images among them, were
  equal.
- **Fix (after that reading):** a report that records the digest of a rewritten file gets the
  file's new digest, and so on for the reports that record that one (a unit test holds it).
  Second run: 0 of 402 files differ in each of the four arms (307 stage outputs, 68 files of
  the final MS, 27 of its flag versions); the two `hashes.json` are the same bytes.
- **The hashes do tell arms apart:** against `defaults`, `all` differs in 64 files, `on-mask4`
  in 55, `on-sp60` in 29 (MS and selfcal files only), in both roots.
- **Time.** 604 s of 1,560 s saved (39 %; 1.63x) on four arms: three checkpoints (after apply;
  after image at each of the two image settings), flag, calibrate and apply run once
  (175 s) instead of four times, image twice instead of four times, selfcal in every arm;
  676 s of stages not run again, against 40 s more copying (20 s for the checkpoints, and 8 to
  9 s per arm from a checkpoint against 3.4 s from the fixture). Both walls hold about 40 s
  per arm of `--hash-ms` hashing. One run per arm on a shared host; the alone root ran first.
- **What the saving depends on.** It is all of flag, calibrate and apply here because both
  options act at image or later. An option at flag or calibrate shares nothing after its
  stage, and a list with only such options makes no checkpoint.

**Not validated:** a checkpoint before calibrate or before apply on real stages: the run had
cuts before image and before selfcal only, and the first try shows rang has reuse that
depends on paths and digests, which the unit test's stand-in stage cannot predict. **The first
list that holds an option at flag, calibrate or apply runs the `--no-share` root and `same` on
a dev fixture before its shared run is trusted** (a changed byte in `defaults` would read as
drift of `main`). Also not validated: a full-size MS (the copies are then the cost: 289 GB per
checkpoint for the UHF block); arms side by side (`--jobs 2`) waiting on one checkpoint outside the unit test; a
checkpoint refused for room, outside the unit test; Windows (the rewrite of paths is
unit-tested there, the stages were not run from a checkpoint). The check is on one build:
when rang changes what its reports record about their own paths or files, run the two roots
and `same` again before trusting a shared run.

## 9. The nash set file (2026-12-14, proposed, owner to confirm)

**Decided 2026-12-21** (chosen by the coordinator on the owner's go-ahead, reversible): the weekly set is the
ESO 137-006 entry alone, on its own copy under `~/rang-data/batch-set/`. It starts from the flags that copy
carries; they are the same for every arm. The UHF entry leaves the weekly set (about 50 h per chain). The run
takes shared slots and never an exclusive hold. The text below is the proposal as it was.

**First run 2026-12-22** ([results/batch/2026-12-22](results/batch/2026-12-22/README.md)): eight arms, `--no-share`, `all` changed but not worse, no option better. Four of the five options changed no image on this entry (no calibrator flagging, no `calmode p` term, unit imaging weights, input already flagged), so the set as decided cannot read them; choosing a set that can is open for the owner.

[batch-set-nash.yaml](batch-set-nash.yaml) writes out section 5's proposal: `eso137-l` (ESO
137-006, L band, flag to selfcal) and `uhf-1752418159` (the block of UHF gate run D, flag to
selfcal), both scored on `image-terms`. **It is a proposal: the owner has not chosen the
entries or the cadence, and no batch run has been made with it.** `plan --set` on nash
(2026-12-14) finds both MS (77.7 GB and 288.8 GB). Open, for the owner:

1. **The inputs are another task's working copies.** `eso137-lband-B.ms` is the MS after the
   regenerated arm B run of `dev-img-eso.md` (A1); `1752418159.ms` is gate run D's MS after
   its selfcal. Flags, CORRECTED_DATA and MODEL_DATA are as those runs left them, so the
   chain would start from flagged, calibrated data, and either directory can be cleaned by
   its task. A fixed set needs copies of its own (proposed `~/rang-data/batch-set/`) with the
   received flags back: the UHF block has `rang_original` in its flag versions; the ESO copy
   has no flag versions, so it needs the rebuild from the archive (the averaging build took
   3,370 s on nash, `dev-img-eso.md` section 6).
2. **The UHF entry does not fit a week as it stands.** The gate's chain is a 50 h run
   (`docs/agents/dev-fixtures.md`); `defaults` and `all` are then four days before any
   bisect, on 289 GB per copy. With section 8 an image or selfcal option shares flag,
   calibrate and apply, which helps only those options. Choices: fewer arms on that entry
   (`--singletons 0`), a cut of the block, or a slower cadence than the ESO entry (2 h 12 min
   to 2 h 47 min per chain).
3. **Slots and memory** are the bookings of the runs the configurations come from, not measured
   through the runner. **Cadence** stays as proposed in section 5.

## 10. Flagged fraction in the table (2026-12-14, issue #510)

Section 3 lists the flagged fraction as reported, not read, "where the run reports it"; no
stage reports one for the MS. The runner now reads it itself from each arm's final MS before
the copy is deleted: FLAG, with FLAG_ROW's rows counted whole, in row chunks of 1 GiB of
cells, in all and per field. `batch.json` holds both and the seconds the read took; each line
of the table ends with the total and its difference from `defaults` in percentage points. It
is not part of any reading. A `rang-core` report of the same number would save the read; that
is `python/rang/`'s to add, not this tool's.

**Result (2026-12-14, nash, the run of section 8).** 40.416 % in each of the four arms
(J1939-6342 35.67 %, J1331+3030 88.50 %, J1609+2641 66.08 %, the target ILTJ153010 22.10 %),
so +0.000 pt for both stand-in options, which flag nothing; the read took 0.95 s per arm on
the 3.8 GB cut. On the fixture itself (received flags, 15.130 %) the total and the four
per-field fractions equal python-casacore's count of `FLAG | FLAG_ROW` to every printed
digit. Not timed at full size.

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

**2026-12-14, branch `batch-510` (issue #510), for the coordinator.**

- Changed: `tools/batch_run.py` (shared stages, `--no-share`, `--hash-ms`, `same`, the flagged
  fraction, `hashes.json`; an arm's MS copy is made writable, since a fixture's is read-only,
  and its flag versions are deleted with it), `tests/test_batch_run.py`,
  `docs/agents/batch-run.md`, `research/batch-list.md`, this note. New:
  `research/batch-set-nash.yaml` (proposed), `research/results/batch-510/`.
- Checks: `tools/check_all.py --quick` on glacier, and CI on the branch; the oracle and archive
  gates are left to the merge check (no code of `python/rang`, `core/` or `src/` changed).
- Owner decisions, still open: the set (section 9, with its three points), the cadence, and the
  Claims wording of section 1.
- Left of issue #510: the `dev-img-eso` build and hindcast were done on 2026-12-13
  (`dev-img-eso.md` section 6, not accepted); nothing else.
- Could be filed: a `rang-core` report of the MS's flagged fraction (section 10); reflink or
  hard-link checkpoints where the file system has them (section 8, disk).
