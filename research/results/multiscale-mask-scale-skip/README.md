# multiscale-mask-scale-skip (issue #432)

`find_maxima` skips an active scale's whole convolution when the scale's mask
has no pixel inside its border (no row in `searched_rows`): `peak_masked`
returns `None` there whatever the map holds, so the scale's value is 0 either
way. The convolver is still reserved and the convolution still counted, so
the convolver cache and the multiscale report are those of the full loop.
Follows #412 (`../multiscale-mask-rows/`), which skips the inverse row FFTs of
row pairs the masked scan never reads. Base: main `98172f21`.

## 1. How often a scale's mask is empty (measured first)

Main's code with an uncommitted count (`measure.patch`,
`RANG_MEASURE_EMPTY_FILE`): per `find_maxima` group, each active scale, whether
its mask was empty, and the seconds of its own convolution and scan. The
scales of a group run at once, so their seconds overlap (about 3.5x on S3);
the share below is of summed per-scale seconds, one run each (`empty.py`,
`empty-summary.jsonl`, the logs `empty-*.txt`).

| Run | `find_maxima` calls, wall | Shaped convolutions | Empty mask | Share of per-scale seconds |
| --- | --- | --- | --- | --- |
| dev-img-3k image stage (D's multiscale, `-auto-mask 5`; nash, 8 threads) | 590, 101.1 s | 2,143 | 7 | 0.35 % (1.34 s) |
| S3 `-auto-mask 5` (glacier, `-j 8`) | 88, 6.0 s | 184 | 11 | 6.9 % (1.42 s) |
| S3 `-fits-mask` disc `-fits-mask-scales` | 88, 7.1 s | 277 | 0 | 0 % |
| S3 `-fits-mask-scales` and `-auto-mask 5` | 105, 9.0 s | 386 | 7 | 1.6 % |
| S3 `-fits-mask` disc and `-auto-mask 5` | 874, 71.6 s | 3,156 | 5 | 0.15 % |

A scale with an empty mask gets value 0, drops out at the next activation and
is convolved again only when all scales are reactivated, so few calls see one.
The FITS disc (radius 1,000 px, `../find-maxima-parallel/mask.py`) eroded per
scale is never empty at S3's largest scale (1,383 px). Only S3 `-auto-mask 5`
passed 5 %, so it was timed main against the branch before going on (section 3).

## 2. Byte-identity

- S3 replays (`s3.sh suite`, glacier, shared 8 slots, `-j 8`, 3 cycles each):
  13/13 main-branch pairs equal in every FITS byte (8 per run), components,
  model sum and the multiscale report without its times (convolutions,
  convolvers and twice-convolved PSFs built, sub-minor loops, per-scale
  components): `-auto-mask 5` (x2, f64, without the Fourier resync),
  `-fits-mask-scales` (x2, f64), `-fits-mask-scales` with `-auto-mask 5` (x2),
  the FITS disc with `-auto-mask 5` (x2), the FITS disc, no mask
  (`s3-runs.json`). The A/B of section 3: 3/3 pairs equal (`s3-ab-runs.json`,
  which also holds the four measurement runs of section 1).
- dev-img-3k image stage on nash (`nash.sh bench`): see section 4.
- The output-hash gate (A1 small, every stage) and the bits test
  (`scales_at_once_give_the_serial_loops_bits`: the auto-mask arm now skips 5
  scale convolutions per run and keeps the serial loop's bits at 1 and 4
  threads, under every cache size) pass in the quick check.

## 3. Timing (cut timings, glacier, shared 8 slots, `-j 8`)

S3 `-auto-mask 5`, five runs per arm (suite r1, r2 and A/B r1-r3, order
alternating): `find_maxima` main 5.05 / 5.07 / 5.32 / 5.35 / 5.50 s (median
5.32), branch 4.83 / 4.86 / 4.86 / 4.87 / 4.99 s (median 4.86): -0.46 s,
-8.6 %, about the 1.42 per-scale seconds of section 1 over the lanes' overlap.
Clean seconds: main median 30.5 s, branch 28.5 s (mostly noise of the
resync). The other S3 arms change within noise (one branch run of
`-fits-mask-scales` with `-auto-mask 5`, 12.7 s against 8.6 s, and one of the
disc with `-auto-mask 5`, 72.6 s against 67-68 s, were slow in their whole clean,
56.3 s against 40.0 s and 339.6 s against 315.7 s: host load; their repeats
give 8.59 s and 67.7 s).

## 4. dev-img-3k (nash)

`tools/dev_bench.py dev-img-3k`, image stage (`nash.sh bench main-1 branch-1
branch-2 main-2`; host nash, shared 8 slots, `--threads 8`, one hold; main
`98172f21`, branch `d293e97b`, the same code as c48c04ea), every run against
main-1:

| Run | Image stage | `find_maxima` | Peak RSS | Differences from main-1 |
| --- | ---: | ---: | ---: | --- |
| main-1 | 1,066.6 s | 95.8 s | 18.09 GB | - |
| branch-1 | 1,046.4 s | 96.9 s | 18.08 GB | `image/summary.json` only |
| branch-2 | 1,042.8 s | 100.3 s | 18.08 GB | `image/summary.json` only |
| main-2 | 1,030.9 s | 100.2 s | 18.09 GB | `[]` |

Every FITS and the stabilised image report are equal. `summary.json` differs
only in `gemclean_sha256`, the binary's hash (its paths and wall times are
stabilised), as in #412; both branch runs give the same hash (`762589691584`).
`find_maxima` does not change beyond noise, as section 1 predicts (0.35 % of
its per-scale seconds have an empty mask here).
