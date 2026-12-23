# Reusing selfcal predictions (#631)

2026-12-23, glacier, branch `codex/631-predict-cache`, base `000d234f`.
Engineering check on synthetic fixtures. No observation was run.

## Why the same block was gridded twice

Sd traces earlier solution chunks, solves the last with their convergence
counts, then loads the earlier chunks again to finish from saved states.
The model provider held just the last prediction block. Also, each call
through the extension read the FITS files again, even after the zero-row
centre check. The solver's chunks and the gridder's blocks need not line
up. Changing a block's UVW changes the gridding plan.

Each solve or column write now owns a native predictor, including the band,
checked model pixels and reusable conversion and visibility buffers. It
writes directly into the complex64 block. The old one-call API remains.
Reusing a filename for the next round creates a fresh predictor.

Sd uses the existing chunk plan. It keeps the unique blocks covering the
earlier chunks, or all chunks when the states exceed the replay limit or
the term starts with a phase solve. Sp and Sa already replay prepared
arrays from scratch. For Sd, subtract field metadata, the largest planned
chunk and kept solver states from the per-process chunk budget. Charge
the native image and visibility buffers, each retained block at 8 bytes
per selected row per channel, and the largest remaining working block.
If this does not fit, keep just the last block as before. Drop the replay
references when the solve exits. The receipt records the retained block
bytes (`cache_bytes`) and nonconsecutive hits (`cache_hits`).
This is a planning estimate. It does not bound transient gridder workspace
or measure peak RSS.

## How often the archived fixtures replayed

At the base, `git grep -l blocks_predicted -- 'research/results/*.json'`
found 47 files. Read every nested model record, deduplicating by
`(name, predict_seconds)`. This collapses copies in identity comparisons
and keeps two distinct R2 runs at the same paths. Count one replaying
solve when `blocks_predicted > blocks`. These historical records include
older solvers and repeated arms.

| Selected rows × channels | Fixture or cut | Solves with repeats / solves | Predictions for distinct blocks per solve |
| --- | --- | ---: | --- |
| 148,428 × 256 | dev-smoke variants, P9, #492, #520 and madflags-speed | 0 / 28 | 1 for 1 |
| 74,214 × 1,024 | #65 smoke and madflags-fold smoke | 0 / 8 | 1 for 1 |
| 823,500 × 512 | dev-img-eso B | 0 / 3 | 4 for 4 |
| 439,425 × 1,024 | #430 R0s | 6 / 6 | 6 for 4 |
| 439,425 × 1,024 | other #65 cuts and solver variants | 21 / 21 | 6 for 4 (8), 8 for 4 (9), 10 for 4 (4) |
| 1,596,004 × 1,024 | #430 R2 | 4 / 4 | 25 for 13 |

Overall 31 of 70 solves had repeats, 136 extra calls in 344 predictions
for 208 distinct blocks. The [R0s W receipt](../caracal-compare-430/R0s/fair/r1-split/W-selfcal-summary.json)
has 84.68 and 84.49 s in prediction. For an illustrative 120 + 105
integrations of 1,953 rows at its 48 GiB limit, the larger chunk leaves
about 7.02 GiB after metadata and states. The first two blocks cost
2 GiB, one further working block 1 GiB, and three 4096² models with
single-precision scratch about 0.77 GiB. These numbers estimate memory
for that layout. The R0s timing on this branch remains open.

## Checks and timing

Before changing the implementation, the two new replay tests on the C5
fixture gave 6 and 8 predictions for 4 blocks. Replacing FITS after
construction changed the predictions in both precisions
(`outputs/631/red-local.log`). The first test invocation could not use
the shared pytest temp directory, so the check used `outputs/631/tmp`.

The separate [small cut](bench.py) uses C5's gain seed 20261341 and
UVW/noise seed 20261342, 16 antennas, 48 integrations, 5,760 rows,
64 channels, noise 0.05, three 256² P9 model planes, double precision,
two 24-integration Sd intervals and a 1 GiB budget capped at 2,880 rows.
For this fixture only, force 1,600-row prediction blocks to reproduce the
overlap. Time model construction through solve return. Apply and product
comparisons follow outside the timer.

