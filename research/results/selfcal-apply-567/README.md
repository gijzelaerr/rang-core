# `#567`: zero-copy `slice(None)` views and 1-D bad-gain broadcast in `cal_selfcal.apply`

## Root causes

1. **Per-chunk 1-D fancy-index copies on fully-selected chunks (`python/rang/cal_selfcal.py:700-758`):**
   - `cal_selfcal.apply` set `sel = np.flatnonzero(rb >= 0)` (`np.arange(n)` on
     every target chunk of a single-target MeerKAT MS).
   - With `write_output=True`, integer fancy indexing (`data[sel]`, `flag[sel]`,
     `out = got; out[sel] = got`, `new = flag.copy()`, `gflag | flag[sel]`,
     `new[sel] = ...`, `flag[sel].sum()`, `new[sel].sum()`) allocated and
     copied full `(n, nchan, 4)` visibility and flag buffers **8 times per
     chunk** (~2.3 GiB of redundant NumPy copies per 65,536-row × 4,096-channel
     chunk on every selfcal round), including copying `got` onto itself via
     `out[sel] = got` even though `out` was already `got`.
   - With `write_output=False` (`selfcal.apply_in_imager: true`), `flag[sel]`
     and `new[sel]` similarly copied `(n, nchan, 4)` flag buffers 4 times per
     chunk.

2. **2-D `(row, chan)` fancy-index bad-gain lookup on full-band `Sp`/`Sa` (`python/rang/cal_selfcal.py:722-726`):**
   - `write_output=False` evaluated `bad[t[:, None], fb[None, :], a1[:, None]]`
     and `bad[t[:, None], fb[None, :], a2[:, None]]` across all `(n, nchan)`
     cells even when `bad.shape[1] == 1` (`nfreq == 1`, the default for `Sp`
     and `Sa`), where `(bad[t, 0, a1] | bad[t, 0, a2])[:, None]` is a single
     1-D `(n, 1)` lookup broadcast over channels.

## Fix & Verification

- When `len(sel) == n`, `cal_selfcal.apply` uses `rows = slice(None)` views,
  writes `out = got` directly without `out[sel] = got`, forms `new` in one
  pass without `flag.copy()` / `new[sel] = ...`, and uses a 1-D `(n, 1)`
  broadcast when `bad.shape[1] == 1`.
- `tests/test_selfcal_apply_567.py` checks exact bit-for-bit equality of every
  MS column and summary against verbatim pre-`#567` `cal_selfcal.apply` across
  `write_output=True/False`, `nfreq == 1` and `nfreq > 1`, full and partial /
  empty chunks, and `copy_to="CORRECTED_1GC"`, and asserts `id(values) == id(got)`
  at `WriteBack.write`.
- `python tools/output_hash_gate.py`: all 8 gated stages PASS byte for byte.
