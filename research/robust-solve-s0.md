# Robust-solve headroom test: stage 0 of the mixture-likelihood stub (protocol)

Status, 2026-12-05: **protocol frozen; nothing run.** Results go under section 8; nothing above it
changes except by dated, labelled amendment.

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

## 8. Measured result

Not run.
