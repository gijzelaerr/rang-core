one = lambda A: np.ones(len(A), bool)
if arm == "line":
    for rp in ("fit", "fitcum", "fitthr"):
        for k in (3, 4, 5):
            ev(
                f"line x{k} repl {rp}",
                lambda A, rp=rp, k=k: C.template(
                    A, one(A), [(1, 1)] * k, sm="none", mask="cum", repl=rp
                ),
            )
else:
    for rp in ("fit", "fitcum", "fitthr"):
        for d in ((2, 3, 3), (3, 3, 3), (2, 3, 3, 3), (3, 3, 3, 3, 3)):
            ev(
                f"{d} repl {rp}",
                lambda A, rp=rp, d=d: C.template(
                    A, one(A), [(m, k) for k in d], mask="cum", repl=rp
                ),
            )
