# SPDX-License-Identifier: MIT
"""Issue #527: the merged branch-jump check and `branch: continuous` on the
reporter's Xf tables (table-only; no visibilities). Reads each block's
Xf with rang.formats.caltable, runs rang.cal_pol.continuous_branch exactly as
rang.cal_pol.xf does after its solve (x, ok = ~FLAG, err = PARAMERR), and
writes per-channel phase, SNR and verdicts to <full.json> (kept outside the
repository: it is the reporter's table) and the verdicts, the steps over
90 deg and 8 MHz circular-mean phases to <summary.json>.

Usage: python -I tables527.py <bundle dir> <full.json> <summary.json>
"""

import itertools
import json
import sys
from pathlib import Path

import numpy as np
from rang import cal_pol
from rang.formats import caltable

BLOCKS = ["1674958555", "1696384274", "1697172839", "1698562253", "1700804152"]


def stack(t, name):
    return np.stack([np.asarray(c) for c in t.main[name]])


def circ_bins(freq, ph, ok, w_mhz=8.0):
    """Circular mean phase (deg) and channel count in w_mhz bins."""
    lo = np.floor(freq.min() / 1e6 / w_mhz) * w_mhz
    edges = np.arange(lo, freq.max() / 1e6 + w_mhz, w_mhz)
    out = []
    for a, b in itertools.pairwise(edges):
        m = ok & (freq / 1e6 >= a) & (freq / 1e6 < b)
        if m.sum() == 0:
            continue
        z = np.exp(1j * np.deg2rad(ph[m])).mean()
        out.append([round(a + w_mhz / 2, 1), round(float(np.degrees(np.angle(z))), 1),
                    round(float(abs(z)), 3), int(m.sum())])  # fmt: skip
    return out


def block(path):
    t = caltable.read(path)
    p = t.params[:, :, 0]
    if not np.allclose(p, p[:1]):
        raise ValueError("Xf rows differ across antennas")
    x = p[:1].astype(np.complex128)
    ok = ~t.flags[:1, :, 0]
    err = stack(t, "PARAMERR")[:1, :, 0].astype(float)
    snr = t.snr[:1, :, 0].astype(float)
    freq = t.solution_frequencies(0)
    # The merged check, as rang.cal_pol.xf runs it after the solve.
    moved, flipped = cal_pol.continuous_branch(x, ok, err)
    s = 1.0 / np.where(err > 0, err, 1.0)
    sure = flipped & ((err <= 0) | (s >= cal_pol.BRANCH_MIN_SNR))
    ph = np.degrees(np.angle(x[0]))
    ph_c = np.degrees(np.angle(moved[0]))
    good = ok[0]
    # Channel-to-channel phase steps over 90 deg between neighbouring kept channels.
    idx = np.flatnonzero(good)
    d = np.degrees(np.angle(x[0, idx[1:]] * np.conj(x[0, idx[:-1]])))
    steps = [
        {"mhz": round(float(freq[idx[k + 1]]) / 1e6, 3), "chan": int(idx[k + 1]),
         "step_deg": round(float(d[k]), 1), "snr_before": round(float(snr[0, idx[k]]), 2),
         "snr_after": round(float(snr[0, idx[k + 1]]), 2)}
        for k in np.flatnonzero(np.abs(d) > 90)
    ]  # fmt: skip
    return {
        "time": float(t.main["TIME"][0]),
        "interval_s": float(t.main["INTERVAL"][0]),
        "field": str(t.subtables["FIELD"]["NAME"][int(t.main["FIELD_ID"][0])]),
        "casa_version_keyword": t.keywords.get("CASA_Version"),
        "nchan": len(freq),
        "chan_width_hz": float(freq[1] - freq[0]),
        "flagged": int((~good).sum()),
        "freq_mhz": (freq / 1e6).round(4).tolist(),
        "ok": good.tolist(),
        "phase_deg": ph.round(3).tolist(),
        "phase_continuous_deg": ph_c.round(3).tolist(),
        "snr": snr[0].round(3).tolist(),
        "check": {
            "branch_jumps": cal_pol.branch_ranges(sure, freq),
            "warned_channels": int(sure.sum()),
            "moved_channels": int(flipped.sum()),
            "moved_low_snr": int((flipped & ~sure).sum()),
            "moved_ranges": cal_pol.branch_ranges(flipped, freq),
        },
        "steps_over_90": steps,
        "bins8_stored": circ_bins(freq, ph, good),
        "bins8_continuous": circ_bins(freq, ph_c, good),
    }


PER_CHANNEL = ("freq_mhz", "ok", "phase_deg", "phase_continuous_deg", "snr")


def main(root, out, summary):
    res = {b: block(Path(root) / b / "Xf") for b in BLOCKS}
    Path(out).write_text(json.dumps(res, indent=1))
    short = {
        b: {k: v for k, v in r.items() if k not in PER_CHANNEL} for b, r in res.items()
    }
    Path(summary).write_text(json.dumps(short, indent=1))
    for b, r in res.items():
        c = r["check"]
        print(f"== {b} {r['field']} nchan {r['nchan']} flagged {r['flagged']} "
              f"interval {r['interval_s']:.0f}s")  # fmt: skip
        print("  warned", c["warned_channels"], "moved", c["moved_channels"],
              "(low SNR", c["moved_low_snr"], ")")  # fmt: skip
        for rr in c["branch_jumps"][:10]:
            print("   jump", rr)
        print("  steps>90:", len(r["steps_over_90"]))
        for s in r["steps_over_90"][:12]:
            print("   ", s)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
