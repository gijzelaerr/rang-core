"""Add an empty FLAG_CATEGORY column to an MS copy (gate3c-attrib A3)."""

import sys

import casacore.tables as ct

t = ct.table(sys.argv[1], readonly=False, ack=False)
nchan, ncorr = t.getcell("FLAG", 0).shape
cd = ct.makearrcoldesc("FLAG_CATEGORY", False, ndim=3, shape=[1, nchan, ncorr])
t.addcols(ct.maketabdesc(cd))
print(t.colnames())
t.close()
