# Batch run 2026-12-22: the first weekly run (nash, eso137-l)

The first batch run of `AGENTS.md`'s Claims rule (`research/batch-run.md`,
`docs/agents/batch-run.md`): `main`'s defaults against the five options waiting in
`research/batch-list.yaml`, on the nash set (`research/batch-set-nash.yaml`, ESO 137-006 L band,
flag to selfcal). The runner reads harm; each option's own arm is read here by its note's frozen
rule (section "Readings").

**Status: measured. `all` reads changed (not worse); no option is better by its note's rule.
One option (`sp-phase-least-squares`) changed the images and reads null; the other four changed
no image on this entry, so their rules could not be read: they stay on the list (see "Log").**

## The run

- Host **nash** (shared; every arm in its own `heavy_lock.py run --slots 8 --mem 40` hold,
  nice 19, ionice -c3, 8 threads; other users' jobs on the host).
- Commit `main` 00030d25, built in its own worktree `nash:~/Worktrees/rang/batch-run-1`
  (uv venv, Python 3.12, `pip install -e .[pointing,beam,test,imaging,formats,casacure]` then
  `maturin develop --release --offline`; 417 s under an 8-slot hold).
- Input: `nash:~/rang-data/batch-set/eso137-l/` (new), a copy of
  `~/rang-data/outputs/dev-img-eso-src/` (`eso137-lband-B.ms`, 73 GB, with `config-B.yaml` and
  `firstpass-avg8.yaml`): `cp -a`, 204 s, then SHA-256 of all 73 files checked against the
  source (`~/rang-data/batch-set/eso137-l.source.sha256`), 701 s in all. The chain starts from
  the flags and columns that copy carries (`research/batch-run.md` section 9, decided
  2026-12-21).
- Run root `nash:~/rang-data/outputs/20261222-batch/` (kept; see "Left").

```sh
.venv/bin/python tools/batch_run.py run --set research/batch-set-nash.yaml \
  --list research/results/batch/2026-12-22/list.yaml \
  --root ~/rang-data/outputs/20261222-batch --jobs 3 --no-share --keep-ms \
  --status outputs/status/batch-20261222.md
```

No seeds (the chain has none).

## Decisions before the run (2026-12-22, post hoc to each option's merge)

Made by the session that ran the batch, before any arm ran, because the procedure did not cover
them. Each is the smallest change that lets the row measure what its note freezes.

1. **A run-local list** ([list.yaml](list.yaml)) passed with `--list`; `research/batch-list.yaml`
   is not changed by the run, only its rows move to the log.
2. **`antenna-outliers` fitted to the entry.** The row's `flag.strategy` is a repository path
   (`research/results/antenna-outliers-186/strategy.yaml`); snel reads a strategy relative to
   the arm's `config.yaml`, so the flag stage would not have found it, and the arm would have
   read worse for a missing file. That strategy is also the shipped full-resolution one, while
   the entry flags with `firstpass-avg8.yaml` (windows divided by 8 for the 8x averaged data): the
   arm would have changed the windows as well as adding the task. The run uses
   [firstpass-avg8-antenna-outliers.yaml](firstpass-avg8-antenna-outliers.yaml), the entry's
   strategy with the one `antenna_outliers` block of the row's strategy inserted before
   `flag_autos` (as the note's section 5 inserts it), by absolute path.
3. **`sp-phase-least-squares` fitted to the entry.** The row sets `selfcal.terms` whole, to
   `[Sp least_squares, Sa]`, which on this entry would also change its schedule (Sp, Sp, Sa at
   60 s; one term per round, the last repeating) and the solints. The note's section 4 sets the
   option "on the batch set's Sp terms": the run sets `[Sp 60 s least_squares, Sp 60 s
   least_squares, Sa 60 s]`.
4. **A reference arm for `phase-lsq`.** Its note's section 4 reads the option against an arm
   with `calibrate.average_freq: true` alone, which the runner does not make. The list holds a
   sixth row, `phase-lsq-base`, that sets only that key; it is not an option, and in `all` it
   adds nothing (phase-lsq sets the same value).
5. **`--no-share`.** The list holds options at flag, calibrate and apply; the procedure asks for
   a `--no-share` root and `same` on a dev fixture before trusting a shared run of such a list.
   Selfcal is about 7,200 s of a 7,850 s chain, so sharing would save about 10 min per arm: every
   arm runs alone.
6. **`--keep-ms`** for the Stokes V image that `vdiff-reweight-417.md` section 4 reads (made from
   the final MS of `defaults` and `on-vdiff-reweight` with [vimage.sh](vimage.sh)); the other
   arms' copies are deleted by exact path after the readings.

Every arm's configuration was checked with `snel.core_config.validate` before the launch; the
first stage hash each option changes is the stage its row names (phase-lsq: calibrate).

## Pause for the G7 timing (2026-12-22, coordinator)

Round 1 (`defaults`, `all`, then the arms of galactic-hi-cal, phase-lsq and vdiff-reweight) ran
08:56 to 13:22 SAST. On the coordinator's word the runner process alone was stopped at 11:26
(the three arms ran on and wrote their own `arm.json`), and round 2 waited for the exclusive
GeMClean/WSClean timing on nash: [round2-waiter.sh](round2-waiter.sh) (bounded at 10 h) saw
`EXCLUSIVE-DONE` in that run's `chain.log` at 19:31 and started the same command, which skipped
the five finished arms and ran the other three, 19:31 to 21:47 (8,145 s). Round 2's arms ran
beside the G7 scoring, so their stage times are not comparable with round 1's.

## Harm (the runner)

`image-terms` against `defaults` (from [runner.log](runner.log); `batch.json` holds the
numbers). Ring is the residual rms at 12-25', inner the residual rms inside 10'; worse is
ring > 1.02x or inner > 1.05x; changed is a compact peak off by more than 1 %.

| Arm | Wall | Ring | Inner | Compact max | Peaks > 5σ (new) | Deepest neg. | Flagged | Files differing from `defaults` | Reading |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `defaults` | 7,330 s | | | | | | 64.432 % | | base |
| `all` | 7,733 s | 1.003 | 0.998 | 1.02 % | 7 | 1.49x | 64.410 % | 164 of 401 | **changed** |
| `on-galactic-hi-cal` | 7,622 s | 1 | 1 | 0 | 0 | 1 | 64.432 % | 1 (flag summary) | not worse |
| `on-phase-lsq` | 7,551 s | 1.002 | 1.011 | 0.42 % | 7 | 1.17x | 64.410 % | 163 | not worse |
| `on-vdiff-reweight` | 8,212 s | 1 | 1 | 0 | 0 | 1 | 64.432 % | 1 (apply summary) | not worse |
| `on-sp-phase-least-squares` | 7,999 s | 1.003 | 1.003 | 1.04 % | 5 | 1.69x | 64.410 % | 116 | **changed** |
| `on-antenna-outliers` | 7,886 s | 1 | 1 | 0 | 0 | 1 | 64.432 % | 1 (flag summary) | not worse |
| `on-phase-lsq-base` (reference) | 8,063 s | 1.002 | 1.011 | 0.42 % | 7 | 1.17x | 64.410 % | 163 | not worse |

`all` did not read worse, so there was no bisect. Stage seconds of `defaults`: flag 208,
calibrate 150, apply 83, selfcal 6,661; copy of the MS 179 s per arm (349 s with three side by
side). `on-phase-lsq` and `on-phase-lsq-base` are byte-identical (0 of 401 files differ).

## Readings (each option's own arm, its note's frozen rule)

By [read_notes.py](read_notes.py) ([notes.json](notes.json)). The residual robust rms is
1.4826 × MAD of the whole final MFS residual: `defaults` 17.877 µJy/beam.

| Option | Rule (note, section 4) | Measured | Reading |
| --- | --- | --- | --- |
| `galactic-hi-cal` | none frozen for the batch run in `l1-line-gate.md` | flag summary only: `galactic_hi` added 0 cells on 0 rows; the entry's `flag.fields` is the target, so the flag stage never touches a calibrator | **not measurable on this entry** |
| `phase-lsq` | against `average_freq` alone: better at rms ≥ 1 % lower, worse at > 1 % higher | byte-identical to `on-phase-lsq-base` (rms change 0): the key acts on `calmode p` solves, and the entry has none (its G terms are `ap`). The 163 differing files are `average_freq`'s | **not measurable on this entry** |
| `vdiff-reweight` | target Briggs -0.5 V noise ≥ 2 % lower and median compact-source flux change ≤ 1 % | the pipeline images with unit weights here (`data.weights: uniform`, task W6), so the new weights reach no pipeline product (1 file differs: the apply summary). Dirty images from each arm's MS with its own weights ([vimage.sh](vimage.sh), [iimage.sh](iimage.sh), FIELD 1, 4800² × 1.5"): V robust rms 19.09 → 18.03 µJy/beam (**-5.6 %**); I median change at `defaults`' 9 compact peaks above 50σ **3.3 %**; restoring beam 6.54" × 4.00" → 6.65" × 4.01" | **null** by the rule (flux condition fails); and the pipeline's own images do not see the option on this entry |
| `sp-phase-least-squares` | selfcal residual robust rms ≥ 1 % lower on one field, ≤ 1 % higher on any; selfcal time | rms **+0.07 %** (17.889 µJy/beam); selfcal 6,889 s against 6,661 s (round 2 ran beside the G7 scoring, so the time is not comparable) | **null** |
| `antenna-outliers` | rms ≥ 1 % lower at ≤ 2 % more data flagged | the task ran (13 steps, flag SHA-256 equal to `defaults`): 0 cells added. The input carries the flags of an earlier full run of the same strategy (64.39 % before the flag stage), so the task found nothing left to flag; rms change 0 | **not measurable on this entry** |

Wall times are one run each on a shared host; no seeds.

## What this run says about the set

Four of five options did nothing on the one entry of the nash set: it has no calibrator
flagging, no `calmode p` term, unit imaging weights, and input that is already flagged. A set
that can read them needs an entry with received flags restored (`research/batch-run.md`
section 9 point 1 names the rebuild from the archive), calibrator flagging on, and `as_is`
weights, or the options' notes must name such an entry. That is an owner decision; this run
changes neither the set nor the options.

## Files

- [list.yaml](list.yaml): the list the run read; [firstpass-avg8-antenna-outliers.yaml](firstpass-avg8-antenna-outliers.yaml).
- [batch.json](batch.json), [hashes.json](hashes.json), [runner.log](runner.log): the runner's,
  copied from the run root (both rounds' output in one log).
- [read_notes.py](read_notes.py) and [notes.json](notes.json): the options' own readings;
  [vimage.sh](vimage.sh), [iimage.sh](iimage.sh): the dirty V and I images;
  [round2-waiter.sh](round2-waiter.sh), [round2-waiter.log](round2-waiter.log).

## Left

- The run root `nash:~/rang-data/outputs/20261222-batch/` (269 GB) is kept: every arm's run
  directory, and the final MS of `defaults` and `on-vdiff-reweight` (the other six arms' MS
  copies were deleted). The input copy `~/rang-data/batch-set/eso137-l/` (73 GB) stays for the
  next run. The coordinator decides when the root goes.
- The next run passes `--previous research/results/batch/2026-12-22/batch.json` for drift.
- Owner decision: the set (above). Each option's issue gets its reading from the coordinator.
- The list's rows for `antenna-outliers` (a path snel cannot find from an arm) and
  `sp-phase-least-squares` (a schedule replaced whole) needed fitting before they could run;
  [list.yaml](list.yaml) shows the fitted forms.
