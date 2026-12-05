one = lambda A: np.ones(len(A), bool)
fn = (
    (lambda A: C.template(A, one(A), [(1, 1)] * 3, sm="none"))
    if arm == "line"
    else (lambda A: C.template(A, one(A), [(m, x) for x in (2, 3, 3)], mask="cum"))
)
for tol, passes in ((0.1, 5), (0.05, 5), (0.02, 5), (0.0, 5), (0.1, 10), (0.2, 5)):
    tfcrop.TF["row_tol"] = tol
    tfcrop.TF["passes"] = passes
    ev(f"row_tol {tol} passes {passes}", fn)
tfcrop.TF["row_tol"] = 0.1
tfcrop.TF["passes"] = 5
