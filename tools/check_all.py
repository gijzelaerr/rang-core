# SPDX-License-Identifier: MIT
"""The full local check from any worktree, set up correctly, under the heavy lock.

    python tools/check_all.py            # the full check (python -m snel.check)
    python tools/check_all.py --quick    # lint, clippy, Rust tests, pytest, gates, Linux leg
    python tools/check_all.py --dry-run  # show what would run
    python tools/check_all.py -- --only ruff,pytest   # extra snel.check arguments

Any Python 3.10+ starts it, from PowerShell, cmd or Git Bash; it re-runs
itself with the worktree's own venv. In order (research/speedup-tools.md):

1. **venv**: `<worktree>/.venv`; if missing, `uv venv` and the dependencies
   of every extra the check uses (`--extras`), without the package itself,
   which the check's `ext-build` step installs (`maturin develop --release`
   into this venv, with `VIRTUAL_ENV` forced to it so an outer venv never
   receives the extension).
2. **heavy lock**: the main checkout's `tools/heavy_lock.py`, shared,
   `--slots 8 --mem 12` (`--quick`: 4 and 8), `--priority normal`. Cargo gets
   `CARGO_BUILD_JOBS` equal to the slots. Under the heavy lock the check's own
   one-at-a-time lock is off (`RANG_CHECKALL_LOCKED=1`): the slots already
   account for the load, and that lock let a waiting check sit on 8 slots
   for hours behind another (2026-11-13). Do not wrap this script in
   `heavy_lock.py run`: it locks itself. If it starts inside a hold anyway
   (`RANG_HEAVY_LOCK_HELD` set by `heavy_lock.py run`), it runs inside that
   hold without queueing again, with a warning when it wants more than the
   hold (2026-11-14: the wrapped check sat at the back of the queue for five
   hours while its own wrapper held 4 slots idle).
3. **toolchain**: each target directory (`target`, `core/target`,
   `core/target/feature-gpu`, `core/py/target`) carries a stamp of
   `rustc +1.100.1 -vV`; a directory whose stamp differs, or that has no stamp
   and whose `.rustc_info.json` names only other compilers, is removed
   before the check. If the check still fails with E0514 (a crate compiled
   by an incompatible rustc), every target directory is removed and the
   check runs once more.
4. **archive**: `SNEL_ARCHIVE_OUTPUTS` is repaired or defaulted by
   `snel.check` itself (`archive_outputs`), so the gate finds the archive
   whichever shell started the check.
5. **C6w**: full local checks on Windows run both polarisation cases in
   WSL when the C6 inputs and CASA image are present. The Linux pytest
   selection is independent of this oracle.
6. **log**: `<worktree>/outputs/check/<UTC time>-<full|quick>.log` and
   `.json` (snel.check's per-step record); the last line is
   `check_all: PASS` or `check_all: FAIL`, with the log path.

`--quick` (for a session before it pushes): every step except the two gpu
steps, pytest on the whole suite as CI's `tests` job runs it (issue #429:
the selection by the diff it used before missed tests CI ran), the
gain-hash gate and the output-hash gate (about 40-50 s with the Sd case of #459
and the lightcurve case of #515, research/determinism-matrix.md). On Windows a Linux leg follows: the
Linux-only test files (`linux_only_tests`) the diff can affect
(`affected_tests`, by import closure) run in WSL on a mirror of the
worktree (`linux_script`), after CI's clippy on Linux when the diff
changes Rust; `--linux always|off` overrides. Details in
docs/agents/check-and-ci.md.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
TOOLCHAIN = "1.100.1"
TARGETS = ("target", "core/target", "core/target/feature-gpu", "core/py/target")
STAMP = ".snel-rustc-vV"
EXTRAS = (
    "pointing,beam,test,imaging,formats,casacure,docs,notebook,mcp,msv4,stimela-ninja,"
    "dask-hpc"
)
GPU_STEPS = ("core-clippy-gpu", "core-test-gpu")
INDEX = "https://pypi.org/simple"
HELD_VAR = "RANG_HEAVY_LOCK_HELD"  # set by heavy_lock.py run for its child


def venv_python(root: Path = ROOT) -> Path:
    win = root / ".venv" / "Scripts" / "python.exe"
    return win if os.name == "nt" else root / ".venv" / "bin" / "python"


def main_checkout(root: Path = ROOT) -> Path:
    """The main checkout of this worktree's repository (its common git dir's parent)."""
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return root
    return Path(common).parent


def heavy_lock_script(root: Path = ROOT) -> Path:
    main = main_checkout(root) / "tools" / "heavy_lock.py"
    return main if main.is_file() else root / "tools" / "heavy_lock.py"


def ci_pins(root: Path = ROOT) -> dict[str, str]:
    """The tool versions CI pins in .github/workflows/tests.yml, e.g.
    {"ruff": "0.17.3", "maturin": "1.16.0"}."""
    workflow = root / ".github" / "workflows" / "tests.yml"
    if not workflow.is_file():
        return {}
    text = workflow.read_text(encoding="utf-8")
    pat = r'^\s*(RUFF|MATURIN)_VERSION:\s*"?([^"\s]+)'
    return {k.lower(): v for k, v in re.findall(pat, text, re.MULTILINE)}


def _ruff_version(py: Path) -> str | None:
    exe = py.parent / ("ruff.exe" if os.name == "nt" else "ruff")
    if not exe.is_file():
        return None
    r = subprocess.run([str(exe), "--version"], check=False, capture_output=True)
    words = r.stdout.decode("utf-8", "replace").split()
    return words[-1] if r.returncode == 0 and words else None


def ensure_venv(root: Path, extras: str, dry_run: bool) -> Path:
    """This checkout's .venv, created with uv if missing, with ruff and
    maturin at CI's pins: an unpinned ruff (0.17.6 against CI's 0.17.3 on
    2026-12-05) can pass or fail where CI does the opposite, and the
    pre-push hook refuses it."""
    py = venv_python(root)
    pins = ci_pins(root)
    tools = [f"{t}=={pins[t]}" if t in pins else t for t in ("ruff", "maturin")]
    uv = shutil.which("uv")
    deps = ["-r", str(root / "pyproject.toml")]
    deps += [a for e in extras.split(",") if e for a in ("--extra", e)]
    if py.exists():
        have = _ruff_version(py)
        if "ruff" in pins and have != pins["ruff"]:
            if uv is None:
                print(f"check_all: ruff {have} in {py.parent}, CI pins {pins['ruff']}")
            else:
                command = [uv, "pip", "install", "--python", str(py)]
                command += ["--index-url", INDEX, tools[0]]
                print("check_all: " + " ".join(command), flush=True)
                if not dry_run:
                    subprocess.run(command, cwd=root, check=True)
        if uv is not None and not dry_run:
            # An extra added since the venv was made (dask-hpc, which CI
            # installs, issue #429): its tests would skip here and run on CI.
            # About a second when everything is installed.
            command = [uv, "pip", "install", "-q", "--python", str(py)]
            subprocess.run(
                command + ["--index-url", INDEX, *deps], cwd=root, check=True
            )
        return py
    if uv is None:
        raise SystemExit(f"check_all: {py} missing and uv not on PATH")
    commands = [
        [uv, "venv", str(root / ".venv")],
        [uv, "pip", "install", "--python", str(py), "--index-url", INDEX]
        + deps
        + tools,
    ]
    for command in commands:
        print("check_all: " + " ".join(command), flush=True)
        if not dry_run:
            subprocess.run(command, cwd=root, check=True)
    return py


# --- toolchain stamps -------------------------------------------------------


def rustc_vv(env: dict | None = None) -> str:
    return subprocess.run(
        ["rustc", f"+{TOOLCHAIN}", "-vV"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _commit(vv: str) -> str | None:
    m = re.search(r"^commit-hash: (\S+)", vv, re.MULTILINE)
    return m.group(1) if m else None


def stale_reason(target: Path, want: str) -> str | None:
    """Why `target` was built by another compiler, or None if it was not."""
    if not target.is_dir():
        return None
    stamp = target / STAMP
    if stamp.is_file():
        have = stamp.read_text(encoding="utf-8")
        if have != want:
            return f"stamp {_commit(have)} != {_commit(want)}"
        return None
    try:
        info = json.loads((target / ".rustc_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    seen = {
        _commit(out.get("stdout", ""))
        for out in info.get("outputs", {}).values()
        if "commit-hash:" in out.get("stdout", "")
    }
    if seen and _commit(want) not in seen:
        return f"built only by {sorted(c for c in seen if c)}"
    return None


def clear_stale(root: Path, want: str, dry_run: bool = False) -> list[str]:
    removed = []
    for rel in TARGETS:
        why = stale_reason(root / rel, want)
        if why:
            print(f"check_all: removing {rel} ({why})", flush=True)
            removed.append(rel)
            if not dry_run:
                shutil.rmtree(root / rel, ignore_errors=True)
    return removed


def write_stamps(root: Path, want: str) -> None:
    for rel in TARGETS:
        if (root / rel).is_dir():
            (root / rel / STAMP).write_text(want, encoding="utf-8", newline="\n")


# --- the quick check's Linux leg (issue #429) ---------------------------------

# Test files that skip on Windows but run on CI's Linux runner: a POSIX or
# /proc skip mark, or an import of a package whose extra is not installed on
# Windows (stimela-ninja's `shinobi`, `sys_platform != 'win32'` in
# pyproject.toml); also tests that take conftest's `symlink` fixture, which
# skips on a Windows host without Developer Mode (glacier) and runs on CI's
# Windows runner. On Windows the quick check runs the ones the diff can
# affect in WSL. The Slurm tests (tests/test_spool_launch.py and one in
# tests/test_dask.py) need CI's one-node cluster and stay CI-only.
SKIPS_ON_WINDOWS = re.compile(
    r"skipif\(\s*(?:not\s+)?(?:os\.name\s*!=\s*['\"]posix"
    r"|sys\.platform\s*(?:==\s*['\"]win32|!=\s*['\"]linux)"
    r"|Path\(\s*['\"]/proc)"
    r"|importorskip\(\s*['\"]shinobi['\"]"
    r"|def test_\w+\([^)]*\bsymlink\b"
)
# Hosts where the Linux leg must run: no WSL there fails the quick check
# instead of passing without it.
LINUX_LEG_HOSTS = ("glacier",)
WSL_DISTRO = "Ubuntu"
# One mirror of the worktree on WSL's own disk, shared by every worktree
# (one leg at a time, `flock`), with its own venv and target directories.
LINUX_MIRROR = "~/Build/cache/rang-quick-linux"
EXTENSION = "snel._core"  # the Rust extension: what a Rust change reaches


def changed_files(root: Path) -> list[str]:
    """Files changed since the nearer of the merge bases with origin/main and
    main (the coordinator's local main is often ahead of origin), committed
    or not, plus untracked files."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=root, check=True, capture_output=True, text=True
        ).stdout

    bases = []
    for ref in ("origin/main", "main"):
        try:
            b = git("merge-base", "HEAD", ref).strip()
        except subprocess.CalledProcessError:
            continue
        bases.append((int(git("rev-list", "--count", f"{b}..HEAD")), b))
    base = min(bases)[1] if bases else None
    names = set(git("diff", "-z", "--name-only", base).split("\0")) if base else set()
    names |= set(git("ls-files", "-z", "--others", "--exclude-standard").split("\0"))
    return sorted(n for n in names if n)


