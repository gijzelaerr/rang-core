# lc-phasor-482 (issue #482, item 3): phasor recurrence in the light-curve DFT

Engineering change (AGENTS.md, Claims): a speed-up that is **not
byte-identical**, so it merges on agreement within a tolerance written
before the timing. Branch `lc-phasor-482` from origin/main `c547a067`.
Sections 1 and 2 were committed before the kernel code and before any
measurement; later changes to them are dated and labelled post hoc.

**Verdict (measured 2026-12-14).** Inside the frozen tolerance by more than
five orders of magnitude everywhere it was measured: the largest
`|S_recurrence - S_direct| / A` is **6.3e-15** (a channel-group sum on the
nash cut; 4.0e-16 for the full band; tolerance 1e-9), the largest absolute
difference 1.6e-15 Jy in `dynspec.csv` and 2.2e-16 Jy in `lightcurve.csv`
at a mean amplitude A of 0.50 Jy. Weight sums, sample counts and all
snapshot FITS are byte-identical; `RANG_LIGHTCURVE_METHOD=direct` gives
main's bytes in every file on nash and passes the output-hash gate on
Windows. `rang-core lightcurve --channels-out 16` on the dev-img-3k cut,
**host nash**, 10 threads, shared, medians of 3 + 3 interleaved runs:
wall **66.6 -> 34.4 s (-48 %)** without snapshots (DFT 41.9 -> 10.0 s) and
**124.6 -> 92.9 s (-25 %)** with 15 snapshots (DFT 36.3 -> 4.8 s). Cut
timings on a shared host. **The output-hash gate's lightcurve case fails as
expected** (3 of its 11 items on both platforms: the two CSVs and
`lightcurve.json`; the 8 FITS items keep their hashes); its references are
not updated in this branch (section 5).

## 1. Proposal (written 2026-12-14, before the code)

`core/src/lightcurve.rs` evaluates `(scale[c] * base[s]).sin_cos()` for
every row, channel and position. On an evenly spaced frequency grid the
phasor of channel c + 1 is that of channel c times a fixed step
`exp(i base[s] dscale)`, so one `sin_cos` per fixed segment of 64 channels
(the seed, main's own expression, bit for bit) and one for the step replace
64. This is `predict.rs`'s `Method::Recurrence` (segments of 64 channels at
fixed channel indices, four interleaved chains, a direct fallback for a
segment whose channels are not evenly spaced within `PHASE_SLACK` = 1e-11
rad), applied to the three light-curve kernels.

What must not change, and is checked bit for bit:

- the order in which terms are added to every accumulator (rows in blocks
  of 64, channels ascending, blocks in block order), so the result stays
  independent of the thread count and only the phase factor differs;
- weight sums and sample counts (no phase factor in them);
- the snapshot FITS (the wgridder path does not use this kernel);
- which inputs are refused (a non-finite sample with weight), and that a
  flagged NaN sample never enters the arithmetic;
- a `direct` method (`RANG_LIGHTCURVE_METHOD=direct`) that is main's kernel
  bit for bit: the reference of every measurement below.

## 2. Tolerance (frozen 2026-12-14, before the code and the timing)

For every sum the kernels return (per interval and position, full band and
per channel group):

```text
|S_recurrence - S_direct| <= 1e-9 * A,    A = sum(w |V|) / sum(w)
```

with A the weighted mean visibility amplitude of the samples in that sum.
A, not |S|: residual fluxes sit near zero, and A is what bounds the
difference. Each term is `w Re[V z]`; with the same order of additions,
`|dS| <= max |dz| * A` plus the rounding of the additions themselves
(about ulp * A, as on main).

Why 1e-9:

- **The input.** Visibilities are float32: each sample carries a relative
  rounding of up to 6e-8 (half an ulp, 3e-8 on average). A tolerance of
  1e-9 * A is 30 to 60 times below what a single input sample carries, and
  the thermal noise per visibility is orders of magnitude above that again.
  A difference inside it cannot be told from the data's own rounding.
- **The precedent.** `predict.rs` holds its recurrence to
  `RECURRENCE_TOLERANCE` = 1e-9 of the summed component flux; the light
  curve inverts that predictor.

Expected size, to be measured (section 4), from two terms:

- the chain: at most 63 complex products of about 2 ulp each from an exact
  seed, about 3e-14;
