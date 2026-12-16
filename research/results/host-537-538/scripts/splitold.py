"""#538 reference: `rang-core split` as at dbaf38e2 (before #538). The only change to
the code split runs between dbaf38e2 and the tested head is python/rang/split.py, so
the head's installed package with that one file loaded in its place is that build.

    splitold.py SPLIT_DBAF38E2.py SPLIT ARGS..."""

import importlib.util
import pathlib
import sys

import rang  # noqa: F401  (the package the old module's relative imports resolve to)

spec = importlib.util.spec_from_file_location("rang.split_dbaf38e2", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
assert "rows_identity" not in pathlib.Path(sys.argv[1]).read_text()
mod.main(sys.argv[2:])
