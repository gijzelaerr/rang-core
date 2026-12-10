# Does main's calibrate depend on its thread count or memory limit? (dev-cal)

2026-12-10. Engineering (measured), no scientific claim. Branch `df-determinism`
from main `4045a261`. Follows `research/results/cal-concurrent-budget/README.md`
(branch `cal-concurrent-budget`, section 3's isolating pair). Host nash (Xeon
E5-2695 v4, shared). Every run under `tools/heavy_lock.py run --slots 10 --mem 16`
at nice 19 / ionice -c3. These are cut timings.

**Answer: the memory limit, not the thread count.** With `calibrate.average_time`,
every averaged solve reads its source rows in blocks. The block size comes from
`data.memory_limit_gb`, and the f64 sums of the time average depend on where the
blocks break. On dev-cal at 2.4 GiB this moves B in 3 CPARAM cells and 7
PARAMERR/SNR cells, Df in 3 CPARAM cells, and Kcross's `err_ns` in its last
digits. CORRECTED_DATA follows through B. The largest relative change is
1.5e-7, one or two float32 ulps (B's SNR, 2^-12 at about 1,640). Two threads
instead of eight change no byte.

**What was measured and what was inferred:**
- *Measured, for Df*: Df's table follows the averaged read block, and nothing
  else (section 2).
- *Inferred, for B and Kcross*: they go through the same `plan` and
  `load_averaged` path (`cal_gain.py:1019`, `cal_pol.py:768`). In arm c they
  also changed chunk count, and their blocks were not crossed.
- *Inferred, the exact arithmetic step*: that the per-block reduction in
  `average.rs` carries the change is code reading plus an f64-only NumPy
  repro. `prepare` also runs per block, but works per row.

This is a determinism bug by the project's own rule: an output depends on a
resource setting. The size is rounding level.

## 1. Arms (`tools/dev_bench.py dev-cal`, calibrate, `--expect` arm a)

Wheel: main `4045a261` (`tools/wheel/build.py`, 384 s; `wheel-hash.txt`), one venv
for every arm. The harness is `run.sh` and `drive.sh`–`drive4.sh`. Receipts are
in `bench/<arm>/` (`bench.json`, `calibrate.log`, `calibrate.time`, `summary.json`).

| Arm | Setting | calibrate s | `differences:` |
| --- | --- | ---: | --- |
| a | default: `--threads 8`, 8 GiB | 684.7 | (reference) |
| b | as a, again | 689.6 | `[]` |
| c | `data.memory_limit_gb: 2.4`, 8 threads | 1,189.1 | `calibrate/B/table.f0i`, `calibrate/Df/table.f0i`, `calibrate/summary.json`, `calibrate ms/table.f18_TSM1` |
| d | `--threads 2` (`RAYON_NUM_THREADS`, `OMP_NUM_THREADS`), 8 GiB | 1,188.0 | `[]` |
| e | as c with `RANG_CAL_CONCURRENT=0`, `--expect` **c** | 1,742.5 | `[]` |
| k | as a, `--keep`, `rang-core` through `dumpwrap.py` (writes each polarisation solve's recipe) | 736.5 | `[]` |

- **b** shows main is repeatable at fixed settings.
- **d** applied its setting: 197 % CPU against 352 % for a (`/usr/bin/time`,
  `calibrate.time`). No byte changed.
- **c**: the D config sets neither `data.threads` nor `data.memory_limit_gb`,
  so the `--set` value is the only change. `summary.json` records it as
  `chunking.memory_limit_gb: 2.4`, with K, G and B now in 2 chunks, Gsec and F
  in 4, Gpol in 10 and Kcross in 2. Element by element against a:
  - **B**: CPARAM 3 of 258,048 cells (max relative 1.9e-9); PARAMERR and SNR 7
    cells each (max relative 1.2e-7 and 1.5e-7).
  - **Df**: CPARAM 3 of 129,024 cells (max relative 9.2e-9). This includes the
    effect of the changed B, which Df pre-applies.
  - **Kcross**: table bytes equal; `err_ns` `0.0016994913010853483` to
    `...418`, `0.0001424893420023922` to `...402`.
  - **MS `table.f18`** is the `TiledCorrected` column (CORRECTED_DATA), written
    by the child's apply, which pre-applies B.
  - K, G, Gsec, F, Gpol and Xf are equal, and so are the flags.
  - Of the 28 `summary.json` leaves that differ from a (wall times, hosts and
    paths left out), 4 are results: B's and Df's `table_sha256`, and Kcross's
    two `err_ns`. The other 24 are the limit's echo: `chunking` (limit,
    rows, chunks per solve), the A step's flag-block `chunking`, and the MS
    paths of the run.
  - Element counts come from `df_blocks.py`'s comparison: `cmp-B/report.json`
    for B, and `blocks-cmp/report.json` (p8, equal to a, against c) for Df.
- Peak RSS of calibrate: 5.31 GB at 8 GiB (a, b, d, k), 1.90 GB at 2.4 GiB
  concurrent (c) and 2.41 GB serial (e).
- **e** answers whether the concurrent path (#82) has a part in it. It has
  none: serial at 2.4 GiB is byte-equal to concurrent at 2.4 GiB, and the
  log shows no child process.

The cal-concurrent-budget branch saw Df move but B stay put. That fits this
result: there, K, G and B ran before the spawn, so they ran at the whole 8 GiB.

## 2. Df alone: block size, not chunks or limit (`df_blocks.py`)

`dumpwrap.py` (arm k) wrote Df's recipe (`rang.cal_chain.recipe`: term, field,
pre-applied K/G/B/Kcross by path, `common`). `df_blocks.py` repeats that one
solve on arm k's kept MS, with only `common["budget"]` changed. It wraps
`cal_chunks.plan` so that, when asked, the averaged read block is forced to a
given number of source rows while the chunks stay as planned. Df's field is
J1939-6342: 294,903 source rows and one interval (`solint inf`, `combine
scan`), so each averaged baseline sums about 146 source rows.

| Label | Limit | Chunks | Read block (rows) | Df `table_sha256` |
| --- | ---: | ---: | ---: | --- |
| p8 | 8 GiB | 1 | 4,953 (planned) | `9a1a6882…` = arm a's (and the cal-concurrent-budget main run's) |
| p4 | 4 GiB | 1 | 2,222 (planned) | `8e226843…` = cal-concurrent-budget's `cost` and `half` |
| p2.4 | 2.4 GiB | 2 | 1,130 (planned) | `8e226843…` |
| x8 | 8 GiB | 1 | **1,130** (forced) | `8e226843…` = p2.4 |
| x2.4 | 2.4 GiB | 2 | **4,953** (forced) | `9a1a6882…` = p8 |

