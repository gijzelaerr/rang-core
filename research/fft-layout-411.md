# FFT layout in the gridder and GeMClean (#411, experiment 1)

**Frozen 2026-12-25 before timing.** Engineering proposal and baseline
[Cargo bench](../core/benches/fft_layout/Cargo.toml) from `cde535e5`.
No layout change or result yet. Record any later protocol change as a
dated amendment.

## Hypothesis

The gridder already gathers groups of eight columns. Successive rows
are still a full grid stride apart, and packing, unpacking and projecting
columns compete with FFT scratch for cache. The [#133 profile](gridding-cpu-133.md)
leaves much of the FFT phase outside RustFFT calls. [GeMClean's resync
profile](resync-fuse-632.md) also puts substantial work in the column pass.
Neither establishes how much time is recoverable through locality.

Test whether cache-sized blocks with contiguous reads and writes of
adjacent columns reduce the time of the passes below. Keep RustFFT,
precision, transform order within each FFT, selected rows and columns,
projection and accumulation order fixed. Exclude SIMD across independent
transforms (experiment 2), new FFTs, changes in PSF extent and sparse
prediction changes.

## Cases and clock boundaries

Run each row at **one and 16 Rayon workers**, one plane or convolution
per sample. Dimensions below are sides of square arrays.

| Pass | Precision | Image | FFT | Purpose |
| --- | --- | ---: | ---: | --- |
| Both gridder directions | f32 | 1024 | 2048 | Power of two |
| Both gridder directions | f32 | 2048 | 4096 | Power of two |
| Both gridder directions | f32 | 4096 | 6160 | R0s high band |
| Both gridder directions | f32 | 4096 | 6776 | R0s low and middle bands |
| Both gridder directions | f32 | 8192 | 12320 | R0s double-width PSF, reverse direction a stress test |
| `Convolver::spectral_pass` | f64 | 4096 | 8192 | UHF R0s full-band convolution |

The [R0s configuration](results/caracal-compare-430/rang-selfcal-r0s.yaml)
sets 4096 pixels at 2 arcsec. FFT lengths come from the synthetic plans
in [#133](gridding-cpu-133.md). The 5328 weight grid plays no role.
These are dense synthetic inputs with the listed dimensions. They omit
visibility work and the distribution of touched rows in observations.

* `grid_to_image` includes the touched row FFTs, column gather and FFTs,
  screen projection and addition to an initially zero image. Restore the
  complex input grid and clear the image before each clock starts.
* `image_to_grid` includes dense image and screen gather, column FFTs,
  scatter, internal clearing and the needed row FFTs. Start with a
  cleared grid, all rows needed and every image column selected.
* `spectral_pass` includes forward rows, column gather, forward FFT,
  spectrum multiply, inverse FFT and write-back. Reuse the buffers.
  Keep all 4097 columns in memory, no extra factor. Stop before the
  inverse row pass.

The measured unit is the **whole named pass** that performs the
gather, transform and scatter. It cannot identify a column-only saving.
Construct pools, plans, screens, the kernel spectrum and inputs outside
the clock. Time each call with Rust `Instant` inside the pool. Warm up
twice, then retain all nine wall times in ns and their median. Use the
same order as the table, inversion first, one worker before 16.

Start xorshift64 at 411 for each input, applying left 13, right 7,
left 17 with XOR. Scale the high 24 bits as `(u - 2^23) / 2^23`.
Fill in storage order, real then imaginary for complex inputs. For the
gridder use all rows, 2 arcsec, ε = 1e−4, w-gridding on, w range
0–1000 and screen at 321 wavelengths. Use the one-visibility setup's
kernel index and explicitly set both FFT lengths. For the convolver
continue the image stream into the 2n kernel, divide by 2n and set
the centre to 1.

## Decision frozen before measurement

Use two paired comparisons, in order **A1 B1 B2 A2**, with A the
unchanged implementation and B the layout candidate. For each case and
worker count let `r = sqrt((B1 / A1) * (B2 / A2))`, using each process's
median. Smaller is faster. Publish all cases, including regressions.

1. Require complete, finite, nonzero outputs. Compare the final sample
   of every case byte for byte across all four runs and both worker
   counts. Any candidate mismatch kills the candidate. Missing runs or
   an unstable baseline leave the test undecided pending diagnosis.
2. **Gridder** continues only if the geometric mean of the four
   one-worker ratios at 6160 and 6776 (both directions, equal weight)
   is **≤ 0.90** and **every** gridder ratio at either worker count,
   including the power-of-two and PSF controls, is **≤ 1.05**.
3. **Convolver** continues only if its one-worker ratio is **≤ 0.90**
   and its 16-worker ratio is **≤ 1.05**.

Score the two implementations separately. Record a null and stop work
on each that misses its rule. A 10% reduction in a full pass warrants
the complexity of changing its layout. It is twice the allowed slowdown
in any control. The mixed-radix R0s cases prevent a power-of-two-only
win from deciding the gridder test. These are engineering thresholds,
not estimates of variance or a prediction of pipeline speed. A survivor
still needs fixture byte comparisons and a cut before a speed claim.

## Harness check on glacier

2026-12-25, Windows, shared lock (4 slots, 8 GB), baseline only.
The first launch failed before the first pass because Cargo starts
the bench in the package directory and the relative output directory
did not exist there. With an absolute path, one `--smoke` run produced
`outputs/fft-layout-411-step1/{smoke.json,smoke.bin}` in this worktree.
Checked six records, offsets, sample medians and finite nonzero arrays.
Direct comparison of the two 214,016-byte halves matched. This checks
one versus two workers on the small baseline only.

## For the coordinator

Commit the protocol and harness before changing the layout. Use separate
worktrees with identical harness files and lockfiles. The benchmark's
build script stages this checkout's Rust modules in Cargo's `OUT_DIR`
and adds callers inside the private modules there. The checked-out
library stays untouched. The bench profile uses thin LTO and one
codegen unit. Keep rustc, CPU affinity, allocator and build flags fixed
across arms. Record both commits, toolchain, affinity and run paths.

On nash (Linux) only the host coordinator runs the comparison. Set
`MAIN` to the main checkout and `OUT` to a fresh absolute directory under
`~/rang-data/outputs/fft-layout-411/`. Allow 22 GB for raw comparisons.
From each arm's root build once under the shared lock, then use the
second line under the exclusive lock with `ID` set successively to
`A1`, `B1`, `B2`, `A2` in the corresponding checkout.

```sh
python "$MAIN/tools/heavy_lock.py" run --slots 4 --mem 8 -- cargo bench --locked --manifest-path core/benches/fft_layout/Cargo.toml --target-dir core/target --bench fft_layout -j 4 --no-run
python "$MAIN/tools/heavy_lock.py" run -- cargo bench -q --locked --manifest-path core/benches/fft_layout/Cargo.toml --target-dir core/target --bench fft_layout -j 4 -- --bits "$OUT/$ID.bin" > "$OUT/$ID.json"
```

The binary emits one JSON object with 22 cases, sample arrays, medians
and byte offsets. Outside the timer it writes little-endian f32 image
pixels, interleaved complex f32 grid values and interleaved complex f64
spectral rows in case order. Check the length, both worker counts and
both arms before interpreting times.

```sh
for id in A1 A2 B1 B2; do
    file="$OUT/$id.bin"
    test "$(wc -c < "$file")" -eq 5490070528 || exit 1
    cmp -n 2745035264 "$file" "$file" 0 2745035264 || exit 1
    cmp "$OUT/A1.bin" "$file" || exit 1
done
```

Keep JSON and comparison receipts with the eventual report. Raw arrays
stay in ignored outputs. For a functional check only, add `--smoke`
after Cargo's `--` with a fresh `--bits` file. It uses 64² images, 128²
FFTs, one warm-up and one sample at one and two workers. Exclude it
from the decision.

## Result (2026-12-26): null for both, arm B not kept

nash (Linux), exclusive, node 1 (`affinity.txt`), rustc 1.100.0 (`toolchain.txt`), arm A `041e5864`, arm B
`2536773f` (`commits.txt`), order A1 B1 B2 A2. Run root
`nash:~/rang-data/outputs/fft-layout-411/20261225/`. Receipts: [results/fft-layout-411/](results/fft-layout-411/)
(`score.txt`, `identity.txt`, the four JSON files and their SHA-256 in `json-sha256.txt`). The four raw `.bin`
outputs (5.49 GB each) stay in the run root until the owner's clean-up decision.

- **Identity:** every case's final sample is byte-identical across all four runs (`identity_ok=1`).
- **Gridder: null.** The one-worker geometric mean at 6160/6776 is **1.0050**, where the rule needs ≤ 0.90,
  and the worst control is **1.0815** (grid_to_image, 4096/6776, one worker), where the rule needs ≤ 1.05.
  B is faster only in image_to_grid: 0.873 at 8192/12320 with 16 workers and 0.934 with one. That does not
  count under the rule.
- **Convolver: null.** 1.1284 at one worker and 1.1528 at 16, where the rule needs ≤ 0.90 and ≤ 1.05. B is
  slower.

Work on both layouts stops, as the rule says. Arm B's code (`core/src/fft_tile.rs` and its callers) is reverted
on this branch so that only the protocol, the harness and this result reach main.
