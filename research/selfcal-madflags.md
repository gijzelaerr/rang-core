# Residual mad-flags in selfcal: CARACal's madmax for rang's Sd rounds (selfcal-madflags)

Follow-up 1 of [flux-gap-65.md](flux-gap-65.md), 2026-12-07. **Status: proposed,
frozen; nothing implemented or run.** Later changes are dated amendments.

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
  `mad_flags` did ([solver-flags.md](solver-flags.md) section 3.5). QuartiCal has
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
