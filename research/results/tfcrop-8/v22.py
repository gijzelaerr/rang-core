one = lambda A: np.ones(len(A), bool)
base = 1 if arm == "line" else 3
first = 1 if arm == "line" else 2
for n in (3, 4, 5, 7, 10):
    ev(
        f"fresh n={n}",
        lambda A, n=n: C.template(
            A,
            one(A),
            [(m, first)] + [(m, base)] * (n - 1),
            mask="fresh",
            sm="none" if arm == "line" else "each",
        ),
    )