def module_name(rel: Path) -> str | None:
    """`python/snel/a/b.py` -> `snel.a.b`, `python/snel/a/__init__.py` ->
    `snel.a`; None outside the package."""
    if rel.parts[:2] != ("python", "snel") or rel.suffix != ".py":
        return None
    return ".".join(rel.with_suffix("").parts[1:]).removesuffix(".__init__")


def imported_names(text: str, module: str | None = None, package: bool = False):
    """Every dotted name an import statement in `text` names, relative imports
    resolved against `module`: `from a import b` gives `a` and `a.b`."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level and module:
                pkg = module if package else module.rpartition(".")[0]
                for _ in range(node.level - 1):
                    pkg = pkg.rpartition(".")[0]
                base = f"{pkg}.{base}" if base else pkg
            names.add(base)
            names |= {f"{base}.{alias.name}" for alias in node.names}
    return names


def _resolve(names, modules) -> set[str]:
    """The modules `names` load: each name's longest prefix that is a module."""
    out = set()
    for name in names:
        while name and name not in modules:
            name = name.rpartition(".")[0]
        if name:
            out.add(name)
    return out


def import_graph(root: Path) -> dict[str, set[str]]:
    """{module: the snelkat modules it imports}, for every module of
    python/snel (and `EXTENSION`); a module also loads its parent packages."""
    files = {}
    for path in (root / "python" / "snel").rglob("*.py"):
        name = module_name(path.relative_to(root))
        if name:
            files[name] = path
    modules = set(files) | {EXTENSION}
    graph = {EXTENSION: set()}
    for name, path in files.items():
        text = path.read_text(encoding="utf-8", errors="replace")
        deps = _resolve(imported_names(text, name, path.name == "__init__.py"), modules)
        parts = name.split(".")
        deps |= {".".join(parts[:i]) for i in range(1, len(parts))}
        graph[name] = deps - {name}
    return graph


