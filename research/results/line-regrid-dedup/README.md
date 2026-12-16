# `line-regrid-dedup`: per-dump Doppler factor deduplication and 1-D channel gathers

## Root cause

In `rang.line_regrid.regrid` (`rang-core line regrid` and `line` stage step
`L6`), every baseline row in an integration dump `(TIME, FIELD_ID)` shares the
same Doppler scale factor (`~2,016` baselines per MeerKAT dump), yet:

1. `rang.line_fit.nearest_picks` and `linear_picks` evaluated `(n, nout)`
   `float64` divisions and `np.searchsorted` binary searches for every row in
   each chunk (`~2,000x` redundant searches per dump) and allocated chunk-wide
   `(n, nout)` index and interpolation-weight arrays;
2. `rang.line_fit.take_channels` used 3-D `np.take_along_axis(values,
   picks[:, :, None], axis=1)` across all rows instead of 1-D `np.take(values,
   picks_1d, axis=1)` over constant-factor dump runs;
3. `rang.line_regrid.write_doppler_factors` called `row_factors(ms, frame)`
   twice (once directly and once inside `common_grid`), reading `TIME` and
   `FIELD_ID` and running the barycentric/LSRK astrometric transform twice;
   `regrid` also opened `ms` and read `FIELD_ID` twice (`row_factors` and
   `first_row_factors`);
4. `rang.line_regrid.regrid` called `t.flush()` on every 64 MiB chunk of the
   newly created output MS instead of flushing once at the end of the write.

## Fix

- `python/rang/line_fit.py`: deduplicate positive finite 1-D `factor` inputs via
  `_unique_factors` (`O(1)` fast path when all rows in a chunk share one factor,
  else `np.unique(..., return_inverse=True)`), and use `np.take(values, p,
  axis=1)` in `take_channels` when `picks` is 1-D or has shape `(1, nout)`.
- `python/rang/line_regrid.py`: group consecutive rows sharing `(k, k_ref)` per
  chunk (`_chunk_specs` / `_apply_runs`) into 1-row `(1, nout)` pick and
  `width_ratio` specs whenever runs average at least 4 rows, reuse `(factors,
  field_col)` across `write_doppler_factors` -> `common_grid` and `regrid` ->
  `first_row_factors`, and flush the new output MS once after the chunk loop.

## Verification

- `pytest tests/test_line_regrid_dedup.py tests/test_line_regrid.py tests/test_line_stage.py tests/test_line_subtract.py tests/test_line_uvcontsub.py tests/test_spdx_headers.py`:
  47 passed (exact `.tobytes()` equality across single-dump chunks, multi-dump
  chunks, and the ungrouped reference path for `nearest` and `linear`,
  `weights="casa"` and `"propagated"`, multi-field MSs, `datacolumn="all"`, and
  `frame_factors` single-call verification in `write_doppler_factors`).
- `tools/output_hash_gate.py`: PASS (`30.5 s` on `glacier`, reference `079b840a`).

## Small-cut timing (Antigravity, exclusive hold on `glacier`, median of 3 full MS regrids)

Cut: `4,536` rows (`12` dumps x `378` baselines, `28` antennas), `1,024 -> 1,000`
channels, `4` correlations, including `WEIGHT_SPECTRUM` and full MS disk read
and write:

| Operation | `main` (`a888860b`) | `line-regrid-dedup` | Speedup |
| --- | ---: | ---: | ---: |
| `line_regrid.regrid` (`nearest`, `weights="casa"`) | `1.368 s` | `0.988 s` | `1.38x` |
| `line_regrid.regrid` (`linear`, `weights="casa"`) | `2.130 s` | `1.566 s` | `1.36x` |
| `line_regrid.write_doppler_factors` (`BARY`) | `2x frame_factors` | `8.50 ms` (`1x`) | `~2.0x` |
