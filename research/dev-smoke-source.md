# Why dev-smoke's target images show no field source

Branch `dev-smoke-source` from `origin/main` `69f9c8de`, 2026-12-03, glacier. **Status: measured (2026-12-03).**
Sections 1 to 4 were committed (4b1fbd77) before any run; section 5 holds the post hoc amendments. The
outcome is in section 7, `dev-smoke-sky`'s in section 10 and its `-nmiter 2` variant's in section 12. No product code and no fixture changes here.

**Answer.** Two faults of the fixture's configuration; no rang fault found. (1) The target is applied
without F, the only table with antenna gains in D's target chain; the antenna phases are random, so
the sources wash out. (2) dev-smoke's flag stage leaves GSM-900 at about 1,000 to 3,000 Jy in channels
184 to 187 (weaker in 188 and 192 to 195) on baselines over 700 m, which buries the field even with
gains. With channels 182 to 195 flagged on the target and either gain table (G or F) the field
appears at 380 sigma, at R's fluxes. Part 2's place in the band rests on post hoc arms (A5, A6) and a post hoc
per-channel rms; the frozen arms alone (A3 against A4) show that the flags decide.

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

## 6. Results (2026-12-03, glacier, shared 6-slot holds, 6 threads)

Extension built at 4b1fbd77 (the code of main 69f9c8de). Archive:
[results/dev-smoke-source/](results/dev-smoke-source/): `score.json` (positions included), `vis.json`,
`tables.json`, `extras.json`, `flagger.txt`, `stages.txt` and the scripts. `ref.sh` uses `cut3k.py` and `copy3k.sh`
(`research/results/selfcal-sensitivity/`) and `dsize-cut.json` (`research/results/p10-fourier-minor/`) of `origin/p10-default` fd8aa4ce, not
yet on main. The glacier fixture's manifest lists the same
column hashes as nash's. **Deviation:** the plan said the copy would be hashed; only the manifests were compared, and the evidence
that the data are the same is A0's digit-for-digit reproduction. The R cut equals `dsize-cut.json` column by column.

### 6.1 Arms

Dirty MFS image; n of the 12 positions at 5 sigma_MAD or more; peaks at the two brightest positions.

