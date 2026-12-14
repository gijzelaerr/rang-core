# batch-510: shared stages, the flagged fraction and a proposed nash set (2026-12-14)

Archive of [batch-run.md](../../batch-run.md) sections 8 to 10 (issue #510). Engineering: the
batch runner's arms share the stages they agree on, the table holds the flagged fraction, and
a set file for nash is written out as a proposal. No quality claim, no batch run.

**Status: implemented; measured on a cut on nash. The set file is proposed, owner to confirm.**

## The run

Host **nash** (shared: every arm and checkpoint in its own `heavy_lock.py run --slots 10
--mem 32` hold, nice 19, ionice -c3, 10 threads; other jobs on the host). Run root
`nash:~/rang-data/outputs/20261214-batch-510/` (removed after the run). rang 0.6.0 built there
from `main` 0be3a328 (`maturin develop --release --locked`, 388 s); the runner at 3bc30172
(alone, first shared try) and 186e7d7b (second shared run). Fixture `dev-smoke`
(`~/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms`, 298,809 rows, 256 channels, 3.8 GB) with
the configuration `dev-smoke-sky` written by `tools/dev_bench.py`'s `configure`. No seeds.
Cut timings, one run each, the alone root first.

```sh
python tools/batch_run.py run --set cfg/set.yaml --list cfg/list.yaml \
  --root alone  --jobs 1 --hash-ms --no-share
python tools/batch_run.py run --set cfg/set.yaml --list cfg/list.yaml \
  --root shared --jobs 1 --hash-ms
python tools/batch_run.py same alone/hashes.json shared/hashes.json
```

| Run | Wall | Stage seconds run | Copies | `same` against alone |
| --- | ---: | ---: | ---: | --- |
| alone | 1,559.9 s | 1,379.4 s | 13.8 s | - |
| shared, first try (rejected) | 1,235.1 s | 1,012.0 s | 52.5 s | 2 of 402 files differ in each arm |
| shared, after the fix | 955.6 s | 729.8 s | 53.7 s | 0 of 402 in each arm |

Arms (alone / shared): `defaults` 390 / 149 s, `all` 391 / 149 s, `on-mask4` 390 / 152 s,
`on-sp60` 388 / 151 s. Checkpoints of the second run: after apply (flag 67.7, calibrate 90.1,
apply 16.8 s; four arms), after image at the defaults (74.7 s; `defaults`, `on-sp60`) and at
`mask4` (77.1 s; `all`, `on-mask4`); 675.6 s of stages not run again, 20.3 s of checkpoint
copies. Flagged fraction 40.416 % in every arm.

The first try is kept as the negative result it is: selfcal re-imaged its round 1 because
the copied `image-report.json` no longer had the digest image's summary recorded
(batch-run.md section 8).

## Files

- `set.yaml`, `list.yaml`: the entry and the two stand-in options (`mask4`, `sp60`); not
  options waiting for a batch run.
- `dev-smoke-sky.yaml`: the configuration (run D's `uhf-dev.yaml` with `dev_bench`'s
  overrides; the strategy and catalogue paths are nash's).
- `alone-batch.json`, `alone.out`: the four arms run alone.
- `alone-hashes.json`: every arm's 402 hashes (307 stage outputs, 68 MS files, 27 flag-version
  files). The second shared run's `hashes.json` is the same bytes (SHA-256 f18bd905...) and is
  not kept twice.
- `shared-batch.json`, `shared.out`, `same.out`: the second shared run and its comparison.
- `shared-try1-batch.json`, `shared-try1-hashes.json`, `shared-try1.out`, `same-try1.out`: the
  first try.

## Checks

- Flagged fraction against python-casacore 3.8.1 on the fixture's own MS (`FLAG | FLAG_ROW`):
  0.1512964019239715 in all, and the four per-field fractions, equal to every digit; the
  runner's figure is the same with 4 MiB chunks as with 1 GiB.
- `python tools/batch_run.py plan --set research/batch-set-nash.yaml` on nash: both MS
  present, 77.7 GB and 288.8 GB.
- Unit tests (`tests/test_batch_run.py`, 9 new): a stand-in stage that digests the MS and its
  sections and refuses a run directory bound to another MS, run alone and shared (20 against
  9 stage runs, equal hashes, arms that differ from one another); a copied state names its
  own folder; a finished checkpoint is not run again; no room, no checkpoint; the chain keys;
  the rewrite and the recorded digests; the table; `same`; the proposed set loads and says it
  is proposed.

## For the coordinator

- Branch `batch-510`, not merged. `tools/check_all.py --quick` on glacier and CI on the
  branch: see the hand-back. No oracle or archive gate was run (tools, tests and notes only).
- Owner: confirm or change `research/batch-set-nash.yaml` (its three open points), and the
  cadence.
- Not validated: a checkpoint before calibrate or apply on real stages (the run cut before
  image and selfcal only): the first list with an option at flag, calibrate or apply runs
  `--no-share` and `same` on a dev fixture first. Also full size, `--jobs 2` on real stages,
  Windows from a checkpoint.
- The set file's image prefix is checked for the UHF entry only (this run's products are
  `selfcal/ILTJ153010/final/image-MFS-image.fits`); the ESO entry's field directory follows
  the same pattern and was not run.
