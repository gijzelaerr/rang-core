# SPDX-License-Identifier: MIT
"""Issue #70 (research/ninja-recipe.md): the Stimela Ninja recipe
recipes/rang_ninja.py chains the cabs of recipes/rang-cabs.yaml, the ones the
Stimela 2 recipe uses, as shinobi reads them. The cabs' inputs are checked
against the commands' arguments and the command lines they build against the
ones a user types. Those tests need stimela-ninja (the `stimela-ninja` extra:
Python 3.11 or newer, not Windows) and are skipped without it; the two static
tests run everywhere."""

import argparse
import importlib.util
import re
from pathlib import Path

import pytest
from rang import core_cli

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "recipes" / "rang_ninja.py"
VERBS = ("flag", "calibrate", "apply", "image")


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


def test_recipe_file_is_a_user_recipe_beside_the_stimela2_cabs():
    text = RECIPE.read_text(encoding="utf-8")
    assert text.startswith("# SPDX-License-Identifier: MIT\n# rang-recipe: user\n")
    assert re.search(
        r'^VERBS = \("flag", "calibrate", "apply", "image"\)$', text, re.MULTILINE
    )
    # One cab source for both runners: no second copy in Python.
    assert 'load_file(Path(__file__).with_name("rang-cabs.yaml"))' in text
    assert "inputs_model=CommandInputs" not in text
    assert "ninja run recipes/rang_ninja.py:chain" in text
    assert 'backend="native"' in text
    for verb in VERBS:
        assert verb in core_cli.USER_COMMANDS


def test_the_extra_is_pinned_and_installs_nothing_where_it_cannot_run():
    """shinobi needs Python 3.11 and fcntl (POSIX); rang-core declares 3.10
    and Windows, so the extra carries markers instead of failing to resolve."""
    from packaging.requirements import Requirement

    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    deps = re.search(r"^dependencies = \[(.*)\]$", text, re.MULTILINE).group(1)
    assert "stimela" not in deps and "dosho" not in deps
    (line,) = re.findall(r"^stimela-ninja = \[(.*)\]$", text, re.MULTILINE)
    pins = {}
    for item in re.findall(r'"([^"]+)"', line):
        requirement = Requirement(item)
        pins[requirement.name] = str(requirement.specifier)
        ok = {"python_version": "3.11", "sys_platform": "linux"}
        assert requirement.marker.evaluate(ok), item
        assert requirement.marker.evaluate({**ok, "python_version": "3.14"}), item
        assert requirement.marker.evaluate({**ok, "sys_platform": "darwin"}), item
        assert not requirement.marker.evaluate({**ok, "python_version": "3.10"}), item
        assert not requirement.marker.evaluate({**ok, "sys_platform": "win32"}), item
    assert pins == {"stimela-ninja": "==0.2.0b1", "dosho": "==0.2.0b2"}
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

    assert sorted(recipe.CABS) == sorted(f"rang-{v}" for v in VERBS)
    for verb in VERBS:
        cab = recipe.CABS[f"rang-{verb}"]
        # A stage alone is `ninja run recipes/rang_ninja.py:<verb>`.
        assert getattr(recipe, verb) is cab
        # binary: the console script, not a function called in process;
        # native also when the cab is run alone.
        assert cab.command == f"rang-core {verb}" and cab.flavour == "binary"
        assert cab.backend == "native" and cab.cache is None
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
        assert (
            set(named)
            == set(options)
            == {"--run-dir", "--force", "--keep-stale-code", "--strict-inputs"}
        )
        assert not any(fields[n].is_required() for n in named.values())
        for flag in ("--force", "--keep-stale-code", "--strict-inputs"):
            assert fields[named[flag]].annotation == (bool | None)
            assert isinstance(options[flag], argparse._StoreTrueAction)
        # The command line shinobi builds is what the user types, and rang's
        # own parser reads it back to the same values.
        inputs = cab.inputs_model(config="c.yaml", ms="my.ms")
        assert build_argv(cab, inputs.model_dump()) == [
            "rang-core",
            verb,
            "c.yaml",
            "my.ms",
        ]
        inputs = cab.inputs_model(
            config="c.yaml", ms="my.ms", run_dir="r", force=True, keep_stale_code=True
        )
        argv = build_argv(cab, inputs.model_dump())
        assert argv[:2] == ["rang-core", verb]
        args = parser.parse_args(argv[2:])
        assert (
            args.config,
            args.ms,
            args.run_dir,
            args.force,
            args.keep_stale_code,
        ) == ("c.yaml", "my.ms", "r", True, True)
        inputs = cab.inputs_model(config="c", ms="m", force=False)
        assert "--force" not in build_argv(cab, inputs.model_dump())


def test_help_describes_each_option_with_the_cabs_info(recipe):
    """`ninja run ...:chain --help` and `...:<verb> --help` say what each
    option is, in the words of rang-cabs.yaml (no second copy in Python)."""
    import yaml
    from shinobi.clickutil import build_options

    cabs = yaml.safe_load(RECIPE.with_name("rang-cabs.yaml").read_text("utf-8"))
    for verb in VERBS:
        cab = recipe.CABS[f"rang-{verb}"]
        info = {
            name.replace("-", "_"): spec["info"]
            for name, spec in cabs["cabs"][cab.name]["inputs"].items()
        }
        assert len(info) == 6 and all(info.values())
        helps = {o.name: o.help for o in build_options(cab.inputs_model)}
        assert helps == info
    helps = {o.name: o.help for o in build_options(recipe.chain.inputs_model)}
    assert helps == {name: info[name] for name in ("config", "ms", "run_dir")}


def test_chain_runs_the_four_commands_in_order(recipe):
    from shinobi.graph import build_graph

    chain = recipe.chain
    # native: the console script on PATH. cache off: state.json in the run
    # directory is the only thing that skips a finished stage.
    assert chain.backend == "native" and chain.cache is False
    assert list(chain.inputs_model.model_fields) == ["config", "ms", "run_dir"]
    assert not chain.inputs_model.model_fields["run_dir"].is_required()
    assert [s.name for s in chain.steps] == list(VERBS)
    assert [s.step.command for s in chain.steps] == [f"rang-core {v}" for v in VERBS]
    for i, step in enumerate(chain.steps):
        assert step.step is recipe.CABS[f"rang-{step.name}"]
        assert {k: v.field for k, v in step.wiring.items()} == {
            "config": "config",
            "ms": "ms",
            "run_dir": "run_dir",
        }
        assert not step.params  # no --force from the recipe
        # Each stage waits for the one before it at any max_workers: the cabs
        # declare no output, so the edge is explicit.
        assert step.after == ([VERBS[i - 1]] if i else [])
    graph = build_graph(chain)  # raises RecipeGraphError on a bad edge or field
    assert graph.names == list(VERBS)
    assert graph.deps == [set(), {0}, {1}, {2}]
