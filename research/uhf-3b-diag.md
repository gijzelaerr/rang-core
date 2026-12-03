# UHF gate run D: diagnosis of the 3b misses

Status 2026-12-01: **diagnosis, post hoc.** Everything here was done after D's
rows were read ([uhf-gate.md](uhf-gate.md), "D's rows, part 1", branch
`uhf-gate` 848c05ad). It changes no gate, tolerance or outcome. All D rows
stay as read. The table-level emulations in sections 3-4 are **predictions**
built from the two arms' tables, not re-solves.

Data: nash, `~/rang-data/outputs/uhf-gate-20261126/D/R` (read only). Rang's
tables are in `rang-run/calibrate/`, CASA 6.7.6.14's in `casa/tables/`, and
the score is `g3b.json`. Scratch and outputs are in
`~/Build/tmp/20261201-uhf-3b-diag` (480 KB; deleted after archiving). Scripts and their outputs are in
[results/uhf-3b-diag/](results/uhf-3b-diag/). Python is the uhf-gate
worktree's `.venv` on nash with that worktree's `python/` (HEAD b627bd59) on
the path, for `rang.cal_apply` and `rang.formats.caltable`.

D's roles: fcal = bpcal J1939-6342 (scans 1 and 10), gcal J1609+2641, xcal
J1331+3030, refant m022 (id 21) in both arms. 4,096 channels of 132.8 kHz
over 544-1088 MHz.

## Summary

| Row (D) | Reading | Cause (this note) | Fix that would plausibly meet the row |
| --- | --- | --- | --- |
| K | median 0.0129, p95 0.042 ns | **Estimator definition.** Rang fits least-squares delay plus offset on all baselines. CASA takes the FFT peak (8× padding, parabolic) on refant baselines only. The per-antenna difference repeats across both scans (r = 0.95), with a common X offset of +0.013 ns. B absorbs it: K plus B's linear phase agree to 0.0012-0.0020 ns | **An opt-in CASA-FFT K mode would plausibly meet K.** Size: small to medium, about 200-300 lines with tests and an oracle check (section 1). It would not move the composites, which B already absorbs. `e2a-3b-k.md` puts that estimator further from simulated truth |
| Xf | median 0.18°, p95 10.7° | **B-gap channels.** 925-962 MHz (GSM-900 downlink) gives a median difference of 57°, and 571-580 MHz gives 7.8°. Elsewhere the p95 is 0.57°. There 3C 286's data are unflagged, but 1934-638 has no B and the chain Xf is solved through is gap-filled; it differs between arms incoherently over baselines. RFI and the gap fill are not separated | Not a code fix. Without 925-962 MHz the p95 is 0.73° (predicted for a static GSM-900 mask, a flag change) |
| fcal K G B composite | median 6.15e-3, p95 0.0566 | **Median:** a combine mismatch. Rang solves B per scan (`uhf-dev.yaml`); CASA uses `combine='scan'` (`e2n_casa3b.py`); D's bandpass moves between the two 1934-638 scans. D is the first leg with two 1934-638 scans; E2-N had one. **p95 and max:** the 727 channels with no B solution, filled in frequency from anchors that differ between arms, including CASA's 180° rotation at 962 MHz | No code fix. Predicted with both corrected: about 2.3e-3 / 1.3e-2. About half the median left is a per-antenna delay, K's scan-to-scan part, which a common B cannot absorb |
| gcal K F B composite | median 2.89e-3, p95 0.0557 | as fcal: the median dips to 1.8e-3 midway between rang's two B solutions; the p95 is in the same gap channels | as fcal: predicted about 2.7e-3 / 1.1e-2 |
| 2b applycal | 1.16e9 cells over class C, max 29.5 eps | not the same cause: both sides apply rang's tables, and no CASA solution enters | not diagnosed here |
| 3c dirty L∞ | 1.31e-3 of the peak | not the same cause: no CASA table enters 3c | not diagnosed here |

## 1. K

Rang and CASA (`k2.py`, `kcorr.py`, `kres.py`; [k2.out](results/uhf-3b-diag/k2.out),
[kcorr.out](results/uhf-3b-diag/kcorr.out), [kres.out](results/uhf-3b-diag/kres.out)):

- **Same set-up in both arms.** Both tables hold 126 rows (63 antennas × 2
  scans), with no flags, the same reference frequency (815.93 MHz) and m022
  at 0. Rang's null `minsnr` and `minblperant` resolve to CASA's 3 and 4
  (`core_pipeline.py`), and K applies neither in either arm (c2b-delay.md).
  This rules out a refant, solint, combine, flag or minsnr difference.