- the argument: main rounds `scale[c] * base[s]` (about 1e-16 * |phase|),
  the recurrence accumulates `base[s] * dscale` and inherits the grid's own
  departure from even spacing (below `PHASE_SLACK`). At |phase| of several
  hundred radians (8 km baselines, positions 0.4 degrees out, UHF) that is
  about 1e-13.

So `|dz|` of order 1e-13 is expected, four orders inside the tolerance.

Decision rule:

- every measured difference (unit tests, the output-hash gate's lightcurve
  case, the nash cut) inside the tolerance, and the bit-for-bit list of
  section 1 holding: the branch is handed to the coordinator with the
  measured maximum and the hash change. The gate's references are **not**
  updated in this branch.
- a difference above the tolerance anywhere: not handed over as a default;
  recorded as it is.
- the re-seeding interval is 64 channels, fixed before measuring
  (`predict.rs`'s). The error is measured against chain length (16, 64,
  256, the full band) and reported; if 64 does not hold the tolerance the
  interval is shortened and the change labelled post hoc.
- timing: host nash, the dev-img-3k copy of the first part of #482, 3 + 3
  interleaved runs, `/usr/bin/time` elapsed; cut timings on a shared host.
  No gain is recorded as a null result.

## 3. The change (code at `99f591db` and the commit of this section)

- `core/src/lightcurve.rs`: `Method` (`Direct`, `Recurrence`),
  `Method::from_env` (`RANG_LIGHTCURVE_METHOD`: `direct`; unset, empty or
  `recurrence` is the recurrence; anything else is an error),
  `dft_sums_method`, `dft_sums_grouped_method`,
  `dft_sums_with_groups_method`. The three kernels' loops are untouched
  (`git diff c547a067 -- core/src/lightcurve.rs` removes no line of them):
  they are `Direct`. `Recurrence` is one function, `recurrence_sums`, for
  all three.
- Per row and segment of 64 channels the samples are copied to float64
  once (a sample without weight as zeros, so a flagged NaN never enters and
  no branch is needed per position); per position the segment's 64 phase
  factors are written to a buffer (`segment_phasors`), then the terms are
  added in channel order to the full-band sum and to the group's sum. Each
  sum receives the same terms in the same order as in `Direct`; a zero term
  leaves a sum's bits as they are.
- A segment's first channel is `Direct`'s own `(scale * base).sin_cos()`.
  A segment whose channels depart from an even grid by more than
  `PHASE_SLACK` (1e-11 rad at that row's and position's phase), or with a
  non-finite coordinate or frequency, is evaluated directly for that row
  and position.
- **Post hoc, 2026-12-14, after the first timing (section 4.3), before the
  timings and differences reported here; tolerance and decision rule
  unchanged.** Section 1 said "four interleaved chains" and a step per
  segment, as `predict.rs`. The kernel has eight chains (`LANES` = 8, so a
  factor is at most 14 products from its seed) and takes the step's phase
  factor once per row and position: a segment is walked with the band's
  step (first to last channel over the channel count) when its channels
  follow that grid to within 4 ulp of the scale values, and with its own
  step otherwise (a band of two even halves is a test). The eighth power of
  the step is three squarings, not a second `sin_cos`. Group sums are kept
  in a register per run of channels.
- `core/py`: unchanged (the bindings call the kernels that read the
  variable). `python/rang/core.py`: `RANG_LIGHTCURVE_METHOD` in
  `ENVIRONMENT` (so receipts record it); `docs/cli.md` regenerated.

## 4. Measurements

### 4.1 Differences

A = sum(w |V|) / sum(w) of each sum's samples. "Kernel level": the branch
build evaluates every interval with `direct` and with the recurrence in one
process and compares the float64 results before any text is written
(`nash/measure_diff.py`). "Outputs": `rang-core lightcurve` of the base
build (origin/main `c547a067`) against the branch build, CSV cells parsed
(`nash/compare.py`).