def dependents(graph: dict[str, set[str]], seeds: set[str]) -> set[str]:
    """`seeds` and every module that imports one of them, directly or not."""
    users: dict[str, set[str]] = {}
    for name, deps in graph.items():
        for dep in deps:
            users.setdefault(dep, set()).add(name)
    seen = set(seeds)
    todo = list(seeds)
    while todo:
        for user in users.get(todo.pop(), ()):
            if user not in seen:
                seen.add(user)
                todo.append(user)
    return seen


def affected_tests(root: Path, changed: list[str]) -> list[str]:
    """The test files a diff can affect: changed tests; tests that import a
    changed snelkat module or any module that imports one, directly or not
    (a Rust change reaches every importer of `snel._core`), or name such a
    module (`python -m snel.x`); tests that name a changed file's path, or
    a changed tool, example or recipe by its file name; and the docs tests
    when docs, notebooks or research notes changed."""
    tests = sorted((root / "tests").glob("test_*.py"))
    texts = {t: t.read_text(encoding="utf-8", errors="replace") for t in tests}
    graph = import_graph(root)
    seeds: set[str] = set()
    patterns: list[str] = []
    chosen: set[Path] = set()
    for name in changed:
        p = Path(name)
        patterns.append(re.escape(p.as_posix()))
        if p.parts[:1] == ("tests",) and p.name.startswith("test_"):
            if p.suffix == ".py" and (root / p).exists():
                chosen.add(root / p)
        elif p.parts[:2] == ("python", "snel"):
            mod = module_name(p)
            if mod is None:  # a data file: the package that holds it
                mod = ".".join(p.parent.parts[1:])
            seeds.add(mod if mod in graph else "snel")
        elif p.parts[:1] in (("tools",), ("examples",), ("recipes",)):
            patterns.append(re.escape(p.name))
        elif p.parts[:1] in (("core",), ("src",)) or p.name in (
            "Cargo.toml",
            "Cargo.lock",
        ):
            seeds.add(EXTENSION)
        elif p.parts[:1] in (("docs",), ("notebooks",)):
            chosen |= {t for t in tests if re.search(r"docs|notebook", t.name)}
        elif p.parts[:1] == ("research",) and p.suffix == ".md":
            # A new or renamed note must be in research/README.md, which only
            # the docs tests check (CI went red on this twice, 2026-11-17).
            chosen |= {t for t in tests if re.search(r"docs", t.name)}
    reached = dependents(graph, seeds) if seeds else set()
    named = sorted(m for m in reached if m != "snel")
    if named:
        patterns.append(r"\b(?:" + "|".join(map(re.escape, named)) + r")\b")
    if EXTENSION in reached:
        patterns.append(r"\bsnel\._?core\b|from snel import [^\n]*\b_?core\b")
    text_hit = re.compile("|".join(patterns)) if patterns else None
    modules = set(graph)
    for t, text in texts.items():
        imports = reached & _resolve(imported_names(text), modules)
        if imports or (text_hit is not None and text_hit.search(text)):
            chosen.add(t)
    return sorted(t.relative_to(root).as_posix() for t in chosen)


