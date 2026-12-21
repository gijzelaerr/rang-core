# Make a batch run

For: the coordinator, or a session it asks, when options wait in
`research/batch-list.yaml` or `main` holds a behaviour change since the last
batch run. Ends in a `batch.json`, the rows for the log of
`research/batch-list.md`, and a timing row in `research/tool-timings.md`. The
rule is `research/batch-run.md`; `AGENTS.md` (Claims) says what the run is for.

The run reads harm only. A claim is read on the option's own arm, by its
note's frozen rule, by the session that owns the note.

## 1. Before

- The venv and extension of the commit under test, in its own worktree (on
  nash the main checkout moves with every push). The runner uses the Python
  it runs under for every stage.
  Never the main checkout's venv: on nash it moves under the run, and on
  Windows a running stage holds `_core.pyd` open, so the coordinator's check
  cannot rebuild it.
- The set file of the host: the entries the options are read on (fields in
  the docstring of `tools/batch_run.py`). The fixed set is an owner decision
  (`research/batch-run.md` section 5). For nash,
  `research/batch-set-nash.yaml` is **proposed, owner to confirm**: do not
  call a run on it the weekly batch run before the owner has fixed it, and
  read its open points first (both MS are another task's working copies).
- `python tools/batch_run.py plan --set <set.yaml>` lists the options, names
  two that cannot both be on, and checks that every MS is there.
- A run root on the data disk (`~/rang-data/outputs/<date>-batch` on nash,
  `D:\rang\outputs\<date>-batch` on glacier): each arm copies the MS, and
  so does each checkpoint of shared stages (below). The runner refuses a
  root without room for `--jobs` copies and makes no checkpoint without
  room for one more; on nash it reads `quota`, since `df` misleads there.

## 2. Run

```sh
<venv>/bin/python tools/batch_run.py run --set <set.yaml> --root <root> \
  --jobs 2 --status outputs/status/batch-<date>.md \
  [--previous <last run>/batch.json]
```

Do not wrap it in the heavy lock: each arm, and each checkpoint, takes its
own hold with the entry's slots and memory (and `nice -n 19 ionice -c3` on
Linux). An arm that finished is not run again, and neither is a checkpoint
whose MS is still there, so a stopped run is started with the same command.

Stages that arms agree on run once (`research/batch-run.md` section 8). The
runner takes `snel.core_config.stage_hash` of every stage of each arm's
configuration; where the list holds an option that first changes stage k,
the state before stage k (MS, flag versions, run directory) is kept in
`<root>/<entry>/shared/<stage>-<key>/`, and every arm whose hashes agree up
to there copies it and runs the rest. An image option then reruns image and
selfcal only. The checkpoints are deleted when the entry is done
(`--keep-ms` keeps them). `--no-share` runs every arm alone: use it when the
root has no room for the extra copies, and with `--hash-ms` in a second root
to check that sharing changes no byte. Do that on a dev fixture before the
first shared run of a list with an option at flag, calibrate or apply (only
cuts before image and selfcal were checked on real stages), and after snelkat
changes what its reports record about their own paths or files:

```sh
python tools/batch_run.py same <root A>/hashes.json <root B>/hashes.json
```

Each line of the table ends with the flagged fraction of the arm's final MS
and its difference from `defaults` in percentage points (per field in
`batch.json`), and with the stages the arm took from a checkpoint. The
flagged fraction is reported, not read.

| `all` reads | The runner then | You then |
| --- | --- | --- |
| worse | bisects by halves, runs the rest without the culprits | move each culprit's row to the log as worse; its note records the reading; the option stays off |
| changed or not worse | runs one arm per option (up to `--singletons`) | read each option's own arm (`<root>/<entry>/on-<id>/`) by its note's rule; record the claim or the null in the note; move the row to the log |

A default never changes at a batch run: a better option goes to the owner.

## 3. Drift of `main`

With `--previous`, the run compares the hashes of the `defaults` run
directory with the last run's. Equal: no drift. Worse on the terms: bisect
over the commits between the runs,

```sh
python tools/batch_run.py drift <old>/batch.json <new>/batch.json --entry <name> \
  [--mark <commit>=same|changed ...]
```

which names the next commit to build; run `--only-defaults` there in a new
root, compare with `drift <old>/batch.json <that root>/batch.json`, and mark
the commit `same` (no file differs) or `changed`, until it names the first
changed commit. A change the CHANGELOG lists under behaviour changes is
explained, not bisected.

## 4. After

Archive `batch.json` and `hashes.json` under `research/results/batch/<date>/`, add the log rows
and the timing row, delete the run root (exact paths), and post the reading on
each option's issue.
