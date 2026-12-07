"""F6 Stage 3: labels, the pooled label audit and the shards (research/f6-flagger.md),
on nash.

Usage: python examples/f6_shards.py RUN --class calibrator|target --role train|validation
       --level 20 --degree D --flags-from DIR --data-root R --sarao-root C_ROOT
       [--ao-sif S] [--sources luno,eso,sarao,sim]

Per real scan, REALISATIONS[role] realisations, each with antenna dropout (0-8 live
antennas removed, seeded) and Landman's labels plus hybrid positives (T and A both
flag, s >= 3 on the uninjected DATA). SARAO scans come from session C's stage-1
manifest by section 1's cut-off list (training blocks, or validation block
1573212012), T and A from C's labels; long scans keep their central MAX_DUMPS dumps.
The audit is pooled over a scan's realisations (fix 3): stop the class if a scan's
pooled ignored-uninjected share exceeds 40 % or its pooled injected-positive share is
below 0.1 %. Every shard has a `.sha256`; a rerun skips finished shards.
"""

import argparse
import importlib.util
import json
import os
import time
from pathlib import Path

import numpy as np
from rang import f3flag as f3
from rang import f5flag as f5

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("f5_shards", HERE / "f5_shards.py")
f5s = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f5s)

SEEDS = {  # first seed per (class, role, source); realisation k adds k
    ("calibrator", "train", "real"): 20266101,
    ("calibrator", "train", "sim"): 20266301,
    ("calibrator", "validation", "real"): 20266401,
    ("calibrator", "validation", "sim"): 20266451,
    ("target", "train", "real"): 20266501,
    ("target", "train", "sim"): 20266701,
    ("target", "validation", "real"): 20266801,
    ("target", "validation", "sim"): 20266851,
}
DROPOUT_SEED = 20266901
DROPOUT_MAX = 8
REALISATIONS = {"train": 4, "validation": 2}
SARAO_REALISATIONS = {"train": 2, "validation": 2}  # SARAO scans are many and large
MAX_DUMPS = 32
TRAIN_BLOCKS = ("1571938260", "1611426666", "1629213076", "1749428161")
# F8 (research/f8-flagger.md, section 3): arm S's sub-arrays, arm P's twins.
SUBARRAYS = False  # odd realisations of a real training scan: 16 to N - 1 antennas
SUBARRAY_LO = 16
SUBARRAY_SEED_F8 = 20268101
TWINS = False  # every real training realisation gets a one-antenna-dropped twin
TWIN_SEED = 20268201
SETPOOL = False  # arm A: every baseline's per-baseline planes on channel crops
SETPOOL_CROPS = 2
SETPOOL_WIDTH = 128
SETPOOL_SEED = 20268301
SETPOOL_PLANES = "A"  # f8net.PLANE_SETS key (amendment F8-2: A0)


def setpool_write(path, sc, flags, lab, x_of, seed, meta, kind):
    """Arm A's shards: `x` (nbl, nt, W, 17) float16 per-baseline planes of every
    baseline, `y` labels, `e` eligible cells, `a1`/`a2` antennas, on
    SETPOOL_CROPS seeded channel crops of width SETPOOL_WIDTH."""
    from rang import f8net

    ix = f3.index(sc)
    nbl, nc = len(ix["ubl"]), flags.shape[1]
    rng = np.random.default_rng(SETPOOL_SEED + seed)
    starts = rng.integers(0, nc - SETPOOL_WIDTH + 1, SETPOOL_CROPS)
    allbl = np.arange(nbl, dtype=np.uint32)
    y = f5s.to_planes(sc, allbl, lab, np.int8(-1))
    e = f5s.to_planes(sc, allbl, ~flags, False)
    pb = list(f8net.PLANE_SETS[SETPOOL_PLANES])
    xs = [np.zeros((nbl, ix["nt"], SETPOOL_WIDTH, len(pb)), np.float16) for _ in starts]
    for c0 in range(0, nbl, 128):
        sel = allbl[c0 : c0 + 128]
        xc = x_of(sel)[..., pb]
        for k, s0 in enumerate(starts):
            xs[k][sel] = xc[:, :, s0 : s0 + SETPOOL_WIDTH].astype(np.float16)
    for k, s0 in enumerate(starts):
        cut = slice(int(s0), int(s0) + SETPOOL_WIDTH)
        out = path.with_name(f"{path.stem}-c{k}.npz")
        tmp = out.with_suffix(".part")
        with open(tmp, "wb") as fh:
            np.savez(
                fh,
                x=xs[k],
                y=y[:, :, cut],
                e=e[:, :, cut],
                a1=np.asarray(ix["ant1"], np.int64),
                a2=np.asarray(ix["ant2"], np.int64),
                nant=int(max(int(sc["nant"]), int(ix["ubl"].max()) + 1)),
                planes=np.asarray(pb, np.int64),
                kind=kind,
                meta=json.dumps({**meta, "crop": int(s0)}),
            )
        os.replace(tmp, out)
        out.with_suffix(".sha256").write_text(f5s.sha(out))
    path.write_bytes(b"")  # done marker for the realisation (no planes)
    path.with_suffix(".sha256").write_text(f5s.sha(path))


