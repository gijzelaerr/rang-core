# Issue #418: an exact (non-linearised) leakage solve

Issue #418, v0.8.0. Branch `df-exact-418`, from main `7117cca1`, cloud thread, 2026-12-15.
**Status: proposal, frozen 2026-12-15 before the code that tests it.** Later changes are dated and labelled post
hoc.

## 1. What the issue asked, and what already exists

The issue (Antigravity's review, 2026-12-09) proposed three things for |d| of 3-10 %, the UHF range:

- the full 2x2 leakage `D = [[1, d_x], [d_y, 1]]` in apply;
- Gauss-Newton steps from the linear Df solve;
- 3-10x lower on-axis instrumental polarisation (an estimate).

Since then, issue #97 (merged in 7117cca1) added CASA's `Dflls` to rang:

- `poltype: Dflls` writes `DfLLS Jones`, which is applied by its **full inverse** (`Kind::DfLls`);
- `reference: none` solves the absolute leakages on a polarised calibrator.

So the full-inverse apply exists already. What is left is the solve.

## 2. Exploration (seen data, noise-free; not a result)

Script: [results/df-exact-418/explore.py](results/df-exact-418/explore.py), output
[explore.json](results/df-exact-418/explore.json).

- Data: 16 antennas, 4 channels, 24 times over 2.4 rad of parallactic angle. A point source, unpolarised or with
  (q, u) = (0.05, 0.08). The data are `V = D_p P M P^H D_q^H` with the full matrix D, random leakage phases, and
  |d| from 0.02 to 0.10.
- Each case runs rang's current (linear) Df solve, then corrects with its leakages both by CASA's linear apply and
  by the full inverse.

Numbers at |d| = 0.08:

| calibrator | reference | max leakage error | cross-hand residual, linear apply | full inverse |
| --- | --- | ---: | ---: | ---: |
| unpolarised | refant | 1.9e-9 | 2.0e-3 | 2.0e-3 |
| polarised | refant | 6.7e-5 | 1.7e-2 | 1.7e-2 |
| polarised | none | 6.6e-5 | 2.8e-3 | 7.0e-5 |

What this shows:

1. **Unpolarised calibrator (CARACal's strategy 1).** The exact cross-hand model `(D_p M D_q^H)_XY = M_XY +
   d_x,p M_YY + conj(d_y,q) M_XX + d_x,p conj(d_y,q) M_YX` loses its last term when `M_YX = 0`. So the linear
   solve is already exact: errors of 1e-9 against the referenced truth.
   - The 2e-3 residual after apply has another cause. The subtractive reference (`d_x -> d_x + z`,
     `d_y -> d_y - conj(z)`) is an exact symmetry of the cross hands, but not of the full Jones product. The
     absolute leakages are not determined on an unpolarised calibrator.
   - No solver can remove that. Neither an exact solve nor an exact apply helps strategy 1.
2. **Polarised calibrator with no reference (strategy 2, `Dflls` with `reference: none`).** The full-inverse apply
   of #97 already gives about 40x: 2.8e-3 drops to 7.0e-5.
   - The 7e-5 left over is the solve's own error from the neglected bilinear term. It is about
     `|d|^2 sqrt(q^2+u^2)`, which is 6e-4 times the leakage error's lever.
   - This is the only place where an exact solve can still help.
3. **Polarised calibrator with a refant.** The gauge argument of item 1 applies: the residual is set by the
   reference, not by the solve.

So the claim left to test is narrow: the exact solve on a polarised calibrator without a reference.

## 3. Method (proposed)

- Use a fixed-point form of Gauss-Newton: the bilinear term is small (contraction of about
  `|d|^2 sqrt(q^2+u^2)`). Each iteration subtracts `d_x,p conj(d_y,q) M_YX` from XY and
  `d_y,p conj(d_x,q) M_XY` from YX, using the current leakages, then repeats the existing linear solve
  (`leakage.rs`) on the result. Start from the linear answer and run **3 iterations**. That needs no new kernel.
- A Df term key `exact: true`, absent by default, valid with `poltype: Dflls` only.
  - The table is DfLLS and is applied by its full inverse.
  - A linear-apply `Df Jones` table with an exact solve would mix conventions, so that combination is refused.
- The configuration hash and every output are unchanged when the key is absent.

## 4. Gates (frozen)

The data are the exploration's generator at |d| = 0.08 with (q, u) = (0.05, 0.08), `reference: none`. The noisy
arms add complex Gaussian noise of sigma 1e-3 per correlation, with seeds 418, 419 and 420.

| Row | Quantity | Rule |
| --- | --- | --- |
| E1 | noise-free: max abs(d - truth) with `exact` | <= 1e-8 (linear: 6.6e-5) |
| E2 | noise-free: max cross-hand residual after the full-inverse apply with `exact` | <= 1e-7 (linear: 7.0e-5) |
| E3 | noisy: median abs(d - truth) with `exact`, against linear, per seed | exact <= linear in every seed |
| E4 | unpolarised with a refant: `exact` against linear | identical to 1e-12 (the bilinear term is 0) |
| E5 | key absent | configuration hash and outputs byte-identical (tests) |

Decision:

- E1-E5 all pass: merge the key off by default, with a `batch-list.md` row and a CHANGELOG entry saying that it is
  unmeasured on real data.
- Any of E1-E4 fails: record the failure here and do not merge.

The real-data read, a UHF polarised calibrator, belongs to the batch run. The issue's estimate of a 3-10x on-axis
gain is not expected for strategy 1 (section 2, item 1); that gain was mostly delivered by #97's full-inverse
apply for strategy 2.

## 5. Implementation (2026-12-15, after the freeze)

- `cal_pol._df_exact`: `EXACT_ITERATIONS = 3` fixed-point steps. Each step subtracts the bilinear terms from the
  data's cross hands and repeats the linear kernel (`leakage.rs`), with no new kernel.
  - Flagged leakages count as 0.
  - The flags, errors and chi2 come from the last step.
  - In the chunked path (`budget`) each chunk is a whole solve (whole intervals, or channels of one interval), so
    it iterates on its own.
- Df key `exact` (absent by default, in `ABSENT_TERM_KEYS`). It is refused unless `poltype: Dflls`. It reaches the
  solve through `polcal_terms` and `cal_chain`, and the receipt records `exact` and `exact_iterations`.

## 6. Measured (cloud container, 2026-12-15)

Script: [results/df-exact-418/gates.py](results/df-exact-418/gates.py), output
[gates.json](results/df-exact-418/gates.json).

| Row | Linear | Exact | Rule | Met |
| --- | ---: | ---: | --- | --- |
| E1 noise-free max abs(d - truth) | 6.6e-5 | 9.5e-10 | <= 1e-8 | yes |
| E2 noise-free max cross residual, full-inverse apply | 7.0e-5 | 2.2e-8 | <= 1e-7 | yes |
| E3 noisy median abs(d - truth), seed 418 / 419 / 420 | 1.24e-4 / 6.78e-5 / 1.19e-4 | 1.11e-4 / 6.47e-5 / 1.10e-4 | exact <= linear per seed | yes |
| E4 unpolarised, refant: max abs(exact - linear) | | 0 | <= 1e-12 | yes |
| E5 key absent | | | hash and outputs unchanged | yes (`tests/test_df_exact_418.py`; the key is not in the resolved term) |

Every gate passes, so by section 4 the key merges, off by default. Under noise of 1e-3, the exact solve lowers the
median leakage error by 5-11 %: the removed bias is 2.6e-5 against a noise error of about 1e-4.

## For the coordinator

- The option is ready to merge on ordinary checks. It changes nothing unless `exact: true` is set on a Dflls Df
  term.
- No `batch-list.yaml` row was added. `tools/batch_run.py` sets dotted dict keys and cannot address a term in
  `calibrate.polcal.terms`. Also, none of the proposed batch-set entries runs a Dflls term (CARACal's strategy 2).
  The real-data read needs a strategy-2 configuration on a polarised UHF calibrator. That needs either a batch-set
  entry plus list addressing in the runner, or a one-off host run.
- The issue's 3-10x on-axis estimate does not hold for strategy 1: there the floor is the reference's gauge
  (section 2, item 1). For strategy 2, #97's full-inverse apply already delivered most of it, about 40x on the
  exploration.