- **Common offset.** Over all antennas, rang − CASA is +0.0138 / +0.0127 ns
  in X (scans 1 / 10) and +0.0037 / +0.0048 ns in Y. This is the refant's
  share: the two estimators place m022's own non-linear phase differently.
  With it removed per scan and hand, |Δτ| is median 0.0095, p95 0.039 ns
  (n 248). The common offset is part of the miss, but not all of it.
- **Systematic per antenna, not noise.** Δτ correlates between scan 1 and
  scan 10 with r = 0.951 (X) and 0.947 (Y). The scan-to-scan change is
  0.003 ns median. The largest is m015: −0.070 and −0.068 ns. Antenna
  distance from the array centre does not explain it (r = −0.16).
- **B absorbs it.** Fit a linear phase to each arm's B over clean channels
  (580-925 and 965-1080 MHz):
  - The residual delay rang's B absorbs is 0.0026-0.0046 ns median. CASA's
    (combined) B absorbs 0.016-0.018 ns median, p95 0.055.
  - K plus B's slope, the delay the data carry, agrees between arms to
    0.0012-0.0020 ns median and 0.004-0.008 ns p95.
  - The two arms therefore see the same data. They split them differently
    between K and B.
  - This metric is least-squares and favours rang's estimator by
    construction. It is not truth. The simulated-truth evidence that rang's
    K is nearer truth is E2-A's ([e2a-3b-k.md](e2a-3b-k.md)).
  - A residual-after-apply comparison on D was not available: CASA's
    applycal was still writing D's MS. **Not determined on D.**
- **Why ten times L band (E2-N follow-up: 1.24e-3 ns median).** This is
  consistent with, not shown to be, CASA's parabolic FFT peak on a band
  whose flagged blocks are large and asymmetric. 18 % of D's channels have
  no B solution: 544-576, 925-962 and 1061-1088 MHz.
- **Fix size (estimate, not built).**
  - `core/src/cal/delay.rs` already runs an FFT on the refant's baselines
    as Gauss-Newton's initial estimate: QuartiCal's `init_term`, padded to
    `ceil(2^15 / nchan) * nchan` points, peak without interpolation.
  - A CASA-style opt-in mode would add four things: 8× padding, a
    parabolic peak per hand, `weightSpectrum` weighting, and no Gauss-Newton
    step.
  - The referencing (`tau_p - tau_r`) is already CASA's.
  - Estimate: 200-300 lines of Rust and Python with tests, and an oracle
    check against CASA's K on the dev fixtures. That is about one day.
  - It would plausibly meet the K row. It would change every downstream
    result, so H would only change if re-run, and it would not move the
    composites.
- **Does K's miss propagate?** Only where B cannot absorb it.
  - On channels with a B solution, removing a per-antenna delay and phase
    from the rang/CASA gain ratio changes the composite little: 5.6e-3 to
    5.4e-3 (`comp.py`).
  - K's difference alone would give 0.010 median (`comp2.py`, "K-only").
  - **K does not carry the composites' median.** In the gap channels it is
    small beside the anchor effect (section 3).

## 2. Xf

`xb.py`, `xf2.py`, `xfchain.py` ([xb.out](results/uhf-3b-diag/xb.out),
[xf2.out](results/uhf-3b-diag/xf2.out), [xfchain.json](results/uhf-3b-diag/xfchain.json)).
Xf is one value per channel; both arms hold the same value on every antenna
and flag the same 499 channels.

