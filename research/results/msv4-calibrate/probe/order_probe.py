# SPDX-License-Identifier: MIT
import sys, numpy as np

sys.path.insert(
    0, "C:/Users/gijsm/Worktrees/rang/msv4-stages/research/results/msv4-interop"
)
import msv4_interop as h, msv4_m3m2 as m3
from rang import msv4

OLD = "D:/rang/outputs/msv4-20261116"
cases = {
    "c5": f"{OLD}/fixture/outer_scans/1672727931_sdp_l0_scan_9.ms",
    "c11": f"{OLD}/ms/c11-corrected-model.ms",
    "c13": f"{OLD}/ms/c13-no-spectrum-weights.ms",
}
for case, ms in cases.items():
    ref = h._ms_reference(ms)
    for arm in ("xradio", "xms-auto"):
        ps = msv4.open_processing_set(f"{OLD}/ps/{arm}/{case}.ps.zarr")
        part = ps.partition(ps.names[0])
        rows = part.rows()
        msrows, pick, chan, fb, fails = m3._pick(part, rows, ref, 0)
        print(
            case,
            arm,
            "msrows",
            len(msrows),
            "store rows",
            len(rows["TIME"]),
            "unmapped",
            int((pick < 0).sum()),
            "fallback",
            fb,
        )
        t_ms = ref["TIME"][msrows]
        t_st = rows["TIME"]
        print(
            "  time equal under mapping:",
            bool(np.array_equal(t_ms, t_st[pick])),
            "max |dt|",
            float(np.max(np.abs(t_ms - t_st[pick]))),
        )
        # within-time order of the MS: is pick monotone within each time?
        order_ms = np.argsort(t_ms, kind="stable")
        p = pick[order_ms]
        order_st = np.argsort(t_st, kind="stable")
        print(
            "  stable-by-time MS order == stable-by-time store order:",
            bool(np.array_equal(p, order_st)),
        )
        a1 = np.asarray(ref["ANTENNA1"])[msrows]
        a2 = np.asarray(ref["ANTENNA2"])[msrows]
        first = msrows[t_ms == t_ms.min()]
        print(
            "  MS first-time baselines (a1,a2) first 8:",
            list(
                zip(
                    ref["ANTENNA1"][first][:8].tolist(),
                    ref["ANTENNA2"][first][:8].tolist(),
                )
            ),
        )
        s = np.flatnonzero(t_st == t_st.min())
        print(
            "  store first-time baselines first 8:",
            list(
                zip(rows["ANTENNA1"][s][:8].tolist(), rows["ANTENNA2"][s][:8].tolist())
            ),
            "names equal",
            part.antenna_names == ref["names"],
        )
        # MS sorted by (time, a1, a2)?
        lex = np.lexsort((a2, a1, t_ms))
        print(
            "  MS is (time,a1,a2) sorted:",
            bool(np.array_equal(lex, np.arange(len(lex)))),
            " MS time-major:",
            bool(np.all(np.diff(t_ms) >= 0)),
        )
        sa1, sa2 = rows["ANTENNA1"], rows["ANTENNA2"]
        lex2 = np.lexsort((sa2, sa1, t_st))
        print(
            "  store is (time,a1,a2) sorted:",
            bool(np.array_equal(lex2, np.arange(len(lex2)))),
        )