| arm | target flags | gain on the target | sigma_MAD (mJy) | n | r with R | two brightest (mJy) | verdict |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| R (D's data and flags, 300 s) | D's | D's | 0.674 | 12 | 1 | 206, 141 | present |
| **A0**, dev-smoke as it is | own | none | 11.285 | 0 | -0.002 | 9, 5 | **absent** |
| A1 | own | G | 25.0 | 4 | 0.079 | 203, 139 | partial |
| A2 | staticall | none | 0.216 | 0 | -0.029 | 0, 0.3 | absent |
| **A3** | staticall | F | 0.554 | 12 | 0.971 | 212, 146 | **present** |
| A4 | own | F (staticall's tables) | 26.7 | 4 | 0.064 | 215, 167 | partial |
| A5 (post hoc) | own + channels 182-195 | F (staticall's tables) | 0.538 | 12 | 0.970 | 209, 144 | present |
| **A6 (post hoc)** | own + channels 182-195 | G (own) | 0.542 | 12 | 0.963 | 207, 146 | **present** |

- A0 reproduces selfcal-sensitivity 6.4: 11.285 mJy, +7.67 / -7.40, the same 12 values, and a
  model of 8.595 Jy net against 1,106 Jy absolute.
- R at 3,072² gives the recorded 211.7 to 42.9 mJy.
- A3, A5 and A6 clean like R: 4.58, 4.52 and 4.57 Jy net of 10.8, 10.6 and 11.0 Jy absolute; R 4.51 of 10.6.
- Post hoc prediction (section 5): met by A5 and A6 (sigma_MAD 0.97 and 0.98 of A3's, bound a factor of 3).
- A0's and A2's images are not in Jy (no gain applied; scale about 0.31, 6.3).

### 6.2 Test 1: sensitivity (a) is refuted

Thermal noise of a natural-weight Stokes I image of the first 300 s, from differences of adjacent
integrations (XX and YY, 3.1e7 cells, 96 mJy per visibility component): **17 uJy** in A1. The sources'
apparent flux, beam included, is 206 to 42 mJy: expected SNR **12,000 to 2,500**; with the plan's factor
of at most 2 for Briggs, 6,000 to 1,200. The full 600 s add to it. In A0's units, 6.9 uJy against
206 x 0.31 = 64 mJy, 9,000. The frozen rule refutes (a) over 50. A0's 11.3 mJy is not thermal.

### 6.3 Tests 2 and 3: no gain on the target (c1)

- **Tables.** The own G's antenna phases cover -174 to +177 degrees over 63 antennas (resultant length
  0.10 in X, 0.02 in Y; 1 is aligned); B carries none of it (1.00).
- **Visibilities.** A0 against R: |sum r_pq| / sum |r_pq| = **0.020** (rule: at most 0.2), median |r_pq| 0.31.
  With gains it is 0.977 (G: A1, A6) and 0.998 (F: A3 to A5), median |r_pq| 0.97.
- **(c1) holds by the frozen rule:** A0 absent, A1 not absent (partial), A2 absent, loss 0.020.
- **(c2) is not the cause on the target:** the cut's own K, G and B (A6) give all 12 sources. G to F (scan 5)
  phase differences are -20 to +13 degrees (5th to 95th percentile, X). The own **F** is unusable: scan 3 solves
  2 (X) and 5 (Y) of 63 antennas, the fault of gsec-scan3.

### 6.4 Tests 4 and 5: RFI (b), flags (d), bug (e)

- **(b) holds, in one band.** A1's unflagged target cells have a median rms per channel of about 0.4 Jy on
  projected baselines over 700 m, and **990 to 1,550 Jy in channels 184 to 187**, 57 Jy in 188 and 9 to 17 Jy in 192 to 195.
  The fewer cells left under 700 m projected have 2,510 to 2,980 Jy in 184 to 187. This is
  gsec-scan3's GSM-900 downlink. R has channels 182 to 195 flagged at 96 to 100 %. A6 against A1, one variable:
  sigma_MAD falls from 25.0 to 0.54 mJy.
- **Where it is left.** A0 flags channels 184 to 187 on every baseline up to 700 m (the strategy's
  `uvrange: "0~700"` mask), 51 % of them at 700 to 1,500 m, 7 to 8 % over 1,500 m.
- **(d) not a cause by itself.** Target flagged: A0 18.3 %, A3 22.1 %, A5 and A6 20.8 %; R 25.7 % (300 s, 1,024 channels).
  A5 and A6 keep A0's other flags and its weights and show the field.
- **(e) none found.** TIME, ANTENNA1, ANTENNA2, UVW, EXPOSURE and SCAN_NUMBER are bitwise equal on the
  74,214 common rows; the phase centre is the same; the image command reads CORRECTED_DATA of field 3; in A3, A5
  and A6 the 12 sources are within 3 pixels of R's positions.

### 6.5 The flagger against Tricolour 0.2.1 (second amendment)

60 target baselines over 1.5 km, 76 integrations, 256 channels, the strategy's polarised-intensity window.
The whole strategy ran in rang; each of its four `sum_threshold` steps (the plan said three) also ran in Tricolour
from the flags rang had before that step, on rang's own window. **0 of 1,167,360 cells differ in any step** (Tricolour 0.2.1 from PyPI, numba 0.68.1,
numpy 2.5.5, WSL). Both leave channels 184 to 187 5.2 % flagged after three steps and 6.9 % after the fourth, at a
median polarised intensity of 49 raw units against 0.10 in channels 100 to 170. So by the rule the miss
is the upstream `sum_threshold` kernel's behaviour with this strategy on 16x-averaged channels, **not a rang fault**. This
covers the kernel given rang's window and flags, not Tricolour end to end: the window's construction, the static-mask step
(where `uvrange` acts) and baselines of 700 to 1,500 m were not compared. Why the kernel misses it is
open; gsec-scan3's `avg16` arm did not cure it.

### 6.6 Failed attempts

- The first build command started WSL's `bash` (Python's lookup on Windows) and stopped at once; redone with Git's.
- One malformed `heavy_lock.py run` line with a path that does not exist was issued; it did no work.
- The first push was refused by the pre-push hook. The note had no line in `research/README.md`; and with no worktree venv
  the hook ran the Windows Store's `python3` stub, which fails. The README line and the venv cured both; the plan text did not change.

## 7. Outcome

| candidate | verdict |
| --- | --- |
| (a) sensitivity | **refuted**: expected SNR 1,200 or more for the weakest of the 12 (bound 50) |
| (b) RFI | **cause**: flags decide (A3 against A4, planned); GSM-900 in channels 182 to 195 on baselines over 700 m (A5, A6 and the rms, post hoc) |
| (c1) no gain on the target | **cause**: F dropped by `apply_drop`, 2 % of a point source left |
| (c2) poor own solutions | not on the target (A6); it is why F was dropped: the own F fails on scan 3, from the same RFI |
| (d) flags, weights | not a cause by themselves (A5, A6) |
| (e) bug in rang | none found; Tricolour's `sum_threshold` gives the same flags on the 60 baselines tested, from rang's window and flags |

- **No single row of section 4's table fits:** it assumed one cause. No gain: absent whatever is flagged
  (A0, A2). Gains with the RFI left in: 8 of 12 positions under 5 sigma (A1, A4). Both cured: 12 of 12.
- The two share one root: the GSM band left by the flag stage broke Gsec and F on scan 3 (gsec-scan3), so F
  was dropped from the target.
- The selfcal final image starts from the same data, so the same explanation is expected; that stage was not rerun.

## 8. Recommendation (proposal only; nothing changed)

| option | evidence | cost |
| --- | --- | --- |
| **1. A second configuration of the same fixture** (as `dev-smoke-2r` is): static mask on every baseline, F back in the apply | A3: 12 of 12, up to 382 sigma, fluxes within 11 % of R, target 22.1 % flagged | one `CONFIGS` entry and a strategy file; no existing hash moves |
| 2. Change dev-smoke's own configuration the same way | as 1 | every dev-smoke hash and baseline shifts; gsec-scan3's open decision |
| 3. Recut | not needed: A3 and A6 use today's data | a rebuild on nash under a new name |
| 4. Keep it, compare pre-deconvolution products only | selfcal-sensitivity 7 | the image and selfcal stages test the code path only |

**Proposed: 4 for dev-smoke as it is, and 1 when images must mean something. No recut.**

**Not tested:** the selfcal stage with the field present, and its sensitivity to 1e-6 changes under option 1;
the second 300 s of the target against D's; D's own gain tables on this data; the calibrator scans' calibration against
D's; a 4x or 8x average; the flagger's mechanism; Tricolour end to end (6.5); other fields and bands; whether other averaged UHF data behave alike
(gsec-scan3 proposes it as a known limitation). A2's largest dirty peak (21.8 sigma, 4.7 of its uncalibrated mJy, at
array index (687, 1,079)) was not followed up.

