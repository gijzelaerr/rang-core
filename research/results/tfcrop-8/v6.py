one = lambda A: np.ones(len(A), bool)
L = lambda A, k=3, **kw: C.template(A, one(A), [(1, 1)] * k, sm="none", **kw)
ev("x3 fresh", lambda A: L(A))
ev("x3 cum", lambda A: L(A, mask="cum"))
for k in (4, 5, 6):
    ev(f"x{k} cum", lambda A, k=k: L(A, k, mask="cum"))
    ev(f"x{k} fresh stop0.1", lambda A, k=k: L(A, k, stop=0.1))
    ev(f"x{k} cum stop0.1", lambda A, k=k: L(A, k, mask="cum", stop=0.1))
ev("x3 sigma all", lambda A: L(A, sigma="all"))
ev(
    "x3 stage clips 3,2",
    lambda A: C.template(A, one(A), [(1, 1, 3.0), (1, 1, 2.0), (1, 1)], sm="none"),
)
ev("x3 smooth", lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="each"))
