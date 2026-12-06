# SPDX-License-Identifier: MIT
"""`tools/provenance_check.py` and the injector of research/provenance-check.md,
on a note and an archive built inside each test (never on `research/`)."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    sys.path.insert(0, str(ROOT / "tools"))
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


inject = _load("provenance_inject")
check = _load("provenance_check")

NOTE = """# A note

Archive [a.json](results/a.json). Run of 2026-12-05, `-j 16`, version 0.2.7.

- The wall was 123.456 s and the peak 0.3271 Jy, offset -2.5013e-3.
- Derived: 37.5 %.

| Arm | rms | wall |
| --- | --- | --- |
| A | 0.01234 | 411.25 |
| B | 0.04321 | 398.50 |
"""


def _root(tmp_path):
    results = tmp_path / "research" / "results"
    results.mkdir(parents=True)
    archive = {
        "wall_s": 123.4561,
        "peak": 0.32714,
        "offset": -2.5013e-3,
        "arms": {
            "A": {"rms": 0.012341, "wall": 411.25},
            "B": {"rms": 0.043212, "wall": 398.5},
        },
    }
    (results / "a.json").write_text(json.dumps(archive))
    return tmp_path


def test_tokens_skip_dates_code_versions_and_names():
    texts = [t.text for t in inject.tokens(NOTE)]
    assert "123.456" in texts and "-2.5013e-3" in texts and "0.01234" in texts
    assert not {"2026", "16", "0.2.7", "2"} & set(texts)
    assert [t.text for t in inject.tokens("pilot-512 and 0.4-1.0 and #57")] == [
        "0.4",
        "1.0",
    ]


def test_clean_note_has_no_flags_and_counts_cited(tmp_path):
    report = check.check_text(NOTE, _root(tmp_path))
    assert report.archives == ["research/results/a.json"]
    assert report.flags == []
    assert (report.numbers, report.cited) == (8, 7)  # 37.5 is derived


def test_sign_and_digit_errors_are_flagged(tmp_path):
    root = _root(tmp_path)
    wrong = NOTE.replace("-2.5013e-3", "2.5013e-3").replace("123.456", "123.956")
    flags = check.check_text(wrong, root).flags
    assert [(f.kind, f.text) for f in flags] == [
        ("digit", "123.956"),
        ("sign", "2.5013e-3"),
    ]
    assert all(wrong.split("\n")[f.line - 1][f.start : f.end] == f.text for f in flags)


def test_swap_is_not_seen_by_default(tmp_path):
    root = _root(tmp_path)
    swapped = (
        NOTE.replace("0.01234", "X")
        .replace("0.04321", "0.01234")
        .replace("X", "0.04321")
    )
    assert check.check_text(swapped, root).flags == []


def test_injector_plants_five_defects_on_distinct_lines(tmp_path):
    root = _root(tmp_path)
    text = NOTE + "".join(
        f"\n- Again {v}.\n" for v in ("411.25", "398.50", "0.3271", "123.456")
    )
    injected, defects = inject.inject(text, "t", "note.md", root)
    assert len(defects) == 5 and injected != text
    lines = [p["line"] for d in defects for p in d["parts"]]
    assert len(lines) == len(set(lines))
    for defect in defects:
        for part in defect["parts"]:
            assert (
                injected.split("\n")[part["line"] - 1][part["start"] : part["end"]]
                == part["new"]
            )
