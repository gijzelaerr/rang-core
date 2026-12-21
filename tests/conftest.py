# SPDX-License-Identifier: MIT
"""Shared test setup: thread caps, the pointing reference fixtures and the
symlink-or-skip fixture.

The caps keep one pytest process from oversubscribing a shared host
(research/p10-tests.md): with NumPy/SciPy's OpenBLAS and XLA's CPU pools at
their defaults a full run held 145 threads and spent 7-9 cores spinning.
They are defaults; an explicit environment setting wins (one exported by
`tools/heavy_lock.py run` is a ceiling, not an explicit setting). They must be set
before NumPy, SciPy or JAX create their pools: no installed pytest plugin
imports them, and pytest imports this file before any test module.
"""

import json
import os
import sys
from pathlib import Path

import pytest

# Tests load archived scripts of research/results/, which `import rang`.
sys.path.append(str(Path(__file__).resolve().parent / "legacy"))

# Values `heavy_lock.py run` exported (RANG_HEAVY_THREADS_SET, issue #67) are
# the hold's ceiling, not an explicit setting: the caps still apply under them.
_lock_set = dict(
    item.partition("=")[::2]
    for item in os.environ.get("RANG_HEAVY_THREADS_SET", "").split(",")
    if "=" in item
)
for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    if _name not in os.environ or os.environ[_name] == _lock_set.get(_name):
        os.environ[_name] = "1"
if "XLA_FLAGS" not in os.environ:
    os.environ["XLA_FLAGS"] = (
        "--xla_cpu_multi_thread_eigen=false intra_op_parallelism_threads=1"
    )


def _pointing_reference(flag):
    """Rust reference rows as (parsed JSON, components, Observation)."""
    jax = pytest.importorskip("jax")
    jax.config.update("jax_enable_x64", True)
    import jax.numpy as jnp
    import numpy as np
    from snel import sim_output
    from snel.pointing import Observation, component_list

    reference = json.loads(sim_output(flag))
    rows = np.asarray(reference["rows"])
    sky = np.asarray(reference["sources"])
    obs = Observation(
        jnp.asarray(rows[:, :3]),
        jnp.asarray(rows[:, 3]),
        *(jnp.asarray(rows[:, i], dtype=int) for i in (4, 5, 6)),
        jnp.asarray(rows[:, 7]),
    )
    components = component_list(sky[:, 0], sky[:, 1], sky[:, 2], sky[:, 3])
    return reference, components, obs


@pytest.fixture(scope="session")
def pointing_reference():
    """Thinned (every fifth row) four-source reference, built once."""
    return _pointing_reference("--pointing-reference")


@pytest.fixture(scope="session")
def pointing_full_reference():
    """Complete-coverage reference (24 x 4 x 28 rows), built once."""
    return _pointing_reference("--pointing-full-reference")


@pytest.fixture
def symlink():
    """`symlink(link, target)`: create a symbolic link, or skip the test where
    the platform refuses (Windows without Developer Mode or administrator
    rights raises WinError 1314; research/x1-crossplatform.md, task P7)."""

    def make(link, target):
        try:
            link.symlink_to(target)
        except OSError as exc:
            pytest.skip(f"symlinks need Developer Mode on Windows: {exc}")

    return make
