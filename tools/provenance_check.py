# SPDX-License-Identifier: MIT
"""Re-read a research note's numbers from the result archives it links.

    python tools/provenance_check.py research/NOTE.md [...] [--json]

For each note: the JSON archives it links under `research/results/`, how many
of its numbers (three or more significant digits) occur in them to the printed
precision ("cited"), how many do not, and flags: numbers that look like a
wrong copy of an archived value. The checker reads the note's text and the
archives only; it keeps no baseline of the note.

Protocol and measured recall: research/provenance-check.md. The number
tokenizer and the archive reader are the experiment's
(`tools/provenance_inject.py`), so that the two agree on what a number is.

Flag kinds (default):

- `sign`: the number is not in the archives, its negative is.
- `digit`: a number of six or more significant digits is not in the
  archives; a value one digit away is.

With `--all`, also the rules that gave 1 to 5 false alarms per note each on
the development notes, 11.6 together:

- `digit` for numbers of four or more digits, or of three where the
  neighbouring numbers cite the same place;
- `context`: the number is in the archives, but not where the other numbers
  of its line, table row or table column are;
- `uncited`: the number is not in the archives, in a line or row whose other
  numbers all are.

**The flags are not validated**: on the held-out planted defects the default
rules found 11 of 41 value errors (9 of 10 sign flips, 2 of 11 digits) at 2.6
false alarms per note, against a bar of 0.95 and 1. Read a flag as a place to
look, and no flag as no evidence.

Not seen by any rule: two numbers exchanged, a number from another arm (both
still occur in the archives), a dropped unit, and any number the archives do
not hold.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import provenance_inject as ref

MIN_SIG = 3
MAX_HITS = 200  # a number with more matching leaves than this cites nothing


# Tuned on the ten development notes (research/provenance-check.md): the sign
# and long-number digit rules cost under one false alarm per note there; the
# context and uncited rules, and digit flags on short numbers, cost 1 to 5 each
# (research/results/provenance-check/dev-rules.json).
DEFAULT = {
    "sign_max_hits": 10,
    "sign_min_sig": 3,
    "digit_min_sig": 6,
    "digit_in_place": False,
    "digit_max_near": 99,
    "peers": 99,
    "share": 0.75,
    "context_max_hits": 3,
    "uncited_peers": 99,
    "uncited_share": 1.0,
}
EVERY_RULE = {
    **DEFAULT,
    "digit_min_sig": 4,
    "digit_in_place": True,
    "peers": 2,
    "uncited_peers": 3,
}


@dataclass(frozen=True)
class Flag:
    line: int  # 1-based
    start: int
    end: int
    text: str
    kind: str
    why: str


@dataclass
class Report:
    archives: list
    numbers: int
    cited: int
    flags: list
    messages: list


def _hits(token, archives, root):
    out = []
    for rel in archives:
        for factor, (key, path, _) in ref.matches(token, rel, root):
            out.append((rel, "/".join(map(str, path[:-1])), key, path))
            if len(out) > MAX_HITS:
                return out
    return out


def _with_text(token, text):
    """The token as it would be with another printed text."""
    value = float(text.replace(",", "").replace("−", "-"))
    return replace(token, text=text, value=value)


def _digit_neighbours(token):
    mantissa = re.split(r"[eE]", token.text)[0]
    first = next(n for n, c in enumerate(mantissa) if c.isdigit())
    for place, char in enumerate(mantissa):
        if not char.isdigit():
            continue
        for digit in "0123456789":
            # not a leading zero (1,000,000 is not a miscopied 0): fixed after
            # the held-out read, post hoc (research/provenance-check.md, A2)
            if digit != char and not (place == first and digit == "0"):
                yield _with_text(
                    token, token.text[:place] + digit + token.text[place + 1 :]
                )


def _negated(token):
    text = token.text[1:] if token.text[0] in "-−" else "-" + token.text.lstrip("+")
    return _with_text(token, text)


def _groups(tokens):
    """{(kind, id): [token index]}: lines, table rows, table columns."""
    groups = defaultdict(list)
    for n, t in enumerate(tokens):
        groups[("row" if t.table >= 0 else "line", t.line)].append(n)
        if t.table >= 0:
            groups[("column", t.table, t.cell)].append(n)
    return groups


def _contexts(hits, kind):
    """The archive places a token's matches lie in, for one group kind."""
    out = set()
    for rel, parent, key, _ in hits:
        out.add(("file", rel))
        if kind == "column":
            out.add(("key", key))
        else:
            out.add(("parent", rel, parent))
    return out