def linux_only_tests(root: Path) -> list[str]:
    """Test files with a mark or import that skips them on Windows and not
    on Linux (`SKIPS_ON_WINDOWS`)."""
    return sorted(
        t.relative_to(root).as_posix()
        for t in (root / "tests").glob("test_*.py")
        if SKIPS_ON_WINDOWS.search(t.read_text(encoding="utf-8", errors="replace"))
    )


def linux_leg_tests(root: Path, changed: list[str], mode: str = "auto") -> list[str]:
    """The Linux-only test files the Linux leg runs: those the diff can
    affect (`auto`), all of them (`always`) or none (`off`)."""
    if mode == "off":
        return []
    every = linux_only_tests(root)
    if mode == "always":
        return every
    return sorted(set(every) & set(affected_tests(root, changed)))


def ci_extras(root: Path = ROOT) -> str:
    """The extras CI's pytest job builds the extension with (tests.yml)."""
    workflow = root / ".github" / "workflows" / "tests.yml"
    text = workflow.read_text(encoding="utf-8") if workflow.is_file() else ""
    m = re.search(r"maturin develop[^\n]*\\\n\s*--extras\s+(\S+)", text)
    return m.group(1) if m else "test"


def wsl_path(path: Path | str) -> str:
    """`C:\\a\\b` as WSL sees it, `/mnt/c/a/b`; a path without a drive as is."""
    p = PureWindowsPath(path)
    if not p.drive:
        return p.as_posix()
    return f"/mnt/{p.drive[0].lower()}" + p.as_posix()[len(p.drive) :]


