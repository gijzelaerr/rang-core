# SPDX-License-Identifier: MIT
"""Gate 3c on E2-N with an unbinding cap, and #49's copy share
(research/gate3c-e2n.md). Runs on nash inside the run root R.

    python e3c.py imgstate MS RUN_DIR R OUT.json   FLAG back to the run's selfcal version,
                                                    CORRECTED_1GC renamed CORRECTED_DATA
    python e3c.py c3 R ARCHIVE_DIR                  7.1's c3 image entry, -niter 10000000
    python e3c.py argvdiff R MS ARCHIVED_RUN.json OUT.json
    python e3c.py s49 RUN_DIR OUT.json              section 5's B0, B1 and decision
    python e3c.py read R MS OUT.json                sections 3 and 4

g3r.py (results/gate3c-rerun) and e2_score3c_a.py are used unchanged.
"""

import itertools
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RES = HERE.parent.parent
sys.path[:0] = [
    str(RES / "gate3c-rerun"),
    str(RES / "e2n-scripts"),
    str(RES / "e2-acceptance-scripts"),
]

NITER = "10000000"
OLD_VERSION = "flags.rang_selfcal_20261117T072854Z"  # the 1.31 % run's FLAG (7.1 R1)
SNR_BINS = (10, 15, 25, 50, 200, math.inf)
FIELD_ID = 3

RENAME_PY = r"""
import json, sys
from casacore.tables import table
ms, out = sys.argv[1:3]
t = table(ms, readonly=False, ack=False)
cols = t.colnames()
if "E3C_SELFCAL_DATA" in cols and "CORRECTED_1GC" not in cols:
    done = "already"
else:
    assert "CORRECTED_1GC" in cols and "CORRECTED_DATA" in cols, cols
    t.renamecol("CORRECTED_DATA", "E3C_SELFCAL_DATA")
    t.renamecol("CORRECTED_1GC", "CORRECTED_DATA")
    done = "now"
rec = {"renamed": done, "columns": t.colnames()}
t.close()
json.dump(rec, open(out, "w"), indent=1)
print(json.dumps(rec))
"""


def write(path, payload):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")


def mad(x):
    x = np.asarray(x, float)
    return float(1.4826 * np.median(np.abs(x - np.median(x))))


# ---------------------------------------------------------------- imgstate


def imgstate(ms, run_dir, r, out):
    import e2_post as P
    import g3r
    from rang import core_writeback

    ms, run_dir, r = Path(ms), Path(run_dir), Path(r)
    summ = json.loads((run_dir / "selfcal" / "summary.json").read_text("utf-8"))
    name = summ["flag_version"]
    version = ms.parent / (ms.name + ".flagversions") / f"flags.{name}"
    before = g3r._hash(ms)
    want = g3r._hash(version)
    restored = before != want
    if restored:
        core_writeback.restore_flags(ms, name)
    after = g3r._hash(ms)
    if after != want:
        raise SystemExit("FLAG does not equal the selfcal version after restore")
    (r / "e3c_rename.py").write_text(RENAME_PY, encoding="utf-8")
    rc = P.docker(
        r,
        P.FORMATS_IMAGE,
        P.inplace_mounts(ms, r),
        f"{P.QC_PY} -I /p/e3c_rename.py /c/{ms.name} /p/rename.json",
        "rename",
        1,
    )
    if rc:
        raise SystemExit(f"rename rc {rc}")
    old = ms.parent / (ms.name + ".flagversions") / OLD_VERSION
    v4 = g3r._hash(old) if old.exists() else None
    write(
        out,
        {
            "selfcal_version": name,
            "flag_restored": restored,
            "flag_hash": after,
            "rename": json.loads((r / "rename.json").read_text("utf-8")),
            "v4_old_version": OLD_VERSION,
            "v4_equal": (v4 == after) if v4 else None,
        },
    )
    return 0


# ---------------------------------------------------------------- c3 entry


