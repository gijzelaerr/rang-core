one = lambda A: np.ones(len(A), bool)
fns = {
    "p": lambda A: C.template(A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum"),
    "line": lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none"),
}
fn = fns["line" if arm == "line" else "p"]
st = {}
for i, (a, fl) in enumerate(P):
    A = a.mean(axis=0)
    F = fn(A)
    u = a / F[None] - 1
    g = tfcrop.row_flags(u, np.ones(u.shape, bool), 3.0)
    v = "V" if A.min() < 0.15 * np.median(A) else "s"
    k = st.setdefault(v, [0, 0, 0])
    k[0] += 1
    k[1] += int((g != fl).any())
    k[2] += int((g != fl).sum())
print(arm, {k: f"planes {v[0]} differ {v[1]} wrongcells {v[2]}" for k, v in st.items()})
