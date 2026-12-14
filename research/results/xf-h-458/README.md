# xf-h-458: which pre-applied table carries H's Xf miss against CASA (issue #458)

Engineering attribution, not a science claim. Branch `xf-h-458` from main
caa8ee3a. No code is changed.

**Status (2026-12-15): plan frozen before any swap run; the validity arm missed the frozen 0.01° rule (max 0.0185°, two channels at 876 MHz; post hoc amendment below); table-only reads
done (section 2).** Results go under "Measured result"; nothing above it
changes except by dated, labelled amendment.

## 1. Question

On held-out UHF gate run H, `Xf.skip_filled_b` reads outcome C against CASA
6.7.6.14 (`research/skip-filled-b.md`): on the kept channels the median is
0.587° and the p95 2.10° (n 3,106), with 178 channels over 2° in 853-912 MHz,
where H has a B solution. Which of the inputs to the Xf solve carries the
difference: B, Kcross, or the parallel-hand tables (K, G, Gpol)?

## 2. Table-only reads (done before the swap runs)

`tables.py` on the stored H tables (receipt `tables.json`; 1.4 s, 85 MB RSS,
heavy lock 1 slot 4 GB).

- The scorer reproduces skip-filled-b's H reading: all channels 0.695° /
  5.33° (n 3,605); kept 0.587° / 2.10° (n 3,106); 178 kept channels over 2°.
- **Kcross:** rang -1.2739 ns, CASA -1.2611 ns (one non-zero delay; the
  refant's 0 aside). A straight line through dXf = arg(x_rang / x_CASA) on
  the kept channels has a slope of 0.00447°/MHz, a delay of 0.0124 ns: the
  size of the Kcross difference (0.0128 ns). Xf absorbs what Kcross leaves,
  so part of dXf is the Kcross difference moved into Xf.
- Removing that line leaves median 0.23°, p95 1.98° (max 22.4°).
- dXf, signed, in 2 MHz bins: -0.4° median over 580-853 MHz, falling to
  -2.7° at 873 MHz, then +6.8° at 875 MHz and +1.4 to +2.7° over 877-913 MHz;
  +1.10° over 962-1050 MHz and +1.59° over 1050-1088 MHz. The step at
  874-876 MHz is not a straight line.
- **B:** rang's B has 120 rows (per 1934-638 scan, 2 slots), CASA's 60
  (`combine='scan'`). Neither flags any row in 853-912 MHz (median flagged
  rows per channel 0 in both), so B is a solution there in both tools.

## 3. Swap protocol (frozen 2026-12-15, before any swap run)

- **Data.** J1331+3030's rows of H's MS (field 1, scans 2 and 12, 130,980
  rows), deep-copied by row selection into the run root, read only from the
  gate's MS. FLAG and FLAG_ROW for those rows from the flag version CASA's
  polarisation solves used (`rang_apply_20261130T125423Z`, the gate's
  `casa-prep-b.json`; rang's state after calibrate). The copy's FLAG hash
  must equal the version's for those rows.
- **Model.** The gate's own setjy call (`casa3b-a-spec.json`, manual 3C 286,
  `usescratch=True`) on the copy.
- **Solver.** CASA 6.7.6.14's polcal, the gate's Xf call verbatim
  (`casa3b-b-spec.json`: refant m022,m023,m024, minsnr 3, minblperant 4,
  solint inf, combine scan, uvrange >150, interp linear x4 and nearest for
  Kcross), with only vis, caltable and the gaintable paths changed. One
  solver for every arm, so the arms differ only in the tables pre-applied.
- **Arms** (the tables taken from rang's stored H tables; the rest are CASA's):

  | Arm | rang's | Reading |
  | --- | --- | --- |
  | casa | none | validity: must reproduce the stored CASA Xf |
  | B | B | B's share (also swaps per-scan for `combine='scan'`) |
  | Kcross | Kcross | Kcross's share |
  | par | K, G, Gpol | the parallel-hand tables' share |
  | rang | all five | how much of rang's Xf the inputs alone reproduce |
  | K, G, Gpol | one each | only if par moves the 853-912 MHz miss |

- **Validity (frozen).** Arm casa against the stored CASA Xf: the same
  unflagged channels and max |Δ| ≤ 0.01°. Otherwise the swaps are void and
  reported as such.
- **Metric.** skip-filled-b's: |arg(x_arm / x_CASA)| per channel, each
  table's first unflagged row, channels unflagged in both; n, median, p95,
  max on the kept set (`skip_filled_b`, any antenna, from rang's stored B);
  kept channels over 2° with 853 ≤ ν < 913 MHz; the signed median by band.
  Each arm is also compared with the stored rang Xf.
- **Reading.** An input carries the difference when swapping it alone to
  rang's moves CASA's Xf to rang's: the arm against CASA approaches the
  stored rang-CASA figures (0.587°, 2.10°, 178), and against rang falls
  toward zero. If arm rang does not reproduce rang's Xf, the remainder is
  the solver, the model or the data handling, not these tables, and is
  reported as such.
- **Not in this protocol:** a rang-side solve on CASA's tables (no CLI path
  re-solves one term; left as a follow-up if the CASA-side arms leave a
  remainder).

### Amendment 2026-12-15 (post hoc, after the validity arm, before any swap arm)

- **The frozen validity rule was not met.** Arm casa against the stored CASA
  Xf: the same unflagged channels (3,605; 3,106 kept), median 5.1e-5°, p95
  8.9e-4°, max **0.0185°** against the frozen 0.01°. `score.json` keeps
  `met: false`; the tolerance in `score458.py` is unchanged.
- Two channels exceed 0.01°: 875.90 MHz (-0.0185°) and 876.30 MHz
  (+0.0146°), both inside the 874-876 MHz step of section 2. Every other
  channel is within 0.01°.
- Decision (post hoc): the swap arms are run and read against a floor of
  about 0.02°, two orders below the 2° effect asked about. A reader who holds
  to the frozen rule should treat the arms as void.
- Added reads (post hoc): **closure**, the sum of the signed per-channel
  shifts of arms B, Kcross and par from arm casa against arm rang's shift;
  and **arm rang against the stored rang Xf** by band, the remainder that is
  not these tables (solver, model, data handling).
- "178" is counted with 853 ≤ ν < 913 MHz (section 2's 853-912 MHz bin holds
  177; the 178th is just above 912 MHz).
