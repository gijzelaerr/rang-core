# Gate 3c dirty L∞ misses: WSClean's small inversion and gridder accuracy

Post hoc diagnostic, 2026-12-09, branch `g3c-smallinv`. No claim, no rescoring:
every gate-3c reading below was seen before this note was written. Owner priority
for v0.7.0: the UHF (#11) and S-band (#18) gate-3c misses must be fixed or
attributed (`research/roadmap.md`).

Status: **protocol (sections 1-4) committed before any arm was imaged.**

## 1. The misses and the hypothesis

| Gate | dirty L∞ / peak (≤ 1e-6) | worst sub-band | inner 2/3 | WSClean's smallest inversion grid (archived log) |
| --- | ---: | --- | ---: | --- |
| UHF D | 1.31e-3 | 0000 | 5.7e-6 | 3,456² for 6,144² (`D/R/ws3c-dirty.out`) |
| UHF H | 3.55e-4 | 0000 | 1.9e-6 | 3,456² (`H/R/ws3c-dirty.out`) |
| S0 | 6.41e-4 | 0003 | 2.5e-5 | log gone with the run root |
| S1 | 5.35e-4 | 0004 | 1.7e-6 | log gone with the run root |

Hypothesis (code review, `outputs/agent-mail/from-antigravity.md` Part 1 item 1):
(a) the UHF and S-band gate scripts run WSClean 3.7 with its default minimum grid
resolution ("small inversion": grid at the Nyquist size, upsample to the image),
while GeMClean grids onto the full image, and (b) at `-wgridder-accuracy 1e-4`
the two gridders may choose different kernels.

**The review's file:line claims, checked.**

- `research/results/uhf-gate/scripts/ug.py:384-386` calls `P.wsclean_argv(...)`
  without `nosi`; `sg.py` reuses `ws3c` unchanged (its line 10). True.
- `research/results/e2-acceptance-scripts/e2_post.py:1334` (`nosi=False`) and
  `:1359` (`-no-small-inversion` only when `nosi`). True.
- gate3c-rerun's flag: the insert is `research/results/gate3c-rerun/g3r.py:211`
  (`argv.insert(-1, "-no-min-grid-resolution")`), not line 258 (that is the diff
  step's `met` line). The claim holds, the line number does not.
- `core/src/wgridder.rs:877` `choose_kernel` uses one thread and `COST_VLEN`
  (`= 8`, line 63). True as a statement about rang's code; whether WSClean's
  choice differs is tested only black-box here (no ducc0 source is read).
- WSClean 3.7's usage text lists `-no-min-grid-resolution` ("Perform prediction
  and inversion at the Nyquist resolution and upscale ... Default: on");
  `-no-small-inversion` (e2_post's spelling) is not in the usage text. The arms
  below use `-no-min-grid-resolution` and check the log for the absence of
  "Minimal inversion size".
- The archived UHF D WSClean logs print `Minimal inversion size: 3371 x 3371,
  using optimal: 3456 x 3456` for sub-band 0 up to 5,880² for sub-band 7: small
  inversion was on in the gate.

## 2. Data: the gate inputs are gone, so two proxies

The gates' own 3c inputs no longer exist on nash: UHF D's and H's MS have no
`CORRECTED_1GC` (dropped by the chain; H's MS is removed), and the S-band run
root (`20261202-sband-run`) is deleted. Regenerating apply output was not chosen
(hours of apply per block for a diagnostic of the imager). Instead:

- **U (UHF D proxy):** the dev fixture `dev-img-3k` (UHF D target scan 4,
  439,425 rows, D's `CORRECTED_1GC` as `CORRECTED_DATA`, 4-channel average to
  1,024 channels), copied into the run root.
- **S (S0 proxy):** S0's raw development MS
  (`sband-gate-20261127/1747682474/dev/1747682474-dev.ms`), target A3528S scan 4,
  `DATA`, 4-channel average to 1,024 channels (CASA 6.7 `mstransform` in the
  pinned `rang-o-casa` image), into the run root. Uncalibrated: a test of the
  imagers on S0's uv coverage, not of S0's image.

Both get gate 3c's matched state (WEIGHT_SPECTRUM renamed away, unit WEIGHT, as
`e2_post.UNIT_PY`) and the gates' image argv: 6,144², 3″ (U) or 1″ (S),
Briggs 0.5, 8 output channels joined, `-niter 0`, unit weights in GeMClean.
Both imagers grid the same averaged channels. Because the proxies differ from
the gate inputs (time range, averaging, calibration), a proxy reading shows the
mechanism at the gate's geometry; it does not rescore any gate. D's and S0's
attribution is from their proxy; H and S1 (same band, same geometry, same
pattern) are **inferred**.

## 3. Arms

Run root `nash:~/rang-data/outputs/20261209-g3c-smallinv/{U,S}`; scripts in
[results/g3c-small-inversion/](results/g3c-small-inversion/) (`g3s.sh`,
`g3s_unit.py`, `g3s_score.py`). GeMClean from the gates' frozen wheel
(`~/Build/tmp/20261126-uhf-gate/wheel2-venv`); WSClean 3.7 KERN
(`rang-o-casa_6.7.6.14.sif`, as the gates) unless marked native
(`rang-wsclean-native-nash_3.7.sif`).

| Arm | Imager | accuracy | small inversion | -j |
| --- | --- | --- | --- | --- |
| G4 | GeMClean | 1e-4 (f32) | – | 8 |
| G6 | GeMClean | 1e-6 (f64, its default there) | – | 8 |
| W4s | WSClean KERN | 1e-4 | on (as the gates) | 8 |
| W4n | WSClean KERN | 1e-4 | off | 8 |
| W6s | WSClean KERN | 1e-6 | on | 8 |
| W6n | WSClean KERN | 1e-6 | off | 8 |
| W4n1 | WSClean KERN | 1e-4 | off | 1 |
| N4n, N4s | WSClean native | 1e-4 | off, on | 8 |

Scores (gate definition, `e2_score3c_a.dirty_linf` unchanged; normalised by the
second arm's peak; field limit 1.0° for U, 0.4° for S as the gates):
G4/W4s (control: the gate's configuration), G4/W4n (a), G6/W6s, G6/W6n (a+b),
and the one-factor pairs W4n/W4n1 (threads), N4n/W4n (build), W4n/W6n and
G4/G6 (each tool's 1e-4 floor), W4s/W4n (WSClean's own small-inversion term).

## 4. Decision rule (written before any arm)

Per proxy, with L(x) the full-image dirty L∞ / peak over the 8 sub-bands and MFS:

1. **Control.** If L(G4/W4s) < 1e-5, the proxy does not reproduce the miss and no
   attribution is made from it.
2. **Attributed (configuration)** if L(G4/W4n) ≤ 1e-6 (small inversion alone), or
   L(G6/W6n) ≤ 1e-6 with L(G4/W4n) > 1e-6 (small inversion plus the 1e-4
   accuracy floor; both are settings, not a GeMClean defect).
3. **Mostly attributed** if the best matched arm lowers L by at least 100× from
   the control but stays above 1e-6; the remainder is named, not explained.
4. **Not attributed** otherwise.

The thread and build pairs say whether WSClean's own kernel choice moves with
`-j` or the instruction set (> 1e-6 between them).
