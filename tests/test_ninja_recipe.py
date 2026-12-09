# SPDX-License-Identifier: MIT
"""Issue #70 (research/ninja-recipe.md): the Stimela Ninja recipe
recipes/rang_ninja.py runs the four rang-core commands with their own
arguments. The static checks run everywhere; the ones that import the recipe
need stimela-ninja (the `stimela-ninja` extra, Linux and macOS only) and are
skipped without it."""

import argparse
import importlib.util
import re
from pathlib import Path

import pytest
from rang import core_cli

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes" / "rang_ninja.py"
VERBS = ("flag", "calibrate", "apply", "image")


def _pipeline_parser(verb):
    parser = argparse.ArgumentParser()
    core_cli._configure_pipeline(verb)(parser)
    return parser


def _pipeline_arguments(verb):
    parser = _pipeline_parser(verb)
    positional = [a.dest for a in parser._actions if not a.option_strings]
    options = {
        a.option_strings[0]: a
        for a in parser._actions
        if a.option_strings and a.option_strings[0] != "-h"
    }
    return positional, options


def test_recipe_file_is_a_user_recipe_on_the_console_commands():
    text = RECIPE.read_text(encoding="utf-8")
    assert text.startswith("# SPDX-License-Identifier: MIT\n# rang-recipe: user\n")
    assert re.search(
        r'^VERBS = \("flag", "calibrate", "apply", "image"\)$', text, re.MULTILINE
    )
    assert 'command=f"rang-core {verb}"' in text
    assert "flavour" not in text  # binary: the console script, not a function
    assert 'backend="native"' in text
    for verb in VERBS:
        assert verb in core_cli.USER_COMMANDS


def test_the_extra_is_pinned_and_optional():
    from packaging.requirements import Requirement

    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    deps = re.search(r"^dependencies = \[(.*)\]$", text, re.MULTILINE).group(1)
    assert "stimela" not in deps
    line = re.search(r"^stimela-ninja = \[(.*)\]$", text, re.MULTILINE).group(1)
    (req,) = [Requirement(s.strip().strip('"')) for s in line.split('",')]
    assert req.name == "stimela-ninja" and str(req.specifier) == "==0.1.0"
    env = {"python_version": "3.14", "sys_platform": "linux"}
    assert req.marker.evaluate(env)
    assert not req.marker.evaluate({**env, "sys_platform": "win32"})
    assert not req.marker.evaluate({**env, "python_version": "3.10"})
    # The Stimela 2 extra is untouched.
    assert re.search(
        r"""^recipes = \["stimela==2\.1\.4; python_version < '3\.14'"\]$""",
        text,
        re.MULTILINE,
    )


@pytest.fixture(scope="module")
def recipe():
    pytest.importorskip("shinobi")
    spec = importlib.util.spec_from_file_location("rang_ninja", RECIPE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cabs_inputs_are_the_commands_arguments(recipe):
    from shinobi.policies import build_argv

    assert tuple(recipe.CABS) == VERBS
    for verb in VERBS:
        cab = recipe.CABS[verb]
        assert cab.command == f"rang-core {verb}" and cab.flavour == "binary"
        assert cab.backend == "native"
        positional, options = _pipeline_arguments(verb)
        fields = list(cab.inputs_model.model_fields)
        given = [
            f
            for f in fields
            if cab.field_meta.get(f, None) is not None
            and (cab.field_meta[f].positional or cab.field_meta[f].positional_head)
        ]
        assert given == positional == ["config", "ms"]
        named = {"--" + cab.param_name(f) for f in fields if f not in given}
        assert named == set(options) == {"--run-dir", "--force", "--keep-stale-code"}
        assert isinstance(options["--force"], argparse._StoreTrueAction)
        # The argv the cab builds is what the user types, and rang's own
        # parser reads it back to the same values.
        assert build_argv(cab, {"config": Path("c.yaml"), "ms": Path("x.ms")}) == [
            "rang-core",
            verb,
            "c.yaml",
            "x.ms",
        ]
        argv = build_argv(
            cab,
            {
                "config": Path("c.yaml"),
                "ms": Path("x.ms"),
                "run_dir": "rd",
                "force": True,
            },
        )
        assert argv[:4] == ["rang-core", verb, "c.yaml", "x.ms"]
        parsed = _pipeline_parser(verb).parse_args(argv[2:])
        assert (parsed.config, parsed.ms, parsed.run_dir, parsed.force) == (
            "c.yaml",
            "x.ms",
            "rd",
            True,
        )
        assert "--force" not in build_argv(
            cab, {"config": Path("c"), "ms": Path("m"), "force": False}
        )


def test_chain_runs_the_four_commands_in_order(recipe):
    from shinobi.graph import build_graph

    chain = recipe.chain
    assert [s.name for s in chain.steps] == list(VERBS)
    assert [s.step.command for s in chain.steps] == [f"rang-core {v}" for v in VERBS]
    graph = build_graph(chain)
    assert graph.names == list(VERBS)
    # Each step waits for the one before it: the MS it echoes is the next
    # step's input.
    assert graph.deps == [set(), {0}, {1}, {2}]
    for step in chain.steps:
        assert {"config", "ms", "run_dir"} <= set(step.wiring)
        assert step.wiring["config"].field == "config"
        assert step.wiring["run_dir"].field == "run_dir"
