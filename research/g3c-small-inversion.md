# Gate 3c dirty L∞ misses: WSClean's small inversion and gridder accuracy

Post hoc diagnostic, 2026-12-09, branch `g3c-smallinv`. No claim, no rescoring:
every gate-3c reading below was seen before this note was written. Owner priority
for v0.7.0: the UHF (#11) and S-band (#18) gate-3c misses must be fixed or
attributed (`research/roadmap.md`).

Status: **measured 2026-12-09 (nash). Protocol (sections 1-4) committed at `b95d2ad0` before any arm was imaged. Every gate-3c dirty L∞ miss is attributed (configuration): WSClean's small inversion makes the miss, and the 1e-4 accuracy floor leaves 1e-6 to 2e-5. With both matched (no small inversion, accuracy 1e-6), GeMClean and WSClean agree to 1.4e-7 (U) and 4.7e-7 (S). D and S0 are read from proxies; H and S1 are inferred.** Section 7 (post hoc, 2026-12-09, #437): the UHF and S-band gate scripts add `-no-min-grid-resolution` to WSClean's dirty call and read the dirty row at the 1e-4 floor (5e-5); gate3c-rerun runs both imagers at 1e-6; checked on A1 small (3.1e-1 before, 5.8e-6 after, 1.0e-7 at 1e-6).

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

## 5. Readings (2026-12-09, nash, post hoc)

Dirty L∞ / peak, `e2_score3c_a.dirty_linf` (full image; inner 2/3; field limit
1.0° for U and 0.4° for S). Each value is the maximum over the 8 sub-bands and MFS.
Score JSONs are in `nash:~/rang-data/outputs/20261209-g3c-smallinv/scores/`.

| Pair | What it tests | U full | U inner 2/3 | S full | S inner 2/3 |
| --- | --- | ---: | ---: | ---: | ---: |
| G4/W4s | control: the gates' configuration | **1.72e-3** | 7.2e-6 | **1.01e-1** | 3.4e-4 |
| G4/W4n | (a): WSClean without small inversion | 1.09e-6 | 1.05e-6 | 2.01e-5 | 2.01e-5 |
| G6/W6s | 1e-6, small inversion still on | 1.72e-3 | 7.3e-6 | 1.01e-1 | 3.3e-4 |
| G6/W6n | (a)+(b): both matched | **1.42e-7** | 1.42e-7 | **4.70e-7** | 2.89e-7 |
| G4/N4n | native WSClean without small inversion | 1.07e-6 | 1.05e-6 | 2.01e-5 | 2.01e-5 |
| G4/N4s | native WSClean with small inversion | 1.72e-3 | 7.2e-6 | 1.01e-1 | 3.4e-4 |
| W4n/W4s | WSClean against itself: small inversion | 1.72e-3 | 7.2e-6 | 1.01e-1 | 3.4e-4 |
| W4n/W4n1 | WSClean against itself: `-j 8` vs `-j 1` | 4.20e-6 | 2.68e-6 | 2.12e-5 | 2.12e-5 |
| N4n/W4n | WSClean against itself: native vs KERN | 7.6e-7 | 2.4e-7 | 1.91e-5 | 1.91e-5 |
| W6n/W4n | WSClean's own 1e-4 floor | 1.34e-6 | 1.34e-6 | 3.41e-5 | 3.28e-5 |
| G6/G4 | GeMClean's own 1e-4 floor | 1.33e-6 | 1.33e-6 | 3.33e-5 | 3.33e-5 |

Per sub-band (full image):

| Pair | 0000 | 0001 | 0002 | 0003 | 0004 | 0005 | 0006 | 0007 | MFS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| U G4/W4s | 1.72e-3 | 5.9e-4 | 9.8e-4 | 5.6e-4 | 4.2e-4 | 5.3e-4 | 5.0e-4 | 5.0e-4 | 2.3e-4 |
| U G4/W4n | 9.0e-7 | 1.09e-6 | 8.4e-7 | 9.8e-7 | 9.4e-7 | 6.4e-7 | 1.05e-6 | 6.3e-7 | 6.4e-7 |
| U G6/W6n | 4.8e-8 | 1.0e-7 | 6.0e-8 | 3.5e-8 | 2.0e-8 | 4.6e-8 | 5.2e-8 | 5.8e-8 | 1.4e-7 |
| S G4/W4s | 6.4e-3 | 2.2e-3 | 3.2e-3 | 1.0e-1 | 5.0e-3 | 2.0e-3 | 7.7e-2 | 8.5e-3 | 3.3e-2 |
| S G4/W4n | 9.8e-7 | 1.09e-6 | 9.7e-7 | 5.6e-6 | 1.9e-5 | 2.0e-5 | 3.7e-6 | 1.9e-5 | 8.0e-6 |
| S G6/W6n | 2.9e-7 | 7.5e-8 | 8.1e-8 | 4.7e-7 | 9.5e-8 | 1.1e-7 | 9.0e-8 | 1.9e-7 | 1.6e-7 |

Checks:
- "Minimal inversion size" appears once in each small-inversion-on log (W4s,
  W6s, N4s: U and S each print 3,4xx² for sub-band 0, as the gates did) and in no
  `-no-min-grid-resolution` log.
- **The U control reproduces UHF D's miss.** 1.72e-3 against D's 1.31e-3; the
  worst sub-band is 0000, the one with the smallest inversion grid; the inner 2/3
  is 7.2e-6 against D's 5.7e-6; the other sub-bands are 4-10e-4.
- The S control is larger than S0's 6.41e-4 (1.0e-1, on the edge row y = 6143
  in sub-band 3). The S proxy is uncalibrated, so RFI and off-axis power reach the
  image edge, where the upsampled small-inversion image is least accurate. It
  reproduces the mechanism, not S0's number.
