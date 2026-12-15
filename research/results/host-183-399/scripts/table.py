"""Tabulate the #183 occupancy reads: input, D (gate flag section), P (D + known_rfi meerkat_s)."""

import json
import sys

import numpy as np

d = sys.argv[1]
pct = lambda x: "-" if x is None else f"{100 * x:.2f}"
r2 = lambda x: "-" if x is None else f"{x:.2f}"
for B in ("S0", "S1"):
    J = {}
    for a in ("input", "D", "P"):
        with open(f"{d}/{B}-{a}.json") as fh:
            J[a] = json.load(fh)
    print(f"\n## {B} band chans {J['input']['band_chans']} dumps {J['input']['dumps']}")
    print(
        "| bin (m) | in-band input | neigh input | in-band D | neigh D | in-band P | neigh P | dV ratio input | dV ratio D | dV max/neigh D |"
    )
    print("| --- |" + " ---: |" * 9)
    for k in ["all"] + list(J["input"]["by_bin"]):
        i, D, P = (
            J[a]["all"] if k == "all" else J[a]["by_bin"][k]
            for a in ("input", "D", "P")
        )
        print(
            f"| {k} | {pct(i['occ_band'])} | {pct(i['occ_neigh'])} | {pct(D['occ_band'])} | {pct(D['occ_neigh'])} | {pct(P['occ_band'])} | {pct(P['occ_neigh'])} | {r2(i['dv_rms_ratio'])} | {r2(D['dv_rms_ratio'])} | {r2(D['dv_rms_band_max_over_neigh'])} |"
        )
    # outside band: P vs D over the whole sub-band excluding band
    z = {a: np.load(f"{d}/{B}-{a}.npz") for a in ("D", "P")}
    f = z["D"]["f"]
    out = ~((f + 0.1068 > 2483.5) & (f - 0.1068 < 2495.0))
    for a in ("D", "P"):
        T = z[a]["ntot"].sum(0)
        F = z[a]["nflg"].sum(0)
        print(
            f"{a}: outside-band occupancy {100 * F[out].sum() / T[out].sum():.3f} %, whole {100 * F.sum() / T.sum():.3f} %"
        )
    dF = z["P"]["nflg"].sum(0) - z["D"]["nflg"].sum(0)
    print(
        "P-D flagged cells outside band:",
        int(dF[out].sum()),
        " changed channels outside:",
        int((dF[out] != 0).sum()),
    )
    o5 = {a: {x: y for x, y in J[a]["occ_5mhz"]} for a in ("input", "D")}
    top = sorted(o5["D"].items(), key=lambda kv: -kv[1])[:8]
    print(
        "top 5 MHz bins in D (start MHz: D %, input %):",
        ", ".join(f"{x:.0f}: {100 * y:.1f}/{100 * o5['input'][x]:.1f}" for x, y in top),
    )
    print("median 5 MHz bin D %:", f"{100 * np.median(list(o5['D'].values())):.1f}")
