# SPDX-License-Identifier: MIT
"""Planted defects for the provenance checker's test (research/provenance-check.md).

The experiment's apparatus, not the checker: the number tokenizer, the
reference matcher that says which tokens are "cited" (section 2), the
population and the draws (section 3), and the five defect classes (section 4).

    python tools/provenance_inject.py population
    python tools/provenance_inject.py dev --seed dev-0
    python tools/provenance_inject.py heldout     # secret seed; prints one hash

`heldout` prints nothing but the SHA256 of its manifest. Do not read
`outputs/provenance-check/heldout/` before the checker is frozen.
"""

import argparse
import bisect
import hashlib
import json
import math
import platform
import random
import re
import secrets
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "5a58f9d5"
DEV_SEED = "provenance-check dev 20261205"
NOT_NOTES = {"README.md", "STATE.md", "STATE-history.md", "tool-timings.md"}
SEEN_BEFORE_FREEZE = {"g7-defaults.md", "f3-flagger.md"}
MIN_SIG = 3
MIN_LINES = 8
MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
OUT = ROOT / "outputs" / "provenance-check"

MASK = "\x00"
_MASKS = [
    re.compile(r"`[^`]*`"),  # inline code
    re.compile(r"\]\([^)\s]*\)"),  # link target
    re.compile(r"https?://\S+"),
    re.compile(r"<[^>\s]+>"),
    re.compile(r"\d{4}-\d{2}-\d{2}"),  # date
    re.compile(r"\d{1,2}:\d{2}(?::\d{2})?"),  # time
    re.compile(r"\d+(?:\.\d+){2,}"),  # dotted version
]
_NUMBER = re.compile(
    r"(?P<sign>[-−+])?"
    r"(?P<int>\d{1,3}(?:,\d{3})+(?!\d)|\d+)"
    r"(?:\.(?P<frac>\d+))?"
    r"(?:[eE](?P<exp>[-+]?\d+))?"
)
UNITS = (
    "%|×|″|′|"
    r"(?:ms|min|mJy|µJy|μJy|Jy|rad|deg|ns|kHz|MHz|GHz|Hz|GB|MB|dB|arcsec|arcmin|s|h|K|λ)"
    r"(?![^\W_]|_)"
)
_UNIT = re.compile(rf" ?(?:{UNITS})")
_LINK = re.compile(r"\]\(([^)\s]+)\)")


@dataclass(frozen=True)
class Token:
    line: int  # 0-based
    start: int
    end: int
    text: str
    value: float
    decimals: int
    exponent: int
    sig: int
    percent: bool
    cell: int  # table cell index, -1 outside a table
    table: int  # table id, -1 outside a table

    @property
    def tolerance(self):
        return 0.5 * 10.0 ** (self.exponent - self.decimals) * (1 + 1e-9)


def masked(line):
    """The line with code spans, link targets, URLs, dates, times and
    versions blanked (same length)."""
    for pattern in _MASKS:
        line = pattern.sub(lambda m: MASK * len(m.group()), line)
    return line


def scope(lines):
    """True for every line outside fenced code blocks."""
    out, fenced = [], False
    for line in lines:
        fence = line.lstrip().startswith(("```", "~~~"))
        out.append(not fenced and not fence)
        if fence:
            fenced = not fenced
    return out


def tokens(text):
    """Every number token of the text (section 2), any number of digits."""
    lines = text.split("\n")
    out, table, in_table = [], -1, False
    for i, (line, ok) in enumerate(zip(lines, scope(lines))):
        is_row = ok and line.lstrip().startswith("|")
        if is_row and not in_table:
            table += 1
        in_table = is_row
        if not ok:
            continue
        m_line = masked(line)
        for m in _NUMBER.finditer(m_line):
            start = m.start()
            if m.group("sign"):
                before = m_line[start - 1] if start else " "
                if before.isalpha() or before in "_)]":
                    continue  # an identifier such as pilot-512
                if before.isdigit() or before == MASK:
                    start += 1  # a range such as 0.4-1.0
            left = m_line[start - 1] if start else " "
            right = m_line[m.end()] if m.end() < len(m_line) else " "
            if left.isalnum() or left in "#/_.\\" or right.isalnum() or right == "_":
                continue
            text_ = line[start : m.end()]
            digits = m.group("int").replace(",", "") + (m.group("frac") or "")
            value = float(text_.replace(",", "").replace("−", "-"))
            cell = m_line[:start].replace("\\|", "__").count("|") if is_row else -1
            out.append(
                Token(
                    line=i,
                    start=start,
                    end=m.end(),
                    text=text_,
                    value=value,
                    decimals=len(m.group("frac") or ""),
                    exponent=int(m.group("exp") or 0),
                    sig=len(digits.lstrip("0")),
                    percent=bool(re.match(r" ?%", line[m.end() :])),
                    cell=cell,
                    table=table if is_row else -1,
                )
            )
    return out