VALIDATION_BLOCK = "1573212012"


def sarao_scans(root, klass, role):
    m = json.loads((Path(root) / "manifests" / "stage1.json").read_text())
    blocks = TRAIN_BLOCKS if role == "train" else (VALIDATION_BLOCK,)
    out = [
        e
        for e in m["entries"]
        if e["cbid"] in blocks
        and e["class"] == klass
        and e["split"] == ("train" if role == "train" else "validation")
    ]
    return sorted(out, key=lambda e: (e["cbid"], int(e["scan"])))


def central_dumps(scan, n=MAX_DUMPS):
    t = np.unique(scan["times"])
    if len(t) <= n:
        return scan, None
    lo = (len(t) - n) // 2
    keep_t = t[lo : lo + n]
    rows = np.flatnonzero(np.isin(scan["times"], keep_t))
    out = {k: v for k, v in scan.items() if k not in ("_index", "teachers")}
    for k in ("data", "input_flags", "antenna1", "antenna2", "times"):
        out[k] = np.ascontiguousarray(scan[k][rows])
    if "teachers" in scan:
        out["teachers"] = {k: v[rows] for k, v in scan["teachers"].items()}
    return out, rows


def subarray_or_dropout(scan, t_flag, a_flag, seed, k):
    """F8 arm S: odd realisations are a uniform random sub-array (16 to N - 1 live
    antennas, F5's draw); even ones F6's 0-8 dropout. Returns as `dropout`."""
    if not (SUBARRAYS and k % 2 == 1):
        return dropout(scan, t_flag, a_flag, seed)
    live = f5.live_antennas(scan)
    keep = f5.subarray_draw(scan, SUBARRAY_SEED_F8 + seed, lo=SUBARRAY_LO)
    sub, rows = f5.subarray(scan, keep)
    gone = [int(g) for g in np.setdiff1d(live, keep)]
    return sub, t_flag[rows], a_flag[rows], gone


def twin(sc, flags, data, sel, seed, level, degree):
    """F8 arm P: the realisation with one more live antenna removed (seeded),
    planes of the same selected baselines (zero where a baseline is gone) and
    `keep` (nsel,) marking the baselines that remain."""
    live = f5.live_antennas(sc)
    j = int(np.random.default_rng(TWIN_SEED + seed).choice(live))
    sub, rows = f5.subarray(sc, np.setdiff1d(live, [j]))
    ix, ix2 = f3.index(sc), f3.index(sub)
    pos = {(int(a), int(b)): i for i, (a, b) in enumerate(ix2["ubl"])}
    want = [pos.get((int(ix["ant1"][b]), int(ix["ant2"][b])), -1) for b in sel]
    keep = np.array([w >= 0 for w in want])
    sel2 = np.array([w for w in want if w >= 0], np.uint32)
    x2k = f5.rust_features(sub, flags[rows], sel2, level, degree, data[rows])
    x2 = np.zeros((len(sel), ix["nt"], flags.shape[1], x2k.shape[-1]), np.float32)
    x2[keep] = x2k
    return x2, keep, j


