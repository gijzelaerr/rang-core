one = lambda A: np.ones(len(A), bool)
first = 1 if arm == "line" else 2
base = 1 if arm == "line" else 3
for c in (2.2, 2.5, 2.8, 3.0):
    for n in (5, 10):
        ev(
            f"clip {c} n={n} cum",
            lambda A, c=c, n=n: C.template(
                A,
                one(A),
                [(m, first)] + [(m, base)] * (n - 1),
                mask="cum",
                clip=c,
                sm="none" if arm == "line" else "each",
            ),
        )
