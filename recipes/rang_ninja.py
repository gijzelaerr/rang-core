# SPDX-License-Identifier: MIT
# rang-recipe: user
"""The rang chain as a Stimela Ninja (Stimela 3.0) recipe (GitHub issue #70,
docs/howto/stimela.md, research/ninja-recipe.md): rang-core flag, calibrate,
apply and image on one configuration, one Measurement Set (MS) and one run
directory. From a clone of the repository (the recipe is not in the wheel):

    pip install '.[stimela-ninja]'
    ninja run recipes/rang_ninja.py:chain --config config.yaml --ms my.ms

The cabs are those of the Stimela 2 recipe, read from rang-cabs.yaml beside
this file, so each step is the console script `rang-core <verb>` a user
types: the receipt in <run>/receipts/, the thread caps and the exit status (0
ran or skipped, 1 a stage failed, 2 refused before anything was written) are
the command's own. A non-zero exit fails the step and stops the recipe; the
stages share the run directory, so running the recipe again skips the
finished stages. One stage alone, with the cab's own options:

    ninja run recipes/rang_ninja.py:calibrate --config config.yaml --ms my.ms --force
"""

from pathlib import Path

from shinobi import Recipe
from shinobi.loaders import build_model
from shinobi.loaders.yaml_cab import load_file
from shinobi.steps import InputRef, StepRef

VERBS = ("flag", "calibrate", "apply", "image")
# backend: the console script on PATH, also when a cab is run alone (Ninja's
# default backend is a container).
CABS = {
    name: cab.model_copy(update={"backend": "native"})
    for name, cab in load_file(Path(__file__).with_name("rang-cabs.yaml")).items()
}
flag, calibrate, apply, image = (CABS[f"rang-{verb}"] for verb in VERBS)
INPUTS = {
    "config": ("File", True, None),
    "ms": ("MS", True, None),
    "run_dir": ("str", False, None),
}


def _describe(model):
    """Give each option of `--help` the `info` of that input in rang-cabs.yaml.
    Stimela Ninja 0.2.0b1 keeps it in the cab's field_meta and builds the help
    from the fields' descriptions, which it leaves empty."""
    for name, field in model.model_fields.items():
        field.description = flag.field_meta[name].info
    model.model_rebuild(force=True)
    return model


for _cab in CABS.values():
    _describe(_cab.inputs_model)

# cache: off, so state.json in the run directory alone decides what is
# skipped. after: the stages share the MS and the run directory, which no step
# declares as an output, so the order is an explicit edge and holds at any
# execution.max_workers.
chain = Recipe(
    name="rang-chain",
    info="Flag, calibrate, apply and image a Measurement Set with the rang-core commands, from one configuration.",
    backend="native",
    cache=False,
    inputs_model=_describe(build_model("RangChainInputs", INPUTS)),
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
