# `setjy-deferred`: deferred `MODEL_DATA` initialisation and full-chunk read elision in `calmodels.set_model`

## Root cause

In `rang.calmodels.set_model` (`rang-core setjy` and `rang-core calibrate` when
`calibrate.model.source` is `setjy`, `manual`, or `lsm`), adding `MODEL_DATA`
called `w.ensure_column(column, init="default")` (`init="unity"`), which wrote
unity `(1, 0, 0, 1)` across every row of the Measurement Set upfront, and the
subsequent chunk loop called `values = w.read(column, start, n)` and rewrote
`MODEL_DATA` a second time on every selected calibrator chunk — reading
`MODEL_DATA` off disk even on wholly-selected chunks (`sel.all()`) where every
row in the chunk is overwritten.

## Fix

- `python/rang/calmodels.py` (`set_model`):
  1. For unity-initialised data columns (`MODEL_DATA` and custom model columns
     not in `core_writeback.DEFAULT_INIT`), call
     `w.ensure_column(column, init="deferred")` (recording `column_added` from
     whether `column` existed in `w.colnames()` beforehand so resumed
     interrupted journals preserve `column_added == False`), write unity once on
     unselected chunks from a reused C-contiguous buffer, fill partial chunks in
     memory without reading `MODEL_DATA`, and call `w.initialised(column)` once
     every row has been written.
  2. Skip `w.read(column, start, n)` whenever `sel.all()` (both when initialising
     a new column and when updating an existing `MODEL_DATA` column on
     contiguous calibrator scans).

## Verification

- `pytest tests/test_setjy_deferred.py tests/test_calmodels.py tests/test_setjy_check.py tests/test_apply_fresh.py tests/test_w1_writeback.py tests/test_spdx_headers.py`:
  87 passed (exact `.tobytes()` equality against eager `init="unity"` across
  linear and circular feeds, point models and `skymodel` component lists,
  custom column names, zero `MODEL_DATA` reads and one write per chunk on fresh
  columns, zero `MODEL_DATA` reads on wholly-selected chunks of existing
  columns, interrupted `initialising` journal recovery, and `init="data"`
  preservation on `CORRECTED_DATA`).
- `tools/output_hash_gate.py`: PASS (`29.9 s` on `glacier`, reference `079b840a`).

## Small-cut timing (Antigravity, exclusive hold on `glacier`, median of 3 runs)

Cut: `8,192` rows x `1,024` channels x `4` correlations (`~268 MB` `MODEL_DATA`,
50 % calibrator rows, 50 % target rows, fresh `MODEL_DATA`):

| Operation | `main` (`a888860b`) | `setjy-deferred` | Speedup |
| --- | ---: | ---: | ---: |
| `calmodels.set_model` (fresh `MODEL_DATA`) | `0.356 s` | `0.238 s` | `1.50x` |
