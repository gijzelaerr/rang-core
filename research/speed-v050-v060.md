# rang-core main against v0.5.0 on the dev fixtures (for the v0.6.0 notes)

Branch `bench-v050`, 2026-12-06/07, host nash. **Status: measured. These are timings on small cuts
(dev fixtures), not full-size runs.** No product code changed. Engineering timing (AGENTS.md, Claims), so
there is no frozen note: same host, same thread count, same settings, both builds interleaved.

## Result

Dev-fixture timings on nash, shared host, 8 slots `--no-lend`, `--threads 8`, median of repeats (n, min-max):

**dev-smoke** (all stages; 3 runs per build, 1 run of each option arm)

| stage | v0.5.0 s | main s | main / v0.5.0 | main + `-multiscale-single` s | / v0.5.0 | hashes, main against v0.5.0 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| flag | 113.4 (3, 112-118) | 114.6 (3, 114-115) | 1.01 | 113.9 | 1.00 | equal (every file, JSON included) |
| calibrate | 220.3 (3, 218-241) | 215.2 (3, 214-225) | 0.98 | 219.4 | 1.00 | equal |
| apply | 59.0 (3, 59-65) | 58.1 (3, 56-59) | 0.98 | 59.3 | 1.01 | equal |
| image | 116.8 (3, 114-119) | 72.4 (3, 72-73) | **0.62** | 70.4 | 0.60 | dirty and PSF equal; model, residual and restored differ |
| selfcal | 129.0 (3, 126-134) | 101.7 (3, 101-102) | **0.79** | 98.6 | 0.76 | differ (round 1's image, then Sp gains and final image); 2 MS files |
| total of stages | 645.4 (3, 632-667) | 561.6 (3, 559-573) | **0.87** | 561.6 | 0.87 | |

**dev-cal** (calibrate only, K to Df against the frozen MODEL_DATA; 2 runs per build)

| stage | v0.5.0 s | main s | main / v0.5.0 | hashes |
| --- | ---: | ---: | ---: | --- |
| calibrate | 1648.6 (2, 1646-1651) | 1657.6 (2, 1655-1660) | 1.01 | equal (every table and JSON report) |

**dev-img-3k** (image only, 3,072² at 3″, 8 channels out, D's multiscale settings to their own stop; 2 runs per build)

| stage | v0.5.0 s | main s | main / v0.5.0 | main + `-multiscale-single` s | / v0.5.0 | / main | hashes, main against v0.5.0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| image | 2141.6 (2, 2131-2152) | 1327.6 (2, 1322-1333) | **0.62** | 1105.3 (1) | **0.52** | 0.83 | dirty and PSF equal; model, residual and restored differ |
| peak RSS | 25.1 GiB | 21.8 GiB | 0.87 | 17.8 GiB | 0.71 | | |

Peak RSS (`/usr/bin/time`, GiB) on dev-smoke: image 2.27 → 1.92 (1.69 with `-multiscale-single`); other stages
unchanged. On dev-img-3k v0.5.0 peaked at 25.1 GiB under `data.memory_limit_gb: 24`; main stays under it.

- **Speed.** Imaging is the change: 0.62 × on both fixtures. Selfcal is 0.79 ×, from its own imaging and
  from `selfcal.write_model: false` (the CHANGELOG gives −7 % on dev-smoke with one round); the two were
  not separated. dev-smoke's chain is 0.87 ×. Flag, calibrate and apply are unchanged within 2 % (dev-smoke and dev-cal).
  `-multiscale-single` takes a further 0.83 × off imaging on dev-img-3k (0.52 × v0.5.0) and 3 % off
  dev-smoke's image stage, which has no field source to clean.
- **Which stages differ.** Flag, calibrate and apply are byte-identical, every MS column, table and JSON
  report included. The first stage with different data is `image`: the dirty images and PSFs are
  byte-identical, the deconvolved FITS (model, residual, restored) are not. Selfcal differs from there by
  inheritance: round 1's image, the Sp gains solved against it, the final image, and two MS storage files.
- **Size of the image change (main against v0.5.0).** dev-img-3k: 73,232 components and 4 major cycles in
  both, model flux 4.377604 against 4.377604 Jy, restored max |Δ| 1.5e-8 Jy = 7e-8 of the peak = 2e-4
  residual MAD σ. dev-smoke: restored max |Δ| 3.8e-8 Jy (2e-7 of the peak). Rounding, as the CHANGELOG
  records for the Fourier resync ("within 3e-4 σ").
- **The Fourier resync is not where dev-smoke's time went.** Main with
  `image.multiscale_fourier_resync: false` gives image FITS byte-identical to v0.5.0 and the same
  0.63 × image time (74.1 s, 1 run). The gain on that fixture comes from the other GeMClean changes since
  v0.5.0 (channel-parallel convolutions, memory work; CHANGELOG, Unreleased). The resync's share was not
  separated on dev-img-3k.
- **MS after selfcal.** `table.f17_TSM1` differs from v0.5.0 even with the resync off, where gains and
  images are equal. The likely cause is the behaviour change `selfcal.write_model: false` (MODEL_DATA
  keeps calibrate's model). That is inferred from the CHANGELOG; the column was not opened.
  `table.f18_TSM1` differs only when the gains differ.
- **`-multiscale-single` against main.** On dev-img-3k the dirty images and PSFs are pixel-identical
  (the FITS differ only in the `WSCNITER` card). The clean to its own stop moves: 73,782 against 73,232
  components, model flux +0.54 % (4.4012 against 4.3776 Jy), restored max |Δ| 1.3e-4 Jy = 1.8 σ = 6e-4 of
  the peak, 4 cycles and the threshold stop in both. A deconvolution to its own stop amplifies any
  rounding change ([dev-smoke-source.md](dev-smoke-source.md) 10: 7.6e-7 moves the restored image by up to
  1.75 σ), so this is not a quality verdict. dev-smoke's deconvolved images hold no field source and are
  compared by hash only. There, against main, flag, calibrate and apply are equal and image and selfcal
  differ: every image FITS (dirty and PSF only in `WSCNITER`), the Sp gains and `gain_flags`, and three MS
  files (`table.f13_TSM0` besides f17 and f18; its column not identified).

## Setup

- **Builds.** `tools/wheel/build.py` of each checkout on nash: python 3.12.3, rust 1.93.1, maturin 1.16.0,
  `RUSTFLAGS=-C target-cpu=x86-64` (the CI wheels' baseline), into a uv venv with PyYAML from public PyPI.
  v0.5.0 is tag `v0.5.0` = `a65d03d0`; main is `87d9c828`. Both wheels report version 0.5.0; `rang_commit`
  in each `bench.json` (`v0.5.0` and `v0.5.0-376-g87d9c828`) and `gemclean -h` (only main lists
  `-multiscale-single`) tell them apart. Wheel SHA-256s are in
  [build-provenance.txt](results/speed-v050-v060/build-provenance.txt).
- **Driver.** main's `tools/dev_bench.py` for every arm, so both builds get the same configuration
  (`CONFIGS`; dev-img-3k includes `data.memory_limit_gb: 24`, which v0.5.0 accepts). Only `--rang-core`
  and the venv change. gemclean reports 8 threads in both builds.
- **Order and host.** One hold per fixture (`heavy_lock.py run --no-lend --slots 8`, `--mem` 16, 48 and 32
  GB), `nice -n 19 ionice -c3`, arms interleaved inside each hold
  ([all.sh](results/speed-v050-v060/all.sh)): dev-smoke v050, main, single, v050, main, resync-off,
  v050, main (16:39-18:20); dev-cal v050, main, v050, main (19:26-21:40); dev-img-3k v050, main, single,
  v050, main (22:26-01:00). Beside them S-band S0/S1 and #65 held 29-40 of the 44 slots, so absolute
  seconds are those of a shared host. The ratios are the result.
- **Controls.** Every repeat compares against its own build's first run. v0.5.0's repeats are
  byte-identical everywhere. main's repeats have equal data but one JSON difference per gemclean report
  (below).
- **Departures from the plan.** dev-cal's third pair was stopped as it started (21:40): its first two
  pairs agreed within 1 % with equal hashes, and the third would have held 8 slots for about 70 minutes
  more. The partial directory was deleted. `dev-img-replay` is not a `dev_bench.py` configuration and was
  not run.

## Harness finding

main's GeMClean report has a new `memory_estimate` block whose `resident`, `resident_peak`, `bytes` and
`gib` values come from measured memory. `tools/dev_bench.py`'s `VOLATILE` drops keys ending in `_bytes`,
not `bytes` or `resident`. So main against main shows `image-report.json` differing in the image stage
and twice in selfcal (dev-smoke `3 differences`, dev-img-3k `1`), although every FITS file is equal.
Add those keys to `VOLATILE` so identity runs give `differences: []` again. Not changed here.

## Archive

[results/speed-v050-v060/](results/speed-v050-v060/) contains:

- `runs/<fixture>/<arm>-r<n>/bench.json`: every run;
- `summary.md`, written by `summarise.py runs`;
- the driver scripts and `all.out`, the log;
- `build-provenance.txt`.

The MS copies, run directories, worktrees and wheels on nash were deleted after the copy.

## For the coordinator

- For the v0.6.0 notes: on the dev fixtures (nash, 8 threads, shared), imaging takes 0.62 × v0.5.0's time
  and the dev-smoke chain 0.87 ×. Flag, calibrate and apply are unchanged in time and bytes. Images
  differ from v0.5.0 at rounding level (2e-4 σ). `-multiscale-single` brings imaging to 0.52 × with
  17.8 GiB instead of 25.1 GiB peak, but it moves a clean to its own stop by up to 1.8 σ.
- Open: the `VOLATILE` fix above (one line in `tools/dev_bench.py`). Separating the resync's share on
  dev-img-3k would take one more `multiscale_fourier_resync: false` run (about 25 min at 8 slots).
