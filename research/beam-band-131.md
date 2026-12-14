# `-beam-band` re-timed on the float32 default (issue #131)

Status: **measured 2026-12-14: null on speed** (section 8). Frozen 2026-12-14 before any run of this task. Nothing below this line's
sections 1 to 6 changes after the first run; a later change is a dated amendment, labelled post hoc.

`gemclean -beam-band` (G1, 2026-11-05, [gemclean-speed.md](gemclean-speed.md)) lets a resync
transform the beam's spectrum only as far as the longest baseline. It is off by default. Issue #131
asks whether, on the float32 multiscale path that is the default since v0.6.0, it saves enough to
become the default.

## 1. Why this is scientific work

The flag changes image bytes. G1 recorded other component counts with it (S1: 85,354 against
85,253), and task N6c on 2026-12-09 ([results/imaging-quick](results/imaging-quick/README.md)) found
on this cut, at `-nmiter 2`, dirty images and PSFs byte-identical and restored images differing by up
to 1.4e-4 σ. A default that changes results is scientific work (`AGENTS.md`, Claims): the rule is
read on a cut, the flag is already behind an option, and a claim and the default wait for the batch
run and the owner. This note does not flip the default in any outcome.

## 2. Hypothesis, and what is not claimed

On dev-img-3k, with the defaults of `main`, `-beam-band` shortens the image stage by at least 5 %
of its wall time and leaves the images equal within the tolerance of section 4.

Not claimed: anything at full size, on another sky or band, at another thread count, or on an idle
host. No comparison with another imager (radler convolves on image-size grids in f32 without band
limiting; the lever is GeMClean's own, so there is no novelty claim).

## 3. Data, build, arms

- Cut: `dev-img-3k` on nash (`docs/agents/dev-fixtures.md`): target scan 4 of UHF gate run D,
  1,024 channels, image stage only, 3,072² at 3″, 8 channels joined, D's multiscale settings.
  D's configuration has no `image.extra_args`.
- Build: a fresh clone of `origin/main` 879c179c in the run root on nash
  (`~/rang-data/outputs/20261214-beam-band-131/`), `maturin develop --release --locked`; one
  binary for every arm. Host nash (36 cores, shared).
- Arms, by `tools/dev_bench.py dev-img-3k --threads 10`, each run alone in its own shared hold of
  the heavy lock (10 slots, 32 GB), `nice -n 19 ionice -c3`, never two arms side by side:
  - `off`: the cut as it is;
  - `on`: `--set 'image.extra_args=["-beam-band"]'`;
  - `off-n2`, `on-n2`: the same two with `-nmiter 2` added, for the images only.
- Order: `off-n2`, `on-n2`, then the timed runs `off`, `on`, `on`, `off`, `off`, `on`
  (pairs 1-2, 4-3, 5-6). Load (`uptime`) and the lock's status are logged before and after each run.
- Driver and comparison: [`nash.sh`](results/beam-band-131/nash.sh),
  [`compare.py`](results/beam-band-131/compare.py), committed with this note.

## 4. Oracle and tolerance (images)

Oracle: the `off` arm of the same binary, which is `main`'s default. Two `off` runs must give
`differences: []` under `--expect` (the stage is deterministic at a fixed thread count), so that
any difference between `on` and `off` is the flag's.

Judged on the `-nmiter 2` pair only: `docs/agents/dev-fixtures.md` gives no tolerance for
deconvolved images at the clean's own stop, where a 7.6e-7 change moves the restored image by more
than 1 σ. These are N6c's tolerances, and the fixture's for a rounding-level change:

- every dirty image and PSF byte-identical;
- every restored image (8 channels and MFS): max |on − off| at most **1 σ** on source and
  **0.1 σ** off source, where σ is 1.4826 × the MAD of the `off` arm's residual image and "on
  source" is where the `off` restored image exceeds 5 σ in absolute value;
- every model image: sum within **0.1 %** (relative to the `off` sum);
- the same number of major cycles.

The same figures are computed for one to-threshold pair (runs 1 and 2) and reported, not judged.

## 5. Cost measure

Per run, from `bench.json`: the image stage's wall time and peak RSS (`/usr/bin/time -v`), CPU
seconds, the I/O record, and GeMClean's own resync seconds from the stage's report where it prints
them. These are cut timings on nash, a shared host, at 10 threads.

- Saving of a pair: (off − on) / off of the image stage's wall.
- A run whose image stage carries dev_bench's I/O-wait `note` (issue #494) is kept in the record
  and repeated once at the end; the pair is read with the repeat. At most two repeats.
- If the two arms differ in major cycles in the timed runs, the wall is still what is read (it is
  what a user gets), and the difference is stated next to the figure.

## 6. Decision rule

- **Pays, quality-neutral:** section 4 holds, the median saving of the three pairs is at least
  **5 %**, every pair saves (> 0), and the median peak RSS of `on` is at most 2 % above `off`'s.
  Then `-beam-band` gets a row in [batch-list.yaml](batch-list.yaml) and this note proposes the
  default to the owner, to be decided at the batch run. At full size the row's claim is read by:
  section 4's image tolerance replaced by the batch run's fixed terms (not worse), and an
  image-stage wall saving of at least 5 % on the option's own arm.
- **Null on speed:** section 4 holds and the saving rule does not. The option stays as it is, no
  row, the null is recorded and #131's "if it pays" is answered no on this cut.
- **Not neutral:** section 4 fails. No row whatever the saving; the figures are recorded.
- **Run invalid:** two `off` runs differ in a hash, or an arm's argv differs from the other's by
  more than the one flag. Fix and rerun; nothing is read.

5 % is the issue's and N6c's bar; G1's 10 % decided whether the code stays, which is not in question.

## 7. Seen before this was written

- G1's result (11-16 % on H2 and H3, 4-5 % on S1 on the f64 single-scale path).
- N6c, 2026-12-09, this cut, main b51bec72, two arms side by side at 8 threads each in one 16-slot
  hold: to-threshold pairs −6.9 % and −1.0 % (mean −4.0 %), `-nmiter 2` −5.7 %, beam resync 27-30 %
  shorter, images inside these tolerances. Not adopted under the same 5 % rule; it asked for an
  exclusive pair on an idle host. The bar here is therefore not blind to those numbers.
- Departures from the issue's proposal: shared holds, not an exclusive pair (the coordinator's
  word: shared holds only), three pairs run one arm at a time instead; dev-img-3k only, no S3.

