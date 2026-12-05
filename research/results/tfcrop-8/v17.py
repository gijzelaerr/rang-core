one = lambda A: np.ones(len(A), bool)
for c3 in (2.25, 2.5, 3.0, 3.5, 4.0):
    ev(
        f"x4 clips 2,2,{c3}",
        lambda A, c3=c3: C.template(
            A,
            one(A),
            [(1, 1, 2.0), (1, 1, 2.0), (1, 1, c3), (1, 1)],
            sm="none",
            mask="cum",
        ),
    )
for c in (2.5, 3.0):
    ev(
        f"x5 clips 2,2,{c},{c}",
        lambda A, c=c: C.template(
            A,
            one(A),
            [(1, 1, 2.0), (1, 1, 2.0), (1, 1, c), (1, 1, c), (1, 1)],
            sm="none",
            mask="cum",
        ),
    )
