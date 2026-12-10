# reader-reuse-2 (#461, #460): boolean tiles without the tile cache; reads into reused buffers

2026-12-10. Engineering change, no science claim: outputs must stay
byte-identical. Cut timings on the dev fixtures (host nash, shared), not
release timings. Follow-up to `research/results/reader-reuse/` (#439).

## Decision rule (written before the runs)

Two stacked commits, measured as three arms: `main` (merge base 505b0023),
`bool` (#461 alone) and `reuse` (#461 and #460). Each part is kept only if,
against the arm before it, with byte-identical outputs:

- the micro-benchmark patterns it targets (`flag_range`, `flag_rows` for
  #461; `range_reuse`, `rows_reuse` against `range`, `rows` for #460) fall
  in warm read wall by 10 % or more in every run, and
- on dev-smoke and dev-cal the read seconds of the stages it touches (flag
  `read`, apply `apply_read`, calibrate `read` and `apply_read`) have a
  median over the three runs that does not rise, and at least one falls by
  5 % or more, and
- no stage's peak RSS rises by more than 0.2 GB in the median.

A part that fails is dropped from the branch (the other then re-checked for
identity on its own).
