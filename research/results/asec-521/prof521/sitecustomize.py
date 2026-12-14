# SPDX-License-Identifier: MIT
"""Issue #521: with PROF517_OUT set and this directory on PYTHONPATH, every
Python process (the `rang-core` parent and the child spawned for the
secondary block, issue #82) gets `prof521`'s timers."""

import os

if os.environ.get("PROF517_OUT"):
    try:
        import prof521  # noqa: F401
    except ImportError:  # a helper process without rang (uv, pip)
        pass
