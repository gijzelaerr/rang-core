one = lambda A: np.ones(len(A), bool)
S = lambda A, d, **kw: C.template(A, one(A), [(m, x) for x in d], mask="cum", **kw)
ev("233", lambda A: S(A, (2, 3, 3)))
for mf in (2, 3):
    for st in (0.1, 0.05, 0.2):
        ev(
            f"2,3x5 minfit{mf} stop{st}",
            lambda A, mf=mf, st=st: S(A, (2, 3, 3, 3, 3), stop=st, minfit=mf),
        )
