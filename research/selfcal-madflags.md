# Residual mad-flags in selfcal: CARACal's madmax for rang's Sd rounds (selfcal-madflags)

Follow-up 1 of [flux-gap-65.md](flux-gap-65.md), 2026-12-07. Status at freeze:
proposed, nothing implemented or run. Later changes are dated amendments.

**Default (2026-12-10, issue #436, owner decision):** on by default when every
selfcal term is Sd (`selfcal.solver_flags.mode: auto`), after the matched
repeat [flux-gap-65-repeat.md](flux-gap-65-repeat.md) read MATCHED. Sp and Sa
rounds, and mixes of Sd with them, get no pass (not measured); `mode: off`
gives the earlier results. Branch `madmax-default`.

**Status at measurement (2026-12-09): implemented (`selfcal.solver_flags`, off by default,
byte-identical) and measured. Frozen outcome: partial** (F1 same flags, Jaccard
0.992; F2 open by 3.4 µJy against a ±2 µJy null). Post hoc, R+ against
QuartiCal's own gains and flags (Xg) reads H1 at M0 0.99998. See the measured
result below.

## 1. Why

CARACal's shipped selfcal (`meerkat-continuum-defaults.yml`, CARACal `8f7bb363`)
flags with CubiCal's madmax (`flag_madmax: true`, `madmax_flag_thr [0, 10]`)
after every gain solve. #65's oracle arm carried the QuartiCal equivalent
(`mad_flags`, `threshold_bl 10`, `threshold_global 10`, `output.flags true`),
and rang's selfcal had none. On #65's cut, QuartiCal's pass flagged 0.19 % of
the A cells. With those flags OR-ed into rang's round-2 data, rang's gains and
QuartiCal's give images equal to within µJy (flux-gap-65 amendment 1: M0
1.0000003, rms 79.92 against 79.91 µJy/beam). Without them, rang's final image has
1.9 % more residual rms and +21 to +36 µJy more residual flux at the sources.

**Hypothesis.** A selfcal flag pass with QuartiCal 0.2.7's `mad_flags` rule after
each Sd solve, written to FLAG before the next image, brings arm R to O\*'s flags
and its calibration part to O\*'s quality on #65's cut.

**Not claimed:** any gain over CARACal; anything about the imager part (about 2.2 %
in Q3, flux-gap-65 follow-up 2); other terms than Sd.

## 2. Change (to implement when `cal_delay.py` is free)

- `selfcal.solver_flags: {mode: off | quartical, sigma: 10, global_sigma: 10}`.
  The default is `off`, so every existing run is byte-identical.
- After each round's Sd solve: the residual d − g_p m g_q\* on the round's
  unaveraged cells (A channels only on this cut, as the solve sees them),
  `rang._core.flag_residual_solver` in `quartical` mode (as
  `calibrate.solver_flags`, issue #58: diagonal correlations, unwhitened,
  `max_deviation` 0), OR-ed into FLAG (all correlations). One pass and no re-solve,
  as QuartiCal does.

## 3. Measures and decision rule (frozen)

Data and arms: #65's cut, round 1 of #65's protocol. Arm R+ is `rang-cut.yaml` plus
`selfcal.solver_flags: {mode: quartical}`. O\* is flux-gap-65's O-ws run, reused
(its run MS and images are kept on nash).

- **F1 (oracle check of the flags):** the A cells flagged by R+'s round-2 pass
  against O-ws's round-2 `mad_flags` (cells new in O-ws's run MS). Jaccard ≥ 0.8
  is "same flags". Below 0.5 is "different", and the reading stops at F1. In
  between is reported.
- **F2 (calibration part):** R+ against Rf (flux-gap-65's R with O\*'s flags),
  both GeMClean: |M0 − 1| ≤ 0.005 and flux.py H1 is "closed". Otherwise "open".
