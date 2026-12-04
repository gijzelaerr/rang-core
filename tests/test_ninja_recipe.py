# SPDX-License-Identifier: MIT
"""The Stimela Ninja recipe (issue 70, research/stimela-ninja.md):
recipes/rang_chain.py chains the cabs of recipes/rang-cabs.yaml, the ones the
Stimela 2 recipe uses, as shinobi reads them. The cabs' inputs are checked
against the commands' arguments and the command lines they build against the
ones a user types. Those tests are skipped without stimela-ninja (the
`stimela-ninja` extra: Python 3.11 or newer, not Windows); the two static
tests run everywhere."""

import argparse
import importlib.util
import re
from pathlib import Path

import pytest
from rang import core_cli

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes" / "rang_chain.py"
VERBS = ("flag", "calibrate", "apply", "image")


@pytest.fixture(scope="module")
def recipe():
    pytest.importorskip("shinobi")
    spec = importlib.util.spec_from_file_location("rang_chain_recipe", RECIPE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pipeline_arguments(verb):
    parser = argparse.ArgumentParser()
    core_cli._configure_pipeline(verb)(parser)
    positional = [a.dest for a in parser._actions if not a.option_strings]
    options = {
        a.option_strings[0]: a
        for a in parser._actions
        if a.option_strings and a.option_strings[0] != "-h"
    }
    return parser, positional, options


def test_ninja_cabs_take_the_commands_arguments(recipe):
    from shinobi.policies import build_argv

    assert sorted(recipe.CABS) == sorted(f"rang-{v}" for v in VERBS)
    for verb in VERBS:
        cab = recipe.CABS[f"rang-{verb}"]
        # binary: the console script, not a function called in process.
        assert cab.command == f"rang-core {verb}" and cab.flavour == "binary"
        assert verb in core_cli.USER_COMMANDS
        parser, positional, options = _pipeline_arguments(verb)
        fields = cab.inputs_model.model_fields
        given = [
            n for n in fields if n in cab.field_meta and cab.field_meta[n].positional
        ]
        assert given == positional == ["config", "ms"]
        assert all(fields[n].is_required() for n in given)
        named = {
            cab.policies.prefix + cab.param_name(n): n for n in fields if n not in given
        }
        assert set(named) == set(options) == {"--run-dir", "--force"}
        assert not any(fields[n].is_required() for n in named.values())
        assert fields[named["--force"]].annotation == (bool | None)
        assert isinstance(options["--force"], argparse._StoreTrueAction)
        # The command line shinobi builds parses as the command's own.
        inputs = cab.inputs_model(config="c.yaml", ms="my.ms")
        argv = build_argv(cab, inputs.model_dump())
        assert argv == ["rang-core", verb, "c.yaml", "my.ms"]
        inputs = cab.inputs_model(config="c.yaml", ms="my.ms", run_dir="r", force=True)
        argv = build_argv(cab, inputs.model_dump())
        assert argv[:2] == ["rang-core", verb]
        args = parser.parse_args(argv[2:])
        assert (args.config, args.ms, args.run_dir, args.force) == (
            "c.yaml",
            "my.ms",
            "r",
            True,
        )


def test_ninja_recipe_chains_the_four_commands_in_order(recipe):
    from shinobi.graph import build_graph

    chain = recipe.rang_chain
    # native: the console script on PATH. cache off: state.json in the run
    # directory is the only thing that skips a finished stage.
    assert chain.backend == "native" and chain.cache is False
    assert list(chain.inputs_model.model_fields) == ["config", "ms", "run_dir"]
    assert not chain.inputs_model.model_fields["run_dir"].is_required()
    assert [s.name for s in chain.steps] == list(VERBS)
    for i, step in enumerate(chain.steps):
        assert step.step is recipe.CABS[f"rang-{step.name}"]
        assert step.step.backend is None and step.step.cache is None
        assert {k: v.field for k, v in step.wiring.items()} == {
            "config": "config",
            "ms": "ms",
            "run_dir": "run_dir",
        }
        assert not step.params  # no --force from the recipe
        # Each stage waits for the one before it at any max_workers.
        assert step.after == ([VERBS[i - 1]] if i else [])
    build_graph(chain)  # raises RecipeGraphError on a bad edge or field


def test_ninja_recipe_is_a_user_recipe_beside_the_stimela2_cabs():
    text = RECIPE.read_text(encoding="utf-8")
    assert text.startswith("# rang-recipe: user\n# SPDX-License-Identifier: MIT\n")
    assert 'load_file(Path(__file__).with_name("rang-cabs.yaml"))' in text
    assert "ninja run recipes/rang_chain.py:rang_chain" in text


def test_the_stimela_ninja_extra_is_pinned_and_installs_nothing_where_it_cannot_run():
    """shinobi needs Python 3.11 and fcntl (POSIX); rang-core declares 3.10
    and Windows, so the extra carries markers instead of failing to resolve."""
    from packaging.requirements import Requirement

    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    line = re.search(r"^stimela-ninja = \[(.*)\]$", text, re.MULTILINE).group(1)
    pins = {}
    for item in re.findall(r'"([^"]+)"', line):
        requirement = Requirement(item)
        pins[requirement.name] = str(requirement.specifier)
        ok = {"python_version": "3.11", "sys_platform": "linux"}
        assert requirement.marker.evaluate(ok), item
        assert requirement.marker.evaluate({**ok, "sys_platform": "darwin"}), item
        assert not requirement.marker.evaluate({**ok, "python_version": "3.10"}), item
        assert not requirement.marker.evaluate({**ok, "sys_platform": "win32"}), item
    assert pins == {"stimela-ninja": "==0.2.0b1", "dosho": "==0.2.0b2"}
