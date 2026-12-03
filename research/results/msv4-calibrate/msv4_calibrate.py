# SPDX-License-Identifier: MIT
"""M8, calibrate on an MSv4 store (research/msv4-calibrate.md).

    copy ROOT              the inputs into ROOT/inputs (MSs and both arms' stores)
    measure ROOT RUN       K0 to K4 and the reported measures; receipt
                           research/results/msv4-calibrate/receipt-RUN.json

ROOT is `D:/rang/outputs/20261129-msv4-stages`. Runs go to ROOT/runs-RUN.
The row mapping is M5's (`msv4_m3m2._pick`), imported from
`research/results/msv4-interop/`.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "msv4-interop"))
import msv4_interop as h  # noqa: E402
import msv4_m3m2 as m3  # noqa: E402

OLD = "D:/rang/outputs/msv4-20261116"
NEXT = "D:/rang/outputs/msv4-next-20261125"
ARMS = ("xradio", "xms-auto")
FIXTURE = {"c1": 1, "c2": 4, "c3": 5, "c4": 8, "c5": 9}
OLD_MS = {
    "c8": "c8-scan9-gaps.ms",
    "c11": "c11-corrected-model.ms",
    "c12": "c12-sigma-row.ms",
    "c13": "c13-no-spectrum-weights.ms",
    "c14": "c14-decreasing-freq.ms",
}
SOURCES = {
    **{
        c: (
            f"{OLD}/fixture/outer_scans/1672727931_sdp_l0_scan_{s}.ms",
            {a: f"{OLD}/ps/{a}/{c}.ps.zarr" for a in ARMS},
        )
        for c, s in FIXTURE.items()
    },
    **{
        c: (f"{OLD}/ms/{v}", {a: f"{OLD}/ps/{a}/{c}.ps.zarr" for a in ARMS})
        for c, v in OLD_MS.items()
    },
    **{
        c: (
            f"{NEXT}/ms-src/{c}.ms",
            {a: f"{NEXT}/ps/{a}/{c}-before.ps.zarr" for a in ARMS},
        )
        for c in ("c6x", "c9")
    },
}
DECIDING = ("c1", "c2", "c3", "c4", "c5", "c6x", "c8", "c11", "c12", "c13")
REPORTED = ("c14",)
K2_CASES = ("c5", "c6x")
K4_WEIGHT = ("c11", "c12")
TOL = 1e-9

TERMS = """\
      - {type: complex, name: TA, solint: int, freqint: 256, max_iterations: 50, stop_criterion: 1.0e-7, stop_fraction: 0.99}
      - {type: complex, name: TB, solint: inf, freqint: 64, max_iterations: 100, stop_criterion: 1.0e-6, stop_fraction: 0.9}
      - {type: complex, name: TC, solint: 2, freqint: 16, max_iterations: 200, stop_criterion: 1.0e-5, stop_fraction: 0.95}
      - {type: complex, name: TD, solint: int, freqint: inf, max_iterations: 100, stop_criterion: 1.0e-6, stop_fraction: 0.99}
