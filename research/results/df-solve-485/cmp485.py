"""Compare var_re/var_im of two b485.py runs against the frozen tolerance
(per element |new - old| <= 1e-12 |old|, exact zeros kept).

    python cmp485.py OLD_PREFIX NEW_PREFIX
"""

import sys

import numpy as np

old, new = sys.argv[1], sys.argv[2]
for k in ("vr", "vi"):
    a = np.load(f"{old}_{k}.npy")
    b = np.load(f"{new}_{k}.npy")
    z = a == 0
    assert np.array_equal(b[z], a[z]), "an exact zero changed"
    r = np.abs(b[~z] - a[~z]) / np.abs(a[~z])
    print(
        f"{k}: {(~z).sum()} nonzero, max rel {r.max():.3e}, "
        f"bit-equal {np.mean(a == b):.3f}, within 1e-12: {bool(r.max() <= 1e-12)}"
    )
