# convolver-480 (issue #480): `Convolver::inverse_scaled` keeps its rows and inverts columns in blocks

Engineering change (AGENTS.md, Claims): byte-identity and a timing on a cut.
Branch `convolver-480` from origin/main `c7ef0df6`. Host glacier (Ryzen 7
7700X, 8 cores), 2026-12-12 18:55 to 19:30 local time, in the owner's daytime
use: every run below is a **shared-lock probe** (`heavy_lock.py run --slots 4
--mem 12`, 4 threads), a cut timing on a shared host. The exclusive timing is
not run (section 5). Script, records and logs in `glacier/`.

The idea is from Antigravity's audit (`outputs/agent-mail/from-antigravity.md`,
2026-12-10T02:08, item 5; issue #480).

**Verdict.** The function is 1.5 times faster and bit-identical, and it is
not part of any image: **GeMClean never calls it**, so GeMClean's wall time
and peak memory are unchanged (measured null, section 4). It is the inverse
half of P10's find_maxima form (b), which was measured and not wired
(`research/p10-fourier-minor.md` 5.1); its callers are `p10_bench` and one
unit test. In `p10_bench` at 4096², per call: 0.119 -> 0.077 s (medians of 3
run means, 4 threads); form (b) over 3 scales 0.530 -> 0.398 s, still 2.2
times form (a)'s 0.182 s, so the P10 verdict on form (b) stands.

## 1. The audit's claims, checked before any code

`grep -rn inverse_scaled core/src` at `c7ef0df6`:

| Place | What |
| --- | --- |
| `core/src/gemclean/convolver_body.rs:758` | the function |
| `core/src/gemclean.rs:369` | the wrapper over the two precisions (f64 only) |
| `core/src/bin/p10_bench.rs:367` | the P10 micro-bench, find_maxima form (b) |
| `core/src/gemclean/multiscale.rs:2867` | a unit test (`#[cfg(test)]`) |

Nothing in `core/py`, `python/` or `tools/` names it, and no option reaches it.