- The Df table follows the read block alone. The limit and the chunk count
  (1 or 2 channel chunks) change nothing once the block is fixed.
- p8 against p2.4 differs in **1 CPARAM cell of 129,024**: |Δ| 4.5e-13,
  relative 2.9e-10. PARAMERR, SNR and FLAG are equal
  (`blocks-cmp/report.json`, `blocks2/report.json`).
- p4 and p2.4 agree although their blocks differ (2,222 and 1,130). A likely
  reason (inferred, not measured): a block of
  fewer than about 2,016 rows (one integration of 63 antennas) holds at most
  one row of each baseline, so the running sum becomes purely sequential. At
  2,222 rows only some baselines get two rows in a block, and on this field
  that moved no float32 output. This is the "same Df under two splits" of the
  cal-concurrent-budget note.
- Wall time: Df took 78 s at 8 GiB against 610 s at 2.4 GiB, which reads its
  field once per channel chunk and pass. x2.4 took 903 s, run beside arm e.

## 3. The code path

1. `python/rang/cal_chunks.py:88-90` (`plan`): an averaged solve's read block
   is `budget.plan(...)`'s `block` × `AVERAGE_BLOCK_SHARE`.
   `python/rang/core_chunks.py:207` (`ChainBudget.plan`): `block = hard //
   row`, so it scales with `data.memory_limit_gb`. The docstring calls it "a
   read buffer, not a chunk".
2. `python/rang/cal_chunks.py:507-511` (`_load_averaged`): the source rows of
   the chunk are read `step = block_rows` at a time, and each block is
   accumulated into the running sums.
3. (Inferred from code reading and the NumPy repro.)
   `core/src/cal/average.rs:271` and the lines after it (`accumulate`; NumPy
   reference `cal_chunks.accumulate_numpy`, `np.add.reduceat` then
   `sum[targets] += partial`): per target, the block's rows are reduced
   pairwise (`segment_real` and `segment_complex`, lines 99 and 109), and that
   partial sum is added to the running sum. A target whose rows span blocks
   gets `(s + (a + b)) + (c + d)` instead of `s + (((a + b) + c) + d)`. The
   last f64 bit depends on the block boundaries, and now and then the cast to
   complex64 and float32 at the end of `_load_averaged` carries it into the
   solve's input.
   - The module's own claim, "the thread count changes no bit", holds (arm d).
   - The core and NumPy agree bit for bit at equal blocks
     (`tests/test_run_speed_average.py`).
   - No test holds the result fixed across block sizes.
   - Reproduced on the NumPy reference alone (30 baselines × 64 integrations ×
     64 channels): blocks of 30, 60, 300 and 900 rows give f64 averages that
     differ from one block in 77-83 % of cells.
