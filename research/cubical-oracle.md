# CubiCal f-slope against QuartiCal delay_and_offset and rang's Sd (cubical-oracle)

Branch `cubical-oracle`, 2026-12-09. Owner decision 2026-12-09: the v0.7.0
comparison ("use rang instead of CARACal") runs against CARACal as shipped
(CubiCal self-calibration, AOFlagger) as well as the QuartiCal + Tricolour
stand-in used so far. This note asks whether the stand-in matters for the
self-calibration solve. **It is a post hoc diagnostic, not a frozen test:** no
claim of better quality is made or decided here, and nothing below changes
#65's or flux-gap-65's frozen readings. The installation is in
[native-oracles.md](native-oracles.md) section 8.

**Status: in progress (2026-12-09 07:50). Sources compared (section 2); CARACal smoke run; cut runs queued on nash, not measured.**

## 1. Sources read

- CubiCal at commit `ff219d07` (2023-04-13), the commit installed in the image
  CARACal 1.2.2 pulls (`quay.io/stimela/cubical:1.7.8-dev`): its
  `machines/slope_machine.py`, `kernels/f_slope.py`,
  `machines/interval_gain_machine.py`, `madmax/flagger.py`, `solver.py` and
  `DefaultParset.cfg` are byte-identical (SHA-256) to CubiCal master (`5686a1dc`,
  2024-02-12), which differs from the v1.6.4 tag only in plots and the stimela
  schema.
