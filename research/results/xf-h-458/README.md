# xf-h-458: which pre-applied table carries H's Xf miss against CASA (issue #458)

Engineering attribution, not a science claim. Branch `xf-h-458` from main
caa8ee3a. No code is changed.

**Status (2026-12-15): measured. None of the swapped tables carries the 853-913 MHz miss: CASA's polcal on all five of rang's tables leaves 0 kept channels over 2° there (rang's stored Xf: 178), so the miss is not in the table values. Rang's own pre-apply of them, its averaging, weights, flags at solve time, model and solver are not separated here. The raised median is the tables, additively (Kcross and B against K, G and Gpol). The validity arm missed the frozen 0.01° rule (max 0.0185°, two channels at 876 MHz; post hoc amendment below). Table-only reads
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

## Measured result

2026-12-15, **host nash** (shared, idle at the start), run root
`~/rang-data/outputs/20261215-xf-458`, driver [nash.sh](nash.sh) (phases
`copy caltables setjy arm score`; `receipts/chain1.sh`, `receipts/chain2.sh`
ran them). Every phase under the heavy lock (`~/Github/rang/tools/heavy_lock.py`,
1 slot, 4-8 GB), nice 19, ionice -c3, `OMP_NUM_THREADS=1`.

- **Versions.** CASA 6.7.6.14 (`20261214-l1-oracle/venv-casa`, measures from
  casacore-data, no auto-update), the gate's `examples/oracle_pol.py tasks`
  runner from main 8b1ec134 (`src3`). Scoring with rang main 8b1ec134
  (`venv-rang3`): `rang.formats.caltable` and `cal_chain._skip_filled_b`.
- **Inputs.** H's MS `uhf-gate-20261126/H/1726220298.ms` and tables
  `H/R/rang-run/calibrate` (rang) and `H/R/casa/tables` (CASA), read only.
  The copy `h3c286.ms`: 130,980 rows (two runs, rows 134,520 and 1,177,050,
  65,490 each), field 1, scans 2 and 12; FLAG from
  `flags.rang_apply_20261130T125423Z`, sha256 `28a47e08…89fb` equal in the
  version and the copy, 62.4 % flagged (`receipts/copy.json`). 41 GB with
  MODEL_DATA. setjy returned the gate's flux (21.184, 0.844, 1.897, 0 Jy).
- **Commands.** `bash nash.sh copy`, `caltables`, `setjy`, `arm casa`,
  `score`, then `arm B Kcross par rang`, `score` (`receipts/arms/*/spec.json`:
  each arm's exact polcal call). `closure.py signed.json` on glacier.
- **Receipts.** `score.json` (all arms), `receipts/score-casa-only.json`
  (after the validity arm alone), `signed.json` (signed dXf per channel, every
  arm, and the kept mask), `closure.json`, `tables.json`, `receipts/`
  (copy, setjy, per-arm spec and tasks, `time -v` per phase, `timings.log`).
- **Scripts as run.** The committed `tables.py`, `score458.py` and
  `closure.py` differ from the copies run on nash only by `ruff format` and,
  in `closure.py`, `open()` in a context manager (output byte-identical).
  `score458.py` gained the `kept` field in `signed.json` between the
  casa-only score (`receipts/score-casa-only.json`) and the final one.
- **Timings.** copy 184.4 s (323 MB RSS); setjy 195.1 s (1.57 GB); polcal
  Xf 404.0-410.5 s per arm (4.2 GB); scoring under 1 s.

### Per-swap table (kept set, n 3,106 in every arm)

Each arm's Xf is CASA's polcal on H's J1331+3030 rows with the named tables
taken from rang. "over 2°" counts kept channels with 853 ≤ ν < 913 MHz.

| Arm (rang's tables) | vs CASA: median | p95 | max | over 2° | vs rang: median | p95 | over 2° |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stored rang Xf (the issue) | 0.587° | 2.10° | 22.9° | **178** | – | – | – |
| casa (none; validity) | 0.00005° | 0.0009° | 0.018° | 0 | 0.587° | 2.10° | 178 |
| B | 0.398° | 0.778° | 2.44° | 1 | 0.348° | 1.98° | 148 |
| Kcross | 0.510° | 1.07° | 1.59° | 0 | 0.281° | 2.09° | 176 |
| par (K, G, Gpol) | 0.398° | 0.846° | 3.66° | 1 | 0.971° | 2.55° | 224 |
| **rang (all five)** | **0.523°** | **0.976°** | **1.96°** | **0** | 0.275° | 1.99° | 153 |

Signed median of dXf (arm against stored CASA) by band, kept channels:

| Arm | 571-580 | 580-853 | 853-913 | 913-925 | 962-1050 | 1050-1088 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| stored rang | +0.29° | -0.38° | +1.27° | +1.65° | +1.10° | +1.59° |
| B | -0.40° | -0.21° | +0.40° | +0.66° | +0.58° | +0.89° |
| Kcross | -1.09° | -0.46° | +0.29° | +0.39° | +0.86° | +1.12° |
| par | +0.49° | +0.25° | -0.36° | -0.63° | -0.64° | -1.01° |
| rang (all five) | -0.99° | -0.43° | +0.34° | +0.42° | +0.80° | +1.00° |

### Closure and remainder (post hoc reads, `closure.json`)

- **Closure.** shift(B) + shift(Kcross) + shift(par) − shift(rang), each a
  signed per-channel shift from arm casa: |residual| p95 0.003° on the kept
  set (0.13° in 873-877 MHz). The three swaps are additive.
- **Remainder**, the stored rang Xf minus CASA's solve on all of rang's
  tables (signed median; |.| p95): 580-853 MHz +0.07°, 1.14°; 853-873 MHz
  -1.90°, 3.37°; **873-877 MHz -2.06°, 13.7°**; 877-913 MHz +1.46°, 2.65°;
  962-1050 MHz +0.30°, 0.61°; 1050-1088 MHz +0.60°, 0.77°.
- Per channel, the stored rang Xf runs at -2° to -5° from 872.0 to
  875.1 MHz (channels 2470-2493), then jumps to +2° to +25° over 875.2-877.9 MHz
  (2494-2514; 22.9° at 876.30 MHz). CASA's solve on rang's tables stays
  within ±2° over the same channels (-1.96° at 876.30 MHz).

### Reading

- **The 853-913 MHz miss is not in the values of B, Kcross or the
  parallel-hand tables.**
  With all five of rang's tables, CASA's solve leaves no kept channel over 2°
  there (stored rang: 178) and a p95 of 0.98° (stored: 2.10°). No single
  swap produces more than one such channel. The miss, including the step at
  875 MHz, arises on rang's side of the Xf solve on the same table values.
  The arms pass the tables through CASA's applier, so they do not test
  rang's pre-apply of them. Rang's K, G and B are per scan (1934-638 scans
  13 and 22), and both 3C 286 scans (2 and 12) come before them, so `linear`
  time interpolation runs at an edge where the two appliers may differ. Not
  separated here: that pre-apply, rang's time and frequency averaging,
  weights, flags at solve time, its 3C 286 model and the solver.
- **The raised median is the tables.** All five of rang's tables give a
  median of 0.523° against CASA (stored: 0.587°). The shifts add (closure
  0.003°). Kcross alone gives 0.510°. Its shift is a straight line in
  frequency: the fit gives 0.00457°/MHz, i.e. 0.01268 ns against the tables'
  0.0128 ns difference, with residual |.| p95 0.11° (post hoc, from
  `signed.json`). That is -1.1° at 575 MHz to +1.1° at 1070 MHz, which Xf
  absorbs (section 2). B
  (per scan against `combine='scan'`) adds +0.4° to +0.9° above 853 MHz;
  K, G and Gpol take off 0.4° to 1.0° there. The remainder adds +0.3° to
  +0.6° above 962 MHz.
- Inferred, not measured: Kcross and Xf both apply as an X-Y phase, so a
  Kcross difference that Xf absorbs leaves Kcross+Xf, and the corrected
  cross-hands, unchanged. Scoring Xf alone counts it against rang.
- The K, G and Gpol follow-up arms were not run: par moves the 853-913 MHz
  count by one channel (frozen condition not met).

### For the coordinator

- **Verdict:** the values of the swapped inputs do not carry the 178
  channels. They arise on rang's side of the Xf solve, which this protocol
  does not split up. The median above 0.5° is input-driven and additive;
  Kcross's 0.0128 ns difference alone gives 0.510°, as a measured straight
  line.
- **Validity caveat:** the frozen 0.01° rule was missed (max 0.0185° at
  875.90 MHz); the arms are read under the post hoc 0.02° floor of the
  amendment.
- **First follow-up (table-only, not run here):** rang's applier against
  CASA's on the same table sets at 3C 286's times (`xf_gap.py gauge`,
  `uhf-3b-diag/xfchain.py`), to test the edge interpolation of rang's
  per-scan K, G and B before the scans they were solved on.
- **Then (not run here, and no code is changed):** a rang-side Xf solve
  on this copy with CASA's tables and with rang's tables pre-applied (the
  harness of `research/results/xf-gap/xf_gap.py`, `cal_chain._solve_pol`)
  with the stored configuration, then with `average_time`, `average_freq`,
  `casa_phase_weights` and the model toggled in turn. That would separate
  solver, averaging, weighting and model at 872-878 MHz. Candidate code fix
  only once that names a cause.
- **Scoring note:** the 3b Xf row could score Kcross+Xf as one phase, so a
  Kcross difference is not counted twice. That is a protocol change for the
  gate, not a code fix.
- nash: `h3c286.ms` and the table copies were deleted after the run; the
  small results (arm Xf tables, receipts) remain in the run root.

## 4. Rang-side arms (cloud, 2026-12-15; host run on nash 2026-12-15, "4b measured")

### 4a. Edge interpolation of the applier: ruled out (simulation)

The first follow-up above asked whether rang's applier extrapolates G and B
differently from CASA's when every solution slot lies after the data (K, G, B
from scans 13 and 22, 3C 286 before both). Measured in the cloud on the
`o97/clean` simulation (`research/results/polcal-97`), field 1:
`edge_casa.py WORK OUT` writes G and B tables with two slots, both 600 s and
more after the last row, and applies them with CASA 6.7.6 `applycal`
(`interp='linear'`); `edge_rang.py WORK OUT` applies the same tables with
`cal_apply.apply` and compares.

| quantity | value |
|---|---|
| FLAG rows that differ | 0 |
| median abs(rang - CASA) of CORRECTED_DATA | 9.8e-9 |
| max abs(rang - CASA) | 3.7e-7 |

Both take the nearest slot outside the time range. rang's pooled-field
fallback (`caltable._series`) matches CASA `gainfield=''`. So the edge is not
where the 873-877 MHz step comes from; the step must arise inside rang's Xf
solve, which is what 4b splits.

### 4b. Toggle arms (for glacier or nash)

`rang458.py` runs rang's own Xf solve (`cal_chain._solve_pol`, the code H
ran) on the same `h3c286.ms` copy with one setting changed per arm:
`gate` (as H), `noavg` (`average_time` off), `calwt` (`xf_calwt` on),
`noavg_calwt`, and either table set pre-applied. Smoke-tested in the cloud on
a simulated MS only (all arms solve, score writes JSON); no real-data number
exists yet. The copy and tables were deleted after section 3's run, so redo
them. On nash, from the run root with this directory's scripts copied in and
`CONFIG` pointing at H's configuration as the gate ran it:

```
nash.sh copy && nash.sh caltables && nash.sh setjy
nash.sh arm rang casa                 # CASA's Xf on each table set, if not kept
nash.sh rsolve rang gate noavg calwt noavg_calwt
nash.sh rsolve casa gate noavg calwt noavg_calwt
nash.sh rmodel                        # rang's 3C 286 model replaces setjy's
nash.sh rsolve rang gate_rangmodel
nash.sh rscore                        # -> rscore.json, rsigned.json
```

Reading, frozen before any real-data arm: `rang/gate_rangmodel` must
reproduce the stored rang Xf (the step at 872-878 MHz present); if it does
not, the copy is not H's input and nothing else is read. Then the arm that
brings rang's Xf within 2° of CASA's Xf on the same tables at 873-877 MHz
(`step_873_877_kept` in `rscore.json`) names the cause: averaging (`noavg`),
weighting (`calwt`), both, or the model (`gate` under setjy vs
`gate_rangmodel`). If none does, the remaining suspect is the solver itself
at flagged or RFI-hit cells (876-880 MHz is the R-GSM uplink), read by the
solve's per-channel counts in each arm's receipt. Code fix only after this.

### 4b measured (2026-12-15, host nash)

Run root `~/rang-data/outputs/20261215-xf-458`, the recipe's phases in its
order. `receipts/rside/chain3.sh` ran `copy caltables setjy`, and
`receipts/rside/chain4.sh` ran `rsolve rang|casa gate noavg calwt noavg_calwt`,
then `rmodel`, `rsolve rang gate_rangmodel` and `rscore`. Each phase ran under
the heavy lock (rsolve 8 slots / 64 GB, the rest 1 slot), with nice 19,
ionice -c3 and `OMP_NUM_THREADS=1`. The CASA twins `arms/{rang,casa}/Xf` were
kept from section 3's run, so `arm` was not run again.

- **Settings.** `CONFIG` was `uhf-gate-20261126/H/cfg/uhf-heldout.yaml`,
  sha256 `b66aee22…`, the file H's `launch.txt` names. nash.sh's default
  `H/R/config.yaml` does not exist. rang was main 8b1ec134 (`venv-rang3`);
  H itself ran the amendment-3 wheel from 6655dc97. `_setup` on the copy
  (`receipts/rside/setupcheck.json`) gave refant m022,m023,m024 (H's
  `refant_auto`), unit weights (`data.weights: uniform`) and Xf preapply
  K G B Gpol Kcross.
- **Inputs redone.** The copy has 130,980 rows. Its FLAG sha256 `28a47e08…`
  equals the flag version's, as in section 3. setjy returned 21.184, 0.844,
  1.897 and 0 Jy. `rmodel` wrote rang's 3C 286 model, a manual spec with the
  same flux, spectral index, polarisation index and angle as setjy's.
- **Receipts.** `rscore.json`; `rsigned.json`; `receipts/rside/`: per-arm
  `rarms/*.json` (settings, term, seconds, record), `time -v` per phase,
  `timings.log`, chain logs.
- **Timings.** Wall times are in seconds.

  | Arm | rang tables (s) | CASA tables (s) |
  | --- | ---: | ---: |
  | gate | 145.7 | 139.6 |
  | noavg | 420.0 | 403.7 |
  | calwt | 211.3 | 203.4 |
  | noavg_calwt | 671.7 | 608.1 |
  | gate_rangmodel | 144.6 | – |

  Other phases: copy 102.0 s, setjy 195.2 s, rmodel 37.0 s, rscore 1.5 s.
  Peak RSS: rsolve 5.95 GB with rang's tables, 5.24 GB with CASA's.

**Validity (frozen rule): met.** `rang-gate_rangmodel` reproduces the stored
rang Xf: max |Δ| 2.8e-15° on the kept set, and the same 178 channels over 2°
at 853-913 MHz against CASA. `rang-gate` under setjy's model is identical, so
the model's share is zero.

Kept set, n 3,106. "step" is |rang arm − CASA's polcal on the same tables| over
the kept 873-877 MHz channels (n 30).

| Arm | vs stored CASA: median / p95 / max | over 2° | vs same-table CASA: median / p95 | over 2° | step median / p95 / max |
| --- | --- | ---: | --- | ---: | --- |
| rang-gate | 0.587 / 2.10 / 22.9° | 178 | 0.275 / 1.99° | 153 | 2.95 / 13.7 / 24.9° |
| rang-gate_rangmodel | 0.587 / 2.10 / 22.9° | 178 | 0.275 / 1.99° | 153 | 2.95 / 13.7 / 24.9° |
| rang-noavg | 0.585 / 2.11 / 22.8° | 179 | 0.275 / 1.99° | 153 | 2.97 / 13.6 / 24.8° |
| **rang-calwt** | 0.528 / 0.98 / 2.56° | 2 | **0.0056 / 0.036°** | 0 | **0.12 / 0.40 / 0.91°** |
| rang-noavg_calwt | 0.524 / 0.98 / 2.45° | 2 | 0.0051 / 0.035° | 0 | 0.11 / 0.40 / 0.79° |
| casa-gate | 0.277 / 1.98 / 24.3° | 149 | 0.277 / 1.98° | 150 | 3.05 / 13.4 / 24.3° |
| casa-noavg | 0.278 / 1.98 / 24.2° | 149 | 0.278 / 1.98° | 150 | 3.06 / 13.4 / 24.2° |
| **casa-calwt** | **0.0051 / 0.033 / 0.62°** | 0 | 0.0051 / 0.033° | 0 | 0.12 / 0.27 / 0.63° |
| casa-noavg_calwt | 0.0048 / 0.031 / 0.73° | 0 | 0.0047 / 0.031° | 0 | 0.10 / 0.20 / 0.74° |

**Reading (frozen rule).** Weighting names the cause. The `calwt` arm, which
switches on `xf_calwt` (off in H's run), brings rang's Xf within 2° of CASA's
on the same tables at 873-877 MHz: the step goes from a 24.9° maximum to 0.91°
with rang's tables, and from 24.3° to 0.63° with CASA's. Every channel of
both tables then lies within 0.04° (p95). With CASA's tables and calwt,
rang's solver reproduces the stored CASA Xf (median 0.005°, p95 0.033°, no
channel over 2°). Averaging (`noavg`) moves nothing (0.002° median against
the stored rang Xf), and neither does the model. What remains against the
stored CASA Xf with rang's tables and calwt (median 0.53°, 2 channels over
2°) is section 3's table share.

Candidate code fix (not made here): Xf's `xf_calwt` on, the default for
polcal, or at least for UHF. It changes results, so per AGENTS.md it goes
behind an option, is merged on a cut, and is claimed at the batch run.

nash: after this run, `h3c286.ms` and `tables/` were deleted by exact path.
The small results (`rarms/`, `arms/`, receipts) remain in the run root.