## For the coordinator

- Branch `dev-smoke-source`: this note, its archive, README, timings and register lines. No change under `python/rang`, `core/`, `src/` or `tools/`,
  and no fixture or configuration changed.
- It answers proposal 3 of selfcal-sensitivity 7 ("find why dev-smoke's target shows no source"); that note is
  newer on `p10-default` and was not edited here.
- **Decision open:** option 1 or 2 of section 8. It is gsec-scan3's open `staticall` decision seen from the image side; one answer settles both.
- gsec-scan3's candidate known limitation (the CARACal UHF strategy on 16x-averaged data leaves GSM-900 over 700 m) gets image evidence here:
  25 against 0.54 mJy. Full-resolution runs (D) are not affected.

## 9. Amendment, 2026-12-03 (written before its arms): `dev-smoke-sky`, and the 1e-6 sensitivity with the field present

The coordinator took option 1 of section 8 (branch `dev-smoke-sky`, from main 1f40b588): a second configuration of the
same frozen MS, static mask on every baseline and F in the target chain. `dev-smoke` itself must not change.

**Question.** On dev-smoke a 7.6e-7 change scatters the final image's net model flux by 31 % (selfcal-sensitivity 6.2).
With the field present, is the scatter small enough to compare images?

**Check of dev-smoke.** The configuration files of every existing `CONFIGS` entry must be byte-identical before and after the
change; one `dev-smoke` run of this branch is compared with `bench-off.json` of selfcal-sensitivity (no product code changed
since its 37bb9ed9), all stages.