On the first focused run (111 passed, 5 skipped, 1 failed), opening the
predictor earlier caused a missing FITS error to mask the incomplete row
selection error. Check row coverage first. The rerun passed 112 tests
with 5 skips in 47.44 s (`outputs/631/focused-final.log`). The tests
include exact-fit and one-byte-short budgets, saved states on and off,
phase starts, a short tail, both gridder precisions and a replacement
model at the same path. With room the Sd solves made 4 predictions
instead of 6, 8 and 10 respectively. One byte short gave 6, 8 and 10.
Gains, gain flags, delays, offsets, corrected data and flags matched the
column path byte for byte. The predicted rows matched MODEL_DATA.

For the direct comparison, built the unchanged `000d234f` with
`maturin develop --release --offline --locked --uv` and kept its
`python/snel` including the extension at `outputs/631/main/snel`.
Built the branch the same way (Rust 1.100.1, CPython 3.13.16).
In each arm run `python research/results/predict-cache-631/bench.py OUT`
with that package first on `PYTHONPATH`. The four-thread validation pair
(`outputs/631/{main,branch}-check/products.npz`) had identical dtype,
shape and bytes for all seven arrays above including the predicted rows,
21 iterations each and 6 vs 4 predictions. The branch retained
1,638,400 bytes for two blocks.

### One thread on glacier (Windows, 16 hardware threads)

Indicative small-cut timings under one exclusive host lock. Set
`RAYON_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` and
`OPENBLAS_NUM_THREADS` to 1. Run a fresh process per arm, alternating
which runs first. Pair 0 warmed up both arms. The medians below use
pairs 1–6. All seven arrays had identical dtype, shape and bytes across
all 14 runs. There were 21 iterations every time.

| Median wall | Base | Branch | Reduction |
| --- | ---: | ---: | ---: |
| Block prediction inside solve | 269.03 ms | 171.19 ms | 36.37% |
| Model construction and solve | 722.56 ms | 643.39 ms | 10.96% |

The second row includes reading the model. The first row omits setup
in both arms. The change combines avoided repeats, FITS reuse and buffer
reuse. These runs do not separate their contributions.
[Times including warmup and SHA-256 of the array bytes](timing.json).
Raw products are in `outputs/631/timing/{main,branch}-<pair>/products.npz`,
with `outputs/631/timing/data.json` and `outputs/631/timing.log`.

### Local verification

Native `python tools/check_all.py --quick --linux off` on glacier,
`outputs/check/20261223T115441Z-quick.log`, failed overall in 1,392 s.
Ruff, formatting, diff check, all three Clippy checks with warnings denied
and Rust tests passed (23 root and 534 core, 6 ignored). The Windows A1
output gate matched all 335 hashes in 37.1 s, including 108 Sp and 109 Sd
items, against the unchanged reference. The gain gate exited before
comparison. The sandbox denied access to the standard WSL archive and
the request for elevated access failed.

Stopped just the stalled pytest processes so the two gates could run.
A standalone `asyncio.run(asyncio.sleep(0))` with a 6 s traceback
timer hung in Windows `socket.accept` while creating the event loop's
socket pair. The full run's last progress lines also showed five
failures. A verbose rerun (`outputs/631/extra.log`) identified five
polynomial line-transfer tests still calling the old predictor helper
with `scans` and expecting it to select rows. The caller now selects
the rows once for all coefficient images and releases each term's
scratch. Four other failures were Dask cluster startup failures
(`assert loop is not None`, or that assertion instead of the expected
task error). All four reproduced on the saved base build
(`outputs/631/main-dask.log`, 8 passed, 1 skipped, 4 failed).

After correcting line transfer, 36 passed and 1 skipped in the immediate
rerun (`outputs/631/transfer.log`). The wider selection excluding Dask
passed 384 with 19 skips (`outputs/631/extra-final.log`, 89.95 s).
It covered the selfcal, line, delay, Sd and G6 tests. The final
`python tools/output_hash_gate.py --require --keep outputs/631/a1-final`
passed all 335 items again in 54.4 s. Its Sd summary shows 6,720 rows
at 64 channels, one prediction for one block and zero cache bytes.

## For the coordinator

The replay and small-cut checks pass. Overall acceptance is **not
decided** until the archived gain gate can run. Please rerun the full
checks with archive and loopback access. Claude reviews the branch.
After the cpu-430 chain, check R0s on nash for `blocks_predicted`,
`cache_bytes`, `cache_hits`, peak memory and wall time. No full-size
speed claim follows from this cut.
