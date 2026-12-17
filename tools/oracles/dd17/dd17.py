# SPDX-License-Identifier: MIT
"""DD17: the joint LM direction update read on the rebuilt DD inputs
(research/dd17-joint-lm.md sections 4-6 and amendment 2).

    python tools/oracles/dd17/dd17.py point OUT NAME BASE MODEL UPDATE [--cap N] [--stop F] [--one]
    python tools/oracles/dd17/dd17.py same A.npz B.npz OUT.json        # K1: gains and flags bitwise
    python tools/oracles/dd17/dd17.py k2 OUT                           # Rust LM against the numpy LM on O-X
    python tools/oracles/dd17/dd17.py nconv OUT BASE                   # numpy J, GS, LM, I3r: N_conv (cap 2000, no stop)
    python tools/oracles/dd17/dd17.py k3 OUT                           # LM against GS on O-X at cap 2000

BASE is O (DD9's O), B (DD7's b) or real (DD7's real subset with the 145 bad
baselines flagged, DD10's convention). MODEL is a path to a sky image. UPDATE
is jacobi, gauss-seidel or joint_lm. The Rust solves are DD10's (`dd10.solve`:
4 x 8 s, d0 free, unreferenced, `ap`, criterion 1e-7) with the cap and stop
fraction given; the second solve one iteration longer gives the converged
cells. The roots are read only. The S, A and W readings (section 5) are not
yet scripted here: the rebuild stopped at DD7's G2 (amendment 2).
"""

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dd10 = _load("dd10", HERE.parent / "dd10" / "dd10.py")
dd9, dd4, dd5 = dd10.dd9, dd10.dd4, dd10.dd5
DD7_ROOT = dd10.DD7_ROOT
DD9_ROOT = dd10.DD9_ROOT
CAPS = [500, 2000]
K2_ITERS = (1, 5, 20, 100)
K2_TOL = 1e-9
K3 = {"median": 1e-6, "p99": 1e-4}
ARMS = {"J": "default", "GS": "I2", "LM": "LM", "I3r": "I3"}  # numpy variants
SUMS = {"O-X": "O-skyO", "B-X": "B-M0c", "O-F": "O-M0c"}


def write_json(path, rec):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(rec, indent=1, default=float))


def ctx_of(base):
    if base == "O":
        return dd10.base_ctx(DD9_ROOT, "O")
    if base == "real":
        return dd10.base_ctx(DD9_ROOT, "real")
    if base == "B":
        run = DD7_ROOT / "b"
        ctx = dd4.context(run, ti=dd10.TI)
        ctx["run"] = run
        return ctx
    raise SystemExit(f"unknown base {base}")


# -- Rust points ------------------------------------------------------------------------


def point(out, name, base, model, update, cap=500, stop=0.99, second=True):
    out = Path(out)
    t0 = time.perf_counter()
    ctx = ctx_of(base)
    models = dd4.facet_models(ctx, np.load(model))
    t1 = time.perf_counter()
    res = dd10.solve(ctx, models, update, cap=cap, stop_fraction=stop, second=second)
    sol = res["sol"]
    rec, conv = dd10.scores(ctx, models, sol, res.get("sol2"))
    rec.update({"base": base, "model": str(model), "update": update, "cap": cap, "stop_fraction": stop,
                "seconds_predict": t1 - t0, "seconds_solve": res["seconds_solve"],
                "seconds_second": res.get("seconds_second"), "models_sha256": dd10.sha(models)})  # fmt: skip
    save = {"gains": np.asarray(sol.gains), "flags": np.asarray(sol.flags)}
    acc = getattr(sol, "accepted_steps", None)
    if acc is not None:
        save["accepted_steps"] = np.asarray(acc)
    if second:
        save.update(
            gains2=np.asarray(res["sol2"].gains),
            flags2=np.asarray(res["sol2"].flags),
            converged=conv,
        )
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f"{name}.npz", **save)
    rec["seconds"] = time.perf_counter() - t0
    write_json(out / f"{name}.json", rec)
    print(
        json.dumps(
            {k: rec[k] for k in ("iterations", "global_fraction", "seconds_solve")}
        ),
        flush=True,
    )


def same(a, b, out):
    """K1: two points' gains and flags bitwise."""
    za, zb = np.load(a), np.load(b)
    rec = {"a": str(a), "b": str(b)}
    for k in ("gains", "flags", "gains2", "flags2"):
        if k in za.files and k in zb.files:
            x, y = np.asarray(za[k]), np.asarray(zb[k])
            rec[k] = bool(x.shape == y.shape and np.array_equal(x, y))
    ja, jb = Path(a).with_suffix(".json"), Path(b).with_suffix(".json")
    if ja.exists() and jb.exists():
        ra, rb = json.loads(ja.read_text()), json.loads(jb.read_text())
        rec["iterations"] = [ra["iterations"], rb["iterations"]]
    rec["pass"] = bool(rec.get("gains") and rec.get("flags"))
    write_json(out, rec)
    print(json.dumps(rec), flush=True)


# -- K2: Rust LM against the numpy LM on O-X ---------------------------------------------


def _numpy_lm(P, iters, stop=0.99):
    """dd9.run's loop for LM, keeping the accepted-step counts at each checkpoint."""
    st = dd9.State(P)
    ngains = sum(int(np.prod(x.shape[:2])) for x in st.g)
    snaps, it, stopped = {}, 0, None
    while it < max(iters):
        c, x, _ = dd9.iterate(P, st, it, "LM")
        it += 1
        frac = c / (ngains - x) if ngains - x > 0 else 0.0
        if it in iters:
            snaps[it] = (st.snapshot(), st.lm_acc.copy(), it, frac)
        if frac >= stop:
            stopped = it
            break
    for k in iters:  # a cap past the stop returns the stopped state
        if k not in snaps:
            snaps[k] = (st.snapshot(), st.lm_acc.copy(), stopped, frac)
    return snaps