| Claim (issue #480) | Finding |
| --- | --- |
| "gridding" | No. It is the 2n FFT convolver of the minor cycle, and of that only the unwired form (b). No gridder and no imaging run executes it. |
| allocates `n × keep` complex values per call, 268 MB at 4096² | Holds: `vec![ZERO; n * keep]`, 4,096 × 4,097 × 16 B = 268.5 MB, zero-filled and freed every call. |
| one column per task, scattered to `r * keep + c` | Holds. |
| "neighbouring threads share every 64-byte line" | Probably overstated; reasoned from the code, not measured. Rayon hands a thread a contiguous range of columns, so two threads should meet only on the lines at the ends of their ranges, and the scatter's stride (each column writes `n` values `keep × 16` B apart, one cache line and at 4096² one page per value) is the likelier cost. The 1.5 times of section 4 is not split between the allocation, the stride and the blocking. |
| `spectral_pass` reuses `ConvolverBuffers` and blocks `COLUMN_BLOCK = 8` columns | Holds. |
| proposal: take `&mut ConvolverBuffers` | Not taken: it changes the signature in `gemclean.rs` and `multiscale.rs`, which other branches hold. The convolver's own work space (`self.buffers`, as `apply_into` uses it) does the same with no caller changed. |

No profile of an imaging run was taken: there is no run in which the function
appears. The per-call timer added to `p10_bench` (first commit of the branch,
`a3637727`) is the profile.

## 2. The change

`core/src/gemclean/convolver_body.rs`, `inverse_scaled` only:

- the rows between the column pass and the row pass are the convolver's own
  `buffers.rows`, grown once and kept (not cleared: every one of the first
  `n × keep` values is written before `rows_to_image` reads it);
- a task takes `COLUMN_BLOCK` (8) columns in the per-thread work space of
  `lease()` (stride `m + COLUMN_PAD`, as `spectral_pass`), inverts each, and
  writes each row's 8 values as one contiguous run;
- the per-task `vec!` pair of `for_each_init` is gone (the leased work space
  is kept in the convolver's pool).

Each column is the same `m` values through the same plan, so the bits are the
same. A convolver that `inverse_scaled` was called on now keeps `n × keep`
complex values (268 MB at 4096² in f64) until it is dropped; `held_bytes`
counts them. Today that is the bench's `plain` convolver only.

## 3. Identity

- Unit test `inverse_scaled_keeps_its_bits` (in `convolver_body.rs`, so it
  runs for the f64 and the f32 transforms): the old body, kept as
  `inverse_scaled_reference` under `#[cfg(test)]`, against the new one, by
  `to_bits`, in rayon pools of 1, 2 and 8 threads; column counts 25, 18, 16
  and 5 (a multiple of the block and not), `n` even and odd; first call,
  repeated call, and a call after `apply` left other values in the kept rows;
  the output pre-filled with NaN. The old form is itself equal across the
  three thread counts. Both pass.
- `p10_bench`: the FNV-1a hash of the output bits of the three
  `inverse_scaled` calls is equal in main and branch in all 12 runs
  (`25a2b939836847ac` at 2048², `9b1a0aab8bf269c0` at 4096²).
- GeMClean on `h5.ms` (section 4): every FITS of the 28 runs equal between the
  arms and between repetitions (5 files in Stokes I, 51 in IQUV; sha256 in
  `glacier/gemclean.jsonl`).
- The output-hash and gain-hash gates of `python tools/check_all.py --quick`
  pass with the references unchanged (at `b3246998`, which only moves the test
  module to the end of the file after the Linux leg's clippy refused it in
  the middle; the timed binaries are `07fe8924`, the same non-test code).

## 4. Timings (shared-lock probes, cut timings, glacier)

Arms: `main` is the branch's first commit `a3637727` (origin/main's library,
plus the timer in `p10_bench`), `branch` is `07fe8924`; `cargo build --release
--locked --bin gemclean --bin p10_bench`, sha256 in `glacier/binaries.sha256`.
`python run.py ROOT p10 3 N 2 4` and `python run.py ROOT gemclean 3 4` (then
`FIRST_REP=4 ... gemclean 4 4`), each inside one `heavy_lock.py run --slots 4
--mem 12` hold, arms interleaved and the first arm alternating. Peak memory is
the process's PeakWorkingSetSize.

`p10_bench N 2 3`, `RAYON_NUM_THREADS=4`, 3 runs per arm; per run the mean of
9 calls (3 scales × 3 repetitions), ranges over the runs, median in brackets:

| | main | branch | ratio |
| --- | ---: | ---: | ---: |
| 2048², `inverse_scaled` per call, s | 0.0283-0.0293 (0.0292) | 0.0190-0.0201 (0.0199) | 1.47 |
| 2048², form (b), 3 scales, s | 0.126-0.129 (0.1285) | 0.098-0.101 (0.1007) | 1.28 |
| 2048², form (a), 3 scales, s (control) | 0.047-0.049 | 0.046-0.048 | - |
| 2048², peak working set, MB | 1,704.0 | 1,704.1 | - |
| 4096², `inverse_scaled` per call, s | 0.118-0.122 (0.1191) | 0.0765-0.0794 (0.0768) | 1.55 |
| 4096², form (b), 3 scales, s | 0.519-0.533 (0.5297) | 0.396-0.405 (0.3976) | 1.33 |
| 4096², form (a), 3 scales, s (control) | 0.182-0.187 | 0.182-0.186 | - |
| 4096², peak working set, MB | 6,734.0 | 6,734.0 | - |

The process peak does not move: the 268 MB of rows were freed between calls
and are far below the bench's peak (the beams' spectra), so keeping them
neither raises nor lowers it.

