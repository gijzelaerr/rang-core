# R3 pre-check (caracal-compare-430, 2026-12-18): deep copies of m000's cross baselines.
#  r3.ms: R3 (1752217944) fields J0408-6545 and J0521+1638, FLAG as converted. J0521 is kept
#         only so that J0408's three scans stay separate field blocks, as in a real cal MS.
#  r2.ms: R2's K cal MS, field J1939-6342, FLAG reset to K's saved mypipelinerun_flag_before,
#         to replay the flag worker and compare with K's saved mypipelinerun_flag_after.
# usage: python make_copies.py R3_MS R2_CAL_MS OUTDIR
import sys

import casacore.tables as T
import numpy as np

r3, r2, out = sys.argv[1:4]


def m000(ms):
    return list(T.table(ms + "/ANTENNA", ack=False).getcol("NAME")).index("m000")


def fid(ms, name):
    return list(T.table(ms + "/FIELD", ack=False).getcol("NAME")).index(name)


def copy(ms, fields, dest):
    a = m000(ms)
    t = T.table(ms, ack=False)
    q = t.query(
        f"FIELD_ID in [{','.join(str(f) for f in fields)}] && ANTENNA1!=ANTENNA2"
        f" && (ANTENNA1=={a} || ANTENNA2=={a})"
    )
    rows = q.rownumbers()
    q.copy(dest, deep=True)
    c = T.table(dest, ack=False)
    print(
        dest, "rows", c.nrows(), "plain", c.info()["type"], "m000 index", a, flush=True
    )
    return np.asarray(rows)


copy(r3, [fid(r3, "J0408-6545"), fid(r3, "J0521+1638")], out + "/r3.ms")
rows = copy(r2, [fid(r2, "J1939-6342")], out + "/r2.ms")
v = T.table(r2 + ".flagversions/flags.mypipelinerun_flag_before", ack=False)
lo, hi = rows[0], rows[-1] + 1
f = v.getcol("FLAG", startrow=lo, nrow=hi - lo)[rows - lo]
fr = v.getcol("FLAG_ROW", startrow=lo, nrow=hi - lo)[rows - lo]
c = T.table(out + "/r2.ms", readonly=False, ack=False)
c.putcol("FLAG", f)
c.putcol("FLAG_ROW", fr)
c.close()
np.save(out + "/r2_rows.npy", rows)
print("r2 FLAG set from flag_before, share", round(float(f.mean()), 4), flush=True)
