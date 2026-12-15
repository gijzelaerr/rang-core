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
- `scripts/cases532.sh`: the glacier re-run of section 12.4, still to run.