**Arms.** One `tools/dev_bench.py dev-smoke-sky --keep --threads 6` run (Fourier resync off, main's default). Then, with
selfcal-sensitivity's `arms.py` unchanged, on the kept data, `-j 6` (there 16; the host limit):

- **final**: the selfcal final GeMClean command on CORRECTED_DATA; **image**: the image stage's command on its own input
  (`image_stage.py`).
- For each: `off` twice and `unit` (controls, byte-identical models required), and **G** (antenna phases,
  7.6e-7) seeds 1 to 8.

**Measures** (`score.py`, `stat.py` of selfcal-sensitivity): net MFS model flux S and its sd over the 8 seeds (relative to the
unperturbed S), the source region's flux, restored max |diff| / sigma_MAD (the unperturbed residual's), components.

**Rule (frozen), for each image separately:**

1. *Insensitive* (selfcal-sensitivity 4.6): sd of S at most 0.1 % and every seed's restored max |diff| at most 1 sigma.
2. *Usable with a stated tolerance*: not 1, but sd of S at most 1 % and every restored max |diff| at most 1 sigma. The tolerance
   proposed is then twice the largest |S - S_off| / S_off and twice the largest restored max |diff| of the seeds.
3. Otherwise *not usable* for comparing deconvolved images; only products before the deconvolution.

Expected, not assumed: dev-img-3k's deep clean had an sd of 0.14 % and at most 0.95 sigma (selfcal-sensitivity 8.1), so
2 is the likely outcome. **Not in the plan:** a perturbation before the selfcal solve, other sizes than 7.6e-7, V arms, other thread counts.

## 10. Results of section 9 (2026-12-03, glacier, shared 6-slot holds, 6 threads)

Archive: [results/dev-smoke-sky/](results/dev-smoke-sky/). Extension and `tools/` at the branch's c2601ff1
(product code as main 1f40b588).

### 10.1 `dev-smoke` is unchanged

- Each of the four earlier `CONFIGS` entries writes a byte-identical YAML from main's and the branch's `dev_bench.py`.
- Post hoc, added after the planned comparison below gave 7 differences: dev-smoke with main's `dev_bench.py`
  (1f40b588) against the branch's, same extension and threads: **0 differences over 635 hashes**.
- The planned check, against the archived `bench-off.json` (37bb9ed9, 16 threads, another worktree): 7 of 635 differ, all JSON reports
  (`summary.json`, `image-report.json`). Every flag, table, MS file and FITS is equal. The old reports are gone, so
  which fields differ was not read; threads and paths differ between the two runs, and that they are the cause is
  attributed, not shown. `identity.json` holds the lists.
- `tests/test_dev_bench.py` holds dev-smoke's configuration to a digest made with main's `dev_bench.py`.

### 10.2 `dev-smoke-sky` has the field

The strategy it writes equals gsec-scan3's `firstpass_UHF_staticall.yaml` byte for byte. The 12 positions are at 243 to
1,207 sigma_MAD in the image stage and 244 to 1,216 in the selfcal final image (41 to 206 mJy; final model 4.56 Jy net of
10.8 absolute). The Sp solve converges in 8 iterations (dev-smoke: not in 50).

### 10.3 Sensitivity to a 7.6e-7 change

Controls: `off` twice and `unit` give byte-identical models, in both images. G, 8 seeds; sigma is the unperturbed
residual's MAD sigma:

| | final | image stage | dev-smoke final (selfcal-sensitivity) |
| --- | ---: | ---: | ---: |
| sigma (mJy) | 0.139 | 0.140 | 6.5 (dirty) |
| net flux S, unperturbed (Jy) | 4.5589 | 4.5795 | 0.1920 |
| sd of S | **0.13 %** | **0.15 %** | 31 % |
| largest change of S | 0.32 % | 0.43 % | 50 % |
| sd of the source region's flux | 0.027 % | 0.040 % | 0.3 % |
| restored max abs. diff / sigma: median, largest | 0.43, **1.75** | 1.27, **1.31** | 0.35, 0.85 |
| seeds over 1 sigma | 1 of 8 | 7 of 8 | 0 of 8 |
| **verdict (section 9)** | **not usable** (3) | **not usable** (3) | |