- CARACal v1.2.2 (`3838e747`, 2026-11-26; GitHub only, PyPI stops at 1.2.1):
  `selfcal_worker.py` `calibrate_cubical`, `selfcal_schema.yml`,
  `flag_worker.py`, `meerkat-continuum-defaults.yml`. Against `8f7bb363` (read
  by #65 and C1) the only change in these files is one line of the aimfast
  catalogue check, so #65's reading of the settings holds for 1.2.2.
- QuartiCal 0.2.7 in `rang-formats-oracle_20261030.sif`
  (`config/argument_schema.yaml`, `config/gain_schema.yaml`,
  `gains/delay_and_offset/`), and rang's `core/src/cal/delay_offset.rs` and
  `python/rang/cal_selfcal.py` (Sd), which port QuartiCal's kernel.

## 2. The three solvers side by side

CARACal's `gain_matrix_type: Fslope` becomes `--g-type f-slope
--g-update-type phase-diag` (worker `CUBICAL_MT`). The table is for the
settings CARACal ships (section 3.1 of [selfcal-caracal-65.md](selfcal-caracal-65.md)).

| | CubiCal `f-slope` (CARACal) | QuartiCal `delay_and_offset` (#65 arm O) | rang Sd (#65 arm R) |
| --- | --- | --- | --- |
| Gain per antenna p, hand h, channel ν | `exp(i(p0 + p1·x))`, x = (ν − ν_lo)/(ν_hi − ν_lo) over the chunk's channels | `exp(i(p0 + 2π (ν/ν_mid − 1)·p1))`, p1 = τ·ν_mid | as QuartiCal (a port) |
| Delay | τ = p1 / (2π (ν_hi − ν_lo)) | τ = p1/ν_mid | as QuartiCal |
| Reference frequency of the phase offset | ν_lo of the chunk (lowest channel, flagged or not) | ν_mid = (ν_lo + ν_hi)/2 | as QuartiCal |
| Model family | phase affine in ν, per antenna, hand, interval | same | same |
| Reference antenna | none (CARACal passes no `--g-ref-ant`; CubiCal's default `None`): X and Y phases unreferenced | antenna 0, zero phase on both hands (`solver.reference_antenna` 0) | antenna 0 (`refantmode` flex) |
| Data used | 2×2 (`--sel-diag 0`, CARACal's fix for 4-correlation MSs); with a Stokes I model the cross-hand model is 0, so they add nothing to JᴴJ or JᴴR | parallel hands | parallel hands |
| Update | Gauss-Newton, JᴴJ from the model only (unit-modulus gains), fixed over iterations; every update halved | Gauss-Newton, every update halved | as QuartiCal (CG on the 4×4 system, halved) |
| Start | zero (`estimate-delays` 0) | zero (`initial_estimate` false) | zero (`initial_estimate=False`) |
| Iterations | `--sol-term-iters 50` | `iter_recipe [50]` | 50 |
| Convergence | per interval ‖Δg‖²/‖g‖² ≤ ε², ε = 1e-6; stop at 99 % converged (`conv-quorum`), or 99 % stalled (relative χ² change ≤ 1e-6, checked every 5 iterations) | change ≤ 1e-6, 99 % (`convergence_criteria`, `convergence_fraction`) | stop criterion 1e-7, fraction 0.99 |
| Precision | complex64 data and model, float32 parameters (CubiCal's default) | float64 | float64 |
| Weights | `--weight-column WEIGHT` (schema default) | WEIGHT_SPECTRUM (#65 deviation 3) | WEIGHT_SPECTRUM |
| Flags during the solve | madmax at 10σ per baseline and correlation (`madmax-threshold 0,10`: none before the solve, 10 from iteration 1, every 5 iterations and at the end) and **12σ global (CubiCal's default; CARACal does not set it), already before the solve**, on residuals with the current gains | none | none |
| Flags after the solve | madmax final pass; intervals with posterior gain error > 0.3 flagged (`max-post-error`), and prior error > 0.3 (`max-prior-error`); gain flags propagate to the data (`prop-flags default`); all written to FLAG and BITFLAG `cubical` | `mad_flags` 10 per baseline, 10 global, after the solve, written to FLAG (`output.flags true`) | none (issue #58; [selfcal-madflags.md](selfcal-madflags.md) proposed) |
| Clip | 0.5-2.0 on |g| (no effect on phase-only gains) | none | 0.5-2.0 |
| Chunking | one chunk of 240 integrations × the whole band (`cal_timeslots_chunk 240`, `chan_chunk -1` → 0); one solver process, one thread (the image's numba has no TBB, CubiCal drops to one thread per worker) | `time_chunk 120`, whole band (#65 layout L1), 16 threads | per interval, 16 threads |

**What follows from the equations.** The three parametrise the same model, and
the maps between them are linear: QuartiCal's (p0, p1) and CubiCal's differ by
p1_C = 2π p1_Q (ν_hi − ν_lo)/ν_mid and p0_C = p0_Q − π p1_Q (ν_hi − ν_lo)/ν_mid.
A Gauss-Newton step is invariant under a linear change of parameters, and all
three halve every update from a zero start, so in exact arithmetic the iterates
are the same up to the reference-antenna gauge, which cancels in every
corrected parallel-hand visibility. Differences must therefore come from (a)
the flags each solver raises during the solve (only CubiCal), (b) where each
stops, (c) float32 against float64, and (d) the weight column. Whether
"f-slope equals delay_and_offset" (C1's working assumption, section 9) holds is
then a measurement of (a)-(d), below.

## 3. Runs on #65's cut (queued 2026-12-09 07:16; not yet measured)

`results/cubical-oracle/chain.sh` on nash (run root
`~/rang-data/outputs/20261209-cubical/`, base copied from #65 and checked
against its manifest, `base.verified.json`): arm C = #65's oracle sequence
with WSClean 3.7 and CubiCal as CARACal ships it (`arm_c.sh`, WEIGHT_SPECTRUM
as #65 deviation 3); snapshots before each solve; on them QuartiCal (O-ws
settings), rang Sd, CubiCal without madmax/error flags (`cbare`) and CubiCal
with WEIGHT (`cw`); `compare.py` (per-channel gains referenced to antenna 0,
A channels: |Δφ|, Δτ, Δoffset); then `post.sh` (Q1 for C on #65's score MS,
Q2/Q3, flux-gap's flux.py pairs C–O-ws and R–C, `imgdiff.py`). The CubiCal
gain formula was checked on the smoke: exp(i(p0 + p1·x)) reproduces CubiCal's
exported G:gain to 3e-8. Expected cost from the smoke: about 70 min and
about 200 GB per CubiCal cut solve (one thread), about 6 h for the chain.

**Deviation, 2026-12-09 08:45 (post hoc, made for memory and before any
solve):** CARACal's `cal_timeslots_chunk 240` puts all 225 integrations in one
chunk. CubiCal estimates about 220 GB for that, which is too much for nash's
shared lock (cap 320 GB). The first booking, 260 GB, sat at the head of the
queue and drained it, so the coordinator had it killed.

The solves now run with `--data-time-chunk 120` and `--dist-max-chunks 1`.
CubiCal estimates 154 GiB for that (113 solver + 41 I/O), booked at 155 GB.
Chunk 120 equals the solution interval, so each interval is still solved
whole and on the same data.

What can change is CubiCal's per-chunk statistics:
- the madmax MAD and the 12σ global threshold;
- the noise estimate behind the post-error flags.

Smaller chunks would split an interval. The frequency chunk must stay the
whole band: f-slope's x is normalised over the chunk's channels and
`g-freq-int 0`. So 155 GB is the floor at CARACal's solutions.

Measured on solve-1: a peak RSS of 132.2 GB and 1:35:08 wall time on one thread. It waited 6.3 h before 155 GB was free on the lock.

## 9. Proposal (not run): freezing the v0.7.0 CARACal-replacement comparison

1. Two comparators, both named in every result. **K, CARACal as shipped:**
   CARACal 1.2.2 (`3838e747`) driving its own stimela images (SIF SHA-256 in
   native-oracles section 8), the shipped `meerkat-continuum-defaults.yml`
   from the raw MS (transform, prep, flag, crosscal, flag target, selfcal),
   with only the listed deviations (UHF cell 2″, the MS shaping CARACal
   needs, threads). **Q, the stand-in:** #65's hand-run sequence (WSClean 3.7,
   QuartiCal 0.2.7, Tricolour). K is the comparator of record for "replaces
   CARACal"; Q is reported beside it.
2. Pre-register a held-out MeerKAT observation never used in development, and
   #65's cut for the selfcal-only row.
3. Quality measures fixed before running: model flux (flux-gap M1) and
   PyBDSF total flux as the flux measures (flux-gap's recommendation), #65's
   Q1 (held-out noise) and Q2, flagged fraction per stage; cost: wall, peak
   RSS and CPU-hours at 16 threads, tier 1 (exclusive, pinned).
4. Tolerances: rang "comparable" to K and to Q within frozen bounds; the
   K–Q difference measured in this note (section 3, once read) sets the floor:
   no bound tighter than the two comparators agree with each other.
5. Known matching items to settle in the note before freezing: CARACal's
   target flagging doubles the flagged fraction on UHF (flag_spw's L-band
   ranges include 856-880 MHz; AOFlagger 2.13 firstpass_QUV +21.5 % on the
   smoke), so either rang adopts the same flags for the row or the row
   reports flagging as a difference; madmax in rang's selfcal
   (selfcal-madflags) merged first; CubiCal's one solver thread is CARACal's
   cost as shipped, and an optional "tuned K" row may be added and labelled.
6. Decision rule: rang replaces CARACal on a row when it is comparable on
   every quality measure against K and at lower cost; disagreement between K
   and Q beyond the floor is reported, and K decides.
