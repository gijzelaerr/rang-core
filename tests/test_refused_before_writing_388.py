"""Issue #388: every refusal class of `rang-core run` is raised before
anything is written. Each bad configuration runs the whole chain on the w2
fixture and must exit 2 with the MS's files byte-identical, no flag
versions and no new columns (the W4 contract in core_pipeline's docstring)."""

import hashlib

import pytest
from rang import core_ms
from rang.formats import flagversions
from test_w2_commands import cli, fake_gemclean, make_ms, pytestmark, write_config  # noqa: F401

STAGES = "run: {stages: [flag, calibrate, apply, image]}\n"
BAD_STRATEGY = "strategies:\n  - name: x\n    task: no_such_task\n"


def _replace(old, new):
    return lambda text: text.replace(old, new)


def _append(extra):
    return lambda text: text + extra


# (id, edit of the configuration text, extra files {name: text}, refusal text)
CASES = [
    ("unknown-field", _replace("target: [TGT]", "target: [NOPE]"), {}, "'NOPE'"),
    (
        "unknown-refant",
        _replace("calibrate:\n", "calibrate:\n  refant: m999\n"),
        {},
        "m999",
    ),
    (
        "missing-image-column",
        _replace("size: [64, 64]", "size: [64, 64]\n  column: NOPE_DATA"),
        {},
        "image.column",
    ),
    (
        "missing-flag-column",
        _replace(
            "{strategy: strategy.yaml}", "{strategy: strategy.yaml, column: NOPE_DATA}"
        ),
        {},
        "flag.column",
    ),
    ("missing-strategy", _replace("strategy.yaml}", "nope.yaml}"), {}, "nope.yaml"),
    (
        "bad-strategy",
        _replace("strategy.yaml}", "bad.yaml}"),
        {"bad.yaml": BAD_STRATEGY},
        "no_such_task",
    ),
    ("no-rows-in-scans", _append("data: {scans: [99]}\n"), {}, "scans [99]"),
    (
        "missing-fits-mask",
        _replace("size: [64, 64]", "size: [64, 64]\n  fits_mask: nope.fits"),
        {},
        "nope.fits",
    ),
    ("missing-gemclean", None, {}, "image.gemclean"),
    (
        "memory-limit",
        _append("data: {memory_limit_gb: 0.0001}\n"),
        {},
        "raise the limit",
    ),
    (
        "unknown-apply-field",
        _append("apply: {targets: [{field: NOPE, tables: [complex]}]}\n"),
        {},
        "'NOPE'",
    ),
    (
        "missing-sky-model",
        _replace("calibrate:\n", "calibrate:\n  model: {source: lsm, lsm: nope.lsm}\n"),
        {},
        "nope.lsm",
    ),
    ("schema-typo", _append("imgae: {size: [64, 64]}\n"), {}, "imgae: unknown key"),
]


def _snapshot(ms):
    """{relative path: SHA-256} of every file of the MS but its lock."""
    out = {}
    for p in sorted(ms.rglob("*")):
        if p.is_file() and p.name != "table.lock":
            out[p.relative_to(ms).as_posix()] = hashlib.sha256(
                p.read_bytes()
            ).hexdigest()
    return out


@pytest.mark.parametrize(
    ("case", "edit", "files", "why"), CASES, ids=[c[0] for c in CASES]
)
def test_a_refused_run_writes_nothing(tmp_path, capsys, case, edit, files, why):
    ms = make_ms(tmp_path / "x.ms")
    gemclean = (
        tmp_path / "no-such-gemclean"
        if case == "missing-gemclean"
        else fake_gemclean(tmp_path)
    )
    config = write_config(tmp_path, STAGES, gemclean=gemclean)
    if edit is not None:
        config.write_text(edit(config.read_text(encoding="utf-8")), encoding="utf-8")
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    with core_ms.open_table(ms) as t:
        columns = sorted(t.columns)
    before = _snapshot(ms)
    with pytest.raises(SystemExit) as exc:
        cli("--no-receipt", "run", config, ms)
    err = capsys.readouterr().err
    assert exc.value.code == 2, err
    assert "refused" in err and why in err, err
    assert _snapshot(ms) == before
    assert flagversions.versions(ms) == []
    assert not (tmp_path / "x.ms.flagversions").exists()
    with core_ms.open_table(ms) as t:
        assert sorted(t.columns) == columns
