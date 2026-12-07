"""F8 arm D (research/f8-flagger.md, amendment F8-2 item 6): E2-N's block 1735268787
through DL2's own route, unchanged: metadata and the subset plan (DL2's `dl2_meta.probe`
and `dl2_plan.plan`, every calibrator scan and the middle three target scans) from the
local RDB, restricted to the scans E2-N's fetch holds; fetch markers for the local
chunks; then (shell) `dl2_run.py` converts and `dl2_teach.py` labels. Afterwards
`stage1` writes the stage-1-format manifest that `f6_shards.py --extra-blocks` reads.

Usage: python e2n_dl2.py prepare ROOT E2N_MVF DL2_SCRIPTS
       python e2n_dl2.py stage1 ROOT
No token or link is read: the RDB is a local file.
"""

import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path

CBID = "1735268787"


def _module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def prepare(root, mvf, scripts):
    root.mkdir(parents=True, exist_ok=True)
    (root / "mvf").mkdir(exist_ok=True)
    for name in (CBID, f"{CBID}-sdp-l0", f"{CBID}-sdp-l1-flags"):
        link = root / "mvf" / name
        if not link.exists():
            link.symlink_to(mvf / name)
    receipt = mvf / "fetch-receipt.json"
    rec = json.loads(receipt.read_text())
    sel = rec["selection"]
    fetched = set(
        json.loads(sel.replace("'", '"'))["scans"]
        if isinstance(sel, str)
        else sel["scans"]
    )
    meta_dir, plan_dir = root / "meta", root / "plan"
    meta_dir.mkdir(exist_ok=True)
    plan_dir.mkdir(exist_ok=True)
    mf = meta_dir / f"{CBID}.json"
    if not mf.exists():
        dm = _module(scripts / "dl2_meta.py", "dl2_meta")
        info = dm.probe(str(mvf / CBID / f"{CBID}_sdp_l0.full.rdb"))
        mf.write_text(json.dumps(info, indent=1, default=str))
    meta = json.loads(mf.read_text())
    dp = _module(scripts / "dl2_plan.py", "dl2_plan")
    scans = dp.plan(meta)
    used = [s for s in scans if s["scan"] in fetched]
    out = {
        "cbid": CBID,
        "split": "train",  # F8 section 2: E2-N's block is F8 training data (arm D)
        "meta_sha256": hashlib.sha256(mf.read_bytes()).hexdigest(),
        "channels": meta["channels"],
        "antennas": len(meta["antennas"]),
        "dump_period_s": meta["dump_period_s"],
        "cross_products": meta["cross_products"],
        "scans": used,
        "dumps": sum(s["dumps"] for s in used),
        "f8_note": {
            "plan_scans": [s["scan"] for s in scans],
            "fetched_scans": sorted(fetched),
            "dropped_not_fetched": [
                s["scan"] for s in scans if s["scan"] not in fetched
            ],
        },
    }
    (plan_dir / f"{CBID}.json").write_text(json.dumps(out, indent=1) + "\n")
    done = root / "done" / CBID
    done.mkdir(parents=True, exist_ok=True)
    rsha = hashlib.sha256(receipt.read_bytes()).hexdigest()
    for s in used:
        m = done / f"fetch-{s['scan']}.done"
        if not m.exists():
            m.write_text(
                f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} local E2-N fetch {rsha}\n"
            )
    print(json.dumps(out["f8_note"] | {"scans": len(used)}))


def stage1(root):
    block = json.loads((root / "manifests" / f"{CBID}.json").read_text())
    entries = []
    for s in block["scans"]:
        n = int(s["scan"])
        lab = root / "labels" / "rang" / CBID / f"scan{n:03d}"
        if "ms_hash" not in s or not (lab / "flag.npy").exists():
            raise SystemExit(f"scan {n} is not converted and labelled")
        entries.append(
            {
                "cbid": CBID,
                "split": "train",
                "scan": n,
                "class": s["class"],
                "target": s["target"],
                "rows": s["rows"],
                "ms": f"ms/{CBID}/scan{n:03d}.ms",
                "ms_hash": s["ms_hash"],
                "labels": ["rang", "aoflagger"],
            }
        )
    out = {
        "entries": entries,
        "written_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (root / "manifests" / "stage1.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(entries)} entries")


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        stage1(Path(sys.argv[2]))