def check_text(text, root=ROOT, params=None):
    """A Report for one note's text."""
    p = {**DEFAULT, **(params or {})}
    archives = ref.archive_paths(text, root)
    messages = []
    if not archives:
        messages.append("no JSON archive under research/results/ is linked")
    tokens = [t for t in ref.tokens(text) if t.sig >= MIN_SIG]
    hits = [_hits(t, archives, root) for t in tokens]
    cited = [bool(h) and len(h) <= MAX_HITS for h in hits]
    flags = {}

    def flag(n, kind, why):
        t = tokens[n]
        flags.setdefault(n, Flag(t.line + 1, t.start, t.end, t.text, kind, why))

    # the consensus place of each group
    consensus = defaultdict(list)  # token index -> [(group, context, support, size)]
    for group, members in _groups(tokens).items():
        kind = group[0]
        places = [_contexts(hits[n], kind) if cited[n] else set() for n in members]
        for at, n in enumerate(members):
            others = [c for k, c in enumerate(places) if k != at]
            count = Counter(c for cs in others for c in cs)
            n_cited = sum(bool(c) for c in others)
            for context, support in count.items():
                consensus[n].append((group, context, support, n_cited, len(others)))

    for n, token in enumerate(tokens):
        if cited[n]:
            mine = {k: _contexts(hits[n], k) for k in ("line", "row", "column")}
            for group, context, support, n_cited, _ in consensus[n]:
                if context[0] == "file" and len(archives) < 2:
                    continue
                if (
                    support >= p["peers"]
                    and support >= p["share"] * n_cited
                    and context not in mine[group[0]]
                    and len(hits[n]) <= p["context_max_hits"]
                ):
                    flag(n, "context", f"{group[0]} peers cite {'/'.join(context[1:])}")
                    break
            continue
        if len(hits[n]) > MAX_HITS:
            continue
        negative = _hits(_negated(token), archives, root)
        if (
            negative
            and len(negative) <= p["sign_max_hits"]
            and token.sig >= p["sign_min_sig"]
        ):
            flag(n, "sign", f"{negative[0][0]}: {'/'.join(map(str, negative[0][3]))}")
            continue
        near = []
        for neighbour in _digit_neighbours(token):
            near += [(neighbour.text, h) for h in _hits(neighbour, archives, root)[:3]]
        local = {c for _, c, *_ in consensus[n] if c[0] in ("file", "parent", "key")}
        for other, (rel, parent, key, path) in near:
            in_place = ("parent", rel, parent) in local or ("key", key) in local
            if len(near) > p["digit_max_near"]:
                break
            if token.sig >= p["digit_min_sig"] or (in_place and p["digit_in_place"]):
                flag(n, "digit", f"{other} at {rel}: {'/'.join(map(str, path))}")
                break
        if n in flags:
            continue
        for group, _context, support, n_cited, size in consensus[n]:
            if (
                group[0] != "column"
                and n_cited >= p["uncited_peers"]
                and n_cited >= p["uncited_share"] * size
            ):
                flag(
                    n,
                    "uncited",
                    f"the other {size} numbers of this {group[0]} are cited",
                )
                break
    return Report(
        archives=archives,
        numbers=len(tokens),
        cited=sum(cited),
        flags=[flags[n] for n in sorted(flags)],
        messages=messages,
    )


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("notes", nargs="+", type=Path)
    p.add_argument("--json", action="store_true")
    p.add_argument("--all", action="store_true", help="every rule, many false alarms")
    a = p.parse_args(argv)
    out = {}
    for note in a.notes:
        report = check_text(
            note.read_bytes().decode("utf-8"), params=EVERY_RULE if a.all else None
        )
        out[note.as_posix()] = {
            "archives": len(report.archives),
            "numbers": report.numbers,
            "cited": report.cited,
            "uncited": report.numbers - report.cited,
            "messages": report.messages,
            "flags": [vars(f) for f in report.flags],
        }
        if not a.json:
            print(
                f"{note.as_posix()}: {len(report.archives)} archives, "
                f"{report.cited} of {report.numbers} numbers cited, "
                f"{len(report.flags)} flags (not validated)"
            )
            for message in report.messages:
                print(f"  note: {message}")
            for f in report.flags:
                print(f"  {note.as_posix()}:{f.line}: {f.text} [{f.kind}] {f.why}")
    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
