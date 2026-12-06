# PRESTO 6.4.0 as the oracle pin (issue #69), 2026-12-05

Status: **investigated; nothing in rang changes.** Engineering note, no
scientific claim.

## Question

Issue #69 (weekly digest 2026-12-02) asks whether rang's PRESTO oracle pin
should move to v6.4.0, which fixes `mpiprepsubband` dropping the start of raw
data, the rfifind mask applied one raw block late in `prepsubband`, `prepfold`
and `prepfold_multi`, and MeerKAT polycos that `presto.polycos` could not parse.
The brief: build 6.4.0 beside the current pin, rerun every rang gate or
comparison that uses PRESTO on both, and report what changes.

## Finding: there is no pin, no install and no gate

Searched 2026-12-05:

- **Repository**, `main` and every `origin/*` branch (`git grep -il presto`):
  PRESTO appears only in prose: `research/vision.md`,
  `research/v1-timeseries-scope.md` (named as an oracle for beamformed search),
  the weekly digests and the digest skill. No recipe, script, test, container
  or `tools/oracles/` entry runs it. (`core/src/wgridder.rs` and a G2 script
  match only on the identifier `prestored`.)
- **glacier WSL**: no PRESTO binaries in the Ubuntu or s7lab distros (`find /
  -xdev` for `prepfold*`, `rfifind*`, `presto*`), no `rang-presto` Docker image.
  The fedora distro does not start (its vhdx is missing); it holds no rang
  oracle.
- **nash**: nothing under `~/Github`, `~/rang-data` (oracle-images and
  stimela-sif hold no PRESTO), `~/.local` or `~/bin`; no `prepfold` on PATH.

The version floors in the digests (>= 6.1.2 on 2026-11-11, >= 6.3.3 on
2026-11-18, >= 6.4.0 on 2026-12-02) are recommendations for when #19
(beamformed dedispersion, single-pulse search and folding) starts. #19 is
deferred by V1 in favour of image-plane light curves; starting it is an owner
decision.

**So no rang result and no gate verdict changes with 6.4.0: no rang result
comes from PRESTO.** There is no "current pin" to build beside it.

## What 6.4.0 changes upstream (from its CHANGELOG at tag v6.4.0, commit 3e5f20db)

- `mpiprepsubband` skipped the first `blocksperread - 1` raw blocks while the
  `.inf` gave the first spectrum's epoch (0.17 s on the Ter5 test file at DM
  242): folds and TOAs from those `.dat` files were offset. Now it primes with
  one block, as `prepsubband` does.
- `prepsubband`, `prepfold`, `prepfold_multi`: each raw block was masked with
  the previous block's rfifind mask entries (the data were timed correctly;
  `prepdata` was right). Upstream's masked Ter5A reference fold moves from
  reduced chi^2 1278.4 to 1279.3.
- MeerKAT polycos: tempo2 fused the site name into F0; `prepfold` and
  `create_polycos()` now ask tempo2 for site `m`, and the reader splits fused
  names.
- `prepfold` on short `.dat` files folded nothing; fixed. Also a SIGPROC
  header fix (uninitialised position, intermittent `rfifind` crashes) and the
  new `-flatten` bandpass option.

Each of the first three would bias an oracle comparison on MeerKAT data
(epochs, masked folds, polycos), so a #19 oracle older than 6.4.0 would be
wrong in exactly the places rang would compare against.

## Recommendation (for the owner, when #19 starts)

Pin PRESTO **v6.4.0** (tag commit `3e5f20db03942c9995e417c62fe1d3aa97f81d68`)
or later, built from source with MPI so `mpiprepsubband` exists (the
conda-forge `presto-pulsar` package has none). The check #69 proposes, that
dedispersed epochs and masked folds reproduce on simulated pulses with known
arrival times, belongs to #19's frozen protocol, not here.

## Build recipe

`tools/oracles/presto/Dockerfile` (Ubuntu 24.04, apt dependencies, Python
3.12 venv at `/opt/presto`, meson build, portable flags, OpenMPI;
`--build-arg PRESTO_TAG=...` for another tag). Build and smoke test:

    docker build -t rang-presto:6.4.0 tools/oracles/presto   # in WSL, glacier

Built 2026-12-05 on glacier (WSL Docker, `-j 4`, 4 lock slots): 3 min 33 s
wall (the lock queue added about 72 min), image 1.52 GB. Commit in the image
(`/presto-commit.txt`): `3e5f20db`. 115 tools in `/opt/presto/bin`, including
`prepfold`, `prepsubband`, `rfifind` and `mpiprepsubband`.

Upstream's known-good suite (the list in its `pixi.toml` `test` task) in the
image: **110 passed, 24 skipped, 6 xfailed** in 96 s, and
`tests/test_presto_python.py` passes (barycentre, folding, ppgplot errors).
The skips are 22 `test_coherentsearch.py` cases that need a pixi build tree or
`$CS_DUMP`, and polyco tests that need **tempo2, which the image does not
have**: `prepfold -timing` / `-usepoly` and MeerKAT polyco generation are not
available in it. #19 adds tempo2 if it folds known pulsars with polycos.
The image `rang-presto:6.4.0` stays in glacier WSL Docker as the recipe's
evidence; build logs were in `~/Build/tmp/20261205-presto-69/` (removed).

## Not done

- No 6.3.3 build or A/B: with no rang consumer there is nothing to compare,
  and upstream's realdata tests (the Ter5 fold above) need a separate test-data
  download.
- No simulated-pulse check (#19 work).
