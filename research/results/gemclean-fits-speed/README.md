<!-- SPDX-License-Identifier: MIT -->
# `gemclean-fits-speed`: `32x32` tiled FITS transpose, reserved FITS writes, zero-copy model buffer and sparse `zero_autocorrelations`

## What changed

- `core/src/gemclean/fits.rs`:
  - `gridder_to_fits` now transposes `grid[x * n + y] -> out[y * n + x]` in
    `32 x 32` blocks (`8 KiB` per tile) to avoid power-of-two stride L1D
    cache-set thrashing on `2048^2`–`8192^2` images;
  - `fits::write` reserves the 2880-byte-padded payload upfront and hoists the
    `bitpix == -32` branch out of the inner pixel loop.
- `core/src/gemclean/predict.rs`:
  - `write_model_column_with` writes directly into a reused zeroed byte buffer
    (on `added || run` spans) or modifies `ColumnData.bytes` in place (on
    read-modify-write spans), eliminating both 64 MiB `complex_of` and
    `complex_bytes` allocations per chunk while keeping every written file
    (`table.lock` included) byte-identical.
- `python/rang/line_transfer.py`:
  - `zero_autocorrelations` reads only the selected field's ~3 % autocorrelation
    rows first via `getcol_rows` and skips opening `WriteBack` (and skips clean
    chunks when some chunks are dirty) whenever autocorrelation rows are
    already zero (as after `write_model_data` on a fresh `MODEL_DATA`).

All FITS images, `MODEL_DATA` bytes and receipts are byte-identical.

## Small-cut timing (`glacier`, exclusive `tools/heavy_lock.py run --`, median of 5–7 runs)

| Operation | `main` (`a888860b`) | `gemclean-fits-speed` | Speedup |
| --- | ---: | ---: | ---: |
| `fits::gridder_to_fits` (`4096 x 4096` `f64`, `128 MiB`) | `103.67 ms` | `77.90 ms` | **`1.33x`** |
| `fits::write` (`4096 x 4096` `BITPIX -32`, `64 MiB`) | `80.86 ms` | `67.48 ms` | **`1.20x`** |
| `line_transfer.zero_autocorrelations` (`8,320` rows x `1,024` ch x `4` corr, 64-ant MeerKAT ratio, clean autos) | `150.13 ms` | `12.22 ms` | **`12.29x`** |
