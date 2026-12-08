# SPDX-License-Identifier: MIT
"""diag.py: the MFImage diagnostic runs of research/v5-obit.md section 12 (post hoc, 2026-12-08).

Reuses the V5 nash execution layer (../v5-obit-scripts/nash/v5_nash.py) and the frozen MFImage
input (../v5-obit-scripts/v5_run.py, inp) with this task's run root, and changes one MFImage
input key (or one WSClean argument) per arm.

    diag.py convert                           pilot MS -> Obit uvtab (as V5)
    diag.py check-a                           V5 conversion check (a)
    diag.py o NAME NITER J [KEY=TYP:V,V ...]  MFImage arm: the frozen pilot input with overrides
    diag.py w NAME J [wsclean args ...]       WSClean arm: V5's pilot arguments, extra args last

Every arm is called under the heavy lock by the caller, nice 19 and ionice -c3.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path.home() / "rang-data/outputs/20261208-mfimage-diag"
os.environ.setdefault("V5_OUT", str(ROOT))
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v5-obit-scripts" / "nash"))
import v5_nash as v5n

v5n.STAGE = Path.home() / "Build/tmp/20261208-mfimage-diag/stage"
frozen = v5n.frozen
DS = "P"


def override(text: str, keys: dict[str, tuple[str, list[str]]]) -> str:
    """Replace (or append) $Key blocks of an MFImage input file."""
    lines = text.splitlines()
    out, i, seen = [], 0, set()
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("$Key = "):
            name = ln.split()[2]
            j = i + 1
            while j < len(lines) and not lines[j].startswith("$Key = "):
                j += 1
            if name in keys:
                seen.add(name)
                out += block(name, *keys[name])
            else:
                out += lines[i:j]
            i = j
        else:
            out.append(ln)
            i += 1
    for name, spec in keys.items():
        if name not in seen:
            out += block(name, *spec)
    return "\n".join(out) + "\n"


def block(name: str, typ: str, vals: list[str]) -> list[str]:
    if typ == "Str":
        width = max(len(v) for v in vals)
        dim = f"({width},{len(vals)})" if len(vals) > 1 else f"({width})"
        return [f"$Key = {name} Str {dim}", *vals]
    return [f"$Key = {name} {typ} ({len(vals)})", " ".join(vals)]


def parse_keys(args: list[str]) -> dict[str, tuple[str, list[str]]]:
    keys = {}
    for a in args:
        name, _, rest = a.partition("=")
        typ, _, vals = rest.partition(":")
        keys[name] = (typ, vals.split(","))
    return keys


def finish(
    name: str, arm: str, d: Path, cmd: list, rc: int, outer: float, extra: dict
) -> int:
    (d / "load-after.txt").write_text("\n".join(v5n.load_probe()) + "\n")
    stats = v5n.time_v(d / "time.txt") if (d / "time.txt").exists() else {}
    stats["outer_wall_s"] = outer
    rec = {"run": name, "arm": arm, "ds": DS, "rc": rc, "host": "nash", "end": v5n.now(), **stats,
           "binary": v5n.WSIF if arm == "W" else v5n.OSIF, **extra,
           "sha256": {f.name: v5n.sha(f) for f in sorted(d.glob("*.fits"))}}  # fmt: skip
    (d / "timing.json").write_text(json.dumps(rec, indent=1) + "\n")
    with open(ROOT / "runs.tsv", "a") as f:
        f.write(f"{name}\t{rc}\t{stats.get('wall_s', float('nan')):.1f}\t"
                f"{stats.get('maxrss_gb', float('nan')):.2f}\t{v5n.now()}\n")  # fmt: skip
    print(f"{name} rc={rc} wall={stats.get('wall_s', float('nan')):.1f}s")
    return rc


def run_o(name: str, niter: str, j: str, keyargs: list[str]) -> int:
    d = ROOT / "runs" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "load-before.txt").write_text("\n".join(v5n.load_probe()) + "\n")
    keys = parse_keys(keyargs)
    text = override(frozen.inp(DS, int(j), niter=int(niter)), keys)
    (d / "mfimage.inp").write_text(text)
    S = v5n.STAGE / name
    shutil.rmtree(S, ignore_errors=True)
    (S / "uv").mkdir(parents=True)
    (S / "run").mkdir()
    shutil.copy2(
        v5n.UVDIR / f"{DS}.uvtab", S / "uv"
    )  # MFImage opens its input read-write
    shutil.copy2(d / "mfimage.inp", S / "run")
    os.sync()
    cmd = v5n.apptainer(v5n.OSIF, [(S / "uv", "/uv", "rw"), (S / "run", "/run", "rw")],
                        ["timeout", "28800", "/usr/bin/time", "-v", "-o", "/run/time.txt", "MFImage",
                         "-input", "/run/mfimage.inp", "-output", "/run/mfimage.out", "-pgmNumber", "1"])  # fmt: skip
    (d / "cmd.txt").write_text(" ".join(map(str, cmd)) + "\n")
    t = time.perf_counter()
    rc = v5n.sh(cmd, d / "log.txt")
    outer = time.perf_counter() - t
    for f in (S / "run").iterdir():
        if f.is_file() and not f.name.endswith(".uvtab"):
            shutil.copy2(f, d)
    shutil.rmtree(S, ignore_errors=True)
    return finish(
        name,
        "O",
        d,
        cmd,
        rc,
        outer,
        {"niter": int(niter), "j": int(j), "overrides": keyargs},
    )


def run_w(name: str, j: str, extra: list[str]) -> int:
    d = ROOT / "runs" / name
    (d / "tmp").mkdir(parents=True, exist_ok=True)
    (d / "load-before.txt").write_text("\n".join(v5n.load_probe()) + "\n")
    ms = v5n.MS[DS]
    common = frozen.common(DS, int(j))
    if "--no-fit" in extra:  # diagnostic: join channels without the spectral polynomial
        extra = [a for a in extra if a != "--no-fit"]
        k = common.index("-fit-spectral-pol")
        common = common[:k] + common[k + 2 :]
    cmd = v5n.apptainer(v5n.WSIF, [(ms.parent, "/data", "ro"), (d, "/run", "rw")],
                        ["/usr/bin/time", "-v", "-o", "/run/time.txt", "wsclean", "-gridder", "wgridder",
                         "-pol", "I", "-no-update-model-required", "-temp-dir", "/run/tmp",
                         *common, "-mgain", "0.8", *extra, "-name", "/run/w",
                         f"/data/{ms.name}"], env={"OMP_NUM_THREADS": j})  # fmt: skip
    (d / "cmd.txt").write_text(" ".join(map(str, cmd)) + "\n")
    t = time.perf_counter()
    rc = v5n.sh(cmd, d / "log.txt")
    outer = time.perf_counter() - t
    shutil.rmtree(d / "tmp", ignore_errors=True)
    return finish(name, "W", d, cmd, rc, outer, {"j": int(j), "extra": extra})


def main() -> None:
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "convert":
        sys.exit(v5n.convert(DS))
    elif mode == "check-a":
        (ROOT / "select").mkdir(exist_ok=True)
        sys.exit(v5n.check_a(DS))
    elif mode == "o":
        sys.exit(run_o(args[0], args[1], args[2], args[3:]))
    elif mode == "w":
        sys.exit(run_w(args[0], args[1], args[2:]))
    raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
