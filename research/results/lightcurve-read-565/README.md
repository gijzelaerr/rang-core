# `#565`: contiguous slab reads and direct `complex64`/`float32` wgridding in `lightcurve`

## Root causes

1. **Per-interval scattered `getcol_rows` I/O (`python/rang/lightcurve.py:_residual`):**
   - `light_curves()` called `_residual(t, sel, ...)` once per time interval,
     issuing up to six `t.getcol_rows(name, sel)` calls (`DATA` /
     `CORRECTED_DATA`, `MODEL_DATA`, `WEIGHT_SPECTRUM` / `WEIGHT`, `FLAG`,
     `FLAG_ROW`, `UVW`) on the interval's cross-correlation rows `sel`.
   - Because MeerKAT dumps interleave the 64 autocorrelation rows with the
     2,016 cross-correlation rows inside each integration, `sel` is
     non-contiguous; `getcol_rows` could not collapse a dump into a single
     contiguous slab read and visited the table row-by-row on every dump and
     column (~1,350 `getcol_rows` calls across a 225-dump track).
   - **Fix:** `_interval_batches` and `_iter_interval_residuals` group
     consecutive intervals on `DATA_DESC_ID == 0` into bounded contiguous
     `t.getcol(name, start, count)` slabs (`SLAB_CELLS = 2**23`, ~64 MB of
     `complex64` data per slab, bridging gaps up to `SLAB_MAX_GAP = 256` rows
     so autocorrelation rows are read sequentially without crossing scan gaps)
     and select `rel = sels[k] - start` in memory. Any interval spanning an
     interleaved `DATA_DESC_ID != 0` row or wide internal gap falls back to
     `_residual` (`getcol_rows`).

2. **Redundant `198 MB` per-snapshot `complex128`/`float64` upcast copies (`python/rang/lightcurve.py:snapshot`):**
   - `snapshot(..., gridder="wgrid")` allocated `np.asarray(vis, np.complex128)`
     (`132 MB` at 2,016 baselines × 4,096 channels) and
     `np.asarray(weight, np.float64)` (`66 MB`) on every interval solely so
     `core_wgridder.vis2dirty` (`single = np.asarray(vis).dtype == np.complex64`)
     would pick the double-precision wgridder (`single=False`).
   - `core/src/wgridder.rs` (`wgridder_vis2dirty_f64`) already accepts mixed
     input dtypes (`VisData::C64` and `Weights::F32`), widening each sample in
     registers to the exact IEEE-754 `float64` value with zero intermediate
     rounding.
   - **Fix:** `snapshot()` calls `core_wgridder._gridding(..., False, ("dirty",), {"flip_v": True, "flip_w": True})`
     directly on `complex64` `vis` and `float32` `weight`.

## Verification

- `tests/test_lightcurve_read_565.py`:
  - Compares `light_curves(..., images=True)` against an explicit pre-`#565`
    oracle (`getcol_rows` per interval + `complex128`/`float64` `vis2dirty`)
    across `weights="unit"` and `"ms"` (`WEIGHT` and `WEIGHT_SPECTRUM`),
    `polarization="I"` and `"V"`, `model_column="MODEL_DATA"` and `None`,
    `interval_steps=1` and `2`, `gridder="wgrid"` and `"wstack"`, an
    all-flagged interval (`NaN` image), multi-slab splits, and an interleaved
    `DATA_DESC_ID != 0` gap.
  - Every `float64` snapshot image (`uint64` bit pattern and `NaN` mask) and
    every light-curve, dynamic-spectrum, and candidate output field are
    bit-identical.
- `python tools/output_hash_gate.py`: all 8 gated pipeline stages (including
  `lightcurve`) match their recorded SHA-256 hashes byte for byte.