def touches_rust(changed: list[str]) -> bool:
    """Whether the diff changes Rust: then the leg also runs CI's clippy on
    Linux, where `cfg!(target_os = "linux")` and `#[cfg(unix)]` code differ
    (memlimit-71, 2026-12-03: a constant assertion only Linux's clippy saw)."""
    return any(
        Path(n).parts[:1] in (("core",), ("src",)) or Path(n).name.startswith("Cargo.")
        for n in changed
    )


def linux_script(root: Path, tests: list[str], slots: int, rust: bool = False) -> str:
    """The bash script the leg runs in WSL. It unpacks the worktree's files,
    a tar on its stdin (`stream_tree`; rsync over 9P took 143-176 s to stat
    or checksum 10,000 files), into a fresh stage on WSL's disk, then copies
    the stage into the build tree by content (`rsync -c` on ext4), so a
    changed file gets a new mtime there and cargo rebuilds it even when its
    own mtime is older than the last build (the tree is shared by every
    worktree). It keeps a venv with CI's extras, builds the extension as CI
    does (`maturin develop`, incremental, CI's release profile without LTO)
    and runs `tests` on `slots` workers; with `rust`, first CI's clippy
    (warnings are errors) for the root crate and core/."""
    pins = ci_pins(root)
    clippy = "cargo clippy --locked --all-targets -q"
    lint = (
        f"{clippy} -- -D warnings\n{clippy} --manifest-path core/Cargo.toml"
        " -- -D warnings\necho 'linux leg: clippy passed'\n"
        if rust
        else ""
    )
    pytest = (
        '"$M/venv/bin/python" -m pytest -q -rs -p no:cacheprovider '
        f"-n {slots} {' '.join(tests)}\n"
        if tests
        else ""
    )
    extras = ci_extras(root)
    extra_args = " ".join(f"--extra {e}" for e in extras.split(",") if e)
    # Not in the worktree's list but kept in the build tree.
    keep = " ".join(
        f"--exclude={p}"
        for p in (
            "/target/",
            "/core/target/",
            "/core/py/target/",
            "/outputs/",
            "/python/snel/_core*",
            "__pycache__/",
            "/.pytest_cache/",
        )
    )
    return f"""set -euo pipefail
export PATH="$HOME/.cargo/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
export LC_ALL=C
M={LINUX_MIRROR}
mkdir -p "$M/src"
exec 9>"$M/.lock"
flock 9
t0=$(date +%s)
rm -rf "$M/stage"
mkdir "$M/stage"
tar -x -f - -C "$M/stage"
rsync -rlc --delete {keep} "$M/stage/" "$M/src/"
cd "$M/src"
t1=$(date +%s)
if [ ! -x "$M/venv/bin/python" ]; then
  uv venv -q --python 3.14 "$M/venv"
fi
uv pip install -q --python "$M/venv/bin/python" --index-url https://pypi.org/simple \\
  -r pyproject.toml {extra_args} "maturin=={pins.get("maturin", "1.16.0")}"
export RUSTUP_TOOLCHAIN={TOOLCHAIN} CARGO_BUILD_JOBS={slots}
export CARGO_PROFILE_RELEASE_LTO=off CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
{lint}VIRTUAL_ENV="$M/venv" "$M/venv/bin/python" -m maturin develop --release --locked --uv -q
t2=$(date +%s)
echo "linux leg: mirror $((t1-t0)) s, clippy, venv and extension $((t2-t1)) s"
export RAYON_NUM_THREADS=1 PYTHONUTF8=1
{pytest}"""


