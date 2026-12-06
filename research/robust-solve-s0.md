# Robust-solve headroom test: stage 0 of the mixture-likelihood stub (protocol)

Status, 2026-12-06: **measured; outcome GO by the frozen rule** (section 8): headroom exists (best
baseline 7.1 × the truth mask on the LUNO injections) and QuartiCal's robust mode does not take it on
real data (1.56 × Tricolour-then-solve pooled). Protocol frozen 2026-12-05 before any code or run;
nothing above section 8 changed.

Task robust-solve-s0, branch `robust-solve-s0` from main `b702c40e`. The owner approved proposal 2 of
[proposals/ranking-2026-12-05.md](proposals/ranking-2026-12-05.md): stage 0 of
[proposals/mixture-likelihood-gain-solve.md](proposals/mixture-likelihood-gain-solve.md) (its DRAFT
protocol section, 2026-12-05). Upstream tools only, like [rml-gap.md](rml-gap.md): QuartiCal 0.2.7 and
rang's existing Tricolour port and data generators, no new rang code in the product. The mixture method
is not built here. **Development only:** every data set below was read by F2 or F3 and nothing is
held out; no parameter is chosen on the results, so the reads only decide whether a stage 1-2 note is
worth freezing. No quality claim, no novelty claim.

## 1. Question

Under RFI with a known mask, does QuartiCal 0.2.7's robust solver (`solver.robust`, Student-t
reweighting) close the gap in gain-product error between Tricolour-then-solve (or no added flags) and
the truth-mask solve? On f2sim-v calibrators with rang's solver, F2 measured T 0.0318, N 0.0232,
O 0.0038 ([f2-flagger.md](f2-flagger.md) section 9, Stage 2); no robust arm has been scored on gain
error in this repository (its one run, [weights-48.md](weights-48.md) 8.1, scored weights).

## 2. Data (all read before; development only)