"""
MODEL_TERMS = "\n".join(TERMS.splitlines()[:2]) + "\n"


def config_text(data="", model="", terms=TERMS, field="[all]"):
    return (
        f"version: 1\n{data}calibrate:\n{model}  primary:\n    field: {field}\n"
        f"    terms:\n{terms}"
    )


CONFIGS = {
    "cal": config_text(),
    "cal-model": config_text(
        model="  model: {source: column, column: MODEL_DATA}\n", terms=MODEL_TERMS
    ),
    "cal-p2": config_text(data="data: {processes: 2, threads: 2}\n"),
    "cal-chunks": config_text(data="data: {chunk_rows: 7}\n"),
    "refuse-G": config_text(terms="      - {type: G}\n"),
    "refuse-setjy": config_text(model="  model: {source: setjy}\n"),
    "refuse-id": config_text(field="[0]"),
}


def paths(root):
    root = Path(root) / "inputs"
    return {
        c: (
            root / "ms" / f"{c}.ms",
            {a: root / "ps" / a / f"{c}.ps.zarr" for a in ARMS},
        )
        for c in SOURCES
    }


def _tree_size(path):
    files = [p for p in Path(path).rglob("*") if p.is_file()]
    return len(files), sum(p.stat().st_size for p in files)


def tree_hash(path):
    digest = hashlib.sha256()
    for p in sorted(Path(path).rglob("*")):
        if p.is_file():
            digest.update(p.relative_to(path).as_posix().encode())
            digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()


def copy(root):
    out = {}
    for case, (ms, stores) in SOURCES.items():
        dst_ms, dst_stores = paths(root)[case]
        pairs = [(Path(ms), dst_ms)] + [(Path(stores[a]), dst_stores[a]) for a in ARMS]
        for src, dst in pairs:
            if dst.exists():
                raise SystemExit(f"{dst} exists: copy once")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst)
            n, size = _tree_size(dst)
            if (n, size) != _tree_size(src):
                raise SystemExit(f"copy of {src} differs in files or bytes")
            out[str(dst)] = {"from": str(src), "files": n, "bytes": size}
    (Path(root) / "copy.json").write_text(json.dumps(out, indent=1))
    print(f"copied {len(out)} trees")


# --- running the command line ------------------------------------------------------


def cli(*argv):
    """(exit code, seconds, stderr tail) of `rang-core ARGV` in this process."""
    import contextlib
    import io

    from rang import core_cli

    err = io.StringIO()
    t0 = time.perf_counter()
    code = 0
    with contextlib.redirect_stderr(err):
        try:
            core_cli.dispatch(["--no-pin-threads", *[str(a) for a in argv]])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 1
    return code, round(time.perf_counter() - t0, 3), err.getvalue()[-600:]


def summary_of(run_dir):
    return json.loads((Path(run_dir) / "calibrate" / "summary.json").read_text("utf-8"))


def qc_of(table):
    from rang.formats import quartical_store

    out = {}
    for part in quartical_store.read_term(table["store"], table["name"]):
        key = (part.attrs["FIELD_NAME"], int(part.attrs["SCAN_NUMBER"]))
        v = part.variables
        out[key] = {
            "gains": v["gains"].data,
            "flags": v["gain_flags"].data,
            "gain_time": v["gain_time"].data,
            "gain_freq": v["gain_freq"].data,
        }
    return out


def solutions(summary):
    """{(term, field, scan): (record, qc arrays)}."""
    out = {}
    for table in summary["tables"]:
        qc = qc_of(table)
        for p in table["partitions"]:
            key = (table["name"], p["field"], int(p["scan"]))
            out[key] = (p, qc[(p["field"], int(p["scan"]))])
    return out


def max_rel(a, b):
    import numpy as np

    a, b = np.asarray(a), np.asarray(b)
    good = np.isfinite(a) & np.isfinite(b) & (np.abs(b) > 0)
    if not good.any():
        return None
    return float(np.max(np.abs(a[good] - b[good]) / np.abs(b[good])))


RECORD_KEYS = ("rows", "time_bins", "freq_bins", "iterations", "converged_fraction",
               "valid_fraction")  # fmt: skip


def k1(msv2, store, freq_sorted=False):
    """K1 of one store run against the MSv2 run."""
    import numpy as np

    a, b = solutions(store), solutions(msv2)
    rec = {"same_partitions": sorted(a) == sorted(b), "solutions": len(b), "misses": []}
    worst = {}
    bitwise = 0
    for key in sorted(set(a) & set(b)):
        (ra, qa), (rb, qb) = a[key], b[key]
        ga, gb, fa, fb = qa["gains"], qb["gains"], qa["flags"], qb["flags"]
        fa_freq, fb_freq = qa["gain_freq"], qb["gain_freq"]
        if freq_sorted:  # c14: match bins by centre frequency (reported only)
            order = np.argsort(fb_freq)
            gb, fb, fb_freq = gb[:, order], fb[:, order], fb_freq[order]
        for k in RECORD_KEYS:
            if ra[k] != rb[k]:
                rec["misses"].append(f"{key}: {k} {ra[k]} != {rb[k]}")
        if qa["gain_time"].tobytes() != qb["gain_time"].tobytes():
            rec["misses"].append(f"{key}: gain_time")
        if fa_freq.tobytes() != fb_freq.tobytes():
            rec["misses"].append(f"{key}: gain_freq")
        if fa.tobytes() != fb.tobytes():
            rec["misses"].append(f"{key}: gain_flags")
        if ga.shape != gb.shape:
            rec["misses"].append(f"{key}: shape")
            continue
        rel = max_rel(ga, gb)
        bitwise += ga.tobytes() == gb.tobytes()
        worst[key[0]] = max(worst.get(key[0], 0.0), rel or 0.0)
        if rel is not None and rel > TOL:
            rec["misses"].append(f"{key}: max relative gain difference {rel:.3e}")
    rec["max_rel_by_term"] = worst
    rec["bit_identical_solutions"] = bitwise
    rec["holds"] = rec["same_partitions"] and not rec["misses"]
    return rec


# --- K0 and K4: the kernel fed the store's rows -------------------------------------


def store_to_ms(ms_ref, info_store, store):
    """For every store row (global index) the MS row of the same (time,
    antenna names) by M5's mapping; -1 where none."""
    import numpy as np
    from rang import msv4

    ps = msv4.open_processing_set(store)
    out = np.full(info_store["nrows"], -1, np.int64)
    offset = 0
    failures = []
    for name in ps.names:
        part = ps.partition(name)
        rows = part.rows()
        msrows, pick, _chan, fallback, fails = m3._pick(part, rows, ms_ref, 0)
        failures += fails
        if fallback:
            failures.append(f"{name}: {fallback} TIME fallbacks")
        ok = pick >= 0
        out[offset + pick[ok]] = msrows[ok]
        offset += len(rows["TIME"])
    return out, failures