4. **Not the cause:**
   - **Threads**: arm d. Every parallel loop on this path (`leakage::solve`,
     `crosshand::kcross` and `xf`, `average::accumulate`) maps independent
     jobs and collects them in order.
   - **Df's gauge test**: `cal_chunks.gauge` is exact over chunks, by
     histogram passes.
   - **The solve chunking**: x2.4 has 2 chunks and equals p8, which has 1.

**Verdict: a real bug, of rounding size.** Results depend on
`data.memory_limit_gb` whenever `average_time` is on, and the CARACal-style
configurations (UHF D, dev-cal, dev-smoke) all set it. The effect is one f32 ulp
in rare cells. That is far below any calibration tolerance, but it breaks the
byte-identity that every engineering change relies on:
- cut timings at another limit;
- the #456 parent share;
- a host with a smaller `memory_limit_gb`;
- `data.processes` above 1 (inferred), which divides the limit per process
  (`Budget.limit_bytes`).

`research/determinism-matrix.md` (#390) promises bit-identity across threads
and chunking, and it holds on its own set: A1 small with the tutorial
configuration, which has no `average_time` (no matrix label sets it). The
matrix never reached this path.

## 4. Proposed fix (not made here)

Make the averaged sums independent of the block boundaries. Sum each target's
rows **strictly in row order into the running sum**: `sw[t] += w_r` for each
row, in both `average::accumulate` / `accumulate_gauge` and the NumPy
references. `np.add.at` applies repeated indices in order, so it can be the
reference.
- Any read block then gives the same bits as one whole block.
- It is about 20 lines and is expected to be no slower (not measured). The f64 accuracy of a sequential sum of
  about 150 float32 terms is far beyond the float32 output.

It was not made here, because it is not result-neutral. It changes main's
averaged outputs at default settings (dev-cal B, Df, Kcross `err_ns`, and
whatever else rounds differently), so it needs its own pull request:
- the dev-cal and dev-smoke differences against main, written as a rounding
  tolerance;
- the hash gate (unaffected: its configuration does not average);
- a test that fails today: one block against several blocks of sizes 1, 2, 3
  and 7 rows, equal bit for bit;
- an `average_time` arm (`-avg`) in `tools/determinism_matrix.py`, with
  `data.memory_limit_gb` low enough to split the read block.

What it gives back:
- The #456 parent memory share needs no `summary.json` exception for Df and B.
  The acceptance check: dev-cal at 2.4 GiB equals dev-cal at 8 GiB apart from
  the `summary.json` echo of the limit. That check covers B and Kcross, which
  this note did not isolate.
- Cut runs at other limits become byte-comparable.

The other way out is to pin the block to a constant number of rows, independent
of the limit. It is smaller but wrong: it would break the memory bound that the
block exists for.

## For the coordinator

- File an issue (`kind:correctness`, `area:calibrate`): averaged solves'
  results depend on `data.memory_limit_gb` through the read block (this note,
  sections 2 and 3). I filed nothing and posted nothing.
- Add an `average_time` arm (`-avg`, with a low `data.memory_limit_gb`) to
  `tools/determinism_matrix.py`. #390's matrix does not reach this path.
- The fix in section 4 is a separate, result-changing pull request. Its
  acceptance check is dev-cal at 2.4 GiB against 8 GiB.
- #456 (cal-concurrent-budget): a threads-only split is not affected (arm d).
  A memory share waits for the fix.
- Checks: this branch adds research files only (scripts under
  `research/results/`, receipts, one `tool-timings.md` row). Ruff was run on
  the scripts. `check_all` was not run; the branch relies on CI (`tests`,
  `docs`).
- Arm e ran beside the x2.4 cross run, both under the heavy lock, so its 1,742.5 s
  is not a clean timing.

## Files

- `run.sh`, `drive.sh`, `drive2.sh`, `drive3.sh`, `drive4.sh`: the build and
  the arms. drive2's first comparison crashed on a non-float column after
  writing the three tables, and drive4 redid the comparison and the cross pass
  with the fixed `df_blocks.py`.
- `dumpwrap.py`, `df_blocks.py`: the recipe dump and the Df-alone repeats.
- `recipes/`: arm k's Gpol, Kcross, Xf and Df recipes (paths on nash).
- `blocks.out` (the first pass: variants and hashes, then the crash), `blocks-cmp/report.json`, `blocks2/report.json`,
  `cmp-B/report.json`: per-variant blocks, chunks and hashes, and per-column
  comparisons.
- `bench/<arm>/`: `bench.json`, `calibrate.log`, `calibrate.time`,
  `summary.json`.
- `times.txt`, `wheel-hash.txt`.

Run root `~/rang-data/outputs/20261210-df-determinism` on nash, removed once
these receipts were committed.
