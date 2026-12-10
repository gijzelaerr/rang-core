# SPDX-License-Identifier: MIT
"""cubical-oracle: export a CubiCal f-slope gain database to npz. Runs with the
CubiCal image's own Python (3.8):

    apptainer exec stimela_cubical_1.7.8-dev.sif /opt/venv/bin/python \
        cubical_export.py G.parmdb OUT.npz

Writes, for the term "G": every parameter in the database (names with ":"
replaced by "__"), each as `<name>` (the masked cube's data), `<name>__mask`
and `<name>__grid_<axis>` per axis, plus `names`.
"""

import sys

import numpy as np
from cubical import param_db


def main(path, out):
    db = param_db.load(path)
    arrays = {}
    names = list(db.names())
    for name in names:
        par = db[name]
        cube = par.get_cube()
        key = name.replace(":", "__").replace(".", "_")
        arrays[key] = np.ma.getdata(cube)
        arrays[key + "__mask"] = np.ma.getmaskarray(cube)
        for axis, grid in zip(par.axis_labels, par.grid):
            arrays[key + "__grid_" + axis] = np.asarray(grid)
        print(name, par.axis_labels, cube.shape)
    arrays["names"] = np.array(names)
    np.savez(out, **arrays)


if __name__ == "__main__":
    main(*sys.argv[1:])
