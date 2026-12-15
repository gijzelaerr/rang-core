# gemclean-mem-532

Issue #532, research/gemclean-memlimit.md section 12. The cause of the cleaning
phase's disagreement: since #500 the residual passes hold two w-planes' grids,
but the memory estimate's `grid_n` counted the whole plane group. Fixed in the
estimate; the constants and the thread term are unchanged.

- `scripts/refit532.py`: gate Q re-read on #528's archived glacier reports with
  the held `grid_n` (V3 and V5 inferred), with a refit on it for the record
  only. No new run. Writes `gate532.md` and `gate532.json`.
- `scripts/threads532.py`, `threads/`, `threads.md`: heap growth with the
  thread count at 1024², 2048² and 4096² on the simulated MS (cloud container).
- `scripts/cases532.sh`: the glacier re-run of section 12.4 (branch at f841ad16), run
  2026-12-15 (section 12.5). `scripts/cases532-main.sh`: the same ten cases on main
  b9612fc8, the reference arm for the FITS (only W and O differ), since #528's
  FITS were deleted. `scripts/gate532_glacier.py BRANCH_ROOT MAIN_ROOT RESULT_DIR`
  reads both: `gate-glacier.md` and `gate-glacier.json` (E, M, grid_n, phase,
  FITS SHA-256 per arm).
- `reports/<arm>-<case>-report.json` and `-peak.json`, `logs/<arm>-<case>-gemclean.log`
  (arm `branch` or `main`); `logs/cases.log`, `logs/cases-main.log`.
- Input: `cal2.ms` scp'd from nash (`~/rang-data/outputs/20261215-cal2-rebuild/`),
  65/65 files match `../cal2-rebuild/cal2-rebuild.sha256` (`logs/hashcheck.txt`).
  Pilots built with run.sh's `base` and `prepare D` steps (`logs/prepare.log`)
  at the path the script reads; `expand.json` and `holdout.json` equal #528's
  but for `seconds`. All run roots on D: were deleted after the hand-back.
