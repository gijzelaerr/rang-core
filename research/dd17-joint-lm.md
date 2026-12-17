# DD17: a joint direction update with Levenberg-Marquardt damping in the DD kernel

Issue #420 (v0.8.0). Follows [dd9-solver.md](dd9-solver.md) (DD9),
[dd10-gs.md](dd10-gs.md) (DD10), [dd13-absorb.md](dd13-absorb.md) (DD13),
[dd14-flux-scale.md](dd14-flux-scale.md) (DD14) and
[dd16-real.md](dd16-real.md) (DD16). Branch `dd-lm-420`.
Coordinator brief 2026-12-15.

**Status: frozen 2026-12-15.** Gijs approved sections 1-9 as written
(decision card, 2026-12-15 05:54 SAST) at commit fec31318. No code had been
written or measurement made before that. From here on, sections 1-9 change
only by dated amendments, each committed before the reading it affects and
labelled post hoc if it comes after a reading.

Claims rule (AGENTS.md): this is scientific work, because the option changes
the solved gains (DD9: the updates agree only where their flag arrays
agree), not only the speed. So it goes in two steps:
- It **merges on a cut**: the option is off by default and the default stays
  bit-identical, with the simulation gates of section 5 read on O and OB,
  which run in about an hour.
- Its **claim** is the real-field reading of section 6 and, once a pipeline
  stage runs the DD solve, the batch run.

## 1. Question and hypotheses

DD9 to DD16 established the following:

- QuartiCal's Jacobi DD update is linearly unstable at the solution in 56
  of 113 O-X intervals (ρ up to 1.17). Every direction's own block is stable
  there, so the instability is facet coupling (DD9 A2, A4).
- A joint direction block, DD9's reference arm I3 (per antenna and hand,
  u = H⁻¹ J^H r over the directions, halved, with a diagonal fallback above
  condition number 1e12), closes O-X's gap at cap 500: min d1-d3 is 0.991,
  against Jacobi's 0.449 and Gauss-Seidel's 0.974. It does so at accuracy
  e/ê of 1.08-1.21.
  - It was never ported to Rust.
  - DD10 chose Gauss-Seidel (I2) instead because it needed no block solve.
- Where flag arrays agree, the three updates reach the same answer to 3e-14
  (DD9 A4, DD10 K3). The differences come from the flag ladder.
- On the real field (DD16, M₁₂) rang's Gauss-Seidel solve reads parity with
  QuartiCal + WSClean. Jacobi reads the same and is about 3 times cheaper
  there.
  - None of R, Rj or QuartiCal reached the 0.99 stop by 500 iterations
    (QuartiCal's `conv_perc` was 0.981).
  - So the iteration cap, not the stop, ends every real DD solve today.
- The weak facet d3 runs away with the wrong model (|g| up to 91 on O-F,
  156 on real RM; DD8, DD9). Gauss-Seidel lowers that but does not remove it:
  the real max is 11.6 in DD10 and 5.6 in DD13 R-QP12.

**Question.** Does a joint direction update with adaptive Levenberg-Marquardt
damping ("joint LM") reach the stop in far fewer iterations and less wall
time than the faster of Jacobi and Gauss-Seidel, at the same accuracy on
simulations where the truth is known and at the same quality as QuartiCal on
the real field? Does its damping also keep the weak facet bounded?

- **H1 (speed).** The coupled step removes the slow and unstable modes that
  Jacobi and Gauss-Seidel take hundreds of iterations to damp. The issue's
  estimate is 30-60 iterations against 500-2,000. That is Antigravity's
  estimate and is not measured.
- **H2 (same answer).** At convergence the joint update reaches the
  fixed point that Gauss-Seidel reaches wherever their flags agree, so
  accuracy is unchanged.
- **H3 (weak facet).** The damping, by rejecting steps that raise the cost,
  bounds d3's amplitude with the wrong model where Gauss-Seidel lets it
  grow.

Not asked: a better sky model, a new flag ladder, robust weights, chains of
terms, phase-only DD solves (`Kind::Phase`), or DP3's direction solvers. The
DD sky and loop are DD13's and DD16's, unchanged.

## 2. The update (implemented after approval)

`core/src/cal/diag_dd.rs` gets `DirectionUpdate::JointLm` beside `Jacobi`
(the default, which stays bit-identical) and `GaussSeidel`. It is
`diag_complex` only.

Per solution interval, iteration k:
1. Form the residual from all directions at the gains entering the
   iteration, as Jacobi does.
2. For each antenna p and hand h, form the Hermitian N_dir × N_dir block
   `H_p = Σ_q A_q ∘ (conj(g_q) g_qᵀ)` (the cross-direction terms of J^H J
   that Jacobi drops; DD9 section 3 gives them exactly) and the vector
   `J^H r_p`. The directions taken are the ones Jacobi would update: not
   pinned, not flagged, and passing the determinant test `jhj_x jhj_y ≥ 1e-6`.
3. Solve `(H_p + λ diag(H_p)) u_p = J^H r_p` by Cholesky. If the
   factorisation fails or the condition number exceeds 1e12, fall back to
   DD9's diagonal update for that block.
4. Trial step: `g ← g + u`. The step is not halved, because the damping
   takes the role that the halving plays in Jacobi.
5. Compute the interval's weighted cost χ² = Σ w |r|² at the trial gains.
   - If χ² falls: accept the step and set `λ ← max(λ / 10, λ_min)`.
   - Otherwise: reject it and set `λ ← min(λ × 10, λ_max)`. The rejected
     step still counts as an iteration, so iteration counts stay honest.
   - The initial value is `λ₀ = 1e-3`, with `λ_min = 1e-9` and
     `λ_max = 1e6`. There is one λ per interval.
6. Run the flag ladder (numbness 1e-6, trend 1e-6), the stop test,
   `finalize_gain_flags` and referencing unchanged from the Jacobi path, on
   accepted steps only.

Parallelism, `EPOCH` and the serial global stop test are as in `diag`, so
results do not depend on the thread count. The numpy reference
(`tools/oracles/dd9/dd9.py`) gets the same arm, `LM`, written first. The
Rust option is checked against it (gate K2).

Settings are frozen in this section: λ₀, the factor 10, λ_min, λ_max, the
1e12 limit and the single λ per interval. They are not tuned on the reading
sets. A different rule is a new amendment with a new run.

## 3. Data and inputs (read only)

The run roots are on glacier and come from DD9 to DD16 (`D:/rang/outputs/`):
- **B and O:** DD9's root, `dd8.insert` as frozen.
  - The sky O is in `sky.npy` (SHA-256 recorded in DD9), the truth in
    `truth.npz`, the start model M₀ᶜ in `sky.npy` of B.
  - Setups: O-X (exact sky, d0 free, 4 × 8 s) and O-F (M₀ᶜ).
- **OB:** DD14's simulation (O's sky with a MeerKAT L-band beam in the truth
  gains), with the QPN12 loop.