def stream_tree(root: Path, fileobj) -> None:
    """Write the worktree's files (tracked, and untracked but not ignored,
    as `git ls-files` lists them) to `fileobj` as a tar stream."""
    names = subprocess.run(
        ["git", "ls-files", "-z", "-co", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8", "surrogateescape")
    with tarfile.open(fileobj=fileobj, mode="w|") as tar:
        for name in filter(None, names.split("\0")):
            if (root / name).is_file():
                tar.add(root / name, arcname=name, recursive=False)


def wsl_ready(distro: str) -> bool:
    if shutil.which("wsl") is None:
        return False
    try:
        r = subprocess.run(
            ["wsl", "-d", distro, "--", "true"],
            check=False,
            capture_output=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0


def host_name() -> str:
    import socket

    return socket.gethostname().split(".")[0].lower()


def import_skips(text: str) -> list[str]:
    """Skip lines of a pytest `-rs` summary that blame a missing import: the
    leg's venv is broken, which must fail it, not pass it."""
    return [
        line
        for line in text.splitlines()
        if line.startswith("SKIPPED") and "could not import" in line
    ]


def linux_leg(a: argparse.Namespace, root: Path, out) -> int:
    """Run the Linux-only tests the diff can affect in WSL (`a.linux`);
    0 when they pass or none is affected."""

    def say(line: str) -> None:
        print(line, flush=True)
        out.write(line + "\n")
        out.flush()

    if os.name != "nt":
        if sys.platform.startswith("linux"):
            say("linux leg: not needed, pytest ran the Linux-only tests above")
        else:
            say("linux leg: not run (neither Windows nor Linux)")
        return 0
    changed = changed_files(root)
    tests = linux_leg_tests(root, changed, a.linux)
    rust = touches_rust(changed) or a.linux == "always"
    if not tests and not rust:
        say(f"linux leg: no Linux-only test or Rust affected (--linux {a.linux})")
        return 0
    say("linux leg: " + ("clippy, " if rust else "") + (" ".join(tests) or "no tests"))
    if not wsl_ready(a.wsl_distro):
        why = f"WSL distro {a.wsl_distro!r} not available"
        if host_name() in LINUX_LEG_HOSTS:
            say(f"linux leg: FAIL, {why} on {host_name()} (LINUX_LEG_HOSTS)")
            return 1
        say(f"linux leg: not run, {why}; CI's Linux job is the only run of these")
        return 0
    script = Path(a.log).with_suffix(".linux.sh")
    script.write_text(
        linux_script(root, tests, a.slots, rust), encoding="utf-8", newline="\n"
    )
    command = ["wsl", "-d", a.wsl_distro, "--", "bash", wsl_path(script)]
    status, text = _tee(
        command, root, dict(os.environ), out, feed=lambda f: stream_tree(root, f)
    )
    broken = import_skips(text)
    if broken:
        say("linux leg: FAIL, the WSL venv lacks a test dependency:")
        for line in broken:
            say("  " + line)
        return 1
    return 0 if status == 0 else 1


# CASA runs inside check_formats.CASA_IMAGE on WSL. Probe it without pulling.
C6W_PROBE = """\
sets=/mnt/d/rang/outputs/c6-20261106-sets
for v in poldx polholdout; do
    for f in "$sets/$v"/{a1-$v.ms,a1-$v.rfi_mask.npz,truth.json}; do
        if [ ! -e "$f" ]; then echo "inputs absent: $f"; exit 77; fi
    done
done
if ! docker run --pull=never --rm --network none rang-o-casa:6.7.6.14 \
    sh -c 'test -x /opt/casa/bin/python'; then
    echo "CASA unavailable: /opt/casa/bin/python in WSL Docker"
    exit 77
fi
"""

C6W_RUN = """\
export C6W_SNEL_CORE="$M/venv/bin/snel"
base=$(mktemp -d /mnt/d/rang/outputs/c6w-$(date -u +%Y%m%d)-XXXXXXXX)
echo "c6w: $base"
rc=0
for v in poldx polholdout; do
    "$M/venv/bin/python" examples/check_c6w.py run "$base/$v" --version "$v" || rc=1
done
# A passing run's 2.4 GB of MS copies go; a failing one is kept to read.
if [ "$rc" = 0 ]; then rm -rf -- "$base"; echo "c6w: removed $base"; fi
exit "$rc"
"""


def c6w_leg(a: argparse.Namespace, root: Path, out) -> int:
    """Run both oracles against the locked Linux mirror of this worktree."""
    if a.quick or os.environ.get("CI"):
        return 0
    wsl = ["wsl", "-d", a.wsl_distro, "--", "bash"]
    status = 0
    if sys.platform != "win32" or not wsl_ready(a.wsl_distro):
        reason = f"WSL distro {a.wsl_distro!r} unavailable"
    else:
        probe = subprocess.run(
            [*wsl, "-s"], check=False, input=C6W_PROBE.encode(), stdout=subprocess.PIPE
        )
        status = probe.returncode
        reason = ""
        if status == 77:
            reason = probe.stdout.decode(errors="replace").strip()
            status = 0
        elif not status:
            script = Path(a.log).with_suffix(".c6w.sh")
            script.write_text(
                linux_script(root, [], a.slots) + C6W_RUN,
                encoding="utf-8",
                newline="\n",
            )
            status, _ = _tee(
                [*wsl, wsl_path(script)],
                root,
                dict(os.environ),
                out,
                feed=lambda f: stream_tree(root, f),
            )
    verdict = "FAIL" if status else f"SKIPPED ({reason})" if reason else "PASS"
    print(f"c6w: {verdict}", flush=True)
    out.write(f"c6w: {verdict}\n")
    return status


# --- running -----------------------------------------------------------------


def check_args(a: argparse.Namespace, root: Path) -> list[str]:
    """snel.check's arguments. `--quick` runs every step but the two gpu
    steps, pytest on the whole suite as CI does (issue #429: a selection by
    the diff missed tests CI ran, and each red run mails the owner)."""
    args = list(a.check_args)
    if a.quick:
        args += ["--skip", ",".join(GPU_STEPS)]
    return args


def inner(a: argparse.Namespace) -> int:
    """The part under the heavy lock, run by the worktree's venv."""
    root = Path(a.root)
    py = Path(sys.executable)
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join(
        [str(Path.home() / ".cargo" / "bin"), env.get("PATH", "")]
    )
    env["VIRTUAL_ENV"] = str(py.parent.parent)
    env["CARGO_BUILD_JOBS"] = str(a.slots)
    if not a.no_lock:
        env["RANG_CHECKALL_LOCKED"] = "1"
    log = Path(a.log)
    log.parent.mkdir(parents=True, exist_ok=True)
    want = rustc_vv(env)
    clear_stale(root, want)
    args = check_args(a, root) + ["--json", str(log.with_suffix(".json"))]
    command = [str(py), str(root / "tools" / "check.py"), *args]
    started = time.perf_counter()
    with open(log, "w", encoding="utf-8", newline="\n") as out:
        status, text = _tee(command, root, env, out)
        if status and "E0514" in text:
            print(
                "check_all: E0514, removing every target directory and rerunning",
                flush=True,
            )
            out.write(
                "check_all: E0514, removing every target directory and rerunning\n"
            )
            for rel in TARGETS:
                shutil.rmtree(root / rel, ignore_errors=True)
            status, text = _tee(command, root, env, out)
        if status == 0 or "E0514" not in text:
            write_stamps(root, want)
        leg_started = time.perf_counter()
        leg = linux_leg(a, root, out) if a.linux != "off" else 0
        oracle = c6w_leg(a, root, out)
        leg_wall = time.perf_counter() - leg_started
        status = status or leg or oracle
        wall = time.perf_counter() - started
        verdict = "PASS" if status == 0 else "FAIL"
        line = f"check_all: {verdict} in {wall:.0f} s (lock wait excluded"
        line += f", Linux leg {leg_wall:.0f} s" if leg_wall >= 1 else ""
        line += f"); log {log}"
        out.write(line + "\n")
    print(line, flush=True)
    return 0 if status == 0 else 1


def _tee(command: list[str], root: Path, env: dict, out, feed=None) -> tuple[int, str]:
    """Run `command`, echo and log its output; `feed(stdin)`, when given,
    writes the command's stdin from a thread."""
    out.write("$ " + " ".join(command) + "\n")
    out.flush()
    proc = subprocess.Popen(
        command,
        cwd=root,
        env=env,
        stdin=subprocess.PIPE if feed else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if feed:

        def write() -> None:
            try:
                feed(proc.stdin)
            except OSError:
                pass  # the command ended early; its status says why
            finally:
                with contextlib.suppress(OSError):
                    proc.stdin.close()

        threading.Thread(target=write, daemon=True).start()
    seen = []
    # A console in a legacy code page (cp1252) cannot print every character a
    # build writes (maturin prints emoji); never let the echo end the check.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace")
        sys.stdout.write(line)
        sys.stdout.flush()
        out.write(line)
        out.flush()
        seen.append(line)
    return proc.wait(), "".join(seen)


def _held(value: str) -> tuple[int, float] | None:
    """`RANG_HEAVY_LOCK_HELD` (`<slots>:<mem GB>`) parsed, or None."""
    try:
        slots, mem = value.split(":")
        return int(slots), float(mem)
    except ValueError:
        return None


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--quick", action="store_true", help="the pre-push check (see above)"
    )
    p.add_argument(
        "--slots", type=int, help="heavy-lock threads (default 8, --quick 4)"
    )
    p.add_argument("--mem", type=float, help="heavy-lock GB (default 12, --quick 8)")
    p.add_argument("--priority", choices=("normal", "critical"), default="normal")
    p.add_argument("--no-lock", action="store_true", help="run without the heavy lock")
    p.add_argument("--extras", default=EXTRAS, help="extras for a new venv")
    p.add_argument(
        "--linux",
        choices=("auto", "always", "off"),
        help="the Linux leg on Windows (WSL): the Linux-only tests the diff can "
        "affect (auto, the --quick default), all of them, or none (the full "
        "check's default)",
    )
    p.add_argument("--wsl-distro", default=WSL_DISTRO, help="WSL distro of the leg")
    p.add_argument("--dry-run", action="store_true", help="print what would run")
    p.add_argument("--inner", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    p.add_argument("--log", help=argparse.SUPPRESS)
    p.add_argument("check_args", nargs="*", help="after --: extra snel.check arguments")
    return p


def main(argv: list[str] | None = None) -> int:
    a = _parser().parse_args(argv)
    a.slots = a.slots or (4 if a.quick else 8)
    a.mem = a.mem or (8.0 if a.quick else 12.0)
    a.linux = a.linux or ("auto" if a.quick else "off")
    if a.inner:
        return inner(a)
    root = Path(a.root)
    py = ensure_venv(root, a.extras, a.dry_run)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log = root / "outputs" / "check" / f"{stamp}-{'quick' if a.quick else 'full'}.log"
    me = [str(py), str(Path(__file__).resolve()), "--inner", "--root", str(root)]
    me += ["--log", str(log), "--slots", str(a.slots), "--mem", str(a.mem)]
    me += ["--quick"] if a.quick else []
    me += ["--no-lock"] if a.no_lock else []
    me += ["--linux", a.linux, "--wsl-distro", a.wsl_distro]
    if a.check_args:
        me += ["--", *a.check_args]
    lock = [sys.executable, str(heavy_lock_script(root)), "run"]
    lock += ["--slots", str(a.slots), "--mem", f"{a.mem:g}"]
    if a.priority != "normal":  # helpers older than the priority lane lack the flag
        lock += ["--priority", a.priority]
    lock += ["--"]
    nested = not a.no_lock and _held(os.environ.get(HELD_VAR, "")) is not None
    command = me if a.no_lock or nested else lock + me
    if a.dry_run:
        print(" ".join(command))
        print("snel.check " + " ".join(check_args(a, root)))
        changed = changed_files(root)
        leg = linux_leg_tests(root, changed, a.linux)
        rust = a.linux != "off" and (touches_rust(changed) or a.linux == "always")
        print(
            f"linux leg (--linux {a.linux}): "
            + ("clippy, " if rust else "")
            + (" ".join(leg) or "no tests")
        )
        want = rustc_vv()
        for rel in TARGETS:
            why = stale_reason(root / rel, want)
            print(f"{rel}: {'stale, ' + why if why else 'kept'}")
        return 0
    if nested:
        slots, mem = _held(os.environ[HELD_VAR])
        print(
            f"check_all: already inside a heavy-lock hold ({slots} slots, {mem:g} GB, "
            f"{HELD_VAR}); running without queueing again (do not wrap check_all, "
            "it locks itself)",
            flush=True,
        )
        if a.slots > slots or a.mem > mem:
            print(
                f"check_all: warning: wants {a.slots} slots, {a.mem:g} GB, more than "
                "the hold; running anyway",
                flush=True,
            )
    print(f"check_all: log {log}", flush=True)
    return subprocess.call(command, cwd=root)


if __name__ == "__main__":
    sys.exit(main())
