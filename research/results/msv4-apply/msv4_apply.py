# SPDX-License-Identifier: MIT
"""M9, apply on an MSv4 store (research/msv4-apply.md).

    measure ROOT RUN    A0 to A4 and the reported measures; receipt
                        research/results/msv4-apply/receipt-RUN.json

ROOT is `D:/rang/outputs/20261129-msv4-stages` (M8's, inputs copied there by
`msv4_calibrate.py copy`); every run writes fresh copies under
ROOT/apply-RUN. Row mapping: M5's (`msv4_m3m2._pick`).
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "msv4-calibrate"))
sys.path.insert(0, str(HERE.parent / "msv4-interop"))
import msv4_calibrate as m8  # noqa: E402
import msv4_interop as h  # noqa: E402
import msv4_m3m2 as m3  # noqa: E402

ARMS = m8.ARMS
DECIDING = m8.DECIDING
REPORTED = ("c14",)
A2_CASES = ("c5", "c6x")
TOL = 1e-6

APPLY = """\
apply:
  targets: [{field: [all], tables: [TA, TB]}]
"""


def config_text(data="", extra=""):
    return (
        f"version: 1\n{data}run: {{stages: [calibrate, apply]}}\n"
        + m8.config_text().split("\n", 1)[1]
        + APPLY
        + extra
    )


CONFIGS = {
    "apply": config_text(),
    "apply-p2": config_text(data="data: {processes: 2, threads: 2}\n"),
    "apply-chunks": config_text(data="data: {chunk_rows: 7}\n"),
    "refuse-column": config_text(extra="  column: MODEL_DATA\n"),
    "refuse-parang": config_text(extra="  parang: true\n"),
    "refuse-reweight": config_text(extra="  reweight: {mode: residual}\n"),
}


def files(path):
    import hashlib

    return {
        p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(Path(path).rglob("*"))
        if p.is_file()
    }


def mapping(ms, store):
    """(store row -> MS row, MS channel -> store channel) by M5's mapping."""
    import numpy as np
    from rang import msv4

    ref = h._ms_reference(ms)
    ps = msv4.open_processing_set(store)
    out, chan, offset, fails = [], None, 0, []
    for name in ps.names:
        part = ps.partition(name)
        rows = part.rows()
        msrows, pick, ch, fallback, f = m3._pick(part, rows, ref, 0)
        fails += f + ([f"{name}: {fallback} fallbacks"] if fallback else [])
        s2m = np.full(len(rows["TIME"]), -1, np.int64)
        ok = pick >= 0
        s2m[pick[ok]] = msrows[ok]
        out.append(s2m)
        chan = ch
        offset += len(rows["TIME"])
    return np.concatenate(out), chan, fails


def store_cells(store):
    import numpy as np
    from rang import msv4

    source = msv4.StoreSource(store)
    rows = np.arange(source.nrows)
    return source.getcol_rows("CORRECTED_DATA", rows), source.getcol_rows("FLAG", rows)


def ms_cells(ms):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        return t.getcol("CORRECTED_DATA"), t.getcol("FLAG")