def c3(r, archive):
    r, archive = Path(r), Path(archive)
    s = json.loads((archive / "c3-image-summary.json").read_text("utf-8"))
    (entry,) = s["images"]
    a = list(entry["argv"])
    a[a.index("-niter") + 1] = NITER
    sub = re.split(r"[\\/]", a[a.index("-name") + 1])[-2]
    a[a.index("-name") + 1] = str(r / "c3" / "rang-run" / "image" / sub / "image")
    a[-1] = str(r / "e2n.ms")
    s["images"] = [dict(entry, argv=a)]
    base = r / "c3" / "rang-run"
    write(base / "image" / "summary.json", s)
    cfg = (archive / "c3-config.resolved.json").read_text("utf-8")
    (base / "config.resolved.json").write_text(cfg, encoding="utf-8")
    print(" ".join(a))
    return 0


def argvdiff(r, ms, archived, out):
    """G's argv against 7.1's U: only the venv, -name, the MS and -niter may differ."""
    import g3r

    _s, _e, gem, _name = g3r.arm_argv(Path(r), "d-clean", ms)
    new = gem[gem.index("-name") :]
    old = json.loads(Path(archived).read_text("utf-8"))["argv"]
    old = old[old.index("-name") :]
    allowed = {"-name", "-niter"}
    diffs, ok = [], len(new) == len(old)
    if ok:
        for i, (a, b) in enumerate(zip(new, old)):
            if a != b:
                key = new[i - 1] if i else None
                last = i == len(new) - 1
                diffs.append({"index": i, "key": key, "new": a, "old": b})
                if not (last or key in allowed):
                    ok = False
    write(out, {"new": new, "old": old, "differences": diffs, "allowed": ok})
    print(json.dumps({"allowed": ok, "differences": diffs}))
    return 0 if ok else 1


# ---------------------------------------------------------------- #49


def s49(run_dir, out):
    run_dir = Path(run_dir)
    st = json.loads((run_dir / "state.json").read_text("utf-8"))
    S = float(st["stages"]["selfcal"]["seconds"])
    summ = json.loads((run_dir / "selfcal" / "summary.json").read_text("utf-8"))
    (f,) = summ["fields"]
    rounds = {r["round"]: r for r in f["rounds"]}
    A1 = float(rounds[1]["apply"]["wall_seconds"])
    A2 = float(rounds[2]["apply"]["wall_seconds"])
    mode = summ["input"].get("copy")
    valid = mode == "fused" and "copy_seconds" not in summ["input"]
    parts = {"images": 0.0, "models": 0.0, "solves": 0.0, "applies": 0.0}
    for r in f["rounds"]:
        parts["images"] += r["image"]["wall_seconds"]
        parts["models"] += r["model"]["wall_seconds"]
        parts["solves"] += r["solve"]["wall_seconds"]
        parts["applies"] += r["apply"]["wall_seconds"]
    parts["images"] += f["final_image"]["wall_seconds"]
    parts["remainder"] = S - sum(parts.values())
    B0, B1 = A1 / S, (A1 - A2) / S
    if not valid:
        decision = "no decision: the fused path was not run"
    elif B0 < 0.02:
        decision = "close #49"
    elif B1 < 0.02:
        decision = "close #49, by the round difference"
    else:
        decision = "keep #49 open"
    rec = {
        "stage_seconds": S,
        "apply_round1": A1,
        "apply_round2": A2,
        "mode": mode,
        "input": summ["input"],
        "valid": valid,
        "B0": B0,
        "B1": B1,
        "decision": decision,
        "parts_seconds": parts,
        "parts_share": {k: v / S for k, v in parts.items()},
        "vs_dl0_round1_855s": (A1 - 855.3452599929878) / S,
        "vs_dl0_stage_49613s": S / 49612.94581587694,
        "rows_round1": rounds[1]["apply"].get("rows"),
    }
    write(out, rec)
    print(json.dumps({k: rec[k] for k in ("stage_seconds", "B0", "B1", "decision")}))
    return 0


# ---------------------------------------------------------------- reading


def _score(path):
    return json.loads(Path(path).read_text("utf-8"))


def _inner(score):
    return {
        (s["x"], s["y"]): s
        for s in score["compact"]["sources"]
        if s.get("in_0p7deg") and s.get("ratio") is not None
    }