def dropout(scan, t_flag, a_flag, seed):
    """Remove 0..DROPOUT_MAX live antennas (seeded); returns the sub-scan, its T, A."""
    rng = np.random.default_rng(seed)
    k = int(rng.integers(0, DROPOUT_MAX + 1))
    if k == 0:
        return scan, t_flag, a_flag, []
    live = f5.live_antennas(scan)
    gone = rng.choice(live, min(k, len(live) - 4), replace=False)
    sub, rows = f5.subarray(scan, np.setdiff1d(live, gone))
    return sub, t_flag[rows], a_flag[rows], [int(g) for g in gone]


def audit_pooled(recs, ignored_bar=0.40):
    """Fix 3 (research/f6-flagger.md 2c): the bars on pooled realisations; F6 stops
    on the class's pooled shares (ignored above 45 %), per-scan shares are reported."""
    e = sum(r["eligible"] for r in recs) or 1
    pos = sum(r["positive_injected"] for r in recs) / e
    ign = sum(r["ignored_uninjected"] for r in recs) / e
    if ign > ignored_bar:
        return f"pooled ignored uninjected {ign:.3f} > 0.40"
    if pos < 0.001:
        return f"pooled injected positives {pos:.5f} < 0.001"
    return None


def realisations(name, scan, t_flag, a_flag, a, out, recs_dir, seed0, nreal, spec_):
    recs = []
    for k in range(nreal):
        path = out / f"{name}-{k}.npz"
        rec_path = recs_dir / f"{path.stem}.json"
        if f5s.done(path):
            recs.append(json.loads(rec_path.read_text()))
            continue
        seed = seed0 + k
        sc, tf, af, gone = subarray_or_dropout(
            scan, t_flag, a_flag, DROPOUT_SEED + seed - 20266000, k
        )
        w3 = f3.w3_flags(sc)
        sigma = f3.baseline_sigma(sc, ~w3)
        strong = f5.hybrid_strong(sc, w3, tf, af)
        data, flags, lab, inj, rng = f5.realise(
            sc, w3, sigma, seed, k % 3 == 2, tf, af, strong
        )
        elig = ~flags
        sel = f5s.select(rng, sc, elig)
        x = (
            None
            if SETPOOL
            else f5.rust_features(sc, flags, sel, a.level, a.degree, data)
        )
        y = f5s.to_planes(sc, sel, lab, np.int8(-1))
        native = (inj.amp == 0) & (inj.beta == 0)
        r = {
            "seed": seed,
            "dropped": gone,
            "augmented": bool(k % 3 == 2),
            "positive_injected": int(((lab == 1) & ~native).sum()),
            "positive_hybrid": int(((lab == 1) & native).sum()),
            "ignored_uninjected": int(((lab == -1) & elig & native).sum()),
            "negative": int((lab == 0).sum()),
            "eligible": int(elig.sum()),
        }
        if TWINS:
            x2, keep, j = twin(sc, flags, data, sel, seed, a.level, a.degree)
            tdir = out.parent / f"{out.name}-twins"
            tdir.mkdir(exist_ok=True)
            tp = tdir / path.name
            tmp = tp.with_suffix(".part")
            with open(tmp, "wb") as fh:
                np.savez(fh, x=x2.astype(np.float16), keep=keep, dropped=j)
            os.replace(tmp, tp)
            tp.with_suffix(".sha256").write_text(f5s.sha(tp))
            r["twin_dropped"] = j
        r["live"] = len(f5.live_antennas(sc))
        if SETPOOL:
            setpool_write(
                path,
                sc,
                flags,
                lab,
                lambda b, sc=sc, flags=flags, data=data: f5.rust_features(
                    sc, flags, b, a.level, a.degree, data
                ),
                seed,
                {"set": spec_, "seed": seed},
                "real",
            )
            rec_path.write_text(json.dumps(r))
            recs.append(r)
            continue
        f5s.write(path, x, y, "real", {"set": spec_, "seed": seed, "sel": sel.tolist()})
        rec_path.write_text(json.dumps(r))
        recs.append(r)
        print(json.dumps({"shard": path.name, **r}), flush=True)
    return recs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("run")
    p.add_argument("--class", dest="klass", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--level", type=int, default=20)
    p.add_argument("--degree", type=int, required=True)
    p.add_argument("--flags-from", type=Path, required=True)
    p.add_argument("--data-root", required=True)
    p.add_argument("--sarao-root", required=True)
    p.add_argument("--ao-sif")
    p.add_argument("--sources", default="luno,eso,sarao,sim")
    p.add_argument(
        "--f4-realisations",
        type=int,
        help="F7 D7: realisations per F4-era (LUNO, ESO137) scan instead of REALISATIONS",
    )
    p.add_argument(
        "--reserved-luno",
        help="F7 D10 (P3): the reserved LUNO groups' fetch (objects/ of "
        "f5-20261120-reserved-fetch), added to calibrator training; T and A computed as F4's",
    )
    p.add_argument("--subarrays", action="store_true", help="F8 arm S")
    p.add_argument("--twins", action="store_true", help="F8 arm P (training only)")
    p.add_argument("--setpool", action="store_true", help="F8 arm A's shards")
    p.add_argument(
        "--extra-blocks", help="F8 arm D: run root with manifests/stage1.json"
    )
    p.add_argument("--setpool-planes", default="A", help="A or A0 (amendment F8-2)")
    a = p.parse_args()
    global SUBARRAYS, TWINS, SETPOOL
    SETPOOL = a.setpool
    global SETPOOL_PLANES
    SETPOOL_PLANES = a.setpool_planes
    SUBARRAYS = a.subarrays and a.role == "train"
    TWINS = a.twins and a.role == "train"
    f5.use_data_root(a.data_root)
    if a.ao_sif:
        f5.AO_SIF = a.ao_sif
    run = Path(os.environ["RUN_DIR"]) if a.run == "RUN" else Path(a.run)
    out = run / a.klass / a.role
    recs_dir = out / "records"
    recs_dir.mkdir(parents=True, exist_ok=True)
    sources = set(a.sources.split(","))
    nreal = a.f4_realisations or REALISATIONS[a.role]
    seed = SEEDS[(a.klass, a.role, "real")]
    audit = {"scans": {}, "stop": None, "level": a.level, "degree": a.degree}
    t0 = time.perf_counter()
    jobs = []
    all_recs = []
    if ("luno" in sources and a.klass == "calibrator") or (
        "eso" in sources and a.klass == "target"
    ):
        for spec_ in f5.real_sets(a.klass, a.role):
            jobs.append(("f4", spec_))
    if "sarao" in sources:
        for e in sarao_scans(a.sarao_root, a.klass, a.role):
            jobs.append(("sarao", e))
    if a.reserved_luno:
        # Appended last, so every earlier scan keeps its seed (s0 by job index).
        if (a.klass, a.role) != ("calibrator", "train"):
            raise SystemExit("--reserved-luno is for calibrator training only")
        f5.RESERVED_FETCH = Path(a.reserved_luno)
        for g in f5.RESERVED_GROUPS:
            jobs.append(("reserved", g))
    if a.extra_blocks:
        # F8 arm D (research/f8-flagger.md, section 3): further training blocks, in a
        # stage-1-format manifest of their own run root; appended after every F7 job (the
        # reserved LUNO groups included) so every earlier job keeps its seed.
        if a.role != "train":
            raise SystemExit("--extra-blocks is for training only")
        xroot = Path(a.extra_blocks)
        m = json.loads((xroot / "manifests" / "stage1.json").read_text())
        for e in sorted(m["entries"], key=lambda e: (e["cbid"], int(e["scan"]))):
            if e["class"] == a.klass and e["split"] == "train":
                jobs.append(("sarao", {**e, "_root": str(xroot)}))
    for i, (kind, item) in enumerate(jobs):
        s0 = seed + 1000 * i
        if kind == "reserved":
            name = f"luno-{item}"
            n_r = REALISATIONS[a.role]
            if all(f5s.done(out / f"{name}-{k}.npz") for k in range(n_r)):
                recs = [
                    json.loads((recs_dir / f"{name}-{k}.json").read_text())
                    for k in range(n_r)
                ]
            else:
                scan = f5.load_reserved(item, heldout=True)
                cache = run / a.klass / "flags"
                cache.mkdir(parents=True, exist_ok=True)
                tp, ap = cache / f"{name}-T.npy", cache / f"{name}-A.npy"
                if tp.exists() and ap.exists():
                    tf, af = np.load(tp), np.load(ap)
                else:
                    tf = f3.t_flags(scan)
                    af, _ = f5.a_flags(scan, f3.w3_flags(scan), run / "aoflag" / name)
                    np.save(tp, tf)
                    np.save(ap, af)
                recs = realisations(
                    name, scan, tf, af, a, out, recs_dir, s0, n_r, f"luno:{item}"
                )
        elif kind == "f4":
            spec_ = item
            name = spec_.replace(":", "-")
            if all(f5s.done(out / f"{name}-{k}.npz") for k in range(nreal)):
                recs = [
                    json.loads((recs_dir / f"{name}-{k}.json").read_text())
                    for k in range(nreal)
                ]
            else:
                scan = f5.load(spec_)
                tf, af, _ = f5s.cached_flags(name, a.klass, [a.flags_from])
                recs = realisations(
                    name, scan, tf, af, a, out, recs_dir, s0, nreal, spec_
                )
        else:
            e = item
            name = f"sarao-{e['cbid']}-scan{int(e['scan']):03d}"
            if all(
                f5s.done(out / f"{name}-{k}.npz")
                for k in range(SARAO_REALISATIONS[a.role])
            ):
                recs = [
                    json.loads((recs_dir / f"{name}-{k}.json").read_text())
                    for k in range(SARAO_REALISATIONS[a.role])
                ]
            else:
                root = Path(e.get("_root", a.sarao_root))
                scan = f5.load_sarao(
                    root / e["ms"],
                    a.klass,
                    root / "labels",
                    e["cbid"],
                    e["scan"],
                    max_dumps=MAX_DUMPS,  # reads only the central dumps' rows
                )
                scan, _ = central_dumps(scan)  # already cut: nothing more to drop
                tf, af = scan["teachers"]["T"], scan["teachers"]["A"]
                recs = realisations(
                    name,
                    scan,
                    tf,
                    af,
                    a,
                    out,
                    recs_dir,
                    s0,
                    SARAO_REALISATIONS[a.role],
                    name,
                )
        audit["scans"][name] = {
            "pooled_share": audit_pooled(recs),
            "realisations": len(recs),
        }
        all_recs += recs
        reason = audit_pooled(all_recs, ignored_bar=0.45)
        audit["stop"] = {"class_pooled": reason} if reason else None
        (out / "audit.json").write_text(json.dumps(audit, indent=1))
    if "sim" in sources:
        sseed = SEEDS[(a.klass, a.role, "sim")]
        for j, sc in enumerate(f5s.sim_scans(a.klass, a.role)):
            name = f"sim-{Path(sc.path).parent.name}-{Path(sc.path).name}"
            path = out / f"{name}.npz"
            if f5s.done(path):
                continue
            scan = f3.load_fsim(sc)
            w3 = f3.w3_flags(scan)
            sigma = f3.baseline_sigma(scan, ~w3)
            data, flags, lab, _, rng = f5.realise(
                scan, w3, sigma, sseed + j, j % 3 == 2
            )
            elig = ~flags
            sel = f5s.select(rng, scan, elig)
            if SETPOOL:
                setpool_write(
                    path,
                    scan,
                    flags,
                    lab,
                    lambda b, scan=scan, flags=flags, data=data: f5.rust_features(
                        scan, flags, b, a.level, a.degree, data
                    ),
                    sseed + j,
                    {"scan": str(sc.path), "seed": sseed + j},
                    "sim",
                )
                continue
            x = f5.rust_features(scan, flags, sel, a.level, a.degree, data)
            y = f5s.to_planes(scan, sel, lab, np.int8(-1))
            f5s.write(
                path,
                x,
                y,
                "sim",
                {"scan": str(sc.path), "seed": sseed + j, "sel": sel.tolist()},
            )
            print(
                json.dumps({"shard": path.name, "positive": int((lab == 1).sum())}),
                flush=True,
            )
    audit["seconds"] = time.perf_counter() - t0
    (out / "audit.json").write_text(json.dumps(audit, indent=1))
    print(json.dumps({"stop": audit["stop"], "scans": len(audit["scans"])}))


if __name__ == "__main__":
    main()