# --- archives -----------------------------------------------------------------


def archive_paths(text, root=ROOT):
    """The JSON archives a note links (section 2), sorted repository paths."""
    research = root / "research"
    results = (research / "results").resolve()
    found = set()
    for target in _LINK.findall(text):
        target = target.split("#")[0]
        if not target or "://" in target:
            continue
        path = (research / target).resolve()
        if results not in path.parents and path != results:
            continue
        if path.is_file() and path.suffix == ".json":
            found.add(path)
        elif path.is_dir() and path != results:
            found.update(p for p in path.rglob("*.json") if p.is_file())
    return sorted(
        p.relative_to(root.resolve()).as_posix()
        for p in found
        if p.stat().st_size <= MAX_ARCHIVE_BYTES
    )


def leaves(obj, path=(), key=""):
    """(last dict key, path, value) of every JSON number."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, path + (str(k),), str(k))
    elif isinstance(obj, list):
        for n, v in enumerate(obj):
            yield from leaves(v, path + (n,), key)
    elif (
        isinstance(obj, (int, float))
        and not isinstance(obj, bool)
        and math.isfinite(obj)
    ):
        yield key, path, obj


_ARCHIVES = {}


def load_archive(rel, root=ROOT):
    """The leaves of one archive, sorted by value: (values, leaves)."""
    key = (str(root), rel)
    if key not in _ARCHIVES:
        try:
            data = json.loads((root / rel).read_text(encoding="utf-8"))
            items = sorted(leaves(data), key=lambda t: (t[2], str(t[1])))
        except (ValueError, OSError, RecursionError):
            items = []
        _ARCHIVES[key] = ([t[2] for t in items], items)
    return _ARCHIVES[key]


def matches(token, rel, root=ROOT):
    """The leaves of archive `rel` that the token cites (reference matcher)."""
    values, items = load_archive(rel, root)
    out = []
    for factor in (1.0, 100.0) if token.percent else (1.0,):
        lo = (token.value - token.tolerance) / factor
        hi = (token.value + token.tolerance) / factor
        a = bisect.bisect_left(values, lo)
        b = bisect.bisect_right(values, hi)
        out += [(factor, items[n]) for n in range(a, b)]
    return out


def cited(text, root=ROOT, archives=None):
    """[(token, [(archive, factor, leaf), ...])] for the cited tokens."""
    archives = archive_paths(text, root) if archives is None else archives
    out = []
    for token in tokens(text):
        if token.sig < MIN_SIG:
            continue
        hits = [
            (rel, f, leaf) for rel in archives for f, leaf in matches(token, rel, root)
        ]
        if hits:
            out.append((token, hits))
    return out


# --- population and draws -----------------------------------------------------


def git_show(name):
    return subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{COMMIT}:research/{name}"],
        check=True,
        capture_output=True,
    ).stdout


def note_names():
    listing = subprocess.run(
        ["git", "-C", str(ROOT), "ls-tree", "--name-only", f"{COMMIT}:research"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split("\n")
    return sorted(n for n in listing if n.endswith(".md") and n not in NOT_NOTES)


def population():
    """{note: number of distinct lines with a cited token} for P (section 3)."""
    out = {}
    for name in note_names():
        text = git_show(name).decode("utf-8")
        archives = archive_paths(text)
        if not archives:
            continue
        n = len({t.line for t, _ in cited(text, archives=archives)})
        if n >= MIN_LINES:
            out[name] = n
    return out


def dev_notes(names):
    return sorted(random.Random(DEV_SEED).sample(sorted(names), 10))


def heldout_notes(names, seed):
    pool = sorted(set(names) - set(dev_notes(names)) - SEEN_BEFORE_FREEZE)
    return sorted(random.Random(f"{seed}:notes").sample(pool, 10))


# --- defects ------------------------------------------------------------------


def _format_like(token, value):
    """`value` printed in the token's format."""
    minus = "−" if "−" in token.text else "-"
    if re.search(r"[eE]", token.text):
        mantissa, exponent = f"{abs(value):.{token.decimals}e}".split("e")
        marker = "E" if "E" in token.text else "e"
        body = f"{mantissa}{marker}{int(exponent)}"
    elif "," in token.text:
        body = f"{abs(value):,.{token.decimals}f}"
    else:
        body = f"{abs(value):.{token.decimals}f}"
    return (minus if value < 0 else "") + body