def _bins(snr, values):
    out = []
    for lo, hi in itertools.pairwise(SNR_BINS):
        v = [x for s, x in zip(snr, values) if lo <= s < hi]
        out.append({"snr": [lo, None if math.isinf(hi) else hi], "n": len(v),
                    "scatter": mad(v) if len(v) >= 3 else None})  # fmt: skip
    return out


def _e(spread_gw, spread_ww):
    return math.sqrt(max(0.0, spread_gw**2 - spread_ww**2 / 4))


def _split(name, key, d_gw, d_ww, high_carries):
    """Median split on `key`; which half carries the excess (section 4)."""
    k = np.asarray(key, float)
    med = float(np.median(k))
    lo, hi = k <= med, k > med
    halves = {}
    for label, m in (("low", lo), ("high", hi)):
        n = int(m.sum())
        e = _e(mad(d_gw[m]), mad(d_ww[m])) if n >= 3 else None
        halves[label] = {"n": n, "e_d": e}
    a, b = ("high", "low") if high_carries else ("low", "high")
    ea, eb = halves[a]["e_d"], halves[b]["e_d"]
    carries = (
        halves[a]["n"] >= 40
        and halves[b]["n"] >= 40
        and ea is not None
        and eb is not None
        and ea >= 2 * eb
        and ea >= 0.1
    )
    return {"split": name, "median": med, "halves": halves, "tested_half": a,
            "carries": bool(carries)}  # fmt: skip


def _bright(img, bmaj, k=10, sep_beams=20):
    a = np.where(np.isfinite(img), img, -np.inf).copy()
    ny, nx = a.shape
    yy, xx = np.mgrid[:ny, :nx]
    out = []
    for _ in range(k):
        y, x = np.unravel_index(int(np.argmax(a)), a.shape)
        out.append((int(x), int(y)))
        a[(xx - x) ** 2 + (yy - y) ** 2 <= (sep_beams * bmaj) ** 2] = -np.inf
    return out


def _background(mean_img, x, y, bmaj, sigma):
    r_in, r_out = 3 * bmaj, 8 * bmaj
    h = math.ceil(r_out) + 1
    y0, y1 = max(0, y - h), min(mean_img.shape[0], y + h + 1)
    x0, x1 = max(0, x - h), min(mean_img.shape[1], x + h + 1)
    cut = mean_img[y0:y1, x0:x1]
    yy, xx = np.mgrid[y0:y1, x0:x1]
    rr = np.hypot(xx - x, yy - y)
    v = cut[(rr >= r_in) & (rr <= r_out)]
    return float(np.median(v) / sigma)


def _flag_fractions(ms, nch=8):
    from rang import core_ms

    flagged = total = None
    with core_ms.open_table(ms) as t:
        n = t.nrows
        for r0 in range(0, n, 20000):
            k = min(20000, n - r0)
            fid = np.asarray(t.getcol("FIELD_ID", r0, k))
            m = fid == FIELD_ID
            if not m.any():
                continue
            f = np.asarray(t.getcol("FLAG", r0, k), bool)[m]  # rows, chan, corr
            per = f.sum(axis=(0, 2))
            if flagged is None:
                flagged = np.zeros(f.shape[1], np.int64)
                total = 0
            flagged += per
            total += f.shape[0] * f.shape[2]
    frac = flagged / total
    groups = np.array_split(frac, nch)
    return [float(g.mean()) for g in groups]


