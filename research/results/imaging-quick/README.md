# imaging-quick: compact results (2026-12-09, nash)

Branch `imaging-quick`. Run root `~/rang-data/outputs/20261209-imaging-quick` on nash
(`tolerance.md` there holds the tolerances, written before each comparison).

`weights-oracle.json`: `-super-weight` and `-weighting-rank-filter[-size]` against WSClean 3.7
(`rang-wsclean-native-nash_3.7.sif`). Input: a copy of the dev-smoke fixture with an empty
`FLAG_CATEGORY` column added (WSClean refuses an MS without it), field 3 (ILTJ153010), DATA.
Both imagers: `-size 1536 1536 -scale 6asec -weight briggs 0 -niter 0 -field 3 -data-column DATA
-no-update-model-required -j 8` (WSClean also `-make-psf`), arms `def`, `-super-weight 2`,
`-super-weight 0.5`, `-weighting-rank-filter 0`, `-weighting-rank-filter 1.5
-weighting-rank-filter-size 8`. Figures: max |gemclean − WSClean| over the WSClean peak (dirty, PSF),
relative `WSCIMGWG` and `WSCNVIS` differences, and how far each arm moves each imager's dirty
image off its own default (`moved_*`). Rule: every arm within 2 × the default arm's agreement and
moved by more than 10 × it; the defaults' dirty and PSF data byte-identical to main's. All pass.

## `-beam-band` re-timed on the f32 multiscale default (task N6c), 2026-12-09

Main b51bec72's build on nash, `tools/dev_bench.py dev-img-3k` (3,072² × 3″, 8 channels joined,
multiscale, D's settings), arms without and with `-beam-band` (`image.extra_args`). Tolerance and
rule written before the runs (`tolerance.md` in the run root): images within 1 σ on source and 0.1 σ off
source, model sum 0.1 %, dirty and PSF byte-identical, judged on a `-nmiter 2` pair; adopt as default at
≥ 5 % image-stage saving. Timings on a shared host (one 16-slot hold, the two arms of a pair side by
side at 8 threads each); labelled "nash, shared host".

| Pair | off | on | change | beam resync off / on |
| --- | ---: | ---: | ---: | ---: |
| 1 (to the threshold, 4 cycles) | 1107.5 s | 1031.1 s | −6.9 % | 201 / 139 s |
| 2 (to the threshold, 4 cycles) | 1054.6 s | 1044.5 s | −1.0 % | 192 / 140 s |
| `-nmiter 2` | 660.8 s | 623.2 s | −5.7 % | 78 / 54 s |

Images (`beam-band-n2-compare.json`): dirty and PSF byte-identical; restored images within 1.4e-4 σ on
source and 3.1e-5 σ off source, model sums within 6.5e-8; same cycle and component counts. Pass.

Outcome: the resync saving is steady (55-62 s, −27 to −30 % of the beam resync), but it is 1-7 % of
the stage on a shared host, and the two to-threshold pairs average −4.0 %, under the 5 % rule.
**Not made the default**; `-beam-band` stays an option. Rerun as an exclusive pair on an idle host
if it is to be decided again; the noise between pairs (off 1107 against 1055 s) is as large as the effect.
