one = lambda A: np.ones(len(A), bool)
for sg in ("kept", "mad0", "mad", "diff", "mean0"):
    for k in (
        ((2, 3, 3), (2, 3, 3, 3, 3)) if arm != "line" else ((1, 1, 1), (1, 1, 1, 1, 1))
    ):
        ev(
            f"{k} sigma {sg}",
            lambda A, k=k, sg=sg: C.template(
                A,
                one(A),
                [(m, d) for d in k],
                mask="cum",
                sigma=sg,
                sm="none" if arm == "line" else "each",
            ),
        )
