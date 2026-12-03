# Why dev-smoke's target images show no field source

Branch `dev-smoke-source` from `origin/main` `69f9c8de`, 2026-12-03, glacier. **Status: plan; nothing
below was measured when sections 1 to 4 were committed.** Later changes are dated and labelled post
hoc. No product code and no fixture changes here.

## 1. The question

[selfcal-sensitivity.md](selfcal-sensitivity.md) 6.4 (current on branch `p10-default`): at the 12 brightest
peaks of the target field in dev-img-3k (43 to 212 mJy), dev-smoke's image stage and selfcal final
images show at most 3.7 sigma, one position apart (8.9, in an image with extremes of +-16). Why was not
tested. Both fixtures are cuts of UHF gate run D and begin at the same integration of scan 4.

Known before this plan, from records and configuration files only:

- The cut is not narrow: 600 s, 256 channels over the whole 544 MHz band, averaged by 16.
- `tools/dev_bench.py` drops F from the target's apply (`apply_drop`, after
  [run-speed.md](run-speed.md) 8.2 and [gsec-scan3.md](gsec-scan3.md)). The target then gets K, B,
  Kcross, Xf and Df. B is solved after G on the primary, and G is not applied to the target: in D's
  chain F (solved on J1609+2641 after K and B) is the only table with the per-antenna gains.

## 2. Candidates

- **(a) sensitivity:** the cut's noise exceeds the sources' apparent flux.
- **(b) RFI:** what the flag stage leaves in the band hides the field.
- **(c) calibration of the cut:** (c1) no antenna gain is applied to the target, by the fixture's
  configuration; (c2) the cut's own solutions are poor (too little data, RFI in Gsec).
- **(d) flags or weights** remove or distort the target's data.
- **(e) a pipeline bug:** phase centre, imaged column, UVW, rows.

## 3. Data, arms and tests

All arms start from fresh copies of dev-smoke (glacier copy, SHA-256 checked against its manifest)
and one extension, built from this branch's base. Every image uses dev-smoke's image stage settings
(1,536² at 6″, 2 channels out, Briggs 0.5, uniform data weights). The dirty MFS image decides; the
restored one is reported.

- **R, the reference:** the first 300 s of dev-img-3k (D's CORRECTED_1GC, D's flags), copied read only from
  nash as in selfcal-sensitivity 6.5, columns checked against `dsize-cut.json`. Imaged at dev-smoke's
  settings, and at 3,072² as in 6.5 for the 12 positions (they must give the 212 to 43 mJy recorded).
- **A0:** dev-smoke's configuration as it is (flag, calibrate, apply, image).
- **A1:** A0 with the cut's own primary **G** added to the target's apply. One variable against A0.
- **A2:** gsec-scan3's `staticall` flag strategy, target still without F.
- **A3:** `staticall`, target with F.
- **A4:** A3's K, B, F, Kcross, Xf and Df on the target with **A0's** flags (RFI left in).

Tests:

1. **Noise (a).** Thermal sigma of the dirty image from the rms of differences between adjacent
   integrations of the unflagged target visibilities of A0 (per baseline, channel, hand), propagated
   through the imaging weight count (natural weighting; Briggs reported as a factor of at most 2).
   The expected SNR is the sources' apparent flux in R (beam included), in A0's units (test 2's scale),
   over it.
2. **Visibilities.** A0 against R, same rows and channel groups (R averaged by 4): per baseline and
   polarisation the complex ratio `sum V0 conj(VR) / sum |VR|^2`, and the antenna gains that fit it.
   Reported: gain phases and amplitudes, the spread, and the predicted loss
   `|sum_pq r_pq| / sum_pq |r_pq|` of a point source.
3. **Tables.** Antenna phases of A0's G, B and Gsec / F; those of A3.
4. **Bug checks (e).** UVW, TIME, ANTENNA1/2 and the target's PHASE_DIR of the two fixtures on the same
   rows (bitwise); the column the image command reads; where the sources land in the arms that show them.
5. **RFI and flags (b, d).** A0's flagged fraction on the target, per channel group; A0's image from R's
   flags ORed in where a test is needed.

## 4. Measures, predictions and rule (frozen)

Per arm: the number **n** of the 12 positions with a dirty MFS pixel of at least 5 sigma_MAD within 3 pixels;
**r**, the Pearson correlation of the dirty MFS image with R's over the pixels inside 60 % of the half
width. **Present:** n >= 8 and r > 0.5. **Absent:** n <= 2 and r < 0.1. Otherwise **partial**.

| cause | expected SNR of the brightest source (test 1) | A0 | A1 (+G) | A2 (staticall) | A3 (staticall + F) | A4 |
| --- | --- | --- | --- | --- | --- | --- |
| (a) sensitivity | under 5 | absent | absent | absent | absent | absent |
| (b) RFI | over 5 | absent | absent | present | present | absent |
| (c1) no gain applied | over 5 | absent | **present** | absent | **present** | **present** |
| (c2) poor solutions | over 5 | absent | absent | absent | present or absent | as A3 |
| (d) flags, weights | over 5 | absent | absent | present | present | absent |
| (e) bug | over 5 | absent | absent | absent | absent | absent |

- (a) is settled by test 1 alone: refuted if the expected SNR of the brightest source is over 50,
  supported if under 5.
- (c1) holds if A0 is absent and A1 is not absent with A2 absent, and test 2's predicted loss is at
  most 0.2. If A1 is absent, (c1) is refuted however plausible it looks.
- (e) is considered if A3 is absent while R is present, or if test 4 finds a difference.
- A0 must give sigma_MAD 11.3 mJy and extremes of +7.7 / -7.4 in the dirty image (6.4); else that is reported first.
- A0's units are not Jy (no gain applied): positions are judged in sigma, fluxes only for arms with F.
- **Not planned:** D's own gain tables on dev-smoke's data (another refant and channel grid; R is D's
  calibration applied to the same rows), the second 300 s of scan 4 against D, selfcal, other fixtures.

## 5. Amendment, 2026-12-03 (post hoc, written after A0 to A4 were imaged and before A5 and A6 ran)

Seen so far (dirty MFS, max / min in sigma_MAD; scores pending): A0 +7.7 / -7.4 at 11.3 mJy, A1 +8.1 / -6.5
at 25 mJy, A2 +21.8 / -7.6 at 0.22 mJy, A3 **+382 / -18 at 0.55 mJy**, A4 +8.0 / -6.3 at 27 mJy. No
row of section 4's table has A1 absent, A2 absent, A3 present and A4 absent: each row assumed one
cause. The pattern needs two, (b) and (c1), each enough by itself. Two arms are added to test where the RFI is.

- **A5:** A4 with channels 182 to 195 (931 to 959 MHz, the GSM-900 downlink of gsec-scan3) flagged on the
  target as well; nothing else of `staticall`'s flags.
- **A6:** A1 (the cut's own K, G, B) with the same channels flagged on the target: no table and no flag from
  `staticall`.
- **Prediction:** if the GSM band on the target is the RFI, both are present with sigma_MAD within a
  factor of 3 of A3's (0.55 mJy; A6 with the G of 1934-638's scan, so a lower peak is expected). If they stay
  absent, the RFI is elsewhere in the band or G does not transfer (A6 only).
- Added to test 2: the rms of the unflagged target visibilities per channel, for baselines over and under 700 m.

**Correction to the above (post hoc, after `score.py`):** the amendment called A1 and A4 absent from the images' extremes.
By section 4's measures both are *partial* (4 of 12 positions above 5 sigma, r 0.08 and 0.06).

**Second amendment (post hoc, written before its run): is the RFI left by a fault in rang's flagger?** On A0's target flags the
unflagged cells of channels 184 to 187 are on baselines over 700 m, with a median |V| of 12 to 27 raw units over 1.5 km against 0.08
beside them, and 7 to 8 % of them are flagged there. `sum_threshold` is a port of Tricolour 0.2.1, checked flag for flag on L-band controls
([core-d-tricolour.md](core-d-tricolour.md)), not on this data. Test: Tricolour 0.2.1 itself (WSL, public PyPI) and
`rang.core_flag.flag_rows` on the same visibilities and input flags (the target scan, XX and YY, 60 baselines over 1.5 km) with
the strategy's three final `sum_threshold` steps run singly, from the fixture's input flags. Rule: identical flags mean that the miss is the
strategy on averaged channels (upstream behaviour); any differing cell is a rang fault and gets reported with the smallest case.
