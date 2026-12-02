"""Gsec on J1609+2641 per scan. argv: MS TABLEDIR [scans...] [--noavg] [--maxit N]"""

import sys
import time

import numpy as np
from rang import cal_gain
from rang.formats import caltable

args = sys.argv[1:]
ms, td = args[0], args[1]
noavg = "--noavg" in args
maxit = int(args[args.index("--maxit") + 1]) if "--maxit" in args else 50
scans = [
    a
    for a in args[2:]
    if a.isdigit()
    and not (
        ("--maxit" in args) and a == str(maxit) and args[args.index(a) - 1] == "--maxit"
    )
]
K, B = caltable.read(f"{td}/K"), caltable.read(f"{td}/B")
for sel in (
    [int(s) for s in scans.split(",")]
    if False
    else [[int(x) for x in s.split(",")] for s in scans]
):
    t0 = time.time()
    tab, sol, info = cal_gain.gaincal(
        ms,
        field_id=2,
        solint="inf",
        calmode="ap",
        refant=["m022", "m023", "m024"],
        uvrange=">150",
        gaintable=([] if "--nopre" in args else [K, B]),
        interp=("linear" if "--nopre" in args else ["linear", "linear"]),
        weight_column=None,
        scan=sel,
        average_time=not noavg,
        average_freq=("--nofreq" not in args),
        casa_phase_weights=("--nofreq" not in args),
        max_iterations=maxit,
    )
    g = sol.gains  # time, freq, ant, 2
    print(
        f"scans {sel}: iterations {sol.iterations} converged {sol.converged_fraction} refant_used {sol.refant_used} ({time.time() - t0:.1f} s)"
    )
    for it in range(g.shape[0]):
        fl = sol.flags[it, 0]
        amp = np.abs(g[it, 0])
        print(
            f"  interval {it}: flagged ant(any) {np.flatnonzero(fl.any(-1)).tolist()}"
        )
        print(
            f"   kernel_flags {np.flatnonzero(sol.kernel_flags[it, 0]).tolist()} blperant_bad {np.flatnonzero(~sol.blperant_ok[it, 0]).tolist()}"
        )
        print(
            f"   |g| X median {np.median(amp[:, 0]):.3f} min {amp[:, 0].min():.3f} max {amp[:, 0].max():.3f}; Y median {np.median(amp[:, 1]):.3f} min {amp[:, 1].min():.3f} max {amp[:, 1].max():.3f}"
        )
        snr = sol.snr[it, 0]
        print(
            f"   snr X median {np.median(snr[:, 0]):.1f} min {snr[:, 0].min():.2f}; Y median {np.median(snr[:, 1]):.1f} min {snr[:, 1].min():.2f}"
        )
        np.save(
            f"gains-{'-'.join(map(str, sel))}-{it}{'-noavg' if noavg else ''}.npy",
            g[it, 0],
        )
