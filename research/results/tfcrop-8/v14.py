one = lambda A: np.ones(len(A), bool)
L = lambda A, **kw: C.template(A, one(A), [(1, 1)] * 5, sm="none", **kw)
for mf in (1, 2, 3):
    for st, ab in ((0.1, False), (0.2, False), (0.05, False), (0.1, True)):
        for kp in (False, True):
            ev(
                f"x5 minfit{mf} stop{st}{'abs' if ab else ''} keepprev{kp}",
                lambda A, mf=mf, st=st, ab=ab, kp=kp: L(
                    A, stop=st, minfit=mf, stopabs=ab, keepprev=kp
                ),
            )
