# Save an MS's FLAG column, bit-packed, as a step snapshot. usage: python snap.py MS OUT.npy
import sys

import casacore.tables as T
import numpy as np

f = T.table(sys.argv[1], ack=False).getcol("FLAG")
np.save(sys.argv[2], np.packbits(f, axis=None))
print(sys.argv[2], f.shape, "share", round(float(f.mean()), 4), flush=True)
