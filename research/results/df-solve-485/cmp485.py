"""Compare two b485.py runs against the frozen tolerance
(research/results/df-solve-485): var_re / var_im per element
|new - old| <= 1e-12 |old| with exact zeros kept, and, after
`rang.cal_pol._df_finish`'s error and SNR lines (minsnr 3), err within
1e-12 relative and the SNR flags equal.

    python cmp485.py OLD.npz NEW.npz
"""

import sys

import numpy as np

old, new = np.load(sys.argv[1]), np.load(sys.argv[2])


def rel(a, b, name):
    z = a == 0
    assert np.array_equal(b[z], a[z]), f"{name}: an exact zero changed"
    r = np.abs(b[~z] - a[~z]) / np.abs(a[~z])
    m = float(r.max()) if r.size else 0.0
    print(
        f"{name}: {(~z).sum()} nonzero, max rel {m:.3e}, "
        f"bit-equal {np.mean(a == b):.4f}, within 1e-12: {m <= 1e-12}"
    )
    return m <= 1e-12


ok = True
for k in ("chi2", "neq", "npar", "flags"):
    same = np.array_equal(old[k], new[k])
    print(f"{k}: bit-identical {same}")
    ok &= same
ok &= rel(old["vr"], new["vr"], "var_re")
ok &= rel(old["vi"], new["vi"], "var_im")


def finish(f, minsnr=3.0):
    nchan = len(f["chi2"])
    red = f["chi2"] / np.maximum(f["neq"] - f["npar"], 1)
    vr = f["vr"].reshape(nchan, -1)
    vi = f["vi"].reshape(nchan, -1)
    err = np.sqrt(np.maximum(red[:, None], 0) * (vr + vi) / 2)
    with np.errstate(divide="ignore"):
        snr = np.where(err > 0, 1.0 / np.where(err > 0, err, 1), np.inf)
    flags = f["flags"].reshape(nchan, -1).astype(bool)
    return err, ~(~flags & (snr > minsnr))


eo, fo = finish(old)
en, fn = finish(new)
ok &= rel(eo, en, "err")
same = np.array_equal(fo, fn)
print(f"SNR flags equal: {same} ({int(fo.sum())} flagged of {fo.size})")
ok &= same
print("PASS" if ok else "FAIL")