def _pick(rng, items):
    return items[rng.randrange(len(items))]


def _swap(rng, pool, used):
    free = [(t, h) for t, h in pool if t.table >= 0 and t.line not in used]
    firsts = []
    for t, _ in free:
        partners = [
            u
            for u, _ in free
            if u.table == t.table
            and (u.line, u.cell) != (t.line, t.cell)
            and u.text != t.text
        ]
        if partners:
            firsts.append((t, partners))
    if not firsts:
        return None
    a, partners = _pick(rng, firsts)
    b = _pick(rng, partners)
    return [(a, b.text), (b, a.text)], {}


def _other(rng, pool, used, root):
    free = [(t, h) for t, h in pool if t.line not in used]
    rng.shuffle(free)
    for token, hits in free:
        same_key, near = [], []
        for rel, factor, (key, path, _) in hits[:5]:
            for key2, path2, value2 in load_archive(rel, root)[1]:
                if path2 == path:
                    continue
                new = _format_like(token, value2 * factor)
                if (
                    new == token.text
                    or float(new.replace(",", "").replace("−", "-")) == 0
                ):
                    continue
                item = (new, rel, "/".join(map(str, path2)))
                if key2 == key:
                    same_key.append(item)
                elif token.value and 0.1 <= abs(value2 * factor / token.value) <= 10:
                    near.append(item)
        for choice, items in (("same_key", same_key), ("near", near)):
            if items:
                new, rel, path = _pick(rng, sorted(set(items)))
                return [(token, new)], {"source": rel, "path": path, "choice": choice}
    return None


def _unit(rng, pool, used, lines):
    free = []
    for t, _ in pool:
        m = _UNIT.match(lines[t.line][t.end :])
        if m and t.line not in used:
            free.append((t, m.group()))
    if not free:
        return None
    token, unit = _pick(rng, free)
    return [(token, token.text, len(unit))], {"unit": unit}


def _sign(rng, pool, used):
    free = [t for t, _ in pool if t.line not in used and t.value != 0]
    if not free:
        return None
    token = _pick(rng, free)
    if token.text[0] in "-−":
        new = token.text[1:]
    elif token.text[0] == "+":
        new = "-" + token.text[1:]
    else:
        new = "-" + token.text
    return [(token, new)], {}


def _digit(rng, pool, used):
    free = [t for t, _ in pool if t.line not in used]
    if not free:
        return None
    token = _pick(rng, free)
    mantissa = re.split(r"[eE]", token.text)[0]
    places = [n for n, c in enumerate(mantissa) if c.isdigit()]
    place = _pick(rng, places)
    options = [
        d
        for d in "0123456789"
        if d != mantissa[place] and not (place == places[0] and d == "0")
    ]
    new = token.text[:place] + _pick(rng, options) + token.text[place + 1 :]
    return [(token, new)], {}


