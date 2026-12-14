# malloc-523: glibc malloc settings for the calibrate stage

Branch `malloc-523` from main e6ee1ab9, 2026-12-14, hosts nash
(measurements) and glacier (tests). Issue #523, from the one-run lead of
`research/results/asec-521/README.md` section 4 ("glibc malloc"). An
engineering change that must not alter results: byte-identity, cut timings,
no claim.

Status: implemented, measurement on nash running.
