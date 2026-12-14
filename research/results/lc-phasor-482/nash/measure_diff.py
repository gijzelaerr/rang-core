"""Issue #482 (phasor recurrence): the recurrence against the direct kernel
at kernel level, on the intervals of a real `rang-core lightcurve` run.

Usage: measure_diff.py OUT.json -- <rang-core arguments, e.g. lightcurve MS ...>

Runs the command in this process with `rang.lightcurve.dft` and
`dft_with_groups` wrapped: each interval is evaluated with
`RANG_LIGHTCURVE_METHOD=direct` and with the default (recurrence), and the
float64 results compared before any text is written. For every sum (full
band and channel group, per position) the difference is divided by
A = sum(w |V|) / sum(w), the scale of the frozen tolerance (1e-9). Weight
sums and sample counts must be equal bit for bit. Also counts the
(row, segment, position) triples that take the direct fallback
(|base| x departure above PHASE_SLACK = 1e-11 rad), from the same formulas
as `core/src/lightcurve.rs`."""

import json
import os
import sys

import numpy as np
from rang import core_cli
from rang import lightcurve as lc

C = 299_792_458.0
SEGMENT = 64
PHASE_SLACK = 1e-11
out_path = sys.argv[1]
args = sys.argv[sys.argv.index("--") + 1 :]
plain_dft, plain_groups = lc.dft, lc.dft_with_groups
rec = {
    "intervals": 0,
    "max_ratio_full": 0.0,
    "max_ratio_group": 0.0,
    "max_abs_full_jy": 0.0,
    "max_abs_group_jy": 0.0,
    "max_abs_phase_rad": 0.0,
    "fallback_triples": 0,
    "triples": 0,
    "amplitude_full_jy": [],
    "per_interval_ratio_full": [],
    "identical_sums": 0,
    "sums": 0,
}


def both(call):
    os.environ["RANG_LIGHTCURVE_METHOD"] = "direct"
    direct = call()
    del os.environ["RANG_LIGHTCURVE_METHOD"]
    return direct, call()


def fallbacks(uvw, freq, lm):
    scale = -2.0 * np.pi * freq / C
    nm1 = -(lm**2).sum(1) / (np.sqrt(1.0 - (lm**2).sum(1)) + 1.0)
    base = np.abs(uvw[:, :2] @ lm.T + uvw[:, 2:3] * nm1)  # (row, position)
    rec["max_abs_phase_rad"] = max(
        rec["max_abs_phase_rad"], float(base.max() * np.abs(scale).max())
    )
    for a in range(0, len(scale), SEGMENT):
        seg = scale[a : a + SEGMENT]
        step = (seg[-1] - seg[0]) / (len(seg) - 1) if len(seg) > 1 else 0.0
        departure = np.abs(seg - (seg[0] + np.arange(len(seg)) * step)).max()
        rec["fallback_triples"] += int((~(base * departure <= PHASE_SLACK)).sum())
        rec["triples"] += base.size


def amplitude(vis, weight, groups):
    amp = np.where(weight != 0, weight * np.abs(np.where(weight != 0, vis, 0)), 0.0)
    amp = amp.astype(np.float64).sum(axis=0)
    w = weight.astype(np.float64).sum(axis=0)
    full = amp.sum() / w.sum() if w.sum() > 0 else np.nan
    if groups is None:
        return full, None
    ag, wg = amp.reshape(groups, -1).sum(1), w.reshape(groups, -1).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return full, ag / wg


def note(direct, new, a, key):
    d = np.abs(np.asarray(new) - np.asarray(direct))
    ok = np.isfinite(d)
    assert np.array_equal(np.isnan(new), np.isnan(direct))
    rec["sums"] += int(ok.sum())
    rec["identical_sums"] += int((d[ok] == 0).sum())
    if ok.any():
        rec[f"max_abs_{key}_jy"] = max(rec[f"max_abs_{key}_jy"], float(d[ok].max()))
        ratio = float(np.nanmax((d / a)[ok]))
        rec[f"max_ratio_{key}"] = max(rec[f"max_ratio_{key}"], ratio)
        return ratio
    return 0.0


def dft(uvw, freq, vis, weight, lm):
    (df, dw, dn), (f, w, n) = both(lambda: plain_dft(uvw, freq, vis, weight, lm))
    assert dw.hex() == w.hex() and dn == n
    a, _ = amplitude(np.asarray(vis), np.asarray(weight), None)
    fallbacks(np.asarray(uvw), np.asarray(freq), np.asarray(lm).reshape(-1, 2))
    rec["intervals"] += 1
    rec["amplitude_full_jy"].append(a)
    rec["per_interval_ratio_full"].append(note(df, f, a, "full"))
    return f, w, n


def dft_with_groups(uvw, freq, vis, weight, lm, groups):
    direct, new = both(lambda: plain_groups(uvw, freq, vis, weight, lm, groups))
    (df, dw, dn), (dgf, dgw, dgn) = direct
    (f, w, n), (gf, gw, gn) = new
    assert dw.hex() == w.hex() and dn == n
    assert dgw.tobytes() == gw.tobytes() and dgn.tobytes() == gn.tobytes()
    a, ag = amplitude(np.asarray(vis), np.asarray(weight), groups)
    fallbacks(np.asarray(uvw), np.asarray(freq), np.asarray(lm).reshape(-1, 2))
    rec["intervals"] += 1
    rec["amplitude_full_jy"].append(a)
    rec["per_interval_ratio_full"].append(note(df, f, a, "full"))
    note(dgf, gf, ag[None, :], "group")
    return new


lc.dft, lc.dft_with_groups = dft, dft_with_groups
rc = core_cli.main(args)
rec["rc"] = rc
rec["args"] = args
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(rec, fh, indent=1)
print(json.dumps({k: v for k, v in rec.items() if not isinstance(v, list)}, indent=1))
sys.exit(rc or 0)