| Case | Sums | max \|dS\| / A, full band | per group | max \|dS\|, Jy | Bit-identical |
| --- | --- | --- | --- | --- | --- |
| Rust tests, 337 rows, 1 to 1,024 channels, phases to 1,400 rad, zero weights and flagged NaN | 8 positions | 2.6e-15 (largest of both) | | | weight sums, counts; 1 channel: everything; 1, 2 and 8 threads one result |
| Gate case, nash (linux), kernel level on the gate's MS after its last stage | 80 | 7.5e-17 | 5.9e-16 | 7.6e-18; 4.7e-17 | weight sums, counts |
| Gate case, nash, outputs of the gate itself (base PASS, branch FAIL) | 16 + 64 rows | | | 1.2e-17 (`lightcurve.csv`, 12 of 16 differ); 9.5e-17 (`dynspec.csv`, 48 of 64) | 4 snapshot FITS, every other column |
| Gate case, glacier (Windows), `direct` (PASS) against default (FAIL) | 16 + 64 rows | | | 1.3e-17; 1.1e-16 | as on nash |
| nash cut `dyn` (225 intervals, 32 positions, 16 groups), kernel level | 121,856 finite | **4.0e-16** | **6.3e-15** | 2.2e-16; 1.6e-15 | weight sums, counts |
| nash cut `dyn`, outputs, 3 base against 3 branch runs | 7,200 + 115,200 rows | | | 2.2e-16 (7,001 differ); 1.6e-15 (112,569 differ) | every other column |
| nash cut `img` (15 intervals of 15 integrations), outputs | 480 + 7,680 rows | | | 2.2e-17 (459 differ); 1.7e-16 (7,407 differ) | 15 snapshot FITS (15 of 18 files) |

- On the cut A is 0.498 to 0.550 Jy (median 0.503), the largest phase
  1,456 rad, and **no** (row, segment, position) of 224,985,600 takes the
  direct fallback: the recurrence ran everywhere. 2,286 of the 121,856
  finite sums are equal to `direct`'s.
- The branch build with `RANG_LIGHTCURVE_METHOD=direct` gives the base
  build's SHA-256 for every file of `dyn` (3 files) and `img` (18 files),
  as the base's own repeats do (`nash/compare-dyn.json`, `compare-img.json`).
  On glacier the output-hash gate passes with `direct` (references
  unchanged), so `Direct` is main's kernel on both platforms.
- The gate case has 64 channels: one segment, no mid-band seed and no
  tail. Those are covered by the Rust tests (65, 130, 132 and 1,024
  channels) and by the cut (1,024 channels, 16 segments).

**Error against the chain length** (Rust test
`recurrence_error_against_the_chain_length`, `nash/cargo_test.log`; 1,024
channels, one seed per chain length):

| Channels per seed | 1 | 16 | 64 | 256 | 1,024 |
| --- | --- | --- | --- | --- | --- |
| max \|dS\| / A | 0 (bit-identical) | 1.2e-15 | 1.5e-15 | 1.4e-15 | 9.9e-16 |
| max \|dz\| of the phase factor, phases to 1,400 rad | | 4.9e-13 | 4.9e-13 | 4.5e-13 | 4.0e-13 |

**The error does not grow with the number of steps**: it is set by the
argument term of section 2 (about 3e-16 x the phase, here 1,400 rad), not
by the chain. The re-seeding interval stays at the 64 channels fixed in
section 2 (an exact `sin_cos` at the first channel of every 64); nothing
was shortened. The phase factor's error is as predicted (order 1e-13); the
sums' is two orders smaller because the errors of the terms do not add
coherently.

### 4.2 Timings (cut timings, host nash, shared)

Host nash (2 x Xeon E5-2695 v4, 36 cores), 2026-12-14 09:10 to 09:31 SAST,
one shared hold (`heavy_lock.py run --slots 10 --mem 24`, nice 19, ionice
-c3, `RAYON_NUM_THREADS=10`), load 6 to 13 from other jobs: **cut timings
on a shared host**. Input: this task's own copy of
`~/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms` (439,425 rows, 225
integrations, 1,024 channels, 34 GB), the cut, positions (`nash/positions.csv`,
32 within 0.4 degrees) and configurations of the first part of #482
(`research/results/lightcurve-482/`, which ran at 12 threads: its 61.9 s is
not this baseline). Arms: base origin/main `c547a067` (extension SHA-256
`a5a7604a...`), branch `99f591db` (`4d3c2da2...`), each built in its own
worktree venv. One untimed warm-up, then base, branch three times per
configuration (`nash/time_arms.sh`, `nash/readings.txt`). Wall by
`/usr/bin/time -v`; stage seconds from `lightcurve.json`.