- **F3 (#65's measures, reported):** Q1, Q2 and Q3 of R+ against O\* by
  `score_all.sh`; flux-gap-65's `flux.py` pair R+ against O\*.
- **Byte-identity:** with `mode: off`, dev-smoke, dev-cal and dev-smoke-sky equal
  to main (`tools/dev_bench.py`), and #65's cut R equal to flux-gap-65's c1-R
  (gain store, images).

Outcome: **fix** when F1 is "same flags" and F2 is "closed"; **partial** when F1
is "same flags" and F2 is "open"; **null** otherwise. A fix becomes the default
only by owner decision (CARACal parity), because it changes results whenever it is on.

## Amendment 1 (2026-12-07, before any code or run)

F1 compared unlike sets: O-ws's run MS holds the flags of both rounds, and R+'s
side named only round 2. F1 is now cumulative on both sides: the A cells
flagged in R+'s run MS after selfcal and not in the base, against the A cells
flagged in O-ws's run MS and not in the base (`results/flux-gap-65`, run root on
nash). Thresholds unchanged.

## Amendment 2 (2026-12-09, before any code or run of this task)

Settings the frozen text left open, fixed before the code and before any F1
number is seen. No threshold or decision rule changes.

- The pass calls `rang.solver_flags.flag_pass` with `guard` 1 (none) and
  `min_cells` 0, as #58's cell-for-cell reproduction of QuartiCal's
  `mad_flags` did ([solver-flags.md](solver-flags.md) section 5). QuartiCal has
  neither, so the schema has only `mode`, `sigma` and `global_sigma`.
- The statistics chunk is one solution interval (rows of the interval times
  every channel), as #58. O-ws ran layout L1 (`input_ms.time_chunk` = the
  solint, 120 s; `freq_chunk` 0), so QuartiCal's chunk is the same.
- Sp and Sa rounds get no pass: `mode: quartical` is refused unless every
  round's term is Sd (what the note measures). The pass is one call after the
  round's solve, without a re-solve.
- F1 counts (row, channel) cells, a cell being flagged when any correlation is;
  "A cells" are the cells not flagged in the base in any correlation.
- The byte-identity check with `mode: off` uses the dev fixtures
  (`dev-smoke`, `dev-smoke-sky`, `dev-cal`; `tools/dev_bench.py --expect` main)
  and #65's cut run with this branch against flux-gap-65's c1-R (gain stores,
  final images) on nash.

## Measured result (2026-12-09, nash; read once by section 3)

**Status: implemented and measured. Frozen outcome: partial.** F1 is "same
flags" (Jaccard 0.992). F2 is "open" by the letter of the rule: M0 is within
0.005 (1.0006), but `flux.py` reads H2-additive (t_B) by 3.4 µJy against a
null of ±2 µJy. Off by default, byte-identical (below). Not the default: that
is an owner decision (section 3).

**Runs** (nash, shared holds, normal priority, nice 19 / ionice -c3, not
pinned; run root `~/rang-data/outputs/20261209-selfcal-madflags/`, inputs
copied there: #65's base, checked against its manifest; O-ws's run directory,
flux-gap-65's c1-R output, Rf and Xg images; harness and receipts in
`results/selfcal-madflags/`, `runs/`):