class OwnWeight:
    """A `StoreSource` whose W is the base group's own weight variable (the
    reader before M5), for K4."""

    def __init__(self, source):
        self.source = source

    def getcol_rows(self, name, rows, chans=None):
        import numpy as np

        if name != "WEIGHT_SPECTRUM":
            return self.source.getcol_rows(name, rows, chans)
        rows = np.asarray(rows, np.int64)
        which = np.searchsorted(self.source.offsets, rows, side="right") - 1
        out = None
        for k in np.unique(which):
            sel = np.flatnonzero(which == k)
            src = self.source.source(int(k))
            part = src.partition
            local = rows[sel] - self.source.offsets[k]
            ti, bi = src.ti[local], src.bi[local]
            vals = np.asarray(part.ds[part.variables["weight"]].values)[ti, bi]
            if chans is not None:
                vals = vals[:, chans]
            if out is None:
                out = np.empty((len(rows), *vals.shape[1:]), vals.dtype)
            out[sel] = vals
        return out


class DataAsModel:
    """A `StoreSource` that reads MODEL_DATA from the base group (DATA), K4."""

    def __init__(self, source):
        self.source = source

    def getcol_rows(self, name, rows, chans=None):
        return self.source.getcol_rows("DATA" if name == "MODEL_DATA" else name,
                                       rows, chans)  # fmt: skip


def _digest(sol):
    import numpy as np

    return hashlib.sha256(np.ascontiguousarray(sol.gains).tobytes()).hexdigest()


def k0(ms, store, config_path, store_summary, teeth=()):
    """K0 (and the K4 variants in `teeth`) for one store run."""
    import numpy as np
    from rang import core_config, core_ms, core_pipeline, msv4

    config = core_config.validate_file(config_path, ["calibrate"])
    cal = config["calibrate"]
    weights = config["data"]["weights"]
    source_kind = cal["model"]["source"]
    info_s = msv4.calibrate_info(store, config)
    info_m = core_pipeline.inspect_ms(ms)
    ref = h._ms_reference(ms)
    s2m, failures = store_to_ms(ref, info_s, store)
    rec = {"mapping_failures": failures[:5], "unmapped_rows": int((s2m < 0).sum())}
    got = solutions(store_summary)
    checks, misses, tooth = 0, [], {t: [] for t in teeth}
    source = msv4.StoreSource(store)
    variants = {
        "own_weight": OwnWeight(source),
        "data_as_model": DataAsModel(source),
    }
    with core_ms.open_table(ms) as table:
        for term in cal["primary"]["terms"]:
            _, rows = core_pipeline.solve_rows(config, info_s, "primary", term)
            for (field, _, scan), idx in core_pipeline._groups(
                info_s["rows"], rows
            ).items():
                key = (term["name"], info_s["fields"][field], int(scan))
                mine = s2m[idx]
                if (mine < 0).any():
                    misses.append(f"{key}: store rows without an MS row")
                    continue
                sol = core_pipeline.solve_partition(
                    table, mine, info_m, term, weights, source_kind, "MODEL_DATA"
                )[0]
                record, qc = got[key]
                checks += 1
                same = (
                    _digest(sol) == record["gains_sha256"]
                    and np.asarray(sol.flags, np.int8).tobytes()
                    == np.asarray(qc["flags"][..., 0], np.int8).tobytes()
                    and sol.iterations == record["iterations"]
                    and sol.converged_fraction == record["converged_fraction"]
                )
                if not same:
                    misses.append(f"{key}: not bit-identical")
                for t in teeth:
                    alt = core_pipeline.solve_partition(
                        variants[t],
                        idx,
                        info_s,
                        term,
                        weights,
                        source_kind,
                        "MODEL_DATA",
                    )[0]
                    tooth[t].append(_digest(alt) != record["gains_sha256"])
    rec.update(
        solutions_checked=checks,
        misses=misses[:10],
        holds=checks > 0 and not misses and not failures and rec["unmapped_rows"] == 0,
    )
    for t, values in tooth.items():
        rec[f"K4_{t}"] = {
            "solutions": len(values),
            "differ": int(sum(values)),
            "holds": bool(values) and all(values),
        }
    return rec


