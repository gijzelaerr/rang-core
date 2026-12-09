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
