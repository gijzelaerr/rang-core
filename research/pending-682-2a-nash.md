# The cost of #682 step 2a's marks on a full UHF MS (pending-682-2a-nash)

Written 2026-12-26, before any timed run. It times an engineering change and makes no science claim. Under the coordinator's rule (2026-12-26), step 2a merges only after this timing. On glacier, 2a's overhead was 13 ms at 840 rows and 95 ms (+47 %) at 65,536 rows. Two of its parts, the selection fingerprint and the final sync, grow with the MS, so the small cut cannot give the full-size cost.

## Arms

- **B**: main `f0d0b3ca`, which is 2a's base.
- **P**: the commit of `codex/682-step2a` that holds this note (`d23c1ef3` or later; amended 2026-12-26 before any run, for the hint fix and a docs-only limits list). The harness reads it with `git rev-parse HEAD` in its own checkout and records it.

Both are built on nash with speed-main-vs-070's `speed.build`.

## The command

The command is selfcal's own model prediction on R0s: the `gemclean -predict` of round 2's model in the UHF check pair R-1. The model images (`20261226-r3m/uhf/R-1/selfcal/selfcal/ILTJ153010/round-2/image-*-model.fits`) are copied into each run.

    gemclean -predict -name <run>/model/image -size 4096 4096 -scale 2asec -channels-out 3 \
      -field 0 -j 16 -wgridder-accuracy 0.0001 -padding 1.3 <run>/run.ms

- **Input.** Each run gets its own fresh `cp -a` of `20261226-r3m/uhf/K/target-flagged.ms`: 21 GB, 439,425 rows, without MODEL_DATA, so every run adds the column.
- **Before and after.** The copy is read in full before the clock starts. It is deleted after the run's hashes are taken. Nothing else is deleted.

## Method

- **Runs.** Three interleaved pairs: `B1 P1 P2 B2 B3 P3`.
- **Hold and binding.** One exclusive `heavy_lock` hold per run, on node 1's 16 cores (`numactl --physcpubind=5,7,…,35 --membind=1`), at nice 19 and ionice -c3.
- **What is measured.**
  - From `/usr/bin/time -v`: wall time, user + sys CPU and peak RSS.
  - For P, from the `written` record in the report:
    - `mark_seconds`: preparing the mark, including the selection fingerprint;
    - `begin_seconds`;
    - `sync_seconds`: the final sync;
    - `finish_seconds`.
- **Output check.** MODEL_DATA is read back with python-casacore, and its SHA-256 is taken per block of 50,000 rows.

## Merge rule (frozen)

2a merges on this evidence only if both hold:

1. **Identical model.** MODEL_DATA's hashes are equal across all six runs.
2. **Overhead bound.** Let B̃ and P̃ be the median walls of B and P. P̃ − B̃ must be at most 2 % of B̃.

If a rule fails:

- **Rule 2:** the parts are read before any change of design: mark (fingerprint), begin, sync, finish, and the rest.
- **Rule 1:** the cause goes to the writer.
- **A failed run:** the result is "not decided".

## Where it runs

On nash, after the PR 667 timing (reader-667-nash), taking its turn in the same queue. The run root is `nash:~/rang-data/outputs/20261227-p2a/`. Before each copy, the quota must leave room for 60 G under 9,500 G. Harness: [results/pending-682-2a/nash/](results/pending-682-2a/nash/).
