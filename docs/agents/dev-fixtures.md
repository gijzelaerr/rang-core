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
| `dev-smoke` | 1934-638 240 s of scan 1, 3C 286 120 s of scan 2, J1609+2641 scans 3 and 5, target 600 s of scan 4; 256 channels; flags before D's flag stage | before every push: flag, calibrate (with the lsm predict; the whole chain, Df included), apply (the target without F: `research/run-speed.md` section 8), image 1,536² at 6″ with 2 channels out, one selfcal round (Sp; Sd as `dev-smoke-sd` and `dev-smoke-sky-sd`, below); why: `CONFIGS` in `tools/dev_bench.py` |
| `dev-cal` | every calibrator scan (1, 2, 3, 5, 6, 8, 9, 10); 1,024 channels; flags before D's calibrate; **frozen MODEL_DATA** (D's lsm predict of 1934-638, averaged) | every calibrate change: K, G, B, Gsec, F, Gpol, Kcross, Xf, Df against `model.source: column` |
| `dev-img-3k` | target scan 4; 1,024 channels; flags before D's selfcal; CORRECTED_DATA is D's CORRECTED_1GC (round 1's input) | image changes end to end: 3,072² at 3″, D's multiscale settings |
| `dev-img-replay` | round 1's 8 dirty images and n × n PSFs, copied with their SHA-256 | minor-loop changes: `gemclean -replay <dump>` (section 4); the 2n-PSF dump itself is made once with `-replay-dump` |

One frozen MS can serve several configurations (`CONFIGS` in `tools/dev_bench.py`). For
`dev-smoke` they answer different questions:

| `tools/dev_bench.py ...` | Differs from `dev-smoke` in | Question it answers |
| --- | --- | --- |
| `dev-smoke` | - | does the change keep the pipeline's bytes? Compare flags, tables and dirty images; its target images hold **no field source** (`research/dev-smoke-source.md`), so compare no deconvolved image except by hash |
| `dev-smoke-2r` | D's two selfcal rounds (Sp, Sa) | the same for round 2's input and output |
| `dev-smoke-sd` | the one selfcal round solves Sd (CARACal's Fslope, `solint` 120) instead of Sp, with `selfcal.average_time: false` (the config check refuses `true` with an Sd term) | does a change to the Sd path keep its bytes? The `delay_and_offset` solve and, at the `selfcal.solver_flags` default (`auto`: QuartiCal's mad_flags rule when every term is Sd), the flag pass and its FLAG write (issue #492). The stages before selfcal are `dev-smoke`'s; as there, no field source, so compare by hash only. First bench on nash, two runs with `differences: []`: whole bench 505-536 s, selfcal 108-113 s; the solve hits its 50 iterations unconverged, as the field holds no source (`research/results/dev-bench-sd-492/`); for a solve that converges use `dev-smoke-sky-sd` |
| `dev-smoke-sky` | static mask on every baseline (the strategy without `uvrange`), F in the target chain | does the chain still give the sky? 12 sources over 240 sigma and a selfcal solve that converges. Compare flags, tables and dirty images; **no tolerance for deconvolved images at the clean's own stop** (with `-nmiter 2`: below the table): a 7.6e-7 change moves the restored image by up to 1.75 sigma (`research/dev-smoke-source.md` section 10). For those use byte-identity, or `dev-img-3k` with `-nmiter 2` (to its own stop that cut moves too: selfcal-sensitivity 8.1) |
| `dev-smoke-sky-sd` | `dev-smoke-sky` with `dev-smoke-sd`'s selfcal round: Sd (`solint` 120) instead of Sp, `selfcal.average_time: false`, `selfcal.solver_flags` at its default | does a change to the Sd solver keep its convergence and its bytes where the solve converges (issue #520)? Read `rounds[0].solve` of selfcal's `summary.json`: `iterations` and `converged_fraction`. First bench on nash, two runs with `differences: []`: 27 iterations, `converged_fraction` 0.99396 (the stop is 0.99), solve 31 s, 242,723 cells flagged by the mad_flags pass; whole bench 565-572 s, selfcal 136-142 s (`research/results/dev-bench-sdsky-520/`). The stages before selfcal are `dev-smoke-sky`'s, and so is the rule for its deconvolved images: byte-identity, no tolerance |

Deconvolved images of `dev-smoke-sky` may be compared only with `--set 'image.extra_args=["-nmiter","2"]'` in both arms, for a rounding-level change (measured at 7.6e-7): net model flux to 0.1 % and restored max \|diff\| to 1 residual MAD sigma (8 of 8 seeds, both images; `research/dev-smoke-source.md` section 12). Measured on each image's own input: the Sp solve's response to the change is not in it.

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
  --snel-cli <main-venv>/bin/snel --threads 8 --out $B/main
python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- \
  nice -n 19 ionice -c3 <branch-venv>/bin/python tools/dev_bench.py dev-cal \
  --snel-cli <branch-venv>/bin/snel --threads 8 --out $B/branch \
  --expect $B/main/bench.json
```

`tools/dev_bench.py` copies the fixture's MS into `--out`, writes the
fixture's configuration there (D's `cfg/uhf-dev.yaml` with the overrides in
`CONFIGS`; the lsm catalogue and the CARACal strategy are read from D's
directory, not committed), runs each stage with `snel <stage>`, and
writes `bench.json`: per stage the exit code, wall time, peak RSS and the
SHA-256 of every file the stage wrote, and of every file of the MS copy after
the stage (flag, apply and selfcal write there). JSON reports are hashed
without their wall times, dates, hosts and time-stamped names, so main
against main gives `differences: []`; `bench.json` also records the `SNEL_*`
environment (an arm such as `SNEL_PREDICT_METHOD=direct`) and the build's
commit. `--expect` lists the files whose hashes
differ from the other arm; `--stages` runs a subset; `--keep` keeps the MS
copy. The copy is deleted at the end otherwise.

Each stage's record (Linux) also holds its `cpu_seconds` and an `io` record:
the seconds its cgroup and the host stalled on I/O (PSI `io.pressure`), the
sampled D-state seconds, GB read and written, and the host's dirty memory at
its start and end. A stage that waited more than 2 s and 10 % of its wall
gets a `note`, and `--expect` prints wall, CPU and I/O wait of both arms per
stage. On nash, stages have run 11-20 s slow at equal CPU with a matching
I/O wait (other jobs' I/O on the shared disk; issue #494,
`research/results/dev-bench-iowait-494/`): treat a noted stage as noise and
rerun it, not as a regression. `--sync` flushes the file system before each
stage (timed apart); it did not remove those waits, so it is off by default.

### Nightly history on nash (#406)

The coordinator can schedule this line in the nash account's crontab
(02:00 local time). Cron needs the host's heavy-lock settings, access to
`origin`, `uv`, Rust 1.100.1, GNU time and the fixtures above.

```text
0 2 * * * bash "$HOME/Github/rang/tools/bench_nightly.sh"
```

The script fetches only `main` and builds its release extension in a dedicated
detached worktree at `~/Build/bench-nightly/main`. It runs `dev-smoke` nightly
and adds `dev-cal` and `dev-img-3k` on Sundays, at eight threads. A nonblocking
`flock` prevents overlap. The shared build and exclusive timings run at nice 19
and idle I/O priority, with limits of two and four hours including queue waits.
Each `~/Build/bench-nightly/runs/<id>/` holds `nightly.log`, `report.md` and
each fixture's `bench.json` and logs. The script sends failures and flagged
reports to stderr for cron. It never commits or pushes.

History lives in `research/results/dev-fixtures/history.jsonl` in that worktree.
These commands import a completed receipt and show the last six runs per
fixture and host from that worktree.

```sh
.venv/bin/python tools/bench_history.py record /path/to/bench.json --host nash
.venv/bin/python tools/bench_history.py report --last 6
```

`--host` overrides the recorded hostname. A repeat of the same commit, fixture,
host and UTC start is skipped. Load averages (1, 5 and 15 minutes) are sampled
before the first stage and are null when unavailable. The report defaults to
six runs, ordered by start time. It exits 1 for any output, MS or flag-version
hash change in that window, a failed latest stage, or a stage wall median
that moved **more than 15%** in either direction between the previous three
runs and the latest three. Each stage needs six successful timings for that
comparison. Check I/O notes in the receipt before
interpreting a timing flag.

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

## 4. Minor-loop replay

`gemclean ... -replay-dump <dir>` (joined channels) also writes each output
channel's dirty image and 2n × 2n PSF, f64 in gridder layout, with the
channel weight, central frequency and beam settings in FITS cards
(`replay-NNNN-dirty.fits`, `replay-NNNN-psf2n.fits`). `gemclean <clean
options> -replay <dir>` then deconvolves that directory with no
visibilities: the major cycle is `dirty − B m` with the image-domain beam of
the dumped PSF, so gridding is out of the loop. It writes
`<name>-NNNN-{model,residual}.fits` (gridder layout, no WCS) and
`<name>-replay.json` (components, cycles, stop, model sum, load and clean
seconds, the multiscale report). Pass the run's clean options (`-niter`,
`-mgain`, `-auto-threshold`, `-multiscale ...`, `-fit-spectral-pol`); the
image size comes from the dump. A dump with a channel missing, or with files
of an earlier dump beside it, is refused (#646): `replay-manifest.txt` holds
the SHA-256 of each file (`sha256sum -c` reads it). A dump made before 0.8.0 has no manifest and no
channel count. It still loads, with a warning, but a missing last channel, or a file of
another dump with the same header, cannot be seen. A replay's numbers are not those of the
gridded run, but two replays of one dump are byte-identical, so the models
of main and a branch compare directly (`cmp` or SHA-256).

The 2n dump of UHF run D's round 1 is not made yet (2026-11-30: nash's quota
is kept for the UHF gate until the release). The recipe, from a build of
this code, writes about 12 GB:

```sh
CLEAN="-mgain 0.9 -auto-threshold 3.0 -join-channels -fit-spectral-pol 2   -auto-mask 5.0 -multiscale -multiscale-cache-gb 24 -j 16"
python -m snel.gemclean -name dump/dump -size 6144 6144 -scale 3asec   -weight briggs 0.5 -niter 1 -nmiter 1 $CLEAN -wgridder-accuracy 0.0001   -average-channels 4 -channels-out 8 -data-column CORRECTED_1GC -field 3   -unit-weights -no-update-model-required   -replay-dump ~/rang-data/dev-fixtures/dev-img-replay-2n <D>/1752418159.ms
python -m snel.gemclean -name r1 -niter 1000000 -nmiter 1 $CLEAN   -replay ~/rang-data/dev-fixtures/dev-img-replay-2n
```

`CORRECTED_1GC` is round 1's input (D's selfcal moved it there). Check the
dump against round 1's `image-NNNN-dirty.fits` (transposed, f32) before using
it, and give it a `manifest.json` with the SHA-256 of every file; two replays
of one major cycle (`-nmiter 1`) must give byte-identical models.

## 5. The ESO 137-006 image cut (`dev-img-eso`; not accepted, not a fixture)

For clean and mask ideas, which a simulated sky does not read
(`research/eval-ladder.md` section 10). The cut is the first 1,200 s of scan 10 of the
calibrated ESO 137-006 L band data of `research/wide-mask.md`, which has to
be regenerated first (the note's amendment A1); its protocol and
acceptance are in `research/dev-img-eso.md`. **It is a fixture only once that
note records it as accepted, and it is not** (2026-12-13, the note's section 6):
the cut gives the full-size verdicts (M1 to M4 worse than the automatic mask,
M0 again equal bytes), but its M0 takes 1,297 s at 8 slots on nash against the
limit of 900 s. It is not under `~/rang-data/dev-fixtures/`; the commands below
are how it was built and read, and they need the source
`~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms` (kept on nash, the
builder's default).
Whether it becomes a 22 min tier is the owner's decision.

**Use the full-size image stage on the kept source instead.** One arm is the
command of `research/results/wide-mask/arms.sh` on
`~/rang-data/outputs/dev-img-eso-src/eso137-lband-B.ms` (`-data-column
CORRECTED_DATA -field 1 -scans 9,10,11`; never write to that MS, so keep
`-no-update-model-required`), under the heavy lock with 8 slots and 48 GB;
`research/results/dev-img-eso/fullsize.sh` is a worked example (its paths are
those of the deleted run root). Read the arm against the base arm with
`tools/image_terms.py BASE_PREFIX NAME=PREFIX[=MASK]`. Measured on nash
(2026-12-12, shared hold, 8 slots): the base arm (`-auto-mask 4.0`) 1,906 s
and 22.6 GB, a fits-mask arm 2,321 s; the scorer reproduced wide-mask's verdict
on them. A reading is a cut reading (`AGENTS.md`, Claims).

The cut's own commands, for the record:

```sh
python3 ~/Github/rang/tools/heavy_lock.py run --slots 2 --mem 16 -- nice -n 19 \
  ionice -c3 <venv>/bin/python tools/dev_fixtures.py build dev-img-eso
python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 48 -- nice -n 19 \
  ionice -c3 <venv>/bin/python tools/dev_img_cut.py hindcast \
  --out ~/Build/tmp/<date>-dev-img-eso/hindcast \
  --full-size research/results/wide-mask/score.json
```

After an acceptance, an idea would be one arm beside the base arm, read on the terms
of `tools/image_terms.py` (ring rms, inner residual rms, compact peaks,
negative model, deepest negative):

```sh
<venv>/bin/python tools/dev_img_cut.py arm M0 --out $B -- -auto-mask 4.0
<venv>/bin/python tools/dev_img_cut.py arm idea --out $B -- -auto-mask 4.0 <the option>
<venv>/bin/python tools/dev_img_cut.py read --out $B
```

each under the heavy lock (8 slots, 48 GB). The MS is read in place and not
written. A reading here is a cut reading (`AGENTS.md`, Claims): calibration is
frozen in the data, so it says nothing about calibration or selfcal ideas.