def inject(text, seed, name, root=ROOT):
    """(injected text, defects) for one note: five defects, order W O U S D."""
    rng = random.Random(f"{seed}:{name}")
    lines = text.split("\n")
    in_scope = scope(lines)
    archives = archive_paths(text, root)
    pool = cited(text, root, archives)
    used, defects, edits = set(), [], []
    makers = [
        ("W", lambda: _swap(rng, pool, used)),
        ("O", lambda: _other(rng, pool, used, root)),
        ("U", lambda: _unit(rng, pool, used, lines)),
        ("S", lambda: _sign(rng, pool, used)),
        ("D", lambda: _digit(rng, pool, used)),
    ]
    for cls, make in makers:
        made, real = make(), cls
        if made is None:
            made, real = _digit(rng, pool, used), "D"
        assert made is not None, f"{name}: no target left"
        changes, extra = made
        parts = []
        for change in changes:
            token, new = change[0], change[1]
            drop = change[2] if len(change) > 2 else 0
            assert in_scope[token.line]
            edits.append((token.line, token.start, token.end + drop, new))
            parts.append(
                {
                    "line": token.line + 1,
                    "old": token.text,
                    "new": new,
                    "start": token.start,
                }
            )
        touched = {p["line"] - 1 for p in parts}
        assert not touched & used, f"{name}: a line used twice"
        used |= touched
        if real == "W":
            assert parts[0]["old"] != parts[1]["old"]
        defect = {"class": real, "parts": parts, "sig": changes[0][0].sig, **extra}
        if real != cls:
            defect["substituted_for"] = cls
        defects.append(defect)
    # apply, left to right on each line, moving the recorded spans along
    out = list(lines)
    parts = {(p["line"] - 1, p["start"]): p for d in defects for p in d["parts"]}
    shift = {}
    for line, start, end, new in sorted(edits):
        at = start + shift.get(line, 0)
        out[line] = out[line][:at] + new + out[line][at + end - start :]
        part = parts[(line, start)]
        part["start"], part["end"] = at, at + len(new)
        shift[line] = shift.get(line, 0) + len(new) - (end - start)
    for (line, _), part in parts.items():
        assert out[line][part["start"] : part["end"]] == part["new"]
        assert out[line] != lines[line]
    injected = chr(10).join(out)
    assert injected != text
    # was a digit or sign result cited by chance?
    again = {(t.line, t.start) for t, _ in cited(injected, root, archives)}
    for defect in defects:
        if defect["class"] in "DS":
            part = defect["parts"][0]
            defect["chance_cited"] = (part["line"] - 1, part["start"]) in again
    return injected, defects


def sha(data):
    return hashlib.sha256(data).hexdigest()


def generate(names, seed, directory):
    """Write clean and injected copies and manifest.json; return its hash."""
    directory.mkdir(parents=True, exist_ok=True)
    notes, archives_used = {}, set()
    for name in sorted(names):
        clean = git_show(name)
        text = clean.decode("utf-8")
        injected, defects = inject(text, seed, name)
        data = injected.encode("utf-8")
        assert text.encode("utf-8") == clean and data != clean
        (directory / f"{name}.clean").write_bytes(clean)
        (directory / f"{name}.injected").write_bytes(data)
        archives = archive_paths(text)
        archives_used.update(archives)
        notes[name] = {
            "clean_sha256": sha(clean),
            "injected_sha256": sha(data),
            "archives": archives,
            "defects": defects,
        }
    manifest = {
        "seed": seed,
        "commit": COMMIT,
        "python": platform.python_version(),
        "archive_sha256": {
            a: sha((ROOT / a).read_bytes()) for a in sorted(archives_used)
        },
        "notes": notes,
    }
    data = (
        json.dumps(manifest, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode()
    (directory / "manifest.json").write_bytes(data)
    return sha(data)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("population")
    dev = sub.add_parser("dev")
    dev.add_argument("--seed", default="dev-0")
    held = sub.add_parser("heldout")
    held.add_argument(
        "--reveal-seed", help="after the read: regenerate from a revealed seed"
    )
    held.add_argument("--out", type=Path, default=OUT / "heldout")
    a = p.parse_args(argv)

    names = population()
    if a.command == "population":
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "population.json").write_text(
            json.dumps(
                {"commit": COMMIT, "notes": names, "dev": dev_notes(names)}, indent=1
            )
        )
        print(f"P: {len(names)} notes; dev: {', '.join(dev_notes(names))}")
    elif a.command == "dev":
        digest = generate(dev_notes(names), a.seed, OUT / "dev" / a.seed)
        print(f"dev {a.seed}: manifest {digest}")
    else:
        if a.reveal_seed is None and (a.out / "manifest.json").exists():
            sys.exit("a held-out manifest exists; it is drawn once")
        seed = a.reveal_seed or secrets.token_hex(16)
        print(generate(heldout_notes(names, seed), seed, a.out))


if __name__ == "__main__":
    main()
