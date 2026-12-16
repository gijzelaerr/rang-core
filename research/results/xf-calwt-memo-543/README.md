# xf-calwt-memo-543: evaluate `calwt` weight factors once per unique field `TIME`

Branch `xf-calwt-memo-543`, 2026-12-16, host glacier. Issue #543, from the
Wave 5 audit (`outputs/agent-mail/from-antigravity.md`, 2026-12-16T10:43,
item 3). An engineering change that must not alter results: validated by
byte-identity against the per-block reference path and by the gain-hash and
output-hash gates (`tools/check_all.py --quick`), with host timing left to
the coordinator on the shared lock.

## Root cause confirmed in the code (`main` 01c4cadb)

1. **`_PolField.calwt_factor` (`python/rang/cal_pol.py`, `calibrate.xf_calwt`,
   default `true` since #458).** `_PolField.prepare(pos, c, chans=chans)` runs
   once per read block under `calibrate.average_time` (`_load_averaged` and
   `_load_averaged_sliced`) and once per channel chunk plus every
   `whole_row_weights` block without `average_time`. Each `prepare` call ran
   `self.calwt_factor(m["TIME"][pos], a1, a2)`, which called `cal_apply.apply`
   across `(len(ut_block) * nant, len(self.freq), 4)` — always the **entire
   band** — and averaged `|J|^2` over channels in `complex128`, even though
   the per-`(TIME, antenna, hand)` amplitude depends only on the field's
   unique timestamps `TIME` and pre-applied tables, never on the read block,
   baseline pair, or channel slice.
2. **`cal_gain.calwt_factor` (`python/rang/cal_gain.py` and `cal_pol.py`,
   `solve_calwt` for `k_calwt`, `g_calwt`, `gpol_calwt`, `kcross_calwt`,
   `df_calwt`).** The same per-block repetition held in `_Field.prepare` and
   `_PolField.prepare`: every read block, replay pass, channel chunk, and
   `Df` gauge pass re-packed all pre-applied tables (`cal_apply.pack`) and
   called `cal_apply.calwt_scale`, which rebuilt `series(t, a)` across every
   antenna and bandpass channel on each call.

Counted on the 4-antenna, 120-row, 16-channel calibrator MS (`calibrator_ms`,
`tests/test_calwt_memo_543.py`) before and after the change:

| Solve path | Kernel called for `calwt` | Calls on `main` | Calls on branch |
| --- | --- | ---: | ---: |
| `Xf`, whole field (`calwt=True`) | `cal_apply.apply` | 1 | 1 |
| `Xf`, channel-chunked (`calwt=True`) | `cal_apply.apply` | 34 | 1 |
| `Xf`, `average_time` + channel-chunked (`calwt=True`) | `cal_apply.apply` | 180 | 1 |
| `G`, chunked (`solve_calwt=True`, 2 replay passes) | `cal_apply.calwt_scale` | 10 | 1 |
| `G`, `average_time` + chunked (`solve_calwt=True`) | `cal_apply.calwt_scale` | 40 | 1 |
| `K`, `average_time` + chunked (`solve_calwt=True`) | `cal_apply.calwt_scale` | 40 | 1 |
| `KCROSS`, `average_time` + chunked (`solve_calwt=True`) | `cal_apply.calwt_scale` | 40 | 1 |
| `Df`, `average_time` + channel-chunked (`solve_calwt=True`) | `cal_apply.calwt_scale` | 180 | 1 |

## The change

- `python/rang/cal_pol.py` (`_PolField`): `calwt_factor` lazily evaluates
  `_calwt_amp` once over `ut_all = np.unique(self.meta["TIME"])` (`(len(ut),
  nant, 2)` float64) and looks up each block's timestamps by
  `np.searchsorted(ut_all, t)`, falling back to `_calwt_amp` only when given
  timestamps outside `self.meta["TIME"]`. The un-memoised implementation stays
  as `_PolField._calwt_factor_uncached` for the bit-identity tests.
- `python/rang/cal_gain.py` (`_Field`, `_calwt_time_table`,
  `_calwt_from_memo`) and `python/rang/cal_pol.py` (`_PolField._solve_calwt_rows`):
  `solve_calwt` evaluates `cal_gain.calwt_factor` once over `(ut, nant)` paired
  against an unpopulated reference antenna index `ref >= nant` (where
  `wt_scale == 1.0`, so `sp[h] * 1.0 == sp[h]` bit for bit in IEEE-754) and
  forms each block's four correlation products `sp[h1] * sq[h2]` by the exact
  four `float64` multiplications of `apply::calwt_scale`. Memory per field is
  `16 * len(ut) * nant` bytes (~48 kB for 64 antennas x 48 timestamps).

Nothing alters the floating-point operation sequence of any cell, so every
weight, row weight, and solved table is byte-identical.

## Bit-identity and verification

- `tests/test_calwt_memo_543.py`:
  - `test_polfield_and_field_factors_are_bit_identical_on_subsets`: compares
    `_PolField.calwt_factor` against `_calwt_factor_uncached` and
    `_solve_calwt_rows` against per-block `cal_gain.calwt_factor` with
    `np.array_equal` across empty, single-row, block, reversed, whole-field,
    and out-of-field timestamp slices on time-varying `G` (`solint='int'`) and
    channel-flagged `B`.
  - `test_solves_and_written_tables_are_byte_identical_and_evaluate_once`:
    asserts 1 kernel call per solve (`34 -> 1`, `180 -> 1`, `10 -> 1`,
    `40 -> 1`) and byte-for-byte SHA-256 identity of every written file of
    the solved `Xf`, `G`, `K`, `KCROSS`, and `Df` calibration tables against
    the un-memoised reference path.
  - `test_teeth_perturbing_memoised_scale_moves_xf_and_g`: confirms a single
    perturbed timestamp scale changes the solved `Xf` and `G` tables.
- Local sandbox check (`tools/prepush_check.py`; `root-fmt`, `core-fmt`,
  `ext-fmt`, `ruff`, `ruff-format`, `diff-check`, `root-build`, `root-test`
  23/23, `root-clippy`, `core-build`, `core-test` 489/489, `core-clippy`,
  `ext-build`, `ext-clippy`; 3,212 pytest tests passing — the only 7 failures
  are MSYS `bash.exe` `0xC0000142` sandbox blocks in `test_heavy_lock_msys.py`
  and `test_agent_bench.py`; `output_hash_gate.py` PASS across all 8 stages
  with unchanged references). `gain_hash_gate.py` (archived WSL inputs outside
  the sandbox) and host timing are left to the coordinator's full merge check
  on the shared lock.