# --- the measurement ----------------------------------------------------------------


def _commit():
    try:
        return subprocess.run(
            ["git", "-C", str(HERE), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()  # fmt: skip
    except Exception:  # noqa: BLE001
        return None


def measure(root, run):
    import numpy as np
    import rang
    import xarray
    import zarr

    root = Path(root)
    runs = root / f"runs-{run}"
    if runs.exists():
        raise SystemExit(f"{runs} exists: number a new run")
    runs.mkdir(parents=True)
    cfg = {}
    for name, text in CONFIGS.items():
        cfg[name] = runs / f"{name}.yaml"
        cfg[name].write_text(text, encoding="utf-8")
    t_all = time.perf_counter()
    result = {
        "note": "research/msv4-calibrate.md",
        "root": str(root),
        "runs": str(runs),
        "code": _commit(),
        "rang": rang.__file__,
        "versions": {
            "numpy": np.__version__,
            "xarray": xarray.__version__,
            "zarr": zarr.__version__,
        },  # fmt: skip
        "host": os.environ.get("COMPUTERNAME"),
        "rayon_threads": os.environ.get("RAYON_NUM_THREADS"),
        "tolerance": TOL,
        "configs": CONFIGS,
        "cases": {},
        "timings": [],
    }
    inputs = paths(root)
    before = {}
    for case, (ms, stores) in inputs.items():
        before[str(ms)] = tree_hash(ms)
        for arm in ARMS:
            before[str(stores[arm])] = tree_hash(stores[arm])

    def timed(label, *argv):
        code, sec, err = cli(*argv)
        result["timings"].append({"run": label, "exit": code, "seconds": sec})
        print(f"{label}: exit {code} in {sec} s", flush=True)
        return code, err

    for case in DECIDING + REPORTED:
        ms, stores = inputs[case]
        crec = {"arms": {}}
        names = ["cal"] + (["cal-model"] if case == "c11" else [])
        for cname in names:
            mrun = runs / case / f"msv2-{cname}"
            code, err = timed(f"{case} msv2 {cname}", "calibrate", cfg[cname], ms,
                              "--run-dir", mrun)  # fmt: skip
            crec[f"msv2_{cname}_exit"] = code
            if code:
                crec[f"msv2_{cname}_error"] = err
        for arm in ARMS:
            arec = {}
            for cname in names:
                srun = runs / case / f"{arm}-{cname}"
                code, err = timed(f"{case} {arm} {cname}", "calibrate", cfg[cname],
                                  stores[arm], "--run-dir", srun)  # fmt: skip
                one = {"exit": code}
                if code or crec.get(f"msv2_{cname}_exit"):
                    one["error"] = err
                    arec[cname] = one
                    continue
                s_sum = summary_of(srun)
                m_sum = summary_of(runs / case / f"msv2-{cname}")
                one["K1"] = k1(m_sum, s_sum, freq_sorted=case == "c14")
                if case in DECIDING:
                    teeth = []
                    if arm == "xradio" and case in K4_WEIGHT and cname == "cal":
                        teeth.append("own_weight")
                    if cname == "cal-model":
                        teeth.append("data_as_model")
                    one["K0"] = k0(ms, stores[arm], cfg[cname], s_sum, teeth)
                arec[cname] = one
            if case in K2_CASES:
                base = solutions(summary_of(runs / case / f"{arm}-cal"))
                k2 = {}
                for cname in ("cal-p2", "cal-chunks"):
                    srun = runs / case / f"{arm}-{cname}"
                    code, err = timed(f"{case} {arm} {cname}", "calibrate", cfg[cname],
                                      stores[arm], "--run-dir", srun)  # fmt: skip
                    if code:
                        k2[cname] = {"exit": code, "error": err, "holds": False}
                        continue
                    s = summary_of(srun)
                    other = solutions(s)
                    same = sorted(other) == sorted(base) and all(
                        other[k][0]["gains_sha256"] == base[k][0]["gains_sha256"]
                        and other[k][0]["iterations"] == base[k][0]["iterations"]
                        and other[k][0]["converged_fraction"]
                        == base[k][0]["converged_fraction"]
                        and all(
                            other[k][1][v].tobytes() == base[k][1][v].tobytes()
                            for v in ("gains", "flags", "gain_time", "gain_freq")
                        )
                        for k in base
                    )
                    k2[cname] = {
                        "holds": same,
                        "processes": s["chunking"].get("processes"),
                        "max_chunks": max(
                            p["chunks"] for p in s["chunking"]["partitions"]
                        ),
                    }
                arec["K2"] = k2
            crec["arms"][arm] = arec
        result["cases"][case] = crec
    # K3: refusals on c5's (and c9's) stores, then every input unchanged.
    k3 = {"refusals": {}}
    for arm in ARMS:
        c5 = inputs["c5"][1][arm]
        c9 = inputs["c9"][1][arm]
        trials = [
            ("G term", "calibrate", cfg["refuse-G"], c5),
            ("setjy", "calibrate", cfg["refuse-setjy"], c5),
            ("field id", "calibrate", cfg["refuse-id"], c5),
            ("two windows (c9)", "calibrate", cfg["cal"], c9),
            ("apply", "apply", cfg["cal"], c5),
        ]
        out = {}
        for label, stage, config_path, store in trials:
            rdir = (
                runs
                / "refuse"
                / arm
                / label.replace(" ", "-").replace("(", "").replace(")", "")
            )
            code, err = timed(f"refuse {arm} {label}", stage, config_path, store,
                              "--run-dir", rdir)  # fmt: skip
            out[label] = {
                "exit": code,
                "no_state": not (rdir / "state.json").exists(),
                "message": err.strip().splitlines()[-1][:300] if err.strip() else "",
            }
        code, err = timed(f"config check {arm}", "config", "check", cfg["cal"], c5,
                          "--stage", "calibrate")  # fmt: skip
        out["config check (exit 0)"] = {"exit": code}
        k3["refusals"][arm] = out
    after = {}
    for case, (ms, stores) in inputs.items():
        after[str(ms)] = tree_hash(ms)
        for arm in ARMS:
            after[str(stores[arm])] = tree_hash(stores[arm])
    k3["stores_unchanged"] = {
        arm: all(before[str(s[arm])] == after[str(s[arm])] for _, s in inputs.values())
        for arm in ARMS
    }
    k3["ms_unchanged"] = all(
        before[str(m)] == after[str(m)] for m, _ in inputs.values()
    )
    result["K3"] = k3
    result["seconds"] = round(time.perf_counter() - t_all, 2)
    result["outcome"] = outcome(result)
    receipt = HERE / f"receipt-{run}.json"
    receipt.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result["outcome"], indent=1))


