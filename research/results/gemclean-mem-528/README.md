# gemclean-mem-528: gate Q for issue #528 (glacier, 2026-12-15)

The measurement for section 11.1 of [../../gemclean-memlimit.md](../../gemclean-memlimit.md). Two arms:
`after` is branch psf-mem-528 at d6519c0f, and `before` is main 7117cca1. Each arm has its own worktree,
venv and release extension. The input is the rebuilt `cal2.ms` (branch `cal2-rebuild`); its 65 files
match `cal2-rebuild.sha256` (`logs/hashcheck.txt`).

- `gate.md`: the gate table. `fit.json`: the refit per fit case, and every row's inputs, E and M.
- `reports/<arm>-<case>-report.json` and `-peak.json`: GeMClean's image reports and the psutil peaks.
  `logs/<arm>-<case>-gemclean.log`: the logs.
  `F1j16-lim8` is F1 at 16 threads with `-memory-limit 8`; both arms refused it with exit 2.
- `scripts/run.sh` and `scripts/cases.sh`: the driver, adapted from `../gemclean-memlimit/scripts/`.
  `scripts/fit528.py` does the refit, the code check and the table: `fit528.py OUT_ROOT RESULT_DIR`.
  `scripts/peak.py` is unchanged.
- `holdout.json` and `expand.json`: the pilots' preparation records.
  The run root `D:/rang/outputs/20261215-psf-mem-528` was deleted after the hand-back.
