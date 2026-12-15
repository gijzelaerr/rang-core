<!-- SPDX-License-Identifier: MIT -->
# SumThreshold with input flags as missing values (issue #181)

Status: **measured 2026-12-15, outcome 2 by the frozen rule** (M0 was
mis-specified: it contradicts section 2; see the result). Proposal frozen
2026-12-15 (a24748ac) before any code or measurement of this task. Results go under "Measured result"; nothing above it changes
except by a dated, labelled amendment.

## 1. Question

Tricolour's SumThreshold (ported in `core/src/sumthreshold.rs`) puts every
flagged sample into its windows as its value after background subtraction:
a flagged sample whose stored value is 0 enters as 0 − background, which
on a high-SNR baseline is a large negative excursion, so the input flags
are detected again and grown by the windows and `time_extend` /
`freq_extend`. A-FLAG found that removing only that takes the first step's
93,341 new flags to 224 (`a-flag-aoflagger.md`). AOFlagger's masked
SumThreshold and Offringa et al. (2010) leave flagged samples out. Does an
option that does the same keep more data without losing real RFI?

## 2. Change

`sum_threshold` strategy kwarg `input_flags: values | missing`, default
`values` (Tricolour's rule, byte-identical). With `missing`, in every
SumThreshold window (spectrum, time and frequency passes, every major
iteration) the samples flagged at that point are left out of the window's
sum, and the window's mean is the sum over its unflagged samples divided by
their number; a window with no unflagged sample does not flag. The median
threshold, background fit and the other steps are unchanged (they already
skip flagged samples).

## 3. Rule (frozen)

Data: a fresh held-out A1 small, `simtruth_ms generate small --seeds
20261531,20261532,20261533,20261534`, all four fields, every field/scan
group through `core_flag.flag_rows` with the shipped
`tricolour-default.yaml` (both arms set `input_flags` on every
`sum_threshold` step). Truth: the generator's `rfi_mask.npz` (`any`: any
RFI in the cell; `above_5sigma`: RFI above 5σ).

Input flags, injected with `default_rng(181)` (same for both arms): three
blocks of two adjacent channels flagged at all times and baselines, and per
baseline 5 % of dumps flagged on all channels. A control runs each arm with
no input flags.

On cells not input-flagged: recall = flagged ∩ `above_5sigma` /
`above_5sigma`; FPR = flagged ∩ ¬`any` / ¬`any`; excess = FPR(with input
flags) − FPR(control) for the same arm.

| Gate | Limit |
| --- | --- |
| M0 control | `missing` flags equal `values` flags exactly with no input flags |
| M1 growth | excess(missing) ≤ 0.5 × excess(values) |
| M2 recall | recall(missing) ≥ recall(values) − 0.01 |

Outcomes: 1. M0-M2 pass: the option merges off by default with a
batch-list row; E2-N and D calibrator reads (flagged fraction, calibrator
noise, flux transfer) are left to a host session before any default
change. 2. M0 fails: a defect; fix before anything else. 3. M1 or M2 fails:
the option is not merged; the note records why.

The 0.5 and 0.01 are set before any run: the issue expects most of the
growth to go (A-FLAG's 93,341 → 224), and recall of strong RFI must not
fall by more than a point.

## Measured result

2026-12-15, cloud container, branch `input-flags-missing-181` (main
c6894673 plus the option), extension built from the branch. Held-out A1
small, seeds 20261531-4 (`run1.json`; 798,720 cross-correlation cells,
13.7 % input-flagged by the injection). Each arm about 4 s.

| Arm | flagged | new beyond input | recall (≥5σ) | FPR (clean) |
| --- | ---: | ---: | ---: | ---: |
| values, control | 30.5 % | 209,102 | 0.7102 | 0.2427 |
| values, input | 39.9 % | 209,145 | 0.7091 | 0.2429 |
| missing, control | 28.3 % | 193,942 | 0.7039 | 0.2179 |
| missing, input | 37.9 % | 193,699 | 0.7026 | 0.2176 |

Gates as frozen: **M0 fails** (missing ≠ values in the control); M1 passes
(excess FPR from the input flags: values +1.8e-4, missing −2.8e-4); M2
passes (recall 0.7026 against 0.7091, −0.65 points).

**Reading (frozen rule): outcome 2**, M0 failed. Why (post hoc analysis,
labelled): M0 assumed the control has no flags in the windows, but the
shipped strategy's `apply_static_mask` steps flag 58 % and then 27 % of the
cells before its SumThreshold steps (stage fractions of one group), and the
passes and major iterations add flags of their own. Section 2 specifies
`missing` for every sample flagged at that point, as AOFlagger's masked
kernel does, so the control cannot be identical: M0 contradicts section 2.
The code does what section 2 says; the gate was mis-specified. The kernel
check that M0 meant, no flagged sample in any window giving identical flags,
holds (`sumthreshold::tests::missing_leaves_flagged_samples_out_of_the_windows`).

**What the simulation shows (data, no claim).**
- The growth the issue is about does not occur on A1 small: Tricolour's rule
  adds 43 new flags for 109,000 injected input-flagged cells. A-FLAG's
  93,341 → 224 is on a real calibrator at high SNR, so M1 cannot be read here.
- With `missing`, the static-masked and earlier-flagged samples leave the
  windows too: 7 % fewer new flags (209,102 → 193,942) and an FPR of 0.218
  against 0.243 on clean cells, for 0.6 points of strong-RFI recall.

**Next.** No default change and no claim from this run. The option is
correct as specified and off by default (`values` is byte-identical: the
golden backend tests pass). Its claim needs the issue's real-data read (E2-N
and D calibrators: flagged fraction, calibrator noise, flux transfer), which
is a host run. The batch runner cannot set a strategy-file kwarg, so there
is no batch-list row; a host run would use a copy of the strategy with
`input_flags: missing` on each `sum_threshold` step.
