# Release timings (issue #407)

One file per release, `<version>.json`, written by `tools/release_timing.py
run`: that release and the one before it on the same full-size input (UHF
gate run D, or the dev-img-3k and dev-cal cuts when D is not staged), in one
exclusive night hold on nash. Every figure in the release notes since 0.4.0
came from cuts; these are the full-size ones.

Per build and stage: wall, exit code, CPU seconds of the stage's processes,
peak RSS (`tools/dev_bench.py`'s measure), and from the run directory the
stage's `state.json` seconds, its `RANG_PROFILE` file (from 0.7.0),
calibrate's per-term read, prepare, solve and write seconds (#312) and
GeMClean's phase seconds. `python tools/release_timing.py table <version>.json`
prints the table for the release's CHANGELOG section.

## Release checklist step

Speed comparisons run on a fast Linux host only (owner, 2026-12-19): nash.
`run` refuses Windows and WSL; `--dry-run` lists the plan anywhere.

1. Build or install both releases (`release_timing.py install <version>
   --venv <dir>`, or `tools/wheel/build.py` of each tag) on nash.
2. List the plan, then run it, when `heavy_lock.py status` shows no hold that
   runs more than 30 more minutes (an exclusive ticket drains the host):

       python3 tools/release_timing.py run --set uhf-d --dry-run \
         --release <new>=<venv>/bin/rang-core --previous <old>=<venv>/bin/rang-core \
         --threads 36 --host-label nash \
         --out ~/rang-data/outputs/<date>-release-timing-<new>

   and the same without `--dry-run`. It takes the main checkout's lock itself
   (`heavy_lock.py run --`, exclusive), pins itself and every stage to
   `--cpus` (default: the first `--threads` CPUs; `node0` is nash's even
   CPUs, one socket), and checks that the user quota, less `--quota-keep-gb`
   (440, nash's 9,800 of 10,240 G), holds one MS copy. `--set cuts` times the
   dev-img-3k and dev-cal fixtures instead of D. Inside a shared hold it
   refuses unless `--shared-host --mem <GB>`, which labels every receipt
   "shared host".
3. Commit `<new>.json` here, paste `table <new>.json` into the CHANGELOG
   section with the input named, and add `receipt <new>.json`'s rows (also in
   `<out>/tool-timings-rows.md`) to `research/tool-timings.md`.

Expected length on D: 0.4.0 took 50.7 h for D's stages (research/run-speed.md
section 1), and the cut-based estimate for 0.7.0 is 15-20 h, so one pair of
builds is one to three days of exclusive host, not one night; `--set cuts` is
the night-sized alternative.

## 0.7.0 against 0.6.0 (2026-12-21, `--set cuts`)

Cut timings, not full size: the dev-img-3k and dev-cal fixtures (cuts of UHF gate run D).
nash, exclusive hold, nice 19, 36 threads on 36 CPUs, three interleaved pairs, medians;
run root `nash:~/rang-data/outputs/20261221-release-timing-0.7.0/`.

| input | stage | 0.6.0 wall s | 0.7.0 wall s | 0.7.0 / 0.6.0 | CPU s 0.6.0 → 0.7.0 | peak RSS GB 0.6.0 → 0.7.0 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| dev-img-3k | image | 530.2 | 430.5 | 0.81 | 9,242 → 9,673 | 18.39 → 18.21 |
| dev-cal | calibrate | 1,268.8 | 217.2 | 0.17 | 3,558 → 1,575 | 5.47 → 4.58 |

- Ranges over the three runs: image 526.9-530.9 and 425.1-433.8 s; calibrate 1,258.7-1,280.3
  and 212.4-218.4 s. All twelve runs rc 0.
- "0.7.0" is a wheel of main `2fea8783`, before the 0.7.0 tag and before the rename to
  snelkat (its package still says 0.6.0; the JSON's `version` and `commit` fields therefore
  do not identify it). 0.6.0 is the PyPI wheel. `tools/wheel/build.py` built the new one for
  the baseline x86-64 CPU. Same Python 3.12.3, NumPy 2.5.5 and configuration in both.
- Image: GeMClean's read fell from about 60 to 5 s and its weights from 38 to 6 s; CPU
  seconds rose by 5 %. The causes of the calibrate change were not separated.
- One thread count only; the ratios need not hold at fewer threads. Outputs were not
  compared (a release changes results).
- Not timed: flag, apply and selfcal, and anything at full size (run D, next release).