def k2(out):
    out = Path(out)
    S = dd9.Sums(DD9_ROOT / "sums" / f"{SUMS['O-X']}.npz")
    P = dd9.Problem(S, np.arange(S.nblock), [1] * 4)
    t0 = time.perf_counter()
    snaps = _numpy_lm(P, K2_ITERS)
    rec, ok = {"seconds_numpy": time.perf_counter() - t0}, True
    for k in K2_ITERS:
        z = np.load(out / f"K2-OX-lm-{k}.npz")
        jr = json.loads((out / f"K2-OX-lm-{k}.json").read_text())
        (g, f), acc, iters, _ = snaps[k]
        gn, fn = dd9.stack_sol(g, f)
        gr, fr = np.asarray(z["gains"]), np.asarray(z["flags"])
        rel = np.abs(gr[:, 0] - gn[:, 0]) / np.maximum(np.abs(gn[:, 0]), 1e-300)
        acc_r = np.asarray(z["accepted_steps"])[:, 0]
        this = {"iterations_rust": jr["iterations"], "iterations_numpy": iters,
                "gains_max_rel": float(rel.max()), "flags_identical": bool(np.array_equal(fr[:, 0], fn[:, 0])),
                "accepted_identical": bool(np.array_equal(acc_r, acc)),
                "accepted_differing_intervals": int((acc_r != acc).sum())}  # fmt: skip
        this["pass"] = bool(this["gains_max_rel"] <= K2_TOL and this["flags_identical"]
                            and this["accepted_identical"] and this["iterations_rust"] == iters)  # fmt: skip
        rec[f"it{k}"] = this
        ok &= this["pass"]
    rec["K2_O-X_pass"] = bool(ok)
    write_json(out / "K2.json", rec)
    print(json.dumps(rec, indent=1), flush=True)


# -- N_conv on the numpy reference (DD9 A1's convention) --------------------------------


def nconv(out, base):
    """Per arm: cap 2000 without the global stop, history kept; N_conv per
    interval is the first iteration at which every direction's converged
    fraction reaches 0.99 (2001 if never), as dd9's parta."""
    out = Path(out)
    S = dd9.Sums(DD9_ROOT / "sums" / f"{SUMS[base]}.npz")
    rec = {}
    for arm, v in ARMS.items():
        t0 = time.perf_counter()
        P = dd9.Problem(S, np.arange(S.nblock), [1] * 4)
        res = dd9.run(P, CAPS, variant=v, stop_fraction=2.0, history=True)
        h = res["history"]
        ratio = h["conv"] / np.maximum(h["unfl"], 1)
        okk = (ratio >= 0.99).all(-1)
        n = np.where(okk.any(0), okk.argmax(0) + 1, 2001)
        fr500, _ = dd9.perdir(res[500])
        fr2000, _ = dd9.perdir(res[2000])
        rec[arm] = {"variant": v, "N_conv": n.tolist(), "median_N_conv": float(np.median(n)),
                    "fraction_cap500": fr500, "fraction_cap2000": fr2000,
                    "seconds": time.perf_counter() - t0}  # fmt: skip
        print(arm, rec[arm]["median_N_conv"], flush=True)
        write_json(out / f"nconv-{base}.json", rec)


# -- K3 ---------------------------------------------------------------------------------


def k3(out):
    """LM against GS on O-X at cap 2000 (Rust points K3-OX-lm, K3-OX-gs): on
    intervals whose flag arrays are identical in both (all directions), on
    cells converged in both, |g_p conj g_q| differences."""
    out = Path(out)
    a = dd9.from_rust(out / "K3-OX-lm.npz")
    b = dd9.from_rust(out / "K3-OX-gs.npz")
    (ga, fa, ca), (gb, fb, cb) = a, b
    same_int = (fa == fb).reshape(fa.shape[0], -1).all(1)
    ca = ca & same_int[:, None, None]
    cb = cb & same_int[:, None, None]
    pd = dd9.product_diff(ga, gb, ca, cb)
    meds = [x["median"] for x in pd if x["median"] is not None]
    p99s = [x["p99"] for x in pd if x["p99"] is not None]
    rec = {"product_diff": pd, "intervals": int(fa.shape[0]),
           "intervals_identical_flags": int(same_int.sum()),
           "share_intervals_differing_flags": float(1 - same_int.mean()),
           "share_cells_differing_flags": float((fa != fb).mean()),
           "pass": bool(meds and max(meds) <= K3["median"] and max(p99s) <= K3["p99"])}  # fmt: skip
    write_json(out / "K3.json", rec)
    print(json.dumps(rec, indent=1), flush=True)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else ""
    if cmd == "point":
        cap = int(argv[argv.index("--cap") + 1]) if "--cap" in argv else 500
        stop = float(argv[argv.index("--stop") + 1]) if "--stop" in argv else 0.99
        point(
            argv[1],
            argv[2],
            argv[3],
            argv[4],
            argv[5],
            cap=cap,
            stop=stop,
            second="--one" not in argv,
        )
    elif cmd == "same":
        same(argv[1], argv[2], argv[3])
    elif cmd == "k2":
        k2(argv[1])
    elif cmd == "nconv":
        nconv(argv[1], argv[2])
    elif cmd == "k3":
        k3(argv[1])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
