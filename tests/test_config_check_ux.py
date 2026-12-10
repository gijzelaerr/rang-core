# SPDX-License-Identifier: MIT
"""`rang-core config check` usability (issues #324, #327, #329, #333): every
problem at once, one line for one bad term, data columns checked against the
MS, and the `--all` help. On W2's synthetic MS (`test_w2_commands.make_ms`,
DATA only); messages and checks only, nothing is written."""

import copy
from pathlib import Path

import pytest
from rang import core_config, core_ms_write
from rang import core_pipeline as pipe
from test_w4_unsupported import refused, run, twin, works, write

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "ms-to-image" / "config.yaml"

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


# -- #324: every problem at once ----------------------------------------------


@needs_writer
def test_three_independent_faults_are_reported_together(tmp_path, capsys):
    ms = twin(tmp_path, "x")
    config = write(
        tmp_path,
        flag={"strategy": "nothere.yaml"},
        calibrate={"refant": "m999"},
        image={"column": "NOPE_DATA"},
    )
    refused(
        capsys,
        "check",
        config,
        ms,
        "flag.strategy: no file",
        "calibrate.refant: no antenna named 'm999'",
        "image.column:",
        "NOPE_DATA",
    )


@needs_writer
def test_refusals_files_and_the_ms_are_reported_together(tmp_path, capsys):
    ms = twin(tmp_path, "x")
    config = write(
        tmp_path,
        data={"write_weights": True, "weights": "as_is"},
        flag={"strategy": "nothere.yaml"},
        image={"column": "NOPE_DATA"},
    )
    refused(
        capsys,
        "check",
        config,
        ms,
        "data.write_weights",
        "flag.strategy: no file",
        "image.column:",
    )
    with pytest.raises(core_config.ConfigError) as err:
        pipe.check_config(config, ms, ["flag", "image"])
    assert err.value.errors[0][0] == "data.write_weights"
    assert any("NOPE_DATA" in p for p in err.value.problems)


@needs_writer
def test_checks_that_need_resolved_fields_are_named_as_not_checked(tmp_path, capsys):
    ms = twin(tmp_path, "x")
    config = write(
        tmp_path,
        calibrate={"model": {"source": "setjy"}},
        image={"fields": ["NOPE"]},
    )
    code, err = run(capsys, "check", config, ms)
    assert code == 2
    assert "NOPE" in err
    assert "not checked: setjy model, complex-term transfer (apply)" in err
    assert "need the problems above fixed first" in err


def test_schema_errors_say_what_was_not_checked(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("version: 1\nflag: {strategy: nothere.yaml, nope: 1}\n")
    with pytest.raises(core_config.ConfigError) as err:
        pipe.check_config(path)
    assert "flag.nope: unknown key" in str(err.value)
    assert "not checked: the refusals and the input files" in str(err.value)


# -- #327: one bad term, one line -----------------------------------------------


def test_a_bad_term_type_gives_one_error_not_ten():
    raw = core_config.load(EXAMPLE)
    raw["calibrate"]["primary"]["terms"][0]["type"] = "KK"
    _, errors = core_config.resolve(raw)
    assert errors == [
        (
            "calibrate.primary.terms[0].type",
            f"must be one of {list(core_config.TERM_TYPES)}, not 'KK'",
        )
    ]


def test_references_to_a_missing_name_collapse_into_one_line():
    raw = copy.deepcopy(core_config.load(EXAMPLE))
    for term in raw["calibrate"]["secondary"]["terms"]:
        term["preapply"] = ["Kx", "B"]
    _, errors = core_config.resolve(raw)
    assert errors == [
        (
            "calibrate.secondary.terms[0].preapply[0]",
            "no term named 'Kx' (also used in calibrate.secondary.terms[1].preapply[0])",
        )
    ]


def test_a_bad_term_keeps_refusing_a_reference_to_no_term():
    raw = core_config.load(EXAMPLE)
    raw["calibrate"]["primary"]["terms"][0]["type"] = "KK"
    raw["apply"]["targets"][0]["tables"][0] = "Kx"
    _, errors = core_config.resolve(raw)
    assert [p for p, _ in errors] == [
        "calibrate.primary.terms[0].type",
        "apply.targets[0].tables[0]",
    ]


# -- #329: the named column exists ------------------------------------------------


@needs_writer
@pytest.mark.parametrize(
    ("extra", "word"),
    [
        ({"image": {"column": "NOPE_DATA"}}, "image.column:"),
        ({"flag": {"column": "NOPE_DATA"}}, "flag.column:"),
        (
            {"calibrate": {"model": {"source": "column", "column": "NOPE_DATA"}}},
            "calibrate.model.column:",
        ),
    ],
)
def test_a_column_the_ms_lacks_is_refused_by_check(tmp_path, capsys, extra, word):
    ms = twin(tmp_path, "x")
    refused(capsys, "check", write(tmp_path, **extra), ms, word, "has no NOPE_DATA")


@needs_writer
def test_a_column_an_earlier_stage_writes_is_not_refused(tmp_path, capsys):
    ms = twin(tmp_path, "x")
    corrected = write(tmp_path, "c.yaml", image={"column": "CORRECTED_DATA"})
    works(capsys, "check", corrected, ms)  # apply writes it (check runs every stage)
    with pytest.raises(pipe.Refused, match="image.column: .* has no CORRECTED_DATA"):
        pipe.check_config(corrected, ms, ["image"])  # nothing writes it first
    model = write(
        tmp_path,
        "m.yaml",
        calibrate={"model": {"source": "setjy"}},
        image={"column": "MODEL_DATA"},
    )
    config = core_config.validate(core_config.load(model), ["calibrate", "image"])
    info = pipe.inspect_ms(ms)
    assert pipe.column_problems(config, info, ["calibrate", "image"]) == []
    assert pipe.column_problems(config, info, ["image"]) != []


def test_column_names_keep_their_schema_pattern():
    raw = {"version": 1, "image": {"column": "nope data"}}
    _, errors = core_config.resolve(raw)
    assert errors[0][0] == "image.column"


# -- #333: the --all help -----------------------------------------------------------


def test_config_check_all_help_says_what_it_does(capsys):
    from rang import core_cli

    with pytest.raises(SystemExit):
        core_cli.dispatch(["config", "check", "-h"])
    out = " ".join(capsys.readouterr().out.split())
    assert "check for every stage, not only run.stages" in out
    assert "list what every stage cannot run yet" not in out