| Configuration | Arm | Wall s (3 runs) | Median | `dft` s | `read` s | `image` s | Peak RSS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `dyn`: `--no-images --channels-out 16`, 225 intervals | base | 66.9, 66.2, 66.6 | 66.6 | 42.2, 41.9, 41.9 | 23.0-23.4 | - | 245 MB |
| | branch | 34.4, 34.6, 34.3 | 34.4 | 10.0, 10.1, 10.0 | 22.9-23.1 | - | 245-246 MB |
| | branch, `direct` (1 run) | 66.5 | - | 42.0 | 23.1 | - | 245 MB |
| `img`: `--interval-steps 15 --size 1024 --scale 4asec --fits --channels-out 16`, 15 intervals | base | 125.5, 124.6, 123.9 | 124.6 | 36.3, 36.2, 36.4 | 30.3-31.1 | 56.6-57.5 | 2.86-2.87 GB |
| | branch | 93.7, 92.9, 92.4 | 92.9 | 4.8, 4.8, 4.8 | 30.2-30.9 | 56.8-57.4 | 2.86-2.87 GB |
| | branch, `direct` (1 run) | 124.4 | - | 36.6 | 30.3 | 57.0 | 2.86 GB |

- `dyn`: wall -48 % (1.94x), `dft` 4.2x. `img`: wall -25 %, `dft` 7.6x.
  The DFT gains more in `img` because an interval of 15 integrations has
  458 blocks of 64 rows for 10 threads and one of `dyn` has 31.
- After the change the read is 67 % of the `dyn` wall and the DFT 29 %; in
  `img` the wgridder is 61 %, the read 33 % and the DFT 5 %.
- Peak RSS unchanged.
- Single thread, synthetic (512 rows, 1,024 channels, 32 positions, 16
  groups; `nash/bench.rs.txt`, a test appended for the run and not
  part of the code): 26.6 ns per sample `direct`, 3.5 ns recurrence (7.5x).
- Not measured: a run without `--channels-out` (the same function, no
  group sums; 3.3 ns per sample in the microbenchmark), `--weights ms`,
  Stokes V, other thread counts, an exclusive hold, Windows timings.

### 4.3 Earlier builds (kept, not the result)

Two earlier builds of the branch were timed for one `dyn` pair each before
the run above and replaced (run root `first-build/`, `second-build/`):

| Build | `dyn` wall, base -> branch | `dft` s |
| --- | --- | --- |
| four chains, step and fourth power by `sin_cos` per segment, group sums in memory (`a18f80eb`) | 66.9 -> 38.3 s | 41.8 -> 13.5 |
| the same with group sums in a register (not committed alone) | 66.6 -> 37.5 s | 42.1 -> 12.8 |
| eight chains, the band's step once per row and position (`99f591db`) | 66.6 -> 34.4 s (median of 3) | 41.9 -> 10.0 |

The microbenchmark went 4.5 -> 3.5 ns per sample between the second and
the third. The differences of section 4.1 are the third build's.

### 4.4 Checks

| Check | Result |
| --- | --- |
| Rust, `core/` on nash, `cargo test --release --locked --lib lightcurve` | 13 passed: recurrence within tolerance of `Direct` for 1, 3, 24, 64, 65, 130 and 1,024 channels; one result from the three kernels and at 1, 2 and 8 threads; the fallback bit-identical to `Direct` on uneven channels and with a NaN coordinate; reversed grid and two even halves within tolerance; the same refusal words; the earlier bit-for-bit tests of the one-pass kernel |
| pytest `test_recurrence_agrees_with_direct_within_the_frozen_tolerance` | default against `RANG_LIGHTCURVE_METHOD=direct` on 537 rows x 200 channels x 8 groups, NaN under zero weights; the variable is read at each call; a bad value is a ValueError |
| clippy with warnings as errors | passes on 1.93.1 (nash) and in the quick check (glacier Windows and its Linux leg); on nash's `stable`, 1.100.0, the only finding is `needless_range_loop` at `core/src/cal/diag.rs:1494` (a test, on main as well; not this branch's file) |
| `python tools/check_all.py --quick` on `99f591db` (glacier, 4 slots, PowerShell) | **FAIL, on the output-hash gate's lightcurve case only**, as expected: ruff, cargo fmt, clippy, Rust tests (460 passed), pytest 2,780 passed / 174 skipped / 1 xfailed, gain-hash gate PASS, Linux leg 167 passed; 1,619 s. The same outcome in an earlier run on the first build's tree, 2,027 s |

## 5. The output-hash gate's lightcurve case

The case fails on both platforms on the same 3 of its 11 items; the 8 FITS
items (4 snapshots and their headers) keep their hashes. The references in
`tests/data/output-hashes/a1-small.json` are **not updated**: the
coordinator decides. The hashes the branch gives (`nash/gate-hashes.json`,
`glacier/gate-hashes.json`; computed with the gate's own `lightcurve_items`
and `digest` on a kept run):

