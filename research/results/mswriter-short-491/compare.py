"""compare.py <tools-dir> <expect-arm-dir> <arm-dir>...: dev_bench's own
comparison (`differences` in bench.json, every stage's files and the MS
after each stage), then the stage files again with dev_bench's `_stable`
and the arm's build identity also dropped: the `gemclean` launcher path and
`gemclean_sha256` (the hash of that arm's own build) in summary.json, and
the worktree path. Prints one line per arm."""

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("db", Path(sys.argv[1]) / "dev_bench.py")
db = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db)
BUILD = {"gemclean", "gemclean_sha256"}


def strip(v):
    if isinstance(v, dict):
        return {k: strip(x) for k, x in v.items() if k not in BUILD}
    if isinstance(v, list):
        return [strip(x) for x in v]
    if isinstance(v, str):
        for w in (
            "/home/gijs/Worktrees/rang/mswriter-short-491-main",
            "/home/gijs/Worktrees/rang/mswriter-short-491",
        ):
            v = v.replace(w, "<worktree>")
    return v


def hashes(arm):
    out, run = {}, arm / "run"
    for p in sorted(run.rglob("*")):
        if (
            not p.is_file()
            or p.name in db.UNHASHED
            or p.name.endswith(".log")
            or p.relative_to(run).parts[0] == "receipts"
        ):
            continue
        key = str(p.relative_to(run))
        if p.suffix == ".json":
            try:
                data = json.loads(p.read_text())
            except ValueError:
                out[key] = db.sha256_file(p)
                continue
            text = json.dumps(strip(db._stable(data, str(arm))), sort_keys=True)
            out[key] = hashlib.sha256(text.encode()).hexdigest()
        else:
            out[key] = db.sha256_file(p)
    return out


ref_dir = Path(sys.argv[2])
ref = hashes(ref_dir)
for a in map(Path, sys.argv[3:]):
    b = json.loads((a / "bench.json").read_text())
    h = hashes(a)
    norm = sorted(k for k in set(ref) | set(h) if ref.get(k) != h.get(k))
    nonsummary = [
        d
        for d in b.get("differences", [])
        if not d.split(":")[0].endswith("summary.json")
    ]
    print(
        f"{a.name}: dev_bench differences {len(b.get('differences', []))} {b.get('differences')} | "
        f"other than summary.json {nonsummary} | stage files normalised {norm} ({len(h)} files)"
    )
