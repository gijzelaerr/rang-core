# Iterate on the dev fixtures

For: any agent or person changing calibration, imaging or I/O code who needs
an answer in about an hour, not a 50 h gate run. Ends in a `bench.json` per
arm (main and the branch) with stage times and output hashes, and a timing
row in `research/tool-timings.md`. Background: `research/speed-research.md`
section 6.

The fixtures are small, frozen cuts of UHF gate run D (MeerKAT UHF, capture
block 1752418159, 4,096 channels, 63 antennas), on nash under
`~/rang-data/dev-fixtures/<name>/`. Each holds a Measurement Set and a
`manifest.json` (selection, flags, averaging, row and channel counts, the
SHA-256 of every column, provenance and the rebuild command). They are read
only; never run a stage on them in place.

| Fixture | Content | Use |
| --- | --- | --- |
| `dev-smoke` | 1934-638 240 s of scan 1, 3C 286 120 s of scan 2, J1609+2641 scans 3 and 5, target 600 s of scan 4; 256 channels; flags before D's flag stage | before every push: flag, calibrate (with the lsm predict; no Df), apply (the target without F, Kcross, Xf), image 1,536² at 6″ with 2 channels out, one selfcal round (Sp); why: `CONFIGS` in `tools/dev_bench.py` |
| `dev-cal` | every calibrator scan (1, 2, 3, 5, 6, 8, 9, 10); 1,024 channels; flags before D's calibrate; **frozen MODEL_DATA** (D's lsm predict of 1934-638, averaged) | every calibrate change: K, G, B, Gsec, F, Gpol, Kcross, Xf, Df against `model.source: column` |
| `dev-img-3k` | target scan 4; 1,024 channels; flags before D's selfcal; CORRECTED_DATA is D's CORRECTED_1GC (round 1's input) | image changes end to end: 3,072² at 3″, D's multiscale settings |
| `dev-img-replay` | round 1's 8 dirty images and n × n PSFs, copied with their SHA-256 | minor-loop changes; the 2n PSFs and a GeMClean entry that starts from FITS are still to come |

Sizes, row counts and build times are in each `manifest.json` and in
`research/tool-timings.md`.

## 1. Two arms on one fixture

On nash, build the branch's extension in its own worktree venv, then run the
same fixture for main and for the branch, each under the heavy lock with
honest figures (the main checkout's `tools/heavy_lock.py`):

```sh
B=~/Build/tmp/$(date +%Y%m%d)-<what>
python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
  nice -n 19 ionice -c3 <main-venv>/bin/python tools/dev_bench.py dev-cal \
  --rang-core <main-venv>/bin/rang-core --threads 8 --out $B/main
python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
  nice -n 19 ionice -c3 <branch-venv>/bin/python tools/dev_bench.py dev-cal \
  --rang-core <branch-venv>/bin/rang-core --threads 8 --out $B/branch \
  --expect $B/main/bench.json
```

`tools/dev_bench.py` copies the fixture's MS into `--out`, writes the
fixture's configuration there (D's `cfg/uhf-dev.yaml` with the overrides in
`CONFIGS`; the lsm catalogue and the CARACal strategy are read from D's
directory, not committed), runs each stage with `rang-core <stage>`, and
writes `bench.json`: per stage the exit code, wall time, peak RSS and the
SHA-256 of every file the stage wrote, and of every file of the MS copy after
the stage (flag, apply and selfcal write there). JSON reports are hashed
without their wall times, dates, hosts and time-stamped names, so main
against main gives `differences: []`; `bench.json` also records the `RANG_*`
environment (an arm such as `RANG_PREDICT_METHOD=direct`) and the build's
commit. `--expect` lists the files whose hashes
differ from the other arm; `--stages` runs a subset; `--keep` keeps the MS
copy. The copy is deleted at the end otherwise.

## 2. What counts

- **A pure speed-up** (AGENTS.md, Claims) must leave every hash unchanged
  (`differences: []`), or stay within a tolerance written in the pull request,
  checked on the fixture's outputs. Report the times of both arms, at least two
  runs each, labelled with the host and the slots, as timings on a small cut.
- **A result-changing change** reports its differences against main here, then
  goes to a gate block.
- The averaged fixtures are regression fixtures, not oracle comparisons: their
  averaging is `tools/dev_fixtures.py`'s, not CASA's.

## 3. Rebuilding a fixture

Each `manifest.json` gives its command. From the `dev-fixtures` tools on nash,
with a venv that has python-casacore and numpy from public PyPI:

```sh
python3 ~/Github/rang/tools/heavy_lock.py run --slots 2 --mem 12 -- nice -n 19 \
  ionice -c3 <venv>/bin/python tools/dev_fixtures.py build dev-cal
```

The source MS and run directory are opened read only and nothing is written
beside them. A rebuild must reproduce the manifest's `column_sha256`; a
fixture that changes gets a new name, so old `bench.json` files stay
comparable.
