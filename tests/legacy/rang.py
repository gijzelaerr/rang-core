# SPDX-License-Identifier: MIT
"""`import rang` for the archived scripts under research/results/, which are
records and keep the package name of their day: every `rang` and `rang.x` is
the same module object as `snel` and `snel.x`. For tests only (conftest.py, or
this directory on a subprocess's PYTHONPATH); the wheel ships no `rang`."""

import importlib
import importlib.abc
import importlib.machinery
import sys


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        if name != "rang" and not name.startswith("rang."):
            return None
        return importlib.machinery.ModuleSpec(name, self)

    def create_module(self, spec):
        module = importlib.import_module("snel" + spec.name[len("rang") :])
        self.kept = module.__spec__
        return module

    def exec_module(self, module):
        module.__spec__ = self.kept  # the import system set the alias's


def install():
    if not any(type(f).__name__ == "_Alias" for f in sys.meta_path):
        sys.meta_path.insert(0, _Alias())


install()
if __name__ == "rang":  # imported by name: hand over the real package
    sys.modules["rang"] = importlib.import_module("snel")
