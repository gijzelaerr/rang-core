"""Issue #199: `flag.strategy` as a map by role or field, each group flagged
with its own strategy; byte-identical to one run per strategy."""

import json
import shutil

import numpy as np
import pytest
from rang import core_config
from test_w2_commands import STRATEGY, cli, column, make_ms, pytestmark  # noqa: F401

# SumThreshold flags nothing on the synthetic data, so the second strategy
# unflags instead: the two differ on every group.
LOOSE = """\
strategies:
  - name: nans
    task: flag_nans_zeros
  - name: un
    task: unflag
"""


def _config(tmp_path, name, flag):
    (tmp_path / "cal.yaml").write_text(STRATEGY, encoding="utf-8")
    (tmp_path / "tgt.yaml").write_text(LOOSE, encoding="utf-8")
    path = tmp_path / name
    path.write_text(
        f"version: 1\nfields: {{fcal: [CAL], target: [TGT]}}\nflag: {flag}\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    "flag",
    [
        "{strategy: {calibrators: cal.yaml, target: tgt.yaml}}",
        "{strategy: {all: cal.yaml, TGT: tgt.yaml}}",
        "{strategy: {fcal: cal.yaml, 1: tgt.yaml}}",
    ],
)
def test_a_map_equals_one_run_per_strategy(tmp_path, flag):
    one = make_ms(tmp_path / "one.ms")
    two = tmp_path / "two.ms"
    shutil.copytree(one, two)
    cal = _config(tmp_path, "cal.yaml.cfg", "{strategy: cal.yaml, fields: [CAL]}")
    tgt = _config(tmp_path, "tgt.yaml.cfg", "{strategy: tgt.yaml, fields: [TGT]}")
    cli("--no-receipt", "flag", cal, one, "--run-dir", tmp_path / "r1")
    cli("--no-receipt", "flag", tgt, one, "--run-dir", tmp_path / "r2")
    both = _config(tmp_path, "map.cfg", flag)
    cli("--no-receipt", "flag", both, two)
    assert np.array_equal(column(one, "FLAG"), column(two, "FLAG"))
    summary = json.loads(
        (two.with_name("two.ms.rang-run") / "flag" / "summary.json").read_text(
            encoding="utf-8"
        )
    )
    used = {g["field"]: g["strategy"] for g in summary["groups"]}
    assert used == {
        "CAL": str(tmp_path / "cal.yaml"),
        "TGT": str(tmp_path / "tgt.yaml"),
    }
    assert set(summary["strategy_sha256"]) == set(used.values())


def test_the_two_strategies_flag_differently(tmp_path):
    a, b = make_ms(tmp_path / "a.ms"), tmp_path / "b.ms"
    shutil.copytree(a, b)
    cli("--no-receipt", "flag", _config(tmp_path, "a.cfg", "{strategy: cal.yaml}"), a)
    cli("--no-receipt", "flag", _config(tmp_path, "b.cfg", "{strategy: tgt.yaml}"), b)
    assert not np.array_equal(column(a, "FLAG"), column(b, "FLAG"))


def test_a_field_without_a_strategy_or_with_two_is_refused(tmp_path, capsys):
    ms = make_ms(tmp_path / "x.ms")
    before = column(ms, "FLAG")
    for flag, want in [
        ("{strategy: {fcal: cal.yaml}}", "no strategy for field 'TGT'"),
        (
            "{strategy: {all: cal.yaml, CAL: cal.yaml, 0: tgt.yaml}}",
            "field 'CAL' has different strategies under CAL, 0",
        ),
    ]:
        config = _config(tmp_path, "c.cfg", flag)
        with pytest.raises(SystemExit) as exc:
            cli("--no-receipt", "flag", config, ms, "--run-dir", tmp_path / "r")
        assert exc.value.code == 2
        assert want in capsys.readouterr().err
        assert np.array_equal(column(ms, "FLAG"), before)


def test_the_config_takes_a_map_and_an_a_term_needs_its_own_strategy():
    raw = {
        "version": 1,
        "fields": {"fcal": ["CAL"], "target": ["TGT"]},
        "flag": {"strategy": {"calibrators": "c.yaml", "target": "t.yaml"}},
        "calibrate": {"primary": {"terms": [{"type": "K"}, {"type": "A"}]}},
    }
    config, errors = core_config.resolve(raw)
    assert errors == []
    refused = core_config.refusals(config, ["flag", "calibrate"])
    assert any(
        r.path.endswith(".strategy") and "flag.strategy is a map" in r.text
        for r in refused
    ), refused
    raw["flag"]["strategy"] = {"calibrators": 3}
    _, errors = core_config.resolve(raw)
    assert any(p == "flag.strategy" for p, _ in errors)


def test_a_map_value_takes_a_strategy_name(tmp_path):
    """Map values go through `strategy_file`, so they take issue #197's
    names as a single strategy does."""
    from rang import strategies

    one = make_ms(tmp_path / "one.ms")
    two = tmp_path / "two.ms"
    shutil.copytree(one, two)
    plain = _config(tmp_path, "plain.cfg", "{strategy: tricolour:default}")
    cli("--no-receipt", "flag", plain, one, "--run-dir", tmp_path / "r1")
    tgt = _config(tmp_path, "tgt.cfg", "{strategy: tgt.yaml, fields: [TGT]}")
    cli("--no-receipt", "flag", tgt, one, "--run-dir", tmp_path / "r2")
    both = _config(
        tmp_path,
        "map.cfg",
        "{strategy: {calibrators: tricolour:default, TGT: tgt.yaml}}",
    )
    cli("--no-receipt", "flag", both, two)
    assert np.array_equal(column(one, "FLAG"), column(two, "FLAG"))
    summary = json.loads(
        (two.with_name("two.ms.rang-run") / "flag" / "summary.json").read_text(
            encoding="utf-8"
        )
    )
    used = {g["field"]: g["strategy"] for g in summary["groups"]}
    assert used["CAL"] == str(strategies.path("tricolour:default"))
    assert used["TGT"] == str(tmp_path / "tgt.yaml")