**By the frozen rule neither image passes.** The net flux alone would meet case 2 (1 %); the restored image's 1 sigma
bound is not met. So **dev-smoke-sky gets no stated tolerance for deconvolved images.** The plan's expectation (case 2)
was wrong.

**Post hoc, not a verdict** (`rule.json`):

- The peaks of the 12 sources move by at most 0.13 % (final) and 0.12 % (image stage).
- At most 33 (final) and 7 (image stage) of 2.36 million pixels change by more than 1 sigma; the rms change is 0.02 to
  0.07 sigma.
- Every seed's largest change is inside the source region. In the image stage it is the same pixel (767, 772), at 74
  sigma near the image centre, in six of eight seeds; the final image's 1.75 is at a pixel of 0.7 sigma.
- The **dirty** images change by at most 2.1e-4 sigma, in every seed and both images.
- A wider bound (say 3 sigma, 1 % in S and 0.5 % in the 12 peaks) would hold these 16 runs, but it was chosen after
  seeing them. It is a proposal that needs fresh seeds before anyone relies on it.

**What to use it for.** Flags, tables, dirty images, the convergence of the Sp solve, and whether the sources are there.
For deconvolved images use byte-identity, or dev-img-3k to `-nmiter 2` (selfcal-sensitivity 7 and 8.1).

**Failed attempts.** `drive.sh`'s `--suffix -again` failed on argument parsing (selfcal-sensitivity records the same
failure; repeated here), and the scores after it failed for want of those runs. `drive3.sh` made the two missing runs
with `--suffix=-again` and the scores; no other arm was rerun.

**Not tested.** A perturbation before the Sp solve (the chain's own response); V arms and other sizes; G at other
thread counts; `-nmiter 2` on this configuration, where dev-img-3k was insensitive; why pixel (767, 772) moves.

### For the coordinator (sections 9 and 10)

- Branch `dev-smoke-sky`: `tools/dev_bench.py` (one configuration, one helper), `tests/test_dev_bench.py`,
  `docs/agents/dev-fixtures.md`, this note and its archive. No Rust and no `python/rang` change.
- Open: whether to measure the post hoc bound on fresh seeds, or `-nmiter 2`, before images are compared on this
  configuration. The net-flux scatter (0.13 to 0.15 %) is the size of dev-img-3k's deep clean (0.14 %, up to 0.95 sigma,
  selfcal-sensitivity 8.1), which was insensitive at `-nmiter 2`: that is the natural candidate, unmeasured here.

## 11. Amendment, 2026-12-03 (written before its arms): `-nmiter 2` on `dev-smoke-sky`

Section 10.3 failed at the clean's own stop. The coordinator ruled out a wider bound on those seeds and asked for this one variant.

**Arms.** Branch `dev-smoke-nmiter`, from the main that holds `dev-smoke-sky`. `tools/dev_bench.py dev-smoke-sky --keep --threads 6 --set
image.extra_args='["-nmiter","2"]'`, so every image of the chain has it (checked in the two argv). Fourier resync off. Then
selfcal-sensitivity's `arms.py`, `-j 6`, on the **selfcal final** and the **image stage** (`image_stage.py`), each: `off`, `off` again and
`unit` (byte-identical models required) and G 7.6e-7 with **fresh seeds 11 to 18**.