def compare(ms, store, exact):
    """A0 (exact) or A1 (FLAG exact, corrected within TOL) of one store."""
    import numpy as np

    s2m, chan, fails = mapping(ms, store)
    sc, sf = store_cells(store)
    mc, mf = ms_cells(ms)
    rec = {"mapping_failures": fails[:5], "unmapped": int((s2m < 0).sum())}
    ok = s2m >= 0
    want_c, want_f = mc[s2m[ok]], mf[s2m[ok]]
    got_c, got_f = sc[ok][:, chan], sf[ok][:, chan]
    rec["flag_equal"] = got_f.tobytes() == want_f.tobytes()
    rec["corrected_bit_identical"] = got_c.tobytes() == want_c.tobytes()
    scale = np.abs(want_c).reshape(len(want_c), -1).max(axis=1)
    diff = (
        np.abs(got_c.astype(np.complex128) - want_c)
        .reshape(len(want_c), -1)
        .max(axis=1)
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        rel = np.where(scale > 0, diff / scale, np.where(diff > 0, np.inf, 0.0))
    rec["max_row_relative_difference"] = float(np.nanmax(rel)) if len(rel) else None
    rec["within_tolerance"] = bool(np.all(rel <= TOL))
    good = not fails and rec["unmapped"] == 0 and rec["flag_equal"]
    rec["holds"] = good and (
        rec["corrected_bit_identical"] if exact else rec["within_tolerance"]
    )
    return rec


def a0(ms_run, store, config_path, conjugate_tb=False):
    """The store's apply (the stage's own `rang.msv4` functions) with the
    MSv2 run's tables, on `store` (a fresh copy)."""
    from rang import core_config, core_pipeline, msv4
    from rang.formats import quartical_store

    config = core_config.validate_file(config_path, ["calibrate", "apply"])
    info = msv4.calibrate_info(store, config)
    made = {t["name"]: t for t in m8.summary_of(ms_run)["tables"]}
    msv4.ensure_corrected(store)
    source = msv4.StoreSource(store)
    writer = msv4.StoreWriter(store, source)
    targets = core_pipeline.apply_targets(
        config, info, core_pipeline.complex_fields(config, info)
    )
    original = quartical_store.Partition.gains_2x2
    for fields, names, _ in targets:
        for k, name in enumerate(names):
            t = made[name]
            if conjugate_tb and name == "TB":
                quartical_store.Partition.gains_2x2 = lambda self: original(self).conj()
            try:
                msv4.apply_complex(
                    source, writer, t["store"], name, (t["solint"], t["freqint"]), info,
                    fields, input_column="DATA" if k == 0 else "CORRECTED_DATA",
                )  # fmt: skip
            finally:
                quartical_store.Partition.gains_2x2 = original


def measure(root, run):
    import numpy as np
    import rang
    import xarray
    import zarr
    from rang import msv4

    root = Path(root)
    work = root / f"apply-{run}"
    if work.exists():
        raise SystemExit(f"{work} exists: number a new run")
    work.mkdir(parents=True)
    cfg = {}
    for name, text in CONFIGS.items():
        cfg[name] = work / f"{name}.yaml"
        cfg[name].write_text(text, encoding="utf-8")
    inputs = m8.paths(root)
    result = {
        "note": "research/msv4-apply.md",
        "root": str(root),
        "work": str(work),
        "code": m8._commit(),
        "rang": rang.__file__,
        "versions": {
            "numpy": np.__version__,
            "xarray": xarray.__version__,
            "zarr": zarr.__version__,
        },  # fmt: skip
        "host": os.environ.get("COMPUTERNAME"),
        "tolerance": TOL,
        "configs": CONFIGS,
        "cases": {},
        "timings": [],
    }
    t_all = time.perf_counter()

    def timed(label, *argv):
        code, sec, err = m8.cli(*argv)
        result["timings"].append({"run": label, "exit": code, "seconds": sec})
        print(f"{label}: exit {code} in {sec} s", flush=True)
        return code, err

    def fresh(src, dst):
        shutil.copytree(src, dst)
        return dst

    for case in DECIDING + REPORTED:
        ms_in, stores = inputs[case]
        cdir = work / case
        ms = fresh(ms_in, cdir / "ms" / f"{case}.ms")
        code, err = timed(f"{case} msv2", "run", cfg["apply"], ms, "--run-dir",
                          cdir / "ms-run")  # fmt: skip
        crec = {"msv2_exit": code, "arms": {}}
        if code:
            crec["msv2_error"] = err
            result["cases"][case] = crec
            continue
        for arm in ARMS:
            arec = {}
            before = files(stores[arm])
            # A0: the MSv2 run's tables applied on a fresh store copy.
            s0 = fresh(stores[arm], cdir / arm / "a0.ps.zarr")
            try:
                a0(cdir / "ms-run", s0, cfg["apply"])
                arec["A0"] = compare(ms, s0, exact=True)
            except Exception as exc:  # noqa: BLE001
                arec["A0"] = {"holds": False, "error": f"{type(exc).__name__}: {exc}"}
            s4 = fresh(stores[arm], cdir / arm / "a4.ps.zarr")
            try:
                a0(cdir / "ms-run", s4, cfg["apply"], conjugate_tb=True)
                r = compare(ms, s4, exact=True)
                arec["A4"] = {"differs": not r["corrected_bit_identical"],
                              "holds": not r["corrected_bit_identical"]}  # fmt: skip
            except Exception as exc:  # noqa: BLE001
                arec["A4"] = {"holds": False, "error": f"{type(exc).__name__}: {exc}"}
            # A1: the store chain.
            s1 = fresh(stores[arm], cdir / arm / "chain.ps.zarr")
            code, err = timed(f"{case} {arm} chain", "run", cfg["apply"], s1)
            if code:
                arec["A1"] = {"holds": False, "exit": code, "error": err}
                arec["A3"] = {"holds": False}
                crec["arms"][arm] = arec
                continue
            arec["A1"] = compare(ms, s1, exact=False)
            chain = store_cells(s1)
            # A3: what is written, versions, restore, forced rerun, read-back.
            after = files(s1)
            had = (
                "corrected"
                in msv4.open_processing_set(stores[arm])
                .tree[msv4.open_processing_set(stores[arm]).names[0]]
                .attrs["data_groups"]
            )
            changed = sorted(k for k in after if before.get(k) != after[k])
            lost = sorted(set(before) - set(after))
            allowed = []
            for k in changed:
                parts = k.split("/")
                corrected = len(parts) > 1 and parts[1] in (
                    "VISIBILITY_CORRECTED",
                    "FLAG",
                )
                meta = k == "zarr.json" or (len(parts) == 2 and parts[1] == "zarr.json")
                allowed.append(corrected or (meta and not had))
            versions = Path(str(s1) + ".flagversions")
            listed = (versions / "FLAG_VERSION_LIST").read_text("utf-8")
            journal = json.loads((versions / "rang-writeback.json").read_text("utf-8"))
            ps = msv4.open_processing_set(s1)
            readback = all(
                ps.partition(n, "corrected").weight_variable
                == ps.partition(n).weight_variable
                for n in ps.names
            )
            code, err = timed(f"{case} {arm} rerun", "run", cfg["apply"], s1,
                              "--force", "apply")  # fmt: skip
            again = store_cells(s1)
            rerun = code == 0 and all(
                a.tobytes() == b.tobytes() for a, b in zip(chain, again)
            )
            from rang import msv4_flags

            msv4_flags.restore_flags(s1, "rang_original")
            restored = files(s1)
            flag_files = [k for k in before if k.split("/")[1:2] == ["FLAG"]]
            restore_ok = all(restored.get(k) == before[k] for k in flag_files)
            arec["A3"] = {
                "had_corrected_group": had,
                "changed_files": len(changed),
                "unexpected_changes": [k for k, ok in zip(changed, allowed) if not ok][
                    :10
                ],
                "removed_files": lost[:10],
                "versions_listed": [l.split(" : ")[0] for l in listed.splitlines()],
                "journal_state": journal.get("state"),
                "journal_written": journal.get("written"),
                "corrected_weight_is_W": readback,
                "forced_rerun_bit_identical": rerun,
                "restore_original_flags": restore_ok,
            }
            arec["A3"]["holds"] = (
                all(allowed)
                and not lost
                and "rang_original" in listed
                and "rang_apply_" in listed
                and journal.get("state") in ("closed", "restored")
                and readback
                and rerun
                and restore_ok
            )
            if case in A2_CASES:
                a2 = {}
                for cname in ("apply-p2", "apply-chunks"):
                    s2 = fresh(stores[arm], cdir / arm / f"{cname}.ps.zarr")
                    code, err = timed(f"{case} {arm} {cname}", "run", cfg[cname], s2)
                    other = store_cells(s2) if code == 0 else None
                    a2[cname] = {
                        "exit": code,
                        "holds": other is not None
                        and all(
                            a.tobytes() == b.tobytes() for a, b in zip(chain, other)
                        ),
                    }
                arec["A2"] = a2
            crec["arms"][arm] = arec
        result["cases"][case] = crec
    # Refusals on fresh c5 copies (part of A3).
    refusals = {}
    for arm in ARMS:
        out = {}
        trials = [(n, "run", cfg[n]) for n in ("refuse-column", "refuse-parang",
                                                  "refuse-reweight")]  # fmt: skip
        trials.append(("image", "image", cfg["apply"]))
        for label, stage, config_path in trials:
            s = fresh(inputs["c5"][1][arm], work / "refuse" / arm / f"{label}.ps.zarr")
            before = files(s)
            code, err = timed(f"refuse {arm} {label}", stage, config_path, s)
            out[label] = {
                "exit": code,
                "unchanged": files(s) == before,
                "no_state": not (Path(str(s) + ".rang-run") / "state.json").exists(),
                "message": err.strip().splitlines()[-1][:300] if err.strip() else "",
            }
        refusals[arm] = out
    result["refusals"] = refusals
    result["seconds"] = round(time.perf_counter() - t_all, 2)
    result["outcome"] = outcome(result)
    (HERE / f"receipt-{run}.json").write_text(
        json.dumps(result, indent=1, default=str), encoding="utf-8"
    )
    print(json.dumps(result["outcome"], indent=1))


def outcome(result):
    out = {}
    for arm in ARMS:
        recs = [
            result["cases"][c]["arms"].get(arm, {})
            for c in DECIDING
            if c in result["cases"]
        ]
        ok = len(recs) == len(DECIDING) and all(
            result["cases"][c].get("msv2_exit") == 0 for c in DECIDING
        )
        a0 = ok and all(r.get("A0", {}).get("holds") for r in recs)
        a1 = ok and all(r.get("A1", {}).get("holds") for r in recs)
        a2 = all(
            v["holds"]
            for c in A2_CASES
            for v in result["cases"][c]["arms"]
            .get(arm, {})
            .get("A2", {"x": {"holds": False}})
            .values()
        )
        ref = result["refusals"][arm]
        a3 = (
            ok
            and all(r.get("A3", {}).get("holds") for r in recs)
            and all(v["exit"] == 2 and v["unchanged"] for v in ref.values())
        )
        a4 = ok and all(r.get("A4", {}).get("holds") for r in recs)
        verdict = "pass" if a0 and a1 and a2 and a3 and a4 else "fail"
        out[arm] = {
            "A0": a0,
            "A1": a1,
            "A2": a2,
            "A3": a3,
            "A4": a4,
            "verdict": verdict,
        }
    return out


def main(argv):
    if len(argv) >= 3 and argv[0] == "measure":
        measure(Path(argv[1]), argv[2])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