def _spearman(a, b):
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def _stop(path_out, wsclean):
    """The stop record of a clean log (section 3, V2 and V3)."""
    p = Path(path_out)
    text = p.read_text("utf-8", errors="replace") if p.exists() else ""
    rec = {"log": str(path_out)}
    if wsclean:
        its = re.findall(r"^Iteration (\d+),", text, re.MULTILINE)
        rec["last_iteration"] = int(its[-1]) if its else None
        why = re.findall(r"^Cleaning finished because (.*)$", text, re.MULTILINE)
        rec["finished_because"] = why[-1] if why else None
        major = re.findall(
            r"^(\d+) major iterations were performed", text, re.MULTILINE
        )
        rec["major_iterations"] = int(major[-1]) if major else None
        rec["cap_bound"] = bool(why) and "maximum number of iterations" in why[-1]
    else:
        joined = re.findall(
            r"^joined: (\d+) components, (\d+) major cycles.*stop (\w+); Q/Q0 ([^;\s]+)"
            r"(?:; residual_peak_abs (\S+) Jy, target_threshold (\S+) Jy)?",
            text,
            re.MULTILINE,
        )
        if joined:
            c, m, stop, q, peak, target = joined[-1]
            rec.update(
                {
                    "components": int(c),
                    "major_cycles": int(m),
                    "stop": stop,
                    "q_over_q0": float(q),
                }
            )
            if peak:
                rec.update(
                    residual_peak_abs=float(peak), target_threshold=float(target)
                )
        # V2 tests only the component cap. A cycle limit affects V3 (depth).
        rec["cap_bound"] = rec.get("stop") == "Components"
        rec["depth_confound"] = rec.get("stop") in ("MajorCycles", "CycleBudget")
    return rec


