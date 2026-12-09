# SPDX-License-Identifier: MIT
# rang-recipe: user
"""The rang chain as a Stimela Ninja (Stimela 3.0) recipe (GitHub issue #70,
docs/howto/stimela.md): rang-core flag, calibrate, apply and image on one
configuration, one Measurement Set (MS) and one run directory.

    pip install 'rang-core[stimela-ninja]'
    ninja run recipes/rang_ninja.py:chain --config config.yaml --ms my.ms

One cab per command (`flag`, `calibrate`, `apply`, `image`), each the console
script `rang-core <verb>` a user types, run by the native backend: the receipt
in <run>/receipts/, the thread caps and the exit status (0 ran or skipped, 1 a
stage failed, 2 refused before anything was written) are the command's own.
A non-zero exit fails the step and stops the recipe; the stages share the run
directory, so running the recipe again skips the finished stages. Inputs as
recipes/rang-cabs.yaml (the Stimela 2 cabs): `config` and `ms` positional,
`--run-dir`, `--force` and `--keep-stale-code`. Ninja's own cache stays off (its default): skipping
a finished stage is rang's job, from state.json.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field
from shinobi import Cab, Recipe
from shinobi.steps import ParamMeta

VERBS = ("flag", "calibrate", "apply", "image")
INFO = {
    "flag": "rang-core flag CONFIG MS: flag with the Tricolour port, writing FLAG.",
    "calibrate": "rang-core calibrate CONFIG MS: solve the calibration terms, writing tables.",
    "apply": "rang-core apply CONFIG MS: apply the solutions, writing CORRECTED_DATA.",
    "image": "rang-core image CONFIG MS: image with gemclean into <run>/image/.",
}


class CommandInputs(BaseModel):
    """The arguments every one of the four commands takes."""

    config: Path = Field(
        description="The configuration (rang-core config defaults), validated for every stage first."
    )
    ms: Path = Field(description="The Measurement Set, written in place.")
    run_dir: str | None = Field(
        None,
        description="The run directory with state.json (default <ms>.rang-run beside the MS).",
    )
    force: bool = Field(False, description="Run the stage again if it finished.")
    keep_stale_code: bool = Field(
        False,
        description="Keep a finished stage made by a version before a release that "
        "changed its outputs (issue 272).",
    )


class CommandOutputs(BaseModel):
    """The MS, echoed back so the next step waits for this one."""

    ms: Path | None = None


class ChainInputs(BaseModel):
    config: Path = Field(description="The configuration (rang-core config defaults).")
    ms: Path = Field(description="The Measurement Set, written in place.")
    run_dir: str | None = Field(
        None, description="The run directory (default <ms>.rang-run beside the MS)."
    )


# config and ms lead (`rang-core flag CONFIG MS [--run-dir D] [--force]`, the
# argv a user types); run_dir is spelled --run-dir.
FIELD_META = {
    "config": ParamMeta(positional_head=True, writable=False),
    "ms": ParamMeta(positional_head=True),
    "run_dir": ParamMeta(nom_de_guerre="run-dir"),
    "keep_stale_code": ParamMeta(nom_de_guerre="keep-stale-code"),
}

CABS = {
    verb: Cab(
        name=f"rang-{verb}",
        info=INFO[verb],
        command=f"rang-core {verb}",
        backend="native",
        inputs_model=CommandInputs,
        outputs_model=CommandOutputs,
        field_meta=FIELD_META,
    )
    for verb in VERBS
}
flag, calibrate, apply, image = (CABS[verb] for verb in VERBS)

chain = Recipe(
    name="rang-chain",
    info="Flag, calibrate, apply and image a Measurement Set with the rang-core commands, from one configuration.",
    backend="native",
    inputs_model=ChainInputs,
    outputs_model=CommandOutputs,
)
_ms = chain.inputs.ms
for _verb in VERBS:
    # Each step takes the MS the previous one echoed: that edge orders the
    # four, whatever max_workers says.
    chain.add_step(
        _verb,
        CABS[_verb],
        config=chain.inputs.config,
        ms=_ms,
        run_dir=chain.inputs.run_dir,
    )
    _ms = getattr(chain.outputs, _verb).ms
chain.set_output("ms", _ms)
