# matched state (g3r UNIT_PY without CORRECTED_DATA): WEIGHT_SPECTRUM renamed away, WEIGHT = 1
import sys
import numpy as np
from casacore.tables import table, makecoldesc
t = table(sys.argv[1], readonly=False, ack=False)
t.renamecol("WEIGHT_SPECTRUM", "X_WEIGHT_SPECTRUM")
t.renamecol("WEIGHT", "X_WEIGHT")
t.addcols(makecoldesc("WEIGHT", t.getcoldesc("X_WEIGHT")),
          {"TYPE": "StandardStMan", "NAME": "UnitWeight", "SPEC": {}})
t.putcol("WEIGHT", np.ones((t.nrows(), t.getcell("X_WEIGHT", 0).shape[0]), np.float32))
print(t.colnames()); t.close()
