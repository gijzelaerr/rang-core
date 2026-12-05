one = lambda A: np.ones(len(A), bool)
if arm == "line":
    for k in (3,):
        for cl in (1.5, 2.0, 2.5, 3.0):
            ev(
                f"line x{k} clip {cl}",
                lambda A, k=k, cl=cl: C.template(
                    A, one(A), [(1, 1)] * k, sm="none", clip=cl
                ),
            )
    ev(
        "line x3 twosided",
        lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none", twosided=True),
    )
    ev(
        "line,2,2 (deg)",
        lambda A: C.template(A, one(A), [(1, 1), (1, 1), (1, 1)], sm="none", resid="P"),
    )
else:
    for degs in ([2, 3, 3], [2, 3, 3, 3], [1, 2, 3], [2, 2, 3], [2, 3]):
        ev(
            f"degs {degs}",
            lambda A, d=degs: C.template(A, one(A), [(m, x) for x in d], mask="cum"),
        )
    for cl in (1.8, 2.2, 2.5):
        ev(
            f"233 clip {cl}",
            lambda A, cl=cl: C.template(
                A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum", clip=cl
            ),
        )
    ev(
        "233 fresh",
        lambda A: C.template(A, one(A), [(m, x) for x in (2, 3, 3)], mask="fresh"),
    )
    ev(
        "233 sigma all",
        lambda A: C.template(
            A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum", sigma="all"
        ),
    )
    ev(
        "233 negclip 3",
        lambda A: C.template(
            A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum", negclip=3
        ),
    )
