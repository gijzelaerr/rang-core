# SPDX-License-Identifier: MIT
"""Issue #517: the changed functions of `rang.cal_gain` on one read block
(dev-cal's: 4,883 rows x 1,024 channels x 4), main's expression (the
underscore reference kept in the module) against the branch's; best of 3,
bytes compared. Usage: micro517.py [rows] [chan]."""

import sys
import time

import numpy as np
from rang import cal_gain

rows = int(sys.argv[1]) if len(sys.argv) > 1 else 4883
chan = int(sys.argv[2]) if len(sys.argv) > 2 else 1024
rng = np.random.default_rng(517)
shape = (rows, chan, 4)
data = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
model = (rng.normal(size=shape) + 1j * rng.normal(size=shape)).astype(np.complex64)
flag = rng.random(shape) < 0.2
flag[rng.random(rows) < 0.05] = True
skip = rng.random(rows) < 0.1
sigma = rng.uniform(0.5, 2.0, (rows, 4))
sigma[rng.random(rows) < 0.02] = 0.0
w3 = rng.uniform(0.5, 2.0, shape).astype(np.float32)


def best(fn, n=3):
    out, sec = None, []
    for _ in range(n):
        t0 = time.perf_counter()
        out = fn()
        sec.append(time.perf_counter() - t0)
    return out, min(sec)


def same(a, b):
    a = a if isinstance(a, tuple) else (a,)
    b = b if isinstance(b, tuple) else (b,)
    return all(
        x.dtype == y.dtype and x.shape == y.shape and x.tobytes() == y.tobytes()
        for x, y in zip(a, b, strict=True)
    )


print(f"block {shape}, NumPy {np.__version__}")

# -- weights copied over the channels ------------------------------------
with np.errstate(divide="ignore"):
    per_row = np.where(sigma > 0, 1.0 / sigma**2, 0.0).astype(np.float32)
want, sec = best(lambda: cal_gain._over_channels(per_row, shape))
print(f"over_channels: main (broadcast copy) {sec:.3f} s")
got, sec = best(lambda: cal_gain.over_channels(per_row, shape))
print(f"  16-byte void view: {sec:.3f} s, bytes equal {same(got, want)}")
for name, wide in (("complex128", np.complex128), ("2 x uint64", None)):

    def fill(wide=wide):
        out = np.empty(shape, np.float32)
        if wide is None:
            out.reshape(rows, chan, 2, 2).view(np.uint64)[:] = per_row.reshape(
                rows, 1, 2, 2
            ).view(np.uint64)
        else:
            out.reshape(rows, -1).view(wide)[:] = per_row.view(wide)
        return out

    got, sec = best(fill)
    print(f"  {name} view: {sec:.3f} s, bytes equal {same(got, want)}")
weights = want

# -- row_weights ----------------------------------------------------------
want, sec = best(lambda: cal_gain._row_weights(weights, flag | skip[:, None, None]))
print(f"row_weights: main (with the OR of the rows' flags) {sec:.3f} s")
got, sec = best(lambda: cal_gain.row_weights(weights, flag, per_row=per_row, skip=skip))
print(f"  counted (per-row weights): {sec:.3f} s, bytes equal {same(got, want)}")
want3, sec = best(lambda: cal_gain._row_weights(w3, flag | skip[:, None, None]))
print(f"row_weights, weights per cell: main {sec:.3f} s")
for log2 in (12, 14, 16, 18, 20):
    cal_gain.ROW_BLOCK_CELLS = 1 << log2
    got, sec = best(lambda: cal_gain.row_weights(w3, flag, skip=skip))
    print(f"  blocks of 2^{log2} cells: {sec:.3f} s, bytes equal {same(got, want3)}")

# the count alone, three ways
u = flag.view(np.uint32).reshape(rows, chan)
c0, sec = best(lambda: np.count_nonzero(flag[..., 0], axis=1))
print(f"count of one hand: count_nonzero on the strided view {sec:.3f} s")
c1, sec = best(lambda: np.count_nonzero(u & np.uint32(1), axis=1))
print(f"  uint32 view & 1, count_nonzero: {sec:.3f} s, equal {np.array_equal(c0, c1)}")
c2, sec = best(lambda: np.add.reduce(flag[..., 0], axis=1, dtype=np.intp))
print(f"  add.reduce to intp: {sec:.3f} s, equal {np.array_equal(c0, c2)}")
c3, sec = best(lambda: np.count_nonzero(np.ascontiguousarray(flag[..., 0]), axis=1))
print(f"  contiguous copy, count_nonzero: {sec:.3f} s, equal {np.array_equal(c0, c3)}")

# -- model_divided --------------------------------------------------------
fz = flag.copy()
mz = model.copy()
mz[rng.random(shape) < 0.01] = 0
want, sec = best(lambda: cal_gain._model_divided(data, mz, weights, fz))
print(f"model_divided: main (whole arrays) {sec:.3f} s")
for log2 in (12, 14, 16, 18, 20):
    cal_gain.ROW_BLOCK_CELLS = 1 << log2
    got, sec = best(lambda: cal_gain.model_divided(data, mz, weights, fz))
    print(f"  blocks of 2^{log2} cells: {sec:.3f} s, bytes equal {same(got, want)}")

# -- the flag passes around the apply kernel (rang.cal_apply.apply) ---------
_, a = best(lambda: np.ascontiguousarray(np.broadcast_to(flag, shape), np.uint8))
f8 = flag.view(np.uint8).copy()
_, b = best(lambda: f8.astype(bool))
_, c = best(lambda: flag | fz)
_, d = best(lambda: np.empty(shape, np.uint8).fill(0))
print(
    f"apply's flag passes: bool to uint8 copy {a:.3f} s, uint8 to bool copy "
    f"{b:.3f} s, flag | f {c:.3f} s (a fresh 1-byte array filled: {d:.3f} s)"
)
