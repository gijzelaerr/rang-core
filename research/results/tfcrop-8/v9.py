one = lambda A: np.ones(len(A), bool)
if arm == "line":
    for inner in (2, 3, 5):
        ev(
            f"x3 inner {inner}",
            lambda A, i=inner: C.template(A, one(A), [(1, 1)] * 3, sm="none", inner=i),
        )
    ev("x3 lagsd", lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none", lagsd=True))
    ev("x4 lagsd", lambda A: C.template(A, one(A), [(1, 1)] * 4, sm="none", lagsd=True))
else:
    for inner in (2, 3):
        ev(
            f"233 inner {inner}",
            lambda A, i=inner: C.template(
                A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum", inner=i
            ),
        )
