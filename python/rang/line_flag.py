# SPDX-License-Identifier: MIT
"""Steps L1 and L2 (#196): line-safe flagging in the flag stage
(research/spectral-line-scope.md section 3, research/l1-line-gate.md).

Line surveys (Fornax, MHONGOOSE) never let SumThreshold judge channels with
line emission: they flag on the line-free channels and extend those flags
across the line, and they flag Galactic HI on the calibrators before the
bandpass. `flag.line_safe` does both, off by default:

- `protect`: channel ranges (CASA-style, `1419.8~1421.3MHz` or `100~200`)
  where the strategy may not add or remove a flag: after the strategy, the
  protected channels get back the flags they had before it. Then, per row
  and correlation, when more than `growfreq` per cent of the unprotected
  channels are flagged, the protected channels are flagged too (CASA
  `flagdata(mode='extend', growfreq=...)` restricted to them).
- `galactic_hi: calibrators`: every channel that overlaps 1419.8-1421.3 MHz
  (topocentric, as the scope note and oxkat give it) is flagged on the
  calibrator fields (fcal, bpcal, gcal, xcal) before the strategy, so that
  the strategy and the bandpass see Galactic HI as flagged.
"""

import numpy as np

from . import core_chunks, line_fit

# The Galactic HI band flagged on calibrators, in Hz (scope note row L1).
GALACTIC_HI_HZ = (1419.8e6, 1421.3e6)


def overlap_channels(freq_hz, width_hz, lo_hz, hi_hz):
    """Channels whose extent (centre ± |width|/2) overlaps [lo, hi]."""
    freq = np.asarray(freq_hz, float)
    half = np.abs(np.asarray(width_hz, float)) / 2
    return (freq + half >= lo_hz) & (freq - half <= hi_hz)


def protected_channels(ranges, freq_hz):
    """The channel mask of the `protect` ranges (a list of CASA-style
    selections, OR-ed); all False for an empty list."""
    mask = np.zeros(len(freq_hz), bool)
    for text in ranges:
        if not str(text).strip():
            raise ValueError("flag.line_safe.protect: an empty range")
        mask |= line_fit.channel_selection(text, freq_hz)
    return mask


def protect_and_extend(flag, before, protect, growfreq):
    """`flag` (rows, chans, corrs) from the strategy, `before` the FLAG it
    started from. Returns the flags with the protected channels put back to
    `before` and extended over them where more than `growfreq` per cent of
    the unprotected channels are flagged, and the counts: `restored` (cells
    of the protected channels the strategy had changed), `extended` (cells
    flagged by the extension)."""
    flag = np.array(flag, bool, copy=True)
    before = np.asarray(before, bool)
    protect = np.asarray(protect, bool)
    if not protect.any():
        return flag, {"restored": 0, "extended": 0}
    restored = int((flag[:, protect] != before[:, protect]).sum())
    flag[:, protect] = before[:, protect]
    free = ~protect
    if not free.any():
        return flag, {"restored": restored, "extended": 0}
    fraction = flag[:, free].mean(axis=1)  # (rows, corrs)
    grow = fraction * 100.0 > growfreq
    sub = flag[:, protect]
    was = int(sub.sum())
    sub |= grow[:, None, :]
    flag[:, protect] = sub
    return flag, {"restored": restored, "extended": int(sub.sum()) - was}


def flag_channels_pass(w, rows, channels, chunk_rows):
    """OR `channels` into FLAG on `rows` (ascending MS rows) through the
    write-back session `w`. Returns the cells added."""
    added = 0
    if not np.asarray(channels).any():
        return 0
    for start, n in core_chunks.runs(np.asarray(rows, np.int64)):
        for s0 in range(start, start + n, max(1, chunk_rows)):
            k = min(chunk_rows, start + n - s0)
            flag = w.read("FLAG", s0, k)
            before = int(flag.sum())
            flag[:, channels] = True
            added += int(flag.sum()) - before
            w.write_flags(s0, flag)
    return added