## 8. Result (2026-12-14): null on speed

Runs: `nash:~/rang-data/outputs/20261214-beam-band-131/`, binary `origin/main` 879c179c, all eight
arms `rc=0`, in the frozen order, each alone in a 10-slot shared hold, `nice -n 19 ionice -c3`
(host load averages 1.6-5.1 at the starts; [load.txt](results/beam-band-131/load.txt)). The first
start failed before any stage ran (the driver fix in this branch); nothing from it is read.

**Validity.** `off-1`, `off-4` and `off-5` give the same SHA-256 for every output file, as do
`on-2`, `on-3` and `on-6`. The arms' argv differ by `-beam-band` only. No run carries dev_bench's
I/O-wait note, so no repeats.

**Images (section 4, `-nmiter 2` pair): pass.** Every dirty image and PSF byte-identical; restored
images max |on − off| 1.4e-4 σ on source and 3.1e-5 σ off source; model sums within 6.5e-8;
2 and 2 major cycles, 7,373 components each
([off-n2--on-n2.json](results/beam-band-131/off-n2--on-n2.json)).

**Speed (section 5): image stage wall, peak RSS, CPU seconds.**

| Pair | off | on | Saving |
| --- | ---: | ---: | ---: |
| 1-2 | 824.4 s | 794.1 s | 3.7 % |
| 4-3 | 827.9 s | 790.6 s | 4.5 % |
| 5-6 | 830.0 s | 790.2 s | 4.8 % |

Median saving **4.5 %**, under the 5 % bar; every pair saves. Peak RSS 17.96 GB off, 17.29 GB on
(−3.7 %); CPU 6,649-6,672 s off, 6,259-6,277 s on (−5.9 %). Every timed run stopped at the
threshold after 4 major cycles. GeMClean's `psf_and_beams` seconds are 121-122 s in both arms; the
saving is in the major cycles' resyncs. `-nmiter 2` pair: 476.1 -> 453.6 s (4.7 %).

**Reported, not judged (runs 1 and 2, to threshold).** The arms end on different models
(73,782 against 73,383 components, model flux 4.401 against 4.383 Jy, sums 0.43 % apart), so
restored images differ by up to 3.6 σ on source and 2.4 σ off source, and the final dirty and PSF
files differ too ([off-1--on-2.json](results/beam-band-131/off-1--on-2.json)). This is the clean
following a slightly different path to the same threshold (residual MAD σ 7.084e-5 against
7.097e-5), which is why section 4 judges the `-nmiter 2` pair only.

**Decision (section 6): null on speed.** Section 4 holds; the median saving is 4.5 %, under 5 %.
`-beam-band` stays off and opt-in, gets no batch-list row, and #131's "if it pays" is answered no on
this cut. This agrees with N6c (−4.0 % mean, −5.7 % at `-nmiter 2`) and is cleaner: one arm at a
time, and the three pairs within 1.1 points of each other. The run root on nash is removed; the
comparison JSONs and load log are kept in [results/beam-band-131](results/beam-band-131/).