| Band (MHz) | n | median \|ΔXf\| (°) | p95 (°) |
| --- | ---: | ---: | ---: |
| 571-580 (B gap's upper edge, a TV channel) | 65 | 7.78 | 14.7 |
| 580-900 | 2,409 | 0.14 | 0.56 |
| 900-925 | 188 | 0.19 | 0.40 |
| **925-962 (GSM-900 downlink)** | 193 | **57.0** | **176** |
| 962-1050 | 662 | 0.20 | 1.09 |
| 1050-1088 | 80 | 0.18 | 0.30 |

- **Tail by band.** All 224 channels over 2° lie in 571-579 or 928-964 MHz.
  - Without 925-962 MHz the p95 is 0.73°, which meets the 2° limit.
  - Without 925-962 MHz and below 580 MHz it is 0.57° (n 3,339).
- **The chain cannot be ruled out.** On 3C 286's scan, compare the two
  chains Xf was solved through (K G B Gpol Kcross) on their cross-hand
  phase, baseline by baseline.
  - **925-962 MHz:** the median over baselines is only 0.73°, but the
    baselines disagree. The coherent mean of the per-baseline phase ratio
    has amplitude 0.39, against 0.99999 on 580-925 MHz.
  - These are B's gap-filled channels (section 3). 1934-638 has no B
    solution there, while 3C 286's data are unflagged.
  - So the Xf tail is **not separated from the gap fill**. It sits in the
    same channels as the composites' p95, and RFI on 3C 286's data there
    is a second possible contributor.
  - **571-580 MHz:** the chains agree coherently (0.9998, 2.0°), and ΔXf is
    7.8°.
- **Neither arm is smooth there.** Roughness is the deviation from the
  arm's own ±15-channel running median. In 925-962 MHz: rang 4.7° median
  and 146° p95, CASA 2.9° and 50°. Over every channel above 2°, rang is
  rougher in 128 and CASA in 95. Which arm is closer to truth there was not
  determined; no visibility was read.
- **K's miss does not reach Xf.** Xf agrees to 0.14-0.20° median on the
  clean bands.

## 3. Composites: the p95 and the max

`comp3.py` reproduces the scorer's composite (`e2avg_common.composite`
semantics) one time at a time ([comp3-fcal-summary.json](results/uhf-3b-diag/comp3-fcal-summary.json)):

- **fcal** reproduces exactly: 19 times, 303,980,544 cells, 6.17e-3 / 0.0569.
- **gcal**, at every 8th time where the scorer used every time: 2.92e-3 / 0.0562.

`chan.py` gives the mean rel per channel ([chan.out](results/uhf-3b-diag/chan.out)):

- **727 of 4,096 channels have no B solution for any antenna** in one arm
  or the other: 544-576, 925-962 and 1061-1088 MHz.
  - The scorer's composite counts them: it corrupts unflagged unit
    visibilities.
  - The B there is filled from neighbouring solutions by the frequency
    interpolation, as CASA's `linear` does.
  - Mean rel in those channels is 0.24 (925-962 MHz: 0.57, 544-571 MHz:
    0.048). Elsewhere it is 7.7e-3.
  - Every channel in the top 400 lies in a gap.
