# SPDX-License-Identifier: MIT
"""calinterp-edge (research/calinterp-edge.md section 3): the CASA side of O1
and O2; imports no `rang`. In `rang-o-casa:6.7.6.14`:

    /opt/casa/bin/python -I ci_casa.py /run

O1: applycal(T.G, interp='linear'); O2: applycal(Tdel.G, interp='linear');
both on a copy of /run/base.ms, every field, gainfield '', calwt False,
applymode 'calflag'. Exports CORRECTED_DATA, FLAG, FLAG_ROW, FIELD_ID,
ANTENNA1, ANTENNA2, TIME as /run/casa-<arm>.npz (casatools' (corr, chan, row)
transposed to (row, chan, corr)).
"""

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np


def main(run):
    from casatasks import applycal
    from casatools import table

    run = Path(run)
    rec = {}
    for arm, tab in (("O1", "T.G"), ("O2", "Tdel.G")):
        ms = Path("/tmp") / f"casa-{arm}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        shutil.copytree(run / "base.ms", ms)
        t0 = time.perf_counter()
        applycal(
            vis=str(ms),
            gaintable=[str(run / tab)],
            gainfield=[""],
            interp=["linear"],
            calwt=[False],
            applymode="calflag",
            flagbackup=False,
        )
        rec[arm] = round(time.perf_counter() - t0, 2)
        tb = table()
        tb.open(str(ms))
        out = {}
        for c in ("CORRECTED_DATA", "FLAG"):
            out[c] = np.ascontiguousarray(np.transpose(tb.getcol(c), (2, 1, 0)))
        for c in ("FLAG_ROW", "FIELD_ID", "ANTENNA1", "ANTENNA2", "TIME"):
            out[c] = tb.getcol(c)
        tb.close()
        np.savez_compressed(run / f"casa-{arm}.npz", **out)
        shutil.rmtree(ms)
    (run / "casa-timing.json").write_text(json.dumps(rec))
    print(json.dumps(rec))


if __name__ == "__main__":
    main(sys.argv[1])