| Set | What | Reference ("truth") | Role |
| --- | --- | --- | --- |
| **L1** LUNO 1934−638, `MAIN_1` (scan 2, whole array, 41,786 rows × 2,048 channels, 60 % input flags) | real calibrator, F2's injection test: F1's `inject_mask` morphologies narrowband, time-burst, antenna-local, single-baseline; seeds 19, 20, 21; strength 10 σ_b (per-baseline noise as in `examples/f2_real.py`); eligible cells | the same arm on the uninjected DATA (section 4) | **gated** |
| **L2** LUNO 1830−211, `MAIN_2` (15,400 rows) | the same twelve injections (F3's R1 used both sets) | as L1 | **gated** (pooled with L1) |
| **S** f2sim-v calibrator scans (1, 2, 4; F-SIM seeds 20262131-35, `D:/rang/outputs/f2-20261106-01-sim-v`) | simulated, known RFI layer and mask | solve on RFI-free DATA (DATA − RFI) with the shared wrapper's flags, F2's Q3 reference | reported, not gated; harness check (section 6) |

Loaders: `examples/f2_real.py` `load("1934")` and `load("1830")` (WSL inputs under
`~/Github/rang/outputs/luno-*`, `l2-1830-*`), `inject` unchanged; `examples/f2_measure.py`
`load_scan` for S. Model: MODEL_DATA (LUNO), the true apparent model `model.npy` (S). Weights:
WEIGHT_SPECTRUM (LUNO), 1/σ² (S). The ranking note's "a win on F-SIM alone predicts nothing"
is why S does not gate.

## 3. Arms

Flags as in F2 (`rang.f2flag`): **shared** = the calibrator strategy without its network-replaced steps
(`shared_strategy`, static masks incl. the whole-band and `0~550 m` masks), run on the arm's DATA with
the input flags; **T** = CARACal's calibrator Tricolour strategy through rang's port
(`run_strategy(STRATEGIES["calibrator"])`) with the input flags.

| Arm | Flags | Solve |
| --- | --- | --- |
| N | shared | QuartiCal, robust off |
| T | T | QuartiCal, robust off |
| R | shared | QuartiCal, robust on |
| TR | T | QuartiCal, robust on |
| O | shared ∪ truth mask (S: `A > 0`; L: the injected cells) | QuartiCal, robust off |

Known caveat carried from F2 (section 9, "Q3 caveat"): T drops the wrapper's whole-band mask, so the
T family (T, TR) and the wrapper family (N, R, O) solve on different channel sets; only intervals valid
for every arm and every reference are scored, and intervals lost are counted.

**QuartiCal settings (frozen, all arms; WSL venv `~/Build/tmp/20261123-dd15/venv-qc027`).** One MS per
scan or case, written from the arrays by python-casacore; `input_ms.data_column=DATA`,
`weight_column=WEIGHT_SPECTRUM`, `time_chunk=0`, `freq_chunk=256`; `input_model.recipe=MODEL_DATA`;
`solver.terms=[G]`, `iter_recipe=[50,50,50]` (three traversals, so robust reweights twice; the same
recipe with robust off), `convergence_criteria=1e-7`, `convergence_fraction=0.99` (rang's
`solve_complex` defaults), `reference_antenna=0`; `G.type=complex` (full 2×2, as `solve_complex`),
`G.time_interval=2`, `G.freq_interval=32` (F2's grid (2, 32); 256-channel chunks hold 8 whole intervals);
`mad_flags.enable=false`; `output.flags=false`. ν and the covariance are fitted per solver chunk
(one scan × 256 channels). No other robust variant is run; none is tuned.

## 4. Measure (frozen)

Gain products `P_pq = G_p G_qᴴ` (2×2, all baselines, every solution interval). Error of an arm against
its reference: `Q = sqrt(Σ ‖P − P_ref‖_F² / Σ ‖P_ref‖_F²)` over intervals and baselines valid for every
arm and every reference of that case (F2's Q3 form). Pooled over cases by summing numerator and
denominator; every case enters, including cases where the injection lies under the shared flags (they
add to the sums, and are listed).

- **L1, L2: matched references.** The reference of an arm is the same flagger and the same solver mode
  on the uninjected DATA: N, O → N0 (shared, off); T → T0; R → R0 (shared, robust); TR → TR0 (T,
  robust). So Q measures the gain shift the injected RFI causes under that arm. The uninjected data
  carry their own residual RFI and are not truth; a common reference (N0 for every arm) would charge
  R and T for their response to that residual. *Addition at this freeze (not in the DRAFT):* the
  controls R0, T0 and TR0 against N0 are reported, and the common-reference reading of every arm is
  reported beside the gated one.
- **S: F2's reference.** QuartiCal robust off on DATA − RFI with the shared flags, for every arm.
- Reported, not deciding: median and p95 over (interval, baseline) of `‖ΔP‖_F / ‖P_ref‖_F`, per set,
  per morphology; QuartiCal wall time per solve (Numba; not a cost claim).

## 5. Decision rule (frozen; on L1 and L2 pooled, the 24 cases)

Read in this order:

1. **Stop, no signal:** `O > 0.90 × N` (removing the injected cells barely moves the gains): the
   measure has no power at this injection strength; recorded, nothing follows.
2. **Stop, no headroom:** `min(T, R, TR) ≤ 1.10 × O`. Recorded with which arm closes it:
   - if `min(R, TR) ≤ 1.10 × O` and `min(R, TR) ≤ 0.90 × T`: "QuartiCal's robust mode takes the gain";
     follow-up proposed is an engineering port of `solver.robust` to `core/src/solve.rs` with QuartiCal
     parity (not this method);
   - otherwise: "Tricolour already takes it"; no port proposed on this evidence.
3. **Go:** otherwise. Only then is a second note frozen for stages 1-2, with unread sets.

*Change from the DRAFT, at this freeze:* the DRAFT's headroom rule named only {R, TR}; the stub's
hypothesis compares against the best of {T, R, TR}, so T is included, and the port is proposed only
when robust beats Tricolour by 10 %. The 1.10 and 0.90 thresholds are the DRAFT's.

S's reading (the same three rules) is reported beside the decision and cannot change it.

## 6. Harness validity (frozen; before any L read)

The MS export, flags and grid are checked on S first. The harness is valid when:

- (a) rang's `solve_complex` (F2's Q3 code, `examples/f2_measure.py`) reproduces F2's f2sim-v
  calibrator Q3 for T, N, O (0.0318, 0.0232, 0.0038) within 2 % each (checks data, flags, reference);
- (b) QuartiCal robust off gives Q for N, T and O within 15 % of rang's, with the order O < N < T kept;
- (c) on S, the RMS of `‖P_QC,N − P_rang,N‖_F / ‖P_rang,N‖_F` over common intervals is ≤ 0.25 × rang's
  N Q3 (the two solvers differ by much less than the error measured).

If (a)-(c) fail, L is not read; the exporter may be fixed (plumbing, recorded in section 8) and the
check rerun. A failure that is not a plumbing error is recorded and the test stops.

## 7. Run plan

On glacier, WSL, MS scratch on WSL's ext4 (one MS per scan or case, FLAG and DATA rewritten per arm,
deleted when scored), every heavy step under `tools/heavy_lock.py run --slots 4 --mem 16`; estimate
under 3 h of shared slots (the DRAFT said under 2 h for L1 only; L2 adds about a third). Run root
`/home/gijsm/Build/tmp/20261205-robust-solve-s0`; compact results in
[results/robust-solve-s0/](results/robust-solve-s0/). Code: `examples/robust_s0.py` (flags, rang
reference solves, MS export, QuartiCal driver, scoring), committed after this note.

## 8. Measured result (2026-12-05/06, glacier, WSL, heavy lock 4 slots / 20 GB)

**Outcome by the frozen rule: GO** (L1 + L2 pooled, 24 cases, matched references): O/N 0.059
(signal), best of {T, R, TR} = T at 7.1 × O (headroom), min(R, TR)/T 1.00. The common-reference
reading also says go (best/O 12.8), and so does S (reported). Development reads only; no claim.

Run root `/home/gijsm/Build/tmp/20261205-robust-solve-s0` (WSL ext4; MSs deleted, per-job gains
kept, 962 MB); code `examples/robust_s0.py` at `9b520c2a`; archive
[results/robust-solve-s0/](results/robust-solve-s0/) (`score.json` with every arm, case and control;
`f2measure-cal-q3.json`; per-case injection records; runner scripts; `t-flag-changes.json`). L2 was
scored once before L1 finished (the go reading on L2 alone); nothing was changed after it.

### 8.1 Harness (section 6): passed

- (a) `examples/f2_measure.py` unchanged reproduces F2's archived f2sim-v calibrator Q3 to 1e-15
  (T 0.031817, N 0.023163, O 0.003781; [results/f2-flagger.json](results/f2-flagger.json)
  `stage2_validation`).
- (b) QuartiCal robust off: T 0.031282 (0.983 × rang), N 1.000 ×, O 1.000 ×; order O < N < T kept.
  The 1.7 % on T alone (same flags, same grid) is not traced.
- (c) QuartiCal N against rang N, same cells: RMS 6.4e-9, 2.8e-7 × rang's N Q3.

One plumbing fix before any QuartiCal result: the first launch deadlocked (QuartiCal waited on the
driver's MS write lock; 0 CPU; killed, booking released); the driver now closes the table while
QuartiCal runs (`9b520c2a`). No setting changed. The lock booking was 20 GB, not section 7's 16.

### 8.2 Gain-product error Q

| Set (reference) | N | T | R | TR | O | reading |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **L1 + L2 pooled (matched), gated** | 0.00834 | **0.00350** | 0.00545 | 0.00351 | 0.00049 | **go** |
| L1 1934−638 (matched) | 0.00796 | 0.00142 | 0.00575 | 0.00135 | 0.00053 | go |
| L2 1830−211 (matched) | 0.00940 | 0.00658 | 0.00444 | 0.00663 | 0.00035 | go |
| L1 + L2 pooled (common, N0) | 0.00834 | 0.00644 | 0.00628 | 0.00714 | 0.00049 | go |
| S f2sim-v (F2's reference), reported | 0.02316 | 0.03128 | **0.00816** | 0.03185 | 0.00378 | go |

Median over (interval, baseline) is 0 for N and O on L (most intervals hold no injected cell); p95
pooled matched: N 5.3e-4, T 5.0e-4, R 1.7e-4, TR 4.7e-4, O 8.1e-5. Controls on uninjected DATA
against N0 (section 4), L1 / L2: T0 0.0060 / 0.0031, R0 0.0027 / 0.0042, TR0 0.0066 / 0.0051.
Support: 778-785 k of 1.41 M (L1) and 259-262 k of 493 k (L2) interval-baselines valid for every arm.
Cases whose injection lies wholly under the shared flags (N = O = 0): L1 narrowband-20,
antenna-local-20, single-baseline-20; L2 narrowband-21, time-burst-20, antenna-local-20,
single-baseline-19, -20. They enter the sums as frozen.

### 8.3 What the numbers say (reading, not gated)

- **Headroom on both data kinds**: the truth mask's error is 7 × below the best baseline on real
  data and 2.2 × on simulation. On LUNO, Q is the shift an arm's gains make against the same arm on
  the uninjected scan, not an error against true gains.
- **QuartiCal's robust mode does not take it on real data.** Pooled, R is 1.56 × T. By set it
  splits: on 1830−211 R beats T (0.67 ×), on 1934−638 R is 4.0 × T. By morphology R does well on
  narrowband (L1 0.0013-0.0056 against N 0.0099-0.0118) and poorly on time bursts (0.0096-0.0105,
  near N): a burst over every channel and baseline of a dump fills whole solution intervals, which a
  per-visibility reweighting with one covariance per chunk cannot separate from the signal (an
  interpretation, not tested). On F-SIM (mostly narrowband carriers) R is the best baseline,
  0.26 × T: F2's pattern of simulation wins that do not carry over holds again.
- **Robust after Tricolour adds nothing per set**: TR is within 5 % of T on every set; per case it
  can (L1 antenna-local-19: TR 0.0005 against T 0.0019).
- **Negative cases.** R is worse than no flags on L1 antenna-local-19 (0.0079 against 0.0064) and
  L2 antenna-local-21 (0.0092 against 0.0082); T is worse than no flags on L2 antenna-local-19 and -21
  (0.0103, 0.0112 against 0.0042, 0.0082) and about equal on L2 narrowband-20 (0.0154 against 0.0163).
- **Why T stays 7 × above O (interpretation, not tested).** T's recall of the injected cells is
  1.00 in 21 of 24 cases (0.44, 0.92, 0.96 in the others), but its flags also change elsewhere: on
  injected DATA it flags up to 0.86 M cells outside the injection that T0 did not (0.04-4.5 × the
  injected count in cases with more than 1,000 injected cells; 7.3 × in L1 single-baseline-19) and
  unflags up to 49 k (`t-flag-changes.json`, post hoc). That suggests most of the gap between T and O
  is the cost of Tricolour's collateral flags rather than RFI it misses; an arm solving on T0 plus the
  injected cells would test it and was not run. If so, a solve-side method wins by keeping those
  cells, which is the mixture's premise.
- **Not shown:** strengths other than 10 σ_b, targets, unread data, images; QuartiCal robust
  variants other than the frozen one (256-channel chunks, recipe [50,50,50]).

### 8.4 Consequence

By section 5 a stage 1-2 note may be frozen (the coordinator's or owner's call). It needs an
unread real calibrator scan with injections (not F8's), registered before stage 1, and should carry
two points from 8.3: (1) the baseline to beat is the best of {T, R, TR} per set (T pooled and on
L1, R on L2), and the collateral-flag reading should be tested (T0 plus the injected cells) first;
(2) time bursts are where per-visibility reweighting fails, so the mixture's π per antenna and
interval should be scored on them separately. No port of `solver.robust` is proposed: it is not
better than Tricolour-then-solve on real data as a whole. The ranking's P(stage 2 passes) ≈ 0.1 is
not raised by this read.

The DRAFT's headroom rule ({R, TR} only) gives go as well (min(R, TR) = TR at 7.2 × O).

Cost (reported, Numba, not a claim): QuartiCal 13-74 s per f2sim-v solve, 85-171 s per 1830 job
(5 × 64 intervals, 56 antennas), 69-296 s per 1934 job (16 × 64); the whole run 5.2 h of 4 shared
slots, against section 7's estimate of under 3 h.

## For the coordinator

- Outcome: **go** (O/N 0.059, best/O 7.1, robust/T 1.00); development only, no claim. Robust
  against no flags 0.35 × (f2sim-v) and 0.65 × (LUNO pooled); against Tricolour 0.26 × and 1.56 ×
  (0.67 × on 1830−211, 4.0 × on 1934−638).
- Open owner decisions: whether to freeze a stage 1-2 note; the unread real calibrator scan it needs
  (not F8's); whether to first run the untested T0-plus-injection arm (half an hour of 4 slots).
- Kept: per-job gains (962 MB) under WSL `~/Build/tmp/20261205-robust-solve-s0`, so further readings
  need no re-solve; delete when stage 1-2 is decided. The QuartiCal venv is DD15's, unchanged.
- Full local check left to the merge; branch had the quick check and CI.