def read(r, ms, out):
    from e1b_score import _open

    r = Path(r)
    s1 = _score(r / "g3c-w1.json")
    s2 = _score(r / "g3c-w2.json")
    rec = {"scores": {}}
    for tag, s in (("G/W1", s1), ("G/W2", s2)):
        g = s["compact"]["gated"]
        rec["scores"][tag] = {"n": g["n"], "median": g["median"], "scatter": g["robust_scatter"],
                              "inner_two_thirds": s["compact"]["reported"]["inner_two_thirds"],
                              "full_image": s["compact"]["reported"]["full_image"],
                              "radial": s["compact"]["radial"],
                              "offsource": s["compact"].get("offsource_reported")}  # fmt: skip
    sgw = (
        s1["compact"]["gated"]["robust_scatter"]
        + s2["compact"]["gated"]["robust_scatter"]
    ) / 2
    mgw = (s1["compact"]["gated"]["median"] + s2["compact"]["gated"]["median"]) / 2
    a, b = _inner(s1), _inner(s2)
    keys = sorted(set(a) & set(b))
    w1 = np.array([np.sum(a[k]["wsclean_jy"]) for k in keys])
    w2 = np.array([np.sum(b[k]["wsclean_jy"]) for k in keys])
    g = np.array([np.sum(a[k]["rang_jy"]) for k in keys])
    snr = [a[k]["snr"] for k in keys]
    sww = mad(w2 / w1)
    e = math.sqrt(max(0.0, sgw**2 - sww**2 / 2))
    rec.update({"s_GW": sgw, "m_GW": mgw, "s_WW": sww, "m_WW": float(np.median(w2 / w1)),
                "n_matched": len(keys), "excess": e,
                "s1_minus_1p31": s1["compact"]["gated"]["robust_scatter"] - 0.0131})  # fmt: skip
    rec["snr_bins"] = {
        "G/W1": _bins(snr, [a[k]["ratio"] for k in keys]),
        "G/W2": _bins(snr, [b[k]["ratio"] for k in keys]),
        "W2/W1": _bins(snr, list(w2 / w1)),
    }
    if sgw <= 0.01 and abs(mgw - 1) <= 0.005:
        outcome = "H-cap holds (compact row met with an unbinding cap; cap not separated from main's calibration and GeMClean)"
    elif sgw <= 0.01:
        outcome = "scatter met, median not (A0): compact row not met; H-cap holds for the scatter only"
    elif e <= 0.005:
        outcome = "H-play (above 1 %, but within WSClean's own play)"
    else:
        outcome = "neither (not the cap, not the play): strata read"
    rec["outcome"] = outcome

    # section 4 strata, noise-normalised, mean over channels
    sigma = float(s1["compact"]["sigma_jy"])
    bmaj = float(s1["compact"]["beam_major_pix"])
    nch = int(s1["channels_out"])
    d_gw = (g - (w1 + w2) / 2) / nch / sigma
    d_ww = (w1 - w2) / nch / sigma
    rec["d"] = {
        "spread_gw": mad(d_gw),
        "spread_ww": mad(d_ww),
        "e_d": _e(mad(d_gw), mad(d_ww)),
    }
    gimg = _open(Path(s1["rang_images"]) / "image-MFS-image.fits")[0]
    w1img = _open(Path(s1["oracle"]) / "ASKAPJ1745-clean-MFS-image.fits")[0]
    mean = (gimg + w1img) / 2
    bg = [_background(mean, k[0], k[1], bmaj, sigma) for k in keys]
    bright = _bright(w1img, bmaj)
    near = []
    for x, y in keys:
        ds = [math.hypot(x - bx, y - by) for bx, by in bright]
        ds = [v for v in ds if v > 2 * bmaj]  # the source itself is not its neighbour
        near.append(min(ds) if ds else math.inf)
    rad = [a[k]["radius_deg"] for k in keys]
    rec["strata"] = [
        _split("E: local background", bg, d_gw, d_ww, high_carries=True),
        _split(
            "D1: distance to the 10 brightest", near, d_gw, d_ww, high_carries=False
        ),
        _fixed("D2: radius 0-0.35 / 0.35-0.7 deg", np.asarray(rad) <= 0.35, d_gw, d_ww),
    ]
    rec["bright_pixels"] = bright
    fr = _flag_fractions(ms, nch)
    ec = []
    for c in range(nch):
        gc = np.array([a[k]["rang_jy"][c] for k in keys])
        w1c = np.array([a[k]["wsclean_jy"][c] for k in keys])
        w2c = np.array([b[k]["wsclean_jy"][c] for k in keys])
        ec.append(_e(mad((gc - (w1c + w2c) / 2) / sigma), mad((w1c - w2c) / sigma)))
    rho = _spearman(np.array(ec), np.array(fr))
    rec["flags"] = {
        "flag_fraction": fr,
        "e_d_channel": ec,
        "spearman": rho,
        "named": rho >= 0.7,
    }
    carriers = [s["split"] for s in rec["strata"] if s["carries"]]
    if rec["flags"]["named"]:
        carriers.append("F: flags")
    rec["carriers"] = carriers
    if len(carriers) == 1:
        rec["attribution"] = f"candidate: {carriers[0]}"
    elif carriers:
        rec["attribution"] = "several carry; none attributed"
    else:
        rec["attribution"] = "not attributed; not separated by E, D1, D2 or F"
    rec["stops"] = {
        "G": _stop(r / "d-clean-gemclean.out", False),
        "W1": _stop(r / "ws-n-clean.out", True),
        "W2": _stop(r / "w2" / "ws-n-clean.out", True),
    }
    unbound = not any(v.get("cap_bound") for v in rec["stops"].values())
    rec["validity"] = {"V2_cap_unbound": unbound}
    if not unbound:
        rec["outcome"] = "cap bound at 1e7 (V2): H-cap not tested; " + rec["outcome"]
    if rec["stops"]["G"]["depth_confound"]:
        rec["outcome"] = "depth confound (V3): " + rec["outcome"]
    write(out, rec)
    print(
        json.dumps(
            {
                k: rec[k]
                for k in ("s_GW", "m_GW", "s_WW", "excess", "outcome", "attribution")
            }
        )
    )
    return 0


def _fixed(name, inner_mask, d_gw, d_ww):
    halves = {}
    for label, m in (("inner", inner_mask), ("outer", ~inner_mask)):
        n = int(m.sum())
        halves[label] = {
            "n": n,
            "e_d": _e(mad(d_gw[m]), mad(d_ww[m])) if n >= 3 else None,
        }
    ea, eb = halves["outer"]["e_d"], halves["inner"]["e_d"]
    carries = (
        halves["outer"]["n"] >= 40
        and halves["inner"]["n"] >= 40
        and ea is not None
        and eb is not None
        and ea >= 2 * eb
        and ea >= 0.1
    )
    return {
        "split": name,
        "halves": halves,
        "tested_half": "outer",
        "carries": bool(carries),
    }


if __name__ == "__main__":
    cmd, *args = sys.argv[1:]
    sys.exit(
        {
            "imgstate": imgstate,
            "c3": c3,
            "argvdiff": argvdiff,
            "s49": s49,
            "read": read,
        }[cmd](*args)
    )
