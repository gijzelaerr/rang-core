# Misfit fold (#621) — killed

At 16 threads the split cut median major-cycle wall time by 5.0%, but used
more process CPU in 8 of 9 cycle pairs and all 9 isolated pass pairs. Total CPU
over the nine cycles rose from 20.219 to 21.203 s. At one thread the serial
pass was already below the 2% threshold.

Indicative glacier timings, Windows, 2026-12-23, exclusive host lock,
Rust 1.100.1 release, x86-64-v3, base `44ef721b`. Medians in ms from nine
alternating pairs after one warm-up per arm. Cycle means the full prepared
`GridMeasurement::residual` call with prediction and gridding. Arrows go
from serial to split. Shares use the ratio of medians.

| Threads | Serial pass (% cycle) | Prepare | Fold | Split pass | Cycle wall | Cycle CPU |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 11.903 (0.95%) | 14.459 | 1.692 | 16.148 | 1249.911 → 1254.773 | 1250.000 → 1250.000 |
| 16 | 11.953 (7.27%) | 2.192 | 1.760 | 3.957 | 164.310 → 156.036 | 2265.625 → 2421.875 |

The serial loop gathers sorted values through the visibility permutation
and adds immediately. The split kept the prefetch and exact f64 expression,
but wrote and reread every term in six blocks, synchronizing before each
ordered fold. Rayon chunks held up to 4,096 terms. One reusable 524,288-term
buffer cost 4 MiB. To resolve CPU time, `host::Probe` measured nine more
pairs of 48 passes on the same residual. Median process CPU per pass rose
from 9.44 to 13.67 ms at one thread and 9.44 to 26.69 ms at 16. How much
each source of overhead contributed is unknown.

One compacted f32 measurement from `wgridder::tests::case`, seed 621,
1,000,003 rows × 3 channels, 1024² at 2 arcsec, wmax 24,000 wavelengths,
accuracy 1e-4, `imaging_options()`, plane group 4. Model pixels at offsets
(0, 0) and (−43, 71) were 0.25 and 0.125. The returned half-sum
(`0x3fbf5850ce228ffb`) and all residual pixels matched by `to_bits()`
across both arms and thread counts. Every isolated sum also matched
`serial_sum` by `to_bits()` before halving.

## For the coordinator

Keep `serial_sum` unchanged. This was one synthetic cut. The local probe
and receipts are in `outputs/misfit-fold-621/` (`probe.rs`, `hook.patch`,
`probe.log`, `summarize.py`).
