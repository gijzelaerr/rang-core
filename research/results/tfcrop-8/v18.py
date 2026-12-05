one = lambda A: np.ones(len(A), bool)
for d in ((0, 1, 1), (0, 1, 1, 1), (0, 0, 1), (1, 1, 1)):
    for mk in ("cum", "fresh"):
        ev(
            f"degs {d} {mk}",
            lambda A, d=d, mk=mk: C.template(
                A, one(A), [(1, k) for k in d], sm="none", mask=mk
            ),
        )