- **The fill anchors differ** between arms (`anchors.py`, `flip.py`;
  [anchors.out](results/uhf-3b-diag/anchors.out), [flip.out](results/uhf-3b-diag/flip.out)):
  - CASA solves B over both scans, so its gaps are the narrowest:
    2872-3146 against rang's 2867-3147 (scan 1) and 2870-3191 (scan 10).
    Its edge channels are solutions that rang flags in one scan.
  - Rang flags 4,134 B cells that CASA solves, with CASA SNR median 241.
    CASA flags none that rang solves. They lie at the gap edges and
    1040-1042 MHz, consistent with a single scan's data running out where
    CASA has both (inferred, not traced cell by cell).
  - **In channels 3147-3150 (962.0-962.4 MHz), where m022 has no solution,
    CASA's B of every unflagged antenna is rotated by 178.8° against rang's
    (22-26 of 22-26 antennas).** Rang's values continue those of channel
    3151 and above; CASA's do not.
    - It is a common phase per channel, so it cancels in J_p J_q* on data
      in those channels.
    - Its flagged cells there hold −1 where rang's hold +1.
    - It is consistent with CASA's flex re-referencing in channels without
      the refant (not traced in CASA's source).
    - As an anchor of the 925-962 MHz fill it does not cancel: each
      antenna fills from its own edge channels.
    - The scorer's max of 2.1 comes from here, and so does B's max rel of
      2.0 (antennas 16, 36, 40).
- **Common flags (`comp5.py`, U; [comp5.json](results/uhf-3b-diag/comp5.json)).**
  Flag B in both arms wherever rang scan 1, rang scan 10 or CASA flags it,
  so the fill uses the same anchors. On every 4th of the scorer's times:
  - fcal p95 goes from 0.055 to 0.025, and the max from 2.1 to 0.19.
  - gcal p95 goes from 0.055 to 0.017.
  - The medians barely move: 5.9e-3 and 2.9e-3.

## 4. Composites: the median

**The protocol mismatch.**
- `uhf-dev.yaml` (frozen, from E2-N's `e2n.yaml`) solves B with no
  `combine`, so once per 1934-638 scan (rang's B holds 126 rows).
- `e2n_casa3b.py` solves CASA's with `combine='scan'` (63 rows, one time
  between the scans).
- The scorer matches rows by time rank, so `term_diff` compares rang's
  scan-1 B with CASA's combined one. The composite interpolates rang's two
  B solutions linearly in time and uses CASA's one throughout.

**D's bandpass moves between the scans** (`comp2.py`, [comp2.json](results/uhf-3b-diag/comp2.json)):
- Take rang's own per-scan K·G·B against the same with B replaced by its
  two-scan mean. As a composite, which is gauge-free, this gives 4.4e-3
  median and 1.5e-2 p95 in both scans.
- B alone, scan 1 against scan 10, differs by 5.7e-3. That figure includes
  the delay drift both arms track, so the composite figure is the one to
  use.
- **E2-N had one 1934-638 scan** (`e2n-native.md`, scan table; the
  scorer's K n 124 counts 62 antennas × 2 hands). Its rang and CASA B
  therefore covered the same data, and E2-N's follow-up met class B
  (1.65e-5). D is the first leg with two 1934-638 scans. **H has two
  (uhf-gate.md section 2), so it carries the same mismatch.**

**Corroboration without emulation.** The gcal composite's per-time median
([comp3-gcal.out](results/uhf-3b-diag/comp3-gcal.out)) is lowest midway
between rang's two B times, where linear interpolation approximates the mean:

| Position between rang's B times | 0.35 | 0.49 | 0.80 | 0.94 |
| --- | --- | --- | --- | --- |
| Median | 2.6e-3 | 1.8e-3 | 3.3e-3 | 4.2e-3 |

**Emulation (predicted, table level).** Rang's two scan rows of B are
replaced by their mean, a stand-in for a `combine='scan'` solve
([comp4.json](results/uhf-3b-diag/comp4.json), [comp5.json](results/uhf-3b-diag/comp5.json);
every 4th scorer time, sampled 1 in 7 cells):

| Variant | fcal median / p95 | gcal median / p95 |
| --- | --- | --- |
| as run (all cells) | 6.23e-3 / 0.0548 | 3.01e-3 / 0.0547 |
| as run, channels with a B solution in both arms | 5.14e-3 / 0.0194 | 2.45e-3 / 0.0114 |
| rang B = mean of its scans (all cells) | 2.49e-3 / 0.0506 | 2.91e-3 / 0.0508 |
| U: common B flags | 5.90e-3 / 0.0254 | 2.88e-3 / 0.0166 |
| UM: common flags + B mean | 2.39e-3 / 0.0158 | 2.84e-3 / 0.0140 |
| UMR: UM + channels without m022 flagged | 2.25e-3 / 0.0126 | 2.70e-3 / 0.0108 |
| class B | 7e-4 / 3e-3 | 7e-4 / 3e-3 |

- **fcal:** the combine mismatch carries about 60 % of the median. The
  anchors carry about 55 % of the p95 and all of the max.
- **gcal:** the mean barely moves the median. At gcal times rang already
  interpolates between its two B solutions.
- **What is left: about 2.3e-3 / 1.3e-2 (fcal) and 2.7e-3 / 1.1e-2 (gcal).**
  This is about 3-4× class B. Split at the fcal solution times (`kleft.py`,
  [kleft.out](results/uhf-3b-diag/kleft.out); channels with a B solution;
  the B-mean variant's 2.0e-3 / 1.7e-3 median, scan 1 / scan 10):
  - **A per-antenna delay and phase carries about half the median.**
    Removing them from the rang/CASA gain ratio leaves 1.1e-3 / 9.8e-4.
  - This is K's scan-to-scan difference (0.0025-0.0033 ns, `kcorr.out`).
    A B common to both scans can absorb only its mean, which is E2-A's
    decision 3 case (a composite whose first term is K).
  - **What is left after that** is mostly non-linear phase: the amplitude
    part is 5.8e-4 / 3.7e-4 median. The p95 (9.5e-3 / 9.3e-3) barely moves.
  - Not separated: the mean as a stand-in for a joint solve, and, if rang's
    B went to `combine: scan`, B's time averaging of data and corrupted
    model apart (`bandpass_model_divided` false).
  - As run, K and G are constant over each B interval, E2-A's pass-0 case
    (2.4e-4), so that averaging is small here.
- **Combine alone is not shown to meet the row.** A dev-fixture run with
  `combine: scan` on B would test the emulation. It was not run.

## 5. 2b applycal and 3c

- **2b** (1,160,050,960 of 4,005,434,215 cells over class C, max 29.5 eps,
  flags 0 differ). CASA `applycal` and rang's apply both use rang's tables,
  so neither CASA's solutions nor the anchors above enter. Not the same
  cause; not diagnosed here.
  - E2-N's 2b met at L band, but with one 1934-638 scan. D is the first
    leg where K, G and B carry two time slots, so time interpolation enters
    the apply.
  - Which part exceeds class C was not located.
- **3c** (dirty L∞ 1.31e-3 of the peak). No CASA table enters: WSClean and
  GeMClean image rang's CORRECTED_1GC. The maximum is in the lowest sub-band
  (0000, 1.31e-3; the others 2.9-6.0e-4).
  - The scorer's `border5` is the maximum with the outer 5 pixels excluded
    (`e2_score3c_a.py`): 1.2e-5. The full maximum is therefore in the
    image's outermost 5 pixels.
  - Elsewhere: inner two-thirds 5.7e-6, 1.0° field 3.9e-6, median 5.7e-7.
  - An image-edge effect between the two imagers; not the 3b cause.
  - `g3c.json`'s caveat "GeMClean 512 averaged (9.10)" is E2-A's hard-coded
    string (`e2_score3c_a.py`). `uhf-dev-3c.yaml` has `average_channels: 1`.

## 6. Runs

| Step | Host | Wall | Peak RSS |
| --- | --- | ---: | ---: |
| table-only scripts (k2, k3, kres, xb, xf2, chan, anchors, flip, kcorr, comp, comp2) | nash, nice 19 / ionice c3, unlocked (tables and subtables only) | < 30 s each | < 2 GB |
| `comp3.py fcal` (19 times) | nash, heavy lock 2 slots / 8 GB | 1:48 | 2.4 GB |
| `comp3.py gcal 8` (8 times) | same | 0:48 | 2.4 GB |
| `comp4.py` (5 + 2 times, 2 variants) | same | 1:00 | 4.4 GB |
| `comp5.py` (5 + 2 times, 3 variants) | same | 1:22 | 4.0 GB |
| `xfchain.py` (1 time) | same | 0:06 | 1.4 GB |

The MS was read with `rang.core_ms`, which takes no table lock: TIME,
ANTENNA1/2, FIELD_ID and SCAN_NUMBER, plus subtables. No visibility, flag or
weight column was read.

## For the coordinator

- **K:** the estimators differ by definition: least-squares on all
  baselines against CASA's FFT peak on refant baselines. B absorbs the
  difference (K plus B's slope agrees to 1-2 ps).
  - **Code fix:** an opt-in CASA-FFT K mode. `delay.rs` already has the
    refant FFT; the mode adds 8× padding, a parabolic peak and weights, and
    drops Gauss-Newton. About 200-300 lines with tests, about a day.
  - It would plausibly meet the K row only. It does not move the
    composites, and E2-A's simulations put that estimator further from
    truth.
- **Xf:** the tail is in 925-962 MHz (GSM-900) and 571-580 MHz, where
  3C 286's data are unflagged but 1934-638 has no B. The pre-applied chain
  there is gap-filled and differs between arms incoherently. RFI and the
  gap fill are not separated. Without 925-962 MHz the p95 is 0.73°. A
  static mask is a flag change, not a code fix, and changes every
  downstream row.
- **Composites:** there are two protocol-level causes and neither is a
  rang defect.
  - **B combine** (rang per scan, CASA `combine='scan'`) carries the fcal
    median. D's bandpass moves between scans. D is the first leg with two
    1934-638 scans (E2-N had one). **H has two too.**
  - **Gap-filled channels** carry the p95 and the max: 18 % of channels
    have no B, anchors differ between arms, and CASA's B is rotated 180° at
    962 MHz where m022 is missing.
  - Both corrected, the prediction is about 2.3e-3 / 1.3e-2, still about
    3-4× class B.
  - About half of that median is a per-antenna delay: K's scan-to-scan
    difference, which a common B cannot absorb (E2-A's decision 3).
  - **No code fix plausibly meets class B on D.**
  - Aligning `combine` (in `uhf-dev.yaml` or the CASA arm) and scoring only
    channels with a B solution would be protocol changes, not a code fix.
    H runs on a frozen wheel and would only change if re-run.
- **2b, 3c:** independent of 3b's cause; not diagnosed.
- **nash scratch** `~/Build/tmp/20261201-uhf-3b-diag` was deleted after archiving; everything is in
  `research/results/uhf-3b-diag/` (the two .npy intermediates are rebuilt by `k2.py` and `xb.py`).

