<!-- SPDX-License-Identifier: MIT -->
# SumThreshold with input flags as missing values (issue #181)

Status: **proposal, frozen 2026-12-15** before any code or measurement of
this task. Results go under "Measured result"; nothing above it changes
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

(not yet run)
