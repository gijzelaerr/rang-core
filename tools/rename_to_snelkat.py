# SPDX-License-Identifier: MIT
"""Rename the project to snelkat (owner, 2026-12-21): rang, rang-core and ra-ng
become snelkat, the Python package and the command line become `snel`.

    python tools/rename_to_snelkat.py --dry-run     # counts per rule, no change
    python tools/rename_to_snelkat.py               # move and rewrite the checkout
    python tools/rename_to_snelkat.py --unclassified  # the names it leaves

Run it on a clean checkout of a branch that forked before the rename, then
merge main: both sides carry the same moves and token changes. It is
deterministic, and a second run changes nothing. It works on tracked files
only, moves with `git mv`, and never commits.

What it leaves (SKIP_FILES, PROTECT): archived records (research/ except the
living documents, history/, tests/data/, CHANGELOG.md), names that point at
things on a host (checkout and data directories, container images already
built), the shared-host lock's protocol (RANG_HEAVY_*, RANG_CHECKALL_LOCK*),
identifiers stored in hashed or binary outputs, the C symbols that verbatim
extracts of history/ call, and the module that reads the old names
(python/snel/legacy.py). In the measurement scripts (examples/, tools/oracles/
and their like) `rang_x` keys and labels stay, because archived results
use them.
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
import tokenize
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (old prefix, new prefix): a file or everything below a directory.
MOVES = (
    ("python/rang/", "python/snel/"),
    ("formal/RangFormal/", "formal/SnelkatFormal/"),
    ("formal/RangFormal.lean", "formal/SnelkatFormal.lean"),
    ("recipes/rang-cabs.yaml", "recipes/snel-cabs.yaml"),
    ("recipes/rang-chain.yaml", "recipes/snel-chain.yaml"),
    ("recipes/rang_ninja.py", "recipes/snel_ninja.py"),
    (".claude/skills/rang-digest/", ".claude/skills/snelkat-digest/"),
    ("tools/apptainer/rang-core.def", "tools/apptainer/snelkat.def"),
    ("tools/lofar_l0/run_rang.py", "tools/lofar_l0/run_snel.py"),
    ("tools/oracles/casa/rang_flagdata.py", "tools/oracles/casa/snel_flagdata.py"),
    ("tools/oracles/g6/rang_hash.py", "tools/oracles/g6/snel_hash.py"),
    # The PyPI trusted publisher is registered for this file name.
    (".github/workflows/wheels.yml", ".github/workflows/publish-pypi.yml"),
)

# Records, and the files whose subject is the old names.
SKIP_FILES = re.compile(
    r"^(?:history/|tests/data/|CHANGELOG\.md$|LICENSE$|formal/lake-manifest\.json$"
    r"|docs/logo/.*\.svg$|python/(?:rang|snel)/legacy\.py$|core/src/legacy\.rs$"
    r"|tests/test_rename_snelkat\.py$|tests/legacy/|tools/rename_to_snelkat\.py$"
    # The last rang-core release, a notice about the rename.
    r"|tools/rang-core-notice/|\.github/workflows/publish-rang-core-notice\.yml$"
    # Tests of archived scripts, which read and write the old names.
    r"|tests/test_(?:e2_post_inplace|e2a_post_reads|e2a_score3c|gate3c_nominres"
    r"|interp_flagged|sband_heldout)\.py$)"
)
# Lines finished by hand after the script's own commit, which name the old
# project on purpose; with them a rerun on a later tree (a branch merged after
# the rename) changes only what that tree adds.
KEEP_LINE = re.compile(
    r"was called rang|Called rang-core up to|\(PyPI `rang-core`\)|^ra-ng and rang-core\)"
    r"|OLD_STAGING|legacy\.existing\(|top / f\"rang-"
    r"|\"(?:OBSERVER|PROJECT)\", .*\brang[ -]"
    r"|environment\.rang_|became rang-sim|^# rang_environment environment\."
    r"|`rang\.receipt`|^    \"rang_(?:environment|core_lib|core_backend)\",$"
    r"|`rang-config` is read|`rang_original` before the|saved under `rang_original`"
    r"|which `import rang`|RANG_\* names|\(\?:snel\|rang\)_|The package was `rang`"
    r"|Rang wins only if it improves"  # quoted verbatim from a frozen note
    r"|import rang as package|command were `rang-core`|\(\"rang-core\", \"rang-core\"\)"
)
# research/ is a record except these; in them only the project's names change.
RESEARCH_LIVE = {
    f"research/{n}"
    for n in (
        "README.md",
        "STATE.md",
        "vision.md",
        "improvement-backlog.md",
        "eval-ladder.md",
        "next-session.md",
        "finish-plan.md",
    )
}
# The licence register names tracked files, so its path column follows them.
REGISTER = {
    f"research/results/mit-relicense-audit/{n}"
    for n in ("files.csv", "spdx.csv", "spdx.py")
}
# Scripts whose keys and labels are those of archived results.
MEASUREMENT = re.compile(
    r"^(?:examples/|tools/(?:oracles|formats-oracle|ms-reader|lofar_l0|dl1_runtimes)/)"
)

HELD_NAMES = (
    # the lock's protocol, shared with older checkouts and running jobs
    r"RANG_HEAVY(?:_\w+)?",
    r"RANG_CHECKALL_LOCK(?:ED)?",
    r"\.rang-heavy[\w.]*",
    r"\.rang-checkall-v2[\w.]*",
    r"\brang-heavy-",
    # places on a host
    r"(?:Github|Worktrees)(?:[/\\]+|\" / \")rang(?![\w-])[^\s\"'`)]*",
    r"(?:\b[CD]:|/mnt/d|\b[cd])[/\\]+rang(?![\w-])[^\s\"'`)]*",
    r"\brang-data\b[^\s\"'`)]*",
    r"\.cache/rang\b",
    r"cache/rang-quick-linux",
    r"\brang-gpu-parity-weekly",
    r"\boutputs/[\w./*{}$-]*rang[\w./*{}$-]*",
    # records in the repository
    r"\bresearch/[\w./*-]*rang[\w./*-]*",
    # container images that hosts already hold
    (
        r"\brang-(?:o-casa|wsclean-native|wsclean-everybeam|formats-oracle"
        r"|ms-reader|aflag-aoflagger|casacore-cpp|pfb-imaging|presto|pbs|slurm|mn"
        r"|obit|flagging|flagging-parallel)(?![a-z])[\w.:-]*"
    ),
    # stored in binary files, or in outputs a gate hashes
    r"RANGDPF1|RANGDGN1|RANGGRID|RANGEPS",
    r"\brang\.lightcurve\b(?=\")",
    r"\brang-output-hashes\"",
    # C symbols called by verbatim extracts of history/
    r"\brang_(?:gain_tv|trend_slopes|project_out|response_\w+)",
    # values and subcommands that name the method, not the package: they are in
    # users' configurations, and stage hashes cover them
    r"\b(?:method|mode|frame)['\"]?\s*[:=]+\s*['\"]?rang\b(?!')",
    r"\bdd\d+\.py\s+rang\b",
    # the package's first name
    r"(?i:\brang[-_]?toy\w*)",
    # the Dutch word
    r"\*rang\* is",
    r"\"Rang\" began|\"rang\" began",
)
PROTECT = re.compile("|".join(HELD_NAMES))

VERBS = tuple(
    """
    flag calibrate apply image selfcal run config example ingest sdp-cal listobs
    split flagdata flagversions weightversions mask pbcor mosaic line lightcurve
    research check formats mcp watch report replay qa stability polfromgain spool
    dask average generate imaging compare campaign trend environment injections
    """.split()
)
GAP = r"(?:[ \t]+|[ ]\"\n[ \t]*f?\"|[ \t]*\n[ \t]*(?:(?:#|//[/!]?|\*|>)[ \t]*)?)"
CLI_AFTER = re.compile(
    rf"(?:{GAP}(?:(?:{'|'.join(VERBS)})(?![\w])|-{{1,2}}[a-zA-Z]|<|\{{|[A-Z]{{3,}} )"
    r"|\.exe|:|`|\"|')"
)
DIST_BEFORE = re.compile(
    r"(?:pip install[^\n]*|uv [^\n]*|\bversion\(|_version\(|distribution\(|CREATOR = "
    r"|\bname\s*=\s*|title\s*[=:]\s*|project\s*[=:]\s*|\"distribution\": |alt=)[\"'`]?$"
)
PATH_BEFORE = re.compile(r"(?:(?:bin|Scripts)[/\\]+|command -v )$")


def _rang_core(match, path):
    """What one `rang-core` becomes: the command, the crate or the project."""
    text, i, j = match.string, match.start(), match.end()
    line = text[text.rfind("\n", 0, i) + 1 : i]
    if path.endswith(("Cargo.toml", "Cargo.lock")):
        return "snelkat-core"
    if PATH_BEFORE.search(line):
        return "snel"
    if DIST_BEFORE.search(line) or text[j : j + 1] == "[":
        return "snelkat"
    after = CLI_AFTER.match(text, j)
    if after:
        # A quoted or backticked name is the command only when it opens there.
        if after.group() in "`\"'" and text[i - 1 : i] != after.group():
            return "snelkat"
        return "snel"
    return "snelkat"


# (label, pattern, replacement), in order. A replacement may be a callable
# (match, path).
NAMES = (
    ("workflow file", r"\bwheels\.yml\b", "publish-pypi.yml"),
    (
        "repository",
        r"gijzelaerr/(?:rang-core|ra-ng|rang)(?![\w-])",
        "gijzelaerr/snelkat",
    ),
    ("docs site", r"pythonic\.nl/rang-core", "pythonic.nl/snelkat"),
    ("checkout path", r"\bpython([/\\]+|\" / \"|\", \")rang(?![\w-])", r"python\1snel"),
    ("package path", r"(?<![\w./-])rang/(?=data/|_core)", "snel/"),
    ("wheel file", r"\brang_core-(?=[\d<*{}\[]|$)", "snelkat-"),
    ("egg-info", r"\brang(?:_core)?\.egg-info", "snelkat.egg-info"),
    ("crate", r"\brang-core-py\b", "snelkat-core-py"),
    ("crate", r"(?<= -p )rang-core\b", "snelkat-core"),
    ("option", r"--rang-core\b", "--snel-cli"),
    ("definition file", r"\brang-core\.(?=(?:def|sif|log)\b)", "snelkat."),
    ("recipe", r"\brang-core-(?=[a-z])", "snel-"),
    ("rang-core", r"(?<![\w-])rang-core(?![\w-])", _rang_core),
    ("rang-core, joined", r"\brang-core\b", "snelkat"),
    ("ra-ng", r"(?<![\w-])ra-ng(?![\w-])", "snelkat"),
)
CODE_WORDS = (
    ("import", r"\b(import|from) rang(?![\w-])", r"\1 snel"),
    ("module option", r"-m rang(?![\w-])", "-m snel"),
    (
        "module path",
        r"(?<![\w./-])rang\.(?!(?:npz|npy|json|log|yaml|h5|csv|fits|ms|ps|K|G|B)\b)(?=[A-Za-z_])",
        "snel.",
    ),
)
PROSE = (
    ("Rang", r"\bRang(?=(?:'s)?(?![\w-]))", "snelkat"),
    ("rang in prose", r"(?<![\w./\\-])(?<![\"'])rang(?![\w-])(?![/\\])", "snelkat"),
    ("rang's, quoted", r"(?<=[\"'])rang(?='s\b|[ :,])", "snelkat"),
)
COMPOUND = (
    ("environment", r"(?<![A-Za-z])RANG_(?=[A-Z0-9*])", "SNEL_"),
    ("Lean library", r"\bRangFormal\b", "SnelkatFormal"),
    ("Lean library", r"\brangformal\b", "snelkatformal"),
    ("simulation crate", r"\brang-sim\b", "snelkat-sim"),
    ("simulation crate", r"(?<![a-zA-Z])(lib)?rang_sim(?![a-z])", r"\1snelkat_sim"),
    ("crate symbol", r"(?<![a-zA-Z])(lib)?rang_core(?![a-z])", r"\1snelkat_core"),
    ("workflow run", r"\.rang-(?=run\b|receipt\b)", ".snel-"),
    ("identifier", r"\b(?:rang_original)\b", "snel_original"),
    (
        "identifier",
        r"\brang-(?=(?:config|cabs|chain|recipe|writeback|average)\b)",
        "snel-",
    ),
    ("recipe module", r"\brang_ninja\b", "snel_ninja"),
    ("skill", r"\brang-digest\b", "snelkat-digest"),
    ("script", r"\brun_rang\.py\b", "run_snel.py"),
    ("script", r"\brang_(flagdata|hash)\.py\b", r"snel_\1.py"),
)
# `rang_core` in Python: the path of the command (tools) or, as a key of
# receipts and run states, the version of the distribution.
PYTHON_CORE = (
    ("receipt key", r"\brang_core=(?=[\"'])", "snelkat="),
    ("receipt key", r"(?<=[\"'])rang_core(?=[\"'])", "snelkat"),
    ("Python variable", r"(?<![\w])rang_core\b(?!::)", "snel_cli"),
)
TOOL_CORE = (("Python variable", r"(?<![\w])rang_core\b(?!::)", "snel_cli"),)
CLI_KEY = re.compile(r"^(?:tools/|examples/|tests/test_release_timing\.py$)")
# In the package, its tests and its documentation every other compound too.
PACKAGE_COMPOUND = (
    (
        "other identifier",
        r"(?<![A-Za-z])rang(?=[_-](?:[A-Za-z0-9{<*]|$|[\"'`]))",
        "snel",
    ),
    ("other identifier", r"(?<=[A-Za-z0-9]_)rang(?![A-Za-z])", "snel"),
    ("other identifier", r"(?<![\w])_rang(?=_)", "_snel"),
    ("type", r"\bRang(?=(?:Settings|Counts)\b)", "Snel"),
)


def _compile(rules):
    return [(label, re.compile(p, re.MULTILINE), r) for label, p, r in rules]


NAMES, CODE_WORDS, PROSE, COMPOUND, PACKAGE_COMPOUND, PYTHON_CORE, TOOL_CORE = map(
    _compile,
    (NAMES, CODE_WORDS, PROSE, COMPOUND, PACKAGE_COMPOUND, PYTHON_CORE, TOOL_CORE),
)
ANY = re.compile(r"(?<![A-Za-z])(?:[Rr]ang|ra-ng)(?![a-z])|(?<![A-Za-z])RANG(?![A-Z])")


def _apply(text, rules, path, counts):
    for label, pattern, new in rules:
        repl = (lambda m, new=new: new(m, path)) if callable(new) else new
        text, n = pattern.subn(repl, text)
        counts[label] += n
    return text


def _python_names(text, counts):
    """`rang` as a name in Python code (the module, or a variable) -> `snel`;
    names inside strings and comments are left to the prose rules."""
    lines = text.splitlines(keepends=True)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError):
        return text
    for tok in reversed(tokens):
        if tok.type == tokenize.NAME and tok.string == "rang":
            row, col = tok.start
            line = lines[row - 1]
            lines[row - 1] = line[:col] + "snel" + line[col + 4 :]
            counts["Python name"] += 1
    return "".join(lines)


def rewrite(path, text, counts):
    """The new text of the tracked file `path` (its name before or after the
    moves)."""
    if path in REGISTER:
        for old, new in MOVES:
            text = re.sub(rf"(?m)(^|\"){re.escape(old)}", rf"\g<1>{new}", text)
        return text
    if path.startswith("research/") and path not in RESEARCH_LIVE:
        return text
    if path.endswith(".py"):
        text = _python_names(text, counts)
    held = []

    def hold(match):
        held.append(match.group())
        return f"\x00{len(held) - 1}\x01"

    text = PROTECT.sub(hold, text)
    rules = [*NAMES]
    if path in RESEARCH_LIVE:
        rules += [*CODE_WORDS, *PROSE]
    else:
        if path.endswith(".py"):
            rules += TOOL_CORE if CLI_KEY.match(path) else PYTHON_CORE
        rules += [*CODE_WORDS, *COMPOUND]
        if not MEASUREMENT.match(path):
            rules += PACKAGE_COMPOUND
        rules += PROSE
    text = _apply(text, rules, path, counts)
    return re.sub("\x00(\\d+)\x01", lambda m: held[int(m[1])], text)


def git(*args):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, check=True
    ).stdout


def tracked():
    return [p for p in git("ls-files", "-z").decode("utf-8").split("\0") if p]


def new_name(path):
    for old, new in MOVES:
        if path == old or (old.endswith("/") and path.startswith(old)):
            return new + path[len(old) :]
    return path


def _in_scope(path):
    if path in REGISTER or path in RESEARCH_LIVE:
        return True
    return not (path.startswith("research/") or SKIP_FILES.match(path))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--unclassified", action="store_true", help="list the old names left in scope"
    )
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    counts, files, moved = Counter(), 0, 0
    for path in tracked():
        if not _in_scope(path) or not (ROOT / path).is_file():
            continue
        raw = (ROOT / path).read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if "\0" in text:
            continue
        new = rewrite(path, text, counts)
        if new != text:
            before, after = text.split("\n"), new.split("\n")
            assert len(before) == len(after), path
            new = "\n".join(
                b if KEEP_LINE.search(b) else c
                for b, c in zip(before, after, strict=True)
            )
        if a.unclassified:
            for n, line in enumerate(PROTECT.sub("", new).splitlines(), 1):
                if ANY.search(line):
                    print(f"{path}:{n}: {line.strip()[:150]}")
        if new != text:
            files += 1
            if not (a.dry_run or a.unclassified):
                (ROOT / path).write_bytes(new.encode("utf-8"))
    for path in tracked():
        target = new_name(path)
        if target == path:
            continue
        moved += 1
        if not (a.dry_run or a.unclassified):
            (ROOT / target).parent.mkdir(parents=True, exist_ok=True)
            git("mv", path, target)
    if not a.unclassified:
        for label, n in counts.most_common():
            print(f"{n:6d}  {label}")
        print(f"{files} files rewritten, {moved} moved")


if __name__ == "__main__":
    main()