| Item | linux-x86_64, reference -> branch | win32-amd64, reference -> branch |
| --- | --- | --- |
| `csv:lightcurve/lightcurve.csv` | `e785d6fa...` -> `bc9e1bfe...` | `f8a0c0cf...` -> `3731bb92...` |
| `csv:lightcurve/dynspec.csv` | `ffd21143...` -> `a2aa57c6...` | `3893aa26...` -> `97156d94...` |
| `json:lightcurve/lightcurve.json` | `ebc07d3c...` -> `567fd31f...` | `f759dbef...` -> `643ef397...` |

The linux hashes are of nash's build; CI's runner may differ from nash as
it may for any case. What changes inside the files: `flux_jy` in 12 of 16
light-curve rows and 48 of 64 dynamic-spectrum rows (the phase centre's
rows do not change), by at most 1.3e-17 Jy and 1.1e-16 Jy; the same values
in `lightcurve.json`. With the references as they are, CI's `tests` job is
red on this case on both platforms until they are recorded
(`python tools/output_hash_gate.py --update` per platform) or the default
is set to `direct`.

### 5.1 References recorded (2026-12-14, after the hand-back)

The owner approved the recurrence as the default ("yes merge it", through
the coordinator), so the references are recorded in this branch after all;
the paragraphs above describe the state before. As issue #515 did, with
`--add`: the lightcurve case of both platforms was taken out of
`tests/data/output-hashes/a1-small.json` (`c7d3c690`), then
`python tools/output_hash_gate.py --add` on glacier (`39e32860`) and on
nash (the commit after it; a fresh build of the branch from a git bundle,
`nash/record_reference.sh`). `--add` refuses unless every recorded case
matches, so the seven other cases matched on both hosts and their hashes
and provenance are untouched (`git diff c547a067 --
tests/data/output-hashes/a1-small.json` shows the lightcurve entries only).
The recorded hashes are those of the table above. The gate in compare mode
then passes on glacier and on nash. GitHub's six runners
(`output-hashes.yml`) and CI's `tests`: in the hand-back.

## 6. For the coordinator

- Branch `lc-phasor-482`, pushed, not merged; CI status in the hand-back.
  The quick check fails only on the gate case above. The full local check
  (oracles, archives) is left to the merge check.
- To decide: accept the recurrence as the default and record the six
  hashes above, or merge with `Method::from_env` defaulting to `Direct`
  (one line; outputs and references then unchanged, the speed-up behind
  `RANG_LIGHTCURVE_METHOD=recurrence`).
- Issue #482's item 3 is then done; the audit's "8-12x on multi-source
  photometry" is 4.2x to 7.6x on the DFT stage here (7.5x single thread)
  and 1.3x to 1.9x on the wall, "within 1e-13 of peak flux" holds with
  room (6e-15 of the mean amplitude).
- Next in `lightcurve` on this cut: the read (23 s of 34 s without
  snapshots; per-interval reads are issue #225) and the wgridder for
  snapshots (57 s of 93 s).
- `recurrence_sums` adds the terms of a segment one after the other (the
  order of main). A sum in several accumulators would be faster again but
  changes the order of additions; not done, not filed (no GitHub writes in
  this task).
- Where the gain stops: `PHASE_SLACK` is tested against the departure of
  the rounded scale values from an even grid, which is 1 to 3 ulp (1.8e-15
  to 3.6e-15 rad/m for 1,024 UHF channels, up to 1.1e-14 for 4,096 L-band
  channels; arithmetic on nominal grids, not a run). A row and position
  with |u l + v m + w (n - 1)| above about 2.8 km (UHF) or 0.9 km (L,
  worst segment) therefore goes the direct way: correct, without the gain.
  The cut reaches 64 m (1,456 rad); MeerKAT's 8 km baselines reach 0.9 km
  only beyond 6.7 degrees from the phase centre. For LOFAR-scale baselines
  the slack would have to be argued anew (it is `predict.rs`'s value); not
  changed here.
- nash's `stable` (1.100.0) clippy finding in `core/src/cal/diag.rs:1494`
  is on main too and in another agent's area; CI's toolchain decides
  whether it matters.
- nash: the lightcurve pytest files did not run there (the arm venvs have
  no pytest; `nash/run_all.txt` shows `pytest rc=1`); they ran in the quick
  check on glacier. Run root `~/rang-data/outputs/20261214-lc-phasor-482/`
  (both worktrees, the 34 GB copy of the cut, the kept gate runs) is
  removed at the end of the task; the fixture itself was only read.
