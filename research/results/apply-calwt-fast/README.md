# calwt apply without dead reads and per-channel scales (#469): identity and cut timings

Engineering change (AGENTS.md, Claims): byte-identity on the dev fixtures and
timings on small cuts. Branch `apply-calwt-fast`, code commit aa4de8ff (built
on nash as 5e705a7d, the same tree `b60a2bf0`), base main 135d3a53 (#468).
Host nash, shared, 8 slots / 24 GB and 8 threads per arm, nice 19 / ionice
-c3, plain `rang-core`. Two lanes (dev-smoke, dev-cal) ran at once beside
other jobs (load 4-25). These are **cut timings**, not full-size ones.

## What changed (`python/rang/applycal.py`)

With `apply.calwt` on, per chunk:

1. **No dead reads.** WEIGHT and WEIGHT_SPECTRUM are no longer read in
   `_read_chunk`: calwt resets them from SIGMA. `_compute_chunk` allocates
   them empty and marks the rows calwt writes; `_keep_old` reads the old
   values on the MS's thread only for rows calwt did not write (none on
   dev-smoke or dev-cal).
2. **One-channel tables at one channel.** `_weight_scale` evaluates a G or T
   table with one solution channel at `freqs[:1]`: the kernel's frequency
   resampling of one channel returns it on every channel, so the
   (rows, 1, 4) result is the same bytes, broadcast.
3. **Spectrum kept at one channel.** Without SIGMA_SPECTRUM every channel of
   the reset weight is equal, so it stays (rows, 1, 4) while every scale does
   too; it is broadcast into WEIGHT_SPECTRUM on write, and WEIGHT is its one
   channel instead of a median over equal values.
4. **`np.partition` median.** Where a median over channels is still taken
   (a B scale), `np.partition` at `(n - 1) // 2` replaces the full sort; it
   puts the same element there, NaN last as the sort does.
5. **`slice(None)`** replaces the fancy index when one (field, data
   description) group holds every row of its chunk (issue comment; 15 of 23
   groups on dev-cal, 0 of 7 on dev-smoke), so `data`, `flag` and the chunk's
   columns are views, not copies. This path runs with calwt off too.

`tests/test_apply_calwt_fast.py`: the partition median equals the sort
median bit for bit (n = 1, 2, 3, 8, 9, 64; ties, zeros, -0.0, NaN, inf, flat
rows); a one-channel G or T table's scale at the first channel equals the
kernel on every channel, with a flagged receptor; an MS apply with calwt,
serial and overlapped, over every row, one field, two groups (calwt on and
off), an uncovered table and with SIGMA_SPECTRUM, writes main's WEIGHT and
WEIGHT_SPECTRUM bytes in its rows and keeps the old ones elsewhere, reading
them exactly when a chunk has such a row. First run on nash at 5e705a7d:
81 passed, 6 skipped (`runs/pytest.log`); the whole suite in the quick
check below.

## Identity

| fixture, configuration | arms | `differences` |
| --- | --- | --- |
| dev-cal `--stages calibrate apply`, `apply.calwt=true`, D's apply targets without the target field (`dev-cal-targets.json`) | `id-dev-cal-m` / `-b` | `[]` |
| dev-smoke, all stages, `apply.calwt=true` | `id-dev-smoke-m` / `-b` | `image/summary.json`, `selfcal/summary.json`; `[]` after `recheck.py` (below) |
| dev-smoke, all stages, the fixture's own configuration (calwt off, D's default) | `def-dev-smoke-m` / `-b` | `image/summary.json`, `selfcal/summary.json`; `[]` after `recheck.py` (the same causes) |
| the apply alone on copies of one prepared MS (`probe.sh`), SHA-256 of every MS file, flag version and apply output | 8 arms per fixture (m0-m3, b0-b3), calwt on; 6 dev-smoke arms (`off-m1..3`, `off-b1..3`), calwt off | every `hashes.json` of a fixture and setting equal |

The two dev-smoke summaries differ only in what names each arm's own build,
checked key by key by `recheck.py` (`runs/recheck.log`): the interpreter path
(`apply-calwt-fast-main/.venv` vs `apply-calwt-fast/.venv`);
`gemclean_sha256`, the SHA-256 of the arm's `rang/_core.abi3.so`
(`find_gemclean` hashes the extension), which equals `sha256sum` of each
worktree's own build (`31a05189...` main, `e9de5a7f...` branch; no Rust
changed between the commits); and the raw hash the summary records for
`image-report.json`, a file with wall times whose `_stable` hash is equal in
both arms. Every MS file after every stage, every table, image and flag
version, and `apply/summary.json` are equal.

The gain-hash and output-hash gates run in the quick check (below); the
output-hash gate's apply runs with calwt off, as D's configuration.

## Cut timings: the apply alone (`probe.sh`; `runs/probe/<arm>/apply.time`)

Each arm applies to a fresh copy of the same prepared MS (main's flag and
calibrate, `apply.calwt=true` in the written configuration), timed by
`/usr/bin/time -v`. Arms 1-3 interleaved m b m b m b; arm 0 ran under
`probe.py` (part times, below).

