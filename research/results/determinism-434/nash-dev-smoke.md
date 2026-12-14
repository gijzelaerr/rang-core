# dev-smoke at 1, 8 and 16 threads on nash (issue #434)

nash (Xeon E5-2695 v4, Linux), main 8b1ec134 built in the L-1 run root
(`~/rang-data/outputs/20261214-l1-oracle/venv-rang3`, read-only), run root
`~/rang-data/outputs/20261214-det434` (own copy of dev-smoke and run D's cfg), 2026-12-14
22:31-23:57. `tools/dev_bench.py dev-smoke --threads N --set data.threads=N --set image.threads=N`,
each run a shared heavy-lock hold of N slots at nice 19, ionice -c3; hashes of every run against
t1-1 (`--expect`).

| Run | selfcal wall (s) | Differences from t1-1 |
| --- | --- | --- |
| t1-1 | 257.1 | – |
| t1-2 | 253.7 | 0 |
| t8-1, t8-2 | 60.0, 59.4 | 5: image-report.json (image, selfcal round-1 and final) and summary.json (image, selfcal) |
| t16-1, t16-2 | 48.5, 48.7 | the same 5 |

Every MS column, caltable, FITS image and flag version hashes identical across 1, 8 and 16 threads
and run to run. The five files that differ are run records: they carry the thread count and the
gridder's `cache_bytes` (4,389,487,578 at 1 thread, 4,376,659,588 at 8), besides paths and timings
that the comparison already ignores (t1-2 against t1-1: 0 differences).