- **The DD13 loop:** QP12, 12 cycles, rule U, pins released from cycle 2,
  with each arm's update as the scored solver.
- **Real:** DD16's ESO 137-006 subset.
  - The convention is `rang.dd_facets` (beam in the model, pins kept,
    `LowBeamPlan` "report").
  - The 145 bad baselines are flagged, and DD16's held-out set H is held
    out.
  - DD16's M₁₂ model is used, and its QuartiCal 0.2.7 output O is the oracle.
    O is reused, not re-solved, if its files match DD16's recorded hashes.
- If any input is missing or its hash differs, that is a **Setup**
  outcome (section 7). It is rebuilt by the code that made it, with an
  amendment, before any arm runs.

## 4. Arms

Every arm runs the same data, flags, weights, models, pins, intervals,
initial gains (1), stop (0.99 converged, criterion 1e-7) and cap. Only the
update rule changes.

| Arm | Update | Where |
| --- | --- | --- |
| J | Jacobi (QuartiCal's, the default) | Rust |
| GS | Gauss-Seidel (DD10) | Rust |
| LM | joint LM (section 2) | Rust, and the numpy reference for K2 |
| I3r | DD9's I3 (joint, halved, no damping) | numpy reference only; it separates the joint block from the damping |

- Caps are 500 (the working setting) and 2000. The 2000 runs are reported
  and also used for fixed-point checks.
- Wall time comes from the Rust arms only. They run on the same host,
  thread count and build in an exclusive heavy-lock hold, interleaved
  J, GS, LM three times. The median is reported.

## 5. Gates and simulation readings (the cut; decide the merge)

**Blocking gates, read first:**
- **K1, default unchanged.** J's gains and flags are bit-identical to main's
  on O-X, O-F and the DD16 subset at cap 500. The Rust DD tests and the
  output-hash gate pass.
- **K2, port.** Rust LM equals the numpy LM arm on O-X at iterations 1, 5, 20
  and 100: gains to 1e-9 relative, flags identical, accept and reject
  sequence identical. The same holds on the synthetic cases of
  `tests/test_dd9.py`.
- **K3, fixed point (H2).** On O-X at cap 2000, on cells converged in both
  LM and GS with identical flag arrays, the gain products `g_p conj g_q`
  agree to median ≤ 1e-6 and p99 ≤ 1e-4 (DD9's rule). The share of cells
  with differing flags is reported.

**Readings (frozen):**
- **S, speed (H1)**, on O-X and B-X at 4 × 8 s, d0 free, cap 2000 without
  the global stop (DD9 A1's convention). Per interval, N_conv is the first
  iteration at which the interval's converged fraction reaches 0.99.
  Let J* be whichever of J and GS has the smaller median solve wall time
  on that set.
  - "Faster" if both hold on both sets:
    - median N_conv(LM) ≤ 0.5 × median N_conv(J*);
    - median wall time to the global stop with the stop active ≤
      0.7 × J*'s.
  - "Fewer iterations only" if the iteration clause holds and the wall
    clause does not.
  - "No" otherwise.
- **A, accuracy.** e/ê per direction (DD9's truth error over its noise
  estimate).
  - On O-X at cap 500, LM's must be ≤ 1.05 × GS's in each of d1-d3.
  - On the DD13 QP12 loop on O at 12 cycles with LM as the solver, d1's
    truth error must be ≤ 1.05 × GS's (DD13: 0.116), with d2 and d3 not
    above 1.05 × GS's.
  - The same QPN12 reading on OB (DD14) is reported beside it.
  - "Same accuracy" if every clause holds; "worse" otherwise, with the
    clause named.
- **W, weak facet (H3).** On O-F (M₀ᶜ, one solve, cap 500): d3's max |g| and
  p99 per arm.
  - "Tamed" if LM's max is ≤ 0.5 × GS's and LM's d3 truth error is ≤ GS's.
  - "Unchanged" if the max is within 0.5-2 × GS's.
  - "Worse" otherwise.
  - It is reported only and does not block the merge.

**Merge on the cut** (the option, off by default) only if K1-K3 pass, S
reads "faster", and A reads "same accuracy". The CHANGELOG then says the
option is unmeasured at full size, and the option gets a row in
`research/batch-list.md`. With S "fewer iterations only", or A "worse", the
code is kept on its branch and recorded as a null or negative result.

## 6. Real-field reading (the claim)

DD16's protocol, unchanged except for the solver:
- RW-LM: rang's facet predict, LM's gains and WSClean 3.7 facet imaging
  with `-apply-facet-solutions`, at M₁₂.
- RW-GS and RW-J are taken from DD16's archive where their hashes match;
  otherwise they are re-run in the same hold.
- The oracle is O, QuartiCal 0.2.7 `diag_complex` with direction-dependent
  solves, through the same imager.

Measures are DD16 section 6's m1, the off-axis rms in d1 and d2 annuli
(1.4826 × MAD, 5-40 px about each pin), plus wall time and iterations per
solve. The pair reading is DD16 section 7's 5 % rule: ρ_f = rms_f(A) /
rms_f(B) for f = d1, d2.
- **Deciding: RW-LM against O.**
  - "Parity" or "better": at oracle level.
  - "Worse": below the oracle.
  - "Mixed": mixed.
- **RW-LM against RW-GS and RW-J** is reported. The speed claim on the real
  field is LM's wall time to the stop (or to cap 500, if it stops there)
  over J*'s, with the converged fractions beside it.
- d3 is labelled "uncalibrated: B_nom 0.361 < 0.5" as in DD16, with its
  max |g| reported.

**Claim.** "Joint LM reaches QuartiCal's quality on the real field at
X × the wall time of rang's faster existing update" is made only if the
section 6 reading is at oracle level and section 5 merged. Whether LM
becomes the DD default is Gijs's decision on that evidence.

## 7. Outcomes (named before any result; the first matching row applies)

| Outcome | Condition |
| --- | --- |
| **Setup** | an input is missing or its hash differs, a gate cannot run, or a tool refuses. Recorded, with an amendment before any rerun |
| **Port fails** | K1 or K2 fails: a fix and a re-read of K1-K2 only. No simulation reading is read before they pass |
| **Different answer** | K3 fails: LM is not the same solver. Recorded as a negative result; no merge |
| **No speed-up** | S reads "no" or "fewer iterations only". Null result, and the branch is kept |
| **Faster on simulation, worse** | S "faster" and A "worse" |
| **Faster on simulation** | S "faster" and A "same accuracy": merge on the cut, then section 6 |
| **Faster and at oracle level** | the above, and section 6 at oracle level: the claim of section 6 |

W is reported with every outcome.

## 8. Not claimed

- No novelty. Levenberg-Marquardt on per-antenna blocks is standard, and
  DP3's DDECal and SageCal solve directions jointly.
- The comparison is against rang's own updates (QuartiCal's Jacobi, the
  Gauss-Seidel option) and QuartiCal 0.2.7, at a fixed sky model.
- No claim is made about the off-axis model gap: d1's error with M₀ᶜ is the
  model's (DD9 to DD13), and a faster solver does not change it.
- Nothing about flux scale (DD16's RACS line is unchanged), phase-only DD
  solves, or other fields.
- The issue's estimates (3-10 times fewer iterations, 30-60 iterations) are
  Antigravity's and are tested here, not assumed.

## 9. Implementation, host and cost

- **Code, after approval only:**
  - first the reference arm `LM` in `tools/oracles/dd9/dd9.py` (and I3r,
    which exists);
  - then `DirectionUpdate::JointLm` in `diag_dd.rs`, the Python binding's
    `direction_update` value `"joint_lm"` and `rang.dd_facets` passing it
    through;
  - tests: K2 on the synthetic cases in `tests/test_dd9.py`, a 4 × 4
    Cholesky fallback case, and thread-count independence.
  - All of this can be written and unit-tested in a cloud container.
- **Runs (glacier, where the DD roots are):**
  - K1-K3 and S, A, W on O, B-X and OB: about 1-2 h in an exclusive hold
    for the wall times, plus the 12-cycle loops of A (DD13 took about 3 h
    per loop arm).
  - Section 6 on the DD16 subset: about the cost of DD16's stage 2 for one
    arm.
- **Archive:** `research/results/dd17-joint-lm/`, with records, gains,
  N_conv per interval and wall times. Raw outputs stay in the run root.

## 10. For the coordinator

- This note asks Gijs to approve sections 1-9 as written, or to change
  them, before any code. The frozen settings that most need a look:
  - λ₀ and its schedule (section 2);
  - the "faster" rule: median N_conv ≤ 0.5 × and wall time ≤ 0.7 × the
    faster of Jacobi and Gauss-Seidel;
  - A's 5 % accuracy margin.
- DD16 found Jacobi equal in quality and 3 times cheaper than GS on the
  real field. That is why the speed bar is set against the faster of the
  two rather than against GS alone.
- Depends on #15 (closed) and on the DD roots still being on glacier. Their
  presence is the first Setup check.

## 11. Amendment 1 (2026-12-15, before any reading; approved by Gijs on the decision card, 06:03 SAST)

**Finding while writing the reference arm.** The frozen update of section 2
does not converge on the synthetic unit-test data. Step 4's trial `g + u` is
a full Gauss-Newton step for each antenna on its own, with the other
antennas held, so it overshoots by about a factor of 2: the two-cycle that
QuartiCal's (and StefCal's) halving removes. The damping cannot replace the
halving here. λ falls to 1e-4, every second trial is rejected, and the
accepted steps sit on the edge of the oscillation. On the test_dd9.py case
(7 antennas, 3 directions, noise 0.01 and 0.05) χ² was still falling at 400
iterations (0.25 and 0.30, GS 0.23 and 0.21 at 300), with no gain
converged, where J, GS and I3 stop at 37-42.

Probe on synthetic data only (`research/results/dd17-joint-lm/
probe_synthetic.py`, output `probe_synthetic.txt`; 10 antennas, 4
directions, off-axis models overlapping d0 by c; no reading set used),
iterations to the 0.99 stop at cap 2000:

| c | J | GS | I3 | LM frozen (step u) | LM amended (step u/2) |
| --- | --- | --- | --- | --- | --- |
| 0.0 | 37 | 34 | 35 | not reached | 35 |
| 0.7 | 98 | 106 | 47 | not reached | 47 |
| 0.9 | not reached | 933 | 100 | not reached | 100 |

**Proposed change (step 4 only):** the trial is `g + u/2`, halved as in
Jacobi, GS and I3, with the damping and the accept/reject rule on top.
Everything else in sections 2-9 stays: λ₀ = 1e-3, factor 10, λ_min 1e-9,
λ_max 1e6, the 1e12 limit, one λ per interval, the gates and readings.

What the probe says about the amended rule, before any reading: on these
cases it takes the same iterations as I3, because λ stays small and every
step is accepted, so the damping is a safeguard (it rejects a step that
raises χ²) rather than the source of the speed. The speed comes from the
joint direction block. On strongly coupled facets (c = 0.9) that block
stops in 100 iterations where GS needs 933 and Jacobi does not stop.

**Implementation notes (no rule changed).**
- χ² falls is tested on the change of the interval's cost, formed without
  cancelling against Σw|V|²: from the sums as ΔC^H A ΔC − 2 Re ΔC^H (b − A C),
  and in the kernel per cell as −Σ w (|Δv|² + 2 Re(conj(Δv) r′)). A step
  that is zero for every gain of the interval is accepted with λ unchanged
  (an interval with nothing to update must still run the ladder).
- The flag ladder's loop index is the interval's count of accepted steps.
  A rejected iteration reports the interval's converged and flagged counts
  from its last accepted step to the global stop test.
- The fallback of step 3 is the diagonal of the damped matrix,
  u_d = J^H r_d / ((1 + λ) jhj_d).

## 12. Setup outcome (2026-12-15, glacier; no gate or reading taken)

Section 10's first Setup check fails: none of the frozen inputs of section 3
exists. By section 7's first matching row the outcome is **Setup**. No gate
(K1-K3) and no reading (S, A, W, section 6) was run, no heavy lock was taken
and no run root was made. The code at c1e10785 is unchanged.

**Missing** (checked with `Test-Path` on glacier, 2026-12-15 07:00 SAST). The
D: wipe of 2026-12-10 removed most of `D:/rang/outputs`:
- DD7's root `D:/rang/outputs/dd7-20261125/`: `real/sub.ms` (the DD16
  subset), `real/facets.reg`, `b/sim.ms`, `b/sky.npy` (M₀ᶜ), `b/truth.npz`,
  `models/RM.npy`;
- DD8's root `dd8-20261125/` and DD9's root `dd9-20261126/` (`O/`, `sums/`;
  O's MS had already been deleted after DD9, to be rebuilt by `dd8.insert`);
- DD10's root `dd10-20261126/`, DD11's `dd11-20261126/` (the loop prefixes
  that DD16's `reuse.json` hashes), DD13's `dd13-20261127/` (QP12 loop,
  PSFs) and DD14's `dd14-20261127/` (OB, its QPN12 loop);
- DD16's root `20261129-dd16/`: M₁₂ and the QuartiCal 0.2.7 oracle output O,
  so the section 6 oracle cannot be reused by hash;
- upstream: DD4's `dd4-20261123/sub.ms` and the pilot
  `20261103-gemclean-heldout/real/cal2.ms` that it was cut from.

**Searched, not found:** every DD root above on D:, `~/Build/tmp`, the main
checkout's `outputs/` and `outputs/worktrees/`, `~/Worktrees/rang`, WSL `~`
(`~/rang-scratch` holds only `gemclean-57`, `tfcrop-8`) and nash
`~/rang-data` (by name: `sub.ms`, `cal2.ms`, `sim.ms`, `truth.npz`).

**What survives for a rebuild** (proposed only; section 3 requires an
amendment approved by Gijs before any arm runs):
- the builders `tools/oracles/dd7/dd7.py`, `dd8/dd8.py`, `dd9/`, `dd13/`,
  `dd14/dd14.py` and `dd16/` (`dd16.py`, `step16_*.sh`);
- the recorded hashes and build checks: `results/dd9-solver/build/O-build.json`,
  `results/dd16-real/reuse.json` and `gate/G0-G5.json`, DD14's `OB-build.json`;
  these let a rebuild be checked hash for hash where the builders are
  deterministic;
- the archives under `research/results/dd9-solver`, `dd13-absorb/loop` and
  `dd16-real/loop` are compact records (8-289 kB), not usable inputs;
- upstream data: nash `~/rang-data/e2-a/ESO137` (`ms1_primary.zarr`,
  `ms1_target.zarr`, 168 GB) and `outputs/dev-img-eso-src/eso137-lband-B.ms`
  (73 GB). Whether either reproduces `cal2.ms` (the publisher-corrected
  pilot, [gemclean-heldout.md](gemclean-heldout.md) sections 5-6) is not
  checked.
- The rebuild chain would be cal2 → DD4 `sub.ms` → DD7 `real/` and B → DD8 O
  → DD14 OB, then the DD11/DD13 loop prefixes, DD16's M₁₂ and the QuartiCal
  oracle O.

The K2 synthetic cases of `tests/test_dd9.py` pass in CI (c1e10785). They
are unit tests, not the section 5 reading on O-X.

## 13. Amendment 2 and a second Setup outcome (2026-12-15, post hoc; no gate or reading taken)

**Approval.** Gijs approved section 3's rebuild in writing on 2026-12-15 at
05:41 UTC ("yes i allow it"): the arms may run on rebuilt inputs, and every
hash that differs from its record is written here. The rebuild uses one
commit, the branch head 536766f4 (code equal to 0f486f38, main 404cae3f
merged). Two harness changes, both off by default: `dd5 noise` records a
rebuilt M₀ᶜ's hash beside the recorded one when `DD17_REBUILT_INPUTS=1`
(0f486f38), and the DD11-DD16 loops' scored solver is the joint LM update when
`DD17_SCORED_UPDATE=joint_lm` (536766f4). CI `tests` for 536766f4 is green
(run 49487664788).

**Inputs rebuilt so far, and where they are.** The glacier roots are at the
original paths, which are junctions into
`D:/rang/outputs/20261215-dd17-420/<root>`:
- `cal2.ms`: rebuilt on nash at 4eea9dff, 62 of 67 files equal to the
  archive. `DATA` differs at ulp level (`research/results/cal2-rebuild/`). It
  was copied to glacier, and all 65 checked files are equal to the nash copy.
- The 145 bad baselines: `badbaselines.json` was regenerated on nash at
  4eea9dff with the archived recipe (prep, WSClean 3 mJy, factor 5). It
  reproduces the archive exactly: 145 of 1830, weight share 0.03354934,
  misfit 0.5424, and the WSClean model's 42,675 pixels with the same total.
- DD4 (`dd4-20261123`): `sub.ms` is a CASA split equal to the nash split
  apart from HISTORY.
  - `catalogue.json` 8ad90abd, `facets.reg` cd449b85 and `header.json`
    33e8193c are equal.
  - The DI0 arm's M₀ᶜ (`DI0/cycle-4/model.npy`) is **dad1fbb3, not
    619891d3**. Högbom counts per cycle are equal (773/1208/1239/1264), and
    the cycle-0 sigma agrees to 1e-13 relative.
  - The November code (859fd7b6) gives the same cycle-0 sigma on the rebuilt
    data, so the cause is the ulp-level `DATA` difference, not code drift.
- DD5 (`dd5-20261124`):
  - The noise scale k = 0.5291444414416615 is equal.
  - Sim a's sky 590204… is equal (catalogue-made).
  - Sim b's sky is **6becb0b8, not 0756c0b7**; b's sky is M₀ᶜ.
- DD7 (`dd7-20261125`): `real/setup.json` d3a73cd4, `real/facets.reg` and
  `real/header.json` are equal. `realms.json` is equal to the archive apart
  from its timing.

**Setup outcome: DD7 compose's gate G2 fails.**

| | rebuilt (536766f4) | recorded G2 | November gemclean (859fd7b6), rebuilt `sub.ms` |
| --- | --- | --- | --- |
| deep | 65.91028873 | 65.77130902 | 65.77130902 |
| RM | 64.08166335 | 63.99925112 | |
| RM_d0 | 60.60061925 | 60.51820702 | |
| RM - RM_d0 (M₀ᶜ's d1-d3) | 3.48104410 | 3.48104410 | |

The tolerance is 1e-3 Jy, and the rebuilt deep model is 0.139 Jy (0.2 %)
away. Its d3 flux is 0.138 Jy against 0.049 Jy.

**Cause: gemclean code drift.** M₀ᶜ's d1-d3 flux reproduces to about 1e-14,
so the rebuilt data are not the cause. The archived argv was rerun with
gemclean at 859fd7b6 (which differs from 2026-11-25's main, 8f16bc60, only
in a `-plan-reuse` branch not used here) on a copy of the rebuilt
`real/sub.ms`. It gives a deep model of 65.77130901579648, equal to G2 at
1e-14. There are 128 commits to the gemclean and CLEAN sources between
859fd7b6 and 536766f4, multiscale among them: 12d2c502 (removed options),
89426370 / 9d2e9db4 / c48c04ea (#412, #432 find_maxima), and 07fe8924
(#480), f7f051f2 (#512). Which one moves the deep model is not bisected.

**Consequence.** By section 7's first row the outcome is **Setup** again.
DD7 compose (the builder) stops on G2; G2 was not loosened. DD8 and DD9 (O,
the sums), DD10-DD14 and DD16 were not run, and no K1-K3, S, A, W or section 6
reading was taken. Every later gemclean stage (DD8's GO, the DD10-DD14 loops,
DD16's G1) is expected to meet the same drift. One ruling is needed for the
whole chain:
- (a) build each stage with the commit that made it (section 3's "by the code
  that made it") and take the readings at head; or
- (b) accept current-code inputs, a new DEEP and O. The frozen gate numbers
  and DD13's 0.116 reference then no longer apply.

**Ruling (2026-12-15, Gijs's coordinator; inside the 05:41 UTC approval, since
it is section 3's own wording): option (a).** Each input is built by the code
that made it. The gemclean drift is filed as #531. For each stage the commit
is the parent of the commit that archived its results, on main:
- DD7 and DD8: cd901174 and ea683d50, with the same Rust code. DD7's deep model
  uses gemclean at 859fd7b6, whose control matched G2. 859fd7b6 differs from
  cd901174 in Rust only in f5flag, a memory test and a `-plan-reuse` branch.
- DD9: fb32a6f9.
- DD10: e9ea1200.
- DD11: 76ce0d67.
- DD12: b407c198.
- DD13: 4521ab8c.
- DD14: e2b57a3a.
- DD16: 3e396aeb.

Each stage is checked against its recorded hashes and gates.
- Hosts: DD4-DD9 and DD16 are built on glacier. DD10-DD14's loops are built on
  nash at their stage commits, in one checkout and venv per commit
  (`20261215-dd-rebuild/b-<sha>`, numpy 2.5.4, scipy 1.18.1, astropy 8.0.3,
  Python 3.14). Platform ulps cost nothing here, because M₀ᶜ already differs.
- Each loop's GS arm (rebuilt) and LM arm (reading) run on the same host.
- The DD17 readings (K1-K3, S, A, W, section 6) are taken at the branch head.

**The gates the stage builders hold (2026-12-15, checked at each stage
commit, before any run).** None compares with a November hash. Each either
compares two products of this rebuild or is a numeric tolerance, so each must
pass untouched:
- DD7: G2 to G4.
- DD8: G1 (per-facet flux against this rebuild's G2.json, 1e-6), GO (the
  inserted Δ flux against the frozen values, 1e-3), GR and GH.
- DD11 to DD13: the `reuse` copies (equal to their source) and the PSF peaks
  (against DD10's, 1e-9). The setup gate compares the rebuilt O against
  DD10's rebuilt O and DD8's O sky.
- DD14: GB 1 to 4 and R14.
- DD16: G0 (PSF peak against DD13's) and G1 (M₆ rebuilt bitwise from R-Q6),
  then G2 to G5.

The one November hash, `dd5.M0C_SHA`, is recorded through
`DD17_REBUILT_INPUTS=1`. DD4 and DD5 were built at head, as recorded above.
DD4's DI0 arm, rerun with the November code (859fd7b6) on the same rebuilt
`sub.ms`, gives model.npy bitwise equal to head's at cycles 0-4 (M₀ᶜ
dad1fbb3 both). So DD4 at head is DD4 by the code that made it. DD5's noise
scale and sim a's sky equal their record.

**DD7-DD9 rebuilt under the ruling (2026-12-15, glacier).** The DD7 root was
emptied and rebuilt. DD7 ran at cd901174, DD8 at ea683d50 (with cd901174's
venv; same Rust and `python/rang`) and DD9 at fb32a6f9, each in its own
checkout `~/Worktrees/rang/dd17-b-<sha>`.
- DD7 setup: `real/setup.json` d3a73cd4 is equal; `realms.json` has
  `data_written_equal` true.
- DD7 deep and compose: **G2 passes**. RM, RM_d0 and deep print equal to the
  recorded values in every digit (63.999251123985815, 60.5182070217989,
  65.7713090157963). The arrays differ in their low bits: DEEP is b10b0672
  (17c5dd11 recorded) and RM is 3f2b5669 (d4b84533 recorded).
- DD8: G1 passes. GO passes, with Δ flux equal to O-build.json at 4e-15 relative
  and the two residual maxima and the sky O flux equal exactly. GH passes,
  and its 169 held-out pairs (seed 8803) equal `GH-heldout.json`.
- DD9: O's build record equals `dd9-solver/build/O-build.json` at ≤4e-15
  relative. O's `sky.npy` is 25091736 (it holds M₀ᶜ). The sums O-skyO, O-M0c and
  B-M0c match their records' shapes and cell counts.

These are the inputs of K1-K3, S, W and N_conv (O-X, O-F, B-X). Their reading
follows at head (536766f4 code).

**Second ruling (2026-12-15, coordinator; #531 bisected to 172c1ce3, an
intended change).** 172c1ce3 made the f32 multiscale minor loop gemclean's
default; `-multiscale-double` keeps the f64 path. DD7's deep run at head
(536766f4) with `-multiscale-double` gives 65.77130901579646 Jy and 84,377
components, the same as the 859fd7b6 control and inside G2's 1e-3 of
65.7713090157963. Per the ruling, the remaining stages are built at head
instead of at their own commits:
- No DD10-DD16 builder calls the gemclean CLI, and 172c1ce3 touches only
  `cli.rs`; `_core.multiscale_image` (DD12) takes f64 arrays. So for these
  stages the ruling is "at head", with no flag to apply. They are *not* built
  with `-multiscale-double`.
- Head is also the right comparator: the LM arm exists only at head, so each
  loop's prefix, GS arm and LM arm come from one build.
- DD7-DD9, already built at their commits and passing their gates, stay as
  they are.
- Hosts: DD10-DD14 run at head on nash (`20261215-dd-rebuild/src` at
  536766f4). DD16 and R-Q6 run on glacier (the dd-lm-420 venv), because DD16's
  G1 is bitwise and must not cross hosts. The per-commit checkouts built on nash
  (`b-<sha>`) are unused.
- This replaces the host paragraph above.

**Protocol settlements for the readings (written 2026-12-15 11:50 SAST).**
The glacier points (K1, K2, A on O-X, W, K3) were started at 11:00 SAST,
before this paragraph was committed. None had been opened or read.
- K1: J at cap 500 on O-X, O-F and the real subset, at head and at main
  (404cae3f, its own venv, `rang._core` checked to load from that checkout),
  compared bitwise. The real subset uses RM now; M₁₂ is added when DD16's
  rebuild has it.
- K2: Rust LM at caps 1, 5, 20 and 100 with the 0.99 stop, as the unit gate,
  against the numpy LM.
- K3 and N_conv: no stop (stop fraction 2.0) at cap 2000.
- A's comparators (GS on O-X, the QP12, QPN12 and R-K12 GS loops, the oracle
  O) are re-run on the rebuilt inputs. Archived numbers are reported only,
  never compared against.
- S: exclusive hold on glacier at 16 threads, from 21:00. J, GS and LM are
  interleaved three times on O-X and B-X, cap 2000 with the 0.99 stop, and the
  median wall is reported. J* is the faster of J and GS.

**Addendum: the A loop arms (written 2026-12-15T18:25:24+02:00, before any LM loop
arm starts).**
- The LM arm of DD13's QP12 (on O) runs in a copy of the DD13 root
  (`dd13-lm`), taken after DD13's GS loop is done. The copy leaves out
  `loop/QP12`.
- The LM arm of DD14's QPN12 (on OB) runs the same way in `dd14-lm`, without
  `loop/QPN12`.
- Both run at head (536766f4) on nash, the GS arms' host and build, with
  `DD17_SCORED_UPDATE=joint_lm`. This sets `dd11.solve_cycle`'s
  direction update for every solve the loop makes.
- Reused from the GS-solved prefix, as each arm's `prefix` says:
  - QP12 copies Q12's cycles 0-1 whole and takes Q12's cycle-2 solve, so LM
    solves cycles 3-12.
  - QPN12 takes Q12's cycle-0 solve, so LM solves cycles 1-12.
- The check that the arm really is LM: the first non-reused cycle's gains
  must differ from the GS arm's.
- The comparison is the truth error per direction at cycle 12, LM against GS.
  d1 must be ≤ 1.05 × GS's, and d2 and d3 must not exceed 1.05 × GS's.

## 14. Readings (2026-12-15/16; inputs of section 13, code at head 536766f4)

Receipts are in `results/dd17-joint-lm/` (points, `S/`, `loops/`, `inputs/`,
scripts, glacier `times.log`). Glacier points ran in shared holds (8
threads); S ran in one exclusive glacier hold, 21:00-23:41 SAST.

**Gates.**
- **K1 passes.** J's gains, flags and second-solve gains and flags at
  cap 500 are bitwise equal between head and main 404cae3f on O-X, O-F and
  the real subset with RM. M₁₂ was not rebuilt (section 6 is not reached, see
  below), so the M₁₂ point was not taken. `tests` is green on the head
  (run 49589018104).
- **K2 passes.** Rust LM against numpy LM on O-X at iterations 1/5/20/100:
  max relative gain difference 9.7e-13, 3.3e-14, 3.5e-14 and 2.6e-14. Flags,
  iteration counts and accept sequences are identical.
- **K3 passes.** On O-X at cap 2000 with no stop, 109 of 113 intervals have
  identical flags (0.015 % of cells differ). Gain products agree to median
  ≤ 1.5e-9 and p99 ≤ 1.8e-8 in d0-d3.

**S, speed (frozen rule): "No".**

| set | median N_conv J / GS / LM (numpy, cap 2000, no stop) | median wall to the stop, J / GS / LM (s) | J* | LM / J* wall |
| --- | --- | --- | --- | --- |
| O-X | 1094 / 144 / 166 | 488.1 (2000 it, cap; 82 % converged) / 675.8 (855 it) / 99.9 (172 it) | J | 0.205 |
| B-X | 97 / 92 / 103 | 215.3 (887 it) / 1511.6 (1922 it) / 59.3 (104 it) | J | 0.275 |

- The wall clause holds on both sets.
- The iteration clause fails on B-X (103 > 0.5 × 97) and holds on O-X
  (166 ≤ 0.5 × 1094).
- So it is not "fewer iterations only" either. Repeat spread is ≤ 2 %
  (16 threads, three interleaved repeats).
- On O-X, J stops at the cap without reaching the stop, so its wall is
  time to the cap.
- Every LM step was accepted on O-X (172 of 172 in every interval).
- LM's per-interval N_conv equals I3r's (the relaxed joint update g+u/2) on
  both sets, so on these sets LM coincides with I3r.
- The wall gain against J* is real: 4.9× on O-X and 3.6× on B-X to the
  global stop. But the frozen rule reads iterations per interval, and there
  LM is no better than J or GS on B-X.

**A, accuracy.**
- O-X at cap 500, e/ê for LM against GS:
  - d1: 1.2046 vs 1.2046
  - d2: 1.0750 vs 1.0751
  - d3: 1.0825 vs 1.0824
  - Holds (≤ 1.0001×).
- QP12 on O at 12 cycles, truth error e_d, LM against GS:
  - d1: 0.11596 vs 0.11593 (1.0003×; DD13's archived value 0.116)
  - d2: 0.31129 vs 0.31150
  - d3: 0.31685 vs 0.31673 (1.0004×)
  - Holds.
  - LM's gains equal GS's at the reused cycle 2 and differ from cycle 3 on;
    at cycle 12 LM takes 175 iterations against GS's 500.
- QPN12 on OB: section 15.

**W, O-F with M₀ᶜ at cap 500: "unchanged".** d3 max |g| is 48.17 (LM)
against 59.03 (GS), a ratio of 0.82; p99 is 14.10 against 13.58. The truth
error of d3 is 0.9996 for both.

**Outcome (section 7, first matching row): No speed-up.**
- The inputs differ from the record only as amendment 2 sets out, and
  K1-K3 pass.
- S reads "no", so this is a null result. The branch is kept and not
  merged.
- Section 6 (the real-field reading against QuartiCal) follows only from
  "Faster on simulation", so it was not taken. DD16's M₁₂, the QuartiCal O
  and the RW arms were not rebuilt.
- What LM does show: equal accuracy, and 3.6-4.9× less wall time than J* to
  the global stop at equal fixed point. A different frozen rule would need a
  new note.

## 15. QPN12 on OB (2026-12-17; reported beside A, not a clause)

The LM arm of DD14's QPN12 ran on nash as section 13's addendum sets out
(`dd14-lm`, head 536766f4, `DD17_SCORED_UPDATE=joint_lm`, LM solves cycles
1-12). The GS arm is the rebuilt `dd14-20261127/loop/QPN12`. Receipts:
`results/dd17-joint-lm/loops/dd14-20261127/` and `loops/dd14-lm/` (the
13 `info.json` per arm), `nash/dd17-lm-QPN12.{log,time}`.

- **The arm is LM.** Cycle 0 (the reused Q12 solve) is equal in both arms.
  From cycle 1 on, the gains differ: d1-d3 truth errors 0.29719 / 0.45229 /
  1.01382 (LM) against 0.29684 / 0.45015 / 1.01550 (GS).
- **Truth error e_d at cycle 12, LM against GS:**
  - d1: 0.13798 vs 0.13969 (0.988×)
  - d2: 0.30703 vs 0.30811 (0.996×)
  - d3: 1.13381 vs 1.13565 (0.998×)
  - e/ê d1-d3: 20.69 / 8.70 / 24.31 (LM) against 20.94 / 8.74 / 24.05
    (GS).
  - Read with section 5's QP12 rule, every clause holds (≤ 1.05×).
- **Neither converges on OB.** Both arms reach the cap (500 iterations) at
  cycle 12. The fraction of intervals at the global stop is 0.204 (LM)
  against 0.144 (GS). On O (QP12), LM stopped at 175 iterations with 0.99.
  So OB's beam-corrupted truth gains do not give LM the early stop it had
  on O, and the iteration saving does not carry over.
- d3 |g|: max 3.44 (LM) against 3.33 (GS), p99 1.88 against 1.81; no cell
  above 10 in either.
- Cost: 5 h 17 min wall for 12 LM cycles on nash in a shared 8-slot hold
  (17.4 GB peak), labelled shared host in `tool-timings.md`.

**Outcome unchanged: No speed-up** (section 14). A reads "same accuracy"
on O-X and QP12, and QPN12 on OB agrees (LM 0.2-1.2 % lower truth error
in d1-d3). The branch is kept and not merged. The LM copies of the DD13
and DD14 roots on nash were deleted after their receipts were copied.
