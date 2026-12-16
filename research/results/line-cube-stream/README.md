<!-- SPDX-License-Identifier: MIT -->
# `line-cube-stream`: plane-by-plane FITS streaming in `line_cube.assemble`, `line_stage.cube_rms` and `line_qa.channel_qa`

## What changed

- `python/rang/line_cube.py`:
  - `assemble` now inspects per-channel FITS headers and emptiness one plane at
    a time and streams raw big-endian plane payloads (or a single precomputed
    big-endian `NaN` plane for blanked channels) directly to disk instead of
    materialising `planes`, `np.stack(planes)` and Astropy's output array in
    memory at once (`~3x` cube size).
- `python/rang/line_stage.py`:
  - `cube_rms` now streams FITS chunks in bounded memory (`1M`-element leaves
    with a reused leaf buffer) and reduces large cubes along NumPy's exact
    pairwise-sum split tree (`mid = (n // 2) - ((n // 2) % 8)`), eliminating
    whole-cube `float64` promotion (`~6x` cube size) while preserving `0`-ULP
    `float64` bit-identity.
- `python/rang/line_qa.py`:
  - `channel_qa` now streams `(ny, nx)` planes one by one when computing
    `robust_rms` and `nanmean` instead of loading the entire cube as `float64`
    (`~2x` cube size).

All FITS cubes, `BEAMS` extensions, JSON records and `float64` RMS values are
byte-identical (`0`-byte and `0`-ULP difference).

## Small-cut timing & peak allocation (`glacier`, exclusive `tools/heavy_lock.py run --`, `128 x 512 x 512` `float32` = `128 MiB` cube + `32 MiB` mask, median of 3 runs)

| Operation | `main` (`a888860b`) wall | `line-cube-stream` wall | Speedup | `main` peak alloc | `line-cube-stream` peak alloc | Memory reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `line_cube.assemble` (`128` channel files -> `128 MiB` cube) | `0.410 s` | `0.300 s` | **`1.36x`** | `386.2 MiB` | `5.4 MiB` | **`70.9x` less** |
| `line_stage.cube_rms` (`128 MiB` cube + `32 MiB` mask) | `0.269 s` | `0.277 s` | **`0.97x`** | `777.2 MiB` | `32.3 MiB` | **`24.1x` less** (`O(1)` vs `O(cube)`) |
| `line_qa.channel_qa` (`128 MiB` cube) | `0.884 s` | `0.838 s` | **`1.05x`** | `384.2 MiB` | `9.1 MiB` | **`42.0x` less** |
