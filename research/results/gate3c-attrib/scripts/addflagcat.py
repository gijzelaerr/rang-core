"""Add an empty FLAG_CATEGORY column, with its CATEGORY keyword, to an MS copy
(gate3c-attrib A3). Idempotent."""

import sys

import casacore.tables as ct

t = ct.table(sys.argv[1], readonly=False, ack=False)
if "FLAG_CATEGORY" not in t.colnames():
    nchan, ncorr = t.getcell("FLAG", 0).shape
    cd = ct.makearrcoldesc("FLAG_CATEGORY", False, ndim=3, shape=[1, nchan, ncorr])
    t.addcols(ct.maketabdesc(cd))
t.putcolkeyword("FLAG_CATEGORY", "CATEGORY", ["FLAG_CMD"])
print(t.getcolkeywords("FLAG_CATEGORY"))
t.close()
