# SPDX-License-Identifier: MIT
"""Wrap cal_pol._df_finish to print the gauge, npar and SNR of a Df solve,
then run `rang-core` (research/df-gauge.md):
    python df_debug.py calibrate CONFIG MS --run-dir RUN"""
import sys
import numpy as np
from rang import cal_pol

orig = cal_pol._df_finish

def finish(raw, settings, refants, order, degenerate, minsnr, minblperant):
    f0 = raw["flags"]
    print("Df debug: input flags", f0.shape, "flagged frac", float(f0.mean()),
          "neq", np.percentile(raw["neq"], [0, 50, 100]).tolist(),
          "npar", np.percentile(raw["npar"], [0, 50, 100]).tolist(),
          "chi2", np.nanpercentile(raw["chi2"], [0, 50, 100]).tolist(),
          "degenerate", degenerate, "minsnr", minsnr, flush=True)
    sol = orig(raw, settings, refants, order, degenerate, minsnr, minblperant)
    s = sol.snr[~f0]
    print("Df debug: snr of unflagged", np.percentile(s, [0, 10, 50, 90, 100]).tolist() if s.size else None,
          "err finite", float(np.isfinite(sol.err).mean()), "out flagged", float(sol.flags.mean()), flush=True)
    return sol

cal_pol._df_finish = finish
from rang.core_cli import main
sys.exit(main(sys.argv[1:]))
