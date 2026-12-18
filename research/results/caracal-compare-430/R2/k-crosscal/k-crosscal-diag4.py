# Read-only (caracal-compare-430, 2026-12-18): how close the flag worker's fixed, data-independent
# steps bring each m000 baseline to tfcrop's growfreq-80 rule. For one field of an MS: input flags
# (FLAG, or a saved flag version), CARACal 1.2.2's shipped flag_spw ranges and its static mask
# (meerkat.rfimask.npy, projected uv distance 0-1,000 m), per m000 baseline: flagged channel share
# and share of integrations with more than 80 % of channels flagged (any correlation).
# usage: python k-crosscal-diag4.py MS FIELD MASK_NPY OUT_JSON [FLAGVERSION]
import json
import sys

import casacore.tables as T
import numpy as np

SPW = [(856e6, 880e6), (1658e6, 1800e6), (1419.8e6, 1421.3e6)]


def static_sets(ms, mask_npy):
    sw = T.table(ms + "/SPECTRAL_WINDOW", ack=False)
    f, w = sw.getcol("CHAN_FREQ")[0], np.abs(sw.getcol("CHAN_WIDTH")[0])
    spw_c = np.zeros(len(f), bool)
    spw_o = np.zeros(len(f), bool)
    for a, b in SPW:
        spw_c |= (f >= a) & (f <= b)
        spw_o |= (f + w / 2 > a) & (f - w / 2 < b)
    m = np.load(mask_npy, allow_pickle=True)
    # CARACal's file: row 0 holds the mask (13,600 of 32,768 true), row 1 the frequencies
    mk = m["mask"][0] if m.ndim == 2 else m["mask"]
    fc = m["chans"][1] if m.ndim == 2 else m["chans"]
    mf = fc[mk]
    mask_o = np.array(
        [np.any((mf >= x - y / 2) & (mf < x + y / 2)) for x, y in zip(f, w)]
    )
    mask_c = mk[np.clip(np.searchsorted(fc, f), 0, len(fc) - 1)]
    return {
        "spw_centre": spw_c,
        "spw_overlap": spw_o,
        "mask_overlap": mask_o,
        "mask_centre": mask_c,
    }


def contrib(ms, field, mask_npy, version=None, extra=None):
    """extra: optional dict name -> flag cube (rows of the selection, chan) of later steps."""
    t = T.table(ms, ack=False)
    names = list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME"))
    fn = list(T.table(ms + "/FIELD", ack=False).getcol("NAME"))
    fid, a1, a2 = t.getcol("FIELD_ID"), t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
    sel = np.where((fid == fn.index(field)) & (a1 != a2) & ((a1 == 0) | (a2 == 0)))[0]
    src = (
        t
        if version is None
        else T.table(ms + ".flagversions/flags." + version, ack=False)
    )
    F = np.stack(
        [src.getcol("FLAG", startrow=int(r), nrow=1)[0].any(axis=1) for r in sel]
    )
    uvw = np.stack([t.getcol("UVW", startrow=int(r), nrow=1)[0] for r in sel])
    uvd = np.hypot(uvw[:, 0], uvw[:, 1])
    oth = np.where(a1[sel] == 0, a2[sel], a1[sel])
    S = static_sets(ms, mask_npy)
    counts = {k: int(v.sum()) for k, v in S.items()}
    # rules identified on R2's cal MS against K's logs: flag_spw 95 channels (9.27734 %) is the
    # channel-centre rule, the mask's 443 channels the overlap rule
    spw, msk = S["spw_centre"], S["mask_overlap"]
    short_row = uvd < 1000.0
    steps = {"input": F}
    steps["input+spw"] = F | spw[None, :]
    steps["input+spw+mask"] = steps["input+spw"] | (msk[None, :] & short_row[:, None])
    if extra:
        steps.update(extra)
    per = {}
    for i in sorted(set(oth.tolist())):
        k = oth == i
        per[names[i]] = {
            "uvdist_median_m": round(float(np.median(uvd[k])), 1),
            "short_row_share": round(float(short_row[k].mean()), 3),
        }
        for s, G in steps.items():
            fr = G[k].mean(axis=1)
            per[names[i]][s] = [
                round(float(fr.mean()), 3),
                round(float((fr > 0.8).mean()), 3),
            ]
    return {
        "ms": ms,
        "field": field,
        "version": version,
        "rows": len(sel),
        "channel_counts": counts,
        "spw_chans": int(spw.sum()),
        "mask_chans": int(msk.sum()),
        "per_ant": per,
    }, sel


if __name__ == "__main__":
    ms, field, mask_npy, out = sys.argv[1:5]
    ver = sys.argv[5] if len(sys.argv) > 5 else None
    r, _ = contrib(ms, field, mask_npy, ver)
    print("rows", r["rows"], "channel counts", r["channel_counts"], flush=True)
    print("per m000 baseline: [flagged share, share of integrations >80 %] per step")
    for a, v in r["per_ant"].items():
        print(" ", a, v)
    with open(out, "w") as fh:
        json.dump(r, fh)