GeMClean on stop28's `h5.ms` (simulated point sources, 1,814,400 rows, 8
channels, 14.5 M visibilities; copied read-only from
`D:\rang\outputs\stop28-20261116\data` to `~/Build/tmp/20261212-convolver-480`,
nothing written under D:, the copy removed afterwards): `-size 2048 2048
-scale 1.5asec -weight briggs 0.5 -niter 2000 -mgain 0.9 -auto-threshold 3
-data-column DATA -no-update-model-required -j 4`, with `-pol I -multiscale`
(I) and `-channels-out 2 -join-channels -pol IQUV -join-polarizations
-no-reorder` (IQUV). Wall seconds per repetition, main / branch:

| Rep | host | I | IQUV | peak working set I, MB | IQUV, MB |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | another session's check running | 8.52 / 8.60 | 38.37 / 41.61 | 1,757.6 / 1,757.6 | 1,911.1 / 1,910.8 |
| 2 | the same | 8.87 / 8.57 | 40.09 / 42.69 | 1,750.9 / 1,751.4 | 1,910.5 / 1,911.0 |
| 3 | the same | 9.05 / 9.35 | 40.28 / 45.09 | 1,751.9 / 1,750.7 | 1,911.3 / 1,910.9 |
| 4 | the same, ending | 12.37 / 11.77 | 40.28 / 48.00 | 1,751.3 / 1,750.4 | 1,909.9 / 1,910.5 |
| 5 | otherwise idle | 8.69 / 8.64 | 38.38 / 38.16 | 1,751.3 / 1,751.3 | 1,910.9 / 1,910.2 |
| 6 | otherwise idle | 8.49 / 8.48 | 38.33 / 38.14 | 1,750.1 / 1,750.5 | 1,910.4 / 1,910.7 |
| 7 | otherwise idle | 8.56 / 8.55 | 38.29 / 38.54 | 1,751.2 / 1,750.2 | 1,910.8 / 1,910.9 |

**Null**, as the call sites say it must be: with the host otherwise idle
(repetitions 5-7) the medians are 8.56 / 8.55 s (I) and 38.33 / 38.16 s
(IQUV), and the peak working set differs by under 1 MB. In repetitions 1-4 an
8-slot check of another session ran beside the probes (7.7 cores in use by
`heavy_lock.py status`); the branch's IQUV runs were 3-8 s slower in all four
of those pairs, with the first arm alternating, and equal in the three quiet
pairs. **That difference under load is not explained**: the code changed is
not executed by gemclean, the binaries differ only in the dead function, and
the other job's load was not recorded per run, so load on the overlapping run
is a guess, not a measurement. The exclusive run of section 5 would settle
it. All seven repetitions are kept in `glacier/gemclean.jsonl`.

## 5. Not done

- The exclusive timing on glacier (from 21:00) is not run. For GeMClean it
  times code that is not executed, and is the run that would settle the
  loaded IQUV pairs of section 4. The commands, with the
  binaries rebuilt from `a3637727` and `07fe8924` into `ROOT/bin` as
  `{gemclean,p10_bench}-{main,branch}.exe` and `h5.ms` copied to `ROOT`:

  ```
  python tools/heavy_lock.py run -- python research/results/convolver-480/glacier/run.py ROOT p10 3 4096 2 16
  python tools/heavy_lock.py run -- python research/results/convolver-480/glacier/run.py ROOT gemclean 3 8
  ```

- No full-size run and no dev-fixture run: neither executes the function.

## For the coordinator

- Merge candidate: `convolver-480`, two code files (`convolver_body.rs`,
  `bin/p10_bench.rs`); no forbidden file touched. Hash references unchanged.
- Issue #480 can close as done with its title corrected in the closing
  comment: not gridding, no imaging run affected, 1.5 times on the function,
  form (b) still slower than form (a).
- If form (b) is ever wired, the kept rows are `n × keep × 16` B per convolver
  it is called on; share one work space across scales then.
- Whether `inverse_scaled` and `spectrum_of` should stay at all while form (b)
  is not wired is an owner or coordinator call; not filed as an issue here.