def outcome(result):
    """Section 5's rule per arm."""
    out = {}
    for arm in ARMS:
        k0s, k1s, k4 = [], [], []
        for case in DECIDING:
            arec = result["cases"][case]["arms"][arm]
            for cname, one in arec.items():
                if cname == "K2":
                    continue
                k0s.append(bool(one.get("K0", {}).get("holds")))
                k1s.append(bool(one.get("K1", {}).get("holds")))
                for t in ("own_weight", "data_as_model"):
                    tooth = one.get("K0", {}).get(f"K4_{t}")
                    if tooth is not None:
                        k4.append(tooth["holds"])
        k2 = all(
            v["holds"]
            for case in K2_CASES
            for v in result["cases"][case]["arms"][arm].get("K2", {}).values()
        ) and all("K2" in result["cases"][c]["arms"][arm] for c in K2_CASES)
        ref = result["K3"]["refusals"][arm]
        k3 = (
            result["K3"]["stores_unchanged"][arm]
            and all(
                v["exit"] == 2 and v["no_state"]
                for k, v in ref.items()
                if not k.startswith("config check")
            )
            and ref["config check (exit 0)"]["exit"] == 0
        )
        need_k4 = 3 if arm == "xradio" else 1  # c11 and c12 own weight, c11 model
        k4_ok = len(k4) == need_k4 and all(k4)
        K0, K1 = all(k0s) and bool(k0s), all(k1s) and bool(k1s)
        if K0 and K1 and k2 and k3 and k4_ok:
            verdict = "pass"
        elif K0 and k2 and k3 and k4_ok:
            verdict = "order not accepted"
        else:
            verdict = "fail"
        out[arm] = {"K0": K0, "K1": K1, "K2": k2, "K3": k3, "K4": k4_ok,
                    "verdict": verdict}  # fmt: skip
    return out


def main(argv):
    if len(argv) >= 2 and argv[0] == "copy":
        copy(Path(argv[1]))
    elif len(argv) >= 3 and argv[0] == "measure":
        measure(Path(argv[1]), argv[2])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