**Rule (frozen).** An image passes if the sd of S over the 8 seeds is at most 0.1 % of the unperturbed S **and** every seed's restored max
|diff| is at most 1 sigma (the unperturbed residual's MAD sigma). The variant **passes only if both images pass**. Then one line goes into
`docs/agents/dev-fixtures.md`, whose tolerance is these bounds. If either fails, dev-smoke-sky stays unusable for deconvolved images,
no line is added and no third variant is tried.

**Diagnosis of pixel (767, 772), post hoc and no part of the rule.** Zero-based (y, x); the phase centre of a 1,536 image is (768, 768). The
full-depth image stage of section 10 is made again (its scratch is gone): `off` and G seeds 1, 3 and 4 (three of the six with their
maximum there). Read: whether the pixel is the phase centre or a source (peak, offset, the 12 positions, the dirty and
restored images), and whether one feature common to the three seeds (the model components that differ, by place and size) explains it.

## 12. Results of section 11 (2026-12-03, glacier, shared 6-slot hold, 6 threads)

Archive: [results/dev-smoke-nmiter/](results/dev-smoke-nmiter/). Extension built from main 9d50ff72; plan committed as 9d8945f2
before any run. Both argv of the chain hold `-nmiter 2` and no Fourier option.

### 12.1 `-nmiter 2` passes, both images

Controls: `off` twice and `unit` give byte-identical models, in both images. G 7.6e-7, seeds 11 to 18; sigma is the unperturbed
residual's MAD sigma:

| | selfcal final | image stage | bound |
| --- | ---: | ---: | ---: |
| sigma (mJy) | 0.219 | 0.220 | |
| S, unperturbed (Jy); components; major cycles | 4.33261; 8,554; 2 | 4.33617; 7,989; 2 | |
| sd of S / S | **2.3e-7** | **6.7e-9** | 1e-3 |
| largest change of S / S | 4.4e-7 | 1.2e-8 | |
| restored max abs. diff / sigma, largest seed | **1.1e-4** | **6.8e-5** | 1 |
| components and sub-minor loops, all seeds | equal to `off` | equal to `off` | |

**Verdict by the frozen rule: pass (both images).** The line is in `docs/agents/dev-fixtures.md`.

- **The perturbation did reach the data** (`applied.py`, post hoc, because the seeds' numbers look alike): each seed's dirty, model and
  restored images have their own hash and differ from `off` in 2.1 to 2.3 million of 2.36 million pixels. The largest restored
  difference is 1.5e-8 to 2.4e-8 Jy, one to two float32 steps of the brightest pixel.
- The sky is there: the 12 positions at 187 to 910 sigma_MAD, 42 to 205 mJy.
- What it does not test: the clean below the depth of two major cycles. Full depth (section 10.3) has 56,000 components and fails.

### 12.2 Pixel (767, 772) of section 10.3 (post hoc diagnosis, not part of the rule)

The full-depth image stage again: `off`, and G seeds 1, 3 and 4, each with its largest change at (767, 772) (zero-based y, x).

- **Not the phase centre.** The phase centre is (768, 768) (CRPIX 769, one-based); the pixel is 1 and 4 pixels (6″ and 24″) from it.
- **Inside a source, not at a peak of it.** The image has 74 sigma there. The central emission has local maxima of 283, 275, 132 and 40 sigma at
  (772, 756), (758, 783), (764, 770) and (773, 814); the pixel is on the flank of the third, 3.6 pixels away. None of the 12
  positions is nearer than 272 pixels.
- **One feature common to the three seeds explains most of it.** Their model has +0.70 mJy at (766, 771) and -0.26 to -0.27 mJy at (766, 772)
  against `off`. Convolved with the restoring beam these two pixels give 1.42 to 1.48 sigma at (767, 772), of 1.57 to 1.59 from all model
  differences; the residual takes back 0.26 to 0.30, leaving the 1.28 to 1.31 sigma seen.
- **The unperturbed run is the odd one out**, and not because `-apply-diagonal-gains` was used: `unit` gains gave `off`'s model
  byte for byte at full depth (10.3). Between the seeds the pixel differs by at most 0.033 sigma. So the same alternative
  placement of flux in neighbouring pixels of a bright, resolved source is found by all three, as a discrete outcome, not a random scatter.
- Not shown: which pick decides it, and whether the other three seeds (5, 6, 8) have the same feature.

### 12.3 Failed attempts and limits

- The wrapper that started the job returned exit 1: its last command, `tail -2` on two files, is refused by this `tail`. The
  build and the arms ended normally (`end` line, every rc 0).
- **Scope of the tolerance:** each image's own input was perturbed. A two-arm comparison of the selfcal final also holds the Sp solve's
  response; the nearest evidence is dev-img-3k's one round at `-nmiter 2` (S to 2.3e-9, selfcal-sensitivity 6.5), another cut.
- **Not tested:** other sizes and V arms, a perturbation before the Sp solve, other thread counts, `-nmiter` 3 or more.

### For the coordinator (sections 11 and 12)

- Branch `dev-smoke-nmiter`: records, and one line in `docs/agents/dev-fixtures.md`. No code change, no third variant.
- `STATE.md`'s line "dev-smoke-sky, usable up to the dirty images" is out of date with this result; not edited here.
