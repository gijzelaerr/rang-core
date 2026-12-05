# SPDX-License-Identifier: MIT
"""Score the provenance checker on planted defects (research/provenance-check.md,
sections 6 and 7).

    python tools/provenance_score.py dev --seed dev-0 [--seed dev-1 ...]
    python tools/provenance_score.py heldout      # once, on a clean tree

`heldout` is the protocol's one read: it refuses a dirty tree, an existing
result and a manifest whose hash is not the registered one.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import provenance_check
import provenance_inject as inject

REGISTERED = "36de00675a2018d64324a65c89fb8b30aeaa0b182b715f8430038021f9a659c1"
RESULTS = ROOT / "research" / "results" / "provenance-check"
BAR = ("W", "O", "S", "D")


def _flags(text):
    start = time.perf_counter()
    report = provenance_check.check_text(text, ROOT)
    return report.flags, time.perf_counter() - start


def score_note(clean, injected, defects):
    """One note's detections, false alarms, time and uncited share."""
    clean_flags, t_clean = _flags(clean)
    flags, t_injected = _flags(injected)
    lines = injected.split("\n")
    hit_flags, rows = set(), []
    for defect in defects:
        found = False
        for part in defect["parts"]:
            for n, flag in enumerate(flags):
                if (
                    flag.line == part["line"]
                    and flag.start < part["end"]
                    and part["start"] < flag.end
                ):
                    found = True
                    hit_flags.add(n)
        rows.append(
            {
                "class": defect["class"],
                "substituted_for": defect.get("substituted_for"),
                "sig": defect["sig"],
                "chance_cited": defect.get("chance_cited", False),
                "line": defect["parts"][0]["line"],
                "old": defect["parts"][0]["old"],
                "new": defect["parts"][0]["new"],
                "detected": found,
            }
        )
    on_clean = {(f.line, f.text) for f in clean_flags}
    extra = [
        f
        for n, f in enumerate(flags)
        if n not in hit_flags and (f.line, f.text) not in on_clean
    ]
    tokens = [t for t in inject.tokens(clean) if t.sig >= inject.MIN_SIG]
    cited = inject.cited(clean, ROOT)
    return {
        "defects": rows,
        "clean_flags": [
            {"line": f.line, "text": f.text, "kind": f.kind, "why": f.why}
            for f in clean_flags
        ],
        "extra_flags": [
            {
                "line": f.line,
                "text": f.text,
                "kind": f.kind,
                "why": f.why,
                "is": lines[f.line - 1],
            }
            for f in extra
        ],
        "false_alarms": len(clean_flags) + len(extra),
        "seconds": max(t_clean, t_injected),
        "tokens": len(tokens),
        "cited": len(cited),
    }


def summarise(notes):
    """The protocol's numbers over a set of scored notes."""
    defects = [d for n in notes.values() for d in n["defects"]]
    bar = [d for d in defects if d["class"] in BAR]
    misses = sum(not d["detected"] for d in bar)

    def recall(rows):
        return [sum(d["detected"] for d in rows), len(rows)]

    alarms = [n["false_alarms"] for n in notes.values()]
    tokens = sum(n["tokens"] for n in notes.values())
    cited = sum(n["cited"] for n in notes.values())
    out = {
        "notes": len(notes),
        "bar_defects": len(bar),
        "bar_detected": len(bar) - misses,
        "bar_misses": misses,
        "misses_allowed": int(0.05 * len(bar)),
        "recall": (len(bar) - misses) / len(bar) if bar else None,
        "false_alarms_mean": sum(alarms) / len(alarms),
        "false_alarms_max": max(alarms),
        "false_alarms_per_note": dict(zip(notes, alarms)),
        "seconds_max": max(n["seconds"] for n in notes.values()),
        "uncited_share": 1 - cited / tokens,
        "recall_by_class": {
            c: recall([d for d in defects if d["class"] == c]) for c in "WOUSD"
        },
        "recall_sig3": recall([d for d in bar if d["sig"] == 3]),
        "recall_sig4plus": recall([d for d in bar if d["sig"] >= 4]),
        "recall_not_chance_cited": recall([d for d in bar if not d["chance_cited"]]),
    }
    out["met_recall"] = misses <= out["misses_allowed"]
    out["met_false_alarms"] = out["false_alarms_mean"] <= 1.0
    out["met_time"] = out["seconds_max"] <= 10.0
    if not (out["met_recall"] and out["met_false_alarms"]):
        out["outcome"] = "not useful"
    elif not out["met_time"]:
        out["outcome"] = "not useful (time)"
    else:
        out["outcome"] = "partly useful" if out["uncited_share"] > 0.5 else "useful"
    return out


def score_directory(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    notes = {}
    for name, entry in manifest["notes"].items():
        clean = (directory / f"{name}.clean").read_bytes().decode("utf-8")
        injected = (directory / f"{name}.injected").read_bytes().decode("utf-8")
        notes[name] = score_note(clean, injected, entry["defects"])
    return manifest, notes


def git(*args):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    dev = sub.add_parser("dev")
    dev.add_argument("--seed", action="append")
    dev.add_argument("--out", type=Path)
    dev.add_argument("--verbose", action="store_true")
    sub.add_parser("heldout")
    sub.add_parser("posthoc")  # after the read: the current checker on the same copies
    a = p.parse_args(argv)

    if a.command == "dev":
        notes = {}
        for seed in a.seed or ["dev-0"]:
            _, scored = score_directory(inject.OUT / "dev" / seed)
            notes.update({f"{seed}/{name}": v for name, v in scored.items()})
        summary = summarise(notes)
        if a.verbose:
            for name, note in notes.items():
                for d in note["defects"]:
                    mark = "hit " if d["detected"] else "MISS"
                    print(
                        f"{mark} {d['class']} {name}:{d['line']} {d['old']} -> {d['new']}"
                    )
                for f in note["clean_flags"]:
                    print(
                        f"FA(clean) {name}:{f['line']} {f['text']} {f['kind']} {f['why']}"
                    )
                for f in note["extra_flags"]:
                    print(
                        f"FA(extra) {name}:{f['line']} {f['text']} {f['kind']} {f['why']}"
                    )
        print(json.dumps(summary, indent=1))
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "commit": git("rev-parse", "HEAD"),
                "summary": summary,
                "notes": notes,
            }
            a.out.write_text(
                json.dumps(data, indent=1, ensure_ascii=False) + "\n", "utf-8"
            )
        return

    directory = inject.OUT / "heldout"
    result = RESULTS / "heldout.json"
    if a.command == "posthoc":
        if not result.exists():
            sys.exit("post hoc scores exist only after the read")
        _, notes = score_directory(directory)
        out = {"checker_commit": git("rev-parse", "HEAD"), "post_hoc": True}
        out |= {"summary": summarise(notes), "notes": notes}
        text = json.dumps(out, indent=1, ensure_ascii=False) + chr(10)
        (RESULTS / "heldout-posthoc.json").write_text(text, "utf-8")
        print(json.dumps(out["summary"], indent=1))
        return
    if result.exists():
        sys.exit("the held-out set has been read; there is one read")
    if git("status", "--porcelain"):
        sys.exit("the tree is not clean: commit the frozen checker first")
    data = (directory / "manifest.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != REGISTERED:
        sys.exit("the manifest is not the registered one")
    _manifest, notes = score_directory(directory)
    summary = summarise(notes)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "heldout-manifest.json").write_bytes(data)
    out = {
        "checker_commit": git("rev-parse", "HEAD"),
        "summary": summary,
        "notes": notes,
    }
    result.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", "utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
