one = lambda A: np.ones(len(A), bool)
first = 1 if arm == "line" else 2
base = 1 if arm == "line" else 3
for hy in (0.5, 1.0, 1.5):
    ev(
        f"hyst {hy}",
        lambda A, hy=hy: C.template(
            A,
            one(A),
            [(m, first)] + [(m, base)] * 2,
            mask="cum",
            hyst=hy,
            sm="none" if arm == "line" else "each",
        ),
    )