| fixture | main 135d3a53: wall s (CPU %), peak RSS GiB | branch: wall s (CPU %), peak RSS GiB |
| --- | --- | --- |
| dev-cal, arms 1 / 2 / 3 | 373.2 / 368.3 / 362.4 (173 / 169 / 175 %), 11.85 / 11.90 / 11.85 | 129.6 / 118.0 / 121.9 (250 / 275 / 267 %), 6.25 / 6.26 / 6.26 |
| dev-cal, arm 0 (probe) | 379.2, 11.88 | 121.3, 6.31 |
| dev-smoke, arms 1 / 2 / 3 | 38.6 / 41.1 / 45.0 (172 / 161 / 154 %), 7.37 / 7.36 / 7.36 | 31.1 / 25.5 / 22.6 (153 / 188 / 203 %), 5.26 / 5.76 / 5.76 |
| dev-smoke, arm 0 (probe) | 44.1, 7.36 | 23.0, 5.76 |

dev-cal apply: median 368.3 -> 121.9 s (-67 %), peak RSS 11.9 -> 6.3 GiB.
dev-smoke apply: median 41.1 -> 25.5 s (-38 %), peak RSS 7.4 -> 5.3-5.8 GiB.

With calwt off (D's default; only the `slice(None)` change runs), the
dev-smoke apply alone (`off.sh`, m b m b m b): main 18.6 / 20.6 / 22.9 s,
branch 20.2 / 21.0 / 19.9 s, peak RSS 5.08-5.15 vs 5.15 GiB: unchanged within
noise. The default pair's single dev_bench apply stage (main 20.0 s, branch
47.6 s) ran beside the quick check's cargo build (load 10-14) and did not
repeat.
In the identity arms (dev_bench's own stage times): dev-cal apply 345.6 ->
116.8 s, dev-smoke apply 39.1 -> 24.3 s.

Where the time went (`probe.py`, `phases.py`, `runs/phases.log`; wall s,
summed over chunks on the worker or the MS's thread):

| part | dev-cal main / branch | dev-smoke main / branch |
| --- | --- | --- |
| WEIGHT + WEIGHT_SPECTRUM reads | 2.8 + 7.6 / 0 | 1.4 + 0.9 / 0 |
| `_weight_scale` (of which the kernel) | 163.6 (18.7) / 2.0 (0.4) | 7.1 (0.8) / 0.24 (0.03) |
| `_reset_weights` | 6.3 / 0.02 | 0.80 / 0.01 |
| WEIGHT median | 12.7 / 0 | 2.3 / 0 |
| correction kernel | 29.3 / 29.5 | 3.3 / 3.3 |
| `_correct` | 331.0 / 84.6 | 26.4 / 12.6 |
| MS writes | 92.1 / 52.2 | 8.9 / 6.0 |

The cost on main was `_weight_scale` building and multiplying per-channel
arrays for one-channel tables (163.6 s, of which 18.7 s in the kernel),
not the reads.

## Quick check

`tools/check_all.py --quick` on nash in the worktree `apply-calwt-fast-check`
at the branch merged with origin/main 517f1151 (tree e9142738, the tree
pushed with these receipts), Python 3.14 venv, inside `heavy_lock.py run
--slots 8 --mem 16`, nice 19 / ionice -c3: **PASS** in 939 s; pytest 2602
passed / 81 skipped, cargo test 23 + 422 passed, gain-hash gate PASS,
output-hash gate PASS (linux-x86_64, reference 6052f6ab)
(`runs/check-quick2-517f.log`, `runs/check-quick-full.log`).
origin/main then moved to b9daa170 (#461 Bool FLAG reads, #484 KCROSS/Xf
kernels; neither touches `applycal.py`). Merged (b2f1267d, tree 749f20fb;
CHANGELOG and tool-timings conflicts kept both sides) and checked again in
the same worktree (`check-rerun.sh`): **PASS** in 1,859 s, pytest 2602
passed / 81 skipped, gain-hash gate PASS, output-hash gate PASS
(`runs/check-quick-b9da.log`, `runs/check-quick-b9da-full.log`). The
dev-fixture arms above ran against main 135d3a53 and were not rerun. Two earlier tries
failed on setup, not on code: the arms' Python 3.12 venv cannot install the
docs extra's sphinx 9.2 (`runs/check-quick-py312.log`), and a fresh 3.14
venv had no maturin, so the extension was not built and the tests could not
import `rang` (`runs/check-quick2-nomaturin.log`).

## Files

`setup.sh`, `venv.sh` (worktrees and release builds), `prep.sh` (main's
stages before apply, MS kept), `probe.sh`, `probe.py`, `phases.py` (the
apply-alone arms and their part times), `arm.sh`, `lane.sh` (one lane per
fixture), `default-pair.sh` (the calwt-off identity pair), `off.sh` (the calwt-off apply-alone arms), `check.sh` (the quick
check), `recheck.py`, `dev-cal-targets.json`; `runs/` holds every arm's
notes, `apply.time`, `hashes.json`, `phases.json` (arm 0), `summary.json`,
the identity arms' `bench.json` and stage `.time` files, `recheck.log`,
`phases.log` and the check logs. The run root on nash
(`~/rang-data/outputs/20261210-apply-calwt-fast`, 622 GB of MS copies) and
the nash worktrees have been removed.