- Each 1e-6 GeMClean run was f64 (its default below 1e-5). WSClean's 1e-6 runs
  used the same argv with only `-wgridder-accuracy` changed.
- Proxy differences: scan 4 only, 4-channel average (both imagers grid the same
  averaged channels), S uncalibrated, U's FLAG as the fixture holds it. U's MS
  needed an empty `FLAG_CATEGORY` column with its `CATEGORY` keyword before
  WSClean would open it (`g3s_flagcat.py`). The first two WSClean launches failed
  on this; the GeMClean arms G4 and G6 ran before the column was added and do not
  read it.

## 6. Verdict (rule of section 4)

- **Control:** both proxies reproduce the miss (U 1.72e-3, S 1.0e-1; both > 1e-5).
- **Small inversion alone (G4/W4n):** U 1.09e-6, S 2.0e-5. Neither is ≤ 1e-6, but
  turning small inversion off lowers L by 1,600× (U) and 5,000× (S).
- **Both matched (G6/W6n):** U 1.4e-7, S 4.7e-7, both ≤ 1e-6. **Rule 2: attributed
  (configuration).**

| Gate | Miss | Verdict |
| --- | ---: | --- |
| UHF D (#11) | 1.31e-3 | **attributed (configuration)**, from the U proxy: WSClean's small inversion (≥ 99.9 % of the miss), then the 1e-4 accuracy floor (1e-6) |
| UHF H (#11) | 3.55e-4 | **attributed, inferred**: same band, geometry, argv and inversion grids (3,456² to 5,880² in its archived log); worst sub-band 0000 as D |
| S0 (#18) | 6.41e-4 | **attributed (configuration)**, from the S proxy (uncalibrated S0 scan 4) |
| S1 (#18) | 5.35e-4 | **attributed, inferred**: same band and geometry as S0 |

**The remaining inner term at 1e-4 (S 2.0e-5, U 1.1e-6) is the accuracy setting,
not a GeMClean defect.** At 1e-4 each imager is as far from WSClean as WSClean
is from itself:
- WSClean at `-j 1` against `-j 8`: 2.1e-5 (S), 4.2e-6 (U).
- Native build against KERN: 1.9e-5 (S).
- Each tool at 1e-4 against its own 1e-6 image: 3.3e-5 (S), 1.3e-6 (U).

All of these are at or above the GeMClean-WSClean value. That WSClean changes
with `-j` at the accuracy level, far above f32 summation noise (about 1e-7), fits
hypothesis (b): its kernel or plane choice depends on the thread count. This is
read black-box only; ducc0 was not read. Rang's `choose_kernel` fixes one thread
and `COST_VLEN` 8, so no setting of `-j` can make the two choices equal in
general. The S proxy's floor is larger than U's because uncalibrated S-band data
puts more power far off axis and is gridded at 1″. Gate tolerance 1e-6 is below
what two independent 1e-4 gridders, or one at two thread counts, can promise.

**For the coordinator (no rescoring here):** a gate-3c dirty row that should be
met by matched imagers needs `-no-min-grid-resolution` in the WSClean call and
either accuracy 1e-6 in both imagers or a tolerance at the 1e-4 floor (a few
1e-5). gate3c-rerun had the first. GeMClean has no small-inversion mode; it always
grids onto the full image, which is the more accurate of the two (WSClean's help:
small inversion "makes aliasing slightly worse").

Timings: `research/tool-timings.md` (2026-12-09, host nash).

## 7. Protocol change for the gates (post hoc, 2026-12-09, #437; glacier)

Dated and labelled **post hoc**: every gate-3c reading it touches was seen
first (sections 5-6). No gate is rescored here; the change applies to the next
run of each script. Branch `gate-no-small-inv`.

### 7.1 Which scripts run WSClean for a dirty row compared with GeMClean

| Script | What it compares | Change |
| --- | --- | --- |
| `results/uhf-gate/scripts/ug.py` `ws3c dirty` (the S-band gate's `sg.py` imports it unchanged) | WSClean 3.7 dirty against the `*-3c.yaml` image stage's GeMClean dirty, both at 1e-4 | **changed:** `-no-min-grid-resolution` on the dirty call; `score3c` reads dirty L∞ at the 1e-4 floor, **5e-5**, when the c3 GeMClean argv runs coarser than 1e-6 (the frozen 1e-6 when it runs at 1e-6); `met_at_1e-6` reported beside |
| `results/gate3c-rerun/g3r.py` + `chain.sh` | arm n-dirty (and d-dirty): GeMClean and WSClean both run here; arm c3: WSClean against the frozen image stage | **changed:** both imagers at `-wgridder-accuracy 1e-6` in n-dirty, d-dirty and WSClean's arm n dirty, tolerance stays 1e-6; arm c3 keeps 1e-4 and is read at 5e-5 by the new `g3r.py score`, which `chain.sh` now calls for the three dirty scores. `-no-min-grid-resolution` was already on every call |
| `ug.py` `ws3c clean`, `target-wsclean` | cleaned images (compact rows) | unchanged: #437 is the dirty row; a matched clean row is a separate question |
| `ug.py` `leakage`, `sband-gate/scripts/sg_heldout.py` `image` | WSClean on rang's and CASA's data (WSClean on both sides) | not a GeMClean comparison; unchanged |
| `results/e2-acceptance-scripts/e2_post.py` (`wsclean3c-a-*`, `wsclean_argv`) | E2's gate 3c, v0.2.0 | frozen and measured; unchanged (its `nosi` path spells `-no-small-inversion`, which WSClean 3.7 accepts but does not list) |
| `tools/oracles/*`, `examples/*` (G6, W6, dd*, ts-*, stop28, sdm03, clean_certified_wsclean.sh, gemclean_bench_run.sh), `g7-defaults`, `rml-gap`, `automask-cycle` | GeMClean against WSClean | already pass `-no-min-grid-resolution` (most with 1e-6) |
| `mfimage-diag`, `v5-obit`, `dl4b-step0`, `w1` | measured archives or WSClean against WSClean | closed studies; unchanged |
| `history/` | frozen recipes | no gate-3c WSClean call there; unchanged |

### 7.2 1e-6 or the floor, and why

- **g3r.py: both at 1e-6.** It runs its own GeMClean dirty arm, so the cost is
  one f64 dirty image per side (G6 against G4 on the proxies, `tool-timings.md`)
  and the 1e-6 tolerance keeps its meaning: matched arms read 1.4e-7 and 4.7e-7
  (section 5).
- **ug.py / sg.py: the floor.** Their GeMClean dirty image is the image stage's
  own (a full CLEAN at the config default 1e-4 from the frozen `*-3c.yaml`); a
  1e-6 GeMClean would mean either an f64 CLEAN of 6,144² × 8 sub-bands or a new
  dirty-only step outside the frozen chain. At 1e-4, two gridders, and WSClean
  against itself, differ by up to 3.4e-5 (S proxy: W6n/W4n 3.41e-5, G6/G4
  3.33e-5, `-j 1`/`-j 8` 2.12e-5; U 1e-6 to 4e-6). **5e-5** is 1.5 × the
  largest of these, chosen after reading them. A row that should be read at
  1e-6 needs `image.wgridder_accuracy: 1e-6` in the 3c config, which the
  scorer then follows.

### 7.3 Local check on A1 small (glacier, 2026-12-09)

A1 small from seeds (`python -m rang.simtruth_ms generate small`, as
`tools/output_hash_gate.py`), target `SIM-TARGET` (field 3, 6,720 rows × 64
channels, `DATA`, uncalibrated, with its RFI); matched state as gate 3c (unit
WEIGHT, WEIGHT_SPECTRUM renamed away; `unit.py` in `rang-formats-oracle`).
Both imagers: 2,048² × 1″ (Nyquist about 2.7″, so WSClean's small inversion is
on: "Minimal inversion size: 652 x 652, using optimal: 672 x 672" in the W4s
and W6s logs, absent from W4n and W6n), Briggs 0.5, 4 output channels joined,
`-niter 0`, `-j 4`. WSClean 3.7 `rang-wsclean-native:3.7` in WSL docker, MS on
WSL ext4; GeMClean from this branch's venv on Windows. Scored with
`e2_score3c_a.dirty_linf` unchanged. Scripts and `scores.json`:
[results/g3c-small-inversion/a1-glacier/](results/g3c-small-inversion/a1-glacier/).

| Pair | Full image | Inner 2/3 | Worst sub-band |
| --- | ---: | ---: | --- |
| G4/W4s (before: the gates' configuration) | **3.12e-1** | 1.57e-3 | 0000 |
| G4/W4n (after, ug.py: no small inversion, 1e-4) | **5.82e-6** | 1.18e-6 | 0000 |
| G6/W6n (after, g3r.py: also both at 1e-6) | **1.02e-7** | 1.02e-7 | MFS |
| G6/W6s (1e-6, small inversion on) | 3.12e-1 | 1.57e-3 | 0000 |
| G4/G6 (GeMClean's own 1e-4 floor) | 1.04e-5 | 1.04e-5 | 0000 |
| W4n/W6n (WSClean's own 1e-4 floor) | 1.04e-5 | 1.04e-5 | 0000 |

The flag lowers the full-image miss by 5 × 10⁴ (an uncalibrated field with
RFI puts power at the edge, as the S proxy); at 1e-4 the remainder (5.8e-6) is
below each tool's own floor and below 5e-5; with both at 1e-6 it is 1.0e-7,
within the frozen 1e-6. Timings: WSClean 1.3-2.0 s per arm, GeMClean 7.5 s
(1e-4) and 12.2 s (1e-6, f64), shared 4 slots (`tool-timings.md`).

### 7.4 Close-out for #437

> Done on branch `gate-no-small-inv` (research/g3c-small-inversion.md section
> 7, post hoc 2026-12-09). `ug.py` (and `sg.py` through it): WSClean's dirty
> call gets `-no-min-grid-resolution`; dirty L∞ is read at the 1e-4 floor, 5e-5,
> unless the 3c config runs GeMClean at 1e-6 (then 1e-6). `g3r.py`: both imagers
> at 1e-6 in the dirty arms, tolerance 1e-6; arm c3 at the floor through
> `g3r.py score`. On A1 small (2,048² × 1″, small inversion on): dirty L∞/peak
> 3.1e-1 before, 5.8e-6 after at 1e-4, 1.0e-7 with both at 1e-6. Frozen E2
> scripts unchanged; amendments in uhf-gate.md, sband-gate.md and
> gate3c-rerun.md. No gate is rescored; the next UHF/S-band run reads the row
> this way.
