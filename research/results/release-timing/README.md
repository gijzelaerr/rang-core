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

1. Build or install both releases (`release_timing.py install <version>
   --venv <dir>`, or `tools/wheel/build.py` of each tag) on nash.
2. In the night before the tag, under an exclusive hold:
   `python3 ~/Github/rang/tools/heavy_lock.py run -- python
   tools/release_timing.py run --release <new>=<venv>/bin/rang-core
   --previous <old>=<venv>/bin/rang-core --ms <D.ms> --config <uhf-dev.yaml>
   --threads <n> --out ~/rang-data/outputs/<date>-release-timing-<new>`
   (or `--fixture dev-img-3k --fixture dev-cal`). The MS is copied per build;
   the tool checks the disk holds one copy first.
3. Commit `<new>.json` here and paste the table into the CHANGELOG section,
   with the input named; add a row to `research/tool-timings.md`.

No release has been timed this way yet.
