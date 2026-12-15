# gemclean-mem-532

Issue #532, research/gemclean-memlimit.md section 12: the refit of GeMClean's
memory estimate and its thread term (16 to 8 MiB per thread above 8).

- `scripts/refit532.py`: gate Q re-read on #528's archived glacier reports
  (`../gemclean-mem-528/reports/`) with four arms (shipped, refit only, thread
  term only, proposed). No new run. Writes `gate532.md` and `gate532.json`.
- `scripts/cases532.sh`: the glacier checks of section 12.4, still to run.
