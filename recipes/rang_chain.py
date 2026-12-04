# rang-recipe: user
# SPDX-License-Identifier: MIT
"""The chain on your own Measurement Set under Stimela Ninja (`ninja`, package
`shinobi`): rang-core flag, calibrate, apply and image, in that order, on one
configuration file (research/stimela-ninja.md). The cabs are those of the
Stimela 2 recipe, read from rang-cabs.yaml beside this file, so each step is
the command a user types. Usage:

    ninja run recipes/rang_chain.py:rang_chain --config config.yaml --ms my.ms
"""

from pathlib import Path

from shinobi import Recipe
from shinobi.loaders import build_model
from shinobi.loaders.yaml_cab import load_file
from shinobi.steps import InputRef, StepRef

VERBS = ("flag", "calibrate", "apply", "image")
CABS = load_file(Path(__file__).with_name("rang-cabs.yaml"))
INPUTS = {
    "config": ("File", True, None),
    "ms": ("MS", True, None),
    "run_dir": ("str", False, None),
}

# backend: the console script on PATH. cache: off, so state.json in the run
# directory alone decides what is skipped. after: the stages share the MS and
# the run directory, which no step declares as an output, so the order is an
# explicit edge and holds at any execution.max_workers.
rang_chain = Recipe(
    name="rang-chain",
    info="Flag, calibrate, apply and image a Measurement Set with the rang-core commands, from one configuration.",
    backend="native",
    cache=False,
    inputs_model=build_model("RangChainInputs", INPUTS),
    outputs_model=build_model("RangChainOutputs", {}),
    steps=[
        StepRef(
            name=verb,
            step=CABS[f"rang-{verb}"],
            wiring={name: InputRef(field=name) for name in INPUTS},
            after=[VERBS[i - 1]] if i else [],
        )
        for i, verb in enumerate(VERBS)
    ],
)