| Step | Wall | Peak RSS | Note |
| --- | ---: | ---: | --- |
| venv build from `8f6eaaf6` (shared 8) / base venv `84143ab0` | 408 / 416 s | 1.7 GB | |
| smoke R+ (`rang-smoke-madflags.yaml`, 300 s cut, shared 16) | 378 s | 8.5 GB | pass added 65,709 + 3,545 cells, 27 s per round |
| cut R+ (`rang-cut-madflags.yaml`, 2 rounds, shared 16) | 2,938 s | 30.1 GB | pass 212 s per round; Sd solve incl. pass 614 / 613 s |
| cut R, mode off (#65's `rang-cut.yaml`, shared 16) | 2,354 s | 30.1 GB | byte-identity run |
| F1 (`f1.py`, shared 2) | 70 s | 0.3 GB | |
| #65 scoring (`score_all.sh` cut1 c1-Rp c1-Ows, shared 16) | 1,492 s | 4.9 GB | C1 passes both arms (median rel. 2.2e-8) |

The walls are not timings of the comparison (shared host, not pinned). The
pass costs about 25 % of the run on this cut (2 × 212 s): it reads the
interval's data again and predicts the in-memory model a second time. Folding it
into the solve's last residual sweep is a follow-up (coordinator section).

**Byte-identity (mode off).** Cut R against flux-gap-65's c1-R: both gain
stores (every file, SHA-256) and all 60 FITS files of the round and final
images equal (`runs/res/identity-c1-R.json`). Dev fixtures, base `84143ab0`
(this branch's parent) against this branch (`tools/dev_bench.py --expect`,
shared 8): dev-smoke and dev-smoke-sky equal in every MS column, flag version,
gain table and image; the only `differences` are `image/summary.json` and
`selfcal/summary.json`, whose changed fields are the venv path, the
gemclean build's SHA-256 and gemclean's timing and memory telemetry inside
`image-report.json` (the two arms ran from two venvs). dev-cal: `differences: []`
(calibrate 1,512 s base, 1,447 s branch; single runs, shared host).
Unit tests: `tests/test_selfcal_madflags.py` (hash unchanged at the default,
refusals, planted spikes found with the gains untouched, FLAG written in every
correlation before the apply).

**F1 (oracle check of the flags; `runs/res/f1.json`).** A cells (not flagged
in the base, not a held-out B channel): 170,153,996.

| Arm | A cells flagged by selfcal | Fraction |
| --- | ---: | ---: |
| R+ (rang, `mode: quartical`) | 436,732 | 0.2567 % |
| O-ws (QuartiCal 0.2.7 `mad_flags`) | 435,605 | 0.2560 % |
| both / either | 434,401 / 437,936 | |

**Jaccard 0.992: "same flags".** R+'s pass added 422,854 cells after round 1
and 13,878 after round 2.

**F2 (calibration part; R+ against Rf, both GeMClean; `runs/res/Rp-Rf.json`).**
M0 1.0006, M1 1.0001, Theil-Sen b 0.00006; median ΔF +3.4 µJy against
I_null [−2.0, +2.5] µJy (blank ΔF robust sd 5.1 µJy), largest term t_B
(+1.4 µJy), so `flux.py` reads **H2-additive (t_B)**; rms 79.905 against
79.925 µJy/beam. By the rule F2 is **open**, so the outcome is **partial**.

**F3 (#65's measures, reported; `runs/score/cut1/`, `runs/res/Rp-O.json`).**

| Measure | #65 / flux-gap-65 (R vs O\*) | R+ vs O\* |
| --- | ---: | ---: |
| Q1 E_R / E_O\* (robust F rms) | 1.004 | **0.99994** (7.1323e-5 / 7.1327e-5) |
| Q2 (final image robust rms) | 1.033 | 1.014 (79.91 / 78.82 µJy/beam) |
| Q3 = M0 (median aperture flux, 23 sources) | 1.0375 | 1.0212 (scatter 0.041) |
| M1 model flux | 0.998 | 1.0003 |
| flux.py outcome | H2-additive (t_R) | H1 (ΔF +88 µJy against [−96, +94]) |

**Post hoc (seen after the read; reported only).** Rf is a proxy: R's round-2
CORRECTED_DATA, whose gains were solved without the flags, with O-ws's flags
added only for the final image. R+ is compared more directly with Xg (O-ws's own
round-2 gains and flags, imaged by GeMClean with R's argv): M0 0.99998, M1
1.0001, median ΔF −0.05 µJy against I_null [−1.7, +1.6] µJy, **H1**; rms 79.905
against 79.911 µJy/beam (`runs/res/Rp-Xg.json`). So with the pass, rang's
selfcal gives QuartiCal's flags (0.992) and its calibrated image to within
the blank-position null of a few µJy, closer than Rf did (+0.01 µJy, rms
79.925). F2's 3.4 µJy against Rf is the difference between gains solved with
and without the round-1 flags. What is left of #65's Q3 (1.021) is the imager's
weight-grid padding, which flux-gap-65 follow-up 2 traced to WSClean's
`-padding 1.3` against GeMClean's fixed 1.2 (`gemclean -padding`, now on main).
The base of this branch predates it, so R+ ran at 1.2.
